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
from dataclasses import fields, replace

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
    item_counting,
    item_dropping,
    item_offered,
    items_checked,
    keep_obedient,
    lint_lines,
    load_state,
    missing_requirements,
    parse_logic,
    player_accepts,
    position_lines,
    public_view,
    read_cancelled,
    read_kept,
    read_offer,
    read_order,
    repair_reply,
    report,
    states_figure,
    success_allowed,
)
from convsim_core.scenario_logic.amounts import counted_in
from convsim_core.scenario_logic.engine import P_SIDE, WHY_BETTER_OFFER, WHY_MET, WHY_NAMED
from convsim_core.scenario_logic.reading import (
    NumberGuard,
    claims_limit,
    confirms,
    count_said,
    echoes,
    false_range_claim,
    limit_backwards,
    npc_accepts,
    phrase_hit,
    place_in_range,
    says_yes,
    takes_standing,
)
from convsim_core.scenario_logic.text import only_opens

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
        "okay, sold!",
        "No problem, it's a deal.",
    ],
)
def test_words_that_name_the_deal_are_an_acceptance(line):
    assert player_accepts(line)


@pytest.mark.parametrize("line", ["That works for me", "Let's do it", "Sure.", "Sounds good, thanks."])
def test_a_plain_yes_names_no_deal(line):
    # A yes is a yes to something. Which thing is for the engine to settle:
    # it closes a deal only in answer to the character's own question.
    assert says_yes(line) and not player_accepts(line)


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
    assert "$3,000 is $2,500 HIGHER than your offer of $500" in first.text
    assert "more than you will agree to" in first.text
    assert "offer to pay $1,000, up from $500." in first.text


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
    # One step in four each time he moves: steps, not dollars.
    assert conceded == [25, 50, 50, 75]
    assert progress == sorted(progress), "a lowball must not undo the gap already closed"
    assert car.derived_variables == ["deal_progress", "concession_level"]


@pytest.mark.parametrize("last_offer, limit", [(13900, 13800), (13000, 12900), (11000, 10500)])
def test_the_concession_meter_cannot_be_divided_back_into_the_last_figure(last_offer, limit):
    # The player sees this meter, and knows what the character has come down
    # by. A reading of dollars conceded over dollars there are to concede
    # hands over the figure the character keeps to itself: $500 at a reading
    # of 31 is $1,600 to give, so a last offer of $13,900. Counted in steps,
    # the reading is the same whatever the steps to come are worth.
    block = _car_with(
        negotiation__final__value=last_offer, negotiation__limit=limit, negotiation__lowball=limit - 2000,
        negotiation__outcomes=[
            {"id": "best", "label": "Best deal on the lot", "at_or_better": last_offer},
            {"id": "over", "label": "Overpaid", "ending": "failure"},
        ],
    )
    logic = parse_logic(block, variables=["deal_progress", "concession_level"])
    _, rulings = _play(logic, ["13,500", "the comps say so", "I could walk away"])
    assert [result.variables["concession_level"] for _, result in rulings] == [25, 50, 75]


def test_a_figure_between_two_steps_counts_as_half_a_step(car):
    # He meets a buyer who is already between two of his steps: more than
    # one step, less than two, and nothing about how far the next one goes.
    state, rulings = _play(car, ["I'll give you 14,800", "the comps say 13,500"])
    assert state.position == 14800
    assert [result.variables["concession_level"] for _, result in rulings] == [25, 38]
    # A character with no steps to give has given nothing until it takes an offer.
    flat = _car_with(negotiation__ladder=[], negotiation__limit=15000, negotiation__lowball=12500)
    del flat["negotiation"]["final"]
    flat["negotiation"]["outcomes"] = [{"id": "over", "label": "Overpaid", "ending": "failure"}]
    logic = parse_logic(flat, variables=["deal_progress", "concession_level"])
    _, held = _play(logic, ["14,000"])
    assert held[0][1].variables["concession_level"] == 0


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


@pytest.mark.parametrize(
    "reply, wrong",
    [
        ("$9,000 is higher than $15,500, right?", True),
        ("Your offer is above my price — does that work for you?", True),
        ("Your $9,000 is more than my $15,500, so do we have a deal?", True),
        ("$15,500 is already lower than $9,000, isn't that fair?", True),
        ("$9,000 is lower than $15,500, right?", False),
        ("Your offer is below my price — can you come up?", False),
        # Asked from the start, or doubted at the end: nothing is claimed.
        ("Is $9,000 higher than $15,500?", False),
        ("Do you think $9,000 is more than $15,500?", False),
        ("So $9,000 is higher than $15,500, is it?", False),
        ("Why would $9,000 be higher than $15,500 — any idea?", False),
        ("You're saying $9,000 is higher than $15,500?", False),
    ],
)
def test_a_comparison_made_on_the_way_to_a_question_is_still_made(car, reply, wrong):
    problem = find_problem(car, _lowball(car), reply)
    assert (problem is not None and problem.code == "false_comparison") == wrong, problem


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
    for line in ["1,570.", "I'd rather keep 12 months. 1,570 then.", "I'll take the 1,570."]:
        taken = begin_turn(lease, state, line, 4)
        assert (taken.kind, taken.why, taken.figure) == (ACCEPT, "accepted_without_terms", 1570), line
        assert not taken.with_terms
        assert "without the terms of your final offer" in taken.lines[0]
    # What that offer comes with is for the scenario to say (``without_terms``).
    # Where it says nothing, "on twelve months" may be asking for more.
    line = "I'll take the 1,570 on twelve months."
    asked = begin_turn(lease, state, line, 4)
    assert (asked.kind, asked.asks_deal, asked.attached) == (HOLD_FINAL, 1570, True)
    told_so = parse_logic({**LEASE, "negotiation": {**LEASE["negotiation"], "final": {
        **LEASE["negotiation"]["final"], "without_terms": ["twelve months", "12 months"],
    }}})
    assert (begin_turn(told_so, state, line, 4).kind, begin_turn(told_so, state, line, 4).figure) == (ACCEPT, 1570)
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
# Two offers stand: either is taken by what it is called
# ---------------------------------------------------------------------------

#: The same lease, with the words for its last offer's terms and for the deal
#: that stands without them.
LEASE_NAMED = json.loads(json.dumps(LEASE))
LEASE_NAMED["negotiation"]["final"].update(
    terms=["18 month", "eighteen month", "year and a half", "longer lease"],
    without_terms=["12 month", "twelve month", "one year", "shorter lease"],
)
_EIGHTEEN = ("18 month", "18-month", "18 months", "eighteen month", "eighteen months", "year and a half", "longer lease")
_TWELVE = ("12 month", "12 months", "twelve month", "twelve-month", "twelve months", "one year", "shorter lease")


def _named_lease_at_two_offers(extra=()):
    lease = parse_logic(LEASE_NAMED)
    state, rulings = _play(lease, TO_THE_TERMS + list(extra))
    assert (state.position, state.plain_position) == (1540, 1570)
    return lease, state, rulings


@pytest.mark.parametrize(
    "line, final, plain",
    [
        # Words that could mean nothing else.
        ("I'll take the 18-month lease.", "taken", None),
        ("I'll take the 18-month lease at 1,540.", "taken", None),
        ("Let's do 18 months at 1,540.", "taken", None),
        ("Okay, 18 months it is.", "taken", None),
        ("Fine, I'll sign for 18 months.", "taken", None),
        ("Okay, I'll sign the 18-month lease.", "taken", None),
        ("I'll do the 18 months.", "taken", None),
        ("I want the 18-month lease.", "taken", None),
        ("I'd like the eighteen months, thanks.", "taken", None),
        ("I'll go with the year and a half.", "taken", None),
        ("Sign me up for 18 months.", "taken", None),
        ("Put me down for the year and a half.", "taken", None),
        ("I'll take the longer lease.", "taken", None),
        ("Deal. The 18-month one.", "taken", None),
        ("I'll take the 18-month lease. When do I sign?", "taken", None),
        ("I'll take the twelve months.", None, "taken"),
        ("I'll stick with the twelve-month lease.", None, "taken"),
        ("Let's go with twelve months at 1,570.", None, "taken"),
        ("I'll keep the one-year lease at 1,570.", None, "taken"),
        ("I'll renew for twelve months.", None, "taken"),
        ("I'll take the shorter lease.", None, "taken"),
        # With its figure, a plain yes is an offer of that figure.
        ("1,540 on 18 months works for me.", "taken", None),
        ("1,540 on the 18-month lease works for me.", "taken", None),
        ("I'll take 1,540.", "taken", None),
        ("1,540 works.", "taken", None),
        ("1,570 works.", None, "taken"),
        ("1,570 it is.", None, "taken"),
        ("One year at 1,570 works.", None, "taken"),
        # Named, and no more: something to ask about.
        ("The 18-month one.", "named", None),
        ("18 months.", "named", None),
        ("Eighteen months, please.", "named", None),
        ("The longer lease.", "named", None),
        ("The 18-month lease at 1,540, please.", "named", None),
        ("1,540.", "named", None),
        ("Okay, the eighteen-month lease.", "named", None),
        ("Yes, 18 months.", "named", None),
        ("Fine. Eighteen months.", "named", None),
        ("All right, eighteen months.", "named", None),
        ("The 18-month lease works for me.", "named", None),
        ("The 18-month lease sounds good.", "named", None),
        ("18 months is fine.", "named", None),
        ("I can do 18 months.", "named", None),
        ("We can do the 18 months.", "named", None),
        ("I'd do 18 months for 1,540.", "named", None),
        ("Twelve months.", None, "named"),
        ("The twelve-month one.", None, "named"),
        ("Twelve months at 1,570, then.", None, "named"),
        ("I'd rather do twelve months.", None, "named"),
        ("I'd rather keep 12 months.", None, "named"),
        # A no to one of them takes neither, and leaves the rest of the line to say.
        ("No, I don't want the eighteen months. I'll take the twelve-month lease at 1,570.", None, "taken"),
        ("No to 18 months. I'll take the twelve-month lease.", None, "taken"),
        ("I don't want 18 months.", None, None),
        ("Not the 18 months.", None, None),
        ("I won't take the 18-month lease.", None, None),
        ("I can't do 18 months.", None, None),
        ("No 18 months.", None, None),
        ("No eighteen months, please.", None, None),
        ("No way. 18 months.", None, None),
        ("I'd rather not do 18 months.", None, None),
        # A no or a change of mind said first turns to what follows it.
        ("No, I'll take the 18-month lease.", "taken", None),
        ("No. I'll take the 18-month lease.", "taken", None),
        ("Actually, I'll take the 18-month lease.", "taken", None),
        ("Actually, no. I'll take the 18-month lease.", "taken", None),
        ("Wait, I'll take the 18-month lease.", "taken", None),
        ("Never mind, I'll take the twelve-month lease.", None, "taken"),
        ("No, the 18 months.", "named", None),
        ("Nope. Twelve months.", None, "named"),
        # Said after, it takes the yes back.
        ("I'll take the 18-month lease. Actually, wait.", None, None),
        ("I'll take the 18-month lease. Actually.", None, None),
        ("I'll take the 18-month lease. No, wait.", None, None),
        ("I'll take the 18-month lease, actually.", None, None),
        ("I'll take the 18-month lease. Just kidding.", None, None),
        ("Deal. Actually, the 18-month one.", None, None),
        ("I'll take the twelve months. Actually, I'll take the 18-month lease.", None, None),
        # Both offers in one breath, or one offer's figure on the other's terms.
        ("I'll take 1,540 for 12 months.", None, None),
        ("I don't want 18 months. I'll take 1,540 for 12 months.", None, None),
        ("18 months or twelve, I can't decide.", None, None),
        ("I'll take the 18-month lease. Is 1,570 still on twelve?", None, None),
        ("I don't want 18 months, I want twelve.", None, None),
        # Another figure.
        ("I'll take the 18-month lease at 1,530.", None, None),
        ("I'd take 18 months at 1,500.", None, None),
        ("I can do 18 months if the rent is 1,500.", None, None),
        # A condition, something added, second thoughts.
        ("I'll take the 18-month lease if you fix the dishwasher.", None, None),
        ("I'll take the 18-month lease, but only with new carpet.", None, None),
        ("I'll take the 18-month lease when you fix the heating.", None, None),
        ("I'll take the 18-month lease once I've talked to my wife.", None, None),
        ("I'll take the 18-month lease provided the rent stays flat.", None, None),
        ("I'll take the 18-month lease, unless you can do better.", None, None),
        ("I'll take the 18-month lease and a parking spot.", None, None),
        ("I'll take the 18-month lease at 1,540, with the first month free.", None, None),
        ("18 months at 1,540 and you repaint.", None, None),
        ("18 months is fine, but I want new carpet.", None, None),
        ("Okay to the 18 months, as long as I can break it early.", None, None),
        ("I would take the 18-month lease if I could.", None, None),
        ("I'd take the 18-month lease, but my job might move me.", None, None),
        ("Maybe the 18-month lease.", None, None),
        ("I might take the 18-month lease.", None, None),
        ("I'll probably take the 18-month lease.", None, None),
        ("I could maybe do 18 months.", None, None),
        ("I'll think about the 18-month lease.", None, None),
        ("Let me think about the 18 months.", None, None),
        ("I'm thinking about the 18-month lease.", None, None),
        ("I'm not sure about 18 months.", None, None),
        ("The 18 months, hmm.", None, None),
        ("Suppose I take the 18-month lease.", None, None),
        ("I'll take the 18-month lease into consideration.", None, None),
        ("I want the 18-month lease to be cheaper.", None, None),
        ("I want to see the 18-month lease in writing first.", None, None),
        ("Send me the 18-month lease and I'll look it over.", None, None),
        # A question, a complaint, or the words said of something else.
        ("1,540 on 18 months?", None, None),
        ("Can I take the 18-month lease?", None, None),
        ("Why would I take the 18-month lease?", None, None),
        ("What about the 18-month lease, does it include parking?", None, None),
        ("The 18-month lease. Does it include parking?", None, None),
        ("If I take the 18-month lease, can I sublet?", None, None),
        ("18 months is a long time.", None, None),
        ("The 18-month lease is too long for me.", None, None),
        ("1,540 on 18 months is too much.", None, None),
        ("I hate the idea of 18 months.", None, None),
        ("I was hoping to avoid the 18-month lease.", None, None),
        ("Tell me more about the 18-month lease.", None, None),
        ("My partner wants the 18-month lease.", None, None),
        ("You said 1,540 on 18 months.", None, None),
        ("I've paid on time for 18 months.", None, None),
        ("I'll be gone in 18 months.", None, None),
        ("I've lived here twelve months already.", None, None),
        ("I only have 12 months left on my visa.", None, None),
        # A yes that names neither.
        ("Sure.", None, None),
        ("Deal.", None, None),
        ("I'll take it.", None, None),
    ],
)
def test_a_line_takes_one_of_two_standing_offers_only_in_so_many_words(line, final, plain):
    guard = parse_logic(LEASE_NAMED).guard
    assert takes_standing(
        line, guard, figure=1540, phrases=_EIGHTEEN, other_figure=1570, other_phrases=_TWELVE
    ) == final, line
    assert takes_standing(
        line, guard, figure=1570, phrases=_TWELVE, other_figure=1540, other_phrases=_EIGHTEEN
    ) == plain, line


@pytest.mark.parametrize(
    "line, figure, terms",
    [
        ("I'll take the 18-month lease.", 1540, True),
        ("Okay, eighteen months it is.", 1540, True),
        ("Fine, I'll sign for 18 months.", 1540, True),
        ("1,540 on 18 months works for me.", 1540, True),
        ("I'll go with the year and a half.", 1540, True),
        ("I'll take the longer lease.", 1540, True),
        ("I'll take the twelve months.", 1570, False),
        ("I'll stick with the twelve-month lease.", 1570, False),
        ("No to 18 months. I'll take the twelve-month lease.", 1570, False),
        ("I'll renew for one year.", 1570, False),
    ],
)
def test_an_offer_taken_by_its_terms_is_the_deal(line, figure, terms):
    lease, state, _ = _named_lease_at_two_offers()
    taken = begin_turn(lease, state, line, 4)
    assert (taken.kind, taken.figure, taken.with_terms) == (ACCEPT, figure, terms), line
    assert taken.why == ("accepted_in_words" if terms else "accepted_without_terms")
    closed = finish_turn(lease, state, taken, taken.fallback, [])
    assert closed.ending == "success" and closed.state.agreed == figure
    assert closed.state.outcome.get("terms") == ("on an 18-month lease" if terms else None)
    # The line that closes it says what it comes with, and passes its own check.
    assert ("on an 18-month lease" in taken.fallback) is terms
    assert check_reply(lease, taken, taken.fallback, complete=True) is None


def test_an_offer_that_is_only_named_is_asked_about_before_it_is_a_deal():
    lease, state, _ = _named_lease_at_two_offers()
    for line in ["The 18-month one.", "Okay, 18 months.", "18 months is fine.", "I can do 18 months."]:
        named = begin_turn(lease, state, line, 4)
        assert (named.kind, named.why, named.figure) == (HOLD_FINAL, "asked_for_deal", None), line
        assert named.asks_deal == 1540
        assert named.question == "So do we have a deal at $1,540 a month, on an 18-month lease?"
    assert named.lines[0] == (
        "In the line below, the tenant names one of your two offers, $1,540 a month (on an 18-month "
        "lease), without saying plainly that they take it. No deal is made yet: you ask."
    )
    assert named.fallback == (
        "My final offer is $1,540 a month, on an 18-month lease. Without those terms, it is $1,570 a month. "
        "So do we have a deal at $1,540 a month, on an 18-month lease?"
    )
    assert check_reply(lease, named, named.fallback, complete=True) is None
    asked = finish_turn(lease, state, named, named.fallback, [])
    assert asked.ending is None and asked.state.agreed is None
    assert report(lease, asked.state)["ledger"]["rows"][-1]["text"] == (
        "You named one of The character's two offers, $1,540 a month, on an 18-month lease, without "
        "plainly taking it. The character asked whether it was a deal. No deal yet."
    )
    # The yes that answers it is the deal, terms and all.
    yes = begin_turn(lease, asked.state, "Yes.", 5)
    assert (yes.kind, yes.figure, yes.with_terms) == (ACCEPT, 1540, True)
    closed = finish_turn(lease, asked.state, yes, yes.fallback, [])
    assert closed.state.outcome["terms"] == "on an 18-month lease"
    assert report(lease, closed.state)["ledger"]["rows"][-1]["text"] == (
        "The character had asked whether $1,540 a month, on an 18-month lease, was a deal, and you said yes."
    )
    # The other one is asked about without the terms.
    plain = begin_turn(lease, state, "Twelve months.", 4)
    assert (plain.kind, plain.why, plain.asks_deal) == (HOLD_FINAL, "asked_for_deal", 1570)
    assert plain.question == "So do we have a deal at $1,570 a month?"
    assert "$1,570 a month, the one without those terms" in plain.lines[0]
    assert report(lease, finish_turn(lease, state, plain, plain.fallback, []).state)["ledger"]["rows"][-1]["text"] == (
        "You named one of The character's two offers, $1,570 a month, without plainly taking it. "
        "The character asked whether it was a deal. No deal yet."
    )


def test_a_name_answers_which_of_the_two():
    lease, state, rulings = _named_lease_at_two_offers(["Okay."])
    assert rulings[-1][0].why == "which_offer"
    for line, figure, terms in [
        ("The 18-month one.", 1540, True),
        ("Eighteen months.", 1540, True),
        ("I can do 18 months.", 1540, True),
        ("Twelve months.", 1570, False),
        ("The twelve-month one, please.", 1570, False),
    ]:
        taken = begin_turn(lease, state, line, 5)
        assert (taken.kind, taken.figure, taken.with_terms) == (ACCEPT, figure, terms), line
    # Not one that comes with a condition, a complaint or nothing to tell them apart.
    for line in ["The 18-month one, if you fix the sink.", "18 months is a long time.", "The first one.", "Yes."]:
        assert begin_turn(lease, state, line, 5).kind == HOLD_FINAL, line


def test_the_other_offer_named_in_answer_to_a_deal_question_is_asked_about_in_turn():
    lease, state, rulings = _named_lease_at_two_offers(["The 18-month one."])
    assert rulings[-1][0].asks_deal == 1540
    # Asked about eighteen months, "twelve months" is no yes to anything yet.
    other = begin_turn(lease, state, "Twelve months.", 5)
    assert (other.kind, other.why, other.asks_deal) == (HOLD_FINAL, "asked_for_deal", 1570)
    # Naming the one that was asked about answers the question.
    same_one = begin_turn(lease, state, "The 18-month one.", 5)
    assert (same_one.kind, same_one.figure, same_one.with_terms) == (ACCEPT, 1540, True)
    # Words that take the other one outright still do.
    switched = begin_turn(lease, state, "Actually, I'll take the twelve months.", 5)
    assert (switched.kind, switched.why, switched.figure) == (ACCEPT, "accepted_without_terms", 1570)


def test_a_deal_question_the_character_asks_of_one_of_two_offers_is_answered_by_a_yes():
    lease, state, _ = _named_lease_at_two_offers()
    hold = begin_turn(lease, state, "That is a lot of money.", 4)
    assert (hold.kind, hold.also_own, hold.asks_deal) == (HOLD_FINAL, (1570,), None)

    def yes_after(said):
        assert check_reply(lease, hold, said, complete=True) is None, said
        after = finish_turn(lease, state, hold, said, []).state
        return after.rows[-1].get("asked_deal"), begin_turn(lease, after, "Yes.", 5)

    # Nobody told the character to ask. The question says which offer, so a
    # yes can only be a yes to that one.
    asked, taken = yes_after("I understand. So do we have a deal at $1,540 a month, on an 18-month lease?")
    assert asked == 1540 and (taken.kind, taken.figure, taken.with_terms) == (ACCEPT, 1540, True)
    asked, taken = yes_after("I understand. So do we have a deal at $1,570 a month on twelve months?")
    assert asked == 1570 and (taken.kind, taken.why, taken.figure) == (ACCEPT, "accepted_without_terms", 1570)
    # One that says neither figure, or both, asks for neither: with two
    # offers standing, the last one said is not the one asked for.
    for said in [
        "On an 18-month lease it is $1,540 a month. On twelve months it is $1,570 a month. Do we have a deal?",
        "I understand. It is $1,540 a month on an 18-month lease. Do we have a deal?",
        "Do we have a deal at $1,540 a month on an 18-month lease, or at $1,570 on twelve months?",
        "It is $1,540 a month on an 18-month lease, or $1,570 on twelve months. Which of the two will you take?",
        "I hear you. Those are the two offers I have.",
    ]:
        asked, unsure = yes_after(said)
        assert asked is None and (unsure.kind, unsure.why) == (HOLD_FINAL, "which_offer"), said


def test_without_words_of_its_own_an_offer_is_called_by_the_phrases_of_its_moves():
    # LEASE lists no words for either deal: the move that puts the terms forward has them.
    lease, state = _lease_at_two_offers()
    taken = begin_turn(lease, state, "I'll take the 18-month lease.", 4)
    assert (taken.kind, taken.figure, taken.with_terms) == (ACCEPT, 1540, True)
    assert begin_turn(lease, state, "I'll take the longer lease.", 4).kind == ACCEPT
    # Nothing calls the other deal by name, so only its figure takes it.
    assert begin_turn(lease, state, "I'll take the twelve months.", 4).kind == HOLD_FINAL
    assert begin_turn(lease, state, "I'll take the 1,570.", 4).figure == 1570


def test_a_reply_that_makes_the_last_offer_has_to_say_its_terms():
    lease, _, rulings = _named_lease_at_two_offers()
    final = rulings[-1][0]
    assert final.kind == FINAL and final.figure == 1540
    owed = "the reply says $1,540 a month and never what it comes with (on an 18-month lease): say the terms"
    for said in [
        "I can do $1,540 a month. That's my final offer.",
        "That changes things. I can do $1,540 a month.",
        "Fine. $1,540 a month, and that is as far as I go.",
        # The number is the terms: "a longer lease" does not say how long.
        "I can do $1,540 a month if you take a longer lease. That's my final offer.",
        "With a year and a half commitment I can do $1,540 a month. That's final.",
        # And it is a number of months, not of anything else.
        "I have 18 units to fill, so I can do $1,540 a month. That's my final offer.",
    ]:
        assert check_reply(lease, final, said, complete=True) == owed, said
        # Sentence by sentence nothing is wrong yet: the terms may still be coming.
        assert check_reply(lease, final, said) is None, said
        mended = repair_reply(lease, final, said)
        assert mended.startswith(said) and "on an 18-month lease" in mended
        assert check_reply(lease, final, mended, complete=True) is None, mended
    for said in [
        "I can do $1,540 a month on an 18-month lease. That's my final offer.",
        "If you sign for eighteen months, I can do $1,540 a month. That is my last offer.",
        "An 18-month lease changes things. I can do $1,540 a month. That's my final offer.",
        "You've been at $1,570, but with an 18-month lease I can do better: $1,540 a month. That's my final offer.",
    ]:
        assert check_reply(lease, final, said, complete=True) is None, said
        assert repair_reply(lease, final, said) == said
    # What a streamed reply has added once its last sentence is out.
    said = "That changes things. I can do $1,540 a month."
    assert closing_words(lease, final, said) == (
        "My final offer is $1,540 a month, on an 18-month lease. Without those terms, it is $1,570 a month."
    )
    assert closing_words(lease, final, "That changes things.") == final.fallback


def test_a_last_offers_terms_are_not_put_on_the_other_figure_nor_its_figure_on_other_terms():
    lease, _, rulings = _named_lease_at_two_offers()
    final = rulings[-1][0]
    wrong_figure = "the reply puts $1,570 a month on an 18-month lease: those terms are not part of that figure"
    wrong_terms = "the reply offers $1,540 a month on other terms than it comes with (on an 18-month lease)"
    for said, problem in [
        ("On an 18-month lease it is $1,570 a month. That's my final offer.", wrong_figure),
        ("Fine. $1,540 a month, same twelve-month lease as before. That's my final offer.", wrong_terms),
        ("I can do $1,540 a month on a twelve-month lease.", wrong_terms),
    ]:
        # Wrong as the sentence is written: a streamed reply never shows it.
        assert check_reply(lease, final, said) == problem, said
        mended = repair_reply(lease, final, said)
        assert check_reply(lease, final, mended, complete=True) is None, mended
    # Turned down, it is the terms that are taken away.
    said = "I can do $1,540 a month, but not on an 18-month lease. That's my final offer."
    assert check_reply(lease, final, said, complete=True) is not None
    # Saying what each figure comes with is the whole point.
    for said in [
        "On an 18-month lease it is $1,540 a month. On twelve months it is $1,570 a month. That is my final offer.",
        "On twelve months it stays $1,570 a month, but on eighteen months I can do $1,540 a month. That is my final offer.",
    ]:
        assert check_reply(lease, final, said, complete=True) is None, said


def test_holding_at_two_offers_the_last_one_is_not_repeated_without_its_terms():
    lease, state, _ = _named_lease_at_two_offers()
    hold = begin_turn(lease, state, "Hmm, let me think about it.", 4)
    assert hold.kind == HOLD_FINAL and hold.also_own == (1570,)
    for said, caught in [
        ("Take your time. My offer stands at $1,540 a month.", True),
        ("Take your time. $1,540 a month on a 12-month lease is as far as I go.", True),
        ("Take your time. On the 18-month lease it's $1,570 a month.", True),
        ("Take your time. Both offers stand.", False),
        ("Take your time. $1,540 on the 18-month lease, or $1,570 on twelve months.", False),
        ("I can do $1,570 on twelve months, or $1,540 on eighteen.", False),
        ("Of course. The 18-month lease gets you $1,540 a month; otherwise it's $1,570.", False),
        ("I understand. The twelve-month rent is $1,570 a month, and that hasn't changed.", False),
        # Turned down for the other terms, the figure is not offered on them.
        ("I can't do $1,540 on twelve months. That figure needs the 18-month lease; on twelve months it's $1,570.", False),
        ("$1,540 only comes with the 18-month lease. Without it, the rent is $1,570 a month.", False),
    ]:
        assert (check_reply(lease, hold, said, complete=True) is not None) is caught, said
        mended = repair_reply(lease, hold, said)
        assert (mended != said) is caught
        assert check_reply(lease, hold, mended, complete=True) is None, mended
    # The tenant asks for the lower rent without the longer lease: it is refused,
    # and the figure said back to them is theirs, not an offer of the character's.
    refused = begin_turn(lease, state, "I don't want 18 months. I'll take 1,540 for 12 months.", 4)
    assert (refused.kind, refused.why) == (HOLD_FINAL, "terms_refused")
    said = "You're asking for $1,540 on twelve months, and I can't do that. On twelve months it's $1,570 a month."
    assert check_reply(lease, refused, said, complete=True) is None
    for said in ["Okay, $1,540 a month on twelve months works.", "All right, twelve months at $1,540."]:
        assert check_reply(lease, refused, said) is not None, said
        assert check_reply(lease, refused, repair_reply(lease, refused, said), complete=True) is None


def test_a_deal_on_the_last_offer_is_closed_with_its_terms_and_the_other_without():
    lease, state, _ = _named_lease_at_two_offers()
    with_terms = begin_turn(lease, state, "I'll take the 18-month lease.", 4)
    for said, caught in [
        ("Wonderful. $1,540 a month it is. I'll send the paperwork.", True),
        ("Wonderful. $1,540 a month on a twelve-month lease it is.", True),
        ("Wonderful. $1,540 a month on the 18-month lease it is. I'll send the paperwork.", False),
        ("$1,540 a month for eighteen months. I'll draw up the renewal.", False),
    ]:
        assert (check_reply(lease, with_terms, said, complete=True) is not None) is caught, said
        mended = repair_reply(lease, with_terms, said)
        assert "on an 18-month lease" in mended or not caught
        assert check_reply(lease, with_terms, mended, complete=True) is None, mended
    plain = begin_turn(lease, state, "I'll take the twelve months.", 4)
    for said, caught in [
        ("Great. $1,570 a month on the 18-month lease.", True),
        ("Great, $1,570 a month. I'll write up the 18-month lease.", True),
        ("Great. $1,570 a month on the twelve-month lease.", False),
        ("Great, $1,570 a month, and no need for the 18-month lease.", False),
        ("$1,570 a month. I'll draw up the renewal.", False),
    ]:
        assert (check_reply(lease, plain, said, complete=True) is not None) is caught, said
        mended = repair_reply(lease, plain, said)
        assert check_reply(lease, plain, mended, complete=True) is None, mended
        assert "18-month" not in mended or not caught


def test_before_the_last_offer_is_made_its_terms_may_be_talked_about():
    lease = parse_logic(LEASE_NAMED)
    state, rulings = _play(lease, ["How about 1,500?", "Market listings are lower, and I could sign an 18-month lease."])
    ruling = rulings[-1][0]
    assert ruling.kind == COUNTER and ruling.figure == 1570 and state.plain_position is None
    for said in [
        "An 18-month lease does help me. I can go to $1,570 a month.",
        "All right. I can go to $1,570 a month.",
    ]:
        assert check_reply(lease, ruling, said, complete=True) is None, said


@pytest.mark.parametrize("said, wrong", [
    # Recorded with the default model: the tenant signs for eighteen months at a rent that never came with them.
    ("An eighteen-month lease is a strong proposal. For that term, we can consider $1,570 per month.", True),
    ("An eighteen-month lease is a real commitment. I'm willing to consider $1,570 a month as a concession for that term.", True),
    ("For eighteen months, I can offer $1,570 a month.", True),
    ("I can do $1,570 a month on an 18-month lease.", True),
    ("I can go to $1,570 a month — on an 18-month lease.", True),
    ("If you sign for 18 months, I can bring it to $1,570.", True),
    ("If you're willing to sign an 18-month lease, I could go to $1,570 a month.", True),
    ("An 18-month lease would be $1,570 a month.", True),
    ("The 18-month lease comes to $1,570 a month.", True),
    ("That helps. In that case, I can bring it to $1,570 a month.", True),
    # Her reason for coming down, and no terms of the offer.
    ("Your interest in an 18-month lease helps: I can go to $1,570.", False),
    ("I appreciate your interest in an 18-month lease. I can bring it to $1,570 a month.", False),
    ("Given that, I'm adjusting the rate to $1,570 per month, which reflects your commitment to a longer-term arrangement.", False),
    # The two kept apart.
    ("For an 18-month lease I'd have to ask ownership; for now, I can come down to $1,570 a month.", False),
    ("I have no offer for an 18-month lease yet, but I can come down to $1,570 a month.", False),
    ("$1,570 a month is on a twelve-month lease, not on an 18-month lease.", False),
    ("I can't say for an 18-month lease yet. On twelve months, I can come down to $1,570 a month.", False),
    ("Would you sign for 18 months? I can bring it to $1,570 a month.", False),
])
def test_the_terms_of_an_offer_still_to_come_are_not_put_on_the_figure_that_stands(said, wrong):
    lease = parse_logic(LEASE_NAMED)
    _, rulings = _play(lease, ["How about 1,500?", "Market listings are lower, and I could sign an 18-month lease."])
    ruling = rulings[-1][0]
    assert (ruling.kind, ruling.figure) == (COUNTER, 1570)
    assert any(line.startswith("There is no offer on an 18-month lease yet") for line in ruling.lines)
    problem = "the reply puts $1,570 a month on an 18-month lease: there is no offer on an 18-month lease yet"
    assert check_reply(lease, ruling, said) == (problem if wrong else None)
    assert check_reply(lease, ruling, repair_reply(lease, ruling, said), complete=True) is None


def test_a_line_that_says_nothing_of_the_terms_is_ruled_on_without_them():
    lease = parse_logic(LEASE_NAMED)
    _, rulings = _play(lease, ["How about 1,500?", "Market listings are lower."])
    ruling = rulings[-1][0]
    assert ruling.kind == COUNTER and not any("18-month" in line for line in ruling.lines)
    for said in ["You have a point. For that, I can go to $1,570 a month.", "For this lease, I can go to $1,570 a month."]:
        assert check_reply(lease, ruling, said, complete=True) is None, said


def test_a_scenario_that_lists_no_words_for_its_terms_holds_its_replies_to_none():
    # LEASE's move has phrases a tenant proposes the terms by ("longer lease",
    # "two year"). They are not how the offer states them, so no reply is
    # held to them: its own lines were written with no such check.
    lease, _ = _lease_at_two_offers()
    state, rulings = _play(lease, TO_THE_TERMS)
    final = rulings[-1][0]
    assert check_reply(lease, final, "I can do $1,540 a month. That's my final offer.", complete=True) is None


@pytest.mark.parametrize("field", ["terms", "without_terms"])
def test_words_for_terms_are_only_for_a_last_offer_that_has_them(field):
    block = json.loads(json.dumps(LEASE))
    block["negotiation"]["final"].pop("conditional")
    block["negotiation"]["limit"] = 1500
    block["negotiation"]["final"][field] = ["18 month"]
    with pytest.raises(LogicError) as error:
        parse_logic(block)
    assert "only a last offer with terms" in str(error.value)


def test_the_words_for_the_terms_have_to_be_the_notes_own():
    block = json.loads(json.dumps(LEASE_NAMED))
    assert lint_lines(parse_logic(block)) == []
    # The note is how the engine's own lines say the terms. Words it does not
    # use would leave every one of those lines failing the check.
    block["negotiation"]["final"]["terms"] = ["two year", "24 month"]
    problems = lint_lines(parse_logic(block))
    assert len(problems) == 1 and problems[0].startswith("final.terms (two year, 24 month): none of these words")
    assert "'on an 18-month lease'" in problems[0]


def test_a_closing_line_that_leaves_the_terms_out_is_found_when_the_scenario_is_checked():
    block = json.loads(json.dumps(LEASE_NAMED))
    block["negotiation"]["lines"] = {"accept": "{price}. Done."}
    problems = lint_lines(parse_logic(block))
    assert problems == [
        "lines.accept[0] ('$1,540 a month. Done.'): the reply says $1,540 a month and never what it "
        "comes with (on an 18-month lease): say the terms"
    ]
    block["negotiation"]["lines"] = {"accept": "{price}{note}. Done."}
    assert lint_lines(parse_logic(block)) == []
    # The last offer's own line is held to the same.
    block["negotiation"]["lines"] = {"final": "{price}. That is my final offer."}
    assert any(problem.startswith("lines.final[0]") for problem in lint_lines(parse_logic(block)))


@pytest.mark.parametrize(
    "text, expected",
    [
        ("on an 18-month lease", ("18", "eighteen")),
        ("on a 12 month lease", ("12", "twelve")),
        ("on a twenty-four month lease", ("24", "twenty-four", "twenty four")),
        ("if you sign by the 30th", ("30", "thirty")),
        ("with two months free", ()),
        ("on a one-year lease", ()),
        ("with four new tires", ()),
    ],
)
def test_the_number_in_an_offers_terms_is_known_in_figures_and_in_words(text, expected):
    assert tuple(form for spellings, _ in counted_in(text) for form in spellings) == expected


@pytest.mark.parametrize(
    "text, said",
    [
        ("I can do $1,540 on an 18-month lease.", True),
        ("That is for eighteen months.", True),
        ("The eighteen-month lease, then.", True),
        ("$1,570 on twelve months, or $1,540 on eighteen.", True),
        ("I can't do 18 months on that. I mean it: the 18-month lease is the only way.", True),
        ("Not on an 18-month lease.", False),
        ("I have 18 units to fill.", False),
        ("That is 18% less.", False),
        ("That is $18 a month less.", False),
        ("It is 18 dollars less.", False),
        ("$1,518 a month.", False),
        ("On a longer lease.", False),
    ],
)
def test_terms_with_a_number_are_said_by_the_number_of_what_they_count(text, said):
    assert counted_in("on an 18-month lease") == [(("18", "eighteen"), "month")]
    assert count_said(text, ("18", "eighteen"), "month") is said


def test_terms_without_a_number_are_said_in_the_scenarios_words_for_them():
    block = json.loads(json.dumps(LEASE_NAMED))
    block["moves"][1]["detect"]["phrases"] = ["autopay", "automatic payment"]
    block["negotiation"]["final"].update(
        note="with automatic payments", terms=["automatic payment", "autopay"], without_terms=["by check"],
    )
    lease = parse_logic(block)
    assert lint_lines(lease) == []
    state, rulings = _play(lease, ["How about 1,500?", "Market listings are lower.", "I could set up autopay."])
    final = rulings[-1][0]
    assert final.kind == FINAL and final.fallback == "$1,540 a month, with automatic payments. That is my final offer."
    assert check_reply(lease, final, "With autopay I can do $1,540 a month. That's my final offer.", complete=True) is None
    assert check_reply(lease, final, "I can do $1,540 a month. That's my final offer.", complete=True) is not None
    # The tenant takes either offer by what it is called.
    assert begin_turn(lease, state, "I'll take the autopay.", 4).figure == 1540
    assert begin_turn(lease, state, "By check, please.", 4).asks_deal == 1570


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
    # What the character would have given anyway is taken, in percent as in
    # dollars: once the tenant has seen the sum the engine worked out, and
    # said it is theirs. No deal closes on arithmetic nobody was shown.
    state = initial_state(lease)
    put = begin_turn(lease, state, "I can do ten percent.", 1)
    assert (put.kind, put.named, put.asks) == (HOLD, 1595, 1595)
    assert put.fallback.endswith("Are you offering $1,595 a month?")
    state = finish_turn(lease, state, put, put.fallback, []).state
    taken = begin_turn(lease, state, "Yes.", 2)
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


@pytest.mark.parametrize(
    "on_top_of, fact, message",
    [
        ("current_rent", None, "is not the id of a fact in facts"),
        ("deposit", {"unit": "usd"}, "in the unit being negotiated"),
        ("deposit", {"value": "one month", "unit": None}, "in the unit being negotiated"),
        ("deposit", {"sayable": False}, "must be a fact both sides know"),
        ("deposit", {"visibility": "private", "sayable": True}, "must be a fact both sides know"),
    ],
)
def test_what_a_figure_comes_on_top_of_is_checked_when_the_block_loads(on_top_of, fact, message):
    block = json.loads(json.dumps(LEASE))
    block["negotiation"]["quantity"]["on_top_of"] = on_top_of
    if fact is not None:
        whole = {"id": "deposit", "label": "Parking, agreed already", "value": 100, "unit": "usd_per_month", **fact}
        block["facts"] = [*block.get("facts", []), {k: v for k, v in whole.items() if v is not None}]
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


def test_a_character_that_pays_is_told_its_own_side_every_turn():
    """Asked "What do you need?", a small model answered as the one who does the work."""
    stance = "You are the client. You want three extra pages, and the developer is the one who would build them."
    raw = {**UNPAID, "negotiation": {**UNPAID["negotiation"], "stance": stance}}
    logic = parse_logic(raw, variables=["deal_progress", "concession_level"])
    state = initial_state(logic)
    assert position_lines(logic, state) == [stance, "You have put no fee on the table yet."]
    ruling = begin_turn(logic, state, "That is outside the contract scope.", 1)
    state = finish_turn(logic, state, ruling, "Okay, fair. I could find $600 for it.", [], 1).state
    assert position_lines(logic, state)[:2] == [stance, "What you have offered to pay: $600."]
    # The figures it keeps back are not to be named in it; what is on the table, or agreed, may be.
    for figure in ("$600", "1,500", "$2,000"):
        raw["negotiation"]["stance"] = f"You are the client, and you can go to {figure}."
        with pytest.raises(LogicError) as caught:
            parse_logic(raw, variables=["deal_progress", "concession_level"])
        assert caught.value.path.endswith(".negotiation.stance")
    raw["negotiation"]["stance"] = "You are the client. The contract is for $4,800."
    parse_logic(raw, variables=["deal_progress", "concession_level"])


@pytest.mark.parametrize("line, stopped", [
    # What the client says when he means to do the work himself.
    ("Got it — I'll add the blog section, team page, and case study template.", True),
    ("No problem — I'll get those pages built. Just let me know the specs.", True),
    ("Got it — blog section and team page. I'll just fold those in. Two weeks out, so no big deal.", True),
    ("I'll just add those in. Should take under a week.", True),
    ("I'll make sure they're ready by launch.", True),
    # What a client does with them.
    ("I'll add them to the contract today.", False),
    ("I can add those pages to the change order.", False),
    ("I'll add the blog section next quarter, then.", False),
    ("Can you just fold those in?", False),
    ("I'll get those pages approved this week.", False),
    ("I'll make sure they're in the budget.", False),
    ("I'd want those pages built before the launch.", False),
])
def test_the_one_who_pays_does_not_do_the_work(line, stopped):
    logic = parse_logic(UNPAID, variables=["deal_progress", "concession_level"])
    ruling = begin_turn(logic, initial_state(logic), "Sure, what do you need?", 1)
    problem = find_problem(logic, ruling, line)
    assert (problem is not None and problem.code == P_SIDE) == stopped, problem
    if stopped:
        assert "the developer, who does what it pays for" in problem.text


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


def test_the_prompt_says_which_side_pays(car, fee, unpaid):
    # Told of "your fee", a small model takes it for the fee it earns, and the
    # client starts to talk as the developer. A payer has an offer.
    for logic in (fee, unpaid):
        party = logic.negotiation.player_party
        brief = "\n".join(brief_lines(logic))
        assert f"You are the one who pays it, and {party} is the one who is paid." in brief
        state = initial_state(logic)
        told = [brief]
        for turn, line in enumerate((
            "I'd need $2,400 for that.", "Someone else quoted $2,500.", "The contract covers five pages.",
            "It's 20 hours of work.", "$2,300, then.", "Okay.", "Deal.",
        ), 1):
            told += position_lines(logic, state)
            ruling = begin_turn(logic, state, line, turn)
            told.append(ruling.text)
            assert check_reply(logic, ruling, ruling.fallback, complete=True) is None
            state = finish_turn(logic, state, ruling, ruling.fallback, []).state
        said = "\n".join(told)
        assert "your fee" not in said.lower() and f"{party} offers" not in said and "$0" not in said
        assert "What you have offered to pay: $1,000." in said and f"{party} asks for $2,400." in said
        assert "last ask: $2,400." in said
    # The one who is paid was never in doubt: its price stays its price.
    assert "who pays" not in "\n".join(brief_lines(car))
    assert position_lines(car, initial_state(car)) == ["Your price on the table: $15,500."]


@pytest.mark.parametrize("said, wrong", [
    # Said by the client who is to pay, in talks with the real model.
    ("Got it. I’ll take $1,000 for the blog section and the team page.", "I'll take $1,000"),
    ("I can do $1,000. I’ll keep everything on track and deliver in time.", "I'll keep everything on track and deliver"),
    ("How about $1,000? I’ll get it done and keep the launch date intact.", "I'll get it done"),
    ("$1,000 is what I can do, so I’ll work on it if that works for you.", "I'll work on it"),
    ("$1,000 is my usual rate.", "my usual rate"),
    ("I'd need $1,000 to do that.", "I'd need $1,000"),
    ("I can do the extra work for $1,000.", "I can do the extra work"),
    ("For $1,000 you'd pay me by Friday.", "pay me"),
    ("Great, $1,000. I’ll finalize the work so we’re on track for launch.", "I'll finalize the work"),
    ("I’m going with $1,000 for all three, and I’ll make sure it gets done by Friday.", "I'll make sure it gets done"),
    ("I’m committed to getting it done by next week, and $1,000 covers it.", "I'm committed to getting it done"),
    ("How about $1,000 for all three? That’s what I’d need to keep us on track.", "That's what I'd need"),
    ("I’m leaning toward $1,000 — that’s what I’d need to move forward.", "that's what I'd need"),
    (
        "I can do $1,000. I’ll keep you on track with the launch and deliver the extra pages by Friday.",
        "I'll keep you on track with the launch and deliver",
    ),
    ("I can do $1,000. I’ll make sure the new pages are delivered on time.", "I'll make sure the new pages are delivered"),
    (
        "I can do $1,000. I’ll make sure the blog, team page, and case study template are ready by launch.",
        "I'll make sure the blog, team page, and case study template are ready",
    ),
    # The payer's own lines.
    ("I can do $1,000. Make sure the new pages are ready by launch.", None),
    ("I can do $1,000. I'll make sure the copy is ready by Friday.", None),
    ("I can do $1,000. I'll make sure the photos are delivered to you on Monday.", None),
    ("I can do $1,000. I'll make sure the change order is ready today.", None),
    ("I can do $1,000. I'll make sure the feedback is delivered on time.", None),
    ("I'll go with $1,000 for the blog section.", None),
    ("I'll pay you $1,000 to deliver all three.", None),
    ("I'll go to $1,000 if you deliver before launch.", None),
    ("I'll take the three pages for $1,000.", None),
    ("I'll take $1,000 to my CEO today.", None),
    ("I can do $1,000. I'll need you to deliver by launch.", None),
    ("I can do $1,000. I'll get the change order signed today.", None),
    ("$1,000. I'll make sure your invoice is paid on time.", None),
    ("I can do $1,000. I'll finalize the change order and make sure it gets signed today.", None),
    ("I can do $1,000. I'm committed to getting that signed today.", None),
    ("I can do $1,000. A signed change order by Friday, that's what I'd like.", None),
    ("I can do $1,000. I'll finish the site copy this week.", None),
])
def test_a_payer_never_speaks_as_the_one_who_is_paid(unpaid, said, wrong):
    state, _ = _play(unpaid, ["I'd need $2,400 for those pages."])
    ruling = begin_turn(unpaid, state, "They aren't in the contract.", 2)
    assert (ruling.kind, ruling.figure) == (COUNTER, 1000)
    problem = find_problem(unpaid, ruling, said, complete=True)
    if wrong is None:
        assert problem is None
        return
    assert problem is not None and problem.code == P_SIDE and f'"{wrong}"' in problem.text
    assert "you pay the fee, and it is paid to the developer" in problem.text
    kept = repair_reply(unpaid, ruling, said)
    assert wrong not in kept.replace("’", "'") and "$1,000" in kept
    assert check_reply(unpaid, ruling, kept, complete=True) is None


@pytest.mark.parametrize("said, closes", [
    ("I see that you're set on it, but my final offer remains $15,500.", False),
    ("My price still stands at $15,500.", False),
    ("I hear you. $15,500 is still our final offer.", False),
    (
        "I understand you like the car. However, ownership has not approved anything below $15,500, and I remain "
        "open to discussing this further.", False,
    ),
    ("I understand you're considering $15,500. However, the price remains as listed.", False),
    ("$15,500. Let me know if you'd like to go ahead.", False),
    ("$15,500, then. What do you think?", False),
    ("So we're at $15,500.", False),
    ("$15,500. Shall we get the paperwork done?", True),
    ("$15,500 it is. Let me know if you have any questions.", True),
    ("Okay, $15,500. Are you ready to move forward?", True),
    ("I can do $15,500, sure.", True),
    ("Great, $15,500 it is.", True),
    ("Alright, $15,500 out the door. That's my final number for this car. Let's get the paperwork done.", True),
    ("$15,500 is still my price, and you have a deal.", True),
    ("My price stays $15,500 as agreed. I'll get the paperwork.", True),
    ("Thank you. The price is $15,500, out the door.", True),
    ("You've got a deal at $15,500.", True),
])
def test_a_deal_that_is_made_is_no_longer_an_offer(car, said, closes):
    # "Deal." takes the price, and "but my final offer remains $15,500" in
    # answer to it sounds like a no.
    ruling = begin_turn(car, initial_state(car), "Deal.", 1)
    assert (ruling.kind, ruling.figure) == (ACCEPT, 15500)
    problem = find_problem(car, ruling, said, complete=True)
    assert (problem is None) is closes, problem
    kept = repair_reply(car, ruling, said)
    assert "$15,500" in kept and check_reply(car, ruling, kept, complete=True) is None
    if not closes:
        assert problem.code == "refuses_ruling" and kept.endswith("You have a deal.")
    # While no deal is made, holding its offer out is what the character does.
    hold = begin_turn(car, initial_state(car), "Nice car.", 1)
    assert hold.kind == HOLD and find_problem(car, hold, "My price is $15,500.", complete=True) is None


def _a_step(logic, *lines):
    state, rulings = _play(logic, list(lines))
    return rulings[-1][0]


# The client has just come up to $600.
LETS_ITS_OWN_OFFER_DOWN = [
    "I get it, the pages matter. But $600 feels a bit low for three new pages.",
    "$600 is low for that.",
    "I'm not sure $600 covers it.",
    "I can't do $600.",
]
STANDS_BY_ITS_OFFER = [
    "$600 isn't much, but it's what I can find.",
    "I could find $600. I know it's low.",
    "$600 is low, I know, but it's what I have.",
    "$600 is a stretch for us this quarter, but I can do it.",
    "I know you'd want more than $600, but that's where I am.",
    "How does $600 sound?",
]
# Ray has just come down to $15,000.
LETS_ITS_OWN_PRICE_DOWN = [
    "$15,000 is steep for this car.",
    "$15,000 is too much for this car.",
    "$15,000 is a lot to ask. I can't do that.",
    "I can't go to $15,000.",
    "$15,000 is a lot. I'm not comfortable with that yet.",
]
STANDS_BY_ITS_PRICE = [
    "$15,000 is steep, I know.",
    "$15,000 is a lot, I get that. She's worth it.",
    "$15,000 is a lot lower than the sticker.",
    "I can do $15,000. That's a lot of car for the money.",
]


@pytest.mark.parametrize("reply, stands", [
    *((reply, False) for reply in LETS_ITS_OWN_OFFER_DOWN), *((reply, True) for reply in STANDS_BY_ITS_OFFER),
])
def test_the_one_who_pays_does_not_call_its_own_offer_too_little(unpaid, reply, stands):
    ruling = _a_step(unpaid, "I'd need $1,500 for that.")
    assert (ruling.kind, ruling.figure) == (COUNTER, 600)
    _stands_by_its_figure(unpaid, ruling, reply, stands)


@pytest.mark.parametrize("reply, stands", [
    *((reply, False) for reply in LETS_ITS_OWN_PRICE_DOWN), *((reply, True) for reply in STANDS_BY_ITS_PRICE),
])
def test_the_one_who_is_paid_does_not_call_its_own_price_too_much(car, reply, stands):
    ruling = _a_step(car, "I'll give you 13,000.")
    assert (ruling.kind, ruling.figure) == (COUNTER, 15000)
    _stands_by_its_figure(car, ruling, reply, stands)


def _stands_by_its_figure(logic, ruling, reply, stands):
    # On the whole reply, and on one that is still being written: a streamed
    # sentence is on the screen before the rest of it exists.
    for complete in (True, False):
        problem = find_problem(logic, ruling, reply, complete=complete)
        assert (problem is None) is stands, (complete, problem)
        assert stands or problem.code == "refuses_ruling"
    kept = repair_reply(logic, ruling, reply)
    assert (kept == reply) is stands and check_reply(logic, ruling, kept, complete=True) is None


def test_one_who_is_paid_never_offers_to_pay(car):
    ruling = begin_turn(car, initial_state(car), "Would you take fourteen thousand?", 1)
    assert ruling.kind == COUNTER
    problem = find_problem(car, ruling, "Tell you what, I'll pay you $15,000 for it.", complete=True)
    assert problem is not None and problem.code == P_SIDE
    assert "the buyer pays the price, and it is paid to you" in problem.text
    assert find_problem(car, ruling, "Tell you what, I'll take $15,000 for it.", complete=True) is None


def test_an_ask_is_measured_against_nothing_in_words(unpaid):
    ask = begin_turn(unpaid, initial_state(unpaid), "I'd need fifteen hundred for that.", 1)
    assert (ask.kind, ask.figure, ask.why) == (COUNTER, 600, "first_offer")
    assert ask.lines[0] == (
        "In the line below, the developer asks for $1,500. You have put no fee on the table, and "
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
    assert rulings[0][1].variables == {"deal_progress": 0, "concession_level": 25}
    rows = report(unpaid, state)["ledger"]["rows"]
    assert rows[0]["text"] == "You gave a new reason (cited the contract scope). The character came up to $600."


def test_folding_the_work_in_closes_the_deal_at_nothing(unpaid):
    state = initial_state(unpaid)
    # A yes to the request is put back to the developer once, in so many
    # words: it is the one line that gives the work away.
    put = begin_turn(unpaid, state, "Sure, I can do that.", 1)
    assert (put.kind, put.why, put.asks_deal) == (HOLD, "asked_for_deal", 0)
    assert put.lines[0] == (
        "In the line below, the developer seems to say yes, but not in words that plainly take the "
        "work on for nothing. A yes like that closes nothing: no deal is made yet, and you ask."
    )
    assert put.fallback == "So that's a yes, at no extra cost?"
    assert check_reply(unpaid, put, "Great, the team will be thrilled.", complete=True) == (
        "the reply does not end by asking whether that is a deal, as the ruling tells you to"
    )
    state = finish_turn(unpaid, state, put, put.fallback, []).state
    assert state.agreed is None
    caved = begin_turn(unpaid, state, "Yes.", 2)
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
    assert [row["text"] for row in told["rows"]] == [
        "You said yes, but not in words that plainly took doing it for nothing. The character "
        "asked whether it was a deal. No deal yet.",
        "The character had asked whether that was a yes at no extra cost, and you said yes.",
    ]
    # Said in words that name the deal, it needs no asking.
    assert begin_turn(unpaid, initial_state(unpaid), "You've got a deal.", 1).kind == ACCEPT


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
    "I could do the deal for 14,200 in Springfield.",
    "I could pay 14,200 at Honda.",
    "My quote from CarMax is 14,200.",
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
    "I was hoping to pay 14,200 before I saw the tires.",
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
    ("I was hoping to pay 14,200.", 14200),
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


def test_no_pattern_of_the_reader_is_defined_twice():
    # A second definition replaces the first without a word, for every use of it at run time.
    import ast
    from pathlib import Path

    import convsim_core.scenario_logic as package

    for path in sorted(Path(package.__file__).parent.glob("*.py")):
        bound = []
        for node in ast.parse(path.read_text(encoding="utf-8")).body:
            targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []
            bound += [target.id for target in targets if isinstance(target, ast.Name)]
            bound += [node.name] if isinstance(node, (ast.FunctionDef, ast.ClassDef)) else []
        assert sorted(name for name in set(bound) if bound.count(name) > 1) == [], path.name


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


# With Ray at $14,200: a figure given as the furthest the buyer goes, or hung
# on nothing but Ray's own yes, is an offer to close on.
CLOSES_ON_THEIR_FIGURE = [
    "13,900 is as high as I go.",
    "13,900 is as high as I'll go, and we can do the paperwork today.",
    "13,900 is the most I'll pay.",
    "13,900 is what I'll pay.",
    "13,900 is where I'm at.",
    "13,900, tops.",
    "Okay. Thirteen-nine out the door with new tires is as high as I go. If that works, we can do the paperwork now.",
    "13,900 is as high as I go. If that works for you, I'll sign.",
    "If you can do 13,900, I'll sign today.",
    "If 13,900 works, we can do the paperwork now.",
    "If you do 13,900 you've got a deal.",
    # What the price carries does not come between it and what is said of it.
    "Thirteen-nine out the door is as high as I go.",
    "13,900 out the door works for me.",
    "13,900 out the door is my best offer.",
    "13,900 all in is my final offer.",
    "13,900 cash is the most I'll pay.",
    "13,900 cash today is what I can do.",
]
# ...and one given as what they have, what something else goes for, or hung on
# anything more, is asked about first.
LEAVES_IT_TO_BE_ASKED = [
    "My budget is 13,900.",
    "My limit is 13,900.",
    "I can't go over 13,900.",
    "13,900 is all I've got.",
    "13,900 is as high as I've seen one go.",
    "13,900 is the lowest I've seen.",
    "Is 13,900 as high as you'd expect me to go?",
    "13,900 is as high as I'd go for a newer one.",
    "13,900 is as low as you go?",
    "If my wife agrees, 13,900 works.",
    "If you can do 13,900, I'll think about it.",
    "If 13,900 works, let me know.",
    "If I could do 13,900, I'd sign.",
    "13,900 out the door is what I have in mind.",
    "13,900 out the door is as high as I've seen one go.",
    "13,900 cash is the most I can do without asking my wife.",
]
# The same from somebody who is paid, with the client at $1,000.
CLOSES_ON_THEIR_FEE = [
    "$1,500 is as low as I go.",
    "$1,500 is the least I'd take.",
    "The least I can take is $1,500.",
    "If you can do $1,500, I'll start today.",
    "If you can do $1,500, I'll get started on Monday.",
    "If $1,500 works, I'll send the change order.",
    "If you can do $1,500, I'll do the work.",
    "$1,500 flat is the least I'd take.",
]
LEAVES_THE_FEE_TO_BE_ASKED = [
    "$1,500 is the lowest I've seen for this.",
    "$1,500 is my minimum.",
    "I can't go below $1,500.",
    "If you can do $1,500, I'll start thinking about dates.",
    "If you can do $1,500, I'll start once my other client signs off.",
    "If you can do $1,500, I'll start, but only after the launch is moved.",
    "If you can do $1,500, I'll send you some ideas.",
]


@pytest.mark.parametrize("line, value, position, closes", [
    *((line, 13900, 14200, True) for line in CLOSES_ON_THEIR_FIGURE),
    *((line, 13900, 14200, False) for line in LEAVES_IT_TO_BE_ASKED),
    *((line, 1500, 1000, True) for line in CLOSES_ON_THEIR_FEE),
    *((line, 1500, 1000, False) for line in LEAVES_THE_FEE_TO_BE_ASKED),
])
def test_what_an_offer_has_to_say_to_close_a_deal(car, unpaid, line, value, position, closes):
    logic = unpaid if value == 1500 else car
    offer = read_offer(logic.negotiation, line, float(position))
    assert offer is not None and offer.value == value
    assert (offer.clear and offer.firm) is closes


def test_the_furthest_the_buyer_goes_closes_the_deal_there_and_then(car):
    state, _ = _play(car, ["I'll give you 13,000", "the comps say 13,500 to 14,200", "I'll walk away then"])
    assert state.position == 14200
    ruling = begin_turn(
        car, state, "Okay. Thirteen-nine out the door is as high as I go. If that works, we can do the paperwork now.", 4,
    )
    assert (ruling.kind, ruling.figure) == (ACCEPT, 13900)
    asked = begin_turn(car, state, "My budget is 13,900.", 4)
    assert asked.kind != ACCEPT and asked.asks == 13900
    assert begin_turn(car, state, "If you can't do 13,900, I'll start looking elsewhere.", 4).kind != ACCEPT


# A figure Ray would take, and what the buyer goes on to say. Each list is run
# against the others: a hole here is a deal nobody made.
_CARRIED = ["", " out the door", " cash", " with the tires", " out the door with new tires", " and the tires", " tax included"]
_SAID_IN = [" is", ", that's", ". That's", " — that's", ", which is", " would be", ", and that's"]
_OF_A_FIGURE_THAT_IS_NO_OFFER = [
    "too much", "a lot of money", "more than I have", "what my neighbor paid", "what they want across town",
    "last week's price", "the price of the one in Dayton", "over my budget", "a stretch", "crazy", "steep",
    "what KBB says", "not happening", "nice", "something to think about", "where I thought you'd start",
]
_OF_A_FIGURE_THAT_IS_ONE = [
    "my offer", "my final offer", "as high as I go", "the most I'll pay", "what I'll pay", "fair",
]
_NO_AFTER_IT = [
    "I can't do that.", "No way.", "No.", "I don't have that.", "I'd never pay that.", "I can't afford it.",
    "I'm not there yet.", "I'd have to think about it.", "Let me sleep on it.", "I'd rather not.", "Forget it.",
    "Not for this car.", "Too much.", "Way too high.", "Nobody pays that.", "They paid that in Dayton.",
    "My wife would kill me.", "Really?", "Are you serious?", "Is that your price?", "Why so much?",
]
_YES_AFTER_IT = [
    "Take it or leave it.", "Deal?", "What do you say?", "I'll sign today.", "Cash.", "Final offer.", "Let's do it.",
    "The tires are worn.", "I'm paying cash.", "Not a penny more.", "I can't go any higher.", "Would that work?",
]


@pytest.fixture()
def at_the_last_step(car):
    state, _ = _play(car, ["I'll give you 13,000", "the comps say 13,500 to 14,200", "I'll walk away then"])
    assert state.position == 14200
    return lambda line: begin_turn(car, state, line, 4)


def test_what_is_said_of_a_figure_decides_whether_it_is_offered(at_the_last_step):
    shapes = [f"13,900{carried}{said}" for carried in _CARRIED for said in _SAID_IN]
    closed = [
        line for shape in shapes for words in _OF_A_FIGURE_THAT_IS_NO_OFFER
        if at_the_last_step(line := f"{shape} {words}.").kind == ACCEPT
    ]
    assert closed == []
    left = [
        line for shape in shapes for words in _OF_A_FIGURE_THAT_IS_ONE if " would be" not in shape
        and at_the_last_step(line := f"{shape} {words}.").kind != ACCEPT
    ]
    assert left == []
    # A remark on an offer, and an opinion of a figure: the second is asked about.
    assert at_the_last_step("13,900, that's a fair price.").kind == ACCEPT
    opinion = at_the_last_step("13,900 is a fair price.")
    assert opinion.kind != ACCEPT and opinion.asks == 13900


def test_what_is_said_after_a_figure_decides_whether_it_closes(at_the_last_step):
    figures = ["13,900", "13,900 out the door", "13,900 with the tires"]
    closed = [
        line for figure in figures for words in _NO_AFTER_IT
        if at_the_last_step(line := f"{figure}. {words}").kind == ACCEPT
    ]
    assert closed == []
    left = [
        line for figure in figures for words in _YES_AFTER_IT
        if at_the_last_step(line := f"{figure}. {words}").kind != ACCEPT
    ]
    assert left == []


def test_a_yes_taken_back_in_the_same_breath_closes_nothing(at_the_last_step):
    ways = ["Deal", "I'll take it", "You've got a deal", "I accept", "Let's shake on it", "Sold"]
    closed = [
        line for yes in ways for words in (
            "No, I can't do that.", "Forget it.", "Let me think.", "I changed my mind.", "Too much.", "That's too much.",
            "Yeah, right.", "Said nobody ever.", "Is that what you want to hear?", "Are you kidding?", "Never mind.",
            "Not at that price.", "I'd have to ask my wife.", "But only if you go lower.", "Just kidding.", "I wish.",
        ) if at_the_last_step(line := f"{yes}. {words}").kind == ACCEPT
    ]
    assert closed == []
    lost = [
        line for yes in ways for words in (
            "Thank you.", "Let's do the paperwork.", "Where do I sign?", "When can I pick it up?", "Let me see the keys.",
            "You drive a hard bargain.", "I'm happy with that.", "No more haggling.", "Can we do the paperwork right now?",
        ) if at_the_last_step(line := f"{yes}. {words}").kind != ACCEPT
    ]
    assert lost == []


def test_an_offer_in_so_many_words_is_taken_back_only_by_a_no(at_the_last_step):
    offers = ["I'll give you 13,900", "13,900 is my final offer", "Let's say 13,900"]
    taken_back = [
        line for offer in offers for words in (
            "No, I can't do that.", "I can't afford that.", "Forget it.", "I don't have that.", "Let me think.",
            "I need to think about it.", "I'm not sure.", "I'd have to ask my wife.",
        ) if at_the_last_step(line := f"{offer}. {words}").kind == ACCEPT
    ]
    assert taken_back == []
    lost = [
        line for offer in offers for words in (
            "I can't go any higher.", "Not a penny more.", "No financing, no warranty.", "I don't need the warranty.",
            "I'm not paying more than that.", "You won't get a better offer today.", "That's a stretch for me.",
            "I don't have a trade-in.", "The comps don't support more.", "I can't justify more than that.",
        ) if at_the_last_step(line := f"{offer}. {words}").kind != ACCEPT
    ]
    assert lost == []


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


@pytest.mark.parametrize("line, clear", [
    ("Why don't you take 14,200?", True), ("Why not take 14,200?", True), ("Why don't we say 14,200?", True),
    ("Why can't you do 14,200?", False),
])
def test_why_not_proposes_the_figure_and_closes_nothing(car, line, clear):
    # The "not" is the question's, and turns nothing down. Ray asks before he takes it.
    offer = read_offer(car.negotiation, line, 14600.0, 13000.0, known=KNOWN)
    assert offer is not None and (offer.value, offer.how, offer.clear, offer.firm) == (14200, "stated", clear, False)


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
    assert begin_turn(car, state, "I'll give you 14,200.", 3).kind == ACCEPT
    # With a string attached it is not: no deal closes on terms Ray never agreed to.
    strings = begin_turn(car, state, "14,200 and you fix the windshield chip.", 3)
    assert (strings.kind, strings.named, strings.asks) == (HOLD, 14200, 14200)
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
        "Your move: offer to pay $1,000, up from $600. Say the figure $1,000 in your reply, as a "
        "concession you would rather not make. Say nothing about how much higher you can or "
        "cannot go.",
        "The only fee you may offer or agree to pay in this reply: $1,000. Figures already on the "
        "table, which you may mention but not offer: $600, $1,400. Say no other fee figure, and do "
        "no arithmetic of your own.",
        "$1,000 is HIGHER than $600, and LOWER than $1,400. Say nothing that puts it anywhere "
        "else: not inside a range it is outside, not under a figure it is over.",
    )
    step = begin_turn(unpaid, state, "It's twenty hours of work.", 3)
    assert (step.kind, step.figure, step.meets) == (COUNTER, 1400, True)
    assert step.lines == (
        "In the line below, the developer names no fee.",
        "Your move: offer to pay $1,400, up from $1,000. Say the figure $1,400 in your reply, as a "
        "concession you would rather not make.",
        "That is the fee the developer asked for, and you go no further than it. Say that it is "
        "their own figure, and ask the developer to confirm the deal.",
        "The only fee you may offer or agree to pay in this reply: $1,400. Figures already on the "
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
        "The developer's last ask: $1,400. You have come to it: all that is left is their yes."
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


def test_once_the_figures_match_the_character_asks_for_the_yes(unpaid):
    state, _ = _play(unpaid, [
        "I'd need fourteen hundred for those pages.", "It's outside the contract.", "It's twenty hours of work.",
    ])
    # A line that is more than a yes is not read as one, even here: Marcus asks.
    put = begin_turn(unpaid, state, "Perfect, I'll send the change order over today.", 4)
    assert (put.kind, put.why, put.asks_deal) == (HOLD, WHY_MET, 1400)
    assert put.lines[2] == 'End your reply by asking the developer plainly: "So do we have a deal at $1,400?"'
    assert put.fallback == "$1,400 is the figure you asked for. So do we have a deal at $1,400?"
    assert check_reply(unpaid, put, "Great, that's the figure you asked for.", complete=True) == (
        "the reply does not end by asking whether that is a deal, as the ruling tells you to"
    )
    # Nor is there an agreement to be glad of before the question is answered.
    assert check_reply(unpaid, put, "Great, glad we agree.", complete=True) == (
        "the reply speaks of an agreement as reached; the player has agreed to nothing yet"
    )
    state = finish_turn(unpaid, state, put, put.fallback, []).state
    assert state.agreed is None
    yes = begin_turn(unpaid, state, "Yes.", 5)
    assert (yes.kind, yes.figure) == (ACCEPT, 1400)


def test_a_loose_yes_closes_nothing_while_the_figures_differ(unpaid, car):
    state, _ = _play(unpaid, ["I'd need fourteen hundred for those pages."])
    assert state.position == 600 and state.last_offer == 1400
    assert begin_turn(unpaid, state, "Great, thanks Marcus.", 2).kind == HOLD
    state, _ = _play(car, ["I'll give you 13,000"])
    assert begin_turn(car, state, "Perfect, sounds good.", 2).kind == HOLD


def test_a_deal_at_nothing_is_told_in_words(unpaid):
    state, _ = _play(unpaid, ["Sure, I can do that."])
    caved = begin_turn(unpaid, state, "Yes.", 2)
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


@pytest.mark.parametrize("line, made", [
    # A question about how things are brings nothing up.
    ("Is there another dealer nearby?", False),
    ("Do you know which other dealer has one?", False),
    ("How many miles to the other dealer?", False),
    # One that puts something forward does.
    ("What if I went to the other dealer?", True),
    ("Did you know the other dealer has it for less?", True),
    ("The other dealer has one, doesn't he?", True),
    ("I'm going to the other dealer.", True),
])
def test_a_phrase_can_be_kept_out_of_questions_about_the_facts(line, made):
    logic = _call_with_move({"phrases": ["another dealer", "other dealer"], "unless_asked": "facts"})
    assert ("extra" in find_moves(logic, line)) is made


@pytest.mark.parametrize("value", ["sometimes", 1, None, ["facts"]])
def test_unless_asked_is_true_false_or_facts(value):
    with pytest.raises(LogicError, match="must be true, false or facts"):
        _call_with_move({"phrases": ["other dealer"], "unless_asked": value})


@pytest.mark.parametrize("switch", ["unless_asked", "unless_negated"])
def test_a_switch_on_phrases_needs_phrases(switch):
    block = json.loads(json.dumps(CALL))
    block["moves"][0] = {
        "id": "cited_warranty", "label": "Cited the warranty", "description": "Says it is under warranty.",
        "detect": {"model": True, switch: True},
    }
    with pytest.raises(LogicError, match="has no effect without phrases"):
        parse_logic(block, variables=CALL_VARIABLES)


def _call_with_move(detect):
    block = json.loads(json.dumps(CALL))
    block["moves"].append({"id": "extra", "label": "Extra", "detect": detect})
    return parse_logic(block, variables=CALL_VARIABLES)


@pytest.mark.parametrize("line, made", [
    ("Never mind.", True),
    ("You know what, forget it!", True),
    ("OK... never mind :)", True),
    # Words that end the line withdraw the request. The same words with more
    # after them set one thing aside to press another.
    ("Never mind the box, it's the blender I'm calling about.", False),
    ("Forget it, I'm not giving up.", False),
    ("Never mind. I want my refund.", False),
])
def test_a_move_can_be_kept_to_the_last_words_of_the_line(line, made):
    logic = _call_with_move({"phrases": ["never mind", "forget it"], "unless_followed": True})
    assert ("extra" in find_moves(logic, line)) is made


@pytest.mark.parametrize("line, made", [
    ("I have the order number right here.", True),
    ("I lost the order number.", False),
    ("I can't find the order number anywhere.", False),
    # The words that call it off count in its own clause, not the next one.
    ("I lost the box, but I have the order number.", True),
    ("I lost my temper earlier. The order number is 4471.", True),
    # A clause with a subject of its own, and no comma to say so.
    ("I lost the box and I have the order number.", True),
    ("I have the order number and I lost the box.", True),
    ("I had the order number and I lost it.", False),
    ("I had the order number and lost it.", False),
])
def test_a_move_can_be_called_off_by_other_words_in_its_clause(line, made):
    logic = _call_with_move({"phrases": ["order number"], "without": ["lost", "can't find"]})
    assert ("extra" in find_moves(logic, line)) is made


@pytest.mark.parametrize("line, made", [
    ("I have the order number.", True),
    # "No," answers a question; it does not deny what follows the comma.
    ("No, I have the order number.", True),
    ("I have no order number.", False),
    ("I don't have the order number.", False),
    ("I never got an order number.", False),
    # A new clause with its own subject starts again.
    ("I don't have the box, I have the order number.", True),
    ("I don't have the box but the order number is in my email.", True),
])
def test_a_denial_reaches_to_the_end_of_its_clause_and_no_further(line, made):
    logic = _call_with_move({"phrases": ["order number"], "unless_negated": True})
    assert ("extra" in find_moves(logic, line)) is made


@pytest.mark.parametrize("line, made", [
    # A new clause with a subject of its own, and no comma to say so: the
    # no before it is about something else.
    ("If you can't do better I'll walk away.", True),
    ("I can't do 15,000 so I'm leaving.", True),
    ("That doesn't work for me and I have another dealer to see.", True),
    ("I'm not paying that when I have another dealer at 14,000.", True),
    ("I don't have to buy today because there's another dealer down the road.", True),
    ("If you can't do that I'm leaving.", True),
    # The phrase may be the new clause itself, after a comma or without one.
    ("I'm not bluffing, I will walk.", True),
    ("If you don't move I will walk.", True),
    ("No financing, only another dealer's offer.", True),
    # Not when the clause is what the no is about.
    ("I don't think I'll walk away.", False),
    ("I'm not saying I'll walk away.", False),
    ("I never said that I'd walk away.", False),
    ("It's not like I'm leaving.", False),
    ("It's not that I have another dealer.", False),
    ("I'm not sure I'll walk away.", False),
    ("No way I'm leaving without this car.", False),
    ("I don't know if I'll walk away.", False),
    ("I wouldn't tell you I'm leaving.", False),
    ("I never said I think I'll walk away.", False),
    # ...which leaves the clause after it free: "so I'll" starts again.
    ("I can't see I'm getting anywhere so I'll walk away.", True),
    # A thought of the speaker's own is a new clause too.
    ("You won't move so I think I'll walk away.", True),
    ("That's not going to work and I guess I'm leaving.", True),
    ("If we can't agree I'm leaving.", True),
    ("If you can't decide I'm leaving.", True),
    # And a no inside the new clause still counts.
    ("That's fine and I'm not going to walk away.", False),
    ("I like it so I won't walk away.", False),
])
def test_a_denial_does_not_reach_a_new_clause_with_its_own_subject(line, made):
    logic = _call_with_move({
        "phrases": ["walk away", "i will walk", "i'm leaving", "another dealer"], "unless_negated": True,
    })
    assert ("extra" in find_moves(logic, line)) is made


@pytest.mark.parametrize("switch, value", [("unless_followed", True), ("unless_others", True), ("without", ["lost"])])
def test_a_guard_on_phrases_needs_phrases(switch, value):
    block = json.loads(json.dumps(CALL))
    block["moves"][0] = {
        "id": "cited_warranty", "label": "Cited the warranty", "description": "Says it is under warranty.",
        "detect": {"model": True, switch: value},
    }
    with pytest.raises(LogicError, match="has no effect without phrases"):
        parse_logic(block, variables=CALL_VARIABLES)


@pytest.mark.parametrize("guard", ["unless_followed", "unless_others"])
def test_a_guard_must_be_of_its_kind(guard):
    block = json.loads(json.dumps(CALL))
    block["moves"][0]["detect"][guard] = "yes"
    with pytest.raises(LogicError, match="must be true or false"):
        parse_logic(block, variables=CALL_VARIABLES)


# ---------------------------------------------------------------------------
# One phrase that stands for many
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("phrase, line, said", [
    # One choice of each bracket.
    ("(buy|sign) it (today|right now)", "I'd sign it right now.", True),
    ("(buy|sign) it (today|right now)", "I'd buy it today if you came down.", True),
    ("(buy|sign) it (today|right now)", "I'd buy it tomorrow.", False),
    ("(buy|sign) it (today|right now)", "I'd sell it today.", False),
    # An empty choice leaves the words out, or an ending.
    ("sign (it|) today", "I'll sign today.", True),
    ("sign (it|) today", "I'll sign it today.", True),
    ("sign (it|) today", "I'll sign that today.", False),
    ("walk(|ing) away", "I'm walking away.", True),
    ("walk(|ing) away", "I'd walk away.", True),
    ("walk(|ing) away", "He walked away.", False),
    ("(very |)good tenant", "I've been a good tenant.", True),
    # Any number, as people write one and as they say it.
    ("<number> hours", "It's about 20 hours.", True),
    ("<number> hours", "Call it twenty-five hours.", True),
    ("<number> hours", "Two or three hours each.", True),
    ("<number> hours", "2 and a half hours", True),
    ("<number> hours", "Some hours.", False),
    ("<number>-hour (job|day)", "That's a twenty-hour job.", True),
    # Up to four words between, of the same clause.
    ("not ... for free", "I'm not doing three pages for free.", True),
    ("not ... for free", "Not for free.", True),
    ("not ... for free", "I'm not sure. For free?", False),
    ("not ... for free", "I'm not doing any of these three pages for free.", False),
    # A verb run together with the word before it is still that word.
    ("full amount ... ready", "The full amount's ready to go.", True),
    ("money is here", "The money's here.", False),
    ("money here", "The money's here.", True),
    # A bracket with no bar in it is a bracket.
    ("(sic)", "He wrote it (sic) twice.", True),
])
def test_one_phrase_can_stand_for_many(phrase, line, said):
    logic = _call_with_move({"phrases": [phrase]})
    assert ("extra" in find_moves(logic, line)) is said


@pytest.mark.parametrize("phrase, problem", [
    ("... hours", "cannot begin or end"), ("for ...", "cannot begin or end"), ("...", "cannot begin or end"),
    ("(a|) (b|)", "says nothing for certain"),
    # Brackets that hold brackets, or that nobody closed: it would never be found.
    ("(beyond|outside) (what (we|you)|the five)", "no brackets inside brackets"),
    ("(beyond|outside the five", "no brackets inside brackets"), ("beyond|outside", "no brackets inside brackets"),
])
@pytest.mark.parametrize("where", ["phrases", "without", "yes_to", "no_to"])
def test_a_phrase_has_to_say_something(where, phrase, problem):
    detect = {"phrases": ["walk away"]}
    detect[where] = [phrase]
    with pytest.raises(LogicError, match=problem) as raised:
        _call_with_move(detect)
    assert f"detect.{where}" in str(raised.value)


@pytest.mark.parametrize("line, made", [
    ("I'd sign for three years.", True),
    ("Would three years help? I'd sign for three years tomorrow.", True),
    ("My brother signed for three years and he's stuck there now.", False),
    ("The guy upstairs signed for three years.", False),
    ("Everybody signed for three years.", False),
    ("People who signed for three years regret it.", False),
    # The speaker comes last, or the speaker's household does it.
    ("My brother did, so I signed for three years.", True),
    ("My brother and I signed for three years.", True),
    ("My wife signed for three years.", True),
    # A word to the listener is no subject.
    ("It's been a week, man. I'd sign for three years.", True),
    # "Somebody who" is a way of speaking of oneself.
    ("You'd get somebody who signs for three years.", True),
])
def test_a_phrase_said_of_somebody_else_can_be_left_out(line, made):
    logic = _call_with_move({"phrases": ["(sign|signs|signed) for (two|three) years"], "unless_others": True})
    assert ("extra" in find_moves(logic, line)) is made


@pytest.mark.parametrize("line, made", [
    # A no that denies nothing of what follows it.
    ("I don't mind signing for two years.", True),
    ("I can't wait to sign for two years.", True),
    ("Why don't we sign for two years?", True),
    ("Don't worry, I'll sign for two years.", True),
    ("Nothing's stopping me from signing for two years.", True),
    ("There's no reason not to sign for two years.", True),
    # One that is taken back.
    ("I don't want to sign for two years, but I will.", True),
    ("I don't love signing for two years but I might have to.", True),
    ("I don't want to sign for two years, but I like the place.", False),
    # What follows a condition is not denied with it.
    ("If you can't do 1,600, sign for two years is all I can offer.", True),
    ("I'm not moving for ages so put me down and I'll sign for two years.", True),
    # And one that does deny it.
    ("I can't sign for two years.", False),
    ("None of us would sign for two years.", False),
    ("There's no reason to sign for two years.", False),
])
def test_only_a_no_that_denies_a_phrase_calls_it_off(line, made):
    logic = _call_with_move({"phrases": ["(sign|signing) for two years"], "unless_negated": True})
    assert ("extra" in find_moves(logic, line)) is made


def test_a_word_that_calls_a_phrase_off_does_not_when_it_is_denied():
    logic = _call_with_move({"phrases": ["in the contract"], "without": ["is in the contract"]})
    assert "extra" not in find_moves(logic, "That is in the contract.")
    assert "extra" in find_moves(logic, "None of that is in the contract.")


@pytest.mark.parametrize("line", [
    "I'm gonna have to um say no to that", "I'm gonna have to, uh, say no to that.", "I'm gonna have to ummm say no.",
])
def test_a_pause_is_nothing_said(line):
    assert "extra" in find_moves(_call_with_move({"phrases": ["have to say no"]}), line)


@pytest.mark.parametrize("line, made", [
    ("is there an atm around here i need cash", False), ("um do you take cash", False),
    ("so how much would it be in cash", True), ("i have cash", True), ("i'd pay cash", True),
    # "What's your best price for cash?" asks for a price and says who is buying.
    ("What's your best price for cash?", True), ("What's the usual price in cash?", False),
    ("What if I paid cash?", True), ("Do many people pay cash like I do?", True),
])
def test_a_question_of_fact_is_told_with_and_without_its_mark(line, made):
    logic = _call_with_move({"phrases": ["cash"], "unless_asked": "facts"})
    assert ("extra" in find_moves(logic, line)) is made


# ---------------------------------------------------------------------------
# A price the line gives as somebody else's
# ---------------------------------------------------------------------------


def _car_citing(**detect):
    block = json.loads(json.dumps(CAR))
    block["moves"][0]["detect"] = {"cited_price": True, **detect}
    return parse_logic(block)


@pytest.mark.parametrize("line, made", [
    ("A dealer across town has one for 13,900.", True), ("13,900 is what my neighbor paid.", True),
    ("I saw one online last night, one owner, 12,900.", True), ("These are going for, like, 13,500 to 14,200.", True),
    ("My coworker just signed for one at 13,900.", True), ("I can get one for 13,400 from a private seller.", True),
    ("A car like this is 13,900 all day.", True), ("Prices on this street run from 13,500 up to 14,200.", True),
    # Dearer than the price on the table, it argues for the seller.
    ("A dealer across town has one for 16,500.", False), ("16,500 is what my neighbor paid.", False),
    # The player's own figure, whatever is said beside it, and the seller's said back.
    ("I'd give you 13,900.", False), ("The number in my head is 13,900.", False), ("The comps are lower. Would you take 13,000?", False),
    ("Your ad says 15,500.", False), ("You told me 14,000 on the phone.", False),
    # No figure, no price.
    ("A dealer across town has one for less.", False),
])
def test_a_price_is_cited_in_whatever_words(line, made):
    logic = _car_citing(phrases=["comps"])
    assert ("cited_comps" in begin_turn(logic, initial_state(logic), line, 1).moves) is made


def test_a_figure_said_with_the_words_for_it_is_cited_and_an_offer_is_not():
    logic = _car_citing(phrases=["did my homework"])
    for line, made in (("I did my homework: 13,900.", True), ("I did my homework.", False), ("13,900.", False)):
        assert ("cited_comps" in begin_turn(logic, initial_state(logic), line, 1).moves) is made, line


def test_the_words_that_call_a_price_off_are_looked_for_where_it_is_said():
    logic = _car_citing(without=["(your|the) listing"])
    for line, made in (
        ("The listing says 13,900.", False), ("The listing says 15,500, and comparable Civics go for 13,900.", True),
        ("I know what the listing says, but a dealer across town has one for 13,900.", True),
    ):
        assert ("cited_comps" in begin_turn(logic, initial_state(logic), line, 1).moves) is made, line


@pytest.mark.parametrize("detect, problem", [
    ({"cited_price": "yes"}, "must be true or false"),
    ({"cited_price": True, "number": "money"}, "cannot be used with"),
    ({"cited_price": True, "phrases": ["comps"], "with": ["mine"]}, "cannot be used with"),
    ({"cited_price": True, "unless_negated": True}, "has no effect without phrases"),
])
def test_a_cited_price_is_parsed_with_care(detect, problem):
    block = json.loads(json.dumps(CAR))
    block["moves"][0]["detect"] = detect
    with pytest.raises(LogicError, match=problem):
        parse_logic(block)


def test_a_cited_price_needs_a_price_to_argue_against():
    with pytest.raises(LogicError, match="negotiation"):
        _call_with_move({"cited_price": True})


def test_a_move_that_nothing_would_find_is_refused():
    with pytest.raises(LogicError, match="nothing would ever find this move"):
        _call_with_move({})


def test_what_the_deal_is_called_is_a_list_of_words():
    block = json.loads(json.dumps(CAR))
    block["negotiation"]["subject"] = ["car", "Civic"]
    assert parse_logic(block).negotiation.subject == ("car", "Civic")
    block["negotiation"]["subject"] = "car"
    with pytest.raises(LogicError, match="subject"):
        parse_logic(block)
    block["negotiation"].pop("subject")
    assert parse_logic(block).negotiation.subject == ()


# ---------------------------------------------------------------------------
# A limit said the wrong way round
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("selling, line, wrong", [
    (True, "That's the highest I can go under the current market range.", True),
    (True, "$1,540 is the highest rent I can offer.", True), (True, "$13,900 is my ceiling.", True),
    (True, "I can't go any higher than $13,900.", True), (True, "My maximum is $1,540.", True),
    (True, "I can't go above $1,540 on this lease.", True), (True, "It's the highest price I'm able to accept.", True),
    (True, "That's the lowest I can go.", False), (True, "That's the most I can do for you.", False),
    (True, "I can't go lower than $13,900.", False), (True, "That's the best I can do.", False),
    (True, "The highest offer I've had is $14,800.", False), (True, "$14,200 is the highest in the comps range.", False),
    (True, "I can't go over the numbers again.", False), (True, "My highest priority is a fair deal.", False),
    (False, "$2,000 is the lowest I can go.", True), (False, "I can't go below $1,000 for the pages.", True),
    (False, "That's my floor.", True), (False, "$1,500 is the minimum I can pay.", True),
    (False, "$2,000 is the highest I can go.", False), (False, "That's the least I can do.", False),
    (False, "I can't go higher than $2,000.", False), (False, "The lowest quote I got was $900.", False),
])
def test_a_limit_said_the_wrong_way_round_is_seen(selling, line, wrong):
    assert limit_backwards(line, selling) is wrong


def test_a_seller_who_calls_the_price_the_highest_they_can_go_is_corrected():
    logic = parse_logic(CAR)
    ruling = begin_turn(logic, initial_state(logic), "I'd give you 13,000.", 1)
    problem = find_problem(logic, ruling, "I can do $15,000. That's the highest I can go.")
    assert problem is not None and "LOWEST" in problem.text
    assert find_problem(logic, ruling, "I can do $15,000 on it.") is None


@pytest.mark.parametrize("line, asked", [
    # Pages, not dollars: with $600 on the table, "three more" was asked about as $603.
    ("The contract covers five pages. This is three more.", None),
    ("I'd need 3 more.", None),
    ("Can you add another two?", None),
    ("That makes three extra.", None),
    ("I'd need 100 more.", 700),
    ("Three hundred more.", 900),
])
def test_a_few_more_of_something_is_no_change_of_the_fee(line, asked):
    raw = {**UNPAID, "negotiation": {**UNPAID["negotiation"], "round_to": 50}}
    logic = parse_logic(raw, variables=["deal_progress", "concession_level"])
    state = initial_state(logic)
    ruling = begin_turn(logic, state, "That is outside the contract scope.", 1)
    state = finish_turn(logic, state, ruling, "Okay, fair. I could find $600 for it.", [], 1).state
    ruling = begin_turn(logic, state, line, 2)
    assert (ruling.asks, ruling.offer) == (asked, None)


@pytest.mark.parametrize("line", ["Can you come down two?", "Could you come down three more?", "Come down five."])
def test_a_bare_small_number_is_no_change_to_a_big_price(line):
    """Two hundred, perhaps, and not two dollars off a car at $15,500."""
    logic = parse_logic(CAR)
    ruling = begin_turn(logic, initial_state(logic), line, 1)
    assert ruling.offer is None and ruling.asks is None and ruling.named is None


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


@pytest.mark.parametrize("reply, limit", [
    # The first is the shipped model's, and was taken for a last offer.
    ("I’m still at $1,000. We’re two weeks out and the launch is non-negotiable — my CEO is watching that milestone.", False),
    ("The launch date isn't negotiable, and I'm at $1,000.", False),
    ("The deadline is final. I'm at $1,000.", False),
    ("The quality of the work is non-negotiable. I'm at $1,000.", False),
    ("My number is non-negotiable.", True),
    ("$1,000 is non-negotiable.", True),
    ("The price isn't negotiable.", True),
    ("The rent is not up for negotiation.", True),
    ("The launch price is non-negotiable.", True),
    ("The launch is non-negotiable, and $1,000 is my final offer.", True),
])
def test_a_date_that_cannot_move_is_no_limit_on_the_price(reply, limit):
    assert claims_limit(reply) is limit


@pytest.mark.parametrize("line", [
    "I'd like to move my salary to 98,000.", "I'd like 98k.", "Ninety-eight thousand.", "$98,000.", "I was thinking ninety-eight.",
])
def test_the_ask_may_be_said_back_however_it_was_put(line):
    """With no dollar sign to it, "98,000" is still the sum the player asked for."""
    logic = parse_logic({**MEETING, "numbers": {"strict_money": True, "percent": True, "fallback": "Go on."}})
    ruling = begin_turn(logic, initial_state(logic), line, 1)
    reply = "You're asking for $98,000. What is that based on?"
    assert find_problem(logic, ruling, reply) is None
    # Now, and later on. No other sum is.
    state = finish_turn(logic, initial_state(logic), ruling, reply).state
    later = begin_turn(logic, load_state(logic, json.loads(json.dumps(state.to_dict()))), "It's what the market pays.", 2)
    assert find_problem(logic, later, "So where does $98,000 come from?") is None
    for wrong in ("You're asking for $98,500.", "The band tops out at $95,000."):
        assert find_problem(logic, later, wrong).code == "figure_not_given"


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


def test_the_last_words_of_the_line_cannot_be_asked_of_a_move_that_reads_one_sentence():
    block = json.loads(json.dumps(INVITE))
    block["moves"][1]["detect"]["unless_followed"] = True
    with pytest.raises(LogicError, match="cannot be used with `with`"):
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
    assert item_offered(order, "Te recomiendo el cruasán.") == "cruasan"         # no question, and an offer all the same
    assert item_offered(order, "Te recomiendo el cruasán o la tarta.") is None
    assert _order("Sí, por favor.", "cruasan") == [("cruasan", 1)]
    assert _order("Vale, gracias.", "cruasan") == [("cruasan", 1)]
    assert _order("No, gracias.", "cruasan") == []
    assert _order("Sí, pero ¿cuánto cuesta?", "cruasan") == []
    # Naming something else wins over the yes.
    assert _order("Sí, la tarta de queso.", "cruasan") == [("tarta", 1)]


# What is on the bill when the lines below are said.
_ON_THE_BILL = {"cafe_con_leche": 1, "cruasan": 1, "tarta": 1}


def _bill(line, offered=None, checked=(), tab=_ON_THE_BILL):
    """What ``line`` puts on the bill, takes off it, and only names again."""
    heard = (parse_logic(CAFE).order, line, offered, tab, checked)
    return dict(read_order(*heard)), dict(read_cancelled(*heard)), read_kept(*heard)


@pytest.mark.parametrize("line", [
    "Mejor sin el cruasán.",
    "Perdón, mejor sin el cruasán. Quítalo, por favor.",
    "Sin cruasán.",
    "No quiero el cruasán.",
    "Al final no quiero el cruasán.",
    "No me pongas el cruasán.",
    "Mi amiga no quiere el cruasán.",
    "El cruasán no, gracias.",
    "El cruasán no lo quiero.",
    "El cruasán, mejor no.",
    "I don't want the cruasán anymore.",
    # Words that take it back say so with or without the bill.
    "¿Me quitas el cruasán?",
    "Olvida el cruasán.",
    "El cruasán está muy caro. Quítalo.",
])
def test_a_no_to_what_is_on_the_bill_takes_it_off(line):
    assert _bill(line) == ({}, {"cruasan": None}, [])


@pytest.mark.parametrize("line, offered", [
    ("No quiero otro cruasán.", None),              # a no to one more
    ("No más cruasanes, gracias.", None),
    ("No quiero el cruasán.", "cruasan"),            # a no to what Rosa just offered
    ("No sé si quiero el cruasán.", None),           # not a no
    ("No me gusta el cruasán.", None),
    ("No quiero el cruasán muy tostado.", None),     # says how it is wanted
    ("No quiero el cruasán todavía.", None),
    ("¿Sin el cruasán cuánto es?", None),            # asks
    ("No te olvides del cruasán.", None),
    ("No quiero un cruasán.", None),                 # of a croissant, not of the one on the bill
    ("Un cruasán, no, mejor un té.", None),          # of one the same words were ordering
])
def test_a_no_that_is_not_to_the_item_on_the_bill_leaves_it_there(line, offered):
    added, removed, _ = _bill(line, offered)
    assert "cruasan" not in removed and "cruasan" not in added


def test_a_no_takes_off_only_what_the_bill_is_known_to_hold():
    order = parse_logic(CAFE).order
    # Without the bill in hand a no is only a no.
    assert read_cancelled(order, "No quiero el cruasán.") == []
    assert read_cancelled(order, "Mejor sin el cruasán.") == []
    # And with it, an item that is not on it has nothing to take off.
    assert _bill("Sin el té.") == ({}, {}, [])
    # The no reaches every item it lists.
    assert _bill("No quiero el cruasán ni la tarta.") == ({}, {"cruasan": None, "tarta": None}, [])
    assert _bill("Sin el cruasán y sin la tarta.") == ({}, {"cruasan": None, "tarta": None}, [])
    # What is wanted in its place goes on.
    assert _bill("No quiero el cruasán, quiero un té.") == ({"te": 1}, {"cruasan": None}, [])


@pytest.mark.parametrize("line, added", [
    ("Un té. No, espera, quítalo.", {}),
    ("Un té. Perdón, cancélalo.", {}),
    ("Un té y un café solo, perdón, quita eso.", {}),
    ("Un té y un café solo. Quítalo.", {"te": 1}),                    # "lo": the last one said
    ("Un té y un café solo. Quita eso, solo un cruasán.", {"cruasan": 1}),
    ("Un té. No, mejor un café solo.", {"cafe_solo": 1}),             # the same as "un té, no, mejor..."
    ("Un té... no, perdón, un café solo.", {"cafe_solo": 1}),
    # A no that takes nothing back.
    ("Un té. No, nada más.", {"te": 1}),
    ("Un té. No, gracias. Y un café solo.", {"te": 1, "cafe_solo": 1}),
    ("Un té. No canceles eso.", {"te": 1}),
    # A cancel word with its own object does not reach the item after it.
    ("Quita eso y ponme un té.", {"te": 1}),
])
def test_what_a_line_takes_back_itself_is_not_ordered(line, added):
    assert _bill(line, tab={}) == (added, {}, [])


def test_a_cancel_word_with_a_pronoun_answers_the_question_about_one_item():
    assert _bill("No, quítalo.", checked=("cruasan",)) == ({}, {"cruasan": None}, [])
    assert _bill("No, quítalo.", checked=("cruasan", "tarta")) == ({}, {}, [])    # which of the two?
    assert _bill("No, quítalo.") == ({}, {}, [])


def test_a_question_about_what_is_on_the_bill_offers_nothing():
    order = parse_logic(CAFE).order
    bill = {"cafe_con_leche": 1}
    assert item_offered(order, "¿Un café con leche?", bill) is None
    assert items_checked(order, "¿Un café con leche?", bill) == ["cafe_con_leche"]
    # One more of it is an offer, and so is anything that is not on the bill.
    assert item_offered(order, "¿Te pongo otro café con leche?", bill) == "cafe_con_leche"
    assert items_checked(order, "¿Te pongo otro café con leche?", bill) == []
    assert item_offered(order, "¿Quieres un cruasán con tu café con leche?", bill) == "cruasan"
    # What an offer goes with is not asked about.
    assert items_checked(order, "¿Quieres un cruasán con tu café con leche?", bill) == []
    # "Más" has to touch the name to ask about a second one.
    assert item_offered(order, "¿Algo más con tu café con leche?", bill) is None
    assert items_checked(order, "Te pongo el café con leche ahora mismo.", bill) == []     # not a question
    # Without the bill, every item a question names is offered.
    assert item_offered(order, "¿Un café con leche?") == "cafe_con_leche"


@pytest.mark.parametrize("line, added, kept", [
    ("Sí.", {}, ["cafe_con_leche"]),
    ("Sí, por favor.", {}, ["cafe_con_leche"]),
    ("Sí, un café con leche.", {}, ["cafe_con_leche"]),
    ("Sí, el café con leche también.", {}, ["cafe_con_leche"]),
    ("No, dos cafés con leche.", {"cafe_con_leche": 1}, []),             # how many there are to be
    ("Sí, y otro café con leche para mi amiga.", {"cafe_con_leche": 1}, []),
    ("Sí, y un té.", {"te": 1}, []),
])
def test_the_answer_to_a_question_about_the_bill_orders_nothing_again(line, added, kept):
    assert _bill(line, checked=("cafe_con_leche",)) == (added, {}, kept)


def test_a_yes_to_a_check_of_the_order_does_not_order_it_twice():
    logic, state, played = _cafe_play([
        ("Quisiera un café con leche, por favor.", "¿Un café con leche?"),
        ("Sí, un café con leche.", "¡Marchando! ¿Te pongo otro café con leche?"),
        "Sí, por favor.",
    ])
    checked, again = played[1][0], played[2][0]
    # Rosa asked about the coffee that was on the bill: the yes is to that one.
    assert played[0][1].state.offered is None and played[0][1].state.checked == ("cafe_con_leche",)
    assert checked.ordered == () and checked.cancelled == ()
    told = "\n".join(checked.lines)
    assert "is about what is already on the bill (1 × café con leche)" in told
    assert "The line below changes nothing on the bill." not in told
    # One more is offered as one more, and a yes takes it.
    assert played[1][1].state.offered == "cafe_con_leche" and played[1][1].state.checked == ()
    assert again.ordered == (("cafe_con_leche", 1),)
    assert state.tab == {"cafe_con_leche": 2}
    # What was asked is part of the state a session saves.
    saved = played[0][1].state
    assert load_state(logic, saved.to_dict()).checked == ("cafe_con_leche",)


@pytest.mark.parametrize("line, added, kept", [
    # The order said over, or gone over before paying.
    ("Un café con leche, por favor.", {}, ["cafe_con_leche"]),
    ("Sí, un café con leche.", {}, ["cafe_con_leche"]),
    ("Quisiera un café con leche.", {}, ["cafe_con_leche"]),
    ("Un café con leche y una tarta.", {}, ["cafe_con_leche", "tarta"]),
    ("Entonces, un café con leche, un cruasán y una tarta. ¿Cuánto es?", {}, ["cafe_con_leche", "cruasan", "tarta"]),
    ("Eso es todo: un café con leche y un cruasán.", {}, ["cafe_con_leche", "cruasan"]),
    ("No, el cruasán sí lo quiero.", {}, ["cruasan"]),
    ("Un café con leche para mí.", {}, ["cafe_con_leche"]),
    # What is new in the line goes on.
    ("Un café con leche y un té.", {"te": 1}, ["cafe_con_leche"]),
    # A number says how many there are to be.
    ("Dos cafés con leche.", {"cafe_con_leche": 1}, []),
    ("Tres cruasanes, por favor.", {"cruasan": 2}, []),
    ("Un café con leche para mí y un café con leche para Ana.", {"cafe_con_leche": 1}, []),
    # One more is asked for as one more,
    ("Otro café con leche, por favor.", {"cafe_con_leche": 1}, []),
    ("Un café con leche más.", {"cafe_con_leche": 1}, []),
    ("Dos cafés con leche más.", {"cafe_con_leche": 2}, []),
    # or as one for somebody else.
    ("Un café con leche para mi amiga.", {"cafe_con_leche": 1}, []),
    ("Para mi mujer, un café con leche.", {"cafe_con_leche": 1}, []),
    ("Y un café con leche para ella también.", {"cafe_con_leche": 1}, []),
])
def test_naming_what_is_on_the_bill_does_not_order_it_again(line, added, kept):
    assert _bill(line) == (added, {}, kept)


def test_what_is_not_on_the_bill_is_ordered_by_the_same_words():
    assert _bill("Un café con leche y una tarta.", tab={}) == ({"cafe_con_leche": 1, "tarta": 1}, {}, [])
    assert _bill("Quiero el cruasán.", tab={}) == ({"cruasan": 1}, {}, [])
    assert _bill("Un café con leche para mí y un café con leche para Ana.", tab={}) == (
        {"cafe_con_leche": 2}, {}, [],
    )
    # Taken off by the same line, it is on the bill no longer.
    assert _bill("Quita el cruasán. No, espera, un cruasán.") == ({"cruasan": 1}, {"cruasan": None}, [])


def test_a_line_that_corrects_the_bill_names_the_rest_without_ordering_it_again():
    assert _bill("Un café con leche y una tarta, sin el cruasán.") == (
        {}, {"cruasan": None}, ["cafe_con_leche", "tarta"],
    )
    # What a line takes off it does not also keep.
    assert _bill("Un cruasán... no, quita el cruasán.") == ({}, {"cruasan": None}, [])


def test_the_item_that_takes_anothers_place_is_a_new_one():
    assert _bill("Un café con leche en vez del cruasán.") == ({"cafe_con_leche": 1}, {"cruasan": None}, [])
    assert _bill("En vez del cruasán, un café con leche.") == ({"cafe_con_leche": 1}, {"cruasan": None}, [])
    assert _bill("Cámbiame el cruasán por un café con leche.") == ({"cafe_con_leche": 1}, {"cruasan": None}, [])


def test_one_more_with_no_name_is_one_more_of_what_the_line_is_about():
    order = parse_logic(CAFE).order
    bill = {"cafe_con_leche": 1}
    assert item_offered(order, "Ya tienes un café con leche. ¿Quieres otro?", bill) == "cafe_con_leche"
    assert items_checked(order, "Ya tienes un café con leche, ¿quieres otro?", bill) == []
    assert item_offered(order, "Ya tienes un café con leche, ¿quieres otro?", bill) == "cafe_con_leche"
    # The item the player's line named again, where the reply does not name it.
    assert item_offered(order, "Ya lo tienes apuntado. ¿Quieres otro?", bill, ("cafe_con_leche",)) == "cafe_con_leche"
    assert item_offered(order, "¿Uno más?", bill, ("cafe_con_leche",)) == "cafe_con_leche"
    # One more of what? Of the only item there is. With two of them, nothing is offered.
    assert item_offered(order, "¿Quieres otro?", bill) == "cafe_con_leche"
    assert item_offered(order, "¿Quieres otro?", {}) is None
    both = {"cafe_con_leche": 1, "tarta": 1}
    assert item_offered(order, "¿Quieres otro?", both) is None
    assert item_offered(order, "¿Quieres otro?", both, ("cafe_con_leche", "tarta")) is None
    assert item_offered(order, "Tienes un café con leche y una tarta. ¿Quieres otro?", both) is None
    # "Otra" can only be the tart.
    assert item_offered(order, "Tienes un café con leche y una tarta. ¿Quieres otra?", both) == "tarta"
    # Something else is not one more.
    assert item_offered(order, "Aquí tienes tu café con leche. ¿Quieres otra cosa?", bill) is None
    assert item_offered(order, "Aquí tienes tu café con leche. ¿Algo más?", bill) is None
    assert item_offered(order, "Este café con leche es de avena. ¿Prefieres el otro?", bill) is None


def test_an_offer_without_a_name_is_of_the_item_just_named():
    order = parse_logic(CAFE).order
    # How the model offers most of the time.
    assert item_offered(order, "El cruasán está recién hecho. ¿Te gustaría probarlo?") == "cruasan"
    assert item_offered(order, "Te recomiendo la tarta de queso. ¿Quieres una?") == "tarta"
    # The item the player's line named, where the reply does not name it.
    assert item_offered(order, "¡Claro, recién hechos! ¿Te pongo uno?", {}, ("cruasan",)) == "cruasan"
    # Two were named: a yes would be to either. "Uno" and "probarlo" can be
    # "one of them", so they do not say which. "Probarla" can only be the tart.
    assert item_offered(order, "Tenemos cruasán y tarta de queso. ¿Te gustaría probarlo?") is None
    assert item_offered(order, "Tenemos cruasán y tarta de queso. ¿Te pongo uno?") is None
    assert item_offered(order, "Tenemos cruasán y tarta de queso. ¿Te gustaría probarla?") == "tarta"
    # The croissant is the player's word and the tart Rosa's: either could be "uno".
    assert item_offered(order, "Sí, y tarta de queso. ¿Te pongo uno?", {}, ("cruasan",)) is None
    assert item_offered(order, "¿Te pongo un cruasán? ¿O prefieres la tarta?") is None
    # On the bill already, it is not offered again.
    assert item_offered(order, "¡Marchando un cruasán! ¿Quieres probarlo?", {"cruasan": 1}) is None


@pytest.mark.parametrize("text", [
    "¿Te gusta la tarta de queso?",
    "¿Has probado el cruasán?",
    "¿Sabes qué es un café solo?",
    "¿Quieres azúcar en el té?",
    "¿Algo de comer con el té?",
    "¿Quieres otra cosa?",
    "¿El cruasán lo quieres con mantequilla o sin nada?",
])
def test_a_question_that_only_mentions_an_item_offers_nothing(text):
    assert item_offered(parse_logic(CAFE).order, text) is None


def test_a_yes_to_taking_an_item_off_takes_it_off():
    order = parse_logic(CAFE).order
    bill = {"cafe_con_leche": 1, "tarta": 1}
    assert item_dropping(order, "¿Te quito la tarta?", bill) == "tarta"
    assert item_dropping(order, "Vale. ¿La quito?", bill, ("tarta",)) == "tarta"
    assert item_dropping(order, "¿Quieres que quite el café con leche o la tarta?", bill) is None
    assert item_dropping(order, "¿Te quito el cruasán?", bill) is None                  # not on the bill
    logic, state, played = _cafe_play([
        ("Quisiera un café con leche y una tarta de queso.", "¡Marchando!"),
        ("Uy, la tarta es muy grande.", "¿Te quito la tarta?"),
        "Sí, por favor.",
    ])
    asked, taken = played[1], played[2][0]
    assert asked[0].cancelled == () and asked[1].state.dropping == "tarta"
    assert asked[1].state.offered is None and asked[1].state.checked == ()
    assert taken.cancelled == (("tarta", 1),) and taken.ordered == ()
    assert state.tab == {"cafe_con_leche": 1} and state.dropping is None
    # What was asked is part of the state a session saves, and a no leaves the bill alone.
    saved = load_state(logic, asked[1].state.to_dict())
    assert saved.dropping == "tarta"
    assert begin_turn(logic, saved, "No, gracias.", 3).cancelled == ()


def test_a_number_answers_how_many():
    order = parse_logic(CAFE).order
    assert item_counting(order, "¿Cuántos cruasanes quieres?", {}) == "cruasan"
    assert item_counting(order, "¡Claro! ¿Cuántos?", {}, ("cruasan",)) == "cruasan"
    assert item_counting(order, "¿Cuántos?", {}) is None                                # of what?
    assert item_counting(order, "¿Cuántos sois?", {}, ("cruasan",)) is None
    logic, state, played = _cafe_play([
        ("¿Me pone unos cruasanes, por favor?", "¿Cuántos cruasanes quieres?"),
        "Dos.",
    ])
    asked, taken = played[0], played[1][0]
    assert asked[0].ordered == () and asked[1].state.counting == "cruasan"
    assert taken.ordered == (("cruasan", 2),)
    assert state.tab == {"cruasan": 2} and state.counting is None
    # The question is part of the state a session saves. A yes says no number.
    saved = load_state(logic, asked[1].state.to_dict())
    assert saved.counting == "cruasan"
    assert begin_turn(logic, saved, "Dos, por favor.", 2).ordered == (("cruasan", 2),)
    yes = begin_turn(logic, saved, "Sí, por favor.", 2)
    assert yes.ordered == () and yes.unclear == (("cruasan", "how many"),)


def test_a_yes_to_a_swap_puts_one_item_in_the_place_of_the_other():
    logic, state, played = _cafe_play([
        ("Quisiera un cruasán.", "Se han acabado. ¿Te cambio el cruasán por una tarta de queso?"),
        "Sí, por favor.",
    ])
    asked, taken = played[0][1].state, played[1][0]
    assert (asked.dropping, asked.offered) == ("cruasan", "tarta") and asked.tab == {"cruasan": 1}
    assert taken.cancelled == (("cruasan", 1),) and taken.ordered == (("tarta", 1),)
    assert state.tab == {"tarta": 1}
    refused = begin_turn(logic, load_state(logic, asked.to_dict()), "No, gracias.", 2)
    assert refused.cancelled == () and refused.ordered == ()


def test_a_word_two_items_share_waits_until_the_player_says_which():
    logic, state, played = _cafe_play([
        ("Un café, por favor.", "¿Solo o con leche?"),
        ("¿Tienen tarta de queso?", "Sí, a 3,50 €. ¿Y el café, cómo lo quieres?"),
        "Con leche.",
    ])
    asked, aside, taken = (ruling for ruling, _ in played)
    assert asked.ordered == () and asked.unclear == (("cafe_solo", "which"), ("cafe_con_leche", "which"))
    assert (
        "The customer's line below leaves open whether they want: café solo, café con leche. Nothing is added "
        "for it. Ask which of them they want, by name."
    ) in asked.lines
    # It is still open after a line about something else, and the character comes back to it.
    assert aside.ordered == () and aside.unclear == ()
    assert (
        "Before this line the customer asked for café, and has not said which: café solo, café con leche. "
        "Nothing is added for it. Answer the line, then ask again which of them they want."
    ) in aside.lines
    assert taken.ordered == (("cafe_con_leche", 1),) and state.tab == {"cafe_con_leche": 1}
    assert state.choosing is None
    # How many there are to be is part of the state a session saves.
    saved = load_state(logic, played[1][1].state.to_dict())
    assert saved.choosing == ("*cafe", 1)
    assert begin_turn(logic, saved, "Solo, gracias.", 3).ordered == (("cafe_solo", 1),)


def test_a_word_two_items_share_is_let_go_once_the_character_stops_asking():
    _, state, played = _cafe_play([
        ("Un café, por favor.", "¿Solo o con leche?"),
        ("¿Tienen tarta de queso?", "Sí, recién hecha."),
        "Con leche.",
    ])
    assert played[1][1].state.choosing is None
    assert played[2][0].ordered == () and state.tab == {}


@pytest.mark.parametrize("line, ordered", [
    ("Uno solo y uno con leche.", {"cafe_solo": 1, "cafe_con_leche": 1}),
    ("Los dos con leche.", {"cafe_con_leche": 2}),
    ("Con leche.", {"cafe_con_leche": 2}),
    ("Uno con leche y el otro solo, por favor.", {"cafe_con_leche": 1, "cafe_solo": 1}),
])
def test_how_many_were_asked_for_is_kept_until_the_kind_is_said(line, ordered):
    _, state, _ = _cafe_play([("Dos cafés, por favor.", "¿Solos o con leche?"), line])
    assert state.tab == ordered


@pytest.mark.parametrize("saved", [
    None, "*cafe", ["*cafe"], ["*cafe", "1"], ["*cafe", True], ["*cafe", -2], ["*cafe", 1, 1], [1, 1], ["*soup", 1],
])
def test_a_saved_choice_that_makes_no_sense_is_no_choice(saved):
    logic = parse_logic(CAFE)
    state = load_state(logic, {**initial_state(logic).to_dict(), "choosing": saved})
    ruling = begin_turn(logic, state, "Con leche.", 2)
    assert ruling.ordered == () and ruling.choosing is None


def test_a_take_back_that_could_mean_either_item_takes_neither():
    logic, state, played = _cafe_play([
        ("Un café solo y un café con leche.", "¡Marchando!"),
        ("Quita el café.", "¿Cuál quito, el solo o el café con leche?"),
        "El solo.",
    ])
    either, taken = played[1][0], played[2][0]
    assert either.cancelled == () and either.unclear == (("cafe_solo", "which off"), ("cafe_con_leche", "which off"))
    assert (
        "The customer's line below takes something off the bill and leaves open which: café solo, café con leche. "
        "Nothing is taken off. Ask which of them."
    ) in either.lines
    # The question is saved too, so its answer takes one off and does not order one.
    saved = load_state(logic, played[1][1].state.to_dict())
    assert saved.choosing == ("*cafe", -1) and saved.tab == {"cafe_solo": 1, "cafe_con_leche": 1}
    assert begin_turn(logic, saved, "El café con leche.", 3).cancelled == (("cafe_con_leche", 1),)
    assert taken.cancelled == (("cafe_solo", 1),) and taken.ordered == ()
    assert state.tab == {"cafe_con_leche": 1} and state.choosing is None


@pytest.mark.parametrize("answer, bill", [
    ("En lugar del café.", {"te": 1}),
    ("Sí, en su lugar.", {"te": 1}),
    ("Quita el café.", {"te": 1}),
    ("Los dos.", {"cafe_solo": 1, "te": 1}),
    ("Además.", {"cafe_solo": 1, "te": 1}),
    ("No, nada, gracias.", {"cafe_solo": 1}),
    # A yes to "this, or that?" says neither.
    ("Sí.", {"cafe_solo": 1}),
])
def test_a_change_of_mind_asks_whether_it_is_instead_or_as_well(answer, bill):
    _, state, played = _cafe_play([
        ("Un café solo, por favor.", "¡Marchando!"),
        ("Mejor un té.", "¿En lugar del café solo, o además?"),
        answer,
    ])
    asked, reply = played[1]
    assert asked.ordered == () and asked.cancelled == () and asked.unclear == (("te", "in place"),)
    assert (
        "The customer's line below may want té in place of something on the bill, or as well as it. The bill "
        "stays as it is. Ask them which: in place of what, or as well."
    ) in asked.lines
    assert reply.state.placing == (("te", 1),)
    assert (reply.state.offered, reply.state.dropping) == (None, None)
    assert reply.state.tab == {"cafe_solo": 1}
    assert state.tab == bill


@pytest.mark.parametrize("asks, bill", [
    ("¿En lugar del café solo?", {"te": 2}),
    ("¿Quito el café solo?", {"te": 2}),
    ("¿Dos tés también?", {"cafe_solo": 1, "te": 2}),
])
def test_a_yes_to_one_of_the_two_settles_where_it_goes_and_how_many(asks, bill):
    _, state, played = _cafe_play([("Un café solo, por favor.", "¡Marchando!"), ("Mejor dos tés.", asks), "Sí, por favor."])
    assert played[1][0].placing == (("te", 2),)
    assert state.tab == bill and state.placing == ()


def test_a_yes_to_neither_leaves_it_open_for_the_next_line():
    _, state, played = _cafe_play([
        ("Un café solo, por favor.", "¡Marchando!"),
        ("Mejor dos tés.", "¿En lugar del café solo, o además?"),
        ("Sí.", "Perdona, ¿en lugar del café, o además?"),
        "En lugar del café.",
    ])
    assert played[2][0].unclear == (("te", "in place"),) and played[2][0].placing == (("te", 2),)
    assert state.tab == {"te": 2}


# The same café, with Rosa's own words for what an order leaves open.
CAFE_ASKS = json.loads(json.dumps(CAFE))
CAFE_ASKS["order"]["lines"].update({
    "which": "¿Cuál te pongo: {items}?",
    "how_many": ["¿Cuántas unidades de {items} te pongo?", "¿Cuántas unidades de {items} quieres?"],
    "not_sold": "De eso no tenemos. Tenemos {items}. ¿Te apetece?",
    "in_place": "¿Te pongo {items} en lugar de algo que ya has pedido, o además?",
    "which_off": "¿Cuál te quito: {items}?",
})


@pytest.mark.parametrize("bill, line, reply, question, asks_it", [
    # What a small model said, and thought it had done.
    ({"cafe_con_leche": 1}, "Mejor un té.", "¡Un té! ¿Y para comer?",
     "¿Te pongo té en lugar de algo que ya has pedido, o además?", "¡Un té! ¿En lugar del café con leche?"),
    ({}, "Unos cruasanes, por favor.", "¡Marchando unos cruasanes!",
     "¿Cuántas unidades de cruasán quieres?", "¡Claro! ¿Cuántos te pongo?"),
    ({}, "Dos o tres cruasanes.", "¡Tres cruasanes! ¿Algo más?",
     "¿Cuántas unidades de cruasán quieres?", "¿Dos o tres?"),
    ({}, "Un café, por favor.", "¡Marchando un café! ¿Algo para comer?",
     "¿Cuál te pongo: café solo, café con leche?", "¡Un café! ¿Solo o con leche?"),
    ({}, "Unos cafés.", "¡Marchando!", "¿Cuántas unidades de café quieres?", "¿Cuántos cafés?"),
    ({}, "Una tarta de manzana.", "¡Muy bien!",
     "De eso no tenemos. Tenemos tarta de queso. ¿Te apetece?", "Lo siento, solo tenemos tarta de queso."),
    ({"cafe_solo": 1, "cafe_con_leche": 1}, "Quita el café.", "¡Quitado!",
     "¿Cuál te quito: café solo, café con leche?", "¿Cuál quito, el solo o el café con leche?"),
    # "Which do you want?" does not say which of them goes.
    ({"cafe_solo": 1, "cafe_con_leche": 1}, "Quita el café.", "¿Quieres el café solo o el café con leche?",
     "¿Cuál te quito: café solo, café con leche?", "¿El solo o el café con leche?"),
])
def test_a_reply_that_does_not_ask_what_an_order_leaves_open_is_finished_with_the_question(
    bill, line, reply, question, asks_it,
):
    logic = parse_logic(CAFE_ASKS)
    assert lint_lines(logic) == []
    state = initial_state(logic)
    state.tab = dict(bill)
    ruling = begin_turn(logic, state, line, 1)
    assert ruling.ordered == () and ruling.cancelled == ()
    assert ruling.fallback == question
    # While it streams nothing is wrong with it: the question may still come.
    assert check_reply(logic, ruling, reply) is None
    assert "leaves open" in check_reply(logic, ruling, reply, complete=True)
    assert closing_words(logic, ruling, reply) == question
    assert repair_reply(logic, ruling, reply) == f"{reply} {question}"
    assert check_reply(logic, ruling, asks_it, complete=True) is None
    assert closing_words(logic, ruling, asks_it) == ""
    # Without a line of its own for it, the scenario leaves the question to the model.
    plain = parse_logic(CAFE)
    ruling = begin_turn(plain, state, line, 1)
    assert ruling.questions == () and check_reply(plain, ruling, reply, complete=True) is None


def test_two_things_left_open_are_two_questions():
    logic = parse_logic(CAFE_ASKS)
    ruling = begin_turn(logic, initial_state(logic), "Un café y unos cruasanes, por favor.", 1)
    which, how_many = "¿Cuál te pongo: café solo, café con leche?", "¿Cuántas unidades de cruasán te pongo?"
    assert [line for *_, line in ruling.questions] == [which, how_many]
    assert repair_reply(logic, ruling, "¡Claro! ¿Solo o con leche?") == f"¡Claro! ¿Solo o con leche? {how_many}"
    assert repair_reply(logic, ruling, "¡Claro!") == f"¡Claro! {which} {how_many}"


def test_the_bill_and_the_question_can_both_be_owed():
    logic = parse_logic(CAFE_ASKS)
    state = initial_state(logic)
    state.tab, state.billed, state.stage = {"cafe_solo": 1}, True, 1
    ruling = begin_turn(logic, state, "Un té, y unos cruasanes.", 2)
    total, question = "Son 3,00 €, por favor.", "¿Cuántas unidades de cruasán te pongo?"
    assert ruling.bill == 3.0 and ruling.fallback == f"{total} {question}"
    assert repair_reply(logic, ruling, "¡Marchando un té!") == f"¡Marchando un té! {total} {question}"
    assert repair_reply(logic, ruling, "¡Marchando! ¿Cuántos cruasanes?") == f"¡Marchando! ¿Cuántos cruasanes? {total}"
    assert repair_reply(logic, ruling, "¡Marchando! Son 3,00 €.") == f"¡Marchando! Son 3,00 €. {question}"


def test_the_question_is_the_one_that_is_answered():
    """A reply that offers something first and then asks: "dos" and "sí" are not said of the offer."""
    for answer, bill in (("Dos.", {"cruasan": 2}), ("Sí.", {}), ("Dos, y un té.", {"cruasan": 2, "te": 1})):
        _, state, played = _cafe_play([
            ("Unos cruasanes, por favor.", "¡Claro! ¿Quieres también un té? ¿Cuántas unidades de cruasán te pongo?"), answer,
        ])
        assert (played[0][1].state.offered, played[0][1].state.counting) == (None, "cruasan")
        assert state.tab == bill, answer


@pytest.mark.parametrize("line, message", [
    ("¿Cuál te pongo?", "must say {items} once"),
    ("¿{items}? ¿Cuál: {items}?", "must say {items} once"),
    ("¿Cuál te pongo: {items}? Son {total}.", "must say {items} once"),
])
def test_a_question_about_an_order_names_what_it_is_about(line, message):
    block = json.loads(json.dumps(CAFE_ASKS))
    block["order"]["lines"]["which"] = line
    with pytest.raises(LogicError, match=re.escape(message)):
        parse_logic(block)


@pytest.mark.parametrize("key, line", [
    ("in_place", "¡Marchando {items}!"),
    ("how_many", "¿Te apetece {items}?"),
    ("which", "¡Tenemos {items}!"),
    ("which_off", "¿Prefieres {items}?"),
    ("not_sold", "¡Marchando {items}!"),
])
def test_a_line_that_does_not_ask_the_question_is_refused(key, line):
    block = json.loads(json.dumps(CAFE_ASKS))
    block["order"]["lines"][key] = line
    problems = lint_lines(parse_logic(block))
    assert len(problems) == 1 and problems[0].startswith(f"order.lines.{key}[0]")


def test_a_yes_can_be_the_move_where_the_character_asks_for_it():
    logic = _call_with_move({"yes_to": ["close the case", "file it now"]})
    assert logic.move("extra").by_code
    state = initial_state(logic)

    def answered(reply, line):
        after = finish_turn(logic, state, begin_turn(logic, state, "Hello.", 1), reply).state
        return "extra" in begin_turn(logic, load_state(logic, json.loads(json.dumps(after.to_dict()))), line, 2).moves

    assert answered("I understand. Shall I close the case?", "Yes, please.")
    assert answered("I understand. Shall I close the case?", "Sure. Thanks for your help.")
    assert not answered("I understand. Shall I close the case?", "No.")
    assert not answered("I understand. Shall I close the case?", "Yes, but not yet.")
    assert not answered("I understand. Shall I close the case?", "Would you?")
    # Only the last question counts, and only one that asks for one thing.
    assert not answered("Shall I close the case? Do you have the receipt?", "Yes.")
    assert not answered("Shall I close the case, or do you want to go on?", "Yes.")
    assert not answered("I will close the case. Anything else?", "Yes.")
    # A yes to nothing is no move, and nor are the words of the question.
    assert "extra" not in find_moves(logic, "Yes, please.")
    assert "extra" not in find_moves(logic, "Close the case.")


def test_a_no_can_be_the_move_where_the_character_asks_for_it():
    logic = _call_with_move({"no_to": ["anything else", "need anything"]})
    assert logic.move("extra").by_code
    state = initial_state(logic)

    def answered(reply, line):
        after = finish_turn(logic, state, begin_turn(logic, state, "Hello.", 1), reply).state
        return "extra" in begin_turn(logic, load_state(logic, json.loads(json.dumps(after.to_dict()))), line, 2).moves

    for line in ("No.", "No, thanks.", "No, that's all.", "Nothing else, thank you.", "Uh, no.", "Um, no thanks.", "No, gracias."):
        assert answered("Is there anything else I can help with?", line), line
    # A no with something more to it, and what is no no at all.
    for line in ("Yes.", "Yes, please.", "No, but my refund is late.", "No. I want my refund.", "Not yet.", "I have no idea.", "No way.", "Hello."):
        assert not answered("Is there anything else I can help with?", line), line
    # Only the last question counts, only one that asks for one thing, and only a question.
    assert not answered("Anything else? Is the box still sealed?", "No.")
    assert not answered("Is the box sealed, or is there anything else?", "No.")
    assert not answered("There's nothing else. Have a good day.", "No.")
    # A no to nothing is no move.
    assert "extra" not in find_moves(logic, "No, thanks.")


@pytest.mark.parametrize("value", ["close the case", [], [""], [3]])
@pytest.mark.parametrize("where", ["yes_to", "no_to"])
def test_what_a_yes_or_a_no_is_said_to_is_a_list_of_phrases(where, value):
    with pytest.raises(LogicError, match=r"detect"):
        _call_with_move({where: value})


def test_what_waits_for_its_place_survives_a_reload():
    logic = parse_logic(CAFE)
    state = initial_state(logic)
    state.tab, state.placing = {"cafe_solo": 1}, (("te", 2),)
    again = load_state(logic, json.loads(json.dumps(state.to_dict())))
    assert again.placing == (("te", 2),)
    for broken in ("te", [["te"]], [["te", 0]], [["te", True]], [[1, 2]], {"te": 2}, None):
        assert LogicState.from_dict({**state.to_dict(), "placing": broken}).placing == ()


def test_the_sorts_on_the_bill_and_what_the_talk_was_of_survive_a_reload():
    logic = parse_logic(CAFE)
    state = initial_state(logic)
    state.tab, state.sorts, state.aside = {"te": 3}, {"te": {"verde": 2, "negro": 1}}, True
    state.about, state.yes_makes, state.no_makes = ("te", "zumo"), ("asked_bill",), ("ordered",)
    saved = json.loads(json.dumps(state.to_dict()))
    again = load_state(logic, saved)
    assert (again.sorts, again.aside, again.about, again.yes_makes, again.no_makes) == (
        state.sorts, True, ("te", "zumo"), ("asked_bill",), ("ordered",),
    )
    for broken in ("te", ["te"], {"te": 2}, {"te": {"verde": "two"}}, {"te": {"verde": True}}, {"te": {"verde": -1}}, None):
        assert LogicState.from_dict({**saved, "sorts": broken}).sorts == {}
    for broken in ("te", [1], {"te": 1}, None):
        again = LogicState.from_dict({**saved, "about": broken, "yes_makes": broken, "no_makes": broken})
        assert again.about == again.yes_makes == again.no_makes == ()
    # A session saved before these were kept.
    for key in ("sorts", "aside", "about", "yes_makes", "no_makes"):
        del saved[key]
    again = load_state(logic, saved)
    assert (again.sorts, again.aside, again.about, again.yes_makes, again.no_makes) == ({}, False, (), (), ())


def test_all_that_the_question_offered_survives_a_reload():
    logic = parse_logic(CAFE)
    state = initial_state(logic)
    state.together, state.between, state.amounts = ("te", "cruasan"), ("te", "zumo"), (("te", 2), ("zumo", 0))
    state.how = ("chocolate", "vainilla")
    saved = json.loads(json.dumps(state.to_dict()))
    again = load_state(logic, saved)
    assert (again.together, again.between, again.amounts) == (state.together, state.between, state.amounts)
    assert again.how == state.how
    for broken in ("te", [1], {"te": 1}, None):
        again = LogicState.from_dict({**saved, "together": broken, "between": broken, "how": broken})
        assert again.together == again.between == again.how == ()
    for broken in ("te", [["te"]], [["te", -1]], [["te", True]], None):
        assert LogicState.from_dict({**saved, "amounts": broken}).amounts == ()
    # A session saved before these were kept.
    for key in ("together", "between", "amounts", "how"):
        del saved[key]
    again = load_state(logic, saved)
    assert again.together == again.between == again.amounts == again.how == ()


@pytest.mark.parametrize("reply", [
    "¿Te pongo un té y un cruasán?",
    "¿Un té o un cruasán?",
    "¿Te pongo un cruasán?",
])
def test_how_much_is_it_after_an_offer_asks_for_the_bill_if_there_is_one(reply):
    _, state, played = _cafe_play([("Un café solo, por favor.", reply), "¿Cuánto es?"])
    assert "asked_bill" in played[1][0].moves and state.tab == {"cafe_solo": 1}
    assert played[1][0].bill == 1.40 and played[1][0].stage_done_by == "asked_bill"
    # With nothing ordered, it can only be the price of what was offered.
    _, state, played = _cafe_play([("Buenos días.", reply), "¿Cuánto es?"])
    assert "asked_bill" not in played[1][0].moves and state.tab == {}


def test_a_reply_that_says_otherwise_than_the_bill_is_put_right():
    logic = parse_logic(CAFE)
    state = initial_state(logic)
    state.tab = {"cafe_solo": 1, "cafe_con_leche": 1}
    ruling = begin_turn(logic, state, "Quita el café solo, por favor.", 1)
    assert ruling.on_bill == (("cafe_con_leche", 1),)
    said = "¡Marchando un café solo! ¿Algo más?"
    assert check_reply(logic, ruling, said) == (
        "the reply says that café solo is on its way, and it is not on the bill"
    )
    assert repair_reply(logic, ruling, said) == ruling.fallback
    # What it got right is kept.
    kept = repair_reply(logic, ruling, "¡Claro! Sin el café solo, entonces. ¡Marchando un cruasán!")
    assert kept == "¡Claro! Sin el café solo, entonces. ¿Algo más?"
    assert check_reply(logic, ruling, "¡Claro! Solo el café con leche, entonces.", complete=True) is None
    # Where there is no bill, there is nothing to hold it against.
    assert check_reply(logic, replace(ruling, on_bill=None), said) is None


def test_the_last_line_of_a_visit_has_to_agree_with_the_bill_as_well():
    logic, state, _ = _cafe_play(["Quisiera un té. ¿Tienen tarta?", "La cuenta, por favor.", "Aquí tiene."])
    last = begin_turn(logic, state, "Gracias.", 4)
    assert last.ends == "success" and last.on_bill == (("te", 1),)
    assert repair_reply(logic, last, "¡Gracias por venir! Te pongo un cruasán.") == "¡Hasta luego!"
    assert repair_reply(logic, last, "¡Gracias por venir hasta aquí hoy! Te pongo un cruasán.") == (
        "¡Gracias por venir hasta aquí hoy!"
    )
    assert check_reply(logic, last, "¡Gracias por venir! ¡Hasta luego!", complete=True) is None


def test_a_reply_cut_down_to_its_first_word_goes_on():
    # Recorded with the default model: "¡Perfecto! Un té y un cruasán son 3,60 €." with only the tea on the
    # bill was cut to "¡Perfecto!", and the player was left waiting.
    logic = parse_logic({**CAFE, "stages": [{**CAFE["stages"][0], "line": "¡Muy bien! ¿Algo más?"}, CAFE["stages"][1]]})
    ruling = begin_turn(logic, initial_state(logic), "Quisiera un té.", 1)
    wrote = "¡Perfecto! Un té y un cruasán son 3,60 €. ¿Te gustaría algo más?"
    assert keep_obedient(logic, ruling, wrote) == ""
    assert repair_reply(logic, ruling, wrote) == "¡Muy bien! ¿Algo más?"
    # Already said aloud, it is gone on with, and not opened a second time.
    assert closing_words(logic, ruling, "¡Perfecto!", cut=True) == "¿Algo más?"
    # So it is after a reply that says something. One the model ended there itself is its own.
    assert keep_obedient(logic, ruling, "¡Perfecto! Un té, entonces. Son 9 €.") == "¡Perfecto! Un té, entonces."
    assert closing_words(logic, ruling, "¡Perfecto! Un té, entonces.", cut=True) == "¿Algo más?"
    assert closing_words(logic, ruling, "¡Perfecto! Un té, ¿vale?", cut=True) == ""
    assert closing_words(logic, ruling, "¡Perfecto!") == closing_words(logic, ruling, "¡Perfecto! Un té, entonces.") == ""


@pytest.mark.parametrize("text, opens", [
    ("¡Perfecto!", True),
    ("¡Claro que sí!", True),
    ("Yes, of course.", True),
    ("はい、かしこまりました。", True),
    ("", False),
    ("¿Sí?", False),
    ("Son 3 €.", False),
    ("Un té y un cruasán para ti.", False),
    ("ありがとうございました。またお越しくださいませ。", False),
])
def test_what_only_opens_a_reply(text, opens):
    assert only_opens(text) is opens


def test_the_character_is_told_that_what_is_taken_off_is_no_longer_wanted():
    # Told only to confirm it by name, the model wrote "¡Marchando un café solo!" of the coffee just taken off.
    logic, state, _ = _cafe_play(["Quisiera un té y un cruasán."])
    ruling = begin_turn(logic, state, "Quita el cruasán, por favor.", 2)
    assert (
        "The customer's line below takes off the bill: 1 × cruasán. They no longer want it. Say that it is off, "
        "by name, in a few words."
    ) in ruling.lines


def test_the_same_again_is_one_more_of_all_that_was_ordered():
    _, state, played = _cafe_play([
        ("Un café solo y dos cruasanes.", "¡Marchando!"),
        "Lo mismo otra vez.",
    ])
    assert played[1][0].ordered == (("cafe_solo", 1), ("cruasan", 2))
    assert state.tab == {"cafe_solo": 2, "cruasan": 4}
    # With nothing ordered there is nothing to repeat.
    _, state, played = _cafe_play(["Lo mismo otra vez."])
    assert played[0][0].ordered == () and state.tab == {}


@pytest.mark.parametrize("reply, line", [
    ("¿Cuántos azúcares quieres?", "Dos."),
    ("¿Cuántos sois?", "Dos."),
    ("¿Quieres bolsa?", "Sí, una."),
    ("¿Le pongo hielo?", "Sí, por favor."),
])
def test_an_answer_about_something_else_orders_nothing(reply, line):
    _, state, played = _cafe_play([("Un té, por favor.", reply), line])
    assert played[1][0].ordered == () and state.tab == {"te": 1}


@pytest.mark.parametrize("line, offered, bill", [
    ("¿Cuánto es?", None, True),
    ("La cuenta, por favor.", "tarta", True),
    ("Un cruasán también. ¿Cuánto es?", None, True),
    ("Entonces, un café con leche. ¿Cuánto es?", None, True),
    ("Muy rico el café con leche. ¿Cuánto es?", None, True),
    ("¿Cuánto es la tarta? Bueno, la cuenta, por favor.", None, True),
    ("Sí, ponme una. ¿Cuánto es?", "tarta", True),
    ("No, gracias. ¿Cuánto es?", "tarta", True),
    ("¿Cuánto es la tarta?", None, False),
    ("¿Cuánto es el café con leche?", None, False),
    ("¿La tarta cuánto es?", None, False),
    ("¿Tienen tarta? ¿Cuánto es?", None, False),
    # After an offer, as a character ends nearly every line with one.
    ("¿Cuánto es?", "tarta", True),
])
def test_asking_what_an_item_costs_does_not_ask_for_the_bill(line, offered, bill):
    logic = parse_logic(CAFE)
    state = initial_state(logic)
    state.tab, state.offered = {"cafe_con_leche": 1}, offered
    ruling = begin_turn(logic, state, line, 2)
    assert ("asked_bill" in ruling.moves) is bill
    assert (ruling.bill is not None) is bill


@pytest.mark.parametrize("line, unclear, told", [
    ("Unos cruasanes, por favor.", (("cruasan", "how many"),), "does not say how many they want of: cruasán"),
    ("Quiero 300 cruasanes.", (("cruasan", "how many"),), "does not say how many they want of: cruasán"),
    ("Ponme dos o tres cruasanes.", (("cruasan", "how many"),), "does not say how many they want of: cruasán"),
    ("Un cruasán o dos.", (("cruasan", "how many"),), "does not say how many they want of: cruasán"),
    (
        "Unos cafés, por favor.", (("cafe_solo", "how many"), ("cafe_con_leche", "how many")),
        "does not say how many they want of: café.",
    ),
    (
        "Un cruasán o una tarta de queso.", (("cruasan", "which"), ("tarta", "which")),
        "leaves open whether they want: cruasán, tarta de queso",
    ),
    ("Quisiera una tarta de manzana.", (("tarta", "not sold"),), "a kind of tarta de queso that is not on the menu"),
])
def test_an_order_that_is_not_clear_is_asked_about(line, unclear, told):
    _, state, played = _cafe_play([line])
    ruling = played[0][0]
    assert ruling.ordered == () and ruling.unclear == unclear and state.tab == {}
    assert ruling.moves == ()
    said = "\n".join(ruling.lines)
    assert told in said
    assert "The line below changes nothing on the bill." not in said
    assert ruling.to_event()["unclear"] == [list(entry) for entry in unclear]


def test_a_choice_that_the_line_settles_itself_is_an_order():
    assert _bill("Un cruasán o una tarta... mejor el cruasán.", tab={}) == ({"cruasan": 1}, {}, [])


@pytest.mark.parametrize("line", [
    "Mi madre hace una tarta de queso riquísima.",
    "Si tuviera hambre pediría una tarta.",
    "¿La tarta lleva huevo?",
    "Mi amiga dice que quiere un cruasán.",
    "En mi país comemos un cruasán por la mañana.",
    "Quiero saber si el cruasán es de hoy.",
    "Tomar un café solo aquí es un placer.",
    "El otro día probé la tarta.",
    "Me encantan los cruasanes de aquí.",
])
def test_words_that_are_not_understood_change_nothing(line):
    assert _bill(line, tab={}) == ({}, {}, [])


def test_an_answer_to_a_check_puts_the_order_right():
    # "¿Un café con leche?"
    assert _bill("No, un té.", checked=("cafe_con_leche",)) == ({"te": 1}, {"cafe_con_leche": None}, [])
    assert _bill("No, dos.", checked=("cafe_con_leche",)) == ({"cafe_con_leche": 1}, {}, [])
    assert _bill("No, solo uno.", checked=("cafe_con_leche",), tab={"cafe_con_leche": 2}) == (
        {}, {"cafe_con_leche": 1}, [],
    )
    # Nothing was asked about: "no" answers something else.
    assert _bill("No, un té.") == ({"te": 1}, {}, [])


def test_a_yes_to_an_offer_takes_as_many_as_it_says():
    assert _bill("Sí, por favor.", offered="te") == ({"te": 1}, {}, [])
    assert _bill("Sí, dos.", offered="te") == ({"te": 2}, {}, [])
    assert _bill("Sí, 3, por favor.", offered="te") == ({"te": 3}, {}, [])
    # One, or two? Rosa asks.
    assert _bill("Sí, uno o dos.", offered="te") == ({}, {}, [])
    assert _cafe_play([("¡Hola!", "¿Te pongo un té?"), "Sí, uno o dos."])[2][1][0].unclear == (("te", "how many"),)
    # "One more" is a yes to one more.
    assert _bill("Otro, por favor.", offered="cafe_con_leche") == ({"cafe_con_leche": 1}, {}, [])
    assert _bill("Uno más.", offered="cafe_con_leche") == ({"cafe_con_leche": 1}, {}, [])
    # With nothing offered it is one more of nothing.
    assert _bill("Otro, por favor.") == ({}, {}, [])
    assert _bill("Sí, dos.") == ({}, {}, [])


def test_an_order_said_over_is_not_charged_twice():
    logic, state, played = _cafe_play([
        ("Quisiera un café con leche, por favor.", "¡Marchando! ¿Algo para comer?"),
        ("Un café con leche, por favor.", "Ya tienes un café con leche. ¿Quieres otro?"),
        "Sí.",
    ])
    over, more = played[1][0], played[2][0]
    assert over.ordered == () and over.kept == ("cafe_con_leche",)
    told = "\n".join(over.lines)
    assert "names what is already on the bill (1 × café con leche) and does not ask for one more" in told
    assert "ask whether they want one more of it" in told
    assert played[1][1].state.tab == {"cafe_con_leche": 1}
    # Rosa asked about one more, and the yes takes it.
    assert played[1][1].state.offered == "cafe_con_leche"
    assert more.ordered == (("cafe_con_leche", 1),)
    assert "1 × café con leche (on top of the 1 already on the bill)" in "\n".join(more.lines)
    assert state.tab == {"cafe_con_leche": 2}


def test_an_order_said_over_stays_as_it_is_when_the_reply_asks_something_else():
    _, state, played = _cafe_play([
        ("Quisiera un café con leche, por favor.", "¡Marchando! ¿Algo para comer?"),
        ("Un café con leche, por favor.", "¡Marchando un café con leche! ¿Algo más?"),
        "Sí.",
    ])
    assert played[1][1].state.offered is None
    assert played[2][0].ordered == ()
    assert state.tab == {"cafe_con_leche": 1}


def test_going_over_the_order_before_paying_adds_nothing():
    _, state, played = _cafe_play([
        ("Quisiera un café con leche y un cruasán.", "¡Marchando!"),
        "Entonces, un café con leche y un cruasán. ¿Cuánto es?",
    ])
    ruling = played[1][0]
    assert ruling.ordered == () and ruling.kept == ("cafe_con_leche", "cruasan")
    assert ruling.bill == pytest.approx(3.60)
    told = "\n".join(ruling.lines)
    assert "is about what is already on the bill (1 × café con leche, 1 × cruasán)" in told
    assert "ask whether they want one more" not in told
    assert state.tab == {"cafe_con_leche": 1, "cruasan": 1}


def test_a_number_past_what_is_on_the_bill_adds_the_difference():
    _, state, played = _cafe_play([
        ("Quisiera un cruasán.", "¡Marchando!"),
        "Tres cruasanes, por favor.",
    ])
    ruling = played[1][0]
    assert ruling.ordered == (("cruasan", 2),)
    assert "2 × cruasán (on top of the 1 already on the bill)" in "\n".join(ruling.lines)
    assert state.tab == {"cruasan": 3}


@pytest.mark.parametrize("line", [
    "Cámbiame el cruasán por un té.",
    "¿Me cambias el cruasán por un té?",
    "¿Puedo cambiar el cruasán por un té, por favor?",
    "Un té en vez del cruasán.",
])
def test_one_item_for_another_takes_the_first_off_and_puts_the_second_on(line):
    assert _bill(line) == ({"te": 1}, {"cruasan": None}, [])


def test_a_swap_names_both_items():
    assert _bill("Cambia el cruasán.") == ({}, {}, [])
    assert _bill("No me cambies el cruasán por un té.") == ({}, {}, [])


def test_euro_figures_are_read_and_written_the_way_a_menu_writes_them():
    assert format_amount(3.6, "eur") == "3,60 €" and format_amount(3, "eur") == "3,00 €"
    assert format_amount(350, "jpy") == "350円"
    for text in ("Son 3,60 €, por favor.", "Son 3,60 euros.", "Son € 3,60.", "son 3,60"):
        (amount,) = find_amounts(text)
        assert (amount.value, amount.kind) == (3.6, "money"), text
    # A group of thousands is still one.
    assert [a.value for a in find_amounts("It lists at $13,800.")] == [13800.0]
    assert [(a.value, a.kind) for a in find_amounts("おにぎりは350円です")] == [(350.0, "money")]


@pytest.mark.parametrize("text, value", [
    ("Son cinco euros.", 5.0),
    ("Son tres euros con sesenta.", 3.6),
    ("Son 3 euros con 60.", 3.6),
    ("Un euro ochenta.", 1.8),
    ("Son dos euros y medio.", 2.5),
    ("Son cinco euros con cuarenta céntimos.", 5.4),
    ("Son veintidós euros.", 22.0),
    ("Son treinta y cinco euros.", 35.0),
    # What follows is something else.
    ("Son tres euros y un café.", 3.0),
    ("Son tres euros con dos cafés.", 3.0),
])
def test_a_price_in_euros_is_read_where_it_is_written_out(text, value):
    assert [(a.value, a.kind) for a in find_amounts(text) if a.kind == "money"] == [(value, "money")]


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
        "The line below changes nothing on the bill. If it tries to order something or to take "
        "something off, that has not been taken: ask which item on the menu they mean, by name. "
        "If it does neither, just answer it."
    )
    # A request to hear it again holds no order to be mistaken about.
    again = begin_turn(logic, state, "¿Puede repetir, por favor?", 1)
    assert again.again and not any("changes nothing on the bill" in line for line in again.lines)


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
    "$600 is the most I can do.",
    # More of the ways it is said, each with something still to give.
    "That's the lowest I can do.",
    "$15,000 is my floor.",
    "Ownership won't let me go any lower.",
    "My manager won't approve anything under that.",
    "$15,000 is my limit.",
    "$600 is the ceiling.",
    "That's my max.",
    "I can do $15,000 and that's it.",
    "That's all I've got.",
    "$600 is all the budget allows.",
    "I have nothing left to give.",
    "This is the end of the road.",
    "$15,000 is non-negotiable.",
    "$15,000 is firm.",
    "I won't budge from that.",
    # The first is the shipped model's, on a step with another one to come; it meant the lowest.
    "Alright, I'll go with $14,200 — that's the highest I'm comfortable at for this car.",
    "That's the lowest I'm comfortable with.",
    "$14,200 is the lowest price I'd be comfortable with.",
    "$14,200 is as low as I'm comfortable going.",
    "That's as far as I'd feel comfortable going.",
    "That's the most I'm comfortable paying.",
    "I'm not comfortable going below $14,200.",
    "I wouldn't be comfortable any lower than that.",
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
    "$15,000 is the best I can do.",
    "The least I can do is get you a coffee while you wait.",
    # What else the words are used for.
    "The brakes were new last spring.",
    "The final paperwork takes ten minutes.",
    "It's worth more than that.",
    "I'm holding firm here.",
    "The ride is firm, and so is the brake pedal.",
    "It's one of the cleanest cars on our floor.",
    "This one is the floor model.",
    "Our minimum lease term is twelve months.",
    "The bank won't approve a loan over that without a co-signer.",
    "That's it for the service records.",
    "I'm not going over all of that again.",
    "I'm unable to make the viewing on Friday.",
    "I'm not able to lower the blinds in that unit.",
    "I'm comfortable with $14,200 for this car.",
    "That's a price I'm comfortable with.",
    "I'm not comfortable going lower without a reason.",
    "It's the most comfortable car I have.",
    "That's the highest I've ever seen one go for.",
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


@pytest.mark.parametrize(
    "reply",
    [
        "I'm sticking with $15,000.",
        "I hear you. I'm sticking with my price of $15,000.",
        "I'm holding to $15,000.",
        "I'm staying at $15,000.",
        "I'm standing by $15,000.",
        "Let me keep it at $15,000 — that's what I'm going to go with.",
        "My price remains $15,000.",
        "Our price remains at $15,000.",
        "It's still $15,000.",
        "I'm still asking $15,000.",
        "$15,000 is still my price.",
        "$15,000 stands.",
        "$15,000 remains my price.",
    ],
)
def test_a_price_that_has_just_moved_is_not_told_as_one_that_stays(car, reply):
    _, ruling = _counter(car)
    assert (ruling.position_before, ruling.figure) == (15500, 15000)
    problem = find_problem(car, ruling, reply, complete=True)
    assert problem is not None and problem.code == "says_nothing_moved", problem
    assert "$15,000" in problem.text and "$15,500" in problem.text
    # The next turn, with nothing more given, it is what Ray may say.
    state, _ = _play(car, ["I'll give you 13,000"])
    hold = begin_turn(car, state, "Hmm.", 2)
    assert hold.kind == HOLD
    assert check_reply(car, hold, reply, complete=True) is None


@pytest.mark.parametrize(
    "reply",
    [
        # The move is said, and then that it stops there.
        "I'll come down to $15,000, and I'm staying at $15,000.",
        "I can do $15,000. And I'm sticking with $15,000.",
        "I'll bring it down, but I'm holding to $15,000.",
        "I'll lower it. $15,000 stands.",
        "Okay, $15,000, down from $15,500.",
        "I'm at $15,000 now.",
        # The same words, about something else.
        "$15,000. That's still above the comps.",
        "$15,000, and the offer stands until tonight.",
        "I want to keep it simple — I'll go with $15,000 then.",
        "I still think she's worth more, but $15,000.",
        "I'm staying late for this one: $15,000.",
        "Fine. $15,000. Still a steal.",
        "I'll hold it for you today at $15,000.",
        "Standing here, I can do $15,000.",
        "It's still a great car at $15,000.",
    ],
)
def test_a_price_that_moved_and_stays_where_it_went_is_told_as_it_is(car, reply):
    _, ruling = _counter(car)
    assert check_reply(car, ruling, reply, complete=True) is None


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


def _named(ranged, line):
    """What the ruling says of the figures in ``line``, said once Ray is at $14,600."""
    state, _ = _play(ranged, DOWN_THE_LADDER[:2])
    ruling = begin_turn(ranged, state, line, 3)
    return ruling, [text for text in ruling.lines if ", which the buyer names, is " in text]


@pytest.mark.parametrize(
    "line, told",
    [
        # Left to compare, the shipped model called this one "just a bit outside the comps".
        ("13,900, that's what my neighbor paid.", "$13,900, which the buyer names, is within the range of $13,500 to $14,200."),
        ("I'll give you 13,600.", "$13,600, which the buyer names, is within the range of $13,500 to $14,200."),
        ("I saw one for 12,500 across town.", "$12,500, which the buyer names, is BELOW the range of $13,500 to $14,200."),
        ("The dealer wants 14,900.", "$14,900, which the buyer names, is ABOVE the range of $13,500 to $14,200."),
        (
            "One went for 12,500 and one for 14,900.",
            "$12,500, which the buyer names, is BELOW the range of $13,500 to $14,200. "
            "$14,900, which the buyer names, is ABOVE the range of $13,500 to $14,200.",
        ),
        # The range's own ends, a figure that is Ray's own, and sums that are no price of a car.
        ("Comparable ones go for 13,500 to 14,200.", None),
        ("So it's 14,600?", None),
        ("I could leave a five hundred dollar deposit today.", None),
        ("Tell me about the brakes.", None),
    ],
)
def test_the_ruling_says_where_a_price_the_player_names_stands(ranged, line, told):
    ruling, said = _named(ranged, line)
    assert said == ([told] if told else []), ruling.text


def test_a_price_the_player_names_may_not_be_put_outside_the_range_it_is_in(ranged):
    ruling, _ = _named(ranged, "13,900, that's what my neighbor paid.")
    assert ruling.kind == HOLD and ruling.offer is None
    said = (
        "Interesting — your neighbor paid $13,900. That's just a bit outside the comps, but I still stand by "
        "$14,600 for this one."
    )
    problem = find_problem(ranged, ruling, said, complete=True)
    assert problem.code == "false_range"
    assert problem.text == (
        "the reply puts $13,900 outside the range of $13,500 to $14,200; it is within it"
    )
    true = said.replace("just a bit outside the comps", "within the comps, sure")
    assert check_reply(ranged, ruling, true, complete=True) is None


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
    ("$14,200 sits at the lower edge of what similar cars fetch.", 14200, 14600, None, (14200, "at the bottom of")),
    ("$14,600 is the lowest price in the market.", 14600, 15000, None, (14600, "at the bottom of")),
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
    # Written by the shipped model of a price its buyer had only heard of.
    (
        "Interesting — your neighbor paid $13,900. That's just a bit outside the comps, but I still stand "
        "by $14,600 for this one.", 14600, 14600, None, (13900, "outside"),
    ),
    ("$13,900 is outside the range.", 14600, 14600, None, (13900, "outside")),
    ("Your neighbor's $13,900 is out of line with the comps.", 14600, 14600, None, (13900, "outside")),
    ("$14,200. That's outside the market.", 14200, 14600, None, (14200, "outside")),
    ("$13,900 is beyond the market range.", 14600, 14600, None, (13900, "above")),
    # Denied outright, it is the opposite claim.
    ("$13,900 is not within the range of what they sell for.", 14600, 14600, None, (13900, "not within")),
    ("$14,200 is not in line with the comps.", 14200, 14600, None, (14200, "not within")),
    ("$14,600 is not above the range.", 14600, 15000, None, (14600, "not above")),
    ("My price is $14,600: that's not outside the range.", 14600, 15000, None, (14600, "not outside")),
    # Said, and only then something asked: the first of these is the shipped model's.
    (
        "I'm standing by $14,600, out the door. That's above what you said, but within the range of comparable "
        "Civics — do you think that works for you?", 14600, 14600, None, (14600, "within"),
    ),
    ("$14,600. That's within the range, right?", 14600, 15000, None, (14600, "within")),
    ("$14,600 is within the market range — deal?", 14600, 15000, None, (14600, "within")),
    ("It's $14,600, which is in line with the comps, so what do you say?", 14600, 15000, None, (14600, "within")),
    ("I can do $14,200, and that's outside the comps, okay?", 14200, 14600, None, (14200, "outside")),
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
    ("That's above what most of the comparable ones go for.", 13500, 13500, None, (13500, "above")),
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

# Said of the range, and claimed for the figure all the same.
PUTS_IT_WRONG += [
    ("$15,000, and the comps are around there.", 15000, 15500, 13000, (15000, "within")),
    ("I'm at $15,000. The comps are right around there.", 15000, 15500, 13000, (15000, "within")),
    ("$15,000. The market supports it.", 15000, 15500, None, (15000, "within")),
    ("$15,000. The market supports that price.", 15000, 15500, None, (15000, "within")),
    # A condition of its own, and not the claim's.
    (
        "If you're ready today, I can do $15,000, which is within the market range.",
        15000, 15500, None, (15000, "within"),
    ),
    ("$15,000 is within the market range, and if you sign today it's yours.", 15000, 15500, None, (15000, "within")),
    (
        "I'll go with $15,000 — that's a fair bit below what comparable Civics are selling for.",
        15000, 15500, 13000, (15000, "below"),
    ),
]

# The range by its other names, and the other ways of saying where a price stands.
PUTS_IT_WRONG += [
    # Written by the shipped model: in a demo played by voice, and in two that were typed.
    (
        "Alright, I see you're ready to go cash today. How about $14,600? That's a fair bit below the list and right "
        "in line with what comparable Civics are selling for.", 14600, 15000, None, (14600, "within"),
    ),
    (
        "My best number is $14,200. That's what I'm offering now, given your offer and the market data — still below "
        "where comparable Civics are selling.", 14200, 14600, None, (14200, "below"),
    ),
    (
        "My best number is $14,600. That's what the market supports for this car with clean history and low miles.",
        14600, 15000, None, (14600, "within"),
    ),
    ("$14,600. That matches the comps.", 14600, 15000, None, (14600, "within")),
    ("$14,600 is aligned with market standards.", 14600, 15000, None, (14600, "within")),
    ("$14,600, a price right in line with the comps.", 14600, 15000, None, (14600, "within")),
    ("$14,600—exactly what similar Civics are fetching.", 14600, 15000, None, (14600, "within")),
    ("$14,600. That's market value.", 14600, 15000, None, (14600, "within")),
    ("$14,600 is the going rate for a used Civic.", 14600, 15000, None, (14600, "within")),
    ("The $14,600 price is lower than what comparable vehicles sell for.", 14600, 15000, None, (14600, "below")),
    ("At $14,600, this used Honda Civic is priced below market.", 14600, 15000, None, (14600, "below")),
    ("$14,600—well below what others are asking.", 14600, 15000, None, (14600, "below")),
    ("$14,600. That's less than most dealers charge.", 14600, 15000, None, (14600, "below")),
    ("$14,600 beats the market.", 14600, 15000, None, (14600, "below")),
    ("$13,900 exceeds the comps.", 13900, 14200, None, (13900, "above")),
    # Written by the shipped model when asked how its price compares.
    (
        "That's actually 500 bucks below the average price for a similar Honda Civic in your price range.",
        14600, 15000, None, (14600, "below"),
    ),
    # Past an end of the range, or short of it.
    ("$14,200 is just above the top of the market.", 14200, 14600, None, (14200, "above")),
    ("$14,200 is $300 over the market ceiling.", 14200, 14600, None, (14200, "above")),
    ("$13,500 is a hair below the low end of the comps.", 13500, 13900, None, (13500, "below")),
    ("$14,200. That's just below the top of the market.", 14200, 14200, None, (14200, "below the top of")),
    ("$13,500, which is a bit above the bottom of the range.", 13500, 13900, None, (13500, "above the bottom of")),
    ("$14,600 is well below the market ceiling.", 14600, 15000, None, (14600, "below the top of")),
    # "Which" is the figure right before it.
    ("The comps top out at $14,200, which is above the range.", 14600, 15000, None, (14200, "above")),
    # Above everything there is, a price is not below the average either, whatever that may be.
    ("$14,600 is below average for a used Civic.", 14600, 15000, None, (14600, "below")),
    ("$14,200 is under what most of the comparable ones go for.", 14200, 14600, None, (14200, "below")),
]

PUTS_IT_RIGHT = [
    # Inside the range, a price may be above the average or below it. Nobody has said what that is.
    ("That's above what most of the comparable ones go for.", 14000, 14200, None),
    ("$14,200. That's above average, I know.", 14200, 14600, None),
    ("$13,900 is below the market average.", 13900, 14200, None),
    # Below the list, and within the range: it is not said to be below the range.
    ("$13,900. That's below the list and within the market range.", 13900, 14200, None),
    # "That" is where the range is, and what the market does is no claim about the price.
    ("The comps run $13,500 to $14,200. That's where the market is.", 14600, 15000, None),
    ("$14,600. That's fair given what the market supports.", 14600, 15000, None),
    ("$14,600 is a step closer to what the market supports.", 14600, 15000, None),
    # "Above the low end" is not above the range, nor is "below the top" under it.
    ("$14,000. That's a bit above the low end of the market.", 14000, 14200, None),
    ("$14,000 is just below the top of the range, and well above the bottom of it.", 14000, 14200, None),
    ("$14,600 is $400 above the high end of the comps.", 14600, 15000, None),
    ("$14,600 is $400 over the market ceiling, I know.", 14600, 15000, None),
    ("$13,900 is a few hundred above the market floor.", 13900, 14200, None),
    # The figure right before "which", and "it" for the price spoken of.
    ("The comps start at $13,500, which is the low end of the market.", 14600, 15000, None),
    ("The comps top out at $14,200, and that's the top of the market.", 14600, 15000, None),
    ("The comps run $13,500 to $14,200, and it's above that range, sure.", 14600, 15000, None),
    ("Comps are $13,500 to $14,200, which is in line with the market.", 14600, 15000, None),
    # How far apart two prices are is not a price.
    ("$14,600 is a $400 premium, and it's above the market.", 14600, 15000, None),
    # It opens the sentence, and the sentence is about something else.
    ("In this price range, you'll find plenty of tired ones. I'm at $14,600.", 14600, 15000, None),
    ("In line with market data, comparable Civics run $13,500 to $14,200, so $14,600 is a premium.", 14600, 15000, None),
    # Another measure of the car than its price.
    ("Most of them have 70,000 on the clock, and this one's only at 42,000, which is well under the average.", 14600, 15000, None),
    ("$14,600. This one's below average on miles.", 14600, 15000, None),
    ("$14,600. It has 41,000 miles, and that's below average.", 14600, 15000, None),
    ("41,000 miles—right in the middle of the range for its year. $14,600.", 14600, 15000, None),
    ("This Civic is below the average mileage for its year.", 14600, 15000, None),
    ("This car's miles are below the market average.", 14600, 15000, None),
    ("$14,000. The comps are around there.", 14000, 14200, None),
    ("$14,000, and the market supports it.", 14000, 14200, None),
    ("$15,000. The comps are around thirteen-five to fourteen-two.", 15000, 15500, None),
    ("$15,000. The comps aren't around there, I know.", 15000, 15500, None),
    ("I'm at $15,000. Are the comps around there?", 15000, 15500, None),
    ("If $15,000 were within the market range, you'd have signed.", 15000, 15500, None),
    # The ends of the range, said of a figure that is there.
    ("$14,200. That's the top of the market.", 14200, 14600, None),
    ("$14,200. That's the market ceiling.", 14200, 14600, None),
    ("$14,200 is at the high end of the comps.", 14200, 14600, None),
    ("$14,200 is the most comparable Civics sell for.", 14200, 14600, None),
    ("$14,200 is the highest price in the market range.", 14200, 14600, None),
    ("$14,200 is the upper limit of what comparable Civics are selling for.", 14200, 14600, None),
    ("It's at least comparable to the others.", 14600, 14600, None),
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
    # Outside it, and denied where that is so.
    ("$14,600 is outside the range of the comps, I know.", 14600, 15000, None),
    ("$14,600. That's a bit outside the comps, but look at her.", 14600, 15000, None),
    ("$12,900 is outside the range.", 14600, 14600, None),
    ("$14,600 is not within the range, sure.", 14600, 15000, None),
    ("$14,200 is not outside the range.", 14200, 14600, None),
    ("$14,600 is not below the comps.", 14600, 15000, None),
    ("That's not far above the market, $14,600.", 14600, 15000, None),
    ("$14,600 isn't much above the comps.", 14600, 15000, None),
    ("$14,200 is not at the bottom of the market.", 14200, 14600, None),
    ("$13,900 is within the range, but I'm at $14,600.", 14600, 15000, None),
    # True, with a question after it; and asked from the start.
    ("$14,600 is above the range — does that work for you?", 14600, 15000, None),
    ("Is $14,600 within the range of the comps?", 14600, 15000, None),
    ("Do you think $14,600 is within the range — or too high?", 14600, 15000, None),
    ("Would $14,600 be within the range you had in mind?", 14600, 15000, None),
    ("$14,600. Is that within the range of what you've seen?", 14600, 15000, None),
    # The speaker's own range, and an "outside" that is a place.
    ("$14,600 is within the range I can work with.", 14600, 15000, None),
    ("$14,600 is still within the range we can do.", 14600, 15000, None),
    ("I'm going outside to look at the car. $14,600.", 14600, 15000, None),
    ("$14,600. There are cars outside the market square for less.", 14600, 15000, None),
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


@pytest.mark.parametrize(
    "said, wrong",
    [
        (
            "Other dealers are asking $14,600 for one like it.",
            "the reply says others go for $14,600; the range is $13,500 to $14,200, and that is above it",
        ),
        (
            "Similar Civics sell for more than $14,600.",
            "the reply says others go for more than $14,600; the range is $13,500 to $14,200",
        ),
        (
            "Most comparable cars are going for well over $14,200.",
            "the reply says others go for more than $14,200; the range is $13,500 to $14,200",
        ),
        (
            "The comps are all under $13,500.",
            "the reply says others go for less than $13,500; the range is $13,500 to $14,200",
        ),
        ("The comps start at $13,500.", None),
        ("Similar Civics sell for less than $14,600, sure.", None),
        ("Similar Civics sell for more than $13,500, most of them.", None),
        ("Few comparable cars go for more than $14,200.", None),
        ("You say similar Civics go for more than $14,600.", None),
        ("Do similar Civics sell for more than $14,600?", None),
    ],
)
def test_what_others_go_for_is_held_to_the_range(ranged, said, wrong):
    _, rulings = _play(ranged, DOWN_THE_LADDER[:2])
    ruling = rulings[-1][0]
    assert ruling.kind == COUNTER and ruling.figure == 14600
    problem = find_problem(ranged, ruling, "I can do $14,600. " + said, complete=True)
    if wrong is None:
        assert problem is None
    else:
        assert (problem.code, problem.text) == ("false_range", wrong)
        assert keep_obedient(ranged, ruling, "I can do $14,600. " + said) == "I can do $14,600."


#: The range of the lease scenario, and figures its manager names.
UNITS = (1520.0, 1560.0)


@pytest.mark.parametrize(
    "reply, own, wrong",
    [
        # The first is the shipped model's.
        (
            "I see you've researched comparable units. While I appreciate that, our current rate remains aligned with "
            "market standards for this property.", 1575, (1575, "within"),
        ),
        ("$1,575 a month is right in line with comparable units.", 1575, (1575, "within")),
        ("$1,595 a month is below the market average.", 1595, (1595, "below")),
        ("That's below the going rate for one-bedrooms here.", 1575, (1575, "below")),
        ("I can do $1,575, though it still exceeds the range of similar units.", 1575, None),
        ("$1,552 is within the market range and reflects the current lease terms.", 1552, None),
        ("$1,575 is a step toward alignment with market standards.", 1575, None),
        ("At $1,540, it's within the comps you brought.", 1540, None),
        # The ends of the range, as the shipped model names them.
        ("$1,540 is just below the upper end of the market range and above the lower end.", 1540, None),
        ("The $1,552 asking price is slightly above the lower end of the market.", 1552, None),
        ("The unit upstairs is $1,520, which is at the low end of the range.", 1575, None),
        ("$1,575 is the highest end of the market range.", 1575, (1575, "at the top of")),
        ("While most similar units rent for less, $1,575 is still within the upper end of the market range.", 1575, (1575, "within")),
        ("The unit is above the average size for the building.", 1575, None),
    ],
)
def test_a_rent_is_held_to_its_range_as_well(reply, own, wrong):
    rent = NumberGuard(unit="usd", check_range=(500.0, 5000.0))
    assert false_range_claim(reply, rent, UNITS, own=own, before=own, opening=1624) == wrong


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


@pytest.mark.parametrize(
    "said, wrong",
    [
        # The first is the shipped model's.
        ("the market averages are around $14,200.", "$14,200 as what most others go for; it is only the top of"),
        ("Most similar Civics go for $14,200.", "$14,200 as what most others go for; it is only the top of"),
        ("Comparable Civics typically sell for around $13,500.", "$13,500 as what most others go for; it is only the bottom of"),
        ("The average price for one is $13,500.", "$13,500 as what most others go for; it is only the bottom of"),
        # A range is what the scenario states, however it is introduced.
        ("Comparable Civics typically sell for $13,500 to $14,200.", None),
        ("The average is somewhere between $13,500 and $14,200.", None),
        # As far as they go is what the ends are.
        ("Most comparable Civics go for up to $14,200.", None),
        ("Similar Civics usually go for $14,200 at the top end.", None),
        ("The most comparable Civics go for is $14,200.", None),
        ("Comparable Civics usually start at $13,500.", None),
        ("Comparable Civics usually go for $14,200 or less.", None),
    ],
)
def test_an_end_of_the_range_is_not_its_average(ranged, said, wrong):
    _, rulings = _play(ranged, DOWN_THE_LADDER[:2])
    ruling = rulings[-1][0]
    assert ruling.figure == 14600
    problem = find_problem(ranged, ruling, "I can do $14,600. " + said, complete=True)
    if wrong is None:
        assert problem is None
    else:
        assert problem.code == "false_range"
        assert problem.text == f"the reply gives {wrong} the range of $13,500 to $14,200"


@pytest.mark.parametrize("said, wrong", [
    ("$13,500 to $14,200 is what comparable Civics sell for.", None),
    ("$13,500 is where similar Civics start, and $14,200 is what they go for at the top.", None),
    ("$15,000 is what comparable Civics sell for.", "false_range"),
    # Said of no market, a figure that is not Ray's is still one he may not put forward.
    ("$13,500 is what I can do.", "wrong_offer"),
])
def test_what_others_go_for_may_be_said_with_the_figure_first(ranged, said, wrong):
    _, rulings = _play(ranged, DOWN_THE_LADDER[:1])
    ruling = rulings[-1][0]
    assert ruling.figure == 15000
    problem = find_problem(ranged, ruling, "I'm at $15,000. " + said, complete=True)
    assert (problem.code if problem else None) == wrong


@pytest.mark.parametrize("reply", [
    # The first two are the shipped model's, and were taken for offers of $13,500.
    "The going rate for a 2019 Civic with one owner, clean records, and low miles is still in the $13,500 to $14,200 "
    "range. I’m holding at $14,600 — that’s above market.",
    "This one is still a bit above the market range, with clean history and full records. I’m at $14,600 — which is "
    "just outside the typical $13,500 to $14,200 range for comparable Civics.",
    "You keep saying $13,500 to $14,200, and I hear you. I'm at $14,600.",
    "$13,500 to $14,200? For cars with twice the miles, maybe. I'm at $14,600.",
    "We're above the $13,500 to $14,200 that similar Civics go for, and I'm at $14,600.",
    "My price is just above the $13,500 to $14,200 range of comparable Civics.",
    "At $14,600 it's over the market's $13,500 to $14,200, sure.",
    "I can tell you comparable ones with more miles might land between $13,500 and $14,200. Mine is $14,600.",
    "Plenty of sellers list similar Civics in the $13,500–$14,200 window. I'm at $14,600.",
])
def test_the_range_may_be_said_as_the_markets_however_the_line_gets_there(ranged, reply):
    _, rulings = _play(ranged, DOWN_THE_LADDER[:2])
    ruling = begin_turn(ranged, rulings[-1][1].state, "Hmm.", 3)
    assert (ruling.kind, ruling.position_before) == (HOLD, 14600)
    assert check_reply(ranged, ruling, reply, complete=True) is None


@pytest.mark.parametrize("reply", [
    "I can do $13,500 to $14,200.",
    "I'll take $13,500 to $14,200 for it.",
    "Let's say between $13,500 and $14,200.",
    "How about $13,500 to $14,200?",
    "My price is $13,500 to $14,200.",
    "I could go for something between $13,500 and $14,200.",
    "We could settle somewhere in the $13,500 to $14,200 range.",
    "I'd let it go for $13,500 to $14,200.",
    "Okay, $13,500 to $14,200 works for me.",
    "I'm at $13,500 to $14,200.",
    "We're asking $13,500 to $14,200.",
    "The price is $13,500 to $14,200.",
    "$13,500 to $14,200, out the door.",
    "So $13,500 to $14,200 it is.",
    # Called the market's, and put forward all the same.
    "We could meet the market: $13,500 to $14,200.",
    "Let's do what comparable Civics sell for: between $13,500 and $14,200.",
    "Fine, the going rate it is, $13,500 to $14,200, and you have a deal.",
    "You can have it for the market price, $13,500 to $14,200.",
])
def test_the_range_is_never_the_characters_to_offer(ranged, reply):
    _, rulings = _play(ranged, DOWN_THE_LADDER[:2])
    ruling = begin_turn(ranged, rulings[-1][1].state, "Hmm.", 3)
    problem = find_problem(ranged, ruling, reply)
    assert problem is not None and problem.code == "wrong_offer"


@pytest.mark.parametrize("reply", [
    # The first two are the shipped model's, and were taken for offers of $13,900.
    "Interesting — your neighbor got $13,900. That’s within the comparable range, but I still stand by $14,600 for this car.",
    "I see you're referencing a recent sale at $13,900. That’s within the comparable range, but I still stand by $14,600.",
    "Your neighbor just got one for $13,900, I hear you. I'm at $14,600.",
    "That sale you mentioned at $13,900 was a private one. I'm at $14,600.",
    "I can't match that $13,900. I'm at $14,600.",
    "I'm not going to match your neighbor's $13,900. I'm at $14,600.",
    "I wish I could match that $13,900. I'm at $14,600.",
    "You want me to match that $13,900, and I hear you. I'm at $14,600.",
    # Said well of, and turned down.
    "$13,900 is a solid number, but I'm at $14,600 for this one.",
    "Alright, $13,900 is a fair offer — but I'm at $14,600 for this one.",
])
def test_what_somebody_else_paid_may_be_spoken_of(ranged, reply):
    _, rulings = _play(ranged, DOWN_THE_LADDER[:2])
    ruling = begin_turn(ranged, rulings[-1][1].state, "My neighbor just bought one like this for 13,900.", 3)
    assert (ruling.kind, ruling.position_before) == (HOLD, 14600)
    assert find_problem(ranged, ruling, reply) is None


@pytest.mark.parametrize("reply", [
    "Your neighbor got a good one. $13,900, out the door.",
    "Same as your neighbor: $13,900.",
    "Like your neighbor I can do $13,900.",
    "I'll match your neighbor at $13,900.",
    "I'll match that $13,900.",
    "I can match your neighbor's $13,900.",
    "I'm willing to match that price of $13,900.",
    "I can do what your neighbor paid, $13,900.",
    "I can do your neighbor's price of $13,900.",
    "I'd give you the same price, $13,900.",
    "We're having a sale at $13,900.",
    "Let's close this sale at $13,900.",
    "$13,900 is a solid number. It's yours.",
])
def test_what_somebody_else_paid_is_no_price_to_match(ranged, reply):
    _, rulings = _play(ranged, DOWN_THE_LADDER[:2])
    ruling = begin_turn(ranged, rulings[-1][1].state, "My neighbor just bought one like this for 13,900.", 3)
    assert find_problem(ranged, ruling, reply) is not None


@pytest.mark.parametrize("line", [
    "Is 13,500 below the market?",
    "Is 13,500 more than similar Civics go for?",
    "Is thirteen five out of line with the others?",
    "So is 13,500 the going rate?",
])
def test_a_price_the_buyer_asks_about_is_not_asked_back(ranged, line):
    """ "Are you offering $13,500?" is no answer to "Is 13,500 below the market?"."""
    state, _ = _play(ranged, ["I'll give you 13,000"])
    ruling = begin_turn(ranged, state, line, 2)
    assert ruling.offer is None and (ruling.kind, ruling.asks) == (HOLD, None)
    # Told where it stands, so that the answer is no guess of the model's...
    assert "$13,500, which the buyer names, is at the BOTTOM of the range of $13,500 to $14,200: it is not below it." in ruling.lines
    # ...and the character's own line answers as well.
    assert ruling.fallback == "What's comparable goes for $13,500 to $14,200. My price is $15,000."
    assert check_reply(ranged, ruling, ruling.fallback, complete=True) is None
    # Not in a question about the market, it is still something to ask about.
    state = finish_turn(ranged, state, ruling, ruling.fallback, []).state
    assert begin_turn(ranged, state, NAMED_IN_PASSING.replace("14,200", "13,500"), 3).asks == 13500


def test_a_figure_the_buyer_has_offered_already_is_not_asked_about(car):
    state, _ = _play(car, ["I'll give you 13,000", "the comps say 13,500 to 14,200"])
    assert (state.position, state.last_offer) == (14600, 13000)
    ruling = begin_turn(car, state, NAMED_IN_PASSING.replace("14,200", "13,000"), 3)
    assert (ruling.kind, ruling.why, ruling.named, ruling.asks) == (HOLD, "nothing_new", 13000, None)
    assert ruling.lines[0] == (
        "In the line below, the buyer says $13,000 again, the figure they have already offered, and gives you no new "
        "reason to move. $13,000 is $1,600 LOWER than your price of $14,600: it is less than you will take, so you do "
        "NOT accept it."
    )
    assert "Are you offering" not in ruling.fallback + ruling.text
    assert check_reply(car, ruling, ruling.fallback, complete=True) is None
    # A step back from it earns nothing either way.
    assert begin_turn(car, state, NAMED_IN_PASSING.replace("14,200", "12,800"), 3).asks is None
    # A better one would earn a step, so that one he asks about.
    better = begin_turn(car, state, NAMED_IN_PASSING.replace("14,200", "13,300"), 3)
    assert (better.why, better.asks) == (WHY_NAMED, 13300)


def test_a_figure_offered_before_is_asked_about_once_it_would_close_the_deal(car):
    # 14,600 earned one step, to 15,000. It is Ray's next figure now: a yes to it is a deal.
    state, _ = _play(car, ["I'll give you 14,600"])
    assert (state.position, state.last_offer) == (15000, 14600)
    ruling = begin_turn(car, state, NAMED_IN_PASSING.replace("14,200", "14,600"), 2)
    assert (ruling.kind, ruling.asks) == (HOLD, 14600)
    state = finish_turn(car, state, ruling, ruling.fallback, []).state
    assert begin_turn(car, state, "Yes.", 3).kind == ACCEPT


@pytest.mark.parametrize("line", [
    "So is your price above or below what similar Civics sell for?",
    "How does fifteen-five compare with other Civics like this?",
    "What are other dealers asking for one like this?",
    "Is that the top of the market or the bottom?",
    "Is that at the low end or the high end?",
    "And where does that put me against the market?",
    "Why should I pay more than the average?",
    "What do they usually go for?",
    "how does that compare with the market",
])
def test_a_question_about_the_market_is_answered_with_it(ranged, line):
    ruling = begin_turn(ranged, initial_state(ranged), line, 1)
    assert (ruling.kind, ruling.why) == (HOLD, "nothing_new")
    assert ruling.fallback == "What's comparable goes for $13,500 to $14,200. My price is $15,500."
    assert check_reply(ranged, ruling, ruling.fallback, complete=True) is None
    # A reply cut short that has given the range is finished with where Ray stands...
    given = "Good question. Comparable Civics go for $13,500 to $14,200."
    assert closing_words(ranged, ruling, given, cut=True) == "My price is $15,500. That is where I am."
    # ...and one that has not, with both.
    assert closing_words(ranged, ruling, "Good question.", cut=True) == ruling.fallback
    # Said again, it is said another way.
    state = finish_turn(ranged, initial_state(ranged), ruling, ruling.fallback, []).state
    assert begin_turn(ranged, state, line, 2).fallback == (
        "$13,500 to $14,200 is what comparable ones go for, and I'm at $15,500."
    )


@pytest.mark.parametrize("line", [
    "How long has it been on the market?",
    "Do you have any other Civics on the lot?",
    "What's your price range?",
    "What's the average mileage on these?",
    "Is there a market for the old wheels?",
    "Can I take it for a drive?",
])
def test_a_question_about_something_else_is_not(ranged, line):
    ruling = begin_turn(ranged, initial_state(ranged), line, 1)
    assert ruling.kind == HOLD and ruling.fallback == "My price is $15,500. That is where I am."


def test_the_market_line_can_be_the_characters_own(ranged):
    block = json.loads(json.dumps(RANGED))
    block["negotiation"]["lines"] = {"market": "Civics like it sell for {low} to {high}. I'm at {price}."}
    logic = parse_logic(block)
    assert lint_lines(logic) == []
    ruling = begin_turn(logic, initial_state(logic), "What do similar ones go for?", 1)
    assert ruling.fallback == "Civics like it sell for $13,500 to $14,200. I'm at $15,500."
    # Read back from every figure Ray may stand at: true above the range, and false within it.
    block["negotiation"]["lines"] = {"market": "Civics like it run {low} to {high}. I'm at {price}, above the market."}
    problems = lint_lines(parse_logic(block))
    assert len(problems) == 1 and problems[0].startswith("lines.market[0]") and "$14,200 above the range" in problems[0]


@pytest.mark.parametrize("lines, span, message", [
    ({"market": "They run {low} to {high}. I'm at {price}."}, False, "there is none (range)"),
    ({"market": "I'm at {price}."}, True, "must say {low} and {high}"),
    ({"market": "They run {low} to {high}."}, True, "must say {price}"),
    ({"market": "They run {low} to {high}. I'm at {price}, not {offer}."}, True, "may use only {low}, {high}, {price}"),
])
def test_the_market_line_is_checked_when_the_block_loads(lines, span, message):
    block = json.loads(json.dumps(RANGED if span else CAR))
    block["negotiation"]["lines"] = lines
    with pytest.raises(LogicError) as error:
        parse_logic(block)
    assert message in str(error.value)


def test_money_that_is_no_price_has_to_be_the_players_or_add_up(car):
    ruling = begin_turn(car, initial_state(car), "Hmm.", 1)
    assert check_reply(car, ruling, "I'm at $15,500. New ones go for $32,000 these days.") == (
        "the reply states $32,000, a figure the simulator did not give"
    )
    # So many times Ray's price is what so many of them cost.
    assert check_reply(car, ruling, "I'm at $15,500. Two of them at that price would be $31,000.") is None
    # What the buyer has said may be said back, then and later, and is no figure to be compared.
    said = begin_turn(car, initial_state(car), "I make $60,000 a year.", 1)
    assert (said.kind, said.offer, said.named) == (HOLD, None, None)
    assert "60,000" not in said.text
    reply = "At $60,000 a year this one's no stretch. I'm at $15,500."
    assert check_reply(car, said, reply) is None
    state = finish_turn(car, initial_state(car), said, said.fallback, []).state
    later = begin_turn(car, load_state(car, json.loads(json.dumps(state.to_dict()))), "Hmm.", 2)
    assert check_reply(car, later, reply) is None and "60,000" not in later.text


@pytest.mark.parametrize("line", [
    "Okay, at that price.",
    "Okay, I'd take it at that price.",
    "Okay, I'll sign for a year at that price.",
])
def test_a_yes_at_that_price_is_a_yes_to_it(car, line):
    state, _ = _play(car, ["I'll give you 13,000"])
    ruling = begin_turn(car, state, line, 2)
    assert (ruling.kind, ruling.asks_deal) == (HOLD, 15000)
    assert ruling.fallback == "So do we have a deal at $15,000?"
    state = finish_turn(car, state, ruling, ruling.fallback, []).state
    assert begin_turn(car, state, "Yes.", 3).kind == ACCEPT
    # In answer to the question, it is the deal itself.
    assert begin_turn(car, state, line, 3).kind == ACCEPT


@pytest.mark.parametrize("line", [
    "At that price?",
    "Okay, but at that price I want new tires.",
    "Not at that price.",
    "At that price I'd rather walk.",
    "Okay, at that price I'm paying more than the comps.",
])
def test_that_price_named_in_a_no_is_no_yes(car, line):
    state, _ = _play(car, ["I'll give you 13,000"])
    ruling = begin_turn(car, state, line, 2)
    assert ruling.kind != ACCEPT and ruling.asks_deal is None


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


#: Something other than what a field starts as, by its type.
_KEPT = {
    "bool": True, "int": 3, "str": "te", "Optional[float]": 1450.5, "Optional[str]": "te",
    "List[str]": ["te"], "List[float]": [1450.5], "List[Dict[str, Any]]": [{"turn": 1}],
    "Dict[str, int]": {"te": 2}, "Dict[str, List[int]]": {"asked": [1, 2]}, "Dict[str, Dict[str, int]]": {"te": {"verde": 1}},
    "Optional[Dict[str, Any]]": {"ending": "success"}, "Tuple[str, ...]": ("te", "zumo"),
    "Optional[Tuple[str, int]]": ("te", 2), "Tuple[Tuple[str, int], ...]": (("te", 2), ("zumo", 1)),
}


@pytest.mark.parametrize("name", [f.name for f in fields(LogicState)])
def test_every_field_of_a_state_is_there_again_when_it_is_loaded(name):
    # A field that is not written down is forgotten between two turns: the
    # next line is read as if the one before had not been said.
    kind = next(f.type for f in fields(LogicState) if f.name == name)
    state = LogicState(**{name: _KEPT[kind]})
    assert state != LogicState(), "the value has to be another than the field starts with"
    assert LogicState.from_dict(json.loads(json.dumps(state.to_dict()))) == state
