"""What the runner remembers between commands, in .poly/: the current lab, what is imported into which DB."""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator, Optional, TypedDict

from . import config, docker, labs, services, shell
from .errors import PolyError
from .services import Service


# ── small facts: .poly/state, lines of key=value ──
def recall(key: str) -> Optional[str]:
    return facts(config.POLY_DIR).get(key)


def remember(key: str, value: object) -> None:
    _update({key: str(value)})


def _update(changes: dict[str, str]) -> None:
    with _one_at_a_time():
        values = {**facts(config.POLY_DIR), **changes}
        write_whole(config.POLY_DIR / "state", "".join(f"{k}={v}\n" for k, v in values.items()))


def facts(folder: Path) -> dict[str, str]:
    file = folder / "state"
    if not file.exists():
        return {}
    return dict(line.split("=", 1) for line in file.read_text().splitlines() if "=" in line)


SKIPPED = {".git", ".poly", "node_modules", "target", "build", "dist", ".idea", "__pycache__", "vendor", ".venv"}


def working_files(root: Path) -> Iterator[tuple[Path, os.stat_result]]:
    """The files monitored by both watch and progress, including uncommitted work."""
    for parent, folders, files in os.walk(root):
        folders[:] = sorted(name for name in folders if name not in SKIPPED)
        for name in sorted(files):
            if name in SKIPPED:
                continue
            path = Path(parent) / name
            try:
                yield path, path.lstat()
            except OSError:  # e.g. renamed while we were walking
                continue


def worktree_stamp(root: Path) -> str:
    """A fast change indicator, never an assertion that the current service has passed."""
    digest = hashlib.sha256()
    for path, info in working_files(root):
        digest.update(os.fsencode(path.relative_to(root)))
        digest.update(f"\0{info.st_mtime_ns} {info.st_size} {info.st_mode}\0".encode())
    return digest.hexdigest()


class Attempt(TypedDict, total=False):
    passed: int
    reason: str
    summary: str
    blocked: bool
    test: str
    measurements: dict[str, Any]


def _check_path(lab: labs.Lab, started: datetime) -> Path:
    return config.POLY_DIR / "checks" / lab.id / (started.strftime("%Y%m%dT%H%M%S%fZ") + ".json")


def check_record(lab: labs.Lab, started: Optional[str]) -> dict[str, Any]:
    if not started:
        return {}
    try:
        data = json.loads(_check_path(lab, datetime.fromisoformat(started)).read_text())
        return data if isinstance(data, dict) and data.get("lab") == lab.id else {}
    except (OSError, ValueError):
        return {}


@contextmanager
def attempt(lab: labs.Lab) -> Iterator[Attempt]:
    """Check holds the workspace lock. A failed build must not inherit a previous pass."""
    started = datetime.now(timezone.utc)
    path = _check_path(lab, started)
    key = f"attempt-{lab.id}"
    record: dict[str, Any] = {"lab": lab.id, "started": started.isoformat(), "total": len(lab.steps)}
    changes = {key: "incomplete", f"started-{lab.id}": started.isoformat(),
               f"summary-{lab.id}": "", f"reason-{lab.id}": "", f"test-{lab.id}": ""}
    if config.PROJECT_ROOT:
        changes[f"files-{lab.id}"] = worktree_stamp(config.PROJECT_ROOT)
    write_json(path, {**record, "status": "incomplete"})
    _update(changes)
    result: Attempt = {}
    try:
        yield result
    except BaseException as exc:
        status = "interrupted" if isinstance(exc, KeyboardInterrupt) else "error"
        _finish_attempt(lab, record, path, result, status)
        raise
    status = "blocked" if result.get("blocked") else ("passed" if result["passed"] == len(lab.steps) else "failed")
    _finish_attempt(lab, record, path, result, status)


def _finish_attempt(lab: labs.Lab, record: dict[str, Any], path: Path, result: Attempt, status: str) -> None:
    key = f"attempt-{lab.id}"
    record["status"] = status
    values = {key: status}
    for field, value in (("reason", result.get("reason")), ("summary", result.get("summary")), ("test", result.get("test"))):
        if value:
            record[field] = " ".join(value.splitlines())[:512]
            values[f"{field}-{lab.id}"] = record[field]
    if status not in ("passed", "failed"):
        write_json(path, record)
        _update(values)
        return
    if result.get("measurements"):
        record["measurements"] = result["measurements"]
    passed = result["passed"]
    score = f"{passed}/{len(lab.steps)}"
    if passed < len(lab.steps):
        record["step"] = lab.steps[passed].id
    write_json(path, {**record, "passed": passed})
    values.update({key: score, "last-check": f"{lab.id} {passed}"})
    best = f"best-{lab.id}"
    if passed >= int((recall(best) or "0").split("/")[0]):
        values[best] = score
    _update(values)


def current_lab(text: Optional[str] = None) -> labs.Lab:
    """The lab from the command line, else the one `poly start` has remembered."""
    text = recall("lab") if text is None else text
    if text is None:
        raise PolyError("which lab? Run './poly start <lab>' once, or name it: ./poly check social/01")
    return labs.find(text)


@contextmanager
def exclusive_data() -> Iterator[None]:
    """One running DB per workspace. Keep its identity, data and import progress together across processes."""
    config.POLY_DIR.mkdir(parents=True, exist_ok=True)
    with open(config.POLY_DIR / "data.lock", "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise PolyError("another poly command is using the data in this workspace. Try again when it finishes") from None
        yield


@contextmanager
def _one_at_a_time() -> Iterator[None]:
    """`poly watch` in one terminal and `poly hint` in another: a change of one must not get lost."""
    config.POLY_DIR.mkdir(parents=True, exist_ok=True)
    with open(config.POLY_DIR / "state.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)         # released when the file is closed
        yield


def write_whole(file: Path, text: str) -> None:
    """All or nothing: a reader (or a crash) never meets half of the file."""
    file.parent.mkdir(parents=True, exist_ok=True)
    draft = file.with_name(f"{file.name}.{os.getpid()}.tmp")
    draft.write_text(text)
    os.replace(draft, file)


def write_json(file: Path, data: Any) -> None:
    write_whole(file, json.dumps(data, indent=1) + "\n")


# ── what is imported: .poly/import/<theme>-<scale>-<seed>-<engine>.json ──
@dataclass(frozen=True)
class Dataset:
    """A generated history: the same theme, scale and seed always give the same files."""
    theme: str
    scale: str
    seed: str

    @property
    def id(self) -> str:
        return f"{self.theme}/{self.scale}-{self.seed}"

    @property
    def folder(self) -> Path:
        return config.POLY_DIR / "data" / self.theme / f"{self.scale}-{self.seed}"

    @property
    def numeric_seed(self) -> str:
        return self.seed.lstrip("0") or "0"

    def matches(self, other: Dataset) -> bool:
        """An old import can live under s-01 even though the generator stored s:1."""
        return self.theme == other.theme and self.scale == other.scale and self.numeric_seed == other.numeric_seed

    @property
    def is_ready(self) -> bool:
        return (self.folder / "manifest.json").exists()         # written last


@dataclass(frozen=True)
class Import:
    """The import of a dataset into an engine. tools/data/importer.py writes its progress to the same file."""
    dataset: Dataset
    engine: str

    @property
    def file(self) -> Path:
        d = self.dataset
        return config.POLY_DIR / "import" / f"{d.theme}-{d.scale}-{d.seed}-{self.engine}.json"

    @staticmethod
    def from_file(file: Path) -> Import:
        theme, scale, seed, engine = file.stem.rsplit("-", 3)
        return Import(Dataset(theme, scale, seed), engine)

    def read(self) -> dict:
        return json.loads(self.file.read_text()) if self.file.exists() else {}

    def is_described_by(self, about: Any) -> bool:
        """Is this the state of this import, begun at least? Its T0 and its fingerprint are what the data means."""
        if not isinstance(about, dict) or not all(about.get(key) for key in ("t0", "fingerprint", "lab")):
            return False
        try:
            datetime.fromisoformat(about["t0"])
        except (TypeError, ValueError):
            return False
        d = self.dataset
        return about.get("dataset") in (f"{d.scale}:{d.numeric_seed}", f"{d.scale}:{d.seed}")

    def update(self, **values: Any) -> None:
        with _one_at_a_time():
            write_json(self.file, {**self.read(), **values})


def volume_stamp(service: Service) -> str:
    """The identity of a volume. An import records it, so that its state never outlives the data it describes
    (poly stop --wipe, a volume removed by hand)."""
    if not docker.lines("volume", "ls", "-q", "--filter", f"name=^{service.volume}$"):
        return ""                    # asked on its own: if Docker itself fails, that must not look like "no volume"
    return shell.run(["docker", "volume", "inspect", "-f", "{{.CreatedAt}}", str(service.volume)]).out.strip()


def imported(service: Service) -> Optional[Import]:
    """A different Docker context can hide a volume. Never discard its import on lookup."""
    if reset_mark(service.name).exists():
        raise PolyError(f"the reset of {service.name} did not finish: ./poly db reset")
    found, stamp = [], volume_stamp(service)
    for file in sorted((config.POLY_DIR / "import").glob(f"*-{service.name}.json")):
        candidate = Import.from_file(file)
        expected = candidate.read().get("volume")
        if expected not in (None, "", stamp):
            raise PolyError(f"{file.name} belongs to a different volume (expected {expected}, "
                            f"found {stamp or 'no volume'} for {service.volume}). Check the Docker context "
                            "or restore the matching snapshot. The import record was preserved.")
        found.append(candidate)
    if len(found) > 1:
        raise PolyError(f"several imports are recorded for {service.name}: ./poly db reset, and import one")
    return found[0] if found else None


def reset_mark(name: str) -> Path:
    return config.POLY_DIR / f"reset-incomplete-{name}"


def forget_import(names: Iterable[str]) -> None:
    """The data of these services is gone or replaced."""
    for name in names:
        for file in (config.POLY_DIR / "import").glob(f"*-{name}.json"):
            file.unlink()
        restored_mark(name).unlink(missing_ok=True)
        reset_mark(name).unlink(missing_ok=True)


def restored_mark(name: str) -> Path:
    """This file exists while nothing has written to the service since a snapshot was restored."""
    return config.POLY_DIR / f"snapshot-restored-{name}"


def mark_restored(service: Service, snapshot: str) -> None:
    write_whole(restored_mark(service.name), f"{snapshot}\n{volume_stamp(service)}\n")


def restored_snapshot(service: Service) -> Optional[str]:
    """The snapshot that the data of the service is equal to, if there is one."""
    mark = restored_mark(service.name)
    if not mark.exists():
        return None
    snapshot, *stamp = mark.read_text().splitlines()
    return snapshot if stamp in ([], [volume_stamp(service)]) else None      # [volume_stamp]: not a volume that is gone


def mark_touched(by: str, *, load_lab: Optional[int] = None) -> None:
    """Something is about to write to the DB (the load, the tests). `poly verify` then allows for what it adds, and
    `poly report --compare` knows that the next run does not start from the snapshot any more."""
    service = services.running(services.DB)
    if not service:
        return
    found = imported(service)
    restored_mark(service.name).unlink(missing_ok=True)
    queue = services.running(services.QUEUE)
    if queue:
        restored_mark(queue.name).unlink(missing_ok=True)
    if not found:
        return
    about = found.read()
    if "touched" in about and "load_labs" not in about:
        return  # old import, unknown history: do not claim only the latest load ran
    loads = set(about.get("load_labs", []))
    if load_lab is not None:
        loads.add(load_lab)
    if "touched" not in about or loads != set(about.get("load_labs", [])):
        found.update(touched=about.get("touched", by), load_labs=sorted(loads))
