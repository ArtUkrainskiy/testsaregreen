"""poly reproduce | app: work on an incident (the mechanics are in runner/incident.py)"""
from __future__ import annotations

from typing import Optional

from .. import config, docker, engines, incident, services, shell, state
from ..console import note, ok, say
from ..errors import PolyError
from . import infra


@state.exclusive_data()
def reproduce(name: Optional[str]) -> None:
    """People use the app while something goes wrong."""
    lab = incident.require(name)
    docker.require()
    incident.require_services(lab)
    incident.deploy(lab)
    note(lab.description.fields["reproduce"])
    try:
        result = incident.load(lab, "reproduce")
    finally:
        if incident.needs_push(lab):
            infra.heal(services.ALL["push"])
    say(result.out + result.err)
    if not result.ok:
        raise PolyError(f"the load did not finish (exit {result.code})")


@state.exclusive_data()
def restart() -> None:
    lab = incident.require()
    docker.require()
    incident.require_services(lab)
    if incident.is_release(lab):
        incident.build_service(lab)
        note("production from before the release, then your release next to it; nobody uses the app meanwhile")
        problem = incident.roll_out(lab)
        if problem:
            raise PolyError(f"the release did not come up\n{problem}")
        ok(f"the old version runs at {incident.url(1)}, your release at {incident.url(2)}")
        return
    incident.deploy(lab, force=True)


@state.exclusive_data()
def reset() -> None:
    lab = incident.require()
    docker.require()
    incident.require_services(lab)
    incident.deploy(lab, reset=True)


@state.exclusive_data()
def down() -> None:
    incident.require()
    docker.require()
    incident.remove()
    ok("the service is stopped")


def url(copy: int) -> None:
    lab = state.current_lab()
    if copy == 2 and (not lab.is_incident or (not incident.is_release(lab) and incident.copies(lab) < 2)):
        raise PolyError(f"{lab.id} only has one application instance")
    say(incident.url(copy))


def logs(copy: int, follow: bool) -> int:
    incident.require()
    docker.require()
    return shell.attached(["docker", "logs", "--tail", "100", *(["-f"] if follow else []), incident.container(copy)])


def console() -> int:
    lab = incident.require()
    docker.require()
    return shell.attached(engines.postgres().shell_command(incident.database(lab)))


def diff() -> None:
    """What the learner has changed in the service."""
    lab = incident.require()
    folders = [str(incident.given_code(lab)), str(incident.code(lab))]
    ignored = ["__pycache__", ".git", "README.md"]
    if config.PROJECT_ROOT:
        ignored += [".poly", "poly.toml", "poly", "contract", ".gitignore", ".dockerignore"]
    options = [arg for name in ignored for arg in ("-x", name)]
    result = shell.run(["diff", "-ruN", *options, *folders], check=False)
    if result.code > 1:              # 1 means "they differ"
        raise shell.CommandFailed(result)
    say(result.out.replace(f"{config.ROOT}/", "") or "nothing is changed yet")
