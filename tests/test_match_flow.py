"""Pin the match clock before the Nostr wake gate changes who calls it.

`check_now` / `advance` is what starts a match whose grace has run out, ends
one whose ceiling has fallen, and clears a lobby that holds only stand-ins.
Those contracts stay true whether a cron, a patron poke, or a due wake is
what asked.
"""

from __future__ import annotations

import pytest

from beesknees_mcp import board_store as store
from beesknees_mcp import match_flow


@pytest.fixture
def vault():
    from tests.test_board_store import FakeVault

    v = FakeVault()
    store._vault = v
    store._schema_done = True
    yield v
    store._vault = None
    store._schema_done = False


def _tool(fn):
    return getattr(fn, "fn", None) or getattr(fn, "__wrapped__", fn)


def test_the_clocks_the_wake_will_publish_are_the_clocks_the_game_uses():
    assert store.FORMING_GRACE_S == 20
    assert store.ROUND_CEILING_S == 600
    assert store.QUORUM == 8


async def test_join_opens_a_forming_lobby_and_seats_the_bee(vault):
    out = await match_flow.join("npub1human", "ab12cd34")
    assert out["already_seated"] is False
    assert out["match_id"]
    bee = await store.bee_of(str(out["match_id"]), "npub1human")
    assert bee is not None
    assert bee["label"] == "ab12cd34"
    m = await store.get_match(str(out["match_id"]))
    assert m is not None
    assert m["state"] == "forming"
    assert m["quorum_at"] is None


async def test_join_is_idempotent_for_a_bee_already_seated(vault):
    first = await match_flow.join("npub1human", "ab12cd34")
    again = await match_flow.join("npub1human", "ab12cd34")
    assert again["already_seated"] is True
    assert again["match_id"] == first["match_id"]
    bees = await store.bees_in(str(first["match_id"]))
    assert len(bees) == 1


async def test_quorum_is_stamped_when_a_hive_reaches_eight(vault):
    mid = None
    for i in range(store.HIVES * store.QUORUM):
        seated = await match_flow.join(f"npub{i}", f"P{i}")
        mid = str(seated["match_id"])
    assert mid is not None
    m = await store.get_match(mid)
    assert m is not None
    counts = await store.seat_counts(mid)
    assert max(counts.values()) >= store.QUORUM
    assert m["quorum_at"] is not None
    assert m["state"] == "forming"


async def test_eight_bees_across_five_hives_do_not_stamp_quorum(vault):
    mid = None
    for i in range(store.QUORUM):
        seated = await match_flow.join(f"npub{i}", f"P{i}")
        mid = str(seated["match_id"])
    m = await store.get_match(str(mid))
    assert m is not None
    assert m["quorum_at"] is None


async def test_advance_on_an_empty_forming_lobby_does_nothing(vault):
    await match_flow.ensure_forming()
    m = await store.forming_match()
    assert m is not None
    out = await match_flow.advance()
    assert out["acted"] == []
    still = await store.forming_match()
    assert still is not None
    assert still["match_id"] == m["match_id"]
    assert still["state"] == "forming"


async def test_advance_clears_a_sim_only_forming_lobby(vault):
    await match_flow.ensure_forming()
    m = await store.forming_match()
    mid = str(m["match_id"])
    await store.take_seat(mid, "npub-sim-digger-0", "sim-digger-0", 0)

    out = await match_flow.advance()

    assert await store.bees_in(mid) == []
    assert any("stand-in" in a for a in out["acted"])
    still = await store.forming_match()
    assert still is not None and str(still["match_id"]) == mid
    assert still["state"] == "forming"


async def test_advance_leaves_a_forming_lobby_that_holds_a_person(vault):
    await match_flow.ensure_forming()
    m = await store.forming_match()
    mid = str(m["match_id"])
    await store.take_seat(mid, "npub-sim-digger-0", "sim-digger-0", 0)
    await store.take_seat(mid, "npub-human", "ab12cd34", 1)

    out = await match_flow.advance()

    labels = sorted(str(b["label"]) for b in await store.bees_in(mid))
    assert labels == ["ab12cd34", "sim-digger-0"]
    assert not any("stand-in" in a for a in out["acted"])


async def test_advance_always_leaves_a_forming_lobby(vault):
    out = await match_flow.advance()
    assert "acted" in out
    forming = await store.forming_match()
    assert forming is not None
    assert forming["state"] == "forming"


async def test_check_now_returns_advance_acted(vault):
    from beesknees_mcp import server

    await match_flow.ensure_forming()
    m = await store.forming_match()
    mid = str(m["match_id"])
    await store.take_seat(mid, "npub-sim-digger-0", "sim-digger-0", 0)

    out = await _tool(server.check_now)()
    assert out["success"] is True
    assert any("stand-in" in a for a in out["acted"])
    assert await store.bees_in(mid) == []


async def test_check_now_on_a_quiet_lobby_reports_nothing_acted(vault):
    from beesknees_mcp import server

    await match_flow.join("npub1human", "ab12cd34")
    out = await _tool(server.check_now)()
    assert out["success"] is True
    assert out["acted"] == []


async def test_join_releases_bait_when_a_person_arrives(vault):
    await match_flow.ensure_forming()
    m = await store.forming_match()
    mid = str(m["match_id"])
    await store.take_seat(mid, "npub-sim-digger-0", "sim-digger-0", 0)

    seated = await match_flow.join("npub1human", "ab12cd34")
    labels = [str(b["label"]) for b in await store.bees_in(str(seated["match_id"]))]
    assert labels == ["ab12cd34"]
