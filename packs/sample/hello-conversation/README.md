<!-- SPDX-License-Identifier: CC0-1.0 -->
# Hello Conversation (Sample Pack)

A **minimal sample pack** for learning the Creator Workbench. It contains
one scenario, one NPC, one rubric, one safety policy, and one smoke test —
the smallest complete pack that demonstrates every required file type.

**Licence: CC0-1.0 (public domain).** No conditions. Fork it, strip it,
rename everything, and use it as the skeleton for your own pack.

## What is inside

| File | Purpose |
|------|---------|
| `manifest.yaml` | Pack identity, content rating, safety reference, and entry scenario list |
| `scenarios/friendly_introduction.yaml` | The conversation: a networking event introduction |
| `npcs/sam_chen.yaml` | The NPC: Sam Chen, a software developer |
| `rubrics/introduction_rubric.yaml` | Two-dimension scoring rubric |
| `safety/hello_safety.yaml` | G-rated safety policy |
| `tests/smoke_friendly_introduction.yaml` | Smoke test that runs in CI without a model |

## What each conversation turns on

A model plays the character; it does not keep the score. Each scenario states
its rules in a `logic` block, and the engine applies them in code, the same
way every time. The player reads this summary on the brief, and the debrief
shows how each turn was decided.

- **The Friendly Introduction** (`friendly_introduction`): Sam stays polite and a little reserved until two things have happened: you have introduced yourself, and you have asked about Sam. After that it is a real conversation, and it counts as a success if you also shared one specific thing about yourself.

How the block is written: [`docs/scenario-logic.md`](../../../docs/scenario-logic.md).
To see what the rules make of a line, with no model:
`python scripts/logic-play.py packs/sample/hello-conversation/scenarios/friendly_introduction.yaml "your line"`.

## How to use it

**In the Creator Workbench:**

```
1. Navigate to the Creator Workbench (http://127.0.0.1:7354/workbench).
2. Click "Import Pack (.zip)" in the Packs panel.
3. Select a zip of this directory, or paste the folder into packs/local-dev/.
4. The pack appears under Local Dev — click it and start editing.
```

**CLI:**

```sh
# Copy the sample pack into local-dev and start editing
cp -r packs/sample/hello-conversation packs/local-dev/my-new-pack

# Validate your edits
convsim validate-pack packs/local-dev/my-new-pack/

# Run the smoke test
convsim test-pack packs/local-dev/my-new-pack/
```

## Next steps

- [Scenario authoring guide](../../../docs/scenario-authoring.md) — full
  step-by-step tutorial that builds a pack from scratch using the Workbench.
- [Pack validation reference](../../../docs/pack-validation.md) — error codes,
  smoke tests, golden transcript tests, and CI integration.
- [Official quality bar](../../../docs/official-pack-quality-bar.md) — what
  makes a pack ready to submit as an official pack.
