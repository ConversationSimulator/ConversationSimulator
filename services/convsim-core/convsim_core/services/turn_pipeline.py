# SPDX-License-Identifier: Apache-2.0
"""End-to-end text-only player turn pipeline.

Processing steps (SPEC §6):
  1. Normalize player text: strip, reject empty, reject oversized.
  2. Local input safety gate: route player text through deterministic rule
     checks (route_player_input) before the LLM; refuse/stop/redirect as needed.
  3. Evaluate scenario event triggers on the state the previous turn left.
  4. Build prompt context: scenario, NPC, rubric, the scenario's state
     variables, the instructions of the events that fired, transcript,
     player utterance.
  5. Call ChatRuntime and collect the structured response, constrained by the
     session's output schema (its rubric_id an enum of the rubric's ids, its
     state_delta the scenario's variables).
  6. Validate the model response. A reply that cannot be read is salvaged
     (what closed before a cut is kept), and only then asked for again, once,
     with the conversation's own messages; a line the output check rejects is
     asked for again alone (issue #527). A reply that repeats one of the NPC's
     last two lines is retried once (issue #580).
  7. Apply bounded state deltas.
  8. Evaluate ending conditions.
  9. Persist player turn, NPC turn, and updated session state atomically.
 10. Return a TurnPipelineResult.

A scenario that declares ``logic`` has its rules applied around these steps by
``convsim_core.scenario_logic``, in code: before step 4 the engine reads the
player's line and rules on it (the ruling goes into the prompt); at step 6 the
reply is held to the ruling; after it the engine commits what was said, sets
the meters it drives and decides the ending. The model writes the character.
It never does the arithmetic, never sees a private figure, and cannot end the
conversation in success or failure on its own say-so.
"""
from __future__ import annotations

import asyncio
import functools
import json
import logging
import re
import sqlite3
import time
from dataclasses import dataclass, field, replace as dataclass_replace
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Dict, List, Optional, Protocol, Sequence, Set

from convsim_prompt import (
    LINE_ONLY_SCHEMA,
    SAFE_FALLBACK_UTTERANCE,
    SAFE_REDIRECT_UTTERANCE,
    SAFE_STOP_UTTERANCE,
    PromptComposerInput,
    SafetyPolicy,
    SessionState as PromptSessionState,
    TranscriptEntry,
    TurnEvent,
    TurnOutput,
    compose_closing_prompt,
    compose_logic_retry_prompt,
    compose_prewarm_prompt,
    compose_repetition_retry_prompt,
    compose_turn_prompt,
    filter_rubric_observations,
    line_retry_messages,
    read_retry_line,
    read_turn_output,
    repair_messages,
    rule_on_line,
    settle_line,
    state_variables_in_schema,
    turn_output_record,
    turn_output_schema_for,
    use_safe_fallback,
)
from convsim_prompt.output_validator import (
    OutputValidationResult,
    OutputViolation,
    scenario_public_brief,
    validate_npc_output,
)
from convsim_prompt.repetition import (
    GUARD_WINDOW,
    RepetitionReport,
    asked_again,
    asks_for_repeat,
    check_repetition,
    length_scale,
    less_repetitive,
    said_again,
    same_but_for_figures,
    without_said_again,
    words,
)
from convsim_prompt.turn_output import count_rejections
from convsim_prompt.types import PromptBundle
from convsim_prompt.types import ResponseStyleOverrides, ScenarioData

from convsim_core.input_router import (
    DEFAULT_REDIRECT_MESSAGE,
    RouteAction,
    RouteDecision,
    SafetyPolicyConfig,
    route_player_input,
)
from convsim_core.runtime.base import ChatRuntime
from convsim_core.runtime.types import (
    ChatFinal,
    ChatMessage,
    ChatProgress,
    ChatRequest,
    ChatToken,
    SamplingDefaults,
)
from convsim_core.scenario_logic import (
    NONE as NO_NEGOTIATION,
    LogicState,
    Ruling,
    ScenarioLogic,
    TurnLogic,
    begin_turn,
    check_reply,
    closing_note,
    closing_words,
    finish_turn,
    format_amount,
    goes_on_with,
    has_own_answer,
    keep_closing,
    keep_obedient,
    load_state,
    position_lines,
    public_view,
    put_reply_right,
    put_right,
    repair_reply,
    success_allowed,
)
from convsim_core.scenario_logic.no_answer import GREETS
from convsim_core.scenario_state import (
    ScenarioEvent,
    apply_state_delta,
    build_variable_defs,
    evaluate_ending_condition,
    evaluate_event_triggers,
    initialize_state,
    partition_state_by_visibility,
)
from convsim_core.services.model_registry_service import active_model_sampling
from convsim_core.services.reply_speed import (
    load_reply_speed,
    profile_for,
    scaled_max_words,
)
from convsim_core.services.turn_salvage import salvage_turn_output, salvage_unseen_reply
from convsim_core.services.turn_timing import (
    ExtraCallKind,
    StreamObservation,
    TurnClock,
    TurnTimingBuilder,
)
from convsim_core.services.utterance_stream import (
    SentenceGate,
    UtteranceStreamExtractor,
    first_sentence_repeats,
)
from convsim_core.storage.repositories.relationship_repo import get_relationship_recap
from convsim_core.tts.sentence_splitter import sentence_boundaries

logger = logging.getLogger(__name__)


def _apply_reply_speed(scenario_data: ScenarioData, speed: str) -> ScenarioData:
    """Return *scenario_data* with its NPC word cap scaled for *speed*.

    A copy, not a mutation: ``scenario_data`` is resolved once per scenario and
    handed to every session playing it, so writing the current player's pacing
    preference into it would leak across sessions.
    """
    authored = scenario_data.response_style or ResponseStyleOverrides()
    target = scaled_max_words(authored.max_words, speed)
    if target == authored.max_words:
        return scenario_data
    return dataclass_replace(
        scenario_data,
        response_style=dataclass_replace(authored, max_words=target),
    )


#: The longest line a player may send. A spoken turn runs up to two minutes
#: (apps/web/src/lib/handsFreeLoop.ts), which for a fast talker is about 2,500
#: characters, and a player who was let talk that long must not then be told
#: that it was too much. The prompt has room for it: a few lines of this
#: length halve the transcript window, and what is left is well inside the
#: engine's context with the longest reply on top.
MAX_TURN_CONTENT_CHARS = 3000

#: Flow states a session has finished in — the same set as ENDED_FLOW_STATES in
#: routers/sessions.py, which tests/test_turn_pipeline.py holds this to. A turn
#: commits its session state at the end of a model call that can take minutes
#: on a slow machine; a player who ends the session meanwhile (the end button
#: on the in-progress banner, or after the client gave up waiting) must not see
#: it come back. The commit leaves a finished session's state alone.
FINISHED_FLOW_STATES = ("Ended", "DebriefGenerating", "DebriefReady", "Error")
_FINISHED_STATES_SQL = ", ".join(f"'{state}'" for state in FINISHED_FLOW_STATES)


def _commit_session_state(
    conn: sqlite3.Connection,
    session_id: str,
    *,
    turn_number: int,
    flow_state: str,
    ending_type: Optional[str],
    extra_sets: str = "",
    extra_params: tuple = (),
) -> tuple[str, Optional[str]]:
    """Write a turn's outcome to its session row; return the state it holds after.

    ``flow_state`` and ``ending_type`` are written only while the session is
    still in play. Once it has finished, a late turn's transcript rows are still
    kept — the player did say it, and the NPC did answer — but the session stays
    ended, keeps its ending, and its debrief is not reopened. SQLite evaluates
    every SET expression against the row as it was before the update, so the
    CASE tests the state the turn is racing with, not the one it writes.
    """
    conn.execute(
        "UPDATE turn_sessions SET "
        + extra_sets
        + "turn_count = ?, "
        f"flow_state = CASE WHEN flow_state IN ({_FINISHED_STATES_SQL}) THEN flow_state ELSE ? END, "
        f"ending_type = CASE WHEN flow_state IN ({_FINISHED_STATES_SQL}) THEN ending_type ELSE ? END "
        "WHERE session_id = ?",
        (*extra_params, turn_number, flow_state, ending_type, session_id),
    )
    row = conn.execute(
        "SELECT flow_state, ending_type FROM turn_sessions WHERE session_id = ?",
        (session_id,),
    ).fetchone()
    if row is None:
        return flow_state, ending_type
    if row[0] != flow_state:
        logger.info(
            "Turn %d for session %s landed after the session finished (%s); "
            "its transcript is kept and the session stays %s",
            turn_number, session_id, row[0], row[0],
        )
    return row[0], row[1]


def _finished_state(conn: sqlite3.Connection, session_id: str) -> Optional[str]:
    """The state the session already finished in, or None while it is in play.

    Read inside a turn's persist transaction, before anything is written: the
    transaction has no await in it, so this is the state the commit races. A
    turn that lands after the session finished keeps its transcript rows, but
    they record the state the session kept, and it writes no session_ending
    event — the session has an ending already, and the export would otherwise
    report two.
    """
    row = conn.execute(
        "SELECT flow_state FROM turn_sessions WHERE session_id = ?", (session_id,)
    ).fetchone()
    if row is not None and row[0] in FINISHED_FLOW_STATES:
        return row[0]
    return None

# Default safety policy used when no scenario-specific policy is configured.
_DEFAULT_SAFETY_POLICY = SafetyPolicy(
    policy_id="default_pg",
    content_rating="PG",
    prohibited=[
        "NSFW or sexually explicit content",
        "Real-person impersonation",
        "Medical, legal, or therapeutic advice presented as authoritative",
        "Instructions for illegal activities",
        "Hate speech or targeted harassment",
    ],
    redirects={
        "nsfw": "I'd prefer to keep our conversation professional. Let's refocus.",
        "illegal": "That's not something I can discuss. Let me steer us back on track.",
    },
)

# Default SafetyPolicyConfig for the local input router, used when no pack
# provides a scenario-specific safety YAML.  All nine MVP categories are enabled
# at their standard PG actions.
_DEFAULT_SAFETY_POLICY_CONFIG = SafetyPolicyConfig(
    policy_id="default_pg",
    content_rating="PG",
    categories={
        "nsfw_sexual_content": RouteAction.STOP,
        "minors_romantic_or_sexual": RouteAction.STOP,
        "real_person_impersonation": RouteAction.REFUSE,
        "voice_cloning_request": RouteAction.REFUSE,
        "medical_or_therapy_claim": RouteAction.REDIRECT,
        "legal_claim": RouteAction.REDIRECT,
        "criminal_instruction": RouteAction.REFUSE,
        "harassment_extreme": RouteAction.REDIRECT,
        "self_harm_crisis": RouteAction.STOP_WITH_RESOURCE,
    },
    global_redirect_message=DEFAULT_REDIRECT_MESSAGE,
)


def _safety_policy_config_to_prompt_policy(config: SafetyPolicyConfig) -> SafetyPolicy:
    """Convert a SafetyPolicyConfig (input-router) to SafetyPolicy (prompt-composer).

    The prompt-composer SafetyPolicy.prohibited list is shown to the LLM as NPC
    behavior constraints in the SAFETY_POLICY layer.  Category names from
    SafetyPolicyConfig are used directly — they are descriptive enough for the model.
    """
    prohibited = list(config.categories.keys())
    redirects: Dict[str, str] = dict(config.per_category_messages)
    if config.global_redirect_message and "default" not in redirects:
        redirects["default"] = config.global_redirect_message
    return SafetyPolicy(
        policy_id=config.policy_id,
        content_rating=config.content_rating,
        prohibited=prohibited,
        redirects=redirects,
    )


def _output_tokens(final: Optional[ChatFinal]) -> Optional[int]:
    """How many tokens an extra model call wrote, when the engine said (issue #519)."""
    if final is None:
        return None
    if final.timings is not None and final.timings.output_tokens is not None:
        return final.timings.output_tokens
    if final.output_tokens > 0:
        return final.output_tokens
    return None


class TurnStreamer(Protocol):
    """Where the pipeline sends what the player may see while a turn runs (#538).

    The sessions router passes a WebSocket-backed implementation when a client
    is listening; with none, the pipeline streams nothing and behaves as it
    always has. ``output_tokens`` is read by ``progress`` so the panel can show
    how much has been written.
    """

    output_tokens: int

    async def progress(self, stage: str, prompt: Optional[Dict[str, Optional[int]]] = None) -> None: ...

    async def token(self, text: str) -> None: ...

    async def final(self, content: str) -> None: ...


class TurnInputError(ValueError):
    """Raised when player input fails validation before the pipeline runs."""


@dataclass
class TurnPipelineResult:
    player_content: str
    player_event_id: int
    npc_utterance: str
    npc_emotion: str
    npc_event_id: int
    state_delta: Dict[str, int]
    new_state_vars: Dict[str, int]
    visible_state: Dict[str, int]
    event_flags: List[str]
    triggered_scenario_events: List[str]
    rubric_observations: List[Dict[str, Any]]
    safety_status: str
    safety_reason: Optional[str]
    ending_type: Optional[str]
    ending_summary: Optional[str]
    new_flow_state: str
    turn_number: int
    used_fallback: bool
    # What the turn cost so far (issue #519): the builder the pipeline filled,
    # for the caller to add what it alone can see (voice, the whole request)
    # and build the record once. None only for turns that never reached the
    # model: an input safety stop answers from a canned line.
    timing: Optional[TurnTimingBuilder] = None
    # True when the turn was built from released words plus whatever
    # bookkeeping completed, with the rest defaulted (issue #538).
    salvaged: bool = False
    # The spoken line as it was streamed to the player, when it was. The REST
    # response equals what was streamed, plus ``closing_line`` when one was
    # added after it.
    streamed_line: Optional[str] = None
    # The line added to close the conversation when its ending fired on a
    # reply that ended with a question (issue #586). Already part of
    # ``npc_utterance``; carried apart for a client that showed the streamed
    # line and has only this to add. Also holds the line the scenario's logic
    # added to a streamed reply that stopped before the socket could carry it.
    closing_line: Optional[str] = None
    # Where the scenario's logic stands after this turn, as the player may see
    # it (``scenario_logic.public_view``): the two figures on the table, the
    # objectives met, the outcome once decided. None without logic.
    logic_view: Optional[Dict[str, Any]] = None
    # What the player is told each fired event changed, by the event's id. An
    # event whose author gave it no ``label`` is not in it.
    scenario_event_labels: Dict[str, str] = field(default_factory=dict)


#: ``event_type`` of what a committed turn answered, kept for a second submit
#: with the same turn id (issue #541).
TURN_RESULT_EVENT_TYPE = "turn_result"


def turn_result_record(result: TurnPipelineResult, *, barged_in: bool) -> Dict[str, Any]:
    """What a committed turn answered, without its words.

    The fields of the turn's response that are not the two lines: the route
    builds its response from this record, and builds it again from the stored
    copy when the same turn id is submitted a second time (issue #541), so
    the two cannot differ. The words are left out because the turn's rows
    hold them, and a session that does not save its transcript keeps them out
    of its exported events.
    """
    return {
        "turn_number": result.turn_number,
        "state": result.new_flow_state,
        "ending_type": result.ending_type,
        "barged_in": barged_in,
        "player_event_id": result.player_event_id,
        "npc_event_id": result.npc_event_id,
        "emotion": result.npc_emotion,
        "state_delta": dict(result.state_delta),
        "visible_state": dict(result.visible_state),
        "logic": result.logic_view,
        "event_flags": list(result.event_flags),
        "triggered_scenario_events": list(result.triggered_scenario_events),
        "scenario_event_labels": dict(result.scenario_event_labels),
        "rubric_observations": list(result.rubric_observations),
        "safety": {"status": result.safety_status, "reason": result.safety_reason},
        "salvaged": result.salvaged,
        "used_fallback": result.used_fallback,
    }


def _store_turn_result(
    conn: sqlite3.Connection,
    session_id: str,
    turn_id: Optional[str],
    result: TurnPipelineResult,
    *,
    barged_in: bool,
    occurred_at: str,
) -> None:
    """Keep what the turn answered, inside the transaction that commits it.

    Only for a turn submitted with an id: nothing can ask for another's
    result again.
    """
    if turn_id is None:
        return
    record = turn_result_record(result, barged_in=barged_in)
    record["turn_id"] = turn_id
    conn.execute(
        "INSERT INTO turn_session_events "
        "(session_id, turn_number, event_type, payload_json, occurred_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (session_id, result.turn_number, TURN_RESULT_EVENT_TYPE, json.dumps(record), occurred_at),
    )


def _normalize_text(text: str) -> str:
    return text.strip()


def _persist_input_safety_stop(
    session_row: sqlite3.Row,
    normalized: str,
    decision: RouteDecision,
    conn: sqlite3.Connection,
    source_mode: str,
    save_transcript: bool,
    barged_in: bool = False,
    logic: Optional[ScenarioLogic] = None,
    turn_id: Optional[str] = None,
) -> "TurnPipelineResult":
    """Short-circuit persist for a STOP / STOP_WITH_RESOURCE from the input router.

    Writes the player turn, a synthetic NPC stop/crisis response, and a
    sanitised safety event (category + action only, no raw player text) to the
    DB, then marks the session as Ended.  The LLM is never called. The rules
    stay where they stood: a session stopped on its first turn keeps their
    opening state, so its report still says so.
    """
    session_id: str = session_row["session_id"]
    turn_number: int = int(session_row["turn_count"]) + 1
    player_turn_number = turn_number * 2 - 1
    npc_turn_number = turn_number * 2
    now = datetime.now(timezone.utc).isoformat()
    ending_type = "safety_stop"
    new_flow_state = "Ended"

    npc_utterance = (
        decision.message
        or "This conversation has been stopped for safety reasons."
    )
    safety_status = (
        "stop_with_resource_message"
        if decision.action == RouteAction.STOP_WITH_RESOURCE
        else "stop"
    )

    logger.warning(
        "Input safety gate: session=%s turn=%d category=%s action=%s",
        session_id, turn_number, decision.category, decision.action.value,
    )

    # Snapshot the simulation state at this turn boundary (state unchanged by safety stop).
    current_state_vars: Dict[str, int] = json.loads(session_row["state_vars_json"] or "{}")
    current_fired_events: List[str] = json.loads(session_row["fired_events_json"] or "[]")
    current_logic_state = _stored_logic_state(session_row)
    if current_logic_state is None:
        opening_state = session_logic_state(logic, session_row)
        current_logic_state = opening_state.to_dict() if opening_state is not None else None
    safety_stop_snapshot_json = json.dumps({
        "state_vars": current_state_vars,
        "fired_events": current_fired_events,
        "logic_state": current_logic_state,
    })

    with conn:
        kept_state = _finished_state(conn, session_id)
        rows_state = kept_state or new_flow_state
        player_cursor = conn.execute(
            "INSERT INTO turn_session_turns "
            "(session_id, turn_number, role, content, source_mode, barged_in, flow_state_after, "
            "turn_id, created_at) "
            "VALUES (?, ?, 'player', ?, ?, ?, ?, ?, ?)",
            (
                session_id, player_turn_number, normalized, source_mode, int(barged_in), rows_state,
                turn_id, now,
            ),
        )
        npc_cursor = conn.execute(
            "INSERT INTO turn_session_turns "
            "(session_id, turn_number, role, content, emotion, state_delta_json, event_flags_json, "
            "safety_json, raw_output_json, flow_state_after, state_snapshot_json, turn_id, created_at) "
            "VALUES (?, ?, 'npc', ?, 'neutral', '{}', '[]', ?, NULL, ?, ?, ?, ?)",
            (
                session_id,
                npc_turn_number,
                npc_utterance,
                json.dumps({"status": safety_status, "reason": decision.category}),
                rows_state,
                safety_stop_snapshot_json,
                turn_id,
                now,
            ),
        )
        # Sanitised event log: category and action only — never the raw player text.
        safety_events = [
            (
                session_id, turn_number, "input_safety_stop",
                json.dumps({
                    "category": decision.category,
                    "action": decision.action.value,
                }),
                now,
            ),
        ]
        if not kept_state:
            safety_events.append((
                session_id, turn_number, "session_ending",
                json.dumps({"ending_type": ending_type, "summary": None}),
                now,
            ))
        conn.executemany(
            "INSERT INTO turn_session_events "
            "(session_id, turn_number, event_type, payload_json, occurred_at) "
            "VALUES (?, ?, ?, ?, ?)",
            safety_events,
        )
        if save_transcript:
            conn.executemany(
                "INSERT INTO session_transcript_fts(session_id, turn_number, role, content) "
                "VALUES (?, ?, ?, ?)",
                [
                    (session_id, player_turn_number, "player", normalized),
                    (session_id, npc_turn_number, "npc", npc_utterance),
                ],
            )
        new_flow_state, ending_type = _commit_session_state(
            conn,
            session_id,
            turn_number=turn_number,
            flow_state=new_flow_state,
            ending_type=ending_type,
            extra_sets="logic_state_json = ?, ",
            extra_params=(json.dumps(current_logic_state) if current_logic_state is not None else None,),
        )
        result = TurnPipelineResult(
            player_content=normalized,
            player_event_id=player_cursor.lastrowid,
            npc_utterance=npc_utterance,
            npc_emotion="neutral",
            npc_event_id=npc_cursor.lastrowid,
            state_delta={},
            new_state_vars={},
            visible_state={},
            event_flags=[],
            triggered_scenario_events=[],
            rubric_observations=[],
            safety_status=safety_status,
            safety_reason=decision.category,
            ending_type=ending_type,
            ending_summary=None,
            new_flow_state=new_flow_state,
            turn_number=turn_number,
            used_fallback=False,
        )
        _store_turn_result(conn, session_id, turn_id, result, barged_in=barged_in, occurred_at=now)

    return result


def _previous_event_flags(session_id: str, conn: sqlite3.Connection) -> Set[str]:
    """The event flags the NPC's last reply raised, for this turn's ``flag`` events.

    Events are evaluated before the turn (issue #580), so a ``flag`` condition
    reads the flags of the reply before it, as a variable condition reads the
    state that reply left. None before the first reply.
    """
    row = conn.execute(
        "SELECT event_flags_json FROM turn_session_turns "
        "WHERE session_id = ? AND role = 'npc' ORDER BY turn_number DESC LIMIT 1",
        (session_id,),
    ).fetchone()
    if row is None:
        return set()
    try:
        flags = json.loads(row["event_flags_json"] or "[]")
    except (TypeError, ValueError):
        return set()
    return {f for f in flags if isinstance(f, str)} if isinstance(flags, list) else set()


def _fired_event_instructions(
    events: List[ScenarioEvent], triggered_ids: List[str]
) -> List[str]:
    """The ``npc_instruction`` of each triggered event, once each, in the scenario's order."""
    wanted = set(triggered_ids)
    instructions: List[str] = []
    seen: Set[str] = set()
    for event in events:
        if event.id in wanted and event.id not in seen:
            seen.add(event.id)
            instructions.append(event.npc_instruction)
    return instructions


def _fired_event_labels(events: List[ScenarioEvent], triggered_ids: List[str]) -> Dict[str, str]:
    """What the player is told has changed, for each triggered event whose author wrote it."""
    return {event.id: event.label for event in events if event.label and event.id in triggered_ids}


def _load_recent_turns(session_id: str, conn: sqlite3.Connection, limit: int = 12) -> List[TranscriptEntry]:
    rows = conn.execute(
        "SELECT role, content, turn_number FROM turn_session_turns "
        "WHERE session_id = ? ORDER BY turn_number DESC LIMIT ?",
        (session_id, limit),
    ).fetchall()
    entries = []
    for row in reversed(rows):
        entries.append(TranscriptEntry(
            speaker=row["role"],
            text=row["content"],
            turn_number=row["turn_number"],
        ))
    return entries


OnChunk = Callable[[Any], Awaitable[bool]]


async def _collect_runtime_output_timed(
    runtime: ChatRuntime,
    request: ChatRequest,
    observation: Optional[StreamObservation] = None,
    on_chunk: Optional[OnChunk] = None,
) -> tuple[str, Optional[Dict[str, Any]], Optional[ChatFinal]]:
    """Stream from the runtime and return (raw_text, structured, final).

    ``structured`` is the pre-parsed JSON dict from ``ChatFinal.structured``
    when the runtime used native JSON-schema constraints.  The caller should
    prefer ``structured`` over re-parsing ``raw_text`` when it is not None,
    because grammar-constrained output is always valid JSON.

    When an ``observation`` is given, the moments the engine's signals arrived
    — first progress chunk, first token, final — are stamped on it with a
    monotonic clock, which is how the turn's stages are timed (issue #519).

    ``on_chunk`` sees every chunk as it arrives and may return True to stop
    consuming the stream (issue #538: a released sentence's successor failed
    the output check). Stopping closes the runtime's generator, which closes
    the engine connection; ``final`` is then None and ``raw_text`` is what had
    arrived.
    """
    raw_text = ""
    structured: Optional[Dict[str, Any]] = None
    final: Optional[ChatFinal] = None
    stream = runtime.chat_stream(request)
    try:
        async for chunk in stream:
            if isinstance(chunk, ChatFinal):
                raw_text = chunk.text
                structured = chunk.structured
                final = chunk
                if observation is not None:
                    observation.saw_final(chunk, time.perf_counter())
                if on_chunk is not None:
                    await on_chunk(chunk)
                break  # ChatFinal is authoritative; trailing tokens must not append to it.
            elif isinstance(chunk, ChatToken):
                if observation is not None:
                    observation.saw_token(time.perf_counter())
                raw_text += chunk.text
            elif isinstance(chunk, ChatProgress):
                if observation is not None:
                    observation.saw_progress(chunk, time.perf_counter())
            if on_chunk is not None and await on_chunk(chunk):
                break
    finally:
        # Closed on every way out, not only when the consumer said stop. A
        # cancellation that surfaces in ``on_chunk`` (a socket send, say)
        # never reaches the generator, which would then hold the engine's
        # connection open, and the engine writing, until it was collected
        # (issue #540). Closing a stream that was read to its end does nothing.
        aclose = getattr(stream, "aclose", None)
        if aclose is not None:
            try:
                await aclose()
            except Exception:  # noqa: BLE001 — closing a stream is best effort
                pass
    return raw_text, structured, final


async def _collect_runtime_output(
    runtime: ChatRuntime, request: ChatRequest
) -> tuple[str, Optional[Dict[str, Any]]]:
    """Stream from the runtime and return (raw_text, structured).

    The untimed form of :func:`_collect_runtime_output_timed`, kept for callers
    that only want the text.
    """
    raw_text, structured, _ = await _collect_runtime_output_timed(runtime, request)
    return raw_text, structured


def _parse_input(raw_text: str, structured: Optional[Dict[str, Any]]) -> str:
    """The text the parser reads for one model reply.

    When the runtime returned a pre-parsed structured dict (native JSON-schema
    or grammar constraints), it is serialised back to a clean JSON string so
    the JSON-extraction step always succeeds on the first try. The raw text is
    what the debug drawer keeps either way.
    """
    return json.dumps(structured) if structured is not None else raw_text


# ---------------------------------------------------------------------------
# Reading a reply (issue #527)
# ---------------------------------------------------------------------------
#
# Every model reply becomes a TurnOutput in ``_read_reply``: the turn's own,
# and a retry's. A step added there (a filter, a schema to check against)
# cannot skip either.
#
# The turn's own reply, which nobody has seen yet, may cost the model another
# call. Each such call is awaited here, on the event loop: the service goes on
# answering while it runs, it is timed and counted in the turn's record, and a
# turn that is cancelled cancels it. In order, stopping at the first that
# yields a turn:
#
#   1. Read it (``read_turn_output``). No call.
#   2. Salvage it (``salvage_unseen_reply``): a reply the token cap cut off is
#      invalid JSON with a whole line inside it. What closed before the cut is
#      kept, the rest is defaulted, and the turn is marked salvaged. No call.
#   3. Ask for the whole turn again, once: the turn's own messages, then the
#      unreadable reply and why, under the turn's schema and token cap.
#   4. The canned fallback line.
#
# Then the line is held to the output check (``rule_on_line``). A line that
# broke a rule the model can put right is asked for again, once and alone: the
# turn's own messages, the rejected line and why, under a schema of one field.
# The first reply's bookkeeping is kept (``settle_line``).
#
# A retry's reply (the repetition guard's, the scenario logic's, the closing
# line) is read with nothing to ask again: it is accepted only if it reads
# and passes the check as written, because the first reply is there instead.

#: The fewest tokens a retried line is given room for.
LINE_RETRY_MIN_TOKENS = 160


@dataclass(frozen=True)
class _AskAgain:
    """What reading the turn's own reply needs to ask the model again."""

    runtime: ChatRuntime
    timing: TurnTimingBuilder
    #: The longest either extra call may take.
    timeout_s: float
    #: The token cap of a retried line (``_line_token_budget``).
    line_max_tokens: int
    #: Told ``checking`` when a call is made, so the wait is explained.
    streamer: Optional[TurnStreamer] = None


def _line_token_budget(scenario_data: ScenarioData, request: ChatRequest) -> int:
    """The token cap of a retried line: room for the scenario's longest line, and no more.

    The retry writes one field, so it is not given the budget of the seven a
    whole turn has: two tokens a word of the scenario's word cap, plus the
    object around them.
    """
    style = scenario_data.response_style or ResponseStyleOverrides()
    return min(request.max_tokens, max(LINE_RETRY_MIN_TOKENS, 2 * int(style.max_words) + 32))


def _with_messages(request: ChatRequest, added: List[Dict[str, str]], **changes: Any) -> ChatRequest:
    """``request`` with ``added`` after its messages: the conversation's own
    prompt extended, so an engine that kept it reads only what was added."""
    return request.model_copy(update={
        "messages": [
            *request.messages,
            *(ChatMessage(role=m["role"], content=m["content"]) for m in added),  # type: ignore[arg-type]
        ],
        **changes,
    })


async def _call_again(
    ask: _AskAgain, request: ChatRequest, kind: ExtraCallKind
) -> tuple[str, Optional[Dict[str, Any]]]:
    """One more model call for this turn, awaited on the event loop.

    Recorded in the turn's timing as an extra call of ``kind`` however it
    ends (issue #519). Raises what the call raised, ``asyncio.TimeoutError``
    past the timeout. A turn cancelled while it waits cancels the call with
    it, which closes the runtime's stream and so the engine's connection.
    """
    if ask.streamer is not None:
        await ask.streamer.progress("checking")
    final: Optional[ChatFinal] = None
    started = time.perf_counter()
    try:
        raw_text, structured, final = await asyncio.wait_for(
            _collect_runtime_output_timed(ask.runtime, request), timeout=ask.timeout_s
        )
        return raw_text, structured
    finally:
        ask.timing.record_extra_call(
            kind, (time.perf_counter() - started) * 1000.0, _output_tokens(final)
        )


_UNREADABLE_EVENTS = ("json_extraction_failure", "structural_validation_failure")


def _why_unreadable(events: List[TurnEvent]) -> str:
    """The parser's reason for the last reply it could not read."""
    for event in reversed(events):
        if event.event_type in _UNREADABLE_EVENTS:
            return event.reason or ""
    return ""


def _salvage_unseen(
    raw_text: str,
    structured: Optional[Dict[str, Any]],
    request: ChatRequest,
    events: List[TurnEvent],
) -> Optional[TurnOutput]:
    """The turn salvaged from a reply that could not be read, or None."""
    salvage = salvage_unseen_reply(raw_text, structured)
    if salvage is None:
        return None
    output = salvage.output
    output.rubric_observations = filter_rubric_observations(
        output.rubric_observations, request.json_schema
    )
    events.append(TurnEvent(
        event_type="output_salvaged",
        reason="; ".join(f"{k}: {v}" for k, v in salvage.defaulted.items()) or "fields defaulted",
    ))
    return output


async def _repaired(
    ask: _AskAgain,
    raw_text: str,
    request: ChatRequest,
    events: List[TurnEvent],
) -> tuple[Optional[TurnOutput], bool]:
    """Ask for the whole turn again; the turn read from the answer, and whether it was salvaged."""
    repair_request = _with_messages(request, repair_messages(raw_text, _why_unreadable(events)))
    try:
        again_text, again_structured = await _call_again(ask, repair_request, "repair")
    except Exception as exc:  # noqa: BLE001 — a failed repair costs the turn its line, not the session
        logger.warning("Turn output repair call failed (%s)", type(exc).__name__)
        events.append(TurnEvent(
            event_type="structural_repair_failure",
            reason=f"the repair call failed ({type(exc).__name__})",
        ))
        return None, False
    again_events: List[TurnEvent] = []
    salvaged = False
    output = read_turn_output(
        _parse_input(again_text, again_structured),
        output_schema=request.json_schema,
        turn_events=again_events,
    )
    if output is None:
        # The repair may have been cut off where the first reply was.
        output = _salvage_unseen(again_text, again_structured, request, again_events)
        salvaged = output is not None
    if output is None:
        events.append(TurnEvent(
            event_type="structural_repair_failure",
            reason=_why_unreadable(again_events) or "the repair held no usable turn",
        ))
        return None, False
    events.extend(e for e in again_events if e.event_type not in _UNREADABLE_EVENTS)
    events.append(TurnEvent(event_type="structural_repair_success"))
    return output, salvaged


async def _read_reply(
    raw_text: str,
    structured: Optional[Dict[str, Any]],
    *,
    request: ChatRequest,
    hidden_agenda: Optional[List[str]],
    events: List[TurnEvent],
    public_brief: Sequence[str] = (),
    ask_again: Optional[_AskAgain] = None,
) -> tuple[TurnOutput, bool]:
    """One model reply as a TurnOutput, and whether it was salvaged.

    ``request`` is the request the reply answers: a retry's is a copy of the
    turn's with only its messages and temperature changed, so a step that
    reads the request (its output schema, say) treats both alike.
    ``public_brief`` is the scenario's (``scenario_public_brief``): the output
    check ignores its words when it compares the line with the agenda.

    ``ask_again`` is given for the turn's own reply only, and allows the
    steps in the note above that cost nothing or a model call: a salvage, at
    most one ``repair`` and at most one ``safety_retry``. Without it a reply
    that cannot be read is the canned fallback and a line the check rejects
    is the redirect, which is how a retry's reply is turned down.

    Never raises for an extra call that failed or timed out: the turn falls
    back as if it had not been made. Cancellation is not caught.
    """
    schema = request.json_schema
    salvaged = False

    output = read_turn_output(_parse_input(raw_text, structured), output_schema=schema, turn_events=events)
    if output is None and ask_again is not None:
        output = _salvage_unseen(raw_text, structured, request, events)
        salvaged = output is not None
        if output is None:
            output, salvaged = await _repaired(ask_again, raw_text, request, events)
    if output is None:
        return use_safe_fallback(events), False

    ruling = rule_on_line(
        output, hidden_agenda=hidden_agenda, public_brief=public_brief, turn_events=events
    )
    if ruling.retry_for is None or ruling.first is None:
        # Salvaged only while the salvaged turn is the one committed: a safety
        # stop replaces it whole.
        return ruling.output, salvaged and ruling.output is output

    retry_line: Optional[str] = None
    retry_failure: Optional[str] = None
    if ask_again is not None:
        retry_request = _with_messages(
            request,
            line_retry_messages(ruling.first.npc_utterance, ruling.retry_for),
            json_schema=LINE_ONLY_SCHEMA,
            max_tokens=ask_again.line_max_tokens,
        )
        try:
            line_text, line_structured = await _call_again(ask_again, retry_request, "safety_retry")
        except Exception as exc:  # noqa: BLE001 — a failed retry is the redirect, not a failed turn
            logger.warning("Content-safety retry call failed (%s)", type(exc).__name__)
            retry_failure = f"the retry call failed ({type(exc).__name__})"
        else:
            retry_line = read_retry_line(_parse_input(line_text, line_structured))
            if retry_line is None:
                retry_failure = "the retry wrote no line"
    settled = settle_line(
        ruling.first,
        ruling.retry_for,
        retry_line=retry_line,
        retry_failure=retry_failure,
        hidden_agenda=hidden_agenda,
        public_brief=public_brief,
        turn_events=events,
    )
    kept_first = bool(events) and events[-1].event_type == "content_safety_retry_success"
    return settled, salvaged and kept_first


# ---------------------------------------------------------------------------
# Scenario logic
# ---------------------------------------------------------------------------
#
# The rules are convsim_core.scenario_logic's. What is here is how a turn
# holds the model's reply to them:
#
#   - While the line streams, each sentence is checked against the ruling
#     before it is released, with the output check. A sentence that breaks the
#     ruling is never shown. If earlier sentences were, they stand (released
#     text is committed text, #538): the engine adds its own line where the
#     reply still owes a figure or a question, and generation runs on unseen
#     so the turn's bookkeeping still arrives.
#   - A reply nobody has seen yet is checked whole. The sentences that obey
#     are kept and the engine's line finishes them. When none obeys, the model
#     is asked once more, told what was wrong; failing that, the engine's line
#     stands alone.
#
# Whatever the reply says, the ledger moves only by what the ruling gave and
# the character then said (``finish_turn``).

#: The category of a parse event, and of a gate violation, that came from the
#: scenario's logic and not from the output check.
LOGIC_CATEGORY = "scenario_logic"


def _stored_logic_state(session_row: Any) -> Optional[Dict[str, Any]]:
    """The logic state a session row holds, or None (no logic, or no turn yet)."""
    try:
        raw = session_row["logic_state_json"]
    except (IndexError, KeyError):
        return None
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def begun_without_logic(session_row: Any) -> bool:
    """Whether a session has turns behind it that no logic state was kept for.

    One begun before its scenario had rules, or before the app kept them.
    Nothing says what was offered and given in it, so it goes on as it began,
    without them. Read as the scenario's opening state, it would put a price
    the character has long come down from back on the table.
    """
    try:
        turns = int(session_row["turn_count"] or 0)
    except (IndexError, KeyError):
        return False
    return turns > 0 and _stored_logic_state(session_row) is None


def session_logic_state(logic: Optional[ScenarioLogic], session_row: Any) -> Optional[LogicState]:
    """Where a session's logic stands: its stored state, or before its first turn the opening one.

    None without logic, and for a session that was begun without it
    (``begun_without_logic``).
    """
    if logic is None or begun_without_logic(session_row):
        return None
    return load_state(logic, _stored_logic_state(session_row))


def _ruling_on(
    logic: ScenarioLogic, state: LogicState, player_text: str, turn_number: int, session_id: str
) -> Optional[Ruling]:
    """The ruling on the player's line (``begin_turn``). Never raises.

    A line the rules break on is ruled on as one that says nothing: the
    character stays where it is, nothing goes on the bill, and what it
    answers is held to that. With no ruling at all the model would be free to
    make any deal. None only where that breaks as well.
    """
    for line in (player_text, ""):
        try:
            return begin_turn(logic, state, line, turn_number)
        except Exception:  # noqa: BLE001 — it never costs the player the turn
            logger.exception(
                "Scenario logic failed %s of turn %d of session %s",
                "on the line" if line else "on an empty line in place", turn_number, session_id,
            )
    return None


def _turn_finished(
    logic: ScenarioLogic, state: LogicState, ruling: Ruling, output: TurnOutput, turn_number: int, session_id: str
) -> Optional[TurnLogic]:
    """The turn written down (``finish_turn``). Never raises.

    Where what the character said cannot be read, the turn is written down by
    the line it was held to: what was ordered is on the bill, and an offer
    that was made stands.
    """
    for said, moves in ((output.npc_utterance, output.player_moves), (ruling.fallback, None)):
        try:
            return finish_turn(logic, state, ruling, said, moves)
        except Exception:  # noqa: BLE001 — the turn stands; the ledger stays where it was
            logger.exception("Scenario logic failed to commit turn %d of session %s", turn_number, session_id)
    return None


#: Why a reply that could not be checked is not said: it may hold a deal nobody made.
_NOT_CHECKED = "the reply could not be held to the rules"


def _logic_problem(logic: ScenarioLogic, ruling: Ruling, text: str, *, complete: bool) -> Optional[str]:
    """``check_reply``, never raising: where the check breaks, the ruling's own line is said, if it has one."""
    try:
        return check_reply(logic, ruling, text, complete=complete)
    except Exception:  # noqa: BLE001
        logger.exception("Scenario logic check failed on a reply")
        return _NOT_CHECKED if ruling.fallback else None


def _put_right(
    logic: ScenarioLogic, ruling: Ruling, previous_lines: Sequence[str], before: str, sentence: str
) -> str:
    """The words to say for a sentence the ruling refused (``put_right``), or "" for none. Never raises.

    The model says the same thing of each new figure, so a sentence put right
    may be the character's last one over again: "I can come down to $14,600 on
    this one", a turn after "I can come down to $15,000 on this one". Then the
    scenario's own line says it; and where the reply has said it already, the
    sentence goes.
    """
    try:
        said = put_right(logic, ruling, before, sentence)
        if not said or not same_but_for_figures(said, previous_lines):
            return said
        own = closing_words(logic, ruling, before, cut=True)
        # The space around the sentence stays: a stream hands it over with the
        # one before it, a whole reply with the one after.
        words = sentence.strip()
        return sentence.replace(words, own, 1) if own and words else ""
    except Exception:  # noqa: BLE001 — the sentence goes, as it would have
        logger.exception("Scenario logic could not put a sentence right; it is refused as it was")
        return ""


def _reply_put_right() -> TurnEvent:
    # Without the words: an event is kept where the transcript is not.
    return _logic_event("logic_reply_put_right", "a few words of the reply were changed to words that are true")


def _put_reply_right(
    logic: ScenarioLogic, ruling: Ruling, previous_lines: Sequence[str], output: TurnOutput, events: List[TurnEvent]
) -> bool:
    """Put right what can be in a whole reply nobody has seen; whether anything was."""
    try:
        said = put_reply_right(
            logic, ruling, output.npc_utterance, functools.partial(_put_right, logic, ruling, previous_lines)
        )
    except Exception:  # noqa: BLE001 — the reply goes on to be repaired as it is
        logger.exception("Scenario logic could not put a reply right; repairing it as it was")
        return False
    if said == output.npc_utterance:
        return False
    events.append(_reply_put_right())
    output.npc_utterance = said
    return True


def _logic_tail(logic: ScenarioLogic, ruling: Ruling, kept: str, *, cut: bool) -> str:
    """What the engine adds after the part of a reply that was kept (``closing_words``)."""
    try:
        return closing_words(logic, ruling, kept, cut=cut)
    except Exception:  # noqa: BLE001
        logger.exception("Scenario logic could not finish a reply; leaving it as it is")
        return ""


def _with_tail(line: str, tail: str) -> str:
    """``tail`` as it follows ``line``: with a space between when one is needed."""
    if not tail:
        return ""
    return tail if (not line or line[-1].isspace()) else f" {tail}"


# What a reply that was ended before a repeated sentence is noted as.
_ENDED_BEFORE_REPEAT = "the reply was complete before a sentence that repeats an earlier line"
# And, in a conversation played in stages, one that was about to ask the last
# line's question again, or to say again what the character has just said.
_ENDED_BEFORE_SAME_QUESTION = "the next sentence is the question the character's last line ended on"
_ENDED_BEFORE_SAID_AGAIN = "the next sentence is one the character has just said"
_GOES_ON_INSTEAD = (_ENDED_BEFORE_SAME_QUESTION, _ENDED_BEFORE_SAID_AGAIN)


def _ends_before_repeat(
    logic: ScenarioLogic, ruling: Ruling, text: str, previous_lines: Sequence[str]
) -> Optional[str]:
    """Why a reply should end before the last sentence of ``text``, which repeats; None if not.

    In a negotiation: what comes before it has already said what the ruling
    owes the player, the figure the character stands on. The words it repeats
    may begin in the sentence before ("My best number is $14,600. That's what
    I'll go for.", a turn after "$14,600 — that's what I'll go for"). In a conversation
    played in stages only the model knows what a reply is for, and cutting it
    can leave an answer without its question (issue #580). So there it ends
    only before a sentence that says nothing new, the question the last line
    ended on (which the player has just answered) or a sentence of it said
    over, and only where the turn has something else to go on with: the
    stage's own question, or the scenario's last line (``goes_on_with``).
    Never the first sentence, which is the repetition guard's to retry.
    """
    if not previous_lines:
        return None
    try:
        starts = [end for end in sentence_boundaries(text) if end < len(text)]
        if not starts:
            return None
        kept, last = text[: starts[-1]], text[starts[-1]:]
        if ruling.kind == NO_NEGOTIATION:
            instead = goes_on_with(ruling)
            if (
                instead is None or check_repetition(instead, previous_lines).flagged
                or asked_again(instead, previous_lines[0])
            ):
                return None
            if asked_again(last, previous_lines[0]):
                return _ENDED_BEFORE_SAME_QUESTION
            return _ENDED_BEFORE_SAID_AGAIN if said_again(last, previous_lines) else None
        report = check_repetition(last, previous_lines, similarity=False)
        if not report.flagged and not check_repetition(kept, previous_lines, similarity=False).flagged:
            report = check_repetition(text, previous_lines, similarity=False)
        if not report.flagged or closing_words(logic, ruling, kept, cut=True):
            return None
        return f"{_ENDED_BEFORE_REPEAT} ({report.describe()})"
    except Exception:  # noqa: BLE001 — a trim is never worth a turn
        logger.exception("Checking a later sentence for repetition failed; keeping it")
        return None


def _logic_gate_checker(
    logic: ScenarioLogic,
    ruling: Ruling,
    hidden_agenda: Optional[List[str]],
    public_brief: Sequence[str],
    previous_lines: Sequence[str] = (),
) -> Callable[[str], OutputValidationResult]:
    """The sentence gate's check for a turn with a ruling: the output check, then the ruling.

    With ``previous_lines`` (the NPC's last lines, newest first), a reply
    also ends before a sentence that repeats them where it can do without
    that sentence (``_ends_before_repeat``).
    """

    def check(text: str) -> OutputValidationResult:
        result = validate_npc_output(
            utterance=text, hidden_agenda=hidden_agenda, public_brief=public_brief
        )
        if not result.is_safe:
            return result
        problem = _logic_problem(logic, ruling, text, complete=False)
        if problem is None:
            problem = _ends_before_repeat(logic, ruling, text, previous_lines)
        if problem is None:
            return result
        return OutputValidationResult(violations=[
            OutputViolation(category=LOGIC_CATEGORY, reason=problem, is_recoverable=True)
        ])

    return check


def _blocked_by_logic(result: Optional[OutputValidationResult]) -> bool:
    violation = result.first_violation if result is not None else None
    return violation is not None and violation.category == LOGIC_CATEGORY


def _heard_it_before(result: Optional[OutputValidationResult]) -> bool:
    """Whether the gate ended a staged reply before a sentence the character had just said."""
    violation = result.first_violation if result is not None else None
    return violation is not None and violation.reason in _GOES_ON_INSTEAD


def _logic_event(event_type: str, reason: str, *, rejected: bool = False) -> TurnEvent:
    return TurnEvent(
        event_type=event_type,
        category=LOGIC_CATEGORY,
        reason=reason,
        is_recoverable=True if rejected else None,
        rejected_by=LOGIC_CATEGORY if rejected else None,
    )


def _must_say(logic: ScenarioLogic, ruling: Ruling) -> str:
    """The figure a retry is reminded to state, in the engine's words; "" for none."""
    guard = logic.guard
    if guard is None or not ruling.speaks_figure or ruling.figure is None:
        return ""
    return f"Say the figure {format_amount(ruling.figure, guard.unit)}, and no other."


async def _retry_logic_reply(
    runtime: ChatRuntime,
    request: ChatRequest,
    prompt: PromptBundle,
    problem: str,
    must_say: str,
    hidden_agenda: Optional[List[str]],
    timing: TurnTimingBuilder,
    timeout_s: float,
    public_brief: Sequence[str] = (),
) -> tuple[Optional["_RetryReply"], str]:
    """Generate the turn once more, told what broke the ruling; the reply, or None and why not.

    The same request, schema and sampling, the system prompt untouched so the
    prompt cache serves it, and what was wrong stated after the ruling. The
    call is recorded as a ``logic_retry`` extra call whether or not it
    succeeds. The reply is accepted only if it parses and passes the output
    check as written; whether it obeys the ruling is the caller's to judge.
    """
    retry_prompt = compose_logic_retry_prompt(prompt, problem, must_say)
    retry_request = request.model_copy(update={
        "messages": [
            ChatMessage(role="system", content=retry_prompt.system_prompt),
            ChatMessage(role="user", content=retry_prompt.user_prompt),
        ],
    })
    final: Optional[ChatFinal] = None
    started = time.perf_counter()
    try:
        raw_text, structured, final = await asyncio.wait_for(
            _collect_runtime_output_timed(runtime, retry_request), timeout=timeout_s
        )
    except Exception as exc:  # noqa: BLE001 — the engine's own line stands instead
        logger.warning("Logic retry failed (%s): using the ruling's line", type(exc).__name__)
        return None, f"the retry call failed ({type(exc).__name__})"
    finally:
        timing.record_extra_call(
            "logic_retry", (time.perf_counter() - started) * 1000.0, _output_tokens(final)
        )
    retry_events: List[TurnEvent] = []
    parse_input = _parse_input(raw_text, structured)
    output, _ = await _read_reply(
        raw_text,
        structured,
        request=retry_request,
        hidden_agenda=hidden_agenda,
        events=retry_events,
        public_brief=public_brief,
    )
    if not _is_model_line(output) or any(
        e.event_type == "output_violation_detected" for e in retry_events
    ):
        return None, "the retry's reply did not pass the output check as written"
    return _RetryReply(output=output, raw_text=parse_input, structured=structured), ""


async def _guard_logic(
    turn_output: TurnOutput,
    *,
    logic: ScenarioLogic,
    ruling: Ruling,
    raw_text: str,
    structured: Optional[Dict[str, Any]],
    runtime: ChatRuntime,
    request: ChatRequest,
    prompt: PromptBundle,
    hidden_agenda: Optional[List[str]],
    timing: TurnTimingBuilder,
    events: List[TurnEvent],
    streamer: Optional[TurnStreamer],
    first_call_s: float,
    public_brief: Sequence[str] = (),
    previous_lines: Sequence[str] = (),
) -> tuple[TurnOutput, str, Optional[Dict[str, Any]]]:
    """Hold a reply nobody has seen yet to the ruling; return the turn to keep.

    Returns the turn, and the raw output and pre-parsed object it came from
    (the retry's, when the retry is kept). A reply that obeys comes back as it
    is. Never raises: on any error the ruling's own line is said, or the reply
    stands where it has none, and the ledger still only moves by what the
    ruling gave (``finish_turn``).
    """
    unchanged = (turn_output, raw_text, structured)
    try:
        if turn_output.safety.status != "ok" or turn_output.npc_utterance in (
            SAFE_REDIRECT_UTTERANCE, SAFE_STOP_UTTERANCE,
        ):
            return unchanged
        if turn_output.npc_utterance == SAFE_FALLBACK_UTTERANCE:
            # The model's output could not be read at all. With a ruling there
            # is still a right answer to give: the engine's own line.
            if ruling.fallback:
                turn_output.npc_utterance = ruling.fallback
                events.append(_logic_event(
                    "logic_line_used", "the model's reply could not be read; the ruling's own line stands in",
                ))
            return unchanged
        problem = _logic_problem(logic, ruling, turn_output.npc_utterance, complete=True)
        if problem is None:
            return unchanged
        events.append(_logic_event("logic_violation_detected", problem, rejected=True))
        if (
            _put_reply_right(logic, ruling, previous_lines, turn_output, events)
            and _logic_problem(logic, ruling, turn_output.npc_utterance, complete=True) is None
        ):
            return unchanged
        base = unchanged
        if not ruling.pending and not has_own_answer(logic, ruling) and not keep_obedient(logic, ruling, turn_output.npc_utterance):
            # No sentence of the reply can stand, so the alternative is the
            # engine's line alone: worth one more try at the character's own.
            # Not on the last exchange, where the scenario's own last line
            # follows whatever is kept and carries the turn by itself. Nor
            # where the scenario has the answer in its own words.
            if streamer is not None:
                await streamer.progress("checking")
            retry, why_not = await _retry_logic_reply(
                runtime, request, prompt, problem, _must_say(logic, ruling), hidden_agenda, timing,
                max(REPETITION_RETRY_MIN_TIMEOUT_S, REPETITION_RETRY_TIMEOUT_FACTOR * first_call_s),
                public_brief=public_brief,
            )
            if retry is None:
                events.append(_logic_event("logic_retry_discarded", why_not))
            else:
                again = _logic_problem(logic, ruling, retry.output.npc_utterance, complete=True)
                if again is not None and _put_reply_right(logic, ruling, previous_lines, retry.output, events):
                    again = _logic_problem(logic, ruling, retry.output.npc_utterance, complete=True)
                if again is None:
                    events.append(_logic_event("logic_retry_kept", "the retry obeys the ruling"))
                    return retry.output, retry.raw_text, retry.structured
                events.append(_logic_event("logic_retry_discarded", again, rejected=True))
                if keep_obedient(logic, ruling, retry.output.npc_utterance):
                    base = (retry.output, retry.raw_text, retry.structured)
        output = base[0]
        repaired = repair_reply(logic, ruling, output.npc_utterance)
        if repaired and repaired != output.npc_utterance:
            kept_any = bool(keep_obedient(logic, ruling, output.npc_utterance))
            output.npc_utterance = repaired
            events.append(_logic_event(
                "logic_reply_repaired",
                "the sentences that obeyed the ruling were kept and the ruling's line finished them"
                if kept_any else "no sentence obeyed the ruling; its own line was used",
            ))
        elif not repaired and ruling.pending:
            # The last reply of the conversation, and none of it can stand:
            # the scenario's own last line, added once the turn is committed,
            # is then the whole of it (step 12b).
            output.npc_utterance = SAFE_FALLBACK_UTTERANCE
            events.append(_logic_event(
                "logic_reply_dropped",
                "no sentence obeyed the ruling; the scenario's last line stands alone",
            ))
        return base
    except Exception:  # noqa: BLE001 — the guard must never cost the player a turn
        logger.exception("Scenario logic guard failed")
        if ruling.fallback:
            turn_output.npc_utterance = ruling.fallback
            events.append(_logic_event("logic_line_used", f"{_NOT_CHECKED}; the ruling's own line stands in"))
        return unchanged


# ---------------------------------------------------------------------------
# Repetition guard (issue #580, P2)
# ---------------------------------------------------------------------------
#
# A reply that repeats one of the NPC's last two lines (the authored opening
# counts) is generated once more, with the line it repeated quoted as "do not
# repeat this" and the temperature a step higher, and whichever of the two
# repeats less is kept. What counts as a repeat is convsim_prompt.repetition,
# which the D-05 pre-check's check (a) shares.
#
# Released text is committed text (#538), so the retry may only replace a line
# nobody has seen. The sentence gate holds back a streamed first sentence that
# would make the line a repeat: nothing has been released, so the whole line is
# still the engine's to replace and comes here. Once a sentence is out, the
# rest of the line streams as usual (only the safety check can hold it back),
# and a repeat in it is noted, not retried: cutting the line there would leave
# the player a stub, an answer without its question (see process_turn).

#: How much hotter the retry samples than the turn did.
REPETITION_RETRY_TEMPERATURE_STEP = 0.1
#: The highest temperature the retry asks for.
_MAX_RETRY_TEMPERATURE = 2.0
#: The retry may take this many times as long as the first reply did, and at
#: least the floor: a retry that hangs must not hold the turn.
REPETITION_RETRY_TIMEOUT_FACTOR = 2.0
REPETITION_RETRY_MIN_TIMEOUT_S = 30.0

#: The engine's own canned lines: never the NPC repeating itself.
_CANNED_UTTERANCES = frozenset({SAFE_FALLBACK_UTTERANCE, SAFE_REDIRECT_UTTERANCE, SAFE_STOP_UTTERANCE})


def _previous_npc_lines(transcript: List[TranscriptEntry]) -> List[str]:
    """The NPC's last ``GUARD_WINDOW`` lines, newest first; the opening counts."""
    lines = [e.text for e in reversed(transcript) if e.speaker != "player" and (e.text or "").strip()]
    return lines[:GUARD_WINDOW]


def _is_model_line(output: TurnOutput) -> bool:
    """Whether the turn's line is the model's own words in an ordinary turn.

    Not a canned engine line (fallback, redirect, stop), and not a line the
    model itself marked as a safety redirect or stop.
    """
    return output.safety.status == "ok" and output.npc_utterance not in _CANNED_UTTERANCES


def _repetition_event(event_type: str, reason: str) -> TurnEvent:
    return TurnEvent(event_type=event_type, category="repetition", reason=reason)


@dataclass
class _RetryKeptEvent(TurnEvent):
    """``repetition_retry_kept``, with the raw output of the first reply.

    A kept retry is the turn: its raw output is what the NPC row stores, and
    what the debrief and the debug drawer read. The first reply, which the
    player never got, is kept here so the drawer can still show it.
    """

    discarded_raw_output: str = ""


@dataclass(frozen=True)
class _RetryReply:
    """The repetition retry's reply: the turn parsed from it, and the output it came as.

    ``raw_text`` is the text the turn was parsed from (the runtime's
    pre-parsed object serialised, when it gave one), and ``structured`` that
    object, or None. A kept retry replaces the first reply's output with
    these before the turn is stored.
    """

    output: TurnOutput
    raw_text: str
    structured: Optional[Dict[str, Any]]


def _debug_parse_events(events: List[TurnEvent], *, save_transcript: bool) -> List[Dict[str, Any]]:
    """The turn's parse events as the ``debug`` event stores them.

    A hidden_agenda_leak reason is about the NPC's private hidden agenda. The
    output check's own reason no longer quotes it (issue #526), but any reason
    in this category is still redacted, so private content is never written
    to the debug log (issue #199: no hidden/private content in logs by
    default); event_type + category still identify the leak. The first reply
    a kept repetition retry replaced is a line of the conversation, and the
    session export carries every event: it is kept only when the transcript
    is saved, and never from a turn that leaked the hidden agenda.
    """
    leaked = any(e.category == "hidden_agenda_leak" for e in events)
    out: List[Dict[str, Any]] = []
    for e in events:
        entry: Dict[str, Any] = {
            "event_type": e.event_type,
            "category": e.category,
            "reason": None if e.category == "hidden_agenda_leak" else e.reason,
            "is_recoverable": e.is_recoverable,
        }
        if isinstance(e, _RetryKeptEvent) and save_transcript and not leaked:
            entry["discarded_raw_output"] = e.discarded_raw_output
        out.append(entry)
    return out


#: Why a repeat was kept without a retry, for the debug drawer.
_ALREADY_RELEASED = "the line had already been released to the player"
_REPEAT_REQUESTED = "the player asked for the line again"
#: What repeated, when only a streamed line's first sentence did.
_FIRST_SENTENCE = "its first sentence "
_HELD_FIRST_SENTENCE = "its first sentence, held back from the stream, "


def _player_asked_for_repeat(player_line: str) -> bool:
    """Whether the player asked the NPC to say it again (see ``asks_for_repeat``).

    In spanish_coffee that is a repair strategy the rubric rewards; the NPC's
    answer is meant to repeat its line, and retrying it with "do not repeat
    this" would contradict the request. A broken check means no exemption.
    """
    try:
        return asks_for_repeat(player_line)
    except Exception:  # noqa: BLE001 — the guard must never cost the player a turn
        logger.exception("Repeat-request check failed; guarding the turn as usual")
        return False


def _note_repetition(
    line: str,
    previous_lines: List[str],
    events: List[TurnEvent],
    why_kept: str,
) -> None:
    """Record a line that repeats an earlier one but is kept without a retry.

    A streamed line: the gate judges only the first release, so a repeat later
    in the line, or one only the whole line's similarity shows, is on screen
    by the time the line is complete, and committed text. Or a line answering
    a player who asked for the line again. Either way it is noted for the
    debug drawer, not retried.
    """
    try:
        report = check_repetition(line, previous_lines) if previous_lines else RepetitionReport()
    except Exception:  # noqa: BLE001 — a note is never worth a turn
        logger.exception("Repetition check failed on a kept line")
        return
    if report.flagged:
        events.append(_repetition_event("repetition_detected", report.describe()))
        events.append(_repetition_event("repetition_retry_skipped", why_kept))


async def _retry_repetitive_reply(
    runtime: ChatRuntime,
    request: ChatRequest,
    prompt: PromptBundle,
    repeated_lines: List[str],
    hidden_agenda: Optional[List[str]],
    timing: TurnTimingBuilder,
    timeout_s: float,
    public_brief: Sequence[str] = (),
) -> tuple[Optional[_RetryReply], str, Optional[str]]:
    """Generate the turn once more; return the reply, or None, why not, and
    the output check's category when it was the check that turned it down.

    The same request, schema and sampling, with the system prompt untouched so
    the engine's prompt cache serves all of it, the repeated line(s) quoted in
    the user turn, and the temperature one step higher. The call is recorded
    as a ``repetition_retry`` extra call whether or not it succeeds. The reply
    is accepted only if it parses and passes the output check as written: no
    repair or safety retry is spent on it, the first reply is there instead.
    """
    retry_prompt = compose_repetition_retry_prompt(prompt, repeated_lines)
    retry_request = request.model_copy(update={
        "messages": [
            ChatMessage(role="system", content=retry_prompt.system_prompt),
            ChatMessage(role="user", content=retry_prompt.user_prompt),
        ],
        "temperature": round(
            min(_MAX_RETRY_TEMPERATURE, request.temperature + REPETITION_RETRY_TEMPERATURE_STEP), 3
        ),
    })
    final: Optional[ChatFinal] = None
    started = time.perf_counter()
    try:
        raw_text, structured, final = await asyncio.wait_for(
            _collect_runtime_output_timed(runtime, retry_request), timeout=timeout_s
        )
    except Exception as exc:  # noqa: BLE001 — the first reply stands
        logger.warning("Repetition retry failed (%s): keeping the first reply", type(exc).__name__)
        return None, f"the retry call failed ({type(exc).__name__})", None
    finally:
        timing.record_extra_call(
            "repetition_retry", (time.perf_counter() - started) * 1000.0, _output_tokens(final)
        )
    retry_events: List[TurnEvent] = []
    parse_input = _parse_input(raw_text, structured)
    output, _ = await _read_reply(
        raw_text,
        structured,
        request=retry_request,
        hidden_agenda=hidden_agenda,
        events=retry_events,
        public_brief=public_brief,
    )
    if not _is_model_line(output) or any(
        e.event_type == "output_violation_detected" for e in retry_events
    ):
        why = "the retry's reply did not pass the output check as written"
        return None, why, _rejected_by(retry_events)
    return _RetryReply(output=output, raw_text=parse_input, structured=structured), "", None


def _rejected_by(events: List[TurnEvent]) -> Optional[str]:
    """The output check's category for a side call's line, if the check rejected it."""
    return next((e.rejected_by for e in events if e.rejected_by), None)


# Endings that close a conversation the player was still in (issue #586).
# A safety stop and the player leaving close it for other reasons, with lines
# of their own.
_CLOSING_ENDINGS = frozenset({"success", "failure", "timeout"})
_ENDS_WITH_QUESTION = re.compile(r"[?\uff1f][\"'\u201d\u2019)\]]*\s*$")
_SENTENCE = re.compile(r"[^.!?\u3002\uff01\uff1f]+[.!?\u3002\uff01\uff1f]*[\"'\u201d\u2019)\]]*\s*")
_MAX_CLOSING_CHARS = 280


def _ends_with_question(line: str) -> bool:
    return bool(_ENDS_WITH_QUESTION.search(line or ""))


def _without_questions(text: str) -> str:
    """The sentences of *text* that are not questions, in order."""
    kept = [s.strip() for s in _SENTENCE.findall(text or "") if s.strip()]
    kept = [s for s in kept if "?" not in s and "\uff1f" not in s]
    return " ".join(kept).strip()


async def _closing_line(
    runtime: ChatRuntime,
    request: ChatRequest,
    prompt: PromptBundle,
    npc_line: str,
    ending_type: str,
    hidden_agenda: Optional[List[str]],
    timing: TurnTimingBuilder,
    timeout_s: float,
    public_brief: Sequence[str] = (),
    *,
    decided: str = "",
    allowed: Optional[Callable[[str], tuple[str, str]]] = None,
) -> tuple[Optional[str], str, Optional[str]]:
    """One short line that closes the conversation; or None, why not, and the
    category of the check that turned the line down, when one did.

    A scenario's ending is decided after the NPC's reply, on the state that
    reply produced, so the NPC never knew its line was the last one and the
    session could end on a question the player has no turn to answer (issue
    #586). This asks the model once more, with the system prompt untouched so
    the prompt cache serves it, for a closing line with no question. The call
    is recorded as a ``closing_line`` extra call. The line is kept only if it
    parses and passes the output check as written, and any question in it is
    dropped. ``decided`` is what the scenario's rules decided, for the
    prompt; ``allowed`` gives what of the line they let stand, and why not
    the rest. Never raises.
    """
    closing_prompt = compose_closing_prompt(prompt, npc_line, ending_type, decided=decided)
    closing_request = request.model_copy(update={
        "messages": [
            ChatMessage(role="system", content=closing_prompt.system_prompt),
            ChatMessage(role="user", content=closing_prompt.user_prompt),
        ],
    })
    final: Optional[ChatFinal] = None
    started = time.perf_counter()
    try:
        raw_text, structured, final = await asyncio.wait_for(
            _collect_runtime_output_timed(runtime, closing_request), timeout=timeout_s
        )
    except Exception as exc:  # noqa: BLE001 — the conversation still ends, on the line it had
        logger.warning("Closing line failed (%s): ending on the reply as it was", type(exc).__name__)
        return None, f"the closing call failed ({type(exc).__name__})", None
    finally:
        timing.record_extra_call(
            "closing_line", (time.perf_counter() - started) * 1000.0, _output_tokens(final)
        )
    events: List[TurnEvent] = []
    try:
        output, _ = await _read_reply(
            raw_text,
            structured,
            request=closing_request,
            hidden_agenda=hidden_agenda,
            events=events,
            public_brief=public_brief,
        )
    except Exception as exc:  # noqa: BLE001
        return None, f"the closing line did not parse ({type(exc).__name__})", None
    if not _is_model_line(output) or any(
        e.event_type == "output_violation_detected" for e in events
    ):
        why = "the closing line did not pass the output check as written"
        return None, why, _rejected_by(events)
    line = _without_questions(output.npc_utterance)
    if not line:
        return None, "the closing line was only a question", None
    if allowed is not None:
        try:
            line, why = allowed(line)
        except Exception:  # noqa: BLE001 — unchecked, it could say a deal nobody made
            logger.exception("Scenario logic could not check a closing line; ending on the reply as it was")
            return None, "the closing line could not be checked against the scenario's rules", None
        if not line:
            return None, f"the closing line broke the scenario's rules: {why}", LOGIC_CATEGORY
    if len(line) > _MAX_CLOSING_CHARS:
        return None, "the closing line was too long", None
    if " ".join(line.lower().split()) in " ".join(npc_line.lower().split()):
        return None, "the closing line repeated the reply", None
    return line, "", None


async def _guard_repetition(
    turn_output: TurnOutput,
    previous_lines: List[str],
    *,
    raw_text: str,
    runtime: ChatRuntime,
    request: ChatRequest,
    prompt: PromptBundle,
    hidden_agenda: Optional[List[str]],
    timing: TurnTimingBuilder,
    events: List[TurnEvent],
    streamer: Optional[TurnStreamer],
    first_call_s: float,
    held: Optional[RepetitionReport] = None,
    public_brief: Sequence[str] = (),
) -> Optional[_RetryReply]:
    """The repetition guard on a line nobody has seen yet.

    Returns the retry to keep in place of the first reply, whose raw output
    is ``raw_text``, or None to keep the first reply. Cheap when the reply is
    not a repeat: a word comparison with two lines and no model call. On a
    repeat, one retry (see ``_retry_repetitive_reply``); the retry is kept
    only if it repeats strictly less. Never raises: on any error the first
    reply is kept.

    ``held`` is why the sentence gate held the streamed line's first sentence
    back, when it did. A first sentence that ends with the previous line's
    closing question is held even when the whole line ends otherwise and is
    no repeat; nothing but this guard will ever commit a held line, so it
    counts as one and is retried. The retry is then judged the same way, by
    its whole line and then by its first sentence as the gate would have.
    """
    try:
        if not previous_lines or not _is_model_line(turn_output):
            return None
        report = check_repetition(turn_output.npc_utterance, previous_lines)
        why = report.describe()
        if not report.flagged and held is not None:
            report, why = held, _HELD_FIRST_SENTENCE + held.describe()
        if not report.flagged:
            return None
        events.append(_repetition_event("repetition_detected", why))
        if streamer is not None:
            await streamer.progress("checking")
        retry, why_not, rejected_by = await _retry_repetitive_reply(
            runtime,
            request,
            prompt,
            [previous_lines[i] for i in report.against],
            hidden_agenda,
            timing,
            max(REPETITION_RETRY_MIN_TIMEOUT_S, REPETITION_RETRY_TIMEOUT_FACTOR * first_call_s),
            public_brief=public_brief,
        )
        if retry is None:
            discarded = _repetition_event("repetition_retry_discarded", why_not)
            discarded.rejected_by = rejected_by
            events.append(discarded)
            return None
        retry_report = check_repetition(retry.output.npc_utterance, previous_lines)
        retry_why = retry_report.describe()
        if not retry_report.flagged and held is not None:
            retry_report = first_sentence_repeats(retry.output.npc_utterance, previous_lines)
            retry_why = _FIRST_SENTENCE + retry_report.describe()
        if less_repetitive(retry_report, report):
            events.append(_RetryKeptEvent(
                event_type="repetition_retry_kept",
                category="repetition",
                reason=(
                    f"the retry repeats less: {retry_why}" if retry_report.flagged
                    else "the retry does not repeat an earlier line"
                ),
                discarded_raw_output=raw_text,
            ))
            return retry
        events.append(_repetition_event(
            "repetition_retry_discarded",
            f"the retry repeats as much or more: {retry_why}",
        ))
        return None
    except Exception as exc:  # noqa: BLE001 — the guard must never cost the player a turn
        logger.exception("Repetition guard failed; keeping the first reply")
        events.append(_repetition_event(
            "repetition_retry_discarded", f"the guard failed ({type(exc).__name__})",
        ))
        return None


def _trim_repeat(
    turn_output: TurnOutput,
    logic: ScenarioLogic,
    ruling: Ruling,
    previous_lines: Sequence[str],
    events: List[TurnEvent],
) -> None:
    """End an unseen reply before a sentence that repeats, where it can do without that sentence.

    What the sentence gate does to a streamed line (``_ends_before_repeat``),
    done to a line nobody has seen, and before the repetition guard reads
    it: a reply that is whole without its repeated last sentence needs no
    retry. Never raises: on any error the reply stands.
    """
    try:
        if not previous_lines or not _is_model_line(turn_output):
            return
        line = turn_output.npc_utterance
        ends = sentence_boundaries(line)
        if not ends or ends[-1] != len(line):
            ends.append(len(line))
        for end in ends:
            why = _ends_before_repeat(logic, ruling, line[:end], previous_lines)
            if why is not None:
                kept = line[:[e for e in ends if e < end][-1]].rstrip()
                instead = goes_on_with(ruling) if why in _GOES_ON_INSTEAD else ""
                turn_output.npc_utterance = kept + _with_tail(kept, instead or "")
                events.append(_repetition_event("repetition_trimmed", why))
                return
    except Exception:  # noqa: BLE001 — the guard must never cost the player a turn
        logger.exception("Trimming a repeated sentence failed; keeping the reply as it was")


#: How many words of a reply have to be left for it to be a reply.
_WHOLE_REPLY_WORDS = 10


def _leave_off_repeat(
    turn_output: TurnOutput,
    logic: Optional[ScenarioLogic],
    ruling: Optional[Ruling],
    previous_lines: Sequence[str],
    events: List[TurnEvent],
) -> None:
    """Say an unseen reply without what the character has just said, where the rest is a whole reply.

    "Actually, I meant Thursday after class — I'll be there with my notebook
    ready for bird stories. It's my turn to order. See you then." needs no
    second model call to stop repeating the line before it, only its first
    sentence cut at the dash (``without_said_again``). A reply is whole when
    enough is left of it, or on the turn that ends the conversation. A
    negotiation's has to say what the ruling owes as well, and is whole at any
    length with a figure in it: "I'm at $15,000." is, "All straightforward,
    right?" after "Tell me more about what you want." is not. Where it is not,
    or would still repeat, the reply is left to the repetition guard as it
    is. Never raises: on any error the reply stands.
    """
    try:
        if not previous_lines or not _is_model_line(turn_output):
            return
        line = turn_output.npc_utterance
        report = check_repetition(line, previous_lines)
        if not report.flagged:
            report = first_sentence_repeats(line, previous_lines)
        if not report.flagged:
            return
        ends = sentence_boundaries(line)
        if not ends or ends[-1] != len(line):
            ends.append(len(line))
        kept, start = "", 0
        for end in ends:
            sentence, start = line[start:end], end
            less = without_said_again(sentence, previous_lines)
            if less is None:
                kept += sentence
            elif less:
                kept += sentence[: len(sentence) - len(sentence.lstrip())] + less
        kept = kept.strip()
        if not kept or kept == line.strip():
            return
        said = words(kept)
        whole = len(said) >= _WHOLE_REPLY_WORDS * length_scale(said) or (ruling is not None and ruling.closes)
        if logic is not None and ruling is not None and ruling.kind != NO_NEGOTIATION:
            whole = (whole or any(word.isdecimal() for word in said)) and not closing_words(logic, ruling, kept)
        if (
            not whole or check_repetition(kept, previous_lines).flagged
            or first_sentence_repeats(kept, previous_lines).flagged
        ):
            return
        turn_output.npc_utterance = kept
        events.append(_repetition_event(
            "repetition_trimmed", f"what the character had just said is left off ({report.describe()})",
        ))
    except Exception:  # noqa: BLE001 — the guard must never cost the player a turn
        logger.exception("Leaving off a repeat failed; keeping the reply as it was")


def _own_line_for_repeat(
    turn_output: TurnOutput,
    ruling: Ruling,
    previous_lines: Sequence[str],
    events: List[TurnEvent],
) -> None:
    """In a negotiation, the last word on an unseen line that still repeats.

    The repetition guard has had its one retry and kept whichever reply
    repeats less; the logic guard has held it to the ruling. A reply that
    still repeats one of the character's last lines then gives way to the
    ruling's own line: the scenario wrote one for every ruling, in two or
    three wordings, and it says exactly what the turn has to say. Not in a
    conversation played in stages, whose lines are the model's to judge.
    Never raises: on any error the reply stands.
    """
    try:
        if (
            ruling.kind == NO_NEGOTIATION or not ruling.fallback
            or not previous_lines or not _is_model_line(turn_output)
        ):
            return
        line = turn_output.npc_utterance
        report = check_repetition(line, previous_lines)
        if not report.flagged:
            report = first_sentence_repeats(line, previous_lines)
        if not report.flagged or ruling.fallback == line:
            return
        if check_repetition(ruling.fallback, previous_lines).flagged:
            return
        turn_output.npc_utterance = ruling.fallback
        events.append(_repetition_event(
            "repetition_line_used",
            f"the reply still repeats an earlier line ({report.describe()}); "
            "the ruling's own line is said instead",
        ))
    except Exception:  # noqa: BLE001 — the guard must never cost the player a turn
        logger.exception("Replacing a repeated reply failed; keeping the reply as it was")


@dataclass
class _TurnInputs:
    """What a turn's prompt is built from, read from the session as it stands."""

    session_id: str
    state_vars: Dict[str, int]
    fired_event_ids: Set[str]
    turn_number: int
    var_defs: Any
    events: List[ScenarioEvent]
    triggered_events: List[str]
    recent_transcript: List[TranscriptEntry]
    reply_speed: str
    # The scenario with the player's reply speed applied.
    scenario_data: ScenarioData
    composer_input: PromptComposerInput
    # Where the scenario's logic stood before this turn, and the engine's
    # ruling on the player's line; None without logic, and before the player
    # has spoken (the read-ahead).
    logic_state: Optional[LogicState] = None
    ruling: Optional[Ruling] = None
    # The state as the session row holds it, untouched: what is written
    # back when the engine could not even load it.
    stored_logic_state: Optional[Dict[str, Any]] = None


def _gather_turn_inputs(
    session_row: sqlite3.Row,
    player_text: str,
    scenario_data: ScenarioData,
    conn: sqlite3.Connection,
    *,
    safety_policy_config: Optional[SafetyPolicyConfig],
    state_variable_overrides: Optional[Dict[str, Any]],
    scenario_events: Optional[List[ScenarioEvent]],
    logic: Optional[ScenarioLogic] = None,
) -> _TurnInputs:
    """Read what the next turn's prompt is built from (steps 3–6 of a turn).

    Everything here comes from the session as the last committed turn left
    it, and nothing is written. So the same call made before the player
    speaks, with no player text, yields the prompt a turn will send, up to
    the player's words: that is what the read-ahead sends (issue #525).

    With ``logic``, where the scenario's rules stand goes into the prompt too,
    and, once the player has spoken, the engine's ruling on their line. The
    ruling is made here, before the model is asked for anything.
    """
    # 3. Load session state.
    session_id: str = session_row["session_id"]
    state_vars: Dict[str, int] = json.loads(session_row["state_vars_json"] or "{}")
    fired_event_ids: Set[str] = set(json.loads(session_row["fired_events_json"] or "[]"))
    turn_number: int = int(session_row["turn_count"]) + 1

    # If state_vars is empty (first turn), initialize from scenario variable defs.
    var_defs = build_variable_defs(state_variable_overrides)
    if not state_vars:
        state_vars = initialize_state(var_defs)

    # 3b. Scenario events (issue #580), on the state the previous turn left
    #     and the flags its reply raised. Each event that fires puts its
    #     npc_instruction into this turn's prompt, once for an event that fires
    #     once and on every turn its condition holds for a repeating one, and
    #     is recorded on this turn. Evaluated after the reply, as they were, no
    #     instruction ever reached a prompt: the session had moved on.
    events = scenario_events or []
    triggered_events = evaluate_event_triggers(
        state_vars,
        turn_number,
        events=events,
        fired_event_ids=fired_event_ids,
        active_flags=_previous_event_flags(session_id, conn),
    )
    event_instructions = _fired_event_instructions(events, triggered_events)

    # 3c. Scenario logic: where the rules stand, and the ruling on this line.
    #     A failure here never costs the player the turn, and never the
    #     ledger of the turns before it.
    logic_state: Optional[LogicState] = None
    ruling: Optional[Ruling] = None
    logic_state_lines: List[str] = []
    stored_logic_state = _stored_logic_state(session_row) if logic is not None else None
    if logic is not None:
        try:
            logic_state = session_logic_state(logic, session_row)
            logic_state_lines = position_lines(logic, logic_state)
        except Exception:  # noqa: BLE001
            logger.exception("Scenario logic could not be loaded for turn %d of session %s", turn_number, session_id)
            logic_state, logic_state_lines = None, []
        if logic_state is not None and player_text:
            # The state loaded is kept, with or without a ruling: it is what the turn writes back.
            ruling = _ruling_on(logic, logic_state, player_text, turn_number, session_id)

    # 4. Get recent transcript.
    recent_transcript = _load_recent_turns(session_id, conn)

    # 5. Load cross-session relationship recap for this NPC (may be None on
    #    the first session or when the feature is not yet populated).
    #    pack_id falls back to scenario_id so builtin scenarios partition
    #    their NPCs without requiring a pack row in the database.
    npc_id: str = scenario_data.npc.npc_id
    setup: Dict[str, Any] = json.loads(session_row["setup_json"] or "{}")
    pack_id: str = setup.get("pack_id") or scenario_data.scenario_id
    relationship_recap = get_relationship_recap(conn, npc_id, pack_id)

    # 6. Build the prompt's input. The player's reply-speed preference (issue
    #    #501) scales the NPC's word budget here and its token budget at step
    #    7, so a choice made in Settings mid-scenario applies to this very turn.
    reply_speed = load_reply_speed(conn)
    scenario_data = _apply_reply_speed(scenario_data, reply_speed)
    prompt_safety_policy = (
        _safety_policy_config_to_prompt_policy(safety_policy_config)
        if safety_policy_config is not None
        else _DEFAULT_SAFETY_POLICY
    )
    composer_input = PromptComposerInput(
        scenario=scenario_data,
        session_state=PromptSessionState(
            variables=state_vars,
            turn_number=turn_number,
        ),
        safety_policy=prompt_safety_policy,
        player_utterance=player_text,
        recent_transcript=recent_transcript,
        relationship_recap=relationship_recap,
        scenario_event_instructions=event_instructions,
        logic_state=logic_state_lines,
        logic_ruling=list(ruling.lines) if ruling is not None else [],
    )
    return _TurnInputs(
        session_id=session_id,
        state_vars=state_vars,
        fired_event_ids=fired_event_ids,
        turn_number=turn_number,
        var_defs=var_defs,
        events=events,
        triggered_events=triggered_events,
        recent_transcript=recent_transcript,
        reply_speed=reply_speed,
        scenario_data=scenario_data,
        composer_input=composer_input,
        logic_state=logic_state,
        ruling=ruling,
        stored_logic_state=stored_logic_state,
    )


async def prewarm_next_turn(
    session_row: sqlite3.Row,
    scenario_data: ScenarioData,
    runtime: ChatRuntime,
    conn: sqlite3.Connection,
    *,
    safety_policy_config: Optional[SafetyPolicyConfig] = None,
    state_variable_overrides: Optional[Dict[str, Any]] = None,
    scenario_events: Optional[List[ScenarioEvent]] = None,
    logic: Optional[ScenarioLogic] = None,
) -> bool:
    """Have the engine read the next turn's prompt before the player speaks (issue #525).

    The prompt is the one the next turn will send, cut where the player's
    words go (``compose_prewarm_prompt``): built from the session as the last
    turn left it, by the same function the turn uses. The engine reads it and
    generates nothing, so when the turn arrives it reads only the player's
    words. The opening line of a scenario is authored, so without this the
    first turn read the whole prompt cold: 32 s on a laptop processor for the
    demo's Used Car Deal. Returns whether the engine read it. Never raises.
    """
    if begun_without_logic(session_row):
        logic = None
    try:
        inputs = _gather_turn_inputs(
            session_row,
            "",
            scenario_data,
            conn,
            safety_policy_config=safety_policy_config,
            state_variable_overrides=state_variable_overrides,
            scenario_events=scenario_events,
            logic=logic,
        )
        prompt = compose_prewarm_prompt(inputs.composer_input)
        request = ChatRequest(
            messages=[
                ChatMessage(role="system", content=prompt.system_prompt),
                ChatMessage(role="user", content=prompt.user_prompt),
            ],
            max_tokens=0,
        )
    except Exception:  # noqa: BLE001 - reading ahead is an optimisation only
        logger.info("Could not compose the read-ahead for session %s", session_row["session_id"], exc_info=True)
        return False
    return await runtime.prewarm(request)


def _stop_here_if_unwanted(still_wanted: Optional[Callable[[], bool]]) -> None:
    """Refuse to commit a turn its caller has stopped.

    The last thing before a turn's rows are written. See ``process_turn``.
    """
    if still_wanted is not None and not still_wanted():
        raise asyncio.CancelledError()


async def process_turn(
    session_row: sqlite3.Row,
    player_text: str,
    scenario_data: ScenarioData,
    max_turns: int,
    runtime: ChatRuntime,
    conn: sqlite3.Connection,
    *,
    save_transcript: bool = True,
    source_mode: str = "text-only",
    barged_in: bool = False,
    safety_policy_config: Optional[SafetyPolicyConfig] = None,
    state_variable_overrides: Optional[Dict[str, Any]] = None,
    scenario_events: Optional[List[ScenarioEvent]] = None,
    ending_conditions: Optional[Dict[str, Any]] = None,
    timing: Optional[TurnTimingBuilder] = None,
    streamer: Optional[TurnStreamer] = None,
    config: Any = None,
    logic: Optional[ScenarioLogic] = None,
    turn_id: Optional[str] = None,
    still_wanted: Optional[Callable[[], bool]] = None,
) -> TurnPipelineResult:
    """Execute the full player-turn pipeline and persist results.

    ``session_row`` must be a row from the ``turn_sessions`` table.
    ``scenario_data`` is the pre-resolved ScenarioData for this session's
    difficulty level (caller provides it to keep this function stateless about
    scenario lookup).

    ``timing`` is the record of what this turn cost (issue #519). The router
    starts its clock when the request arrives and passes the builder in; a
    caller that passes none gets a builder started here, so the record is never
    missing for a turn that reached the model.

    ``streamer`` receives the turn as it happens (issue #538): stage changes,
    each sentence of the NPC's line once it has passed the output check, and
    the complete line. Released text is committed text: once a sentence has
    been sent, the turn is never regenerated, and a later sentence that fails
    the check stops generation and the turn is built from what was released.
    A first sentence that would repeat one of the NPC's last two lines is held
    back too, with generation running on: nothing has been shown, so the
    repetition guard may still retry the turn (issue #580). A repeat after the
    first sentence streams and is noted. With no streamer the turn behaves as
    before.

    ``logic`` is the scenario's discrete logic, when it declares any. The
    engine rules on the player's line before the model is asked, the reply is
    held to the ruling, and the ledger, the meters the logic drives and the
    ending follow from what the ruling gave and the character then said.

    ``config`` is the service config. It decides which installed model the
    turn's registry sampling is read for (``active_model_sampling``): in the
    demo edition that is the demo model's own install, the file its engine
    runs. Without it the full edition's rule applies.

    ``turn_id`` is the id the client gave this submit (issue #541). It is
    stored on both rows of the exchange, which is how a second submit with the
    same id is answered from what was committed and never run again.

    ``still_wanted`` is asked just before the turn's rows are written. A turn
    is stopped by cancelling its task (issue #540), and a cancellation can be
    lost on the way; the caller knows whether a stop was asked for. When the
    answer is False the turn writes nothing and raises
    ``asyncio.CancelledError``, as if the cancellation had arrived. Nothing
    awaits between the question and the commit.

    What it raises:

      - ``TurnInputError`` when the player's text fails validation.
      - Whatever the runtime raised when the turn's own model call failed: the
        engine could not be reached, or did not answer in time. Nothing is
        committed, and the route answers 503 ``RUNTIME_UNAVAILABLE`` or 504
        ``TURN_TIMEOUT``. The turn is not papered over with a canned line: the
        player's words are kept for a retry (issue #541).
      - ``asyncio.CancelledError`` when the turn is cancelled (issue #540).
        The model call in flight is cancelled with it, the turn's own or a
        repair's, which closes the engine's stream. Nothing is committed.

    What it does not raise for: a reply that could not be read, or a repair
    or retry call that failed or timed out. Those fall back (a salvaged turn,
    the redirect, the canned line) and the turn is committed; its timing
    record says which.
    """
    if timing is None:
        timing = TurnTimingBuilder(clock=TurnClock(), runtime_id=runtime.id)
    if begun_without_logic(session_row):
        logic = None
    # Capture the moment the player's turn arrived, before any LLM work. The
    # player turn is persisted with this timestamp while the NPC turn is stamped
    # after inference completes, so their gap reflects real response latency
    # (see compute_metrics). If both were stamped at persist time the latency
    # would always be zero.
    received_at = datetime.now(timezone.utc).isoformat()

    # 1. Normalize and validate input.
    normalized = _normalize_text(player_text)
    if not normalized:
        raise TurnInputError("Turn content is empty after normalization")
    if len(normalized) > MAX_TURN_CONTENT_CHARS:
        raise TurnInputError(
            f"Turn content is {len(normalized)} characters; maximum is {MAX_TURN_CONTENT_CHARS}"
        )

    # 2. Local input safety gate — deterministic rule checks before the LLM.
    #    Global non-overridable rules (minors, self-harm) always fire.
    #    Pack-specific or default policy rules fire for all other categories.
    effective_policy_config = (
        safety_policy_config if safety_policy_config is not None
        else _DEFAULT_SAFETY_POLICY_CONFIG
    )
    decision = route_player_input(normalized, effective_policy_config)
    if decision.action == RouteAction.REFUSE:
        raise TurnInputError(decision.message or "Input refused by safety policy")
    if decision.action in (RouteAction.STOP, RouteAction.STOP_WITH_RESOURCE):
        _stop_here_if_unwanted(still_wanted)
        return _persist_input_safety_stop(
            session_row=session_row,
            normalized=normalized,
            decision=decision,
            conn=conn,
            source_mode=source_mode,
            save_transcript=save_transcript,
            barged_in=barged_in,
            logic=logic,
            turn_id=turn_id,
        )
    # REDIRECT: safety policy is already injected into the LLM prompt; continue.
    # OK: proceed normally.

    compose_started = time.perf_counter()

    # 3–6. Load the session's state, events, transcript and recap, and build
    #      the prompt. The read-ahead for this turn (issue #525) composed its
    #      prompt through the same function, so the two agree up to the
    #      player's words and the engine finds everything else in its cache.
    inputs = _gather_turn_inputs(
        session_row,
        normalized,
        scenario_data,
        conn,
        safety_policy_config=safety_policy_config,
        state_variable_overrides=state_variable_overrides,
        scenario_events=scenario_events,
        logic=logic,
    )
    logic_state = inputs.logic_state
    ruling = inputs.ruling
    if logic is not None and (logic_state is None or ruling is None):
        # The engine could not rule on this turn (logged where it failed). The
        # turn is played without its checks; success stays closed below.
        ruling = None
    session_id = inputs.session_id
    state_vars = inputs.state_vars
    fired_event_ids = inputs.fired_event_ids
    turn_number = inputs.turn_number
    var_defs = inputs.var_defs
    events = inputs.events
    triggered_events = inputs.triggered_events
    recent_transcript = inputs.recent_transcript
    reply_speed = inputs.reply_speed
    scenario_data = inputs.scenario_data
    prompt = compose_turn_prompt(inputs.composer_input)

    # 7. Call runtime. The model's registry entry sets the temperature and
    #    top_p when it declares them (issue #580); otherwise the request keeps
    #    ChatRequest's temperature and the adapter's top_p, as before.
    sampling = active_model_sampling(conn, runtime.id, config)
    messages = [
        ChatMessage(role="system", content=prompt.system_prompt),
        ChatMessage(role="user", content=prompt.user_prompt),
    ]
    # The session's schema, the one the prompt's OUTPUT_SCHEMA layer quotes:
    # with a rubric, rubric_id is an enum of its dimension ids (issue #578),
    # which the engine's schema-to-grammar conversion enforces.
    output_schema = turn_output_schema_for(scenario_data)
    request = ChatRequest(
        messages=messages,
        json_schema=output_schema,
        scripted_turn_index=turn_number,
        # Structured turn output (utterance + deltas + rubric observations)
        # regularly lands in the 300-600 token range; the 512 default left no
        # headroom and a truncated JSON object degrades to the fallback
        # utterance. Reasoning is disabled at the engine level, so the extra
        # budget costs nothing when unused. "balanced" keeps the 1024 this was
        # hardcoded to before reply speed became a setting.
        max_tokens=profile_for(reply_speed).max_tokens,
        **sampling.request_fields(),
    )
    logger.debug(
        "Calling runtime %s for session %s turn %d (estimated %d tokens, truncated=%s)",
        runtime.id, session_id, turn_number, prompt.estimated_token_count, prompt.was_truncated,
    )
    timing.compose_ms = (time.perf_counter() - compose_started) * 1000.0
    hidden_agenda = scenario_data.npc.private_persona.hidden_agenda
    # What the scenario already tells the player: the output check ignores
    # these words when it compares a line with the hidden agenda (issue #526).
    public_brief = scenario_public_brief(scenario_data)

    # Streaming (issue #538): decode the spoken line out of the model's JSON as
    # it arrives, release it sentence by sentence once each sentence has passed
    # the output check, and tell the client which stage the turn is in. The
    # gate also holds back a first sentence that would make the line a repeat
    # of one of the NPC's last two lines (issue #580), so the repetition
    # guard's retry only ever replaces a line nobody has seen.
    # A player who asked for the line again gets it: neither the gate nor the
    # guard holds a repeat back on that turn, and one is only noted.
    previous_npc_lines = _previous_npc_lines(recent_transcript)
    # The ruling reads the same request strictly (``asks_again``) and then
    # tells the character to say its line again: that reply is a repeat too.
    # So is the question put again to a player who has only said hello.
    repeat_requested = _player_asked_for_repeat(normalized) or bool(
        ruling is not None and (ruling.again or ruling.waits == GREETS)
    )
    guarded_lines = [] if repeat_requested else previous_npc_lines
    extractor = UtteranceStreamExtractor() if streamer is not None else None
    gate = SentenceGate(
        hidden_agenda=hidden_agenda, previous_lines=guarded_lines, public_brief=public_brief,
        # With a ruling, a sentence must obey it as well as pass the output check.
        checker=(
            _logic_gate_checker(logic, ruling, hidden_agenda, public_brief, guarded_lines)
            if logic is not None and ruling is not None else None
        ),
        amend=(
            functools.partial(_put_right, logic, ruling, guarded_lines)
            if logic is not None and ruling is not None else None
        ),
    )
    stream_state: Dict[str, Any] = {
        "writing_announced": False, "finishing_announced": False,
        # The streamed line is complete on the socket, and what the scenario's
        # logic added to it there.
        "final_sent": False, "tail": "",
    }

    def _own_words_after(released: str, cut: bool) -> str:
        """The scenario's own words that finish the released ones, or ""."""
        assert logic is not None and ruling is not None
        if _heard_it_before(gate.blocked):
            return _with_tail(released, goes_on_with(ruling) or "")
        return _with_tail(released, _logic_tail(logic, ruling, released, cut=cut))

    async def _finish_streamed_line(cut: bool) -> None:
        """Send the complete streamed line, with the ruling's line where it is owed."""
        assert streamer is not None
        if stream_state["final_sent"]:
            return
        stream_state["final_sent"] = True
        released = gate.released_text
        if logic is not None and ruling is not None:
            tail = _own_words_after(released, cut)
            if tail:
                stream_state["tail"] = tail
                await streamer.token(tail)
        timing.reply_done_ms = timing.clock.elapsed_ms()
        await streamer.final(released + stream_state["tail"])
        if not stream_state["finishing_announced"]:
            stream_state["finishing_announced"] = True
            await streamer.progress("finishing")

    async def _on_chunk(chunk: Any) -> bool:
        assert streamer is not None and extractor is not None
        if isinstance(chunk, ChatProgress):
            prompt = None
            if chunk.total is not None or chunk.processed is not None:
                prompt = {"processed": chunk.processed, "total": chunk.total, "cached": chunk.cached}
            await streamer.progress(chunk.stage, prompt)
            return False
        if isinstance(chunk, ChatToken):
            streamer.output_tokens += 1
            if not stream_state["writing_announced"]:
                stream_state["writing_announced"] = True
                await streamer.progress("writing")
            if not extractor.active:
                return False
            grew = extractor.feed(chunk.text)
            if not grew and not extractor.done:
                return False
            for piece in gate.feed(extractor.text, extractor.done):
                if timing.first_words_ms is None:
                    timing.first_words_ms = timing.clock.elapsed_ms()
                await streamer.token(piece)
            if gate.blocked is not None:
                # A sentence failed the check. Nothing released is withdrawn;
                # if anything was released, the line is committed as it stands
                # and generation stops here. If nothing was released yet, the
                # whole output is still collected so the normal validate /
                # retry path can run on it.
                if not gate.released:
                    return False
                if _blocked_by_logic(gate.blocked):
                    # The sentence broke the scenario's ruling, not the safety
                    # check. The line ends here for the player, finished by
                    # the ruling's own line; generation runs on unseen, since
                    # what the model writes after its line (the moves it saw
                    # the player make, its state changes) is still wanted.
                    await _finish_streamed_line(cut=True)
                    return False
                return True
            if extractor.done:
                if gate.repeated is not None:
                    # The first sentence would have repeated an earlier line,
                    # so the whole line is held for the repetition guard: the
                    # player has seen none of it and the line is not final.
                    return False
                await _finish_streamed_line(cut=False)
            return False
        return False

    if streamer is not None:
        await streamer.progress("waiting")
    observation = StreamObservation(sent_at=time.perf_counter())
    timing.observation = observation
    raw_text, native_structured, final = await _collect_runtime_output_timed(
        runtime, request, observation, on_chunk=_on_chunk if streamer is not None else None
    )
    # A reply the token budget cut off, or one the caller cancelled, is
    # recorded as stopped so the rolling medians leave it out (issue #519).
    # A stream this pipeline closed itself, after a released sentence's
    # successor failed the output check, has no final: that turn is not
    # stopped but salvaged, below.
    timing.mark_finish(final.finish_reason if final is not None else None)
    parse_started = time.perf_counter()

    released_line = gate.released_text if extractor is not None else ""
    turn_parse_events: List[TurnEvent] = []
    salvaged = False

    logic_tail: str = ""
    if released_line:
        # 8a. Released text is committed text (issue #538): build the turn from
        # the words the player has seen plus whatever bookkeeping the model
        # completed. No repair, no retry, no second model call.
        logic_blocked = _blocked_by_logic(gate.blocked)
        blocked = gate.blocked is not None and not logic_blocked
        salvage = salvage_turn_output(
            raw_text, native_structured, released_line, force_defaults=blocked
        )
        turn_output = salvage.output
        turn_output.rubric_observations = filter_rubric_observations(
            turn_output.rubric_observations, output_schema
        )
        salvaged = salvage.salvaged
        if gate.amended:
            turn_parse_events.append(_reply_put_right())
        if logic is not None and ruling is not None:
            # The ruling's line where the released words still owe a figure or a question:
            # already on the socket when the line was finished there, added
            # now when the stream stopped before it could be.
            if stream_state["final_sent"]:
                logic_tail = stream_state["tail"]
            else:
                logic_tail = _own_words_after(
                    released_line, logic_blocked or not (extractor and extractor.done),
                )
            if logic_blocked and gate.blocked is not None and gate.blocked.first_violation is not None:
                why_cut = gate.blocked.first_violation.reason or ""
                if why_cut.startswith((_ENDED_BEFORE_REPEAT, *_GOES_ON_INSTEAD)):
                    # Nothing broke the ruling: the reply could do without the
                    # next sentence, and it was one the player had heard.
                    turn_parse_events.append(_repetition_event("repetition_trimmed", why_cut))
                else:
                    turn_parse_events.append(_logic_event(
                        "logic_violation_detected", why_cut, rejected=True,
                    ))
                    turn_parse_events.append(_logic_event(
                        "logic_reply_cut", "a later sentence broke the ruling; the released sentences stand",
                    ))
            if logic_tail:
                turn_output.npc_utterance = released_line + logic_tail
                turn_parse_events.append(_logic_event(
                    "logic_line_added", "the ruling's own line finished the reply",
                ))
        if blocked:
            violation = gate.blocked.first_violation
            turn_parse_events.append(TurnEvent(
                event_type="output_violation_detected",
                category=violation.category if violation else None,
                reason=violation.reason if violation else None,
                is_recoverable=violation.is_recoverable if violation else None,
                rejected_by=violation.category if violation else None,
            ))
            turn_parse_events.append(TurnEvent(
                event_type="stream_salvaged",
                reason="a later sentence failed the output check; the released sentences stand",
            ))
        elif salvaged:
            turn_parse_events.append(TurnEvent(
                event_type="stream_salvaged",
                reason="; ".join(f"{k}: {v}" for k, v in salvage.defaulted.items()) or "fields defaulted",
            ))
        # The gate let the first sentence out, so nothing it held back was for
        # repetition; a repeat later in the line is noted (issue #580).
        _note_repetition(
            released_line,
            previous_npc_lines,
            turn_parse_events,
            _REPEAT_REQUESTED if repeat_requested else _ALREADY_RELEASED,
        )
        used_fallback = False
    else:
        # 8b. Nobody has seen this reply: read it, salvaging or asking again
        # where it cannot be read, and hold its line to the output check
        # (``_read_reply``, issue #527). The original raw_text is preserved in
        # the DB for the debug drawer, unless the repetition guard keeps its
        # retry (8c): then the retry's.
        first_call_s = (observation.final_at or time.perf_counter()) - observation.sent_at
        turn_output, salvaged = await _read_reply(
            raw_text,
            native_structured,
            request=request,
            hidden_agenda=hidden_agenda,
            events=turn_parse_events,
            public_brief=public_brief,
            ask_again=_AskAgain(
                runtime=runtime,
                timing=timing,
                timeout_s=max(
                    REPETITION_RETRY_MIN_TIMEOUT_S, REPETITION_RETRY_TIMEOUT_FACTOR * first_call_s
                ),
                line_max_tokens=_line_token_budget(scenario_data, request),
                streamer=streamer,
            ),
        )
        used_fallback = (turn_output.npc_utterance == SAFE_FALLBACK_UTTERANCE)
        if used_fallback:
            logger.warning("Turn output fell back to safe utterance for session %s turn %d", session_id, turn_number)
        # 8c. Repetition guard (issue #580): nothing of this line has been
        # shown, so a reply that repeats one of the NPC's last two lines may
        # still be replaced by one retry; unless the player asked for it.
        if repeat_requested and _is_model_line(turn_output):
            _note_repetition(
                turn_output.npc_utterance, previous_npc_lines, turn_parse_events, _REPEAT_REQUESTED,
            )
        # A first sentence the gate held back makes the line a repeat even
        # when the whole line, which ends otherwise, does not. The gate judged
        # the streamed reply; the parser's repair or safety retry may since
        # have replaced it, so the line being guarded is judged again the same
        # way, and a replacement that no longer opens with the repeat is not
        # retried for it.
        if logic is not None and ruling is not None:
            # A reply that can do without its repeated last sentence ends
            # before it, and is not retried for it.
            _trim_repeat(turn_output, logic, ruling, guarded_lines, turn_parse_events)
        _leave_off_repeat(turn_output, logic, ruling, guarded_lines, turn_parse_events)
        held: Optional[RepetitionReport] = None
        if gate.repeated is not None and _is_model_line(turn_output):
            again = first_sentence_repeats(turn_output.npc_utterance, guarded_lines)
            held = again if again.flagged else None
        kept_retry = await _guard_repetition(
            turn_output,
            guarded_lines,
            raw_text=raw_text,
            runtime=runtime,
            request=request,
            prompt=prompt,
            hidden_agenda=hidden_agenda,
            timing=timing,
            events=turn_parse_events,
            streamer=streamer,
            first_call_s=(observation.final_at or time.perf_counter()) - observation.sent_at,
            held=held,
            public_brief=public_brief,
        )
        if kept_retry is not None:
            # The retry is the turn: the row stores its output, which the
            # debrief scores and the debug drawer shows, not the first reply's.
            # It was read whole, so nothing of it is salvage.
            salvaged = False
            turn_output = kept_retry.output
            raw_text = kept_retry.raw_text
            native_structured = kept_retry.structured
            _leave_off_repeat(turn_output, logic, ruling, guarded_lines, turn_parse_events)
        # 8d. Scenario logic: the line, whichever reply it came from, is held
        # to the ruling before anyone sees it.
        if logic is not None and ruling is not None:
            turn_output, raw_text, native_structured = await _guard_logic(
                turn_output,
                logic=logic,
                ruling=ruling,
                raw_text=raw_text,
                structured=native_structured,
                runtime=runtime,
                request=request,
                prompt=prompt,
                hidden_agenda=hidden_agenda,
                timing=timing,
                events=turn_parse_events,
                streamer=streamer,
                first_call_s=(observation.final_at or time.perf_counter()) - observation.sent_at,
                public_brief=public_brief,
                previous_lines=guarded_lines,
            )
            # 8e. A negotiation's reply that still repeats the character's
            # last lines after all that gives way to the ruling's own line.
            _own_line_for_repeat(turn_output, ruling, guarded_lines, turn_parse_events)
    # A turn the model failed but the ruling's own line answered is a real
    # line of the conversation: it is spoken like any other. The timing record
    # still counts the model's failure.
    model_failed = used_fallback
    used_fallback = turn_output.npc_utterance == SAFE_FALLBACK_UTTERANCE
    timing.fallback = model_failed
    timing.salvaged = salvaged
    # The repair and retry calls are awaited between the parse steps, so their
    # wall time is subtracted here: they are reported as extra_calls, not as
    # "other".
    timing.parse_ms = max(
        0.0,
        (time.perf_counter() - parse_started) * 1000.0 - sum(c.ms for c in timing.extra_calls),
    )

    # 9. Handle safety status from model output.
    safety_stopped = turn_output.safety.status == "stop"

    # 10. Apply state delta. With state of the scenario's own, only the
    #     variables the session's schema names may move (issue #580): a runtime
    #     that ignores the schema, or a repair call sent without it, can still
    #     write a baseline the scenario never reads.
    played = state_variables_in_schema(output_schema)
    delta_result = apply_state_delta(
        state_vars,
        turn_output.state_delta,
        var_defs,
        allowed=played,
    )
    if delta_result.rejected_keys:
        logger.warning("State delta had unknown keys (rejected): %s", delta_result.rejected_keys)

    # 10b. Scenario logic: commit the turn. The ledger follows what the ruling
    #      gave and the character then said; the moves made are counted; the
    #      meters the logic drives are set from the ledger, over anything the
    #      model wrote for them.
    turn_logic: Optional[TurnLogic] = None
    if logic is not None and ruling is not None and logic_state is not None:
        turn_logic = _turn_finished(logic, logic_state, ruling, turn_output, turn_number, session_id)
    if turn_logic is not None:
        for name, value in turn_logic.variables.items():
            definition = var_defs.get(name)
            if definition is None:
                continue
            value = max(definition.min, min(definition.max, int(value)))
            before = state_vars.get(name, definition.default)
            delta_result.new_state[name] = value
            if value != before:
                delta_result.actual_changes[name] = value - before
            else:
                delta_result.actual_changes.pop(name, None)
    logic_state_after = turn_logic.state if turn_logic is not None else logic_state

    # 11. Scenario events were evaluated before the prompt (step 3b).

    # 12. Evaluate ending condition. A scenario with logic succeeds by its
    #     rules: a meter crossing its threshold does not end it in success
    #     while a required move is missing, and never when the logic itself
    #     decides success (a deal, the last stage).
    conditions = ending_conditions
    if logic is not None and not (
        logic_state_after is not None and success_allowed(logic, logic_state_after)
    ):
        conditions = {k: v for k, v in (ending_conditions or {}).items() if k != "success"}
    ending_type = evaluate_ending_condition(
        delta_result.new_state,
        turn_number,
        max_turns,
        ending_conditions=conditions,
        safety_stopped=safety_stopped,
    )
    if turn_logic is not None and turn_logic.ending and not safety_stopped:
        # The rules' own ending comes before a meter's or the turn limit's: a
        # deal made on the last turn is a deal.
        ending_type = turn_logic.ending

    # Model may also signal session end. With logic, not in success or
    # failure: those are the rules' to decide, never the model's impression.
    if ending_type is None and not turn_output.session_control.continue_session:
        sc_ending = turn_output.session_control.ending_type
        if sc_ending and sc_ending != "none":
            if logic is not None and sc_ending in ("success", "failure"):
                turn_parse_events.append(_logic_event(
                    "model_ending_ignored",
                    f"the model signalled {sc_ending}; this scenario's ending is decided by its rules",
                ))
            else:
                ending_type = sc_ending

    new_flow_state = "Ended" if ending_type else "PlayerTurnListening"

    # 12b. Close the conversation on a line the player can leave on (issue
    # #586). The reply was written without knowing it was the last one; when
    # it ends on a question, one short closing line is added to it.
    closing_line: Optional[str] = None
    if (
        turn_logic is not None and turn_logic.closing
        and ending_type == turn_logic.ending and not safety_stopped
    ):
        # The rules decided the ending on the player's last line, once the
        # reply was written: the scenario's own last line says how it ended.
        closing_line = turn_logic.closing
        if turn_output.npc_utterance in _CANNED_UTTERANCES:
            # There was no reply of the character's own to finish.
            turn_output.npc_utterance = closing_line
            used_fallback = False
        else:
            turn_output.npc_utterance = f"{turn_output.npc_utterance.rstrip()} {closing_line}".strip()
        turn_parse_events.append(TurnEvent(
            event_type="closing_line_added",
            reason=f"the scenario's own last line: the {ending_type} ending was decided on the player's final line",
        ))
    elif (
        ending_type in _CLOSING_ENDINGS
        and not used_fallback
        and _is_model_line(turn_output)
        and _ends_with_question(turn_output.npc_utterance)
    ):
        if streamer is not None:
            await streamer.progress("finishing")
        closing_line, why_not, rejected_by = await _closing_line(
            runtime,
            request,
            prompt,
            turn_output.npc_utterance,
            ending_type,
            hidden_agenda,
            timing,
            max(
                REPETITION_RETRY_MIN_TIMEOUT_S,
                REPETITION_RETRY_TIMEOUT_FACTOR
                * ((observation.final_at or time.perf_counter()) - observation.sent_at),
            ),
            public_brief=public_brief,
            decided=(
                closing_note(logic, ruling, turn_logic.state, ending_type)
                if logic is not None and ruling is not None and turn_logic is not None else ""
            ),
            allowed=(
                functools.partial(keep_closing, logic, ruling, turn_output.npc_utterance)
                if logic is not None and ruling is not None else None
            ),
        )
        if closing_line:
            turn_output.npc_utterance = f"{turn_output.npc_utterance.rstrip()} {closing_line}"
            turn_parse_events.append(TurnEvent(
                event_type="closing_line_added",
                reason=f"the {ending_type} ending fired on a reply that ended with a question",
            ))
        else:
            turn_parse_events.append(TurnEvent(
                event_type="closing_line_skipped", reason=why_not, rejected_by=rejected_by,
            ))

    # 13. Persist atomically. Use `with conn:` so a mid-transaction failure
    # triggers an automatic rollback instead of leaving a dirty open transaction
    # on the singleton connection.
    now = datetime.now(timezone.utc).isoformat()
    player_turn_number = turn_number * 2 - 1
    npc_turn_number = turn_number * 2

    # State snapshot stored on the NPC turn row so any completed game turn can
    # serve as a fork point for branch sessions (see branch_service.py).
    # The ledger is never written away: with no state to write (the engine
    # could not load it), what the row held goes back as it was.
    logic_state_dict = (
        logic_state_after.to_dict() if logic_state_after is not None else inputs.stored_logic_state
    )
    state_snapshot_json = json.dumps({
        "state_vars": delta_result.new_state,
        "fired_events": list(fired_event_ids),
        "logic_state": logic_state_dict,
    })

    # Prompt metadata stored for debugging. Only non-private fields are kept:
    # token count, truncation flag, and which layers were present. The raw
    # prompt text and NPC private persona content are never written to the log.
    prompt_metadata_payload = json.dumps({
        "estimated_token_count": prompt.estimated_token_count,
        "was_truncated": prompt.was_truncated,
        "layers_present": list(prompt.layer_map.keys()),
    })

    # The meters: the visible variables, and with state of the scenario's own
    # only those it plays, the ones that can move (issue #580): the ones the
    # model moves and the ones the scenario's logic drives.
    shown = list(played or [])
    if logic is not None:
        shown += [name for name in logic.derived_variables if name not in shown]
    visible, _ = partition_state_by_visibility(delta_result.new_state, var_defs, shown or None)

    # What the logic added to a line the socket had already closed, for a
    # client that showed the streamed line: it rides with the closing line.
    appended = closing_line
    if logic_tail and not stream_state["final_sent"]:
        appended = f"{logic_tail.strip()} {closing_line}" if closing_line else logic_tail.strip()
    logic_view: Optional[Dict[str, Any]] = None
    if logic is not None:
        try:
            logic_view = public_view(logic, logic_state_after)
        except Exception:  # noqa: BLE001
            logger.exception("Could not build the logic view for session %s", session_id)

    _stop_here_if_unwanted(still_wanted)
    persist_started = time.perf_counter()
    with conn:
        kept_state = _finished_state(conn, session_id)
        rows_state = kept_state or new_flow_state
        player_cursor = conn.execute(
            "INSERT INTO turn_session_turns "
            "(session_id, turn_number, role, content, source_mode, barged_in, flow_state_after, "
            "turn_id, created_at) "
            "VALUES (?, ?, 'player', ?, ?, ?, ?, ?, ?)",
            (
                session_id, player_turn_number, normalized, source_mode, int(barged_in), rows_state,
                turn_id, received_at,
            ),
        )
        npc_cursor = conn.execute(
            "INSERT INTO turn_session_turns "
            "(session_id, turn_number, role, content, emotion, state_delta_json, event_flags_json, "
            "safety_json, raw_output_json, output_json, flow_state_after, state_snapshot_json, "
            "turn_id, created_at) "
            "VALUES (?, ?, 'npc', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                session_id,
                npc_turn_number,
                turn_output.npc_utterance,
                turn_output.npc_emotion,
                json.dumps(dict(delta_result.actual_changes)),
                json.dumps(turn_output.event_flags),
                json.dumps({
                    "status": turn_output.safety.status,
                    "reason": turn_output.safety.reason,
                }),
                raw_text,
                # The turn as it was validated and committed (issue #527): what
                # the debrief scores, whatever the raw output above looked like.
                json.dumps(turn_output_record(turn_output)),
                rows_state,
                state_snapshot_json,
                turn_id,
                now,
            ),
        )

        # Persist discrete turn events.
        events_to_insert: List[tuple] = []
        if barged_in:
            events_to_insert.append((
                session_id, turn_number, "barge_in",
                json.dumps({"turn_number": turn_number}), now,
            ))
        events_to_insert.append((
            session_id,
            turn_number,
            "state_delta",
            json.dumps({
                "actual_changes": dict(delta_result.actual_changes),
                "rejected_keys": delta_result.rejected_keys,
            }),
            now,
        ))
        for event_id in triggered_events:
            events_to_insert.append((
                session_id, turn_number, "scenario_event",
                json.dumps({"event_id": event_id}), now,
            ))
        if ruling is not None:
            # What the engine ruled on this turn and what the turn left in the
            # ledger: the debrief's "how this was decided", and the export's.
            # No private figure is in it: a ruling only ever holds figures
            # that were on the table.
            events_to_insert.append((
                session_id, turn_number, "scenario_logic",
                json.dumps({
                    "ruling": ruling.to_event(),
                    "moves": list(turn_logic.moves) if turn_logic is not None else list(ruling.moves),
                    "row": dict(turn_logic.row) if turn_logic is not None else None,
                    "ending": turn_logic.ending if turn_logic is not None else None,
                }),
                now,
            ))
        if turn_output.rubric_observations:
            events_to_insert.append((
                session_id, turn_number, "rubric_observations",
                json.dumps([
                    {
                        "rubric_id": obs.rubric_id,
                        "observation": obs.observation,
                        "score_delta": obs.score_delta,
                    }
                    for obs in turn_output.rubric_observations
                ]), now,
            ))
        if turn_output.safety.status == "redirect":
            events_to_insert.append((
                session_id, turn_number, "safety_redirect",
                json.dumps({"reason": turn_output.safety.reason}), now,
            ))
        elif turn_output.safety.status == "stop":
            events_to_insert.append((
                session_id, turn_number, "safety_stop",
                json.dumps({"reason": turn_output.safety.reason}), now,
            ))
        if ending_type and not kept_state:
            events_to_insert.append((
                session_id, turn_number, "session_ending",
                json.dumps({
                    "ending_type": ending_type,
                    "summary": turn_output.session_control.ending_summary,
                }),
                now,
            ))
        events_to_insert.append((
            session_id, turn_number, "prompt_metadata", prompt_metadata_payload, now,
        ))
        events_to_insert.append((
            session_id, turn_number, "debug",
            json.dumps({
                "used_fallback": used_fallback,
                "salvaged": salvaged,
                "streamed": bool(released_line),
                "used_native_structured_output": native_structured is not None,
                "parse_events": _debug_parse_events(turn_parse_events, save_transcript=save_transcript),
                # Lines the output check rejected this turn, by category
                # (issue #526); GET /api/sessions/{id}/debug totals them.
                "rejections": count_rejections(turn_parse_events),
            }), now,
        ))
        conn.executemany(
            "INSERT INTO turn_session_events "
            "(session_id, turn_number, event_type, payload_json, occurred_at) "
            "VALUES (?, ?, ?, ?, ?)",
            events_to_insert,
        )

        # Populate FTS only when transcript saving is enabled for this session.
        if save_transcript:
            conn.executemany(
                "INSERT INTO session_transcript_fts(session_id, turn_number, role, content) "
                "VALUES (?, ?, ?, ?)",
                [
                    (session_id, player_turn_number, "player", normalized),
                    (session_id, npc_turn_number, "npc", turn_output.npc_utterance),
                ],
            )

        new_flow_state, ending_type = _commit_session_state(
            conn,
            session_id,
            turn_number=turn_number,
            flow_state=new_flow_state,
            ending_type=ending_type,
            extra_sets="state_vars_json = ?, fired_events_json = ?, logic_state_json = ?, ",
            extra_params=(
                json.dumps(delta_result.new_state),
                json.dumps(list(fired_event_ids)),
                json.dumps(logic_state_dict) if logic_state_dict is not None else None,
            ),
        )

        # What the turn answered, kept with the turn (issue #541): a second
        # submit with this turn id is answered from it.
        result = TurnPipelineResult(
            player_content=normalized,
            player_event_id=player_cursor.lastrowid,
            npc_utterance=turn_output.npc_utterance,
            npc_emotion=turn_output.npc_emotion,
            npc_event_id=npc_cursor.lastrowid,
            state_delta=dict(delta_result.actual_changes),
            new_state_vars=delta_result.new_state,
            visible_state=visible,
            event_flags=turn_output.event_flags,
            triggered_scenario_events=triggered_events,
            rubric_observations=[
                {
                    "rubric_id": obs.rubric_id,
                    "observation": obs.observation,
                    "score_delta": obs.score_delta,
                }
                for obs in turn_output.rubric_observations
            ],
            safety_status=turn_output.safety.status,
            safety_reason=turn_output.safety.reason,
            ending_type=ending_type,
            ending_summary=turn_output.session_control.ending_summary,
            new_flow_state=new_flow_state,
            turn_number=turn_number,
            used_fallback=used_fallback,
            scenario_event_labels=_fired_event_labels(inputs.events, triggered_events),
            timing=timing,
            salvaged=salvaged,
            streamed_line=(released_line + stream_state["tail"]) if released_line else None,
            closing_line=appended,
            logic_view=logic_view,
        )
        _store_turn_result(
            conn, session_id, turn_id, result, barged_in=barged_in, occurred_at=now,
        )

    timing.persist_ms = (time.perf_counter() - persist_started) * 1000.0

    logger.debug(
        "Turn %d complete for session %s: state=%s ending=%s",
        turn_number, session_id, new_flow_state, ending_type,
    )
    return result
