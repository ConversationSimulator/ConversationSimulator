# SPDX-License-Identifier: Apache-2.0
"""The turn each session has in flight: one at a time, joinable, stoppable.

A turn used to run inside the request that submitted it, which left three
things impossible:

  - **The same turn could run twice** (issue #541). A client that gave up
    waiting and sent its message again started a second generation, or, once
    the first had committed, a second turn.
  - **A turn could not be stopped** (issue #540). Nothing held the work that a
    Stop, or End session, would have to cancel.
  - **An abandoned turn kept the model busy** (issue #540). With the player
    gone, the engine went on writing a reply nobody would read.

So a turn runs as a task of its own, and this registry holds it for as long as
it runs. A request for the turn *attaches* to it and waits for its result; a
second request carrying the same turn id attaches to the same task. Stopping
cancels the task, which cancels the model call it is waiting on, the turn's
own or a repair's (issue #527), and so closes the engine's stream.

In memory only, like the session locks: nothing is persisted as "in flight",
so a crash can never leave a session unable to accept a turn.

A stop that does not take
-------------------------
Cancelling a task is a request, and a request can be lost. On Python 3.10 and
3.11 ``asyncio.wait_for`` drops a cancellation that arrives just as the call
it wraps finishes, and a turn makes such calls for its model calls. The turn
then carries on as if nobody had asked. Two things make a stop stick anyway:

  - **A turn asked to stop never commits.** ``stop_reason`` is set the moment
    the stop is asked for, and the pipeline asks before it writes a row.
  - **The turn is cancelled again until it takes.** Otherwise the engine would
    write the whole reply for a turn that can no longer be saved.

Leaving is stopping
-------------------
A turn nobody is waiting for is cancelled. "Nobody" means no request attached
to it, no socket listening on its session, and nobody having asked after it by
id lately; the watcher waits a grace period for one of them to come back
before it stops the turn, because a page reload or a dropped socket is not a
decision to leave.
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Dict, Literal, Optional

logger = logging.getLogger(__name__)

#: Why a turn was stopped: the player pressed Stop, everyone left, or the
#: session was ended with the turn in flight.
StopReason = Literal["player", "left", "session_ended"]

#: How long a turn is kept running with nobody waiting for it, in seconds.
DEFAULT_ORPHAN_GRACE_S = 10.0
ORPHAN_GRACE_ENV = "CONVSIM_TURN_ORPHAN_GRACE_S"

#: How long a client that asked after a turn by id counts as still there. The
#: client asks every 15 s once it has given up on its request (issue #541);
#: three of those may be missed before the turn is taken to be abandoned.
ASKED_AFTER_PRESENCE_S = 45.0

#: How often the watcher looks at who is still there.
_WATCH_INTERVAL_S = 0.25

#: How long a stop waits for the cancelled turn to finish unwinding. It is a
#: few turns of the event loop: the model call is cancelled where it waits.
_STOP_SETTLE_S = 5.0

#: How soon a turn that was asked to stop, and is still at work, is cancelled
#: again. Long enough that a turn which took the first one has unwound.
_STOP_INSIST_S = 0.1


def orphan_grace_s() -> float:
    """The grace period, from ``CONVSIM_TURN_ORPHAN_GRACE_S`` when it is set."""
    raw = os.environ.get(ORPHAN_GRACE_ENV)
    if raw is None or not raw.strip():
        return DEFAULT_ORPHAN_GRACE_S
    try:
        return max(0.0, float(raw))
    except ValueError:
        logger.warning("%s=%r is not a number; using %s", ORPHAN_GRACE_ENV, raw, DEFAULT_ORPHAN_GRACE_S)
        return DEFAULT_ORPHAN_GRACE_S


@dataclass
class TurnInFlight:
    """One turn being worked on."""

    session_id: str
    #: The id the client gave the submit, or None when it gave none.
    turn_id: Optional[str]
    task: Optional["asyncio.Task[Any]"] = None
    #: Requests waiting on this turn's result.
    attached: int = 0
    #: Set once a stop has been asked for; the turn commits nothing after it.
    stop_reason: Optional[StopReason] = None
    #: True from the moment the turn's rows are written. A committed turn is
    #: past stopping: it is a turn of the conversation.
    committed: bool = False
    #: True once the turn's task has taken the stop and is closing its books
    #: (the stopped attempt's record, the word to the sockets). It is not
    #: cancelled again from here: that would interrupt the tidying up.
    unwinding: bool = False
    #: When somebody last asked after this turn by id (monotonic seconds).
    asked_after_at: Optional[float] = None
    #: Since when nobody has been waiting (monotonic seconds), or None.
    alone_since: Optional[float] = None

    @property
    def running(self) -> bool:
        return self.task is not None and not self.task.done()


class TurnsInFlight:
    """Every session's turn in flight, for one running app."""

    def __init__(self) -> None:
        self._turns: Dict[str, TurnInFlight] = {}
        self._watchers: "set[asyncio.Task[None]]" = set()

    def get(self, session_id: str) -> Optional[TurnInFlight]:
        """The session's turn in flight, or None when it has none running."""
        turn = self._turns.get(session_id)
        if turn is None or not turn.running:
            return None
        return turn

    def start(
        self,
        session_id: str,
        turn_id: Optional[str],
        run: Callable[[TurnInFlight], Awaitable[Any]],
        *,
        has_listeners: Callable[[], bool],
    ) -> TurnInFlight:
        """Run a turn as a task of its own and hold it until it ends.

        ``run`` is given the ``TurnInFlight`` so it can mark the commit.
        ``has_listeners`` says whether a socket is listening on the session,
        which the watcher counts as somebody waiting. The caller checks
        ``get`` first: a session has one turn in flight.
        """
        turn = TurnInFlight(session_id=session_id, turn_id=turn_id)
        task = asyncio.create_task(run(turn), name=f"turn:{session_id}")
        turn.task = task
        self._turns[session_id] = turn

        def _ended(done: "asyncio.Task[Any]") -> None:
            if self._turns.get(session_id) is turn:
                del self._turns[session_id]
            # Retrieved here so a turn whose every waiter left is not reported
            # by asyncio as an exception nobody looked at.
            if not done.cancelled():
                done.exception()

        task.add_done_callback(_ended)
        watcher = asyncio.create_task(self._watch(turn, has_listeners), name=f"turn-watch:{session_id}")
        self._watchers.add(watcher)
        watcher.add_done_callback(self._watchers.discard)
        return turn

    async def _watch(self, turn: TurnInFlight, has_listeners: Callable[[], bool]) -> None:
        """Stop ``turn`` once nobody has waited for it for the grace period."""
        grace = orphan_grace_s()
        while turn.running:
            await asyncio.sleep(_WATCH_INTERVAL_S)
            if not turn.running or turn.committed:
                continue
            if turn.stop_reason is not None:
                # Asked to stop, by this watcher or by anyone, and still here.
                self._insist(turn)
                continue
            now = time.monotonic()
            asked = turn.asked_after_at is not None and now - turn.asked_after_at < ASKED_AFTER_PRESENCE_S
            try:
                listening = has_listeners()
            except Exception:  # noqa: BLE001 — a broken bus must not stop a turn
                listening = True
            if turn.attached > 0 or listening or asked:
                turn.alone_since = None
                continue
            if turn.alone_since is None:
                turn.alone_since = now
            if now - turn.alone_since >= grace:
                logger.info(
                    "Turn for session %s stopped: nobody has waited for it for %.0f s",
                    turn.session_id, grace,
                )
                self._cancel(turn, "left")

    @staticmethod
    def _cancel(turn: TurnInFlight, reason: StopReason) -> bool:
        if not turn.running or turn.committed:
            return False
        if turn.stop_reason is None:
            turn.stop_reason = reason
            assert turn.task is not None
            turn.task.cancel()
        return True

    @staticmethod
    def _insist(turn: TurnInFlight) -> None:
        """Cancel again a turn that was asked to stop and is still at work.

        The first cancellation may have been lost (see the module's note). A
        turn that has taken it is left to finish unwinding.
        """
        if not turn.running or turn.stop_reason is None or turn.committed or turn.unwinding:
            return
        assert turn.task is not None
        turn.task.cancel()

    async def stop(
        self, session_id: str, reason: StopReason, *, turn_id: Optional[str] = None
    ) -> bool:
        """Stop the session's turn in flight; True when it was stopped.

        With ``turn_id``, only when it is that turn. A turn that has committed
        is not stopped. Returns once the cancelled turn has unwound, so by
        then the model call is cancelled, the engine's stream is closed and
        nothing of the turn will be committed. A turn that does not take the
        cancellation is cancelled again until it does.
        """
        turn = self.get(session_id)
        if turn is None or (turn_id is not None and turn.turn_id != turn_id):
            return False
        if not self._cancel(turn, reason):
            return False
        assert turn.task is not None
        deadline = time.monotonic() + _STOP_SETTLE_S
        while turn.running:
            left = deadline - time.monotonic()
            if left <= 0:
                logger.warning(
                    "Turn for session %s was asked to stop %.0f s ago and is still running",
                    session_id, _STOP_SETTLE_S,
                )
                break
            await asyncio.wait({turn.task}, timeout=min(_STOP_INSIST_S, left))
            self._insist(turn)
        # True only for a turn that left nothing behind. ``_cancel`` refuses a
        # committed turn and the pipeline refuses to commit a stopped one, so
        # this is not expected to be False here; it is what the caller tells
        # the player, and it must not be a guess.
        return not turn.committed

    def asked_after(self, session_id: str, turn_id: str) -> Optional[TurnInFlight]:
        """The turn in flight when it is ``turn_id``, noting that somebody asked."""
        turn = self.get(session_id)
        if turn is None or turn.turn_id != turn_id:
            return None
        turn.asked_after_at = time.monotonic()
        return turn

    async def shutdown(self) -> None:
        """Cancel every turn and watcher when the app closes."""
        tasks = [t.task for t in self._turns.values() if t.task is not None] + list(self._watchers)
        for task in tasks:
            task.cancel()
        for task in tasks:
            try:
                await task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass


def turns_in_flight(app: Any) -> TurnsInFlight:
    """The app's registry, created on first use.

    Normally the lifespan creates it; a test that builds the app without
    running the lifespan still gets one.
    """
    registry = getattr(app.state, "turns_in_flight", None)
    if registry is None:
        registry = TurnsInFlight()
        app.state.turns_in_flight = registry
    return registry
