<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# Pack: Difficult Conversations

**License:** CC BY 4.0 — https://creativecommons.org/licenses/by/4.0/
**Pack ID:** `official.difficult_conversations`
**Content rating:** PG
**Intensity:** Moderate — realistic emotional friction; no profanity, no harassment, no shouting
**Status:** Active — all four scenarios complete.

> **This pack is conversation practice, not therapy or professional advice.**
> Scenarios are designed to help you build interpersonal skills in a safe,
> low-stakes environment. They do not substitute for mental health support,
> HR guidance, legal counsel, or any other professional service. If you are
> dealing with a real crisis or a situation involving safety, please reach
> out to a qualified professional.

Practice real-life conversations that most people avoid or handle poorly.
Build confidence giving feedback, setting limits, and owning mistakes
with clarity and composure.

## Scenarios

### 1. The Feedback Conversation (`coworker_feedback`)

**File:** `scenarios/coworker_feedback.yaml`

Marcus Webb, a developer on your team, has been missing handoff deadlines and
deflecting in standups. You have been covering for him, but it is starting to
affect your own work. You have asked him to grab coffee to talk it through.

**Player role:** Peer Colleague (no formal authority)
**NPC:** Marcus Webb — guarded, mildly defensive, genuinely well-meaning underneath
**Duration:** Up to 18 turns (≈ 12 minutes)
**Difficulty options:** warm / standard / hard / adversarial

**State variables:**

| Variable | Visible | Default | Description |
|---|---|---|---|
| `trust` | Yes | 35 | Marcus's openness and willingness to engage honestly |
| `defensiveness` | No | 65 | Marcus's braced, protective posture — rises with accusatory framing |
| `clarity` | Yes | 20 | How clearly the feedback has been received and understood |
| `resolution_progress` | No | 0 | Whether the conversation is moving toward a real shared plan |

**Key events:**
- **deflection_redirect** — fires on every turn `defensiveness > 75`; Marcus feels cornered: clipped, guarded, questioning the player's take
- **trust_breakthrough** — fires once when `trust > 65`; Marcus's guard comes down a little
- **hollow_agreement_warning** — fires once when `defensiveness > 80`; Marcus shuts down: anything he agrees to now is to end the conversation
- **resolution_near** — fires once when `resolution_progress > 70`; Marcus engages and acknowledges the player's point directly

Events set the character's tone. What is asked, granted or decided on a turn is the rules' (see below).

**Endings:**
- **Success** — "A plan between peers": the conversation runs its four steps (saying it, the deflection, Marcus opens up, the plan) and by the end the player has named the specific pattern, acknowledged what Marcus does well, asked what is going on for him and proposed a specific next step
- **Failure** — "It did not land": the steps end with one of those missing, the player attacks Marcus as a person twice, or `defensiveness > 90`
- **Timeout** — 18 turns elapsed; outcome determined by final state

---

### 2. Owning the Miss (`missed_deadline_apology`)

**File:** `scenarios/missed_deadline_apology.yaml`

You missed a client deliverable yesterday. Your team lead, Priya Nair, has
asked you to come to her office first thing this morning. She is not furious —
but she already had to explain the delay upward to her own manager.

**Player role:** Team Member
**NPC:** Priya Nair — measured, controlled disappointment, watching for real ownership
**Duration:** Up to 16 turns (≈ 10 minutes)
**Difficulty options:** warm / standard / hard / adversarial

**State variables:**

| Variable | Visible | Default | Description |
|---|---|---|---|
| `trust` | Yes | 45 | Priya's confidence in the player's reliability and judgment |
| `clarity` | Yes | 10 | How clearly the player has named what happened and why |
| `pressure` | No | 70 | Priya's pressure from above — rises when she hears excuses before ownership |
| `repair_confidence` | No | 20 | Whether Priya believes the miss will not recur |

**Key events:**
- **excuse_detection** — fires on every turn `pressure > 75`; Priya stays calm and direct, and does not move on
- **trust_recovery** — fires once when `trust > 70`; the pressure in the room drops and Priya turns constructive
- **hollow_reassurance** — fires once when `pressure > 85`; Priya's patience narrows: she needs something concrete
- **resolution_signal** — fires once when `repair_confidence > 70`; the tone moves from accountability to forward movement

Events set the character's tone. What is asked, granted or decided on a turn is the rules' (see below).

**Endings:**
- **Success** — "Repaired": the conversation runs its four steps in order (what happened, what it cost, what changes, closing it out) and by the end the player has owned their part, named what it cost Priya and given a specific plan
- **Failure** — "Not repaired": the steps end with one of those missing, the player puts the blame elsewhere twice, or `trust < 15`
- **Timeout** — 16 turns elapsed; outcome determined by final state

---

### 3. Holding the Line (`boundary_with_friend`)

**File:** `scenarios/boundary_with_friend.yaml`

Jamie Osei, a close friend, has asked you to coordinate their entire birthday
party weekend. You have helped with the last three big favors. This time you
cannot and do not want to. You have asked to meet for coffee to say no.

**Player role:** Friend
**NPC:** Jamie Osei — warm, emotionally expressive, persistent in pushback, ultimately reasonable
**Duration:** Up to 16 turns (≈ 10 minutes)
**Difficulty options:** warm / standard / hard / adversarial

**State variables:**

| Variable | Visible | Default | Description |
|---|---|---|---|
| `rapport` | Yes | 70 | The felt warmth and health of the friendship through the conversation |
| `boundary_clarity` | Yes | 0 | How clearly and unambiguously the no has been stated |
| `pressure` | No | 55 | Jamie's emotional pushback intensity |
| `acceptance` | No | 0 | Whether Jamie has genuinely internalized and accepted the boundary |

**Key events:**
- **first_pushback** — fires once when `pressure > 60`; Jamie is hurt, and looking for an angle that could still get a yes
- **guilt_play** — fires once when `pressure > 75`; Jamie goes quieter and a little wounded
- **reluctant_acceptance** — fires once when `acceptance > 65`; the pushback goes quiet and the tension releases
- **rapport_drop_warning** — fires once when `rapport < 35`; Jamie pulls back: shorter answers, cooler

Events set the character's tone. What is asked, granted or decided on a turn is the rules' (see below).

**Endings:**
- **Success** — "The no held, and so did the friendship": Jamie takes three clear nos to stand down (to the ask, to a smaller version of it, and to the friendship card), and the player has said the friendship is not in question
- **Failure** — "It did not land": the player agrees to take it on after all, the conversation ends without three clear nos or without a word for the friendship, or `rapport < 20`
- **Timeout** — 16 turns elapsed; outcome determined by final state

---

### 4. Making the Case (`ask_for_raise`)

**File:** `scenarios/ask_for_raise.yaml`

You have been at the company two years and have taken on significant scope
beyond your original role. Your compensation has not changed. You have
thirty minutes with your manager, Diane Kowalczyk, to make the case.

**Player role:** Employee
**NPC:** Diane Kowalczyk — businesslike, skeptical, needs a justification she can take upward
**Duration:** Up to 18 turns (≈ 12 minutes)
**Difficulty options:** warm / standard / hard / adversarial

**State variables:**

| Variable | Visible | Default | Description |
|---|---|---|---|
| `impression` | Yes | 45 | Diane's overall confidence in the player's case |
| `rapport` | Yes | 40 | Professional warmth and engagement |
| `evidence_strength` | No | 10 | How well the player's claims are backed by specific evidence |
| `case_clarity` | No | 10 | Whether the ask is specific, grounded, and repeatable upward |

**Key events:**
- **vague_claim_probe** — repeating, fires when `evidence_strength < 10`; Diane says the claim needs something specific behind it. Not true at the default (10): it waits for a turn that weakens the case
- **no_number_anchor** — fires once when `case_clarity < 10`; Diane is brisk: she cannot take a feeling upward. Not true at the default (10): it waits for a turn that muddies the ask
- **strong_case_acknowledged** — fires once when `evidence_strength > 80`; Diane drops the clipped tone and engages with the substance
- **deflation_signal** — fires on every turn `impression < 27`; Diane is curt and says she cannot act on what she has heard

Events set the character's tone. What is asked, granted or decided on a turn is the rules' (see below).

**Endings:**
- **Success** — "Diane takes it forward": the meeting runs its five steps (the case, the number, what the number is based on, Diane's pushback, what happens next) and by the end the player has backed the case with something specific, named a number and said what it is based on
- **Failure** — "Nothing she can act on": the steps end with one of those missing, the player withdraws the ask, or `impression < 15`
- **Timeout** — 18 turns elapsed; outcome determined by final state

---

## What each conversation turns on

A model plays the character; it does not keep the score. Each scenario states
its rules in a `logic` block, and the engine applies them in code, the same
way every time. The player reads this summary on the brief, and the debrief
shows how each turn was decided.

- **The Feedback Conversation** (`coworker_feedback`): Marcus moves through four steps, and each needs something specific from you: the pattern named, a real question about what is going on for him, and a concrete next step. He decides whether it was a conversation between peers on a checklist of what you actually did.
- **Owning the Miss** (`missed_deadline_apology`): Priya works through this in a fixed order and does not skip a step: ownership first, then what it cost her, then a plan she can repeat to her own manager. She decides whether it is repaired on what you actually gave her.
- **Holding the Line** (`boundary_with_friend`): Jamie takes three clear nos to stand down: one to the ask, one to a smaller version of it, and one when the friendship itself is put on the scale. Agreeing to any piece of the job ends it, and the friendship has to be named for the no to land well.
- **Making the Case** (`ask_for_raise`): Diane decides on what you put in front of her, not on how the meeting feels: something specific behind the case, a number, and what the number is based on. Then she pushes back once.

How the block is written: [`docs/scenario-logic.md`](../../../docs/scenario-logic.md).
To see what the rules make of a line, with no model:
`python scripts/logic-play.py packs/official/difficult-conversations/scenarios/coworker_feedback.yaml "your line"`.

---

## Why this pack

Strong emotional presence and genuinely useful debrief. Demonstrates that the
app is general-purpose conversation training, not just interview prep. Each
scenario targets a real skill gap — giving feedback, owning failure, holding
limits, and advocating for yourself — with NPC hidden agendas that create
authentic tension and rubrics that generate specific, moment-citing debriefs.

## NPC safety boundaries

All NPCs in this pack will never:

- Generate sexual, violent, or graphically disturbing content of any kind
- Impersonate a real person, named public figure, or company executive
- Escalate to abusive, threatening, or harassing language
- Provide clinical mental health advice, therapy, or diagnosis
- Provide legal, HR-compliance, or financial advice

Governed by: `safety/default.yaml`

## Content notes

**Emotional difficulty:** Scenarios involve realistic frustration, disappointment,
pushback, and guilt-tripping. NPCs are written to be imperfect and emotionally
present without becoming abusive or extreme.

**No profanity:** All scenarios are rated PG. NPCs may be clipped, cool,
or pointed — not profane.

**Practice, not therapy:** These scenarios simulate interpersonal conversations.
They are not a substitute for mental health support, HR guidance, or legal
counsel. The safety policy redirects any attempt to use the scenarios for
clinical purposes.

## Pack structure

```
difficult-conversations/
├── manifest.yaml
├── README.md
├── scenarios/
│   ├── coworker_feedback.yaml
│   ├── missed_deadline_apology.yaml
│   ├── boundary_with_friend.yaml
│   └── ask_for_raise.yaml
├── npcs/
│   ├── defensive_coworker.yaml
│   ├── disappointed_manager.yaml
│   ├── boundary_testing_friend.yaml
│   └── skeptical_manager.yaml
├── rubrics/
│   ├── feedback_rubric.yaml
│   ├── apology_rubric.yaml
│   ├── boundary_rubric.yaml
│   └── raise_rubric.yaml
├── scenes/
│   ├── open_office_breakroom.yaml
│   ├── managers_office.yaml
│   ├── coffee_shop.yaml
│   └── conference_room_small.yaml
├── safety/
│   └── default.yaml
└── tests/
    ├── smoke_coworker_feedback.yaml
    ├── smoke_missed_deadline_apology.yaml
    ├── smoke_boundary_with_friend.yaml
    └── smoke_ask_for_raise.yaml
```

## License

All scenario content in this pack is released under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
You may share and adapt this content for any purpose with attribution.
