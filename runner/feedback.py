"""Short, evidence-based check results. Only the category and safe summary go into check history."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Sequence
from urllib.parse import urlsplit

from . import config


@dataclass(frozen=True)
class Issue:
    kind: str
    summary: str
    detail: str = ""                 # console only, may contain values from the service
    action: str = ""                 # a Poly command, scoped by the caller
    test: str = ""                   # relative to the platform, with line number


def _short(text: str, limit: int = 120) -> str:
    line = "".join(c if c.isprintable() else " " for c in text).strip()
    return line if len(line) <= limit else line[:limit - 1] + "…"


def _comparison(rule: str, message: str) -> tuple[str, str]:
    """Return the live comparison and a version without string captures for the history."""
    status = re.fullmatch(r"HTTP (\d{3})", rule)
    code = re.search(r"actual value is <(\d{3})>", message)
    if status and code:
        text = f"HTTP status    expected {status[1]}    got {code[1]}"
        return text, text
    actual = re.search(r"^\s*\|\s+actual:\s*(.+)$", message, re.MULTILINE)
    expected = re.search(r"^\s*\|\s+expected:\s*(.+)$", message, re.MULTILINE)
    if not actual or not expected:
        return _short(rule) + " · " + _short(message.splitlines()[0]), "Assertion failed"
    # The rule comes from the local .hurl file. Keep operators such as <, != and count.
    label = re.sub(r'^jsonpath "([^"]+)"', r"\1", rule)
    label = re.split(r" (?:==|!=|>=|<=|>|<|matches|contains|startsWith|endsWith) ", label, maxsplit=1)[0]
    label = _short(label, 64)
    values = [re.sub(r"\b(?:integer|float|boolean) <(-?[\d.]+|true|false)>", r"\1", item[1]) for item in (expected, actual)]
    if label == "duration":
        values = [f"{value} ms" for value in values]
    text = f"{label}    expected {_short(values[0], 80)}    got {_short(values[1], 80)}"
    if all(re.fullmatch(r"(?:(?:less|greater) than )?(?:-?[\d.]+(?: ms)?|true|false|none|null|something)", v) for v in values):
        return text, text
    return text, f"{label} · assertion failed"


def hurl(report: str, files: Sequence[Path]) -> Optional[Issue]:
    """Hurl emits one JSON object per file. Never replay a request just to diagnose it."""
    known = {f"/work/tracks/{file.relative_to(config.TRACKS)}": file for file in files}
    try:
        failures = []
        for line in report.splitlines():
            result = json.loads(line)
            if result["success"]:
                continue
            source = known[result["filename"]]
            for entry in result["entries"]:
                failed = [a for a in entry["asserts"] if not a["success"]]
                if failed:
                    failures.append((source, entry["calls"][-1]["request"], failed))
        if not failures:
            return None
        source, request, failed = failures[0]
        path = urlsplit(request["url"]).path or "/"
        lines = [f"{request['method']} {_short(path, 180)}"]
        summary = []
        rules = source.read_text().splitlines()
        for assertion in failed[:4]:
            number = assertion["line"]
            if not 1 <= number <= len(rules):
                return None
            live, saved = _comparison(rules[number - 1].strip(), assertion["message"])
            lines.append(f"  {live}    (line {number})")
            summary.append(saved)
        remaining = sum(len(items) for _, _, items in failures) - len(summary)
        if remaining:
            lines.append(f"  … {remaining} more failed assertion(s)")
        lines.append(f"Test   {source}:{failed[0]['line']}")
        test = f"tracks/{source.relative_to(config.TRACKS)}:{failed[0]['line']}"
        if len(failures) > 1:
            lines[0] = "First reported failure · " + lines[0]
            summary.insert(0, "First reported failure")
        return Issue("assertion", " · ".join(summary), "\n".join(lines), test=test)
    except (KeyError, TypeError, ValueError, IndexError, OSError, AttributeError):
        # A transport error or an unfamiliar report format still has Hurl's text diagnostic.
        return None


def load(output: str, sent: int) -> Issue:
    if not sent:
        return Issue("load_start", "The load generator reported no requests.")
    if "the report of the analysts was cut off:" in output:
        return Issue("analytics", "The analysts' report was interrupted during rollout.", action="app logs 2")
    if "the new version does not answer at " in output:
        return Issue("release_down", "The new version did not become ready after rollout.", action="app logs 2")
    activity = re.search(r"^2\.[34]: (\d+) posts failed verification, .*", output, re.MULTILINE)
    if activity:
        return Issue("write_integrity", f"Could not verify acknowledged writes on {activity[1]} post(s) after rollout.",
                     _short(activity[0], 260), action="app logs" if activity[0].startswith("2.3:") else "app logs 2")
    journal = re.search(r"^cannot verify writes during the release: .*", output, re.MULTILINE)
    if journal:
        return Issue("write_log", "The release produced incomplete or invalid write records.", _short(journal[0], 200))
    summary = re.search(r"^\d+ requests, [\d.% ]+ (?:of them within [\d.]+ ?(?:ms|s), \d+ failed|answered with an error)", output, re.MULTILINE)
    return Issue("load", summary[0] if summary else f"Load check failed after {sent} requests.", action="reproduce")
