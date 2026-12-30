---
title: "Quickstart"
description: "Walk through your first conversation: complete first-run setup, choose a scenario, read the brief, play, and review the debrief."
sidebar:
  order: 2
verified_against: v0.5.0
---

This guide walks through your first conversation. Complete the
[installation](/start/install/) before starting.

The steps describe the full app. The Steam Next Fest demo is the same app
narrowed to one model and five conversations; where it differs, the step says
so.

---

## 1. First-run setup (first launch only)

Open Conversation Simulator. On first launch the welcome screen appears, headed
**Practice conversations that matter.**

The welcome screen asks **How familiar are you with AI language models?** and
offers three answers: **New to this**, **I have used AI chat apps** and **I work
with them**. Answering is one click and leaving it unanswered is fine: it only
sets how much of the app's machinery you see. **I work with them** turns on
technical wording, which shows session ids, internal state names and event
flags. The other two answers, or no answer, keep plain wording. You can change
it at any time under **Settings → Wording**, and in the full app the debrief of
the **First Words** tutorial asks the question once more.

Click **Set me up**. The card shows the model's size and license before you
click, and says whether the model is included or downloads. Where voice does not
come with the app, a ticked **Include voice** option under the card adds it to
the setup. The app first checks
that it can write to its data folder and that the disk has room for the model;
if either needs your attention it shows **Getting things ready**, otherwise
setup starts: it downloads the model, or, where the model came with the app,
checks the file and starts it. The **Setting up your AI** screen lists each
installation stage under an overall progress bar, and meanwhile explains how to
play and previews your first missions. **Cancel and go home** stops the install;
Home then offers the step that is missing.

When every stage is done, the app opens **Home**, which starts with
conversations to pick from.

The recommended model is **Qwen3 4B Instruct 2507 Q4_K_M** (2.5 GB, Apache-2.0). The
model registry gives 4 GB of GPU memory as its minimum, and it also runs on the
CPU alone, more slowly. Store builds include it. A build from source downloads
it once, and needs no internet connection after that. To use Ollama or your own
GGUF file instead, expand **Advanced: use Ollama or a local GGUF file** on the
welcome screen, or see
[Choosing how to run the AI](/play/ai-engine/). The demo installs its one model
and has no **Advanced** option.

### The Home screen

Home opens on **Start a conversation**: five conversations that are good ones to
begin with. Each has a **Start** button that opens its brief, and a last tile
opens the whole Scenario Library. The demo opens on the same five, as **Your
five conversations**.

If no model is ready, for example because you left setup with **Cancel and go
home**, Home asks for the missing step first. Where the model came with the app
that is **One step and you're in**: **Get it ready →** checks the file, starts
the model and brings you back to Home. Where it did not, it is **No model
configured**, with a choice between a downloaded model and Ollama; the demo says
**One download and you're in** and offers **Install the demo model →**.

Home's **Status** panel lists the **AI engine** and the **AI model**. Each shows
a green badge once it is ready, and the AI model badge shows the model's name.
If Home cannot reach the engine it shows **The conversation engine is not
responding** with a **Restart the app** button. If the AI engine could not
start or has stopped, **The AI engine is not running** appears above the
conversations, with the reason and **Start it again**. Any other error is shown
with **Restart conversation engine**. See
[Troubleshooting](/start/troubleshooting/#engine-startup-failure) if the
problem persists.

---

## 2. Choose a scenario

Click **Start** on one of the five conversations on Home:

| Pack | Scenario | What it practices |
|---|---|---|
| Job Interview Basics | The Behavioral Interview | Specific, structured answers using the STAR method |
| Everyday Negotiation | The Used Car Deal | Anchoring early, citing your research, closing a fair deal |
| Difficult Conversations | Making the Case | Asking for a raise with a result, a number and what the number is based on |
| Dating — Confidence & Boundaries | The Coffee Cart | Getting a real conversation going before you ask someone out |
| Language Café | Coffee at Café Sol | Ordering and small talk in Spanish |

The **Scenario Library** has all of them. Open it with the last tile on Home or
with **Scenarios** in the header. It lists each installed pack with its
scenarios, under a search box and filters; **Launch** on a scenario opens its
brief.

**In the demo** there is no library: the five conversations on Home are all of
it.

---

## 3. Read the Conversation Brief

The brief sits between choosing a scenario and talking to the character, and
it leads with the mission. Beside the pack, title and situation is **Your
objective**: the scenario's goals as a numbered list. Under them a row of facts
gives **You play**, **Estimated length**, **Turn limit**, **Content rating** and
**Voice**.

Under the situation, **How this is decided** states the scenario's rules. A
conversation here is not decided by the character's mood: each scenario
declares rules, and the app plays them and keeps the score while the model
plays the character. The brief shows as much of them as you are meant to know
going in:

- the rules in a sentence or two;
- **Where it starts**, in a negotiation: the figure the other person opens at
  (or **Nothing yet**), and **Your target**;
- **What you know going in**: the facts both sides argue from, such as the list
  price and what comparable cars sell for;
- **How it runs**, where the conversation moves through steps, and **On the
  menu**, with prices, where it keeps a bill;
- **What counts**: the things the rules look for. One marked **needed** has to
  happen for a good ending, and one marked *2 times* has to happen twice.

What the scenario keeps back is not here: the other person's limit, the steps
they have to give, and anything that would end the conversation against you.
You find those by talking, and the debrief shows them afterwards.

Next come the two decisions that change the conversation:

- **Difficulty**: how the character will behave. Each level says what it does
  and draws its traits as meters (**Patience**, **Disclosure**, **Volatility**,
  **Time pressure**). The scenario's default level is marked **recommended**.
- **Your role**: who you are in the conversation, and **Name to use in this
  session**.

**Session setup** groups the mechanical settings in one quieter card: **Input
mode**, **Audio output**, **Language**, **Privacy** and an optional **Variation
seed**. Once voice is installed, **Hands-free voice** is the input mode chosen
for you and is marked **recommended**; **Push-to-talk voice** and **Text only**
are the other two. Until then the voice modes read **Not installed**, each with
a button that installs voice from the brief. Under **Privacy**, **Save transcript locally** keeps the transcript for
the debrief, and **Show the conversation meters** is on wherever the scenario
allows meters. Beside the cards, **Runtime readiness** shows whether the model
and the voice services are loaded, followed by **What this practises** and the
**Safety summary**.

The launch bar stays pinned to the bottom of the window. It says whether the
conversation can start (**Ready to start**, or how many items need attention),
sums up your setup (for example *Standard · English · Text · Voice off*), and
carries **Start conversation**. If no model is loaded, the brief shows **Cannot
start yet** with an **Open the Model Manager** button. **Back** returns to the
screen you came from.

---

## 4. Play through a conversation

The conversation screen shows, from the top:

- The scenario's title, with **End session** beside it. Under the title, plain
  wording says what the session is doing (for example *Your turn*); technical
  wording shows the session id and state instead.
- The character's panel, with their name and, when it is not neutral, their
  **Mood**. Beside it, a card with the scenario's title and summary.
- **Conversation meters**, when the brief left them on and the scenario has
  any: one bar per meter on a scale of 0 to 100, each marked with how far the
  last turn moved it, for example *▲ +5 this turn*. The panel notes that the
  meters are not moods.
- **What decides this**, in every scenario that has rules: where the rules
  stand, kept by the app turn by turn. See
  [What decides this](#what-decides-this) below.
- The transcript. The character's first line is labelled **Opening**, because
  it comes before the first exchange. After that each exchange is labelled
  **Turn N**: one turn is your message plus the reply to it, so both carry the
  same number. The brief's turn limit and the debrief count turns the same way.
- A box for your reply, with a **Submit** button.

Type your reply and press **Enter**, or click **Submit**. While the character
answers:

- A panel under the transcript says what the turn is doing, in the character's
  name: getting ready, then thinking while the engine reads the conversation
  (the bar shows how much it has read), then replying. A clock runs throughout.
  When the reply is more than about four seconds away and the app has measured
  this machine's speed, the panel adds **Reply starts in about** and a range.
  After five seconds it adds **Once this reply arrives, you can shorten the
  next ones under Reply speed, in Settings.** The demo also says **Closing other
  apps usually helps.** See
  [How long a turn will take](/play/performance/#how-long-a-turn-will-take) for
  every line the panel can show.
- The reply arrives in the transcript a sentence at a time. Each sentence is
  checked before it is shown, so nothing on screen is taken back. Without a live
  connection to the engine, the reply appears whole when the turn is done.
- Once the whole line is on screen, the app finishes the turn and shows
  **Updating the scene…**. The reply box already works again: a message you
  submit now waits above it as **Queued — sends as soon as this turn is
  saved**, with a **Remove** button, and goes as soon as the turn is saved. Only
  one message waits; a second one replaces it.

How long a reply takes depends on your hardware and model. On a machine without
a GPU a turn can take minutes, and the app waits for it rather than failing it.

The conversation ends on its own when the scenario reaches an ending, such as
its goal being met or lost, or the turn limit. You can also click **End
session** between turns; the button is unavailable from the moment you send a
message until the scene has updated. Either way the screen says **Session
ended.** with the outcome, and offers **Generate debrief** and **Back to
library** (**Back to home** in the demo).

### What decides this

The **What decides this** panel is the app's own record, not the model's. It
sits beside the conversation, under the name of the person you are talking to
(above the transcript in a narrow window), and stays in view while the page
scrolls. It is brought up to date with every reply, and it shows only what has
been said out loud:

- **On the table**, in a negotiation: the other person's figure, **Your
  offer** (**None yet** until you make one) and **Your target**. A last offer
  is marked **Final offer**, and once you agree the panel shows **Agreed**
  with the figure. The app reads the amounts and does the comparing: an offer
  of $12,000 against a price of $15,500 is $3,500 lower, whatever the model
  would have made of it, and the character is told so before they answer.
- **The bill**, where you order things: each item, its amount and the
  **Total**, added up by the app from the scenario's price list.
- **Where you are**, where the conversation runs in steps: *Step 2 of 4* with
  the step's name, and the list of steps with the current one marked.
- **What counts**: each thing the rules look for, ticked when you have done it
  and lit for a moment on the turn that earned it. Something needed more than
  once shows *1 of 2*.
- **Show the rules** opens the rules in a sentence, the facts you went in
  knowing and, in a scenario with a bill, the menu.

When the rules reach a verdict the panel states it in the scenario's own
words, for example **A fair deal**, with what ended the conversation or what
was still missing if it went against you. The panel is shown whether or not
the meters are: the meters are how the character feels, and this is how the
conversation is decided.

### Talking instead of typing

With **Hands-free voice** you press nothing. The status area in the reply box
stays at the bottom of the window, so it is on screen wherever the page is
scrolled to, and it says whose turn it is:

- **Your turn**: your microphone is on. Just talk. The first time, the app asks
  you to turn the microphone on; after that it opens by itself.
- While you speak it reads **Hearing you**. When you stop, a ring and a timer
  count the quiet up to the wait, for example *1.4 s / 3 s*. Speak again and
  the count starts over, so a pause to think does not send half a sentence.
  When it fills, your words are sent. **Send now** (or **Enter**) sends at once
  and **Start over** discards what you said.
- From then until the other person has finished thinking and speaking, the
  status names whose turn it is (for example *Ray's turn*) and the microphone
  button reads **Mic locked**. Your microphone is off, so you cannot talk over
  the reply by accident, and it opens by itself when they finish.

The wait is 3 seconds unless you choose another (2, 3, 4 or 5 seconds) under
**Listening settings** in the reply box, or in Settings (**Voice output →
Talking**; **Talking** in the demo). **Check my words before sending**, in the
same place in Settings, shows what was heard and sends it only when you say
so. Typing still works at any time: listening pauses while there is text in
the reply box.

With **Push-to-talk voice** you hold the microphone button, or **Space** when
you are not typing, speak, and let go; your words are sent as soon as they are
transcribed. It is the only mode in which you can cut in while the other
person is speaking. See
[Troubleshooting](/start/troubleshooting/#voice-ready) if the microphone does
not behave as you expect.

### Leaving and coming back

You do not have to finish a conversation in one sitting. While a conversation
is unfinished, a **Conversation in progress** strip appears under the header on
every screen except the conversation itself and a debrief. It names the
scenario and how many turns you have played, and has **Resume**, which takes you
straight back, and **End it**, which ends the conversation and opens its
debrief. Home lists **Resume your conversation** first among its links (not in
the demo), and **Settings → Your sessions** has a **Resume** button for every
unfinished conversation, not only the most recent one.

Leave between turns rather than during one. A conversation resumed while a
reply is still being written comes back without your pending message.

### If replies feel slow

Open **Settings → Reply speed** and choose **Quick replies** (shortest answers,
least waiting). **Balanced**, the default, keeps the scenario's own pacing, and
**Fuller replies** gives longer answers. The change takes effect on your next
message, with nothing to restart. Outside the demo, the section also says that
a smaller model is the biggest change you can make, with **Choose a model →**.
See [Troubleshooting](/start/troubleshooting/#low-vram-or-slow-inference)
if that is not enough.

---

## 5. Review the debrief

Click **Generate debrief**. While it is written the screen says **Generating
debrief…**, then the **Session Debrief** shows:

- The scenario, the number of turns, an overall score where the scenario's
  rubric gives one, and the outcome.
- **Summary**.
- **How this was decided**, in every scenario that has rules: the record the
  app kept while you talked. It gives the verdict in the scenario's words; the
  rules in plain language; **Turn by turn**, what each of your turns put
  forward and what it earned; **What the rules were looking for**, with the
  turn each thing was found on and whether fixed rules or the model recognised
  it; and, in a negotiation, **The figures**, including the ones marked *kept
  back until now*: the steps there were to give, the last offer there was, the
  figure the other person would never go past, and what a deal left on the
  table.
- **Scorecard**: a score out of 100 for each rubric dimension, where the
  scenario defines them.
- **Telemetry**: talk ratio, words per turn and questions asked, and
  **Conversation meters across turns**, a small line for each meter with its
  final value.
- **Strengths**, **Areas for improvement**, **Missed opportunities**, **Key
  moments** (each can jump to its turn in the transcript) and **Try next
  time**, where the debrief has them.
- The **Transcript**, numbered as on the conversation screen: **Opening**, then
  **Turn N**, with the character's mood under each reply.

If you end a conversation before saying anything, the debrief says there is
nothing to score or review, and gives no score.

If the debrief came from a template rather than the model, a notice at the top
says so.

Under the debrief, **Replay variation** takes you back to the brief to change
the difficulty or the seed, **Replay same setup** starts a new session with the
same settings, **Export session JSON** and **Export transcript (Markdown)**
download the session, and **Try another scenario** returns to the library, as
does **← Back to library** at the top of the screen. A **Next up** list may
suggest what to play next. In the demo both return to Home, the button at the
top reads **← Back to conversations**, and a **Get the full game** card sits
above the buttons.

Exported files go to your download folder. The transcript itself is kept in the
session database in the app's data folder (see
[Data locations](/start/install/#data-locations)) and is never uploaded
anywhere. If you clear **Save transcript locally** in the brief, the transcript
is not shown on the debrief and cannot be exported or searched afterwards; the
debrief says that turn details are not available.

---

## What to try next

- **Replay with different settings.** **Replay variation** on the debrief
  reopens the brief, where you can pick another difficulty or a variation seed.
- **Create a custom scenario.** See the
  [scenario authoring guide](/create/scenario-authoring/).
- **Play for score.** A scenario marked **Flyting** scores every turn you take
  rather than only the debrief; see
  [Flyting: scored insult practice](/play/flyting/).
- **Tune reply speed.** If replies feel slow, **Settings → Reply speed** is the
  quickest fix and needs no restart.
- **Upgrade your model** (not in the demo). If replies feel generic, try a
  larger model; if they feel slow, a smaller one helps most. See
  [Choosing how to run the AI](/play/ai-engine/).

---

## Next steps

- [Choosing how to run the AI](/play/ai-engine/): built-in engine, Ollama, GGUF, hardware recommendations
- [Troubleshooting](/start/troubleshooting/): if something does not work
- [README](https://github.com/ConversationSimulator/ConversationSimulator): project overview
