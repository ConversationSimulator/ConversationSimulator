# SPDX-License-Identifier: Apache-2.0
"""Orders said aloud in Spanish, as speech-to-text writes them.

The transcripts are real ones: Whisper base, hearing café lines read out by
Spanish and by English voices, one of each form it came up with. What each
one was read out as is in the row, and what the café's rules make of it has to
be what they make of that line typed.
"""
from __future__ import annotations

import functools
import time
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from convsim_core.app import create_app
from convsim_core.config import ServiceConfig
from convsim_core.scenario_logic import begin_turn, heard_order, initial_state, parse_logic
from convsim_core.stt.types import SttResult

_PACKS = Path(__file__).parents[3] / "packs" / "official"


@functools.lru_cache(maxsize=None)
def _logic(pack: str, scenario: str):
    doc = yaml.safe_load((_PACKS / pack / "scenarios" / f"{scenario}.yaml").read_text(encoding="utf-8"))
    return parse_logic(doc["logic"], variables=list(doc["state"]["variables"]))


_CAFE = _logic("language-cafe", "spanish_coffee")


def _made_of(line: str, bill: dict):
    state = initial_state(_CAFE)
    state.tab.update(bill)
    ruling = begin_turn(_CAFE, state, line, 2)
    return dict(ruling.on_bill), sorted(ruling.moves), ruling.unclear


# (as it was heard, as it is put right, as it was read out)
HEARD = [
    # What was ordered.
    ("Me trae un sumo de naranja por favor.", "¿Me trae un zumo de naranja por favor?", "¿Me trae un zumo de naranja, por favor?"),
    ("un sumo natural y dos tostadas.", "un zumo natural y dos tostadas.", "Un zumo natural y dos tostadas."),
    ("Quiero dos croazanes y un sumo de naranja.", "Quiero dos cruasanes y un zumo de naranja.", "Quiero dos cruasanes y un zumo de naranja."),
    ("puedo pedir un croazán.", "¿puedo pedir un cruasán?", "¿Puedo pedir un cruasán?"),
    ("Añade un cruachán por favor.", "Añade un cruasán por favor.", "Añade un cruasán, por favor."),
    ("Quisiera desayunar, un café con leche y un cruazán.", "Quisiera desayunar, un café con leche y un cruasán.", "Quisiera desayunar. Un café con leche y un cruasán."),
    ("Voy a tomar un teberde.", "Voy a tomar un té verde.", "Voy a tomar un té verde."),
    ("Quería un tenegros y un croissant.", "Quería un té negro y un croissant.", "Quería un té negro y un cruasán."),
    ("Para mí un tecon limón gracias.", "Para mí un té con limón gracias.", "Para mí, un té con limón, gracias."),
    ("Voy a querer un pincho de tortilla y un teco leche.", "Voy a querer un pincho de tortilla y un té con leche.", "Voy a querer un pincho de tortilla y un té con leche."),
    ("No quiero café que runte.", "No quiero café, quiero un té.", "No quiero café, quiero un té."),
    ("Póngame 2 pinches de tortilla y un sumo.", "Póngame 2 pinchos de tortilla y un zumo.", "Póngame dos pinchos de tortilla y un zumo."),
    ("Otra tustada por favor.", "Otra tostada por favor.", "Otra tostada, por favor."),
    ("Por mi un cortado y una tostada contomate por favor.", "Por mi un cortado y una tostada con tomate por favor.", "Ponme un cortado y una tostada con tomate, por favor."),
    ("Buenos días, Rosa. Lo de siempre un café con leche y una tostada.", "Buenos días, Rosa. Lo de siempre: un café con leche y una tostada.", "Buenos días, Rosa. Lo de siempre: un café con leche y una tostada."),
    ("Yo quiero un café solo y mi amiga a un té.", "Yo quiero un café solo y mi amiga un té.", "Yo quiero un café solo, y mi amiga, un té."),
    # How it was asked for.
    ("Pome un cortado y una tostada contomate, por favor.", "Ponme un cortado y una tostada con tomate, por favor.", "Ponme un cortado y una tostada con tomate, por favor."),
    ("pungame un café con leche grande", "póngame un café con leche grande", "Póngame un café con leche grande."),
    ("pálgame un café con leche grande", "póngame un café con leche grande", "Póngame un café con leche grande."),
    ("Me apetése un café con leche.", "Me apetece un café con leche.", "Me apetece un café con leche."),
    ("que siera desayunar, un café con leche y un croissant.", "quisiera desayunar, un café con leche y un croissant.", "Quisiera desayunar. Un café con leche y un cruasán."),
    ("que ría un sumo de naranja natural si puede ser.", "querría un zumo de naranja natural si puede ser.", "Querría un zumo de naranja natural, si puede ser."),
    # Uncertain what was said, and plain in front of a counter.
    ("Encafe con leche por favor", "Un café con leche por favor", "Un café con leche, por favor."),
]
#: The same, with a cortado and a toast on the bill already.
HEARD_LATER = [
    ("Quítala tostada por favor.", "Quita la tostada por favor.", "Quita la tostada, por favor."),
    ("mejor un T en vez del cortado", "mejor un té en vez del cortado", "Mejor un té en vez del cortado."),
    ("Cambiam el cortado por un café con leche.", "Cámbiame el cortado por un café con leche.", "Cámbiame el cortado por un café con leche."),
    ("Tráemela cuenta por favor.", "Tráeme la cuenta por favor.", "Tráeme la cuenta, por favor."),
    ("Cobra me por favor", "Cóbrame por favor", "Cóbrame, por favor."),
    ("Me cobras por favor.", "¿Me cobras por favor?", "¿Me cobras, por favor?"),
    ("Mitrais la cuenta", "¿Me traes la cuenta?", "¿Me traes la cuenta?"),
    ("No gracias, cuánto te debo.", "No gracias, ¿cuánto te debo?", "No, gracias. ¿Cuánto te debo?"),
    ("Cuánto es.", "¿Cuánto es?", "¿Cuánto es?"),
    ("Puedo pagar con targita.", "¿Puedo pagar con tarjeta?", "¿Puedo pagar con tarjeta?"),
    ("Puedo pagar inefectivo.", "¿Puedo pagar en efectivo?", "¿Puedo pagar en efectivo?"),
]
#: Questions that lost their marks.
ASKED = [
    ("Hola que me recomiendas", "Hola ¿que me recomiendas?", "Hola, ¿qué me recomiendas?"),
    ("Gola que tal, ponme un café con leche por favor", "Hola, ¿qué tal? ponme un café con leche por favor", "Hola, ¿qué tal? Ponme un café con leche, por favor."),
    ("Perdona puedes repetir por favor.", "Perdona ¿puedes repetir por favor?", "Perdona, ¿puedes repetir, por favor?"),
    ("No entiendo, puedes hablar más de espacio.", "No entiendo, ¿puedes hablar más despacio?", "No entiendo. ¿Puedes hablar más despacio?"),
    ("Cuanto cuesta la tarta de queso.", "¿Cuanto cuesta la tarta de queso?", "¿Cuánto cuesta la tarta de queso?"),
    ("Tienes churros", "¿Tienes churros?", "¿Tienen churros?"),
    ("Ay algo sin azúcar.", "¿Hay algo sin azúcar?", "¿Hay algo sin azúcar?"),
    ("La tortilla lleva cebolla.", "¿La tortilla lleva cebolla?", "¿La tortilla lleva cebolla?"),
    ("Está recién hecha la tortilla.", "¿Está recién hecha la tortilla?", "¿Está recién hecha la tortilla?"),
    ("Me llamo Alex, y 2.", "Me llamo Alex. ¿Y tú?", "Me llamo Alex. ¿Y tú?"),
    ("Me llamo Alex E2", "Me llamo Alex. ¿Y tú?", "Me llamo Alex. ¿Y tú?"),
]
#: "Hola" begins with a letter nobody says, and the speech engine writes one it did not hear.
GREETED = [
    ("¡Cola! ¡Buenos días!", "¡Hola! ¡Buenos días!", "¡Hola! ¡Buenos días!"),
    ("sola, buenos días", "hola, buenos días", "Hola, buenos días."),
    ("Dólar, buenos días", "Hola, buenos días", "Hola, buenos días."),
    ("Vola, buenos días.", "Hola, buenos días.", "Hola, buenos días."),
    ("¡Cola!", "¡Hola!", "¡Hola!"),
    ("¡Solá!", "¡Hola!", "¡Hola!"),
    ("Ola", "Hola", "Hola."),
    ("Olaquital", "Hola, ¿qué tal?", "Hola, ¿qué tal?"),
    ("Wola Kittal", "Hola, ¿qué tal?", "Hola, ¿qué tal?"),
    ("Vola que tal", "Hola, ¿qué tal?", "Hola, ¿qué tal?"),
    ("Cola, me pones un cortado por favor.", "Hola, ¿me pones un cortado por favor?", "Hola, ¿me pones un cortado, por favor?"),
    ("o la quería un café solo.", "hola quería un café solo.", "Hola, quería un café solo."),
    ("Vola rosa y un cortado por favor", "Hola rosa y un cortado por favor", "¡Hola, Rosa! Un cortado, por favor."),
]


@pytest.mark.parametrize("heard, right, said", HEARD + ASKED + GREETED)
def test_an_order_is_written_the_way_it_was_said(heard, right, said):
    assert heard_order(heard, _CAFE, "es") == right
    assert _made_of(right, {}) == _made_of(said, {})


@pytest.mark.parametrize("heard, right, said", HEARD_LATER)
def test_so_is_what_changes_the_bill_or_asks_for_it(heard, right, said):
    assert heard_order(heard, _CAFE, "es") == right
    assert _made_of(right, {"cortado": 1, "tostada": 1}) == _made_of(said, {"cortado": 1, "tostada": 1})


@pytest.mark.parametrize("line", [
    # Said right, or as good as.
    "Hola, buenos días. Quisiera un cortado, por favor.",
    "Un café solo y una magdalena.",
    "Quítala, por favor.",
    "Quítala y ponme un té.",
    "No quiero la tostada.",
    "¿Me pone un cortado?",
    "La cuenta, cuando puedas.",
    # The same letters, and another word.
    "Quiero dos cafés a lo sumo.",
    "Cola, por favor.",
    "Cola.",
    "¿Cola?",
    "Una cola, por favor.",
    "La cola es muy larga.",
    "Sola.",
    "Sola, gracias.",
    "O la quiero con tomate.",
    "Estoy sola hoy.",
    "Soy Lola. Un café, por favor.",
    "Lola me dijo que hay tarta.",
    "¡Mola!",
    "Una bola de helado.",
    "Un latte, por favor.",
    "Los niños cruzan la calle.",
    "Tienes razón.",
    "Tienes mucha paciencia conmigo.",
    "Que tengas un buen día.",
    "Hay mucha gente hoy.",
    "Me gusta tu café.",
    "Me pongo aquí, en la barra.",
    "Me das mucha envidia.",
    "Me pones nervioso.",
    "Me cobras demasiado.",
    "Me dices que sí y luego que no.",
    "Hay algo que no entiendo.",
    "Tienes un café muy bonito.",
    "Está muy rica la tortilla.",
    "Puedo esperar.",
    "Estoy bien, gracias.",
    "Soy de Boston y estoy de vacaciones.",
    "Un cortado y 2 magdalenas.",
    "Can I have a cortado and a croissant, please?",
    "",
])
def test_what_is_right_already_stays_as_it_was_heard(line):
    assert heard_order(line, _CAFE, "es") == line


def test_only_speech_in_spanish_at_a_counter_is_put_right():
    line = "Quítala tostada por favor."
    assert heard_order(line, _CAFE, "es-ES") == "Quita la tostada por favor."
    assert heard_order(line, _CAFE, "en") == line
    assert heard_order(line, _CAFE, None) == line
    assert heard_order(line, None, "es") == line
    assert heard_order(line, _logic("everyday-negotiation", "used_car_negotiation"), "es") == line


@pytest.mark.parametrize("phrase", [
    "quítala tostada ", "uncortado ", "hola perdona ", "cola, ", "¡", "ola que ", "me llamo ", "un t ", "que run ", "cuánto es. ", "la tortilla ", "a", "¿", "magda lena ", "y 2 ",
])
def test_a_long_recording_is_read_at_once(phrase):
    line = phrase * (3000 // len(phrase))
    started = time.perf_counter()
    heard_order(line, _CAFE, "es")
    assert time.perf_counter() - started < 2.0


# ---------------------------------------------------------------------------
# Through the endpoint the app sends its recordings to
# ---------------------------------------------------------------------------


class _Hears:
    """A speech engine that always hears the same line."""

    id = "test"

    async def transcribe(self, request):
        return SttResult(transcript="Quítala tostada por favor.", language=request.language or "es")


@pytest.fixture()
def client(tmp_path):
    config = ServiceConfig(
        host="127.0.0.1", port=7355, data_dir=str(tmp_path / "data"), log_dir=str(tmp_path / "logs"),
        db_dir=str(tmp_path / "db"), packs_dir=str(tmp_path / "packs"), official_packs_dir=str(_PACKS),
    )
    app = create_app(config)
    with TestClient(app) as ready:
        app.state.stt_worker = _Hears()
        yield ready


def _session(client: TestClient, scenario_id: str, language: str) -> str:
    created = client.post("/api/sessions", json={
        "scenario_id": scenario_id, "difficulty": "standard", "player_role_name": "Alex", "language": language,
        "input_mode": "hands-free", "tts_enabled": False, "show_state_meters": True, "save_transcript": True,
        "seed": None, "runtime_id": "fake",
    })
    assert created.status_code == 201, created.text
    return created.json()["session_id"]


@pytest.mark.parametrize("scenario_id, talk, form, transcript", [
    ("spanish_coffee", "es", {"language": "es"}, "Quita la tostada por favor."),
    ("spanish_coffee", "es", {}, "Quita la tostada por favor."),  # it was heard to be Spanish
    ("spanish_coffee", "es", {"language": "en"}, "Quítala tostada por favor."),
    ("ask_for_raise", "en", {"language": "es"}, "Quítala tostada por favor."),
])
def test_the_endpoint_puts_a_spoken_order_right(client, scenario_id, talk, form, transcript):
    sent = client.post(
        "/api/stt/upload", files={"audio": ("recording.wav", b"RIFF", "audio/wav")},
        data={"session_id": _session(client, scenario_id, talk), **form},
    )
    assert sent.status_code == 200, sent.text
    assert sent.json()["transcript"] == transcript
