// SPDX-License-Identifier: Apache-2.0
//
// The hands-free conversation loop, as a pure state machine.
//
// Hands-free means the player never touches anything: the microphone opens by
// itself when it is their turn, a visible timer counts the quiet after they
// stop talking, and their words are sent when it runs out. Two things must
// never happen. The player must not be cut off because they paused to think,
// so the quiet has to last the whole wait and any more speech starts it again.
// And the player must not talk over the other person, so from the moment a
// turn is sent until the reply has been thought of and spoken the microphone
// is off.
//
// Everything that decides those two things is in this file and none of it
// touches a microphone, a timer or the screen: `handsFreeStep` takes the state
// and one event and returns the next state and what to do about it. The hook
// (hooks/useHandsFreeLoop.ts) feeds it loudness samples and does what it says.

export type HandsFreePhase =
  /** The loop is not running: another input mode, no microphone, or the session is over. */
  | 'off'
  /** The other person is thinking or speaking. The microphone is off. */
  | 'locked'
  /** It is the player's turn; a short guard runs before the microphone opens. */
  | 'opening'
  /** The microphone is open and no speech has been heard yet. */
  | 'listening'
  /** The player is speaking. */
  | 'hearing'
  /** The player has gone quiet; the wait is being counted. */
  | 'pausing'
  /** The recording is closed and is being turned into words and sent. */
  | 'sending'
  /** Opt-in: the player is checking the words before they are sent. */
  | 'reviewing'
  /** The player paused listening. */
  | 'paused'

export type HandsFreeNotice =
  | 'none'
  /** The recording held no words. */
  | 'not_heard'
  /** Speech-to-text failed on this recording. */
  | 'stt_failed'
  /** Speech-to-text is not installed, so listening was paused. */
  | 'stt_unavailable'
  /**
   * The turn the player was answering failed, so their words were handed back
   * to them instead of being sent, and listening was paused.
   */
  | 'kept'

export interface HandsFreeConfig {
  /** Quiet needed, after speech, before the turn is sent. */
  waitMs: number
  /** Loud audio needed before it counts as speech, so a click does not start a turn. */
  onsetMs: number
  /** Loud audio needed to call off a wait that is being counted. */
  resumeMs: number
  /** Quiet needed before the wait is shown, so the gaps between words do not flash it. */
  pauseShowMs: number
  /** Delay between the other person finishing and the microphone opening. */
  guardMs: number
  /** Longest recording, measured from when the microphone opened. */
  maxRecordingMs: number
  /** A recording that has heard nothing for this long is started again. */
  listenWindowMs: number
  /** Loudness (RMS, 0–1) that counts as speech. */
  threshold: number
  /** Speech lasts until the loudness falls below `threshold * releaseRatio`. */
  releaseRatio: number
  /** After sending, how long to wait for the other person to start replying. */
  submitGraceMs: number
  /** How long a recording that was told to stop may take to hand over its audio. */
  audioGraceMs: number
  /** Audio kept before the first speech when the recording is trimmed. */
  preRollMs: number
  /** Audio kept after the last speech when the recording is trimmed. */
  postRollMs: number
}

/**
 * The loudness that counts as speech until the microphone is calibrated or
 * the player moves the slider. hooks/useVad.ts stores it as its default.
 */
export const DEFAULT_SPEECH_THRESHOLD = 0.05

export const DEFAULT_HANDS_FREE_CONFIG: HandsFreeConfig = {
  waitMs: 3000,
  onsetMs: 150,
  resumeMs: 100,
  pauseShowMs: 350,
  guardMs: 250,
  maxRecordingMs: 59_500,
  listenWindowMs: 20_000,
  threshold: DEFAULT_SPEECH_THRESHOLD,
  releaseRatio: 0.6,
  submitGraceMs: 2_000,
  audioGraceMs: 10_000,
  preRollMs: 600,
  postRollMs: 500,
}

/** The part of a recording to keep, in milliseconds from its start. */
export interface HandsFreeTrim {
  startMs: number
  /** Null keeps everything to the end. */
  endMs: number | null
}

export interface HandsFreeState {
  phase: HandsFreePhase
  /** The loop is switched on: hands-free mode, a microphone, a live session. */
  running: boolean
  /** The other person is thinking or speaking, or the conversation cannot take a turn. */
  counterpartBusy: boolean
  /** The player paused listening. */
  userPaused: boolean
  /** When the guard before the microphone opens ends. */
  openAt: number | null
  /** When the current recording began. */
  recordingStartedAt: number | null
  /** Start of the current run of loud audio that has not yet counted as speech. */
  loudSince: number | null
  /** When this utterance's speech began. */
  speechStartedAt: number | null
  /** The last moment the player was heard. */
  lastLoudAt: number | null
  /** Start of the quiet that is being counted. Null while the player is speaking. */
  silenceSince: number | null
  /** A turn was sent and the other person has not started replying yet. */
  awaitingReplySince: number | null
  /** The recording is closing; its audio is cut to this when it arrives. */
  pendingTrim: HandsFreeTrim | null
  /** When the recording was told to stop. Null once its audio has arrived. */
  closingSince: number | null
  notice: HandsFreeNotice
}

export type HandsFreeEvent =
  /** The loop was switched on or off. */
  | { type: 'configure'; running: boolean; now: number }
  /** The other person started or stopped being busy. */
  | { type: 'counterpart'; busy: boolean; now: number }
  /** Time passed. `level` is the microphone's loudness when it is open. */
  | { type: 'tick'; now: number; level?: number }
  | { type: 'pause'; now: number }
  | { type: 'resume'; now: number }
  /** The player asked for their words to be sent without waiting. */
  | { type: 'send_now'; now: number }
  /** The player asked to throw this utterance away and start again. */
  | { type: 'start_over'; now: number }
  /** A recording's audio arrived. */
  | { type: 'audio'; now: number }
  /** What became of the recording that was being sent. */
  | {
      type: 'transcript'
      outcome: 'submitted' | 'review' | 'kept' | 'empty' | 'failed' | 'unavailable'
      now: number
    }
  /** The player finished checking the words. */
  | { type: 'review'; outcome: 'confirmed' | 'discarded'; now: number }

export type HandsFreeEffect =
  /** Switch the microphone on: start measuring loudness and a new recording. */
  | { type: 'open_mic' }
  /** Throw away the recording so far and start a new one. The microphone stays open. */
  | { type: 'restart_recording' }
  /** Switch the microphone off and throw the recording away. */
  | { type: 'close_mic' }
  /** Switch the microphone off and end the recording; its audio will arrive. */
  | { type: 'stop_recording' }
  /** Switch the microphone off; the recording has already ended. */
  | { type: 'release_mic' }
  /** Turn the audio that just arrived into words, cut to `trim`. */
  | { type: 'transcribe'; trim: HandsFreeTrim }

export interface HandsFreeStep {
  state: HandsFreeState
  effects: HandsFreeEffect[]
}

export function initialHandsFreeState(): HandsFreeState {
  return {
    phase: 'off',
    running: false,
    // Until told otherwise the other person has the floor: a loop that
    // assumed the opposite would open the microphone over the opening line.
    counterpartBusy: true,
    userPaused: false,
    openAt: null,
    recordingStartedAt: null,
    loudSince: null,
    speechStartedAt: null,
    lastLoudAt: null,
    silenceSince: null,
    awaitingReplySince: null,
    pendingTrim: null,
    closingSince: null,
    notice: 'none',
  }
}

/** Whether the microphone is recording in this phase. */
export function isMicOpen(phase: HandsFreePhase): boolean {
  return phase === 'listening' || phase === 'hearing' || phase === 'pausing'
}

/** How much of the wait has been counted, for the timer on screen. */
export function silenceElapsedMs(state: HandsFreeState, now: number, waitMs: number): number {
  if (state.silenceSince === null) return 0
  if (state.phase !== 'pausing' && state.phase !== 'hearing') return 0
  return Math.max(0, Math.min(waitMs, now - state.silenceSince))
}

const NO_UTTERANCE = {
  openAt: null,
  recordingStartedAt: null,
  loudSince: null,
  speechStartedAt: null,
  lastLoudAt: null,
  silenceSince: null,
  pendingTrim: null,
  closingSince: null,
} as const

/** Where the loop rests when the microphone is not open. */
function settle(state: HandsFreeState, now: number, guardMs: number): HandsFreeState {
  const base: HandsFreeState = { ...state, ...NO_UTTERANCE, awaitingReplySince: null }
  if (!state.running) return { ...base, phase: 'off' }
  if (state.userPaused) return { ...base, phase: 'paused' }
  if (state.counterpartBusy) return { ...base, phase: 'locked' }
  return { ...base, phase: 'opening', openAt: now + guardMs }
}

/** The stretch of the recording that holds the utterance, with a little either side. */
function utteranceTrim(state: HandsFreeState, config: HandsFreeConfig, endAt: number): HandsFreeTrim {
  const startedAt = state.recordingStartedAt ?? endAt
  const speechAt = state.speechStartedAt ?? startedAt
  return {
    startMs: Math.max(0, speechAt - startedAt - config.preRollMs),
    endMs: Math.max(0, endAt - startedAt) + config.postRollMs,
  }
}

/** Close the recording and send it. */
function finish(state: HandsFreeState, trim: HandsFreeTrim, now: number): HandsFreeStep {
  return {
    state: { ...state, phase: 'sending', loudSince: null, pendingTrim: trim, closingSince: now },
    effects: [{ type: 'stop_recording' }],
  }
}

function same(state: HandsFreeState): HandsFreeStep {
  return { state, effects: [] }
}

function tick(state: HandsFreeState, now: number, level: number | undefined, config: HandsFreeConfig): HandsFreeStep {
  const on = config.threshold
  const release = on * config.releaseRatio
  const recordedFor = state.recordingStartedAt === null ? 0 : now - state.recordingStartedAt
  const capReached = recordedFor >= config.maxRecordingMs

  switch (state.phase) {
    case 'opening': {
      if (state.openAt === null || now < state.openAt) return same(state)
      return {
        state: { ...state, ...NO_UTTERANCE, phase: 'listening', recordingStartedAt: now },
        effects: [{ type: 'open_mic' }],
      }
    }

    case 'locked': {
      // A turn was sent but the other person never became busy (the
      // conversation refused it). Without this the loop would wait forever
      // for a reply that is not coming.
      if (
        state.awaitingReplySince !== null &&
        !state.counterpartBusy &&
        now - state.awaitingReplySince >= config.submitGraceMs
      ) {
        return same(settle(state, now, 0))
      }
      return same(state)
    }

    case 'listening': {
      let loudSince = state.loudSince
      if (level !== undefined) {
        if (level >= on) {
          if (loudSince === null) {
            loudSince = now
          } else if (now - loudSince >= config.onsetMs) {
            return same({
              ...state,
              phase: 'hearing',
              loudSince: null,
              speechStartedAt: loudSince,
              lastLoudAt: now,
              silenceSince: null,
              notice: 'none',
            })
          }
        } else if (level < release) {
          loudSince = null
        }
      }
      // Nothing heard for a while: start the recording again, so a long
      // think before speaking is not sent as a long silence, and the length
      // cap is counted from near the first word.
      if ((loudSince === null && recordedFor >= config.listenWindowMs) || capReached) {
        return {
          state: { ...state, loudSince: null, recordingStartedAt: now },
          effects: [{ type: 'restart_recording' }],
        }
      }
      return loudSince === state.loudSince ? same(state) : same({ ...state, loudSince })
    }

    case 'hearing': {
      let { lastLoudAt, silenceSince } = state
      if (level !== undefined) {
        if (silenceSince === null) {
          // Speaking: it lasts until the loudness falls below the release level.
          if (level < release) silenceSince = now
          else lastLoudAt = now
        } else if (level >= on) {
          // Quiet for a moment, and now speech again.
          silenceSince = null
          lastLoudAt = now
        }
      }
      const next = { ...state, lastLoudAt, silenceSince }
      if (capReached) return finish(next, utteranceTrim(next, config, now), now)
      if (silenceSince !== null && now - silenceSince >= config.waitMs) {
        return finish(next, utteranceTrim(next, config, lastLoudAt ?? silenceSince), now)
      }
      if (silenceSince !== null && now - silenceSince >= config.pauseShowMs) {
        return same({ ...next, phase: 'pausing', loudSince: null })
      }
      return same(next)
    }

    case 'pausing': {
      let loudSince = state.loudSince
      if (level !== undefined) {
        if (level >= on) {
          if (loudSince === null) loudSince = now
          if (now - loudSince >= config.resumeMs) {
            // The player carried on: the wait starts again from nothing.
            return same({ ...state, phase: 'hearing', loudSince: null, silenceSince: null, lastLoudAt: now })
          }
        } else if (level < release) {
          loudSince = null
        }
      }
      // A run of loud audio that never came to anything is forgotten, so
      // noise hovering between the two levels cannot hold the turn back.
      if (loudSince !== null && now - loudSince > config.resumeMs * 3) loudSince = null
      const next = { ...state, loudSince }
      const heardUntil = state.lastLoudAt ?? state.silenceSince ?? now
      if (capReached) return finish(next, utteranceTrim(next, config, heardUntil), now)
      // While the player may be starting to speak again the turn is not
      // sent: cutting them off at the last instant is the one thing this
      // loop exists to prevent.
      if (loudSince === null && state.silenceSince !== null && now - state.silenceSince >= config.waitMs) {
        return finish(next, utteranceTrim(next, config, heardUntil), now)
      }
      return loudSince === state.loudSince ? same(state) : same(next)
    }

    case 'sending': {
      // The recording was told to stop and its audio never came. Nothing else
      // would ever move the loop on from here, so it gives the utterance up
      // and listens again.
      if (
        state.pendingTrim !== null &&
        state.closingSince !== null &&
        now - state.closingSince >= config.audioGraceMs
      ) {
        return {
          state: settle({ ...state, notice: 'not_heard' }, now, 0),
          effects: [{ type: 'close_mic' }],
        }
      }
      return same(state)
    }

    default:
      return same(state)
  }
}

/**
 * Advance the loop by one event.
 *
 * Pure: the same state, event and config always give the same answer, and
 * nothing outside the return value changes.
 */
export function handsFreeStep(
  state: HandsFreeState,
  event: HandsFreeEvent,
  config: HandsFreeConfig = DEFAULT_HANDS_FREE_CONFIG,
): HandsFreeStep {
  switch (event.type) {
    case 'configure': {
      if (event.running === state.running) return same(state)
      if (!event.running) {
        // A recording that is still open, or closing, is thrown away.
        const drop = isMicOpen(state.phase) || state.pendingTrim !== null
        return {
          state: {
            ...state,
            ...NO_UTTERANCE,
            phase: 'off',
            running: false,
            userPaused: false,
            awaitingReplySince: null,
            notice: 'none',
          },
          effects: drop ? [{ type: 'close_mic' }] : [],
        }
      }
      return same(settle({ ...state, running: true }, event.now, config.guardMs))
    }

    case 'counterpart': {
      // Being told again what is already known changes nothing.
      if (event.busy === state.counterpartBusy) return same(state)
      const next: HandsFreeState = {
        ...state,
        counterpartBusy: event.busy,
        // A new turn is under way: what went wrong with the last recording
        // is no longer news. A missing speech engine still is.
        notice: event.busy && state.notice !== 'stt_unavailable' ? 'none' : state.notice,
      }
      if (!state.running) return same(next)
      if (event.busy) {
        switch (state.phase) {
          case 'opening':
            return same(settle(next, event.now, 0))
          case 'listening':
          case 'hearing':
          case 'pausing':
            // The other person has the floor: whatever was being said is not
            // sent over them.
            return { state: settle(next, event.now, 0), effects: [{ type: 'close_mic' }] }
          case 'sending':
            return {
              state: settle(next, event.now, 0),
              effects: state.pendingTrim !== null ? [{ type: 'close_mic' }] : [],
            }
          case 'reviewing':
            return same(settle(next, event.now, 0))
          case 'locked':
            // The reply this turn was waiting for has started.
            return same({ ...next, awaitingReplySince: null })
          default:
            return same(next)
        }
      }
      if (state.phase === 'locked') return same(settle(next, event.now, config.guardMs))
      return same(next)
    }

    case 'tick':
      return tick(state, event.now, event.level, config)

    case 'pause': {
      if (!state.running || state.userPaused) return same(state)
      const next = { ...state, userPaused: true }
      if (state.phase === 'opening') return same(settle(next, event.now, 0))
      if (isMicOpen(state.phase)) {
        return { state: settle(next, event.now, 0), effects: [{ type: 'close_mic' }] }
      }
      // Locked, sending or reviewing: what is under way finishes, and the
      // loop then rests paused instead of opening the microphone.
      return same(next)
    }

    case 'resume': {
      if (!state.running || !state.userPaused) return same(state)
      const next: HandsFreeState = {
        ...state,
        userPaused: false,
        // What the pause was for is over once the player resumes.
        notice: state.notice === 'stt_unavailable' || state.notice === 'kept' ? 'none' : state.notice,
      }
      if (state.phase === 'paused') return same(settle(next, event.now, 0))
      return same(next)
    }

    case 'send_now': {
      // Only once there is something to send. While the other person has the
      // floor, or before any speech was heard, the request does nothing.
      if (state.phase !== 'hearing' && state.phase !== 'pausing') return same(state)
      return finish(state, utteranceTrim(state, config, event.now), event.now)
    }

    case 'start_over': {
      if (state.phase !== 'hearing' && state.phase !== 'pausing') return same(state)
      return {
        state: { ...state, ...NO_UTTERANCE, phase: 'listening', recordingStartedAt: event.now },
        effects: [{ type: 'restart_recording' }],
      }
    }

    case 'audio': {
      if (state.phase === 'sending' && state.pendingTrim !== null) {
        return {
          state: { ...state, pendingTrim: null, closingSince: null },
          effects: [{ type: 'transcribe', trim: state.pendingTrim }],
        }
      }
      if (state.phase === 'hearing' || state.phase === 'pausing') {
        // The recorder stopped by itself at its own length cap: what it
        // captured is sent.
        const endAt = state.phase === 'pausing' ? state.lastLoudAt ?? event.now : event.now
        return {
          state: { ...state, phase: 'sending', loudSince: null, pendingTrim: null },
          effects: [{ type: 'release_mic' }, { type: 'transcribe', trim: utteranceTrim(state, config, endAt) }],
        }
      }
      if (state.phase === 'listening') {
        return {
          state: { ...state, loudSince: null, recordingStartedAt: event.now },
          effects: [{ type: 'restart_recording' }],
        }
      }
      // Audio from a recording the loop has already given up on.
      return same(state)
    }

    case 'transcript': {
      if (state.phase !== 'sending') return same(state)
      switch (event.outcome) {
        case 'submitted':
          return same({
            ...state,
            ...NO_UTTERANCE,
            phase: 'locked',
            awaitingReplySince: event.now,
            notice: 'none',
          })
        case 'review':
          return same({ ...state, ...NO_UTTERANCE, phase: 'reviewing' })
        case 'kept':
          // The turn these words answered failed. They were handed back to
          // the player, who decides what happens to them: listening stops
          // until they resume it, so nothing is said over the decision.
          return same(settle({ ...state, notice: 'kept', userPaused: true }, event.now, 0))
        case 'empty':
          return same(settle({ ...state, notice: 'not_heard' }, event.now, 0))
        case 'failed':
          return same(settle({ ...state, notice: 'stt_failed' }, event.now, 0))
        case 'unavailable':
          // Without speech-to-text every further recording would fail the
          // same way, so listening stops until the player resumes it.
          return same(settle({ ...state, notice: 'stt_unavailable', userPaused: true }, event.now, 0))
      }
      return same(state)
    }

    case 'review': {
      if (state.phase !== 'reviewing') return same(state)
      if (event.outcome === 'confirmed') return same({ ...state, phase: 'sending', pendingTrim: null })
      return same(settle(state, event.now, 0))
    }
  }
}

// ---------------------------------------------------------------------------
// Loudness that counts as speech
// ---------------------------------------------------------------------------

/** The lowest the speech level is ever lowered to in a quiet room. */
export const MIN_ADAPTIVE_THRESHOLD = 0.02
/** Speech must be this many times louder than the room. */
const AMBIENT_MARGIN = 4
// How far one sample moves the room estimate. The loop samples about twenty
// times a second, so a quieter sample is believed within a few tenths of a
// second, a louder one that is still below the speech level within about a
// second, and one loud enough to be speech only after about twenty seconds.
const AMBIENT_FALL = 0.3
const AMBIENT_RISE = 0.05
const AMBIENT_RISE_LOUD = 0.0025

/**
 * The room's loudness, learned one sample at a time while the microphone is open.
 *
 * `releaseLevel` is the level below which a sample is taken to be the room
 * and not speech. Quieter samples pull the estimate down quickly and louder
 * ones raise it slowly, so one quiet moment is trusted more than a noisy one.
 * A sample loud enough to be speech still raises it, very slowly: a sentence
 * barely moves it, but a fan that came on and stays on is learned, so it
 * cannot hold the turn open for ever.
 */
export function learnAmbient(ambient: number | null, level: number, releaseLevel: number): number | null {
  if (!Number.isFinite(level) || level < 0) return ambient
  if (ambient === null) return level
  if (level <= ambient) return ambient + (level - ambient) * AMBIENT_FALL
  const rate = level < releaseLevel ? AMBIENT_RISE : AMBIENT_RISE_LOUD
  return ambient + (level - ambient) * rate
}

/**
 * The speech level for a microphone that was never calibrated.
 *
 * `base` is the stored level. In a quiet room it is lowered toward four times
 * the room's loudness, so a soft voice is still heard; it is never raised, and
 * never lowered past `MIN_ADAPTIVE_THRESHOLD`. Calibration sets a level by the
 * same idea (three times the measured room), and a calibrated level is used
 * as it is.
 */
export function adaptiveThreshold(base: number, ambient: number | null): number {
  if (ambient === null) return base
  return Math.min(base, Math.max(MIN_ADAPTIVE_THRESHOLD, ambient * AMBIENT_MARGIN))
}

// ---------------------------------------------------------------------------
// Words
// ---------------------------------------------------------------------------

/**
 * Whether a transcript holds anything the player said.
 *
 * Speech-to-text answers a recording with no speech in it either with nothing
 * or with a marker such as `[BLANK_AUDIO]` or `(silence)`. A spoken line is
 * now sent without being shown first, so a marker must not be sent as if the
 * player had said it.
 */
export function hasSpokenWords(transcript: string | null | undefined): boolean {
  if (!transcript) return false
  const withoutMarkers = transcript.replace(/\[[^\]]*\]|\([^)]*\)|\*[^*]*\*/g, ' ')
  return /[\p{L}\p{N}]/u.test(withoutMarkers)
}
