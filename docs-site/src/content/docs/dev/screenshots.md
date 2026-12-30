---
title: "Screenshots & demo assets"
description: "What each captured screenshot and the demo recording in docs/assets/ show, the machine they were captured on, their alt text and licence, and the command that remakes them."
sidebar:
  order: 14
---

Every image in `docs/assets/` is a capture of the app running a real session against a
real local model. Nothing here is a mockup, a composite, or a retouched frame, and the
hero recording plays in real time. This document records what each asset shows, the alt
text that must travel with it, the machine it was captured on, and the single command that
remakes the whole set.

---

## Capture environment

Recorded 28 December 2026 from a development build.

| | |
|---|---|
| Hardware | Windows 11 laptop: 32-thread Intel processor, 64 GB RAM, NVIDIA laptop graphics card |
| Model | Qwen3 4B Instruct 2507 Q4_K_M (Apache-2.0), 2.5 GB: the copy the store builds ship, checked and started by the app's own one-press set-up |
| Engine | llama.cpp `b9415` `llama-server`, Vulkan build, launched by convsim-core with `--ctx-size 8192` and its one-conversation profile (#523) |
| Voice | sherpa-onnx 1.13.8 with Whisper *base* and Kokoro v1.0: the copy the store builds ship (07 only) |
| Measured speed | about 3,000 tokens/s reading the prompt and 87 tokens/s writing, so a turn takes three to four seconds |
| App | UI on `http://127.0.0.1:7354`, core on `http://127.0.0.1:7355` |
| Profile | a throwaway `CONVSIM_DATA_ROOT` with the official packs seeded, onboarding completed through the real welcome screen ("Set me up", ready in 8 s), and no personal data |
| Scenario | **The Used Car Deal** (Everyday Negotiation), standard difficulty. 03, 04 and the recording come from one typed session, seed `455`; 07 from a second one, spoken |
| Browser | Chromium (Playwright 1.66), 1280 CSS px wide at `devicePixelRatio` 2 |

The rules decide every price in this scenario ([Scenario logic](/create/scenario-logic/)), so a
re-capture goes the same way: $15,500, $15,000, $14,600, $14,200, $13,900. Only the
salesman's words are the model's, and those change from run to run.

No real people, faces, voices, or private data appear in any asset. Every NPC, company
and transcript line is fictional scenario content or model output responding to it. The
player heard in the session behind 07 is one of the app's own synthetic voices.

---

## Re-capturing

```sh
# 1. a local model installed and selected, engine up, dev services running
./scripts/dev.sh

# 2. Playwright + Chromium (not a repo dependency — only needed to re-capture)
npm install playwright && npx playwright install chromium

# 2b. ffmpeg, for the hero recording and the web copies (step 4)
brew install ffmpeg

# 2c. voice, for 07 only: Settings → Voice output → Install voice

# 3. drive a real playthrough and write every asset under docs/assets/
NODE_PATH="$PWD/node_modules" node scripts/capture-screenshots.mjs

# 4. remake the 1x web copies the docs site renders (the script prints this
#    command itself whenever it rewrote a screenshot)
for f in docs/assets/screenshots/*.png; do
  for d in docs-site/public/images/screenshots; do
    ffmpeg -v error -y -i "$f" -frames:v 1 -update 1 \
      -vf "scale=1280:-1:flags=lanczos,split[a][b];[a]palettegen[p];[b][p]paletteuse=dither=none" \
      "$d/$(basename "$f")"
  done
done
```

[`scripts/capture-screenshots.mjs`](https://github.com/ConversationSimulator/ConversationSimulator/blob/main/scripts/capture-screenshots.mjs) plays the
scenario through the real UI — home, library search, scenario setup, five typed turns to
a deal, debrief — then captures the Creator Workbench and Model Manager, plays a second,
spoken session for the hands-free picture, and encodes the hero recording from the fourth
exchange with `ffmpeg`. It **refuses to run** when the active runtime is `fake` or
`scripted`, so a capture can never quietly ship canned text as gameplay.

Nobody sits at the microphone of a capture run. For 07 one of the app's voices says the
player's lines, and the page is handed that sound as its microphone. Everything after the
microphone is the real thing: the level, the pause, the count, the speech-to-text and the
salesman's answer.

Useful flags: `--skip-hero` (screenshots only, no recording) and `--only=03,06` (still
plays the session, but writes only the named outputs — a screen number, or `hero` for the
recording; anything left off the list keeps the file already committed). A name the
script does not write — or a pair of flags that cancel out, like `--skip-hero
--only=hero` — is rejected before the playthrough starts, so neither can cost a run. The
scenario, player turns and seed are constants at the top of the file.

`--hero-speed=N` (1 to 16, default 1) plays the hero recording back N times faster and
draws "Played at Nx speed — this turn took S s on the capture machine" on every frame.
Use it only where a real-time turn would make the recording minutes long, as on a machine
with no graphics card; the default real-time recording fits the GIF budget otherwise. The
label needs ffmpeg's `drawtext` filter (libfreetype) and the Inter font through
fontconfig; with an ffmpeg that has no fontconfig, set `CONVSIM_HERO_FONTFILE` to a
`.ttf`/`.otf` file. The script renders the label once before the playthrough and stops if
it cannot.

Two things that cost a run: `./scripts/dev.sh` serves convsim-core with `--reload`, so
editing anything under `services/convsim-core/` mid-capture restarts the core and its
engine and fails the turn in flight; and a run that stops mid-session leaves that session
open, so the next run's screens carry a "Conversation in progress" banner. End it first
(`POST /api/sessions/<id>/end`).

The demo app's Steam store screenshots are a separate set, made by the studio
against a demo-edition engine on a fresh profile; the script that takes them
is kept with the store files, outside this repository.

A run that loses a screen keeps going — the other outputs are worth more than the one
that failed — but it **exits non-zero** and names what it missed. Those files still hold
the previous capture, so check the exit status before committing: a partial run is
otherwise indistinguishable from a full one. If it is the hero encode that failed, the
raw `.webm` is left in its temp directory and the path printed, so the segment can be
re-encoded by hand instead of replayed.

---

## Demo asset (README hero)

| File | `docs/assets/demo.gif` (2.1 MB) · `docs/assets/demo.mp4` (0.2 MB fallback) |
|------|-----------------------------------------------------------------------------|
| Used in | `README.md` — the GIF. The MP4 is the same segment kept as a video source for the Steam trailer and store page; nothing embeds it today. |
| License | CC0-1.0 |
| Shows | One turn in real time, 10 s with the typing. The player says they are ready to walk away; the reply starts about a second after it is sent and is complete within two; then the scene updates, the meters move, and the What decides this panel takes Ray's price from $14,200 to $13,900, "Final offer", and ticks "Brought up walking away". |
| Fictional content | NPC "Ray Kowalski" (car salesman) — no real person |

**Alt text used in README:**

> One turn of "The Used Car Deal" in Conversation Simulator, in real time. The player
> types that they have two other cars to see and are ready to walk away. About a second
> later the salesman, Ray Kowalski, begins to answer: "My final offer is $13,900 out the
> door with four new tires." Beside the conversation the What decides this panel
> follows: Ray's price goes from $14,200 to $13,900, marked Final offer, and "Brought up
> walking away" is ticked.

---

## Screenshots (docs/assets/screenshots/)

Seven PNGs, 2560 px wide (1280 CSS px at 2×), heights fitted to each screen.
License: **CC0-1.0** (public domain).

The alt text recorded below is what `README.md` carries verbatim. The authoring guide
carries a condensed variant of the same description — shorter, but a subset of what is
recorded here, never a different claim.

### 01-home.png — Home screen

**What it shows:** Home straight after the first run, before anything has been played: the
five conversations to begin with and the tile that opens all of them, the shortcuts, the
still empty "Your training" card, a three-scenario training plan, and the Status panel
with the AI engine, the model, voice input and voice output ready, no network required and
six packs installed.

**Alt text:**
> Conversation Simulator home screen. Start a conversation, at the top, shows five cards
> — The Behavioral Interview, The Used Car Deal, Making the Case, The Coffee Cart and
> Coffee at Café Sol — each with its pack, a summary, the role you play, a length and a
> Start button, and a sixth tile reading See all 20 conversations. Below are buttons to
> create a scenario, install a model, import a pack, and open the workbench guide and
> the docs, then Your training, a three-scenario Training plan, and the Status panel: AI
> engine Ready, AI model qwen3-4b-instruct-2507-q4_k_m.gguf, Voice input and Voice
> output Ready, Network required to play No, and Packs 6 installed.

---

### 02-scenario-library.png — Scenario Library

**What it shows:** The library with the live search box filtered to `negotiation`, the
rating, language, difficulty and tag filters beside it, and the Everyday Negotiation pack
expanded to its four scenario cards with metadata chips and Launch buttons.

**Alt text:**
> Scenario Library filtered by the search word "negotiation": four scenarios in one
> pack. Rating, language, difficulty and tag filters and a Voice only checkbox sit
> beside the search box. The Everyday Negotiation pack, with Open folder and Validate
> pack buttons, lists The Defective Product Refund, The Lease Renewal, The Scope Creep
> Conversation and The Used Car Deal. Each card carries a summary, chips for content
> rating, player role, length, voice support, language, difficulty and tags, and a
> Launch button.

---

### 03-conversation.png — Conversation (mid-session, with the rules beside it)

**What it shows:** Three whole turns in, once the third has committed. On the left the
"Something changed" banner for the scenario event that fired, in the scenario's own plain
words; the two meters the rules drive, with this turn's movement; and the transcript,
counted in whole turns with a Mood line under each reply. On the right the character, the
scene, and **What decides this**: the figures on the table and the reasons the rules look
for, as the engine keeps them. Ray's next step and his last offer are not on this screen;
they surface only in the debrief on `04-debrief.png`.

**Alt text:**
> The conversation screen three turns into "The Used Car Deal", under a "Something
> changed: Ray respects how well prepared you are" banner. The Conversation meters read
> Deal progress 72 (up 24 this turn) and Concession level 75 (up 25). In the transcript
> the player cites comparable sales and goes to $13,300, Ray Kowalski says $14,600, the
> player offers cash and $13,500, and Ray says $14,200. On the right, under Ray's card
> and the scene, the What decides this panel sets the figures side by side — Ray
> Kowalski's price $14,200, Your offer $13,500, Your target $14,000 — above a list of
> what counts: Cited comparable sales and Offered cash are ticked, Brought up walking
> away is not.

---

### 04-debrief.png — Session Debrief

**What it shows:** The debrief of that session: overall score and outcome badge, a
model-written summary, and **How this was decided**, which is the engine's own record and
no model's: the outcome, the rules in plain words, what each turn earned, the reasons that
counted, and every figure, including those kept back until now. The frame ends there; the
rubric scorecard, telemetry, strengths, areas for improvement and the transcript continue
below.

**Alt text:**
> Session Debrief for The Used Car Deal: 79 out of 100, a Success badge, five turns.
> Under a written summary, How this was decided says "You agreed $13,900, the best
> figure Ray Kowalski had to give." It then lists the rules; what each turn earned, from
> "Your first offer, $13,000. Ray Kowalski came down to $15,000." to "You accepted
> $13,900."; the three reasons the rules were looking for, each with its turn; and the
> figures, where the steps, the last offer and the $13,800 Ray would never go past are
> marked "kept back until now".

---

### 05-creator-workbench.png — Creator Workbench

**What it shows:** The workbench after using "Create local copy to edit" on an official
pack: the green validation banner, the pack list with six read-only official packs and
one editable local-dev copy, that copy's file tree, and the YAML editor scrolled to the
`logic` block of the scenario played in 03, with the Edit/Test Chat tabs, the YAML/Form
toggle, Save, and Export .zip. The pack list, the file tree and the editor are panels that
scroll on their own, so the frame shows part of each rather than all of any.

**Alt text:**
> Creator Workbench. A green "Pack is valid" banner sits above a two-column layout. On
> the left, the pack list — six official packs and an editable local-dev copy of
> Everyday Negotiation — sits above that copy's file tree, with
> scenarios/used_car_negotiation.yaml selected. On the right, Edit and Test Chat tabs
> sit over a YAML editor showing that scenario's logic block — its summary and the rules
> the debrief explains — with YAML and Form editor toggles, a Save button and an Export
> .zip button.

---

### 06-model-manager.png — Model Manager

**What it shows:** The model surface as it actually ships: three ways to get an engine
running — the recommended registry model, here installed and ready, a model from a local
Ollama, or a GGUF file already on disk — with size, licence, VRAM requirement and an
expected speed class on the recommended card.

**Alt text:**
> Model Manager. "Set up your model" offers three cards: the recommended Qwen3 4B
> Instruct 2507 Q4_K_M (2.5 GB, Apache-2.0, requires 4 GB VRAM, tagged Fast with an
> expected 0.8 to 2.4 second time to first token on the recommended tier), marked
> Installed and ready; a model already installed in local Ollama; and a GGUF file
> already on the machine.

---

### 07-hands-free.png — Hands-free voice

**What it shows:** The wait at the end of a spoken turn. The player has stopped talking
and the count toward the three seconds is running; speaking again would clear it. The
prices in the transcript were said as "fifteen five" and "thirteen thousand", and are
written in full before anybody reads them ([Voice setup](https://github.com/ConversationSimulator/ConversationSimulator/blob/main/docs/voice-setup.md#limits)). The frame is the
window's own size, 1280 × 800: the whole conversation fits without scrolling.

**Alt text:**
> The same scenario played by voice. The reply box reads "Still talking? Carry on. Ray
> Kowalski answers after 3 s of quiet." beside a ring and a count that stands at 1.3 s
> of 3 s, with a level bar and Pause listening, Send now and Start over buttons. A text
> box and the Hands-free, Listening settings and Text only controls sit under it. In the
> transcript above, the player's spoken line reads "I like the car, but 15,500 is more
> than it's worth to me. I'll give you 13,000." and Ray answers with $15,000, which is
> the price the What decides this panel shows.

---

## Capture checklist

Completed for the current set; re-run it whenever the assets are replaced.

- [x] Recorded from a development build at `http://127.0.0.1:7354` with fictional NPC
      data and a local Qwen3 model — no real-person images, audio, or data.
- [x] PNG screenshots exported at 2× (2560 px wide), heights fitted per screen.
- [x] Hero recording exported under 5 MB (`ffmpeg` palette optimisation), with an MP4
      fallback alongside it.
- [x] The hero plays in real time. When it does not (`--hero-speed`), the speed and the
      turn's real length are drawn on every frame of the GIF and the MP4.
- [x] Files placed in `docs/assets/screenshots/`, and derived web copies placed in
      `docs-site/public/images/screenshots/` with the command above (about a third the
      bytes, still sharp at the sizes those pages render).
- [x] `README.md` image tags updated with the real filenames and the alt text above.
- [x] Manual content and safety review: no real faces, no sensitive data, no identifiable
      voices, no folder names from the capture machine, nothing above PG-13.
- [x] File sizes verified for GitHub rendering (largest screenshot 0.5 MB, hero 2.1 MB).
- [x] `NOTICE` updated for the captured assets (CC0-1.0).

---

## Licence summary

| Asset | Licence | Notes |
|-------|---------|-------|
| `docs/assets/demo.gif`, `docs/assets/demo.mp4` | CC0-1.0 | Captured from a real session; fictional NPCs only |
| `docs/assets/screenshots/*.png` | CC0-1.0 | Captured from real sessions; fictional NPCs only |
| Site copies under `docs-site/public/images/` | CC0-1.0 | The same captures at 1×, 256 colours, for page weight |
| Future re-captures | CC0-1.0 | Keep the same licence, and re-run the checklist above |
