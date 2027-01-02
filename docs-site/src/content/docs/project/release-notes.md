---
title: "Release notes"
description: "Release notes for Conversation Simulator, covering fixes, new features, downloads, system requirements, and known limitations for each release."
sidebar:
  order: 2
---

Newest first. Each section below is that release's notes from
[`RELEASE_NOTES.md`](https://github.com/ConversationSimulator/ConversationSimulator/blob/main/RELEASE_NOTES.md),
and describes the app as that version shipped, so the older sections mention
downloads, requirements and limits that have since changed. The two sections
at the end of the page, *Download and verify* and *System requirements*, are
current. Patch releases with no section here are listed on
[GitHub Releases](https://github.com/ConversationSimulator/ConversationSimulator/releases).

## v0.5.1

> **Patch release (2027-01-02).** You can stop a reply, a message is never
> answered twice, and a turn that fails gives your words back. Everything here
> is in the free demo too.

### What's new in v0.5.1

#### Stop a reply (#540)

Once a message was sent, all you could do was wait for the reply or end the
conversation. The panel that shows the reply being written now has a **Stop**
button, and **Esc** does the same:

- The reply is thrown away and nothing is recorded. It is your turn again,
  with your message back in the box to change or to send as it was.
- The AI model stops writing at once. It used to finish a reply nobody was
  going to read, and the next conversation had to wait for it.
- **End session** now works while a reply is being written. It asks first,
  then stops the reply and ends the conversation.
- Leaving the conversation stops the reply too, and your message is in the
  box when you come back to it. Closing the app stops the reply as well. If
  the app cannot say that it is going, because it crashed, the reply is
  stopped ten seconds later.
- With voice on, the character stops speaking, and what was said of the
  stopped reply is not played again.
- If the reply was already saved by the time Stop reached it, the reply is
  kept and the screen says so. Your message is not put back in the box, so it
  cannot be sent a second time.

A stopped reply is not a turn. It is not in the transcript or the debrief, and
it does not count towards the turn limit.

#### A message is never answered twice (#541)

If a reply took longer than the screen was willing to wait, sending the message
again could record it twice. Every message now carries an id of its own:

- **Try again** sends the same message as the same turn. If the first attempt
  did get through after all, you get that reply, and nothing is written or
  recorded a second time.
- When a turn fails, your message goes back into the box. It used to be taken
  off the screen, and you had to type it again.
- The card that reports a failed turn says what happened in plain words: the
  reply took too long, the model is not running, or another reply is still
  being written. It also says that nothing was recorded.
- After a long wait, the screen asks what became of that exact message, and no
  longer guesses from the transcript.

#### A reply that goes wrong costs less (#527)

Sometimes the AI model writes a reply the app cannot use: it is cut off, or it
is not in the form the app asked for, or the line breaks a rule.

- **A cut-off reply keeps what it said.** If the character's line was
  complete, it is used as it is, with the notes that were finished, and
  nothing is written again. If the line itself was cut, it is kept up to its
  last whole sentence.
- **Asking again is quicker and stays in the conversation.** When the app does
  have to ask the model again, the model is now given the whole conversation,
  not the rejected reply alone. When only the line was at fault, only the line
  is written again.
- **The app stays awake meanwhile.** Asking again used to freeze everything
  else in the app for up to a minute. It no longer does, and **Stop** works
  during it.
- **The debrief scores the reply you got.** It used to read the notes of the
  first draft, including drafts that were turned down and replaced.

### For developers

- `POST /api/sessions/{id}/turn` takes an optional `turn_id` and is idempotent
  when it has one. `GET /api/sessions/{id}/turn/{turn_id}` says what became of
  a turn, `POST /api/sessions/{id}/turn/cancel` stops one, and the session
  socket takes `turn.cancel` and sends `turn.stopped`.
  [`docs/architecture.md`](https://github.com/ConversationSimulator/ConversationSimulator/blob/v0.5.1/docs/architecture.md)
  has the contract, including which failures record nothing.
- `CONVSIM_FAKE_PACE_MS` slows the test engine down, so that a reply lasts long
  enough to stop by hand.
- `CONVSIM_TURN_ORPHAN_GRACE_S` sets how long a reply nobody is waiting for is
  kept going (10 seconds).

### Upgrade notes

- One database migration, `0022_turn_id_and_output`, runs by itself at the
  first start. Your conversations, model and settings are kept.
- Debriefs you already have are not changed. A conversation from an older
  version is scored as it was before.

### Known limits

- Stopping was tested with the app's test engine, on a real local server and
  in a browser. It has not yet been timed with a real AI model on each engine. The built-in
  engine and Ollama both stop writing when the app closes its connection to
  them, and that is what Stop does.
- In hands-free voice, a reply that is stopped or fails leaves your words in
  the box, and listening waits until you send them or clear them.

## v0.5.0

> **Minor release (2026-12-29).** Talk through a whole conversation without
> touching anything, and see the rules that decide it. The full version also
> gets a new game, Flyting School, and a microphone test. Everything else here
> is in the free demo too.

### What's new in v0.5.0

#### Hands-free voice (#629)

Your words no longer go into a box to wait for **Send**. Where voice is
installed, the brief selects **Hands-free voice**, and there is nothing to
press:

- **Your turn.** The microphone opens by itself when the other person has
  finished.
- **A pause to think is fine.** When you go quiet, a ring counts up to 3
  seconds. Speak again and the count starts over. When it fills, your words
  are sent.
- **Their turn.** The microphone is off until they have finished thinking and
  speaking, and its button reads **Mic locked**, so you cannot cut in by
  accident.

Under **Talking** in Settings you can change the wait (2 to 5 seconds) and turn
on **Check my words before sending**. Push-to-talk and typing are still there.

Voice also understands more of what you say:

- Prices and Spanish orders that speech-to-text garbles are put right before
  anyone acts on them. If a price could be two things, you are asked which.
- "Let me think about that", an unfinished sentence or a question back no
  longer uses up the question you were asked.
- Rosa and Marie now speak with native Spanish and French voices.

#### Prices, orders and stages are decided by rules you can read (#629)

The AI model plays the character. It no longer keeps the score. Every official
conversation except the scripted First Words tutorial now has written rules,
and the app enforces them:

- **Negotiations** (the used car, the lease renewal, the freelance scope). The
  other person comes down in steps, for a better offer or a new reason, and has
  a limit. The app compares the figures, and only words that plainly accept a
  deal close one.
- **Orders** (the café, the shop). The app keeps the order and adds up the bill.
  An unclear order is asked about, not guessed.
- **The other conversations** move through stages, and a good ending needs
  certain things from you.

Each reply is checked against the rules before you see it. A wrong total, a
price nobody gave or a deal that was not made is corrected, or the reply is
replaced.

You can see the rules in three places: **How this is decided** on the brief,
**What decides this** beside the conversation, and **How this was decided** in
the debrief, which also shows what was kept from you, such as the other person's
limit.

Characters also stay on their own side: they no longer see your private brief
and goals, so they do not answer with your lines.

#### Flyting School: trade insults for score (#510, full version)

Flyting is the old art of the insult contest. The new pack has five opponents,
from a mead hall to a drawing room, and every line you type is marked:

- **The Bout.** You and your opponent take turns, and the same rules score you
  both. Win over the crowd, or lead when the rounds run out.
- **Batting Practice.** They never answer back. Play for 90 seconds, for ten
  lines, or until three misses.
- **Every mark is explained.** The card shows the arithmetic, what your line
  hit and what the umpire thought of it. Repeating yourself is worth less each
  time, and a plain insult is worth nothing.

It is typed, not spoken, and meant to be clever rather than cruel: slurs and
attacks on who someone is score nothing, and a second one ends the run.

#### Test your microphone (#514, full version)

**Test your microphone** under Voice output in Settings records a few words and
shows what the app heard, or what went wrong. The invitation to set up voice
after a conversation now appears only when there is something to install, and
shows the real download size.

#### One press to set up, and the same Home in both editions (#629)

- When the AI model comes with the app, as it does in every store build, **Set
  me up** is the only press between a fresh install and Home. On our Windows
  test laptop that took between 6 and 18 seconds.
- Home in the full version now opens on the same five conversations as the
  demo, with the rest of the library one click away.
- **Ready** now means that the AI model can answer. If its engine has stopped,
  Home says so, and the app starts it when a conversation needs it.
- A first line sent while the model is still loading waits instead of failing.
- Choosing another model takes effect at once.
- The conversation screen fits the default window without scrolling.

#### Fixes

- **A debrief no longer makes things up when you said nothing (#632).** Ending a
  conversation before your first line used to give a score and quotes from turns
  that never happened. The debrief now says there is nothing to review, and the
  conversation does not count towards your skills in the Logbook. Debriefs you
  already have are not changed.
- **The developer scripts run in the PowerShell that comes with Windows
  (#633).** `setup.ps1` also installs a package it used to miss, and stops when
  an install fails. This matters only if you run the app from source.
- **Voice set up by hand (#514).** The download script for the Whisper model
  pointed at an address that no longer answers.

### For scenario pack authors

- **Characters no longer see what is written to the player.** The summary, the
  player's brief and the player's goals stay with the player, in community packs
  too. Put anything your character has to know in its persona or in the
  scenario's rules, and check your packs for characters that relied on the
  brief.
- **A scenario can state its rules in a `logic` block**: price ladders, stages,
  required moves, a bill. The block is optional.
  [`docs/scenario-logic.md`](https://github.com/ConversationSimulator/ConversationSimulator/blob/v0.5.0/docs/scenario-logic.md)
  is the reference. The pack validator refuses a block it cannot enforce, and a
  scenario whose own lines break its rules.
- `response_style.max_words` in a pack scenario now takes effect.
- **`mode: flyting` makes a scored insult contest (#510).** The Workbench has a
  box to try lines in.
- The model registry has a smaller entry, Qwen3 1.7B (1.8 GB, for 3 GB of
  graphics memory). No setup screen offers it, and it has not been tried in the
  official conversations (#516).

### Upgrade notes

- Two database migrations, `0020_scenario_logic_state` and `0021_flyting`, run
  by themselves at the first start. Your conversations, model and settings are kept.
- A conversation you began on an older version continues, but without the new
  rules.
- If voice was already installed, the brief now selects **Hands-free voice**.
  **Push-to-talk voice** and **Text only** are beside it.

### Known limits

- Hands-free voice was tested with synthesised voices and simulated
  microphones, not yet in a real room. If it hears too much or too little, open
  **Listening settings** in the reply box.
- Offers, orders and reasons are recognised by how they are phrased. About one
  ordinary wording of a reason in ten is missed. If something you said did not
  count, say it another way.
- The model still makes mistakes that the rules have to catch. Rewriting a reply
  adds 2 to 3 seconds, and a replaced one can sound plainer.
- Vague comparisons ("right in line with the others") are not checked. The café
  and the shop know common food and drink that is not on the menu, but not
  everything.
- In Flyting School the marks for sting, wit, craft and fidelity come from the AI
  model, so the same line can score a little differently on another try. The
  rest of the arithmetic is the app's.
- In the job interview, asking a question back is recognised in English only.
- Speaking Japanese to the app is untested, because the included voices do not
  speak it.

---

## v0.4.15

> **Patch release (2026-12-02).** Voice comes with the app on Steam and the
> Microsoft Store, so you can talk out loud from the first conversation.

### What's new in v0.4.15

#### Voice comes with the app (#627)

Speaking your side and hearing the characters used to be an optional download
of about 560 MB. On Steam and the Microsoft Store, the full version and the
demo now include it: the speech engine, the Whisper listening model and the
Kokoro voices. Voice works from the first launch, with nothing to download.

- The included voice is used where the store installed it, and the app never
  changes it. **Remove voice** only removes a voice you downloaded yourself.
- If the included files are damaged or out of date, or the app is installed
  under a folder whose name has accented or non-Latin letters, voice falls
  back to the optional download.
- The speech engine includes eSpeak NG, which is GPL-3.0. Its licence and its
  complete source come with it, in the `bundled-voice` folder.
- The Mac App Store version and builds from source work as before: voice stays
  an optional download, and on the Mac App Store it is not available.

The download from Steam or the Microsoft Store grows by about 0.6 GB.

---

## v0.4.14

> **Patch release (2026-12-02).** Every store build comes with its AI model, so
> the first launch has nothing to download.

### What's new in v0.4.14

#### The AI model comes with the app, in every store (#625)

v0.4.13 let the Steam demo carry its model. Now every store build does: the full
version and the demo, on Steam, the Microsoft Store and the Mac App Store. The
download size the store shows is the real one, and **Set me up** checks the
included model (2.5 GB, Apache-2.0) and starts it, with no model download.

- Only the recommended starter model is included. The larger models are still
  downloads you choose in the model manager.
- The model is used where the store installed it. The app never copies, moves or
  deletes it.
- On Steam, with the demo and the full version both installed, the one set up
  second uses the copy already there. If that copy is uninstalled, the app
  switches to its own at the next start, with nothing to download.
- A missing or damaged file falls back to the download.
- Voice stays an optional download.
- Built from source, the app downloads the model as before.

---

## v0.4.13

> **Patch release (2026-12-01).** The Steam demo can ship with its AI model, so
> first launch has no model to download.

### What's new in v0.4.13

#### The demo's model can come with the install (#623)

The demo needs one AI model (2.5 GB), and until now fetched it on first launch:
the size Steam showed was wrong, and the player waited a second time. A Steam
build of the demo can now carry the model beside the app.

- **Set me up** says the model is included, checks the file against its pinned
  SHA-256, and starts it, with no model download. A missing or wrong file falls
  back to the download.
- The file is used where Steam put it. The app never copies, moves or deletes
  it, and follows it when the Steam library moves.
- The full version uses the same file while the demo is installed. Once the demo
  is uninstalled, the full version offers its own download. A model an earlier
  demo downloaded still carries over.
- Voice stays an optional download.

The full version, builds from source, and the demo in other stores work as
before.

#### The repository is only the software (#622)

Store publishing, the website and its analytics moved to their own repository.
Nothing in the app changes.

---

## v0.4.12

> **Patch release (2026-11-21).** Characters keep talking through ordinary
> words, and the app has one icon everywhere.

### What's new in v0.4.12

#### Ordinary lines are no longer stopped (#600)

Every line a character says is checked against the safety policy before you
see it. The check rejected some ordinary lines: "market penetration" ended a
negotiation as if it were explicit content, and "I really want to hear
specifics, not buzzwords." counted as the character giving away its hidden
agenda. Each rejected line cost a rewrite (20 to 50 s on a computer
without a graphics card), and a line judged explicit ended the conversation.

- Words that have an innocent professional meaning pass only inside those
  phrases ("market penetration", "penetration testing", "erect a building")
  and are stopped anywhere else, as before.
- A line counts as giving the game away when the character narrates a
  concealed intent ("I secretly want you to..."), not whenever it says
  "really" or "actually".
- The hidden-agenda check compares phrases instead of single long words, and
  ignores the words of the scenario's public brief, which the character is
  meant to talk about. It now also catches lines that repeat an agenda word
  for word, which the old check missed.

CI runs 138 innocent lines from all 21 official scenarios and 74 violations
against the check on every change.

#### One icon everywhere (#617)

The app, its installers, the Steam and Microsoft Store entries and both
websites use the official Conversation Simulator icon. The demo's icon is the
same with an amber **DEMO** badge, so the two are easy to tell apart in a
Steam library, the taskbar and the Dock. On macOS 26 the icon no longer sits
on a grey plate.

#### The demo on the Mac App Store (#609)

The Mac App Store build now makes the free demo as its own app, beside the
$9.99 one. In that edition the demo's *Get the full game* card leaves out the
line about carrying your model and conversations over, because each app in
Apple's sandbox keeps its own files.

### Upgrade notes

- No database migration. Conversations in progress continue normally.

---

## v0.4.11

> **Patch release (2026-11-17).** Two more stores.

### What's new in v0.4.11

#### The Microsoft Store (Windows)

Conversation Simulator is coming to the Microsoft Store: the full app at
$9.99, the same price as on Steam, and the demo for free. The Store edition
is the same software as Steam's, installed and updated by the Store, without
Steam's achievements, Workshop and DLC. In the Store's demo, *Get the full
game* opens the full app in the Microsoft Store.

#### The Mac App Store (macOS)

The build for the Mac App Store is ready: the full app, built for Apple's App
Sandbox. Inside the sandbox an app may not download programs, so the speech
engine that voice downloads on other builds is not available there yet; every
conversation works in text.

### Upgrade notes

- No database migration. Nothing changes for Steam players.

---

## v0.4.10

> **Patch release (2026-11-16).** Your graphics card writes the replies.

### What's new in v0.4.10

#### The graphics card writes the replies (#530, #531)

The Windows and Linux builds now carry two builds of the same engine: one
for the graphics card (Vulkan) and the one for the processor they had
before. On a computer with a dedicated graphics card the app uses the card,
and on a laptop we measured that changed everything about a conversation:

| | Processor | Graphics card |
|---|---|---|
| Reading a 3,000-token prompt | about 30 s | under 1 s |
| Writing | 15 tokens/s | 92 tokens/s |
| First words of a reply | 3–20 s | under 1 s |
| The character heard | about 9 s | 2–4 s |

The very first time the graphics card is used, its driver prepares the
engine once, which adds about 10 seconds; after that it starts in seconds.

If the card cannot run the engine (no suitable card, an old driver, a
crash, or a check that comes back wrong) the app switches to the processor
on its own, tells you once, and remembers not to try that card again until
its driver changes. **Settings → Graphics card** shows what is writing the
replies, lets you choose Automatic, Graphics card or Processor, and has
**Try the graphics card again**.

Every engine download, in the builds and in the app, is now checked against
a pinned SHA-256, and refused if it does not match.

macOS is unchanged: its engine already used the graphics chip.

### Upgrade notes

- No database migration.
- The Windows and Linux downloads are about 33 MB larger.

---

## v0.4.9

> **Patch release (2026-11-16).** Replies start in seconds, the character
> speaks while the rest of the reply is still being written, and first run
> offers voice with the model.

### What's new in v0.4.9

#### Replies start in seconds (#524, #525)

Everything in a turn's prompt but your words is known as soon as the
character finishes speaking: the conversation so far, how the other person
feels, what the scenario says happens next. The engine now reads all of that
ahead, while you listen and answer, so when you speak it reads only what you
said. On a laptop running the model on its processor, the time to the first
words of a reply fell from 19–34 s to 3–4 s from the second turn on.

#### The character speaks as the reply is written (#544, #533)

Each sentence is spoken as soon as it is on screen, instead of after the
whole turn has been scored. On the same laptop the first sentence of a reply
is heard about 9 s after you finish, where it used to be 45 s or more.

#### Voice with the first download (#464)

The Welcome screen now offers **Include voice: talk out loud and hear the
replies (+559 MB)** beside **Set me up**, ticked. It downloads alongside the
model, the install screen shows its progress, and your first conversation
can be spoken. Untick it and the install screen offers it again while you
wait; any conversation's brief still has it too. The demo's "Get the full
game" card no longer lists voice as something only the full game has.

#### Smaller fixes

- Each turn writes at most two short rubric notes, so a turn's bookkeeping
  finishes sooner on a processor (#543, in part).
- The nightly real-model check fails if a debrief scores anything outside the
  scenario's own rubric (#578).

### Upgrade notes

- No database migration.
- What the model reads is laid out differently (the conversation so far now
  follows the scenario instead of sitting inside it). Conversations in
  progress continue normally.

---

## v0.4.8

> **Patch release (2026-11-16).** Voice can be removed from inside the app.

### What's new in v0.4.8

#### Remove voice from Settings

The one-click voice install took about 560 MB, and the only way to get the
space back was to find and delete a folder by hand. **Settings → Voice
output** now shows **Built-in voice** with its size on disk and a **Remove
voice** button. It asks first, removes the speech engine and both models,
and says how much space was freed. Conversations carry on in text, and voice
can be installed again from any conversation brief.

A voice set up by hand (a whisper.cpp program or a Kokoro server of your
own) is not touched.

### Upgrade notes

- No database migration.

---

## v0.4.7

> **Patch release (2026-11-16).** The full game plays the official pack
> versions of five conversations it was still playing from older built-in
> copies.

### What's new in v0.4.7

#### The full game plays the conversations the demo plays (#582)

Five conversations exist both as an official pack scenario and as an older
built-in copy: The Behavioral Interview, The Used Car Deal, Coffee at Café
Sol, The Feedback Conversation and The Executive Gauntlet.
The demo played the pack versions; the full game still played the built-in
copies, so none of v0.4.1's work reached them there: no scoring on the
scenario's own rubric, none of the rewritten characters (Ray's counter
offers, Rosa's confirmations, Dana's concrete answers), and none of the
authored state and events.

The full game now plays the official pack's version of any conversation an
official pack defines, as the demo does. A community pack that reuses one of
these names never replaces the official conversation. The scripted First
Words tutorial keeps its built-in version, which its script is written for.

### Upgrade notes

- A conversation of these five that was in progress when you update
  continues on the pack version, whose meters can differ from the built-in
  copy's. Starting it again gives the cleanest run.
- No database migration.

### Known gaps

- The gaps listed for v0.4.6 and earlier below still apply, except #582.

---

## v0.4.6

> **Patch release (2026-11-16).** The check that stops a character repeating
> itself now works in Japanese.

### What's new in v0.4.6

#### Kenji stops repeating himself (#583)

Since v0.4.1 the app catches a character about to repeat one of its last two
lines and asks for a fresh one. It compared words, and Japanese is written
without spaces between words, so a whole clause counted as one word and the
check never fired: Kenji, the convenience store clerk in the Japanese
conversation, could say the same line every turn.

Japanese and Chinese text is now compared character by character, with the
lengths that count as a repeat doubled for it, so a set phrase that every
polite line ends with ("にございます") is not mistaken for a repeat while
a line said again, or the same closing question, is caught. Sentences that
end with a full-width 。 ？ ！ are now split there, as English ones are at a
full stop.

English, Spanish and French lines are compared exactly as before.

### Upgrade notes

- No database migration.

---

## v0.4.5

> **Patch release (2026-11-16).** A conversation no longer ends on a question
> the player has no turn to answer. The free demo edition should be built from
> this release.

### What's new in v0.4.5

#### The character closes the conversation (#586)

A conversation ends when the scenario's goal is reached or lost, and that is
decided after the character has already replied. The character never knew its
line was the last one, so the conversation often ended on a question: Dana
asking how you would approach a cross-region dependency, then "Session ended"
before you could answer.

Now, when a conversation ends on a line that asks the player something, the
character adds a short closing line in its own voice: a warm wrap-up when it
went well, a polite close when it did not, a time-is-up close when the turns
ran out. It never asks a question. When the reply already ends without a
question, nothing is added and nothing extra is generated.

If the closing line cannot be written (it fails the output check, comes back
as only a question, or takes too long), the conversation ends on the reply as
before.

### Upgrade notes

- No database migration.
- A turn that ends this way makes one extra short call to the model, recorded
  in that turn's timing as `closing_line`.

### Known gaps

- The ending itself can still disagree with what the character said: in The
  Ask, a "not yet" can be counted as a success (#586).
- The gaps listed for v0.4.4 and earlier below still apply.

---

## v0.4.4

> **Patch release (2026-11-16).** The characters have their own voices, and
> with voice installed the official conversations are spoken by default. The
> free demo edition should be built from this release.

### What's new in v0.4.4

#### The characters have their own voices

Until now every character spoke in whichever voice the player had last
picked, and the official conversations were marked as written for text, so
the brief left the character's voice off even with voice installed.

- Each official character whose story describes them as she or he now has a
  voice of their own: Dana the hiring manager, Ray the car dealer, Diane the
  manager, Rosa the barista and eleven more. The conversation brief selects
  it, and the player can still change it.
- The five player-facing official packs are marked as written to be spoken.
  With voice installed, the brief switches the character's voice on by
  default for their conversations. The scripted First Words tutorial stays
  text only.
- Characters the story describes as they are not given a voice yet; they use
  the player's default voice from Settings.

#### For pack authors

- A pack can declare `requirements.voice_support: true` in its manifest. The
  app already read this field, but the pack schema refused it, so no pack
  could pass validation with it.
- An NPC's `voice.voice_id` (one of the ten approved built-in voices) is now
  used: the brief selects it for that character.

### Upgrade notes

- The five official packs' versions go up (Job Interview, Difficult
  Conversations, Everyday Negotiation, Dating, Language Café), so an
  installed copy is replaced by the bundled one at the next start.
- No database migration.

### Known gaps

- Characters written as they (Jordan in The Ask, among others) have no voice
  of their own yet; which approved voice suits each is the pack author's
  call.
- The gaps listed for v0.4.3 and earlier below still apply.

---

## v0.4.3

> **Patch release (2026-11-16).** With the character's voice on, the reply's
> words appear at once and the voice follows a sentence at a time. The free
> demo edition should be built from this release.

### What's new in v0.4.3

#### The words no longer wait for the voice (#533)

In v0.4.2, turning the character's voice on made the reply's *text* slower:
the app held the words back until every sentence had been spoken into audio.
The six-sentence opening of The Behavioral Interview took about nine seconds
to appear, and the voice only started once the last sentence was ready.

Now the words appear as soon as they are written, and the voice follows:

- The first sentence is heard as soon as it is ready, about one and a half to
  three seconds later on a recent Windows machine, and the rest follow in
  order without a gap.
- The character's thinking pause no longer adds to a slow reply. When the
  player has already waited longer than the pause, the voice starts at once.
- A sentence the voice cannot speak is skipped; the others are still heard,
  and every word is still on screen.
- Each turn's timing record now includes how long the voice took and when the
  first sentence was ready.

### Upgrade notes

- No database migration. Conversations recorded with v0.4.2 replay as before.
- Nothing to do for voice: an install from v0.4.2 keeps working.

### Known gaps

- The voice still starts only once the whole reply has been written; speaking
  while the character is still writing is #544.
- The character's voice is not switched on by default for the official
  scenarios, which are marked as written for text. Tick **NPC voice (TTS)**
  on the brief to hear the replies. Fixed in v0.4.4.
- The gaps listed for v0.4.2 and v0.4.1 below still apply.

---

## v0.4.2

> **Patch release (2026-11-16).** Voice installs from inside the app with one
> button, in the demo and the full app, and the character is heard. The free
> demo edition should be built from this release.

### What's new in v0.4.2

#### Voice installs with one button (#487)

Voice used to be a dead end. The conversation brief listed push-to-talk,
hands-free and the character's voice greyed out and marked "not loaded", and
a click did nothing: no build shipped a speech engine, and setting one up
meant compiling whisper.cpp and running a Kokoro server by hand.

The app now installs voice itself:

- On the conversation brief, **Add voice → Install voice** downloads a
  speech engine, the Whisper *base* listening model and the Kokoro v1.0
  voices: about 559 MB on Windows. The card states the size before the button
  is pressed, and **What gets downloaded** lists each file's source and
  licence. Every file is checked against a pinned SHA-256 and discarded if it
  does not match.
- The install shows progress for each step and can be cancelled. A cancel
  keeps no partial download; a dropped connection keeps what arrived, and
  **Try again** continues from there. The last step starts the engine once,
  so a download that cannot run on this machine fails in the installer and
  not in a silent conversation.
- Voice switches on when the install finishes, without a restart, and
  push-to-talk is selected for the conversation being set up.
- Each greyed-out voice control on the brief now leads to the install button.
  In the full app the same card is in **Settings → Voice output**.
- The app converts a microphone recording to WAV itself, so voice input needs
  no ffmpeg. A recording longer than 30 seconds is transcribed whole.
- The conversation's language reaches the voice: the Spanish café is spoken
  as Spanish. The built-in voices speak English, Spanish, French, Italian,
  Portuguese and Hindi; in another language the reply stays text, and the
  brief says so before the conversation starts.

[`docs/voice-setup.md`](https://github.com/ConversationSimulator/ConversationSimulator/blob/main/docs/voice-setup.md) lists what is downloaded and
from where.

#### The character is heard (#533)

With voice on, the conversation screen never played a reply. Its audio queue
waited for an event the engine does not send, and in a packaged build the
audio address pointed at the app's own window, where nothing serves it. The
screen now plays the audio that each reply returns, one sentence after
another, from the engine's own address. The same applies to the short
acknowledgements played while the player speaks.

#### The demo offers voice

The demo was text only. It keeps its one required download, the AI model, and
the conversation brief now offers voice as a second, optional one. Nothing
about voice appears in first run. `docs/steam-next-fest-demo.md` records the
decision and adds demo gate D-11 for it.

### Upgrade notes

- Voice is not installed by an update. It is offered on the conversation
  brief and installs only when **Install voice** is pressed.
- A `whisper-cli` and a Kokoro server set up by hand keep working. An in-app
  install takes over from them once it is complete.
- The engine and models go to `models/voice/` in the app's data folder, about
  560 MB. To remove voice, delete that folder; the app falls back to text.
- Synthesised sentences are now cached under `cache/tts/` in the data folder.
  **Settings → Voice output → Clear TTS cache** empties it.
- No database migration.

### Known gaps

- Voice is installed and round-tripped (a sentence spoken, transcribed and
  compared) on Windows, macOS and Linux by an automated check, and was used
  by hand on Windows. Nobody has yet spoken into a microphone in the packaged
  app on macOS or Linux; demo gate D-11 is that check. If the engine does not
  start on a machine, the install says so and text still works.
- With voice on, a reply's text still waits until all of its audio is ready;
  a long opening line can take several seconds to appear (#533). Fixed in
  v0.4.3.
- The character's voice is not switched on by default for the official
  scenarios, which are marked as written for text. Tick **NPC voice (TTS)**
  on the brief to hear the replies.
- The built-in voices are English voices. They speak the other supported
  languages with an accent.
- The app has no button to remove voice. Fixed in v0.4.8.
- The gaps listed for v0.4.1 below still apply.

---

## v0.4.1

> **Patch release (2026-11-11).** The demo's five conversations hold
> together: the characters answer what was said, stay in their role and their
> story, and repeat themselves far less; each debrief is scored on its
> scenario's own rubric; and the starter model is Qwen3 4B Instruct 2507. The
> free demo edition should be built from this release: v0.4.0's demo build
> predates this work.

### What's new in v0.4.1

#### The characters hold a conversation (#580, #578)

A pre-check of demo gate D-05 played the five demo conversations to the
debrief and found four of them failing on the character. Ray, the car
dealer, asked the buyer for the buyer's lowest price; Rosa offered back the
coffee just ordered; Diane asked the same question four turns running;
Jordan adopted the player's slip as their own research. Every debrief scored
dimensions the model made up, around 50. Most of it was engine wiring that
no model would fix, and it is now wired:

- The turn prompt names who is speaking in the transcript, tells the
  character to answer what was just said, never to ask for what it was just
  told, never to speak from the player's side and not to greet again, and
  quotes its previous line as one not to reuse. The difficulty preset's own
  description reaches the prompt.
- The five demo characters are rewritten as do and never rules: Ray's
  counter ladder, Diane's market-rate probe and her answer about the
  process, Jordan's fixed research topic, Rosa's confirmations, prices and
  pastry case, and Dana's concrete answers about the role.
- **Each scenario is scored on its own rubric.** The rubric is loaded with
  the scenario, its dimensions are in the turn prompt, and the turn's
  output schema allows only their ids. The debrief places each dimension in
  a low, medium or high band, moves it by the turn notes, applies the
  rubric's weights, and labels the scorecard with the rubric's own names.
  It lists the questions the player left unanswered and the player's slips
  first, keeps a dimension out of the high band when any line falls short of
  it, and credits the player only with the player's own words. Hidden
  variables stay out of its telemetry.
- **The scenario's own state and events drive the turn.** Each variable the
  scenario plays is listed with what it means, the state change is limited
  to them, meters the scenario does not play are hidden, and an event that
  fires injects its instruction into the next turn, so Ray counters, Diane
  probes and the endings can be reached.
- A reply that repeats one of the character's last two lines is generated
  once more, unless the player asked to hear it again. On the conversation
  screen, which streams the reply, that applies to its first sentence. The
  check compares words, so it does not yet catch a repeat in Japanese, which
  is written without spaces (#583).
- The registry's sampling defaults (temperature 0.75, top-p 0.9) reach the
  runtime; turns went out at 0.8 and 0.95 before.
- **The starter model is Qwen3 4B Instruct 2507** (2.5 GB, Apache-2.0), the
  non-thinking instruct release of Qwen3 4B. Played on the same code, it was
  more coherent than the hybrid Qwen3 4B in all five conversations. The
  demo's one-click set-up installs it.

`scripts/demo-gate-replay.py` replays the five against a running engine with
scripted player turns and checks each turn for repetition, the hidden agenda
said aloud, state that never moves, debriefs off the rubric or on the
template, and canned fallback lines. It is a pre-check: the manual D-05 run
on reference hardware still judges each conversation.

#### Also in v0.4.1

- On a computer where the full app is set up with another model, the demo
  plays only its own: it leaves the full app's model selection as it is,
  starts the managed engine whatever the full app chose, sends its turns with
  the demo model's sampling, times them under it, and asks the player to
  finish setup, instead of failing on the first turn, while its model is not
  installed.
- A demo build started from a branch now fails with "Start the demo build
  from the v0.4.1 tag", where the run started, the three Run workflow steps
  and the `gh` command (#584). A demo for a tag that does not exist yet says
  to publish the full release first.

### Upgrade notes

- The starter model is now Qwen3 4B Instruct 2507
  (`qwen3-4b-instruct-2507-q4_k_m`). An install of the earlier starter,
  Qwen3 4B Instruct Q4_K_M (`qwen3-4b-instruct-q4_k_m`), keeps working under
  its own name; to switch, install the new starter from the model manager.
- The five demo packs' versions go up (Dating, Difficult Conversations,
  Everyday Negotiation, Job Interview, Language Café), so an installed copy
  is replaced by the bundled one at the next start.
- The debrief may now write up to 1536 tokens (1024 before), so on a
  processor-only machine it can take a little longer. No database migration.

### Known gaps

- The starter model still slips at times: a selling point repeated across
  turns, a detail it invents about the player, an odd turn of phrase, and
  debriefs that can be generous. The demo gate's manual run on reference
  hardware (D-05) judges whether the five are ready to go live.
- A scenario's ending can fire on the turn the character asks a question, so
  the session closes on a line the player cannot answer (#586).
- In the full app, three of the five demo conversations (The Behavioral
  Interview, The Used Car Deal, Coffee at Café Sol) and three other scenarios
  still play their built-in catalog versions, which have neither the rubric
  nor the rewritten characters. The demo plays the pack versions (#582).
  Fixed in v0.4.7.
- The repetition check compares words, so it does not yet catch a repeat in
  Japanese, which is written without spaces (#583). Fixed in v0.4.6.
- The macOS build runs on Apple Silicon only (#575).

---

## v0.4.0

> **Minor release (2026-11-10).** This is the release the free demo edition
> is built from. The character's reply reaches the screen a sentence at a time
> while the model writes it. The wait says what the turn is doing and, once
> turns have been measured on this machine, when the reply will start. The
> first session explains itself, the Conversation Brief leads with the
> mission, and the engine launches sized for one conversation. This is the
> first tag since v0.2.9, so everything merged since then ships here. The
> v0.3.0 notes further down were written in July and never tagged; that work
> reached players through the v0.2.x patch releases.

### What's new in v0.4.0

#### The reply arrives as it is written (#538)

The NPC's words used to land all at once, after the whole turn had been
generated and checked. They now reach the screen a sentence at a time while
the model is still writing, over a WebSocket at `/ws/session/{id}` that
convsim-core serves itself.

- A sentence is released only after the output check has passed on everything
  released so far, and released text is committed text. If a later sentence
  fails the check, it is withheld, generation stops, and the turn is committed
  with the sentences already shown and no state change. If the reply is cut
  off, the turn keeps the released line and every part of the model's output
  that closed before the cut, with defaults for the rest. Either way the turn
  is marked `salvaged`, no second model call is made, and nothing the player
  has read is taken back. The repair and retry path runs only when nothing was
  released.
- One turn runs at a time per session. A second submission while a turn is
  running answers `409 TURN_IN_PROGRESS`. A message typed after the whole line
  is on screen, while the turn is still being saved, is queued and sent when
  the turn commits.
- The socket accepts the desktop webview's origins and the Vite dev server's
  (port 7354), and answers any other browser origin with a 403. Events are not
  stored or replayed: a client that reconnects is sent the session's current
  state, and the transcript stays the record.

#### The wait says what it is doing (#539, #519)

In v0.2.9 the wait was "NPC is responding…", a notice after five seconds
that the NPC was taking longer than usual, and a performance banner. The
panel under the transcript now says which stage the turn is in, with the
character's name where the pack gives one: getting ready, thinking (reading
the prompt), replying, updating the scene, trying again (a repair or safety
retry) and getting the voice ready.

- While the engine reads the prompt, a bar fills from the engine's own
  progress reports, with the part it already had cached drawn in. llama-server
  sends them; Ollama does not, so its bar shows no fraction.
- "Reply starts in about 5–8 s." appears only while the turn is getting ready
  or reading, and only when the reply is four seconds or more away. It is
  worked out from this machine's measured speeds (the medians over its newest
  twenty recorded turns on the same engine and model) and how much of the
  prompt is left to read; before the engine's first progress report it is the
  measured time to first words less the time already waited. It counts down
  with the clock, and each end of the range is rounded to whole seconds under
  ten seconds, to five seconds under a minute, and to whole minutes from a
  minute on.
- From five seconds the panel adds one footnote: the next replies can be
  shortened under Reply speed, in Settings. It is text, not a link, because
  leaving the screen mid-turn would lose the pending message. The demo adds
  that closing other apps usually helps.
- Each stage is announced once to assistive technology, "Your turn." is
  announced when the reply lands, and focus rests on the panel while the turn
  runs. A reduced-motion preference stops the bar's fill animation.
- The performance warning banner, which told players to raise GPU layers, and
  the slow notice are gone. A timed-out turn now suggests Quick replies (and,
  in the full app, a smaller model) instead.
- Every NPC turn now records what it cost: prompt tokens read and reused from
  cache, output tokens, reading and writing speed, the time at each stage
  boundary, extra model calls (repair, safety retry) with their own time,
  voice synthesis time, and the model that served it, never as a file path.
  llama-server supplies its timings and prompt progress, Ollama the figures in
  its final chunk, and the built-in fake runtimes fixed values. The record
  rides on the turn response, the transcript and the session's debug view, and
  `GET /api/performance/rolling` reports this machine's medians over the
  newest twenty records for one engine and model, leaving out stopped and
  fallback turns. It is stored with the session, deleted with it, included in
  a session export, and sent nowhere ([`docs/privacy.md`](/trust/privacy/)).

#### The engine launches for one conversation (#523)

llama-server used to start with its own defaults, which suit a shared
inference server: four slots, the model's full trained context, an 8 GiB
prompt cache and a 2048-token batch. The app now starts it with one slot, a
context size from the model registry (8192 tokens for the three Qwen3
entries, 32768 for Mistral Small 3.1 24B; a GGUF file you register yourself
gets the context you stated, or 8192), a 256-token batch and a prompt cache
bounded at 1 GiB. With one slot the conversation has the whole context rather
than a share of it, prompt progress arrives every batch rather than once per
prompt, and the cache cannot grow past its bound. The context size goes on
the command line; the other three travel as `LLAMA_ARG_*` environment
defaults, which an older engine ignores. A value already set in the
environment wins for all four, and `runtime.log` records what the engine was
started with.

#### The first session explains itself (#501)

Playtest feedback said the first few sessions felt "both too sparse and too
technical". Four things changed.

- **Resume.** `GET /api/sessions` lists a profile's sessions. An unfinished
  conversation can be picked up from a *Conversation in progress.* strip in
  the app's frame, a *Resume your conversation* action on Home, or the
  *Resume* button that *Your sessions* in Settings shows beside each
  conversation still in progress. A reload or relaunch resumes it too.
- **Reply speed.** One setting in Settings (*Quick replies*, *Balanced*,
  *Fuller replies*) scales how many words the character writes per turn, the
  dominant cost of a turn on local hardware. It takes effect on the next
  message, with nothing to restart.
- **Plain wording.** The welcome screen asks how familiar the player is with
  AI language models, and the answer picks plain or technical wording (the
  *Wording* setting in Settings). Plain wording hides session ids, internal
  state names and event flags. At either level the character is called by
  name wherever the pack gives one. The tutorial no longer says "scenario
  event", "hidden prompt" or "rubric dimensions", and it answers questions
  about the meters, its mood, whether it is an AI, how conversations end and
  what the debrief is, instead of carrying on with the next scripted line.
  The First Words debrief asks about wording once more.
- **Meters and turns.** The two meters sit above the transcript in a labelled
  *Conversation meters* panel, show how far they moved this turn, and are kept
  apart from the character's *Mood*. A turn is the player's message plus the
  reply, so the transcript and the debrief count the same thing.

#### The Conversation Brief leads with the mission (#500)

The pre-conversation screen read as a wall of identical form controls. It is
now in three tiers. First the mission: pack, title, situation and the
scenario's player-visible goals, numbered under *Your objective* in the one
lit panel. Then the two decisions that change the conversation, *Difficulty*
and *Your role*. The five mechanical settings (input, audio, language,
privacy and the variation seed) are grouped in one dimmer *Session setup*
card, each still one Tab or D-pad press away. The launch bar with *Start
conversation* stays pinned to the bottom of the screen. Scenario details from
the API now carry `player_visible_goals`; the hidden goals never leave the
server. A difficulty level with no description shows its name once instead of
twice.

#### The demo has its own icon (#499)

The Steam demo and the full app showed the same icon in the Steam client. The
demo edition now bundles its own icon set: the same speech-bubble mark on a
deep purple plate instead of the full app's teal, with a "DEMO" ribbon at
128 px and above. `publishing/assets/source/gen_icons.py` generates that set
and the Steamworks App Icon and Shortcut Icon from one source, the bundle's
`icon.icns` serves as the Mac Icon, and 39 acceptance cases check the result.

#### Copy diagnostics works on macOS, and a rejected request says why (#508)

The web clipboard APIs are unusable in the packaged macOS and Linux webviews,
so *Copy diagnostics* dead-ended at "Copy failed". Every copy button now
writes through the desktop shell's clipboard first, then the browser
clipboard API, then the older copy command. A request that convsim-core
rejects (`422`) names the field and the rule it broke instead of "Request
validation failed", is written to the log the diagnostics report collects,
and never echoes the rejected value. An explicit `null` for an optional
setting means "use the default".

#### Model downloads show the real folder and offer Retry (#568)

The confirm-install screen's *Saves to* row (*Storage path* in the model
manager) showed `~/.convsim/models/llm/<id>.gguf`, a folder the engine no
longer writes to. It now reads the Models folder from
`GET /api/privacy/folders`, the same source Settings uses, and shows
`<folder>/<id>.gguf`, or a *File name* row with `<id>.gguf` alone while the
folder loads or if the request fails. On the installing screen, Retry used to
depend on matching the error text, which the download library's messages
never matched, so a player whose connection dropped saw an opaque error.
Every download failure is now classified as `NETWORK`, `HTTP`, `CHECKSUM` or
`UNKNOWN` with a message that is never empty, the code is stored with the
install and returned by the install status API, and a `NETWORK` failure shows
*Network connection lost* with *Retry*.

#### Also since v0.2.9

- Slow turns are no longer failed at 60 seconds (#489). The conversation
  screen waits up to five minutes and checks the saved transcript before
  giving up, so a reply the server already has is shown rather than rolled
  back. A stalled engine answers `504 TURN_TIMEOUT` and an unreachable one
  `503 RUNTIME_UNAVAILABLE`.
- The Conversation Brief first became a briefing in #486: styled cards in
  place of unstyled fieldsets, difficulty rows that draw the character's
  traits as meters, and a launch bar pinned to the bottom of the screen. The
  mission-first layout above builds on it.
- convsim-core runs as a supervised desktop sidecar (#456, #485). Readiness is
  a `GET /api/health` exchange rather than an open port, a core that exits on
  its own is restarted up to three times with backoff, and quitting shuts down
  the whole process tree, including llama-server and the voice sidecar.
- A per-model clock, the median of this machine's recent whole turns, showed
  how long a turn would take while the model was thinking (#488). The staged
  panel above replaces it whenever the core reports stages, and falls back to
  it when no socket delivers them.
- The README and docs carry six screenshots and a demo recording captured from
  a real local-model session (#455), recaptured on the v0.4 conversation
  screen with the starter model (#554). The recording plays at 6x and says so
  on every frame; [`docs/screenshots.md`](/dev/screenshots/) records the
  machine and how long the turn really took.
- The macOS build is Apple Silicon only, and the store page's system
  requirements, the QA matrix, the depot template and the publishing docs now
  say so (#563). `tests/acceptance/test_macos_architecture.py` fails if any of
  them claims Intel while the release builds no Intel leg; an Intel build is
  tracked in #575.
- A session ended while one of its turns was still with the model stays ended.
  The turn used to commit its state over the ending when it returned, so a
  player who ended a slow turn's session, or whose debrief had started, found
  the conversation back in progress. The late turn is kept in the transcript.
- The debrief shows the conversation's transcript again, and *Replay same
  setup* replays it. Exporting a session failed with a server error once any
  NPC turn had recorded rubric observations, which is every real-model
  session, and the debrief read the export in a shape convsim-core does not
  produce; both are fixed, so *Export session JSON* works too.
- A debrief scores one rubric dimension once however the model spells its id
  (`self-awareness`, `Self Awareness`); the turn prompt does not yet give the
  model the rubric's own ids (#578).
- The README, website and docs no longer state an official-pack count (it had
  drifted to four, five and six in different places), no longer call the Steam
  edition Steam Deck Verified, name the files the build actually produces, and
  give the desktop app's data folder rather than the source build's (#565).
- Diagnostics and the crash and beta reports name the release version instead
  of the package version, which always read 0.1.0 (#490, #498).
- The issue tracker's labels, fields and milestones are declared in
  `.github/project-structure.yml` and validated in CI (#491).
- CI fixes: the UI package declares the TypeScript it type-checks with
  (#558), the `stop_all` concurrency test waits on a rendezvous instead of a
  stopwatch (#561), and the launch tests fail if a launch setting is dropped
  or moved onto the command line (#567).

### Upgrade notes

- One database migration, `0019_install_error_code`, runs when convsim-core
  starts. It adds a nullable `error_code` column to `installed_models` and
  `setup_install_jobs`. Rows written before it keep no code, and the
  installing screen falls back to the old text match for them.
- Turn timing records need no migration: they are stored as `turn_timing`
  events in the existing session events table.
- Two new settings, *Reply speed* and *Wording*, start at *Balanced* and plain
  wording. A player who set up before this release does not see the welcome
  screen's familiarity question; the next First Words debrief asks about
  wording once, and both settings can be changed in Settings at any time.
- The session WebSocket is served by convsim-core on its API port, 7355, so
  streaming needs nothing else running.
- For developers: the root `package.json` `engines` field now asks for
  Node.js 20 or newer (it said 18). Use Node 22 or 24; CI runs 24. The locked
  better-sqlite3 12.11.1 declares Node 20.x and 22.x through 26.x, and
  publishes prebuilt binaries only for Node 22, 24, 25 and 26. On Node 20, 21
  or 23, `pnpm install` finds no prebuilt binary and compiles better-sqlite3
  from source with node-gyp, which needs Python and a C++ build toolchain;
  without them the install fails. On Node 18 or 19, pnpm warns
  `Unsupported engine`, carries on, and then compiles it the same way. The
  setup scripts and the first-run check still accept Node 18, so passing them
  does not mean the install will succeed.

### Known gaps

- The macOS build runs on Apple Silicon only; Intel Macs are not supported
  from Steam (#575). A source build at a release tag still runs on an Intel
  Mac.
- Model names are shown as the registry writes them, for example "Qwen3 4B
  Instruct Q4_K_M" (#555).
- The reply-start estimate needs turns measured on this machine with the same
  engine and model before it can appear. The first turn on a fresh machine, or
  on a newly chosen model, shows the stages and the clock without one.
- The First Words tutorial is defined twice, as a pack and as a catalog entry.
  Tests hold both copies to the same wording rules until they are merged
  (#553).
- Valve has not granted the Steam Deck Verified tier. The QA matrix lists it
  as an open gate (G4-02) for the public release.
- With more than one model in Ollama, conversations and debriefs use the
  first model `ollama list` shows. The model chosen with *Use this model* is
  used only by the benchmark, and is the name Home shows (#528).
- Choosing another llama.cpp model while the engine is running saves the
  choice, but the engine keeps the old model until the app is quit and
  reopened (#529).

---

## v0.2.8

> **Patch release (2026-09-16)** — Steam overlay on Windows, and the
> Steamworks SDK finally in the Steam build. Responds to Valve's build review
> of BuildID 24431329 (v0.2.6): "The Steam Overlay doesn't appear when
> pressing Shift+Tab."

### What's fixed in v0.2.8

#### The Steam overlay works on Windows (Shift+Tab and F12)

Three things had to be true for the overlay to appear, and none of them were:

1. **The Steamworks SDK was never in the shipped build.** Every Steam depot up
   to v0.2.7 was compiled without `--features steam`, so `SteamAPI_Init` never
   ran — achievements, stats, rich presence, Workshop, DLC checks and the
   Shift+Tab forwarder added in v0.2.7 were all inert. The Windows Steam build
   now enables the feature and ships Valve's signed `steam_api64.dll`.
2. **Shift+Tab never reached Steam.** The chord lands in the WebView2 process,
   which Steam's input hook cannot see. The app forwards Shift+Tab (and now
   F12) to Steam itself.
3. **Steam had nothing to draw into.** Steam renders the overlay by hooking the
   game's swapchain, and a WebView2 app has none. The app now hosts a
   transparent, click-through compositing surface (vendored
   `tauri-plugin-steam-overlay-surface`, MIT) that Steam composites the overlay,
   toasts and notifications into.

Also new: a Steamworks callback pump (no Steam callback could fire before),
hooked F12 screenshots that capture the live app instead of a black frame, and
a `steam_overlay_status` diagnostic for QA.

**Scope:** Windows only. The macOS and Linux Steam builds still ship without
the SDK (their packaging does not yet bundle `libsteam_api`), and
overlay-over-WebKit remains open — see
[`docs/STEAM_INTEGRATION.md`](/dev/steam-integration/#platform-scope).

#### Compliance

Assessment of the PRC *Interim Measures for the Administration of AI
Anthropomorphic Interaction Services* (in force 2026-07-15) added at
[`publishing/PRC_AI_ANTHROPOMORPHIC_INTERACTION_MEASURES.md`](https://github.com/ConversationSimulator/ConversationSimulator/blob/v0.4.0/publishing/PRC_AI_ANTHROPOMORPHIC_INTERACTION_MEASURES.md)
and tracked as risk SP-07.

#### Build and CI

- `steamworks` 0.11 → 0.13 (thread-safe client, screenshots API); MSRV 1.80.
- New CI job compiles the shipped configuration (`cargo check --features steam`
  on Windows) on every PR; `scripts/desktop-smoke.sh` also checks the feature.

---

## v0.3.0

> **Minor release** — onboarding overhaul. A new user reaches their first
> conversation in under 60 seconds on every supported platform, with zero error
> screens on the happy path.

---

### What's new in v0.3.0

#### Onboarding overhaul — first conversation in 60 seconds (Epic #388)

v0.2.2 greeted new users with a "System Check" wall of infrastructure failures
(`llama-server binary not found`). Fix buttons either opened docs describing UI
that didn't exist or dead-looped back to the Welcome screen. On Windows the
engine wasn't provisionable natively at all.

v0.3.0 replaces that experience end-to-end.

##### Welcome: one decision, two cards (#381)

The new Welcome screen presents a single choice between two clearly labelled
cards:

- **"Set me up ⭐"** — one click starts the full install pipeline (engine →
  model → verify → warmup → packs). The AI model arrives in the background while
  you play.
- **"Try it right now"** — launches the scripted "First Words" tutorial
  immediately, with no download required, in under 15 seconds.

Ollama and local GGUF paths are demoted to a collapsible **Advanced** disclosure
with an explanation of when and why you'd use them. The privacy promise appears
as a calm one-liner in the Advanced section, not as a gate.

##### Play while it downloads (#383)

The scripted tutorial (`first-words` pack) runs with the built-in fake runtime —
no model required. A persistent header pill shows download progress. When the
real model is ready, a toast offers an immediate switch. The happy path is
playable before any download completes.

##### One-click background install pipeline (#382, #379)

`POST /api/setup/install` starts a resumable pipeline: engine provisioning →
model download (with SHA-256 checksum) → verify → warmup → pack registration.
Progress is streamed via `GET /api/setup/install/{id}`. If the app is closed
mid-download and relaunched, `pending_setup_job_id` in the status response
re-attaches the UI to the running job automatically.

Windows now provisions the inference engine natively — no WSL2 required.

##### Self-healing checks and remediation cards (#384)

The old "System Check" wall is gone. Auto-fixable failures are resolved silently.
Only decisions that genuinely require the user (insufficient disk, offline,
platform choice) surface as remediation cards in plain language with a single
action and a text-only escape hatch. The forbidden-vocabulary invariant ensures
no card ever shows internal terms (`binary`, `sidecar`, `llama`, `preflight`,
`gguf`).

##### Dead-loop fixed (#378)

In v0.2.2 every fix button on the System Check screen redirected back to Welcome
because `FirstRunGuard` treated `/model-manager` as an unauthenticated route and
rewrote it to `/first-run`. Every `fix_action.href` is now verified in CI to
never point at `welcome` or `/first-run`.

##### Server-authoritative setup state (#380)

`GET /api/setup/status` is the single source of truth — `{ kind: "never-run" |
"incomplete" | "ready", pending_setup_job_id, onboarding_outcome }`. The browser
keeps a localStorage fast-path mirror but always defers to the server. The
`ModelManager` and `FirstRunWizard` routes share one `SetupFlowView` component.

##### Voice invite deferred to after first real conversation (#385)

Voice setup no longer blocks first-run. After the first real AI conversation
ends in a debrief, the app shows a one-time voice invite. Users who never want
voice are never asked about it during onboarding.

##### Setup docs rewrite (#386)

The published install and quickstart guides (`docs-site/.../start/`) describe the
actual shipped UI — the two-card Welcome, the background download pill, and Ollama
as an advanced option. A CI drift-prevention check (`scripts/check-docs-freshness.sh`)
compares each page's `verified_against` version against the release and fails the
release if any UI-referencing page has not been re-verified for the new minor.

##### Onboarding e2e suite as merge and release gate (#387)

`e2e/onboarding/` covers all eight journey paths (P1–P8) starting from a wiped
profile with no localStorage, no models, and no prior outcome. A mechanical
network-allowlist fixture blocks all non-loopback connections in every test.

| Journey | What it covers |
|---------|---------------|
| P1 | Full pipeline install → `status: ready` → session reachable |
| P2 | Scripted tutorial < 15 s → debrief → demo outcome |
| P3 | Ollama model → `llm-present` → `status: ready` |
| P4 | Local .gguf registered → `status: ready` |
| P5 | Remediation cards for disk-full / offline / checksum failures; text-only escape; forbidden-vocabulary invariant |
| P6 | Orphaned job on kill → relaunch → job re-attached |
| P7 | Regression: no fix action ever loops to Welcome (v0.2.2 regression guard) |
| P8 | `voice-ready` severity is `informational`; debrief reachable without voice |

The fast trio (P1, P2, P7) runs as a required check on every PR touching
onboarding code. The full P1–P8 matrix runs on all three platforms as a release
gate.

---

### Upgrade notes

No data migration required. If you have a `convsim.setup.complete` flag in
localStorage from v0.2.x, it is ignored; setup state is now read from
`GET /api/setup/status`.

---

## v0.2.1

> **Patch release** — hotfix for the v0.2.0 Windows DOA (dead on arrival) bug.
> All Windows users on v0.2.0 must update; macOS and Linux are unaffected but
> are included in this release for consistency.

---

### What's fixed in v0.2.1

#### [Bug] Windows: `convsim-core.exe` exited immediately on any invocation (#352)

Fresh v0.2.0 installs on Windows were broken: the sidecar process died the
instant it was launched (exit code 1, recovery card shown every time). The
root cause was an import-string passed to `uvicorn.run()` inside the
PyInstaller bundle.

**Root cause:** `main()` called `uvicorn.run("convsim_core.main:app", ...)`.
In a frozen PyInstaller executable the entry script runs as `__main__`, so
`convsim_core.main` is not present in the frozen importer's namespace. When
uvicorn tried to resolve the string via `importlib.import_module`, it raised
`ModuleNotFoundError` before the server ever bound a port. This was
undetectable in a standard developer-venv run, where the package is always
importable.

**Fix:** `main()` now passes the ASGI app object directly:
`uvicorn.run(app, ...)`. Since `reload=False` is the default, the import-string
indirection bought nothing; the object form is equivalent in behaviour and works
correctly inside a frozen executable.

**Regression guard added:** A new CI workflow (`binary-health-check.yml`) builds
the PyInstaller binary from source on Linux, macOS, and Windows and verifies
that the binary starts and answers `GET /api/health` within 10 s. This catches
any future recurrence of this class of frozen-importer regression.

---

## v0.1.0-alpha.1

> **Alpha release** — This build is an early preview. Expect rough edges and
> breaking changes between alpha versions. File bugs at
> <https://github.com/ConversationSimulator/ConversationSimulator/issues>.

---

### What's new in v0.1.0-alpha.1

This is the first public alpha of Conversation Simulator. Everything below is
new relative to the empty repository.

- **Text conversation loop** — Full session lifecycle: start a scenario, type
  player turns, receive NPC responses driven by a local LLM, watch live state
  meters, end the session, and receive a scored debrief. Runs entirely offline
  with the fake runtime; connects to a real model via llama.cpp when one is
  installed.
- **Four official scenario packs** — 16 playable scenarios across Job Interview
  Basics, Everyday Negotiation, Language Café, and Difficult Conversations. All
  packs are CC BY 4.0.
- **Pack schema and validator** — JSON Schema covering scenarios, NPCs, rubrics,
  scenes, and safety policies. The `convsim validate-pack` command catches
  malformed packs at import time and prints actionable errors.
- **Creator Workbench** — Browser UI for inspecting, editing, validating, and
  exporting scenario packs. No command-line skills required for pack authoring.
- **Model Manager** — Curated registry of local GGUF models with explicit
  license disclosure and SHA-256 checksum verification before loading.
- **Layered safety system** — Global non-overridable rules (minors, self-harm)
  enforced server-side, plus per-pack policies that packs can tighten but not
  weaken. Content cap at PG-13.
- **Cross-platform developer install** — `setup.sh` / `setup.ps1` and
  `dev.sh` / `dev.ps1` scripts tested on macOS, Linux x86_64, and Windows
  x86_64. Full pre-flight checks via `first-run-check.sh`.
- **CI and release infrastructure** — Three GitHub Actions workflows (CI,
  release build, release smoke matrix) covering all four platforms. Acceptance
  tests for player, creator, and developer journeys run in CI with the fake
  runtime.
- **Full documentation set** — Architecture, install, safety, privacy,
  scenario authoring, pack validation, runtime adapters, troubleshooting, and
  accessibility notes.

---

### Download and verify

This alpha ships as a **source install only**. The packaged desktop build does
not yet bundle `convsim-core`; follow the source build instructions below.

Future releases will publish installers. When they do, verify before running:

```bash
# macOS / Linux
shasum -a 256 <filename>
```

```powershell
# Windows PowerShell
Get-FileHash "<filename>" -Algorithm SHA256
```

Compare the output against `checksums-sha256.txt` attached to the release.

---

### System requirements

| Requirement | Minimum | Recommended |
|---|---|---|
| OS | macOS 12, Ubuntu 22.04, Windows 10 (build 19041+) | Latest stable |
| CPU | 64-bit x86 or Apple Silicon | Apple Silicon M1 or newer |
| RAM | 8 GB | 16 GB |
| Disk | 5 GB free | 20 GB free (headroom for multiple models) |
| Microphone | Optional | Required for voice input |

Run the pre-flight check before first launch:

```bash
./scripts/first-run-check.sh        # macOS / Linux
.\scripts\first-run-check.ps1       # Windows PowerShell
```

---

### Installation (source)

```bash
git clone https://github.com/ConversationSimulator/ConversationSimulator
cd ConversationSimulator
./scripts/setup.sh     # check env, install packages, create ~/.convsim/
./scripts/dev.sh       # start all services
```

Then open **http://127.0.0.1:7354** in your browser.

**Windows:** use `scripts\setup.ps1` and `scripts\dev.ps1` instead.

See [docs/install.md](/start/install/) for full prerequisites and
[docs/platform-notes.md](/play/platform-notes/) for platform-specific notes.

---

### Local model — not bundled

No language model weights are included. On first launch, the app opens the
**Model Manager**, which lists curated models with size, license, and hardware
requirements. You must accept the model license before a download begins. The
downloaded file is verified against its SHA-256 checksum before loading.

The recommended starter model is **Qwen3 4B Instruct Q4\_K\_M** (~2.5 GB,
Apache-2.0). The app is fully functional with the built-in fake runtime —
responses are scripted rather than generated, useful for testing and development
without any download.

| Model | Size | VRAM | License |
|---|---|---|---|
| Qwen3 4B Instruct Q4\_K\_M | 2.5 GB | 4 GB+ | Apache-2.0 |
| Qwen3 8B Instruct Q4\_K\_M | 5.0 GB | 6 GB+ | Apache-2.0 |
| Qwen3 14B Instruct Q4\_K\_M | 9.0 GB | 10 GB+ | Apache-2.0 |
| Mistral Small 3.1 24B Q4\_K\_M | 14.3 GB | 16 GB+ | Apache-2.0 |

---

### Privacy and safety

- **All inference runs locally.** No audio, text, or session data leaves your
  computer during play. The app requires internet access only for the initial
  model download and for optional pack updates.
- **No telemetry.** The app does not phone home, collect crash reports, or send
  usage statistics.
- **Content filtering.** The simulator applies keyword pre-checks and output
  validation before presenting NPC dialogue. See
  [docs/safety-policy.md](/trust/safety-policy/) for details.
- **Microphone permission.** The OS will prompt for microphone access on first
  use of voice input. You can use the app in text-only mode without granting
  this permission.
- **Session data stays on your machine.** Session transcripts and debrief
  reports are stored in `~/.convsim/` (macOS/Linux) or
  `%USERPROFILE%\.convsim\` (Windows). You can delete this directory at any
  time to remove all local data.

Verify the offline guarantee:

```bash
node packages/convsim-cli/dist/index.js offline-smoke-test packs/official/job-interview-basic
```

---

### Known limitations in v0.1.0-alpha.1

- **Source install only.** There is no packaged installer in this alpha. The
  desktop app wrapper (`apps/desktop/`) exists but does not yet bundle
  `convsim-core`. Run the backend separately via `./scripts/dev.sh` — see
  [docs/install.md](/start/install/).
- **No auto-update.** Download new releases manually from the releases page.
- **No code signing.** macOS Gatekeeper and Windows SmartScreen will warn about
  unverified publishers when a packaged build is eventually available.
- **Voice input and output** are implemented but require separate manual runtime
  setup: whisper.cpp for STT
  ([`runtimes/whisper_cpp/`](https://github.com/ConversationSimulator/ConversationSimulator/tree/main/runtimes/whisper_cpp))
  and a local Kokoro server for TTS
  ([`runtimes/kokoro/`](https://github.com/ConversationSimulator/ConversationSimulator/tree/main/runtimes/kokoro)).
  See the runtime READMEs for setup steps.
  The app runs fully in text-only mode without these runtimes.
- **Screenshots in the README are SVG placeholders**, not real UI recordings.
  They will be replaced with actual screen captures at the Milestone 1 polish
  stage.
- **No community pack browser.** Pack sharing requires manual zip export/import
  via the Creator Workbench. A discovery feed is planned post-alpha.
- **CPU-only inference is slow on large models.** On machines without a
  supported GPU, a single NPC turn with Qwen3 14B can take 60–120 seconds.
  The Qwen3 4B starter model is significantly faster and recommended for
  CPU-only setups.
- **Real-model smoke testing is manual.** CI runs all acceptance tests with the
  fake runtime. A real-model playthrough requires downloading a model (~2.5 GB
  minimum) and is not yet automated in CI.

For a full list of post-alpha work items, see
[docs/post-alpha-issues.md](/dev/post-alpha-issues/).

---

### Source build

To build from source on a clean checkout:

```bash
git clone https://github.com/ConversationSimulator/ConversationSimulator
cd ConversationSimulator
./scripts/setup.sh            # install deps, create Python venv
pnpm --filter @convsim/web build
# desktop build (future):
# pnpm --filter @convsim/desktop build
```

See [docs/install.md](/start/install/) and
[docs/platform-notes.md](/play/platform-notes/) for full prerequisites and
platform-specific notes.

---

### Reporting bugs

Open an issue at <https://github.com/ConversationSimulator/ConversationSimulator/issues>.
Include:

- OS and version
- Output of `./scripts/first-run-check.sh` (or `first-run-check.ps1`)
- Log files from `~/.convsim/logs/`
- Steps to reproduce

For security vulnerabilities, follow the responsible disclosure process in
[SECURITY.md](/project/security/).

---

## Download and verify

Steam carries the ready-to-run app on Windows, macOS (Apple Silicon), Linux and
Steam Deck, along with the free demo. On Windows it is also in the Microsoft
Store. The store installs and updates the app, so there is nothing to verify by
hand. Store builds include the recommended AI model. A build from source
downloads it on first run, after showing its size and license. Either way the
app checks the model against the SHA-256 checksum in its registry before
loading it.

The GitHub releases carry release notes and source tags only: no installers and
no checksum files. If you find an installer for this app anywhere else, it did
not come from us. To run the full app without a store, build it from source at
a release tag. [Installation](/start/install/) covers both paths.

---

## System requirements

The macOS build runs on Apple Silicon only and needs macOS 14 Sonoma or later.
Intel Macs are not supported from Steam; a source build at a release tag still
runs on one. The minimums for every platform are in the table under
[System requirements](/start/install/#system-requirements) on the Installation
page.
