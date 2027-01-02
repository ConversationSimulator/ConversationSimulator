// SPDX-License-Identifier: Apache-2.0
import { useState, useCallback, useEffect, useRef } from 'react'
import type { InputMode } from '@convsim/shared'
import { apiClient, api } from '../api/client'
import { useMicCapture, MAX_RECORDING_SECONDS, type MicLoss } from '../hooks/useMicCapture'
import { useVad, type VadMode } from '../hooks/useVad'
import {
  useHandsFreeLoop,
  type HandsFreeHeardLine,
  type HandsFreeTranscription,
} from '../hooks/useHandsFreeLoop'
import {
  HANDS_FREE_RECORDER_SECONDS,
  hasSpokenWords,
  type HandsFreeMicrophone,
} from '../lib/handsFreeLoop'
import { recordingForUpload, WHOLE_RECORDING, type RecordingTrim } from '../lib/wavAudio'
import { getHandsFreeWaitMs, getReviewBeforeSend, setHandsFreeWaitMs } from '../lib/voicePrefs'
import { microphoneAlreadyAllowed } from '../lib/micPermission'
import { releasePointerFocus, takesKeys } from '../lib/pageKeys'
import { ttsAudioUrl } from '../api/origin'
import { useTranslation } from '../i18n'
import MicButton from './MicButton'
import HandsFreeStatus from './HandsFreeStatus'
import VadCalibration from './VadCalibration'
import TranscriptReviewPanel from './TranscriptReviewPanel'
import { CopyDiagnosticsButton } from './CopyDiagnosticsButton'
import { useSteamAchievements, SteamAchievement, SteamStat } from '../hooks/useSteamAchievements'

const BACKCHANNEL_TRIGGER_MS = 3_500
// How long a recording may take to come back as words. The speech engine
// gives one run 60 seconds; past this the request itself is stuck, and a
// composer that went on waiting for it would never take another word.
const STT_GIVE_UP_MS = 90_000

// What the player is told when a recording could not be turned into words.
const STT_ERROR_MESSAGE = 'Speech could not be transcribed. Please try again or type your response.'
const STT_MISSING_MESSAGE = 'Speech-to-text is not installed. Please type your response.'
const STT_EMPTY_MESSAGE = 'No speech detected. Please try again or type your response.'
const STT_FAILED_MESSAGE = 'Failed to process audio. Please try again or type your response.'

export interface SttReviewMeta {
  rawTranscript: string
  finalTranscript: string
  language?: string | null
  confidence?: number | null
}

type ReviewState = {
  transcript: string
  language?: string | null
  confidence?: number | null
}

/** How a line was entered, passed with `onSubmit` when the parent has to know. */
export interface SubmitMeta {
  /**
   * The hands-free loop sent this line. Its microphone was off for as long as
   * the other person was thinking or speaking, so the line cannot have
   * interrupted them, whatever an earlier push-to-talk recording did.
   */
  handsFree: true
}

/** What hands-free is doing in the reply box, for a screen that has to keep quiet around it. */
export type HandsFreeListening =
  /** Not in use: another way of answering, or no microphone. */
  | 'off'
  /** On, with listening paused by the player. */
  | 'paused'
  /** On: the microphone is open whenever it is the player's turn. */
  | 'on'

interface VoiceInputProps {
  /** A typed or push-to-talk line comes with no `meta`; a hands-free one says so. */
  onSubmit?: (text: string, meta?: SubmitMeta) => void
  onRawStt?: (meta: SttReviewMeta) => void
  /** Called with the STT round-trip latency (ms) once a transcript is returned. */
  onSttLatency?: (ms: number) => void
  /**
   * Called when the player starts a push-to-talk recording while NPC TTS may be
   * playing. The parent uses this to fade TTS and register a barge-in for the
   * next turn. Never called in hands-free mode, where the microphone is off
   * until the other person has finished.
   */
  onRecordingStart?: () => void
  disabled?: boolean
  language?: string
  /** The conversation being had, so that speech-to-text knows what it is listening to. */
  sessionId?: string
  /**
   * Input mode selected at session setup. Initialises the VAD mode and hides
   * mic controls when set to 'text-only'. Can be overridden mid-session via the
   * in-conversation "Switch to text-only" fallback.
   */
  inputMode?: InputMode
  /** Play short NPC acknowledgments ("mm-hm") while the player speaks. Default false. */
  backchannelEnabled?: boolean
  /**
   * Hands-free: the other person is thinking or speaking, or the conversation
   * cannot take a turn. The microphone is off for as long as this is true.
   * Defaults to `disabled`.
   */
  counterpartBusy?: boolean
  /**
   * Hands-free: the conversation can take a turn this instant. Spoken words
   * are held until it can, so they are never queued behind a reply that is
   * still being written. Defaults to not `disabled`.
   */
  canSend?: boolean
  /** The other person's name, for the hands-free status area. */
  counterpartName?: string | null
  /**
   * Hands-free: how many turn requests have failed so far. Words the player
   * began before a failure are not sent after it: they answer a turn that
   * was never saved, so they are put in the text box for the player to send
   * or change.
   */
  turnFailures?: number
  /**
   * Hands-free: the other person's voice stalled and was given up on, which
   * is why it is the player's turn before the reply was heard to its end.
   */
  counterpartVoiceStopped?: boolean
  /** Hands-free was switched on or off, paused or resumed, or lost its microphone. */
  onHandsFreeChange?: (listening: HandsFreeListening) => void
  /**
   * A message the conversation took and could not send, handed back to go in
   * the text box: one queued behind a turn that failed, one whose own turn
   * failed or was stopped, or one left unsent when the screen was last
   * closed. A new `id` marks a new hand-back.
   */
  returnedText?: { id: number; text: string } | null
  /**
   * A handed-back message the conversation has now sent again itself ("Try
   * again" on the error card). It comes out of the text box if it is still
   * there, so it is not sent a second time. A new `id` marks a new one.
   */
  withdrawnText?: { id: number; text: string } | null
  /** What is in the text box, each time it changes. */
  onBoxText?: (text: string) => void
  /** A transcript is being checked before it is sent, or no longer is. */
  onReviewChange?: (open: boolean) => void
}

export default function VoiceInput({
  onSubmit,
  onRawStt,
  onSttLatency,
  onRecordingStart,
  disabled = false,
  language,
  sessionId,
  inputMode,
  backchannelEnabled = false,
  counterpartBusy,
  canSend,
  counterpartName,
  turnFailures = 0,
  counterpartVoiceStopped = false,
  onHandsFreeChange,
  returnedText = null,
  withdrawnText = null,
  onBoxText,
  onReviewChange,
}: VoiceInputProps) {
  const { t } = useTranslation()
  const [textValue, setTextValue] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [uploadError, setUploadError] = useState<string | null>(null)
  const [showCalibration, setShowCalibration] = useState(false)
  const [reviewState, setReviewState] = useState<ReviewState | null>(null)
  // Tracks whether the player has switched to text-only fallback mid-session.
  const [textOnly, setTextOnly] = useState(() => inputMode === 'text-only')
  // Voice preferences (Settings → Voice), read when the composer opens.
  const [waitMs, setWaitMs] = useState(getHandsFreeWaitMs)
  const [reviewBeforeSend] = useState(getReviewBeforeSend)
  // Set when this webview turned out unable to run the hands-free loop.
  const [handsFreeUnavailable, setHandsFreeUnavailable] = useState(false)

  // A recording is turned into words after an await, by which time the props
  // this render saw may be out of date, and the composer may be gone.
  const latestRef = useRef({ onSubmit, onRawStt, disabled })
  latestRef.current = { onSubmit, onRawStt, disabled }
  const mountedRef = useRef(true)
  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
    }
  }, [])

  // Backchannel audio: pre-fetched paths played during extended player speech.
  const backchannelPathsRef = useRef<string[]>([])
  const backchannelTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const backchannelAudioRef = useRef<HTMLAudioElement | null>(null)

  useEffect(() => {
    if (!backchannelEnabled) return
    api.getBackchannels()
      .then((r) => {
        if (!r.ok) return
        backchannelPathsRef.current = r.data.backchannels
          .map((b) => {
            return ttsAudioUrl(b.cache_path) ?? ''
          })
          .filter(Boolean)
      })
      .catch(() => {})
  }, [backchannelEnabled])

  function _playRandomBackchannel() {
    const paths = backchannelPathsRef.current
    if (!paths.length) return
    const url = paths[Math.floor(Math.random() * paths.length)]
    const audio = new Audio(url)
    backchannelAudioRef.current = audio
    audio.play().catch(() => {})
  }

  function _startBackchannelTimer() {
    if (!backchannelEnabled || !backchannelPathsRef.current.length) return
    if (backchannelTimerRef.current) clearTimeout(backchannelTimerRef.current)
    backchannelTimerRef.current = setTimeout(() => {
      backchannelTimerRef.current = null
      _playRandomBackchannel()
    }, BACKCHANNEL_TRIGGER_MS)
  }

  function _cancelBackchannelTimer() {
    if (backchannelTimerRef.current) {
      clearTimeout(backchannelTimerRef.current)
      backchannelTimerRef.current = null
    }
    if (backchannelAudioRef.current) {
      backchannelAudioRef.current.pause()
      backchannelAudioRef.current = null
    }
  }

  const { unlock, incrementStat } = useSteamAchievements()

  const vad = useVad()
  const { setMode: vadSetMode } = vad
  // The mode this composer is in. It starts from the choice made at session
  // setup, so the first render is already in the right mode, and is saved to
  // the VAD settings as before.
  const [mode, setModeState] = useState<VadMode>(() =>
    inputMode === 'hands-free' ? 'hands-free' : inputMode === 'push-to-talk' ? 'ptt' : vad.settings.mode,
  )
  const isHandsFree = mode === 'hands-free'

  // Initialise VAD mode from the session setup choice on first render only.
  const initModeRef = useRef(false)
  useEffect(() => {
    if (initModeRef.current) return
    initModeRef.current = true
    if (inputMode === 'hands-free') vadSetMode('hands-free')
    else if (inputMode === 'push-to-talk') vadSetMode('ptt')
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  /**
   * Turn a recording into words. `trim` cuts it to the part that holds the
   * utterance, which the hands-free loop knows and push-to-talk does not need.
   */
  const transcribe = useCallback(
    async (blob: Blob, trim: RecordingTrim = WHOLE_RECORDING): Promise<HandsFreeTranscription> => {
      const sttStart = performance.now()
      let giveUpTimer: ReturnType<typeof setTimeout> | null = null
      try {
        // The speech engine reads WAV; the browser records Opus. Converting
        // here means the player needs no ffmpeg (lib/wavAudio.ts).
        const upload = apiClient.uploadAudio(await recordingForUpload(blob, trim), language, sessionId)
        // A request that never answers would leave push-to-talk on "sending"
        // and the hands-free loop with its microphone off, for good.
        const result = await Promise.race([
          upload,
          new Promise<null>((resolve) => {
            giveUpTimer = setTimeout(() => resolve(null), STT_GIVE_UP_MS)
          }),
        ])
        if (result === null) {
          console.error('STT upload did not answer in time')
          return { kind: 'failed', message: STT_ERROR_MESSAGE }
        }
        onSttLatency?.(Math.round(performance.now() - sttStart))
        if (!result.ok) return { kind: 'failed', message: result.error.message }
        if (result.data.status === 'error') return { kind: 'failed', message: STT_ERROR_MESSAGE }
        if (result.data.status === 'unavailable') return { kind: 'unavailable', message: STT_MISSING_MESSAGE }
        const transcript = result.data.transcript
        // A marker such as [BLANK_AUDIO] is the engine saying it heard
        // nothing. It is not something the player said.
        if (!transcript || !hasSpokenWords(transcript)) return { kind: 'empty' }
        return {
          kind: 'text',
          transcript,
          language: result.data.language,
          confidence: result.data.confidence,
        }
      } catch (err) {
        console.error('STT upload failed:', err)
        return { kind: 'failed', message: STT_FAILED_MESSAGE }
      } finally {
        if (giveUpTimer !== null) clearTimeout(giveUpTimer)
      }
    },
    [language, sessionId, onSttLatency],
  )

  // How the words in the text box got there, so that sending them credits what
  // the player did: a spoken line handed back to the box was not typed.
  const boxTypedRef = useRef(false)
  const boxSpokenRef = useRef(false)

  /**
   * Count one spoken turn the conversation has been given. Every way of
   * speaking ends here, once per line and only when it is sent. Counted, never
   * content: Steam sees a +1, not a word of what was said.
   */
  const noteSpokenTurn = useCallback(() => {
    void unlock(SteamAchievement.VOICE_TURN)
    void incrementStat(SteamStat.VOICE_TURNS)
  }, [unlock, incrementStat])

  /** The player changed what speech-to-text heard before sending it. */
  const noteIfEdited = useCallback((finalText: string, heard: HandsFreeHeardLine) => {
    // Compared trimmed: some speech engines pad their output with a space.
    if (finalText !== heard.transcript.trim()) void unlock(SteamAchievement.TRANSCRIPT_EDITED)
  }, [unlock])

  /** Send a spoken line, or keep it in the text box when nothing can be sent right now. */
  const deliverSpokenLine = useCallback((finalText: string, heard: HandsFreeHeardLine) => {
    const latest = latestRef.current
    latest.onRawStt?.({
      rawTranscript: heard.transcript,
      finalTranscript: finalText,
      language: heard.language,
      confidence: heard.confidence,
    })
    if (!latest.disabled) {
      noteSpokenTurn()
      noteIfEdited(finalText, heard)
      latest.onSubmit?.(finalText)
    } else {
      boxSpokenRef.current = true
      setTextValue(finalText)
    }
  }, [noteSpokenTurn, noteIfEdited])

  // Push-to-talk: the line is sent as it was heard. The transcript is shown
  // for checking first only when the player asked for that in Settings.
  const handlePushToTalkAudio = useCallback(
    async (blob: Blob) => {
      setIsSubmitting(true)
      setUploadError(null)
      const outcome = await transcribe(blob)
      if (!mountedRef.current) return
      if (outcome.kind === 'text') {
        const heard = {
          transcript: outcome.transcript,
          language: outcome.language,
          confidence: outcome.confidence,
        }
        if (reviewBeforeSend) setReviewState(heard)
        else deliverSpokenLine(outcome.transcript.trim(), heard)
      } else if (outcome.kind === 'empty') {
        setUploadError(STT_EMPTY_MESSAGE)
      } else {
        setUploadError(outcome.message)
      }
      setIsSubmitting(false)
    },
    [transcribe, reviewBeforeSend, deliverSpokenLine],
  )

  // Where a finished recording goes depends on the mode, which is decided
  // further down this render than the microphone hook that reports it.
  const audioSinkRef = useRef<(blob: Blob) => void>(() => {})
  const handleAudioReady = useCallback((blob: Blob) => {
    if (!mountedRef.current) return
    audioSinkRef.current(blob)
  }, [])

  const {
    permission,
    isRecording,
    recordingSeconds,
    error,
    stream,
    lost: microphoneLoss,
    requestPermission,
    startRecording: startMicRecording,
    stopRecording: stopMicRecording,
    cancelRecording,
    releaseStream,
    loseStream,
  } = useMicCapture(handleAudioReady)
  // Set while the microphone this conversation was using is gone.
  const lost = microphoneLoss ?? null

  // Set while listening is paused because of what is in the text box (typed
  // text, or spoken words the loop handed back), so that it picks up again
  // once the box is empty. Declared here because the loop's `onKeep` sets it.
  const typingPausedRef = useRef(false)
  const loopPausedRef = useRef(false)

  // Hands-free runs itself (hooks/useHandsFreeLoop.ts): the microphone opens
  // when it is the player's turn, a visible timer counts the quiet after they
  // stop talking, their words are sent when it runs out, and the microphone
  // stays off until the other person has finished thinking and speaking. It
  // runs for as long as hands-free is the way the player chose to talk, and is
  // told separately whether there is a microphone, so that one which goes away
  // and comes back, or is lent to the calibration (which records the room),
  // changes nothing else: a pause is still a pause afterwards.
  const handsFreeChosen = isHandsFree && !textOnly
  const microphone: HandsFreeMicrophone =
    permission !== 'granted' || stream === null ? 'none' : showCalibration ? 'busy' : 'ready'
  const handsFreeActive = handsFreeChosen && microphone === 'ready'
  const loop = useHandsFreeLoop({
    enabled: handsFreeChosen,
    microphone,
    counterpartBusy: counterpartBusy ?? disabled,
    canSend: canSend ?? !disabled,
    waitMs,
    reviewBeforeSend,
    stream,
    startRecording: () => startMicRecording(HANDS_FREE_RECORDER_SECONDS),
    stopRecording: stopMicRecording,
    cancelRecording,
    vad,
    transcribe,
    onSend: (text, heard) => {
      // The loop only sends while the conversation can take a turn, so this
      // goes straight to the conversation: there is no box to press Send on.
      const finalText = text.trim()
      onRawStt?.({
        rawTranscript: heard.transcript,
        finalTranscript: finalText,
        language: heard.language,
        confidence: heard.confidence,
      })
      noteSpokenTurn()
      noteIfEdited(finalText, heard)
      void unlock(SteamAchievement.HANDS_FREE)
      onSubmit?.(finalText, { handsFree: true })
    },
    turnFailures,
    onKeep: (text) => {
      // The turn these words answered failed. They are the player's to send
      // again or change, so they go where typed words go. The loop pauses
      // itself; clearing or sending the box resumes it, unless the player
      // had already paused listening themselves.
      const kept = text.trim()
      if (!loopPausedRef.current) typingPausedRef.current = true
      boxSpokenRef.current = true
      setTextValue((typed) => (typed.trim() === '' ? kept : `${typed.trim()} ${kept}`))
    },
    onProblem: setUploadError,
    onUnavailable: () => {
      setHandsFreeUnavailable(true)
      setModeState('ptt')
      vadSetMode('ptt')
    },
    onMicrophoneLost: loseStream,
  })
  audioSinkRef.current = isHandsFree ? loop.handleAudio : (blob) => void handlePushToTalkAudio(blob)

  const handsFreeLocked = loop.phase === 'locked'
  const handsFreeSpeaking = loop.phase === 'hearing' || loop.phase === 'pausing'
  const handsFreeHearing = handsFreeActive && loop.phase === 'hearing'
  // The microphone is open, or a moment from it. Nothing is read out then: a
  // screen reader's voice would be recorded as the player's.
  const handsFreeOpen =
    handsFreeActive && (loop.phase === 'opening' || loop.phase === 'listening' || handsFreeSpeaking)
  const handsFreeListening: HandsFreeListening = !handsFreeActive ? 'off' : loop.userPaused ? 'paused' : 'on'
  useEffect(() => {
    onHandsFreeChange?.(handsFreeListening)
    return () => onHandsFreeChange?.('off')
  }, [handsFreeListening, onHandsFreeChange])
  // Hands-free with no live microphone yet: the one tap it ever needs.
  const micNeedsEnabling =
    permission === 'idle' || permission === 'requesting' || (permission === 'granted' && stream === null)
  // The microphone went away in the middle of the conversation.
  const micLost = lost !== null && (permission === 'idle' || permission === 'requesting')

  // Counts the times a sound device was plugged in or taken out.
  const [deviceChanges, setDeviceChanges] = useState(0)
  const watchDevices = !textOnly && (isHandsFree || lost !== null)
  useEffect(() => {
    if (!watchDevices) return
    const devices = navigator.mediaDevices as MediaDevices | undefined
    const onChange = () => setDeviceChanges((n) => n + 1)
    devices?.addEventListener?.('devicechange', onChange)
    return () => devices?.removeEventListener?.('devicechange', onChange)
  }, [watchDevices])

  // A microphone this webview already has leave to use is switched on without
  // asking for a tap: hands-free means the player touches nothing. A first
  // grant still takes the tap on "Enable mic" below. One that went away is
  // asked for again, in either way of talking: once when it goes, because
  // there may be another, and once each time a device is plugged in or out.
  const askedRef = useRef<{ lost: MicLoss | null; deviceChanges: number } | null>(null)
  useEffect(() => {
    if (textOnly || permission !== 'idle' || !(isHandsFree || lost !== null)) return
    const asked = askedRef.current
    if (asked !== null && asked.lost === lost && asked.deviceChanges === deviceChanges) return
    let cancelled = false
    const ask = () => {
      askedRef.current = { lost, deviceChanges }
      // The first try says why it failed. Later ones are the app's own idea,
      // and the notice already says that there is no microphone.
      void requestPermission({ quiet: asked !== null || lost !== null })
    }
    if (lost !== null) {
      ask()
      return
    }
    void microphoneAlreadyAllowed().then((allowed) => {
      if (!cancelled && allowed) ask()
    })
    return () => {
      cancelled = true
    }
  }, [isHandsFree, textOnly, permission, lost, deviceChanges, requestPermission])

  // Push-to-talk: the words being said when the microphone went were not sent.
  // Said here because another microphone may take its place at once, and the
  // notice that it went is gone with that. Hands-free says it itself.
  const lossSeenRef = useRef<MicLoss | null>(null)
  useEffect(() => {
    if (lost === null || lossSeenRef.current === lost) return
    lossSeenRef.current = lost
    if (lost.whileRecording && !isHandsFree) setUploadError(t('handsFree.notice.micLost'))
  }, [lost, isHandsFree, t])

  // Typing with the microphone open would have the loop hear the keyboard as
  // speech. Listening is paused while there is typed text and picks up again
  // once it is sent or cleared. A pause the player chose themselves is left alone.
  const hasTypedText = textValue.trim() !== ''
  loopPausedRef.current = loop.userPaused
  const { pause: pauseLoop, resume: resumeLoop } = loop
  useEffect(() => {
    if (!handsFreeChosen) {
      typingPausedRef.current = false
      return
    }
    if (hasTypedText && !loopPausedRef.current) {
      typingPausedRef.current = true
      pauseLoop()
    } else if (!hasTypedText && typingPausedRef.current) {
      typingPausedRef.current = false
      if (loopPausedRef.current) resumeLoop()
    }
  }, [hasTypedText, handsFreeChosen, pauseLoop, resumeLoop])

  // A typed message the conversation could not send comes back to the box it
  // was typed in, ahead of anything typed since.
  const returnedId = returnedText?.id ?? null
  const returnedTextRef = useRef(returnedText)
  returnedTextRef.current = returnedText
  const returnedSeenRef = useRef<number | null>(null)
  useEffect(() => {
    const returned = returnedTextRef.current
    if (returnedId === null || returned === null || returnedSeenRef.current === returnedId) return
    returnedSeenRef.current = returnedId
    const text = returned.text.trim()
    if (text === '') return
    setTextValue((typed) => (typed.trim() === '' ? text : `${text} ${typed.trim()}`))
  }, [returnedId])

  // The conversation sent a handed-back message again by itself. If the box
  // still starts with it, it comes out; anything typed after it stays. A box
  // the player has since rewritten is theirs and is left alone.
  const withdrawnId = withdrawnText?.id ?? null
  const withdrawnTextRef = useRef(withdrawnText)
  withdrawnTextRef.current = withdrawnText
  const withdrawnSeenRef = useRef<number | null>(null)
  useEffect(() => {
    const withdrawn = withdrawnTextRef.current
    if (withdrawnId === null || withdrawn === null || withdrawnSeenRef.current === withdrawnId) return
    withdrawnSeenRef.current = withdrawnId
    const text = withdrawn.text.trim()
    if (text === '') return
    setTextValue((typed) => {
      const box = typed.trim()
      if (box === text) return ''
      return box.startsWith(`${text} `) ? box.slice(text.length + 1) : typed
    })
  }, [withdrawnId])

  // The conversation keeps the box's words as a draft when the screen is left
  // with a turn unanswered, so it is told what is in the box. Only changes
  // are reported: an empty box at mount is not the player clearing it.
  const reportedBoxTextRef = useRef('')
  useEffect(() => {
    if (textValue === reportedBoxTextRef.current) return
    reportedBoxTextRef.current = textValue
    onBoxText?.(textValue)
  }, [textValue, onBoxText])

  // Push-to-talk start and stop.
  const startRecording = useCallback(() => {
    // Notify the parent so it can fade NPC TTS (barge-in) if it is currently playing.
    onRecordingStart?.()
    // Start a timer to play a backchannel acknowledgment during extended speech.
    _startBackchannelTimer()
    try {
      startMicRecording()
    } catch (err) {
      // There is a microphone and it will not record.
      console.error('Could not start recording:', err)
      _cancelBackchannelTimer()
      setUploadError(STT_FAILED_MESSAGE)
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [startMicRecording, onRecordingStart, backchannelEnabled])

  const stopRecording = useCallback(() => {
    _cancelBackchannelTimer()
    stopMicRecording()
  }, [stopMicRecording])

  // A push-to-talk recording that ended by itself (the length cap) bypasses the
  // stopRecording() wrapper, so cancel any pending backchannel here too.
  useEffect(() => {
    if (!isRecording && !isHandsFree) _cancelBackchannelTimer()
  }, [isRecording, isHandsFree])

  // Hands-free: the recorder runs for as long as the microphone is open, so the
  // backchannel follows the player's speech instead. It is timed from when they
  // start talking and called off the moment they go quiet: an acknowledgment
  // played into the wait would be heard by the open microphone as more speech.
  useEffect(() => {
    if (!isHandsFree) return
    if (handsFreeHearing) _startBackchannelTimer()
    else _cancelBackchannelTimer()
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isHandsFree, handsFreeHearing, backchannelEnabled])

  // Cancel any pending/playing backchannel on unmount (e.g. navigating away
  // mid-utterance) so it cannot fire after the component is gone.
  useEffect(() => () => _cancelBackchannelTimer(), [])

  // The transcript being checked, when the player asked to check their words
  // before they are sent. Hands-free keeps its own, so the loop knows it is waiting.
  const review = isHandsFree ? loop.review : reviewState
  // While it is open its Escape throws the transcript away, so the screen
  // must not also take the key to stop a reply.
  const reviewOpen = review !== null
  useEffect(() => {
    onReviewChange?.(reviewOpen)
    return () => onReviewChange?.(false)
  }, [reviewOpen, onReviewChange])

  function handleReviewConfirm(finalText: string) {
    if (isHandsFree) {
      loop.confirmReview(finalText)
      return
    }
    const raw = reviewState
    setReviewState(null)
    if (raw) deliverSpokenLine(finalText, raw)
  }

  function handleReviewCancel() {
    if (isHandsFree) loop.discardReview()
    else setReviewState(null)
  }

  function handleReviewRetry() {
    // Hands-free: throwing the words away puts the loop back to listening,
    // which is the retry.
    if (isHandsFree) loop.discardReview()
    else setReviewState(null)
  }

  const { togglePause: toggleLoopPause, sendNow: sendLoopNow, startOver: startLoopOver } = loop

  // Global hotkeys — skipped when any interactive element is focused.
  //
  // Push-to-talk: hold Space to record. Skipped too when the mic is unavailable,
  // a prior recording is still being uploaded, or the component is disabled.
  //
  // Hands-free: nothing here ever starts a recording. Space pauses and resumes
  // listening, and does nothing at all while the microphone is locked for the
  // other person's reply. Enter sends what was said without waiting out the
  // quiet, and Esc throws it away; both only while there is something said.
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.repeat) return
      if (takesKeys(document.activeElement)) return
      // In text-only mode there is no mic recording — the hotkey must be inert
      // even when microphone permission is still granted from an active stream.
      if (textOnly) return
      if (isHandsFree) {
        if (!handsFreeActive || e.ctrlKey || e.metaKey || e.altKey) return
        if (e.code === 'Space') {
          e.preventDefault()
          if (!handsFreeLocked) toggleLoopPause()
        } else if (e.key === 'Enter' && handsFreeSpeaking) {
          e.preventDefault()
          sendLoopNow()
        } else if (e.key === 'Escape' && handsFreeSpeaking) {
          e.preventDefault()
          startLoopOver()
        }
        return
      }
      if (e.code !== 'Space') return
      if (permission !== 'granted' || isSubmitting || disabled) return
      // Don't start recording while the transcript review panel is open.
      if (reviewState !== null) return
      e.preventDefault()
      startRecording()
    }

    const handleKeyUp = (e: KeyboardEvent) => {
      if (e.code !== 'Space') return
      if (takesKeys(document.activeElement)) return
      if (textOnly || isHandsFree) return
      if (permission !== 'granted' || isSubmitting || (disabled && !isRecording)) return
      // Release Space to stop.
      stopRecording()
    }

    document.addEventListener('keydown', handleKeyDown)
    document.addEventListener('keyup', handleKeyUp)
    return () => {
      document.removeEventListener('keydown', handleKeyDown)
      document.removeEventListener('keyup', handleKeyUp)
    }
  }, [
    startRecording,
    stopRecording,
    permission,
    isRecording,
    isSubmitting,
    disabled,
    isHandsFree,
    reviewState,
    textOnly,
    handsFreeActive,
    handsFreeLocked,
    handsFreeSpeaking,
    toggleLoopPause,
    sendLoopNow,
    startLoopOver,
  ])

  // Gamepad R1 / right-shoulder push-to-talk — mirrors the Space hotkey above
  // but driven by the custom events emitted by useGamepadNavigation.
  useEffect(() => {
    const handlePttStart = () => {
      if (textOnly) return
      if (isHandsFree) {
        // Pause and resume, as Space does. Never a recording.
        if (handsFreeActive && !handsFreeLocked) toggleLoopPause()
        return
      }
      if (permission !== 'granted' || isSubmitting || disabled) return
      if (reviewState !== null) return
      startRecording()
    }

    const handlePttStop = () => {
      if (textOnly || isHandsFree) return
      if (permission !== 'granted' || isSubmitting || (disabled && !isRecording)) return
      stopRecording()
    }

    document.addEventListener('gamepad-ptt-start', handlePttStart)
    document.addEventListener('gamepad-ptt-stop', handlePttStop)
    return () => {
      document.removeEventListener('gamepad-ptt-start', handlePttStart)
      document.removeEventListener('gamepad-ptt-stop', handlePttStop)
    }
  }, [
    startRecording,
    stopRecording,
    permission,
    isRecording,
    isSubmitting,
    disabled,
    isHandsFree,
    reviewState,
    textOnly,
    handsFreeActive,
    handsFreeLocked,
    toggleLoopPause,
  ])

  const handleTextChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const value = e.target.value
    boxTypedRef.current = value.trim() !== ''
    if (value.trim() === '') boxSpokenRef.current = false
    setTextValue(value)
  }

  const handleTextSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    const value = textValue.trim()
    if (!value || disabled) return
    if (boxTypedRef.current) void unlock(SteamAchievement.TEXT_TURN)
    if (boxSpokenRef.current) noteSpokenTurn()
    boxTypedRef.current = false
    boxSpokenRef.current = false
    onSubmit?.(value)
    setTextValue('')
  }

  const handleModeToggle = () => {
    const next: VadMode = isHandsFree ? 'ptt' : 'hands-free'
    // Whatever is being recorded belongs to the mode being left, and is not sent.
    _cancelBackchannelTimer()
    if (isRecording) cancelRecording()
    setShowCalibration(false)
    // Choosing hands-free again is a fresh try at it.
    if (next === 'hands-free') setHandsFreeUnavailable(false)
    setModeState(next)
    vad.setMode(next)
  }

  const handleWaitChange = (ms: number) => {
    setHandsFreeWaitMs(ms)
    setWaitMs(getHandsFreeWaitMs())
  }

  const showDeniedNotice = permission === 'denied'
  const showUnsupportedNotice = permission === 'unsupported'

  // Text-only mode: render a minimal input without any mic controls.
  if (textOnly) {
    return (
      <div style={containerStyle}>
        <p role="status" data-testid="text-only-notice" style={noticeStyle}>
          Voice input disabled — using text only for this session.
        </p>
        {uploadError && (
          <p role="alert" style={{ ...noticeStyle, color: '#f87171' }}>
            {uploadError}{' '}
            <CopyDiagnosticsButton
              header={`ConversationSimulator diagnostics\nkind: voice-upload-error\nmessage: ${uploadError}\ntime: ${new Date().toISOString()}`}
              context="voice-input:upload"
              compact
            />
          </p>
        )}
        <form onSubmit={handleTextSubmit} style={{ display: 'flex', flex: 1, gap: '0.5rem' }}>
          <input
            type="text"
            value={textValue}
            onChange={handleTextChange}
            placeholder="Type your response…"
            disabled={disabled}
            aria-label="Your response"
            style={textInputStyle}
          />
          <button
            type="submit"
            disabled={disabled || !textValue.trim()}
            style={sendButtonStyle}
          >
            Submit
          </button>
        </form>
      </div>
    )
  }

  return (
    <div style={containerStyle} onClick={releasePointerFocus}>
      {showDeniedNotice && (
        <p role="status" style={noticeStyle}>
          {t('voiceInput.denied')}{' '}
          <button type="button" onClick={() => void requestPermission()} style={noticeButtonStyle}>
            {t('voiceInput.tryAgain')}
          </button>
        </p>
      )}
      {showUnsupportedNotice && (
        <p role="status" style={noticeStyle}>
          Microphone capture is not supported in this browser. Please type your response below.
        </p>
      )}
      {error && !showDeniedNotice && (
        <p role="alert" style={{ ...noticeStyle, color: '#f87171' }}>
          {error}{' '}
          <CopyDiagnosticsButton
            header={`ConversationSimulator diagnostics\nkind: voice-capture-error\nmessage: ${error}\ntime: ${new Date().toISOString()}`}
            context="voice-input:capture"
            compact
          />
        </p>
      )}
      {uploadError && (
        <p role={handsFreeOpen ? undefined : 'alert'} style={{ ...noticeStyle, color: '#f87171' }}>
          {uploadError}{' '}
          <CopyDiagnosticsButton
            header={`ConversationSimulator diagnostics\nkind: voice-upload-error\nmessage: ${uploadError}\ntime: ${new Date().toISOString()}`}
            context="voice-input:upload"
            compact
          />
        </p>
      )}

      {handsFreeUnavailable && (
        <p role="status" data-testid="hands-free-unavailable" style={noticeStyle}>
          {t('handsFree.unavailable')}
        </p>
      )}

      {/* Hands-free: the one status area. Whose turn it is, the count of quiet
          after the player stops talking, and the lock while the other person
          replies. */}
      {handsFreeActive && (
        <HandsFreeStatus
          phase={loop.phase}
          notice={loop.notice}
          userPaused={loop.userPaused}
          quietMs={loop.quietMs}
          waitMs={waitMs}
          turnLeftSeconds={loop.turnLeftSeconds}
          counterpartName={counterpartName}
          voiceStopped={counterpartVoiceStopped}
          meterRef={loop.meterRef}
          onTogglePause={loop.togglePause}
          onSendNow={loop.sendNow}
          onStartOver={loop.startOver}
        />
      )}

      {/* The microphone went away. It is asked for again by itself, so this is
          often on screen for no more than a moment. */}
      {micLost && (
        <p role="status" data-testid="microphone-lost" style={noticeStyle}>
          <strong style={{ color: '#e4e4e7' }}>{t('voiceInput.lost.title')}</strong>{' '}
          {isHandsFree && loop.notice === 'mic_lost' && <>{t('voiceInput.lost.notSent')} </>}
          {t('voiceInput.lost.detail')}
        </p>
      )}

      {/* Hands-free before the microphone is on: the one tap it ever needs. */}
      {isHandsFree && micNeedsEnabling && !micLost && (
        <p role="status" data-testid="hands-free-enable" style={noticeStyle}>
          <strong style={{ color: '#e4e4e7' }}>{t('handsFree.enable.title')}</strong>{' '}
          {t('handsFree.enable.detail')}
        </p>
      )}

      {review ? (
        <TranscriptReviewPanel
          transcript={review.transcript}
          language={review.language}
          confidence={review.confidence}
          onConfirm={handleReviewConfirm}
          onCancel={handleReviewCancel}
          onRetry={handleReviewRetry}
        />
      ) : (
        <>
          <div style={inputRowStyle}>
            {/* In hands-free the status area above is the microphone control;
                this button only appears there to switch the microphone on. */}
            {(!isHandsFree || micNeedsEnabling) && (
              <MicButton
                permission={isHandsFree && permission === 'granted' ? 'idle' : permission}
                isRecording={isRecording}
                recordingSeconds={recordingSeconds}
                isSubmitting={isSubmitting}
                disabled={disabled}
                isHandsFree={isHandsFree}
                onRequestPermission={() => void requestPermission()}
                onRecordStart={startRecording}
                onRecordStop={stopRecording}
              />
            )}

            <form onSubmit={handleTextSubmit} style={{ display: 'flex', flex: 1, gap: '0.5rem' }}>
              <input
                type="text"
                value={textValue}
                onChange={handleTextChange}
                placeholder={
                  permission === 'denied' || permission === 'unsupported'
                    ? 'Type your response…'
                    : isHandsFree
                      ? t('handsFree.controls.typeInstead')
                      : 'Type or hold the mic button to record'
                }
                // Hands-free records for as long as the microphone is open, and
                // typing must still work then. Push-to-talk records only while
                // the button is held.
                disabled={disabled || (!isHandsFree && isRecording)}
                aria-label="Your response"
                style={textInputStyle}
              />
              <button
                type="submit"
                disabled={disabled || !textValue.trim() || (!isHandsFree && isRecording)}
                style={sendButtonStyle}
              >
                Submit
              </button>
            </form>
          </div>

          {/* Voice controls row: mode toggle, calibrate, text-only fallback.
              Still there while a microphone that went away is being looked for. */}
          {(permission === 'granted' || micLost) && (
            <div style={hfRowStyle}>
              <button
                type="button"
                onClick={handleModeToggle}
                aria-pressed={isHandsFree}
                aria-label={
                  isHandsFree ? t('handsFree.controls.toPushToTalk') : t('handsFree.controls.toHandsFree')
                }
                style={isHandsFree ? modeActiveStyle : modeInactiveStyle}
              >
                <span aria-hidden="true">{isHandsFree ? '🤲 ' : '👆 '}</span>
                {isHandsFree ? 'Hands-free' : 'Push-to-talk'}
              </button>

              {isHandsFree && (
                <button
                  type="button"
                  onClick={() => setShowCalibration((v) => !v)}
                  aria-label={t('handsFree.controls.settingsLabel')}
                  aria-expanded={showCalibration}
                  style={calibrateBtnStyle}
                >
                  {t('handsFree.controls.settings')}
                </button>
              )}

              <button
                type="button"
                data-testid="switch-to-text-only"
                onClick={() => {
                  _cancelBackchannelTimer()
                  // Whatever is being recorded is thrown away, not sent: the
                  // player has opted out of voice for the rest of the session.
                  cancelRecording()
                  // Release the microphone so the recording indicator turns off.
                  releaseStream()
                  setTextOnly(true)
                }}
                aria-label="Switch to text-only input"
                style={switchToTextOnlyStyle}
              >
                Text only
              </button>
            </div>
          )}

          {/* Listening settings: the wait, and the microphone level */}
          {showCalibration && isHandsFree && (
            <VadCalibration
              vad={vad}
              stream={stream}
              waitMs={waitMs}
              onWaitMsChange={handleWaitChange}
              onDone={() => setShowCalibration(false)}
            />
          )}
        </>
      )}

      {/* PTT hint */}
      {permission === 'granted' && !isRecording && !isSubmitting && !isHandsFree && !review && (
        <p style={hintStyle}>
          Press <kbd style={kbdStyle}>Space</kbd> to record when not typing, or hold the mic
          button. Max {MAX_RECORDING_SECONDS}s.
        </p>
      )}
    </div>
  )
}

const containerStyle: React.CSSProperties = {
  display: 'flex',
  flexDirection: 'column',
  gap: '0.5rem',
}

const inputRowStyle: React.CSSProperties = {
  display: 'flex',
  gap: '0.5rem',
  alignItems: 'center',
}

const hfRowStyle: React.CSSProperties = {
  display: 'flex',
  gap: '0.5rem',
  alignItems: 'center',
  flexWrap: 'wrap',
}

const textInputStyle: React.CSSProperties = {
  flex: 1,
  padding: '0.5rem 0.75rem',
  borderRadius: '6px',
  border: '1px solid #3f3f46',
  background: '#18181b',
  color: '#e4e4e7',
  fontSize: '0.95rem',
  outline: 'none',
}

const sendButtonStyle: React.CSSProperties = {
  padding: '0.5rem 1rem',
  borderRadius: '6px',
  border: 'none',
  background: '#2563eb',
  color: '#fff',
  fontWeight: 600,
  cursor: 'pointer',
  fontSize: '0.9rem',
}

const noticeStyle: React.CSSProperties = {
  margin: 0,
  padding: '0.5rem 0.75rem',
  borderRadius: '6px',
  background: '#27272a',
  color: '#a1a1aa',
  fontSize: '0.875rem',
}

const noticeButtonStyle: React.CSSProperties = {
  marginLeft: '0.25rem',
  padding: '0.2rem 0.6rem',
  borderRadius: '6px',
  border: '1px solid #52525b',
  background: 'transparent',
  color: '#e4e4e7',
  cursor: 'pointer',
  fontSize: '0.8rem',
  fontWeight: 600,
}

const hintStyle: React.CSSProperties = {
  margin: 0,
  color: '#71717a',
  fontSize: '0.8rem',
}

const kbdStyle: React.CSSProperties = {
  padding: '0.1rem 0.35rem',
  borderRadius: '3px',
  border: '1px solid #52525b',
  fontFamily: 'monospace',
  fontSize: '0.75rem',
  background: '#27272a',
}

const modeBase: React.CSSProperties = {
  padding: '0.25rem 0.6rem',
  borderRadius: '6px',
  border: '1px solid #3f3f46',
  cursor: 'pointer',
  fontSize: '0.8rem',
  fontWeight: 500,
}

// The whole border is restated, not only its colour: React cannot switch
// between a style with `border` and one with `border` plus `borderColor`
// without leaving one of them behind.
const modeActiveStyle: React.CSSProperties = {
  ...modeBase,
  background: '#1e3a5f',
  color: '#60a5fa',
  border: '1px solid #2563eb',
}

const modeInactiveStyle: React.CSSProperties = {
  ...modeBase,
  background: '#27272a',
  color: '#a1a1aa',
}

const calibrateBtnStyle: React.CSSProperties = {
  padding: '0.25rem 0.6rem',
  borderRadius: '6px',
  border: '1px solid #3f3f46',
  background: 'transparent',
  color: '#71717a',
  cursor: 'pointer',
  fontSize: '0.78rem',
}

const switchToTextOnlyStyle: React.CSSProperties = {
  marginLeft: 'auto',
  padding: '0.25rem 0.6rem',
  borderRadius: '6px',
  border: '1px solid #3f3f46',
  background: 'transparent',
  color: '#71717a',
  cursor: 'pointer',
  fontSize: '0.78rem',
}
