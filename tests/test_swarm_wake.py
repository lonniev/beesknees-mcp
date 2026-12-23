"""On-demand swarm wake — pinned contracts first, then the spawn path.

A human joining a forming lobby still gets a seat. Reading the board still
returns the board. A Modal miss must never take either of those down.
"""

from __future__ import annotations

import ast
import asyncio
import os
import pathlib
import time

import pytest

from beesknees_mcp import board_store as store
from beesknees_mcp import match_flow

ROOT = pathlib.Path(__file__).resolve().parents[1]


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


# ── Pinned: joining and reading still work ───────────────────────────────


async def test_join_match_still_seats_a_human(vault):
    from beesknees_mcp import server

    out = await _tool(server.join_match)(label="ab12cd34", npub="npub1human")
    assert out["success"] is True
    assert out["match_id"]
    assert out.get("already_seated") is False
    bee = await store.bee_of(str(out["match_id"]), "npub1human")
    assert bee is not None
    assert bee["label"] == "ab12cd34"


async def test_match_state_still_returns_a_forming_lobby(vault):
    from beesknees_mcp import server

    seated = await match_flow.join("npub1human", "ab12cd34")
    out = await _tool(server.match_state)(npub="npub1human")
    assert out["success"] is True
    assert out["match_id"] == seated["match_id"]
    assert out["state"] == "forming"
    assert any(b["npub"] == "npub1human" for b in out["bees"])


async def test_a_sim_join_still_takes_a_seat(vault):
    from beesknees_mcp import server

    await match_flow.join("npub1human", "ab12cd34")
    out = await _tool(server.join_match)(label="sim-digger-0", npub="npub1sim")
    assert out["success"] is True
    bee = await store.bee_of(str(out["match_id"]), "npub1sim")
    assert bee is not None
    assert str(bee["label"]).startswith(store.SIM_LABEL)


def test_tend_hives_source_still_runs_one_shift():
    """The container still plays one shift through `sim_swarm.run`."""
    src = (ROOT / "modal_app.py").read_text()
    tree = ast.parse(src)
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "tend_hives")
    text = ast.get_source_segment(src, fn) or ""
    assert "sim_swarm" in text
    assert "hard_cap" in text
    assert "BEESKNEES_URL" in src
    assert "TOLLBOOTH_NOSTR_OPERATOR_NSEC" not in src


# ── On-demand spawn ──────────────────────────────────────────────────────


class _Recorder:
    """Stand-in for ModalExecutor that records every spawn."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, str]] = []
        self.raise_on_submit: Exception | None = None

    def factory(self, *, app_name: str, function_name: str = "run_job"):
        recorder = self

        class _Exec:
            async def submit(self, claim: str) -> str:
                if recorder.raise_on_submit is not None:
                    raise recorder.raise_on_submit
                recorder.calls.append((app_name, function_name, claim))
                return "fc-test"

        return _Exec()


@pytest.fixture
def modal_ready(monkeypatch):
    """Vaulted Modal credentials and a recorder in place of ModalExecutor."""
    from beesknees_mcp import server, swarm_wake

    recorder = _Recorder()

    async def creds(fields, **_kw):
        wanted = {
            "modal_token_id": "ak-test",
            "modal_token_secret": "as-test",
            "modal_app_name": "beesknees-sim-bees",
        }
        return {k: wanted[k] for k in fields if k in wanted}

    monkeypatch.setattr(server.runtime, "load_credentials", creds)
    monkeypatch.setattr(
        "tollbooth.async_executor.ModalExecutor",
        lambda **kw: recorder.factory(**kw),
    )
    monkeypatch.delenv("MODAL_TOKEN_ID", raising=False)
    monkeypatch.delenv("MODAL_TOKEN_SECRET", raising=False)
    return recorder, swarm_wake


async def test_join_match_spawns_tend_hives_when_a_human_joins(vault, modal_ready):
    from beesknees_mcp import server

    recorder, _wake = modal_ready
    out = await _tool(server.join_match)(label="ab12cd34", npub="npub1human")
    assert out["success"] is True
    assert recorder.calls == [("beesknees-sim-bees", "tend_hives", "join_match")]
    assert os.environ["MODAL_TOKEN_ID"] == "ak-test"
    assert os.environ["MODAL_TOKEN_SECRET"] == "as-test"
    m = await store.get_match(str(out["match_id"]))
    assert m["swarm_wake_ok"] is True


async def test_a_sim_join_does_not_spawn_another_swarm(vault, modal_ready):
    from beesknees_mcp import server

    recorder, _wake = modal_ready
    await match_flow.join("npub1human", "ab12cd34")
    # Seat the human without going through join_match, so the only join_match
    # call under test is the sim bee's.
    recorder.calls.clear()
    m = await store.forming_match()
    vault.matches[str(m["match_id"])]["swarm_wake_at"] = None
    vault.matches[str(m["match_id"])]["swarm_wake_ok"] = False

    out = await _tool(server.join_match)(label="sim-digger-0", npub="npub1sim")
    assert out["success"] is True
    assert recorder.calls == []


async def test_already_seated_does_not_spawn_again(vault, modal_ready):
    from beesknees_mcp import server

    recorder, _wake = modal_ready
    first = await _tool(server.join_match)(label="ab12cd34", npub="npub1human")
    assert len(recorder.calls) == 1
    again = await _tool(server.join_match)(label="ab12cd34", npub="npub1human")
    assert again.get("already_seated") is True
    assert first["match_id"] == again["match_id"]
    assert len(recorder.calls) == 1


async def test_concurrent_human_joins_spawn_one_swarm(vault, modal_ready):
    from beesknees_mcp import server

    recorder, _wake = modal_ready
    results = await asyncio.gather(
        _tool(server.join_match)(label="aaaa1111", npub="npub1a"),
        _tool(server.join_match)(label="bbbb2222", npub="npub1b"),
        _tool(server.join_match)(label="cccc3333", npub="npub1c"),
    )
    assert all(r["success"] for r in results)
    assert len({r["match_id"] for r in results}) == 1
    assert len(recorder.calls) == 1, recorder.calls


async def test_claim_is_won_once_until_the_hold_expires(vault):
    mid = await store.open_match()
    await store.take_seat(mid, "npub1human", "ab12cd34", 0)

    assert await store.claim_swarm_wake(mid, retry_s=20, hold_s=180) is True
    assert await store.claim_swarm_wake(mid, retry_s=20, hold_s=180) is False

    await store.mark_swarm_wake_ok(mid)
    vault.matches[mid]["swarm_wake_at"] = time.time() - 181
    assert await store.claim_swarm_wake(mid, retry_s=20, hold_s=180) is True


async def test_a_failed_wake_can_be_retried_after_the_retry_window(vault):
    mid = await store.open_match()
    await store.take_seat(mid, "npub1human", "ab12cd34", 0)
    assert await store.claim_swarm_wake(mid, retry_s=20, hold_s=180) is True
    # Spawn failed: swarm_wake_ok stays false.
    vault.matches[mid]["swarm_wake_at"] = time.time() - 21
    assert await store.claim_swarm_wake(mid, retry_s=20, hold_s=180) is True


async def test_a_sim_only_lobby_is_not_claimed(vault):
    mid = await store.open_match()
    await store.take_seat(mid, "npub1sim", "sim-digger-0", 0)
    assert await store.claim_swarm_wake(mid, retry_s=20, hold_s=180) is False


async def test_match_state_fallback_wakes_a_waiting_lobby(vault, modal_ready):
    from beesknees_mcp import server

    recorder, wake = modal_ready
    seated = await match_flow.join("npub1human", "ab12cd34")
    mid = str(seated["match_id"])
    # join() does not spawn; match_state is the fallback when nobody woke Modal.
    assert recorder.calls == []

    out = await _tool(server.match_state)(npub="npub1human")
    assert out["success"] is True
    assert recorder.calls == [("beesknees-sim-bees", "tend_hives", "match_state")]

    # Held: a second poll inside the seating window does not spawn again.
    vault.matches[mid]["swarm_wake_at"] = time.time()
    vault.matches[mid]["swarm_wake_ok"] = True
    again = await _tool(server.match_state)(since_seq=int(out["seq"]), npub="npub1human")
    assert again["success"] is True
    assert len(recorder.calls) == 1

    # Handover: the seating window has closed and the lobby is still forming.
    vault.matches[mid]["swarm_wake_at"] = time.time() - (wake.HOLD_S + 1)
    third = await _tool(server.match_state)(npub="npub1human")
    assert third["success"] is True
    assert len(recorder.calls) == 2
    assert recorder.calls[-1][2] == "match_state"


async def test_match_state_fallback_retries_after_a_failed_spawn(vault, modal_ready):
    from beesknees_mcp import server

    recorder, wake = modal_ready
    recorder.raise_on_submit = RuntimeError("modal unreachable")
    seated = await match_flow.join("npub1human", "ab12cd34")
    mid = str(seated["match_id"])

    out = await _tool(server.match_state)(npub="npub1human")
    assert out["success"] is True
    assert recorder.calls == []
    assert vault.matches[mid]["swarm_wake_ok"] is False

    recorder.raise_on_submit = None
    vault.matches[mid]["swarm_wake_at"] = time.time() - (wake.RETRY_S + 1)
    again = await _tool(server.match_state)(npub="npub1human")
    assert again["success"] is True
    assert recorder.calls == [("beesknees-sim-bees", "tend_hives", "match_state")]


async def test_join_match_succeeds_when_modal_credentials_are_absent(vault, monkeypatch):
    from beesknees_mcp import server

    async def none(_fields, **_kw):
        return {}

    monkeypatch.setattr(server.runtime, "load_credentials", none)
    out = await _tool(server.join_match)(label="ab12cd34", npub="npub1human")
    assert out["success"] is True
    assert await store.bee_of(str(out["match_id"]), "npub1human")


async def test_match_state_succeeds_when_modal_credentials_are_absent(vault, monkeypatch):
    from beesknees_mcp import server

    async def none(_fields, **_kw):
        return {}

    monkeypatch.setattr(server.runtime, "load_credentials", none)
    await match_flow.join("npub1human", "ab12cd34")
    out = await _tool(server.match_state)(npub="npub1human")
    assert out["success"] is True
    assert out["state"] == "forming"


async def test_join_match_succeeds_when_spawn_raises(vault, modal_ready):
    from beesknees_mcp import server

    recorder, _wake = modal_ready
    recorder.raise_on_submit = RuntimeError("modal down")
    out = await _tool(server.join_match)(label="ab12cd34", npub="npub1human")
    assert out["success"] is True
    assert await store.bee_of(str(out["match_id"]), "npub1human")


async def test_match_state_succeeds_when_spawn_raises(vault, modal_ready):
    from beesknees_mcp import server

    recorder, _wake = modal_ready
    recorder.raise_on_submit = RuntimeError("modal down")
    await match_flow.join("npub1human", "ab12cd34")
    out = await _tool(server.match_state)(npub="npub1human")
    assert out["success"] is True
    assert out["state"] == "forming"


async def test_join_match_succeeds_when_credential_load_raises(vault, monkeypatch):
    from beesknees_mcp import server

    async def boom(_fields, **_kw):
        raise RuntimeError("vault cold")

    monkeypatch.setattr(server.runtime, "load_credentials", boom)
    out = await _tool(server.join_match)(label="ab12cd34", npub="npub1human")
    assert out["success"] is True


# ── The cron is gone; the seating window is not ──────────────────────────


def test_modal_app_has_no_periodic_schedule():
    src = (ROOT / "modal_app.py").read_text()
    tree = ast.parse(src)
    periods = [
        n for n in ast.walk(tree)
        if isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "Period"
    ]
    assert periods == [], "tend_hives must not wake on a timer"
    assert "schedule=" not in src
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "tend_hives")
    args = [a.arg for a in fn.args.args]
    assert "trigger" in args, "ModalExecutor.submit passes a string; tend_hives must accept it"


def test_tend_hives_accepts_the_executor_claim_string():
    src = (ROOT / "modal_app.py").read_text()
    assert "def tend_hives(trigger: str = \"\")" in src
    assert "tend_hives.remote()" in src


def test_the_hold_matches_the_shift_seating_window():
    from beesknees_mcp import swarm_wake
    from beesknees_mcp.sim_swarm import PATIENCE_S, ROUND_CEILING_S

    assert swarm_wake.HOLD_S == swarm_wake.seating_window_s()
    assert swarm_wake.HARD_CAP_S - ROUND_CEILING_S == swarm_wake.HOLD_S
    assert PATIENCE_S > 0
    assert swarm_wake.RETRY_S < swarm_wake.HOLD_S


def test_operator_template_carries_the_longrunner_fields():
    from tollbooth.credential_templates import LONGRUNNER_CREDENTIAL_FIELDS

    from beesknees_mcp.server import runtime

    template = runtime._operator_credential_template
    assert template.version >= 2
    for name in LONGRUNNER_CREDENTIAL_FIELDS:
        assert name in template.fields
        assert template.fields[name].required is False
