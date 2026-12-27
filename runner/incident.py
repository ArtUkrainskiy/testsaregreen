"""An incident: a lab that comes with a service to repair.

`./poly start` creates a separate working copy of the service. The runner builds it and runs it in a container of its own, so that it can
kill it, with a database of its own next to `polygon`. Some incidents run two copies, to show what a lock in the process is worth.

In the incident of a release the learner's code is the next version: copy 1 is the one in production, which nobody can change any
more, copy 2 is the learner's. See the last section."""
from __future__ import annotations

import json
import os
import shlex
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional
from urllib.parse import quote
from uuid import UUID

from . import config, docker, engines, k6, net, services, shell, state
from .console import note, ok, say
from .errors import PolyError
from .labs import Lab

MAX_COPIES = 2
START_WITHIN = 300                   # seconds: the first start fills the database
LOAD_LIMIT = 120


# ── what lab.yaml says ──
def app_image(production: bool = False) -> str:
    return f"{docker.PROJECT}-app" + ("-production" if production else "")


def analyst() -> str:
    return f"{docker.PROJECT}-analyst"


def database(lab: Lab) -> str:
    return lab.description.fields["database"]


def copies(lab: Lab) -> int:
    return int(lab.description.fields.get("copies", "1"))


def given_code(lab: Lab) -> Path:
    return lab.path / lab.description.fields["service"]


def is_release(lab: Lab) -> bool:
    return "production" in lab.description.fields


def needs_push(lab: Lab) -> bool:
    return "push" in lab.requires


# ── the code and the containers ──
def code(lab: Lab) -> Path:
    """The learner's copy of the service."""
    return config.PROJECT_ROOT or config.settings.solutions / lab.id


def container(copy: int) -> str:
    return f"{docker.PROJECT}-app-{copy}"


def port(copy: int) -> int:
    s = config.settings
    return s.app_port if copy == 1 else config.port_number("POLY_APP2_PORT", s.second_app_port)


def url(copy: int) -> str:
    return config.settings.app_url if copy == 1 else f"http://localhost:{port(copy)}"


def is_running(copy: int = 1) -> bool:
    return docker.is_up(container(copy))


def remove() -> None:
    """Removes the containers; nothing happens if there are none."""
    shell.run(["docker", "rm", "-f", *(container(copy) for copy in range(1, MAX_COPIES + 1)), analyst()], check=False)


def require(text: Optional[str] = None) -> Lab:
    lab = state.current_lab(text)
    if not lab.is_incident:
        raise PolyError(f"{lab.id} has no ready-made service. The incidents: ./poly labs")
    return lab


class MissingServices(PolyError):
    def __init__(self, lab: Lab, missing: list[str]):
        self.summary = f"Missing services for {lab.id} · {', '.join(missing)}"
        super().__init__(f"{self.summary}. Start the incident first with ./poly start {lab.id}")


def require_services(lab: Lab) -> None:
    up = docker.running_services()
    required = [lab.description.fields["engine"]]
    required.extend(s.name for s in services.of_kind(services.MOCK) if s.name in lab.requires)
    if missing := [name for name in required if name not in up]:
        raise MissingServices(lab, missing)


def _working_readme(lab: Lab) -> str:
    """Keep the ticket in tracks/ as the source, with links relative to the learner's copy."""
    folder = code(lab).resolve()
    root = quote(os.path.relpath(config.ROOT, folder))
    ticket = (lab.path / "README.md").read_text()
    ticket = ticket.replace("](contract/", f"]({root}/tracks/{lab.id}/contract/")
    ticket = ticket.replace(f"]({lab.description.fields['service']}/", "](")
    ticket = ticket.replace(f"solutions/{lab.id}", shlex.quote(os.path.relpath(folder, config.ROOT)))
    setup = (
        f"Run `./poly` commands from the [project root]({root}/). Edit the service in this folder.\n\n"
        f"**PostgreSQL (DBeaver)** · Host `127.0.0.1` · Port `{services.ALL['postgres'].port}` · "
        f"Database `{database(lab)}` · Username `polygon` · Password `polygon`.\n"
        "Use `./poly app shell` to open the same database in psql."
    )
    return ticket.replace("## What to do\n", f"## What to do\n\n{setup}\n", 1)


def copy_code(lab: Lab) -> None:
    if config.PROJECT_ROOT:
        return  # a user-owned repository, materialised just once by projects.create
    folder = code(lab)
    if not folder.exists():
        shutil.copytree(given_code(lab), folder)
        ok(f"the service's code is yours now: {config.short(folder)}")
    # Older copies have no ticket. Leave any notes the learner has made in place.
    readme = folder / "README.md"
    if not readme.exists():
        text = _working_readme(lab)
        with readme.open("x") as file:
            file.write(text)


def build_service(lab: Lab) -> str:
    folder = code(lab)
    if not (folder / "Dockerfile").exists():
        raise PolyError(f"no service in {config.short(folder)}: ./poly start {lab.id}")
    return _build(folder)


def deploy(lab: Lab, force: bool = False, *, reset: bool = False) -> None:
    """Builds the service and (re)starts it, if the code has changed or it does not run."""
    image = build_service(lab)
    if reset:
        reset_database(lab)
        note("the incident database was reset (your code is kept)")
    if is_release(lab):
        _deploy_production(lab)
        return
    if (not force and all(is_running(copy) and _image_of(container(copy)) == image for copy in range(1, copies(lab) + 1))
            and (not config.PROJECT_ROOT or database(lab) in engines.postgres().databases("incident%"))):
        return
    remove()
    _require_port()
    if needs_push(lab):
        services.restart(services.ALL["push"])       # the gateway forgets the pushes of the version before
    postgres = engines.postgres()
    if database(lab) not in postgres.databases("incident%"):
        postgres.create(database(lab))               # the migrations of the service fill it
    for copy in range(1, copies(lab) + 1):
        _start(lab, copy)
    for copy in range(1, copies(lab) + 1):
        if not _wait(copy):
            say(_log_tail(copy))
            raise PolyError(f"the service does not answer at {url(copy)}/health (its log is above; all of it: ./poly app logs)")
    if copies(lab) > 1:
        note(f"it runs in {copies(lab)} copies, the second one: {url(2)}")
    ok(f"the service is running: {url(1)}  (code: {config.short(code(lab))})")


def _require_port() -> None:
    if net.port_busy(port(1)):
        raise PolyError(f"port {port(1)} is taken by another process (your service of another lab?): stop it, "
                        "the incident's service runs there")


def _build(folder: Path, image: str = "") -> str:
    """The id of the image. The output of the build is kept in .poly/app-build.log."""
    image = image or app_image()
    result = shell.run(["docker", "build", "-t", image, str(folder)], check=False)
    log_file = config.POLY_DIR / "app-build.log"
    state.write_whole(log_file, result.out + result.err)
    if not result.ok:
        raise shell.CommandFailed(result, f"the service does not build ({config.short(log_file)})", lines=20)
    return shell.run(["docker", "image", "inspect", "-f", "{{.Id}}", image]).out.strip()


def _image_of(name: str) -> str:
    return shell.run(["docker", "inspect", "-f", "{{.Image}}", name]).out.strip()


def _start(lab: Lab, copy: int, image: str = "", data: Optional[str] = None, restarts: int = 0) -> None:
    """data: another database than the incident's; restarts: how often Docker starts it again after it has failed."""
    shell.run([
        "docker", "run", "-d", "--init", "--name", container(copy),
        "--label", f"com.docker.compose.project={docker.PROJECT}", "--label", "com.docker.compose.service=app",
        "--network", f"{docker.PROJECT}_default", "-p", f"127.0.0.1:{port(copy)}:8080",
        "--cpus", "1", "--memory", "256m", "--memory-swap", "256m",
        "-e", f"DATABASE_URL=postgresql://polygon:polygon@postgres:5432/{data or database(lab)}", "-e", "PUSH_URL=http://push:8090/push",
        # for an OpenTelemetry SDK, should the learner add one (./poly monitor up --telemetry)
        "-e", "OTEL_EXPORTER_OTLP_ENDPOINT=http://collector:4318", "-e", "OTEL_EXPORTER_OTLP_PROTOCOL=http/protobuf",
        "-e", f"OTEL_SERVICE_NAME=tag-{copy}",
        *(["--restart", f"on-failure:{restarts}"] if restarts else []),
        image or app_image()], what="the service does not start")


def _wait(copy: int, within: int = START_WITHIN) -> bool:
    """Until it answers; False if it has died or is too slow."""
    deadline = time.monotonic() + within
    while time.monotonic() < deadline:
        if net.healthy(url(copy), timeout=2):
            return True
        if not docker.is_up(container(copy)):
            return False
        time.sleep(0.5)
    return False


def _log_tail(copy: int) -> str:
    result = shell.run(["docker", "logs", "--tail", "15", container(copy)], check=False)
    return "\n".join(f"  {line}" for line in (result.out + result.err).splitlines())


def reset_database(lab: Lab) -> None:
    remove()
    engines.postgres().drop(database(lab))
    if is_release(lab):
        engines.postgres().drop(_before(lab))


# ── what the tests do to it ──
def crash() -> str:
    """SIGKILL, as the OOM killer would do it, and a new start. Returns what went wrong, or nothing."""
    if not is_running():
        return "the service does not run in the runner's container: nothing to kill (./poly app restart)\n"
    shell.run(["docker", "kill", "-s", "KILL", container(1)])
    time.sleep(1)
    shell.run(["docker", "start", container(1)])
    return "" if _wait(1) else f"{_log_tail(1)}\nthe service did not come back after a kill\n"


def load(lab: Lab, mode: str) -> shell.Result:
    """load/incident.js in a capped k6. mode: reproduce (shows the problem) or check (passes or fails)."""
    k6.require_idle()
    if is_release(lab):
        return _load_during_release(lab, mode)
    push = services.ALL["push"]
    env = {"MODE": mode, "BASE_URL": docker.container_url(url(1)), "BASE2_URL": docker.container_url(url(2)),
           "PUSH_BASE": docker.container_url(push.base_url)}
    try:
        return shell.run(
            k6.command("run", "--quiet", "--log-output=none", "/load/incident.js", mounts={"/load:ro": lab.path / "load"}, env=env),
            check=False, timeout=LOAD_LIMIT)
    finally:
        k6.remove()


# ── a release: two versions of the service on one database ──
REPORT_STARTS, RELEASE_STARTS = 5, 8        # seconds after the load
REPORT_TAKES = 20
RELEASE_WITHIN = 120                        # seconds after the load has ended
RELEASE_RESTARTS = 10                       # a version that gives up is started again, as an orchestrator does it


def _before(lab: Lab) -> str:
    """The database as it was before the release. Filling it takes a while, a copy of it a few seconds."""
    return f"{database(lab)}_before"


def _deploy_production(lab: Lab) -> None:
    """The version that people use, without the learner's release."""
    image = _build(lab.path / lab.description.fields["production"], app_image(production=True))
    databases = engines.postgres().databases("incident%")
    if database(lab) in databases and _before(lab) in databases:
        if is_running(1) and _image_of(container(1)) == image:
            return
        # Resuming a project is independent of a rollout, which explicitly requests a fresh copy.
        remove()
        _require_port()
        _start(lab, 1, image=app_image(production=True))
        _require_answer(1)
    else:
        _back_to_production(lab)
    ok(f"production is running: {url(1)}  (your release: {config.short(code(lab))}, roll it out with ./poly reproduce)")


def _back_to_production(lab: Lab) -> None:
    """The database from before the release, and only the old version on it."""
    postgres = engines.postgres()
    remove()
    _require_port()
    if _before(lab) not in postgres.databases("incident%"):
        _fill(lab)
    postgres.drop(database(lab))
    postgres.copy(_before(lab), database(lab))
    _start(lab, 1, app_image(production=True))
    _require_answer(1)


def _fill(lab: Lab) -> None:
    """The migrations of the old version fill the database. It gets its name at the end: one that has it is complete."""
    note("filling the database, about half a minute")
    postgres, unfinished = engines.postgres(), f"{database(lab)}_unfinished"
    postgres.drop(unfinished)
    postgres.create(unfinished)
    _start(lab, 1, app_image(production=True), data=unfinished)
    _require_answer(1)
    remove()
    postgres.psql("VACUUM ANALYZE", unfinished)      # or autovacuum does it later, in the middle of somebody's measurement
    postgres.rename(unfinished, _before(lab))


def _require_answer(copy: int) -> None:
    if not _wait(copy):
        say(_log_tail(copy))
        raise PolyError(f"the service does not answer at {url(copy)}/health (its log is above; all of it: ./poly app logs)")


def roll_out(lab: Lab) -> str:
    """The release on a quiet night: nobody uses the app. Returns what went wrong, or nothing."""
    _back_to_production(lab)
    _start(lab, 2, restarts=RELEASE_RESTARTS)
    return "" if _wait(2, RELEASE_WITHIN) else _release_is_down()


def _release_is_down() -> str:
    return f"{_log_tail(2)}\nthe new version does not answer at {url(2)}/health (its log is above; all of it: ./poly app logs 2)\n"


def _load_during_release(lab: Lab, mode: str) -> shell.Result:
    """People use the app, the analysts run their report, and the new version starts next to the old one."""
    _back_to_production(lab)
    tell = note if mode == "reproduce" else lambda _: None
    env = {"MODE": mode, "BASE_URL": docker.container_url(url(1)), "BASE2_URL": docker.container_url(url(2))}
    command = k6.command("run", "--quiet", "--log-output=none", "--console-output=/dev/stdout", "--log-format=raw",
                         "/load/incident.js", mounts={"/load:ro": lab.path / "load"}, env=env,
                         detached=True)
    try:
        shell.run(command)
        time.sleep(REPORT_STARTS)
        tell(f"after {REPORT_STARTS} s: the analysts start their report, one transaction of {REPORT_TAKES} s that only reads")
        shell.run(_report(lab))
        time.sleep(RELEASE_STARTS - REPORT_STARTS)
        tell(f"after {RELEASE_STARTS} s: your release starts next to the old version and migrates the database")
        _start(lab, 2, restarts=RELEASE_RESTARTS)
        code = int(shell.run(["docker", "wait", k6.container()], timeout=LOAD_LIMIT).out)
        lines = shell.run(["docker", "logs", k6.container()]).out.splitlines(keepends=True)
        writes = [line for line in lines if line.startswith("activity ")]
        out = "".join(line for line in lines if not line.startswith("activity "))
        problems = _report_problem() + ("" if _wait(2, RELEASE_WITHIN) else _release_is_down())
        if not problems and not code:
            problems = _check_activity(writes)
    finally:
        k6.remove()
        shell.run(["docker", "rm", "-f", analyst()], check=False)
    if mode == "check" and problems:
        code = code or 1
    return shell.Result(command, code, out, problems)


@dataclass
class _Activity:
    published: Optional[datetime] = None
    comments: dict[str, datetime] = field(default_factory=dict)
    authors: dict[str, str] = field(default_factory=dict)


def _journal(writes: list[str]) -> dict[str, _Activity]:
    posts: dict[str, _Activity] = {}
    count = None
    ids: set[str] = set()
    published, pairs = set(), set()
    for line in writes:
        if line.startswith("activity count "):
            if count is not None:
                raise ValueError("duplicate write count")
            count = int(line.split()[2])
            continue
        _, kind, post, entity, stamp, version, *author = line.split()
        if len(author) > 1:
            raise ValueError("invalid write author")
        post, entity = str(UUID(post)), str(UUID(entity))
        if entity in ids or version not in ("2.3", "2.4"):
            raise ValueError(f"duplicate ID or unknown version for {entity}")
        ids.add(entity)
        record = posts.setdefault(post, _Activity())
        if author:
            record.authors[entity] = author[0]
        at = net.timestamp(stamp)
        if kind == "publish" and entity == post:
            record.published = at
            if version == "2.3":
                published.add(post)
        elif kind in ("comment", "pair"):
            record.comments[entity] = at
            if kind == "pair" and version == "2.3":
                pairs.add(post)
        else:
            raise ValueError("invalid write kind or post ID")
    if not pairs.intersection(published):
        raise ValueError("no post and subsequent comment through 2.3 could be verified during the release")
    if count != len(ids):
        raise ValueError(f"incomplete activity log, got {len(ids)} records for {count} acknowledged writes")
    return posts


def _inspect_version(post: str, record: _Activity, copy: int) -> str:
    target = f"{url(copy)}/posts/{post}"
    try:
        actual = json.loads(net.request("GET", target, timeout=1))
        if str(UUID(actual["id"])) != post:
            return "wrong post ID"
        created = net.timestamp(actual["created_at"])
        if record.published is not None:
            if created != record.published or actual["text"] != "a new post":
                return "wrong publication time or text"
            if post in record.authors and actual["author"] != record.authors[post]:
                return "wrong post author"
        latest = max(record.comments.values(), default=created)
        if copy == 2 and net.timestamp(actual["last_activity_at"]) != latest:
            return f"wrong last_activity_at, expected {latest.isoformat()}"
        if record.comments:
            comments = json.loads(net.request("GET", target + "/comments", timeout=1))["items"]
            found = {str(UUID(c["id"])): c for c in comments}
            if len(found) != len(comments):
                return "duplicate comment ID"
            for key, stamp in record.comments.items():
                if key not in found:
                    if len(comments) >= 1000:
                        return f"cannot verify comment {key} beyond the 1,000-item API limit"
                    return f"missing comment {key}"
                comment = found[key]
                if net.timestamp(comment["created_at"]) != stamp:
                    return f"wrong created_at for comment {key}"
                if comment["text"] != "nice":
                    return f"wrong text for comment {key}"
                if key in record.authors and comment["author"] != record.authors[key]:
                    return f"wrong author for comment {key}"
            if record.published is not None and len(found) != len(record.comments):
                return "unexpected comments on new post"
            if net.timestamp(comments[-1]["created_at"]) != latest:
                return "the last comment does not match last_activity_at"
        # Only posts created by this run have a known initial count of zero.
        count = actual["comment_count"]
        if type(count) is not int or count < len(record.comments):
            return "wrong comment_count"
        if record.published is not None and count != len(record.comments):
            return "wrong comment_count on new post"
    except OSError as exc:
        return f"could not read the API ({exc})"
    except (ValueError, TypeError, AttributeError, KeyError, IndexError):
        return "invalid post or comments response"
    return ""


def _inspect_post(item: tuple[str, _Activity]) -> tuple[str, str]:
    post, record = item
    for copy, version in ((2, "2.4"), (1, "2.3")):
        problem = _inspect_version(post, record, copy)
        if problem:
            return version, problem
    return "", ""


def _check_activity(writes: list[str]) -> str:
    """Allow five seconds for convergence. Always finish the first pass, even on a slow test host."""
    try:
        pending = _journal(writes)
    except ValueError as exc:
        return f"cannot verify writes during the release: {exc}\n"
    deadline = time.monotonic() + 5
    with ThreadPoolExecutor(max_workers=8) as pool:
        while True:
            results = pool.map(_inspect_post, pending.items())
            problems = {post: pair for post, pair in zip(pending, results) if pair[1]}
            if not problems:
                return ""
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                post = next(iter(problems))
                version, detail = problems[post]
                return f"{version}: {len(problems)} posts failed verification, e.g. /posts/{post}: {detail}\n"
            pending = {post: pending[post] for post in problems}
            time.sleep(min(0.2, remaining))


def _report(lab: Lab) -> list[str]:
    """Repeatable read: all the numbers of a report are from the same moment."""
    first = "BEGIN ISOLATION LEVEL REPEATABLE READ; SELECT count(*) FROM posts;"
    script = f"(echo '{first}'; sleep {REPORT_TAKES}; echo 'SELECT count(*) FROM comments; COMMIT;') | psql -v ON_ERROR_STOP=1 $DATABASE_URL"
    return ["docker", "run", "-d", "--init", "--name", analyst(), "--network", f"{docker.PROJECT}_default", "--memory", "64m",
            "-e", f"DATABASE_URL=postgresql://polygon:polygon@postgres:5432/{database(lab)}?application_name=analytics",
            services.images([services.ALL["postgres"]])[0], "sh", "-c", script]


def _report_problem() -> str:
    if shell.run(["docker", "wait", analyst()], timeout=LOAD_LIMIT).out.strip() == "0":
        return ""
    return "the report of the analysts was cut off: " + shell.run(["docker", "logs", analyst()], check=False).err.strip() + "\n"
