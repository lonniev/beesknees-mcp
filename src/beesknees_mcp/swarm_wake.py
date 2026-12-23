"""Wake the sim-bee swarm when a person is waiting, and not otherwise.

The Modal app used to start a shift every three minutes whether anybody was
playing. That billed idle time. A shift now starts because a human took a
seat, or because a forming lobby is still waiting after a spawn failed or a
shift handed over.

Credentials come from the operator vault — the same `modal_token_id`,
`modal_token_secret` and `modal_app_name` fields `tollbooth-dpyc` already
defines as `LONGRUNNER_CREDENTIAL_FIELDS`. `OperatorRuntime` is what loads
them; this module sets the ambient Modal token the way the runtime does
before `ModalExecutor` spawns, then asks that executor to run `tend_hives`.

Missing credentials or a Modal error is a no-op. Joining a match and reading
the board must keep working for people who can fill the lobby themselves.
"""

from __future__ import annotations

import logging
import os
from typing import Any

from beesknees_mcp import board_store as store
from beesknees_mcp.sim_swarm import ROUND_CEILING_S

logger = logging.getLogger(__name__)

#: The Modal function `ModalExecutor` looks up. Must match `modal_app.tend_hives`.
FUNCTION_NAME = "tend_hives"

#: How long a successful spawn is left alone. A shift only seats while it
#: could still see a whole round out: `hard_cap - ROUND_CEILING_S` = 180s
#: with the numbers `modal_app.py` ships. After that the seating window has
#: closed and a lobby that is still forming needs a new shift.
HOLD_S = 180

#: How soon a failed spawn may be tried again. Short enough that a patron is
#: not left staring at an empty lobby, long enough that a four-second poll
#: does not hammer Modal or the vault.
RETRY_S = 20

#: The outer timeout `modal_app.py` gives a shift, restated so HOLD_S can be
#: checked against it rather than remembered.
HARD_CAP_S = 840


def seating_window_s() -> int:
    """Seconds a shift is willing to seat, from the clocks that ship."""
    return int(HARD_CAP_S - ROUND_CEILING_S)


async def maybe_wake_forming(match_id: str, *, trigger: str) -> None:
    """Spawn `tend_hives` if this forming lobby needs a shift. Never raises."""
    try:
        await _maybe_wake_forming(match_id, trigger=trigger)
    except Exception as exc:  # noqa: BLE001 — a wake must never fail join or poll
        logger.warning("sim-bee wake for %s failed: %s", match_id, exc)


async def _maybe_wake_forming(match_id: str, *, trigger: str) -> None:
    if not match_id:
        return
    won = await store.claim_swarm_wake(match_id, retry_s=RETRY_S, hold_s=HOLD_S)
    if not won:
        return
    spawned = await _spawn(trigger)
    if spawned:
        await store.mark_swarm_wake_ok(match_id)


async def _spawn(trigger: str) -> bool:
    """Load vaulted Modal credentials and spawn one shift. False on any miss."""
    creds = await _modal_credentials()
    token_id = (creds.get("modal_token_id") or "").strip()
    token_secret = (creds.get("modal_token_secret") or "").strip()
    app_name = (creds.get("modal_app_name") or "").strip()
    if not (token_id and token_secret and app_name):
        logger.info("sim-bee wake skipped — Modal credentials are not vaulted")
        return False

    # Modal reads its credentials from the environment. Set them from the
    # VAULT, never from ambient env: the host may carry its own Modal
    # identity, and dispatching to the wrong workspace is the failure
    # OperatorRuntime already refuses for the same reason.
    os.environ["MODAL_TOKEN_ID"] = token_id
    os.environ["MODAL_TOKEN_SECRET"] = token_secret

    try:
        import modal  # noqa: F401
        from tollbooth.async_executor import ModalExecutor
    except ImportError as exc:
        logger.warning("sim-bee wake skipped — modal is not installed (%s)", exc)
        return False

    try:
        handle = await ModalExecutor(
            app_name=app_name, function_name=FUNCTION_NAME
        ).submit(trigger)
    except Exception as exc:  # noqa: BLE001
        logger.warning("sim-bee spawn failed: %s", exc)
        return False
    logger.info("sim-bee shift spawned (%s) handle=%s", trigger, handle)
    return True


async def _modal_credentials() -> dict[str, Any]:
    from beesknees_mcp.server import runtime

    return await runtime.load_credentials(
        ["modal_token_id", "modal_token_secret", "modal_app_name"],
    )
