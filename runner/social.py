"""Timing checks shared by the Social labs' HTTP scenarios and the runner."""
from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Optional

from . import config, net
from .measurements import Measure

FOLLOWERS = 60
FEED_TIMEOUT = 5
VISIBILITY_TIMEOUT = 2
PUSH_TIMEOUT = 5


def fanout(run_id: str, measures: Optional[list[Measure]] = None) -> tuple[int, str]:
    """The followers from 15-fanout.hurl all have the same five seconds, starting at publication."""
    prefix = f"fo{run_id}_"
    host = config.settings.app_url
    body = {"text": "hello everyone", "media": [{"kind": "photo", "url": "https://cdn.example.com/p.jpg", "width": 1080, "height": 1080}]}
    try:
        answer = net.request("POST", f"{host}/users/{prefix}celeb/posts", json.dumps(body), status=201)
        published = time.monotonic()
        deadline = published + FEED_TIMEOUT
        post = json.loads(answer)["id"]
        if not isinstance(post, str) or not post:
            raise ValueError("missing post id")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return 1, f"cannot publish the celebrity post: {exc}\n"

    def read(viewer: str) -> tuple[int, Optional[float]]:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return 0, None
        try:
            response = net.request("GET", f"{host}/feed?limit=1", viewer=viewer, timeout=min(remaining, 1), status=200)
            arrived = json.loads(response)["items"][0]["id"] == post
            seen = time.monotonic()
            return 1, seen if arrived and seen <= deadline else None
        except (OSError, ValueError, KeyError, TypeError, IndexError):
            return 1, None

    pending = [f"{prefix}u{i:02d}" for i in range(1, FOLLOWERS + 1)]
    requests = 1
    last_seen = published
    with ThreadPoolExecutor(max_workers=10) as pool:
        while pending and time.monotonic() < deadline:
            results = list(pool.map(read, pending))
            requests += sum(count for count, _ in results)
            for _, seen in results:
                if seen is not None:
                    last_seen = max(last_seen, seen)
            pending = [viewer for viewer, (_, seen) in zip(pending, results) if seen is None]
            if pending:
                time.sleep(max(0, min(0.1, deadline - time.monotonic())))
    if measures is not None:
        measures.append(Measure(f"Feeds reached in {FEED_TIMEOUT} s", FOLLOWERS - len(pending), "", "==", FOLLOWERS))
        if not pending:
            measures.append(Measure("All feeds visible", (last_seen - published) * 1000, "ms", "<=", FEED_TIMEOUT * 1000))
    if pending:
        return requests, f"post {post} was not on top within {FEED_TIMEOUT} s for: {', '.join(pending)}\n"
    return requests, ""


def scheduled(report: str, measures: Optional[list[Measure]] = None) -> str:
    """Hurl records every retry. Check visibility and the gateway's actual delivery time against the same publication."""
    try:
        scheduled_at = delivered = visible = None
        for entry in json.loads(report)["entries"]:
            captures = {c["name"]: c["value"] for c in entry["captures"]}
            if "scheduled_at" in captures:
                scheduled_at = net.timestamp(captures["scheduled_at"])
                seen = net.timestamp(entry["calls"][-1]["timings"]["end_call"])
                if captures["visible_stories"] and seen < scheduled_at:
                    return "a scheduled story was visible before published_at"
                if captures["visible_stories"] == 2 and visible is None and all(a["success"] for a in entry.get("asserts", [])):
                    visible = seen
            if captures.get("delivered_at"):
                delivered = net.timestamp(captures["delivered_at"])
        if scheduled_at is None or visible is None or delivered is None:
            return "missing timestamps for scheduled stories or their push"
        visibility = (visible - scheduled_at).total_seconds()
        delivery = (delivered - scheduled_at).total_seconds()
        if measures is not None:
            measures.append(Measure("Story visibility", visibility * 1000, "ms", "0..", VISIBILITY_TIMEOUT * 1000))
            measures.append(Measure("Push delivery", delivery * 1000, "ms", "0..", PUSH_TIMEOUT * 1000))
        if visibility > VISIBILITY_TIMEOUT:
            return f"both stories must be visible within {VISIBILITY_TIMEOUT} s of published_at"
        if not 0 <= delivery <= PUSH_TIMEOUT:
            return f"the story push must arrive between published_at and {PUSH_TIMEOUT} s later"
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        return f"cannot verify scheduled story timing: {exc}"
    return ""
