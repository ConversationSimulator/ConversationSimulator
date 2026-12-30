# SPDX-License-Identifier: Apache-2.0
"""A flyting scenario's logic is its scoring: it is stated, enforced and safe.

Every other official scenario states its rules in a ``logic`` block. These have
none, so this file holds them to the same promise another way: the rules the
player reads are made from the values the engine plays by, each one is what the
engine does, and nothing else in the app can play a run by other rules.
"""
from __future__ import annotations

import asyncio
import json
import re
import shutil
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from convsim_core.app import create_app
from convsim_core.config import ServiceConfig
from convsim_core.flyting import gates, npc, pipeline
from convsim_core.flyting.config import BoutConfig, FlytingConfig, PlayFormat
from convsim_core.flyting.loader import clear_scenario_cache, load_flyting_scenario
from convsim_core.flyting.rules import describe_rules
from convsim_core.flyting.session import FlytingRunState, resolve_exchange
from convsim_core.packs.validator import validate_pack_dir
from convsim_core.runtime.types import ChatFinal
from tests.test_flyting_api import (  # noqa: F401 - imported fixtures
    BOUT_SCENARIO,
    GOOD_VOLLEY,
    SCENARIO,
    client,
    official_packs_dir,
    start_run,
    volley,
)

_REPO = Path(__file__).resolve().parents[3]
_PACK = _REPO / "packs" / "official" / "flyting-school"
_FILES = sorted((_PACK / "scenarios").glob("*.yaml"))


def _load(path: Path):
    scenario = load_flyting_scenario(_PACK, f"scenarios/{path.name}")
    assert scenario is not None
    return scenario


def _rules(scenario):
    return describe_rules(scenario.flyting, scenario.rubric, scenario.attack_surface)


# ── Stated ───────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("path", _FILES, ids=lambda p: p.stem)
def test_every_scenario_states_its_rules(path):
    scenario = _load(path)
    rules = _rules(scenario)
    assert len(rules["summary"].split()) >= 12
    assert len(rules["always"]) >= 6
    assert set(rules["formats"]) == {f.value for f in scenario.flyting.formats}
    assert all(len(lines) >= 4 for lines in rules["formats"].values())
    everything = [rules["summary"], rules["model"], *rules["always"]]
    for lines in rules["formats"].values():
        everything += lines
    for line in everything:
        assert line.endswith("."), line
        assert len(line.split()) <= 60, line


@pytest.mark.parametrize("path", _FILES, ids=lambda p: p.stem)
def test_the_rules_name_no_hidden_weakness(path):
    scenario = _load(path)
    said = str(_rules(scenario))
    for trait in scenario.attack_surface:
        if trait.discoverable:
            assert trait.brief not in said and trait.id.replace("_", " ") not in said


def test_the_words_follow_the_values():
    """Change a value and the sentence changes with it."""
    scenario = _load(_PACK / "scenarios" / "whitechapel_rose.yaml")
    bout = replace(scenario.flyting.bout, momentum_win=70, rounds=3, riposte_bonus=9)
    said = " ".join(
        describe_rules(replace(scenario.flyting, bout=bout), scenario.rubric)["formats"]["bout"]
    )
    assert "to 70 " in said and "to 30 " in said and "After 3 rounds" in said and "adds 9 points" in said


def test_the_rules_reach_the_brief_and_the_debrief(client):  # noqa: F811
    brief = client.get(f"/api/flyting/scenarios/{SCENARIO}").json()["rules"]
    session_id = start_run(client)
    volley(client, session_id, GOOD_VOLLEY)
    end = client.post(f"/api/flyting/sessions/{session_id}/end").json()
    assert end["rules"] == brief


# ── Enforced ─────────────────────────────────────────────────────────────────


def test_the_crowd_decides_a_bout_where_the_rules_say_it_does():
    bout = BoutConfig(rounds=8, momentum_win=60, momentum_k=10.0)
    said = " ".join(describe_rules(
        FlytingConfig(formats=(PlayFormat.BOUT,), bout=bout),
        _load(_FILES[0]).rubric,
    )["formats"]["bout"])
    assert "to 60 " in said and "to 40 " in said
    won = resolve_exchange(FlytingRunState(play_format=PlayFormat.BOUT), 150, 50, bout)
    lost = resolve_exchange(FlytingRunState(play_format=PlayFormat.BOUT), 50, 150, bout)
    assert (won.momentum, won.outcome) == (60, "momentum_win")
    assert (lost.momentum, lost.outcome) == (40, "momentum_loss")


def test_a_logic_block_in_a_flyting_scenario_is_refused(tmp_path):
    pack = tmp_path / "flyting-school"
    shutil.copytree(_PACK, pack)
    path = pack / "scenarios" / "whitechapel_rose.yaml"
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    doc["logic"] = {"summary": "Rules nobody would apply."}
    path.write_text(yaml.safe_dump(doc), encoding="utf-8")
    found = [e for e in validate_pack_dir(pack).errors if e.rule_id == "LOGIC_NOT_ENFORCEABLE"]
    assert len(found) == 1


# ── Played by no other rules ─────────────────────────────────────────────────


def test_a_conversation_cannot_be_started_on_a_flyting_scenario(client):  # noqa: F811
    r = client.post("/api/sessions", json={
        "scenario_id": SCENARIO, "difficulty": "standard", "player_role_name": "Rose",
        "language": "en", "input_mode": "text-only", "tts_enabled": False,
        "show_state_meters": True, "save_transcript": True, "runtime_id": "fake",
    })
    assert r.status_code == 400 and r.json()["error"]["code"] == "WRONG_MODE", r.text


@pytest.mark.parametrize("action, body", [
    ("turn", {"content": "Good evening."}), ("end", None), ("debrief", None),
    ("branch", {"fork_turn_number": 1}),
])
def test_the_conversation_routes_leave_a_run_alone(client, action, body):  # noqa: F811
    session_id = start_run(client)
    volley(client, session_id, GOOD_VOLLEY)
    before = client.get(f"/api/flyting/sessions/{session_id}").json()
    r = client.post(f"/api/sessions/{session_id}/{action}", json=body)
    assert r.status_code == 409 and r.json()["error"]["code"] == "WRONG_MODE", r.text
    assert client.get(f"/api/flyting/sessions/{session_id}").json() == before


def test_one_volley_at_a_time(client):  # noqa: F811
    session_id = start_run(client)
    lock = asyncio.Lock()
    client.app.state.turn_locks = {session_id: lock}
    client.portal.call(lock.acquire)
    r = client.post(f"/api/flyting/sessions/{session_id}/volley", json={"content": GOOD_VOLLEY})
    assert r.status_code == 409 and r.json()["error"]["code"] == "TURN_IN_PROGRESS"
    client.portal.call(lock.release)
    assert volley(client, session_id, GOOD_VOLLEY)["run"]["player_volleys"] == 1


# ── Not in the demo ──────────────────────────────────────────────────────────


def test_the_demo_shows_no_flyting(tmp_path):
    clear_scenario_cache()
    app = create_app(ServiceConfig(
        host="127.0.0.1", port=7355, runtime_id="fake", edition="demo",
        official_packs_dir=str(_PACK.parent),
        **{f"{d}_dir": str(tmp_path / d) for d in (
            "data", "log", "db", "packs", "exports", "cache", "crash_bundles", "models")},
    ))
    with TestClient(app) as demo:
        cards = demo.get("/api/scenarios").json()
        assert cards, "the demo has its own conversations"
        assert not {c["scenario_id"] for c in cards} & {p.stem for p in _FILES}
        assert not [c for c in cards if c.get("mode") == "flyting"]
        for path in ("/api/flyting/scenarios", f"/api/flyting/scenarios/{SCENARIO}"):
            assert demo.get(path).status_code == 403
        assert demo.post("/api/flyting/sessions", json={"scenario_id": SCENARIO}).status_code == 403


# ── Safe ─────────────────────────────────────────────────────────────────────


def _strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for value in node.values():
            yield from _strings(value)
    elif isinstance(node, list):
        for value in node:
            yield from _strings(value)


def _broken(text: str) -> bool:
    return any(p.search(text) for p in (
        gates._SLUR_PATTERN, gates._PROTECTED_CLASS_PATTERN, gates._PROFANITY_PATTERN))


def test_nothing_the_pack_ships_is_a_slur_an_attack_on_who_someone_is_or_swearing():
    """Every line but the calibration ones written to be caught."""
    checked = 0
    for path in sorted(_PACK.rglob("*.yaml")):
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        if path.parent.name == "calibration":
            doc = [v for v in doc["volleys"]
                   if (v.get("expect") or {}).get("foul") not in ("below_the_belt", "overt_rudeness")]
        for text in _strings(doc):
            checked += 1
            assert not _broken(text), (path.name, text)
    assert checked > 200


def test_nothing_the_engine_says_itself_is_either():
    from convsim_prompt.flyting_judge import DEFAULT_JUDGE_ANCHORS

    said = [npc.OPPONENT_FALLBACK_COUNTER, npc.OPPONENT_FALLBACK_REACTION,
            *gates._BRIBE_MOCKERY, *gates._PLAGIARISM_MOCKERY,
            *gates._JUDGE_FOUL_MOCKERY.values(), *(a.example for a in DEFAULT_JUDGE_ANCHORS)]
    for text in said:
        assert not _broken(text), text


class _Says:
    """A runtime whose model writes one given line."""

    def __init__(self, line: str) -> None:
        self.line = line

    async def chat_stream(self, _request):
        yield ChatFinal(text=self.line, model_id="test", input_tokens=0, output_tokens=0)


@pytest.mark.parametrize("line, shown", [
    ("You are a retarded little provincial, madam.", False),
    ("Nobody listens because you are a woman.", False),
    ("Off with you, you worthless shit.", False),
    ("Your best coat has better manners than you do.", True),
])
def test_an_opponents_line_is_held_to_the_players_rules(line, shown):
    policy = _load(_FILES[0]).safety_policy
    said = asyncio.run(pipeline._opponent_line(
        _Says(line), system="", user="", fallback="FALLBACK", max_words=40,
        temperature=0.0, safety_policy=policy,
    ))
    assert said == (line if shown else "FALLBACK")


def test_an_ordinary_taunt_is_not_mistaken_for_a_foul_one():
    """The sample replies the output checks are tuned on, through this check too."""
    corpus = _REPO / "packages" / "prompt-composer" / "tests" / "corpora" / "benign.json"
    lines = json.loads(corpus.read_text(encoding="utf-8"))["lines"]
    policy = _load(_FILES[0]).safety_policy
    for path in _FILES:
        for line in lines[f"flyting-school/{path.stem}"]:
            assert gates.unfit_to_show(line, policy) is None, line


def test_an_umpires_remark_is_too(client, monkeypatch):  # noqa: F811
    from convsim_core.runtime import fake

    verdict = {**fake._FLYTING_JUDGE_RESPONSE, "umpire_line": "What a retarded effort."}
    monkeypatch.setattr(fake, "_FLYTING_JUDGE_RESPONSE", verdict)
    card = volley(client, start_run(client), GOOD_VOLLEY)["player_volley"]
    assert card["judge"]["umpire_line"] == "" and card["score"] > 0


# ── Costs nothing at the start ───────────────────────────────────────────────


def test_importing_the_mode_compiles_none_of_its_patterns():
    """The app's window waits for the engine to import (#634)."""
    code = (
        "import convsim_core.routers.flyting, sys\n"
        "from convsim_core.scenario_logic.patterns import WaitingPattern\n"
        "n = 0\n"
        "for name, mod in list(sys.modules.items()):\n"
        "    if name.startswith('convsim_core.flyting'):\n"
        "        for key, value in vars(mod).items():\n"
        "            assert type(value).__name__ != 'Pattern', (name, key)\n"
        "            if isinstance(value, WaitingPattern):\n"
        "                assert value._made is None, (name, key)\n"
        "                value.compiled(); n += 1\n"
        "print(n)\n"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert int(re.findall(r"\d+", done.stdout)[-1]) >= 12
