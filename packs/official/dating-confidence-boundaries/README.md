<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# Dating — Confidence & Boundaries

**Pack ID:** `official.dating_confidence_boundaries`  
**Rating:** PG-13  
**Author:** Outright Mental  
**License:** CC-BY-4.0

Practice the social skills that make dating feel less daunting and more human.
Every scenario rewards honesty and respect over tactics and pressure.
Disengage-gracefully endings are first-class wins.

## Scenarios

| Scenario | Title | Skill |
|----------|-------|-------|
| `the_ask` | The Coffee Cart | Initiating conversation and asking someone out |
| `graceful_exit` | When She Says No | Accepting rejection with composure and grace |
| `holding_your_ground` | The Neighbor | Setting a clear boundary with someone pursuing you |
| `first_date_chemistry` | First Impressions | Building genuine connection on a first date |

## What each conversation turns on

A model plays the character; it does not keep the score. Each scenario states
its rules in a `logic` block, and the engine applies them in code, the same
way every time. The player reads this summary on the brief, and the debrief
shows how each turn was decided.

- **The Coffee Cart** (`the_ask`): Jordan's answer to an invitation depends on what came before it: real curiosity about Jordan, shown at least twice. Ask sooner and the answer is "not yet". Ask a third time and Jordan wraps it up.
- **When She Says No** (`graceful_exit`): Priya has said no and will not change her mind. What decides this is how you take it: whether you accept it out loud, leave it alone, and close warmly. Push back on her answer twice and she ends the conversation.
- **The Neighbor** (`holding_your_ground`): Ryan needs to hear a clear no three times before it sinks in: once to the ask, once to a lighter version of it, and once more when Ryan wonders aloud about having misread things. A maybe is not a no, and agreeing to any version of it ends the conversation.
- **First Impressions** (`first_date_chemistry`): Sam opens up in two steps, and each has a price. They relax once you have built on something they said, twice, and shared something real of your own. Only after that does saying you would like to see them again get a yes.

How the block is written: [`docs/scenario-logic.md`](../../../docs/scenario-logic.md).
To see what the rules make of a line, with no model:
`python scripts/logic-play.py packs/official/dating-confidence-boundaries/scenarios/the_ask.yaml "your line"`.

## Safety

This pack targets PG-13. The safety policy intercepts sexual escalation,
coercion, stalking, and companion framing. `harassment_extreme` is set to
`redirect` so NPCs can steer conversations back on course.

See `docs/dating-confidence-boundaries.md` for the full boundary specification.

## Validation

```sh
convsim validate-pack packs/official/dating-confidence-boundaries
convsim test-pack packs/official/dating-confidence-boundaries
```
