// SPDX-License-Identifier: Apache-2.0
import { useState, useRef, useCallback, useEffect } from 'react'
import { microphoneEnded } from '../lib/micStream'

/** A microphone that went away by itself: unplugged, or taken back by the system. */
export interface MicLoss {
  /** It was recording at the time. What it had recorded was thrown away. */
  whileRecording: boolean
}

export type MicPermission = 'unsupported' | 'idle' | 'requesting' | 'granted' | 'denied'

export interface UseMicCaptureReturn {
  permission: MicPermission
  isRecording: boolean
  recordingSeconds: number
  error: string | null
  /** The active MediaStream after permission is granted, null otherwise. */
  stream: MediaStream | null
  /**
   * Set when the microphone in use went away by itself. `permission` is then
   * back to `idle`, so that one can be asked for again, and this is null again
   * once there is one.
   */
  lost: MicLoss | null
  /**
   * Ask for a microphone. With `quiet`, a refusal sets no `error`: for a
   * request the app makes by itself.
   */
  requestPermission: (options?: { quiet?: boolean }) => Promise<void>
  /** Start a recording, which ends by itself after `maxSeconds`. */
  startRecording: (maxSeconds?: number) => void
  stopRecording: () => void
  /**
   * Stops recording (if active) and throws the audio away: `onAudioReady` is
   * not called for it. A new recording can be started straight afterwards.
   * The hands-free loop uses this for everything it records and does not send.
   */
  cancelRecording: () => void
  /**
   * Stops recording (if active) and releases the microphone by stopping all
   * MediaStream tracks, so the browser/OS recording indicator turns off. Used
   * when the player switches to text-only mid-session and voice is no longer
   * needed. The stream is not reacquired automatically.
   */
  releaseStream: () => void
  /**
   * The microphone was found to be gone. Browsers say so themselves, and this
   * hook listens for it; whoever finds out another way says it here.
   */
  loseStream: () => void
}

/** The longest push-to-talk recording: the same as the longest hands-free turn. */
export const MAX_RECORDING_SECONDS = 120

function isBrowserSupported(): boolean {
  try {
    return (
      typeof MediaRecorder !== 'undefined' &&
      typeof (navigator.mediaDevices as { getUserMedia?: unknown } | undefined)?.getUserMedia ===
        'function'
    )
  } catch {
    return false
  }
}

export function useMicCapture(onAudioReady?: (blob: Blob) => void): UseMicCaptureReturn {
  const [permission, setPermission] = useState<MicPermission>(
    isBrowserSupported() ? 'idle' : 'unsupported',
  )
  const [isRecording, setIsRecording] = useState(false)
  const [recordingSeconds, setRecordingSeconds] = useState(0)
  const [error, setError] = useState<string | null>(null)
  const [stream, setStream] = useState<MediaStream | null>(null)
  const [lost, setLost] = useState<MicLoss | null>(null)

  const streamRef = useRef<MediaStream | null>(null)
  const recorderRef = useRef<MediaRecorder | null>(null)
  // Recorders whose audio is not wanted. A recorder reports that it stopped
  // some time after it was told to, so "this one was cancelled" has to be
  // remembered until then.
  const discardedRef = useRef<WeakSet<MediaRecorder>>(new WeakSet())
  // Recorders that were told to stop. One that stops without being told to
  // has lost its microphone.
  const toldToStopRef = useRef<WeakSet<MediaRecorder>>(new WeakSet())
  // Opening a microphone takes the browser a moment, and a prompt can hold it
  // for as long as the player likes. Whether anybody still wants the stream
  // when it arrives: the screen is still up, and the microphone has not been
  // released since it was asked for.
  const aliveRef = useRef(true)
  const requestRef = useRef(0)
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null)
  const maxTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const onAudioReadyRef = useRef(onAudioReady)
  onAudioReadyRef.current = onAudioReady

  const clearTimers = useCallback(() => {
    if (timerRef.current !== null) {
      clearInterval(timerRef.current)
      timerRef.current = null
    }
    if (maxTimerRef.current !== null) {
      clearTimeout(maxTimerRef.current)
      maxTimerRef.current = null
    }
  }, [])

  const stopRecording = useCallback(() => {
    clearTimers()
    setRecordingSeconds(0)
    const rec = recorderRef.current
    if (rec && rec.state === 'recording') {
      toldToStopRef.current.add(rec)
      rec.stop()
    }
  }, [clearTimers])

  const cancelRecording = useCallback(() => {
    clearTimers()
    setRecordingSeconds(0)
    const rec = recorderRef.current
    if (!rec) return
    discardedRef.current.add(rec)
    if (rec.state === 'recording') rec.stop()
  }, [clearTimers])

  const releaseStream = useCallback(() => {
    clearTimers()
    setRecordingSeconds(0)
    const rec = recorderRef.current
    if (rec && rec.state === 'recording') {
      toldToStopRef.current.add(rec)
      rec.stop()
    }
    streamRef.current?.getTracks().forEach((t) => t.stop())
    streamRef.current = null
    setStream(null)
    // A microphone still being opened is not wanted any more either: it is
    // closed as it arrives, and the wait for it is over.
    requestRef.current += 1
    setPermission((current) => (current === 'requesting' ? 'idle' : current))
  }, [clearTimers])

  /** The microphone is gone, and with it whatever it was in the middle of recording. */
  const loseStream = useCallback(() => {
    const gone = streamRef.current
    if (!gone) return
    clearTimers()
    setRecordingSeconds(0)
    const rec = recorderRef.current
    // A recording that had already been told to stop is whole: it is on its
    // way, and is left to arrive. One that was neither stopped nor cancelled
    // is the one the microphone went away in the middle of.
    const whileRecording =
      rec !== null && !toldToStopRef.current.has(rec) && !discardedRef.current.has(rec)
    if (rec && whileRecording) {
      discardedRef.current.add(rec)
      if (rec.state === 'recording') rec.stop()
    }
    gone.getTracks().forEach((t) => t.stop())
    streamRef.current = null
    setStream(null)
    setIsRecording(false)
    setError(null)
    setLost({ whileRecording })
    setPermission('idle')
  }, [clearTimers])

  const startRecording = useCallback((maxSeconds: number = MAX_RECORDING_SECONDS) => {
    if (permission !== 'granted' || !streamRef.current) return
    if (microphoneEnded(streamRef.current)) {
      loseStream()
      return
    }
    // Asked of the recorder itself, not of `isRecording`: a recording that was
    // cancelled a moment ago has stopped, but the state that says so has not
    // been rendered yet, and its replacement must still be allowed to start.
    if (recorderRef.current?.state === 'recording') return

    // Each recorder keeps its own audio, so one that is still closing cannot
    // leak into the next.
    const chunks: Blob[] = []

    const mimeType = MediaRecorder.isTypeSupported('audio/webm;codecs=opus')
      ? 'audio/webm;codecs=opus'
      : MediaRecorder.isTypeSupported('audio/ogg;codecs=opus')
        ? 'audio/ogg;codecs=opus'
        : ''

    const source = streamRef.current
    const recorder = new MediaRecorder(source, mimeType ? { mimeType } : undefined)
    recorderRef.current = recorder

    recorder.ondataavailable = (e) => {
      if (e.data.size > 0) chunks.push(e.data)
    }

    recorder.onstop = () => {
      // Only the current recorder ends the recording: when one was cancelled
      // and replaced, the old one reporting in must not mark the new one over.
      if (recorderRef.current === recorder) setIsRecording(false)
      if (discardedRef.current.has(recorder)) return
      if (!toldToStopRef.current.has(recorder) && microphoneEnded(source)) {
        // Nobody stopped it: the microphone went away in the middle of it.
        // Half a sentence must not be sent as if the player had finished.
        if (streamRef.current === source) loseStream()
        return
      }
      const blob = new Blob(chunks, { type: recorder.mimeType || 'audio/webm' })
      onAudioReadyRef.current?.(blob)
    }

    recorder.start(250)
    setIsRecording(true)
    setRecordingSeconds(0)

    timerRef.current = setInterval(() => {
      setRecordingSeconds((s) => s + 1)
    }, 1000)

    // Stop automatically at the max duration so the user is always aware.
    maxTimerRef.current = setTimeout(() => {
      stopRecording()
    }, maxSeconds * 1000)
  }, [permission, stopRecording, loseStream])

  const requestPermission = useCallback(async ({ quiet = false }: { quiet?: boolean } = {}) => {
    if (!isBrowserSupported()) return
    const request = (requestRef.current += 1)
    setPermission('requesting')
    setError(null)
    try {
      const s = await navigator.mediaDevices.getUserMedia({ audio: true, video: false })
      if (!aliveRef.current || request !== requestRef.current) {
        // The screen went away, or the microphone was released or asked for
        // again, while this one was being opened. Nobody holds it, so nothing
        // would ever close it: the microphone would stay live, and its light
        // on, until the app was shut.
        s.getTracks().forEach((t) => t.stop())
        return
      }
      streamRef.current?.getTracks().forEach((t) => t.stop())
      streamRef.current = s
      // Stopping a track here says nothing; this is only ever the microphone
      // going away by itself.
      const tracks = typeof s.getAudioTracks === 'function' ? s.getAudioTracks() : []
      for (const track of tracks) {
        track.addEventListener?.('ended', () => {
          if (streamRef.current === s && microphoneEnded(s)) loseStream()
        })
      }
      setStream(s)
      setLost(null)
      setPermission('granted')
    } catch (err) {
      if (!aliveRef.current || request !== requestRef.current) return
      const isDenied =
        err instanceof Error &&
        (err.name === 'NotAllowedError' || err.name === 'PermissionDeniedError')
      setPermission(isDenied ? 'denied' : 'idle')
      if (!quiet) setError(isDenied ? 'Microphone access was denied.' : 'Could not access microphone.')
    }
  }, [loseStream])

  useEffect(() => {
    // One set for the life of the hook: it is never replaced.
    const discarded = discardedRef.current
    aliveRef.current = true
    return () => {
      aliveRef.current = false
      clearTimers()
      const rec = recorderRef.current
      if (rec) {
        // Nobody is left to hear it: a recording cut short by the screen going
        // away must not be handed over to be transcribed and sent.
        discarded.add(rec)
        if (rec.state === 'recording') rec.stop()
      }
      streamRef.current?.getTracks().forEach((t) => t.stop())
      streamRef.current = null
    }
  }, [clearTimers])

  return {
    permission,
    isRecording,
    recordingSeconds,
    error,
    stream,
    lost,
    requestPermission,
    startRecording,
    stopRecording,
    cancelRecording,
    releaseStream,
    loseStream,
  }
}
