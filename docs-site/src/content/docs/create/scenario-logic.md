---
title: "Scenario rules"
description: "How a scenario states what its conversation turns on in a logic block, and how the engine enforces it in code: negotiations, staged conversations, verdicts, meters and bills."
sidebar:
  order: 2
---

A language model plays the character. It does not keep the score.

Left to itself, a model negotiating a car price will sooner or later take a
$9,000 offer for a generous one, split a difference nobody proposed, or agree
to a figure its character would never take. A friend who is supposed to push
back three times gives in after one firm sentence. A barista adds up a bill
and gets it wrong. Those are the moments a conversation stops being practice
and becomes a chat with a model.

So each scenario states what the conversation turns on in a `logic` block, and
the engine (`services/convsim-core/convsim_core/scenario_logic/`) enforces it
in code. Every scenario in the official packs and the sample pack has one,
except the scripted tutorial, and a test keeps it that way
(`services/convsim-core/tests/test_pack_scenario_logic.py`).

## How a turn goes

1. **Before the reply is written**, the engine reads the player's line: the
   figure offered, the moves made, what was ordered. It then *rules*: accept,
   hold, concede the next step; which stage the reply is played in; what the
   bill comes to. The ruling goes into the prompt in plain words, with the
   comparison already done ("$13,000 is $2,500 LOWER than your price of
   $15,500"), and with where the character's own figure stands: against every
   other figure on the table ("$14,600 is HIGHER than $13,000, and LOWER than
   $15,000 and $15,500"), against the range the two sides argue from ("It is
   ABOVE the range of $13,500 to $14,200: it is not within it"; at $14,200,
   that it is at the top of it), and against any other fact it happens to
   equal. The model is never the one comparing two figures.
2. **The model writes the reply** with the ruling in front of it. It never sees
   a private figure: the limit, the steps still to come and the last offer
   exist only in the engine.
3. **The reply is checked** against the ruling, sentence by sentence as it
   streams. A figure nobody gave, a figure put forward that is not the
   character's own, a figure put in the player's mouth that the player never
   said, a fact called by its name with a figure that is not its own, a
   false comparison, a figure put inside a range it is outside or at the
   wrong end of it, a deal the ruling did not grant, a
   "final offer" that is not the last one, a total the engine did not add up,
   or something granted that the stage holds back is never shown. What obeyed is kept, the model is asked once more when
   nothing did, and otherwise a line the scenario wrote for that ruling is
   used. A reply that left out a figure the ruling owes the player (the
   counter, the total) is finished with that line.
4. **The turn is committed**: the ledger follows what the character actually
   said, moves are recorded, stages advance, the meters the rules drive are
   set, and the ending is decided by the rules, never by the model's
   impression.

The player sees the public half while they play (the facts, the objectives
ticked off, the two figures on the table, the bill) and everything in the
debrief: the rules in plain words, each turn's ruling and why, and what was
there to be had.

A scenario's logic is one of two kinds. **A negotiation** is decided by a
figure. **A staged conversation** is decided by steps, and may keep a bill.

Try a block without a model:

```
python scripts/logic-play.py packs/official/everyday-negotiation/scenarios/used_car_negotiation.yaml \
  "I'll give you 13,000" "the comps say 13,500" "13,200 then"
```

With no lines it prints the rules in words. A move only the model can judge is
never found there; say that the model reports it by ending the line with `##`
and the move ids (`"No. I can't lend it this time. ## said_no"`). To see
whether the engine would let a reply through, give it after `=>`
(`"I'll give you 13,000 => Tell you what, 13,500 and it's yours."`).

## The block

```yaml
logic:
  summary: "One sentence on how the conversation is decided. It is shown on the brief, so it gives away nothing private."
  explain:            # the rules in plain words, shown in the debrief. May name private figures. Never sent to the model.
    - "Ray had three steps to give: $15,000, $14,600 and $14,200."
  npc_rules:          # standing instructions the character holds to every turn (prompt only)
    - "Offer nothing extra unless a ruling names it."
  facts: [...]        # the figures and fixed points both sides argue from
  moves: [...]        # the discrete things a player can do that count
  negotiation: {...}  # one figure being bargained over      (either this...)
  stages: [...]       # counted steps                        (...or this)
  show_stages: false  # show "Stage 2 of 4" while playing; default: only in the debrief
  success_requires: [...]   # the verdict: moves without which it is not a success
  fail_on: [...]            # moves that end it as a failure
  endings: {...}      # what each ending is called, and the character's last line for it
  meters: {...}       # state variables set from the record instead of by the model
  order: {...}        # a bill the engine keeps
  numbers: {...}      # for fixed amounts with no negotiation: which figures are checked
```

A key the engine does not read is an error, not a comment: a misspelt rule is
a rule that never applies. `packs validate` reports every block that could not
be enforced as written (`LOGIC_NOT_ENFORCEABLE`) and every line of the
scenario's own that would break its ruling (`LOGIC_LINE_BREAKS_RULING`).

### Facts

```yaml
facts:
  - {id: sticker, label: Sticker price, value: 15500, unit: usd}
  - {id: comps_low, label: Comparable listings from, value: 13500, unit: usd}
  - {id: floor, label: Ray's floor, value: 13800, unit: usd, visibility: private}
  - {id: window, label: Return window, value: 90 days}
```

`unit` is `usd`, `usd_per_month`, `usd_per_hour`, `eur`, `jpy`, `percent` or
`number`. Amounts are written the way the language writes them: `$13,800`,
`3,60 €`, `460円`. Who knows a fact is two switches:

| | on the brief | in the prompt |
|---|---|---|
| `visibility: public` (the default) | yes | yes |
| `visibility: private` | no | no: it stays in the engine, and the debrief shows it |
| `visibility: private`, `sayable: true` | no | yes: the character knows it and may say it |
| `visibility: public`, `sayable: false` | yes | no: the player's own figure (a budget, a walk-away point) |

### Moves

```yaml
moves:
  - id: cited_comps
    label: Cited comparable sales, with a figure   # past tense, no "you": the checklist and the debrief read it as written
    detect:
      phrases: [comps, comparable, "listed for", "selling for"]
      number: money
      both: true                             # the phrase and a figure: "comps" alone cites nothing
  - id: walk_away
    label: Brought up walking away
    detect: {phrases: ["walk away", "another dealer"], unless_negated: true}
  - id: asked_out
    label: Asked Jordan out
    detect:
      phrases: ["would you want to", "do you want to", "want to grab"]
      with: [coffee, dinner, "a drink"]      # the same sentence must also say one of these
  - id: asked_question
    label: Asked a question
    detect: {question: true}
  - id: ordered
    label: Ordered from the menu
    detect: {order: true}                    # made when an item with counts_as: ordered goes on the bill
  - id: held
    label: Held the boundary
    description: The player says no again, in any words, without giving in or offering a way round it.
    detect: {model: true}
    visibility: hidden                       # public (default): on the player's checklist; hidden: debrief only
```

How a move is found decides what it can do.

- **Code finds it**: known before the reply is written, so it can change this
  turn's ruling.
  - `phrases` match whole words, without regard to case or Latin accents
    ("cafe" finds "café"). Scripts written without spaces (kana, kanji) are
    matched as written.
  - `with` narrows phrases to a sentence that also says one of a second list.
  - `number` is a figure of a kind: `money`, `percent`, `money_or_percent`
    (an ask, however it is put) or `any`. With `both: true` the line needs a
    phrase and a figure.
  - `unless_negated` skips a phrase after "not"/"don't" in its clause: right
    for an announced intention ("walk away"), wrong for a phrase that is itself
    the act ("gracias"). `unless_asked` skips a phrase inside a question: "is
    the replacement the same model?" chooses nothing.
  - `question` is any sentence that asks: one that ends in a question mark, or
    in Japanese with か ("どこですか").
  - `order` is an item put on the bill (see [A bill](#a-bill)).
- **The model reports it** (`model: true`, with a `description` it judges by):
  known only once the reply is written, so it takes effect from the next
  reply. Use it for what words cannot pin down (held the line, apologised
  without excuses), and write the description as a test the latest line
  passes or fails.

A move may have both: code finds the common phrasings at once, the model
catches the rest a reply late.

Keep phrase lists to words that can only mean the move. "no" finds every "no".

`visibility: hidden` keeps a move off the player's checklist: a failing move
("gave in"), or one that only ends the visit ("paid or said goodbye").

## A negotiation

```yaml
negotiation:
  quantity: {label: price, unit: usd, scale: thousands}
  player_wants: lower          # lower | higher: which direction is better for the player
  player_party: the buyer      # how the ruling names the player to the character
  plausible: [5000, 30000]     # a number in this range is this figure; a mileage or a year is not
  opening: 15500               # the character's figure when the conversation starts
  ladder: [15000, 14600, 14200]  # the figures it concedes, in order, one per earned step
  concede_on: [offer, cited_comps, cash_today, walk_away]
  min_raise: 100               # how far an offer must improve on the last counted one to earn a step
  lowball: 12000               # an offer past this earns nothing and is called what it is
  final:
    value: 13900
    note: out the door, with four new tires
    concede_on: [cited_comps, cash_today, walk_away]   # what brings it out once the ladder is spent
    conditional: false         # true: the terms in `note` are what buy this figure (see below)
  limit: 13800                 # never crossed, never in a prompt; the ladder is checked against it
  target: 14000                # the player's stated goal, shown beside the two figures
  range: {low: comps_low, high: comps_high}   # the range both sides argue from: two facts
  round_to: 50
  lines: {...}                 # the character's own line for each ruling
  outcomes:                    # how a deal is judged by its figure, best first
    - {id: best, label: Ray's best price, text: "...", at_or_better: 13900}
    - {id: fair, label: A fair deal, text: "...", at_or_better: 14200}
    - {id: over, label: Over the market, text: "...", ending: failure}
  meters: {deal_progress: gap_closed, concession_level: conceded}
```

The rules, which every scenario's `explain` puts in its own words:

- **One step per player turn at most**, in the authored order, and nothing past
  the last offer.
- **A step is earned by something new**: a first serious offer; an offer that
  improves on the last counted one by `min_raise` or more; or a reason from
  `concede_on` that has not earned a step already. Each reason is good for one
  step. Repeating an offer, inching, or going back on one earns nothing.
- **A lowball earns nothing** that turn. A reason given with it is not used up.
- **The last offer** comes only once the ladder is spent, and only for a push
  listed in `final.concede_on`.
- **The character takes any offer at least as good for it as its next step**,
  at the player's figure. Offering more than the character would have settled
  for is the player's mistake to make; the debrief says what was left on the
  table.
- **A figure cited is not a figure offered.** "Comps are 13,500 to 14,200",
  "KBB says 13,800", "the one in Springfield is 13,650" and "I've seen these
  for 13,500" say a figure of something else: the market, another seller, what
  somebody paid. They are read as the reason they are, and never as a bid,
  whatever words stand next to them: "KBB says 14,200 is fair", "14,200 cash
  is what my neighbor paid" and "I'd pay 14,200 at Carvana" offer nothing. A
  player who is being paid says their figure of their own work ("the extra
  pages come to 1,500"), so for them only the market's own words ("other
  freelancers bill 2,500") make a figure somebody else's.
- **A rate is not the sum.** "I charge 500 a page" and "my rate is 250 an
  hour" ask for nothing: read as the fee, either would be taken at once by a
  character ready to pay more. "Three pages at 500 each is 1,500" asks for
  1,500. The negotiation's own period is no rate: a rent of "1,520 a month"
  is the rent.
- **A change is an offer of the figure it comes to, and its direction says
  whose figure moves.** "Knock 500 off" and "could you come down another
  300?" ask the character to move, and are read against its figure on the
  table. "I can go 500 more" and "I'll add 300" are the player's own move,
  read against the offer they last made: with the seller at 14,600 and
  13,000 offered, "I could go another 200" is 13,200 and never 14,400, which
  the seller would take on the spot. With no offer of the player's to move,
  such a line names no figure. "8 percent" is read against `percent_of`. The
  arithmetic is the engine's, never the model's. Where the words leave open
  whose figure moves ("Another 300.", from a buyer with an offer of their
  own on the table), the character asks. A change told of is not one asked
  for: "the other dealer took 800 off", "500 off isn't enough", "it's 500
  over my budget" and "it needs another 400 in tires" offer nothing.
- **A question asked to turn a figure down offers nothing.** "Why would I pay
  14,200?", "you think I'd pay 14,200?" and "who would pay 14,200 for this?"
  use the words of an offer to refuse one. "Would you take 14,200?", "could
  I do 14,200?" and "how about 14,200?" put it forward.
- **An offer told of is not an offer made.** "I told my wife I'd pay 14,200",
  "I was going to offer 14,200" and "I was thinking 14,200 before I saw the
  tires" bring a figure up, and the character asks about it. "I was thinking
  14,200" and "like I said, 14,200" make the offer.
- **Only a figure plainly offered is an offer.** A line offers a figure when
  it says so in the player's own words of offer ("I'll give you", "would you
  take", "works for me", "I'd sign today at"), or says the figure and little
  else ("14,200.", "Okay, 14,200 then", "14,200 and you fix the chip", "given
  the comps, 13,800"). A figure that only comes up ("this car is 13,800 all
  day", "I saw your competitor's ad, 14,200", "I'd pay 14,200 if it had lower
  miles") is not acted on: it closes no deal, earns no step, and is not held
  against the player as an offer made. When nothing else in the line moves
  the character, it holds and asks ("Are you offering $14,200?"), and the
  engine adds the question to a reply that leaves it out. A yes to that
  question makes the figure the player's offer, to be ruled on like any
  other; a yes with a condition on it, or a turn later, does not. The price
  of guessing wrong runs one way: a question costs the player a line, and a
  deal nobody made ends the conversation.
- **The character's own figure is taken on words that agree.** "Okay, 14,600
  then", "14,600 works" and "deal" take it. "14,600 out the door?" and "so
  14,600 is the price" ask what it is, with or without the question mark
  that speech does not have, and take nothing.
- **A figure worse for the player than the one on the table** ("I'll pay
  16,000" against an asking price of 15,500) is a slip, not a deal: the
  character says its figure again.
- **Nobody is given more than they asked for.** A step stops at the figure the
  player last asked for when that is short of the next authored one.
- **The character says it can go no further only when that is true.** "That's
  my final number", "my last offer", "I can't go below that", "I'm unable to
  go any lower" and "the lowest I'll go" are said of the last offer, or of
  the last step when there is no
  last offer, and of nothing before it. Said two steps earlier, the sentence
  is cut from the reply: a player who believed it would stop pushing, and one
  who did not would learn that "final" means nothing here. A hold that names
  its condition is true whenever it is said, and passes ("I can't go lower
  without a reason", "not for that"); "I can't go lower without losing money
  on it" names no condition the player could meet, and is cut like the rest.
  "Best" passes too: "my best price" is what a seller says of every price.
- **Where a figure stands against the range is the engine's to say.** With
  `range` naming two facts (what comparable cars sell from, and up to), every
  ruling tells the character where its figure stands: above the range, below
  it, within it, at its top. A reply that puts a figure anywhere else is cut
  at that sentence: "still within the range of what comparable Civics sell
  for", said of $14,600 against comparables that top out at $14,200, and
  "still above the comps", said of $14,200. The ends of the range are held
  to it as well: "that's the market floor", said of $14,200 when that is the
  most comparable cars sell for, is cut, and "the top of the market" passes.
  The player's figure and the opening one are held to it too. The range is known by its name in the
  sentence ("the range", "the market", "the comps", "what comparable Civics
  sell for"). "My range" and "your range" are somebody's own and are left
  alone, and so is a claim that is denied, asked, or hung on an "if".
- **The character does not put a figure in the player's mouth.** "You
  offered", "you're asking", "I see you're willing to drop to" and "your
  offer of" may be said only of a figure the player put forward: offered, or
  brought up and agreed to. "I see you're willing to drop to $1,500", said to
  a freelancer who asked for $2,100 while the client moved to $1,500, is cut
  from the reply. "You said" and "you mentioned" may be said of any figure
  the player said, and every one of them stays on the table to be talked
  about: "you said your budget was $12,500", two turns on. A question ("are
  you offering $13,700?") and a condition ("if you're willing to do it for
  $1,500") claim nothing, and pass.
- **A fact keeps its name.** A fact whose label is a name ("Current rent",
  "List price") is held to its figure when the reply calls it by that name:
  "our current rent of $1,575", where the current rent is $1,450 and $1,575
  is what is proposed, is cut.
- **What a contract says may be said as that.** A fact whose label names a
  document (a contract, an agreement, an invoice) and that lies past
  anything the character will ever offer is no offer when it is given as
  what the document says: "the contract clearly defined five pages at
  $4,800", "we're already paying $4,800". Put forward ("fine, $4,800", "I'll
  sign a new contract for $4,800"), it is refused like any figure that is
  not the character's own.
- **A count is not a sum.** "$1,500 for three more is fair", of three pages,
  states no difference of $3: a bare number under 100, smaller than
  `min_raise`, is left alone when it only describes. Said as the
  character's own move ("I'll add three more"), it is refused like any move
  the ruling did not make.
- **Nothing reopens a deal.** The conversation ends on it, with the outcome its
  figure earns.

`concede_on`, on the ladder and on the last offer, takes `offer` and the ids of
moves **code can find**. A move only the model can judge cannot earn a step: it
would arrive a reply late.

`final.conditional: true` is for a last offer that is a different deal, not a
lower number: "$1,540 a month on an 18-month lease". Without it the character
would accept $1,550 on the ordinary lease because it beats a figure it holds in
reserve. With it, that figure is not taken until the offer has been made, terms
and all, and `lines.choice` states both standing offers (`{price}{note}` and
`{plain}`, the figure that holds without the terms).

`range` takes the ids of two facts, `low` and `high`: figures in the
negotiation's unit that the character may say, the low one below the high. A
negotiation argued from one benchmark and no range (a contract fee, an hourly
rate) leaves it out, and no sentence about a range is then checked.

`scale` says how short spoken figures are read. Under `thousands`, "thirteen
five" is 13,500 and "14" in an offer is 14,000; under `hundreds`, "fifteen
forty" is 1,540. Use `none` for fees. `quantity.percent_of` is the amount a
percentage is counted from: with it, "7 percent" is read as the figure that
much above it, by the engine's arithmetic and not the model's.

`opening: 0` is a character who has offered nothing yet (a client who expects
the extra work for free); `lines.nothing` is what it says until it has.

`meters` hands state variables to the engine. `gap_closed` is how much of the
distance between the two sides has gone since the first serious offer (100 on a
deal, never above 95 before one). `conceded` is how far down its ladder the
character has come. A variable listed here is set from the ledger and the
model is not asked for it. **A negotiation never succeeds on a meter**: a
`success` ending condition in the scenario does not fire, only a deal does.
Failure conditions on model-driven variables (a seller who has had enough of
being insulted) still do.

### The character's own lines

```yaml
lines:
  hold: ["I hear you, but I'm at {price}.", "{price} is where I am."]
  lowball: "{offer}? I can't take that seriously. I'm at {price}."
  counter: ["Tell you what. I can do {price}, out the door."]
  final: "Here's the best I've got: {price}{note}. That's my last offer."
  hold_final: "I meant it. {price} is my last offer."
  accept: "{price}. You've got yourself a deal."
```

These are what the player hears when the model's reply could not be used, and
what finishes a reply that left the figure out. Write them in the character's
voice; give `hold` and `counter` two or three wordings, because they recur and
the engine rotates through them. Every line must contain `{price}`. `{offer}`
is the player's figure, `{label}` the quantity, `{note}` the final offer's note
with its leading comma. Each line is read back by the same check the model's
replies get: a `hold` line that says "and it's yours" is refused at validation,
and so is a `hold`, `lowball` or `counter` line that says "that's my final
offer" while the character has more to give. Those words belong in `final` and
`hold_final`. A line that puts its figure on the wrong side of the `range` is
refused the same way.

## A staged conversation

```yaml
stages:
  - id: policy
    label: Store policy
    instruction: State the 90-day return window. Be kind and do not bend it.
    advance_on: [cited_warranty]
    withhold: [refund, replacement, "store credit"]
    line:
      - "I'm sorry, the return window on this one was 90 days."
      - "I wish I could, but it's past the 90 days."
  - id: verify
    label: Checking the order
    instruction: The warranty changes things. Ask for the order number.
    advance_on: [gave_order]
    counts_earlier: true
    withhold: [refund]
    line: "Let me look that up. What's the order number?"
  - id: resolve
    label: Resolution
    instruction: Offer a replacement under the manufacturer's warranty.
    advance_on: [any_reply]
    ends: success
```

- **The opening line plays the first stage.** Write the first stage as what the
  character is doing when the player first speaks.
- **A stage is completed by a line the player says after the character has
  played it**: one of its `advance_on` moves, or any line at all for
  `any_reply`. With `any_reply` the stage lasts one reply of the character, or
  `after_replies` of them: an interview question and its follow-up are one
  stage with `after_replies: 2`.
- **`follow_up` replaces `instruction` from the stage's second reply**: "ask
  the question", then "probe the answer". The opening line counts as the first
  stage's first reply.
- **When code finds the move, the reply to that line is already played from the
  next stage.** The ruling says: "the player cited the warranty. The
  conversation moves on to stage 2 of 3." When only the model can judge the
  move, the stage is completed once that reply is written, and the *next* reply
  is played from the next stage. Write the instruction of such a stage for both
  cases: "If the player's last line was a clear no in words of its own, accept
  it and say so. Otherwise ask once more, lighter."
- **A line completes one stage and no more.** The exception is a checklist
  stage (`counts_earlier: true`), which is skipped when it is reached if its
  move was already made.
- **A line that only asks to hear it again is not a reply.** "Sorry, could you
  repeat the question?", "¿Puede repetirlo más despacio?", "もう一度お願いします"
  and a bare "Pardon?" complete no stage, use up none of a stage's
  `after_replies`, and no move the model judges is taken from them. The ruling
  tells the character to say its last line again in plainer words, and the
  debrief marks the turn as not counted. The line is read strictly: around the
  request it may hold only an apology, a please, a name and what is to be said
  again ("the question", "the price"), so "I had to repeat the migration
  twice" is an answer. A move code finds in the line still counts ("¿puede
  repetir cuánto es?" asks for the bill). A negotiation needs no such rule: a
  line with no offer in it moves no figure.
- **Completing the last stage ends the conversation** the way its `ends` says.
  The usual last stage is the resolution with `advance_on: [any_reply]`: the
  character resolves, the player answers, and the reply to that answer is the
  closing line. A staged conversation whose last stage `ends: success` never
  succeeds on a meter.
- `needs` gates a stage on moves made on any turn so far: asking counts only
  once it has been earned. `unmet` is what the character does when the player
  makes the `advance_on` move too early, and `unmet_line` its own line for that
  moment. With `any_reply`, the stage is replayed until the needs are met.

  ```yaml
  - id: getting_to_know
    advance_on: [asked_out]
    needs: [{move: curious, at_least: 2}]
    unmet: Say, kindly, that you would like to talk a little more first.
    unmet_line: "Ha, maybe. Let me finish this coffee first. What are you working on?"
  ```
- `withhold` is what the character does not grant while the stage lasts, as
  phrases. Every reply is checked. Saying the word is not granting it: a
  question ("are you after a refund?"), a refusal ("I can't offer a refund"), a
  condition ("once I see the receipt") and the player's request said back all
  pass. Anything else that says it is replaced by the stage's `line`, which is
  therefore required, must play the stage, and must not grant what it
  withholds.

Stages are the character's pattern, and by default the player finds it out:
they are shown in the debrief, with what completed each. Set `show_stages:
true` where knowing the step helps more than it spoils (an interview's
questions, an order at a counter).

`stages` and `negotiation` cannot be combined: each turn has one ruling.

## The verdict

```yaml
success_requires: [asked_out, {move: gave_example, at_least: 2}]
fail_on: [gave_in, {move: pushed, at_least: 2}]
endings:
  success:
    label: The no landed
    text: You said no three times, clearly, and Ryan heard it.
    line: ["All right. I hear you. I'll sort it out myself."]
  failure:
    label: It did not land
    text: The conversation ended without a no that held.
    line: ["Great, I knew I could count on you. See you Saturday."]
```

**`success_requires` is the verdict of a staged conversation.** Completing the
last stage ends it, as a success only if every required move was made, as
often as asked. What is still missing is named in the debrief ("Missing:
Named where they would start behind"). On a scenario without stages it holds
back a `success` ending condition while a required move is missing ("you
cannot succeed at asking someone out without asking"). It is an error on a
negotiation, where the figure decides.

**`fail_on` ends the conversation in failure** the turn a move is made, or the
turn it has been made `at_least` times. When code finds the move, the reply to
that line is written as the last line. **An ask that was granted is not held
against the player**: a move that has completed a stage no longer counts toward
`fail_on`, so a yes on the second invitation is not undone by mentioning coffee
a third time.

**`endings` names each ending** for the result card and the debrief, and gives
the character's own last line for it. A negotiation names its own in
`outcomes`.

### A verdict that waits for the last line

A move only the model can judge is known once the reply to it is written. So
when the player's line completes the last stage and the verdict still turns on
such a move (a required one not yet made, or a failing one a single report
short of its count), the engine does not decide yet:

1. The ruling asks for a short reply to the player's line, and says that the
   closing words are already written and follow it: the reply is not to say how
   it ends or what happens next, even if the player asks.
2. The model writes it, and reports the moves in the line it just answered.
3. The engine decides, and adds the scenario's own last line for that ending
   (`endings.<ending>.line`) to the reply. No extra model call is made.

A move made in the player's very last line therefore still counts, and the
closing words always match the result. This needs a `line` on both endings;
without them the verdict is decided before the reply, from what is known then.
The same last line is added when the model reports a failing move in the
middle of a conversation.

The reply before the last line may not say what the last line says. A sentence
that shares four words in a row with any wording of either ending's line, or
that says nothing the line does not ("¡Hasta luego!" before "¡Gracias a ti!
¡Hasta luego!"), is dropped with everything after it, as a sentence that breaks
any other ruling is. With nothing left, the scenario's line is the whole reply.
So write each last line to stand alone: it may follow a short reaction, or
nothing.

## Meters

```yaml
meters:
  resolution_progress: stage_progress          # share of the stages completed
  case_strength: requirements_met              # share of success_requires done
  sam_interest: {stages: [breaking_the_ice]}   # share of the named stages completed
  boundary_clarity: {move: said_no, of: 3}     # a move made 1 of 3 times is 33
  repair_count: {count: repaired}              # a plain tally
```

A variable listed here is set from the engine's record, and the model is not
asked for it. Say so in its `description` ("Counted by the simulator from the
player's own words"). Keep at least one variable the model plays: the engine
decides *what* happens, the model still decides *how it feels*.

## A bill

```yaml
order:
  unit: eur
  items:
    - id: cafe_con_leche
      label: café con leche
      price: 1.80
      phrases: [café con leche, cafés con leche]
      counts_as: ordered                       # a move declared with detect: {order: true}
  frames: [quisiera, me pone, voy a tomar]     # words that make a sentence an order
  asking: []                                   # words that make it a question about an item, beyond the built-in ones
  bill_on: asked_bill                          # the move that asks for the total
  lines:
    bill: ["Son {total}, por favor.", "En total son {total}."]
```

The character takes the order in its own words. Which items are on the bill,
and what it comes to, are code's.

- **A sentence orders the items it names** when it says how many ("un
  cortado", "two croissants", "おにぎりを二つ"), uses one of `frames`, or says
  little else ("Vale, el cruasán entonces, por favor.", "じゃあ、肉まんで").
- **A question orders only with a quantity and a frame** ("¿me pone un
  café?"). A frame that is itself a question ("もらえますか") needs no quantity:
  Japanese has no article to give one.
- **Asking about an item orders nothing** ("how much is", "¿tienen...?",
  "どこですか"), and neither does turning it down ("no quiero el cruasán",
  "おにぎりはいりません") or asking for something to be done with it
  ("お弁当を温めてください").
- **A plain yes to the one item the character just offered orders it**
  ("¿Te pongo un cruasán?" "Sí, por favor.").
- **The reply to `bill_on` must state the total the engine added up.** Every
  price the character says must be an item's or that total, however the figure
  is written ("460円", "４６０円", "四百六十円").
- The longest name wins where two overlap: "café con leche" is not also a
  "café".

The bill is on the conversation screen as it grows and in the debrief.

## Fixed amounts

```yaml
numbers:
  unit: usd
  strict_money: true     # check every amount written as money
  percent: true          # and every percentage
  check: [50, 500]       # or: check bare figures in this range
  fallback: "Let me stick to what I know for certain here."
```

For a scenario with amounts and no negotiation. A checked figure in the
character's reply must be a sayable fact or one the player has said; anything
else is cut. A negotiation implies its own check from `plausible`, and a bill
from its menu.

## What the player is shown

The engine's record reaches the app in two shapes, both built in
`scenario_logic/views.py`:

- `public_view` rides with the session, each turn's reply and the socket's
  state event (`logic`): the summary, the public facts, the objectives with how
  often each has been done and is needed, the two figures on the table, the
  bill, the stage when `show_stages` is on, and the outcome once there is one.
  It never carries a private figure or a hidden move.
- `report` rides with the debrief (`logic`): the rules in words, every fact,
  every move and the turns it was made on, each stage and what completed it,
  each turn's ruling, what was still missing, and the outcome.

The app draws them in three places, and works nothing out itself: every figure
arrives formatted and every label is the scenario's own.

| Where | Heading | What it shows |
|---|---|---|
| The brief | **How this is decided** | `summary`, the opening figure and the target, the public facts, the stages when shown, the menu, and the public moves as an unticked list |
| Beside the conversation (above the transcript in a narrow window) | **What decides this** | The two figures on the table (or the agreed one), the bill, the stage being played, each public move ticked as it is found, and the outcome once there is one |
| The debrief | **How this was decided** | The whole `report`, with every private figure marked *kept back until now* and every hidden move marked *not shown while you talked* |

So what you write in `summary`, in each fact's and move's `label`, in each
stage's `label` and in each outcome's `label` and `text` is read by the player
word for word. Write them as you would say them to the player: a move's label
reads as something done ("Cited comparable sales, with a figure"), and the
summary says how the conversation is decided without giving away a figure the
scenario keeps back.

## What the engine does not do

- It does not judge tone. Warmth, respect and trust stay model-driven
  variables.
- It does not check extras ("free floor mats"). Put a standing rule in
  `npc_rules` and name the only extras in `final.note`.
- It cannot withdraw a sentence the player has already been shown. When a later
  sentence of a streamed reply breaks the ruling, the reply is cut there and
  the scenario's own line finishes it.
- A move only the model can judge takes effect a reply late, and is only as
  good as the model's report. Give it phrases as well wherever words can pin it
  down.
- It reads figures written as digits in any language, English number words,
  euro amounts with a decimal comma, and yen in digits or kanji. Number words
  in other languages are not read: a negotiation in another language needs its
  amounts written as digits.
- A bill has no way to take an item off again. The player can say so, and the
  character can answer, but the total stands.

## Writing for it

- **Take every private number out of the prose.** A floor in `goals.hidden`,
  an NPC `hidden_agenda` or an event instruction is a floor in the prompt. The
  ladder, the limit and the last offer belong in `logic` and nowhere else; a
  test reads every shipped scenario for this.
- **Let the ruling decide.** An event that says "name your next counter" or a
  speaking style that says "always answer a number with a counter" contradicts
  the ruling on the turns it holds. Events set the tone and leave the rest:
  "Be visibly cooler. What you ask, concede or decide is in the RULING."
- **Describe every variable**, and say which ones the simulator sets.
- **Write `explain` for the player who just lost.** It is the debrief's answer
  to "why didn't he move?".
- **Write the last lines.** `endings.<ending>.line` is what the player hears
  when the conversation is decided on their final line.
- **Do not have the character ask for the question its last line answers.** A
  last stage that ends on "any questions about what happens next?" invites
  exactly that question, and the reply before the last line then has nothing
  of its own to say. Have it ask whether there is anything to add.
- **React to the answer just given, not to the best one so far.** "Acknowledge
  the last answer by one concrete detail" sends a small model back two turns
  for a detail when the answer in front of it has none. Say what to do in that
  case: "name a detail from it if it has one; if it was general, say so".
- **Play it.** `scripts/logic-play.py` runs a block against lines you type and
  prints each ruling, the stage, and the line the engine would say.
- **Keep an event within the rules' reach.** An event waits for a state, and
  the rules decide which states the conversation is ever left in. If `fail_on`
  ends it the second time the player backs down, an event waiting for the
  third never speaks.
- **Keep the rules' part of the prompt small.** The rules, where things stand
  and the ruling ride outside the prompt's budget up to 1,024 estimated tokens
  (characters / 4) a turn. Past that they count against it, and the transcript
  window is what gives way. A move the model judges is where the words go:
  say once what counts and what does not.
- **Leave difficulty out of it.** A level changes the character's manner, never
  a ladder or a stage. The rules are the same at every level.

`services/convsim-core/tests/test_pack_scenario_logic.py` and
`tests/test_shipped_scenario_content.py` hold every scenario in the official
and sample packs to this: they read the files that ship and play each block
with no model.
