<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# Voice setup

Voice is optional. Text always works. When a player wants to speak their
turns and hear the replies, the app installs what that needs itself: one
button, one download, no command line. This page is the reference for that
install: what it fetches, where it puts it, how the app uses it, and what it
does not cover. It also describes how a spoken conversation takes turns
([Talking in a conversation](#talking-in-a-conversation)).

The download rules are those of the
[model download policy](model-download-policy.md): nothing is fetched before
the player presses a button on a screen that states the size, the source and
the licence, and no file is used that does not match its pinned SHA-256.

## Where a player finds it

- **Conversation brief.** While voice is not installed, the *Session setup*
  card opens with **Add voice** and an **Install voice** button showing the
  download size. The greyed-out **Hands-free voice** and **Push-to-talk
  voice** rows, the **NPC voice (TTS)** note and the **Runtime readiness**
  panel each carry a link that brings that button into view. Pressing one of
  those links starts nothing; only **Install voice** starts the download.
- **Settings → Voice output** (full app). The same card sits above **Voice
  readiness**. The Home screen's **Voice input** and **Voice output** rows,
  the **Set up voice** action of the **Voice features** health check, and the
  invitation below all open Settings at this section (`/settings#voice`).
- **First debrief** (full app). *Next time, say it out loud* is shown once,
  with the size of the download, and only where there is something to
  download: not when voice came with the app or already works, not while it is
  installing, and not on a computer with no engine build.

The install runs in the background. The player can keep setting up the
conversation, or start it in text, while it runs. When it finishes, voice
switches on without a restart, and on the brief **Hands-free voice** is
selected and the character's voice is ticked where the scenario supports
voice.

The demo edition offers the same install. See
[the demo decision record](steam-next-fest-demo.md#voice-in-the-demo).

## What is installed

About 559 MB in total on Windows x64. Sizes are download sizes.

| Asset | Size | Source | Licence |
|-------|------|--------|---------|
| Speech engine: [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) 1.13.8, the build for this platform | 20 to 28 MB | GitHub release `v1.13.8` | Apache-2.0. Includes ONNX Runtime (MIT) and eSpeak NG (GPL-3.0-or-later). |
| Listening model: Whisper *base*, multilingual, int8 | 161 MB | Hugging Face `csukuangfj/sherpa-onnx-whisper-base` at commit `bb53ee20…` | MIT |
| Voices: Kokoro v1.0, full precision, with its US and UK English lexicons | 366 MB | Hugging Face `csukuangfj/kokoro-multi-lang-v1_0` at commit `f7b96bb6…` | Apache-2.0 |
| Pronunciation data for the voices: eSpeak NG data | 7 MB | GitHub release `tts-models` of sherpa-onnx | GPL-3.0-or-later |

Every URL, size and SHA-256 is in
`services/convsim-core/convsim_core/voice/catalog.py`, and the card's **What
gets downloaded** lists them before the player presses the button. The Hugging
Face files are pinned to a commit, which cannot change. The engine is pinned
to a versioned release. The eSpeak NG data archive sits under a release tag
its publisher can re-upload to; if that happens its checksum stops matching
and installs fail, loudly, until the pin is updated.

The engine is a separate program that the app downloads from its publisher on
the player's request and runs as its own process. It is not part of the app's
distribution and nothing of it is linked into the app.

Each direction can be installed alone (`components: ["stt"]` or `["tts"]`);
both share the engine, which is downloaded once.

## Where it goes

Under the *voice folder*, `models/voice/` in the app's data folder, beside the
LLM models folder (`CONVSIM_VOICE_DIR` overrides it):

```
<voice folder>/
  engine/   bin/sherpa-onnx-offline[.exe], sherpa-onnx-offline-tts[.exe], libraries
  stt/      base-encoder.int8.onnx, base-decoder.int8.onnx, base-tokens.txt
  tts/      model.onnx, voices.bin, tokens.txt, lexicon-*.txt, espeak-ng-data/
  tmp/      audio in flight; emptied after each request
```

Synthesised sentences are cached as WAV under `cache/tts/` in the data folder.
**Settings → Voice output → Clear TTS cache** empties it.

Each asset folder holds a `.installed.json` marker written last. An asset
counts as installed when the marker names the catalog's current version and
its required files are present, so an interrupted install is never mistaken
for a finished one.

### Voice that ships with the app

Store builds on Steam and the Microsoft Store carry the same three folders,
with markers, in `bundled-voice/` beside the app; the desktop shell passes it
as `CONVSIM_BUNDLED_VOICE_DIR`. An asset found there, complete and of the
catalog's version, is used in place and counts as installed, so voice works
at first launch and the Welcome screen and brief offer no download. The app
never writes into that folder: a player's own install still goes to the voice
folder above, and **Remove voice** only ever removes that. The models are
handed to the engine by absolute path, so a shipped copy on a path that is
not plain ASCII is not used, and the download applies instead.

The folder is made at release time by the app's own installer:

```sh
python -m convsim_core.voice.bundle --platform linux-x64 bundled-voice
```

It downloads and checks every asset exactly as an install does, then adds
`LICENSES/`, a `NOTICE`, the GPL corresponding source of the engine
(`SOURCES/`: sherpa-onnx 1.13.8 and the eSpeak NG and piper-phonemize commits
its build pins, each by SHA-256) and `SHA256SUMS`. The Mac App Store edition
does not ship it (eSpeak NG is GPL-3.0).

## How an install runs

`POST /api/voice/setup/install` starts a job with one stage per missing asset
and a final check:

1. **Getting the speech engine**, **Downloading the listening model**,
   **Downloading the voices.** Each file is streamed to a `.part` in a staging
   folder, checked for size and SHA-256, and only then kept. The asset is
   assembled in staging and moved into place in one step.
2. **Checking that it works.** The engine is started once. A download that
   verified but cannot run on this machine fails here, in the installer, and
   not later in a silent conversation.

| What happens | Result |
|--------------|--------|
| Network drops | The job fails with `NETWORK`. Verified files and the interrupted `.part` are kept; **Try again** continues from there. |
| A file does not match its checksum | The job fails with `CHECKSUM` and the file is deleted. Nothing is installed from it. |
| The player cancels | The job ends as `cancelled` and the staging folder is removed. Assets that had already finished stay installed. |
| The app closes mid-install | Staged downloads are kept. Pressing **Install voice** again continues. |
| Not enough disk space | The job fails with `DISK` before downloading. |
| No engine build for this kind of computer | The card says so and offers no download. |

Jobs live in memory, not in the database. Nothing about a voice install has
to survive a restart except the files, and those do.

## Removing it

**Settings → Voice output → Built-in voice → Remove voice** deletes the
engine, the models and any staged download, after asking, and says how much
space it freed. Voice switches off at once and text keeps working; voice can
be installed again from the brief at any time. It is refused while an install
runs, and while a sentence is being spoken or transcribed (Windows keeps the
engine's files open), with a message that says so.

## Testing the microphone

Once speech-to-text is ready, **Settings → Voice output → Test your
microphone** (full app) records a few words and shows what the app heard. It
goes through the same steps as a spoken turn: microphone, conversion to WAV,
speech-to-text. The recording ends after ten seconds or when the player stops
it, and the microphone is then released. If nothing was heard, or the
microphone is blocked, missing or unplugged, it says which.

## Talking in a conversation

There are two ways to speak a turn. The player picks one under **Input mode**
on the brief and can switch in the reply box at any time. Typing works in
both, and **Text only** switches the microphone off for the rest of the
conversation.

### Hands-free voice

This is what the brief selects once speech-to-text is ready. The player
touches nothing: they talk, the character answers aloud, and the microphone
is handed back and forth by the app. One status area in the reply box says
whose turn it is.

The player is not expected to scroll either. The reply box stays at the
bottom of the window in a hands-free conversation, wherever the page is
scrolled to, and keeps one height through a turn, so the page does not move
when the count starts or the character begins to reply. The page itself
follows the conversation until the player scrolls up to look at something.
In a window at least 1200 px wide (the app opens at 1280) the character, the
scene and **What decides this** sit beside the conversation, so the whole
screen is in view at once.

1. **Your turn.** The microphone opens by itself after the character's
   opening line and after each reply. With the character's voice on, that is
   the moment the last sentence has finished playing. With it off, it is the
   moment the reply's words are complete. There is no delay, because people
   answer within a fifth of a second: whoever does is heard from their first
   word. The first time, the microphone has to be allowed once: until it is,
   the reply box shows a button for that, and listening starts as soon as it
   is granted.
2. **Hearing you.** Sound counts as speech once it has stayed above the
   speech level for 150 ms, so a click does not start a turn. A sound that is
   there as the microphone opens has to last 200 ms, because it may be the
   last of the character's voice in the room.
3. **The wait.** When the player goes quiet a timer appears and counts up,
   as a ring and as a number ("1.4 s / 3 s"), to the wait: 3 seconds unless
   the player chose another. Speaking again clears it, and the next pause is
   counted from nothing. A player who stops to think is not cut off.
4. **Sending.** When the count reaches the wait the recording is closed,
   turned into words and sent. Nothing is shown for approval and nothing is
   pressed. A recording with no words in it is not sent: the status says
   "Didn't catch that" and listening starts again.

   One turn can be two minutes long, counted from the first word. The status
   counts the last twenty seconds down. When they are up the turn is sent at
   the player's next pause, however short, so nobody is stopped in the middle
   of a sentence. Only a turn that goes ten seconds more without any pause is
   sent as it stands.
5. **Their turn.** From the moment the words are sent until the character
   has finished thinking and finished speaking, the microphone is off.
   Nothing is recorded and nothing is measured. The microphone button is
   locked and says why, and Space, a gamepad and a tap do nothing. The
   player cannot cut in by accident, and a turn sent hands-free is never
   reported as an interruption, whatever the **Barge-in** setting says.

Then it is the player's turn again. The loop stops when the conversation
ends or fails, when the player leaves the screen, and when they switch to
push-to-talk or to text. Whatever was being recorded at that moment is thrown
away, not sent.

Three shortcuts exist and none is needed. **Space** pauses and resumes
listening; a gamepad's push-to-talk button does the same. **Enter** sends
what was said without waiting out the count. **Esc** throws it away and
starts the turn again. Typing a reply pauses listening for as long as there
is text in the box.

The wait is 2, 3, 4 or 5 seconds. It is set under **Settings → Voice output
→ Talking** in the full app and under **Settings → Talking** in the demo,
whose Settings has no voice panel. In either edition it is also in
**Listening settings** in the reply box, which holds the microphone level and
its calibration too. It is kept on this computer
(`convsim.voice.handsFreeWaitMs`).

### When something goes wrong

Hands-free leaves the player nothing to press, so nothing may leave it
waiting for ever. Each of these ends by itself, and the status area says what
happened.

| What happens | What the app does |
|--------------|-------------------|
| The character's voice stalls: a sentence has not started 100 seconds after it was due, stops moving for 8 seconds once started, or runs past 10 minutes | The voice is stopped and the rest of that reply is not spoken. The turn passes to the player, and the status says *The voice stopped before the reply was finished, so it is your turn.* The whole reply is in the transcript. The next reply is spoken as usual. A sentence that ended without saying so is simply followed by the next one. |
| Speech-to-text fails on a recording, or does not answer within 90 seconds | The reply box says the speech could not be transcribed, and listening starts again. After two failures in a row listening pauses until the player resumes it. |
| Speech-to-text is not installed | Listening pauses and the status says so. Typing still works. |
| A recording that was closed is not handed over within 10 seconds | It is given up. The status says *Didn't catch that* and listening starts again. |
| A turn fails while the player's next words are being said, or are waiting to be sent | Those words answer a turn the conversation does not hold, so they are not sent. They are put in the reply box, listening pauses, and the status says *The last turn was not saved, so your words were not sent.* Sending or clearing the box starts listening again. Words begun after the failure are sent as usual. |
| A turn fails while a typed message is queued behind it | The message goes back into the reply box instead of staying queued. |
| The microphone is unplugged, or the system takes it back | The reply box says *The microphone was disconnected.* What was being said is not sent: it is half a sentence. The app asks for a microphone again at once, in case there is another, and each time a sound device is plugged in, and listening picks up by itself. **Enable mic** does the same by hand. A pause the player chose is still a pause afterwards. |
| The microphone's loudness cannot be measured | The conversation says so and uses push-to-talk. |
| Access to the microphone is denied | The reply box says so and offers **Try again**, for when it has been allowed in the system's settings. Typing still works. |

### Push-to-talk voice

Hold the microphone button, or Space when not typing, speak, and let go.
The words are sent as soon as they are transcribed. A recording ends by
itself after two minutes. If the microphone is unplugged in the middle of
one, it is not sent and the reply box says so. If the character is
speaking when a recording starts and **Barge-in** is on, their voice fades
out and the turn is sent as an interruption. Push-to-talk is the only mode
in which a player can cut in.

### Checking the words first

**Check my words before sending** is off by default
(`convsim.voice.reviewBeforeSend`). It is beside the wait in Settings:
**Voice output → Talking** in the full app, **Talking** in the demo. Switched
on, it brings back the review box in both modes: the transcript is shown, can
be corrected, and is sent only when the player sends it. In hands-free the
microphone stays off while the box is open.

### Limits

- The microphone is off while the character speaks, so their voice from the
  speakers is not taken for the player's. Headphones are not needed.
- Speech-to-text can make a word out of a noise. A noise shorter than
  150 ms does not start a turn; a longer one can, and Esc throws it away.
- Speech-to-text does not know that it is hearing a price, and writes
  "thirteen eight" as "13/8", "138" or "13,000-8". In a scenario that
  negotiates one, the engine writes it in full ("13,800") before it is sent;
  the app sends the conversation's id with each recording for that
  ([Scenario logic](scenario-logic.md#a-negotiation)). Now and then a price
  comes out too garbled to recover. It is then left as it was heard, and the
  words that were sent are in the conversation for the player to see.
- An uncalibrated microphone starts from a fixed speech level, lowered in a
  quiet room toward four times the room's own loudness. In a noisy room,
  the noise calibration under **Listening settings** sets the level from a
  measurement.
- A reply is spoken while its turn is still being saved, and the player may
  answer as soon as it has been spoken. The voice of a reply's last sentence
  is announced just after its words, so the microphone waits half a second
  after the words are complete before it takes the reply to have no more
  voice. Two kinds of sentence are synthesised only once the turn is saved:
  the rest of a line that changed under what had been spoken, and a closing
  line. The microphone can be open when that audio arrives. It closes, and
  whatever was being said or was waiting to be sent is dropped, not sent.
- A screen reader speaks through the same loudspeakers the microphone
  listens to, so while the microphone is open the app gives it nothing to
  read out, with one exception. When the turn passes to the other person it
  says so, and that the microphone will open by itself afterwards; whose turn
  it is, what was not heard and what changed in the scene are on the screen.
  The exception is what the character says when they have no voice: that is
  read out of the transcript as the turn passes to the player. With a screen
  reader, use headphones, or push-to-talk, where everything is read out.
- Listening carries on while the app's window is in the background or
  minimised. **Space** pauses it.
- If the web view cannot measure the microphone's loudness, the
  conversation says so and uses push-to-talk.

The rules are a pure state machine, `apps/web/src/lib/handsFreeLoop.ts`,
with no microphone or clock of its own; `hooks/useHandsFreeLoop.ts` feeds it
loudness samples twenty times a second and does what it decides, and
`components/HandsFreeStatus.tsx` shows its state.

## How the app uses it

Once the files are there, the default speech-to-text and text-to-speech
workers (`whisper_cpp` and `kokoro`, the set-it-up-yourself ones) give way to
`sherpa_whisper` and `sherpa_kokoro`. A worker chosen explicitly with
`CONVSIM_STT_WORKER_ID` or `CONVSIM_TTS_WORKER_ID` is left alone.

The engine is a set of command-line programs. The app runs one short process
per request: about a second to load the model, then the work.

- **Speaking a turn.** The app converts the recording to 16 kHz mono WAV in
  the web view before uploading it (`apps/web/src/lib/wavAudio.ts`), so the
  player needs no ffmpeg. Whisper hears 30 seconds at a time, so a longer
  recording is cut at the quietest moment near each 28-second mark and the
  pieces are transcribed in one engine run. Any Whisper language works; the
  session's language is passed as a hint. A hands-free recording is first
  cut to the part that holds the speech, with 0.6 s kept before it and 0.5 s
  after it, so the wait itself is not transcribed.
- **Hearing a reply.** Each sentence is synthesised by its own process, up to
  three at a time on a machine with twelve or more cores, two with six or
  more, otherwise one. English uses Kokoro's lexicon (British for the `bf_`
  and `bm_` voices) with eSpeak NG for words it lacks. Spanish, French,
  Italian, Portuguese and Hindi are phonemised by eSpeak NG. In any other
  language the reply stays text, and the brief says so before the
  conversation starts.
- **Playing it.** The reply's words never wait for its audio (issue #533).
  The start and turn responses answer as soon as the words exist and list
  each sentence as pending, with the address it will be spoken from
  (`GET /api/sessions/{id}/speech/{turn}/{index}`). Synthesis runs behind the
  response. A request to a sentence's address waits until that sentence is
  ready, so the conversation screen simply queues the addresses: the first
  sentence is heard as soon as it is synthesised and the rest follow in
  order. A sentence whose synthesis failed answers 404 and is skipped. The
  character's thinking pause is a target, not an addition: what the player
  already waited for the reply is taken off it.

Only the thirteen approved built-in voices can be used: ten English ones, two
Spanish (`ef_dora`, `em_alex`) and a French one (`ff_siwis`). A pack casts
one for each character in the NPC file (`voice.voice_id`); the brief selects
it, and the player can still change it. The official packs cast every
character their text describes as she or he; a character written as they is
left to the player's default voice. A pack marked `requirements.voice_support:
true` has the character's voice switched on by default once voice is
installed; the five player-facing official packs are marked.

Two engine details are handled in `voice/engine.py`:

- The engine is started in the voice folder and given paths relative to it,
  so the absolute path, which contains the player's user name, never has to
  survive its command line.
- On Windows the engine reads its arguments in the legacy "ANSI" code page
  and then treats them as UTF-8. Curly quotes, dashes and ellipses are
  replaced with their plain forms, and accented text is passed as the string
  whose ANSI encoding is the wanted UTF-8.

## Why engine 1.13.8

The 2.x line removed eSpeak NG. With it went any pronunciation for a word
missing from the Kokoro lexicon: 2.0.1 skips such words without a sound.
"reasons", "noticed", "failures" and "that's" are all missing. 1.13.8 is the
last release that speaks every word, and it is what the catalog pins. A test
(`test_engine_stays_on_the_release_line_that_speaks_every_word`) keeps the pin
from moving to 2.x by accident.

The full-precision Kokoro model is used, not the 114 MB int8 one, because it
synthesised three to five times faster on the same machine.

Measured on the development machine (Windows 11, 32 logical cores, four
threads per process), round-tripping synthesised speech back through Whisper:

| Operation | Time |
|-----------|------|
| Whole install, 559 MB | 85 s |
| Synthesise a 4.4 s sentence (load + synthesis) | 2.1 s |
| Synthesise a one-word reply | 1.1 s |
| The same sentence with the int8 model | 4.4 to 6.3 s |
| Transcribe a 4.7 s recording | 0.9 s |
| Transcribe a 36 s recording (split in two) | 3.0 s |

## Tested where

The install was developed and run by hand on **Windows x64**, in the web UI
and in a PyInstaller build of the core.

On every shipping platform the check is automated: the **Voice smoke**
workflow (`.github/workflows/voice-smoke.yml`) runs `scripts/voice-smoke.py`
on Linux x86_64, macOS on Apple Silicon and Windows x86_64. It installs the
pinned engine and models through the app's own installer, starts the engine,
then round-trips four sentences: each is synthesised with a Kokoro voice,
transcribed with Whisper, and compared word for word with what went in. The
sentences are the ones that have broken before: words missing from the Kokoro
lexicon, curly quotes with an ellipsis, a British voice, and Spanish with its
accents. It runs when the pins or the engine code change, and every Monday,
so a pin that has moved at its source fails there before it fails for a
player.

```bash
python scripts/voice-smoke.py                # full round trip, ~560 MB
python scripts/voice-smoke.py --engine-only  # engine download and start, ~25 MB
```

What no machine checks is a person speaking into a microphone and hearing the
reply in the packaged app. Demo gate D-11 is that check on each platform.

## API

| Request | Purpose |
|---------|---------|
| `GET /api/voice/setup` | What voice needs here, what is installed, the running or most recent job. Downloads nothing. |
| `POST /api/voice/setup/install` | Body `{"components": []}`; empty means everything not ready. Starts a job, or returns the one already running. |
| `GET /api/voice/setup/install/{id}` | Job status and per-stage byte counts. |
| `DELETE /api/voice/setup/install/{id}` | Cancel. 409 once the job has ended. |
| `DELETE /api/voice/setup` | Remove the in-app install and report the bytes freed. 409 while an install runs or a file is in use. A voice set up by hand is not touched. |
| `GET /api/sessions/{id}/speech/{turn}/{index}` | One sentence of a reply as WAV. Waits while the sentence is being synthesised; 404 when there is no audio for it. |

Readiness is reported where it always was: `runtime.stt_ready` and
`runtime.tts_ready` on `GET /api/health`.

## Setting voice up by hand

The earlier routes still work and are what a developer uses to try another
engine: a `whisper-cli` on the PATH with a GGML model
([`runtimes/whisper_cpp`](../runtimes/whisper_cpp/README.md)), and a Kokoro
server on port 7358 ([`runtimes/kokoro`](../runtimes/kokoro/README.md)). An
in-app install takes over from them once it is complete.

## Not covered

- **A native voice for every language.** Italian, Portuguese and Hindi are
  spoken by one of the approved voices with eSpeak NG phonemes, so with an
  accent.
- **Silero VAD.** Hands-free turn-taking runs in the web view, by loudness
  ([Talking in a conversation](#talking-in-a-conversation)), and needs only
  speech-to-text. The Silero model is used for noise calibration alone and is
  not part of this install, and the **Voice features** health check does not
  count it as missing.

## Changing a pin

1. Edit `voice/catalog.py`: URL, size and SHA-256 together. Bump the asset's
   `version` so existing installs are replaced. For an engine change, update
   `SOURCES` in `voice/bundle.py` too: the new release's source, and the
   eSpeak NG and piper-phonemize commits and digests its
   `cmake/espeak-ng-for-piper.cmake` and `cmake/piper-phonemize.cmake` give.
2. Run `python scripts/voice-smoke.py`: a real install into a scratch folder
   and four round trips.
3. Open the pull request. The Voice smoke workflow repeats step 2 on Linux,
   macOS and Windows. For an engine change, also read the engine's release
   notes for changes to pronunciation.
