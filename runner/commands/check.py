"""poly check | test | seed: the tests of a lab against the learner's service"""
from __future__ import annotations

import re
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Iterator, Optional, Sequence

from .. import config, docker, incident, labs, measurements, net, services, shell, state, testing
from ..console import BOLD, DIM, GREEN, RED, YELLOW, note, ok, say, styled, warn
from ..errors import PolyError
from ..feedback import Issue
from ..labs import Lab, Step
from . import infra
from .progress import invocation, scores


@dataclass(frozen=True)
class Progress:
    passed: int                      # steps
    problem: Optional[str] = None    # raw diagnostic for -v or unrecognized failures
    issue: Optional[Issue] = None
    measures: dict[str, tuple[measurements.Measure, ...]] = field(default_factory=dict)


# ── poly check ──
@state.exclusive_data()
def check(name: Optional[str], verbose: bool = False, everything: bool = False) -> int:
    lab = state.current_lab(name)
    if everything:
        return _check_all(lab, verbose)
    return 0 if check_lab(lab, verbose) else 1


def _check_all(last: Lab, verbose: bool) -> int:
    """The labs share one service: every lab of the theme up to this one."""
    if last.is_incident:
        raise PolyError("every incident has a service of its own: ./poly check without --all")
    try:
        docker.require()
    except PolyError:
        with state.attempt(last) as result:
            result.update({"reason": "docker", "summary": "Docker is unavailable. No tests ran in this series."})
            raise
    needed = {name for lab in last.up_to_here() for name in lab.requires}         # `poly start` has started what the last one needs
    for mock in services.of_kind(services.MOCK):
        if mock.name in needed and not services.is_running(mock):
            services.start(mock)
    for kind in (services.CACHE, services.QUEUE):
        if kind in needed and not services.running(kind):
            warn(f"a lab before this one asks for a {kind} and none is running: if your service uses it, ./poly {kind} up")
    for lab in last.up_to_here():
        if not check_lab(lab, verbose):
            return 1
        say()
    ok(f"every lab up to {last.id} is green")
    return 0


@contextmanager
def _prepared(lab: Lab) -> Iterator[None]:
    """Both entry points must test the current code, even when a previous incident is still running."""
    if lab.is_incident:
        incident.require_services(lab)
        incident.deploy(lab)
    modes = [mock for mock in services.of_kind(services.MOCK)
             if mock.name in lab.requires and services.is_running(mock)
             and any("PUT {{" + mock.name + "}}/_mock/mode" in file.read_text() for file in lab.tests.rglob("*.hurl"))]
    try:
        yield
    finally:
        for mock in modes:
            infra.heal(mock)


def check_lab(lab: Lab, verbose: bool) -> bool:
    """Runs the steps up to the first red one, and records the best result per lab."""
    previous = state.recall(f"started-{lab.id}")
    with state.attempt(lab) as result:
        phase = "docker"
        try:
            docker.require()
            phase = "setup"
            with _prepared(lab):
                phase = "check"
                engine = services.running(services.DB)
                title = lab.description.fields.get("title", "")
                say(f"{styled(lab.id, BOLD)} {title} · db {engine.name if engine else 'not running'} · service {config.settings.app_url}\n")
                progress = _walk(lab, engine, verbose)
                if engine and progress.measures:
                    result["measurements"] = measurements.record(lab, engine.name, progress.measures, previous)
        except incident.MissingServices as exc:
            progress = Progress(0, exc.summary, Issue("dependencies", exc.summary, action=f"start {lab.id}"))
        except PolyError as exc:
            if phase == "docker":
                result.update({"reason": "docker", "summary": "Docker is unavailable. No tests ran."})
            elif isinstance(exc, shell.CommandFailed) and list(exc.result.command[:2]) == ["docker", "build"]:
                result.update({"reason": "build", "summary": "Build failed before checks. See app-build.log in the project state directory."})
            elif phase == "setup":
                result.update({"reason": "setup", "summary": "The environment was not ready. No tests ran."})
            else:
                result.update({"reason": "runner", "summary": "Check stopped before a result was available. See log/poly.log."})
            raise
        result["passed"] = progress.passed
        if progress.issue:
            result.update({"reason": progress.issue.kind, "summary": progress.issue.summary, "test": progress.issue.test})
            if not progress.passed and progress.issue.kind in ("database", "service", "dependencies"):
                result["blocked"] = True
    if "measurements" in result:
        say()
        for step in lab.steps:
            for measure in measurements.read(result["measurements"], step.id):
                say(f"  {step.id} · {measure.text()}")
    if result.get("blocked"):
        say(styled("Checks not started", YELLOW))
    elif config.PROJECT_ROOT:
        say("\n" + scores(state.facts(config.POLY_DIR), lab.id))
    if progress.problem is not None:
        _explain(lab, progress, verbose, result.get("blocked", False))
        return False
    _congratulate(lab)
    return True


def _walk(lab: Lab, engine: Optional[services.Service], verbose: bool) -> Progress:
    run_id = testing.new_run_id()
    options = ["--error-format", "long", "--very-verbose"] if verbose else ["--error-format", "short"]
    options.append("--json")
    observed: dict[str, tuple[measurements.Measure, ...]] = {}
    progress = Progress(0)
    for number, step in enumerate(lab.steps, 1):
        label = f"{number} {step.id:<10} {step.title:<26}"
        if progress.problem is not None:
            say(f"  {styled(f'· {label.rstrip()}', DIM)}")
            continue
        issue = _obstacle(lab, engine)
        if issue and number == 1:
            return Progress(0, issue.summary, issue)
        problem = issue.summary if issue else _load_fixtures(lab, step)
        if problem is None:
            outcome = testing.run_step(lab, step, run_id, options)
            if outcome.measures:
                observed[step.id] = outcome.measures
            if outcome.passed:
                say(f"  {styled('✓', GREEN)} {label} {styled(f'{outcome.requests} req', DIM)}")
                progress = Progress(number, measures=observed)
                continue
            problem = outcome.output.strip() if verbose else readable(outcome.output)
            issue = outcome.issue or Issue("scenario", f"Scenario failed at {step.title}.")
        elif not issue:
            issue = Issue("fixtures", "Could not load " + ", ".join(step.seed), action=f"seed {lab.id} {' '.join(step.seed)}")
        say(f"  {styled('✗', RED)} {label} {styled('← you are here', YELLOW)}")
        progress = Progress(number - 1, problem, issue, observed)
    return progress


def _obstacle(lab: Lab, engine: Optional[services.Service]) -> Optional[Issue]:
    start = "start" if config.PROJECT_ROOT and state.recall("lab") == lab.id else f"start {lab.id}"
    if not engine:
        return Issue("database", "no DB is running.", action=start)
    if not net.port_busy(config.settings.app_port):
        message = f"nothing listens on {config.settings.app_url}."
        if not lab.is_incident:
            return Issue("service", message + " Start your service there and make GET /health return 200.", action="app url")
        return Issue("service", message, action="app logs")
    return None


def _load_fixtures(lab: Lab, step: Step) -> Optional[str]:
    """Loads the reference data the step relies on. Returns the problem, if there is one."""
    if not step.seed:
        return None
    result = shell.run(testing.seed_command(lab, step.seed), check=False)
    if result.ok:
        return None
    lines = (result.out + result.err).splitlines()
    refused = [line for line in lines if "✗" in line]
    other = [line for line in lines if "✗" not in line and not line.startswith("seed: ")]
    return "\n".join([f"loading fixtures ({', '.join(step.seed)}) through your API failed:", *refused[:3],
                      f"{len(refused)} request(s) failed; the tests of this step rely on this data.", *(other or lines[-1:])[:5]])


def readable(output: str) -> str:
    """The errors of hurl without its summary."""
    output = re.split(r"^Failure \S+\.hurl", output, maxsplit=1, flags=re.MULTILINE)[0]
    noise = re.compile(r"Success \S+\.hurl|-{20,}$|(Executed files|Succeeded files|Failed files|Duration): ")
    return "\n".join(line for line in output.splitlines() if not noise.match(line)).strip("\n")


def _explain(lab: Lab, progress: Progress, verbose: bool, blocked: bool) -> None:
    step = lab.steps[progress.passed]
    issue = progress.issue
    if not blocked:
        say(f"Step {progress.passed + 1} · {styled(step.title, BOLD)}")
        say(f"Goal   {step.goal}\n")
    if issue and issue.detail:
        say(issue.detail)
    if verbose or not issue or not issue.detail:
        say(progress.problem or "No diagnostic from the test tool.")
    if not verbose and issue and issue.kind == "read_budget":
        say("  Compare statement costs in pg_stat_statements. Sort by shared_blks_hit + shared_blks_read.")
    if issue and issue.action:
        label = "Inspect" if issue.action.startswith("app ") else "Next"
        note(f"{label}   {invocation(issue.action)}")
    if not verbose and not blocked and (not issue or not issue.action):
        command = "check -v" if state.recall("lab") == lab.id else f"check {lab.id} -v"
        say(styled(f"Rerun with details   {invocation(command)}", DIM))


def _congratulate(lab: Lab) -> None:
    if lab.is_incident:
        ok(f"all {len(lab.steps)} steps are green: the incident is closed. What else could be done: ./poly solve {lab.id}")
        return
    ok(f"all {len(lab.steps)} steps are green: stage 1 of {lab.id} is done. Walkthrough: ./poly solve {lab.id}")
    if lab.load_script.exists():
        note(f"then stage 2, volume and load: {config.short(lab.path)}/README.md")


# ── poly test, poly seed ──
@state.exclusive_data()
def seed(name: str, files: Sequence[str] = ()) -> int:
    lab = labs.find(name)
    docker.require()
    net.require_app()
    return shell.attached(testing.seed_command(lab, files))


@state.exclusive_data()
def test(name: str, stage: int = 1, with_seed: bool = True, verbose: bool = False) -> int:
    """All the tests of a stage, with full errors and without steps."""
    lab = labs.find(name)
    folder = lab.path / "tests" / f"stage{stage}"
    if not folder.is_dir():
        raise PolyError(f"stage {stage} of {lab.id} has no tests")
    docker.require()
    with _prepared(lab):
        return _run_tests(lab, stage, with_seed, verbose)


def _run_tests(lab: Lab, stage: int, with_seed: bool, verbose: bool) -> int:
    net.require_app()
    if with_seed and shell.attached(testing.seed_command(lab)) != 0:
        raise PolyError("the reference data could not be loaded — the tests would be meaningless")
    run_id = testing.new_run_id()
    options = ["--color", "--error-format", "long", *(["--very-verbose"] if verbose else [])]
    if stage == 1:                   # its steps may hold races: the order of lab.yaml
        note(f"stage 1: {len(lab.steps)} steps, app {config.settings.app_url}, run={run_id}")
        outcomes: Iterator[testing.Outcome] = (testing.run_step(lab, step, run_id, options) for step in lab.steps)
    else:
        files = sorted((lab.path / "tests" / f"stage{stage}").glob("*.hurl"))
        note(f"stage {stage}: {len(files)} files, app {config.settings.app_url}, run={run_id}")
        testing.mark_touched(files)
        outcomes = iter([testing.run_hurl(files, run_id, options)])
    requests = 0
    for outcome in outcomes:
        say(outcome.output)
        requests += outcome.requests
        if not outcome.passed:
            return 1
    ok(f"stage {stage} of {lab.id} passed: {requests} requests")
    return 0
