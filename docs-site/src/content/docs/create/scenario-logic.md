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
except the scripted tutorial and the scenarios played for score, and a test
keeps it that way (`services/convsim-core/tests/test_pack_scenario_logic.py`).

A `mode: flyting` scenario takes no `logic` block, and the validator refuses one
(`LOGIC_NOT_ENFORCEABLE`), because nothing would read it. Its scoring is its
logic: code gates every line, checks each claimed hit against the player's own
words, does the arithmetic, keeps the clocks and decides who has won. The rules
are shown on the brief and the debrief, written from the values they are played
by. See [Flyting](/play/flyting/).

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
   equal. A price the player only mentions is placed as well ("$13,900, which
   the buyer names, is within the range of $13,500 to $14,200"). The model is
   never the one comparing two figures.
2. **The model writes the reply** with the ruling in front of it. It never sees
   a private figure: the limit, the steps still to come and the last offer
   exist only in the engine.
3. **The reply is checked** against the ruling, sentence by sentence as it
   streams. A figure nobody gave, a figure put forward that is not the
   character's own, a figure put in the player's mouth that the player never
   said, a fact called by its name with a figure that is not its own, a
   false comparison, a figure put inside a range it is outside, outside one it
   is in or at the wrong end of it, a deal the ruling did not grant, an
   agreement spoken of that nobody made, a refusal
   of the figure the ruling has the character offer or accept, a
   "final offer" that is not the last one, a price that has just moved and is
   said not to have, a total the engine did not add up, a count that is not
   the bill's, or something granted that the stage holds back is never shown.
   What obeyed
   is kept, and four slips that a few words mend are mended: a limit the
   character has not reached is said of "right now", a price it has just come
   to is offered, a figure under another fact's name loses the wrong word, and
   "just what we agreed on" is taken off a figure nobody agreed on. The model
   is asked once more when nothing obeyed, and otherwise a
   line the scenario wrote for that ruling is used. A reply that left out
   what the ruling owes the player (the counter, the total, a question about
   an order that is not clear) is finished with that line.
4. **The turn is committed**: the ledger follows what the character actually
   said, moves are recorded, stages advance, the meters the rules drive are
   set, and the ending is decided by the rules, never by the model's
   impression.

No turn goes without its ruling. A line the engine cannot get through is ruled
on as one that says nothing: the character holds, and the bill stays as it is.
A reply that cannot be checked is not shown, and the scenario's own line is said
in its place.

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
`3,60 €`, `460円`. A fact's label is also how a line that cites it is
recognised: with "The signed contract, for five pages" at 4,800, "it's 4,800
for five pages" says what was agreed and offers nothing. Who knows a fact is
two switches:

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
      cited_price: true                      # "a dealer across town has one for 13,900", in any words
      phrases: [comps, comparable, kbb]      # a figure said along with one of these counts too
  - id: walk_away
    label: Brought up walking away
    detect:
      phrases: ["walk(|ing) away", "(go|went) ... (another|other) dealer", "(no|not in a) (hurry|rush)"]
      unless_negated: true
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
    ("cafe" finds "café"), and a word that Britain spells another way is found
    in both ("new tires" finds "new tyres"). Scripts written without spaces
    (kana, kanji) are matched as written. One phrase can stand for many:
    - `(buy|sign) it (today|right now)`: one choice of each bracket is said.
    - `sign (it|) today`, `walk(|ing) away`: an empty choice makes the words,
      or an ending, optional. A bracket cannot hold another.
    - `<number> hours`: any number, in digits or in English words ("20 hours",
      "two or three hours").
    - `not ... for free`: up to four words in between, in the same clause
      ("I'm not doing three pages for free").
  - `with` narrows phrases to a sentence that also says one of a second list.
  - `number` is a figure of a kind: `money`, `percent`, `money_or_percent`
    (an ask, however it is put) or `any`. With `both: true` the line needs a
    phrase and a figure. In a negotiation that has to be a figure the thing
    could cost, and not the character's own said back: "your ad has it listed
    at 15,500" cites nothing.
  - `cited_price: true`, in a negotiation, finds a price the line gives as
    somebody else's, in whatever words: "a dealer across town has one for
    13,900", "14,200 is what my neighbor paid". It counts only where it argues
    for the player, which is where it is better for them than the character's
    own figure at that point. What others sell for at 16,500 is no reason to
    come down from 15,500: the ruling tells the character so, and nothing is
    conceded. The player's own offer cites nothing, and neither does the
    character's figure said back. With `phrases`, a figure said along with one
    of them counts as well. The same goes for every other move that earns a
    step: "the place across the street is asking 1,700", to a landlord at
    1,624, is somewhere else to go and no reason to come down, whatever
    phrase finds it. "I'd move before I pay 1,700" is one.
  - `unless_negated` skips a phrase after "not"/"don't" in its clause: right
    for an announced intention ("walk away"), wrong for a phrase that is itself
    the act ("gracias"). `unless_asked` skips a phrase inside a question: "is
    the replacement the same model?" chooses nothing. `unless_asked: facts`
    skips it only in a question about how things are ("does the other dealer
    have one?"), and keeps it in one that puts something forward ("what if I
    went to the other dealer?"). A "no" with a comma
    after it answers a question and denies nothing ("No, I have the
    receipt"), and a denial ends with its clause: "I don't have the box, I
    have the receipt" has the receipt. A new clause with a subject of its
    own ends it too, comma or none: "If you can't do better I'll walk
    away" and "I can't do that so I'm leaving" bring up walking away.
    A clause the denial is about stays under it: "I don't think I'll walk
    away", "I never said I'd leave", "it's not like I'm going elsewhere".
    Give the guard to every move that earns something and can be said
    in the negative: without it, "I can't pay cash today" is an offer of
    cash.
  - `unless_followed: true` keeps a phrase to the last words of the line:
    "never mind." withdraws a request, "never mind the title, it's the pay
    I care about" presses it. Right for a phrase that ends something only
    when nothing comes after it. It cannot be used with `with`.
  - `unless_others: true` leaves out a phrase the line says of somebody else:
    "my brother signed for three years" signs nothing, and neither has the
    player paid when "the guy in front of me paid cash". Right for a move that
    has to be the player's own act.
  - `without` lists words that call a phrase off when they are in its
    clause: "receipt" `without: [lost, can't find]` is proof of purchase in
    "I have the receipt here" and not in "I lost the receipt". "I lost the
    box, but I have the receipt" still counts: the words are in another
    clause. So does "I haven't lost the receipt", where the word is itself
    denied.
  - `yes_to` lists what the character asks where a yes is the move as well.
    With `yes_to: [la cuenta]`, "sí, por favor" to "¿Te traigo la cuenta?"
    asks for the bill. Only the last question of the character's line counts,
    and not one that gives a choice ("¿Algo más, o te traigo la cuenta?").
    "Sí, pero todavía no" is no such yes, and neither is a line that orders
    something.
  - `no_to` lists what the character asks where a plain no is the move as
    well. With `no_to: [ほかに]`, "いいえ。" to "ほかにございますか？" asks for the
    bill: there is nothing more to order. Only a no that says nothing besides
    counts ("No, thanks.", "No, that's all."), and not "No, but my refund is
    late." A question can be in both lists where people put it either way
    round ("ほかにはよろしいですか？"): a yes is then the move, a bare no is not,
    and "大丈夫です" is.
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

Keep phrase lists to words that can only mean the move. "no" finds every "no",
and "lawyer" finds "my lawyer friend recommended this blender": a threat is
"to my lawyer", "get a lawyer", "sue you". When a move ends the conversation
(a `fail_on`), a false find costs the player the whole conversation and a
missed one costs nothing a later line cannot make up, so write those lists
to miss rather than to catch: let `model: true` catch what they leave. Read
the list against small talk too, which is full of a reason's words: "can I
take it for a drive today?" offers no cash today, and "I'd like to stay
another year" is no longer lease where the lease runs for one.

`visibility: hidden` keeps a move off the player's checklist: a failing move
("gave in"), or one that only ends the visit ("paid or said goodbye").

## A negotiation

```yaml
negotiation:
  quantity: {label: price, unit: usd, scale: thousands}   # also: percent_of, on_top_of (see below)
  player_wants: lower          # lower | higher: which direction is better for the player
  player_party: the buyer      # how the ruling names the player to the character
  stance: You are the client...  # its own side of it, repeated every turn (see below)
  subject: [car, Civic, Honda] # what the deal is for: "I'll take the car at that price" is a yes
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

**`stance` is the character's own side of it**, said to the character in a
sentence or two: "You are the client. You want three extra pages, and the
developer is the one who would build them." It is repeated with the character's
figure every turn. A seller seldom needs it. A character that *pays* does: a
small model asked "What do you need?" answers as the one who does the work ("No
problem, I'll get those built"). Say what each thing it wants is *for* as well,
so that it has an answer its opening line has not given already. Name no figure
in it that the character keeps back.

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
- **A figure cited is not a figure offered.** "Comps are 13,500 to 14,200", "KBB
  says 13,800", "the one in Springfield is 13,650" and "I've seen these for
  13,500" say a figure of something else: the market, another seller, what
  somebody paid. They are read as the reason they are, and never as a bid,
  whatever words stand next to them: "KBB says 14,200 is fair", "14,200 cash is
  what my neighbor paid" and "I'd pay 14,200 at Carvana" offer nothing. "I could
  get another one at 14,000" is a comparable too, and "I'd take another year at
  1,560" is the player's own offer. A player who is being paid says their figure
  of their own work ("the extra pages come to 1,500"), so for them only the
  market's own words ("other freelancers bill 2,500") make a figure somebody
  else's. A price that is only dreaded is neither: "my wife would kill me if I
  paid 15,000" offers nothing, and says nothing of what the car is worth.
- **A rate is not the sum.** "I charge 500 a page" and "my rate is 250 an
  hour" ask for nothing: read as the fee, either would be taken at once by a
  character ready to pay more. "Three pages at 500 each is 1,500" asks for
  1,500. The negotiation's own period is no rate: a rent of "1,520 a month"
  is the rent.
- **A part of the price is not the price.** "I could put 14,000 down today",
  "500 up front and the rest on delivery", "I can do a 2,000 deposit" and
  "can you pay 400 of it now?" name a payment, not the figure being
  bargained over. Nor is a figure the line takes back as it says it: "my
  budget is 15,000 but I'd like to stay well under that" offers no 15,000.
  "My budget is 13,000" does.
- **A figure is read as it was said.** "13 and a half", "13-5", "13 500",
  "13k5", "fourteen five hundred", "13 thousand 9 hundred" and "15 hundred
  and 60" are each one figure, in a scenario whose figures run that high.
  The hundreds can go unsaid: "fourteen thousand two" is 14,200.
  "I have 2 kids and 13,000 to spend" is 13,000 and not 2. A string of
  digits too long to be a price is no figure at all.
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
- **A total is an ask for what it adds.** Where the scenario says what its
  figure comes on top of (`quantity.on_top_of`), "6,300 for all eight pages",
  "that brings the total to 6,300" and "so we'd go from 4,800 to 6,300", on a
  $4,800 contract, are each 1,500 for the new work, and the character asks:
  "Are you asking for $1,500?" With $1,500 on the table, "6,300 in all, deal"
  is asked about in the same way. "6,300 on top of the contract" is 6,300.
- **A question asked to turn a figure down offers nothing.** "Why would I pay
  14,200?", "you think I'd pay 14,200?" and "who would pay 14,200 for this?"
  use the words of an offer to refuse one. "Would you take 14,200?", "could
  I do 14,200?" and "how about 14,200?" put it forward.
- **An offer told of is not an offer made.** "I told my wife I'd pay 14,200",
  "I was going to offer 14,200" and "I was thinking 14,200 before I saw the
  tires" bring a figure up, and the character asks about it. "I was thinking
  14,200" and "like I said, 14,200" make the offer.
- **Only a figure plainly offered is an offer.** A line offers a figure when it
  says so in the player's own words of offer ("I'll give you", "would you take",
  "works for me", "I'd sign today at"), or says the figure and little else
  ("14,200.", "Okay, 14,200 then", "14,200 and you fix the chip", "given the
  comps, 13,800"). A figure that only comes up ("this car is 13,800 all day", "I
  saw your competitor's ad, 14,200", "I'd pay 14,200 if it had lower miles") is
  not acted on: it closes no deal, earns no step, and is not held against the
  player as an offer made. When nothing else in the line moves the character, it
  holds and asks ("Are you offering $14,200?"), and the engine adds the question
  to a reply that leaves it out. A yes to that question makes the figure the
  player's offer, to be ruled on like any other, however it goes on ("Yes, and
  that's my final offer", "Yeah, cash today"). A yes with a condition on it does
  not, nor one that is itself a question ("Yes?"), one that comes a turn later,
  or one to a reply that went on to ask something else ("You mentioned $14,200.
  Are you paying cash?"). The price of guessing wrong runs one way: a question
  costs the player a line, and a deal nobody made ends the conversation.
- **What is said of a figure, and right after it, counts.** "14,200." is an
  offer. "14,200, that's what my neighbor paid", "14,200 with the tires is
  over my budget" and "14,200. That's too much." are not, and "14,200. I'm
  not sure." and "14,200. Is that your price?" are asked about.
  What only backs the offer up leaves it standing: "14,200. That's my final
  offer.", "14,200 out the door, take it or leave it", "14,200. The tires are
  worn.", "14,200. Deal?" A figure said to be as far as the player goes is an
  offer of it ("14,200 is as high as I go", "14,200 is the most I'll pay");
  "my limit is 14,200" and "I can't go over 14,200" only say where they would
  stop, and are asked about. An offer in so many words is taken back by a no,
  a doubt or a wish for time in the same breath ("I'll give you 14,200. No, I
  can't do that."), and stands beside a remark ("I'll give you 14,200. That's
  a stretch for me.").
- **What somebody would do sooner than pay turns the figure down.** "I'd walk
  before I pay 15,500", "I'd rather move than pay 1,624" and "I'd drop the
  project before I'd take 600" offer nothing and accept nothing. "I need to
  see the records before I pay 15,500" says what has to come first, and is a
  condition like any other.
- **A deal is one figure, with nothing else attached.** A condition ("14,300
  if my mechanic passes it"), an extra ("14,300 and you fix the brakes", "I
  want the mats too"), a payment plan ("half now, half in June") or any other
  term, before the figure, after it or in another sentence, is more than the
  figure: a deal closed on it would leave out what the player asked for.
  Such an offer can still earn a step, and where the character would take the
  figure it asks first ("Is that $14,300, with nothing else attached?"). A
  yes with more in it is asked about the same way ("Deal, if you throw in the
  mats." "So do we have a deal at $15,500, with nothing else attached?").
  There is no end to what can be hung on a price, so the engine knows the
  words that add nothing ("cash", "today", "for the car", "because the tires
  are worn") and asks about all others. What the character's own offer comes
  with is no extra, and is known from `final.note`, `final.terms` and
  `final.without_terms`: "13,900 with the tires", once that is the offer on
  the table or the next one to come, and "1,560 on twelve months" offer the
  figure and no more. Before that, what only the last offer adds is something
  more like any other: "Deal, 15,000 with new tires" is asked about.
- **A deal takes words that could mean nothing else.** Words that name the deal
  close it wherever they are said: "Deal.", "I'll take it", "You've got a deal,
  Ray", "Where do I sign?", and the figure itself agreed to ("Okay, 14,600
  then", "14,600 works"). A yes may name the price it is said to ("Okay, deal,
  14,600 cash", "You're on. 14,600.") or call it the character's ("I'll pay your
  price", "Let's go with your number"). "Your price is fine" may be no more than
  fair words, and "14,600." no more than the figure said over, so to those the
  character asks. A plain yes ("Sure.", "Okay.", "Sounds good", "That works for
  me", "Let's do it") closes only as the answer to the character's own question
  about a deal, or once the two figures have met. Said to anything else, it is a
  yes to that: "Sure, let's take it for a drive", "I agree, she's a beauty",
  "Saturday works for me". The character then holds and asks ("So do we have a
  deal at $15,000?", or "So that's a yes, at no extra cost?" of a character who
  has offered nothing), the engine adds the question to a reply that leaves it
  out, and the next yes answers it. A deal question the model asked unprompted
  is credited the same way. A yes answers the last thing asked, though: to "Do
  we have a deal at $15,000? Have you driven one before?" it is about the
  driving, and "Yes?" and "Yes, I think so." get the question again. Wanting the
  thing is not taking the price: "I'd like to stay another year" and "I want to
  buy this car" sign nothing, and "I'll take the car. How much do you want for
  it?" is asked about. "14,600 out the door?" and "so 14,600 is the price" ask
  what the figure is, with or without the question mark that speech does not
  have, and take nothing. Nor does a yes that is taken back or hung on
  something: "Deal. Actually, forget it.", "I'll take it. Let me think.", "It's
  a deal if you add the mats." A missed yes costs the player one line; a yes
  nobody said ends the conversation at a price nobody agreed to.
- **An offer that comes with terms is not taken without them.** With
  `final.conditional`, "I'll take 1,540" once the 18-month offer is on the
  table takes it, terms and all. "I don't want 18 months, I'll take 1,540
  for 12" refuses the terms, so nothing is agreed and the character says
  both standing offers again. "I'll take 1,540 for 12 months", which says
  other terms without refusing the offer's own, is asked about ("So do we
  have a deal at $1,540 a month, on an 18-month lease?"). Terms turned down
  before they were ever offered do not bring the offer out: with the ladder
  spent, "I'll stay on the twelve-month lease, then." gets the deal question
  for the rent on the table.
- **Two standing offers are each taken by what they are called.** Once a
  last offer with terms is on the table, the figure before it still stands
  ("$1,540 a month on an 18-month lease, or $1,552 on twelve"), and a yes
  no longer says to which: the character asks ("Which of the two will you
  take?"). With `final.terms` and `final.without_terms` listing what each
  one goes by, the player takes either by its figure, its terms, or both:
  "I'll take the 18-month lease", "Okay, eighteen months it is", "1,540 on
  18 months works for me", "I'll stay on the twelve-month lease". One
  offer's figure on the other one's terms ("Deal, 1,552 for eighteen
  months") is neither, and gets both said again. As with
  any yes, only words that could mean nothing else close the deal. An offer
  that is only named ("The 18-month one.", "Okay, 18 months."), found
  workable ("The 18-month lease works for me", "I can do 18 months") or
  preferred ("I'd rather keep twelve months") is an answer when the
  character has just asked which, or whether that one is a deal. Said to
  anything else, it is asked about ("So do we have a deal at $1,540 a
  month, on an 18-month lease?"). A condition, a complaint or a question
  takes nothing ("I'll take the 18 months if you fix the dishwasher", "18
  months is a long time"), and neither does a line with a good word for
  both offers. A no to one of them takes neither, and leaves the rest of
  the line to say: "I don't want 18 months. I'll take the twelve-month
  lease." A change of mind said first turns to what follows it ("Actually,
  I'll take the 18-month lease"); said after, it takes the yes back. The
  engine does not know which offer was said first, or which is "the
  cheaper one": a line that calls an offer that way gets both said again.
  A deal question the character asks of its own accord is credited when
  the question itself says which offer ("So do we have a deal at $1,540 a
  month, on an 18-month lease?"), and the next yes answers it. "Do we
  have a deal?", after both offers were said, asks for neither: a yes to
  it gets "Which of the two will you take?". A lowball changes nothing
  about the two offers: both are said again, each with what it comes with.
- **A figure worse for the player than the one on the table** ("I'll pay
  16,000" against an asking price of 15,500) is a slip, not a deal: the
  character says its figure again.
- **Nobody is given more than they asked for.** A step stops at the figure the
  player last asked for when that is short of the next authored one.
- **The character says it can go no further only when that is true.** "That's my
  final number", "my last offer", "I can't go below that", "I'm unable to go any
  lower" and "the lowest I'll go" are said of the last offer, or of the last
  step when there is no last offer, and of nothing before it. Said two steps
  earlier, they are not let through: a player who believed them would stop
  pushing, and one who did not would learn that "final" means nothing here.
  Where a few words make the sentence true, the engine changes those and no
  others: "I can't go below $15,000 right now", "that's my number right now" for
  "that's my floor". On the turn it comes down to that figure, the same words
  would hide the step, and it is said as one: "I can come down to $15,000, but
  no lower right now". A mended sentence never says again what one of the
  character's last two lines said: the scenario's own line is used in its place.
  A claim that no words make true ("take it or leave it") is cut. A hold that
  names its condition is true whenever it is said, and passes ("I can't go lower
  without a reason", "not for that"); "I can't go lower without losing money on
  it" names no condition the player could meet, and is no better than the rest.
  The same goes for the other ways of saying it: "that's my floor", "the lowest
  I can do", "the lowest I'm comfortable with", "ownership won't let me go any
  lower", "that's all the budget allows", "non-negotiable", "$15,000 is firm",
  "I won't budge". "Best" passes too: "my best price" is what a seller says of
  every price.
- **A price that has just moved is not said to have stayed.** When the ruling
  takes the character from $15,500 to $15,000, "I'm sticking with $15,000",
  "my price remains $15,000" and "it's still $15,000" would hide from the
  player that their argument worked, so they are said as what they are: "I can
  do $15,000", "my price is $15,000". Once the
  move is said, they pass ("I'll come down to $15,000, and I'm staying at
  $15,000"), and on the next turn they are simply true.
- **Where a figure stands against the range is the engine's to say.** With
  `range` naming two facts (what comparable cars sell from, and up to), every
  ruling tells the character where its figure stands: above the range, below it,
  within it, at its top. A reply that puts a figure anywhere else is cut at that
  sentence: "still within the range of what comparable Civics sell for", said of
  $14,600 against comparables that top out at $14,200, and "still above the
  comps", said of $14,200. The ends of the range are held to it as well: "that's
  the market floor", said of $14,200 when that is the most comparable cars sell
  for, is cut, and "the top of the market" passes. The player's figure and the
  opening one are held to it too, and so is a price the player has only
  mentioned: "$13,900 is a bit outside the comps", said of what a neighbor paid,
  is cut. A claim that points at the figure without saying it is held to the
  same: "I can do $15,000. That's what they go for." So is one against what is
  paid now, where a fact gives it ("Current rent"): with the rent at $1,450,
  "$1,595, and that's less than you're paying now" is cut, and "that's only $145
  more than you pay today" passes. The range is known by its name in the
  sentence ("the range", "the market", "the comps", "what comparable Civics sell
  for"). "My range" and "your range" are somebody's own and are left alone, and
  so is a claim that is asked or hung on an "if". A claim made on the way to a
  question is made all the same ("$14,600 is within the range — does that work
  for you?"), and "not within the range" is the opposite claim. Comparisons
  between two figures are read the same way: "your $13,000 is above my $14,600,
  right?" is false before anybody answers it.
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
- **Who pays stays who pays.** With `player_wants: higher` and a sum of
  money, the character is the one who pays, and its prompt says so: its own
  figure is called its offer, and never "your fee", which a small model takes
  for a fee it earns. A sentence that belongs to the other side of the deal
  is cut from the reply: "I'll take $1,000 for the pages", "my usual rate",
  "I'll keep everything on track and deliver in time", said by the client.
  "I'll take $1,000 to my CEO", "I'll pay you to deliver all three" and
  "I'll take the three pages for $1,000" are the client's own, and pass. The
  same goes for a proposal: "how about I take $600 for the three?" is cut, and
  "would you take $600 for the three?" passes. The
  other way round, a seller who says "I'll pay you $15,000" is cut too, and so
  is one who speaks the buyer's part: "I'm serious about getting this car", "I
  can walk away if it doesn't work out."
- **A deal that is made is no longer an offer.** When the player has just taken
  the figure on the table, "but my final offer remains $1,552" and "how does
  $1,552 sound?" would leave them wondering whether they have a deal, so it is
  written again, and so is a reply that never says that the deal is made.
- **What the character says of the talk so far has to be so.** How far apart
  the two sides are ("we're only $400 apart"), how far either has come ("I've
  already come down $1,400"), where either one started, and what the market
  pays ("comparable Civics go for $14,600") are held to the ledger and to the
  `range`. A sentence that has it wrong is cut: "I've already dropped the
  price by $1,000", after one step of $500. "You've come up to $13,900, and
  I'm at $14,600" passes where that is how things stand. Asked "What did you
  start at?", the character is given both figures: where it began, and where it
  is now.
- **A price it has left stays left, whatever it is called.** "I started at
  $15,500" tells of it, and passes. "I'm staying at the original list price of
  $15,500", from one who has come down to $15,000, takes an offer back, and is
  refused.
- **Nobody moves the wrong way.** One who sells comes down, and one who pays
  goes up. Where only the direction is wrong, the engine changes that word and
  no other: "you've come down to $13,900", of a buyer who has gone up, is said
  as "come up", and "I've come up to $14,600", by the one selling, as "come
  down".
- **What is held out counts as given.** "If you sign today, I could do
  $14,600", "pay cash and I'll knock another $400 off" and "buy today and I'll
  throw in new tires" tell the player what they are going to get. A reply may
  hold out nothing that the ruling does not give. Saying what would help
  promises nothing, and passes: "If you had an offer from another dealer, we
  could talk."
- **The character agrees to nothing the ruling does not take.** "That works for
  me", "I can do that" and "you've got it", said to an offer the engine holds
  against, are a yes to the player, whatever figure follows. They pass where
  they answer something else: "Can I take it for a test drive?" "I can do
  that."
- **The figure is the offer, and nothing past it.** "I can go below $15,000" and
  "I'd prefer to keep it under $600" name the right figure and offer another,
  so they are refused. "I can't go below $15,000 right now" says where the
  character stands, and passes.
- **Nothing is called agreed that nobody agreed on.** While no deal is made,
  "I'm glad we've found common ground" and "that's the agreement we've
  reached" are refused, and "$14,600, that's the price we settled on last
  time" is said without those words. So is carrying the deal out: "I'll draw
  up the papers at $15,000", "I'll finalize the renewal", "we have a deal at
  $1,540". What waits for the player's word may be said ("say yes and I'll
  write it up"). What is hoped for claims nothing ("let's see if we can reach
  an agreement"), and what was agreed long ago may be called so: a figure
  whose label names a document or is what is paid today ("The signed
  contract", "Current rent") is "the $4,800 we agreed on".
- **A fact keeps its name.** A fact whose label is a name ("Current rent",
  "List price") is held to its figure when the reply calls it by that name:
  "our current rent of $1,575", where the current rent is $1,450 and $1,575
  is what is proposed, is said as "our rent of $1,575", and where the wrong
  name cannot be taken off, the sentence is cut.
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
- **The reply makes the ruling's move, and no other.** Saying the ruling's
  figure is not enough when the sentence turns it down: "I can't go to
  $15,000", "$15,000? No." and, of a deal the engine has just made,
  "$15,200 is too low. $15,500 is my price" are refused, and the ruling's
  own line is said instead. A reply that offers the new figure and then
  goes back to the old one ("I can do $15,000. But honestly I'm staying at
  $15,500") is refused too; "my price is $15,500, but for you, $15,000"
  ends on the new one and passes, and so does "not a penny under
  $15,000" once that is the last offer.
- **A last offer is said with its terms.** With `final.terms` listed, a
  reply that makes the last offer, repeats it or closes a deal on it has
  to say what it comes with. "I can do $1,540 a month. That's my final
  offer." leaves the player with half an offer, and the engine says the
  rest after it ("My final offer is $1,540 a month, on an 18-month lease.
  Without those terms, it is $1,552 a month."). Terms with a number in
  them are said by the number, of the thing it counts ("an 18-month
  lease", "for eighteen months"): "a longer lease" does not say how
  long, and "18 units" is no lease. The terms belong to that figure and
  to no other: "on an 18-month lease it is $1,552" and "$1,540 on twelve
  months works" are refused as they are written, and so is a deal on the
  other offer that brings the terms along ("$1,552 a month. I'll write up
  the 18-month lease"). Before the last offer is made, its terms are put on
  no figure at all: "for eighteen months, I can do $1,552" would tell the
  player what a longer lease gets them, with that offer still to come, and
  "a longer lease would not change the rent" would tell them wrong. What the
  last offer adds (`final.withhold`) comes with no other figure either:
  "$14,600, with four new tires" gives away the tires that go with $13,900. A
  figure the character only turns down, or hands back to the player
  ("you're asking for $1,540 on twelve months, and I can't do that"),
  offers nothing, and passes.
- **Deal words belong to the character's own figure.** While no deal is
  made, "$15,000 and you've got a deal" proposes one and passes. "You've
  got a deal", in a sentence that does not say the character's own figure,
  takes whatever the player last said, and is refused wherever else in the
  reply the figure turns up.
- **Each side's figure stays on its own side.** A comparison is checked
  however the two figures are referred to: "you're offering more than I'm
  asking", "that's above what you asked for", "$600, which is more than
  you wanted", "less than the car is listed for". A comparison asked,
  wished for or required ("it has to be more than you're offering") claims
  nothing.
- **A price said short is still a price.** "Or 14.5 if you finance with
  us" and "fourteen and a half" are held to the ruling like "$14,500". A
  number with a unit after it ("a 2.0 liter engine", "14.5 gallons") is
  left alone.
- **Nothing reopens a deal.** The conversation ends on it, with the outcome its
  figure earns.
- **The goodbye keeps to what was decided.** Where a conversation ends another
  way (out of turns, out of patience) and the model is asked for one last line,
  it is told how things stand, and a line that speaks of a deal nobody made,
  or of any other figure, is not shown.

`concede_on`, on the ladder and on the last offer, takes `offer` and the ids of
moves **code can find**. A move only the model can judge cannot earn a step: it
would arrive a reply late.

`final.conditional: true` is for a last offer that is a different deal, not a
lower number: "$1,540 a month on an 18-month lease". Without it the character
would accept $1,550 on the ordinary lease because it beats a figure it holds in
reserve. With it, that figure is not taken until the offer has been made, terms
and all, and `lines.choice` states both standing offers (`{price}{note}` and
`{plain}`, the figure that holds without the terms).

Give such an offer the words each of the two deals goes by:

```yaml
  final:
    value: 1540
    note: on an 18-month lease
    concede_on: [longer_lease]
    conditional: true
    terms: [18 month, eighteen month, year and a half, longer lease]
    without_terms: [12 month, twelve month, one year, current lease]
```

`terms` is what the offer's terms are called, and `without_terms` what the deal
that stands without them is called. Plurals and hyphens are read too ("18
months", "18-month"). The player can then take either offer by name, and the
character's replies are held to the terms, as the rules above say. At least
one of the `terms` has to be in the `note`, which is how the engine's own lines
say them, and a line of the scenario's own that makes the offer or closes a
deal on it (`lines.final`, `lines.accept`, `lines.choice`) has to say them
too, most simply with `{note}`: the validator refuses a scenario where one
does not. With the lists left out, the player can still take the offer by the
phrases of the moves in `final.concede_on`, and replies are not held to the
terms.

A last offer with no conditions may still add something: the car at $13,900
comes with four new tires. `final.withhold` lists what that is called, so that
no reply gives it with an earlier figure, and no player closes on it early:

```yaml
  final:
    value: 13900
    note: out the door, with four new tires
    concede_on: [cited_comps, cash_today, walk_away]
    withhold: [new tires, set of tires, tires included]
```

Turning the extra down passes ("I can't do new tires at that price"), and so
does saying the player's own request back. Keep the words to the extra itself:
"four tires" is also what the car stands on. At least one of them has to be in
the `note`.

`range` takes the ids of two facts, `low` and `high`: figures in the
negotiation's unit that the character may say, the low one below the high. A
negotiation argued from one benchmark and no range (a contract fee, an hourly
rate) leaves it out, and no sentence about a range is then checked.

`scale` says how short spoken figures are read. Under `thousands`, "thirteen
five" is 13,500 and "14" in an offer is 14,000; under `hundreds`, "fifteen
forty" is 1,540. Leave it at `none` where nobody says the figures short.
`quantity.percent_of` is the amount a percentage is counted from: with it, "7
percent" is read as the figure that much above it, by the engine's arithmetic
and not the model's. `quantity.on_top_of` is the id of a public fact the figure
comes on top of (the fee already under contract): with it, "6,300 for all eight
pages" is read as what it adds.

A price is the same price however it is written: "13,500", "$13500", "13.5k",
"13 1/2", "thirteen five" and "13,500 dollars" are one offer, and so are
"1,500", "$1,500/mo" and "fifteen hundred a month". A number that is no price is
left alone. "Can we meet at 10 tomorrow?", "I need it by 12/5", "my number is
555-4321" and "I'm in unit 1520" offer nothing. Under `thousands`, a single
digit ("how about 5?") is an offer only with words that pay ("I'll give you
5"); without them it is a figure that came up, and nobody is held to it.

Nor does it matter how fast it was typed. "ill give u 14", "wud u take 14 cash
rn?" and "how bout 13 8" are the offers they would be with every letter in place.
Nor does it matter whether it was spelled the American way or the British:
"13,900 with new tyres" takes the offer that comes "with four new tires".
The player's line stays on the screen as they wrote it.

Prices are said short out loud, and speech-to-text does not know that it is
hearing one. It writes "thirteen eight" as "13/8", "13-8", "138" or "13,000-8",
and read literally the last of those is an offer of 8,000. So in a negotiation
with a `scale`, the engine writes the prices of a transcript in full ("13,800")
before the line is sent: the player, the rules and the character all see the
same figure. The scenario's own figures say what a short form can stand for.
It is never turned into one the two sides could not be talking about, and what
could as well be a date, a time or a count of something is changed only where
the words around it are the words of a price. A price too garbled to recover
stays as it was heard. Typed lines are never rewritten.

`opening: 0` is a character who has offered nothing yet (a client who expects
the extra work for free); `lines.nothing` is what it says until it has.

`meters` hands state variables to the engine. `gap_closed` is how much of the
distance between the two sides has gone since the first serious offer (100 on a
deal, never above 95 before one). `conceded` is how many of its steps the
character has taken, as a share of the steps it has (its ladder, and its last
offer if it has one). It counts steps and not money on purpose: the player
sees the meter and knows what the character has come down by, so a share of
the distance could be divided back into the last figure. A figure between two
steps counts as half of one. A variable listed here is set from the ledger and the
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

With a `range`, `market` answers a player who asks about it ("Is that above
what others go for?"), where the model's own answer could not be used:
`"Comparable Civics go for {low} to {high}. I'm at {price}."` It must say all
three figures, and it has to be true wherever the character stands, so it says
where both are and leaves the comparing to the player.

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
- **Nor is one that answers nothing yet.** A spoken line ends where the voice
  does. "Good morning! Thanks for having me." to the opening, "Let me think of
  an example." and "At my last job there were two teams, and" use up none of a
  stage's replies either. The character says hello back and puts its question
  again (or says again what it opened with), leaves the player the time, or lets
  them go on. A line that holds an answer besides is an answer. A salesman and a
  waiter are told the same of a bare hello, so neither takes it for an offer or
  asks "anything else?" before there is an order. A stage the character has yet
  to play is played whatever the line says.
- **`wants_answer: true`** is for an `any_reply` stage that asks something, as an
  interviewer does. There, a line that only asks something back ("How big is the
  team?") is answered, and the character says in new words that its own question
  is still open. "Let me think about that." is a pause. Two such questions in a
  row and the player has moved on: the second is answered too, and counts as the
  reply. One about the question itself ("Do you mean a mistake at work?") keeps it
  open however often it comes. Anywhere else a question is a reply like any other.
  A question back is recognised in English only.
- **A question at the end of an answer gets its answer.** "I rolled it back
  within the hour. What do you use for deploys?" completes the stage, and the
  ruling has the character answer the question before it goes on.
- **Completing the last stage ends the conversation** the way its `ends` says.
  The usual last stage is the resolution with `advance_on: [any_reply]`: the
  character resolves, the player answers, and the reply to that answer is the
  closing line. A staged conversation whose last stage `ends: success` never
  succeeds on a meter.
- **A customer who is still being served has not left.** Where the scenario
  keeps a bill (`order`), a line that has to be answered does not complete the
  last stage. Ordering more, taking something off ("quita la tostada,
  gracias") or leaving open which item is meant gets the new total, or the
  question, first. So does asking anything ("¿puedo pagar con tarjeta?"),
  unless the line also says goodbye. With `any_reply`, asking for the bill
  again, or still speaking of the menu, is no last word either.
- `needs` gates a stage on moves made on any turn so far: asking counts only
  once it has been earned. `unmet` is what the character does when the player
  makes the `advance_on` move too early, and `unmet_line` its own line for that
  moment. A reply that gives in all the same is not written again: the player
  hears that line at once. With `any_reply`, the stage is replayed until the
  needs are met.

  ```yaml
  - id: getting_to_know
    advance_on: [asked_out]
    needs: [{move: curious, at_least: 2}]
    unmet: Say, kindly, that you would like to talk a little more first.
    unmet_line: "Ha, maybe. Let me finish this coffee first. What are you working on?"
  ```
- `withhold` is what the character does not grant while the stage lasts, as
  phrases, written as under [Moves](#moves). The model is told the first wording
  of each. Every reply is checked. Saying the word is not granting it: a
  question ("are you after a refund?"), a refusal ("I can't offer a refund"), a
  condition ("once I see the receipt") and the player's request said back all
  pass. Anything else that says it is replaced by the stage's `line`, which is
  therefore required, must play the stage, and must not grant what it
  withholds. So is a promise that never says the word: "Sure, I can do that",
  to a player who has just asked for a refund. List the verbs as well as the
  nouns ("replace (it|your)", "a new (one|blender)"): only what is listed is
  checked. "Would you like a refund?" is one of those: it puts to the player
  what they cannot have yet. On a first stage that only waits for the player to
  speak, it keeps the character from knowing too much: a caller who has said
  "Hi Jordan!" and no more is not asked about a blender. In the answer to a bare
  hello the listed words may not be said at all.
- `never_says` is what is not so while the stage lasts, as phrases. A small
  model gives the reasons it has heard elsewhere: told that the receipt is lost,
  the clerk above says "without a receipt, we can't take it back", when it was
  bought too long ago and a receipt would change nothing. The player goes to
  look for one. `never_says: ["without (a|the|your) receipt"]` has such a reply
  replaced, refusal or not, and it needs a `line` as `withhold` does. Only a no,
  "even", "or" or "you're" right before the phrase lets it pass: "even without a
  receipt", "with or without a receipt". Give the true reason in the stage's
  `instruction` and `follow_up` as well: that is what keeps the model from
  looking for another.
- **A stage's `line` that asks a question has a second use.** A small model
  sometimes ends two replies in a row on the same question, give or take a few
  words, or says a sentence of its last reply over. The second time, that
  sentence is cut and the stage's own question is asked instead, so give a
  `line` to every stage that asks for something, whether or not it withholds
  anything. On the turn that ends the conversation, the scenario's last line
  takes its place. A player who asked to hear the question again still gets it
  again.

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
      phrases: [café con leche]                # its plural is found as well
      counts_as: ordered                       # a move declared with detect: {order: true}
  frames: [me pone, voy a tomar]               # the scenario's own words for asking, beyond the usual ones
  asking: []                                   # its own words that ask about an item, beyond the usual ones
  bill_on: asked_bill                          # the move that asks for the total
  lines:
    bill: ["Son {total}, por favor.", "En total son {total}."]
    price: ["Eso serían {total}."]             # what several things come to that are asked the price of
    # What the character asks where a line leaves something open:
    which: "¿Cuál te pongo: {items}?"
    how_many: "¿Cuántas unidades de {items} quieres?"
    not_sold: "De eso no tenemos. Tenemos {items}. ¿Te apetece?"
    not_on_menu: "Lo siento, no tenemos {items}. ¿Te pongo otra cosa?"
    in_place: "¿Te pongo {items} en lugar de algo que ya has pedido, o además?"
    which_off: "¿Cuál te quito: {items}?"
```

The character takes the order in its own words. Which items are on the bill,
and what it comes to, are code's. Two rules settle every doubt:

- **An item goes on the bill, or comes off it, only where the words that lead
  to it are understood.** "Quisiera una tarta" orders one. "Mi madre hace una
  tarta", "¿la tarta lleva huevo?" and "si tuviera hambre pediría una tarta"
  order none. A line that is not understood changes nothing, and the ruling
  has the character ask which item is meant. That costs the player one line;
  a wrong item on the bill would cost them the total.
- **A number says how many there are to be.** Naming what is already on the
  bill does not order it again. With one on it, "un café con leche" adds none
  and "dos cafés con leche" adds one.

**Ordering.** A line orders an item when it says how many ("un cortado", "two
croissants", "おにぎりを二つ"), asks for it in the usual words or the scenario's
`frames` ("quisiera la tarta", "コーヒーをもらえますか"), or says little else
("Vale, el cruasán entonces, por favor.", "じゃあ、肉まんで"). The usual words
are known in Spanish, English, French, German and Japanese, the last in Latin
letters too. Numbers are read up to twenty, with "un par", "una docena" and
"六つ"; past that, the character asks how many. A number can stand for what the
line has just named: "¿Cuánto cuesta el cruasán? Vale, dame uno." "Un zumo, y si
no hay, un té" orders the juice, which the menu has, and no tea. Speaking of an
item orders none: "En mi barrio siempre tomo un cortado.", "¿Cómo se dice
croissant en español?", "Quiero una tarta, pero estoy a dieta."

**One more** is asked for as one more ("otro café con leche", "un cortado más",
"おにぎりをもう一つ"), as one for somebody else ("un café con leche para mi amiga"), or
as the same again: "lo mismo otra vez" is one more of everything on the bill,
and "lo mismo para mi amiga" one more of what the line just ordered, or of
everything if it ordered nothing. When a line only says an item over, the ruling
has the character say it is already on the order and ask whether one more is
wanted. "Y también un cruasán", with one there, may be that one or another, and
is asked about. Right after one thing was ordered, though, a number by itself is
how many of it there are to be: "un cruasán", "¿algo más?", "dos, por favor" is
two. In Japanese, two sorts of one item are two: "鮭のおにぎりと梅のおにぎりをください" orders
both, "梅のおにぎりもください" one more than the salmon one that is there, and
"鮭のおにぎりはいりません" takes off that one alone.

**For two.** Who each one is for is counted once. "Uno para mí y otro para ella"
is two of what was offered, and "dos cruasanes, uno para mí y otro para ella" is
two as well, not four. How one of them is to come changes nothing either: "Dos
tés. Uno con leche." is two teas.

**Taking off.** "Cancela el cortado", "¿me quitas el zumo?", "scratch the
croissant", "おにぎりはやめます" and "お茶を一つ減らしてください" take an item off,
all of it or as many as the line says, and never more than are on the bill.
"Quita todo menos el café con leche" leaves what it names. A plain no to an item
that is on the bill takes it off as well: "mejor sin el zumo", "el zumo no",
"お茶はいりません". A no to one more ("no quiero otro zumo"), or to what the
character just offered, takes nothing off, and neither does anything that is not
plainly a no to the item: "no sé si quiero el zumo", "no quiero el té muy
caliente".

**In place of another.** "Cámbiame el zumo por un té", "un café con leche en vez
de la napolitana" and "el zumo no, mejor un té" take one item off and put the
other on. "¿Lo puedo cambiar por un té?" does so when there is one thing on the
bill that it can be about. "Mejor un té" alone does not say whether the tea is
wanted instead or as well: the bill stays as it is and the character asks. "En
su lugar", "en lugar del café" and "quita el café" then settle it one way, and
"además" and "las dos cosas" the other.

**Putting right.** A line can correct itself: "Un zumo. No, espera, quítalo.",
"un zumo, no, mejor un té", "tres cortados, perdón, dos",
"お茶じゃなくて水をください". Speech-to-text decides where a sentence ends, so a
correction reads the same with a comma or a full stop. A start that was broken
off counts for nothing: after "¿Te pongo un cruasán?", "un... eh... un café con
leche" is one coffee and no croissant. What is taken back as it is said is not
ordered, with a reason or without one: "Quería un zumo, pero mejor no.", "Un
cruasán, pero mejor no, que estoy a dieta.", "Un té y un zumo. No, solo el té."
(the tea), "おにぎりを一つ、いや、やっぱりやめます。" The ruling then tells the
character what they want none of, and not to offer it, as it does after "No tomo
café." and, of what the menu does not even have, "No quiero cerveza." An order
that ends in doubt is none yet: "Un zumo... no sé, déjame pensar." puts nothing
on the bill, and "No sé, un zumo." does.

In a later line, "Me he equivocado, quería un té." and
"間違えました、お水をください。" take the place of the one thing that is there, and
after "Dos cruasanes, por favor.", "Mejor uno." leaves one. "No, un té." may be
meant in its place or as well, and is asked about. As the answer to "¿Algo para
beber?" or "¿Eso es todo?" it can only be one thing more.

**Said out loud.** Speech-to-text runs words together and drops the marks of a
question: "quita la tostada" arrives as "quítala tostada", "un té" as "un T",
"cruasanes" as "croazanes", and "hola" as "cola" or "vola". In a conversation in
Spanish, the engine puts the transcript right before the line is sent, so the
player, the rules and the character all see what was said. It rewrites only what
could be nothing else in front of a counter ("a lo sumo dos cafés" stays "at most
two", and "cola, por favor" stays a drink). Typed lines are never rewritten, and
other languages come through as they were heard.

**When it is not clear, the character asks.** The bill stays as it is, and the
reply has to ask about what the line leaves open:

| The player's line | What is open | The line of yours that asks |
| --- | --- | --- |
| "Un cruasán o una napolitana." | which of them | `which` |
| "Unos cruasanes.", "Los cruasanes, por favor.", "Dos o tres cruasanes.", "Cien cruasanes.", "おにぎりをいくつかください。" | how many | `how_many` |
| "Un zumo de manzana.", where the menu's is orange | whether the menu's will do | `not_sold` |
| "Una cerveza, por favor.", where the menu has none | what else they would like | `not_on_menu` |
| "Mejor un té.", with a coffee on the bill; "No, el café solo.", with a café con leche there and another question asked | in place of it, or as well | `in_place` |
| "Quita el café.", with two kinds on the bill | which one goes | `which_off` |

The ruling tells the model what to ask, and any wording that asks it will do. A
model can miss it all the same, and answer "¡Un té! ¿Y para comer?": the player
then thinks the tea is ordered, and pays for the coffee. So a reply that does
not ask is finished with your own line, in which `{items}` is the names of what
is open. The six lines are optional, and without one that question is left to
the model. The pack validator tries each of them on every item of the menu and
refuses one the engine would not take for that question.

The answer is read by that question, and not by what the reply offered before
it. After "¿Quieres también un zumo? ¿Cuántas unidades de cruasán quieres?",
"dos" is two croissants, and "sí" orders nothing.

**What is not on the menu.** Asked for a beer, a model tends to say "¡Perfecto!
¿Algo para comer?", and the player waits for a beer that is on no bill. So the
engine knows what people often ask for at a counter, by the names it goes by in
Spanish, English, French, German and Japanese: drinks, dishes, cakes, and in a
shop things like umbrellas and batteries. Where a line asks for one that your
menu does not have, it goes on no bill, the rest of the line is taken as usual,
and the reply has to say that there is none. No reply may offer such a thing,
price it, or take it for ordered, whoever brought it up. Talk of it is left
alone: "en Sevilla hay muy buen pescado", "el bar de al lado tiene cerveza". So
are sugar, napkins and a glass of water, which cost nothing at most counters. A
dish that the engine does not know by name is the model's to refuse: say in
`npc_rules` that the menu is all there is.

Another kind of what the menu has is not on the menu either. With "tarta de
queso" there, "¿Tienes tarta de manzana?" is owed a no, and "Tenemos tarta de
manzana." is written again, as "アイスコーヒーもございます。" is where the menu's
coffee is hot. This is judged only where the menu's own name says of what kind a
thing is: "un cruasán de chocolate" passes, and so do "tarta casera" and "un café
con leche con canela", which say how it is made.

**A word that several items share.** With café solo and café con leche on the
menu, "un café" names neither. Nothing goes on the bill, the character asks
which, and "con leche" settles it. How many were asked for is kept until then:
"dos cafés" can be answered "uno con leche y el otro solo", or "para mí con
leche y para mi amiga solo". Where only one of them is on the bill, "quite el
café" can mean no other. A kind can be ordered by itself as well, as people do at
a counter: "un solo y un cortado", "uno con leche y un cruasán". The second is a
coffee because nobody has a croissant with milk. After a tea, or the offer of
one, it is the tea. These words need no setting up: one that begins or ends the
names of two items, and is no item's name by itself, is such a word.

When the character has offered one of them, the word is that one, and what the
answer changes is changed. To "¿Te pongo un café con leche?", "sí, el café"
orders it, and "solo, por favor", "no, uno solo" and "sí, pero sin leche" order
the café solo. "Uno solo, por favor" can be just the one or a black one, and is
asked about. So is "solo, por favor" once a café con leche is on its way: it can
mean that one black, or nothing more. "No, solo" swaps it.

**What the character asks counts too.** What its last line said decides what a
plain yes means:

| The character's line | "Sí, por favor." |
| --- | --- |
| "¿Te pongo un cruasán?", "El cruasán está recién hecho. ¿Te gustaría probarlo?" | orders one ("Sí, dos." orders two, and "Sí, pero también un té." a tea as well) |
| "¿Te pongo dos cruasanes?" | orders two ("No, uno." orders one) |
| "Te recomiendo el cruasán.", "Tienes que probar la tarta." | orders one ("Ponme ese." does too, and "Ponme ese, y un cortado." orders both) |
| "El cruasán y la magdalena están muy ricos.", "Tenemos cruasán y magdalena." | orders nothing: it asked nothing ("Los dos." orders one of each, "Los dos y un cortado." all three, and "Ponme eso." is asked which) |
| "¿Algo para comer? Tengo un cruasán muy rico." | orders one |
| "¿Un cruasán con chocolate o de vainilla?", where the menu has one croissant | orders one, whichever way ("Con chocolate." does too) |
| "¿Te pongo un café con leche y un cruasán?" | orders both ("Solo el cruasán." and "Sí, pero el café no." order that one; "Sí, pero el café solo." orders both, with the coffee black) |
| "Ya tienes un café con leche. ¿Quieres otro?" | orders one more |
| "¿Un café con leche?", about one that is on the bill | changes nothing |
| "¿Dos cafés con leche?", with one on the bill | makes it two |
| "¿Te quito el zumo?" | takes it off |
| "¿Te quito un cruasán?", with two on the bill | takes one off |
| "¿Qué te quito?" | changes nothing, and is asked again ("El zumo." takes that off) |
| "¿Cuántos cruasanes quieres?", "¿Quieres cruasanes?" | changes nothing, and is asked how many ("Dos." orders two) |
| "¿Un cruasán o una napolitana?", "Tengo cruasanes y napolitanas. ¿Cuál prefieres?" | changes nothing, and is asked which ("Los dos." orders one of each) |
| "¿Solo o con leche?", after "un café" | changes nothing, and is asked which ("Con leche." orders it) |
| "¿Te gusta la tortilla?" | changes nothing |
| "¿Los quieres calientes?", "¿Cuántos azúcares?" | changes nothing ("Dos." answers that, and orders nothing) |
| "¿Te traigo la cuenta?" | asks for the bill, where the move has a [`yes_to`](#moves) for it |
| "¿En lugar del café?", after "mejor un té" | puts the tea in its place |
| "¿En lugar del café, o además?" | changes nothing: the player has to say which of the two |

A question that names fewer than the bill has ("¿Un café con leche?", with two
there) takes none off, whatever the answer.

**The total.** The reply to `bill_on` must state the total the engine added up.
Every price the character says must be an item's or that total, however the
figure is written ("460円", "４６０円", "四百六十円"). A question about the price of one
item is not that move, though the same words ask it: "¿Cuánto es?" asks for the
bill, and "¿cuánto es el cruasán?" does not. Right after the character has
offered something, "¿cuánto es?" asks for the bill as well, unless nothing is on
it yet. An order that ends on the question ("Quiero un café con leche y un
cruasán, ¿cuánto cuesta?") is owed what it comes to.

Nobody leaves the counter without being told what it comes to. A customer who
pays or says goodbye with something on the bill, and has not been given the
total ("Gracias, hasta luego.", "Aquí tienes.", "失礼します。"), makes the `bill_on`
move by it. The reply says what it comes to, and the visit can end from there.

The character may give the total of its own accord ("Nada más, gracias." "Son
5,40 €, por favor."): that is the bill given too. Whoever then says how they pay
("Con tarjeta.", "カードで。") is not told it again. After the bill, "Gracias, pero
quiero algo más.", "Espera un momento." and "Hay un error." keep the visit open,
and a reply that says goodbye all the same is written again. On the last line of
the visit, a reply that asks something ("¡Gracias! ¿Te apetece un té?") is cut
short of the question or written again: nobody is there to answer it.

**What the player asks the price of.** "¿Cuánto cuestan dos cruasanes?" orders
nothing, and no price on the menu answers it. Left to add it up, a model gives
the price of one. So the engine works out what several of a thing come to, or
several things ("¿cuánto es un té y un cruasán?"), or the bill with one more
("¿cuánto sería con un cruasán?"). The ruling states the sum, and a reply that
gives another is written again. `price` under `lines` is your own line for when
that fails. It says `{total}` once, and names no item, as it has to fit them all.

What was asked about can then be ordered without its name. After "Un cruasán
cuesta 1,80 €.", "vale, ponme uno", "dos, por favor" and "me lo llevo" order it,
and "vale, gracias" does not. After "Dos cruasanes son 3,60 €. ¿Te los pongo?",
"sí" orders two. This lasts while the talk is of it: not once something else has
been ordered or asked about, or the character has said there is none left.

An order that ended on the question needs no more than a nod. After "Un café con
leche y dos cruasanes, ¿cuánto cuesta?" and "Son 5,40 €.", "vale", "aquí tienes"
and "la cuenta, por favor" put both on the bill, "solo el café" the one, and "y
un té" the tea besides. "Uf, qué caro.", "Solo preguntaba." and "¿Tienes wifi?"
put nothing there.

**What the character confirms.** A model can say one thing while the bill says
another, and then the player no longer trusts the total. So a reply may not say
that something is on its way which is not on the bill ("¡Marchando un
cruasán!", "お茶をどうぞ"), that something is off it which is still there ("He
quitado el zumo"), or that there is only one thing on it when there is more
("Entonces solo tienes la napolitana"). How many are on their way has to be
right too: what the bill has of it, or what the player's line has just ordered.
"¡Marchando un cruasán y dos cruasanes!" is three, and the bill has two. The
order said over is held to the bill as well: "¡Muy bien! Dos cafés con leche y
un cruasán. ¿Algo más?" with one coffee there, or "おにぎり三つですね。" with two.
Such a reply is written again, or cut before that sentence. Recommending an
item, offering it and giving its price are no such claim. Nor is a question,
which the player can put right: a yes to "¿Dos cafés con leche?" makes it two.

What the player has left open stays open. To "¿Un cruasán o una magdalena?",
"una de esas, sí" names neither, and "Entonces el cruasán será para ti." would
choose for them. The reply may tell of both, and has to ask which.

Nor may a reply offer what is already ordered as if it were not: "¿Y para beber,
un café con leche?", two lines after the player asked for one, reads as if
nobody had been listening. Another of it ("¿Quieres otro café con leche?"), one
for somebody else, how it is to be served and a check of the whole order all
pass. After "Quita el café", with two kinds there, "¿Quieres un café solo o un
café con leche?" is an offer too, and is cut: the question that is owed is which
of the two to take off.

Words that name nothing are held to it too: "¡Claro! Ahora mismo te lo pongo.",
to "¿Tienes zumo?", tells the player that a juice is coming that nobody ordered.

The price has to be that item's, however: "el cruasán cuesta 1,60 €" is what the
tea costs, and "dos cruasanes son 1,80 €" is the price of one. Asked what the
tea costs, "Son 1,80 €." is wrong as well, though the figure is on the menu. A
figure that is called the total ("en total", "la cuenta", "合計") has to be the
total, and so has a bare "son 1,60 €", unless it can be the price of what the
player's line is about. Before anything is ordered there is no total to give. A
list with what it comes to has to be the list on the bill: "Tres cafés con leche
y un cruasán, 5,40 €" is the right sum of the wrong order, where there are two.
Where a sentence leaves it open what a price is for, it passes. So does a price
that the scenario states as a fact beside its menu, such as two croissants for 3
€.

**Names.** The longest name wins where two overlap: "café con leche" is not also
a "café". In Japanese, a name that ends in an item's own is another product
unless `phrases` lists it: "アイスコーヒー" is not a menu's "コーヒー". Accents are
not needed, as speech-to-text and keyboards both drop them, and a name that is
then a small word of the language is still told from it: "un te, por favor"
orders the tea, and "te pido un zumo" does not. The second half of a name will do
where it can mean nothing else: "uno de naranja" is the zumo de naranja, and
"pues una de queso", once there is no tarta de manzana, the tarta de queso. "Un
bocadillo de jamón y uno de queso" is two sandwiches, and orders no cake.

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

Set `check` where people leave the sign out: with `[20000, 999999]`, "I can't do
130,000" is held to the rule as well. A sum the player says in words counts as
said, and the ruling gives it to the model in figures: of "a hundred and five
thousand", a small model makes what it likes.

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
- It does not check extras ("free floor mats"), other than those that
  `final.withhold` names. Put a standing rule in `npc_rules` and name the only
  extras in `final.note`.
- It cannot withdraw a sentence the player has already been shown. When a later
  sentence of a streamed reply breaks the ruling, the reply is cut there and
  the scenario's own line finishes it.
- A move only the model can judge takes effect a reply late, and is only as
  good as the model's report. Give it phrases as well wherever words can pin it
  down.
- It reads figures written as digits in any language, English number words,
  euro amounts with a decimal comma or written out in Spanish ("tres euros con
  sesenta"), and yen in digits or kanji. Other number words are not read: a
  negotiation in another language needs its amounts written as digits.
- It does not change the rules of a conversation under way. One that was begun
  before its scenario had a `logic` block goes on without one.
- An order is read by its words. One said in a way the engine does not know is
  not taken: the bill stays as it is and the character asks. Add the words to
  `frames`, or the name to the item's `phrases`, where players use them.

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
