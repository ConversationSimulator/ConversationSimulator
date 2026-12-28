// SPDX-License-Identifier: Apache-2.0
//
// The hands-free loop, wired to a real microphone.
//
// lib/handsFreeLoop.ts decides everything: when the microphone opens, when the
// player has stopped talking, when their words are sent, and that the
// microphone stays off while the other person replies. This hook is its hands.
// It samples the microphone's loudness and the clock twenty times a second,
// feeds them to the state machine, and carries out what it asks for: start a
// recording, throw one away, close one and have it turned into words.
import { useCallback, useEffect, useRef, useState, type RefObject } from 'react'
import {
  DEFAULT_HANDS_FREE_CONFIG,
  DEFAULT_SPEECH_THRESHOLD,
  adaptiveThreshold,
  handsFreeStep,
  initialHandsFreeState,
  isMicOpen,
  learnAmbient,
  silenceElapsedMs,
  turnLeftMs,
  type HandsFreeConfig,
  type HandsFreeEffect,
  type HandsFreeEvent,
  type HandsFreeMicrophone,
  type HandsFreeNotice,
  type HandsFreePhase,
  type HandsFreeState,
  type HandsFreeTrim,
} from '../lib/handsFreeLoop'
import { microphoneEnded } from '../lib/micStream'
import type { VadSettings } from './useVad'

/** How often the loop looks at the microphone and the clock. */
export const HANDS_FREE_TICK_MS = 50

// The level meter is full at this many times the speech level, which puts the
// mark for "loud enough to be heard" a third of the way along.
const METER_SPAN = 3
// After this many recordings in a row that speech-to-text could not read, the
// loop stops listening rather than failing the same way for ever.
const FAILURES_BEFORE_PAUSE = 2

/** What speech-to-text made of one recording. */
export type HandsFreeTranscription =
  | { kind: 'text'; transcript: string; language?: string | null; confidence?: number | null }
  | { kind: 'empty' }
  | { kind: 'failed'; message: string }
  | { kind: 'unavailable'; message: string }

/** A line as speech-to-text heard it, before the player changed anything. */
export interface HandsFreeHeardLine {
  transcript: string
  language?: string | null
  confidence?: number | null
}

export interface UseHandsFreeLoopOptions {
  /** Hands-free is the chosen mode. */
  enabled: boolean
  /**
   * Whether there is a microphone to use: `ready` unless told otherwise. While
   * there is none, or it is needed elsewhere for a moment, the loop stands
   * aside, and picks up where it was. A pause the player chose outlasts that.
   */
  microphone?: HandsFreeMicrophone
  /**
   * The other person is thinking or speaking, or the conversation cannot take
   * a turn. The microphone is off for as long as this is true.
   */
  counterpartBusy: boolean
  /** The conversation can take a turn this instant. Words are held until it can. */
  canSend: boolean
  /** Quiet needed, after speech, before the turn is sent. */
  waitMs: number
  /** Show the words to the player before sending them. */
  reviewBeforeSend: boolean
  stream: MediaStream | null
  startRecording: () => void
  stopRecording: () => void
  cancelRecording: () => void
  vad: {
    settings: VadSettings
    startLevelMonitor: (stream: MediaStream) => boolean
    readLevel: () => number | null
    stopLevelMonitor: () => void
  }
  /** Turn a recording into words. `trim` is the part of it that holds the utterance. */
  transcribe: (audio: Blob, trim: HandsFreeTrim) => Promise<HandsFreeTranscription>
  /** Send the line. Called once per utterance, and only while `canSend`. */
  onSend: (text: string, heard: HandsFreeHeardLine) => void
  /**
   * How many turn requests have failed so far. The loop only watches it
   * change: words the player began before a failure and that could not be
   * sent until after it answer a turn that was never saved, so they are
   * handed to `onKeep` instead of `onSend`.
   */
  turnFailures?: number
  /**
   * Take back a line that was not sent because the turn it answered failed.
   * Called once for that line; the loop then rests paused, with the `kept`
   * notice, until the player resumes it.
   */
  onKeep?: (text: string, heard: HandsFreeHeardLine) => void
  /** Speech-to-text failed (a message), or worked again (null). */
  onProblem?: (message: string | null) => void
  /** The loop cannot run in this webview: loudness cannot be measured, or nothing can be recorded. */
  onUnavailable?: () => void
  /** The loop found the microphone gone, whether or not the browser has said so. */
  onMicrophoneLost?: () => void
}

export interface UseHandsFreeLoopReturn {
  /** Where the loop is. Never `off` while `enabled` with a `ready` microphone. */
  phase: HandsFreePhase
  notice: HandsFreeNotice
  /** The player paused listening. */
  userPaused: boolean
  /** Quiet counted so far, to a tenth of a second. Zero unless the wait is showing. */
  quietMs: number
  /** Whole seconds left of a turn whose limit is near, 0 once it is reached; null until then. */
  turnLeftSeconds: number | null
  /** The words waiting for the player's check, when `reviewBeforeSend` is set. */
  review: HandsFreeHeardLine | null
  /** Attach to the fill of the level meter; the loop sets its width directly. */
  meterRef: RefObject<HTMLSpanElement>
  /** Hand the loop a finished recording. */
  handleAudio: (audio: Blob) => void
  pause: () => void
  resume: () => void
  togglePause: () => void
  sendNow: () => void
  startOver: () => void
  confirmReview: (finalText: string) => void
  discardReview: () => void
}

interface View {
  phase: HandsFreePhase
  notice: HandsFreeNotice
  userPaused: boolean
  quietMs: number
  turnLeftSeconds: number | null
}

function setTrackEnabled(stream: MediaStream | null, on: boolean): void {
  try {
    const tracks = typeof stream?.getAudioTracks === 'function' ? stream.getAudioTracks() : []
    for (const track of tracks) track.enabled = on
  } catch {
    // A stream that cannot be muted is still not being recorded or measured.
  }
}

export function useHandsFreeLoop(options: UseHandsFreeLoopOptions): UseHandsFreeLoopReturn {
  const { enabled, counterpartBusy, canSend, microphone = 'ready' } = options

  // The callbacks below outlive the render that made them (a timer, a
  // promise), so they read everything through this.
  const optionsRef = useRef(options)
  optionsRef.current = options

  const stateRef = useRef<HandsFreeState>(initialHandsFreeState())
  const [view, setView] = useState<View>({
    phase: 'off',
    notice: 'none',
    userPaused: false,
    quietMs: 0,
    turnLeftSeconds: null,
  })
  const [review, setReview] = useState<HandsFreeHeardLine | null>(null)
  const reviewRef = useRef<HandsFreeHeardLine | null>(null)

  const meterRef = useRef<HTMLSpanElement>(null)
  const mountedRef = useRef(true)
  // Events raised while one is being handled wait their turn, so the effects
  // of one step are finished before the next step begins.
  const queueRef = useRef<HandsFreeEvent[]>([])
  const drainingRef = useRef(false)
  // The room's loudness as heard so far, and the speech level it gives.
  const ambientRef = useRef<number | null>(null)
  const thresholdRef = useRef(DEFAULT_SPEECH_THRESHOLD)
  // The recording that just arrived, waiting to be turned into words.
  const audioRef = useRef<Blob | null>(null)
  // Counts recordings sent for transcription, so an answer that comes back
  // after the loop has moved on is recognised and dropped.
  const generationRef = useRef(0)
  // Words that are ready and waiting for the conversation to be able to take them.
  const pendingRef = useRef<{ text: string; heard: HandsFreeHeardLine } | null>(null)
  const failuresRef = useRef(0)
  // `turnFailures` as it stood when the player began the words now on their
  // way. If it has moved by the time they can be sent, the turn they answer
  // failed in between.
  const spokenAtFailuresRef = useRef(options.turnFailures ?? 0)

  const paintMeter = useCallback((level: number, threshold: number) => {
    const fill = meterRef.current
    if (!fill) return
    const ratio = threshold > 0 ? Math.max(0, Math.min(1, level / (threshold * METER_SPAN))) : 0
    fill.style.transform = `scaleX(${ratio.toFixed(3)})`
  }, [])

  const publish = useCallback(() => {
    if (!mountedRef.current) return
    const state = stateRef.current
    const quietMs =
      state.phase === 'pausing'
        ? Math.floor(silenceElapsedMs(state, Date.now(), optionsRef.current.waitMs) / 100) * 100
        : 0
    const leftMs = turnLeftMs(state, Date.now())
    const turnLeftSeconds = leftMs === null ? null : Math.ceil(leftMs / 1000)
    setView((prev) =>
      prev.phase === state.phase &&
      prev.notice === state.notice &&
      prev.userPaused === state.userPaused &&
      prev.quietMs === quietMs &&
      prev.turnLeftSeconds === turnLeftSeconds
        ? prev
        : { phase: state.phase, notice: state.notice, userPaused: state.userPaused, quietMs, turnLeftSeconds },
    )
  }, [])

  // dispatch, the effects it runs and the transcription they start all call
  // each other, so they live in one ref-held object rebuilt on every render.
  const machineRef = useRef<{
    dispatch: (event: HandsFreeEvent) => void
    trySend: () => void
  }>({ dispatch: () => {}, trySend: () => {} })

  function config(): HandsFreeConfig {
    return {
      ...DEFAULT_HANDS_FREE_CONFIG,
      waitMs: optionsRef.current.waitMs,
      threshold: thresholdRef.current,
    }
  }

  function shutMicrophone() {
    const opts = optionsRef.current
    opts.vad.stopLevelMonitor()
    paintMeter(0, 1)
  }

  function microphoneGone() {
    // It is asked for again, by the caller. Until there is one the loop waits.
    machineRef.current.dispatch({ type: 'microphone', microphone: 'none', now: Date.now() })
    optionsRef.current.onMicrophoneLost?.()
  }

  function giveUp() {
    // Loudness cannot be measured, or nothing can be recorded: the loop cannot
    // know when the player speaks, so it stops and says so.
    machineRef.current.dispatch({ type: 'configure', running: false, now: Date.now() })
    optionsRef.current.onUnavailable?.()
  }

  function beginRecording(): boolean {
    try {
      optionsRef.current.startRecording()
      return true
    } catch {
      return false
    }
  }

  async function transcribeLatest(trim: HandsFreeTrim) {
    const audio = audioRef.current
    audioRef.current = null
    const generation = ++generationRef.current
    const { dispatch } = machineRef.current
    if (!audio) {
      dispatch({ type: 'transcript', outcome: 'empty', now: Date.now() })
      return
    }
    let result: HandsFreeTranscription
    try {
      result = await optionsRef.current.transcribe(audio, trim)
    } catch {
      result = { kind: 'failed', message: '' }
    }
    // The loop moved on while this recording was being read: the other
    // person started, the player paused, or the screen went away.
    if (!mountedRef.current || generation !== generationRef.current) return
    if (stateRef.current.phase !== 'sending') return

    const opts = optionsRef.current
    const now = Date.now()
    switch (result.kind) {
      case 'text': {
        failuresRef.current = 0
        opts.onProblem?.(null)
        const heard: HandsFreeHeardLine = {
          transcript: result.transcript,
          language: result.language,
          confidence: result.confidence,
        }
        if (opts.reviewBeforeSend) {
          reviewRef.current = heard
          setReview(heard)
          machineRef.current.dispatch({ type: 'transcript', outcome: 'review', now })
        } else {
          pendingRef.current = { text: result.transcript, heard }
          machineRef.current.trySend()
        }
        break
      }
      case 'empty':
        // The recording was read, and held no words: that is not a failure.
        failuresRef.current = 0
        opts.onProblem?.(null)
        machineRef.current.dispatch({ type: 'transcript', outcome: 'empty', now })
        break
      case 'failed':
        opts.onProblem?.(result.message)
        machineRef.current.dispatch({ type: 'transcript', outcome: 'failed', now })
        failuresRef.current += 1
        if (failuresRef.current >= FAILURES_BEFORE_PAUSE) {
          failuresRef.current = 0
          machineRef.current.dispatch({ type: 'pause', now })
        }
        break
      case 'unavailable':
        // Said by the loop's own notice, which stays up while listening is paused.
        opts.onProblem?.(null)
        machineRef.current.dispatch({ type: 'transcript', outcome: 'unavailable', now })
        break
    }
  }

  function runEffect(effect: HandsFreeEffect) {
    const opts = optionsRef.current
    switch (effect.type) {
      case 'open_mic': {
        const stream = opts.stream
        if (!stream || microphoneEnded(stream)) {
          microphoneGone()
          return
        }
        // Recording first: opening the loudness meter takes a moment, and the
        // player may be talking already.
        setTrackEnabled(stream, true)
        if (!beginRecording() || !opts.vad.startLevelMonitor(stream)) giveUp()
        return
      }
      case 'restart_recording':
        opts.cancelRecording()
        if (!opts.stream || microphoneEnded(opts.stream)) microphoneGone()
        else if (!beginRecording()) giveUp()
        return
      case 'close_mic':
        opts.cancelRecording()
        shutMicrophone()
        return
      case 'stop_recording':
        opts.stopRecording()
        shutMicrophone()
        return
      case 'release_mic':
        shutMicrophone()
        return
      case 'transcribe':
        void transcribeLatest(effect.trim)
        return
    }
  }

  function dispatch(event: HandsFreeEvent) {
    queueRef.current.push(event)
    if (drainingRef.current) return
    drainingRef.current = true
    try {
      while (queueRef.current.length > 0) {
        const next = queueRef.current.shift()!
        const before = stateRef.current
        const step = handsFreeStep(before, next, config())
        const after = step.state
        stateRef.current = after
        if (after !== before) {
          // An answer still on its way belongs to an utterance the loop has
          // let go of.
          if (before.phase === 'sending' && after.phase !== 'sending') generationRef.current += 1
          if (after.phase !== 'sending') pendingRef.current = null
          // The player has just begun to speak: from here on these words
          // answer the conversation as it stands now.
          if (before.phase === 'listening' && after.phase === 'hearing') {
            spokenAtFailuresRef.current = optionsRef.current.turnFailures ?? 0
          }
          if (before.phase === 'reviewing' && after.phase !== 'reviewing' && after.phase !== 'sending') {
            reviewRef.current = null
            if (mountedRef.current) setReview(null)
          }
        }
        for (const effect of step.effects) runEffect(effect)
      }
    } finally {
      drainingRef.current = false
    }
    // The microphone carries sound only while the loop is listening. Off the
    // loop (push-to-talk, calibration) it is left as it was found.
    const state = stateRef.current
    setTrackEnabled(
      optionsRef.current.stream,
      !state.running || state.microphone === 'busy' || isMicOpen(state.phase),
    )
    publish()
  }

  function trySend() {
    const pending = pendingRef.current
    if (!pending) return
    if (stateRef.current.phase !== 'sending') {
      pendingRef.current = null
      return
    }
    const opts = optionsRef.current
    const failures = opts.turnFailures ?? 0
    if (failures !== spokenAtFailuresRef.current) {
      // A turn failed between the player beginning these words and the
      // conversation being able to take them. They answer a turn that was
      // never saved, so they go back to the player instead of out.
      spokenAtFailuresRef.current = failures
      pendingRef.current = null
      opts.onKeep?.(pending.text, pending.heard)
      dispatch({ type: 'transcript', outcome: 'kept', now: Date.now() })
      return
    }
    // Held until the conversation is idle, so the loop never adds a second
    // message behind one that is still being answered.
    if (!opts.canSend) return
    pendingRef.current = null
    opts.onSend(pending.text, pending.heard)
    dispatch({ type: 'transcript', outcome: 'submitted', now: Date.now() })
  }

  machineRef.current = { dispatch, trySend }
  const microphoneGoneRef = useRef(microphoneGone)
  microphoneGoneRef.current = microphoneGone

  // Unmount: the microphone is shut and nothing still on its way is sent.
  useEffect(() => {
    mountedRef.current = true
    return () => {
      machineRef.current.dispatch({ type: 'configure', running: false, now: Date.now() })
      mountedRef.current = false
    }
  }, [])

  // In this order. When several change at once, the loop knows whether it is
  // on, and has a microphone, before it is told that the player may talk.
  useEffect(() => {
    machineRef.current.dispatch({ type: 'microphone', microphone, now: Date.now() })
  }, [microphone])

  useEffect(() => {
    machineRef.current.dispatch({ type: 'configure', running: enabled, now: Date.now() })
  }, [enabled])

  useEffect(() => {
    const now = Date.now()
    machineRef.current.dispatch({ type: 'counterpart', busy: counterpartBusy, now })
    // The microphone opens now, not at the clock's next tick.
    if (!counterpartBusy) machineRef.current.dispatch({ type: 'tick', now })
  }, [counterpartBusy])

  // A turn failed. Words that were waiting for it are handed back at once,
  // whether or not the conversation can take a turn yet (`trySend` decides
  // between keeping and sending, whichever effect calls it first).
  const turnFailures = options.turnFailures ?? 0
  useEffect(() => {
    machineRef.current.trySend()
  }, [turnFailures])

  useEffect(() => {
    if (canSend) machineRef.current.trySend()
  }, [canSend])

  // The clock. One reading of the microphone and one step of the machine per tick.
  useEffect(() => {
    if (!enabled) return
    const id = setInterval(() => {
      const opts = optionsRef.current
      const now = Date.now()
      let level: number | undefined
      if (isMicOpen(stateRef.current.phase)) {
        if (microphoneEnded(opts.stream)) {
          microphoneGoneRef.current()
          return
        }
        const read = opts.vad.readLevel()
        if (read !== null) {
          level = read
          const { threshold, calibratedAt } = opts.vad.settings
          // A level the player set, by calibrating or by hand, is used as it
          // is. The untouched default is lowered in a quiet room so that a
          // soft voice is heard without anyone having to calibrate first.
          const adaptive = calibratedAt === null && threshold === DEFAULT_SPEECH_THRESHOLD
          const speechLevel = adaptive ? adaptiveThreshold(threshold, ambientRef.current) : threshold
          thresholdRef.current = speechLevel
          ambientRef.current = learnAmbient(
            ambientRef.current,
            read,
            speechLevel * DEFAULT_HANDS_FREE_CONFIG.releaseRatio,
          )
          paintMeter(read, speechLevel)
        }
      }
      machineRef.current.dispatch({ type: 'tick', now, level })
    }, HANDS_FREE_TICK_MS)
    return () => clearInterval(id)
  }, [enabled, paintMeter])

  const handleAudio = useCallback((audio: Blob) => {
    if (!mountedRef.current) return
    audioRef.current = audio
    machineRef.current.dispatch({ type: 'audio', now: Date.now() })
  }, [])

  const pause = useCallback(() => {
    machineRef.current.dispatch({ type: 'pause', now: Date.now() })
  }, [])

  const resume = useCallback(() => {
    failuresRef.current = 0
    machineRef.current.dispatch({ type: 'resume', now: Date.now() })
  }, [])

  const togglePause = useCallback(() => {
    if (stateRef.current.userPaused) resume()
    else pause()
  }, [pause, resume])

  const sendNow = useCallback(() => {
    machineRef.current.dispatch({ type: 'send_now', now: Date.now() })
  }, [])

  const startOver = useCallback(() => {
    machineRef.current.dispatch({ type: 'start_over', now: Date.now() })
  }, [])

  const confirmReview = useCallback((finalText: string) => {
    const heard = reviewRef.current
    if (!heard || stateRef.current.phase !== 'reviewing') return
    reviewRef.current = null
    setReview(null)
    machineRef.current.dispatch({ type: 'review', outcome: 'confirmed', now: Date.now() })
    // The player chose to send these words now, knowing how the conversation
    // stands: only a turn that fails from here on can hold them back.
    spokenAtFailuresRef.current = optionsRef.current.turnFailures ?? 0
    pendingRef.current = { text: finalText, heard }
    machineRef.current.trySend()
  }, [])

  const discardReview = useCallback(() => {
    reviewRef.current = null
    setReview(null)
    machineRef.current.dispatch({ type: 'review', outcome: 'discarded', now: Date.now() })
  }, [])

  // The state machine is told it is running in an effect, one render after
  // the caller knows. For that render it is shown as it is about to be.
  const phase: HandsFreePhase =
    enabled && microphone === 'ready' && view.phase === 'off'
      ? view.userPaused
        ? 'paused'
        : counterpartBusy
          ? 'locked'
          : 'opening'
      : view.phase

  return {
    phase,
    notice: view.notice,
    userPaused: view.userPaused,
    quietMs: view.quietMs,
    turnLeftSeconds: view.turnLeftSeconds,
    review: phase === 'reviewing' ? review : null,
    meterRef,
    handleAudio,
    pause,
    resume,
    togglePause,
    sendNow,
    startOver,
    confirmReview,
    discardReview,
  }
}
