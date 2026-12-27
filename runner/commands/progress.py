"""Read local check history without starting services or changing the active lab."""
from __future__ import annotations

import json
import shlex
from datetime import datetime
from pathlib import Path
from typing import Optional

from .. import config, labs, measurements, state
from ..console import BOLD, DIM, GREEN, RED, note, say, styled
from ..labs import Lab


def scores(facts: dict[str, str], task: str) -> str:
    last = facts.get(f"attempt-{task}")
    best = facts.get(f"best-{task}", "—")
    if not last:
        return "No checks yet"
    label = f"Last {last}" if "/" in last else f"Last attempt {last}"
    return f"{label} · best {best}"


def _passed(last: str, lab: Lab) -> Optional[int]:
    count, _, total = last.partition("/")
    if total == str(len(lab.steps)) and count.isdigit() and int(count) <= len(lab.steps):
        return int(count)
    return None


def _date(text: str) -> str:
    return datetime.fromisoformat(text).astimezone().strftime("%Y-%m-%d %H:%M")


def _recent(lab: Lab) -> None:
    folder = config.POLY_DIR / "checks" / lab.id
    paths = sorted(folder.glob("*.json"), reverse=True)
    if not paths:
        return
    say(f"\nRecent checks · {len(paths)} total · local time")
    for path in paths[:5]:
        try:
            run = json.loads(path.read_text())
            when = _date(run["started"])
            score = f"{run['passed']}/{run['total']}" if "passed" in run else "—"
            reason = "".join(f" · {run[key]}" for key in ("step", "reason") if run.get(key))
            say(f"  {when}   {score:<7} {run['status']}{reason}")
        except (OSError, KeyError, TypeError, ValueError):
            say(f"  {path.name}   unreadable check record")


def context(lab: Lab, *, details: bool = False, stopped: bool = False) -> None:
    facts = state.facts(config.POLY_DIR)
    last = facts.get(f"attempt-{lab.id}", "")
    passed = _passed(last, lab)
    stamp = facts.get(f"files-{lab.id}")
    changed = bool(stamp and config.PROJECT_ROOT and stamp != state.worktree_stamp(config.PROJECT_ROOT))
    summary = scores(facts, lab.id)
    if started := facts.get(f"started-{lab.id}"):
        summary += f" · {_date(started)}"
    say(summary)
    if changed:
        say("Files changed since the last check began.")
    shown_reads = False
    if details:
        observed = state.check_record(lab, facts.get(f"started-{lab.id}")).get("measurements", {})
        say()
        for index, step in enumerate(lab.steps):
            marker = styled("·", DIM)
            if passed is not None:
                if index < passed:
                    marker = styled("✓", GREEN)
                elif index == passed:
                    marker = styled("✗", RED)
            say(f"  {marker} {index + 1:>2}  {step.title}")
            for measure in measurements.read(observed, step.id):
                say(f"        {measure.text()}")
                if index == passed and measure.unit == "pages/request":
                    shown_reads = True
    if passed is not None and passed < len(lab.steps):
        step = lab.steps[passed]
        say(f"Last failure · step {passed + 1} · {step.title}")
        if details:
            say(f"  {step.goal}")
    elif last and "/" in last and passed is None:
        say("The step count changed since this check.")
    reason = facts.get(f"reason-{lab.id}")
    evidence = facts.get(f"summary-{lab.id}")
    if evidence and not (shown_reads and reason == "read_budget"):
        say(f"  {evidence}")
    if details:
        if source := facts.get(f"test-{lab.id}"):
            say(f"Test   {config.ROOT / source}")
        _recent(lab)
        say()

    lifecycle = facts.get("lifecycle", "started" if last else "created")
    if lab.id != facts.get("lab") or (stopped and not config.PROJECT_ROOT):
        command = f"start {lab.id}"
    elif details and reason == "docker":
        command = "doctor"
    elif stopped or (details and (lifecycle in ("created", "stopped") or reason in ("database", "setup", "dependencies"))):
        command = "start"
    elif details and reason == "service" and not changed:
        command = "app logs" if lab.is_incident else "app url"
    elif passed == len(lab.steps) and not changed:
        following = next((other for other in labs.all_labs() if other.theme == lab.theme and other.number > lab.number), None)
        if lab.is_incident or not following or lab.load_script.is_file():
            command = f"solve {lab.id}"
        else:
            command = f"start {following.id}"
    elif not last and lab.is_incident:
        command = "reproduce"
    else:
        command = "check"
    note(f"Next   {invocation(command)}")


def invocation(command: str) -> str:
    """Preserve the selected working copy when suggesting a command in another directory."""
    target = ""
    if not config.PROJECT_ROOT:
        target = " --legacy"
    elif Path.cwd() != config.PROJECT_ROOT:
        target = f" --project {shlex.quote(str(config.PROJECT_ROOT))}"
    launcher = config.ROOT / "poly"
    cli = "./poly" if Path("poly").resolve() == launcher else shlex.quote(str(launcher))
    return f"{cli} {command}{target}"


def show(name: Optional[str]) -> None:
    lab = state.current_lab(name)
    say(styled(f"{config.PROJECT_ROOT or config.ROOT} · {lab.id}", BOLD))
    context(lab, details=True)
    if not lab.is_incident:
        facts = state.facts(config.POLY_DIR)
        say(f"\n{lab.theme} · contract checks")
        for other in labs.all_labs():
            if other.theme == lab.theme:
                mark = "›" if other.id == facts.get("lab") else " "
                say(f"{mark} {other.path.name:<27} {scores(facts, other.id)}")
