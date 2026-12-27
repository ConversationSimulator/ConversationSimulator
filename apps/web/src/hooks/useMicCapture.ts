// SPDX-License-Identifier: Apache-2.0
import { useState, useRef, useCallback, useEffect } from 'react'

export type MicPermission = 'unsupported' | 'idle' | 'requesting' | 'granted' | 'denied'

export interface UseMicCaptureReturn {
  permission: MicPermission
  isRecording: boolean
  recordingSeconds: number
  error: string | null
  /** The active MediaStream after permission is granted, null otherwise. */
  stream: MediaStream | null
  requestPermission: () => Promise<void>
  startRecording: () => void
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
}

export const MAX_RECORDING_SECONDS = 60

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

  const streamRef = useRef<MediaStream | null>(null)
  const recorderRef = useRef<MediaRecorder | null>(null)
  // Recorders whose audio is not wanted. A recorder reports that it stopped
  // some time after it was told to, so "this one was cancelled" has to be
  // remembered until then.
  const discardedRef = useRef<WeakSet<MediaRecorder>>(new WeakSet())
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
    if (rec && rec.state === 'recording') rec.stop()
    streamRef.current?.getTracks().forEach((t) => t.stop())
    streamRef.current = null
    setStream(null)
  }, [clearTimers])

  const startRecording = useCallback(() => {
    if (permission !== 'granted' || !streamRef.current) return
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

    const recorder = new MediaRecorder(streamRef.current, mimeType ? { mimeType } : undefined)
    recorderRef.current = recorder

    recorder.ondataavailable = (e) => {
      if (e.data.size > 0) chunks.push(e.data)
    }

    recorder.onstop = () => {
      // Only the current recorder ends the recording: when one was cancelled
      // and replaced, the old one reporting in must not mark the new one over.
      if (recorderRef.current === recorder) setIsRecording(false)
      if (discardedRef.current.has(recorder)) return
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
      clearTimers()
      setRecordingSeconds(0)
      const rec = recorderRef.current
      if (rec && rec.state === 'recording') rec.stop()
    }, MAX_RECORDING_SECONDS * 1000)
  }, [permission, clearTimers])

  const requestPermission = useCallback(async () => {
    if (!isBrowserSupported()) return
    setPermission('requesting')
    setError(null)
    try {
      const s = await navigator.mediaDevices.getUserMedia({ audio: true, video: false })
      streamRef.current = s
      setStream(s)
      setPermission('granted')
    } catch (err) {
      const isDenied =
        err instanceof Error &&
        (err.name === 'NotAllowedError' || err.name === 'PermissionDeniedError')
      setPermission(isDenied ? 'denied' : 'idle')
      setError(isDenied ? 'Microphone access was denied.' : 'Could not access microphone.')
    }
  }, [])

  useEffect(() => {
    // One set for the life of the hook: it is never replaced.
    const discarded = discardedRef.current
    return () => {
      clearTimers()
      const rec = recorderRef.current
      if (rec) {
        // Nobody is left to hear it: a recording cut short by the screen going
        // away must not be handed over to be transcribed and sent.
        discarded.add(rec)
        if (rec.state === 'recording') rec.stop()
      }
      streamRef.current?.getTracks().forEach((t) => t.stop())
    }
  }, [clearTimers])

  return {
    permission,
    isRecording,
    recordingSeconds,
    error,
    stream,
    requestPermission,
    startRecording,
    stopRecording,
    cancelRecording,
    releaseStream,
  }
}
