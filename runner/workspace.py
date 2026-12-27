"""One local identity per working copy. No global 'current project', even across terminals."""
from __future__ import annotations

import fcntl
import json
import os
import re
import socket
import uuid
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Optional

from . import config, docker, labs, services, state
from .console import warn
from .errors import PolyError

MANIFEST = "poly.toml"
MARKER = ".poly/id"
PORTS = {
    **{s.port_variable: s.default_port for s in services.ALL.values()},
    "POLY_APP_PORT": 8080, "POLY_APP2_PORT": 18082,
    "POLY_GRAFANA_PORT": 13000, "POLY_PROMETHEUS_PORT": 19090, "POLY_JAEGER_PORT": 16686,
    "POLY_OTLP_PORT": 4318, "POLY_OTLP_GRPC_PORT": 4317,
}


def home() -> Path:
    return Path(os.environ.get("POLY_HOME") or Path.home() / ".poly").expanduser().resolve()


def discover(folder: Path) -> Optional[Path]:
    """Never walk out of an unrelated nested Git repository."""
    folder = folder.resolve()
    for path in (folder, *folder.parents):
        if (path / MANIFEST).is_file():
            return path
        if (path / ".git").exists() or path == config.ROOT:
            break
    return None


def manifest(root: Path) -> tuple[labs.Lab, str]:
    """Three literal fields, also on Python 3.9 where tomllib isn't available."""
    file = root / MANIFEST
    values: dict[str, str] = {}
    for line in file.read_text(encoding="utf-8").splitlines():
        line = line.partition("#")[0].strip()
        if not line:
            continue
        match = re.fullmatch(r'(format|lab|engine)\s*=\s*(1|"[a-z0-9/_-]+")', line)
        if not match or match[1] in values:
            raise PolyError(f"invalid {file}: {line}")
        values[match[1]] = match[2].strip('"')
    if values.get("format") != "1" or values.get("engine") not in services.names(services.DB):
        raise PolyError(f"invalid format or engine in {file}")
    lab = labs.find(values.get("lab", ""))
    if lab.id != values["lab"] or (lab.is_incident and values["engine"] != lab.description.fields["engine"]):
        raise PolyError(f"invalid lab or engine in {file}")
    return lab, values["engine"]


def family(lab: labs.Lab) -> str:
    return lab.id if lab.is_incident else lab.theme


def _free(port: int) -> bool:
    with socket.socket() as sock:
        try:
            sock.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def _ports(used: set[int], known: Optional[dict[str, int]] = None) -> dict[str, int]:
    """Reserve stable ports even for stopped projects. Docker still owns the final bind."""
    result = dict(known or {})
    for key in PORTS:
        if key in result:
            continue
        value = os.environ.get(key)
        if key == "POLY_APP_PORT" and os.environ.get("POLY_APP_URL"):
            value = str(config.settings.app_port)
        if value:
            port = config.port_number(key, value)
            if port in used:
                raise PolyError(f"{key}={port} is reserved by another project or service")
            result[key] = port
            used.add(port)
    for key, default in PORTS.items():
        if key in result:
            continue
        for port in range(default, 65536):
            if port not in used and _free(port):
                result[key] = port
                used.add(port)
                break
        else:
            raise PolyError(f"no free port for {key}")
    return result


@dataclass(frozen=True)
class Project:
    directory: Path
    root: Path
    task: str
    ports: dict[str, int]
    app_url: str
    location: tuple[int, int]
    previous_root: Optional[Path] = None  # transient, for updating a managed relative launcher

    @property
    def namespace(self) -> str:
        return f"poly-{self.directory.name}"

    @property
    def present(self) -> bool:
        marker = self.root / MARKER
        return (self.root / MANIFEST).is_file() and marker.is_file() and marker.read_text().strip() == self.directory.name

    def activate(self, engine: str) -> None:
        # One CLI invocation, including its background worker(s), always targets exactly one copy.
        docker.PROJECT = self.namespace
        config.POLY_DIR = self.directory
        config.PROJECT_ROOT = self.root
        for name, port in self.ports.items():
            os.environ[name] = str(port)
        config.settings = replace(config.Settings.read(os.environ), solutions=self.root, db=engine,
                                  app_url=self.app_url, second_app_port=str(self.ports["POLY_APP2_PORT"]))

    def save(self) -> None:
        state.write_json(self.directory / "project.json", {
            "location": self.location,
            "root": str(self.root), "task": self.task, "ports": self.ports, "app_url": self.app_url,
        })


def _record(file: Path) -> Project:
    try:
        data = json.loads(file.read_text())
        ports = data["ports"]
        location = tuple(data.get("location", (0, 0)))
        if (not re.fullmatch("[0-9a-f]{12}", file.parent.name) or not Path(data["root"]).is_absolute()
                or any(not isinstance(data[key], str) or not data[key] for key in ("task", "app_url"))
                or len(location) != 2 or any(type(n) is not int for n in location)
                or not isinstance(ports, dict) or not {"POLY_APP_PORT", "POLY_APP2_PORT"}.issubset(ports)
                or any(type(port) is not int or not 0 < port < 65536 for port in ports.values())):
            raise ValueError()
        return Project(file.parent, Path(data["root"]), data["task"], ports, data["app_url"], location)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise PolyError(f"cannot read project record {file}. Restore it before allocating new ports.") from exc


def registered(*, strict: bool = True) -> list[Project]:
    result = []
    for file in sorted((home() / "projects").glob("*/project.json")):
        try:
            result.append(_record(file))
        except PolyError as exc:
            if strict:
                raise
            warn(str(exc))
    return result


def resolve(name: str, *, strict: bool = True) -> Path:
    path = Path(name).expanduser()
    if "/" in name and (path / MANIFEST).is_file():
        return path.resolve()
    matches = [p for p in registered(strict=strict) if name in (p.root.name, p.directory.name)]
    if (path / MANIFEST).is_file():
        if not matches or (len(matches) == 1 and matches[0].root == path.resolve()):
            return path.resolve()
        raise PolyError(f"ambiguous project {name!r}: use --project ./{name} or an absolute path")
    if len(matches) != 1:
        raise PolyError(f"expected one project named {name!r}: use --project <path> or see poly projects")
    if not matches[0].present:
        raise PolyError(f"working copy unavailable: {matches[0].root}. Its data is still in {matches[0].directory}")
    return matches[0].root


def bind(root: Path, lab: labs.Lab, create: bool) -> Project:
    """Register under one short lock. A copied ID must never take over a live project's resources."""
    base = home()
    base.mkdir(parents=True, exist_ok=True)
    marker = root / MARKER
    if marker.parent.is_symlink() or marker.is_symlink():
        raise PolyError(f"expected a local project marker at {marker}")
    with (base / "projects.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        identity = marker.read_text().strip() if marker.exists() else ""
        if identity:
            if not re.fullmatch("[0-9a-f]{12}", identity):
                raise PolyError(f"invalid project ID at {marker}")
            record = base / "projects" / identity / "project.json"
            if record.exists():
                project = _record(record)
                if project.root == root:
                    if project.task != family(lab):
                        raise PolyError(f"{root} belongs to {project.task}. Use a separate folder for {lab.id}.")
                    if PORTS.keys() - project.ports.keys():
                        used = {port for p in registered() for port in p.ports.values()}
                        project = replace(project, ports=_ports(used, project.ports))
                        project.save()
                    return project
        if not create:
            raise PolyError(f"unregistered working copy: run poly start in {root} first")
        # Only allocating new ports requires a complete, readable registry.
        records = registered()
        used = {port for p in records for port in p.ports.values()}
        info = root.stat()
        location = (info.st_dev, info.st_ino)
        original = None
        if identity:
            original = next((p for p in records if p.directory.name == identity), None)
            if original and not original.root.exists() and original.location == location and original.task == family(lab):
                moved = replace(original, root=root, previous_root=original.root, ports=_ports(used, original.ports))
                moved.save()
                return moved
            if not original or not original.present:
                raise PolyError(f"cannot verify {marker}. Restore the original folder or POLY_HOME before continuing.")
        elif any(p.root == root and p.location == location for p in records):
            raise PolyError(f"missing project ID: restore {marker} from poly projects before starting")
        ports = _ports(used)
        directory = base / "projects" / uuid.uuid4().hex[:12]
        directory.mkdir(parents=True)
        url = os.environ.get("POLY_APP_URL") or f"http://localhost:{ports['POLY_APP_PORT']}"
        project = Project(directory, root, family(lab), ports, url, location, original.root if original else None)
        project.save()
        marker.parent.mkdir(exist_ok=True)
        state.write_whole(marker, directory.name + "\n")
        return project
