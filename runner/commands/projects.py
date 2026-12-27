"""Project discovery and creation. Only start and init may register a new working copy."""
from __future__ import annotations

import argparse
import os
import shlex
import shutil
import sys
from pathlib import Path
from typing import Optional

from .. import config, incident, labs, services, shell, state, workspace
from ..console import note, ok, say
from ..errors import PolyError
from ..labs import Lab
from ..workspace import MANIFEST, Project, family


def _task(words: list[str]) -> tuple[Optional[Lab], list[str]]:
    names = [word for word in words if word not in services.ALL]
    selected = [word for word in words if word in services.ALL]
    if len(names) > 1 or len({services.ALL[s].kind for s in selected}) < len(selected):
        raise PolyError("choose one lab and one service of each kind: poly start social/01 postgres")
    if not names:
        return None, selected
    return labs.find("social/01" if names[0] == "social" else names[0]), selected


def _choose() -> Lab:
    if not sys.stdin.isatty():
        raise PolyError("a lab is required outside a project: poly start incidents/02 or poly start social")
    options = labs.all_labs()
    for i, lab in enumerate(options, 1):
        say(f"{i:>3}   {lab.id:<40} {lab.heading}")
    try:
        choice = input("Start a lab [number or name] ").strip()
    except EOFError:
        choice = ""
    if choice.isdigit() and 1 <= int(choice) <= len(options):
        return options[int(choice) - 1]
    if not choice:
        raise PolyError("no lab selected")
    return labs.find(choice)


def _resume() -> Optional[Path]:
    entries = [p for p in workspace.registered() if p.present]
    if not entries:
        return None
    say("Continue a project")
    for i, project in enumerate(entries, 1):
        task = state.facts(project.directory).get("lab", project.task)
        say(f"{i:>3}   {project.root.name:<24} {task:<36} {project.root}")
    try:
        choice = input("Project number, or Enter for a new task: ").strip()
    except EOFError as exc:
        raise PolyError("no project selected") from exc
    if not choice:
        return None
    if not choice.isdigit() or not 1 <= int(choice) <= len(entries):
        raise PolyError("choose a project by its number")
    return entries[int(choice) - 1].root


def create(root: Path, lab: Lab, engine: str, remote: Optional[str], existing: bool) -> None:
    """Start with a clean working tree, never merge a template into existing work."""
    if root == config.ROOT or config.ROOT in root.parents or workspace.discover(root.parent):
        raise PolyError("choose a separate project outside the platform and other Poly projects")
    if root.exists() and not root.is_dir():
        raise PolyError(f"{root} is not a directory")
    if existing:
        if lab.is_incident or remote:
            raise PolyError("use poly start <incident> --dir <new folder> for a new service")
    elif root.exists() and any(root.iterdir()):
        raise PolyError(f"{root} already contains files: choose --dir <new folder> or use poly init social inside your service")
    if not existing and any((p / ".git").is_file() or (p / ".git/HEAD").is_file() for p in root.parents):
        raise PolyError("choose --dir outside the parent Git repository")
    if remote and (remote.startswith("-") or "\n" in remote):
        raise PolyError("invalid Git remote")
    root.mkdir(parents=True, exist_ok=True)
    if not existing:
        shell.run(["git", "init", "-q", str(root)])
        if remote:
            shell.run(["git", "-C", str(root), "remote", "add", "origin", remote])
        if lab.is_incident:
            shutil.copytree(incident.given_code(lab), root, dirs_exist_ok=True)
            shutil.copytree(lab.path / "contract", root / "contract")
            ticket = (lab.path / "README.md").read_text()
            ticket = ticket.replace(f"]({lab.description.fields['service']}/", "](")
            (root / "README.md").write_text(ticket)
            with (root / ".dockerignore").open("a") as f:
                f.write("\n.poly\npoly\npoly.toml\n.git\n.env\n")
        else:
            (root / "README.md").write_text(
                f"# {root.name}\n\nRun `./poly start` for the current assignment and database address. "
                "Start your service and run `./poly check`. Use `./poly check --all` for regression checks.\n")
        with (root / ".gitignore").open("a") as f:
            f.write("\n/.poly/\n/poly\n.env\n__pycache__/\n.venv/\n")
    with (root / MANIFEST).open("x") as f:
        f.write(f'format = 1\nlab = "{lab.id}"\nengine = "{engine}"\n')
    ok(f"project created: {root}")


def _launcher(root: Path) -> None:
    path = root / "poly"
    if not path.exists() and not path.is_symlink():
        try:
            path.symlink_to(os.path.relpath(config.ROOT / "poly", root))
        except OSError:
            note(f"run the CLI with {config.ROOT / 'poly'}")


def prepare(args: argparse.Namespace) -> None:
    command = args.command
    if args.legacy:
        if args.project or command in ("init", "projects") or getattr(args, "directory", None) or getattr(args, "remote", None):
            raise PolyError("--legacy uses the old shared installation only")
        config.apply_env_file(config.ENV_FILE, os.environ)
        config.settings = config.Settings.read(os.environ)
        if command in ("import", "data", "load") and not args.lab:
            args.lab = state.current_lab().id
        return
    config.POLY_DIR = workspace.home()
    if command in ("setup", "labs", "lint", "solve", "projects", "help", None):
        return
    here = Path.cwd()
    root = workspace.resolve(args.project) if args.project else workspace.discover(here)
    if command == "doctor" and not root:
        return
    starting = command in ("start", "init")
    lab, selected = _task(args.words) if starting else (None, [])
    if starting:
        if command == "init" and args.project:
            raise PolyError("run poly init in the target directory")
        if args.directory and args.project:
            raise PolyError("choose --dir for a new project or --project for an existing one")
        if args.directory:
            root = Path(args.directory).expanduser().resolve()
        elif command == "init":
            root = here
        if root is None and not args.words and sys.stdin.isatty():
            root = _resume()
        if root is None:
            lab = lab or _choose()
            base = config.ROOT.parent if config.ROOT in (here, *here.parents) else here
            root = base / (lab.path.name.split("-", 1)[1] if lab.is_incident else lab.theme)
        if not (root / MANIFEST).exists():
            lab = lab or _choose()
            engine = next((s for s in selected if services.ALL[s].kind == services.DB), lab.description.fields.get("engine", config.settings.db))
            if engine not in services.names(services.DB) or (lab.is_incident and engine != lab.description.fields["engine"]):
                raise PolyError(f"unsupported database for {lab.id}: {engine}")
            create(root, lab, engine, args.remote, command == "init" and not args.directory)
        elif args.remote:
            raise PolyError("existing project: its Git remotes are unchanged")
    if root is None:
        raise PolyError("no project here: poly start <lab>, poly projects or --project <path>. Old shared setup: ./poly --legacy <command>")
    initial, engine = workspace.manifest(root)
    if not starting and getattr(args, "lab", None):
        lab = labs.find(args.lab)
    if lab and family(lab) != family(initial):
        raise PolyError(f"{root} is for {family(initial)}. Choose another --project or start {lab.id} --dir <new folder>")
    if initial.is_incident and any(s != engine for s in selected):
        raise PolyError(f"{initial.id} uses {engine}")
    project = workspace.bind(root, initial, starting)
    project.activate(engine)
    if starting:
        if not state.recall("lab"):
            state.remember("lab", initial.id)
        ignored = root / ".gitignore"
        if ignored.is_file() and "/poly" in ignored.read_text(errors="replace").splitlines():
            _launcher(root)
        if here != root:
            note(f"working copy: cd {shlex.quote(str(root))}")
        if not (root / "poly").exists():
            note(f"use {config.ROOT / 'poly'} or its alias from this folder")
        current = lab or state.current_lab(state.recall("lab") or initial.id)
        if family(current) != project.task:
            raise PolyError(f"invalid stage in {project.directory}")
        if not any(services.ALL[s].kind == services.DB for s in selected):
            selected.append(state.recall("engine") or engine)
        args.words = [current.id, *selected]
    elif command == "db" and initial.is_incident and getattr(args, "name", None) not in (None, engine):
        raise PolyError(f"{initial.id} requires {engine}")
    elif command in ("import", "data", "load") and not args.lab:
        args.lab = state.current_lab().id


def init() -> None:
    ok("project ready. Run poly start to start its services")


def _row(project: Project, running: Optional[set[str]]) -> str:
    facts = state.facts(project.directory)
    task = facts.get("lab", project.task)
    best = facts.get(f"best-{task}", "—")
    status = "unknown" if running is None else ("running" if project.namespace in running else "stopped")
    if not project.present:
        status = "missing"
    return f"{project.root.name:<24} {task:<40} {best:<7} {status:<9} {project.directory.name}  {project.root}"


def list_all() -> None:
    entries = workspace.registered()
    if not entries:
        say("No projects yet. Run poly start or poly labs.")
    else:
        result = shell.run(["docker", "ps", "--format", '{{.Label "com.docker.compose.project"}}'], check=False)
        running = set(result.out.splitlines()) if result.ok else None
        say(f"{'PROJECT':<24} {'LAB':<40} {'BEST':<7} {'SERVICES':<9} {'ID':<12}  PATH")
        for project in sorted(entries, key=lambda p: str(p.root)):
            say(_row(project, running))
        say("Resume in the project folder with poly start, or use poly start --project <name or path>.")
    if (config.ROOT / ".poly" / "state").exists():
        say("Old shared workspace kept separately: ./poly --legacy status")
