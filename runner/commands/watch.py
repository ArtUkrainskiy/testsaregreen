"""poly watch: runs `check` again when the service restarts or the code changes"""
from __future__ import annotations

import os
import select
import sys
import time
from contextlib import contextmanager
from typing import Iterator, Optional

from .. import config, net, state
from ..console import DIM, error, say, styled
from ..errors import PolyError
from ..labs import Lab
from . import check

CLEAR = "\033[2J\033[H"


def watch(name: Optional[str]) -> None:
    lab = state.current_lab(name)
    initial = state.recall("lab")
    was_up, last_stamp = False, None
    with _single_keys():
        while True:
            if state.recall("lab") != initial:
                say("The active stage changed. Run poly watch again to follow it.")
                return
            up = net.port_busy(config.settings.app_port)
            restarted = up and not was_up
            stopped = was_up and not up
            stamp = state.worktree_stamp(config.settings.solutions) if up or lab.is_incident else ""
            if restarted or stopped or stamp != last_stamp:
                if up:
                    time.sleep(1)                # a service that has just started, an editor that is still saving
                last_stamp = stamp
                _check(lab)
            was_up = up
            key = _key(timeout=1)
            if key == "q":
                say()
                return
            if key == "r":
                last_stamp = None


def _check(lab: Lab) -> None:
    if sys.stdout.isatty():
        print(CLEAR, end="")
    try:
        check.check(lab.id)
    except PolyError as e:           # Docker is down, the service does not build: the next change may repair it
        error(str(e))
    folder = str(config.settings.solutions)
    keys = "[r] re-run  [q] quit"
    say(styled(f"\n{time.strftime('%H:%M:%S')} · watching {folder}/ and {config.settings.app_url} · {keys}", DIM))


# ── the keyboard ──
@contextmanager
def _single_keys() -> Iterator[None]:
    """Keys arrive at once, without Enter. The terminal is put back at the end."""
    if not sys.stdin.isatty():
        yield
        return
    import termios                   # not on Windows; the runner does not run there either (WSL2 does)
    import tty
    before = termios.tcgetattr(sys.stdin)
    tty.setcbreak(sys.stdin)
    try:
        yield
    finally:
        termios.tcsetattr(sys.stdin, termios.TCSADRAIN, before)


def _key(timeout: float) -> str:
    if not sys.stdin.isatty():
        time.sleep(timeout)
        return ""
    ready, _, _ = select.select([sys.stdin], [], [], timeout)
    return os.read(sys.stdin.fileno(), 1).decode(errors="replace").lower() if ready else ""
