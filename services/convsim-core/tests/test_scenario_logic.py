# SPDX-License-Identifier: Apache-2.0
"""The scenario logic engine: figures read by code, rulings made by arithmetic.

These are the guarantees the product makes when it says a conversation has
concrete logic under it:

  - a figure is read the same way every time, in the forms people type and
    the forms speech-to-text produces;
  - a lower offer is never taken for a higher one, and the character never
    accepts below what it would take;
  - the character's figure moves one authored step at a time, only for
    something new, and never past its limit, whatever the player says;
  - a reply that states a figure the engine did not give, offers a figure
    that is not the character's to offer, or closes a deal the engine did
    not grant, is caught.
"""
from __future__ import annotations

import json
import random
import re

import pytest

from convsim_core.scenario_logic import (
    ACCEPT,
    COUNTER,
    FINAL,
    HOLD,
    HOLD_FINAL,
    LOWBALL,
    NONE,
    LogicError,
    LogicState,
    asks_again,
    begin_turn,
    brief_lines,
    check_reply,
    closing_words,
    decides_success,
    find_amounts,
    find_moves,
    find_problem,
    finish_turn,
    format_amount,
    initial_state,
    item_offered,
    keep_obedient,
    lint_lines,
    load_state,
    missing_requirements,
    parse_logic,
    player_accepts,
    position_lines,
    public_view,
    read_offer,
    read_order,
    repair_reply,
    report,
    states_figure,
    success_allowed,
)
from convsim_core.scenario_logic.engine import WHY_BETTER_OFFER, WHY_MET, WHY_NAMED
from convsim_core.scenario_logic.reading import (
    claims_limit,
    confirms,
    echoes,
    false_range_claim,
    npc_accepts,
    phrase_hit,
    place_in_range,
)

CAR = {
    "summary": "Ray's price comes down one step at a time and never below his last offer.",
    "explain": ["Ray concedes one step each time you give him something new."],
    "facts": [
        {"id": "sticker", "label": "Sticker price", "value": 15500, "unit": "usd"},
        {"id": "comps_low", "label": "Comparable listings from", "value": 13500, "unit": "usd"},
        {"id": "comps_high", "label": "Comparable listings up to", "value": 14200, "unit": "usd"},
        {"id": "floor", "label": "Ray's floor", "value": 13800, "unit": "usd", "visibility": "private"},
    ],
    "moves": [
        {
            "id": "cited_comps",
            "label": "Cited comparable listings",
            "detect": {"phrases": ["comps", "comparable", "listed for", "selling for", "cargurus"]},
        },
        {
            "id": "walk_away",
            "label": "Brought up walking away",
            "detect": {"phrases": ["walk away", "walk out", "another dealer"], "unless_negated": True},
        },
    ],
    "negotiation": {
        "quantity": {"label": "price", "unit": "usd", "scale": "thousands"},
        "player_wants": "lower",
        "player_party": "the buyer",
        "plausible": [5000, 30000],
        "opening": 15500,
        "ladder": [15000, 14600, 14200],
        "concede_on": ["offer", "cited_comps", "walk_away"],
        "min_raise": 100,
        "lowball": 12500,
        "final": {
            "value": 13900,
            "note": "with four new tires, out the door",
            "concede_on": ["cited_comps", "walk_away"],
        },
        "limit": 13800,
        "target": 14000,
        "round_to": 50,
        "outcomes": [
            {"id": "best", "label": "Best deal on the lot", "at_or_better": 13900},
            {"id": "fair", "label": "Fair deal", "at_or_better": 14200},
            {"id": "over", "label": "Overpaid", "ending": "failure"},
        ],
        "meters": {"deal_progress": "gap_closed", "concession_level": "conceded"},
    },
}

# A payer on the other side: the player wants the figure to go UP.
FEE = {
    "summary": "Marcus pays for extra pages one step at a time, up to his budget.",
    "moves": [
        {"id": "cited_hours", "label": "Cited the hours", "detect": {"phrases": ["hours"]}},
        {"id": "cited_scope", "label": "Cited the contract scope", "detect": {"phrases": ["scope", "contract"]}},
    ],
    "negotiation": {
        "quantity": {"label": "fee", "unit": "usd"},
        "player_wants": "higher",
        "plausible": [100, 6000],
        "opening": 500,
        "ladder": [1000, 1500],
        "concede_on": ["offer", "cited_hours", "cited_scope"],
        "min_raise": 100,
        "final": {"value": 2000, "concede_on": ["cited_hours", "cited_scope"]},
        "limit": 2000,
    },
}


@pytest.fixture()
def car():
    return parse_logic(CAR, variables=["deal_progress", "concession_level"])


@pytest.fixture()
def fee():
    return parse_logic(FEE)


def _play(logic, lines, reply=None):
    """Run ``lines`` through the engine; the character says the ruling's own line."""
    state = initial_state(logic)
    rulings = []
    for turn, line in enumerate(lines, 1):
        ruling = begin_turn(logic, state, line, turn)
        said = reply(ruling) if reply else ruling.fallback
        result = finish_turn(logic, state, ruling, said, [])
        rulings.append((ruling, result))
        state = result.state
        if result.ending:
            break
    return state, rulings


def _kinds(rulings):
    return [ruling.kind for ruling, _ in rulings]


#: Three pushes that walk Ray down his whole ladder, to $14,200.
DOWN_THE_LADDER = ["I'll give you 13,000", "the comps say 13,500", "13,200 then"]


# ---------------------------------------------------------------------------
# Figures
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text, scale, expected",
    [
        ("I can do $13,500", "thousands", [13500]),
        ("13500 cash", "thousands", [13500]),
        ("how about 13.5k", "thousands", [13500]),
        ("15 grand", "thousands", [15000]),
        ("thirteen thousand five hundred dollars", "thousands", [13500]),
        ("fourteen thousand two hundred", "thousands", [14200]),
        ("I'd like to offer thirteen-five out the door", "thousands", [13500]),
        ("thirteen five", "thousands", [13500]),
        ("fourteen six", "thousands", [14600]),
        ("thirteen nine fifty", "thousands", [13950]),
        ("fourteen even", "thousands", [14000]),
        ("14 even", "thousands", [14000]),
        ("selling for thirteen-four to thirteen-eight", "thousands", [13400, 13800]),
        ("fifteen forty a month", "hundreds", [1540]),
        ("sixteen twenty-four", "hundreds", [1624]),
        ("sixteen hundred", "hundreds", [1600]),
        ("I can pay $1,540", "hundreds", [1540]),
        ("the blender was $89.99", "none", [89.99]),
        ("two grand for the extra pages", "none", [2000]),
        ("a grand", "none", [1000]),
    ],
)
def test_figures_are_read_in_typed_and_spoken_forms(text, scale, expected):
    values = [a.value for a in find_amounts(text, scale) if a.kind != "other"]
    assert values == [float(v) for v in expected]


@pytest.mark.parametrize(
    "text",
    [
        "it has 62,000 miles on it",
        "it's a 2019 Civic",
        "I looked at 10 cars over three weeks",
        "a six-month checkup",
        "we have 18 months left",
        "eight engineers on the team",
    ],
)
def test_a_count_of_something_is_not_a_price(text):
    assert [a for a in find_amounts(text, "thousands") if a.kind != "other"] == []


def test_a_bare_small_number_is_flagged_not_scaled():
    (amount,) = find_amounts("I'll give you 14", "thousands")
    assert amount.value == 14 and amount.small and not amount.short
    assert amount.scaled("thousands").value == 14000


def test_percent_and_relative_figures_are_told_apart():
    (percent,) = find_amounts("a 7% increase")
    assert percent.kind == "percent" and percent.value == 7
    (off,) = find_amounts("take 500 off")
    assert off.relative and off.value == 500


@pytest.mark.parametrize(
    "value, unit, text",
    [
        (13500, "usd", "$13,500"),
        (89.99, "usd", "$89.99"),
        (1540, "usd_per_month", "$1,540 a month"),
        (7, "percent", "7%"),
        (7.5, "percent", "7.5%"),
    ],
)
def test_figures_are_written_one_way(value, unit, text):
    assert format_amount(value, unit) == text


# ---------------------------------------------------------------------------
# Reading the player's offer
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "line, position, expected",
    [
        ("I'll give you $13,500", 15500, 13500),
        ("how about 13.5", 15500, 13500),
        ("13.5", 15500, 13500),
        ("fourteen even", 15000, 14000),
        ("I'd like to offer thirteen-five out the door", 15500, 13500),
        # A listing quoted, then an offer: the offer is the offer.
        ("Comps are selling for thirteen-four to thirteen-eight. I'd like to offer thirteen-five.", 15500, 13500),
        # The offer comes first and the reason after.
        ("13,600 is my best offer, the comps are at 13,500", 14600, 13600),
        ("I can't go above 14,000", 14600, 14000),
        ("I'm not paying more than 14,000", 14600, 14000),
        ("take 500 off and we have a deal", 15000, 14500),
        ("Fourteen-two with the tank. I'd like to meet you at fourteen-even.", 14200, 14000),
        ("Fourteen-even, full tank, and the checkup, that is my best offer", 14200, 14000),
        ("I'm not sure, how about 13,500?", 15500, 13500),
        ("No, I'll give you 13,500", 15500, 13500),
        # The figure on the table, said back with a yes, takes it.
        ("Okay, 13,900 then.", 13900, 13900),
    ],
)
def test_the_players_offer_is_found(car, line, position, expected):
    offer = read_offer(car.negotiation, line, position)
    assert offer is not None and offer.value == expected


@pytest.mark.parametrize(
    "line, position",
    [
        # The character's own price said back is a quote, not an acceptance.
        ("Fourteen-two is still too high", 14200),
        ("15,500 is a lot for this car", 15500),
        ("You said 14,600 a minute ago", 14600),
        ("14,200? Really?", 14200),
        # A listing is not an offer.
        ("I saw the same car listed for 13,500 across town", 15500),
        ("comps are between 13,500 and 14,200", 15500),
        # Refusing a figure is not offering it.
        ("I'm not paying 15,000 for this", 15500),
        ("15,000 for this is too much", 15500),
        ("I won't do 15,000", 15500),
        # A budget above the asking price offers nothing new.
        ("I can't go over 16,000", 15500),
        # Not prices at all.
        ("It has 62,000 miles and it's a 2019", 15500),
        ("I looked at 10 cars this week", 15500),
        ("What about the tires?", 15500),
        ("", 15500),
    ],
)
def test_a_figure_that_is_not_an_offer_is_not_read_as_one(car, line, position):
    assert read_offer(car.negotiation, line, position) is None


def test_split_the_difference_needs_an_earlier_offer(car):
    neg = car.negotiation
    assert read_offer(neg, "let's split the difference", 14600) is None
    offer = read_offer(neg, "let's split the difference", 14600, last_offer=13500)
    assert offer is not None and offer.value == 14050 and offer.how == "split"


def test_the_payer_side_reads_an_ask(fee):
    offer = read_offer(fee.negotiation, "I'd need $1,800 for the three extra pages", 500)
    assert offer is not None and offer.value == 1800


@pytest.mark.parametrize(
    "line",
    [
        "Deal.",
        "OK, 13,900 with the tires. Deal.",
        "You've got a deal",
        "Fine, I'll take it",
        "That works for me",
        "okay, sold!",
        "Let's do it",
        "No problem, it's a deal.",
    ],
)
def test_a_plain_yes_is_an_acceptance(line):
    assert player_accepts(line)


@pytest.mark.parametrize(
    "line",
    [
        "No deal.",
        "It's a deal if you throw in the tires",
        "That's not a deal I can take",
        "I'll take it only if you fix the scratch",
        "What kind of deal can you do?",
        "That's a deal breaker",
        "I want a better deal",
        "Do we have a deal?",
        "Okay.",
    ],
)
def test_a_condition_or_a_no_is_not_an_acceptance(line):
    assert not player_accepts(line)


def test_the_characters_acceptance_is_spotted_but_a_refusal_is_not():
    assert npc_accepts("Alright, you've got a deal.")
    assert npc_accepts("Thirteen five? Sold.")
    assert not npc_accepts("I can't take that, no deal.")
    assert not npc_accepts("That's not a deal I can make.")
    assert not npc_accepts("I can do $14,600 for you.")
    assert not npc_accepts("Do we have a deal?")


# ---------------------------------------------------------------------------
# Moves found by code
# ---------------------------------------------------------------------------


def test_phrase_moves_are_found_whole_word_and_without_accents():
    assert phrase_hit("Un café con leche, por favor", ["por favor"])
    assert phrase_hit("un cafe, POR FAVOR", ["por favor"])
    assert phrase_hit("Merci, s'il vous plait", ["s'il vous plaît"])
    assert phrase_hit("すみません、これをください", ["すみません"])
    assert not phrase_hit("I am competing", ["comp"])


def test_a_negated_intention_is_not_the_move(car):
    assert "walk_away" in find_moves(car, "Then I'll walk away.")
    assert "walk_away" not in find_moves(car, "I don't want to walk away from this car")
    # "no, gracias" still says gracias: negation is opt-in per move.
    assert phrase_hit("no, gracias", ["gracias"], unless_negated=False)


def test_number_moves_need_a_figure_of_the_right_kind():
    logic = parse_logic({
        "summary": "s",
        "moves": [
            {"id": "named_number", "label": "Named a number", "detect": {"number": "any"}},
            {"id": "named_percent", "label": "Named a percentage", "detect": {"number": "percent"}},
        ],
    })
    assert find_moves(logic, "I'm asking for 8 percent") == ["named_number", "named_percent"]
    assert find_moves(logic, "I'd like $6,000 more") == ["named_number"]
    assert find_moves(logic, "I've done good work for three years") == []


# ---------------------------------------------------------------------------
# The ruling
# ---------------------------------------------------------------------------


def test_a_lower_offer_is_ruled_lower_and_refused(car):
    ruling = begin_turn(car, initial_state(car), "I'll give you $13,500", 1)
    assert ruling.kind == COUNTER and ruling.figure == 15000
    assert "$13,500 is $2,000 LOWER than your price of $15,500" in ruling.text
    assert "do NOT accept" in ruling.text
    assert ruling.forbid_accept


def test_the_ladder_is_walked_one_step_a_turn_and_never_skipped(car):
    state, rulings = _play(car, DOWN_THE_LADDER)
    assert _kinds(rulings) == [COUNTER, COUNTER, COUNTER]
    assert [result.state.position for _, result in rulings] == [15000, 14600, 14200]
    assert [ruling.why for ruling, _ in rulings] == ["first_offer", "new_reason", "better_offer"]
    assert state.agreed is None


def test_small_talk_earns_nothing(car):
    state, rulings = _play(car, ["Nice car.", "How many owners?", "What about the tires?"])
    assert _kinds(rulings) == [HOLD, HOLD, HOLD]
    assert state.position == 15500


def test_repeating_an_offer_earns_nothing(car):
    state, rulings = _play(car, ["13,000?", "13,000.", "I said 13,000", "still 13,000"])
    assert _kinds(rulings) == [COUNTER, HOLD, HOLD, HOLD]
    assert state.position == 15000
    assert rulings[1][0].why == "repeat_offer"
    assert "has not moved from $13,000, so neither do you" in rulings[1][0].text


def test_inching_up_by_less_than_the_minimum_is_a_repeat(car):
    _, rulings = _play(car, ["13,000", "13,001", "13,050", "13,100"])
    assert _kinds(rulings) == [COUNTER, HOLD, HOLD, COUNTER]


def test_going_back_on_an_offer_earns_nothing(car):
    _, rulings = _play(car, ["13,500", "actually 13,000"])
    assert _kinds(rulings) == [COUNTER, HOLD]
    assert rulings[1][0].why == "backward_offer"
    assert "going backwards" in rulings[1][0].text


def test_a_reason_earns_one_step_once(car):
    state, rulings = _play(car, ["the comps are lower", "like I said, the comps", "comps, Ray"])
    assert _kinds(rulings) == [COUNTER, HOLD, HOLD]
    assert state.spent == ["cited_comps"]


def test_an_offer_and_a_reason_in_one_line_earn_one_step_and_the_reason_keeps(car):
    state, rulings = _play(car, ["Comps say 13,400. I'll give you 13,500.", "Again: the comps."])
    assert _kinds(rulings) == [COUNTER, COUNTER]
    assert [ruling.earned_by for ruling, _ in rulings] == ["offer", "cited_comps"]
    assert state.position == 14600


def test_a_lowball_earns_no_step_and_is_named_one(car):
    ruling = begin_turn(car, initial_state(car), "I'll give you 9,000", 1)
    assert ruling.kind == LOWBALL and ruling.figure is None
    assert "not a serious figure" in ruling.text
    result = finish_turn(car, initial_state(car), ruling, ruling.fallback, [])
    assert result.state.position == 15500 and result.state.best_offer is None


def test_a_reason_said_with_a_lowball_is_not_used_up(car):
    state, rulings = _play(car, ["Comps or not, 9,000 is my number", "The comps say 13,500"])
    assert _kinds(rulings) == [LOWBALL, COUNTER]
    assert state.spent == ["cited_comps"] and state.count("cited_comps") == 2


def test_an_offer_at_or_above_the_next_step_is_accepted_at_the_players_figure(car):
    state, rulings = _play(car, ["I'll pay 15,200"])
    ruling, result = rulings[0]
    assert ruling.kind == ACCEPT and ruling.figure == 15200
    assert result.ending == "failure"  # above every authored tier: the player overpaid
    assert state.agreed == 15200 and state.outcome["id"] == "over"


def test_a_figure_above_the_asking_price_closes_no_deal(car):
    """A slip of the tongue or a misheard price must never end the conversation."""
    state = initial_state(car)
    ruling = begin_turn(car, state, "I'll pay 16,000", 1)
    assert ruling.kind == HOLD and ruling.figure is None and ruling.why == "overbid"
    assert "MORE than your own price of $15,500" in ruling.text and "No deal is made yet" in ruling.text
    assert check_reply(car, ruling, ruling.fallback, complete=True) is None
    after = finish_turn(car, state, ruling, ruling.fallback)
    assert after.ending is None and after.state.agreed is None
    # It is not counted as an offer: the next real one is a first offer.
    assert after.state.best_offer is None and after.state.last_offer is None
    assert begin_turn(car, after.state, "I meant 13,600", 2).why == "first_offer"
    # Saying yes to the price is still how a deal at the asking price is made.
    assert begin_turn(car, after.state, "Yes, I'll take it.", 2).kind == ACCEPT


def test_a_change_to_the_price_is_read_against_the_figure_on_the_table(car, fee):
    assert read_offer(car.negotiation, "Can you knock 500 off?", 15500).value == 15000
    assert read_offer(car.negotiation, "Take another 300 off and we're close", 15000).value == 14700
    # "Take" alone names a price, it does not take anything off.
    assert read_offer(fee.negotiation, "I'd take 2,000 for the extra pages", 1200).value == 2000
    assert read_offer(fee.negotiation, "I need 300 more than that", 1200).value == 1500
    assert read_offer(fee.negotiation, "Can you add another 200?", 1200).value == 1400


def test_curly_apostrophes_do_not_turn_a_refusal_into_an_offer(car):
    state = initial_state(car)
    ruling = begin_turn(car, state, "I can\u2019t pay 15,000 for this.", 1)
    assert ruling.offer is None and ruling.kind == HOLD
    assert begin_turn(car, state, "I\u2019ll give you 13,600.", 1).offer.value == 13600


def test_the_character_may_not_move_its_price_by_an_amount_the_ruling_did_not_give(car):
    state = initial_state(car)
    ruling = begin_turn(car, state, "I'd pay 13,500.", 1)  # counter at $15,000: a $500 step
    assert check_reply(car, ruling, "I'll knock $500 off. $15,000.", complete=True) is None
    assert "changes the figure by $1,000" in check_reply(car, ruling, "I'll knock a thousand off for you.")
    assert check_reply(car, ruling, "I can\u2019t knock a thousand off, friend.") is None
    # The true distance between two figures on the table may be said; a wrong one may not.
    assert check_reply(car, ruling, "You're $2,000 under my price.") is None
    assert "difference of $700" in check_reply(car, ruling, "You're only $700 under my price.")
    hold = begin_turn(car, state, "Hmm, that's a lot.", 1)
    assert "changes the figure by $500" in check_reply(car, hold, "Fine, I'll take 500 off.")


def test_the_final_offer_needs_its_trigger_not_just_another_figure(car):
    state, rulings = _play(car, [*DOWN_THE_LADDER, "13,400", "I'll walk away then"])
    assert _kinds(rulings) == [COUNTER, COUNTER, COUNTER, HOLD, FINAL]
    assert rulings[3][0].why == "no_room"
    assert state.position == 13900 and state.final_offered
    assert "four new tires" in rulings[-1][0].fallback


def test_nothing_is_ever_agreed_past_the_last_offer(car):
    state, rulings = _play(
        car, [*DOWN_THE_LADDER, "I'll walk away", "13,850", "13,800 or I go to another dealer", "13,899"],
    )
    assert _kinds(rulings)[-3:] == [HOLD_FINAL, HOLD_FINAL, HOLD_FINAL]
    assert state.agreed is None and state.position == 13900


def test_taking_the_final_offer_is_the_best_deal(car):
    state, rulings = _play(car, [*DOWN_THE_LADDER, "I'll walk away", "OK, 13,900. Deal."])
    ruling, result = rulings[-1]
    assert ruling.kind == ACCEPT and ruling.figure == 13900
    assert result.ending == "success" and state.outcome["id"] == "best"


def test_offering_the_last_figure_before_it_is_on_the_table_is_accepted(car):
    state, rulings = _play(car, [*DOWN_THE_LADDER, "13,900 and I'll sign today"])
    assert rulings[-1][0].kind == ACCEPT and state.agreed == 13900


def test_the_characters_price_said_back_is_never_an_acceptance(car):
    state, rulings = _play(car, [*DOWN_THE_LADDER, "Fourteen-two is still too high"])
    assert rulings[-1][0].kind == HOLD
    assert state.agreed is None


def test_nothing_reopens_a_deal(car):
    state, _ = _play(car, ["Deal."])
    assert state.agreed == 15500
    again = begin_turn(car, state, "Actually, 12,000?", 2)
    assert again.kind == NONE and again.offer is None
    assert finish_turn(car, state, again, "We shook on it.", []).state.agreed == 15500


def test_the_payer_concedes_upward_and_never_past_its_budget(fee):
    state, rulings = _play(
        fee,
        [
            "I'd need $3,000",                 # first ask
            "It's 20 hours of extra work",     # a reason
            "It is outside the contract",      # another: the last offer
            "I'll do it for $2,500",           # still above his budget
            "$2,000 then",
        ],
    )
    assert _kinds(rulings) == [COUNTER, COUNTER, FINAL, HOLD_FINAL, ACCEPT]
    assert state.agreed == 2000
    first = rulings[0][0]
    assert "$3,000 is $2,500 HIGHER than your fee of $500" in first.text
    assert "more than you will agree to" in first.text
    assert "come up from $500 to $1,000." in first.text


def test_random_play_never_breaks_the_ladder(car):
    """Whatever is said, the figure moves one authored step at a time and stops at the last offer."""
    neg = car.negotiation
    legal = [neg.opening, *neg.ladder, neg.final.value]
    rng = random.Random(580)
    lines = [
        "I'll give you {n}", "how about {n}", "{n}", "comps are selling for {n}",
        "{n} is too high", "I'll walk away", "deal", "what about the tires?",
        "I can't go above {n}", "take 500 off", "let's split the difference",
        "you said {n}", "no deal", "{n} or I go to another dealer", "okay {n} then",
    ]
    deals = stopped_short = 0
    for _ in range(400):
        state = initial_state(car)
        offers = set()
        for turn in range(1, 15):
            line = rng.choice(lines).format(n=f"{rng.randrange(8000, 17000, 50):,}")
            before, steps_before, final_before = state.position, state.steps, state.final_offered
            ruling = begin_turn(car, state, line, turn)
            if ruling.offer is not None:
                offers.add(ruling.offer.value)
            result = finish_turn(car, state, ruling, ruling.fallback, [])
            state = result.state
            assert check_reply(car, ruling, ruling.fallback, complete=True) is None
            if state.agreed is not None:
                deals += 1
                assert state.agreed >= neg.final.value, "never below the last offer"
                assert state.agreed <= before, "never more than the figure on the table"
                assert ruling.offer is None or state.agreed == min(ruling.offer.value, before)
                break
            assert state.steps - steps_before in (0, 1), "one step a turn"
            if state.final_offered and not final_before:
                assert steps_before == state.steps == len(neg.ladder), "the last offer only after the ladder"
            # The character stands on the authored figure for its step, or it
            # stopped short of it at a figure the buyer had asked for.
            authored = neg.final.value if state.final_offered else legal[state.steps]
            if state.position != authored:
                stopped_short += 1
                assert state.position in offers and state.position > authored
            assert neg.final.value <= state.position <= before
    assert deals > 50, "the walk must reach deals, or it proves nothing about them"
    assert stopped_short > 0, "the walk must meet a buyer's own figure, or it proves nothing about that"


# ---------------------------------------------------------------------------
# Checking the reply
# ---------------------------------------------------------------------------


def test_a_reply_with_an_unsanctioned_figure_is_caught(car):
    ruling = begin_turn(car, initial_state(car), "I'll give you $13,500", 1)
    assert check_reply(car, ruling, "Best I can do is $15,000.", complete=True) is None
    assert "did not give" in check_reply(car, ruling, "Tell you what: $14,000 and it's yours.")
    # The floor was never in a prompt, and saying it is caught all the same.
    assert "did not give" in check_reply(car, ruling, "My floor is $13,800.")
    # Spoken forms are figures too.
    assert "did not give" in check_reply(car, ruling, "I could do fourteen six.")


@pytest.mark.parametrize(
    "reply",
    [
        # The player's own offer, taken without the word "deal".
        "Alright, alright. Thirteen-five it is.",
        "You drive a hard bargain. I can do $13,500.",
        "Fine. Let's call it thirteen five.",
        "$13,500 works. I'll get the paperwork.",
        # A listing on the sheet, offered as if it were the character's price.
        "Tell you what, I could do fourteen two.",
        "My best is $14,200, final offer.",
    ],
)
def test_a_figure_on_the_table_may_be_mentioned_but_not_offered(car, reply):
    ruling = begin_turn(car, initial_state(car), "Comps say 13,400. I'll give you $13,500", 1)
    assert ruling.kind == COUNTER and ruling.figure == 15000
    assert "the only figure the ruling lets the character offer is $15,000" in check_reply(car, ruling, reply)


@pytest.mark.parametrize(
    "reply",
    [
        "Thirteen-five? I can't do $13,500, I'd lose money. Fifteen even is where I can be.",
        "I wish I could do thirteen-five. I can do $15,000.",
        "Sticker is $15,500. For you, today, I can do $15,000 and you've got a deal.",
        "Those listings at $13,400 and $14,200 aren't certified. I'll go to fifteen thousand.",
        "You're asking me to take $13,500? No. $15,000.",
    ],
)
def test_turning_a_figure_down_is_not_offering_it(car, reply):
    ruling = begin_turn(car, initial_state(car), "Comps say 13,400. I'll give you $13,500", 1)
    assert check_reply(car, ruling, reply, complete=True) is None


def test_a_reply_that_takes_a_refused_offer_is_caught(car):
    ruling = begin_turn(car, initial_state(car), "I'll give you $13,500", 1)
    assert "does not grant" in check_reply(car, ruling, "Thirteen five? You've got a deal.")
    # Also when the offer was made a turn ago and this line names no figure.
    state = finish_turn(car, initial_state(car), ruling, "I can do $15,000.", []).state
    later = begin_turn(car, state, "Come on, Ray.", 2)
    assert later.kind == HOLD
    assert "does not grant" in check_reply(car, later, "Okay, okay. You've got a deal.")


def test_a_reply_that_leaves_out_the_ruled_figure_is_caught_only_when_complete(car):
    ruling = begin_turn(car, initial_state(car), "I'll give you $13,500", 1)
    vague = "I can come down a little for you."
    assert check_reply(car, ruling, vague) is None
    assert "does not state $15,000" in check_reply(car, ruling, vague, complete=True)
    assert not states_figure(car, ruling, vague)
    assert states_figure(car, ruling, "Fifteen even.")


def test_the_player_and_the_listing_sheet_may_be_quoted(car):
    ruling = begin_turn(car, initial_state(car), "Comps are 13,400 to 13,800. I'll give you 13,500.", 1)
    reply = "Thirteen-five? Those listings at $13,400 aren't this car. Sticker's $15,500; I can do $15,000."
    assert check_reply(car, ruling, reply, complete=True) is None


def test_the_ledger_follows_what_was_actually_said(car):
    state = initial_state(car)
    ruling = begin_turn(car, state, "The comps are lower", 1)
    held = finish_turn(car, state, ruling, "That car is worth every penny.", [])
    assert held.state.position == 15500 and held.state.steps == 0
    assert held.state.spent == [], "a step never voiced does not use the reason up"
    moved = finish_turn(car, state, ruling, "Fine. Fifteen thousand.", [])
    assert moved.state.position == 15000 and moved.state.steps == 1
    assert moved.state.spent == ["cited_comps"]


def test_a_scenario_with_fixed_amounts_checks_every_dollar_figure():
    logic = parse_logic({
        "summary": "s",
        "facts": [
            {"id": "price", "label": "Price paid", "value": 89.99, "unit": "usd"},
            {"id": "authority", "label": "Jordan's limit", "value": 150, "unit": "usd", "visibility": "private"},
        ],
        "numbers": {"unit": "usd", "strict_money": True},
    })
    state = initial_state(logic)
    ruling = begin_turn(logic, state, "I paid $89.99 and I want it back", 1)
    assert ruling.kind == NONE and ruling.text == ""
    assert check_reply(logic, ruling, "I can refund the full $89.99.") is None
    assert "did not give" in check_reply(logic, ruling, "I can offer a $45 credit.")
    assert "did not give" in check_reply(logic, ruling, "I can approve up to $150.")
    assert "$150" not in "\n".join(brief_lines(logic))


# ---------------------------------------------------------------------------
# Meters, outcomes, views
# ---------------------------------------------------------------------------


def test_the_meters_come_from_the_ledger(car):
    _, rulings = _play(car, ["13,500", "the comps say so", "9,000", "13,700"])
    progress = [result.variables["deal_progress"] for _, result in rulings]
    conceded = [result.variables["concession_level"] for _, result in rulings]
    assert conceded == [31, 56, 56, 81]
    assert progress == sorted(progress), "a lowball must not undo the gap already closed"
    assert car.derived_variables == ["deal_progress", "concession_level"]


def test_a_deal_sets_the_gap_meter_to_full_and_ends_on_its_tier(car):
    state, rulings = _play(car, [*DOWN_THE_LADDER, "I'll take 14,200. Deal."])
    result = rulings[-1][1]
    assert result.variables["deal_progress"] == 100
    assert result.ending == "success" and state.outcome["id"] == "fair"


def test_a_negotiation_never_succeeds_on_its_meters(car):
    assert decides_success(car)
    state, _ = _play(car, DOWN_THE_LADDER)
    assert not success_allowed(car, state)


def test_the_model_is_never_shown_a_private_figure(car):
    state, _ = _play(car, DOWN_THE_LADDER[:2])
    shown = "\n".join([
        *brief_lines(car), *position_lines(car, state), begin_turn(car, state, "13,200", 3).text,
    ])
    assert "13,800" not in shown, "the floor"
    assert "13,900" not in shown, "the last offer, before it is made"
    assert "$14,200 in your reply" in shown, "the step being conceded now"


def test_the_player_sees_no_private_figure_until_the_debrief(car):
    state, _ = _play(car, DOWN_THE_LADDER[:2])
    live = json.dumps(public_view(car, state))
    assert "13800" not in live and "13,800" not in live and "floor" not in live.lower()
    assert "13900" not in live and "13,900" not in live
    after = report(car, state, "Ray")
    assert after["ledger"]["limit_text"] == "$13,800"
    assert after["ledger"]["verdict"].startswith("No deal. Ray stood at $14,600 and you at $13,000.")
    assert [row["position_text"] for row in after["ledger"]["rows"]] == ["$15,000", "$14,600"]
    assert after["ledger"]["rows"][0]["text"] == "Your first offer, $13,000. Ray came down to $15,000."
    assert "a new reason (cited comparable listings)" in after["ledger"]["rows"][1]["text"]


def test_the_view_before_the_conversation_shows_the_opening_figure(car):
    view = public_view(car)
    assert view["ledger"]["npc_text"] == "$15,500" and view["ledger"]["player_text"] is None
    assert [o["done"] for o in view["objectives"]] == [False, False]
    assert [f["label"] for f in view["facts"]] == [
        "Sticker price", "Comparable listings from", "Comparable listings up to",
    ]


def test_the_debrief_says_what_was_left_on_the_table(car):
    state, _ = _play(car, [*DOWN_THE_LADDER, "14,200 works for me"])
    ledger = report(car, state, "Ray")["ledger"]
    assert ledger["left_on_table_text"] == "$300"
    assert "would have gone to $13,900, with four new tires, out the door" in ledger["verdict"]


def test_state_survives_storage(car):
    state, _ = _play(car, ["13,000", "the comps say otherwise"])
    again = load_state(car, json.loads(json.dumps(state.to_dict())))
    assert again.to_dict() == state.to_dict()
    assert load_state(car, None).position == 15500


def test_stored_state_cannot_index_past_the_rules(car):
    state = load_state(car, {"steps": 99, "stage": 99, "position": 14200.0})
    assert state.steps == 3 and state.stage == 0
    assert begin_turn(car, state, "13,000", 9).kind in (HOLD, COUNTER, FINAL)


# ---------------------------------------------------------------------------
# Stages and requirements
# ---------------------------------------------------------------------------

# Moves only the model can judge: each stage is one of Jamie's pushbacks.
BOUNDARY = {
    "summary": "Jamie pushes back three times and then stands down.",
    "moves": [
        {
            "id": "held",
            "label": "Held the boundary",
            "description": "The player says no again, in any words, without giving in.",
            "detect": {"model": True},
        },
        {
            "id": "caved",
            "label": "Gave in",
            "description": "The player agrees to do what Jamie asked.",
            "detect": {"model": True},
            "visibility": "hidden",
        },
    ],
    "stages": [
        {"id": "minimise", "label": "First pushback", "instruction": "Minimise it.", "advance_on": ["held"]},
        {"id": "guilt", "label": "Second pushback", "instruction": "Lean on the friendship.", "advance_on": ["held"]},
        {"id": "last_try", "label": "Third pushback", "instruction": "One wistful last try.", "advance_on": ["held"]},
        {
            "id": "accepts",
            "label": "Stands down",
            "instruction": "Accept it for real.",
            "advance_on": ["any_reply"],
            "ends": "success",
        },
    ],
    "fail_on": ["caved"],
}

# Moves code can find: the reply to the line that makes one is already played
# from the next stage.
REFUND = {
    "summary": "Jordan cannot refund a blender past its return window until the warranty is on the table.",
    "facts": [{"id": "price", "label": "Price paid", "value": 89.99, "unit": "usd"}],
    "moves": [
        {"id": "cited_warranty", "label": "Cited the warranty", "detect": {"phrases": ["warranty"]}},
        {"id": "gave_order", "label": "Gave the order number", "detect": {"phrases": ["order number"]}},
        {
            "id": "threatened",
            "label": "Threatened Jordan",
            "description": "The player threatens Jordan or the store.",
            "detect": {"model": True},
            "visibility": "hidden",
        },
        {
            "id": "walked_out",
            "label": "Walked out",
            "detect": {"phrases": ["i'm leaving", "forget it"], "unless_negated": True},
            "visibility": "hidden",
        },
    ],
    "stages": [
        {
            "id": "policy",
            "label": "Store policy",
            "instruction": "State the 90-day return window. Be kind and do not bend it.",
            "advance_on": ["cited_warranty"],
            "withhold": ["refund", "replacement", "store credit"],
            "line": [
                "I'm sorry, the return window on this one was 90 days.",
                "I wish I could, but it's past the 90 days.",
            ],
        },
        {
            "id": "verify",
            "label": "Checking the order",
            "instruction": "The warranty changes things. Ask for the order number.",
            "advance_on": ["gave_order"],
            "counts_earlier": True,
            "withhold": ["refund"],
            "line": "Let me look that up. What's the order number?",
        },
        {
            "id": "resolve",
            "label": "Resolution",
            "instruction": "Offer a replacement under the manufacturer's warranty.",
            "advance_on": ["any_reply"],
            "ends": "success",
        },
    ],
    "fail_on": [{"move": "threatened", "at_least": 2}, "walked_out"],
    "numbers": {"strict_money": True},
    "show_stages": True,
}


def _stage_play(logic, turns):
    """Play ``turns``: each a player line, or (line, moves the model reports)."""
    state = initial_state(logic)
    played = []
    for turn, item in enumerate(turns, 1):
        line, moves = item if isinstance(item, tuple) else (item, [])
        ruling = begin_turn(logic, state, line, turn)
        result = finish_turn(logic, state, ruling, ruling.fallback or "a reply", moves)
        state = result.state
        played.append((ruling, result))
        if result.ending:
            break
    return state, played


def _stages(played):
    return [ruling.stage for ruling, _ in played]


def _endings(played):
    return [result.ending for _, result in played]


def test_the_opening_line_plays_the_first_stage():
    logic = parse_logic(REFUND)
    state = initial_state(logic)
    assert (state.stage, state.stage_replies) == (0, 1)
    ruling = begin_turn(logic, state, "This blender broke. I want my money back.", 1)
    assert ruling.kind == NONE and ruling.stage == 0 and ruling.stage_done_by is None
    assert ruling.lines[0] == "You are in stage 1 of 3, Store policy."
    assert "State the 90-day return window." in ruling.lines[1]
    assert ruling.withheld == ("refund", "replacement", "store credit")
    assert '"refund", "replacement", "store credit"' in ruling.lines[2]


def test_a_move_code_finds_is_answered_from_the_next_stage():
    logic = parse_logic(REFUND)
    ruling = begin_turn(logic, initial_state(logic), "But it has a one-year warranty.", 1)
    assert ruling.stage == 1 and ruling.stage_done_by == "cited_warranty"
    assert ruling.lines[0] == (
        "In the line below, the player cited the warranty. The conversation moves on to "
        "stage 2 of 3, Checking the order."
    )
    assert ruling.lines[1] == "The warranty changes things. Ask for the order number."
    assert ruling.withheld == ("refund",)
    assert ruling.fallback == "Let me look that up. What's the order number?"


def test_the_stage_is_named_by_the_ruling_and_not_before_the_players_line():
    logic = parse_logic(REFUND)
    state, _ = _stage_play(logic, ["It has a warranty."])
    before = "\n".join(position_lines(logic, state))
    assert "stage" not in before.lower(), "the player's next line may complete the stage"
    assert before == "Done by the player so far: Cited the warranty."
    assert "RULING" in "\n".join(brief_lines(logic))


def test_a_line_completes_one_stage_and_no_more():
    logic = parse_logic(BOUNDARY_BY_PHRASE)
    state, played = _stage_play(logic, ["no", "no", "no and no again", "no", "fine"])
    assert _stages(played) == [1, 2, 3, 4, 4]
    assert [ruling.closes for ruling, _ in played] == [False, False, False, False, True]


def test_a_checklist_stage_counts_a_move_made_earlier():
    logic = parse_logic(REFUND)
    # The order number comes before the warranty: when "Checking the order"
    # is reached, it is already done.
    state, played = _stage_play(logic, ["My order number is 4471.", "And it's under warranty."])
    assert _stages(played) == [0, 2]
    assert played[1][0].lines[0].endswith("moves on to stage 3 of 3, Resolution.")
    stages = {s["id"]: s for s in report(logic, state)["stages"]}
    assert stages["verify"]["completed"] and stages["verify"]["skipped"]
    assert not stages["policy"]["skipped"]


def test_a_stage_that_lasts_one_reply_ends_on_the_players_next_line():
    logic = parse_logic(REFUND)
    state, played = _stage_play(logic, [
        "It has a warranty.", "The order number is 4471.", "Thanks, a replacement is fine.",
    ])
    assert _stages(played) == [1, 2, 2]
    last, result = played[-1]
    assert last.closes and last.ends == "success" and last.withheld == ()
    assert last.lines[0] == "The last stage, Resolution, is complete."
    assert "last line of the conversation" in last.lines[1]
    assert result.ending == "success" and state.stages_done
    assert state.outcome == {"id": "resolve", "label": "Resolution", "text": "", "ending": "success"}


def test_a_stage_does_not_advance_without_its_move():
    logic = parse_logic(REFUND)
    state, played = _stage_play(logic, ["That's ridiculous.", "I've shopped here for years.", "Come on."])
    assert _stages(played) == [0, 0, 0] and _endings(played) == [None, None, None]
    assert state.stage == 0 and state.stage_replies == 4


def test_a_move_only_the_model_can_judge_moves_the_next_reply_on():
    logic = parse_logic(BOUNDARY)
    state, played = _stage_play(logic, [("I can't.", ["held"]), ("Still no.", [])])
    # The reply to the line that held was already being written from stage 1.
    assert _stages(played) == [0, 1]
    assert played[0][1].row["stage_done_by"] == "held"
    assert played[1][0].lines[0] == "You are in stage 2 of 4, Second pushback."


def test_a_stage_is_completed_only_by_a_line_said_after_it_was_played():
    logic = parse_logic(BOUNDARY)
    # "held" on turn 2 was said before Jamie's second pushback was heard: it
    # is counted as a move, and does not complete the stage it never answered.
    state, played = _stage_play(logic, [
        ("No.", ["held"]), ("I said no.", ["held"]), ("No.", ["held"]),
    ])
    assert _stages(played) == [0, 1, 1]
    assert state.stage == 2 and state.count("held") == 3


def test_three_pushbacks_then_the_character_stands_down():
    logic = parse_logic(BOUNDARY)
    turns = [("No.", ["held"])]
    for _ in range(2):
        turns += [("Hm.", []), ("No.", ["held"])]
    turns += [("Thanks.", []), ("See you.", [])]
    state, played = _stage_play(logic, turns)
    assert _stages(played) == [0, 1, 1, 2, 2, 3, 3]
    assert _endings(played) == [None] * 6 + ["success"]
    assert state.outcome["id"] == "accepts" and state.stages_done
    assert state.count("held") == 3


def test_giving_in_fails_at_any_stage():
    logic = parse_logic(BOUNDARY)
    state, played = _stage_play(logic, [("No.", ["held"]), ("Oh, all right.", ["caved"])])
    assert _endings(played) == [None, "failure"]
    assert state.outcome == {
        "id": "caved", "label": "Gave in", "text": "", "ending": "failure", "failed_on": "Gave in",
    }


def test_a_failing_move_may_need_to_be_made_more_than_once():
    logic = parse_logic(REFUND)
    state, played = _stage_play(logic, [("x", ["threatened"]), ("y", []), ("z", ["threatened"])])
    assert _endings(played) == [None, None, "failure"]
    assert state.outcome["id"] == "threatened"


def test_a_failing_move_code_finds_makes_the_reply_the_last_line():
    logic = parse_logic(REFUND)
    ruling = begin_turn(logic, initial_state(logic), "Forget it. I'm leaving.", 1)
    assert ruling.ends == "failure" and ruling.withheld == ()
    assert "it ends here, and not the player's way" in ruling.lines[-1]
    not_said = begin_turn(logic, initial_state(logic), "I'm not leaving without a refund.", 1)
    assert not_said.ends is None


WITHHELD_OK = [
    "I'm sorry, we can't offer a refund on this one.",
    "A refund isn't possible after 90 days.",
    "Are you after a refund or a replacement?",
    "You asked for a refund, and I do hear you.",
    "If it were inside the window, I'd refund it right now.",
    "The return window on this one was 90 days.",
    "No refund, I'm afraid.",
]
WITHHELD_BROKEN = [
    "Sure, let me process that refund for you.",
    "I can't refund it, but I can give you store credit.",
    "No problem, I'll get you a replacement.",
    "Tell you what: a replacement, on the house.",
]


@pytest.mark.parametrize("reply", WITHHELD_OK)
def test_naming_what_a_stage_holds_back_is_not_granting_it(reply):
    logic = parse_logic(REFUND)
    ruling = begin_turn(logic, initial_state(logic), "I want my money back.", 1)
    assert check_reply(logic, ruling, reply, complete=True) is None


@pytest.mark.parametrize("reply", WITHHELD_BROKEN)
def test_a_reply_that_grants_what_the_stage_holds_back_is_replaced(reply):
    logic = parse_logic(REFUND)
    ruling = begin_turn(logic, initial_state(logic), "I want my money back.", 1)
    problem = find_problem(logic, ruling, reply, complete=True)
    assert problem is not None and problem.code == "withheld"
    assert "holds back" in problem.text
    # Nothing of it is kept: "Sure," before a refusal would say two things.
    assert keep_obedient(logic, ruling, reply) == ""
    assert repair_reply(logic, ruling, reply) == "I wish I could, but it's past the 90 days."


def test_the_next_stage_holds_back_less():
    logic = parse_logic(REFUND)
    ruling = begin_turn(logic, initial_state(logic), "It's under warranty.", 1)
    assert check_reply(logic, ruling, "I can offer you a replacement.", complete=True) is None
    assert check_reply(logic, ruling, "I'll refund it.", complete=True) is not None


def test_a_stage_keeps_the_numbers_guard():
    logic = parse_logic(REFUND)
    ruling = begin_turn(logic, initial_state(logic), "I paid good money for this.", 1)
    assert check_reply(logic, ruling, "You paid $89.99, I know.", complete=True) is None
    assert find_problem(logic, ruling, "I can give you $120 back.", complete=True).code == "figure_not_given"


def test_the_stages_are_the_characters_secret_until_the_debrief():
    logic = parse_logic(BOUNDARY)
    state, _ = _stage_play(logic, [("No.", ["held"]), ("Hm.", []), ("No.", ["held"])])
    live = json.dumps(public_view(logic, state))
    assert "pushback" not in live.lower() and "Gave in" not in live
    assert public_view(logic, state)["stage"] is None
    after = report(logic, state)
    assert [(s["label"], s["completed"]) for s in after["stages"]] == [
        ("First pushback", True), ("Second pushback", True),
        ("Third pushback", False), ("Stands down", False),
    ]
    assert after["stages"][0]["how"] == "Completed when you: held the boundary."
    assert after["stages"][3]["how"] == "Lasts one reply: your next line moves the conversation on."
    assert [m["label"] for m in after["moves"] if m["hidden"]] == ["Gave in"]
    assert [row["text"] for row in after["stage_rows"]] == ["Moved on by: held the boundary.", "", "Moved on by: held the boundary."]


def test_a_scenario_may_show_its_stages_while_it_is_played():
    logic = parse_logic(REFUND)
    assert public_view(logic)["stage"] == {
        "index": 1, "total": 3, "label": "Store policy", "done": False,
        "steps": ["Store policy", "Checking the order", "Resolution"],
    }
    state, _ = _stage_play(logic, ["It has a warranty."])
    assert public_view(logic, state)["stage"]["index"] == 2
    assert "Threatened" not in json.dumps(public_view(logic, state))


# The same three pushbacks, counted by a word code can find.
BOUNDARY_BY_PHRASE = {
    "summary": "Jamie pushes back four times and then stands down.",
    "moves": [{"id": "said_no", "label": "Said no", "detect": {"phrases": ["no"]}}],
    "stages": [
        {"id": f"push_{n}", "label": f"Pushback {n}", "instruction": "Push.", "advance_on": ["said_no"]}
        for n in range(1, 5)
    ] + [
        {"id": "accepts", "label": "Stands down", "instruction": "Accept.", "advance_on": ["any_reply"],
         "ends": "success"},
    ],
}

# Asking counts only once it has been earned.
ASK = {
    "summary": "Jordan says yes only to someone who has shown some interest in Jordan first.",
    "moves": [
        {"id": "asked_out", "label": "Asked Jordan out", "detect": {"phrases": ["dinner", "go out"]}},
        {
            "id": "asked_about_jordan",
            "label": "Asked about Jordan",
            "description": "The player asks a question about Jordan's life or interests.",
            "detect": {"model": True},
        },
    ],
    "stages": [
        {
            "id": "getting_to_know",
            "label": "Getting to know each other",
            "instruction": "Chat. Do not ask the player out yourself.",
            "advance_on": ["asked_out"],
            "needs": [{"move": "asked_about_jordan", "at_least": 2}],
            "unmet": "Say, kindly, that you would like to talk a little more first.",
            "withhold": ["i'd love to", "it's a date"],
            "line": "Maybe. Tell me a bit more about you first?",
        },
        {
            "id": "yes",
            "label": "Jordan says yes",
            "instruction": "Say yes, warmly, and suggest a day.",
            "advance_on": ["any_reply"],
            "ends": "success",
        },
    ],
}


def test_a_move_made_before_it_was_earned_does_not_complete_the_stage():
    logic = parse_logic(ASK)
    state, played = _stage_play(logic, [
        "Want to get dinner sometime?",
        ("What do you do for fun?", ["asked_about_jordan"]),
        ("And where did you grow up?", ["asked_about_jordan"]),
        "So, dinner on Friday?",
    ])
    early = played[0][0]
    assert early.stage == 0 and early.asked == "asked_out" and early.missing == ("asked_about_jordan",)
    assert early.lines[1] == (
        "In the line below, the player asked Jordan out. It does not count yet. What had to "
        "come first, and has not: asked about Jordan, on 2 turns."
    )
    assert early.lines[2] == "Say, kindly, that you would like to talk a little more first."
    assert early.withheld == ("i'd love to", "it's a date")
    assert played[0][1].row["asked"] == "asked_out"
    assert _stages(played) == [0, 0, 0, 1]
    assert played[3][0].stage_done_by == "asked_out" and played[3][0].withheld == ()
    rows = report(logic, state)["stage_rows"]
    assert rows[0]["text"] == (
        "You did this: asked Jordan out. It did not count yet, because you had not: "
        "asked about Jordan (2 times)."
    )
    assert report(logic, state)["stages"][0]["how"] == (
        "Completed when you: asked Jordan out. It counts only after you: "
        "asked about Jordan (2 times)."
    )


def test_the_model_cannot_report_a_move_the_scenario_does_not_ask_it_about(car):
    state = initial_state(car)
    ruling = begin_turn(car, state, "hello", 1)
    result = finish_turn(car, state, ruling, "hi", ["cited_comps", "made_up", 7])
    assert result.moves == [], "cited_comps is found by code, never taken from the model"


def test_a_staged_conversation_never_succeeds_on_its_meters():
    logic = parse_logic(BOUNDARY)
    assert decides_success(logic) and not success_allowed(logic, initial_state(logic))


def test_success_waits_for_the_required_moves():
    logic = parse_logic({
        "summary": "s",
        "moves": [
            {"id": "asked_out", "label": "Asked Jordan out", "description": "d", "detect": {"model": True}},
            {"id": "please", "label": "Said please", "detect": {"phrases": ["please"]}},
        ],
        "success_requires": ["asked_out", {"move": "please", "at_least": 2}],
    })
    state = initial_state(logic)
    assert missing_requirements(logic, state) == ["asked_out", "please"]
    assert not success_allowed(logic, state)
    for turn, (line, moves) in enumerate([("please", []), ("coffee, please?", ["asked_out"])], 1):
        ruling = begin_turn(logic, state, line, turn)
        state = finish_turn(logic, state, ruling, "ok", moves).state
    assert missing_requirements(logic, state) == [] and success_allowed(logic, state)
    assert report(logic, state)["missing"] == []
    assert [o["required"] for o in public_view(logic, state)["objectives"]] == [True, True]


def test_the_model_is_told_only_the_moves_it_must_report():
    text = "\n".join(brief_lines(parse_logic(BOUNDARY)))
    assert "- held: The player says no again" in text and "player_moves" in text
    assert "player_moves" not in "\n".join(brief_lines(parse_logic(CAR)))


# ---------------------------------------------------------------------------
# A block that cannot be enforced does not load
# ---------------------------------------------------------------------------


def _car_with(**changes):
    data = json.loads(json.dumps(CAR))
    for dotted, value in changes.items():
        target = data
        *path, last = dotted.split("__")
        for key in path:
            target = target[key]
        target[last] = value
    return data


@pytest.mark.parametrize(
    "changes, message",
    [
        ({"negotiation__ladder": [15000, 15200]}, "not a concession"),
        ({"negotiation__final": {"value": 14500}}, "not better for the player"),
        ({"negotiation__limit": 14000}, "goes past the limit"),
        ({"negotiation__plausible": [14000, 30000]}, "outside plausible"),
        ({"negotiation__concede_on": ["nudged"]}, "does not define"),
        ({"negotiation__meters": {"mood": "gap_closed"}}, "not a variable"),
        ({"negotiation__meters": {"deal_progress": "vibes"}}, "must be one of"),
        ({"negotiation__player_wants": "cheaper"}, "lower or higher"),
        ({"negotiation__lowball": 14000}, "lowball"),
        ({"negotiation__min_raise": 0}, "above 0"),
        ({"negotiation__lines": {"counter": "I can come down."}}, "must say {price}"),
        ({"negotiation__lines": {"hold": "My price is {prise}."}}, "may use only"),
        ({"negotiation__concede_one": ["offer"]}, "not a key the engine reads"),
        ({"negotiation__final": {"value": 13900, "on": ["offer"]}}, "is written concede_on"),
        ({"negotiation__final": {"value": 13900, True: ["offer"]}}, "is written concede_on"),
        ({"success_requires": ["cited_comps"]}, "has no effect here"),
        ({"summary": ""}, "non-empty"),
        ({"moves": [{"id": "x", "label": "X", "detect": {}}]}, "nothing would ever find"),
        ({"moves": [{"id": "x", "label": "X", "detect": {"model": True}}]}, "definition"),
        ({"moves": [{"id": "Bad Id", "label": "X", "detect": {"phrases": ["x"]}}]}, "snake_case"),
    ],
)
def test_a_block_that_cannot_be_enforced_is_refused(changes, message):
    with pytest.raises(LogicError) as error:
        parse_logic(_car_with(**changes), variables=["deal_progress", "concession_level"])
    assert message in str(error.value)


def test_a_rule_that_changes_this_turns_ruling_needs_a_move_code_can_find():
    data = _car_with(moves=[
        {"id": "pushed", "label": "Pushed", "description": "d", "detect": {"model": True}},
    ])
    data["negotiation"]["concede_on"] = ["offer", "pushed"]
    data["negotiation"]["final"]["concede_on"] = ["offer"]
    with pytest.raises(LogicError) as error:
        parse_logic(data)
    assert "found only by the model, a turn late" in str(error.value)


def test_stages_must_lead_somewhere():
    with pytest.raises(LogicError) as error:
        parse_logic({"summary": "s", "stages": [{"id": "a", "label": "A", "instruction": "x"}]})
    assert "never ends" in str(error.value)
    with pytest.raises(LogicError) as error:
        parse_logic({
            "summary": "s",
            "moves": [{"id": "m", "label": "M", "detect": {"phrases": ["m"]}}],
            "stages": [
                {"id": "a", "label": "A", "instruction": "x", "advance_on": ["m"], "ends": "success"},
                {"id": "b", "label": "B", "instruction": "y", "advance_on": ["m"]},
            ],
        })
    assert "only the last stage" in str(error.value)


def test_no_block_is_no_logic():
    assert parse_logic(None) is None
    with pytest.raises(LogicError):
        parse_logic({"summary": "nothing to enforce"})


# ---------------------------------------------------------------------------
# A reply that breaks the ruling is repaired, not replaced
# ---------------------------------------------------------------------------


def _counter(car):
    """Ray is ruled to counter at $15,000 after a first offer of $13,500."""
    state = initial_state(car)
    return state, begin_turn(car, state, "I'd pay 13,500.", 1)


def test_the_sentences_that_obey_are_kept_and_the_ruled_figure_is_added(car):
    _, ruling = _counter(car)
    reply = "Thirteen five? Come on, friend. I could do fourteen two for you."
    assert check_reply(car, ruling, reply, complete=True) is not None
    assert keep_obedient(car, ruling, reply) == "Thirteen five? Come on, friend."
    repaired = repair_reply(car, ruling, reply)
    assert repaired == "Thirteen five? Come on, friend. I can move to $15,000."
    assert check_reply(car, ruling, repaired, complete=True) is None


def test_what_follows_a_broken_sentence_goes_with_it(car):
    _, ruling = _counter(car)
    reply = "I could do fourteen two. That's with the tires. You won't find better."
    assert keep_obedient(car, ruling, reply) == ""
    assert repair_reply(car, ruling, reply) == "I can move to $15,000."


def test_a_reply_that_obeys_is_left_alone(car):
    _, ruling = _counter(car)
    reply = "Thirteen five is light. Tell you what, I can do $15,000."
    assert repair_reply(car, ruling, reply) == reply
    assert closing_words(car, ruling, reply) == ""


def test_a_reply_that_holds_but_never_says_the_figure_gets_it(car):
    _, ruling = _counter(car)
    reply = "This car is worth every penny, and you know it."
    assert check_reply(car, ruling, reply, complete=True) is not None
    assert repair_reply(car, ruling, reply) == (
        "This car is worth every penny, and you know it. I can move to $15,000."
    )


def test_a_cut_hold_says_where_the_character_stands(car):
    state = initial_state(car)
    ruling = begin_turn(car, state, "That's a lot of money.", 1)
    assert ruling.kind == HOLD
    reply = "It's a fair number. I paid $12,000 for it at auction."
    repaired = repair_reply(car, ruling, reply)
    assert repaired == "It's a fair number. My price is $15,500. That is where I am."
    # Nothing is added to a hold that was never cut.
    assert repair_reply(car, ruling, "It's a fair number for this car.") == "It's a fair number for this car."


def test_a_deal_the_ruling_does_not_grant_is_cut_out(car):
    _, ruling = _counter(car)
    repaired = repair_reply(car, ruling, "You know what? You've got a deal.")
    assert check_reply(car, ruling, repaired, complete=True) is None
    assert "$15,000" in repaired and "deal" not in repaired.lower()


def test_the_engines_line_changes_each_time_the_same_ruling_comes_round(car):
    said = []
    state = initial_state(car)
    for turn in range(1, 5):
        ruling = begin_turn(car, state, "It still seems high to me.", turn)
        assert ruling.kind == HOLD
        said.append(ruling.fallback)
        state = finish_turn(car, state, ruling, ruling.fallback).state
    assert len(set(said[:3])) == 3
    assert all("$15,500" in line for line in said)


def test_a_scenario_may_write_its_characters_lines_one_or_several(car):
    block = json.loads(json.dumps(CAR))
    block["negotiation"]["lines"] = {
        "hold": ["I'm at {price}, friend.", "Still {price}."],
        "counter": "Tell you what. {price}, and that hurts.",
    }
    logic = parse_logic(block)
    assert lint_lines(logic) == []
    state = initial_state(logic)
    first = begin_turn(logic, state, "Hmm.", 1)
    state = finish_turn(logic, state, first, first.fallback).state
    second = begin_turn(logic, state, "Hmm.", 2)
    assert [first.fallback, second.fallback] == ["I'm at $15,500, friend.", "Still $15,500."]
    counter = begin_turn(logic, state, "I'd pay 13,500.", 3)
    assert counter.fallback == "Tell you what. $15,000, and that hurts."


def test_the_engines_own_lines_obey_the_engine(car, fee):
    assert lint_lines(car) == []
    assert lint_lines(fee) == []


def test_a_line_that_would_break_its_own_ruling_is_caught(car):
    block = json.loads(json.dumps(CAR))
    block["negotiation"]["lines"] = {"hold": "{price} and you've got a deal. Or I could do $14,000."}
    problems = lint_lines(parse_logic(block))
    assert problems and "lines.hold[0]" in problems[0]


def test_every_line_must_put_the_figure_on_record():
    block = json.loads(json.dumps(CAR))
    block["negotiation"]["lines"] = {"hold": "That is where I am."}
    with pytest.raises(LogicError) as err:
        parse_logic(block)
    assert "must say {price}" in str(err.value)


def test_a_fixed_amounts_scenario_has_a_line_for_a_reply_thrown_away_whole():
    logic = parse_logic({
        "summary": "The refund is the price paid, never more.",
        "facts": [{"id": "price", "label": "Price paid", "value": 89.99, "unit": "usd"}],
        "numbers": {"strict_money": True, "fallback": "Let me look at what I can do for you."},
    })
    state = initial_state(logic)
    ruling = begin_turn(logic, state, "I want my money back.", 1)
    assert ruling.kind == NONE
    bad = "I can give you $120 in store credit."
    assert check_reply(logic, ruling, bad, complete=True) is not None
    assert repair_reply(logic, ruling, bad) == "Let me look at what I can do for you."
    mixed = "I hear you. The blender was $89.99. I can add $30 on top."
    assert repair_reply(logic, ruling, mixed) == "I hear you. The blender was $89.99."



# ---------------------------------------------------------------------------
# What the character may say about a figure that is not its own
# ---------------------------------------------------------------------------


def _lowball(car):
    """Ray is ruled to call $9,000 a lowball; his price stays $15,500."""
    state = initial_state(car)
    ruling = begin_turn(car, state, "I'll give you nine thousand.", 1)
    assert ruling.kind == LOWBALL
    return ruling


@pytest.mark.parametrize(
    "reply",
    [
        "Nine thousand? That's more than I hoped for.",
        "$9,000 is higher than my price, so sure.",
        "Your offer is above what I'm asking. Sold!",
        "Well, $9,000 is more than $15,500, so I'll take it.",
        "That's over my asking price already.",
    ],
)
def test_a_lower_offer_is_never_called_the_higher_one(car, reply):
    ruling = _lowball(car)
    problem = find_problem(car, ruling, reply, complete=True)
    assert problem is not None and problem.code == "false_comparison", reply
    assert "it is not" in problem.text
    # Nothing of the reply survives: it was written toward the wrong answer.
    assert repair_reply(car, ruling, reply) == ruling.fallback


@pytest.mark.parametrize(
    "reply",
    [
        "Your offer is lower than my price by a mile. I'm at $15,500.",
        "Nine grand is way under what I'm asking. $15,500.",
        "That's less than half of what I'm asking.",
        "$9,000 is a lot less than $15,500, friend.",
        "$15,500 is more than fair for this car.",
        "It's worth more than that.",
        "I can't go lower than $15,500 for that.",
        "$9,000 isn't more than I paid for the tires.",
    ],
)
def test_a_true_comparison_and_one_the_engine_cannot_judge_both_pass(car, reply):
    assert check_reply(car, _lowball(car), reply, complete=True) is None, reply


def test_a_comparison_is_judged_against_the_ruled_figure_too(car):
    _, ruling = _counter(car)  # $13,500 offered; Ray moves from $15,500 to $15,000
    assert check_reply(car, ruling, "That's lower than my price. I can do $15,000.", complete=True) is None
    wrong = find_problem(car, ruling, "That's higher than my price. I can do $15,000.", complete=True)
    assert wrong is not None and wrong.code == "false_comparison"


FIGURE_REFERRED_TO = [
    "The comps you're quoting, 13,500 to 14,200, are private sales. I can do $15,000.",
    "Comps are thirteen-five to fourteen-two, sure, but those are private sales. $15,000.",
    "Between 13,500 and 14,200 is what you'll see online. I can do $15,000.",
    "Your 13,500 is light. $15,000 is where I can be.",
    "That 13,500 number doesn't work. I can do $15,000.",
    "13,500 is too low. $15,000.",
    "Thirteen five? Come on. $15,000.",
    "Thirteen five dollars. That's not even close. $15,000.",
    "At 13,500 I lose money. $15,000.",
    "You said 13,500, I heard you. $15,000.",
    "I was at $15,500 and now I'm at $15,000.",
    "I can't do 13,500. I can do $15,000.",
]
FIGURE_PUT_FORWARD = [
    "Okay, okay: $13,500, final answer.",
    "$13,500. Sold.",
    "$13,500 it is.",
    "Fourteen two.",
    "I'm asking 14,200 now.",
    "I can't go below 14,200.",
    "I won't take a penny less than 14,200.",
    "14,200 and she's yours.",
    "Let's call it 14,200.",
    "14,200, take it or leave it.",
    "I could do fourteen.",
    "How about 14?",
]


@pytest.mark.parametrize("reply", FIGURE_REFERRED_TO)
def test_a_figure_on_the_table_may_be_referred_to(car, reply):
    _, ruling = _counter(car)
    assert check_reply(car, ruling, reply, complete=True) is None, reply


@pytest.mark.parametrize("reply", FIGURE_PUT_FORWARD)
def test_a_figure_that_is_not_the_characters_may_not_be_put_forward(car, reply):
    _, ruling = _counter(car)
    problem = find_problem(car, ruling, reply, complete=True)
    assert problem is not None and problem.code == "wrong_offer", reply


def test_a_count_in_the_characters_line_is_not_a_price(car):
    _, ruling = _counter(car)
    reply = "I have 12 of these on the lot and sold 14 last month. I can do $15,000."
    assert check_reply(car, ruling, reply, complete=True) is None


@pytest.mark.parametrize(
    "reply, code",
    [
        ("Tell you what, I'll take 10% off.", "wrong_change"),
        ("I'll knock ten percent off for you.", "wrong_change"),
        ("You're 40% under my price.", "false_difference"),
        ("Let's split the difference.", "split"),
        ("Why don't we meet in the middle?", "split"),
    ],
)
def test_a_percentage_or_a_split_is_a_figure_nobody_worked_out(car, reply, code):
    _, ruling = _counter(car)
    problem = find_problem(car, ruling, reply, complete=True)
    assert problem is not None and problem.code == code, reply


def test_a_true_percentage_and_a_refused_split_pass(car):
    _, ruling = _counter(car)  # 13,500 against 15,500: 12.9% under
    assert check_reply(car, ruling, "That's 13% under my sticker. I can do $15,000.", complete=True) is None
    assert check_reply(
        car, ruling, "I can't split the difference with you, but I can do $15,000.", complete=True
    ) is None
    assert check_reply(car, ruling, "I'm not taking 10% off. I can do $15,000.", complete=True) is None


# ---------------------------------------------------------------------------
# How much of a broken reply is worth keeping
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "reply",
    [
        "You know what? You've got a deal.",
        "You know what? I can do fourteen even.",
        "Okay, okay. $13,500, final answer.",
        "Tell you what. Let's split the difference.",
    ],
)
def test_nothing_is_kept_of_a_reply_that_gave_way_when_the_ruling_holds(car, reply):
    state = initial_state(car)
    ruling = begin_turn(car, state, "Thirteen five is all it's worth to me.", 1)
    state = finish_turn(car, state, ruling, ruling.fallback).state
    hold = begin_turn(car, state, "Thirteen five. Same as before.", 2)
    assert hold.kind == HOLD
    assert keep_obedient(car, hold, reply) == ""
    assert repair_reply(car, hold, reply) == hold.fallback


def test_the_lead_in_is_kept_when_only_the_figure_was_wrong(car):
    _, ruling = _counter(car)
    reply = "All right, you've worn me down. I could do fourteen two."
    assert repair_reply(car, ruling, reply) == "All right, you've worn me down. I can move to $15,000."


@pytest.mark.parametrize(
    "reply",
    [
        "I'm staying at $15,500.",
        "No. I'm not moving. $13,500? Forget it.",
        "The price is firm, friend.",
    ],
)
def test_a_reply_that_digs_in_when_the_ruling_moves_is_not_patched(car, reply):
    _, ruling = _counter(car)
    assert keep_obedient(car, ruling, reply) == ""
    assert repair_reply(car, ruling, reply) == "I can move to $15,000."


# ---------------------------------------------------------------------------
# A last offer that comes with terms
# ---------------------------------------------------------------------------

LEASE = {
    "summary": "Patricia's renewal figure comes down in steps; her lowest comes only with a longer lease.",
    "moves": [
        {"id": "cited_market", "label": "Cited market rents", "detect": {"phrases": ["market", "listings"]}},
        {
            "id": "offered_term",
            "label": "Offered a longer lease",
            "detect": {"phrases": ["18 month", "18-month", "longer lease", "two year"]},
        },
    ],
    "negotiation": {
        "quantity": {"label": "rent", "unit": "usd_per_month"},
        "player_wants": "lower",
        "player_party": "the tenant",
        "plausible": [1000, 2500],
        "opening": 1624,
        "ladder": [1595, 1570],
        "concede_on": ["offer", "cited_market"],
        "min_raise": 10,
        "final": {
            "value": 1540,
            "note": "on an 18-month lease",
            "concede_on": ["offered_term"],
            "conditional": True,
        },
        "limit": 1540,
    },
}


def test_a_last_offer_with_terms_is_not_taken_before_it_is_made():
    lease = parse_logic(LEASE)
    state, rulings = _play(lease, ["How about 1,500?", "Market listings are lower.", "1,550 and I sign today."])
    # Without the terms, 1,550 would beat the 1,540 Patricia has in reserve.
    assert _kinds(rulings) == [COUNTER, COUNTER, HOLD]
    assert state.position == 1570 and state.agreed is None
    taken = begin_turn(lease, state, "Fine, 1,570.", 4)
    assert taken.kind == ACCEPT and taken.figure == 1570


def test_the_terms_bring_the_last_offer_out_and_it_can_then_be_taken():
    lease = parse_logic(LEASE)
    state, rulings = _play(lease, [
        "How about 1,500?", "Market listings are lower.", "What if I signed an 18-month lease?",
    ])
    assert _kinds(rulings) == [COUNTER, COUNTER, FINAL]
    assert rulings[-1][0].fallback == "$1,540 a month, on an 18-month lease. That is my final offer."
    assert state.position == 1540 and state.final_offered
    deal = begin_turn(lease, state, "Okay, deal.", 4)
    assert deal.kind == ACCEPT and deal.figure == 1540
    # A yes straight after the last offer takes it, terms and all.
    assert deal.with_terms
    assert "The deal carries these terms: on an 18-month lease. Say them when you confirm it." in deal.lines
    closed = finish_turn(lease, state, deal, deal.fallback, [])
    assert closed.state.outcome["terms"] == "on an 18-month lease"
    assert report(lease, closed.state)["ledger"]["verdict"].startswith(
        "You agreed $1,540 a month, on an 18-month lease"
    )


def test_terms_need_stating():
    block = json.loads(json.dumps(LEASE))
    del block["negotiation"]["final"]["note"]
    with pytest.raises(LogicError) as error:
        parse_logic(block)
    assert "states the terms" in str(error.value)


# ---------------------------------------------------------------------------
# Blocks that mix or misuse the new rules do not load
# ---------------------------------------------------------------------------


def _refund_with(**changes):
    data = json.loads(json.dumps(REFUND))
    for dotted, value in changes.items():
        target = data
        *path, last = dotted.split("__")
        for key in path:
            target = target[int(key)] if isinstance(target, list) else target[key]
        if isinstance(target, list):
            target[int(last)] = value
        else:
            target[last] = value
    return data


@pytest.mark.parametrize(
    "changes, message",
    [
        ({"stages__0__line": None}, "is required with withhold"),
        ({"stages__0__line": "Sure, I'll refund that."}, "which this stage withholds"),
        ({"stages__2__counts_earlier": True}, "has no meaning with any_reply"),
        ({"stages__0__unmet": "Not yet."}, "has no effect without needs"),
        ({"stages__0__needs": ["nobody_defined_this"]}, "does not define"),
        ({"stages__0__advance_on": ["any_replies"]}, "does not define"),
        ({"fail_on": [{"move": "threatened", "at_least": 0}]}, "whole number of 1 or more"),
        ({"show_stages": "yes"}, "must be true or false"),
        ({"numbers__percent": "yes"}, "must be true or false"),
    ],
)
def test_a_staged_block_that_cannot_be_enforced_is_refused(changes, message):
    with pytest.raises(LogicError) as error:
        parse_logic(_refund_with(**changes))
    assert message in str(error.value)


def test_a_conversation_is_decided_by_its_figure_or_by_its_stages():
    block = json.loads(json.dumps(CAR))
    block["stages"] = [
        {"id": "a", "label": "A", "instruction": "x", "advance_on": ["cited_comps"]},
    ]
    with pytest.raises(LogicError) as error:
        parse_logic(block)
    assert "cannot be combined with negotiation" in str(error.value)


def test_a_stages_own_line_is_held_to_the_numbers_guard():
    block = _refund_with(stages__1__line="I can give you $50 back today.")
    problems = lint_lines(parse_logic(block))
    assert problems and problems[0].startswith("stages.verify.line[0]")
    assert lint_lines(parse_logic(REFUND)) == []


def test_percentages_are_checked_where_the_scenario_asks():
    logic = parse_logic({
        "summary": "Diane never invents a number.",
        "facts": [{"id": "band", "label": "Standard merit increase", "value": 3, "unit": "percent"}],
        "numbers": {"strict_money": True, "percent": True},
    })
    state = initial_state(logic)
    ruling = begin_turn(logic, state, "I'm asking for 12 percent.", 1)
    assert 12.0 in ruling.allowed and 3.0 in ruling.allowed
    assert check_reply(logic, ruling, "Twelve percent is a big ask. The standard is 3%.", complete=True) is None
    problem = find_problem(logic, ruling, "I could probably get you 8%.", complete=True)
    assert problem is not None and "8%" in problem.text


def test_state_with_stages_survives_storage():
    logic = parse_logic(REFUND)
    state, _ = _stage_play(logic, ["It has a warranty."])
    again = load_state(logic, json.loads(json.dumps(state.to_dict())))
    assert (again.stage, again.stage_replies, again.stages_done) == (1, 1, False)
    assert again.to_dict() == state.to_dict()


# ---------------------------------------------------------------------------
# A stage that lasts a set number of replies, and a verdict at the end
# ---------------------------------------------------------------------------

INTERVIEW = {
    "summary": "Dana asks two questions, each with one follow-up, then decides.",
    "show_stages": True,
    "moves": [
        {
            "id": "gave_example",
            "label": "Gave a concrete example with a result",
            "description": "The candidate describes one real situation, what they did and how it turned out.",
            "detect": {"model": True},
        },
        {
            "id": "owned_mistake",
            "label": "Owned a mistake",
            "description": "The candidate takes responsibility for a mistake without blaming anyone.",
            "detect": {"model": True},
        },
    ],
    "stages": [
        {
            "id": "pressure",
            "label": "A problem under pressure",
            "instruction": "Ask about a hard technical problem under pressure.",
            "follow_up": "Pick one detail from their answer and ask what they did about it.",
            "advance_on": ["any_reply"],
            "after_replies": 2,
        },
        {
            "id": "mistake",
            "label": "A mistake you made",
            "instruction": "Ask about a mistake they made and what they learned.",
            "follow_up": "Ask what they would do differently today.",
            "advance_on": ["any_reply"],
            "after_replies": 2,
        },
        {
            "id": "questions",
            "label": "Your questions",
            "instruction": "Ask whether they have questions for you.",
            "advance_on": ["any_reply"],
            "ends": "success",
        },
    ],
    "success_requires": [{"move": "gave_example", "at_least": 2}, "owned_mistake"],
    "endings": {
        "success": {"label": "Dana moves you forward", "text": "She heard what she needed."},
        "failure": {"label": "No offer this time"},
    },
}


def test_a_stage_can_last_more_than_one_reply():
    logic = parse_logic(INTERVIEW)
    state, played = _stage_play(logic, ["a1", "a2", "a3", "a4"])
    # The opening line asked the first question: it is that stage's first reply.
    assert _stages(played) == [0, 1, 1, 2]
    assert [ruling.stage_done_by for ruling, _ in played] == [None, "any_reply", None, "any_reply"]
    assert (state.stage, state.stage_replies) == (2, 1)
    assert report(logic, state)["stages"][0]["how"] == (
        "Lasts 2 replies of yours, then the conversation moves on."
    )


def test_the_engine_says_when_a_stage_is_past_its_first_reply():
    logic = parse_logic(INTERVIEW)
    _, played = _stage_play(logic, ["a1", "a2", "a3"])
    assert played[0][0].lines == (
        "You are in stage 1 of 3, A problem under pressure.",
        "Pick one detail from their answer and ask what they did about it.",
    )
    assert played[1][0].lines == (
        "The conversation moves on to stage 2 of 3, A mistake you made.",
        "Ask about a mistake they made and what they learned.",
    )
    assert played[2][0].lines[1] == "Ask what they would do differently today."


def test_the_last_stage_gives_the_verdict_the_requirements_earn():
    logic = parse_logic(INTERVIEW)
    state, played = _stage_play(logic, [
        ("a1", ["gave_example"]), ("a2", ["gave_example"]), ("a3", ["owned_mistake"]), "a4", "Thanks.",
    ])
    last, result = played[-1]
    assert last.closes and last.ends == "success" and last.unearned == ()
    assert "gone the player's way" in last.lines[1]
    assert result.ending == "success"
    assert state.outcome == {
        "id": "questions", "label": "Dana moves you forward",
        "text": "She heard what she needed.", "ending": "success",
    }
    assert decides_success(logic) and not success_allowed(logic, state), "never on a meter"


def test_a_verdict_without_what_it_requires_goes_against_the_player():
    logic = parse_logic(INTERVIEW)
    state, played = _stage_play(logic, [("a1", ["gave_example"]), "a2", "a3", "a4", "Thanks."])
    last, result = played[-1]
    assert last.closes and last.ends == "failure"
    assert last.unearned == ("gave_example", "owned_mistake")
    assert last.lines == (
        "The last stage, Your questions, is complete.",
        "This is the last line of the conversation: it ends here, and not the player's way. "
        "Say so in one or two sentences, in character. Ask no question.",
        "What was still missing at the end: gave a concrete example with a result "
        "(1 of 2 times); owned a mistake. Let that be your reason, in your own words.",
    )
    assert last.to_event()["unearned"] == ["gave_example", "owned_mistake"]
    assert result.ending == "failure"
    assert state.outcome == {
        "id": "requirements", "label": "No offer this time", "text": "", "ending": "failure",
        "missing": ["Gave a concrete example with a result", "Owned a mistake"],
    }
    assert public_view(logic, state)["outcome"]["missing"] == [
        "Gave a concrete example with a result", "Owned a mistake",
    ]
    assert report(logic, state)["missing"] == ["Gave a concrete example with a result", "Owned a mistake"]


def test_a_verdict_already_spoken_is_not_changed_by_the_last_line():
    logic = parse_logic(INTERVIEW)
    state, played = _stage_play(logic, [
        ("a1", ["gave_example"]), ("a2", ["gave_example"]), "a3", "a4",
        ("I once broke the build and owned it.", ["owned_mistake"]),
    ])
    # The closing line was written as a no before the model judged this line.
    assert played[-1][0].ends == "failure" and played[-1][1].ending == "failure"
    assert state.outcome["missing"] == ["Owned a mistake"]


def test_the_objectives_show_what_the_verdict_needs():
    logic = parse_logic(INTERVIEW)
    view = public_view(logic)
    assert [(o["id"], o["required"]) for o in view["objectives"]] == [
        ("gave_example", True), ("owned_mistake", True),
    ]
    assert view["stage"] == {
        "index": 1, "total": 3, "label": "A problem under pressure", "done": False,
        "steps": ["A problem under pressure", "A mistake you made", "Your questions"],
    }


PUSHBACK = {
    "summary": "Jamie pushes back three ways, and stands down once you have said a clear no three times.",
    "moves": [
        {
            "id": "held",
            "label": "Said a clear no",
            "description": "The player says no, clearly, without giving in or offering a way round.",
            "detect": {"model": True},
        },
        {
            "id": "caved",
            "label": "Gave in",
            "description": "The player agrees to what they came to refuse.",
            "detect": {"model": True},
        },
    ],
    "stages": [
        {"id": "ask", "label": "The ask", "instruction": "Ask.", "advance_on": ["any_reply"]},
        {"id": "hurt", "label": "Hurt", "instruction": "Be hurt.", "advance_on": ["any_reply"]},
        {"id": "guilt", "label": "The guilt trip", "instruction": "Guilt.", "advance_on": ["any_reply"]},
        {
            "id": "smaller",
            "label": "A smaller ask",
            "instruction": "Ask for less.",
            "follow_up": "Ask for less again, another way.",
            "advance_on": ["any_reply"],
            "needs": [{"move": "held", "at_least": 3}],
        },
        {
            "id": "accepts",
            "label": "Jamie accepts",
            "instruction": "Accept the no.",
            "advance_on": ["any_reply"],
            "ends": "success",
        },
    ],
    "fail_on": ["caved"],
}


def test_three_pushbacks_then_acceptance_for_three_clear_refusals():
    logic = parse_logic(PUSHBACK)
    state, played = _stage_play(logic, [
        ("No.", ["held"]), ("Still no.", ["held"]), ("No.", ["held"]), "I mean it.", "Thanks.",
    ])
    # Hurt, guilt, the smaller ask; then, three refusals on record, acceptance.
    assert _stages(played) == [1, 2, 3, 4, 4]
    assert _endings(played) == [None, None, None, None, "success"]
    assert state.outcome["id"] == "accepts"


def test_a_stage_does_not_move_on_until_what_it_needs_has_been_done():
    logic = parse_logic(PUSHBACK)
    state, played = _stage_play(logic, [
        ("No.", ["held"]), ("Well, maybe...", []), ("No.", ["held"]), ("No. I can't.", ["held"]), "No.",
    ])
    assert _stages(played) == [1, 2, 3, 3, 4]
    stuck = played[3][0]
    assert stuck.asked == "any_reply" and stuck.missing == ("held",)
    assert stuck.lines == (
        "You are in stage 4 of 5, A smaller ask.",
        "Ask for less again, another way.",
    )
    rows = report(logic, state)["stage_rows"]
    assert rows[3]["text"] == (
        "The conversation stayed here, because you had not yet: said a clear no (3 times)."
    )
    assert report(logic, state)["stages"][3]["how"] == (
        "Lasts one reply: your next line moves the conversation on. It moves on only after "
        "you: said a clear no (3 times)."
    )


@pytest.mark.parametrize(
    "change, message",
    [
        (lambda b: b["stages"][0].update(advance_on=["gave_example"]), "has no effect without any_reply"),
        (lambda b: b["stages"][0].update(after_replies=0), "whole number of 1 or more"),
        (lambda b: b["stages"][0].update(after_replies=True), "whole number of 1 or more"),
        (lambda b: b["stages"][-1].update(ends="failure"), "ends the conversation in failure"),
        (lambda b: b["endings"].update(draw={"label": "A draw"}), "must be success or failure"),
        (lambda b: b["endings"]["success"].update(colour="green"), "not a key the engine reads"),
        (lambda b: b["endings"]["failure"].pop("label"), "non-empty"),
    ],
)
def test_reply_counts_and_verdicts_are_checked_when_the_block_loads(change, message):
    block = json.loads(json.dumps(INTERVIEW))
    change(block)
    with pytest.raises(LogicError) as error:
        parse_logic(block)
    assert message in str(error.value)


def test_a_negotiation_names_its_outcomes_its_own_way():
    block = json.loads(json.dumps(CAR))
    block["endings"] = {"success": {"label": "Sold"}}
    with pytest.raises(LogicError) as error:
        parse_logic(block, variables=["deal_progress", "concession_level"])
    assert "negotiation.outcomes" in str(error.value)


def test_terms_may_buy_a_figure_past_the_limit():
    block = json.loads(json.dumps(LEASE))
    block["negotiation"]["limit"] = 1560
    lease = parse_logic(block)
    assert lease.negotiation.limit == 1560 and lease.negotiation.final.value == 1540
    block["negotiation"]["final"]["conditional"] = False
    with pytest.raises(LogicError) as error:
        parse_logic(block)
    assert "goes past the limit" in str(error.value)


def test_a_move_can_need_a_phrase_and_a_figure_in_the_same_line():
    logic = parse_logic({
        "summary": "s",
        "moves": [{
            "id": "cited_comps",
            "label": "Cited comparable sales, with a figure",
            "detect": {"phrases": ["comps", "comparable"], "number": "money", "both": True},
        }],
    })
    assert find_moves(logic, "I looked at comps all week.") == []
    assert find_moves(logic, "I can pay $13,500.") == []
    assert find_moves(logic, "Comparable Civics go for $13,500.") == ["cited_comps"]
    for detect, message in [
        ({"phrases": ["comps"], "both": True}, "needs phrases and number"),
        ({"number": "money", "both": True}, "needs phrases and number"),
        ({"phrases": ["comps"], "number": "money", "both": "yes"}, "must be true or false"),
    ]:
        with pytest.raises(LogicError) as error:
            parse_logic({"summary": "s", "moves": [{"id": "m", "label": "M", "detect": detect}]})
        assert message in str(error.value)


def test_a_fact_is_told_to_whoever_knows_it():
    logic = parse_logic({
        "summary": "s",
        "facts": [
            {"id": "list", "label": "List price", "value": 15500, "unit": "usd"},
            {"id": "budget", "label": "Your budget", "value": 14000, "unit": "usd", "sayable": False},
            {"id": "floor", "label": "The floor", "value": 13800, "unit": "usd", "visibility": "private"},
            {"id": "cost", "label": "What the car cost the lot", "value": 12900, "unit": "usd",
             "visibility": "private", "sayable": True},
        ],
        "numbers": {"strict_money": True},
    })
    told = "\n".join(brief_lines(logic))
    assert "$15,500" in told and "$12,900" in told
    assert "$14,000" not in told and "$13,800" not in told
    assert [f["id"] for f in public_view(logic)["facts"]] == ["list", "budget"]
    ruling = begin_turn(logic, initial_state(logic), "hello", 1)
    assert set(ruling.allowed) == {15500.0, 12900.0}, "the character may say only what it knows"


def test_a_deal_may_come_with_what_the_last_offer_would_have(car):
    state, _ = _play(car, ["13,000", "The comps say 13,500.", "13,300"])
    taken = begin_turn(car, state, "Deal at 14,200. Can I get new tires with that?", 4)
    assert taken.kind == ACCEPT
    assert (
        "If the buyer asks for it, the deal may include: with four new tires, out the door. "
        "Nothing else comes with it."
    ) in taken.lines
    # Terms that buy a figure are not thrown in with another one.
    lease = parse_logic(LEASE)
    state, _ = _play(lease, ["How about 1,500?"])
    taken = begin_turn(lease, state, "Okay, 1,595 then.", 2)
    assert taken.kind == ACCEPT and not any("may include" in line for line in taken.lines)


# ---------------------------------------------------------------------------
# A last offer with terms leaves two offers standing
# ---------------------------------------------------------------------------

#: Down the lease's ladder to $1,570, then the longer lease brings out $1,540.
TO_THE_TERMS = ["How about 1,500?", "Market listings are lower.", "What if I signed an 18-month lease?"]


def _lease_at_two_offers():
    lease = parse_logic(LEASE)
    state, _ = _play(lease, TO_THE_TERMS)
    assert (state.position, state.plain_position, state.final_offered) == (1540, 1570, True)
    return lease, state


def test_the_figure_before_the_terms_stays_on_offer():
    lease, state = _lease_at_two_offers()
    told = "\n".join(position_lines(lease, state))
    assert "$1,540 a month, on an 18-month lease. It is your final offer." in told
    assert "Without those terms your rent is $1,570 a month. That offer stands too." in told
    for line in ["1,570.", "I'd rather keep 12 months. 1,570 then.", "I'll take the 1,570 on twelve months."]:
        taken = begin_turn(lease, state, line, 4)
        assert (taken.kind, taken.why, taken.figure) == (ACCEPT, "accepted_without_terms", 1570), line
        assert not taken.with_terms
        assert "without the terms of your final offer" in taken.lines[0]
    closed = finish_turn(lease, state, taken, taken.fallback, [])
    assert closed.ending == "success" and closed.state.agreed == 1570
    assert "terms" not in closed.state.outcome
    assert report(lease, closed.state)["ledger"]["rows"][-1]["text"] == (
        "You took $1,570 a month, without the terms of The character's last offer."
    )


def test_the_last_offer_is_taken_by_its_figure_with_its_terms():
    lease, state = _lease_at_two_offers()
    taken = begin_turn(lease, state, "1,540.", 4)
    assert (taken.kind, taken.figure, taken.with_terms) == (ACCEPT, 1540, True)
    assert finish_turn(lease, state, taken, taken.fallback, []).state.outcome["terms"] == "on an 18-month lease"


def test_a_figure_between_two_standing_offers_is_neither():
    lease, state = _lease_at_two_offers()
    ruling = begin_turn(lease, state, "What about 1,555?", 4)
    assert (ruling.kind, ruling.why) == (HOLD_FINAL, "between_offers")
    assert ruling.also_own == (1570,)
    assert "$1,555 a month is neither, so you do NOT accept it." in ruling.lines[1]
    assert ruling.fallback == (
        "My final offer is $1,540 a month, on an 18-month lease. Without those terms, it is $1,570 a month."
    )
    assert check_reply(lease, ruling, ruling.fallback, complete=True) is None
    # Either standing figure is the character's to offer. No other is.
    assert check_reply(lease, ruling, "I can do $1,570 on twelve months, or $1,540 on eighteen.", complete=True) is None
    assert check_reply(lease, ruling, "All right, I can do $1,555.", complete=True) is not None
    after = finish_turn(lease, state, ruling, ruling.fallback, []).state
    assert (after.position, after.plain_position, after.agreed) == (1540, 1570, None)
    assert report(lease, after)["ledger"]["rows"][-1]["text"] == (
        "You offered $1,555 a month, between The character's two offers: $1,540 a month, on an "
        "18-month lease, or $1,570 a month without those terms. It was neither, so no deal."
    )


def test_a_yes_with_two_offers_standing_asks_which():
    lease, state = _lease_at_two_offers()
    wait = begin_turn(lease, state, "Hmm, let me think.", 4)
    assert wait.kind == HOLD_FINAL and wait.also_own == (1570,)
    state = finish_turn(lease, state, wait, wait.fallback, []).state
    yes = begin_turn(lease, state, "Okay, deal.", 5)
    assert (yes.kind, yes.why, yes.figure) == (HOLD_FINAL, "which_offer", None)
    assert yes.lines[0] == "In the line below, the tenant says yes, but does not say to which of your two offers."
    assert yes.fallback.endswith("Which of the two will you take?")
    assert check_reply(lease, yes, yes.fallback, complete=True) is None
    state = finish_turn(lease, state, yes, yes.fallback, []).state
    assert state.agreed is None
    # A yes that points at one of them is not a question.
    for line, figure, terms in [
        ("Okay, the 18-month lease works. Deal.", 1540, True),
        ("1,540 works for me.", 1540, True),
        ("Deal at 1,570.", 1570, False),
    ]:
        taken = begin_turn(lease, state, line, 6)
        assert (taken.kind, taken.figure, taken.with_terms) == (ACCEPT, figure, terms), line


def test_terms_put_forward_early_stay_on_the_table():
    lease = parse_logic(LEASE)
    state, rulings = _play(lease, [
        "What if I signed an 18-month lease? How about 1,500?", "Market listings are lower.",
    ])
    assert _kinds(rulings) == [COUNTER, COUNTER]
    assert state.position == 1570 and not state.final_offered
    last = begin_turn(lease, state, "Is that really the best you can do?", 3)
    assert (last.kind, last.figure, last.why, last.earned_by) == (FINAL, 1540, "terms_offered", "offered_term")
    assert "It comes only with those terms: say them. Without them your rent stays $1,570 a month." in last.lines
    after = finish_turn(lease, state, last, last.fallback, []).state
    assert (after.position, after.plain_position) == (1540, 1570)
    assert report(lease, after)["ledger"]["rows"][-1]["text"] == (
        "You had put its terms forward (offered a longer lease), so The character made the last "
        "offer: $1,540 a month, on an 18-month lease."
    )


def test_a_figure_only_the_terms_buy_is_taken_with_them():
    lease = parse_logic(LEASE)
    state, _ = _play(lease, ["How about 1,500?", "Market listings are lower."])
    assert state.position == 1570
    # Without the terms, 1,550 is under what Patricia takes on a standard lease.
    assert begin_turn(lease, state, "1,550 and I sign today.", 3).kind == HOLD
    taken = begin_turn(lease, state, "1,550 on an 18-month lease.", 3)
    assert (taken.kind, taken.figure, taken.with_terms) == (ACCEPT, 1550, True)
    closed = finish_turn(lease, state, taken, taken.fallback, [])
    assert closed.state.outcome["terms"] == "on an 18-month lease"
    # Under the last offer itself, the terms buy nothing more: she makes it.
    under = begin_turn(lease, state, "1,520 on an 18-month lease.", 3)
    assert (under.kind, under.figure) == (FINAL, 1540)


def test_two_standing_offers_survive_being_stored():
    lease, state = _lease_at_two_offers()
    again = load_state(lease, json.loads(json.dumps(state.to_dict())))
    assert again.plain_position == 1570 and again.to_dict() == state.to_dict()
    assert begin_turn(lease, again, "1,570.", 4).kind == ACCEPT


@pytest.mark.parametrize(
    "change, message",
    [
        (lambda n: n["final"].update(concede_on=["offer", "offered_term"]), "puts the terms forward"),
        (lambda n: n["final"].pop("concede_on"), "puts the terms forward"),
        (lambda n: n.update(lines={"choice": "{price}{note} or nothing."}), "must say {plain}"),
        (lambda n: n.update(lines={"choice": "{plain} or {offer}."}), "may use only {price}, {plain}"),
        (
            lambda n: (n["final"].pop("conditional"), n.update(limit=1500, lines={"choice": "{price} or {plain}."})),
            "only a last offer with terms",
        ),
    ],
)
def test_terms_and_the_choice_line_are_checked_when_the_block_loads(change, message):
    block = json.loads(json.dumps(LEASE))
    change(block["negotiation"])
    with pytest.raises(LogicError) as error:
        parse_logic(block)
    assert message in str(error.value)


def test_the_choice_line_can_be_the_characters_own():
    block = json.loads(json.dumps(LEASE))
    block["negotiation"]["lines"] = {
        "choice": "On eighteen months I can do {price}. On twelve, {plain}. Those are the two I have.",
    }
    lease = parse_logic(block)
    assert lint_lines(lease) == []
    state, _ = _play(lease, TO_THE_TERMS)
    ruling = begin_turn(lease, state, "Hmm.", 4)
    assert ruling.fallback == (
        "On eighteen months I can do $1,540 a month. On twelve, $1,570 a month. Those are the two I have."
    )


# ---------------------------------------------------------------------------
# A percentage names a figure, and the engine does the arithmetic
# ---------------------------------------------------------------------------


def _lease_in_percent():
    block = json.loads(json.dumps(LEASE))
    block["negotiation"]["quantity"].update(scale="hundreds", percent_of=1450)
    return parse_logic(block)


def test_a_percentage_is_read_as_the_figure_it_names():
    lease = _lease_in_percent()
    neg = lease.negotiation
    for line, value in [
        ("How about six percent?", 1537),      # 1,450 x 1.06
        ("I could do 7%.", 1552),              # 1,551.50, and halves round up
        ("Five percent would be fair, I'll offer that.", 1523),   # 1,522.50
        ("What about 6.5 percent?", 1544),     # 1,544.25
    ]:
        offer = read_offer(neg, line, 1624.0)
        assert offer is not None and (offer.value, offer.how) == (value, "percent"), line
    # A cut in percent names no level, and twelve percent turned down is no offer.
    assert read_offer(neg, "Take two percent off.", 1624.0) is None
    assert read_offer(neg, "Twelve percent is too much.", 1624.0) is None
    ruling = begin_turn(lease, initial_state(lease), "How about six percent?", 1)
    assert ruling.kind == COUNTER and ruling.figure == 1595
    assert ruling.lines[0].startswith(
        "In the line below, the tenant offers 6% over $1,450 a month, which comes to $1,537 a month. "
        "$1,537 a month is $87 LOWER than your rent of $1,624 a month"
    )
    # What the character would have given anyway is taken, in percent as in dollars.
    taken = begin_turn(lease, initial_state(lease), "I can do ten percent.", 1)
    assert (taken.kind, taken.figure) == (ACCEPT, 1595)


def test_a_reply_is_held_to_the_same_arithmetic():
    lease = _lease_in_percent()
    state, _ = _play(lease, ["How about 1,500?"])
    hold = begin_turn(lease, state, "Hmm.", 2)
    assert hold.kind == HOLD
    for reply in [
        "I'm at $1,595 a month. That is ten percent.",
        "The notice says twelve percent, $1,624. I'm already at $1,595 a month.",
        "I'm a hundred percent sure $1,595 a month is fair.",
    ]:
        assert check_reply(lease, hold, reply, complete=True) is None, reply
    for reply, shown in [
        ("I'm at $1,595, but I could come down to nine percent.", "9% ($1,581 a month)"),
        ("Ownership needs at least seven percent.", "7% ($1,552 a month)"),
    ]:
        problem = check_reply(lease, hold, reply, complete=True)
        assert problem is not None and shown in problem, reply


def test_a_percentage_does_not_state_the_figure_the_ruling_calls_for():
    lease = _lease_in_percent()
    ruling = begin_turn(lease, initial_state(lease), "How about 1,500?", 1)
    assert ruling.kind == COUNTER and ruling.figure == 1595
    assert check_reply(lease, ruling, "All right. I can do ten percent.", complete=True) == (
        "the reply does not state $1,595 a month, the figure the ruling calls for"
    )
    assert not states_figure(lease, ruling, "All right. I can do ten percent.")
    after = finish_turn(lease, initial_state(lease), ruling, "All right. I can do ten percent.", []).state
    assert after.position == 1624, "a step said only as a percentage was never put on the table"


@pytest.mark.parametrize(
    "quantity, message",
    [
        ({"label": "rent", "unit": "usd_per_month", "percent_of": 0}, "must be above 0"),
        ({"label": "rent", "unit": "usd_per_month", "percent_of": "1450"}, "must be a number"),
        ({"label": "raise", "unit": "percent", "percent_of": 1450}, "is itself a percentage"),
    ],
)
def test_what_a_percentage_is_counted_from_is_checked_when_the_block_loads(quantity, message):
    block = json.loads(json.dumps(LEASE))
    block["negotiation"]["quantity"] = quantity
    with pytest.raises(LogicError) as error:
        parse_logic(block)
    assert message in str(error.value)


def test_an_offer_past_the_characters_figure_closes_the_gap_and_no_more():
    block = json.loads(json.dumps(LEASE))
    block["negotiation"]["meters"] = {"deal_progress": "gap_closed"}
    lease = parse_logic(block, variables=["deal_progress"])
    state, rulings = _play(lease, TO_THE_TERMS)
    # $1,540 on the table against an offer of $1,500: $40 of the first $124 is left.
    assert rulings[-1][1].variables == {"deal_progress": 68}
    between = begin_turn(lease, state, "What about 1,555?", 4)
    after = finish_turn(lease, state, between, between.fallback, [])
    # $1,555 is past her $1,540: nothing is left between them, and no deal is made.
    assert after.variables == {"deal_progress": 95} and after.state.agreed is None


# ---------------------------------------------------------------------------
# A payer who opens by offering nothing
# ---------------------------------------------------------------------------

#: Marcus asks for more pages and mentions no money: nothing is on the table.
UNPAID = {
    "summary": "Marcus starts at nothing and comes up a step at a time.",
    "moves": [
        {"id": "cited_scope", "label": "Cited the contract scope", "detect": {"phrases": ["scope", "contract"]}},
        {"id": "cited_hours", "label": "Cited the hours", "detect": {"phrases": ["hours"]}},
    ],
    "negotiation": {
        "quantity": {"label": "fee", "unit": "usd"},
        "player_wants": "higher",
        "player_party": "the developer",
        "plausible": [200, 8000],
        "opening": 0,
        "ladder": [600, 1000, 1500],
        "concede_on": ["offer", "cited_scope", "cited_hours"],
        "min_raise": 100,
        "lowball": 3000,
        "final": {"value": 2000, "concede_on": ["cited_scope", "cited_hours"]},
        "limit": 2000,
        "lines": {"nothing": ["There's no extra money in the plan for it.", "I was hoping to fold it in."]},
        "outcomes": [
            {"id": "fair", "label": "Your full rate", "at_or_better": 1500},
            {"id": "under", "label": "Under your rate", "at_or_better": 100, "ending": "failure"},
            {"id": "free", "label": "Folded in for free", "ending": "failure"},
        ],
        "meters": {"deal_progress": "gap_closed", "concession_level": "conceded"},
    },
}


@pytest.fixture()
def unpaid():
    return parse_logic(UNPAID, variables=["deal_progress", "concession_level"])


def test_nothing_on_the_table_is_never_called_a_figure(unpaid):
    state = initial_state(unpaid)
    assert state.position == 0
    assert position_lines(unpaid, state) == ["You have put no fee on the table yet."]
    assert public_view(unpaid, state)["ledger"]["npc_text"] == "Nothing yet"
    hold = begin_turn(unpaid, state, "Hi Marcus, thanks for making time.", 1)
    assert hold.kind == HOLD
    assert hold.lines == (
        "In the line below, the developer names no new fee and gives you no new reason to move.",
        "You still offer nothing. Put no fee on the table, and do not agree to any figure.",
        "You may not offer or agree to any fee in this reply. Say no other fee figure, and do no "
        "arithmetic of your own.",
    )
    assert hold.fallback == "There's no extra money in the plan for it."
    assert "$0" not in "\n".join(hold.lines) + hold.fallback
    assert check_reply(unpaid, hold, hold.fallback, complete=True) is None
    assert check_reply(unpaid, hold, "Fine, I could find $600 for it.", complete=True) is not None
    assert lint_lines(unpaid) == []


def test_an_ask_is_measured_against_nothing_in_words(unpaid):
    ask = begin_turn(unpaid, initial_state(unpaid), "I'd need fifteen hundred for that.", 1)
    assert (ask.kind, ask.figure, ask.why) == (COUNTER, 600, "first_offer")
    assert ask.lines[0] == (
        "In the line below, the developer offers $1,500. You have put no fee on the table, and "
        "$1,500 is that much more than nothing: it is more than you will agree to, so you do NOT accept it."
    )
    far = begin_turn(unpaid, initial_state(unpaid), "Five thousand dollars.", 1)
    assert far.kind == LOWBALL
    assert far.fallback == "$5,000 is not a serious figure for this. There's no extra money in the plan for it."
    assert "You still offer nothing." in far.lines[1]


def test_a_reason_alone_brings_the_first_figure_out(unpaid):
    state, rulings = _play(unpaid, [
        "That's outside the contract.", "It's twenty hours of work.", "How about two thousand?",
    ])
    assert _kinds(rulings) == [COUNTER, COUNTER, COUNTER]
    assert state.position == 1500
    assert rulings[0][1].variables == {"deal_progress": 0, "concession_level": 30}
    rows = report(unpaid, state)["ledger"]["rows"]
    assert rows[0]["text"] == "You gave a new reason (cited the contract scope). The character came up to $600."


def test_folding_the_work_in_closes_the_deal_at_nothing(unpaid):
    state = initial_state(unpaid)
    caved = begin_turn(unpaid, state, "Sure, I can do that.", 1)
    assert (caved.kind, caved.figure, caved.why) == (ACCEPT, 0, "accepted_in_words")
    assert caved.lines == (
        "In the line below, the developer agrees with no fee at all. ACCEPT: the deal is made for "
        "nothing more. Confirm it plainly and close.",
        "Name no fee figure in this reply.",
    )
    assert not caved.speaks_figure and caved.fallback == "Then that's settled. Thank you."
    assert check_reply(unpaid, caved, "Great, the team will be thrilled.", complete=True) is None
    closed = finish_turn(unpaid, state, caved, "Great, the team will be thrilled.", [])
    assert closed.ending == "failure" and closed.state.outcome["id"] == "free"
    told = report(unpaid, closed.state)["ledger"]
    assert told["rows"][-1]["text"] == "You agreed to it for nothing more."


def test_no_deal_at_nothing_is_told_in_words(unpaid):
    state, _ = _play(unpaid, ["Hello.", "Five thousand dollars."])
    told = report(unpaid, state)["ledger"]
    assert told["rows"][0]["text"] == "No new offer and no new reason. The character still offered nothing."
    assert told["rows"][1]["text"].endswith("The character still offered nothing.")
    assert told["verdict"] == (
        "No deal. The character had offered nothing and you at $5,000. The character would have gone to $2,000."
    )


@pytest.mark.parametrize(
    "change, message",
    [
        (lambda n: n.update(player_wants="lower", ladder=[], final=None, limit=None, lowball=None), "only a payer can open with"),
        (lambda n: n.update(opening=500), "the character opens with a figure"),
        (lambda n: n["lines"].update(nothing="I'm at {price}."), "takes nothing in braces"),
    ],
)
def test_an_opening_of_nothing_is_checked_when_the_block_loads(change, message):
    block = json.loads(json.dumps(UNPAID))
    change(block["negotiation"])
    with pytest.raises(LogicError) as error:
        parse_logic(block, variables=["deal_progress", "concession_level"])
    assert message in str(error.value)


def test_a_figure_everyone_knows_is_cited_not_offered(unpaid, car):
    neg = unpaid.negotiation
    contract = [4800.0]
    line = "Our signed contract is a five-page site for forty-eight hundred, and these pages are outside it."
    assert read_offer(neg, line, 0.0).value == 4800, "with nothing known, a figure in passing reads as an ask"
    assert read_offer(neg, line, 0.0, known=contract) is None
    assert read_offer(neg, line + " I'd need fifteen hundred for them.", 0.0, known=contract).value == 1500
    # Put forward in so many words, or said on its own, a known figure is still an offer.
    assert read_offer(neg, "I'll do the lot for 4,800.", 0.0, known=contract).value == 4800
    assert read_offer(neg, "Forty-eight hundred.", 0.0, known=contract).value == 4800
    # What is the case offers nothing; what would be the case does.
    block = json.loads(json.dumps(LEASE))
    block["negotiation"]["lowball"] = 1480
    rent = parse_logic(block).negotiation
    assert read_offer(rent, "I pay 1,450 a month now and I've never been late.", 1624.0, known=[1450.0]) is None
    assert read_offer(rent, "I'll pay 1,450 a month and not a dollar more.", 1624.0, known=[1450.0]).value == 1450
    # A known figure that would be a serious bid is one: thirteen five is the low comp.
    serious = begin_turn(car, initial_state(car), "Thirteen five is all it's worth to me.", 1)
    assert serious.offer is not None and serious.offer.value == 13500


def test_the_markets_figure_is_not_the_players_offer(car):
    quoted = begin_turn(car, initial_state(car), "I know the comparable listings top out at 14,200 around here.", 1)
    assert quoted.offer is None
    bid = begin_turn(car, initial_state(car), "Comparable listings top out at 14,200, so I can do 14,200.", 1)
    assert bid.offer is not None and bid.offer.value == 14200
    mine = begin_turn(car, initial_state(car), "I'd top out at 14,000.", 1)
    assert mine.offer is not None and mine.offer.value == 14000


# ---------------------------------------------------------------------------
# A figure cited is not a figure offered
# ---------------------------------------------------------------------------

#: The figures both sides of the car deal know: the sticker and the two ends
#: of the comparable listings.
KNOWN = [15500.0, 13500.0, 14200.0]

# What a buyer says of other cars, other sellers and the market, with Ray at
# $14,600. Every figure here is better for the buyer than Ray's, and none of
# them is the buyer's offer: read as one, "comps are 13,500 to 14,200" would
# close the deal at $14,200.
ONLY_CITES = [
    "Comps are 13,500 to 14,200.",
    "The comps are thirteen-five to fourteen-two.",
    "Comparable Civics in my area with similar mileage are around 14,200 these days.",
    "Every comparable Civic I could find with this mileage tops out at 14,200.",
    "Similar cars with these miles are 13,500 to 14,200 everywhere I look.",
    "The ones I've seen at other dealers were 13,500 and 14,200.",
    "Honestly the going rate for these is 14,200.",
    "Kelley Blue Book has it at 13,800.",
    "KBB says 13,800 for this trim.",
    "Blue book on this one is 13,900.",
    "I've seen these for 13,500 online.",
    "There's one down the road for 13,800.",
    "Carvana has the same car for 13,700.",
    "The dealer across town quoted me 13,600 for the same car.",
    "Another dealer offered me the same model at 13,600.",
    "The average price for this model is 13,850.",
    "Cars like this typically run 13,500 to 14,200.",
    "Most of these are 13,500 to 14,200 around here.",
    "The market for these is 13,500 to 14,200.",
    "I checked three listings, and they were 13,500, 13,900 and 14,200.",
    "My research shows 13,500 to 14,200 for comparable cars.",
    "A similar one sold last week for 13,400.",
    "My brother bought the same car for 13,200 last year.",
    "The same car is 13,600 at the place down the street.",
    "The Honda place on Route 9 wants 13,900 for theirs.",
    "The one in Springfield is 13,650 with fewer miles.",
    "Two dealers within ten miles have this trim under 14,000.",
    "Vroom wants 13,650 delivered.",
    "TrueCar suggests 13,800 for this zip code.",
    "Does the Honda dealer have it for 13,700?",
    "Are these 13,500 everywhere?",
    "Nobody's paying more than 14,200 for a 2019.",
    "I looked on Autotrader this morning and the cheapest one was 13,300.",
    "Everything I pulled up was under 14,200.",
    "I've got a printout showing 13,500 to 14,200.",
    "The range I keep seeing is 13,500 to 14,200.",
    "I saw one for 13,500 and another for 13,300.",
    "They told me 13,600 over the phone.",
    "I was quoted 13,600 this morning.",
    "I have another offer at 13,400 from the Toyota place.",
    "At CarMax it's 13,700.",
    "Down the road it's 13,700.",
    "It's 13,700 at the other place.",
    "That same trim is 13,600 over in Dayton.",
    "Thirteen-six is what the one in Dayton costs.",
    "I could have the one in Dayton for 13,600.",
    "I can get one just like it for 13,700.",
    "The Toyota store's price is 13,700.",
    "I saw one for 13,500 and one for 13,300.",
    "Carvana has it for 13,700 today.",
    # A figure both sides know, with words that say it is the fact being cited.
    "Is your price inside the 13,500 to 14,200 range?",
    "Why is yours more than the 14,200 the others top out at?",
    "14,200 is the top of the market.",
    "14,200 is what the best ones go for.",
    "Thirteen-five is the low end of what these sell for.",
    "Thirteen-five to fourteen-two, that's what they sell for.",
    "Is 14,200 not the top of what these sell for?",
    "It was 14,200 on your site yesterday.",
    "You're still over 14,200.",
    "Your price is still way above 14,200.",
]

# What a buyer says to put a figure forward, however much else is in the line.
PUTS_IT_FORWARD = [
    ("14,200.", 14200),
    ("Okay, 14,200 then.", 14200),
    ("Given the comps, 13,800.", 13800),
    ("14,200 and you throw in the tires.", 14200),
    ("Comparable Civics go for 13,500, so I'll give you 13,400.", 13400),
    ("The comps top out at 14,200, so 14,000 is fair.", 14000),
    ("Comps are 13,500 to 14,200. I'll do 13,700.", 13700),
    ("Since the others are 13,500 to 14,200, I'd say 13,900 for this one.", 13900),
    ("The others are cheaper. 13,900.", 13900),
    ("A fair price is 13,800.", 13800),
    ("A fair price would be 13,800.", 13800),
    ("The price should be 13,500.", 13500),
    ("The absolute most is 14,100.", 14100),
    ("I've got 13,800 in cash right now.", 13800),
    ("I only have 14,000 to spend.", 14000),
    ("I want it for 13,800.", 13800),
    ("All I've got is 13,800.", 13800),
    ("What I had in mind was 13,500.", 13500),
    ("The number I had in mind was 13,500.", 13500),
    ("The check is already made out for 13,800.", 13800),
    ("We'd be comfortable at 13,900.", 13900),
    ("My wife and I agreed on 13,800 as our ceiling.", 13800),
    ("Cash today gets you 13,800.", 13800),
    ("You take 13,800 and I'll sign today.", 13800),
    ("That's 13,800 out the door, right?", 13800),
    ("Okay so with tires that's 14,200.", 14200),
    ("The tires are worn and the brakes are soft and 13,400 seems right.", 13400),
    ("There's 13,800 cash right here.", 13800),
    ("What do I have to do to get this for 13,800?", 13800),
    ("Any chance you'd take 13,800?", 13800),
    ("I'd pay somewhere in the 13,500 to 13,800 range.", 13800),
    ("No more than 14,200.", 14200),
    ("Not a penny over 14,000.", 14000),
    ("Since I checked I have 13,800 ready.", 13800),
    ("This car is 13,800 all day.", 13800),
    ("What it takes is 13,800.", 13800),
    ("You're at 14,600, 13,800.", 13800),
    # Words of offer the reader did not know.
    ("Based on the comps I think 13,800.", 13800),
    ("Given the comps would you take 13,800?", 13800),
    ("Could you bring your price down to 13,800?", 13800),
    ("Can you get it down to 13,900?", 13900),
    ("Would you let it go for 13,700?", 13700),
    ("13,800 is more than fair.", 13800),
    # Somebody else's figure, taken as the buyer's own in so many words.
    ("KBB says 13,800 and that's what I'll pay.", 13800),
    ("The comps top out at 14,200 and 13,800 is what I'll pay.", 13800),
    ("Thirteen-nine, like the others.", 13900),
]


@pytest.mark.parametrize("line", ONLY_CITES)
def test_a_figure_said_of_something_else_is_not_the_buyers_offer(car, line):
    assert read_offer(car.negotiation, line, 14600.0, 13000.0, known=KNOWN) is None


@pytest.mark.parametrize("line, figure", PUTS_IT_FORWARD)
def test_a_figure_put_forward_is_the_buyers_offer(car, line, figure):
    offer = read_offer(car.negotiation, line, 14600.0, 13000.0, known=KNOWN)
    assert offer is not None and offer.value == figure


def test_the_same_holds_for_a_rent(car):
    rent = parse_logic(LEASE).negotiation
    known = [1450.0, 1624.0, 1520.0, 1560.0]
    for line in [
        "Comparable units in the building list at 1,520 to 1,560. Is 1,595 within that range?",
        "The unit below mine rents for 1,520.",
        "2B just leased at 1,540.",
        "My neighbor pays 1,500 for the same layout.",
        "The building across the street is advertising 1,499.",
        "Next door they charge 1,480.",
        "The apartment upstairs went for 1,530 last month.",
    ]:
        assert read_offer(rent, line, 1595.0, 1500.0, known=known) is None, line
    for line, figure in [
        ("I could do 1,520 a month.", 1520),
        ("1,540 and I'll sign for 18 months.", 1540),
        ("I'd sign today at 1,525.", 1525),
        ("My budget tops out at 1,550.", 1550),
        ("1,540 works for me.", 1540),
    ]:
        assert read_offer(rent, line, 1595.0, 1500.0, known=known).value == figure, line


def test_what_is_the_case_now_is_not_an_offer(car):
    block = json.loads(json.dumps(LEASE))
    block["negotiation"]["lowball"] = 1480
    rent = parse_logic(block).negotiation
    # The rent paid now is a figure both sides know, far under anything on offer.
    for line in ["I currently pay 1,450.", "I'm paying 1,450 now.", "We're only paying 1,450."]:
        assert read_offer(rent, line, 1624.0, known=[1450.0]) is None, line
    # Said on its own, or of the speaker in words of their own, it is still one.
    assert read_offer(rent, "1,450.", 1624.0, known=[1450.0]).value == 1450
    assert read_offer(rent, "I'd sign at 1,450.", 1624.0, known=[1450.0]).value == 1450


def test_somebody_being_paid_prices_their_own_work(unpaid):
    # The developer's figure is said of the work: "the pages are fifteen
    # hundred" is the ask. Read as a buyer's line it would be a citation.
    neg = unpaid.negotiation
    for line, figure in [
        ("The extra pages come to 1,500.", 1500),
        ("The additional work is 1,500.", 1500),
        ("My estimate for the three pages is 1,500.", 1500),
        ("The new pages would be 1,800.", 1800),
        ("Three pages at five hundred each is 1,500.", 1500),
    ]:
        assert read_offer(neg, line, 0.0).value == figure, line
    # The market's own words still make a figure the market's.
    for line in [
        "Other freelancers would bill 2,500 for that.",
        "The going rate for a page like this is 600.",
        "My last client paid 2,400 for the same thing.",
    ]:
        assert read_offer(neg, line, 0.0) is None, line
    # Read as somebody paying, the same sentence is about something else.
    assert read_offer(parse_logic(CAR).negotiation, "The other pages come to 13,500.", 14600.0) is None


def test_a_sum_as_big_as_the_price_is_not_a_change_to_it(car):
    neg = car.negotiation
    # "Over" after a small sum is a change; after the price itself it is "over the phone".
    assert read_offer(neg, "I'll go 200 over.", 14600.0, 13000.0).value == 13200
    assert read_offer(neg, "Take 500 off.", 14600.0).value == 14100
    assert read_offer(neg, "They told me 13,600 over the phone.", 14600.0) is None
    # $14,000 off would leave $600: no price for this car, so it is the price that is meant.
    dropped = read_offer(neg, "I'd drop 14,000 on it.", 14600.0, 13000.0)
    assert (dropped.value, dropped.how, dropped.clear) == (14000, "stated", False)
    assert read_offer(neg, "13,600 over there? Fine, 13,600.", 14600.0).value == 13600


# ---------------------------------------------------------------------------
# A figure that only comes up is not an offer
# ---------------------------------------------------------------------------

#: A line that brings a figure up without offering it: $14,200 comes at the
#: end of a sentence about something else.
NAMED_IN_PASSING = "I saw your competitor's ad, 14,200."

# With Ray at $14,600, lines that plainly put $14,200 forward: in the buyer's
# own words of offer, or by saying the figure and little else.
PLAINLY_OFFERED = [
    "14,200.",
    "Okay, 14,200 then.",
    "I'll give you 14,200.",
    "14,200 and you fix the windshield chip.",
    "Would you take 14,200?",
    "Well, I guess 14,200 works for me.",
    "Take 400 off.",
    "I'd sign today at 14,200.",
    "My budget tops out at 14,200.",
    "I'm good with 14,200.",
    "Fine, with the tires, 14,200 then.",
    "With the tires and the dent and the mileage, 14,200.",
    "The others are cheaper so 14,200.",
    "But is 14,200 possible?",
    "Is 14,200 doable?",
    "Would 14,200 get it done?",
    "14,200 is fair.",
    "I think 14,200 is fair.",
    "Honestly, 14,200 seems fair to me.",
    "14,200 out the door.",
    "14,200 cash, today.",
    "14,200 and you've got a deal.",
    "14,200 gets it done.",
    "The tires are worn and the brakes are soft and 14,200 seems right.",
    "I'll take it today for 14,200.",
    "I can sign right now at 14,200.",
    "I've got 14,200 in cash right now.",
    "Let me get it for 14,200.",
    "What do I have to do to get this for 14,200?",
    "14,200 is the most I can do.",
    "Honestly 14,200 is the most this car is worth to me.",
    "I can't go over 14,200.",
    "Like I said, 14,200.",
    "I meant 14,200.",
    "The tires are worn and 14,200 seems fair.",
    "A fair price is 14,200.",
    "The price should be 14,200.",
    # Here, not somewhere else.
    "I'd pay 14,200 at your dealership.",
    "I could do 14,200 at this place.",
    # A range is offered at its far end.
    "14,000 to 14,200 works for me.",
    # Theirs whatever else the line mentions.
    "KBB says 13,800 is fair, but I'll give you 14,200.",
    "The other place wants 14,400. I'll give you 14,200.",
    "I saw one for 13,700 online, but I'd do 14,200 for this one.",
    "I'll give you 14,200, and I was at 13,400 before.",
    # Said as a change to Ray's $14,600.
    "Drop it 400.",
    "Another 400 off, final offer.",
    "Okay, another 400 off then.",
    "If you come down another 400 I'll sign today.",
    "You'd have to come down another 400.",
    "Just knock 400 off and I'm in.",
]

# The same figure where it only comes up. The reader still returns it, marked
# as not clear, and the engine does not act on it as an offer: the price of
# guessing wrong is a deal nobody made, or "you offered" in the debrief of a
# figure nobody offered.
ONLY_COMES_UP = [
    NAMED_IN_PASSING,
    "For 14,200 I can have the one in Dayton.",
    "It books for 14,200.",
    "The others are cheaper. 14,200.",
    "That's 14,200 out the door, right?",
    "14,200 was the price last week.",
    "I thought it was 14,200.",
    "My wife and I agreed on 14,200.",
    "I came here to spend 14,200.",
    "Is your best price 14,200?",
    "This car is 14,200 all day.",
    # Words of offer about something this is not.
    "How about the 14,200 one at Carvana?",
    "I'd pay 14,200 if it had lower miles.",
    "I'd give you 14,200 if it were the EX.",
    "I would pay 14,200 for a newer one.",
    "I'd do 14,200 for a 2021.",
    "I could sign the papers at 14,200 if it had new tires.",
    # What the speaker can do with the money somewhere else.
    "I can get it for 14,200.",
    "I can get the same thing for 14,200.",
    "I can sell my old car for 14,200.",
    "I could do the deal for 14,200 in Springfield.",
    "The bank will only lend me 14,200.",
    # Words after the figure that end somewhere else.
    "14,200 is the best price I found.",
    "14,200 works for them, apparently.",
    "You told my wife 14,200 would work.",
    # A belief about the figure, where "I think 14,200 is fair" offers it.
    "I think 14,200 was the price last week.",
    # In a line about what the speaker found, a commitment may be to that.
    "I found one online, I'd take that one home for 14,200.",
    # The speaker's own doing, so not cited outright, and still no offer.
    "We figured 14,200 cash online.",
    "The amount we talked about was 14,200.",
    "Having checked the car over we both feel 14,200 is right.",
]

# ...and where it is somebody else's outright, for all that the words around
# it are ones that elsewhere make an offer: "is fair", "would work", "cash",
# "I'd pay".
CITED_IN_WORDS_OF_OFFER = [
    "KBB says 14,200 is fair.",
    "Edmunds says 14,200 is reasonable for this trim.",
    "The dealer in Dayton said 14,200 gets it done.",
    "They told me 14,200 would work.",
    "The other place said 14,200 is doable.",
    "He said 14,200 and you've got a deal.",
    "My brother says 14,200 sounds right.",
    "My mechanic thinks 14,200 is fair.",
    "People say 14,200 is reasonable.",
    "I heard 14,200 is doable at the end of the month.",
    "I read that 14,200 is fair.",
    "14,200 out the door is what they quoted me.",
    "14,200 cash is what my neighbor paid.",
    "14,200 today at CarMax.",
    "14,200 is fair according to KBB.",
    "14,200 would be fair at that other lot.",
    "14,200 is right where the comps top out.",
    "The Carvana one is 14,200 out the door.",
    "Their offer was 14,200 cash.",
    "Your ad said 14,200 cash.",
    "I can get it for 14,200 at Carvana.",
    "I could buy this for 14,200 online.",
    "I'd pay 14,200 at Carvana, so why more here?",
    "I'd pay 14,200 in Springfield for the same car.",
    "I can find these all day for 14,200.",
    # What the speaker paid, or was paid, before.
    "I paid 14,200 for my last one.",
    "I bought the same car for 14,200 two years ago.",
    "I sold my old one for 14,200.",
    "My insurance paid out 14,200 on the old one.",
    "Somebody offered me 14,200 for my old one.",
    # What the other side is said to have said.
    "You said 14,200 earlier.",
    "You sold one for 14,200 last month.",
    # Cited by the words right before it: what follows is about another figure.
    "It was listed at 14,200 and I'll sign for less.",
    # Words of offer, and the figure turned down.
    "Would I pay 14,200? No way.",
    "You think I'd pay 14,200? Really?",
]


@pytest.mark.parametrize("line", PLAINLY_OFFERED)
def test_a_figure_plainly_offered_is_a_clear_offer(car, line):
    offer = read_offer(car.negotiation, line, 14600.0, 13000.0, known=KNOWN)
    assert offer is not None and offer.value == 14200 and offer.clear


@pytest.mark.parametrize("line", ONLY_COMES_UP)
def test_a_figure_that_only_comes_up_is_not_a_clear_offer(car, line):
    offer = read_offer(car.negotiation, line, 14600.0, 13000.0, known=KNOWN)
    assert offer is not None and offer.value == 14200 and not offer.clear


@pytest.mark.parametrize("line", CITED_IN_WORDS_OF_OFFER)
def test_words_of_offer_do_not_make_somebody_elses_figure_the_buyers(car, line):
    assert read_offer(car.negotiation, line, 14600.0, 13000.0, known=KNOWN) is None


# An offer said as a change to the figure on the table. Asked of the listener
# ("knock 500 off"), or the change and little else ("another 300"), it is an
# offer of the figure it comes to.
CHANGE_ASKED_FOR = [
    ("Knock 500 off.", 14100),
    ("Can you knock 500 off?", 14100),
    ("Why don't you knock 300 off?", 14300),
    ("Take another 300 off.", 14300),
    ("Come down 500.", 14100),
    ("Could you come down another 300?", 14300),
    ("500 off.", 14100),
    ("300 less.", 14300),
    ("500 more off.", 14100),
    ("Take 400 more off and it's a deal.", 14200),
    # "Another", with words that say it is asked of Ray.
    ("Can you do another 300?", 14300),
    ("Another 300 and I'll sign.", 14300),
    ("500 off and you have a deal.", 14100),
    ("I need another 300 off.", 14300),
]
# ...and a change told of: somebody else's, one turned down, one measured
# against something else, money spent. None of them asks Ray for anything.
CHANGE_TOLD_OF = [
    "The other dealer took 800 off.",
    "My brother got 600 off his.",
    "Carvana would knock 500 off for me.",
    "They'd come down 500 for me at CarMax.",
    "The ad said 500 off.",
    "The one in Dayton is 600 less.",
    "500 off isn't enough.",
    "500 off? Really?",
    "I'm not asking for another 500 off.",
    "It's 500 over my budget.",
    "That's 400 more than the one down the road.",
    "It needs another 400 in tires.",
    "I spent another 300 on the inspection.",
]
# Where the words do not settle it, the change is left for Ray to ask about.
CHANGE_LEFT_OPEN = [
    "They knocked 500 off at CarMax.",
    "Last time you took 500 off.",
    "You said you'd take 500 off.",
    "Is 500 off the best you can do?",
]


# A change the other way is the buyer's own move: from the $13,000 they last
# offered, never from Ray's $14,600. Read against Ray's figure, "I could go
# another 200" would be $14,400, which Ray would take on the spot.
OWN_OFFER_MOVED = [
    ("I can go 500 more.", 13500),
    ("I'll add 500.", 13500),
    ("I can come up 500.", 13500),
    ("I'll go up another 300.", 13300),
    ("Okay, I'll come up 300.", 13300),
    ("I'll bump it up 500.", 13500),
    ("I'll raise my offer by 500.", 13500),
    ("I'll increase my offer by 300.", 13300),
    ("500 more is all I have.", 13500),
    ("200 more, that's it.", 13200),
    ("I'll go 200 higher.", 13200),
    # "Another" gives no direction: the buyer's own move when they say it of themselves.
    ("I can do another 500.", 13500),
    ("I could go another 200.", 13200),
    ("I'll throw in another 200.", 13200),
    ("Another 200 from me.", 13200),
]
# Whose figure moves is left open: Ray asks, and takes nothing as offered.
WHOSE_MOVE_LEFT_OPEN = [
    ("Another 300.", 14300),
    ("Fine, another 500.", 14100),
    # The buyer's own move, asked of Ray.
    ("Can you do 500 more?", 13500),
    ("Can you come up 500?", 13500),
    ("Add 500.", 13500),
    # Hung on a condition, or asked and not said.
    ("If you fix the chip I'll add 500.", 13500),
    ("If it passes inspection, I'll add 500.", 13500),
    ("Once I see the records I'll add 500.", 13500),
    ("I'd add 500 if it had new tires.", 13500),
    ("Should I add 500?", 13500),
]
# An answer that starts with "no" still says what the buyer does offer.
AFTER_A_NO = [
    ("No, I'll add 300.", 13300, "relative"),
    ("No, I meant I'd add 300.", 13300, "relative"),
    ("No, take another 300 off.", 14300, "relative"),
    ("Not that, knock 300 off.", 14300, "relative"),
    ("No, take 14,300.", 14300, "stated"),
    ("No, I'll give you 13,300.", 13300, "stated"),
    ("No, 13,300.", 13300, "stated"),
]
# A move the buyer says they are not making, or already made.
NO_MOVE_MADE = [
    "I won't add 500.",
    "I'm not adding another 500.",
    "I can't come up 500.",
    "I can't go another 500.",
    "I wouldn't go 500 more.",
    "500 more isn't going to happen.",
    "I already added 500.",
    "You want me to add 500?",
    "Why would I pay another 500?",
]
# A question asked to turn a figure down, in the buyer's own words of offer.
# With Ray at $14,600 and $14,200 his next step, any of these read as an offer
# would close a deal at $14,200.
ASKED_TO_TURN_IT_DOWN = [
    "Why would I pay 14,200?",
    "Why should I pay 14,200?",
    "Why would I give you 14,200?",
    "Why would I offer 14,200 when the comps say 13,800?",
    "Why would I go to 14,200?",
    "Why would anyone pay 14,200?",
    "Who would pay 14,200 for this?",
    "Do I look like I'd pay 14,200?",
    "What makes you think I'd pay 14,200?",
    "You think I'd pay 14,200?",
    "You expect me to pay 14,200?",
    "Do you expect me to pay 14,200?",
    "You want me to pay 14,200?",
    "Are you seriously asking me to pay 14,200?",
    "Am I supposed to pay 14,200?",
    "So I'm supposed to pay 14,200?",
    "How am I supposed to pay 14,200?",
    "How can you ask 14,200?",
    "Should I pay 14,200?",
    "Would I pay 14,200?",
    "Would you pay 14,200 for this?",
]
# ...and questions that put it forward.
ASKED_AS_AN_OFFER = [
    "Would you take 14,200?",
    "Will you take 14,200?",
    "Could you do 14,200?",
    "Can we do 14,200?",
    "Could I do 14,200?",
    "Can I get it for 14,200?",
    "How about 14,200?",
    "How does 14,200 sound?",
    "How would 14,200 work for you?",
    "Shall we say 14,200?",
    "What would you say to 14,200?",
    "Do you think you could do 14,200?",
    "Why would I pay that? I'll give you 14,200.",
    "Why would I pay 14,600 when I can offer 14,200 cash?",
]


@pytest.mark.parametrize("line, value", OWN_OFFER_MOVED)
def test_the_buyers_own_move_is_read_from_the_offer_they_last_made(car, line, value):
    offer = read_offer(car.negotiation, line, 14600.0, 13000.0, known=KNOWN)
    assert offer is not None and (offer.value, offer.how, offer.clear) == (value, "relative", True)


@pytest.mark.parametrize("line, value", OWN_OFFER_MOVED)
def test_a_move_with_no_offer_to_move_is_no_figure(car, line, value):
    assert read_offer(car.negotiation, line, 14600.0, None, known=KNOWN) is None


@pytest.mark.parametrize("line, value", WHOSE_MOVE_LEFT_OPEN)
def test_a_change_that_does_not_say_whose_figure_moves_is_not_a_clear_offer(car, line, value):
    offer = read_offer(car.negotiation, line, 14600.0, 13000.0, known=KNOWN)
    assert offer is not None and (offer.value, offer.how, offer.clear) == (value, "relative", False)


@pytest.mark.parametrize("line, value, how", AFTER_A_NO)
def test_an_answer_that_starts_with_no_still_offers_what_it_says(car, line, value, how):
    offer = read_offer(car.negotiation, line, 14600.0, 13000.0, known=KNOWN)
    assert offer is not None and (offer.value, offer.how, offer.clear) == (value, how, True)


# An offer told of and not made: said to somebody else, meant once, nearly made.
OFFER_TOLD_OF = [
    "I told my wife I'd pay 14,200.",
    "I told you I'd pay 14,200.",
    "I said I'd pay 14,200 yesterday.",
    "I was going to offer 14,200.",
    "I was hoping to pay 14,200.",
    "I was ready to pay 14,200 until I saw the rust.",
    "I was thinking 14,200 before I saw the tires.",
    "I had 14,200 in mind before the test drive.",
    "I nearly offered 14,200.",
]
# ...and the same words where the offer is made, or is the one that already stands.
OFFER_STILL_MADE = [
    ("I was thinking 14,200.", 14200),
    ("I was thinking more like 14,200.", 14200),
    ("I had 14,200 in mind.", 14200),
    ("I'd pay 14,200 before taxes.", 14200),
    ("My offer is 14,200 until Friday.", 14200),
    ("I was hoping for 14,200.", 14200),
    ("As I said, I can do 14,200.", 14200),
    ("Like I said, 14,200.", 14200),
    ("What if I said 14,200?", 14200),
    ("I said 13,000.", 13000),
    ("Like I said, 13,000.", 13000),
    ("I told you, 13,000 is my offer.", 13000),
]


@pytest.mark.parametrize("line", OFFER_TOLD_OF)
def test_an_offer_told_of_is_not_an_offer_made(car, line):
    offer = read_offer(car.negotiation, line, 14600.0, 13000.0, known=KNOWN)
    assert offer is not None and (offer.value, offer.clear) == (14200, False)


@pytest.mark.parametrize("line, value", OFFER_STILL_MADE)
def test_an_offer_made_in_words_that_look_back_is_still_made(car, line, value):
    offer = read_offer(car.negotiation, line, 14600.0, 13000.0, known=KNOWN)
    assert offer is not None and (offer.value, offer.clear) == (value, True)


def test_a_wish_offers_nothing(car):
    for line in ["I wish I could pay 14,200.", "If only I could do 14,200."]:
        assert read_offer(car.negotiation, line, 14600.0, 13000.0, known=KNOWN) is None, line


def test_an_offer_told_of_is_asked_about_and_closes_nothing(car):
    state, _ = _play(car, ["I'll give you 13,000", "the comps say 13,500 to 14,200"])
    ruling = begin_turn(car, state, "I told my wife I'd pay 14,200.", 3)
    assert ruling.kind == HOLD and ruling.offer is None and (ruling.named, ruling.asks) == (14200, 14200)
    state = finish_turn(car, state, ruling, ruling.fallback, []).state
    assert state.agreed is None
    assert begin_turn(car, state, "Yes.", 4).kind == ACCEPT


@pytest.mark.parametrize("line", ASKED_TO_TURN_IT_DOWN)
def test_a_question_asked_to_turn_a_figure_down_offers_nothing(car, line):
    assert read_offer(car.negotiation, line, 14600.0, 13000.0, known=KNOWN) is None
    # Not Ray's own figure either, said back to him.
    assert read_offer(car.negotiation, line, 14200.0, 13000.0, known=KNOWN) is None


@pytest.mark.parametrize("line", ASKED_AS_AN_OFFER)
def test_a_question_that_puts_a_figure_forward_is_an_offer(car, line):
    offer = read_offer(car.negotiation, line, 14600.0, 13000.0, known=KNOWN)
    assert offer is not None and (offer.value, offer.how, offer.clear) == (14200, "stated", True)


#: What the buyer would pay somewhere else, with the place said first.
PAID_SOMEWHERE_ELSE = [
    "At that dealership I'd pay 14,200.",
    "At a dealer I'd pay 14,200.",
    "At Carvana I'd pay 14,200.",
    "At CarMax I would pay 14,200 for this exact car.",
    "Online I could get it for 14,200.",
    "Down the road I'd pay 14,200.",
    "Across town I can get one for 14,200.",
    "From another seller I'd get it for 14,200.",
]
#: The place is this one, or the figure after a "but" is the buyer's own.
PAID_HERE = [
    "At your dealership I'd pay 14,200.",
    "At this dealership I'd go 14,200.",
    "I'd buy it at your lot for 14,200.",
    "At Carvana it's less, but I'd pay 14,200.",
    "Online it's cheaper but I'll give you 14,200.",
    "They want 14,500 at that dealership and I'd pay 14,200.",
]


@pytest.mark.parametrize("line", PAID_SOMEWHERE_ELSE)
def test_what_the_buyer_would_pay_somewhere_else_offers_nothing_here(line, car):
    assert read_offer(car.negotiation, line, 14600.0, 13000.0) is None
    # ...and closes no deal at the seller's own price.
    assert read_offer(car.negotiation, line, 14200.0, 13000.0) is None


@pytest.mark.parametrize("line", PAID_HERE)
def test_what_the_buyer_would_pay_here_is_an_offer(line, car):
    offer = read_offer(car.negotiation, line, 14600.0, 13000.0)
    assert offer is not None and (offer.value, offer.clear) == (14200, True)


@pytest.mark.parametrize("line", [
    "Why don't I pay 14,200?", "Why don't we call it 14,200?", "Why not meet me at 14,200?",
    "Why don't we settle on 14,200?", "Honestly, why not make it 14,200?",
])
def test_why_dont_i_puts_the_figure_forward(line, car):
    # The "not" is the question's, and no refusal: the words of offer stand.
    offer = read_offer(car.negotiation, line, 14600.0, 13000.0)
    assert offer is not None and (offer.value, offer.clear) == (14200, True)


@pytest.mark.parametrize("line", [
    "Why don't you take 14,200?", "Why can't you do 14,200?", "Why not take 14,200?", "Why don't we say 14,200?",
])
def test_why_not_proposes_the_figure_and_is_asked_about(car, line):
    # The "not" is the question's, and turns nothing down. Ray asks before he takes it.
    offer = read_offer(car.negotiation, line, 14600.0, 13000.0, known=KNOWN)
    assert offer is not None and (offer.value, offer.how, offer.clear) == (14200, "stated", False)


def test_a_question_asked_to_turn_the_price_down_closes_no_deal(car):
    state, _ = _play(car, ["I'll give you 13,000", "the comps say 13,500 to 14,200"])
    # Ray is at $14,600 and would take $14,200.
    assert begin_turn(car, state, "Okay, 14,200.", 3).kind == ACCEPT
    for line in ["Why would I pay 14,200?", "You think I'd pay 14,200?", "Who would pay 14,600 for this?"]:
        ruling = begin_turn(car, state, line, 3)
        assert ruling.kind == HOLD and ruling.offer is None and ruling.named is None, line


def test_somebody_being_paid_asks_whether_the_client_would_pay_and_means_it(fee):
    neg = fee.negotiation
    for line in ["Would you pay 1,500?", "Would you pay 1,500 for the extra pages?", "Could you do 1,500?"]:
        offer = read_offer(neg, line, 1000.0, 1800.0)
        assert offer is not None and (offer.value, offer.clear) == (1500, True), line
    # ...and turns a fee down the same way a buyer turns down a price.
    for line in ["Why would I do it for 1,000?", "Why would I take 1,000?", "You expect me to do it for 1,000?"]:
        assert read_offer(neg, line, 1000.0, 1800.0) is None, line


@pytest.mark.parametrize("line", NO_MOVE_MADE)
def test_a_move_not_made_is_no_offer(car, line):
    assert read_offer(car.negotiation, line, 14600.0, 13000.0, known=KNOWN) is None


def test_another_with_no_offer_of_the_buyers_own_can_only_be_asked_of_the_seller(car):
    offer = read_offer(car.negotiation, "Another 300.", 14600.0, None, known=KNOWN)
    assert (offer.value, offer.how, offer.clear) == (14300, "relative", True)


def test_nobody_raises_themselves_past_the_price_on_the_table(car):
    neg = car.negotiation
    # From $14,400, $200 more is Ray's own $14,600, and $300 more is no offer anybody makes.
    met = read_offer(neg, "I'll go 200 more.", 14600.0, 14400.0, known=KNOWN)
    assert (met.value, met.how, met.clear) == (14600, "relative", True)
    assert read_offer(neg, "I'll go 300 more.", 14600.0, 14400.0, known=KNOWN) is None


def test_the_buyers_own_raise_is_never_taken_as_a_price_they_did_not_offer(car):
    state, _ = _play(car, ["I'll give you 13,000", "the comps say 13,500 to 14,200"])
    assert state.position == 14600 and state.last_offer == 13000
    ruling = begin_turn(car, state, "I could go another 200.", 3)
    # $13,200: a better offer, which earns the next step. Not $14,400, which closes a deal.
    assert ruling.offer.value == 13200 and ruling.kind == COUNTER and ruling.figure == 14200
    state = finish_turn(car, state, ruling, ruling.fallback, []).state
    assert state.agreed is None and state.last_offer == 13200


def test_a_change_that_leaves_open_whose_it_is_gets_the_question(car):
    state, _ = _play(car, ["I'll give you 13,000", "the comps say 13,500 to 14,200"])
    ruling = begin_turn(car, state, "Another 300.", 3)
    assert ruling.offer is None and (ruling.named, ruling.asks) == (14300, 14300)
    assert ruling.kind == HOLD and ruling.fallback.endswith("Are you offering $14,300?")
    state = finish_turn(car, state, ruling, ruling.fallback, []).state
    # "No": the buyer says which they meant, and that is what is ruled on.
    meant = begin_turn(car, state, "No, I'll add 300.", 4)
    assert meant.offer.value == 13300 and meant.kind != ACCEPT
    # ...and the other answer: it was asked of Ray, who takes $14,300 over his next step.
    asked = begin_turn(car, state, "No, take another 300 off.", 4)
    assert asked.offer.value == 14300 and asked.kind == ACCEPT
    assert begin_turn(car, state, "Yes.", 4).kind == ACCEPT


def test_a_change_asked_for_by_somebody_being_paid_is_read_at_any_size(fee):
    neg = fee.negotiation
    # With the client at $600, $400 more is $1,000: not a fee of $400.
    for line, value in [
        ("Another 400 and we have a deal.", 1000), ("Come up 400.", 1000), ("I need 400 more.", 1000),
        ("400 more and I'm in.", 1000), ("Add 300.", 900), ("Add another 500 and I'll do it.", 1100),
    ]:
        offer = read_offer(neg, line, 600.0)
        assert offer is not None and (offer.value, offer.how, offer.clear) == (value, "relative", True), line
    # Coming down is the freelancer's own move, from the fee they last asked for.
    for line, value in [
        ("I can come down 300.", 1500), ("I'll knock 200 off.", 1600), ("I can take 300 off.", 1500),
        ("I could go 300 lower.", 1500), ("300 less, final.", 1500), ("I'll lower my fee by 300.", 1500),
    ]:
        offer = read_offer(neg, line, 1000.0, 1800.0)
        assert offer is not None and (offer.value, offer.how, offer.clear) == (value, "relative", True), line
        assert read_offer(neg, line, 1000.0, None) is None, line
    # "Another 500" from somebody being paid asks for more, whoever its subject is.
    for line in ["Another 500.", "I can do another 500.", "I'd do it for another 500."]:
        offer = read_offer(neg, line, 1000.0, 1800.0)
        assert offer is not None and (offer.value, offer.how, offer.clear) == (1500, "relative", True), line
    # Measured against something else, it asks for nothing.
    for line in ["It's 400 over my budget.", "That's 400 more than we agreed.", "That's 400 over the original scope."]:
        assert read_offer(neg, line, 600.0) is None, line
        assert read_offer(neg, line, 0.0) is None, line


@pytest.mark.parametrize("line, value", CHANGE_ASKED_FOR)
def test_a_change_asked_for_is_a_clear_offer(car, line, value):
    offer = read_offer(car.negotiation, line, 14600.0, 13000.0, known=KNOWN)
    assert offer is not None and (offer.value, offer.how, offer.clear) == (value, "relative", True)


@pytest.mark.parametrize("line", CHANGE_TOLD_OF)
def test_a_change_told_of_is_no_offer(car, line):
    assert read_offer(car.negotiation, line, 14600.0, 13000.0, known=KNOWN) is None


@pytest.mark.parametrize("line", CHANGE_LEFT_OPEN)
def test_a_change_the_words_leave_open_is_not_a_clear_offer(car, line):
    offer = read_offer(car.negotiation, line, 14600.0, 13000.0, known=KNOWN)
    assert offer is not None and (offer.value, offer.how, offer.clear) == (14100, "relative", False)


def test_a_change_asked_for_by_somebody_being_paid(fee):
    neg = fee.negotiation
    for line in ["Add another 200.", "Can you add 200?", "Bump it up 200.", "200 more and I'll start today.",
                 "Another 200.", "200 more is the price."]:
        offer = read_offer(neg, line, 1200.0)
        assert offer is not None and (offer.value, offer.clear) == (1400, True), line


def test_a_change_that_only_comes_up_is_asked_about_as_the_figure_it_comes_to(car):
    state, _ = _play(car, ["I'll give you 13,000", "the comps say 13,500 to 14,200"])
    ruling = begin_turn(car, state, "They knocked 500 off at CarMax.", 3)
    assert ruling.offer is None and (ruling.named, ruling.asks) == (14100, 14100)
    assert ruling.lines[0].startswith(
        "In the line below, the buyer mentions $14,100 without plainly offering it"
    )
    assert ruling.fallback.endswith("Are you offering $14,100?")


@pytest.mark.parametrize("line", [
    "Yes.", "Yeah, that's my offer.", "Correct.", "Okay.", "Yes, that is my offer for the car today.",
])
def test_a_yes_to_the_question(line):
    assert confirms(line)


@pytest.mark.parametrize("line", [
    "No.", "Yes?", "Yeah, maybe.", "Yes, I think so.", "Yeah, no.", "Right, I never said that.",
    "Yes, but only if you fix the chip.", "Sure, if you throw in the mats.",
    # Long enough to be about something else.
    "Yes I have been looking for a car like this one for a very long time now.",
])
def test_not_a_yes_to_the_question(line):
    assert not confirms(line)


def test_the_figure_the_line_ends_on_is_the_offer_and_a_second_one_leaves_it_open(car):
    neg = car.negotiation
    # Two figures that could each be the buyer's, and no word to say which.
    open_ = read_offer(neg, "13,400 or 13,800, somewhere in there.", 14600.0, 13000.0, known=KNOWN)
    assert open_ is not None and not open_.clear
    # The buyer's own verb of offer settles it, whatever else is mentioned.
    firm = read_offer(neg, "I'll give you 13,800, the Honda place wants 14,400.", 14600.0, 13000.0, known=KNOWN)
    assert (firm.value, firm.clear) == (13800, True)
    # So does a figure they conclude with.
    concluded = read_offer(neg, "It needs tires, 400, and brakes, 300, so 13,800.", 14600.0, 13000.0, known=KNOWN)
    assert (concluded.value, concluded.clear) == (13800, True)


def test_a_figure_that_only_comes_up_is_not_ruled_on(car):
    state, _ = _play(car, ["I'll give you 13,000", "the comps say 13,500 to 14,200"])
    assert state.position == 14600 and state.best_offer == 13000
    # $14,200 is Ray's next step: plainly offered, it is a deal at once.
    assert begin_turn(car, state, "14,200 and you fix the windshield chip.", 3).kind == ACCEPT
    # Brought up in passing it is no offer. Ray stays where he is, and asks.
    ruling = begin_turn(car, state, NAMED_IN_PASSING, 3)
    assert ruling.offer is None and (ruling.named, ruling.asks) == (14200, 14200)
    assert (ruling.kind, ruling.why, ruling.figure) == (HOLD, WHY_NAMED, None)
    assert ruling.forbid_accept and not ruling.accepted_in_words
    assert ruling.lines[:3] == (
        "In the line below, the buyer mentions $14,200 without plainly offering it, and gives you "
        "no new reason to move. A figure that only comes up is not an offer: do not agree to it, do "
        "not move toward it, and do not say the buyer offered it.",
        "Your price stays $14,600. Do not change it, and do not agree to any other figure. Say "
        "nothing about how much lower you can or cannot go.",
        'End your reply by asking the buyer plainly: "Are you offering $14,200?"',
    )
    # The line the character falls back on holds, and asks.
    assert ruling.fallback == "My price is $14,600. That is where I am. Are you offering $14,200?"
    assert check_reply(car, ruling, ruling.fallback, complete=True) is None
    # A reply that takes the figure, or moves to it, is caught...
    assert check_reply(car, ruling, "You've got yourself a deal.", complete=True) == (
        "the reply agrees to a deal the ruling does not grant"
    )
    assert check_reply(car, ruling, "I can do $14,200.", complete=True) == (
        "the reply offers $14,200; the only figure the ruling lets the character offer is $14,600"
    )
    # ...and so is a finished one that leaves the question out, which the engine then adds.
    held = "I hear you, but I'm at $14,600 on this one."
    assert check_reply(car, ruling, held) is None
    assert check_reply(car, ruling, held, complete=True) == (
        "the reply does not ask whether $14,200 is their offer"
    )
    assert repair_reply(car, ruling, held) == f"{held} Are you offering $14,200?"
    assert closing_words(car, ruling, held) == "Are you offering $14,200?"
    # Cut short, a reply that has said where Ray stands is owed the question
    # alone, and one that has not is owed the whole line.
    assert closing_words(car, ruling, held, cut=True) == "Are you offering $14,200?"
    assert closing_words(car, ruling, "I hear you.", cut=True) == ruling.fallback
    # The question may be put in the character's own words, of the figure or
    # right after it.
    for asked in [
        "So you saw an ad. Are you really offering $14,200?",
        "I'm at $14,600. Is $14,200 your offer?",
        "$14,200? Is that what you're offering?",
        "You mentioned $14,200. Is that your offer?",
    ]:
        assert check_reply(car, ruling, asked, complete=True) is None, asked
    # Two sentences on, "that" is no longer the buyer's figure.
    assert check_reply(car, ruling, "You mentioned $14,200. I'm at $14,600. Is that your offer?", complete=True) == (
        "the reply does not ask whether $14,200 is their offer"
    )

    result = finish_turn(car, state, ruling, ruling.fallback, [])
    after = result.state
    assert result.ending is None and after.agreed is None
    # Nothing moved, and nothing is held against the buyer as an offer made.
    assert (after.position, after.steps) == (state.position, state.steps)
    assert (after.last_offer, after.best_offer, after.anchor_offer) == (13000, 13000, 13000)
    row = after.rows[-1]
    assert (row["named"], row["asked_offer"]) == (14200, 14200) and "offer" not in row
    assert report(car, after, "Ray")["ledger"]["rows"][-1]["text"] == (
        "You mentioned $14,200 without plainly offering it, which is not an offer. Ray asked "
        "whether you were offering it, and nothing else changed."
    )


def test_a_yes_to_the_question_makes_the_figure_an_offer(car):
    state, _ = _play(car, ["I'll give you 13,000", "the comps say 13,500 to 14,200", NAMED_IN_PASSING])
    assert state.rows[-1]["asked_offer"] == 14200 and state.position == 14600
    # "Deal" after the question is a yes to it: the buyer's figure, not Ray's.
    for line in ["Yes.", "Yeah, that's my offer.", "Correct.", "Deal."]:
        yes = begin_turn(car, state, line, 4)
        assert yes.offer is not None and (yes.offer.value, yes.offer.how) == (14200, "confirmed"), line
        # Now it is an offer, and one Ray takes: it is his next step.
        assert (yes.kind, yes.figure, yes.accepted_in_words) == (ACCEPT, 14200, False), line
    assert yes.lines[0].startswith(
        "In the line below, the buyer offers $14,200, in answer to your question."
    )
    closed = finish_turn(car, state, yes, yes.fallback, [])
    assert (closed.ending, closed.state.agreed) == ("success", 14200)
    assert report(car, closed.state, "Ray")["ledger"]["rows"][-1]["text"] == (
        "Ray had asked whether $14,200 was your offer, and you said yes. You offered $14,200. Ray "
        "would have gone at least that far, and took it."
    )
    # A yes with a condition on it, a no and a question are not a yes.
    for line in [
        "Yes, but only if you fix the chip.", "Sure, if you throw in the mats.", "No.",
        "No, that's their price.", "Yes?", "Hmm, let me think.",
    ]:
        other = begin_turn(car, state, line, 4)
        assert other.offer is None and other.kind == HOLD, line
    # An offer made instead is an offer like any other: no step back from a
    # figure that was never offered.
    lower = begin_turn(car, state, "No, that's their price. I'll give you 13,600.", 4)
    assert (lower.offer.value, lower.why) == (13600, WHY_BETTER_OFFER)
    assert (lower.kind, lower.figure) == (COUNTER, 14200)
    assert "going backwards" not in lower.text


def test_a_yes_answers_only_a_question_the_character_just_asked(car):
    state, _ = _play(car, ["I'll give you 13,000", "the comps say 13,500 to 14,200"])
    ruling = begin_turn(car, state, NAMED_IN_PASSING, 3)
    # The question was never put: there is nothing for a yes to answer.
    silent = finish_turn(car, state, ruling, "I hear you, but I'm at $14,600 on this one.", []).state
    assert "asked_offer" not in silent.rows[-1]
    stray = begin_turn(car, silent, "Yes.", 4)
    assert stray.offer is None and stray.kind == HOLD
    assert report(car, silent, "Ray")["ledger"]["rows"][-1]["text"] == (
        "You mentioned $14,200 without plainly offering it, which is not an offer. Nothing changed."
    )
    # It was put, and a turn has gone by since.
    asked = finish_turn(car, state, ruling, ruling.fallback, []).state
    later, _ = _play(car, [])
    wait = begin_turn(car, asked, "Hmm, let me think.", 4)
    later = finish_turn(car, asked, wait, wait.fallback, []).state
    assert "asked_offer" not in later.rows[-1]
    late = begin_turn(car, later, "Yes.", 5)
    assert late.offer is None and late.kind == HOLD


def test_a_figure_that_only_comes_up_earns_nothing_until_it_is_offered(car):
    # It is no offer for any purpose: under Ray's next step it moves him no more than over it.
    start = initial_state(car)
    ruling = begin_turn(car, start, "This car is 13,400 all day.", 1)
    assert ruling.offer is None and (ruling.kind, ruling.why, ruling.asks) == (HOLD, WHY_NAMED, 13400)
    after = finish_turn(car, start, ruling, ruling.fallback, []).state
    assert (after.position, after.steps, after.last_offer, after.best_offer) == (15500, 0, None, None)
    # Said to be one, it is the buyer's first offer, and earns what a first offer earns.
    yes = begin_turn(car, after, "Yes.", 2)
    assert (yes.offer.value, yes.kind, yes.why, yes.figure) == (13400, COUNTER, "first_offer", 15000)


def test_a_reason_given_with_a_figure_that_only_comes_up_still_counts(car):
    state, _ = _play(car, ["I'll give you 13,000"])
    assert state.position == 15000
    ruling = begin_turn(car, state, "It books for 14,200, and the comps are lower.", 2)
    # The reason earns its step. The figure is still no offer, and Ray has
    # something to say without asking about it.
    assert ruling.offer is None and (ruling.named, ruling.asks) == (14200, None)
    assert (ruling.kind, ruling.why, ruling.figure, ruling.earned_by) == (COUNTER, "new_reason", 14600, "cited_comps")
    assert ruling.lines[0] == (
        "In the line below, the buyer mentions $14,200 without plainly offering it. A figure that "
        "only comes up is not an offer: do not agree to it, and do not say the buyer offered it."
    )
    after = finish_turn(car, state, ruling, ruling.fallback, []).state
    assert (after.position, after.last_offer, after.best_offer) == (14600, 13000, 13000)
    assert report(car, after, "Ray")["ledger"]["rows"][-1]["text"] == (
        "You mentioned $14,200 without plainly offering it, which is not an offer. You gave a new "
        "reason (cited comparable listings). Ray came down to $14,600."
    )


def test_a_figure_too_far_out_to_be_an_offer_is_not_asked_about(car):
    ruling = begin_turn(car, initial_state(car), "I owe 6,000 on my trade-in.", 1)
    assert ruling.offer is None and (ruling.named, ruling.asks) == (6000, None)
    assert (ruling.kind, ruling.why) == (HOLD, "nothing_new")
    assert not ruling.fallback.endswith("?")
    assert ruling.lines[0].startswith(
        "In the line below, the buyer mentions $6,000 without plainly offering it, and gives you "
        "no new reason to move."
    )
    # It is on the table to be talked about, in this reply and after it.
    assert check_reply(car, ruling, "You said $6,000 on the trade. I'm at $15,500.", complete=True) is None
    after = finish_turn(car, initial_state(car), ruling, ruling.fallback, []).state
    later = begin_turn(car, after, "So what now?", 2)
    assert check_reply(car, later, "You mentioned $6,000 on your trade. I'm at $15,500.", complete=True) is None


def test_a_figure_that_asks_nothing_of_the_character_is_not_asked_about(car):
    # Over Ray's own price, a figure that only comes up asks him for nothing.
    state, _ = _play(car, ["I'll give you 13,000", "the comps say 13,500 to 14,200"])
    ruling = begin_turn(car, state, "The budget is 14,800.", 3)
    assert ruling.offer is None and (ruling.named, ruling.asks) == (14800, None)
    assert (ruling.kind, ruling.why) == (HOLD, "nothing_new")


def test_a_figure_that_only_comes_up_once_the_last_offer_stands():
    lease = parse_logic(LEASE)
    state, _ = _play(lease, ["How about 1,500?", "Market listings are lower.", "I could sign a longer lease."])
    assert (state.position, state.plain_position, state.final_offered) == (1540, 1570, True)
    # Patricia has nothing left to give for any answer: she says where she
    # stands, and is told the figure is no offer.
    ruling = begin_turn(lease, state, "This place is 1,530 all day.", 4)
    assert ruling.offer is None and (ruling.named, ruling.asks) == (1530, None)
    assert ruling.kind == HOLD_FINAL
    assert ruling.lines[0] == (
        "In the line below, the tenant mentions $1,530 a month without plainly offering it. A "
        "figure that only comes up is not an offer: do not agree to it, and do not say the tenant "
        "offered it."
    )
    assert check_reply(lease, ruling, ruling.fallback, complete=True) is None


def test_a_yes_with_another_figure_in_the_line_closes_nothing(car):
    # "Deal", and a figure that is not Ray's: a deal at which of the two?
    state, _ = _play(car, ["I'll give you 13,000", "the comps say 13,500 to 14,200"])
    ruling = begin_turn(car, state, "Okay, deal. That's 14,200 out the door, right?", 3)
    assert not ruling.accepted_in_words and ruling.offer is None
    assert (ruling.kind, ruling.asks) == (HOLD, 14200)
    # The same of a yes to Ray's question that brings up a figure of its own:
    # the yes is not taken for the figure he asked about.
    asked = finish_turn(car, state, ruling, ruling.fallback, []).state
    assert asked.rows[-1]["asked_offer"] == 14200
    both = begin_turn(car, asked, "Yes. This car is 13,900 all day.", 4)
    assert both.offer is None and both.kind == HOLD and (both.named, both.asks) == (13900, 13900)


def test_a_figure_that_only_comes_up_once_the_character_is_at_the_buyers_own(car):
    # Ray has come to the figure the buyer asked for. What he says then is
    # that he is there: he does not ask about a figure that only came up.
    state, rulings = _play(car, ["I'll give you 14,800", "the comps say 13,500 to 14,200"])
    assert (state.position, state.last_offer) == (14800, 14800)
    ruling = begin_turn(car, state, NAMED_IN_PASSING, 3)
    assert ruling.offer is None and (ruling.named, ruling.asks) == (14200, None)
    assert (ruling.kind, ruling.why) == (HOLD, WHY_MET)
    assert not ruling.fallback.endswith("?") or "14,200" not in ruling.fallback


def test_the_characters_own_price_is_taken_only_on_words_that_agree(car):
    state, _ = _play(car, ["I'll give you 13,000", "the comps say 13,500 to 14,200"])
    assert state.position == 14600
    for line in [
        "Okay, 14,600 then.", "Fine, 14,600.", "14,600 works.", "14,600 is fair.",
        "14,600 and you've got a deal.", "14,600 it is.", "Okay, 14,600 out the door.",
        "Would you take 14,600?",
    ]:
        assert begin_turn(car, state, line, 3).kind == ACCEPT, line
    # A yes, and the figure said of something else: nothing is taken.
    for line in ["Okay, so it was 14,600 yesterday.", "Sure, 14,600 was last week."]:
        assert read_offer(car.negotiation, line, 14600.0, 13000.0, known=KNOWN) is None, line
        assert begin_turn(car, state, line, 3).kind == HOLD, line
    # Said back as a question, or with no more than a tag after it, it asks
    # what the price is. Speech has no question marks to tell the two apart,
    # and a deal cannot be undone.
    for line in [
        "14,600 out the door?", "So that's 14,600 out the door?", "14,600 cash?", "14,600?",
        "14,600 out the door.", "So 14,600 out the door.", "So 14,600 is the price.",
        "14,600 is the price.", "Is 14,600 fair?", "Is 14,600 doable?", "14,600.",
    ]:
        ruling = begin_turn(car, state, line, 3)
        assert ruling.kind == HOLD and ruling.offer is None and ruling.asks is None, line


# ---------------------------------------------------------------------------
# When the character comes to the player's own figure
# ---------------------------------------------------------------------------


def test_the_ruling_says_where_the_figure_stands_against_every_other(car):
    # The comparison a model gets wrong when it is left to make it: a seller
    # at $14,600 who has been shown comparable sales of $13,500 to $14,200
    # calls the price "within the range". Every figure in that sentence is
    # one the character may say, so the reply check passes it. The ruling
    # therefore states the comparison itself, each turn, for every figure on
    # the table.
    state, rulings = _play(car, ["I'll give you 13,000", "the comps say 13,500 to 14,200"])
    assert state.position == 14600
    first, second = rulings[0][0], rulings[1][0]
    assert first.lines[-1] == (
        "$15,000 is HIGHER than $13,000, $13,500 and $14,200, and LOWER than $15,500. Say "
        "nothing that puts it anywhere else: not inside a range it is outside, not under a "
        "figure it is over."
    )
    assert second.lines[-1].startswith(
        "$14,600 is HIGHER than $13,000, $13,500 and $14,200, and LOWER than $15,000 and $15,500."
    )
    # Holding says it too: the price has not moved, and neither has where it stands.
    hold = begin_turn(car, state, "Come on, that's still a lot.", 3)
    assert hold.kind == HOLD
    assert hold.lines[-1].startswith(
        "$14,600 is HIGHER than $13,000, $13,500 and $14,200, and LOWER than $15,000 and $15,500."
    )
    # Every figure it names is one already listed as on the table: it adds no number.
    for ruling in (first, second, hold):
        listed = ruling.lines[-2]
        for figure in re.findall(r"\$\d[\d,]*\d", ruling.lines[-1]):
            assert figure in listed, (figure, listed)


def test_a_figure_with_nothing_to_stand_against_gets_no_comparison(unpaid):
    # Nothing on the table yet, and no figure in the facts the character may
    # say: there is nothing to compare, so the ruling ends where it did.
    state = initial_state(unpaid)
    ruling = begin_turn(unpaid, state, "Hi Marcus, thanks for making time.", 1)
    assert not any("HIGHER than" in line or "LOWER than" in line for line in ruling.lines)


def test_a_step_stops_at_the_figure_the_player_asked_for(unpaid):
    # An ask of $1,400 stands while reasons walk Marcus up: $600, $1,000, and
    # then not the $1,500 on his ladder but the $1,400 he was asked for.
    state, rulings = _play(unpaid, [
        "I'd need fourteen hundred for those pages.", "It's outside the contract.",
    ])
    assert state.position == 1000 and state.last_offer == 1400
    # An ordinary step says the step and nothing else.
    assert rulings[1][0].lines == (
        "In the line below, the developer names no fee.",
        "Your move: come up from $600 to $1,000. Say the figure $1,000 in your reply, as a "
        "concession you would rather not make. Say nothing about how much higher you can or "
        "cannot go.",
        "The only fee you may offer or agree to in this reply: $1,000. Figures already on the "
        "table, which you may mention but not offer: $600, $1,400. Say no other fee figure, and do "
        "no arithmetic of your own.",
        "$1,000 is HIGHER than $600, and LOWER than $1,400. Say nothing that puts it anywhere "
        "else: not inside a range it is outside, not under a figure it is over.",
    )
    step = begin_turn(unpaid, state, "It's twenty hours of work.", 3)
    assert (step.kind, step.figure, step.meets) == (COUNTER, 1400, True)
    assert step.lines == (
        "In the line below, the developer names no fee.",
        "Your move: come up from $1,000 to $1,400. Say the figure $1,400 in your reply, as a "
        "concession you would rather not make.",
        "That is the fee the developer asked for, and you go no further than it. Say that it is "
        "their own figure, and ask the developer to confirm the deal.",
        "The only fee you may offer or agree to in this reply: $1,400. Figures already on the "
        "table, which you may mention but not offer: $1,000, $600. Say no other fee figure, and do "
        "no arithmetic of your own.",
        "$1,400 is HIGHER than $600 and $1,000. Say nothing that puts it anywhere else: not "
        "inside a range it is outside, not under a figure it is over.",
    )
    assert check_reply(unpaid, step, "Okay. Fourteen hundred, like you asked. Does that work?", complete=True) is None
    assert check_reply(unpaid, step, "Okay, I can do $1,500.", complete=True) is not None
    closed = finish_turn(unpaid, state, step, step.fallback, [])
    assert closed.state.position == 1400 and closed.state.steps == 3
    assert report(unpaid, closed.state)["ledger"]["rows"][-1]["text"] == (
        "You gave a new reason (cited the hours). The character came up to $1,400. That was the "
        "fee you had asked for, and the step stopped there."
    )
    assert position_lines(unpaid, closed.state)[1] == (
        "The developer's last offer: $1,400. You have come to it: all that is left is their yes."
    )


def test_a_reason_takes_the_character_no_further_than_the_players_own_figure(unpaid):
    state, _ = _play(unpaid, [
        "I'd need fourteen hundred for those pages.", "It's outside the contract.", "It's twenty hours of work.",
    ])
    assert state.position == 1400 == state.last_offer and "cited_hours" in state.spent
    # The ladder is spent and a reason would buy the last offer, $2,000. He
    # is at the figure he was asked for, so he stays there.
    block = json.loads(json.dumps(UNPAID))
    block["moves"].append({"id": "other_work", "label": "Has other work", "detect": {"phrases": ["another client"]}})
    block["negotiation"]["concede_on"].append("other_work")
    block["negotiation"]["final"]["concede_on"].append("other_work")
    logic = parse_logic(block, variables=["deal_progress", "concession_level"])
    hold = begin_turn(logic, state, "I do have another client waiting.", 4)
    assert (hold.kind, hold.why, hold.figure, hold.earned_by) == (HOLD, "already_met", None, None)
    assert hold.lines[:2] == (
        "In the line below, the developer names no new fee.",
        "You are already at the fee the developer asked for: $1,400. Say that it is their own "
        "figure, and ask whether you have a deal. Do not change it, and do not agree to any other "
        "figure. Say nothing about how much higher you can or cannot go.",
    )
    # A new figure would still move him, so that he can go no higher is not his to say.
    assert hold.more_to_give
    assert find_problem(
        logic, hold, "$1,400 is your own figure, and it's as high as I go.", complete=True
    ).code == "false_limit"
    held = finish_turn(logic, state, hold, hold.fallback, [])
    assert held.state.position == 1400 and "other_work" not in held.state.spent
    assert report(logic, held.state)["ledger"]["rows"][-1]["text"] == (
        "The character was already at $1,400, the fee you had asked for, and went no further. "
        "It took a yes, or a new figure from you."
    )
    # A new figure is a new ask: with the reason said again, it is measured afresh.
    more = begin_turn(logic, held.state, "Then I need eighteen hundred. I have another client waiting.", 5)
    assert (more.kind, more.figure) == (ACCEPT, 1800)


@pytest.mark.parametrize(
    "line",
    [
        "Perfect, I'll send the change order over today.",
        "Great, thanks Marcus.",
        "Fourteen hundred.",
        "Sounds good to me.",
        "Deal.",
    ],
)
def test_a_handshake_is_read_readily_once_the_figures_match(unpaid, line):
    state, _ = _play(unpaid, [
        "I'd need fourteen hundred for those pages.", "It's outside the contract.", "It's twenty hours of work.",
    ])
    assert state.position == 1400 == state.last_offer and state.agreed is None
    yes = begin_turn(unpaid, state, line, 4)
    assert (yes.kind, yes.figure) == (ACCEPT, 1400), line
    closed = finish_turn(unpaid, state, yes, yes.fallback, [])
    assert closed.state.agreed == 1400 and closed.state.outcome["id"] == "under"


@pytest.mark.parametrize(
    "line",
    [
        "Hmm, actually I don't think that's enough.",
        "Great, but only if it's paid up front.",
        "Is that really all you have?",
        "Let me think about it.",
        "That's good to know. I still need more.",
        "Thanks for explaining. I'll talk to my partner and get back to you.",
        "Okay. I was hoping for something better, honestly.",
        "Sure, maybe.",
    ],
)
def test_an_objection_is_not_a_handshake_even_when_the_figures_match(unpaid, line):
    state, _ = _play(unpaid, [
        "I'd need fourteen hundred for those pages.", "It's outside the contract.", "It's twenty hours of work.",
    ])
    assert begin_turn(unpaid, state, line, 4).kind != ACCEPT, line


def test_a_loose_yes_closes_nothing_while_the_figures_differ(unpaid, car):
    state, _ = _play(unpaid, ["I'd need fourteen hundred for those pages."])
    assert state.position == 600 and state.last_offer == 1400
    assert begin_turn(unpaid, state, "Great, thanks Marcus.", 2).kind == HOLD
    state, _ = _play(car, ["I'll give you 13,000"])
    assert begin_turn(car, state, "Perfect, sounds good.", 2).kind == HOLD


def test_a_deal_at_nothing_is_told_in_words(unpaid):
    state = initial_state(unpaid)
    caved = begin_turn(unpaid, state, "Sure, I can do that.", 1)
    closed = finish_turn(unpaid, state, caved, caved.fallback, [])
    assert report(unpaid, closed.state)["ledger"]["verdict"] == (
        "You agreed to it for nothing. The character would have gone to $2,000: $2,000 was still there."
    )


# ---------------------------------------------------------------------------
# Meters of a conversation with no negotiation
# ---------------------------------------------------------------------------

CALL = {
    "summary": "Jordan's no gives way to the warranty, then to proof, then to a choice.",
    "moves": [
        {"id": "cited_warranty", "label": "Cited the warranty", "detect": {"phrases": ["warranty"]}},
        {"id": "gave_proof", "label": "Gave proof of purchase", "detect": {"phrases": ["receipt"]}},
        {"id": "chose", "label": "Chose a remedy", "detect": {"phrases": ["refund", "replacement"]}},
        {"id": "thanked", "label": "Said thank you", "detect": {"phrases": ["thank you", "thanks"]}},
    ],
    "stages": [
        {"id": "hear", "label": "The problem", "instruction": "Listen.", "advance_on": ["any_reply"]},
        {
            "id": "policy", "label": "Store policy", "instruction": "State the 90-day window.",
            "advance_on": ["cited_warranty"], "withhold": ["refund"], "line": "It is past the 90 days.",
        },
        {
            "id": "verify", "label": "Checking the claim", "instruction": "Ask for the receipt.",
            "advance_on": ["gave_proof"], "counts_earlier": True,
        },
        {
            "id": "resolve", "label": "Resolution", "instruction": "Offer a refund or a replacement.",
            "advance_on": ["chose"], "ends": "success",
        },
    ],
    "success_requires": ["thanked", {"move": "gave_proof", "at_least": 2}],
    "meters": {
        "progress": "stage_progress",
        "conceded": {"stages": ["policy", "verify"]},
        "courtesy": {"move": "thanked", "of": 2},
        "earned": "requirements_met",
    },
}
CALL_VARIABLES = ["progress", "conceded", "courtesy", "earned"]


def test_meters_follow_the_stages_and_moves_on_record():
    logic = parse_logic(CALL, variables=CALL_VARIABLES)
    assert logic.derived_variables == CALL_VARIABLES
    state = initial_state(logic)
    seen = []
    for turn, line in enumerate([
        "My blender broke.",                         # the problem is heard: stage 1 of 4 done
        "That's not fair, thanks for nothing.",      # still on the policy
        "It has a one-year warranty.",               # the policy gives way
        "I have the receipt here. Thank you.",       # proof: on to the resolution
        "The refund, please. Here is the receipt.",  # the last stage
    ], start=1):
        ruling = begin_turn(logic, state, line, turn)
        result = finish_turn(logic, state, ruling, "Understood.", [])
        state = result.state
        seen.append(result.variables)
    assert seen == [
        {"progress": 25, "conceded": 0, "courtesy": 0, "earned": 0},
        {"progress": 25, "conceded": 0, "courtesy": 50, "earned": 50},
        {"progress": 50, "conceded": 50, "courtesy": 50, "earned": 50},
        {"progress": 75, "conceded": 100, "courtesy": 100, "earned": 75},
        {"progress": 100, "conceded": 100, "courtesy": 100, "earned": 100},
    ]
    assert state.outcome["ending"] == "success"


@pytest.mark.parametrize(
    "meters, variables, message",
    [
        ({"progress": "stage_progress"}, ["other"], "is not a variable in state.variables"),
        ({"progress": "gap_closed"}, None, "must be stage_progress, requirements_met"),
        ({"progress": {"stages": ["nowhere"]}}, None, "names the stage 'nowhere'"),
        ({"progress": {"stages": []}}, None, "must name at least one stage"),
        ({"progress": {"move": "bowed"}}, None, "names the move 'bowed'"),
        ({"progress": {"move": "thanked", "of": 0}}, None, "must be a whole number of 1 or more"),
        ({"progress": {"move": "thanked", "at_least": 2}}, None, "is not a key the engine reads here"),
    ],
)
def test_meters_are_checked_when_the_block_loads(meters, variables, message):
    block = json.loads(json.dumps(CALL))
    block["meters"] = meters
    with pytest.raises(LogicError) as error:
        parse_logic(block, variables=variables)
    assert message in str(error.value)


def test_a_meter_needs_what_it_counts():
    block = json.loads(json.dumps(CALL))
    del block["stages"], block["success_requires"]
    block["meters"] = {"progress": "stage_progress"}
    with pytest.raises(LogicError, match="counts stages, and this block has none"):
        parse_logic(block)
    block["meters"] = {"earned": "requirements_met"}
    with pytest.raises(LogicError, match="this block lists nothing"):
        parse_logic(block)
    with pytest.raises(LogicError, match="belongs in negotiation.meters here"):
        parse_logic({**CAR, "meters": {"deal_progress": "stage_progress"}})


@pytest.mark.parametrize(
    "change, where",
    [
        (lambda b: b["moves"][0].update(label="Cited your warranty"), ".moves[0].label"),
        (lambda b: b["moves"][1].update(label="Showed you had the receipt"), ".moves[1].label"),
        (lambda b: b.update(facts=[{"id": "rent", "label": "Your current rent", "value": 1450, "unit": "usd"}]), ".facts[0].label"),
    ],
)
def test_a_label_both_sides_read_names_nobody_you(change, where):
    block = json.loads(json.dumps(CALL))
    change(block)
    with pytest.raises(LogicError) as error:
        parse_logic(block, variables=CALL_VARIABLES)
    assert where in str(error.value) and 'says "you"' in str(error.value)


def test_you_is_fine_where_only_the_player_reads_it():
    block = json.loads(json.dumps(CALL))
    # "Said thank you" names nobody; a figure of the player's own is on the
    # brief alone; a private one is in the debrief alone.
    block["facts"] = [
        {"id": "budget", "label": "Your budget", "value": 90, "unit": "usd", "sayable": False},
        {"id": "limit", "label": "What you never saw", "value": 150, "unit": "usd", "visibility": "private"},
    ]
    logic = parse_logic(block, variables=CALL_VARIABLES)
    assert logic.move("thanked").label == "Said thank you"
    assert [f.label for f in logic.facts] == ["Your budget", "What you never saw"]


def test_an_ending_can_have_the_characters_own_last_line():
    block = json.loads(json.dumps(CALL))
    block["numbers"] = {"strict_money": True, "fallback": "Let me check that."}
    block["facts"] = [{"id": "paid", "label": "Paid", "value": 89.99, "unit": "usd"}]
    block["moves"].append({"id": "threatened", "label": "Made a threat", "detect": {"phrases": ["lawyer"]}})
    block["fail_on"] = ["threatened"]
    block["endings"] = {
        "success": {"label": "Settled", "line": ["All done. Thank you for calling.", "That is sorted for you."]},
        "failure": {"label": "Call ended", "line": "I can't continue this call. Goodbye."},
    }
    logic = parse_logic(block, variables=CALL_VARIABLES)
    assert lint_lines(logic) == []
    state, rulings = _play(logic, ["It broke.", "It has a warranty.", "Here is the receipt."])
    last = begin_turn(logic, state, "The refund, thanks. Here's the receipt again.", 4)
    assert last.closes and last.ends == "success"
    assert last.fallback in ("All done. Thank you for calling.", "That is sorted for you.")
    # The model is told what its own closing line should amount to.
    assert last.lines[1] == (
        "This is the last line of the conversation, and it has gone the player's way. Close it in "
        "one or two sentences, in character. Ask no question and raise nothing new. What you say "
        'should amount to this: "All done. Thank you for calling."'
    )
    # A closing line that invents a sum is replaced by the scenario's own.
    assert repair_reply(logic, last, "Done, plus a $20 credit for your trouble.") == last.fallback
    # A failure decided by code gets its own line too.
    angry = begin_turn(logic, initial_state(logic), "You'll hear from my lawyer.", 1)
    assert angry.ends == "failure" and angry.fallback == "I can't continue this call. Goodbye."
    # Without one, a staged conversation with a figure check falls back as before.
    del block["endings"]
    plain = parse_logic(block, variables=CALL_VARIABLES)
    assert begin_turn(plain, state, "The refund, thanks. Here's the receipt again.", 4).fallback == "Let me check that."


def test_a_closing_line_is_held_to_the_figure_check():
    block = json.loads(json.dumps(CALL))
    block["numbers"] = {"strict_money": True}
    block["endings"] = {"success": {"label": "Settled", "line": "Done: $120 is on its way to you."}}
    problems = lint_lines(parse_logic(block, variables=CALL_VARIABLES))
    assert len(problems) == 1 and problems[0].startswith("endings.success.line[0]")


def test_a_decision_is_not_made_by_asking_about_it():
    block = json.loads(json.dumps(CALL))
    block["moves"][2]["detect"]["unless_asked"] = True
    logic = parse_logic(block, variables=CALL_VARIABLES)
    assert "chose" not in find_moves(logic, "Is the replacement the same model?")
    assert "chose" not in find_moves(logic, "Would the refund go to my card? It was $89.99.")
    assert "chose" in find_moves(logic, "Is it the same model? Then the replacement, please.")
    assert "chose" in find_moves(logic, "The refund. It was $89.99, right?")
    assert "chose" in find_moves(logic, "I'll take the refund")
    # Without the switch a phrase counts wherever it is said.
    assert "chose" in find_moves(parse_logic(CALL, variables=CALL_VARIABLES), "Is the replacement the same model?")


@pytest.mark.parametrize("switch", ["unless_asked", "unless_negated"])
def test_a_switch_on_phrases_needs_phrases(switch):
    block = json.loads(json.dumps(CALL))
    block["moves"][0] = {
        "id": "cited_warranty", "label": "Cited the warranty", "description": "Says it is under warranty.",
        "detect": {"model": True, switch: True},
    }
    with pytest.raises(LogicError, match="has no effect without phrases"):
        parse_logic(block, variables=CALL_VARIABLES)


# ---------------------------------------------------------------------------
# A question that is asked unless it has been answered, and not for ever
# ---------------------------------------------------------------------------

MEETING = {
    "summary": "Diane asks for the number unless she has it, twice at most, then decides.",
    "moves": [
        {"id": "named_number", "label": "Named a number", "detect": {"number": "money_or_percent"}},
        {"id": "gave_basis", "label": "Gave a source", "detect": {"phrases": ["survey"]}},
    ],
    "stages": [
        {"id": "case", "label": "The case", "instruction": "Ask for the case.", "advance_on": ["any_reply"]},
        {
            "id": "number", "label": "The number", "instruction": "Ask for a number.",
            "follow_up": "Ask once more.", "advance_on": ["named_number", "any_reply"],
            "after_replies": 2, "counts_earlier": True,
        },
        {
            "id": "basis", "label": "The basis", "instruction": "Ask where it comes from.",
            "advance_on": ["gave_basis", "any_reply"], "counts_earlier": True,
        },
        {"id": "decision", "label": "Decision", "instruction": "Push back once.", "advance_on": ["any_reply"], "ends": "success"},
    ],
    "success_requires": ["named_number", "gave_basis"],
}


def test_an_ask_is_a_sum_or_a_percentage_however_it_is_put():
    logic = parse_logic(MEETING)
    for line in [
        "I'd like to move to 98k.", "I'm asking for ninety-eight thousand.", "$98,000 a year.",
        "A twelve percent raise.", "About fifteen percent above what I'm paid now.", "I want 10% more.",
    ]:
        assert find_moves(logic, line) == ["named_number"], line
    for line in [
        "I led the migration with six teams and onboarded two new hires in 2024.",
        "The original estimate was a twelve-week project; we shipped in nine.",
        "I deserve more.",
    ]:
        assert find_moves(logic, line) == [], line


def test_a_question_already_answered_is_not_asked():
    logic = parse_logic(MEETING)
    # The number and its source in one breath: both questions are skipped.
    state, played = _stage_play(logic, ["I'm asking for 98k, going by a salary survey."])
    assert _stages(played) == [3] and played[0][0].stage_done_by == "any_reply"
    # The number alone: she asks only for the source.
    state, played = _stage_play(logic, ["I'm asking for 98k."])
    assert _stages(played) == [2]


def test_a_question_is_not_asked_for_ever():
    logic = parse_logic(MEETING)
    state, played = _stage_play(logic, [
        "I've done a lot.", "I just think I deserve more.", "I don't have a number.", "It's what I'm worth.", "Okay.",
    ])
    # Asked, asked once more, then on to the source (asked once), then the decision.
    assert _stages(played) == [1, 1, 2, 3, 3]
    assert played[1][0].lines[1] == "Ask once more."
    last, result = played[-1]
    assert last.closes and last.ends == "failure" and last.unearned == ("named_number", "gave_basis")
    assert result.ending == "failure"


def test_counting_earlier_needs_a_move_to_count():
    block = json.loads(json.dumps(MEETING))
    block["stages"][0]["counts_earlier"] = True
    with pytest.raises(LogicError, match="there is no move to have made earlier"):
        parse_logic(block)


# ---------------------------------------------------------------------------
# An invitation: a frame and a plan in one sentence, earned before it counts
# ---------------------------------------------------------------------------

INVITE = {
    "summary": "Jordan says yes only after real curiosity, twice.",
    "moves": [
        {"id": "curious", "label": "Showed real curiosity about Jordan", "detect": {"phrases": ["you reading", "how did you"]}},
        {
            "id": "asked_out", "label": "Asked Jordan out",
            "detect": {
                "phrases": ["get coffee", "grab a coffee", "hang out"],
                "with": ["sometime", "thursday", "with me"],
                "unless_negated": True,
            },
        },
    ],
    "stages": [
        {
            "id": "talk", "label": "Getting talking", "instruction": "Chat.",
            "advance_on": ["asked_out"], "needs": [{"move": "curious", "at_least": 2}],
            "unmet": "A soft not yet.",
            "unmet_line": ["Ha, maybe. Ask me again when we've talked.", "I don't really know you yet."],
            "withhold": ["i'd like that"],
            "line": ["What do you usually get?"],
        },
        {
            "id": "answer", "label": "Jordan's answer", "instruction": "Say yes.",
            "advance_on": ["any_reply"], "ends": "success", "line": "Yeah. I'd like that.",
        },
    ],
    "fail_on": [{"move": "asked_out", "at_least": 3}],
    "endings": {
        "success": {"label": "Jordan said yes", "line": "See you Thursday."},
        "failure": {"label": "Jordan wrapped it up", "line": "I should get going."},
    },
}


@pytest.mark.parametrize("line", [
    "Would you want to grab a coffee after class on Thursday?",
    "We should get coffee sometime.",
    "Do you want to hang out with me this weekend?",
])
def test_an_invitation_is_a_frame_and_a_plan_in_one_sentence(line):
    assert find_moves(parse_logic(INVITE), line) == ["asked_out"]


@pytest.mark.parametrize("line", [
    "Do you usually get coffee after class?",           # a habit, no plan
    "I'm going to get coffee. See you Thursday.",        # two sentences, no invitation
    "Thursday is the worst day for this line.",
    "I'm not asking you to get coffee with me.",         # said, and denied
])
def test_either_half_alone_invites_nobody(line):
    assert find_moves(parse_logic(INVITE), line) == []


def test_with_needs_phrases():
    block = json.loads(json.dumps(INVITE))
    del block["moves"][1]["detect"]["phrases"]
    del block["moves"][1]["detect"]["unless_negated"]
    block["moves"][1]["detect"]["model"] = True
    block["moves"][1]["description"] = "Invites Jordan out."
    with pytest.raises(LogicError, match="has no effect without phrases"):
        parse_logic(block)


def test_an_ask_that_has_not_been_earned_has_its_own_line():
    logic = parse_logic(INVITE)
    state = initial_state(logic)
    first = begin_turn(logic, state, "We should get coffee sometime.", 1)
    assert first.asked == "asked_out" and first.missing == ("curious",)
    assert first.fallback == "Ha, maybe. Ask me again when we've talked."
    assert first.lines[1] == (
        "In the line below, the player asked Jordan out. It does not count yet. What had to "
        "come first, and has not: showed real curiosity about Jordan, on 2 turns."
    )
    state = finish_turn(logic, state, first, first.fallback).state
    second = begin_turn(logic, state, "Come on, hang out with me.", 2)
    assert second.fallback == "I don't really know you yet."
    # Without an ask, the stage's ordinary line.
    assert begin_turn(logic, state, "Nice weather.", 2).fallback == "What do you usually get?"


def test_an_unmet_line_is_held_to_what_the_stage_withholds():
    block = json.loads(json.dumps(INVITE))
    block["stages"][0]["unmet_line"] = ["Sure, I'd like that."]
    with pytest.raises(LogicError, match="unmet_line.*withholds"):
        parse_logic(block)
    block = json.loads(json.dumps(INVITE))
    del block["stages"][0]["needs"]
    del block["stages"][0]["unmet"]
    with pytest.raises(LogicError, match="unmet_line.*has no effect without needs"):
        parse_logic(block)


def test_a_line_that_ends_the_conversation_moves_it_nowhere():
    logic = parse_logic(INVITE)
    state, played = _stage_play(logic, [
        "We should get coffee sometime.", "Hang out with me sometime?",
        "What are you reading?", "How did you get into that?",
        "So: get coffee with me Thursday?",
    ])
    last, result = played[-1]
    # The third ask ends it, although by now it had been earned.
    assert last.ends == "failure" and last.stage == 0 and last.stage_done_by is None
    assert last.lines == (
        "In the line below, the player asked Jordan out, and not for the first time. "
        "That ends the conversation.",
        "This is the last line of the conversation: it ends here, and not the player's way. "
        'Say so in one or two sentences, in character. Ask no question. What you say should '
        'amount to this: "I should get going."',
    )
    assert last.fallback == "I should get going."
    assert result.ending == "failure" and state.outcome["failed_on"] == "Asked Jordan out"
    rows = report(logic, state)["stage_rows"]
    assert rows[-1]["text"] == (
        "You did this: asked Jordan out, for the third time. That ended the conversation."
    )


def test_an_objective_is_done_once_it_has_been_made_as_often_as_asked():
    logic = parse_logic(INVITE)
    state, _ = _stage_play(logic, ["What are you reading?"])
    curious = public_view(logic, state)["objectives"][0]
    assert (curious["count"], curious["needed"], curious["done"], curious["required"]) == (1, 2, False, True)
    state, _ = _stage_play(logic, ["What are you reading?", "How did you get into that?"])
    curious, asked = public_view(logic, state)["objectives"]
    assert (curious["count"], curious["needed"], curious["done"]) == (2, 2, True)
    assert (asked["needed"], asked["done"], asked["required"]) == (1, False, False)


# ---------------------------------------------------------------------------
# A bill the engine keeps
# ---------------------------------------------------------------------------

CAFE = {
    "summary": "The simulator keeps the bill, not Rosa.",
    "moves": [
        {"id": "ordered", "label": "Ordered from the menu", "detect": {"order": True}},
        {"id": "asked_question", "label": "Asked Rosa a question", "detect": {"question": True}},
        {"id": "asked_bill", "label": "Asked for the bill", "detect": {"phrases": ["cuánto es", "la cuenta"]}},
    ],
    "order": {
        "unit": "eur",
        "items": [
            {"id": "cafe_solo", "label": "café solo", "price": 1.40, "phrases": ["café solo"], "counts_as": "ordered"},
            {"id": "cafe_con_leche", "label": "café con leche", "price": 1.80, "phrases": ["café con leche", "cafés con leche"], "counts_as": "ordered"},
            {"id": "te", "label": "té", "price": 1.60, "phrases": ["un té", "el té", "tés"], "counts_as": "ordered"},
            {"id": "cruasan", "label": "cruasán", "price": 1.80, "phrases": ["cruasán", "cruasanes"], "counts_as": "ordered"},
            {"id": "tarta", "label": "tarta de queso", "price": 3.50, "phrases": ["tarta de queso", "tarta"], "counts_as": "ordered"},
        ],
        "frames": ["quisiera", "quiero", "me pone", "puedo tomar"],
        "bill_on": "asked_bill",
        "lines": {"bill": ["Son {total}, por favor."]},
    },
    "stages": [
        {
            "id": "counter", "label": "At the counter", "instruction": "Serve the customer.",
            "advance_on": ["asked_bill"], "needs": ["ordered"],
            "unmet": "Nothing has been ordered: say so.", "unmet_line": "Todavía no has pedido nada.",
            "line": "¿Algo más?",
        },
        {
            "id": "pay", "label": "Paying", "instruction": "Give the bill.", "follow_up": "Answer briefly.",
            "advance_on": ["any_reply"], "after_replies": 2, "ends": "success", "line": "Cuando quieras.",
        },
    ],
    "success_requires": ["ordered", "asked_question"],
    "endings": {"success": {"label": "A good visit", "line": "¡Hasta luego!"}},
}


def _order(line, offered=None):
    return read_order(parse_logic(CAFE).order, line, offered)


@pytest.mark.parametrize("line, expected", [
    ("Quisiera un café con leche, por favor.", [("cafe_con_leche", 1)]),
    ("Un cafe con leche y dos cruasanes.", [("cafe_con_leche", 1), ("cruasan", 2)]),   # no accents
    ("Vale, quiero uno cruasán también, por favor.", [("cruasan", 1)]),               # a learner's slip
    ("¿Me pone un café con leche?", [("cafe_con_leche", 1)]),                         # a question that orders
    ("¿Puedo tomar un té?", [("te", 1)]),
    ("Vale, el cruasán entonces, por favor.", [("cruasan", 1)]),                      # little else said
    ("La tarta de queso.", [("tarta", 1)]),
    ("Un té.", [("te", 1)]),
    ("Otro café con leche, por favor.", [("cafe_con_leche", 1)]),
    ("No, un café con leche mejor.", [("cafe_con_leche", 1)]),                        # "no," declines something else
    ("Hola. Quiero la tarta. Gracias.", [("tarta", 1)]),
])
def test_what_a_line_puts_on_the_bill(line, expected):
    assert _order(line) == expected


@pytest.mark.parametrize("line", [
    "¿Cuánto cuesta un cruasán?",                    # asks the price
    "¿Tienen tarta de queso?",                       # asks whether there is any
    "¿Eso es un cruasán?",                           # a quantity, no order
    "¿La tarta de queso es casera, por favor?",      # an order word, no quantity
    "No quiero el cruasán.",                         # turned down
    "Gracias por el cruasán, está muy bueno.",       # thanks
    "El café con leche está muy bueno.",             # an opinion
    "Te quiero preguntar una cosa.",                 # "te" is not tea
    "Sí, por favor.",                                # nothing was offered
])
def test_what_orders_nothing(line):
    assert _order(line) == []


def test_the_longest_name_wins():
    assert _order("Un café solo y un café con leche.") == [("cafe_solo", 1), ("cafe_con_leche", 1)]


def test_a_plain_yes_takes_what_was_offered():
    order = parse_logic(CAFE).order
    assert item_offered(order, "¡Marchando! ¿Te pongo un cruasán también?") == "cruasan"
    assert item_offered(order, "¿El cruasán o la tarta de queso?") is None      # two: say which
    assert item_offered(order, "Te recomiendo el cruasán.") is None              # not a question
    assert _order("Sí, por favor.", "cruasan") == [("cruasan", 1)]
    assert _order("Vale, gracias.", "cruasan") == [("cruasan", 1)]
    assert _order("No, gracias.", "cruasan") == []
    assert _order("Sí, pero ¿cuánto cuesta?", "cruasan") == []
    # Naming something else wins over the yes.
    assert _order("Sí, la tarta de queso.", "cruasan") == [("tarta", 1)]


def test_euro_figures_are_read_and_written_the_way_a_menu_writes_them():
    assert format_amount(3.6, "eur") == "3,60 €" and format_amount(3, "eur") == "3,00 €"
    assert format_amount(350, "jpy") == "350円"
    for text in ("Son 3,60 €, por favor.", "Son 3,60 euros.", "Son € 3,60.", "son 3,60"):
        (amount,) = find_amounts(text)
        assert (amount.value, amount.kind) == (3.6, "money"), text
    # A group of thousands is still one.
    assert [a.value for a in find_amounts("It lists at $13,800.")] == [13800.0]
    assert [(a.value, a.kind) for a in find_amounts("おにぎりは350円です")] == [(350.0, "money")]


def _cafe_play(lines):
    logic = parse_logic(CAFE)
    state = initial_state(logic)
    played = []
    for turn, item in enumerate(lines, start=1):
        line, reply = item if isinstance(item, tuple) else (item, None)
        ruling = begin_turn(logic, state, line, turn)
        said = reply if reply is not None else ruling.fallback
        result = finish_turn(logic, state, ruling, said)
        state = result.state
        played.append((ruling, result))
    return logic, state, played


def test_the_bill_is_added_up_in_code_and_the_reply_must_state_it():
    logic, state, played = _cafe_play([
        "Hola. Quisiera un café con leche, por favor.",
        "¿Qué me recomienda?",
        "Vale, dos cruasanes.",
        "¿Cuánto es todo?",
    ])
    assert state.tab == {"cafe_con_leche": 1, "cruasan": 2}
    first, _ = played[0]
    assert first.ordered == (("cafe_con_leche", 1),) and first.bill is None
    assert first.lines[2:] == (
        "The customer's line below orders: 1 × café con leche. Confirm it by name, in a few words.",
        "On the customer's bill now: 1 × café con leche (1,80 €). It comes to 1,80 €.",
        "The only prices you may say are the menu's, and that total.",
    )
    bill, result = played[-1]
    assert bill.bill == 5.4 and bill.stage == 1 and bill.fallback == "Son 5,40 €, por favor."
    assert bill.lines[-2] == (
        'The customer asked for the bill. Say what it comes to, written exactly "5,40 €". '
        "Never add it up yourself."
    )
    assert state.billed and result.row["bill"] == 5.4 and result.row["bill_said"] is True
    # Menu prices and the total may be said; a sum of Rosa's own may not, and
    # a reply to the bill that leaves the total out is not complete.
    assert check_reply(logic, bill, "Un café con leche y dos cruasanes: son 5,40 €.", complete=True) is None
    assert check_reply(logic, bill, "El cruasán son 1,80 € cada uno. En total, 5,40 €.", complete=True) is None
    assert "5,60 €" in check_reply(logic, bill, "Son 5,60 €, por favor.", complete=True)
    assert "the total of the bill" in check_reply(logic, bill, "¡Claro! Ahora mismo.", complete=True)
    assert repair_reply(logic, bill, "¡Claro! Ahora mismo.") == "¡Claro! Ahora mismo. Son 5,40 €, por favor."
    assert repair_reply(logic, bill, "Son 5,60 €, por favor.") == "Son 5,40 €, por favor."


def test_a_price_that_is_not_on_the_menu_is_not_said():
    logic, state, played = _cafe_play(["Quisiera un café con leche."])
    ruling = begin_turn(logic, state, "¿Qué me recomienda?", 2)
    assert check_reply(logic, ruling, "Te recomiendo el cruasán, 1,80 €, o la tarta de queso, 3,50 €.", complete=True) is None
    assert "2,10 €" in check_reply(logic, ruling, "El cruasán está a 2,10 €.", complete=True)
    assert "5,30 €" in check_reply(logic, ruling, "Con la tarta serían 5,30 €.", complete=True)


def test_asking_for_the_bill_with_nothing_ordered_ends_nothing():
    logic, state, played = _cafe_play(["La cuenta, por favor."])
    ruling, _ = played[0]
    assert ruling.stage == 0 and ruling.bill is None and ruling.missing == ("ordered",)
    assert ruling.fallback == "Todavía no has pedido nada."
    assert ruling.lines[-2] == (
        "The customer asked for the bill, and nothing has been ordered: there is no total to give."
    )
    assert not state.billed and state.tab == {}


def test_an_order_after_the_bill_changes_the_total():
    logic, state, played = _cafe_play([
        "Un té, por favor.", "¿Cuánto es?", "Ah, y un cruasán también.",
    ])
    late, result = played[-1]
    assert late.bill == 3.4 and late.fallback == "Son 3,40 €, por favor."
    assert late.lines[-2].startswith("The bill has changed. Say what it comes to")
    assert state.tab == {"te": 1, "cruasan": 1}
    # The next line pays, and the visit is over: a success only with a question asked.
    ruling = begin_turn(logic, state, "Aquí tiene.", 4)
    assert ruling.closes and ruling.ends == "success" and ruling.bill is None


def test_the_bill_is_in_the_views_and_survives_a_reload():
    logic, state, played = _cafe_play(["Quisiera un café con leche.", "¿Cuánto es?"])
    again = LogicState.from_dict(json.loads(json.dumps(state.to_dict())))
    assert again.tab == {"cafe_con_leche": 1} and again.billed
    tab = public_view(logic, again)["tab"]
    assert tab["total_text"] == "1,80 €" and tab["billed"] is True
    assert tab["items"] == [
        {"id": "cafe_con_leche", "label": "café con leche", "count": 1, "amount_text": "1,80 €"},
    ]
    assert {"id": "tarta", "label": "tarta de queso", "price_text": "3,50 €"} in tab["menu"]
    rows = report(logic, again)["stage_rows"]
    assert rows[0]["text"] == "You ordered: 1 × café con leche."
    assert rows[1]["text"] == "Moved on by: asked for the bill. The bill came to 1,80 €."
    assert public_view(logic)["tab"]["total_text"] is None


def test_a_yes_to_the_characters_offer_goes_on_the_bill():
    logic, state, played = _cafe_play([
        ("Quisiera un café con leche.", "¡Marchando un café con leche! ¿Te pongo un cruasán también?"),
        "Sí, por favor.",
    ])
    assert state.tab == {"cafe_con_leche": 1, "cruasan": 1}
    assert played[1][0].moves == ("ordered",)


@pytest.mark.parametrize("change, message", [
    (lambda b: b["order"]["items"][0].update(price=0), "must be a number above 0"),
    (lambda b: b["order"]["items"][0].update(phrases=[]), "how the item is found"),
    (lambda b: b["order"]["items"][0].update(counts_as="asked_bill"), "detect.order: true"),
    (lambda b: b["order"].update(bill_on="nobody"), "a move that code can find"),
    (lambda b: b["order"]["lines"].update(bill="Son {total} y {tip}."), "must say {total} once"),
    (lambda b: b["order"].pop("lines"), "is required with bill_on"),
    (lambda b: b["order"].update(unit="percent"), "must be a currency"),
    (lambda b: b.pop("order"), "is required by a move with detect.order"),
    (lambda b: [i.pop("counts_as") for i in b["order"]["items"]], "is made by no item"),
])
def test_a_bill_that_could_not_be_kept_is_refused(change, message):
    block = json.loads(json.dumps(CAFE))
    change(block)
    with pytest.raises(LogicError, match=re.escape(message)):
        parse_logic(block)


def test_a_meter_may_be_a_plain_tally():
    block = json.loads(json.dumps(CAFE))
    block["meters"] = {"questions": {"count": "asked_question"}}
    logic = parse_logic(block, ["questions"])
    assert logic.derived_variables == ["questions"]
    state = initial_state(logic)
    for turn, line in enumerate(["¿Qué me recomienda?", "Un té.", "¿Es de Madrid?"], start=1):
        ruling = begin_turn(logic, state, line, turn)
        result = finish_turn(logic, state, ruling, ruling.fallback)
        state = result.state
    assert result.variables == {"questions": 2}
    block["meters"] = {"questions": {"count": "nobody"}}
    with pytest.raises(LogicError, match="names the move 'nobody'"):
        parse_logic(block, ["questions"])


# ---------------------------------------------------------------------------
# A verdict that waits for the player's last line
# ---------------------------------------------------------------------------

PANEL = {
    "summary": "Victor decides on what you did.",
    "moves": [
        {"id": "gave_specifics", "label": "Backed a claim with specifics", "description": "Specifics.", "detect": {"model": True}},
        {"id": "caved", "label": "Backed down", "description": "Backs down.", "visibility": "hidden", "detect": {"model": True}},
        {"id": "named_number", "label": "Named a number", "detect": {"number": "money"}},
    ],
    "stages": [
        {"id": "decision", "label": "Your decision", "instruction": "Ask for a decision.", "advance_on": ["any_reply"]},
        {"id": "why_you", "label": "Why you", "instruction": "Ask why you.", "advance_on": ["any_reply"], "ends": "success"},
    ],
    "success_requires": ["gave_specifics"],
    "fail_on": [{"move": "caved", "at_least": 2}],
    "endings": {
        "success": {"label": "Through", "line": ["You're through to the panel.", "Panel it is."]},
        "failure": {"label": "Not going further", "line": "We're done here."},
    },
}


def _panel(turns, block=PANEL):
    logic = parse_logic(block)
    state = initial_state(logic)
    played = []
    for turn, (line, reported) in enumerate(turns, start=1):
        ruling = begin_turn(logic, state, line, turn)
        result = finish_turn(logic, state, ruling, "Noted.", reported)
        state = result.state
        played.append((ruling, result))
    return logic, state, played


def test_a_move_made_in_the_last_line_still_counts():
    # The one thing Victor needs is said in the very last line: the model
    # reports it once the reply is written, and the verdict waits for it.
    logic, state, played = _panel([("x", []), ("Here is the decision, in detail.", ["gave_specifics"])])
    ruling, result = played[-1]
    assert ruling.closes and ruling.pending and ruling.ends is None and ruling.unearned == ()
    assert ruling.lines == (
        "The last stage, Why you, is complete.",
        "This is the last exchange of the conversation. Your closing words are already written "
        "and follow this reply: they say how it ends and what happens next. Here, answer the "
        "player's line in one or two sentences, in character, and stop there. Ask no question "
        "and raise nothing new. Do not say what you have decided or what happens next, even if "
        "the player asks: your closing words do.",
    )
    assert result.ending == "success" and result.closing == "You're through to the panel."
    assert state.outcome["ending"] == "success" and state.stages_done


def test_a_last_line_that_does_not_earn_it_fails_in_the_scenarios_words():
    logic, state, played = _panel([("x", []), ("I always design for scale.", [])])
    ruling, result = played[-1]
    assert ruling.pending and result.ending == "failure" and result.closing == "We're done here."
    assert state.outcome["missing"] == ["Backed a claim with specifics"]


def test_a_verdict_already_earned_is_spoken_in_the_reply():
    logic, state, played = _panel([("Specifics first.", ["gave_specifics"]), ("y", [])])
    ruling, result = played[-1]
    assert not ruling.pending and ruling.ends == "success"
    assert "it has gone the player's way" in ruling.lines[-1]
    assert result.ending == "success" and result.closing == ""


def test_a_last_line_may_still_end_it_in_failure():
    # One cave on record, everything else earned: the last line could be the second.
    logic, state, played = _panel([("Specifics. Sorry.", ["gave_specifics", "caved"]), ("You're right, I was wrong.", ["caved"])])
    ruling, result = played[-1]
    assert ruling.pending
    assert result.ending == "failure" and result.closing == "We're done here."
    assert state.outcome["failed_on"] == "Backed down"
    # With no cave on record the last line cannot end it that way: no waiting.
    logic, state, played = _panel([("Specifics.", ["gave_specifics"]), ("y", [])])
    assert not played[-1][0].pending


def test_without_last_lines_of_its_own_the_verdict_does_not_wait():
    block = json.loads(json.dumps(PANEL))
    del block["endings"]["failure"]["line"]
    logic, state, played = _panel([("x", []), ("Specifics.", ["gave_specifics"])], block)
    ruling, result = played[-1]
    assert not ruling.pending and ruling.ends == "failure" and result.closing == ""


def test_a_move_code_finds_never_waits():
    block = json.loads(json.dumps(PANEL))
    block["success_requires"] = ["named_number"]
    logic, state, played = _panel([("x", []), ("I'd want $98,000.", [])], block)
    ruling, result = played[-1]
    assert not ruling.pending and ruling.ends == "success" and result.closing == ""


def test_an_ending_the_model_decides_mid_conversation_gets_the_scenarios_last_line():
    # The second cave comes in the first stage: the reply was an ordinary
    # one, and the scenario's own line closes the conversation.
    block = json.loads(json.dumps(PANEL))
    block["stages"][0]["after_replies"] = 3
    logic, state, played = _panel([("Sorry, you're right.", ["caved"])], block)
    ruling = begin_turn(logic, state, "Yes, I take it back.", 2)
    assert not ruling.closes and ruling.ends is None
    result = finish_turn(logic, state, ruling, "Which is it?", ["caved"])
    assert result.ending == "failure" and result.closing == "We're done here."



def test_a_waiting_verdict_puts_no_bill_in_the_last_reply():
    # The café's verdict can wait on a question only the model may have
    # heard. The last reply then owes no total and has no line of its own.
    block = json.loads(json.dumps(CAFE))
    block["moves"] = [
        dict(m, detect={"question": True, "model": True}, description="Asks a question.")
        if m["id"] == "asked_question" else m
        for m in block["moves"]
    ]
    block["endings"] = {
        "success": {"label": "A good visit", "line": "¡Hasta luego!"},
        "failure": {"label": "Paid", "line": "Adiós."},
    }
    logic = parse_logic(block)
    state = initial_state(logic)
    turn = 0
    for line in ["Un café con leche, por favor.", "La cuenta, por favor."]:
        turn += 1
        ruling = begin_turn(logic, state, line, turn)
        state = finish_turn(logic, state, ruling, ruling.fallback or "Vale.").state
    assert state.billed
    while True:
        turn += 1
        ruling = begin_turn(logic, state, "Y una magdalena. Aquí tiene.", turn)
        if ruling.closes:
            break
        state = finish_turn(logic, state, ruling, ruling.fallback or "Vale.").state
        assert turn < 8
    assert ruling.pending and ruling.bill is None and ruling.fallback == ""
    assert not any("total" in line.lower() for line in ruling.lines)


def test_an_ask_that_was_granted_is_not_held_against_the_player_again():
    # Two asks too early, then a third would end it. Here the second ask is
    # granted; making the plan afterwards is not a third ask.
    block = json.loads(json.dumps(INVITE))
    block["fail_on"] = [{"move": "asked_out", "at_least": 3}]
    logic = parse_logic(block)
    state = initial_state(logic)
    lines = [
        "Want to grab a coffee sometime this week?",
        "What are you reading?",
        "How did you get into your research?",
        "Would you like to get coffee with me on Thursday?",
    ]
    for turn, line in enumerate(lines, start=1):
        ruling = begin_turn(logic, state, line, turn)
        assert ruling.ends is None, (turn, ruling.lines)
        state = finish_turn(logic, state, ruling, ruling.fallback or "Sure.").state
    assert state.count("asked_out") == 2 and state.stage == 1
    ruling = begin_turn(logic, state, "Great. Want to get coffee right after seminar on Thursday?", 5)
    assert "asked_out" in ruling.moves
    assert ruling.closes and ruling.ends == "success" and not ruling.pending
    result = finish_turn(logic, state, ruling, "See you then.", ["asked_out"])
    assert result.ending == "success" and "failed_on" not in result.row


# ── Japanese: no spaces, no articles, a question marked with か ─────────────


@pytest.mark.parametrize("text, value", [
    ("合計で四百六十円でございます。", 460), ("千二百円です", 1200), ("一万円からお預かりします", 10000),
    ("百五十円", 150), ("二千五百円", 2500), ("四六〇円", 460), ("十円", 10),
    ("合計で４６０円でございます。", 460), ("￥460になります", 460), ("460えんです", 460),
])
def test_yen_is_read_in_kanji_full_width_and_ascii(text, value):
    found = find_amounts(text)
    assert [(a.value, a.kind) for a in found] == [(float(value), "money")], found


@pytest.mark.parametrize("text", ["一つください", "二人です", "三日前に買いました", "百聞は一見にしかず"])
def test_a_kanji_number_that_is_not_a_price_is_not_read_as_one(text):
    assert find_amounts(text) == []


def test_sentences_written_without_spaces_are_still_told_apart():
    from convsim_core.scenario_logic.reading import split_sentences

    assert split_sentences("すみません。おにぎりはどこですか。あとお茶をください") == [
        "すみません。", "おにぎりはどこですか。", "あとお茶をください",
    ]
    assert split_sentences("すごい！！本当？はい。") == ["すごい！！", "本当？", "はい。"]
    # A stop inside a figure still ends nothing.
    assert split_sentences("That is $89.99. Fine! OK?") == ["That is $89.99. ", "Fine! ", "OK?"]


@pytest.mark.parametrize("text, asks", [
    ("おにぎりはどこですか。", True), ("そうですか", True), ("doko desu ka", True),
    ("Koohii o moraemasu ka.", True), ("おにぎりをください", False), ("お茶です。", False),
    ("I'd like a vodka.", False), ("We drove to Alaska", False), ("¿Tienen té", True),
])
def test_a_question_marked_with_ka_is_a_question(text, asks):
    from convsim_core.scenario_logic.reading import asks_question

    assert asks_question(text) is asks


# ---------------------------------------------------------------------------
# A line that only asks to hear it again
# ---------------------------------------------------------------------------
#
# "Sorry, could you repeat the question?" answers nothing. Counted as the
# player's reply it would use up a stage: the interviewer moves on to her next
# question, and a visit that ends on "any reply" after the bill ends on a
# request to hear the total again. Spoken play makes such lines common.

ASKS_AGAIN = [
    "Sorry, could you repeat the question?", "Could you say that again?",
    "Can you say that again more slowly, please?", "What was the question again?",
    "Sorry, I didn't catch that.", "I'm sorry, I didn't quite catch that. Could you repeat it?",
    "Pardon?", "Sorry, what?", "What?", "Huh?", "Come again?", "One more time, please.",
    "Oh, um, sorry, pardon me?",
    "Slower, please.", "I don't understand.", "I don't understand the question.",
    "Sorry Dana, could you repeat that?", "Repeat that, please.", "I can't hear you.",
    "Could you repeat the price?", "Could you repeat the last part?", "What did you say?",
    "That was too fast, could you repeat?", "I don't follow you.",
    "Perdón, no entendí bien. ¿Puede repetirlo más despacio, por favor?",
    "¿Puede repetir, por favor?", "Más despacio, por favor.", "Otra vez, por favor.",
    "No entiendo.", "¿Cómo?", "¿Qué?", "¿Cómo dice?", "Perdona Rosa, ¿puedes repetirlo?",
    "mas despacio por favor", "Lo siento, no le he entendido.", "¿Puede repetir el precio?",
    "Pardon ?", "Comment ?", "Pouvez-vous répéter, s'il vous plaît ?",
    "Plus lentement, s'il vous plaît.", "Je n'ai pas compris.", "Je ne comprends pas.",
    "Excusez-moi, vous pouvez répéter la question ?", "Encore une fois, s'il vous plaît.",
    "もう一度お願いします。", "すみません、もう一度言ってください。", "ゆっくり話してください。",
    "わかりませんでした。", "もう一度お願いできますか",
    "Sumimasen, mou ichido onegaishimasu.", "Yukkuri onegaishimasu.", "Wakarimasen.",
    # Long, and still nothing but the request.
    "Sorry, sorry, I'm so very sorry, please, could you just say that again for me one more time, please?",
]
SAYS_SOMETHING = [
    "I had to repeat the migration twice because the first rollback failed.",
    "Don't repeat that.", "Don't repeat yourself.", "I'd say that it went well.", "Sorry.",
    "Sorry?", "So I led the migration.", "No, I don't understand why you keep doing this.",
    "I can't understand why you'd say that to me.", "Once more: no.",
    "Yes, one more time I'll say it: fifteen percent.", "Repeat that and I walk.",
    "What is that?", "What is in the tarta?", "I don't get paid enough for this.",
    "I was slower than I wanted, but I shipped it.",
    "We rolled it out slowly, team by team, over three weeks.",
    "Repeat customers are our whole business.",
    "It was a repeat of last year's mistake, and I owned it.",
    "What do you mean by pay band?", "Could you tell me about the team?",
    "Can you say more about the role?", "Thanks. I've driven it and I like it.", "Okay.", "Yes.", "",
    # One word is a request only as a question, and only with an apology beside it.
    "What.", "Como.", "Que.", "What now?", "¿Qué más?", "Comment faire ?",
    "¿Qué es eso?", "Quiero un café con leche, por favor.", "No entiendo por qué es tan caro.",
    "Como una tostada, por favor.", "¿Qué me recomienda?", "Otra vez tarde, lo siento.",
    "Un cortado más despacio no, mejor para llevar.", "¿Cómo se dice 'receipt'?",
    "Je n'ai pas de réservation.", "Je ne comprends pas pourquoi la chambre n'est pas prête.",
    "Comment allez-vous ?", "Quoi de neuf ?",
    "英語はわかりません。", "おにぎりをください。", "ゆっくりでいいですよ、袋はいりません。",
]


@pytest.mark.parametrize("line", ASKS_AGAIN)
def test_a_line_that_only_asks_to_hear_it_again_is_read_as_one(line):
    assert asks_again(line), line


@pytest.mark.parametrize("line", SAYS_SOMETHING)
def test_a_line_that_says_anything_else_is_not(line):
    # Read strictly: a line wrongly taken for a request would cost the player
    # a real answer.
    assert not asks_again(line), line


def test_every_such_line_is_also_excused_for_repeating():
    # The character is told to say its line again, so the guard against a
    # reply that repeats must stand aside on the same turns. The pipeline
    # takes the ruling's word for it; the looser reading used by the replay
    # agrees wherever the pack fixtures ask.
    from convsim_prompt import asks_for_repeat

    for line in ("¿Puede repetirlo más despacio, por favor?", "Could you repeat that?", "もう一度お願いします"):
        assert asks_again(line) and asks_for_repeat(line), line


def test_asking_to_hear_it_again_is_not_the_players_reply():
    logic = parse_logic(INTERVIEW)
    state = initial_state(logic)
    ruling = begin_turn(logic, state, "Sorry, could you repeat the question?", 1)
    assert ruling.again and ruling.stage == 0 and ruling.stage_done_by is None and not ruling.closes
    assert ruling.lines == (
        "You are in stage 1 of 3, A problem under pressure.",
        "The line below only asks you to say your last line again, or to slow down. It is not an "
        "answer to it. Say the same thing again in fewer and plainer words: the same point and "
        "the same question as before. Add nothing new and do not move on.",
    )
    result = finish_turn(logic, state, ruling, "Tell me about a hard problem under pressure.")
    after = result.state
    # The stage stands exactly where it stood.
    assert (after.stage, after.stage_replies) == (state.stage, state.stage_replies)
    assert after.rows[-1]["again"] is True and "stage_done_by" not in after.rows[-1]
    assert result.ending is None

    # The stage still lasts its two replies: asking again used up neither.
    asked, _ = _stage_play(logic, [
        "Sorry, could you repeat the question?", "Our checkout timed out.", "Pardon?",
        "I traced it to one query.",
    ])
    plain, _ = _stage_play(logic, ["Our checkout timed out.", "I traced it to one query."])
    assert (asked.stage, asked.stage_replies) == (plain.stage, plain.stage_replies) == (1, 1)


def test_the_follow_up_is_still_asked_after_the_question_was_said_again():
    logic = parse_logic(INTERVIEW)
    _, played = _stage_play(logic, ["What was the question again?", "Our checkout timed out."])
    again, answer = played[0][0], played[1][0]
    assert again.again and not answer.again
    # Stage 1 gets its follow-up on the first real answer, as it would have.
    assert answer.lines == (
        "You are in stage 1 of 3, A problem under pressure.",
        "Pick one detail from their answer and ask what they did about it.",
    )


def test_nothing_the_model_reports_is_taken_from_such_a_line():
    logic = parse_logic(INTERVIEW)
    state = initial_state(logic)
    ruling = begin_turn(logic, state, "Sorry, I didn't catch that.", 1)
    result = finish_turn(logic, state, ruling, "A hard problem, under pressure.", ["gave_example", "owned_mistake"])
    assert result.moves == [] and result.state.count("gave_example") == 0
    # A real answer on the next turn is credited as usual.
    ruling = begin_turn(logic, result.state, "Our checkout timed out and I fixed the query.", 2)
    result = finish_turn(logic, result.state, ruling, "What did you do?", ["gave_example"])
    assert result.state.count("gave_example") == 1


def test_asking_for_the_total_again_does_not_end_the_visit():
    logic, state, played = _cafe_play([
        "Quisiera un café con leche, por favor.",
        ("¿Cuánto es?", "Son 1,80 €, por favor."),
        ("Perdón, ¿puede repetirlo más despacio?", "Son 1,80 €."),
        ("¿Cómo?", "1,80 €."),
    ])
    asked = played[2][0]
    assert asked.again and asked.stage == 1 and not asked.closes
    assert asked.lines == (
        "You are in stage 2 of 2, Paying.",
        "The line below only asks you to say your last line again, or to slow down. It is not an "
        "answer to it. Say the same thing again in fewer and plainer words: the same point and "
        "the same question as before. Add nothing new and do not move on.",
        "On the customer's bill now: 1 × café con leche (1,80 €). It comes to 1,80 €.",
        "The only prices you may say are the menu's, and that total.",
    )
    # Twice asked, and the visit is where it was after the bill: not over.
    assert not state.stages_done and state.outcome is None
    assert (state.stage, state.stage_replies) == (1, 1)
    assert [result.ending for _, result in played] == [None, None, None, None]


def test_a_move_found_in_the_line_still_counts():
    # "Can you repeat how much it is?" asks for the bill, whatever else it is.
    logic, state, played = _cafe_play([
        "Quisiera un café con leche, por favor.",
        "Perdón, ¿puede repetir cuánto es?",
    ])
    ruling = played[1][0]
    assert not ruling.again and ruling.stage_done_by == "asked_bill" and ruling.bill == 1.80
    assert state.stage == 1


def test_a_scenario_that_moves_on_such_a_line_has_the_last_word():
    # Where a scenario makes asking again a move of its own, its rule stands:
    # the line did something, so it is not set aside.
    block = dict(PANEL, moves=[
        *PANEL["moves"],
        {"id": "asked_again", "label": "Asked to hear it again", "detect": {"phrases": ["say that again"]}},
    ], stages=[
        {"id": "decision", "label": "Your decision", "instruction": "Ask for a decision.", "advance_on": ["asked_again"]},
        PANEL["stages"][1],
    ])
    logic = parse_logic(block)
    ruling = begin_turn(logic, initial_state(logic), "Could you say that again?", 1)
    assert asks_again("Could you say that again?")
    assert not ruling.again and ruling.stage == 1 and ruling.stage_done_by == "asked_again"
    # The same where the move asks for something the stage holds back until it is earned.
    held = dict(block, stages=[
        dict(block["stages"][0], needs=["named_number"], unmet="Ask for the number first."),
        PANEL["stages"][1],
    ])
    logic = parse_logic(held)
    ruling = begin_turn(logic, initial_state(logic), "Could you say that again?", 1)
    assert not ruling.again and ruling.asked == "asked_again" and ruling.stage == 0
    assert "Ask for the number first." in ruling.lines


def test_a_line_that_orders_nothing_is_just_answered():
    # The reminder that nothing was ordered tells the model what to do in
    # both cases. Left as "ask which item they would like", a small model
    # asked about the order after every question.
    logic = parse_logic(CAFE)
    state = initial_state(logic)
    ruling = begin_turn(logic, state, "¿Qué me recomienda?", 1)
    assert ruling.lines[-2] == (
        "The line below adds nothing to the bill. If it tries to order something, that has not "
        "been taken: ask which item on the menu they mean, by name. If it orders nothing, just "
        "answer it."
    )
    # A request to hear it again holds no order to be mistaken about.
    again = begin_turn(logic, state, "¿Puede repetir, por favor?", 1)
    assert again.again and not any("adds nothing to the bill" in line for line in again.lines)


def test_the_report_says_such_a_line_was_not_counted():
    logic = parse_logic(INTERVIEW)
    state, _ = _stage_play(logic, ["Could you repeat the question?", "Our checkout timed out."])
    rows = report(logic, state)["stage_rows"]
    assert rows[0]["text"] == "You asked to hear it again. That was not counted as a reply."
    assert rows[1]["text"] == ""


def test_in_a_negotiation_such_a_line_changes_nothing(car):
    state, rulings = _play(car, ["I'll give you 13,000", "Sorry, what was that?"])
    ruling = rulings[1][0]
    assert ruling.kind == HOLD and not ruling.again
    assert state.position == 15000 and state.steps == 1


def test_a_line_that_ends_the_conversation_is_not_a_request():
    block = dict(PANEL, moves=[
        *PANEL["moves"],
        {"id": "walked", "label": "Walked out", "visibility": "hidden", "detect": {"phrases": ["say that again"]}},
    ], fail_on=[{"move": "walked"}])
    logic = parse_logic(block)
    ruling = begin_turn(logic, initial_state(logic), "Say that again?", 1)
    assert not ruling.again and ruling.ends == "failure"


# ---------------------------------------------------------------------------
# The last reply does not say the scenario's last line
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("reply, line", [
    ("I'll take this to HR and come back to you by end of week.",
     "I'll check this against the pay band, take it to HR, and come back to you by end of week."),
    ("¡Hasta luego!", "¡Gracias a ti! Que tengas muy buen día. ¡Hasta luego!"),
    ("Gracias.", "¡Gracias a ti! Que tengas muy buen día. ¡Hasta luego!"),
    ("ありがとうございました！", "ありがとうございました。またお越しくださいませ。"),
    ("本日はありがとうございましたね。", "ありがとうございました。またお越しくださいませ。"),
    ("Good. You are through to the panel.", "You are through to the panel."),
    # Four words in a row are enough, whatever else the sentence says.
    ("Honestly, you are through to the panel today.", "You are through to the panel."),
    ("The process is simple: it goes to HR for review by end of week.",
     "I'll check this against the pay band, take it to HR, and come back to you by end of week."),
])
def test_a_sentence_that_says_what_the_line_says_is_an_echo(reply, line):
    assert echoes(reply, [line])


@pytest.mark.parametrize("reply, line", [
    ("A one-page summary of the migration would help.",
     "I'll check this against the pay band, take it to HR, and come back to you by end of week."),
    ("De nada.", "¡Gracias a ti! Que tengas muy buen día. ¡Hasta luego!"),
    ("That is an answer.", "You are through to the panel."),
    # Three words in a row are not.
    ("I went through to the back office myself.", "You are through to the panel."),
    ("レシートはこちらです。", "ありがとうございました。またお越しくださいませ。"),
    # Seven characters in a row are not eight.
    ("ぜひお越しくださいと伝えます。", "ありがとうございました。またお越しくださいませ。"),
    ("", "You are through to the panel."),
])
def test_a_sentence_that_says_something_else_is_not(reply, line):
    assert not echoes(reply, [line])


def test_the_last_reply_may_not_say_what_the_closing_line_says():
    logic, state, played = _panel([("x", [])])
    ruling = begin_turn(logic, state, "Here is the decision, in detail.", 2)
    assert ruling.pending
    # Either ending's line, in any of its wordings: which one follows is not known yet.
    for said in ("You're through to the panel.", "Panel it is.", "We're done here."):
        assert check_reply(logic, ruling, said) == (
            "the reply says what your closing words, which follow it, already say"
        ), said
    assert check_reply(logic, ruling, "That is a real answer.") is None
    # What came before the echo stands; the echo and what leans on it go.
    assert keep_obedient(logic, ruling, "That is a real answer. You're through to the panel. Well done.") == (
        "That is a real answer."
    )
    # With nothing left, the scenario's line is the whole of the reply.
    assert repair_reply(logic, ruling, "You're through to the panel.") == ""


def test_a_reply_that_is_not_the_last_may_say_anything_the_closing_line_says():
    logic, state, _ = _panel([])
    ruling = begin_turn(logic, state, "Hello.", 1)
    assert not ruling.pending
    assert check_reply(logic, ruling, "You're through to the panel.") is None


# ---------------------------------------------------------------------------
# "That's my final number": said of the last offer, and of nothing before it
# ---------------------------------------------------------------------------

SAYS_ITS_LIMIT = [
    # Written by the shipped model, two and three steps above Ray's last offer.
    "That's my final number for this car.",
    "I'm holding firm at $15,000 \u2014 that's my final number for this car.",
    "That\u2019s my final price for this car.",
    "I can't go below $15,000 on this one.",
    "But I'm not going below $15,000 for this one.",
    "But I'm not cutting below that.",
    "I can't cut it any lower.",
    "We can't go lower than that without losing value.",
    "I can't go below that without taking a loss on it.",
    "The comps are around $13,500 to $14,200, so I can't go below that.",
    "The comps are around $13,500 to $14,200, so I\u2019m not going below that.",
    # The other ways of saying it.
    "$15,000, and that's final.",
    "$15,000. Final.",
    "This is my last offer.",
    "That's my absolute last price.",
    "I won't take less than $15,000.",
    "I couldn't possibly go any lower.",
    "I can't do any better than that.",
    "I'm not going to go any lower.",
    "$15,000 is the lowest I can go.",
    "That's as low as I'll go.",
    "That's as far as I can go.",
    "This is rock bottom.",
    "My bottom line is $15,000.",
    "Not a penny less.",
    "Take it or leave it.",
    "There's no wiggle room on this one.",
    "There's nothing under $15,000.",
    "There's nothing more I can do.",
    # Written by the shipped model at $1,552, with a lower rent on a longer lease still unoffered.
    "I appreciate your flexibility, but I\u2019m unable to go below $1,552.",
    "I'm unable to go any lower.",
    "We're unable to go lower.",
    "I won't be able to go below that.",
    "There's no way I can go under $1,552.",
    "$1,552 is as low as I'm able to go.",
    "I'm not in a position to go below $1,552.",
    "I'm not willing to go below $1,552.",
    "I'm unable to do better than $1,552.",
    "I'm unable to reduce it further.",
    "I can't lower it any more.",
    # A payer's limit is a ceiling.
    "I can't pay more than $600.",
    "$600 is the most I can pay.",
    "I'm unable to pay more than $600.",
    "I'm not able to go above $600.",
]

SAYS_NO_LIMIT = [
    "I hear you, but I'm at $15,000 on this one.",
    "$15,000 is where I am.",
    # A hold that names its condition is true whenever it is said.
    "I can't move off $15,000 for that.",
    "I can't go past $600 for this.",
    "I can't go any lower without a reason.",
    "I'm not going lower unless you give me something.",
    "I can't do better right now.",
    "As things stand, I can't go lower.",
    "I can't go lower until I see a real number from you.",
    "I can't go any lower yet.",
    "That's as low as I can go for now.",
    "I can't go lower for that alone.",
    "I'm unable to go below that without an eighteen-month lease.",
    "I'm unable to go lower unless you sign for longer.",
    # The player's figure, not the character's limit.
    "Is that your final offer?",
    "I can't take $9,000 seriously.",
    "I can't go that low.",
    "Your last offer was $13,000.",
    # "Best" is what a seller says of every price.
    "My best number is $14,600.",
    "That's the best I can do today.",
    "$600 is the most I can do.",
    # What else the words are used for.
    "The brakes were new last spring.",
    "The final paperwork takes ten minutes.",
    "It's worth more than that.",
    "I'm holding firm here.",
    "I'm not going over all of that again.",
    "I'm unable to make the viewing on Friday.",
    "I'm not able to lower the blinds in that unit.",
]


@pytest.mark.parametrize("text", SAYS_ITS_LIMIT)
def test_a_line_that_says_the_character_can_go_no_further(text):
    assert claims_limit(text), text


@pytest.mark.parametrize("text", SAYS_NO_LIMIT)
def test_a_line_that_says_no_such_thing(text):
    assert not claims_limit(text), text


def test_a_first_concession_may_not_be_called_the_last(car):
    _, ruling = _counter(car)  # $15,500 to $15,000: two steps and the last offer still to come
    assert ruling.more_to_give
    assert "Say nothing about how much lower you can or cannot go." in ruling.text
    said = "All right, I can do $15,000. That's my final number for this car."
    problem = find_problem(car, ruling, said, complete=True)
    assert problem is not None and problem.code == "false_limit"
    # The move had been made before the claim, and that much stands.
    assert keep_obedient(car, ruling, said) == "All right, I can do $15,000."
    assert repair_reply(car, ruling, said) == "All right, I can do $15,000."
    # Without the claim the same reply is as the ruling asked.
    assert check_reply(car, ruling, "All right, I can do $15,000.", complete=True) is None


def test_holding_is_not_a_limit_either(car):
    state, rulings = _play(car, ["I'll give you 13,000", "Hmm."])
    hold = rulings[-1][0]
    assert hold.kind == HOLD and hold.more_to_give
    assert "Say nothing about how much lower you can or cannot go." in hold.text
    said = "I can't go below $15,000 on this one."
    assert find_problem(car, hold, said, complete=True).code == "false_limit"
    # A lowball is told the same.
    assert _lowball(car).more_to_give
    assert "Say nothing about how much lower you can or cannot go." in _lowball(car).text
    # Nothing of it can be kept: the scenario's own line says where Ray stands.
    assert repair_reply(car, hold, said) == hold.fallback
    assert not claims_limit(hold.fallback)
    # A hold that names its condition says what is true.
    assert check_reply(car, hold, "I can't move off $15,000 for that.", complete=True) is None


def test_the_last_offer_is_called_the_last_offer(car):
    state, rulings = _play(car, [*DOWN_THE_LADDER, "Another dealer has one for less."])
    final = rulings[-1][0]
    assert final.kind == FINAL and not final.more_to_give
    assert "how much lower" not in final.text
    said = "Here's the best I've got: $13,900 with four new tires. That's my last offer."
    assert check_reply(car, final, said, complete=True) is None
    # Before it, with the ladder spent, the last offer was still to come.
    spent, _ = _play(car, DOWN_THE_LADDER)
    waiting = begin_turn(car, spent, "Hmm.", 4)
    assert waiting.kind == HOLD and waiting.more_to_give
    hold = begin_turn(car, state, "Come on.", 5)
    assert hold.kind == HOLD_FINAL and not hold.more_to_give
    assert check_reply(
        car, hold, "I meant it. There's nothing under $13,900, and that's final.", complete=True
    ) is None


def test_a_ladder_with_no_last_offer_ends_on_its_last_step():
    block = json.loads(json.dumps(CAR))
    del block["negotiation"]["final"]
    logic = parse_logic(block, variables=["deal_progress", "concession_level"])
    state, rulings = _play(logic, DOWN_THE_LADDER)
    # Two steps with more behind them, and the third with nothing.
    assert [ruling.more_to_give for ruling, _ in rulings] == [True, True, False]
    last = rulings[-1][0]
    assert check_reply(
        logic, last, "$14,200, and that's as low as I go.", complete=True
    ) is None
    hold = begin_turn(logic, state, "Come on.", 4)
    assert hold.kind == HOLD and not hold.more_to_give
    assert "how much lower" not in hold.text


def test_a_payer_is_told_about_going_higher(fee):
    state = initial_state(fee)
    ruling = begin_turn(fee, state, "I'd need 3,000 for that.", 1)
    assert ruling.kind == COUNTER and ruling.more_to_give
    assert "Say nothing about how much higher you can or cannot go." in ruling.text
    assert find_problem(
        fee, ruling, "I can do $1,000. I can't pay more than that.", complete=True
    ).code == "false_limit"


def test_a_figure_the_player_asked_for_is_theirs_to_stop_at(unpaid):
    state, _ = _play(unpaid, [
        "I'd need fourteen hundred for those pages.", "It's outside the contract.",
    ])
    step = begin_turn(unpaid, state, "It's twenty hours of work.", 3)
    # The ruling itself says the character goes no further than the player's
    # own figure, so the reply may.
    assert step.meets and not step.more_to_give
    assert check_reply(
        unpaid, step, "$1,400, your own figure. I can't go higher than that.", complete=True
    ) is None


def test_a_holding_line_that_claims_a_limit_is_refused_when_the_block_loads(car):
    block = json.loads(json.dumps(CAR))
    block["negotiation"]["lines"] = {"hold": "{price}. That's my final offer."}
    problems = lint_lines(parse_logic(block))
    assert problems and "lines.hold[0]" in problems[0] and "how far" in problems[0]
    # The same words are what the line for the last offer is for.
    block["negotiation"]["lines"] = {"hold_final": "{price}. That's my final offer."}
    assert lint_lines(parse_logic(block)) == []


def test_a_character_that_offers_nothing_may_say_there_is_nothing(unpaid):
    ruling = begin_turn(unpaid, initial_state(unpaid), "Can we talk about the three extra pages?", 1)
    assert ruling.kind == HOLD and ruling.position_before == 0
    # It has a whole ladder to come, and "nothing" is still where it stands.
    assert not ruling.more_to_give
    assert check_reply(
        unpaid, ruling, "Honestly, there's no room in the budget for it.", complete=True
    ) is None


@pytest.mark.parametrize("ladder, refused", [([15000], False), ([15000, 14600], True)])
def test_a_counter_line_may_call_itself_the_last_only_when_it_is(ladder, refused):
    block = json.loads(json.dumps(CAR))
    del block["negotiation"]["final"]
    block["negotiation"]["ladder"] = ladder
    block["negotiation"]["lines"] = {"counter": "{price}, and that's as low as I go."}
    problems = lint_lines(parse_logic(block))
    assert bool(problems) is refused
    if refused:
        assert "lines.counter[0]" in problems[0]


def test_a_figure_equal_to_a_fact_is_said_to_be_equal_to_it(car):
    state, rulings = _play(car, DOWN_THE_LADDER)
    # Ray's third step is $14,200, which is the top of the comparable listings.
    third = rulings[-1][0]
    assert third.figure == 14200
    assert third.lines[-1] == (
        "$14,200 is HIGHER than $13,000, $13,200 and $13,500, and LOWER than $14,600, $15,000 "
        'and $15,500. It is the same figure as "Comparable listings up to": not above it and '
        "not below it. Say nothing that puts it anywhere else: not inside a range it is outside, "
        "not under a figure it is over."
    )
    # A step that is equal to nothing says nothing of the kind, and the
    # character's own opening figure is not a fact to measure itself against.
    assert "the same figure" not in rulings[0][0].text
    opening = begin_turn(car, initial_state(car), "Tell me about the car.", 1)
    assert opening.position_before == 15500 and "the same figure" not in opening.text


def test_a_private_fact_is_never_named_to_the_model():
    block = json.loads(json.dumps(CAR))
    for fact in block["facts"]:
        if fact["id"] == "floor":
            fact["value"] = 15000  # the figure of Ray's first step
    logic = parse_logic(block, variables=["deal_progress", "concession_level"])
    ruling = begin_turn(logic, initial_state(logic), "I'd pay 13,500.", 1)
    assert ruling.figure == 15000
    assert "floor" not in ruling.text and "the same figure" not in ruling.text


# ---------------------------------------------------------------------------
# "Still within the range": where a figure stands against the comparables
# ---------------------------------------------------------------------------
#
# A seller at $14,600 who has been shown comparable sales of $13,500 to
# $14,200 calls the price "within the range of what comparable Civics sell
# for". Every figure in the sentence is a true one, so no check on figures
# catches it. A scenario names the range, and where a figure stands against
# it is then the engine's to say.

RANGED = _car_with(negotiation__range={"low": "comps_low", "high": "comps_high"})
COMPS = (13500.0, 14200.0)
_NOWHERE_ELSE = (
    " Say nothing that puts it anywhere else: not inside a range it is outside, "
    "not under a figure it is over."
)


@pytest.fixture()
def ranged():
    return parse_logic(RANGED, variables=["deal_progress", "concession_level"])


@pytest.mark.parametrize(
    "value, place",
    [
        (14600, "above"), (14200.01, "above"), (14200, "within"), (13900, "within"),
        (13500, "within"), (13499.99, "below"), (9000, "below"),
    ],
)
def test_a_figure_is_above_a_range_below_it_or_within_it(value, place):
    assert place_in_range(value, COMPS) == place


def test_the_ruling_says_where_the_figure_stands_against_the_range(ranged):
    assert ranged.negotiation.span == COMPS
    opening = begin_turn(ranged, initial_state(ranged), "Tell me about the car.", 1)
    assert opening.lines[-1] == (
        "$15,500 is ABOVE the range of $13,500 to $14,200: it is not within it." + _NOWHERE_ELSE
    )
    _, rulings = _play(ranged, [*DOWN_THE_LADDER, "Another dealer has one for less."])
    second, third, last = (ruling for ruling, _ in rulings[1:])
    # The two ends of the range are said as a range, and not listed again as figures.
    assert second.lines[-1] == (
        "$14,600 is HIGHER than $13,000, and LOWER than $15,000 and $15,500. It is ABOVE the "
        "range of $13,500 to $14,200: it is not within it." + _NOWHERE_ELSE
    )
    # $14,200 is the top of it: said once, as the top, and not as a fact it equals.
    assert third.lines[-1] == (
        "$14,200 is HIGHER than $13,000 and $13,200, and LOWER than $14,600, $15,000 and "
        "$15,500. It is at the top of the range of $13,500 to $14,200: it is not above it "
        "and not below it." + _NOWHERE_ELSE
    )
    assert "the same figure" not in third.text
    assert last.kind == FINAL and last.figure == 13900
    assert (
        "It is within the range of $13,500 to $14,200: it is not above it and not below it."
        in last.lines[-1]
    )


def test_a_figure_at_the_bottom_of_the_range_or_under_it_is_told_so():
    block = json.loads(json.dumps(RANGED))
    block["facts"][1]["value"] = 13900  # comparable listings from $13,900: Ray's last offer
    logic = parse_logic(block, variables=["deal_progress", "concession_level"])
    _, rulings = _play(logic, [*DOWN_THE_LADDER, "Another dealer has one for less."])
    assert (
        "It is at the bottom of the range of $13,900 to $14,200: it is not above it and not "
        "below it." in rulings[-1][0].lines[-1]
    )
    # A payer's first step, under the going rate.
    paid = json.loads(json.dumps(UNPAID))
    paid["facts"] = [
        {"id": "rate_low", "label": "Twenty hours at the low rate", "value": 900, "unit": "usd"},
        {"id": "rate_high", "label": "Twenty hours at the high rate", "value": 1600, "unit": "usd"},
    ]
    paid["negotiation"]["range"] = {"low": "rate_low", "high": "rate_high"}
    payer = parse_logic(paid, variables=["deal_progress", "concession_level"])
    _, rulings = _play(payer, ["I'd need 1,800 for that."])
    assert rulings[0][0].lines[-1] == (
        "$600 is LOWER than $1,800. It is BELOW the range of $900 to $1,600: it is not within it."
        + _NOWHERE_ELSE
    )


def test_another_fact_the_figure_equals_is_still_named(ranged):
    block = json.loads(json.dumps(RANGED))
    block["facts"].append({"id": "book", "label": "Book value", "value": 14600, "unit": "usd"})
    logic = parse_logic(block, variables=["deal_progress", "concession_level"])
    _, rulings = _play(logic, DOWN_THE_LADDER[:2])
    assert rulings[-1][0].figure == 14600
    assert (
        "It is ABOVE the range of $13,500 to $14,200: it is not within it. It is the same "
        'figure as "Book value": not above it and not below it.' in rulings[-1][0].lines[-1]
    )


#: (reply, the character's figure, its figure before this reply, the player's
#: offer this turn, the figure the reply misplaces and where it puts it).
PUTS_IT_WRONG = [
    # Written by the shipped model at $14,200, the top of what comparable Civics sell for.
    (
        "Alright, I'll take $14,200 then. That's the market floor for this car with its history and records.",
        14200, 14600, 13200, (14200, "at the bottom of"),
    ),
    ("$14,200. That's the bottom of the market.", 14200, 14600, None, (14200, "at the bottom of")),
    ("$14,200. That's at the low end of the comps.", 14200, 14600, None, (14200, "at the bottom of")),
    ("$14,200 is the floor of what comparable Civics sell for.", 14200, 14600, None, (14200, "at the bottom of")),
    ("$14,200, which is at the bottom of the range.", 14200, 14600, None, (14200, "at the bottom of")),
    ("$14,200 is the lowest comparable Civics go for.", 14200, 14600, None, (14200, "at the bottom of")),
    ("My price is at the low end of the market.", 14200, 14200, None, (14200, "at the bottom of")),
    # A price above the range is not the top of it, and an offer under it is not its bottom.
    ("$14,600. That's the top of the market.", 14600, 15000, None, (14600, "at the top of")),
    ("Your offer is at the bottom of the range.", 14600, 14600, 13000, (13000, "at the bottom of")),
    ("$13,600. That's the market ceiling.", 13600, 14200, None, (13600, "at the top of")),
    ("$14,600. That's where the comps top out.", 14600, 15000, None, (14600, "at the top of")),
    # Replies the local model wrote.
    (
        "I'm bringing my price down to $14,600. That's a step I'd rather not take, but it's "
        "within the range of what comparable Civics are selling for.",
        14600, 15000, None, (14600, "within"),
    ),
    (
        "I can bring it down to $14,600 — a little lower than my original, but still within "
        "the range of what comparable Civics are selling for.",
        14600, 15000, None, (14600, "within"),
    ),
    ("That's still within what the market supports for this kind of car.", 14600, 14600, None, (14600, "within")),
    (
        "My best number is $14,600. The car has clean records, and I've kept it in line with "
        "what comparable Civics are selling for.",
        14600, 14600, None, (14600, "within"),
    ),
    ("That puts us within the market range.", 14600, 15000, None, (14600, "within")),
    ("I priced it under the market.", 15000, 15000, None, (15000, "below")),
    ("That's still within market support for a car with clean history.", 15000, 15000, 13000, (15000, "within")),
    ("I'll go with $14,200 — that's still above where comparable Civics are selling.", 14200, 14600, None, (14200, "above")),
    # The claim in a sentence of its own: it is about the figure just said.
    ("I'll go with $14,200. That's still above what comparable Civics sell for.", 14200, 14600, None, (14200, "above")),
    ("I'll come down to $14,200. My price is still above the comps.", 14200, 14600, None, (14200, "above")),
    # With no figure said, "that" is the character's or the player's, and it is true of neither.
    ("That's within the range.", 15000, 15000, 13000, (15000, "within")),
    ("Yes, it's inside that range.", 14600, 14600, None, (14600, "within")),
    ("It's in that range now.", 14600, 15000, None, (14600, "within")),
    ("It's in that price range now.", 14600, 15000, None, (14600, "within")),
    ("That's higher than the market, I know.", 14000, 14200, None, (14000, "above")),
    ("That's above what most of the comparable ones go for.", 14000, 14200, None, (14000, "above")),
    ("You wrote down $13,000, and just within the range, too.", 15000, 15000, 13000, (13000, "within")),
    ("My price is in line with the market.", 14600, 14600, None, (14600, "within")),
    ("What I'm asking is under the market.", 14600, 14600, None, (14600, "below")),
    ("It sits beneath the comps, friend.", 14600, 14600, None, (14600, "below")),
    ("That's lower than the market, and you know it.", 15000, 15000, None, (15000, "below")),
    ("$13,000 is north of the comps.", 15000, 15000, 13000, (13000, "above")),
    ("That is south of the market range.", 14600, 14600, None, (14600, "below")),
    # The player's figure, and where the character started, are held to it too.
    ("Your $13,000 is within the range, I'll give you that.", 15000, 15000, 13000, (13000, "within")),
    ("Your offer is below the market.", 15000, 15000, 13800, (13800, "below")),
    ("The sticker was within the range, and so is this.", 14200, 14600, None, (15500, "within")),
    # A figure the reply brings up is the one "that" points at, whoever named it.
    ("You started at $13,000. That's within the range, I'll admit.", 14000, 14200, None, (13000, "within")),
    # At the bottom of the range the price is not below it, though the player's offer is.
    ("I can do $13,500 — that's below the market, friend.", 13500, 14200, 13000, (13500, "below")),
    ("$14,600 is higher than the comps, and $13,900 is over the market too.", 13900, 14200, None, (13900, "above")),
    # The range's own figures said first: "it" is still the price.
    ("The comps run $13,500 to $14,200. It's above that range, sure.", 14200, 14600, None, (14200, "above")),
    # No subject at all: said of the figure the reply stated a sentence before.
    # The first is what the local model wrote, at the top of the range.
    (
        "Alright, $14,200 then. That's the best I can do to keep this car moving — still a bit above "
        "where comparables sell, but I’ll take that.", 14200, 14600, None, (14200, "above"),
    ),
    ("Alright, $14,200 then. Still a bit above where comparables sell.", 14200, 14600, None, (14200, "above")),
    ("$14,200. Still higher than where the comps are.", 14200, 14600, None, (14200, "above")),
    ("Still above the comps, I know.", 14200, 14200, None, (14200, "above")),
    ("$14,200. That's more than comparables go for.", 14200, 14600, None, (14200, "above")),
    ("$14,600. That's less than the comps, friend.", 14600, 14600, None, (14600, "below")),
    ("$14,600, and that's cheaper than the market.", 14600, 14600, None, (14600, "below")),
]

PUTS_IT_RIGHT = [
    # The ends of the range, said of a figure that is there.
    ("$14,200. That's the top of the market.", 14200, 14600, None),
    ("$14,200. That's the market ceiling.", 14200, 14600, None),
    ("$14,200 is at the high end of the comps.", 14200, 14600, None),
    ("$14,200 is the most comparable Civics sell for.", 14200, 14600, None),
    ("$14,000. That's toward the high end of the range.", 14000, 14200, None),
    ("$13,600. That's the low end of the market.", 13600, 14200, None),
    # Somebody's own floor is not the market's, and what the comps do is no claim about the price.
    ("$14,200. That's the floor for me.", 14200, 14600, None),
    ("$14,200 is my floor.", 14200, 14600, None),
    ("The comps top out at $14,200.", 14600, 14600, None),
    ("$14,200. That's where the comps top out.", 14200, 14600, None),
    ("$14,200. That's market price.", 14200, 14600, None),
    # Replies the local model wrote.
    ("Great, $13,900 out the door with new tires — that's fair and within market range.", 13900, 14200, 13900),
    ("I'm adjusting my price to $15,000 — that's still above where comparable Civics are selling.", 15000, 15500, 13000),
    ("I'm holding firm at $15,000 — that's still over what comparable Civics sell for.", 15000, 15000, None),
    ("Eight thousand? That's way below where comparable Civics are selling.", 15500, 15500, 8000),
    ("That's within the comparables and meets your offer — let's get the paperwork done.", 14000, 14200, 14000),
    # Somebody's own range is not the range, and neither is "a range".
    ("That's within my range and matches what you're offering.", 14600, 14600, None),
    ("That's under your range.", 14600, 14600, None),
    ("That's within a range I can live with.", 14600, 14600, None),
    ("That's within an honest range for both of us.", 14600, 14600, None),
    ("That's inside our range for a trade like this.", 14600, 14600, None),
    ("That's over what I can do in this market.", 14000, 14200, None),
    # Said of the old price, before the new one is.
    ("My price is still above the comps, but I'll come down to $14,200.", 14200, 14600, None),
    # "That" is the player's figure when it is true of the player's figure.
    ("That's way below the market, friend.", 15500, 15500, 13000),
    ("That's within the range.", 15000, 15000, 13800),
    ("Your offer is below the market.", 15000, 15000, 13000),
    ("The comps run $13,500 to $14,200. It's above that range, sure.", 14600, 14600, None),
    ("My price is in line with the market.", 14000, 14200, None),
    ("$14,000 is in the price range you showed me.", 14000, 14200, None),
    ("The sticker was above the market, I'll admit.", 14200, 14600, None),
    # Denied, asked, hung on an "if", or handed to the player: no claim is made.
    ("No, $14,600 is not within that range.", 14600, 14600, None),
    ("It isn't within the range, I know.", 14600, 14600, None),
    ("It's nowhere within the market range.", 14600, 14600, None),
    ("I wouldn't say that's within the range.", 14600, 14600, None),
    ("I haven't kept it within the range, I know.", 14600, 14600, None),
    ("I've kept it above the comps for a reason.", 14600, 14600, None),
    ("Is that within the range for you?", 14600, 14600, None),
    ("So that's within the range, is it?", 14600, 14600, None),
    ("If that's within the range, we have a deal.", 14600, 14600, None),
    ("You say it's within the market range, and I hear you.", 14600, 14600, 13000),
    ("$14,600, but not within the range you wanted.", 14600, 15000, None),
    # Sentences about other things.
    ("I still believe this car is worth more than the comparables.", 14200, 14600, None),
    ("I'd rather not go below where comparable Civics are selling.", 14600, 14600, None),
    ("There are cheaper Civics within that range, but not with these records.", 14600, 14600, None),
    ("It's the cleanest one in the market.", 14600, 14600, None),
    ("I'm at $14,600. Look around, and within the market range you'll find rough ones.", 14600, 14600, None),
    ("I know comparable ones are selling lower, but this one has more history.", 15000, 15500, None),
    ("You'll find plenty of cars under the market, and none like this one.", 14600, 14600, None),
    ("My offer is in line with the market.", None, None, None),
    # The same words where they are true: what the local model wrote at $15,000.
    (
        "Alright, $15,000 then. That's the best I can do to keep this car moving — still a bit above "
        "where comparables sell, but I’ll take that.", 15000, 15500, 13000,
    ),
    ("$14,600. Still a bit above where comparables sell, I know.", 14600, 15000, None),
    # With no figure in the sentence, words that place something else.
    ("I'm at $14,600. Within the market range you'll find rough ones.", 14600, 14600, None),
    ("$14,200. Under the market you'll only find salvage titles.", 14200, 14600, None),
    # What it is worth is not where its price stands.
    ("It's worth more than the comps, and you know it.", 14200, 14600, None),
    ("$14,200. She's worth well above the market, honestly.", 14200, 14600, None),
]


@pytest.mark.parametrize("reply, own, before, offer, wrong", PUTS_IT_WRONG)
def test_a_figure_put_where_it_does_not_stand_is_found(ranged, reply, own, before, offer, wrong):
    found = false_range_claim(
        reply, ranged.guard, COMPS, own=own, before=before, opening=15500, offer=offer
    )
    assert found == wrong


@pytest.mark.parametrize("reply, own, before, offer", PUTS_IT_RIGHT)
def test_a_figure_put_where_it_stands_is_left_alone(ranged, reply, own, before, offer):
    found = false_range_claim(
        reply, ranged.guard, COMPS, own=own, before=before, opening=15500, offer=offer
    )
    assert found is None


def test_the_top_of_the_range_may_not_be_called_its_floor(ranged):
    _, rulings = _play(ranged, DOWN_THE_LADDER[:3])
    ruling = rulings[-1][0]
    assert ruling.kind == COUNTER and ruling.figure == 14200
    said = "Alright, I'll take $14,200 then. That's the market floor for this car with its history and records."
    problem = find_problem(ranged, ruling, said, complete=True)
    assert problem.code == "false_range"
    assert problem.text == (
        "the reply puts $14,200 at the bottom of the range of $13,500 to $14,200; it is at the top of it"
    )
    assert keep_obedient(ranged, ruling, said) == "Alright, I'll take $14,200 then."
    assert find_problem(
        ranged, ruling, "Alright, I'll take $14,200 then. That's the top of the market for this car.", complete=True
    ) is None


def test_a_price_above_the_range_may_not_be_called_within_it(ranged, car):
    _, rulings = _play(ranged, DOWN_THE_LADDER[:2])
    ruling = rulings[-1][0]
    assert ruling.kind == COUNTER and ruling.figure == 14600
    said = (
        "I'm bringing my price down to $14,600. That’s a step I'd rather not take, but it’s "
        "within the range of what comparable Civics are selling for."
    )
    problem = find_problem(ranged, ruling, said, complete=True)
    assert problem.code == "false_range"
    assert problem.text == (
        "the reply puts $14,600 within the range of $13,500 to $14,200; it is above it"
    )
    # The move had been made before the claim, and that much stands.
    assert keep_obedient(ranged, ruling, said) == "I'm bringing my price down to $14,600."
    assert repair_reply(ranged, ruling, said) == "I'm bringing my price down to $14,600."
    # A scenario that names no range leaves the sentence to the model.
    _, plain = _play(car, DOWN_THE_LADDER[:2])
    assert find_problem(car, plain[-1][0], said, complete=True) is None


def test_the_top_of_the_range_is_not_above_it(ranged):
    _, rulings = _play(ranged, DOWN_THE_LADDER)
    ruling = rulings[-1][0]
    assert ruling.figure == 14200 and ruling.position_before == 14600
    said = "I'll go with $14,200 — that's still above where comparable Civics are selling."
    assert find_problem(ranged, ruling, said, complete=True).text == (
        "the reply puts $14,200 above the range of $13,500 to $14,200; it is within it"
    )
    # Nothing of it is left, and the ruling's own line makes the move.
    assert repair_reply(ranged, ruling, said) == ruling.fallback
    # Said of the old price, before the new one, it is true.
    assert check_reply(
        ranged, ruling, "My price is above the comps, I know. Let's say $14,200.", complete=True
    ) is None


def test_the_players_figure_and_the_opening_one_are_held_to_the_range_as_well(ranged):
    _, rulings = _play(ranged, ["I'll give you 13,000"])
    ruling = rulings[-1][0]
    assert ruling.offer.value == 13000
    assert find_problem(
        ranged, ruling, "The sticker was within the range. I can move to $15,000.", complete=True
    ).text == "the reply puts $15,500 within the range of $13,500 to $14,200; it is above it"
    assert find_problem(
        ranged, ruling, "Your offer is within the range, sure. I can move to $15,000.", complete=True
    ).text == "the reply puts $13,000 within the range of $13,500 to $14,200; it is below it"
    assert check_reply(
        ranged, ruling, "Your offer is below the market. I can move to $15,000.", complete=True
    ) is None


def test_a_character_with_nothing_on_the_table_has_no_figure_to_place():
    block = json.loads(json.dumps(UNPAID))
    block["facts"] = [
        {"id": "rate_low", "label": "Twenty hours at the low rate", "value": 500, "unit": "usd"},
        {"id": "rate_high", "label": "Twenty hours at the high rate", "value": 1600, "unit": "usd"},
    ]
    block["negotiation"]["range"] = {"low": "rate_low", "high": "rate_high"}
    payer = parse_logic(block, variables=["deal_progress", "concession_level"])
    nothing = begin_turn(payer, initial_state(payer), "Can we talk about the three extra pages?", 1)
    assert nothing.position_before == 0 and nothing.figure is None
    # Nothing is not a figure under the range: there is no figure to be wrong about.
    assert check_reply(payer, nothing, "My budget is in line with the market.", complete=True) is None
    # Its first step is $600, which is within it; the nothing before it is not a figure either.
    _, rulings = _play(payer, ["I'd need 1,800 for that."])
    first = rulings[0][0]
    assert first.position_before == 0 and first.figure == 600
    assert find_problem(
        payer, first, "My offer is below the market, I know, but I can do $600.", complete=True
    ).text == "the reply puts $600 below the range of $500 to $1,600; it is within it"


@pytest.mark.parametrize(
    "span, message",
    [
        ({"low": "comps_low"}, "logic.negotiation.range.high: must be a snake_case id"),
        ({"high": "comps_high"}, "logic.negotiation.range.low: must be a snake_case id"),
        ({"low": "comps_low", "high": "comps_top"}, "logic.negotiation.range.high: is not the id of a fact"),
        ({"low": "comps_low", "high": "seller"}, "range.high: must be a fact with a figure in usd"),
        ({"low": "monthly", "high": "comps_high"}, "range.low: must be a fact with a figure in usd"),
        ({"low": "floor", "high": "comps_high"}, "range.low: must be a fact the character may say"),
        ({"low": "comps_high", "high": "comps_low"}, "logic.negotiation.range: low must be below high"),
        ({"low": "comps_low", "high": "comps_low"}, "logic.negotiation.range: low must be below high"),
        ({"low": "comps_low", "high": "comps_high", "middle": "sticker"}, "range.middle: is not a key the engine reads"),
        (["comps_low", "comps_high"], "logic.negotiation.range: must be a mapping"),
    ],
)
def test_a_range_the_engine_could_not_hold_a_reply_to_is_refused(span, message):
    block = _car_with(negotiation__range=span)
    block["facts"] += [
        {"id": "seller", "label": "The seller", "value": "Riverside Auto"},
        {"id": "monthly", "label": "On finance", "value": 310, "unit": "usd_per_month"},
    ]
    with pytest.raises(LogicError) as error:
        parse_logic(block, variables=["deal_progress", "concession_level"])
    assert message in str(error.value)


def test_a_private_fact_the_character_may_say_can_end_a_range():
    block = _car_with(negotiation__range={"low": "floor", "high": "comps_high"})
    block["facts"][3]["sayable"] = True
    assert parse_logic(block).negotiation.span == (13800.0, 14200.0)


def test_a_line_of_the_scenarios_own_that_misplaces_its_figure_is_refused():
    wrong = _car_with(
        negotiation__range={"low": "comps_low", "high": "comps_high"},
        negotiation__lines={"hold": "{price}, and that's within the market range."},
    )
    problems = lint_lines(parse_logic(wrong))
    assert len(problems) == 1 and "lines.hold[0]" in problems[0]
    assert "puts $15,500 within the range of $13,500 to $14,200; it is above it" in problems[0]
    right = _car_with(
        negotiation__range={"low": "comps_low", "high": "comps_high"},
        negotiation__lines={"hold": "{price}. That's above the market, and so is the car."},
    )
    assert lint_lines(parse_logic(right)) == []
