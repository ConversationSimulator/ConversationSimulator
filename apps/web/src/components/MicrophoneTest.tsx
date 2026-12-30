// SPDX-License-Identifier: Apache-2.0
//
// One recording through the whole chain a spoken turn takes: microphone,
// conversion, speech-to-text. An installed model does not prove that the
// microphone is allowed, is the right one, or is heard, and a conversation is
// a poor place to find that out. The microphone is open only while the test
// records.
import { useCallback, useEffect, useState } from 'react'
import { apiClient } from '../api/client'
import { useMicCapture } from '../hooks/useMicCapture'
import { useTranslation } from '../i18n'
import { hasSpokenWords } from '../lib/handsFreeLoop'
import { recordingForUpload, WHOLE_RECORDING } from '../lib/wavAudio'

/** The test ends by itself after this long. */
const TEST_SECONDS = 10
/** Give up on an engine that does not answer, as the conversation does. */
const GIVE_UP_MS = 90_000

type Problem = 'nothing' | 'denied' | 'noMicrophone' | 'lost' | 'failed'
type Outcome = { kind: 'heard'; transcript: string } | { kind: Problem }

async function transcribe(recording: Blob): Promise<Outcome> {
  let timer: ReturnType<typeof setTimeout> | undefined
  try {
    const answer = await Promise.race([
      apiClient.uploadAudio(await recordingForUpload(recording, WHOLE_RECORDING)),
      new Promise<null>((resolve) => {
        timer = setTimeout(() => resolve(null), GIVE_UP_MS)
      }),
    ])
    if (answer === null || !answer.ok || answer.data.status !== 'ok') return { kind: 'failed' }
    const transcript = answer.data.transcript?.trim()
    return transcript && hasSpokenWords(transcript) ? { kind: 'heard', transcript } : { kind: 'nothing' }
  } catch {
    return { kind: 'failed' }
  } finally {
    clearTimeout(timer)
  }
}

export default function MicrophoneTest() {
  const { t } = useTranslation()
  const [asking, setAsking] = useState(false)
  const [checking, setChecking] = useState(false)
  const [outcome, setOutcome] = useState<Outcome | null>(null)

  const handleRecording = useCallback(async (recording: Blob) => {
    setChecking(true)
    setOutcome(await transcribe(recording))
    setChecking(false)
  }, [])

  const {
    permission, stream, error, lost, isRecording, recordingSeconds,
    requestPermission, startRecording, stopRecording, releaseStream,
  } = useMicCapture(handleRecording)

  // The recording starts by itself once the microphone has been opened.
  useEffect(() => {
    if (!asking) return
    if (error !== null) {
      setAsking(false)
      setOutcome({ kind: permission === 'denied' ? 'denied' : 'noMicrophone' })
    } else if (permission === 'granted' && stream !== null) {
      setAsking(false)
      startRecording(TEST_SECONDS)
    }
  }, [asking, error, permission, stream, startRecording])

  useEffect(() => {
    if (lost?.whileRecording) setOutcome({ kind: 'lost' })
  }, [lost])

  // Nothing is recorded while the words are being worked out.
  useEffect(() => {
    if (checking) releaseStream()
  }, [checking, releaseStream])

  if (permission === 'unsupported') return null

  function handleStart() {
    setOutcome(null)
    setAsking(true)
    void requestPermission()
  }

  const busy = asking || checking
  return (
    <div data-testid="microphone-test" style={{ marginBottom: '1.25rem' }}>
      <span style={{ fontWeight: 500, fontSize: '0.875rem' }}>{t('settings.voice.micTest.heading')}</span>
      <p style={{ margin: '0.2rem 0 0.5rem', fontSize: '0.8rem', color: '#a1a1aa' }}>
        {t('settings.voice.micTest.description')}
      </p>
      <button
        type="button"
        onClick={isRecording ? stopRecording : handleStart}
        disabled={busy}
        style={{
          padding: '0.4rem 0.9rem',
          borderRadius: '4px',
          border: '1px solid rgba(255,255,255,0.15)',
          background: 'rgba(255,255,255,0.05)',
          color: '#d4d4d8',
          fontSize: '0.85rem',
          cursor: busy ? 'progress' : 'pointer',
        }}
      >
        {isRecording
          ? t('settings.voice.micTest.stop', { seconds: recordingSeconds })
          : asking
            ? t('settings.voice.micTest.asking')
            : checking
              ? t('settings.voice.micTest.checking')
              : t('settings.voice.micTest.start')}
      </button>
      <p
        role="status"
        data-testid="microphone-test-result"
        style={{
          margin: outcome ? '0.5rem 0 0' : 0,
          fontSize: '0.85rem',
          color: outcome?.kind === 'heard' ? '#86efac' : '#fbbf24',
        }}
      >
        {outcome &&
          (outcome.kind === 'heard'
            ? t('settings.voice.micTest.heard', { transcript: outcome.transcript })
            : t(`settings.voice.micTest.${outcome.kind}`))}
      </p>
    </div>
  )
}
