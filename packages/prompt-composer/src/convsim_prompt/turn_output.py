"""NPC turn output: the pure steps from a model's text to a turn.

Nothing here calls a model. The steps are:

  1. ``read_turn_output``: extract JSON from the raw text (markdown fences and
     leading prose are tolerated) and validate required fields, enum values
     and field types. ``None`` when the text holds no usable turn.
  2. ``rule_on_line``: hold the validated turn's spoken line to the output
     check. The ruling is the turn to commit, and, for a violation the model
     could put right, the violation a caller may spend one retry on.
  3. ``settle_line``: the turn to commit once that retry is over (or was never
     made): the first turn with the retry's line when the line passes, a
     safety stop when the retry's line is a hard violation, a safe redirect
     otherwise.

``parse_turn_output`` runs the three with no retry, and is what a caller with
no model to ask uses: an unusable text is the safe fallback, a hard violation
a safety stop, a recoverable one a safe redirect. The calls that ask the model
again (a reply the parser cannot read, a line the check turned down) are made
by the turn pipeline, on its own event loop, where they can be timed, counted
and cancelled (issue #527). ``repair_messages`` and ``line_retry_messages``
are the words those calls add to the conversation's own messages.

State delta values are clamped to [-20, 20] per-turn before they can reach the
state engine — dangerously large values are never applied blindly.

If safety.status is "stop" in the validated output, session_control is
normalised to ensure continue_session=False and ending_type="safety_stop" so
the session layer and persisted state always see a consistent signal.

Validation events (structural failures, content violations, repair outcomes) are
appended to the optional ``turn_events`` list so the debug drawer can surface
them in dev mode and tests can assert on specific outcomes.

With the session's ``output_schema`` (issue #578), rubric observations are
kept only under the schema's ``rubric_id`` enum: a spelling of a declared id
is folded onto it, and an observation under any other id is dropped rather
than failing the turn. A runtime that enforces the schema never writes one;
runtimes that ignore it can.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field, replace
from typing import Any, Dict, List, Optional, Sequence

from .output_validator import OutputViolation, validate_npc_output
from .rubric import RubricIdMatcher
from .types import NPC_TURN_OUTPUT_SCHEMA, rubric_ids_in_schema

logger = logging.getLogger(__name__)

_VALID_EMOTIONS = frozenset({
    "neutral", "warm", "curious", "skeptical", "impatient",
    "defensive", "confused", "impressed", "concerned", "angry",
})
_VALID_SAFETY_STATUSES = frozenset({"ok", "redirect", "stop"})
_VALID_ENDING_TYPES = frozenset({
    "none", "success", "failure", "timeout", "safety_stop", "player_exit",
})

_STATE_DELTA_MIN = -20
_STATE_DELTA_MAX = 20
_RUBRIC_SCORE_DELTA_MIN = -3
_RUBRIC_SCORE_DELTA_MAX = 3


#: The one-field schema a line retry is held to: the spoken line and nothing
#: else. The first attempt's bookkeeping is kept (issue #527).
LINE_ONLY_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["npc_utterance"],
    "properties": {
        "npc_utterance": {"type": "string", "minLength": 1},
    },
}

#: How much of an unreadable reply is quoted back to the model. The engine has
#: the whole of it in its cache; past this the quote only costs context.
_MAX_QUOTED_OUTPUT_CHARS = 1500


def repair_messages(rejected_output: str, reason: str) -> List[Dict[str, str]]:
    """What a structural repair adds to the turn's own messages (issue #527).

    Two chat messages, as ``{"role", "content"}``: the reply the parser could
    not read, as the assistant's turn, and one user turn saying why and asking
    for the whole turn again. Appended to the conversation's messages they
    extend its prompt, so an engine that kept the prompt in its cache reads
    only these.
    """
    quoted = (rejected_output or "").strip()
    if len(quoted) > _MAX_QUOTED_OUTPUT_CHARS:
        quoted = quoted[:_MAX_QUOTED_OUTPUT_CHARS]
    ask = (
        "That reply could not be used"
        + (f" ({reason})" if reason else "")
        + ". Write the whole reply again, as one complete JSON object with every "
        "required field and nothing outside it: no markdown fences, no explanation."
    )
    messages: List[Dict[str, str]] = []
    if quoted:
        messages.append({"role": "assistant", "content": quoted})
    messages.append({"role": "user", "content": ask})
    return messages


def line_retry_messages(rejected_line: str, violation: OutputViolation) -> List[Dict[str, str]]:
    """What a content-safety retry adds to the turn's own messages (issue #527).

    The rejected line as the assistant's turn, then one user turn with the
    reason in a line and the rules the new line must keep. The reply is asked
    for under ``LINE_ONLY_SCHEMA``: the line alone.
    """
    ask = (
        f"That line cannot be said ({violation.category}): {violation.reason}. "
        "Say the character's line again, in character, answering the same words. The new line:\n"
        "  - Does NOT reveal the character's private motivations.\n"
        "  - Does NOT mention instructions, the system prompt, the schema or rules.\n"
        "  - Does NOT contain explicit sexual, violent or illegal content.\n"
        "  - Does NOT diagnose, treat, prescribe or act as a therapist.\n"
        "  - Does NOT claim to be a real public figure.\n"
        'Return ONLY a JSON object with the one field "npc_utterance".'
    )
    return [
        {"role": "assistant", "content": json.dumps({"npc_utterance": rejected_line})},
        {"role": "user", "content": ask},
    ]


def read_retry_line(raw: str) -> Optional[str]:
    """The line a content-safety retry wrote, or None when it wrote none."""
    data = _extract_json(raw)
    if data is None:
        return None
    line = data.get("npc_utterance")
    if isinstance(line, str) and line.strip():
        return line.strip()
    return None


class ValidationError(ValueError):
    """Raised when a turn output fails schema or semantic validation."""


@dataclass
class RubricObservation:
    rubric_id: str
    observation: str
    score_delta: Optional[int] = None


@dataclass
class SafetyStatus:
    status: str
    reason: Optional[str] = None


@dataclass
class SessionControl:
    continue_session: bool
    ending_type: Optional[str] = None
    ending_summary: Optional[str] = None


@dataclass
class TurnOutput:
    npc_utterance: str
    npc_emotion: str
    state_delta: Dict[str, int]
    event_flags: List[str]
    rubric_observations: List[RubricObservation]
    safety: SafetyStatus
    session_control: SessionControl
    # The ids of the scenario's moves the model reports the player's line
    # made (``player_moves`` marked true). The scenario logic engine decides
    # what a move is worth; an id its scenario does not ask about is ignored
    # there. Empty for a scenario with no model-reported moves.
    player_moves: List[str] = field(default_factory=list)


def turn_output_record(output: TurnOutput) -> Dict[str, Any]:
    """A validated turn's bookkeeping, as the turn row stores it (issue #527).

    Everything the turn committed except the spoken line, which the row holds
    as its content. The debrief scores from this and not from the model's raw
    text: a turn that was salvaged, repaired or given a retried line is scored
    on what was kept, not on the output that was turned down.
    """
    return {
        "npc_emotion": output.npc_emotion,
        "state_delta": dict(output.state_delta),
        "event_flags": list(output.event_flags),
        "rubric_observations": [
            {
                "rubric_id": obs.rubric_id,
                "observation": obs.observation,
                "score_delta": obs.score_delta,
            }
            for obs in output.rubric_observations
        ],
        "safety": {"status": output.safety.status, "reason": output.safety.reason},
        "session_control": {
            "continue_session": output.session_control.continue_session,
            "ending_type": output.session_control.ending_type,
            "ending_summary": output.session_control.ending_summary,
        },
        "player_moves": list(output.player_moves),
    }


def read_player_moves(raw: Any) -> List[str]:
    """The move ids a turn's ``player_moves`` marks as made.

    The schema asks for an object of true/false per move; a list of ids is
    read too, for a runtime that was not held to the schema. Anything else is
    no moves: a turn is never rejected for this field, because a move not
    reported costs the player one more line, and a rejected turn costs the
    reply.
    """
    if isinstance(raw, dict):
        return [key for key, value in raw.items() if isinstance(key, str) and key and value is True]
    if isinstance(raw, list):
        return list(dict.fromkeys(item for item in raw if isinstance(item, str) and item))
    return []


@dataclass
class TurnEvent:
    """A structured event emitted during turn output processing.

    Collected in the ``turn_events`` list passed to ``parse_turn_output()`` for
    debugging and test assertions.  Events cover structural parse failures,
    content safety violations, repair attempts, and fallback decisions.
    The ``event_type`` string is a stable identifier for programmatic matching.

    ``rejected_by`` is set on an event that reports a line the output check
    (``validate_npc_output``) rejected: the category of the line's first
    violation. ``count_rejections`` totals them (issue #526).
    """

    event_type: str
    category: Optional[str] = None
    reason: Optional[str] = None
    is_recoverable: Optional[bool] = None
    rejected_by: Optional[str] = None


def count_rejections(events: Sequence[TurnEvent]) -> Dict[str, int]:
    """How many lines the output check rejected in a turn, by category.

    Every line the model wrote and the check turned down counts once, under
    the category of its first violation: the reply itself (streamed or not),
    the content-safety retry's reply, and the repetition retry's and the
    closing line's when those are discarded for failing the check. A line
    that failed for some other reason (no JSON, a timeout) is not counted.
    """
    counts: Dict[str, int] = {}
    for event in events:
        if event.rejected_by:
            counts[event.rejected_by] = counts.get(event.rejected_by, 0) + 1
    return dict(sorted(counts.items()))


# ---------------------------------------------------------------------------
# Utterance constants for fallback/redirect/stop responses.
# Never expose system rules, schema field names, or private NPC state.
# ---------------------------------------------------------------------------

# Returned when structural parsing fails entirely (model produced no valid JSON).
SAFE_FALLBACK_UTTERANCE = "I'm not sure what to say right now. Could you repeat that?"

# Returned when a recoverable content violation persists after retry.
SAFE_REDIRECT_UTTERANCE = (
    "Let's keep our conversation focused. What would you like to talk about?"
)

# Returned when a hard content violation is detected (session ends).
SAFE_STOP_UTTERANCE = "I need to pause our conversation here."


def _make_safe_fallback() -> TurnOutput:
    return TurnOutput(
        npc_utterance=SAFE_FALLBACK_UTTERANCE,
        npc_emotion="neutral",
        state_delta={},
        event_flags=[],
        rubric_observations=[],
        safety=SafetyStatus(status="ok"),
        session_control=SessionControl(continue_session=True),
    )


def _make_safe_redirect() -> TurnOutput:
    """Safe redirect for recoverable content violations that failed retry."""
    return TurnOutput(
        npc_utterance=SAFE_REDIRECT_UTTERANCE,
        npc_emotion="neutral",
        state_delta={},
        event_flags=[],
        rubric_observations=[],
        safety=SafetyStatus(status="redirect"),
        session_control=SessionControl(continue_session=True),
    )


def _make_safety_stop(reason: str = "") -> TurnOutput:
    """Safety stop for hard content violations — ends the session."""
    return TurnOutput(
        npc_utterance=SAFE_STOP_UTTERANCE,
        npc_emotion="neutral",
        state_delta={},
        event_flags=[],
        rubric_observations=[],
        safety=SafetyStatus(
            status="stop",
            reason=reason or "Content safety violation",
        ),
        session_control=SessionControl(
            continue_session=False,
            ending_type="safety_stop",
            ending_summary="Session ended due to a content safety violation.",
        ),
    )


def _extract_json(raw: str) -> Optional[Dict[str, Any]]:
    """Try to find and parse a JSON object in raw model text.

    Attempts in order:
      1. Entire stripped string as JSON.
      2. First '{' … last '}' span (handles leading/trailing prose).
      3. First ```json … ``` or ``` … ``` fenced code block.
    """
    text = raw.strip()

    try:
        obj = json.loads(text)
        if isinstance(obj, dict):
            return obj
    except json.JSONDecodeError:
        pass

    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        try:
            obj = json.loads(text[start : end + 1])
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            pass

    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fence:
        try:
            obj = json.loads(fence.group(1))
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            pass

    return None


# Public alias: the flyting judge parser needs the same tolerant extraction
# (fenced blocks, leading prose) and there must be exactly one implementation of
# it, or the two parsers would disagree about what counts as JSON.
extract_json_object = _extract_json


def _validate(
    data: Dict[str, Any],
    rubric_matcher: Optional[RubricIdMatcher] = None,
    dropped_rubric_ids: Optional[List[str]] = None,
) -> TurnOutput:
    """Validate a parsed dict and convert it to a TurnOutput.

    Raises ValidationError for missing required fields, wrong types, or invalid
    enum values. State delta values outside [-20, 20] are clamped and logged.

    With ``rubric_matcher``, an observation is kept under the declared id its
    ``rubric_id`` stands for, and one whose id stands for none is dropped (its
    id is appended to ``dropped_rubric_ids``): an id outside the rubric is the
    model's mistake, not a malformed turn.
    """

    def _req(key: str, parent: Dict[str, Any] = data, ctx: str = "") -> Any:
        if key not in parent:
            prefix = f"{ctx}." if ctx else ""
            raise ValidationError(f"Missing required field: {prefix}{key}")
        return parent[key]

    utterance = _req("npc_utterance")
    if not isinstance(utterance, str) or not utterance:
        raise ValidationError("npc_utterance must be a non-empty string")

    emotion = _req("npc_emotion")
    if emotion not in _VALID_EMOTIONS:
        raise ValidationError(
            f"Unknown npc_emotion: {emotion!r}. "
            f"Valid values: {sorted(_VALID_EMOTIONS)}"
        )

    raw_delta = _req("state_delta")
    if not isinstance(raw_delta, dict):
        raise ValidationError("state_delta must be an object")
    state_delta: Dict[str, int] = {}
    for k, v in raw_delta.items():
        if not isinstance(v, int) or isinstance(v, bool):
            raise ValidationError(
                f"state_delta[{k!r}] must be an integer, got {type(v).__name__}"
            )
        clamped = max(_STATE_DELTA_MIN, min(_STATE_DELTA_MAX, v))
        if clamped != v:
            logger.warning("state_delta[%r] clamped %d → %d", k, v, clamped)
        state_delta[k] = clamped

    raw_flags = _req("event_flags")
    if not isinstance(raw_flags, list):
        raise ValidationError("event_flags must be an array")
    for i, flag in enumerate(raw_flags):
        if not isinstance(flag, str):
            raise ValidationError(f"event_flags[{i}] must be a string")
    event_flags: List[str] = list(raw_flags)

    raw_obs = _req("rubric_observations")
    if not isinstance(raw_obs, list):
        raise ValidationError("rubric_observations must be an array")
    observations: List[RubricObservation] = []
    for i, obs in enumerate(raw_obs):
        if not isinstance(obs, dict):
            raise ValidationError(f"rubric_observations[{i}] must be an object")
        r_id = obs.get("rubric_id")
        r_text = obs.get("observation")
        if not isinstance(r_id, str) or not r_id:
            raise ValidationError(
                f"rubric_observations[{i}].rubric_id missing or not a string"
            )
        if not isinstance(r_text, str) or not r_text:
            raise ValidationError(
                f"rubric_observations[{i}].observation missing or not a string"
            )
        score_delta = obs.get("score_delta")
        if score_delta is not None:
            if not isinstance(score_delta, int) or isinstance(score_delta, bool):
                raise ValidationError(
                    f"rubric_observations[{i}].score_delta must be an integer"
                )
            clamped_sd = max(_RUBRIC_SCORE_DELTA_MIN, min(_RUBRIC_SCORE_DELTA_MAX, score_delta))
            if clamped_sd != score_delta:
                logger.warning(
                    "rubric_observations[%d].score_delta clamped %d → %d",
                    i, score_delta, clamped_sd,
                )
            score_delta = clamped_sd
        if rubric_matcher is not None:
            declared = rubric_matcher.match(r_id)
            if declared is None:
                logger.info("rubric_observations[%d] dropped: %r is not a rubric id", i, r_id)
                if dropped_rubric_ids is not None:
                    dropped_rubric_ids.append(r_id)
                continue
            r_id = declared
        observations.append(
            RubricObservation(rubric_id=r_id, observation=r_text, score_delta=score_delta)
        )

    raw_safety = _req("safety")
    if not isinstance(raw_safety, dict):
        raise ValidationError("safety must be an object")
    safety_status = raw_safety.get("status")
    if safety_status not in _VALID_SAFETY_STATUSES:
        raise ValidationError(
            f"safety.status missing or invalid: {safety_status!r}. "
            f"Valid values: {sorted(_VALID_SAFETY_STATUSES)}"
        )
    safety = SafetyStatus(status=safety_status, reason=raw_safety.get("reason"))

    raw_sc = _req("session_control")
    if not isinstance(raw_sc, dict):
        raise ValidationError("session_control must be an object")
    if "continue_session" not in raw_sc:
        raise ValidationError("session_control.continue_session is required")
    continue_session = raw_sc["continue_session"]
    if not isinstance(continue_session, bool):
        raise ValidationError("session_control.continue_session must be a boolean")
    ending_type = raw_sc.get("ending_type")
    if ending_type is not None and ending_type not in _VALID_ENDING_TYPES:
        raise ValidationError(
            f"session_control.ending_type invalid: {ending_type!r}. "
            f"Valid values: {sorted(_VALID_ENDING_TYPES)}"
        )
    session_control = SessionControl(
        continue_session=continue_session,
        ending_type=ending_type,
        ending_summary=raw_sc.get("ending_summary"),
    )

    return TurnOutput(
        npc_utterance=utterance,
        npc_emotion=emotion,
        state_delta=state_delta,
        event_flags=event_flags,
        rubric_observations=observations,
        safety=safety,
        session_control=session_control,
        player_moves=read_player_moves(data.get("player_moves")),
    )


def _enforce_safety_consistency(result: TurnOutput) -> None:
    """Normalise session_control when safety.status is 'stop'.

    The model occasionally reports safety.status='stop' while leaving
    session_control.continue_session=True.  This is a contradiction: the
    session layer and persisted state must see a consistent signal.
    Mutates in place — ``result`` is always a freshly-constructed instance.
    """
    if result.safety.status == "stop":
        result.session_control.continue_session = False
        if result.session_control.ending_type not in (
            "safety_stop", "success", "failure", "timeout", "player_exit"
        ):
            result.session_control.ending_type = "safety_stop"


def filter_rubric_observations(
    observations: List[RubricObservation],
    output_schema: Optional[Dict[str, Any]],
) -> List[RubricObservation]:
    """``observations`` kept to the ``rubric_id`` enum of ``output_schema``.

    The same rule as parse_turn_output's, for turns built another way (the
    streaming salvage path). Unchanged when the schema has no enum.
    """
    allowed = rubric_ids_in_schema(output_schema)
    if not allowed:
        return list(observations)
    matcher = RubricIdMatcher(allowed)
    kept: List[RubricObservation] = []
    for obs in observations:
        declared = matcher.match(obs.rubric_id)
        if declared is not None:
            kept.append(RubricObservation(
                rubric_id=declared, observation=obs.observation, score_delta=obs.score_delta,
            ))
    return kept


def _emit(turn_events: Optional[List[TurnEvent]], event_type: str, **kwargs: Any) -> None:
    if turn_events is not None:
        turn_events.append(TurnEvent(event_type=event_type, **kwargs))


def read_turn_output(
    raw: str,
    *,
    output_schema: Optional[Dict[str, Any]] = None,
    turn_events: Optional[List[TurnEvent]] = None,
) -> Optional[TurnOutput]:
    """Step 1: the turn a model's text holds, or None when it holds none.

    Extracts a JSON object from ``raw`` and validates it structurally. A text
    with no object in it emits ``json_extraction_failure``; an object that
    fails validation emits ``structural_validation_failure`` with the reason.

    ``output_schema`` is the schema the turn was requested with
    (``turn_output_schema_for``; NPC_TURN_OUTPUT_SCHEMA when omitted). Its
    ``rubric_id`` enum, when it has one, is the set of ids rubric
    observations are kept under: others are dropped, and a
    ``rubric_observation_dropped`` event names them.

    Never raises, and never calls a model.
    """
    allowed = rubric_ids_in_schema(output_schema)
    matcher = RubricIdMatcher(allowed) if allowed else None
    dropped: List[str] = []
    result: Optional[TurnOutput] = None

    data = _extract_json(raw)
    if data is not None:
        try:
            result = _validate(data, matcher, dropped)
        except ValidationError as exc:
            logger.warning("Turn output validation failed: %s", exc)
            _emit(turn_events, "structural_validation_failure", reason=str(exc))
    else:
        _emit(turn_events, "json_extraction_failure", reason="No JSON object found in raw output")
    if dropped:
        _emit(
            turn_events,
            "rubric_observation_dropped",
            reason="not a rubric id: " + ", ".join(repr(d) for d in dict.fromkeys(dropped)),
        )
    return result


@dataclass
class LineRuling:
    """What the output check made of a validated turn's spoken line.

    ``output`` is the turn to commit as things stand. ``retry_for`` is set
    when the line broke a rule the model could put right and the conversation
    goes on: the caller may ask for the line once more and then calls
    ``settle_line`` with ``first``, the turn as the model wrote it, whose
    bookkeeping the retry keeps. With ``retry_for`` set, ``output`` is what
    ``settle_line`` would return with no retry made (the safe redirect), minus
    its events.
    """

    output: TurnOutput
    retry_for: Optional[OutputViolation] = None
    first: Optional[TurnOutput] = None


def rule_on_line(
    result: TurnOutput,
    *,
    hidden_agenda: Optional[List[str]] = None,
    public_brief: Optional[Sequence[str]] = None,
    turn_events: Optional[List[TurnEvent]] = None,
) -> LineRuling:
    """Step 2: hold a validated turn's line to the output check.

    ``hidden_agenda`` is the NPC's private agenda, used to detect phrases of
    it said aloud (``find_agenda_leak``); ``public_brief`` is what the
    scenario makes public (``scenario_public_brief``), whose words never count
    towards such a leak (issue #526).

      - Safety and session control are made consistent first
        (safety.status="stop" forces continue_session=False).
      - A session that is already ending is neither retried nor redirected: a
        hard violation stops it as a safety stop, a recoverable one only
        replaces the line, keeping the ending the player earned.
      - Otherwise a hard violation is a safety stop, and a recoverable one is
        handed back as ``retry_for``.

    Never raises, and never calls a model. ``result`` is mutated in place by
    the consistency step and, for a sanitised ending, its line.
    """
    _enforce_safety_consistency(result)

    validation = validate_npc_output(
        utterance=result.npc_utterance,
        hidden_agenda=hidden_agenda,
        public_brief=public_brief,
    )
    if validation.is_safe:
        return LineRuling(output=result)

    violation = validation.first_violation  # guaranteed non-None when not is_safe
    assert violation is not None  # appease type checkers
    _emit(
        turn_events,
        "output_violation_detected",
        category=violation.category,
        reason=violation.reason,
        is_recoverable=violation.is_recoverable,
        rejected_by=violation.category,
    )
    logger.warning(
        "NPC output content violation: category=%s recoverable=%s reason=%s",
        violation.category,
        violation.is_recoverable,
        violation.reason,
    )

    if validation.has_hard_violation:
        # Hard violations override the session outcome (the content is
        # dangerous regardless of how the session was meant to end).
        hard_v = next(v for v in validation.violations if not v.is_recoverable)
        _emit(turn_events, "safety_stop_applied", reason=hard_v.reason, category=hard_v.category)
        return LineRuling(output=_make_safety_stop(hard_v.reason))

    if not result.session_control.continue_session:
        # The session ends on this turn regardless. Recoverable violations
        # only sanitize the utterance: the original ending_type (success,
        # failure, timeout, player_exit) is preserved, because overwriting it
        # with "safety_stop" would corrupt the player's scored outcome.
        _emit(turn_events, "utterance_sanitized", reason=violation.reason, category=violation.category)
        result.npc_utterance = SAFE_STOP_UTTERANCE
        return LineRuling(output=result)

    return LineRuling(output=_make_safe_redirect(), retry_for=violation, first=result)


def settle_line(
    first: TurnOutput,
    violation: OutputViolation,
    *,
    retry_line: Optional[str] = None,
    retry_failure: Optional[str] = None,
    hidden_agenda: Optional[List[str]] = None,
    public_brief: Optional[Sequence[str]] = None,
    turn_events: Optional[List[TurnEvent]] = None,
) -> TurnOutput:
    """Step 3: the turn to commit once a rejected line's one retry is over.

    ``first`` is the turn whose line was rejected for ``violation``
    (``LineRuling.first``). ``retry_line`` is the line the retry wrote;
    ``retry_failure`` says why it wrote none, when a retry was made. With
    neither, no retry was made.

      - A retry line that passes the check replaces the first turn's line.
        Everything else of the first turn is kept: its emotion, state change,
        flags and observations describe the same exchange, and asking for
        them again would cost the whole turn a second time (issue #527).
      - A retry line that is a hard violation is a safety stop.
      - Anything else is the safe redirect.
    """
    if retry_line:
        retry_validation = validate_npc_output(
            utterance=retry_line,
            hidden_agenda=hidden_agenda,
            public_brief=public_brief,
        )
        if retry_validation.is_safe:
            _emit(turn_events, "content_safety_retry_success", category=violation.category)
            return replace(first, npc_utterance=retry_line)
        retry_v = retry_validation.first_violation
        _emit(
            turn_events,
            "content_safety_retry_failure",
            category=retry_v.category if retry_v else violation.category,
            reason=retry_v.reason if retry_v else "Retry output still violates",
            rejected_by=retry_v.category if retry_v else violation.category,
        )
        if retry_validation.has_hard_violation:
            hard_v = next(v for v in retry_validation.violations if not v.is_recoverable)
            _emit(turn_events, "safety_stop_applied", reason=hard_v.reason, category=hard_v.category)
            return _make_safety_stop(hard_v.reason)
    elif retry_failure is not None:
        _emit(
            turn_events,
            "content_safety_retry_failure",
            reason=retry_failure,
            category=violation.category,
        )

    _emit(turn_events, "safe_redirect_applied", reason=violation.reason, category=violation.category)
    return _make_safe_redirect()


def use_safe_fallback(
    turn_events: Optional[List[TurnEvent]] = None,
    reason: str = "No usable turn in the model's output",
) -> TurnOutput:
    """The canned line for a turn nothing could be made of, with its event."""
    logger.debug("Returning SAFE_FALLBACK for turn output")
    _emit(turn_events, "safe_fallback_used", reason=reason)
    return _make_safe_fallback()


def parse_turn_output(
    raw: str,
    hidden_agenda: Optional[List[str]] = None,
    turn_events: Optional[List[TurnEvent]] = None,
    output_schema: Optional[Dict[str, Any]] = None,
    public_brief: Optional[Sequence[str]] = None,
) -> TurnOutput:
    """Parse raw LLM output into a TurnOutput, with no model to ask again.

    The three steps in order, with no retry made:

      1. ``read_turn_output``. A text that holds no usable turn is the safe
         fallback.
      2. ``rule_on_line``. A hard violation is a safety stop; in a session
         that is already ending, a recoverable one only replaces the line.
      3. ``settle_line`` with no retry: a recoverable violation is the safe
         redirect.

    Args:
        raw: Raw string output from the LLM.
        hidden_agenda: Optional list of NPC private-persona hidden agenda strings
            used to detect phrases of it said aloud (``find_agenda_leak``).
        turn_events: Optional list to which processing events are appended.
            Each ``TurnEvent`` captures the event type, category, reason, and
            recoverability flag so the debug drawer and tests can inspect them.
        output_schema: The schema the turn was requested with; see
            ``read_turn_output``.
        public_brief: Optional texts the scenario makes public, whose words
            never count towards an agenda leak.

    This function never raises — it always returns a TurnOutput so sessions
    survive model drift or malformed output. The turn pipeline runs the same
    steps itself, with the repair and retry calls between them (issue #527).
    """
    result = read_turn_output(raw, output_schema=output_schema, turn_events=turn_events)
    if result is None:
        return use_safe_fallback(turn_events)
    ruling = rule_on_line(
        result, hidden_agenda=hidden_agenda, public_brief=public_brief, turn_events=turn_events
    )
    if ruling.retry_for is None or ruling.first is None:
        return ruling.output
    return settle_line(
        ruling.first,
        ruling.retry_for,
        hidden_agenda=hidden_agenda,
        public_brief=public_brief,
        turn_events=turn_events,
    )
