"""Measurements come only from checks with explicit objectives. They never decide pass/fail."""
from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any, Optional, Sequence

from . import config, state
from .labs import Lab


@dataclass(frozen=True)
class Measure:
    name: str
    value: float
    unit: str
    op: str
    limit: float
    samples: Optional[int] = None
    previous: Optional[float] = None

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip() or not self.name.isprintable() or len(self.name) > 80:
            raise ValueError("invalid name")
        if self.op not in ("<", "<=", "==", "0..") or self.unit not in ("ms", "pages/request", ""):
            raise ValueError("invalid objective")
        for number in (self.value, self.limit, self.previous):
            if number is not None and (type(number) not in (int, float) or not math.isfinite(number)):
                raise ValueError("invalid measurement")
        if self.value is None or self.limit is None or (self.samples is not None and type(self.samples) is not int):
            raise ValueError("missing value or limit")

    @property
    def key(self) -> tuple[str, str, str, float]:
        return self.name, self.unit, self.op, self.limit

    def compared(self, old: Optional[Measure]) -> Measure:
        if not old or self.key != old.key or self.samples != old.samples:
            return self
        return replace(self, previous=old.value)

    def text(self) -> str:
        def number(n: float) -> str:
            if n != self.limit and round(n, 3) == self.limit:
                return f"{n:,}"
            return f"{n:,.3f}".rstrip("0").rstrip(".")

        unit = f" {self.unit}" if self.unit else ""
        label = self.name
        if self.samples:
            label = "Timed request" if self.samples == 1 else f"Slowest of {self.samples} timed requests"
        before = f"{number(self.previous)} → " if self.previous is not None else ""
        target = "0–" if self.op == "0.." else f"{self.op} "
        line = f"{label}  {before}{number(self.value)}{unit}  ·  target {target}{number(self.limit)}"
        if self.op != "==" and self.value >= 0 and self.value != self.limit:
            delta = round(abs(self.limit - self.value), 9)
            amount = number(delta) if delta >= 0.001 else "<0.001"
            direction = "below" if self.value < self.limit else "over"
            line += f"  ·  {amount} {direction}"
        return line


def hurl(report: str, files: Sequence[Path]) -> tuple[Measure, ...]:
    """Only requests with a duration assertion count. Each Hurl call's total is in microseconds."""
    try:
        return _timed_requests(report, files)
    except (OSError, ValueError, TypeError, IndexError, KeyError, OverflowError):
        return ()


def _timed_requests(report: str, files: Sequence[Path]) -> tuple[Measure, ...]:
    limits = {}
    for file in files:
        rules = {i: (match[1], int(match[2])) for i, line in enumerate(file.read_text().splitlines(), 1)
                 if (match := re.fullmatch(r"\s*duration\s+(<=?)\s+(\d+)\s*(?:#.*)?", line))}
        if rules:
            limits[f"/work/tracks/{file.relative_to(config.TRACKS)}"] = rules
    if not limits:
        return ()
    values: dict[tuple[str, int], list[int]] = {}
    for line in report.splitlines():
        result = json.loads(line)
        rules = limits.get(result["filename"], {})
        for entry in result["entries"]:
            for assertion in entry["asserts"]:
                objective = rules.get(assertion["line"])
                if objective:
                    duration = entry["calls"][-1]["timings"]["total"] // 1000
                    values.setdefault(objective, []).append(duration)
    return tuple(Measure("Slowest request", max(times), "ms", op, limit, len(times)) for (op, limit), times in sorted(values.items()))


def load(output: str) -> tuple[str, tuple[Measure, ...]]:
    """Read the optional k6 summary separately from its human-readable table."""
    lines = []
    values: list[Measure] = []
    for line in output.splitlines(keepends=True):
        if not line.startswith("poly-measures "):
            lines.append(line)
            continue
        try:
            rows = json.loads(line.split(" ", 1)[1])
            values.extend(Measure(*row) for row in rows if isinstance(row, list) and len(row) == 5 and row[1] is not None)
        except (TypeError, ValueError, OverflowError):
            continue
    return "".join(lines), tuple(values)


def _signature(lab: Lab, engine: str) -> str:
    """Only compare the same workload and runner limits within a working copy."""
    s = config.settings
    digest = hashlib.sha256(str((engine, s.race_jobs, s.request_timeout, s.k6_cpus, s.k6_memory, s.k6_max_vus)).encode())
    for file in [lab.path / "lab.yaml", *sorted(lab.tests.rglob("*.hurl")), *sorted((lab.path / "load").glob("*.js"))]:
        digest.update(str(file.relative_to(lab.path)).encode())
        digest.update(file.read_bytes())
    return digest.hexdigest()


def record(lab: Lab, engine: str, current: dict[str, tuple[Measure, ...]], previous: Optional[str]) -> dict[str, Any]:
    try:
        signature = _signature(lab, engine)
    except OSError:
        signature = ""
    old = state.check_record(lab, previous).get("measurements", {})
    if not signature or not isinstance(old, dict) or old.get("signature") != signature:
        old = {}
    steps = {}
    for name, values in current.items():
        last = {item.key: item for item in read(old, name)}
        steps[name] = [asdict(item.compared(last.get(item.key))) for item in values]
    return {"signature": signature, "steps": steps}


def read(record: dict[str, Any], step: str) -> list[Measure]:
    try:
        return [Measure(**row) for row in record["steps"][step]]
    except (KeyError, TypeError, ValueError, OverflowError):
        return []


def combine(items: list[Measure]) -> tuple[Measure, ...]:
    """A step may run several groups of HTTP checks with the same deadline."""
    merged: dict[tuple[str, str, str, float], Measure] = {}
    for item in items:
        key = item.key
        previous = merged.get(key)
        if previous and previous.samples and item.samples:
            item = replace(item, value=max(previous.value, item.value), samples=previous.samples + item.samples)
        merged[key] = item
    return tuple(merged.values())
