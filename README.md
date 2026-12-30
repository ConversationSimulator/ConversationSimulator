[![CI](https://github.com/ConversationSimulator/ConversationSimulator/actions/workflows/ci.yml/badge.svg)](https://github.com/ConversationSimulator/ConversationSimulator/actions/workflows/ci.yml)
[![Release](https://github.com/ConversationSimulator/ConversationSimulator/actions/workflows/release.yml/badge.svg)](https://github.com/ConversationSimulator/ConversationSimulator/actions/workflows/release.yml)

<!-- SPDX-License-Identifier: CC-BY-4.0 -->
<img src="docs/assets/brand/ConversationSimulatorIcon.svg" alt="" width="96" height="96">

# Conversation Simulator

> The simulator for conversations.

**[conversationsimulator.com](https://conversationsimulator.com)** &nbsp;·&nbsp;
**[Documentation](https://docs.conversationsimulator.com)** &nbsp;·&nbsp;
**[Download](https://conversationsimulator.com/download/)**

Practice interviews, negotiations, language, and difficult social situations with AI
NPCs — running **100% on your computer**, no account, no cloud, no telemetry.

![One turn of "The Used Car Deal" in Conversation Simulator, in real time. The player types that they have two other cars to see and are ready to walk away. About a second later the salesman, Ray Kowalski, begins to answer: "My final offer is $13,900 out the door with four new tires." Beside the conversation the What decides this panel follows: Ray's price goes from $14,200 to $13,900, marked Final offer, and "Brought up walking away" is ticked.](docs/assets/demo.gif)
<!-- Captured from a real session on Qwen3 4B, the local model the store builds ship. Capture
     environment and the command that remakes every asset here: docs/screenshots.md -->

```
Scenario: The Used Car Deal  ·  Everyday Negotiation pack
You:    "We're close, but I have two other cars to see this afternoon, and I'm ready to
         walk away if this is where we stop."
Ray:    "Alright, I understand you're looking at other options. My final offer is $13,900
         out the door with four new tires. That's my price — no higher, no lower."
Rules:  Walking away was a reason he had not heard yet, so $14,200 became $13,900.
        His floor is $13,800. You learn that in the debrief, not before.
```

---

## Why this exists

Every AI conversation coach on the market — interview prep, sales roleplay, speaking
coaches, VR soft-skills training — runs in the cloud. But the conversations people most
need to rehearse (firing someone, the salary ask, the breakup, the visa interview) are
exactly the ones they least want on somebody else's server. Conversation Simulator is the
missing intersection: a **structured practice game** (live scenario state, events, scoring,
debrief) with **100% local inference** (no account, no cloud, no telemetry), in the
**open** (Apache-2.0) — heir to a sixty-year lineage that runs from ELIZA through Monkey
Island's insult sword-fighting to Façade, finally buildable because local LLMs dissolved
the authoring wall those earlier systems hit.

> The full analysis — lineage, competitive field, and the business-model precedents from
> Dwarf Fortress to Shattered Pixel Dungeon: **[docs/landscape.md](docs/landscape.md)**

---

## What decides the conversation

A language model plays the character. It does not keep the score. Each scenario states
its rules, and the engine applies them on every turn:

- **The engine reads the figure.** "Thirteen five", "$13,500" and "can you knock off two
  grand?" are worked out and compared in code, so a lowball is never taken for a raise.
- **It decides what happens next.** Ray comes down one step for a better offer or for a
  reason he has not heard yet, and for nothing else. The model is told the figure and
  finds the words.
- **It checks the reply before you see it.** A line with a price nobody gave, a deal nobody
  made or a bill that does not add up is written again, or replaced by the scenario's own.
- **It shows its work.** *What decides this* sits beside the conversation. The debrief lists
  the rules, what each turn earned, and what the other side was keeping back.

Interviews, apologies, café orders and first dates have rules too: what has to be said, what
counts as saying it, what the order comes to. Every official scenario declares them, except
the scripted tutorial.

> How it works, and how to write the rules of your own scenario:
> [docs/scenario-logic.md](docs/scenario-logic.md)

---

## Talk, hands off the keyboard

Sit back and speak. When you stop, a timer counts up to 3 seconds where you can see it. Go
on talking and it starts over, so a pause to think does not end your turn. When it runs out
your words are sent, and the other person thinks and answers out loud. Then it is your turn
again. There is nothing to press between the opening line and the end.

- **They are not interrupted by accident.** The microphone is off while they think and speak.
- **Prices are heard the way people say them.** "Thirteen eight" is $13,800.
- **The wait is yours to set**, from 2 to 5 seconds, and you can choose to check your words
  before they are sent.
- **Push-to-talk and typing** are there in every conversation.

Listening (Whisper) and speaking (Kokoro) both run on your computer. The Steam and Microsoft
Store builds include them. In a build from source, one button installs them.

> [docs/voice-setup.md](docs/voice-setup.md)

---

## Screenshots

| Screen | What you see |
|--------|-------------|
| [![Conversation Simulator home screen. Start a conversation, at the top, shows five cards — The Behavioral Interview, The Used Car Deal, Making the Case, The Coffee Cart and Coffee at Café Sol — each with its pack, a summary, the role you play, a length and a Start button, and a sixth tile reading See all 20 conversations. Below are buttons to create a scenario, install a model, import a pack, and open the workbench guide and the docs, then Your training, a three-scenario Training plan, and the Status panel: AI engine Ready, AI model qwen3-4b-instruct-2507-q4_k_m.gguf, Voice input and Voice output Ready, Network required to play No, and Packs 6 installed.](docs/assets/screenshots/01-home.png)](docs/assets/screenshots/01-home.png) | **Home** — five good ones to begin with, and what is running |
| [![Scenario Library filtered by the search word "negotiation": four scenarios in one pack. Rating, language, difficulty and tag filters and a Voice only checkbox sit beside the search box. The Everyday Negotiation pack, with Open folder and Validate pack buttons, lists The Defective Product Refund, The Lease Renewal, The Scope Creep Conversation and The Used Car Deal. Each card carries a summary, chips for content rating, player role, length, voice support, language, difficulty and tags, and a Launch button.](docs/assets/screenshots/02-scenario-library.png)](docs/assets/screenshots/02-scenario-library.png) | **Scenario Library** — search and filter installed packs |
| [![The conversation screen three turns into "The Used Car Deal", under a "Something changed: Ray respects how well prepared you are" banner. The Conversation meters read Deal progress 72 (up 24 this turn) and Concession level 75 (up 25). In the transcript the player cites comparable sales and goes to $13,300, Ray Kowalski says $14,600, the player offers cash and $13,500, and Ray says $14,200. On the right, under Ray's card and the scene, the What decides this panel sets the figures side by side — Ray Kowalski's price $14,200, Your offer $13,500, Your target $14,000 — above a list of what counts: Cited comparable sales and Offered cash are ticked, Brought up walking away is not.](docs/assets/screenshots/03-conversation.png)](docs/assets/screenshots/03-conversation.png) | **Conversation** — what they say on the left, what decides the price on the right |
| [![The same scenario played by voice. The reply box reads "Still talking? Carry on. Ray Kowalski answers after 3 s of quiet." beside a ring and a count that stands at 1.3 s of 3 s, with a level bar and Pause listening, Send now and Start over buttons. A text box and the Hands-free, Listening settings and Text only controls sit under it. In the transcript above, the player's spoken line reads "I like the car, but 15,500 is more than it's worth to me. I'll give you 13,000." and Ray answers with $15,000, which is the price the What decides this panel shows.](docs/assets/screenshots/07-hands-free.png)](docs/assets/screenshots/07-hands-free.png) | **Hands-free voice** — stop talking and the count runs; go on talking and it starts over |
| [![Session Debrief for The Used Car Deal: 79 out of 100, a Success badge, five turns. Under a written summary, How this was decided says "You agreed $13,900, the best figure Ray Kowalski had to give." It then lists the rules; what each turn earned, from "Your first offer, $13,000. Ray Kowalski came down to $15,000." to "You accepted $13,900."; the three reasons the rules were looking for, each with its turn; and the figures, where the steps, the last offer and the $13,800 Ray would never go past are marked "kept back until now".](docs/assets/screenshots/04-debrief.png)](docs/assets/screenshots/04-debrief.png) | **Debrief** — the score, the rules, and what the other side was keeping back |
| [![Creator Workbench. A green "Pack is valid" banner sits above a two-column layout. On the left, the pack list — six official packs and an editable local-dev copy of Everyday Negotiation — sits above that copy's file tree, with scenarios/used_car_negotiation.yaml selected. On the right, Edit and Test Chat tabs sit over a YAML editor showing that scenario's logic block — its summary and the rules the debrief explains — with YAML and Form editor toggles, a Save button and an Export .zip button.](docs/assets/screenshots/05-creator-workbench.png)](docs/assets/screenshots/05-creator-workbench.png) | **Creator Workbench** — edit packs in YAML, rules included, and validate as you go |
| [![Model Manager. "Set up your model" offers three cards: the recommended Qwen3 4B Instruct 2507 Q4_K_M (2.5 GB, Apache-2.0, requires 4 GB VRAM, tagged Fast with an expected 0.8 to 2.4 second time to first token on the recommended tier), marked Installed and ready; a model already installed in local Ollama; and a GGUF file already on the machine.](docs/assets/screenshots/06-model-manager.png)](docs/assets/screenshots/06-model-manager.png) | **Model Manager** — install one, or bring your own |

> Real captures of real sessions on Qwen3 4B, the local model the store builds ship, on a
> Windows laptop with a graphics card. The recording above plays in real time.
> [docs/screenshots.md](docs/screenshots.md) records the capture environment, the alt
> text for every image, and the one command that remakes them.

---

## Quickstart

```bash
git clone https://github.com/ConversationSimulator/ConversationSimulator
cd ConversationSimulator
./scripts/setup.sh     # check env, install packages, create ~/.convsim/
./scripts/dev.sh       # start all services
```

Then open **http://127.0.0.1:7354** in your browser.

**Windows:** use `scripts\setup.ps1` and `scripts\dev.ps1` instead.

The recommended starter model is **Qwen3 4B Instruct 2507 Q4\_K\_M** (~2.5 GB,
Apache-2.0). Store builds include it; built from source, the app offers to
download it on first launch. Every other model is a download you choose.

> Full install guide: [docs/install.md](docs/install.md) &nbsp;·&nbsp;
> Troubleshooting: [docs/troubleshooting.md](docs/troubleshooting.md)

---

## Your first scenario

1. Complete the quickstart above.
2. On the home screen, press **Start** on one of the five conversations, or pick
   from all of them in the library.
3. Read the brief: your objective, and how the conversation is decided. Press
   **Start conversation**, then type, or talk if voice is installed.
4. When the conversation ends, open the debrief: the score, the rules that decided
   it, and coaching notes, all made on your computer.
5. Adjust difficulty or edit the scenario YAML and run it again.

---

## Starter scenario packs

| Pack | Scenarios |
| ---- | --------- |
| **Job Interview Basics** | Behavioral, hostile executive, blue-collar trade, stretch role |
| **Everyday Negotiation** | Used car, apartment lease, freelance scope, customer service refund |
| **Language Café** | Spanish coffee shop, French hotel check-in, Japanese convenience store, English small talk |
| **Difficult Conversations** | Coworker feedback, missed-deadline apology, boundary with a friend, ask for a raise |
| **Dating — Confidence & Boundaries** | Asking someone out, accepting a no, turning down a neighbor, a first date |

**First Words**, a scripted tutorial of 3 to 5 minutes, ships alongside them
and needs no model download. The app imports every pack in `packs/official/`
when it starts.

The scenario packs are CC BY 4.0 and the First Words tutorial is Apache-2.0.
Fork them, remix them, or create your own from scratch.

---

## Building a scenario pack

A pack is a folder of YAML files — no code, no build step, no compilation.

```
packs/
  my-pack/
    manifest.yaml          # pack id, title, author, content rating
    scenarios/
      my_scenario.yaml     # opening line, goals, rules, state variables, events
    npcs/
      my_npc.yaml          # persona, tone, backstory, goals
    rubrics/
      my_rubric.yaml       # scoring dimensions and weights for the debrief
    safety/
      my_policy.yaml       # content categories and per-category actions
    scenes/
      my_scene.yaml        # visual and atmospheric context
```

The fastest way to build a pack is the **Creator Workbench** (in the app
navigation). Copy an official pack, edit the YAML files, validate with one
click, quick-test in the browser, and export a shareable `.zip` — all
without leaving the browser.

**New to pack authoring?** `packs/sample/hello-conversation/` is a
minimal one-scenario sample pack (CC0-1.0, public domain) with every
required file type and inline comments explaining each field. Copy it into
`packs/local-dev/` and start editing — or import its zip in the Creator
Workbench.

Minimal `scenarios/my_scenario.yaml`:

```yaml
schema_version: "0.1"
scenario_id: my_scenario
title: My First Scenario
summary: A one-line description of the situation the player faces.
player_role:
  label: Your Role
  brief: What the player is trying to accomplish in this conversation.
npc:
  ref: ../npcs/my_npc.yaml
rubric:
  ref: ../rubrics/my_rubric.yaml
duration:
  max_turns: 12
opening:
  npc_says: "Let's begin."
goals:
  player_visible:
    - "Reach a clear agreement without giving up your core need"
state:
  variables:
    rapport:
      min: 0
      max: 100
      default: 50
      visibility: visible
      max_delta_per_turn: 15
```

Give it rules the engine enforces with a [`logic` block](docs/scenario-logic.md), and
add events, endings, difficulty modifiers, and extra rubric dimensions as you go.
The JSON Schema in `schemas/` validates everything at import time.

> Sample pack: [packs/sample/hello-conversation/](packs/sample/hello-conversation/) &nbsp;·&nbsp;
> Creator workbench tutorial: [docs/scenario-authoring.md](docs/scenario-authoring.md) &nbsp;·&nbsp;
> Pack validation: [docs/pack-validation.md](docs/pack-validation.md) &nbsp;·&nbsp;
> Official quality bar: [docs/official-pack-quality-bar.md](docs/official-pack-quality-bar.md)

---

## Local-first promise

> Conversation Simulator does not send your conversations, audio, prompts,
> transcripts, or model outputs to any server during play.

| What | Where it runs |
| ---- | ------------- |
| LLM inference | Local model via llama.cpp — stays on your machine |
| Scenario rules | Plain code in the engine — the model never decides a price, a count or an ending |
| Speech-to-text | Whisper, on your machine — no audio is uploaded |
| Text-to-speech | Kokoro voices, on your machine — spoken sentences are cached on disk |
| Transcripts | SQLite in the `db/` folder of the app's [data folder](docs/install.md#data-locations), never uploaded |
| Telemetry | None — `telemetry_enabled` defaults off and the MVP ships no telemetry subsystem |
| Model downloads | Only when you explicitly request them; license shown before every download |

All services bind to `127.0.0.1`. Nothing is reachable from other machines by default.

Verify the offline guarantee at any time:

```bash
npx convsim offline-smoke-test packs/official/job-interview-basic
```

The command runs a scripted conversation with a fake runtime and confirms no
outbound TCP connection was made. It exits nonzero with an actionable error if
any subsystem attempts to reach an external host.

> Full data policy: [docs/privacy.md](docs/privacy.md) &nbsp;·&nbsp;
> Network security: [docs/network-security.md](docs/network-security.md)

---

## Architecture

Everything runs on your machine and, by default, listens only on localhost.
The browser never talks to the internet.

```
┌──────────────────────────────────────────────────────────────┐
│                        Your machine                          │
│                                                              │
│  Web UI (React)                                              │
│  :7354 Vite dev server in a source build;                    │
│  the desktop app shows it in its own window                  │
│       │  HTTP REST + WebSocket (localhost only)              │
│       ▼                                                      │
│  convsim-core  :7355  (Python / FastAPI)                     │
│       │                   SQLite  <data folder>/db/          │
│   ┌───┴──────────────┐                                       │
│   ▼                  ▼                                       │
│  :7356              no port                                  │
│  LLM                speech-to-text and text-to-speech        │
│  llama-server       sherpa-onnx (Whisper, Kokoro)            │
└──────────────────────────────────────────────────────────────┘
```

| Component | Port | Responsibility |
| --------- | ---- | -------------- |
| Web UI | 7354 | Browser UI. The Vite dev server serves it in a source build; the desktop app loads it into its own window and opens no port for it |
| convsim-core | 7355 | Scenario engine: rules, state and scoring. REST API, WebSocket |
| llama-server | 7356 | Local LLM, a process convsim-core starts |
| sherpa-onnx | none | Voice: Whisper turns speech into text and Kokoro speaks the character's lines. convsim-core runs it as a short process for each request |

> Architecture deep-dive: [docs/architecture.md](docs/architecture.md) &nbsp;·&nbsp;
> Runtime adapters: [docs/runtime-adapters.md](docs/runtime-adapters.md)

---

## Model requirements

Store builds include the starter model. Every other model is a download you choose, and
the app shows its license and size first.

| Model | Size | VRAM | License | Role |
| ----- | ---- | ---- | ------- | ---- |
| Qwen3 1.7B Instruct Q8\_0 | 1.8 GB | 3 GB+ | Apache-2.0 | Lightweight (smallest; expect less consistent characters) |
| Qwen3 4B Instruct 2507 Q4\_K\_M | 2.5 GB | 4 GB+ | Apache-2.0 | Starter (what **Set me up** installs) |
| Qwen3 8B Instruct Q4\_K\_M | 5.0 GB | 6 GB+ | Apache-2.0 | Standard (recommended for most) |
| Qwen3 14B Instruct Q4\_K\_M | 9.0 GB | 10 GB+ | Apache-2.0 | High quality |
| Mistral Small 3.1 24B Q4\_K\_M | 14.3 GB | 16 GB+ | Apache-2.0 | High quality, long context |

You can also load any llama.cpp-compatible GGUF file from your own filesystem.
The full model registry with checksums is in `model-registry/registry.yaml`.

> Local models guide: [docs/local-models.md](docs/local-models.md)

---

## Safety

Every session runs through a layered safety system before and after the model is called.

- Two categories are **global and cannot be disabled by any pack**: content
  involving minors in a romantic or sexual context always stops the session;
  self-harm crisis language always stops the session and surfaces real crisis resources.
- Input is checked deterministically before the NPC runtime is invoked.
- Packs are **declarative YAML only** — no executable code. The validator blocks
  scripts, binary files, symlink attacks, and prompt-injection patterns at import time.
- Community packs can tighten safety rules for their scenario; they cannot weaken
  the global non-overridable rules.
- Content cap: the platform supports G, PG, and PG-13 ratings. Nothing above PG-13
  is permitted in any pack.

> Full safety policy: [docs/safety-policy.md](docs/safety-policy.md)

---

## Roadmap

| Milestone | Goal | Status |
| --------- | ---- | ------ |
| 0 | Monorepo skeleton, dev setup, official scenario packs | Complete |
| 1 | Text-only local simulator (browser UI + Python backend + local LLM) | Complete |
| 2 | Scenario pack system (import, validate, browse community packs) | Import, export and validation complete; in-app community pack browser planned ([#465](https://github.com/ConversationSimulator/ConversationSimulator/issues/465)) |
| 3 | Local voice input (Whisper speech-to-text) | Complete: hands-free or push-to-talk |
| 4 | Local voice output (TTS with Kokoro / sherpa-onnx) | Complete: a voice for each character |
| 5 | Polished playable alpha | Complete (v0.1.0-alpha.1); v0.4.0 is the first public demo |

**[ROADMAP.md](ROADMAP.md)** — MVP acceptance criteria, build order, what is
deliberately out of scope, and links to the acceptance criteria and docs.

> [Delivery board](https://github.com/orgs/outrightmental/projects/12) — every issue ever shipped, in phases &nbsp;·&nbsp;
> [GitHub Milestones](https://github.com/ConversationSimulator/ConversationSimulator/milestones) &nbsp;·&nbsp;
> [Full specification](docs/SPEC.md) &nbsp;·&nbsp;
> [Post-alpha issues](docs/post-alpha-issues.md)

### How it's distributed

Conversation Simulator is **free and open source, and fairly priced**:

- **GitHub — free.** Clone this repository, build it with the quickstart above,
  and run it at no cost. The engine and the First Words tutorial are Apache-2.0,
  and the official scenario packs are CC BY 4.0.
- **Steam — $9.99.** The [Steam edition](https://store.steampowered.com/app/4963030/Conversation_Simulator/) is the
  same software, packaged: signed, notarized, auto-updating.
  The price funds continued development; it does not unlock anything the source
  build lacks. The Steam edition makes the same local-first guarantee as the
  open-source build.
- **Microsoft Store — $9.99 (Windows).** The same full edition for Windows,
  installed and updated by the Microsoft Store, without Steam's features
  (achievements, Workshop, DLC). It is
  [on the Microsoft Store](https://apps.microsoft.com/detail/9NTNF4X3GQ95).
- **Steam demo — free.** A [demo edition](docs/steam-next-fest-demo.md) of the
  Steam build — five curated conversations, with the AI model and the voices in
  the install — ships as a separate free Steam app for Steam Next Fest. Everything
  you practise in it carries over to the full game.
- **Premium scenario-pack DLC — Steam only.** First-party expansion packs beyond
  the free official ones are developed in a separate **private** repository
  and sold as paid Steam DLC. Their content is never in this public repository.
  See [docs/DLC_MODEL.md](docs/DLC_MODEL.md) for the private-repo → Steam-DLC
  contract. The open core never shrinks: nothing that ships free is relocked as DLC.

This free-on-GitHub, fairly-priced-on-Steam pattern has a strong track record — Dwarf
Fortress, Shattered Pixel Dungeon, Mindustry, Aseprite — and the reasoning behind it is
laid out in [docs/landscape.md](docs/landscape.md#business-model-precedents).

The Steam edition's documents in this repository:

| Document | Purpose |
|----------|---------|
| [docs/STEAM_ROADMAP.md](docs/STEAM_ROADMAP.md) | Release principles and release train (Stages 1–5) |
| [docs/STEAM_INTEGRATION.md](docs/STEAM_INTEGRATION.md) | Steam API bridge, Steam Cloud exclusions, achievements, stats, rich presence |

### What this repository is, and how it is released

This repository is the software, and only the software: the app, its engine,
the official packs and the documentation. The website, the store listings and
everything that builds, signs and ships the store editions are kept elsewhere.

- **It sends no metrics of any kind.** No telemetry, no analytics, no crash
  reports, no usage pings — not from the app, and not from anything built out
  of this repository. See the [local-first promise](#local-first-promise).
- **A release here is a tag and its notes.** When a `v*` tag is pushed, the
  [Release workflow](.github/workflows/release.yml) checks the code at the tag
  and publishes a GitHub release carrying that version's section of
  [RELEASE\_NOTES.md](RELEASE_NOTES.md). It attaches no binaries, and this
  repository holds no store or signing credential.
- **The studio builds and ships from there.** Outright Mental's separate,
  private pipeline picks up each published release, builds it from the tag,
  signs it and takes it to the stores. The steps on this side are in
  [docs/release-checklist.md](docs/release-checklist.md).

---

## Beta testing

Running a pre-release build?  Use **Support → Report a problem** in the app to
assemble a redacted diagnostics bundle and open a pre-filled GitHub issue — all
in under a minute, nothing uploaded automatically.

> [docs/beta-testing.md](docs/beta-testing.md) — how to join, where to report,
> what a good report looks like

---

## Contributing

All contributions are welcome — new scenario packs, bug fixes, documentation
improvements, or new runtime adapters. Scenario packs are the friendliest entry point —
you can ship one without touching engine code.

**Start here:**
[`good first issue`](https://github.com/ConversationSimulator/ConversationSimulator/issues?q=is%3Aissue+state%3Aopen+label%3A%22good+first+issue%22) &nbsp;·&nbsp;
[`help wanted`](https://github.com/ConversationSimulator/ConversationSimulator/issues?q=is%3Aissue+state%3Aopen+label%3A%22help+wanted%22) &nbsp;·&nbsp;
[Delivery board](https://github.com/orgs/outrightmental/projects/12) &nbsp;·&nbsp;
[How the project is run](docs/governance.md)

> [CONTRIBUTING.md](CONTRIBUTING.md) &nbsp;·&nbsp;
> [CODE\_OF\_CONDUCT.md](CODE_OF_CONDUCT.md) &nbsp;·&nbsp;
> [SECURITY.md](SECURITY.md) &nbsp;·&nbsp;
> [RELEASE\_NOTES.md](RELEASE_NOTES.md)

---

## Repository layout

```
apps/
  web/             React / TypeScript browser UI
  desktop/         Tauri desktop wrapper (the packaged and Steam builds)

packages/
  ui/              Shared UI component library
  prompt-composer/ Builds the prompt the model is given on each turn
  scenario-schema/ TypeScript types for scenario packs
  shared-types/    Shared TypeScript types across apps and services

services/
  convsim-core/    Python / FastAPI — scenario engine, REST API, WebSocket
                   (the rules are in convsim_core/scenario_logic/)

runtimes/
  llama_cpp/       llama.cpp integration and binary management
  whisper_cpp/, kokoro/, silero_vad/
                   Voice runtimes a developer sets up by hand

packs/
  official/        First-party packs: the scenario packs listed above (CC BY 4.0)
                   and the First Words tutorial (Apache-2.0)
  sample/          hello-conversation, a minimal sample pack (CC0-1.0)

schemas/           JSON Schema definitions for packs, scenarios, NPCs, rubrics
model-registry/    Curated registry of supported local models with checksums
docs/              Documentation (CC BY 4.0)
scripts/           Developer setup and launch scripts
```

---

## Licensing

| Content | License |
| ------- | ------- |
| Application code | Apache-2.0 |
| Official scenario packs | CC BY 4.0 |
| First Words tutorial pack | Apache-2.0 |
| Documentation | CC BY 4.0 |
| Captured screenshots and demo recording, placeholder pack art | CC0-1.0 |
| Model weights and voice | Not in this repository. Store builds carry the starter model and the voice under their own licenses; anything you download shows its license first |
| Premium scenario-pack DLC | Proprietary — not in this repository; sold on Steam |

Everything in **this** repository is open source: the code and the First Words
tutorial are Apache-2.0, and the official scenario packs and the docs are
CC BY 4.0. The paid Steam build is a packaging of this same open code — buying
it funds development, not access. Premium expansion
packs are the only proprietary content; they live in a separate private repository
and are never included here.

`LICENSE` contains the full Apache-2.0 text.  
`NOTICE` lists copyright notices and per-artifact license details.
