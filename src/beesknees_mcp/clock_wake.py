"""Publish the match clock as a Nostr kind-30078 wake.

The cron worker used to call `beesknees_check_now` every minute, which queried
Neon even when nothing was due and kept NA Neon from suspending. The clock
now lives on the relay: this module writes one replaceable event at
`beesknees:clock`, and the worker calls `check_now` only when that event is
unexpired, active, and due.

A wake never fails a player's move. Missing operator identity, a relay miss,
or a publish that reaches nobody is logged and swallowed.
"""

from __future__ import annotations

import logging
import os
import time
from datetime import UTC, datetime
from typing import Any

from beesknees_mcp import board_store as store

logger = logging.getLogger(__name__)

TOPIC = "beesknees:clock"
"""Replaceable `d` tag the scheduler-worker subscribes to."""

#: How far past `due_at` a live wake stays readable. Long enough that a missed
#: minute still finds the event; short enough that a forgotten clock expires.
LIVE_TTL_S = 3600

#: Idle replacement. `tollbooth-relay` rejects writes whose expiration is
#: already past (NIP-40), so the clock is cleared with a short future expiry,
#: no `due` tag, and `active: False` rather than an already-expired event.
IDLE_TTL_S = 60

NSEC_ENV = "TOLLBOOTH_NOSTR_OPERATOR_NSEC"


def unix_of(value: Any) -> int | None:
    """A unix timestamp from whatever the vault handed back, or None."""
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, datetime):
        stamp = value if value.tzinfo is not None else value.replace(tzinfo=UTC)
        return int(stamp.timestamp())
    text = str(value).strip()
    if not text:
        return None
    if text == "now":
        return int(time.time())
    try:
        return int(float(text))
    except ValueError:
        pass
    iso = text.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(iso)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return int(parsed.timestamp())


async def next_deadline(*, now: float | None = None) -> tuple[int, str] | None:
    """The earliest clock the worker must honour, or None when idle.

    Deadlines:
    - stand-in: a forming lobby of leftover sims, due immediately so the next
      tick can clear them the way `check_now` always has
    - quorum: grace after a hive reached eight (`quorum_at + 20s`)
    - finish: a bee already in the queen's chamber, due immediately
    - ceiling: a running match (`started_at + 600s`)
    """
    clock = time.time() if now is None else float(now)
    soonest: tuple[int, str] | None = None

    def consider(due_at: int, reason: str) -> None:
        nonlocal soonest
        if soonest is None or due_at < soonest[0]:
            soonest = (due_at, reason)

    for match in await store.live_matches():
        mid = str(match["match_id"])
        state = str(match.get("state") or "")
        if state == "forming":
            seated = await store.bees_in(mid)
            if store.all_stand_ins(seated):
                consider(int(clock), "stand_in")
                continue
            quorum_at = unix_of(match.get("quorum_at"))
            if quorum_at is not None:
                consider(quorum_at + int(store.FORMING_GRACE_S), "quorum")
        elif state == "running":
            bees = await store.bees_in(mid)
            if any(str(b.get("phase") or "") == "done" for b in bees):
                consider(int(clock), "finish")
                continue
            started_at = unix_of(match.get("started_at"))
            if started_at is not None:
                consider(started_at + int(store.ROUND_CEILING_S), "ceiling")
    return soonest


def _nsec() -> str:
    return (os.environ.get(NSEC_ENV) or "").strip()


async def publish_clock(*, now: float | None = None) -> None:
    """Write the current clock, or an idle replacement. Never raises."""
    try:
        await _publish_clock(now=now)
    except Exception as exc:  # noqa: BLE001 — a wake must never fail a move
        logger.warning("clock wake publish failed: %s", exc)


async def _publish_clock(*, now: float | None = None) -> None:
    nsec = _nsec()
    if not nsec:
        logger.info("clock wake skipped — %s is not set", NSEC_ENV)
        return

    from tollbooth.wake import publish_wake

    clock = int(time.time() if now is None else now)
    deadline = await next_deadline(now=clock)
    if deadline is None:
        report = await publish_wake(
            nsec,
            TOPIC,
            expires_at=clock + IDLE_TTL_S,
            payload={"reason": "idle", "active": False},
        )
    else:
        due_at, reason = deadline
        report = await publish_wake(
            nsec,
            TOPIC,
            expires_at=max(due_at, clock) + LIVE_TTL_S,
            due_at=due_at,
            payload={"reason": reason},
        )
    if report.succeeded_count == 0:
        logger.warning(
            "clock wake reached 0 relays (event %s)",
            (report.event_id or "")[:12],
        )
