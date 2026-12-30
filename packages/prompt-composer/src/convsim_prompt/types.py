"""Shared data types for the layered prompt composer."""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence


@dataclass
class NpcPublicPersona:
    occupation: str
    speaking_style: str
    demeanor: str


@dataclass
class NpcPrivatePersona:
    hidden_agenda: List[str]
    biases_to_simulate: List[str] = field(default_factory=list)
    boundaries: List[str] = field(default_factory=list)


@dataclass
class NpcData:
    npc_id: str
    display_name: str
    public_persona: NpcPublicPersona
    private_persona: NpcPrivatePersona


@dataclass
class DifficultySettings:
    """Knob values for one named difficulty preset.

    Each knob is 0-100.  The midpoint (50) is the neutral baseline; values above
    or below steer NPC behaviour in the direction described.

    ``description`` is the preset's authored one-line description from the
    scenario YAML (``difficulty.options.<preset>.description``), e.g. "Ray
    holds his position but responds to good arguments". It is the only
    behaviour text a mid-range preset such as ``standard`` has, since the knob
    fragments only speak at the extremes.
    """
    patience: int = 50       # higher → NPC stays engaged longer
    volatility: int = 50     # higher → state meters shift more per turn
    disclosure: int = 50     # higher → NPC volunteers more information
    time_pressure: int = 50  # higher → NPC signals urgency / turn budget pressure
    description: Optional[str] = None


@dataclass
class ResponseStyleOverrides:
    """Per-scenario overrides for NPC response style constraints."""
    max_words: int = 90
    max_questions_per_turn: int = 2
    allow_short_responses: bool = True
    avoid_monologues: bool = True


@dataclass
class RubricDimension:
    """One scoring dimension of a scenario rubric (a rubric file's ``dimensions[]``).

    ``low``, ``medium`` and ``high`` are the authored band descriptions
    (``scoring.low`` and so on). ``weight`` is the optional relative weight
    the overall score uses; None when the rubric gives the dimension none.
    """
    id: str
    name: str
    description: str = ""
    low: str = ""
    medium: str = ""
    high: str = ""
    weight: Optional[float] = None


@dataclass
class ScenarioRubric:
    """The rubric a scenario's ``rubric: ref:`` names, as play uses it (issue #578)."""
    rubric_id: str
    title: str
    dimensions: List[RubricDimension] = field(default_factory=list)

    @property
    def dimension_ids(self) -> List[str]:
        return [d.id for d in self.dimensions]


@dataclass
class StateVariableCue:
    """What an authored event says one level of a variable means (issue #580).

    ``direction`` is "above" or "below" and ``threshold`` the event's
    threshold; ``text`` is the event's ``npc_instruction``, of which the
    STATE_VARIABLES layer quotes the first sentence when the variable has no
    authored description.
    """
    direction: str
    threshold: int
    text: str


@dataclass
class StateVariable:
    """One state variable the model updates every turn (issue #580).

    ``description`` is the meaning the scenario authored for it (or, for an
    engine baseline the scenario relies on, the engine's own one-line
    meaning); "" when there is none, and then ``cues`` from the scenario's
    events say what its levels mean. ``max_delta_per_turn`` is the engine's
    per-turn clamp, which the STATE_VARIABLES layer states; the turn schema
    leaves the value unbounded (see ``_state_delta_schema``).
    """
    name: str
    min: int = 0
    max: int = 100
    max_delta_per_turn: int = 20
    description: str = ""
    cues: List[StateVariableCue] = field(default_factory=list)


@dataclass
class ScenarioData:
    scenario_id: str
    title: str
    player_role_label: str
    player_role_brief: str
    npc: NpcData
    difficulty: str = "standard"
    difficulty_settings: Optional[DifficultySettings] = None
    response_style: Optional[ResponseStyleOverrides] = None
    opening_npc_says: Optional[str] = None
    player_visible_goals: List[str] = field(default_factory=list)
    # The scenario's rubric, loaded from its pack (issue #578). None for the
    # hardcoded catalog entries and for a pack scenario whose rubric file is
    # missing or unreadable: those play, and debrief, as they always have.
    rubric: Optional[ScenarioRubric] = None
    # The state variables the scenario plays, in prompt order: the ones it
    # declares, then the engine baselines its events or endings read (issue
    # #580). The STATE_VARIABLES layer explains them, CURRENT_STATE lists only
    # them and the turn schema requires each in state_delta. Empty for a
    # scenario that configures no state (most of the hardcoded catalog): its
    # prompt lists every variable and its state_delta stays free-form, as
    # before.
    state_variables: List[StateVariable] = field(default_factory=list)
    # The scenario's authored summary, as the library card and setup screen
    # show it. The turn prompt does not render it; it is part of the public
    # brief whose words the output check's agenda comparison ignores (issue
    # #526, ``convsim_prompt.output_validator.scenario_public_brief``).
    summary: str = ""
    # The scenario's discrete logic, as its prompt carries it (the rules
    # themselves are applied by convsim_core.scenario_logic). ``logic_brief``
    # is the constant part, one instruction per line, an item under the line
    # before it opening with "- ": the SCENARIO_LOGIC layer. ``logic_moves``
    # are the ids of the player moves the model reports each turn: the keys
    # of ``player_moves`` in the turn schema. ``logic_rules_each_turn`` is
    # True when a ruling on the player's line reaches the prompt every turn
    # (a negotiation), which moves where the engine's read-ahead stops.
    # All empty for a scenario that declares no logic: its prompt and schema
    # are what they were.
    logic_brief: List[str] = field(default_factory=list)
    logic_moves: List[str] = field(default_factory=list)
    logic_rules_each_turn: bool = False

    @property
    def rubric_dimension_ids(self) -> List[str]:
        """The rubric's dimension ids, or [] when the scenario has no rubric."""
        return self.rubric.dimension_ids if self.rubric else []

    @property
    def state_variable_names(self) -> List[str]:
        """The names of ``state_variables``, or [] when the scenario plays none."""
        return [v.name for v in self.state_variables]


@dataclass
class SafetyPolicy:
    policy_id: str
    content_rating: str
    prohibited: List[str]
    redirects: Dict[str, str] = field(default_factory=dict)


@dataclass
class SessionState:
    variables: Dict[str, int]
    turn_number: int = 0


@dataclass
class TranscriptEntry:
    speaker: str  # "player" or "npc"
    text: str
    turn_number: int


# Canonical structured output schema for NPC turns (SPEC §6.4).
# How much rubric bookkeeping a turn may write (issue #543): at most this many
# observations, each one sentence of about this many words, with a grammar cap
# in characters about 1.5 times as long (a cap cuts mid-word).
MAX_OBSERVATIONS = 2
OBSERVATION_WORDS = 15
OBSERVATION_MAX_CHARS = 140

# Adapters may pass this to native JSON-mode APIs (Ollama, llama.cpp grammar)
# in addition to embedding it in the prompt.
NPC_TURN_OUTPUT_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "required": [
        "npc_utterance",
        "npc_emotion",
        "state_delta",
        "event_flags",
        "rubric_observations",
        "safety",
        "session_control",
    ],
    "properties": {
        "npc_utterance": {
            "type": "string",
            "description": "The exact words the NPC says to the player.",
        },
        "npc_emotion": {
            "type": "string",
            "enum": [
                "neutral", "warm", "curious", "skeptical", "impatient",
                "defensive", "confused", "impressed", "concerned", "angry",
            ],
        },
        "state_delta": {
            "type": "object",
            "additionalProperties": {
                "type": "integer",
                "minimum": -20,
                "maximum": 20,
            },
        },
        "event_flags": {"type": "array", "items": {"type": "string"}},
        # Bounded (issue #543): only the debrief reads these, and every token
        # written is time the player waits; on a laptop processor three
        # 25-word observations were most of a turn's 20 s of bookkeeping.
        # The prompt asks for one short sentence (OBSERVATION_WORDS words);
        # the grammar's character cap is a backstop about 1.5 times that,
        # since it cuts mid-word.
        "rubric_observations": {
            "type": "array",
            "maxItems": MAX_OBSERVATIONS,
            "items": {
                "type": "object",
                "required": ["rubric_id", "observation"],
                "properties": {
                    "rubric_id": {"type": "string"},
                    "observation": {"type": "string", "maxLength": OBSERVATION_MAX_CHARS},
                    "score_delta": {
                        "type": "integer",
                        "minimum": -3,
                        "maximum": 3,
                    },
                },
            },
        },
        "safety": {
            "type": "object",
            "required": ["status"],
            "properties": {
                "status": {
                    "type": "string",
                    "enum": ["ok", "redirect", "stop"],
                },
                "reason": {"type": "string"},
            },
        },
        "session_control": {
            "type": "object",
            "required": ["continue_session"],
            "properties": {
                "continue_session": {"type": "boolean"},
                "ending_type": {
                    "type": "string",
                    "enum": [
                        "none", "success", "failure",
                        "timeout", "safety_stop", "player_exit",
                    ],
                },
                "ending_summary": {"type": "string"},
            },
        },
    },
}


def _state_delta_schema(state_variables: Sequence["StateVariable"]) -> Optional[Dict[str, Any]]:
    """``state_delta`` with one required integer per played variable, or None for none.

    Every variable is ``required`` and no other key is allowed: llama.cpp's
    converter writes required properties as mandatory keys, in ``properties``
    order, and has no ``minProperties``, so an optional property leaves
    ``{}`` the shortest path through the grammar, which is what the starter
    model took (issue #580, P4: one authored variable written in twenty
    turns). Zero stays a valid value, so "no change" is still one token.
    Without ``additionalProperties: false`` the grammar would also offer
    free-form keys, where the model wrote the generic baseline names the
    prompt no longer shows.

    The values carry no ``minimum``/``maximum``. The per-turn limit is in the
    STATE_VARIABLES layer and the engine clamps to it (``apply_state_delta``).
    A bounded integer becomes a digit-by-digit grammar, and the starter
    model's tokenizer writes numbers one digit at a time, so under a bound of
    6 an intended 10 stops after its "1": the grammar would turn a strong
    move into a weak one, where the clamp keeps it the strongest allowed.
    """
    properties: Dict[str, Any] = {}
    for variable in state_variables:
        name = variable.name
        if not isinstance(name, str) or not name or name in properties:
            continue
        properties[name] = {"type": "integer"}
    if not properties:
        return None
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def _player_moves_schema(move_ids: Sequence[str]) -> Optional[Dict[str, Any]]:
    """``player_moves`` with one required true/false per move, or None for none.

    An object of required booleans, not a list of ids, for the reason
    ``_state_delta_schema`` gives: the engine's grammar makes a required
    property a mandatory key, so the model must say yes or no to each move,
    where an array's shortest path is ``[]`` and a small model takes it every
    turn. A boolean is one token.
    """
    properties: Dict[str, Any] = {}
    for move_id in move_ids:
        if isinstance(move_id, str) and move_id and move_id not in properties:
            properties[move_id] = {"type": "boolean"}
    if not properties:
        return None
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def build_npc_turn_output_schema(
    *,
    rubric_ids: Optional[Sequence[str]] = None,
    state_variables: Optional[Sequence["StateVariable"]] = None,
    player_moves: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """The NPC turn output schema for one session: a fresh copy of the canonical one.

    With ``rubric_ids``, ``rubric_observations[].rubric_id`` becomes an
    ``enum`` of those ids (issue #578). The runtimes hand this schema to the
    engine (llama.cpp's ``response_format.schema``, Ollama's ``format``),
    whose schema-to-grammar conversion then cannot emit any other id; the
    free-string id let the starter model score dimensions the rubric does not
    have.

    With ``state_variables``, ``state_delta`` names each of them, each a
    required integer, and no other key (issue #580; see
    ``_state_delta_schema``). With ``player_moves`` (the ids of the moves a
    scenario's logic asks the model to report), the schema gains a required
    ``player_moves`` object, a true/false per id, written right after the
    line and its emotion so the spoken words are never kept waiting behind
    it. Without any of the three (a scenario with no rubric, no state of its
    own and no logic) the result equals NPC_TURN_OUTPUT_SCHEMA.

    The schema is constant for a session, and it is the last layer of the
    system prompt, which nothing per turn is part of, so making it per
    scenario costs the prompt cache nothing (issue #524).

    Only keywords both converters handle are used: ``type``, ``properties``,
    ``required``, ``enum`` of strings, ``items``, ``additionalProperties``,
    integer ``minimum``/``maximum``, and the ``maxItems``/``maxLength``
    bounds on the rubric observations (issue #543; the pinned llama.cpp
    build enforces both).
    """
    schema = copy.deepcopy(NPC_TURN_OUTPUT_SCHEMA)
    ids = list(dict.fromkeys(i for i in (rubric_ids or ()) if isinstance(i, str) and i))
    if ids:
        item = schema["properties"]["rubric_observations"]["items"]
        item["properties"]["rubric_id"] = {"type": "string", "enum": ids}
    state_delta = _state_delta_schema(state_variables or ())
    if state_delta is not None:
        schema["properties"]["state_delta"] = state_delta
    moves = _player_moves_schema(player_moves or ())
    if moves is not None:
        # Properties are written in this order, so the order is rebuilt.
        properties: Dict[str, Any] = {}
        for key, value in schema["properties"].items():
            properties[key] = value
            if key == "npc_emotion":
                properties["player_moves"] = moves
        schema["properties"] = properties
        schema["required"].insert(schema["required"].index("npc_emotion") + 1, "player_moves")
    return schema


def turn_output_schema_for(scenario: "ScenarioData") -> Dict[str, Any]:
    """The turn output schema a session of ``scenario`` is played with."""
    return build_npc_turn_output_schema(
        rubric_ids=scenario.rubric_dimension_ids,
        state_variables=scenario.state_variables,
        player_moves=scenario.logic_moves,
    )


def state_variables_in_schema(schema: Optional[Dict[str, Any]]) -> Optional[List[str]]:
    """The variables a turn output schema's ``state_delta`` is closed to, or None.

    None when ``state_delta`` takes any key (the canonical schema): then every
    variable the scenario defines may be moved, as before issue #580.
    """
    try:
        delta = schema["properties"]["state_delta"]  # type: ignore[index]
        properties = delta["properties"]
    except (KeyError, TypeError):
        return None
    if not isinstance(properties, dict) or delta.get("additionalProperties") is not False:
        return None
    names = [n for n in properties if isinstance(n, str) and n]
    return names or None


def player_moves_in_schema(schema: Optional[Dict[str, Any]]) -> List[str]:
    """The move ids a turn output schema's ``player_moves`` asks about, or []."""
    try:
        properties = schema["properties"]["player_moves"]["properties"]  # type: ignore[index]
    except (KeyError, TypeError):
        return []
    if not isinstance(properties, dict):
        return []
    return [name for name in properties if isinstance(name, str) and name]


def rubric_ids_in_schema(schema: Optional[Dict[str, Any]]) -> Optional[List[str]]:
    """The ``rubric_id`` enum of a turn output schema, or None when it has none."""
    try:
        item = schema["properties"]["rubric_observations"]["items"]  # type: ignore[index]
        enum = item["properties"]["rubric_id"]["enum"]
    except (KeyError, TypeError):
        return None
    if not isinstance(enum, list):
        return None
    ids = [i for i in enum if isinstance(i, str) and i]
    return ids or None


@dataclass
class PromptBundle:
    """Fully assembled prompt bundle ready for submission to an LLM adapter."""
    system_prompt: str
    user_prompt: str
    # Per-layer content map for dev inspection and adapter reuse.
    layer_map: Dict[str, str]
    estimated_token_count: int
    was_truncated: bool = False


@dataclass
class PromptComposerInput:
    scenario: ScenarioData
    session_state: SessionState
    safety_policy: SafetyPolicy
    player_utterance: str
    recent_transcript: List[TranscriptEntry] = field(default_factory=list)
    memory_summary: Optional[str] = None
    relationship_recap: Optional[Dict[str, Any]] = None
    max_transcript_turns: int = 6
    # Estimated tokens (characters / 4) before the transcript window halves.
    # 4,608: every scenario that ships keeps its full window at every
    # difficulty level, on a turn two events speak on. The heaviest,
    # ask_for_raise at adversarial, needs 4,440, and convsim-core's
    # tests/test_shipped_scenario_content.py holds them all to it. It was
    # 4,352 since the transcript moved into the user turn with a frame of its
    # own (issue #524), sized on the demo scenarios at the standard level
    # alone: a level's own lines (patience, disclosure, time pressure) took
    # two of them over it, and a spoken turn fills the window faster than a
    # typed one. The estimate runs high (prompts estimated at 4,100-4,350 are
    # 3,400-3,700 real tokens), and the engine's 8,192 has room either way:
    # this plus the events and logic allowances is 6,144, and the reply's
    # largest cap is 1,536.
    token_budget: int = 4608
    # The npc_instruction of each scenario event that fired for this turn, in
    # the scenario's event order (issue #580): the SCENARIO_EVENTS layer.
    scenario_event_instructions: List[str] = field(default_factory=list)
    # Where the scenario's logic stands before the player speaks (the figure
    # on the table, the stage being played): the LOGIC_STATE layer. Known as
    # soon as the previous turn commits, like the state and the events.
    logic_state: List[str] = field(default_factory=list)
    # The engine's ruling on the player's line (what it offers, how that
    # compares, the one move the NPC makes): the LOGIC_RULING layer, just
    # before the line it rules on. Empty on a turn with no ruling.
    logic_ruling: List[str] = field(default_factory=list)
