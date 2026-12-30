# SPDX-License-Identifier: Apache-2.0
"""A price said aloud reaches the rules as the price that was said.

The transcripts in ``HEARD`` are what the app's own speech engine wrote for
prices read out by its ten English voices, one of each form it came up with.
Read as they stand, two in five of them are another figure or none.
"""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from convsim_core.app import create_app
from convsim_core.config import ServiceConfig
from convsim_core.scenario_logic import begin_turn, heard_figures, initial_state, parse_logic
from convsim_core.stt.types import SttResult

_PACKS = Path(__file__).resolve().parents[3] / "packs" / "official"


def _logic(pack: str, scenario_id: str):
    path = _PACKS / pack / "scenarios" / f"{scenario_id}.yaml"
    return parse_logic(yaml.safe_load(path.read_text(encoding="utf-8"))["logic"])


_LOGIC = {
    "car": _logic("everyday-negotiation", "used_car_negotiation"),
    "rent": _logic("everyday-negotiation", "apartment_lease_renewal"),
    "fee": _logic("everyday-negotiation", "freelance_scope_negotiation"),
}

HEARD = [
    # All that is left after a comma, in a sentence about paying.
    ("car", "I can pay cash today, 35.", "I can pay cash today, 13,500."),
    ("car", "My final offer, 138.", "My final offer, 13,800."),
    ("car", "How many times do I have to say it? 138.", "How many times do I have to say it? 13,800."),
    # "Thirteen two" and its like: the hundreds after a slash, a hyphen, a space or a comma.
    ("car", "I'd be comfortable at 12/8.", "I'd be comfortable at 12,800."),
    ("car", "Would you take 12/7?", "Would you take 12,700?"),
    ("car", "I'd pay 13/8 cash today.", "I'd pay 13,800 cash today."),
    ("car", "make it 13/8 and we have a deal.", "make it 13,800 and we have a deal."),
    ("car", "I could stretch to 12-1.", "I could stretch to 12,100."),
    ("car", "13-2, and I'll sign today.", "13,200, and I'll sign today."),
    ("car", "12-5 is my offer.", "12,500 is my offer."),
    ("car", "My best is 13 4", "My best is 13,400"),
    ("car", "How about 14 7?", "How about 14,700?"),
    ("car", "12, 5 and I'll sign today.", "12,500 and I'll sign today."),
    ("car", "12, 2, and I'll sign today.", "12,200, and I'll sign today."),
    # "Thirteen thousand eight": the hundreds hung on the thousands.
    ("car", "How about 13,000-8?", "How about 13,800?"),
    ("car", "Okay, 13,000-5, that's my number.", "Okay, 13,500, that's my number."),
    ("car", "make it 13,000/8 and we have a deal.", "make it 13,800 and we have a deal."),
    ("car", "My best is 13,000 8.", "My best is 13,800."),
    ("car", "15,000 five and I'll sign today.", "15,500 and I'll sign today."),
    ("car", "Okay, 15,000, five. That's my number.", "Okay, 15,500. That's my number."),
    ("car", "I can do 14,08", "I can do 14,800"),
    ("car", "How about 12,08?", "How about 12,800?"),
    ("car", "I'll go to 12,0008.", "I'll go to 12,800."),
    # Written as another word that sounds the same.
    ("car", "What about 14, too?", "What about 14,200?"),
    ("car", "What about 15 too?", "What about 15,200?"),
    ("car", "I'll give you 12,000, too.", "I'll give you 12,200."),
    ("car", "I'll go to 14,000 too.", "I'll go to 14,200."),
    ("car", "Would you take 15,000 to?", "Would you take 15,200?"),
    ("car", "I'd pay $15,000 to cash today.", "I'd pay 15,200 cash today."),
    ("car", "I'd pay 13,000 to cash today.", "I'd pay 13,200 cash today."),
    ("car", "I was thinking 14 for.", "I was thinking 14,400."),
    ("car", "Can we meet at 15 for?", "Can we meet at 15,400?"),
    ("car", "I'll pay 14 won cash today.", "I'll pay 14,100 cash today."),
    ("car", "I'm at 12,000-eat.", "I'm at 12,800."),
    ("car", "My best is 12 FAR.", "My best is 12,400."),
    ("car", "How about 15 fives", "How about 15,500"),
    ("car", "Would you take 12th or?", "Would you take 12,400?"),
    ("car", "I'd buy it today for 14 for.", "I'd buy it today for 14,400."),
    ("car", "I could do 14 for today.", "I could do 14,400 today."),
    ("car", "I go 12,000 to no more.", "I go 12,200 no more."),
    ("car", "If you can do 13 fall, I'll take it today.", "If you can do 13,400, I'll take it today."),
    ("car", "would 13,000ate work.", "would 13,800 work."),
    ("car", "would fifteen to work.", "would 15,200 work."),
    # Run together, or with "teen" heard as "ty".
    ("car", "Can we meet at 131?", "Can we meet at 13,100?"),
    ("car", "Okay 141 that's my number", "Okay 14,100 that's my number"),
    ("car", "129 is my offer", "12,900 is my offer"),
    ("car", "I'd pay 151 cash today.", "I'd pay 15,100 cash today."),
    ("car", "What about 1280?", "What about 12,800?"),
    ("car", "I'm at 39.", "I'm at 13,900."),
    ("car", "Would you take 49?", "Would you take 14,900?"),
    ("car", "Make it 39 and we have a deal.", "Make it 13,900 and we have a deal."),
    ("car", "would forty nine work", "would 14,900 work"),
    ("car", "would 143 work?", "would 14,300 work?"),
    # "Fourteen two fifty".
    ("car", "Would you take 13-250?", "Would you take 13,250?"),
    ("car", "I can do 12, 250.", "I can do 12,250."),
    ("car", "Let's say 14 750.", "Let's say 14,750."),
    ("car", "I could stretch to 14.250.", "I could stretch to 14,250."),
    ("car", "Would you take 15 to 50?", "Would you take 15,250?"),
    # A sum of dollars and cents, and an "at" that was not caught.
    ("car", "I'd pay $15.3 cash today.", "I'd pay 15,300 cash today."),
    ("car", "How about 13.5?", "How about 13,500?"),
    ("car", "Can we meet a 12 grand?", "Can we meet at 12 grand?"),
    ("car", "I met 14 and a half.", "I'm at 14 and a half."),
    ("car", "Let's say 14 even.", "Let's say 14,000 even."),
    # Figures that are cited, and more than one of them.
    ("car", "Comparable Civics sell for 13-5 to 14-2.", "Comparable Civics sell for 13,500 to 14,200."),
    ("car", "They go for 135 to 142 around here.", "They go for 13,500 to 14,200 around here."),
    ("car", "Comparable civics are listed at 13.5 to 14.2.", "Comparable civics are listed at 13,500 to 14,200."),
    ("car", "155 is too much. I'll give you 13/2.", "15,500 is too much. I'll give you 13,200."),
    ("car", "Your ad says 155.", "Your ad says 15,500."),
    ("car", "Similar cars go for 135-142 around here.", "Similar cars go for 13,500 to 14,200 around here."),
    ("car", "I've seen the same car listed from 1280-1340.", "I've seen the same car listed from 12,800 to 13,400."),
    ("car", "Similar cars go for 121-49 around here.", "Similar cars go for 12,100 to 14,900 around here."),
    ("car", "They sell from 13/5 to 14/2.", "They sell from 13,500 to 14,200."),
    ("car", "I've seen it listed from 12-5 to 13-9.", "I've seen it listed from 12,500 to 13,900."),
    ("car", "I'm firm on 13/5.", "I'm firm on 13,500."),
    ("car", "Can we settle on 12-8?", "Can we settle on 12,800?"),
    # A monthly rent: "fifteen twenty".
    ("rent", "I can do 15/20.", "I can do 1,520."),
    ("rent", "Can we make it 15-10?", "Can we make it 1,510?"),
    ("rent", "how about 15 30", "how about 1,530"),
    ("rent", "I could go to 14, 90 a month.", "I could go to 1,490 a month."),
    ("rent", "I'm hoping for 14.95 a month.", "I'm hoping for 1,495 a month."),
    ("rent", "Would you accept $15.80?", "Would you accept 1,580?"),
    ("rent", "What if we said 1500 and 40?", "What if we said 1,540?"),
    ("rent", "Fine, 1500 and 40 on the 18 month lease works for me.", "Fine, 1,540 on the 18 month lease works for me."),
    ("rent", "Could we make it $1500 and $20?", "Could we make it 1,520?"),
    ("rent", "$1,500 and $20 works for me.", "1,520 works for me."),
    ("rent", "I'm hoping for 50-90 a month.", "I'm hoping for 1,590 a month."),
    ("rent", "I'll sign for $50.90", "I'll sign for 1,590"),
    ("rent", "I can do 4090.", "I can do 1,490."),
    ("rent", "Could we make it 50 and 60?", "Could we make it 1,560?"),
    ("rent", "I'd pay $5.95 a month.", "I'd pay 1,595 a month."),
    ("rent", "My number is 150050.", "My number is 1,550."),
    ("rent", "would 14.95 a month work.", "would 1,495 a month work."),
    ("rent", "How about 15:20?", "How about 1,520?"),
    # A fee: "thirty-two hundred", "two and a half thousand", "two grand".
    ("fee", "I'd want 30200 for the new scope.", "I'd want 3,200 for the new scope."),
    ("fee", "I can do it for 30-200.", "I can do it for 3,200."),
    ("fee", "I can do it for grand in a half.", "I can do it for a grand and a half."),
    ("fee", "Would you pay a grand in a half?", "Would you pay a grand and a half?"),
    ("fee", "I need to grand for the extra pages.", "I need two grand for the extra pages."),
    ("fee", "The extra work is too grand", "The extra work is two grand"),
    # Words around a price that came out as others, and the prices they give away.
    ("car", "is 152 doable.", "is 15,200 doable."),
    ("car", "is 135dubble.", "is 13,500 doable."),
    ("car", "is 12/6 durable.", "is 12,600 doable."),
    ("car", "Hey Ray would 155 do it.", "Hey Ray would 15,500 do it."),
    ("car", "Hey Ray, with 13 and a half do it.", "Hey Ray, would 13 and a half do it."),
    ("car", "I've got 148 and cash with me.", "I've got 14,800 in cash with me."),
    ("car", "Listings near here run from 151 to 155.", "Listings near here run from 15,100 to 15,500."),
    ("car", "Listings near here run from 13th 3 to 15th 3.", "Listings near here run from 13,300 to 15,300."),
    ("car", "I looked it up and similar one cell for 128-151.", "I looked it up and similar one sell for 12,800 to 15,100."),
    ("car", "I'm seeing them listed at 136 up to 154 all over town.", "I'm seeing them listed at 13,600 up to 15,400 all over town."),
    ("car", "Come on, 146 is a good price for both of us.", "Come on, 14,600 is a good price for both of us."),
    ("car", "Fine 152 it is.", "Fine 15,200 it is."),
    ("car", "Find 153 it is.", "Fine, 15,300 it is."),
    ("car", "I can bring you 14 to this afternoon.", "I can bring you 14,200 this afternoon."),
    ("car", "My wife says 141 and not a dollar more.", "My wife says 14,100 and not a dollar more."),
    ("car", "would the managers sign off on 155?", "would the managers sign off on 15,500?"),
    ("car", "with the manager sign off on 12-4.", "Would the manager sign off on 12,400."),
    ("car", "141 cache right here right now", "14,100 cash right here right now"),
    ("car", "I'm prepared to go as high as 30-nate.", "I'm prepared to go as high as 13,800."),
    ("car", "Okay, okay, 13th fall. Final answer.", "Okay, okay, 13,400. Final answer."),
    ("car", "I'll write my number is 153, and I think that's more than fair.", "Alright, my number is 15,300, and I think that's more than fair."),
    ("car", "Noma than 139.", "No more than 13,900."),
    ("car", "What about f*cking grand?", "What about 14 grand?"),
    ("car", "I'll go to Fatty in 250.", "I'll go to 14,250."),
    ("car", "Comparable cars go for less, so I'll offer you VATIN 250.", "Comparable cars go for less, so I'll offer you 14,250."),
    ("car", "I'm willing to pay fart in sex.", "I'm willing to pay 14,600."),
    ("car", "Hey Ray, would fart in to do it.", "Hey Ray, would 14,200 do it."),
    ("car", "I'll go farting 250 if we sign today.", "I'll go 14,250 if we sign today."),
    ("car", "I can bring you Votin 7 this afternoon.", "I can bring you 14,700 this afternoon."),
    ("car", "Could you do fatting even?", "Could you do 14,000 even?"),
    ("car", "Put me down for fighting too.", "Put me down for 14,200."),
    ("car", "Come on, Fawteen 3 is a good price for both of us.", "Come on, 14,300 is a good price for both of us."),
    ("car", "Bought in even and I'll sign today.", "14,000 even and I'll sign today."),
    ("rent", "Alright, Voting 95 works for me.", "Alright, 1,495 works for me."),
    ("rent", "Thought in 50 works for me.", "1,450 works for me."),
    ("rent", "is 1450 durable.", "is 1450 doable."),
    ("rent", "is 1500 and 40 doable.", "is 1,540 doable."),
    ("rent", "No more than $1,500 and $20.", "No more than 1,520."),
    ("rent", "Could you see your way to 1500 and 40 a month?", "Could you see your way to 1,540 a month?"),
    ("fee", "Let me quote you 30-200.", "Let me quote you 3,200."),
    ("fee", "would 30,200 fit your budget.", "would 3,200 fit your budget."),
    ("fee", "I'd say 2.5,000 for the 3 pages.", "I'd say 2,500 for the 3 pages."),
    ("fee", "Best I can do is 2.5.000", "Best I can do is 2,500"),
]

#: Numbers that are no short price: each of these lines stays as it was heard.
AS_HEARD = {
    "car": """It has 62,000 miles on it.
It's a 2019 Civic.
It has 158 horsepower and gets 36 to the gallon.
I'm 35 and this is my first car.
I'm 35 years old.
I've been to 3 dealers this week.
I'm here 24/7, so call me.
I need it by 12/5.
Can I pick it up on 12/5?
Can you do 48 months?
My number is 555-1234.
There are 138 of them for sale around here.
I saw 145 listings online.
It's 135 dollars for the mats, right?
Can you knock off 125?
I could add 125 for the mats.
I can do 135 a month.
My budget is 35 a week.
14, 2 tires, and an oil change.
I looked at 12, 5 of them were Hondas.
We're open 9 to 5.
Give me 15 or 20 minutes.
The tires are 205/55.
I'll give you 13,500.
I'll give you $13,500 today.
It has a 13.5 gallon tank.
Comparable cars go for 13,500 to 14,200.
Somewhere between 13 and 15.
I'll give you 14 for it.
I'll take it for 14 for sure.
I'd put 20 percent down.
Route 128 is a mess.
Unit 135 has one too.
I'll be there at 5:30.
At 13,500, 5 days from now, I'd sign.
I'd go 13, and one more thing.
I've got 14 for you today.
I could do 14 or...
I could do 13 to 14.
I want 13, 2 keys, and a full tank.
Make it 14, 4 new tires and an oil change.
14, 3 free oil changes.
Can we settle on 12/122?
Can I finance it? Can you do 48?
On the monthly payments, how about 36?
Let's go 50-50.
Can we meet at 10:30?
10-4, sounds good.
I need it by 12-5.
I get paid on 12-5.
I bought it before 10-4.
The mats are $13.50.
I have 38 on me.
I'm not fighting to keep the price down.
It's a f*cking grand too much.
I'm voting 3 times this year.
I'm fighting 2 tickets.
I'm on my cell at 5:30.
My cell from 2019 died.
I'm f*cking 40 years old.
I bought in 2015.
I thought in 30 days it would sell.
Bought in 20 minutes.
That's a big f*cking discount.
I was fighting for 3 years with my old one.
It's a double cab.
I double 14 times a week.
We can talk at 230.
The bank is open until 530.
Call me at 1130.
I'm off work at 515.
Is there a 12-4 slot on Friday?
I'm off on 12/4.
My wife said to be home by 5.
Fine, 2 it is.
How many miles to the gallon? 38?
How many miles on it? 138?
How old am I? 35.
What's the mileage? 139?
How far do you live? 14?
I'm bringing my family tonight, 5.
I'm off today, 14 of us.""".splitlines(),
    "rent": """It's a 12-month lease.
I moved in on 10/15.
My lease is up on 12/31.
Can we talk at 10:30?
I'm in unit 12-30.
I pay 1,450 now.
How about 1,550?
I'd pay 1550 a month.
There are 15 to 20 people on the list.
The coffee downstairs is $5.95 now.
15, 20 minutes away.
It went up 12 percent.
How about 10:30?
Let's say 10:30.
How about 10-30?
Let's say 50-50.
How about we split the difference 50-50?
My lease ends on 12-31.
I moved in on 10-15.
The unit is 12-10.
The other place is 14-15 blocks away.
I'd pay 1500 and 30 days notice.
1500 18-month lease.
Parking is $15.50 a day.
The voting is on the 5th.
I'm fighting 30 days notice.
Can we talk at 230?
Call me at 1130.
The office is open until 530.""".splitlines(),
    "fee": """There are three extra pages.
It'll take 15-20 more hours.
The contract says 4,800.
I can have it done by 12/15.
Let's talk at 11:30.
That's 10-12 days.
I'd need 2,000.
How about 11:30?
I can have it done by 12-15.
I'd start on 11-20.
I've written 30 200-word pages.
I charge 75-80 an hour.
The font is $15.99.
I pay $12.50 a month for hosting.
That's too grand a plan for me.
Can we talk at 230?
I'm free at 1130.
I'm off at 530.
Call me at 1015.""".splitlines(),
}


@pytest.mark.parametrize("talk, transcript, said", HEARD, ids=[row[1] for row in HEARD])
def test_a_price_said_short_is_written_in_full(talk, transcript, said):
    assert heard_figures(transcript, _LOGIC[talk]) == said
    # Once it is written in full there is nothing left to change.
    assert heard_figures(said, _LOGIC[talk]) == said


@pytest.mark.parametrize(
    "talk, line", [(talk, line) for talk, lines in AS_HEARD.items() for line in lines],
    ids=[line for lines in AS_HEARD.values() for line in lines],
)
def test_other_numbers_stay_as_they_were_heard(talk, line):
    assert heard_figures(line, _LOGIC[talk]) == line


@pytest.mark.parametrize("transcript, offered", [
    ("Okay, 13,000-5, that's my number.", 13500),
    ("How about 13,000-8?", 13800),
    ("I'd pay 13/8 cash today.", 13800),
    ("I'm at 39.", 13900),
])
def test_an_offer_said_aloud_is_no_lowball(transcript, offered):
    """Read as written, the first three of these are offers of 5,000, 8,000 and 8,000."""
    logic = _LOGIC["car"]
    ruling = begin_turn(logic, initial_state(logic), heard_figures(transcript, logic), 1)
    assert ruling.offer is not None and ruling.offer.value == offered
    assert ruling.kind == "counter"


def test_only_a_negotiation_has_prices_to_put_right():
    assert heard_figures("How about 13/8?", None) == "How about 13/8?"
    raise_talk = _logic("difficult-conversations", "ask_for_raise")
    assert heard_figures("I closed 13/8 of them.", raise_talk) == "I closed 13/8 of them."
    assert heard_figures("", _LOGIC["car"]) == ""


# ---------------------------------------------------------------------------
# Through the endpoint the app sends its recordings to
# ---------------------------------------------------------------------------


class _Hears:
    """A speech engine that always hears the same line."""

    id = "test"

    def __init__(self, transcript: str) -> None:
        self.transcript = transcript

    async def transcribe(self, request):
        return SttResult(transcript=self.transcript, language="en")


@pytest.fixture()
def client(tmp_path):
    config = ServiceConfig(
        host="127.0.0.1", port=7355, data_dir=str(tmp_path / "data"), log_dir=str(tmp_path / "logs"),
        db_dir=str(tmp_path / "db"), packs_dir=str(tmp_path / "packs"), official_packs_dir=str(_PACKS),
    )
    app = create_app(config)
    with TestClient(app) as ready:
        app.state.stt_worker = _Hears("How about 13/8?")
        yield ready


def _session(client: TestClient, scenario_id: str) -> str:
    created = client.post("/api/sessions", json={
        "scenario_id": scenario_id, "difficulty": "standard", "player_role_name": "Alex", "language": "en",
        "input_mode": "hands-free", "tts_enabled": False, "show_state_meters": True, "save_transcript": True,
        "seed": None, "runtime_id": "fake",
    })
    assert created.status_code == 201, created.text
    return created.json()["session_id"]


def _upload(client: TestClient, **form: str) -> dict:
    sent = client.post(
        "/api/stt/upload", files={"audio": ("recording.wav", b"RIFF", "audio/wav")}, data={"language": "en", **form}
    )
    assert sent.status_code == 200, sent.text
    return sent.json()


def test_the_endpoint_writes_a_price_in_full_for_the_conversation_it_was_said_in(client):
    body = _upload(client, session_id=_session(client, "used_car_negotiation"))
    assert (body["status"], body["transcript"]) == ("ok", "How about 13,800?")


def test_a_recording_from_no_conversation_or_no_negotiation_stays_as_heard(client):
    assert _upload(client)["transcript"] == "How about 13/8?"
    assert _upload(client, session_id="sess-unknown")["transcript"] == "How about 13/8?"
    assert _upload(client, session_id=_session(client, "ask_for_raise"))["transcript"] == "How about 13/8?"


def test_words_are_never_lost_to_a_price_that_cannot_be_read(client, monkeypatch):
    def broken(*_args):
        raise RuntimeError("no")

    monkeypatch.setattr("convsim_core.routers.stt.heard_figures", broken)
    body = _upload(client, session_id=_session(client, "used_car_negotiation"))
    assert (body["status"], body["transcript"]) == ("ok", "How about 13/8?")
