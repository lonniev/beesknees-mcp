"""Kind-30078 clock wakes: publish on deadline changes, idle without a past expiry.

`tollbooth-relay` rejects writes whose NIP-40 expiration is already past, so
clearing the clock is an idle replacement (`active: False`, short future
expiry, no `due` tag) rather than an already-expired event.
"""

from __future__ import annotations

import time
from typing import Any

import pytest
from pynostr.key import PrivateKey

from beesknees_mcp import board_store as store
from beesknees_mcp import clock_wake, match_flow


@pytest.fixture
def vault():
    from tests.test_board_store import FakeVault

    v = FakeVault()
    store._vault = v
    store._schema_done = True
    yield v
    store._vault = None
    store._schema_done = False


@pytest.fixture
def nsec(monkeypatch):
    key = PrivateKey()
    monkeypatch.setenv(clock_wake.NSEC_ENV, key.nsec)
    return key


class _Report:
    def __init__(self, succeeded: int = 1) -> None:
        self.succeeded_count = succeeded
        self.event_id = "ab" * 32
        self.any_ok = succeeded > 0


@pytest.fixture
def published(monkeypatch, nsec):
    calls: list[dict[str, Any]] = []

    async def fake_publish(nsec_arg, topic, **kwargs):
        calls.append({"nsec": nsec_arg, "topic": topic, **kwargs})
        return _Report()

    monkeypatch.setattr("tollbooth.wake.publish_wake", fake_publish)
    return calls


def test_unix_of_reads_the_shapes_the_vault_returns():
    assert clock_wake.unix_of(1_700_000_000) == 1_700_000_000
    assert clock_wake.unix_of("1700000000") == 1_700_000_000
    assert clock_wake.unix_of("2026-01-01T00:00:00+00:00") == 1767225600
    assert clock_wake.unix_of(None) is None
    assert clock_wake.unix_of("not-a-time") is None


async def test_an_empty_forming_lobby_has_no_deadline(vault):
    await match_flow.ensure_forming()
    assert await clock_wake.next_deadline() is None


async def test_a_person_waiting_without_quorum_has_no_deadline(vault):
    await match_flow.join("npub1human", "ab12cd34")
    assert await clock_wake.next_deadline() is None


async def test_quorum_deadline_is_grace_after_the_stamp(vault):
    mid = None
    for i in range(store.HIVES * store.QUORUM):
        seated = await match_flow.join(f"npub{i}", f"P{i}")
        mid = str(seated["match_id"])
    m = await store.get_match(str(mid))
    stamped = clock_wake.unix_of(m["quorum_at"])
    due, reason = await clock_wake.next_deadline()
    assert reason == "quorum"
    assert due == stamped + store.FORMING_GRACE_S


async def test_stand_in_only_lobby_is_due_immediately(vault):
    await match_flow.ensure_forming()
    m = await store.forming_match()
    await store.take_seat(str(m["match_id"]), "npub-sim-0", "sim-digger-0", 0)
    now = time.time()
    due, reason = await clock_wake.next_deadline(now=now)
    assert reason == "stand_in"
    assert due == int(now)


async def test_a_lobby_with_a_person_and_stand_ins_is_not_a_stand_in_deadline(vault):
    await match_flow.ensure_forming()
    m = await store.forming_match()
    mid = str(m["match_id"])
    await store.take_seat(mid, "npub-sim-0", "sim-digger-0", 0)
    await store.take_seat(mid, "npub-human", "ab12cd34", 1)
    assert await clock_wake.next_deadline() is None


async def test_running_match_deadline_is_the_ceiling(vault):
    await match_flow.ensure_forming()
    m = await store.forming_match()
    mid = str(m["match_id"])
    started = int(time.time()) - 10
    vault.matches[mid]["state"] = "running"
    vault.matches[mid]["started_at"] = started
    due, reason = await clock_wake.next_deadline()
    assert reason == "ceiling"
    assert due == started + store.ROUND_CEILING_S


async def test_a_bee_in_the_queen_chamber_is_due_immediately(vault):
    await match_flow.ensure_forming()
    m = await store.forming_match()
    mid = str(m["match_id"])
    vault.matches[mid]["state"] = "running"
    vault.matches[mid]["started_at"] = int(time.time())
    await store.take_seat(mid, "npub1human", "ab12cd34", 0)
    bee = next(iter(vault.bees.values()))
    bee["phase"] = "done"
    now = time.time()
    due, reason = await clock_wake.next_deadline(now=now)
    assert reason == "finish"
    assert due == int(now)


async def test_the_earliest_of_two_live_deadlines_wins(vault):
    await match_flow.ensure_forming()
    forming = await store.forming_match()
    running_id = "running-match"
    vault.matches[running_id] = {
        "match_id": running_id,
        "state": "running",
        "seq": 1,
        "quorum_at": None,
        "started_at": int(time.time()) - 10,
        "seed": 0,
        "board": forming["board"],
        "winner_npub": None,
        "winner_hive": None,
        "swarm_wake_at": None,
        "swarm_wake_ok": False,
    }
    vault.matches[str(forming["match_id"])]["quorum_at"] = time.time()
    due, reason = await clock_wake.next_deadline()
    # Quorum grace is 20s; the ceiling is ~590s away.
    assert reason == "quorum"
    assert due < int(time.time()) + store.ROUND_CEILING_S


async def test_publish_idle_uses_future_expiry_and_no_due_tag(vault, published, nsec):
    await match_flow.ensure_forming()
    now = int(time.time())
    await clock_wake.publish_clock(now=now)
    assert len(published) == 1
    call = published[0]
    assert call["topic"] == "beesknees:clock"
    assert call["nsec"] == nsec.nsec
    assert "due_at" not in call or call.get("due_at") is None
    assert call["expires_at"] == now + clock_wake.IDLE_TTL_S
    assert call["expires_at"] > now
    assert call["payload"] == {"reason": "idle", "active": False}


async def test_publish_quorum_carries_due_and_safe_expiry(vault, published):
    for i in range(store.HIVES * store.QUORUM):
        await match_flow.join(f"npub{i}", f"P{i}")
    # join already published; inspect the last quorum wake.
    quorum_calls = [c for c in published if (c.get("payload") or {}).get("reason") == "quorum"]
    assert quorum_calls, published
    call = quorum_calls[-1]
    assert call["topic"] == clock_wake.TOPIC
    assert call["due_at"] > int(time.time()) - 5
    assert call["expires_at"] >= call["due_at"] + clock_wake.LIVE_TTL_S
    assert call["payload"] == {"reason": "quorum"}


async def test_join_publishes_the_clock(vault, published):
    await match_flow.join("npub1human", "ab12cd34")
    assert published, "join must refresh the clock"
    assert published[-1]["payload"]["reason"] == "idle"


async def test_advance_clears_stand_ins_then_publishes_idle(vault, published):
    await match_flow.ensure_forming()
    m = await store.forming_match()
    await store.take_seat(str(m["match_id"]), "npub-sim-0", "sim-digger-0", 0)
    published.clear()
    await match_flow.advance()
    assert published
    assert published[-1]["payload"] == {"reason": "idle", "active": False}


async def test_zero_relays_logs_a_warning_and_does_not_raise(vault, monkeypatch, nsec, caplog):
    async def none_ok(*_a, **_k):
        return _Report(succeeded=0)

    monkeypatch.setattr("tollbooth.wake.publish_wake", none_ok)
    await match_flow.ensure_forming()
    with caplog.at_level("WARNING"):
        await clock_wake.publish_clock()
    assert any("0 relays" in r.message for r in caplog.records)


async def test_publish_failure_does_not_fail_join(vault, monkeypatch, nsec):
    async def boom(*_a, **_k):
        raise RuntimeError("relay down")

    monkeypatch.setattr("tollbooth.wake.publish_wake", boom)
    out = await match_flow.join("npub1human", "ab12cd34")
    assert out["already_seated"] is False
    assert await store.bee_of(str(out["match_id"]), "npub1human")


async def test_missing_nsec_skips_publish_without_failing(vault, monkeypatch):
    monkeypatch.delenv(clock_wake.NSEC_ENV, raising=False)
    called = {"n": 0}

    async def should_not_run(*_a, **_k):
        called["n"] += 1
        return _Report()

    monkeypatch.setattr("tollbooth.wake.publish_wake", should_not_run)
    await match_flow.join("npub1human", "ab12cd34")
    assert called["n"] == 0


async def test_idle_event_built_by_the_sdk_is_acceptable_to_the_relay_rule(nsec):
    """The idle replacement must not use a past expiration.

    `tollbooth-relay` PR #7 rejects `expiration <= now`. The worker treats
    missing `due` or `active: False` as idle.
    """
    from tollbooth.wake import build_wake_event, parse_wake_payload

    now = int(time.time())
    event = build_wake_event(
        nsec.nsec,
        clock_wake.TOPIC,
        expires_at=now + clock_wake.IDLE_TTL_S,
        payload={"reason": "idle", "active": False},
    )
    tags = {t[0]: t[1] for t in event["tags"] if len(t) >= 2}
    assert event["kind"] == 30078
    assert tags["d"] == "beesknees:clock"
    assert int(tags["expiration"]) > now
    assert "due" not in tags
    assert parse_wake_payload(event) == {"active": False, "reason": "idle"}
