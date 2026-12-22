"""Who the swarm seats, and — the important half — who it refuses to seat for.

`seats_wanted` was pulled out of `Swarm.top_up` so this file can exist at all:
everything around it mints keys, redeems coupons and joins a live match, and
the policy was reachable only by running one.
"""

from __future__ import annotations

import pytest

from beesknees_mcp.sim_swarm import (
    HIVES,
    MAX_BEES,
    QUORUM,
    human_in_forming_lobby,
    human_waiting_or_playing,
    is_sim,
    seats_wanted,
    shift_bees_in_running_match,
)


def bee(hive: int, label: str) -> dict:
    return {"hive": hive, "seat": 0, "npub": f"npub1{label}", "label": label}


def forming(*bees: dict, **extra) -> dict:
    return {"state": "forming", "bees": list(bees), **extra}


# ── Nobody is seated for an empty room ───────────────────────────────────


def test_an_empty_room_gets_nobody():
    """Sims wait for a person who has paid for a seat. An empty meadow is not
    a reason to mint a bee."""
    assert seats_wanted(forming(), 0) == 0


def test_a_leftover_stand_in_does_not_draw_another():
    # The room holds no people, so the next look asks for nothing. Without
    # this, every poll would add another bee around a leftover.
    after = forming(bee(0, "sim-digger-0"))
    assert seats_wanted(after, 1) == 0


def test_a_room_of_sims_is_never_filled_out():
    """A stand-in reads exactly like a bee waiting. If that were enough to
    trigger a top-up, the swarm would fill the board around it and run a match
    of forty bots and no players — spending a shift, settling a pot and
    producing a result nobody was present for.
    """
    all_sims = forming(*(bee(h, f"sim-cautious-{h}") for h in range(HIVES)))
    assert seats_wanted(all_sims, 5) == 0


# ── Once somebody is actually there ──────────────────────────────────────


def test_one_person_waiting_is_topped_up_to_a_full_board():
    # Seats are dealt to the EMPTIEST hive, so a hive reaches quorum only when
    # the whole board is nearly full. What is needed is every hive's shortfall.
    want = seats_wanted(forming(bee(0, "ab12cd34")), 0)
    assert want == HIVES * QUORUM - 1


def test_a_person_beside_a_stand_in_still_counts():
    room = forming(bee(0, "sim-digger-0"), bee(1, "ab12cd34"))
    assert seats_wanted(room, 1) == HIVES * QUORUM - 2


def test_a_hive_at_quorum_needs_nothing_more():
    full = forming(*(bee(0, f"p{i}") for i in range(QUORUM)))
    assert seats_wanted(full, 0) == 0


def test_a_full_hive_is_not_charged_for_seats_it_cannot_take():
    # Seven in one hive and one person in another: the shortfall counts what
    # each hive is missing, not `QUORUM * HIVES` less the heads.
    room = forming(*(bee(0, f"p{i}") for i in range(7)), bee(1, "q"))
    assert seats_wanted(room, 0) == (QUORUM - 7) + (QUORUM - 1) + (QUORUM * 3)


@pytest.mark.parametrize("state", ["running", "ended", "settled", "abandoned"])
def test_nothing_is_seated_into_a_match_that_is_not_forming(state):
    assert seats_wanted({"state": state, "bees": []}, 0) == 0
    assert seats_wanted({"state": state, "bees": [bee(0, "p")]}, 0) == 0


def test_a_shift_never_exceeds_its_own_ceiling():
    assert seats_wanted(forming(bee(0, "p")), MAX_BEES) == 0
    assert seats_wanted(forming(bee(0, "p")), MAX_BEES - 3) == 3
    assert seats_wanted(forming(), MAX_BEES) == 0


# ── Telling a bot from a person ──────────────────────────────────────────


def test_a_sim_is_known_by_its_label():
    # By label, not by npub: a leftover stand-in this shift must not mistake
    # for a person was very likely seated by the shift before it, and only the
    # label travels in `match_state`.
    assert is_sim({"label": "sim-digger-3"})
    assert not is_sim({"label": "ab12cd34"})


def test_a_bee_with_no_label_is_treated_as_a_person():
    """The safe direction. Read as a sim, a person with a missing label would
    have the room left unfilled around them and wait for nobody."""
    assert not is_sim({})
    assert not is_sim({"label": None})
    assert seats_wanted(forming({"hive": 0, "seat": 0, "npub": "npub1x"}), 0) > 0


# ── A pass is not a queue ────────────────────────────────────────────────


class FakeHive:
    """A hive whose calls take real (tiny) time, so serial and concurrent differ."""

    LATENCY_S = 0.05

    def __init__(self, clock: list[float]) -> None:
        self.clock = clock
        self.calls: list[dict] = []

    async def call(self, tool: str, **kw):
        import asyncio
        import time as _t

        start = _t.monotonic()
        await asyncio.sleep(self.LATENCY_S)
        self.calls.append({"tool": tool, "started": start, **kw})
        return {"moved": True}

    async def aclose(self) -> None:
        return None


def _running_board(n: int) -> tuple[dict, list]:
    """`n` sim bees, all due, all on a board that is under way."""
    from beesknees_mcp.sim_swarm import SimBee

    bees, rows = [], []
    for i in range(n):
        npub = f"npub1sim{i}"
        bees.append(SimBee(nsec="", npub=npub, strategy="digger",
                           hive=FakeHive([]), hive_id=0, seat=i,
                           next_at=0.0, label=f"sim-digger-{i}"))
        rows.append({"hive": 0, "seat": i, "npub": npub, "label": f"sim-digger-{i}",
                     "cell": 200 + i, "phase": "forage"})
    state = {"state": "running", "seed": 7, "bees": rows,
             "open_cells": [], "taken_pollen": []}
    return state, bees


@pytest.mark.asyncio
async def test_a_pass_does_not_cost_the_sum_of_its_round_trips():
    """THE BUG the patron saw: a board of forty where only their own bee moved.

    Moves were awaited one after another, so a pass took the SUM of the round
    trips — measured at 44s against the live service — and a bee moves at most
    once per pass. `human_pause` puts a move every 1.2-2.25s and was tuned twice
    for feeling sleepy; it was never what set the pace.
    """
    import time as _t

    from beesknees_mcp.sim_swarm import MOVE_BATCH, Swarm

    n = 20
    state, bees = _running_board(n)
    swarm = Swarm(url="", bees=bees)

    start = _t.monotonic()
    moved = await swarm.play_once(state)
    elapsed = _t.monotonic() - start

    assert moved == n, f"only {moved} of {n} bees moved"
    serial = n * FakeHive.LATENCY_S
    assert elapsed < serial / 2, (
        f"a pass over {n} bees took {elapsed:.2f}s; serial would be {serial:.2f}s. "
        "The moves are still queued behind one another."
    )
    assert MOVE_BATCH >= n, "this test is meant to fit in one batch"


@pytest.mark.asyncio
async def test_every_bee_still_gets_its_own_human_beat():
    """Concurrency must not hand the pacing back to the machine.

    The cooldown stops money buying speed and `human_pause` stops silicon
    buying it. A batched pass that forgot to re-arm each bee would let the
    whole board act again on the next tick.
    """
    state, bees = _running_board(6)
    from beesknees_mcp.sim_swarm import Swarm

    swarm = Swarm(url="", bees=bees)
    await swarm.play_once(state)
    for b in bees:
        assert b.next_at > 0, f"{b.label} was left free to act immediately"


@pytest.mark.asyncio
async def test_a_bee_that_is_not_due_is_left_alone():
    import time as _t

    from beesknees_mcp.sim_swarm import Swarm

    state, bees = _running_board(4)
    for b in bees[:2]:
        b.next_at = _t.monotonic() + 999
    assert await Swarm(url="", bees=bees).play_once(state) == 2


@pytest.mark.asyncio
async def test_nothing_moves_in_a_match_that_is_not_running():
    from beesknees_mcp.sim_swarm import Swarm

    state, bees = _running_board(4)
    state["state"] = "forming"
    assert await Swarm(url="", bees=bees).play_once(state) == 0


# ── The bait gives up its seat ───────────────────────────────────────────


def test_the_two_halves_read_the_same_label():
    """The swarm decides what to LABEL a bee; the server decides what to
    RELEASE. Two copies of `sim-` would drift, and the failure would be a
    stand-in nobody can play sitting in every race."""
    from beesknees_mcp import board_store as bs
    from beesknees_mcp.sim_swarm import SIM_LABEL

    assert SIM_LABEL is bs.SIM_LABEL


def test_a_room_of_only_stand_ins_is_bait():
    from beesknees_mcp.board_store import all_stand_ins

    assert all_stand_ins([bee(0, "sim-digger-0")]) is True
    assert all_stand_ins([bee(0, "sim-digger-0"), bee(1, "sim-rider-1")]) is True


def test_a_room_with_a_person_in_it_is_not():
    """The safety. A stand-in seated to TOP UP is wanted — somebody is waiting
    and it is there so they can play. Releasing those would empty the board
    around the person it was filled for."""
    from beesknees_mcp.board_store import all_stand_ins

    assert all_stand_ins([bee(0, "sim-digger-0"), bee(1, "ab12cd34")]) is False
    assert all_stand_ins([bee(0, "ab12cd34")]) is False


def test_an_empty_room_has_no_bait_to_release():
    from beesknees_mcp.board_store import all_stand_ins

    assert all_stand_ins([]) is False


def test_a_bee_with_no_label_counts_as_a_person():
    """Same safe direction as `is_sim`: read as a stand-in, a real player's
    seat would be deleted out from under them."""
    from beesknees_mcp.board_store import all_stand_ins

    assert all_stand_ins([{"hive": 0, "seat": 0, "npub": "npub1x"}]) is False
    assert all_stand_ins([{"label": None}]) is False


# ── Who keeps a shift awake ──────────────────────────────────────────────


def test_a_human_in_a_forming_lobby_is_waiting():
    assert human_in_forming_lobby(forming(bee(0, "ab12cd34")))
    assert not human_in_forming_lobby(forming())
    assert not human_in_forming_lobby(forming(bee(0, "sim-digger-0")))
    assert not human_in_forming_lobby({"state": "running", "bees": [bee(0, "ab12cd34")]})


def test_a_human_waiting_or_playing_is_on_the_board():
    assert human_waiting_or_playing(forming(bee(0, "ab12cd34")))
    assert human_waiting_or_playing({"state": "running", "bees": [bee(0, "ab12cd34")]})
    assert not human_waiting_or_playing(forming())
    assert not human_waiting_or_playing({"state": "running", "bees": [bee(0, "sim-digger-0")]})
    assert not human_waiting_or_playing({"state": "ended", "bees": [bee(0, "ab12cd34")]})


def test_a_shift_bee_is_recognised_only_while_the_match_runs():
    mine = {"npub1sim-digger-0"}
    running = {"state": "running", "bees": [bee(0, "sim-digger-0")]}
    assert shift_bees_in_running_match(running, mine)
    assert not shift_bees_in_running_match(forming(bee(0, "sim-digger-0")), mine)
    assert not shift_bees_in_running_match(running, {"npub1someone-else"})
    assert not shift_bees_in_running_match(running, set())


# ── A shift decays to idle ───────────────────────────────────────────────


class _Clock:
    """A clock that only moves when the shift sleeps, so a 150s grace is instant."""

    def __init__(self) -> None:
        self.now = 1_000.0

    def monotonic(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.now += float(seconds)


def _board(state: str, *bees: dict, **extra) -> dict:
    return {
        "success": True,
        "state": state,
        "bees": list(bees),
        "poll_after_ms": 1000,
        "waiting_s": extra.pop("waiting_s", 0),
        "seed": 1,
        "open_cells": [],
        "taken_pollen": [],
        **extra,
    }


class _SilentHive:
    async def aclose(self) -> None:
        return None


def _install_shift(monkeypatch, clock: _Clock, next_board):
    """A Hive that never leaves the process, and a clock the test owns."""
    from beesknees_mcp import sim_swarm

    class Hive:
        def __init__(self, *a, **k) -> None:
            return None

        async def call(self, tool: str, **kw):
            if tool == "match_state":
                return next_board()
            return {"success": True, "moved": False, "hive": 0, "seat": 1}

        async def aclose(self) -> None:
            return None

    monkeypatch.setattr(sim_swarm, "Hive", Hive)
    monkeypatch.setattr(sim_swarm, "new_key", lambda: ("nsec", "npub-reader"))
    monkeypatch.setattr(sim_swarm.time, "monotonic", clock.monotonic)
    monkeypatch.setattr(sim_swarm.asyncio, "sleep", clock.sleep)


@pytest.mark.asyncio
async def test_an_idle_shift_exits_immediately_when_the_lobby_is_empty(monkeypatch):
    """The schedule still fires every three minutes. A container that finds
    nobody waiting has nothing to do that the next one cannot do later."""
    from beesknees_mcp.sim_swarm import run

    clock = _Clock()
    polls = {"n": 0}

    def board():
        polls["n"] += 1
        return _board("forming")

    _install_shift(monkeypatch, clock, board)
    started = clock.now
    tally = await run("http://hive", "", seconds=300, hard_cap=840)
    assert tally["polls"] == 1
    assert tally["joined"] == 0
    assert clock.now == started, "an idle shift must not sit through a poll interval"
    assert polls["n"] == 1


@pytest.mark.asyncio
async def test_an_idle_shift_exits_immediately_when_the_lobby_is_sim_only(monkeypatch):
    from beesknees_mcp.sim_swarm import run

    clock = _Clock()

    def board():
        return _board("forming", bee(0, "sim-digger-0"))

    _install_shift(monkeypatch, clock, board)
    tally = await run("http://hive", "", seconds=300, hard_cap=840)
    assert tally["polls"] == 1
    assert tally["joined"] == 0


@pytest.mark.asyncio
async def test_an_idle_shift_exits_immediately_when_a_match_is_running_without_its_bees(
    monkeypatch,
):
    """A new shift cannot play bees another process minted. A running match
    with no human in the forming lobby is not a reason to stay."""
    from beesknees_mcp.sim_swarm import run

    clock = _Clock()

    def board():
        return _board("running", bee(0, "ab12cd34"), bee(1, "sim-digger-0"))

    _install_shift(monkeypatch, clock, board)
    tally = await run("http://hive", "", seconds=300, hard_cap=840)
    assert tally["polls"] == 1


@pytest.mark.asyncio
async def test_a_shift_stays_alive_when_a_human_is_seated(monkeypatch):
    from beesknees_mcp.sim_swarm import run

    clock = _Clock()
    polls = {"n": 0}

    def board():
        polls["n"] += 1
        return _board("forming", bee(0, "ab12cd34"), waiting_s=0)

    _install_shift(monkeypatch, clock, board)
    tally = await run("http://hive", "", seconds=5, hard_cap=840)
    assert tally["polls"] > 1, "a seated human must keep the shift watching"
    assert polls["n"] > 1
    assert clock.now >= 1_000.0 + 5


@pytest.mark.asyncio
async def test_a_shift_stays_alive_when_its_bee_is_in_a_running_match(monkeypatch):
    """Once this shift has seated a bee, a running match is its work even if
    the person who drew the fill has gone. Walking out would strand the bee."""
    from beesknees_mcp.sim_swarm import SimBee, Swarm, run

    clock = _Clock()
    phase = {"state": "forming"}

    def board():
        if phase["state"] == "forming":
            return _board("forming", bee(0, "ab12cd34"), waiting_s=20)
        return _board(
            "running",
            {"hive": 0, "seat": 0, "npub": "npub1shift", "label": "sim-digger-0",
             "cell": 200, "phase": "forage"},
        )

    async def seat_one(self, state):
        if not self.bees:
            self.bees.append(
                SimBee(
                    nsec="",
                    npub="npub1shift",
                    strategy="digger",
                    hive=_SilentHive(),
                    hive_id=0,
                    seat=0,
                    next_at=0.0,
                    label="sim-digger-0",
                )
            )
        phase["state"] = "running"
        return len(self.bees)

    async def no_moves(self, state):
        return 0

    _install_shift(monkeypatch, clock, board)
    monkeypatch.setattr(Swarm, "top_up", seat_one)
    monkeypatch.setattr(Swarm, "play_once", no_moves)

    tally = await run("http://hive", "", seconds=8, hard_cap=840)
    assert tally["joined"] == 1
    assert tally["polls"] > 2, "a shift bee still racing must keep the shift alive"
    # The human is gone and the match is still running: idle grace must not
    # have been what ended this. The taking-work window is what did.
    assert clock.now >= 1_000.0 + 8


@pytest.mark.asyncio
async def test_a_shift_exits_after_the_idle_grace_once_nobody_is_waiting_or_playing(
    monkeypatch,
):
    """Stay long enough for a patron to queue again; then leave. The five-minute
    taking-work window is not the idle clock."""
    from beesknees_mcp.sim_swarm import IDLE_GRACE_S, run

    clock = _Clock()
    polls = {"n": 0}

    def board():
        polls["n"] += 1
        if polls["n"] <= 2:
            return _board("forming", bee(0, "ab12cd34"), waiting_s=0)
        return _board("forming")

    _install_shift(monkeypatch, clock, board)
    started = clock.now
    tally = await run("http://hive", "", seconds=10_000, hard_cap=20_000)
    elapsed = clock.now - started
    assert tally["polls"] > 2
    assert elapsed >= IDLE_GRACE_S
    assert elapsed < IDLE_GRACE_S + 10, (
        f"idle grace is {IDLE_GRACE_S}s; the shift ran {elapsed:.0f}s"
    )
    assert 120 <= IDLE_GRACE_S <= 180
