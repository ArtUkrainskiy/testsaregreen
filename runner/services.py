"""The services of the polygon (infra/compose.yml): what there is, what runs, start and stop.

One DB, one cache and one queue run at a time; the mocks run side by side."""
from __future__ import annotations

import os
import time
from dataclasses import dataclass
from typing import Iterable, Optional

from . import config, docker, net, shell
from .console import note, ok
from .errors import PolyError

DB, CACHE, QUEUE, MOCK = "db", "cache", "queue", "mock"
KINDS = (DB, CACHE, QUEUE, MOCK)
HEALTHY_WITHIN = 180                 # seconds


@dataclass(frozen=True)
class Service:
    name: str                        # in compose.yml too
    kind: str
    port_variable: str
    default_port: int
    address_format: str              # what the learner's service connects to
    volume_key: Optional[str] = None

    @property
    def volume(self) -> Optional[str]:
        return f"{docker.PROJECT}-{self.volume_key}" if self.volume_key else None

    @property
    def port(self) -> int:
        return config.port_number(self.port_variable, os.environ.get(self.port_variable) or str(self.default_port))

    @property
    def address(self) -> str:
        return self.address_format.format(port=self.port)

    @property
    def base_url(self) -> str:
        """Of a mock: where the runner and the tests control it."""
        return f"http://127.0.0.1:{self.port}"


ALL = {service.name: service for service in (
    Service("postgres", DB, "POLY_PG_PORT", 15432, "postgresql://polygon:polygon@127.0.0.1:{port}/polygon", "pg-data"),
    Service("mysql", DB, "POLY_MYSQL_PORT", 13306, "mysql://polygon:polygon@127.0.0.1:{port}/polygon", "mysql-data"),
    Service("mongo", DB, "POLY_MONGO_PORT", 17017, "mongodb://127.0.0.1:{port}/polygon?directConnection=true", "mongo-data"),
    Service("valkey", CACHE, "POLY_VALKEY_PORT", 16379, "redis://127.0.0.1:{port}"),
    Service("redpanda", QUEUE, "POLY_KAFKA_PORT", 19092, "127.0.0.1:{port}  (Kafka bootstrap server)", "redpanda-data"),
    Service("push", MOCK, "POLY_PUSH_PORT", 18090,
            "http://127.0.0.1:{port}/push  (mock push gateway; log: poly mock logs push)"),
    Service("search", MOCK, "POLY_SEARCH_PORT", 18091,
            "http://127.0.0.1:{port}/docs  (mock search cluster; log: poly mock logs search)"),
)}


def of_kind(kind: str) -> list[Service]:
    return [service for service in ALL.values() if service.kind == kind]


def names(kind: str) -> list[str]:
    return [service.name for service in of_kind(kind)]


def default(kind: str) -> Service:
    """The DB, cache or queue to start when the user has not said which."""
    name = {DB: config.settings.db, CACHE: config.settings.cache, QUEUE: config.settings.queue}[kind]
    if name not in names(kind):
        raise PolyError(f"POLY_{kind.upper()}={name}: there is no such {kind}; choose from {', '.join(names(kind))} (.env)")
    return ALL[name]


# ── what runs ──
def is_running(service: Service) -> bool:
    return service.name in docker.running_services()


def running(kind: str) -> Optional[Service]:
    """The running DB, cache or queue."""
    up = docker.running_services()
    return next((service for service in of_kind(kind) if service.name in up), None)


def need(kind: str) -> Service:
    found = running(kind)
    if not found:
        raise PolyError(f"no {'DB' if kind == DB else kind} is running. Start one: ./poly {kind} up")
    return found


# ── start and stop ──
def require_port(service: Service) -> None:
    if config.PROJECT_ROOT and net.port_busy(service.port) and not is_running(service):
        raise PolyError(f"port {service.port} assigned to {service.name} is already in use. "
                        "Check poly projects and free the port before retrying.")


def start(service: Service, *, address: Optional[str] = None) -> None:
    """Starts a service and waits until it works. Another one of its kind is stopped first."""
    other = running(service.kind) if service.kind != MOCK else None
    if other != service:
        require_port(service)
    if other and other != service:
        note(f"stopping {other.name} (one {service.kind} at a time)")
        stop(other)
    note(f"starting {service.name}")
    start_and_wait(service)
    ok(f"{service.name} is ready: {address or service.address}")


def start_and_wait(service: Service) -> None:
    launch(service)
    wait_healthy(service)


def launch(service: Service) -> None:
    """Starts the container, without waiting until the service works."""
    volume = service.volume if config.PROJECT_ROOT else None
    if volume and volume not in docker.check_volumes() and (config.POLY_DIR / "volumes" / volume).exists():
        raise PolyError(f"missing Docker volume {volume}. Check the Docker context or restore a snapshot. "
                        "Only use poly stop --wipe to discard all this project's remaining volumes and start over.")
    command = docker.compose([service.name], "up", "-d", service.name)
    if shell.attached(command) != 0:      # attached: the first start pulls an image, the user sees the progress
        raise PolyError(f"{service.name} did not start (docker compose says why above)")
    if volume:
        folder = config.POLY_DIR / "volumes"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / volume).touch()


def forget_volume(volume: str) -> None:
    if config.PROJECT_ROOT:
        (config.POLY_DIR / "volumes" / volume).unlink(missing_ok=True)


def stop(service: Service) -> None:
    """Stops the container; it has to be down afterwards, because its data may be copied next."""
    shell.run(docker.compose([service.name], "stop", service.name), what=f"cannot stop {service.name}")
    if is_running(service):
        raise PolyError(f"{service.name} did not stop")


def remove(service: Service) -> None:
    """Stops and removes the container; a volume stays."""
    shell.run(docker.compose([service.name], "rm", "-sf", service.name), what=f"cannot remove {service.name}")


def restart(service: Service) -> None:
    shell.run(["docker", "restart", "-t", "1", docker.container_of(service.name)], what=f"cannot restart {service.name}")
    wait_healthy(service)


def wait_healthy(service: Service) -> None:
    container = docker.container_of(service.name)
    note(f"waiting until {service.name} is ready...")
    deadline = time.monotonic() + HEALTHY_WITHIN
    while time.monotonic() < deadline:
        if health(container) == "healthy":
            return
        time.sleep(1)
    raise PolyError(f"{service.name} did not become healthy in {HEALTHY_WITHIN} s. Check: docker logs {container}")


def health(container: str) -> str:
    return shell.run(["docker", "inspect", "-f", "{{.State.Health.Status}}", container], check=False).out.strip()


def stop_all(wipe: bool) -> None:
    if wipe and config.PROJECT_ROOT:
        docker.check_volumes()
    arguments = ["down", *(["-v"] if wipe else []), "--remove-orphans"]
    if shell.attached(docker.compose(["*"], *arguments)) != 0:     # every profile, the monitoring too
        raise PolyError("docker compose could not stop everything (see above)")
    if wipe and config.PROJECT_ROOT:
        for service in ALL.values():
            if service.volume:
                forget_volume(service.volume)


def images(services: Iterable[Service]) -> list[str]:
    """The images that the compose file names for these services."""
    found = []
    for service in services:
        found += shell.run(docker.compose([service.name], "config", "--images", service.name)).out.split()
    return list(dict.fromkeys(found))
