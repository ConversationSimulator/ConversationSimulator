# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import asyncio
import json
import os
from datetime import datetime, timezone
from typing import AsyncGenerator

from convsim_core.runtime.base import ChatRuntime
from convsim_core.runtime.registry import register
from convsim_core.runtime.types import (
    ChatChunk,
    ChatFinal,
    ChatProgress,
    ChatRequest,
    ChatTimings,
    ChatToken,
    ModelInfo,
    RuntimeCapabilities,
    RuntimeHealth,
    RuntimeStatus,
)

# Deterministic speeds the fake engine "measures", so timing tests have fixed
# figures to assert against (issue #519): one millisecond per prompt token read,
# two per token written.
FAKE_READING_TPS = 1000.0
FAKE_WRITING_TPS = 500.0


def deterministic_timings(input_tokens: int, output_tokens: int) -> ChatTimings:
    """The engine report a fake or scripted runtime attaches to its ChatFinal."""
    prompt_ms = round(input_tokens * (1000.0 / FAKE_READING_TPS), 1)
    generation_ms = round(output_tokens * (1000.0 / FAKE_WRITING_TPS), 1)
    return ChatTimings(
        prompt_tokens=input_tokens,
        cached_tokens=0,
        evaluated_tokens=input_tokens,
        output_tokens=output_tokens,
        prompt_ms=prompt_ms,
        generation_ms=generation_ms,
        reading_tps=FAKE_READING_TPS,
        writing_tps=FAKE_WRITING_TPS,
    )


def deterministic_progress(input_tokens: int) -> list[ChatProgress]:
    """Two reading-progress chunks: nothing read yet, then everything read."""
    return [
        ChatProgress(stage="reading", processed=0, total=input_tokens, cached=0),
        ChatProgress(stage="reading", processed=input_tokens, total=input_tokens, cached=0),
    ]

_MODELS = [
    ModelInfo(id="fake-small", name="Fake Small", size_category="small", context_length=4096),
    ModelInfo(id="fake-large", name="Fake Large", size_category="large", context_length=32768),
]

_PLAIN_RESPONSE = "This is a fake response for testing and demo purposes."

_STRUCTURED_RESPONSE: dict = {
    "npc_utterance": "Hello there. I am a simulated NPC.",
    "npc_emotion": "neutral",
    "state_delta": {},
    "event_flags": [],
    "rubric_observations": [],
    "safety": {"status": "ok"},
    "session_control": {"continue_session": True},
}

_DEBRIEF_NARRATIVE_RESPONSE: dict = {
    "summary": (
        "This was a simulated practice session. "
        "You engaged with the scenario and completed the conversation."
    ),
    "strengths": [
        "You maintained engagement throughout the session.",
    ],
    "improvements": [
        "Consider exploring different conversational strategies in a replay.",
    ],
    "missed_opportunities": [
        "Look for moments where asking a follow-up question could have deepened the dialogue.",
    ],
    "turning_points": [],
    "replay_suggestions": [
        "Try adjusting your opening approach to set a different tone.",
    ],
}

# A deterministic flyting judge verdict. Mid-range on every dimension and with
# no hook claims: the fake runtime cannot see which volley it is scoring, and a
# hook it invented would be dropped by evidence verification anyway. Tests that
# need specific judge numbers inject a judgment directly instead.
_FLYTING_JUDGE_RESPONSE: dict = {
    "sting": 6,
    "wit": 6,
    "craft": 6,
    "fidelity": 6,
    "hooks": [],
    "themes": ["other"],
    "devices": ["metaphor"],
    "riposte": {"is_riposte": False, "evidence": None},
    "callback": {"is_callback": False, "evidence": None},
    "fouls": [],
    "umpire_line": "A simulated verdict from a simulated umpire.",
}

# Discriminant key present in the debrief narrative schema but not the NPC turn schema.
_DEBRIEF_SCHEMA_DISCRIMINANT = "replay_suggestions"

# Discriminant key present only in the flyting judge schema.
_JUDGE_SCHEMA_DISCRIMINANT = "umpire_line"

#: Paced mode for every fake runtime in the process: milliseconds to wait
#: before each chunk. See ``FakeChatRuntime.pace_ms``.
FAKE_PACE_ENV = "CONVSIM_FAKE_PACE_MS"


@register("fake")
class FakeChatRuntime(ChatRuntime):
    """Deterministic fake runtime for tests and text-only demo development.

    Streams tokens word-by-word with no real model calls. Always returns the
    same response so test assertions are stable.

    **Paced mode** (issue #540). By default the reply is yielded as fast as
    the event loop turns, which leaves nothing to stop. With ``pace_ms`` set
    on an instance, or ``CONVSIM_FAKE_PACE_MS`` in the environment, the fake
    waits that long before each chunk, reading and writing alike, so a reply
    lasts long enough to be stopped, by a test or by hand in the app. The
    counters below say what it got to: a stream that was closed before its
    reply was whole counts in ``streams_cut_short``, and a stopped stream
    writes nothing more.
    """

    #: Milliseconds to wait before each chunk; None reads ``FAKE_PACE_ENV``.
    pace_ms: float | None = None
    #: Streams begun, and streams closed before they yielded their final.
    streams_opened: int = 0
    streams_cut_short: int = 0
    #: Chunks yielded, by kind, over every stream of this instance.
    progress_written: int = 0
    tokens_written: int = 0

    def _pace_s(self) -> float:
        pace = self.pace_ms
        if pace is None:
            try:
                pace = float(os.environ.get(FAKE_PACE_ENV) or 0)
            except ValueError:
                pace = 0.0
        return max(0.0, pace) / 1000.0

    @property
    def id(self) -> str:
        return "fake"

    @property
    def display_name(self) -> str:
        return "Fake (deterministic)"

    @property
    def capabilities(self) -> RuntimeCapabilities:
        return RuntimeCapabilities(
            streaming=True,
            json_schema=True,
            grammar=False,
            tool_calling=False,
            embeddings=False,
        )

    async def list_models(self) -> list[ModelInfo]:
        return list(_MODELS)

    def chat_stream(self, request: ChatRequest) -> AsyncGenerator[ChatChunk, None]:
        return self._stream(request)

    async def prewarm(self, request: ChatRequest) -> bool:
        # Every prewarm request, in order (issue #525), for tests to inspect.
        # Kept on the instance on first use, so subclasses with an __init__ of
        # their own need not call this class's.
        requests: list[ChatRequest] = self.__dict__.setdefault("prewarm_requests", [])
        requests.append(request)
        return True

    async def _stream(self, request: ChatRequest) -> AsyncGenerator[ChatChunk, None]:
        if request.json_schema is not None:
            # Return the debrief narrative response when the debrief schema is detected.
            properties = request.json_schema.get("properties") or {}
            if _DEBRIEF_SCHEMA_DISCRIMINANT in properties:
                chosen = _DEBRIEF_NARRATIVE_RESPONSE
            elif _JUDGE_SCHEMA_DISCRIMINANT in properties:
                chosen = _FLYTING_JUDGE_RESPONSE
            else:
                chosen = _STRUCTURED_RESPONSE
            response_text = json.dumps(chosen)
            structured = chosen
        else:
            response_text = _PLAIN_RESPONSE
            structured = None

        words = response_text.split()
        input_tokens = sum(len(m.content.split()) for m in request.messages)
        pace_s = self._pace_s()
        whole = False
        self.streams_opened += 1
        try:
            # A real engine reports prompt progress before the first token; the
            # fake does the same with fixed values so the pipeline's stage
            # timing is exercised in tests (issue #519).
            for progress in deterministic_progress(input_tokens):
                await asyncio.sleep(pace_s)
                self.progress_written += 1
                yield progress
            for word in words:
                await asyncio.sleep(pace_s)
                self.tokens_written += 1
                yield ChatToken(text=word + " ")

            model_id = request.model_id or "fake-small"
            whole = True
            yield ChatFinal(
                text=response_text,
                model_id=model_id,
                input_tokens=input_tokens,
                output_tokens=len(words),
                structured=structured,
                timings=deterministic_timings(input_tokens, len(words)),
                finish_reason="stop",
            )
        finally:
            # Reached with the reply unfinished when whoever was reading the
            # stream stopped: a cancelled turn, or a stream closed early.
            if not whole:
                self.streams_cut_short += 1

    async def health(self) -> RuntimeHealth:
        return RuntimeHealth(
            runtime_id=self.id,
            runtime_name=self.display_name,
            status=RuntimeStatus.READY,
            model_id="fake-small",
            latency_ms=0.0,
            checked_at=datetime.now(timezone.utc).isoformat(),
        )
