<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# Pack: Language Café

**License:** CC BY 4.0 — https://creativecommons.org/licenses/by/4.0/

Practice natural language conversations in friendly, everyday settings across
four languages. Build confidence through low-stakes interactions with patient
fictional NPCs who can optionally give gentle language correction.

## Scenarios

| Scenario | Target language | Setting | NPC |
|----------|----------------|---------|-----|
| Coffee at Café Sol | Spanish (es) | Neighbourhood café, Madrid | Rosa García, barista |
| Checking In at Hôtel Lumière | French (fr) | Hotel lobby, Paris | Marie Dupont, receptionist |
| At the Convenience Store | Japanese (ja) | Konbini, Tokyo | Kenji Yamamoto, store clerk |
| Small Talk at the Corner Café | English (en) | Independent café, London | Alex Chen, café regular |

## What each conversation turns on

A model plays the character; it does not keep the score. Each scenario states
its rules in a `logic` block, and the engine applies them in code, the same
way every time. The player reads this summary on the brief, and the debrief
shows how each turn was decided.

- **Coffee at Café Sol** (`spanish_coffee`): The simulator keeps your bill, not Rosa: what you order by name goes on it, and the total she gives is added up in code. The visit ends when you ask for the bill and pay, and it counts if you ordered, asked a question and said por favor or gracias on the way.
- **Checking In at Hôtel Lumière** (`french_travel_checkin`): Marie checks you in step by step: the name on the reservation, the room, the key and breakfast, your questions. What she tells you about the hotel comes from a fixed sheet, and a good check-in is three things said in French: your name, a question, and a polite word.
- **At the Convenience Store** (`japanese_convenience_store`): Kenji rings up exactly what you ask for by name, and the total is added up by the simulator from the shelf prices. A good visit is three things said in Japanese: すみません to get his attention, an item asked for, and a thank-you at the end.
- **Small Talk at the Corner Café** (`english_small_talk`): Alex steers the chat through five small-talk beats: hello, about you, about Alex, plans, goodbye. Whether it counts as a real conversation is a checklist: you asked Alex a question, and you said something about yourself at least twice.

How the block is written: [`docs/scenario-logic.md`](../../../docs/scenario-logic.md).
To see what the rules make of a line, with no model:
`python scripts/logic-play.py packs/official/language-cafe/scenarios/spanish_coffee.yaml "your line"`.

## Correction styles (via difficulty)

How a character handles your mistakes is set by the difficulty you choose on
the brief:

| Difficulty | Correction style | What the character does |
|------------|-----------------|-------------------------|
| Warm-up | None | Never corrects; answers what you meant |
| Standard (default) | Light | Recasts: uses the right form in a natural reply, without pointing out the error |
| Hard | Strict | Replies first, then names one error and its right form, and invites you to try again. That one correction is all the character volunteers |
| Adversarial | None | Leaves mistakes alone and offers no hints, at a native pace |

Each character's `speaking_style` states its rule once per preset, by the
preset's name ("Warm: … Standard: … Hard: …"), because the preset's name is
what the model is shown ("Difficulty preset: hard"). A rule keyed on a setting
the prompt does not show never reaches the model.

Correction is always kind and constructive. The debrief reports on
specific communicative skills — never on the player's worth or real-world
language potential.

## Rubric dimensions

All scenarios share a single rubric covering:

- **Comprehension** — did the player understand and respond on-topic?
- **Appropriateness** — was the register and social convention right for the context?
- **Vocabulary Use** — variety and accuracy of vocabulary for the scenario
- **Repair Strategies** — managing misunderstandings (asking for repetition, paraphrasing)
- **Confidence** — communicative initiative and turn-taking

## Content and safety

- Content rating: **G** — suitable for all audiences
- No dating, romantic, or sexual content by default or by design
- All NPCs are fictional adults; no real people impersonated
- Redirect message stays in the NPC's voice to maintain immersion

## Voice readiness

All scenarios are designed for text-only play in this release. Opening lines,
NPC instructions, and player input handling are all UTF-8 safe and tested with
non-English text. Voice input/output integration is a future milestone.
