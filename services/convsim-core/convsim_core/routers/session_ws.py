# SPDX-License-Identifier: Apache-2.0
"""``/ws/session/{session_id}`` — live events for one session (issue #538).

Served by the core itself. The web client has dialled this address since the
interim ``apps/api`` backend served it; the core answered every upgrade with
403 until now (the log in #489).

The route checks ``Origin`` itself: CORS middleware does not cover WebSocket
upgrades, and the local-first promise means only the packaged webview's
origins and the dev server's may connect from a browser. A request with no
``Origin`` header is not a browser page and is accepted. The check runs before
the handshake is accepted, so a rejected origin gets an HTTP 403, not a socket.

On connect the server sends the current ``session.state`` so a reconnecting
client can resync.

One client-to-server message is acted on (issue #540):
``{"type": "turn.cancel", "turn_id"?: string}`` stops the reply being written,
as ``POST /api/sessions/{id}/turn/cancel`` does. With ``turn_id``, only when
the turn in flight is that one. Every listener is then sent ``turn.stopped``.
Anything else a client sends is read and ignored.

A socket also counts as somebody waiting for the turn in flight: a turn whose
requests and sockets have all gone is stopped after a grace period
(``services/turns_in_flight.py``).
"""
from __future__ import annotations

import json
import logging
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from convsim_core.origins import websocket_origin_allowed
from convsim_core.routers.sessions import session_logic_view, session_visible_state
from convsim_core.services.session_events import SessionEventBus
from convsim_core.services.turns_in_flight import turns_in_flight

logger = logging.getLogger(__name__)

router = APIRouter()

#: WebSocket close code for a policy violation (RFC 6455 §7.4.1).
_POLICY_VIOLATION = 1008


def _bus(websocket: WebSocket) -> SessionEventBus:
    bus = getattr(websocket.app.state, "session_bus", None)
    if bus is None:
        bus = SessionEventBus()
        websocket.app.state.session_bus = bus
    return bus


async def _act_on(websocket: WebSocket, session_id: str, text: str) -> None:
    """Act on one client message; anything but a well-formed cancel is ignored."""
    try:
        message: Any = json.loads(text)
    except ValueError:
        return
    if not isinstance(message, dict) or message.get("type") != "turn.cancel":
        return
    turn_id = message.get("turn_id")
    if turn_id is not None and not isinstance(turn_id, str):
        return
    await turns_in_flight(websocket.app).stop(session_id, "player", turn_id=turn_id)


@router.websocket("/ws/session/{session_id}")
async def session_socket(websocket: WebSocket, session_id: str) -> None:
    if not websocket_origin_allowed(websocket.headers.get("origin")):
        logger.info("session socket refused: origin %r is not a local UI", websocket.headers.get("origin"))
        # Closing before accept() answers the handshake with HTTP 403.
        await websocket.close(code=_POLICY_VIOLATION)
        return

    conn = websocket.app.state.db.connection()
    row = conn.execute(
        "SELECT session_id, scenario_id, flow_state, state_vars_json, logic_state_json, turn_count, ending_type "
        "FROM turn_sessions WHERE session_id = ?",
        (session_id,),
    ).fetchone()

    await websocket.accept()
    bus = _bus(websocket)

    if row is None:
        await bus.send_to(websocket, bus.envelope(session_id, "error", {
            "code": "SESSION_NOT_FOUND",
            "message": f"Session {session_id!r} not found",
        }))
        await websocket.close(code=_POLICY_VIOLATION, reason="Session not found")
        return

    bus.register(session_id, websocket)
    try:
        # The same meters the session's REST detail reports (issue #580):
        # the baselines alone sent a scenario's hidden variables, and the
        # ones it never plays, which the client merges into its meters.
        await bus.send_to(websocket, bus.envelope(session_id, "session.state", {
            "state": row["flow_state"],
            "state_vars": session_visible_state(websocket, row),
            "ending_type": row["ending_type"],
            # Where the scenario's logic stands (None without logic), so a
            # reconnecting client redraws its ledger and checklist.
            "logic": session_logic_view(websocket, row),
        }))
        while True:
            # Reading also keeps the connection's close frames flowing, so a
            # dropped tab is noticed.
            await _act_on(websocket, session_id, await websocket.receive_text())
    except WebSocketDisconnect:
        pass
    except Exception as exc:  # noqa: BLE001 — a socket failure must never surface as a 500
        logger.debug("session socket %s closed with %s", session_id, exc)
    finally:
        bus.unregister(session_id, websocket)
