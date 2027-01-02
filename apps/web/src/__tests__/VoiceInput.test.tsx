// SPDX-License-Identifier: Apache-2.0
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, fireEvent, act } from '@testing-library/react'

vi.mock('../hooks/useMicCapture', () => ({
  useMicCapture: vi.fn(),
  MAX_RECORDING_SECONDS: 60,
}))

vi.mock('../api/client', () => ({
  apiClient: {
    uploadAudio: vi.fn().mockResolvedValue({ ok: true, data: { transcript: null, status: 'unavailable' } }),
    vadHealth: vi.fn().mockResolvedValue({ ok: true, data: { status: 'unavailable', worker_id: 'fake', worker_name: 'Fake VAD', checked_at: '' } }),
    vadCalibrate: vi.fn().mockResolvedValue({ ok: true, data: { recommended_threshold: 0.05, noise_floor: 0.01, worker_id: 'fake', status: 'ok' } }),
  },
}))

vi.mock('../hooks/useVad', () => ({
  useVad: vi.fn(),
}))

import { useMicCapture } from '../hooks/useMicCapture'
import { useVad } from '../hooks/useVad'
import { apiClient } from '../api/client'
import VoiceInput from '../components/VoiceInput'
import type { MicPermission } from '../hooks/useMicCapture'
import type { UseVadReturn } from '../hooks/useVad'

function makeMicState(overrides: Partial<ReturnType<typeof useMicCapture>> = {}) {
  return {
    permission: 'granted' as MicPermission,
    isRecording: false,
    recordingSeconds: 0,
    error: null,
    stream: null,
    lost: null,
    requestPermission: vi.fn(),
    startRecording: vi.fn(),
    stopRecording: vi.fn(),
    cancelRecording: vi.fn(),
    releaseStream: vi.fn(),
    loseStream: vi.fn(),
    ...overrides,
  }
}

function makeVadState(overrides: Partial<UseVadReturn> = {}): UseVadReturn {
  return {
    settings: { mode: 'ptt', threshold: 0.05, silenceDurationMs: 1500, calibratedAt: null },
    vadState: 'idle',
    isCalibrating: false,
    backendAvailable: false,
    setMode: vi.fn(),
    setThreshold: vi.fn(),
    setSilenceDurationMs: vi.fn(),
    startSilenceDetection: vi.fn(),
    stopSilenceDetection: vi.fn(),
    calibrate: vi.fn().mockResolvedValue(undefined),
    startLevelMonitor: vi.fn().mockReturnValue(true),
    readLevel: vi.fn().mockReturnValue(0),
    stopLevelMonitor: vi.fn(),
    ...overrides,
  }
}

const REVIEW_PREF = 'convsim.voice.reviewBeforeSend'
const WAIT_PREF = 'convsim.voice.handsFreeWaitMs'

/** Have the mocked microphone hand back the callback VoiceInput gave it. */
function captureAudioReady(overrides: Partial<ReturnType<typeof useMicCapture>> = {}) {
  const captured: { onAudioReady?: (blob: Blob) => void } = {}
  const mic = makeMicState(overrides)
  vi.mocked(useMicCapture).mockImplementation((cb) => {
    captured.onAudioReady = cb
    return mic
  })
  return {
    mic,
    /** A finished recording arrives, as it does when the recorder stops. */
    async deliver(blob: Blob = new Blob(['audio'], { type: 'audio/webm' })) {
      await act(async () => {
        captured.onAudioReady?.(blob)
      })
      return blob
    },
  }
}

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.removeItem(REVIEW_PREF)
  localStorage.removeItem(WAIT_PREF)
  vi.mocked(useMicCapture).mockReturnValue(makeMicState())
  vi.mocked(useVad).mockReturnValue(makeVadState())
  vi.mocked(apiClient.uploadAudio).mockResolvedValue({ ok: true, data: { transcript: null, status: 'unavailable' } })
})

describe('VoiceInput — global Space hotkey focus guard', () => {
  it('calls startRecording when Space is pressed and no interactive element is focused', () => {
    const startRecording = vi.fn()
    vi.mocked(useMicCapture).mockReturnValue(makeMicState({ startRecording }))

    render(<VoiceInput />)
    // Blur anything that may have received focus during render.
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur()

    fireEvent.keyDown(document, { code: 'Space' })

    expect(startRecording).toHaveBeenCalledOnce()
  })

  it('does not call startRecording when Space is pressed while the text input is focused', () => {
    const startRecording = vi.fn()
    vi.mocked(useMicCapture).mockReturnValue(makeMicState({ startRecording }))

    render(<VoiceInput />)
    screen.getByRole('textbox').focus()

    fireEvent.keyDown(document, { code: 'Space' })

    expect(startRecording).not.toHaveBeenCalled()
  })

  it('does not call startRecording on repeated Space keydown (e.repeat guard)', () => {
    const startRecording = vi.fn()
    vi.mocked(useMicCapture).mockReturnValue(makeMicState({ startRecording }))

    render(<VoiceInput />)
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur()

    fireEvent.keyDown(document, { code: 'Space', repeat: true })

    expect(startRecording).not.toHaveBeenCalled()
  })

  it('calls stopRecording on Space keyup when no interactive element is focused', () => {
    const stopRecording = vi.fn()
    vi.mocked(useMicCapture).mockReturnValue(makeMicState({ stopRecording }))

    render(<VoiceInput />)
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur()

    fireEvent.keyUp(document, { code: 'Space' })

    expect(stopRecording).toHaveBeenCalledOnce()
  })

  it('does not call stopRecording on Space keyup while text input is focused', () => {
    const stopRecording = vi.fn()
    vi.mocked(useMicCapture).mockReturnValue(makeMicState({ stopRecording }))

    render(<VoiceInput />)
    screen.getByRole('textbox').focus()

    fireEvent.keyUp(document, { code: 'Space' })

    expect(stopRecording).not.toHaveBeenCalled()
  })

  it('does not call startRecording on Space keydown when permission is not granted', () => {
    const startRecording = vi.fn()
    vi.mocked(useMicCapture).mockReturnValue(makeMicState({ permission: 'denied', startRecording }))

    render(<VoiceInput />)
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur()

    fireEvent.keyDown(document, { code: 'Space' })

    expect(startRecording).not.toHaveBeenCalled()
  })

  it('does not call stopRecording on Space keyup when permission is not granted', () => {
    const stopRecording = vi.fn()
    vi.mocked(useMicCapture).mockReturnValue(makeMicState({ permission: 'denied', stopRecording }))

    render(<VoiceInput />)
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur()

    fireEvent.keyUp(document, { code: 'Space' })

    expect(stopRecording).not.toHaveBeenCalled()
  })

  it('does not call startRecording on Space keydown while upload is in progress', async () => {
    const startRecording = vi.fn()
    let capturedOnAudioReady: ((blob: Blob) => void) | undefined
    vi.mocked(useMicCapture).mockImplementation((cb) => {
      capturedOnAudioReady = cb
      return makeMicState({ startRecording })
    })
    vi.mocked(apiClient.uploadAudio).mockReturnValueOnce(new Promise(() => {}))

    render(<VoiceInput />)
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur()

    // Trigger upload; sets isSubmitting=true before the first await
    await act(async () => {
      capturedOnAudioReady?.(new Blob(['audio'], { type: 'audio/webm' }))
    })

    fireEvent.keyDown(document, { code: 'Space' })

    expect(startRecording).not.toHaveBeenCalled()
  })

  it('does not call stopRecording on Space keyup while upload is in progress', async () => {
    const stopRecording = vi.fn()
    let capturedOnAudioReady: ((blob: Blob) => void) | undefined
    vi.mocked(useMicCapture).mockImplementation((cb) => {
      capturedOnAudioReady = cb
      return makeMicState({ stopRecording })
    })
    vi.mocked(apiClient.uploadAudio).mockReturnValueOnce(new Promise(() => {}))

    render(<VoiceInput />)
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur()

    await act(async () => {
      capturedOnAudioReady?.(new Blob(['audio'], { type: 'audio/webm' }))
    })

    fireEvent.keyUp(document, { code: 'Space' })

    expect(stopRecording).not.toHaveBeenCalled()
  })

  it('does not call startRecording on Space keydown while an anchor element is focused', () => {
    const startRecording = vi.fn()
    vi.mocked(useMicCapture).mockReturnValue(makeMicState({ startRecording }))

    render(<VoiceInput />)

    const link = document.createElement('a')
    link.href = '#'
    link.tabIndex = 0
    document.body.appendChild(link)
    link.focus()

    fireEvent.keyDown(document, { code: 'Space' })

    expect(startRecording).not.toHaveBeenCalled()

    document.body.removeChild(link)
  })
})

describe('VoiceInput — text submission', () => {
  it('calls onSubmit with trimmed text and clears the input', () => {
    const onSubmit = vi.fn()
    render(<VoiceInput onSubmit={onSubmit} />)

    const input = screen.getByRole('textbox')
    fireEvent.change(input, { target: { value: '  hello  ' } })
    fireEvent.submit(input.closest('form')!)

    expect(onSubmit).toHaveBeenCalledWith('hello')
    expect(input).toHaveValue('')
  })

  it('does not call onSubmit when text is empty', () => {
    const onSubmit = vi.fn()
    render(<VoiceInput onSubmit={onSubmit} />)

    fireEvent.submit(screen.getByRole('textbox').closest('form')!)

    expect(onSubmit).not.toHaveBeenCalled()
  })
})

describe('VoiceInput — denied / unsupported notices', () => {
  it('shows denied notice and keeps text input available when mic is denied', () => {
    vi.mocked(useMicCapture).mockReturnValue(makeMicState({ permission: 'denied' }))
    render(<VoiceInput />)

    expect(screen.getByText(/microphone access denied/i)).toBeInTheDocument()
    expect(screen.getByRole('textbox')).toBeInTheDocument()
  })

  it('shows unsupported notice when mic is not available in this browser', () => {
    vi.mocked(useMicCapture).mockReturnValue(makeMicState({ permission: 'unsupported' }))
    render(<VoiceInput />)

    expect(screen.getByText(/not supported in this browser/i)).toBeInTheDocument()
    expect(screen.getByRole('textbox')).toBeInTheDocument()
  })
})

describe('VoiceInput — hotkey hint', () => {
  it('shows Space hotkey hint when mic is granted and not recording', () => {
    vi.mocked(useMicCapture).mockReturnValue(makeMicState({ permission: 'granted', isRecording: false }))
    render(<VoiceInput />)

    expect(screen.getByText(/press/i)).toBeInTheDocument()
    expect(screen.getByText(/space/i)).toBeInTheDocument()
    expect(screen.getByText(/max 60s/i)).toBeInTheDocument()
  })

  it('hides Space hotkey hint while recording', () => {
    vi.mocked(useMicCapture).mockReturnValue(makeMicState({ permission: 'granted', isRecording: true }))
    render(<VoiceInput />)

    expect(screen.queryByText(/max 60s/i)).not.toBeInTheDocument()
  })

  it('hides Space hotkey hint when mic is not yet enabled', () => {
    vi.mocked(useMicCapture).mockReturnValue(makeMicState({ permission: 'idle' }))
    render(<VoiceInput />)

    expect(screen.queryByText(/max 60s/i)).not.toBeInTheDocument()
  })

  it('hides Space hotkey hint while audio is uploading', async () => {
    let capturedOnAudioReady: ((blob: Blob) => void) | undefined
    vi.mocked(useMicCapture).mockImplementation((cb) => {
      capturedOnAudioReady = cb
      return makeMicState({ permission: 'granted', isRecording: false })
    })
    vi.mocked(apiClient.uploadAudio).mockReturnValueOnce(new Promise(() => {}))

    render(<VoiceInput />)

    await act(async () => {
      capturedOnAudioReady?.(new Blob(['audio'], { type: 'audio/webm' }))
    })

    expect(screen.queryByText(/max 60s/i)).not.toBeInTheDocument()
  })
})

describe('VoiceInput — push-to-talk upload flow', () => {
  it('calls uploadAudio with the blob when onAudioReady fires', async () => {
    const { deliver } = captureAudioReady()
    render(<VoiceInput />)

    const blob = await deliver()

    expect(vi.mocked(apiClient.uploadAudio)).toHaveBeenCalledOnce()
    expect(vi.mocked(apiClient.uploadAudio)).toHaveBeenCalledWith(blob, undefined, undefined)
  })

  it('sends the transcript straight away, with no review panel', async () => {
    const onSubmit = vi.fn()
    const { deliver } = captureAudioReady()
    vi.mocked(apiClient.uploadAudio).mockResolvedValueOnce({ ok: true, data: { transcript: 'hello world', status: 'ok' } })

    render(<VoiceInput onSubmit={onSubmit} />)
    await deliver()

    expect(onSubmit).toHaveBeenCalledOnce()
    expect(onSubmit).toHaveBeenCalledWith('hello world')
    expect(screen.queryByTestId('transcript-review-panel')).not.toBeInTheDocument()
    // Nothing is left in the box for the player to press Submit on.
    expect(screen.getByRole('textbox', { name: /your response/i })).toHaveValue('')
  })

  it('sends the transcript without the space around it', async () => {
    const onSubmit = vi.fn()
    const { deliver } = captureAudioReady()
    vi.mocked(apiClient.uploadAudio).mockResolvedValueOnce({ ok: true, data: { transcript: '  hello world \n', status: 'ok' } })

    render(<VoiceInput onSubmit={onSubmit} />)
    await deliver()

    expect(onSubmit).toHaveBeenCalledWith('hello world')
  })

  it('reports what was heard to onRawStt when the line is sent straight away', async () => {
    const onRawStt = vi.fn()
    const { deliver } = captureAudioReady()
    vi.mocked(apiClient.uploadAudio).mockResolvedValueOnce({
      ok: true,
      data: { transcript: 'hello world', status: 'ok', language: 'en', confidence: 0.9 },
    })

    render(<VoiceInput onSubmit={vi.fn()} onRawStt={onRawStt} />)
    await deliver()

    expect(onRawStt).toHaveBeenCalledWith({
      rawTranscript: 'hello world',
      finalTranscript: 'hello world',
      language: 'en',
      confidence: 0.9,
    })
  })

  it('reports the speech-to-text round trip to onSttLatency', async () => {
    const onSttLatency = vi.fn()
    const { deliver } = captureAudioReady()
    vi.mocked(apiClient.uploadAudio).mockResolvedValueOnce({ ok: true, data: { transcript: 'hello world', status: 'ok' } })

    render(<VoiceInput onSttLatency={onSttLatency} />)
    await deliver()

    expect(onSttLatency).toHaveBeenCalledOnce()
    expect(onSttLatency.mock.calls[0][0]).toBeGreaterThanOrEqual(0)
  })

  it('keeps the transcript in the text box instead of sending when disabled', async () => {
    const onSubmit = vi.fn()
    const { deliver } = captureAudioReady()
    vi.mocked(apiClient.uploadAudio).mockResolvedValueOnce({ ok: true, data: { transcript: 'hello world', status: 'ok' } })

    render(<VoiceInput onSubmit={onSubmit} disabled />)
    await deliver()

    expect(onSubmit).not.toHaveBeenCalled()
    expect(screen.queryByTestId('transcript-review-panel')).not.toBeInTheDocument()
    expect(screen.getByRole('textbox', { name: /your response/i })).toHaveValue('hello world')
  })

  it('does not send the marker the speech engine gives for silence', async () => {
    const onSubmit = vi.fn()
    const { deliver } = captureAudioReady()
    vi.mocked(apiClient.uploadAudio).mockResolvedValueOnce({ ok: true, data: { transcript: '[BLANK_AUDIO]', status: 'ok' } })

    render(<VoiceInput onSubmit={onSubmit} />)
    await deliver()

    expect(onSubmit).not.toHaveBeenCalled()
    expect(screen.getByRole('alert')).toHaveTextContent(/no speech detected/i)
  })

  it('does not call onSubmit when transcript is null', async () => {
    const onSubmit = vi.fn()
    const { deliver } = captureAudioReady()

    render(<VoiceInput onSubmit={onSubmit} />)
    await deliver()

    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('shows an error alert when uploadAudio resolves with status=error', async () => {
    const onSubmit = vi.fn()
    const { deliver } = captureAudioReady()
    vi.mocked(apiClient.uploadAudio).mockResolvedValueOnce({ ok: true, data: { transcript: null, status: 'error' } })

    render(<VoiceInput onSubmit={onSubmit} />)
    await deliver()

    expect(screen.getByRole('alert')).toHaveTextContent(/could not be transcribed/i)
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('shows an alert when uploadAudio resolves with status=unavailable', async () => {
    const { deliver } = captureAudioReady()
    vi.mocked(apiClient.uploadAudio).mockResolvedValueOnce({ ok: true, data: { transcript: null, status: 'unavailable' } })

    render(<VoiceInput />)
    await deliver()

    expect(screen.getByRole('alert')).toHaveTextContent(/not installed/i)
  })

  it('shows a no-speech alert when uploadAudio resolves with status=ok but empty transcript', async () => {
    const { deliver } = captureAudioReady()
    vi.mocked(apiClient.uploadAudio).mockResolvedValueOnce({ ok: true, data: { transcript: '', status: 'ok' } })

    render(<VoiceInput />)
    await deliver()

    expect(screen.getByRole('alert')).toHaveTextContent(/no speech detected/i)
  })

  it('forwards the language prop to uploadAudio', async () => {
    const { deliver } = captureAudioReady()

    render(<VoiceInput language="fr" />)
    const blob = await deliver()

    expect(vi.mocked(apiClient.uploadAudio)).toHaveBeenCalledWith(blob, 'fr', undefined)
  })

  it('says which conversation the recording belongs to', async () => {
    // The engine writes a price said short in full, by the conversation's own figures.
    const { deliver } = captureAudioReady()

    render(<VoiceInput language="en" sessionId="sess-42" />)
    const blob = await deliver()

    expect(vi.mocked(apiClient.uploadAudio)).toHaveBeenCalledWith(blob, 'en', 'sess-42')
  })

  it('shows an upload error alert when uploadAudio rejects', async () => {
    const { deliver } = captureAudioReady()
    vi.mocked(apiClient.uploadAudio).mockRejectedValueOnce(new Error('Network error'))

    render(<VoiceInput />)
    await deliver()

    expect(screen.getByRole('alert')).toHaveTextContent(/failed to process audio/i)
  })

  it('gives up on an upload that never answers, so push-to-talk works again', async () => {
    vi.useFakeTimers()
    try {
      const onSubmit = vi.fn()
      const { deliver } = captureAudioReady()
      vi.mocked(apiClient.uploadAudio).mockReturnValueOnce(new Promise(() => {}))
      render(<VoiceInput onSubmit={onSubmit} />)
      await deliver()
      await act(async () => {
        await vi.advanceTimersByTimeAsync(89_000)
      })
      // Still waiting: the speech engine is allowed a long recording.
      expect(screen.queryByRole('alert')).not.toBeInTheDocument()
      expect(screen.queryByText(/max 60s/i)).not.toBeInTheDocument()

      await act(async () => {
        await vi.advanceTimersByTimeAsync(1_500)
      })
      expect(screen.getByRole('alert')).toHaveTextContent(/could not be transcribed/i)
      // No longer "sending": the player can record again.
      expect(screen.getByText(/max 60s/i)).toBeInTheDocument()
      expect(onSubmit).not.toHaveBeenCalled()
    } finally {
      vi.useRealTimers()
    }
  })

  it('text input remains available and usable when STT is unavailable (unavailable STT fallback)', async () => {
    const onSubmit = vi.fn()
    const { deliver } = captureAudioReady()
    vi.mocked(apiClient.uploadAudio).mockResolvedValueOnce({ ok: true, data: { transcript: null, status: 'unavailable' } })

    render(<VoiceInput onSubmit={onSubmit} />)
    await deliver()

    // Alert shown for STT unavailable
    expect(screen.getByRole('alert')).toHaveTextContent(/not installed/i)

    // Text input still visible and usable — the player can type their turn
    const textInput = screen.getByRole('textbox', { name: /your response/i })
    expect(textInput).toBeInTheDocument()
    fireEvent.change(textInput, { target: { value: 'typed fallback response' } })
    fireEvent.submit(textInput.closest('form')!)
    expect(onSubmit).toHaveBeenCalledWith('typed fallback response')
  })
})

describe('VoiceInput — check my words before sending (opt-in)', () => {
  beforeEach(() => {
    localStorage.setItem(REVIEW_PREF, 'true')
  })

  it('shows the transcript review panel when uploadAudio returns a transcript', async () => {
    const { deliver } = captureAudioReady()
    vi.mocked(apiClient.uploadAudio).mockResolvedValueOnce({ ok: true, data: { transcript: 'hello world', status: 'ok' } })

    render(<VoiceInput />)
    await deliver()

    expect(screen.getByTestId('transcript-review-panel')).toBeInTheDocument()
    expect(screen.getByRole('textbox', { name: /edit transcript/i })).toHaveValue('hello world')
  })

  it('does not call onSubmit directly — it goes through review panel', async () => {
    const onSubmit = vi.fn()
    const { deliver } = captureAudioReady()
    vi.mocked(apiClient.uploadAudio).mockResolvedValueOnce({ ok: true, data: { transcript: 'hello world', status: 'ok' } })

    render(<VoiceInput onSubmit={onSubmit} />)
    await deliver()

    // onSubmit must not be called until user confirms in the review panel
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('calls onSubmit with the transcript when user confirms in the review panel', async () => {
    const onSubmit = vi.fn()
    const { deliver } = captureAudioReady()
    vi.mocked(apiClient.uploadAudio).mockResolvedValueOnce({ ok: true, data: { transcript: 'hello world', status: 'ok' } })

    render(<VoiceInput onSubmit={onSubmit} />)
    await deliver()

    fireEvent.click(screen.getByRole('button', { name: /submit transcript/i }))

    expect(onSubmit).toHaveBeenCalledWith('hello world')
  })

  it('calls onSubmit with edited text when user modifies the transcript before confirming', async () => {
    const onSubmit = vi.fn()
    const onRawStt = vi.fn()
    const { deliver } = captureAudioReady()
    vi.mocked(apiClient.uploadAudio).mockResolvedValueOnce({ ok: true, data: { transcript: 'hello world', status: 'ok' } })

    render(<VoiceInput onSubmit={onSubmit} onRawStt={onRawStt} />)
    await deliver()

    const textarea = screen.getByRole('textbox', { name: /edit transcript/i })
    fireEvent.change(textarea, { target: { value: 'hello there' } })
    fireEvent.click(screen.getByRole('button', { name: /submit transcript/i }))

    expect(onSubmit).toHaveBeenCalledWith('hello there')
    expect(onRawStt).toHaveBeenCalledWith(
      expect.objectContaining({ rawTranscript: 'hello world', finalTranscript: 'hello there' }),
    )
  })

  it('cancels the review panel and returns to normal input when cancel is clicked', async () => {
    const onSubmit = vi.fn()
    const { deliver } = captureAudioReady()
    vi.mocked(apiClient.uploadAudio).mockResolvedValueOnce({ ok: true, data: { transcript: 'hello world', status: 'ok' } })

    render(<VoiceInput onSubmit={onSubmit} />)
    await deliver()

    expect(screen.getByTestId('transcript-review-panel')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /cancel and discard transcript/i }))

    expect(screen.queryByTestId('transcript-review-panel')).not.toBeInTheDocument()
    expect(screen.getByRole('textbox', { name: /your response/i })).toBeInTheDocument()
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('dismisses the review panel and returns to normal input when retry is clicked', async () => {
    const { deliver } = captureAudioReady()
    vi.mocked(apiClient.uploadAudio).mockResolvedValueOnce({ ok: true, data: { transcript: 'hello world', status: 'ok' } })

    render(<VoiceInput />)
    await deliver()

    expect(screen.getByTestId('transcript-review-panel')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /retry recording/i }))

    expect(screen.queryByTestId('transcript-review-panel')).not.toBeInTheDocument()
    expect(screen.getByRole('textbox', { name: /your response/i })).toBeInTheDocument()
  })

  it('does not start a recording with Space while the review panel is open', async () => {
    const { deliver, mic } = captureAudioReady()
    vi.mocked(apiClient.uploadAudio).mockResolvedValueOnce({ ok: true, data: { transcript: 'hello world', status: 'ok' } })

    render(<VoiceInput />)
    await deliver()
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur()

    fireEvent.keyDown(document, { code: 'Space' })

    expect(mic.startRecording).not.toHaveBeenCalled()
  })

  it('shows review panel when disabled, then populates text input after confirmation', async () => {
    const onSubmit = vi.fn()
    const { deliver } = captureAudioReady()
    vi.mocked(apiClient.uploadAudio).mockResolvedValueOnce({ ok: true, data: { transcript: 'hello world', status: 'ok' } })

    render(<VoiceInput onSubmit={onSubmit} disabled />)
    await deliver()

    // Review panel should appear even when disabled
    expect(screen.getByTestId('transcript-review-panel')).toBeInTheDocument()

    // Confirming while disabled should NOT call onSubmit — it populates the text box
    fireEvent.click(screen.getByRole('button', { name: /submit transcript/i }))

    expect(onSubmit).not.toHaveBeenCalled()
    expect(screen.queryByTestId('transcript-review-panel')).not.toBeInTheDocument()
    // After confirm, the text input (the standard response field) gets the transcript value
    expect(screen.getByRole('textbox', { name: /your response/i })).toHaveValue('hello world')
  })
})

// ---------------------------------------------------------------------------
// Hands-free: the loop runs itself. These tests drive the real loop
// (hooks/useHandsFreeLoop.ts and lib/handsFreeLoop.ts) through the component,
// with a microphone whose loudness the test sets and a clock the test moves.
// ---------------------------------------------------------------------------

const LOUD = 0.2
const QUIET = 0

function setupHandsFree(options: {
  mic?: Partial<ReturnType<typeof useMicCapture>>
  vad?: Partial<UseVadReturn>
} = {}) {
  const track = { enabled: true, readyState: 'live' }
  const stream = {
    getAudioTracks: () => [track],
    getTracks: () => [track],
  } as unknown as MediaStream
  const level = { value: QUIET }
  const { mic, deliver } = captureAudioReady({ stream, ...options.mic })
  const vad = makeVadState({
    // Calibrated, so the level that counts as speech is the stored one.
    settings: { mode: 'hands-free', threshold: 0.05, silenceDurationMs: 1500, calibratedAt: '2026-01-01T00:00:00Z' },
    readLevel: vi.fn(() => level.value),
    ...options.vad,
  })
  vi.mocked(useVad).mockReturnValue(vad)

  /** Move the clock, letting the loop tick and anything it awaits settle. */
  async function advance(ms: number) {
    await act(async () => {
      await vi.advanceTimersByTimeAsync(ms)
    })
  }
  /** The player talks for `ms`. */
  async function speak(ms: number) {
    level.value = LOUD
    await advance(ms)
  }
  /** The player is quiet for `ms`. */
  async function quiet(ms: number) {
    level.value = QUIET
    await advance(ms)
  }
  /** The recorder hands over what it captured, as it does after stopRecording. */
  async function deliverAudio() {
    const blob = await deliver()
    await advance(0)
    return blob
  }
  return { mic, vad, level, track, advance, speak, quiet, deliverAudio }
}

function statusPhase(): string | null {
  return screen.getByTestId('hands-free-status').getAttribute('data-phase')
}

describe('VoiceInput — hands-free conversation loop', () => {
  beforeEach(() => {
    vi.useFakeTimers()
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('starts listening by itself when the turn opens, with no tap', async () => {
    const { mic, vad, advance } = setupHandsFree()
    render(<VoiceInput inputMode="hands-free" counterpartName="Dana" />)

    await advance(100)

    expect(vad.startLevelMonitor).toHaveBeenCalledOnce()
    expect(mic.startRecording).toHaveBeenCalledOnce()
    expect(statusPhase()).toBe('listening')
    expect(screen.getByTestId('hands-free-title')).toHaveTextContent('Your turn')
    expect(screen.getByTestId('hands-free-detail')).toHaveTextContent(/Dana answers after 3 s of quiet/)
  })

  it('keeps the microphone off and locked while the other person is busy', async () => {
    const { mic, vad, advance } = setupHandsFree()
    render(<VoiceInput inputMode="hands-free" counterpartBusy counterpartName="Dana" />)
    await advance(2_000)

    expect(mic.startRecording).not.toHaveBeenCalled()
    expect(vad.startLevelMonitor).not.toHaveBeenCalled()
    expect(statusPhase()).toBe('locked')
    expect(screen.getByTestId('hands-free-title')).toHaveTextContent('Dana’s turn')
    expect(screen.getByTestId('hands-free-detail')).toHaveTextContent(/your mic is off so you can’t cut in/i)
    const micControl = screen.getByTestId('hands-free-mic')
    expect(micControl).toBeDisabled()
    expect(micControl).toHaveTextContent(/mic locked/i)
    expect(micControl).toHaveAccessibleName('Microphone locked while Dana replies')
  })

  it('does not start a recording from Space, the gamepad or a tap while locked', async () => {
    const { mic, advance } = setupHandsFree()
    render(<VoiceInput inputMode="hands-free" counterpartBusy />)
    await advance(500)
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur()

    fireEvent.keyDown(document, { code: 'Space' })
    fireEvent.keyUp(document, { code: 'Space' })
    fireEvent(document, new Event('gamepad-ptt-start'))
    fireEvent(document, new Event('gamepad-ptt-stop'))
    fireEvent.click(screen.getByTestId('hands-free-mic'))
    await advance(2_000)

    expect(mic.startRecording).not.toHaveBeenCalled()
    expect(statusPhase()).toBe('locked')
  })

  it('opens the microphone by itself once the other person has finished', async () => {
    const { mic, advance } = setupHandsFree()
    const { rerender } = render(<VoiceInput inputMode="hands-free" counterpartBusy />)
    await advance(1_000)
    expect(mic.startRecording).not.toHaveBeenCalled()

    rerender(<VoiceInput inputMode="hands-free" counterpartBusy={false} />)
    await advance(400)

    expect(mic.startRecording).toHaveBeenCalledOnce()
    expect(statusPhase()).toBe('listening')
  })

  it('shuts the microphone and drops what was being said when the other person starts', async () => {
    const onSubmit = vi.fn()
    const { mic, vad, advance, speak } = setupHandsFree()
    const { rerender } = render(<VoiceInput inputMode="hands-free" onSubmit={onSubmit} />)
    await advance(400)
    await speak(600)
    expect(statusPhase()).toBe('hearing')

    rerender(<VoiceInput inputMode="hands-free" onSubmit={onSubmit} counterpartBusy />)
    await advance(100)

    expect(mic.cancelRecording).toHaveBeenCalled()
    expect(vad.stopLevelMonitor).toHaveBeenCalled()
    expect(mic.stopRecording).not.toHaveBeenCalled()
    expect(statusPhase()).toBe('locked')
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('shows a timer that counts the quiet up after the player stops talking', async () => {
    const { advance, speak, quiet } = setupHandsFree()
    render(<VoiceInput inputMode="hands-free" counterpartName="Dana" />)
    await advance(400)

    await speak(600)
    expect(statusPhase()).toBe('hearing')
    expect(screen.getByTestId('hands-free-title')).toHaveTextContent('Hearing you')

    await quiet(1_500)
    expect(statusPhase()).toBe('pausing')
    expect(screen.getByTestId('hands-free-title')).toHaveTextContent('Still talking? Carry on.')
    expect(screen.getByTestId('hands-free-detail')).toHaveTextContent('Dana answers after 3 s of quiet.')
    const timer = screen.getByRole('timer', { name: /quiet time before your words are sent/i })
    expect(timer).toHaveTextContent('1.4 s / 3 s')

    await quiet(1_000)
    expect(screen.getByRole('timer')).toHaveTextContent('2.4 s / 3 s')
  })

  it('starts the count again when the player carries on talking', async () => {
    const onSubmit = vi.fn()
    const { mic, advance, speak, quiet } = setupHandsFree()
    render(<VoiceInput inputMode="hands-free" onSubmit={onSubmit} />)
    await advance(400)

    await speak(600)
    await quiet(2_500)
    expect(statusPhase()).toBe('pausing')

    // They were only thinking.
    await speak(500)
    expect(statusPhase()).toBe('hearing')

    // 2.5 s of quiet again: 5 s of quiet in all, and still not sent, because
    // no single stretch of it reached the wait.
    await quiet(2_500)
    expect(mic.stopRecording).not.toHaveBeenCalled()
    expect(screen.getByRole('timer')).toHaveTextContent('2.4 s / 3 s')

    await quiet(700)
    expect(mic.stopRecording).toHaveBeenCalledOnce()
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('sends what was said by itself when the wait runs out, with no review panel', async () => {
    const onSubmit = vi.fn()
    const onRawStt = vi.fn()
    const onRecordingStart = vi.fn()
    const { mic, advance, speak, quiet, deliverAudio } = setupHandsFree()
    vi.mocked(apiClient.uploadAudio).mockResolvedValue({
      ok: true,
      data: { transcript: 'I can do fourteen thousand.', status: 'ok', language: 'en', confidence: 0.8 },
    })
    render(
      <VoiceInput
        inputMode="hands-free"
        onSubmit={onSubmit}
        onRawStt={onRawStt}
        onRecordingStart={onRecordingStart}
        language="en"
        sessionId="sess-42"
      />,
    )
    await advance(400)
    await speak(800)
    await quiet(3_200)

    // The wait ran out: the recording is closed and the microphone shut.
    expect(mic.stopRecording).toHaveBeenCalledOnce()
    expect(statusPhase()).toBe('sending')
    expect(onSubmit).not.toHaveBeenCalled()

    const blob = await deliverAudio()

    expect(vi.mocked(apiClient.uploadAudio)).toHaveBeenCalledOnce()
    expect(vi.mocked(apiClient.uploadAudio)).toHaveBeenCalledWith(blob, 'en', 'sess-42')
    expect(onSubmit).toHaveBeenCalledOnce()
    expect(onSubmit).toHaveBeenCalledWith('I can do fourteen thousand.', { handsFree: true })
    expect(onRawStt).toHaveBeenCalledWith({
      rawTranscript: 'I can do fourteen thousand.',
      finalTranscript: 'I can do fourteen thousand.',
      language: 'en',
      confidence: 0.8,
    })
    // No box to check, nothing to press.
    expect(screen.queryByTestId('transcript-review-panel')).not.toBeInTheDocument()
    expect(screen.getByRole('textbox', { name: /your response/i })).toHaveValue('')
    // Their turn now: the microphone is locked until told otherwise.
    expect(statusPhase()).toBe('locked')
    expect(screen.getByTestId('hands-free-mic')).toBeDisabled()
    // Hands-free never takes the barge-in path.
    expect(onRecordingStart).not.toHaveBeenCalled()
  })

  it('sends once, and does not listen again until the reply has come and gone', async () => {
    const onSubmit = vi.fn()
    const { mic, advance, speak, quiet, deliverAudio } = setupHandsFree()
    vi.mocked(apiClient.uploadAudio).mockResolvedValue({ ok: true, data: { transcript: 'Hello there.', status: 'ok' } })
    const { rerender } = render(<VoiceInput inputMode="hands-free" onSubmit={onSubmit} />)
    await advance(400)
    await speak(800)
    await quiet(3_200)
    await deliverAudio()
    expect(onSubmit).toHaveBeenCalledOnce()

    // The conversation took the turn: the other person is thinking, then speaking.
    rerender(<VoiceInput inputMode="hands-free" onSubmit={onSubmit} counterpartBusy canSend={false} />)
    await speak(5_000)
    expect(mic.startRecording).toHaveBeenCalledOnce()
    expect(statusPhase()).toBe('locked')

    // They finished: the microphone opens again by itself.
    rerender(<VoiceInput inputMode="hands-free" onSubmit={onSubmit} counterpartBusy={false} canSend />)
    await quiet(400)
    expect(mic.startRecording).toHaveBeenCalledTimes(2)
    expect(statusPhase()).toBe('listening')
    expect(onSubmit).toHaveBeenCalledOnce()
  })

  it('says it did not catch that and listens again when no words were heard', async () => {
    const onSubmit = vi.fn()
    const { mic, advance, speak, quiet, deliverAudio } = setupHandsFree()
    vi.mocked(apiClient.uploadAudio).mockResolvedValue({ ok: true, data: { transcript: '  ', status: 'ok' } })
    render(<VoiceInput inputMode="hands-free" onSubmit={onSubmit} />)
    await advance(400)
    await speak(800)
    await quiet(3_200)
    await deliverAudio()
    await advance(200)

    expect(onSubmit).not.toHaveBeenCalled()
    expect(screen.getByTestId('hands-free-notice')).toHaveTextContent(/didn’t catch that/i)
    expect(statusPhase()).toBe('listening')
    expect(mic.startRecording).toHaveBeenCalledTimes(2)
  })

  it('does not send the marker the speech engine gives for silence', async () => {
    const onSubmit = vi.fn()
    const { advance, speak, quiet, deliverAudio } = setupHandsFree()
    vi.mocked(apiClient.uploadAudio).mockResolvedValue({ ok: true, data: { transcript: '[BLANK_AUDIO]', status: 'ok' } })
    render(<VoiceInput inputMode="hands-free" onSubmit={onSubmit} />)
    await advance(400)
    await speak(800)
    await quiet(3_200)
    await deliverAudio()
    await advance(200)

    expect(onSubmit).not.toHaveBeenCalled()
    expect(screen.getByTestId('hands-free-notice')).toHaveTextContent(/didn’t catch that/i)
  })

  it('says so and listens again when speech-to-text fails', async () => {
    const onSubmit = vi.fn()
    const { advance, speak, quiet, deliverAudio } = setupHandsFree()
    vi.mocked(apiClient.uploadAudio).mockResolvedValue({ ok: true, data: { transcript: null, status: 'error' } })
    render(<VoiceInput inputMode="hands-free" onSubmit={onSubmit} />)
    await advance(400)
    await speak(800)
    await quiet(3_200)
    await deliverAudio()
    await advance(200)

    expect(onSubmit).not.toHaveBeenCalled()
    expect(screen.getByText(/could not be transcribed/i)).toBeInTheDocument()
    expect(statusPhase()).toBe('listening')
    // Shown and not read out: the microphone is open again, and would hear it.
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('pauses listening when speech-to-text is not installed, and typing still works', async () => {
    const onSubmit = vi.fn()
    const { mic, advance, speak, quiet, deliverAudio } = setupHandsFree()
    vi.mocked(apiClient.uploadAudio).mockResolvedValue({ ok: true, data: { transcript: null, status: 'unavailable' } })
    render(<VoiceInput inputMode="hands-free" onSubmit={onSubmit} />)
    await advance(400)
    await speak(800)
    await quiet(3_200)
    await deliverAudio()
    await advance(1_000)

    expect(statusPhase()).toBe('paused')
    expect(screen.getByTestId('hands-free-notice')).toHaveTextContent(/speech-to-text is not installed/i)
    expect(mic.startRecording).toHaveBeenCalledOnce()

    const input = screen.getByRole('textbox', { name: /your response/i })
    fireEvent.change(input, { target: { value: 'typed instead' } })
    fireEvent.submit(input.closest('form')!)
    expect(onSubmit).toHaveBeenCalledWith('typed instead')
  })

  it('holds the words until the conversation can take a turn, then sends them once', async () => {
    const onSubmit = vi.fn()
    const { advance, speak, quiet, deliverAudio } = setupHandsFree()
    vi.mocked(apiClient.uploadAudio).mockResolvedValue({ ok: true, data: { transcript: 'One more thing.', status: 'ok' } })
    // The reply is on screen and has been spoken, but the turn is still being saved.
    const { rerender } = render(<VoiceInput inputMode="hands-free" onSubmit={onSubmit} canSend={false} />)
    await advance(400)
    await speak(800)
    await quiet(3_200)
    await deliverAudio()
    await advance(1_000)

    expect(onSubmit).not.toHaveBeenCalled()
    expect(statusPhase()).toBe('sending')

    rerender(<VoiceInput inputMode="hands-free" onSubmit={onSubmit} canSend />)
    await advance(100)

    expect(onSubmit).toHaveBeenCalledOnce()
    expect(onSubmit).toHaveBeenCalledWith('One more thing.', { handsFree: true })
    expect(statusPhase()).toBe('locked')
  })

  it('gives the words back in the reply box, unsent, when the turn they waited for fails', async () => {
    const onSubmit = vi.fn()
    const { mic, advance, speak, quiet, deliverAudio } = setupHandsFree()
    vi.mocked(apiClient.uploadAudio).mockResolvedValue({ ok: true, data: { transcript: 'One more thing.', status: 'ok' } })
    // The reply is on screen and has been spoken, but the turn is still being saved.
    const { rerender } = render(
      <VoiceInput inputMode="hands-free" onSubmit={onSubmit} canSend={false} turnFailures={0} />,
    )
    await advance(400)
    await speak(800)
    await quiet(3_200)
    await deliverAudio()
    await advance(1_000)
    expect(statusPhase()).toBe('sending')

    // The save fails. The conversation is idle again and would take a turn.
    rerender(<VoiceInput inputMode="hands-free" onSubmit={onSubmit} canSend turnFailures={1} />)
    await advance(100)

    expect(onSubmit).not.toHaveBeenCalled()
    const input = screen.getByRole('textbox', { name: /your response/i })
    expect(input).toHaveValue('One more thing.')
    expect(statusPhase()).toBe('paused')
    expect(screen.getByTestId('hands-free-notice')).toHaveTextContent(/your words were not sent/i)

    // Nothing listens while the words wait for the player.
    await speak(6_000)
    expect(mic.startRecording).toHaveBeenCalledOnce()
    expect(onSubmit).not.toHaveBeenCalled()

    // The player sends them, as typed words are sent, and listening picks up.
    fireEvent.submit(input.closest('form')!)
    expect(onSubmit).toHaveBeenCalledOnce()
    expect(onSubmit).toHaveBeenCalledWith('One more thing.')
    await quiet(400)
    expect(statusPhase()).toBe('listening')
    expect(screen.queryByTestId('hands-free-notice')).not.toBeInTheDocument()
    expect(mic.startRecording).toHaveBeenCalledTimes(2)
  })

  it('listens again when the player clears the words that were given back', async () => {
    const onSubmit = vi.fn()
    const { advance, speak, quiet, deliverAudio } = setupHandsFree()
    vi.mocked(apiClient.uploadAudio).mockResolvedValue({ ok: true, data: { transcript: 'One more thing.', status: 'ok' } })
    const { rerender } = render(<VoiceInput inputMode="hands-free" onSubmit={onSubmit} canSend={false} />)
    await advance(400)
    await speak(800)
    await quiet(3_200)
    await deliverAudio()
    rerender(<VoiceInput inputMode="hands-free" onSubmit={onSubmit} canSend turnFailures={1} />)
    await advance(100)
    expect(statusPhase()).toBe('paused')

    fireEvent.change(screen.getByRole('textbox', { name: /your response/i }), { target: { value: '' } })
    await advance(400)

    expect(statusPhase()).toBe('listening')
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('leaves listening paused after kept words when the player had paused it themselves', async () => {
    const onSubmit = vi.fn()
    const { advance, speak, quiet, deliverAudio } = setupHandsFree()
    vi.mocked(apiClient.uploadAudio).mockResolvedValue({ ok: true, data: { transcript: 'One more thing.', status: 'ok' } })
    const { rerender } = render(<VoiceInput inputMode="hands-free" onSubmit={onSubmit} canSend={false} />)
    await advance(400)
    await speak(800)
    await quiet(3_200)
    await deliverAudio()
    expect(statusPhase()).toBe('sending')
    // The player pauses listening while their words wait to be sent.
    fireEvent.click(screen.getByRole('button', { name: /pause listening/i }))
    await advance(100)

    rerender(<VoiceInput inputMode="hands-free" onSubmit={onSubmit} canSend turnFailures={1} />)
    await advance(100)
    const input = screen.getByRole('textbox', { name: /your response/i })
    expect(input).toHaveValue('One more thing.')

    fireEvent.submit(input.closest('form')!)
    await advance(1_000)

    expect(onSubmit).toHaveBeenCalledWith('One more thing.')
    expect(statusPhase()).toBe('paused')
  })

  it('puts the kept words after anything the player had typed meanwhile', async () => {
    const onSubmit = vi.fn()
    const { advance, speak, quiet, deliverAudio } = setupHandsFree()
    vi.mocked(apiClient.uploadAudio).mockResolvedValue({ ok: true, data: { transcript: 'One more thing.', status: 'ok' } })
    const { rerender } = render(<VoiceInput inputMode="hands-free" onSubmit={onSubmit} canSend={false} />)
    await advance(400)
    await speak(800)
    await quiet(3_200)
    await deliverAudio()
    const input = screen.getByRole('textbox', { name: /your response/i })
    fireEvent.change(input, { target: { value: 'Wait.' } })
    await advance(100)

    rerender(<VoiceInput inputMode="hands-free" onSubmit={onSubmit} canSend turnFailures={1} />)
    await advance(100)

    expect(onSubmit).not.toHaveBeenCalled()
    expect(input).toHaveValue('Wait. One more thing.')
  })

  it('takes back a typed message the conversation could not send, and waits for it', async () => {
    const onSubmit = vi.fn()
    const { mic, advance } = setupHandsFree()
    const { rerender } = render(<VoiceInput inputMode="hands-free" onSubmit={onSubmit} returnedText={null} />)
    await advance(400)
    expect(statusPhase()).toBe('listening')

    rerender(
      <VoiceInput inputMode="hands-free" onSubmit={onSubmit} returnedText={{ id: 1, text: ' My follow-up. ' }} />,
    )
    await advance(100)
    const input = screen.getByRole('textbox', { name: /your response/i })
    expect(input).toHaveValue('My follow-up.')
    // Text in the box holds the microphone off, as typing does.
    expect(statusPhase()).toBe('paused')
    expect(mic.cancelRecording).toHaveBeenCalled()
    expect(onSubmit).not.toHaveBeenCalled()

    fireEvent.submit(input.closest('form')!)
    await advance(400)
    expect(onSubmit).toHaveBeenCalledWith('My follow-up.')
    expect(statusPhase()).toBe('listening')

    // The same hand-back seen again adds nothing; a new one does.
    rerender(
      <VoiceInput inputMode="hands-free" onSubmit={onSubmit} returnedText={{ id: 1, text: ' My follow-up. ' }} />,
    )
    await advance(100)
    expect(input).toHaveValue('')
    rerender(<VoiceInput inputMode="hands-free" onSubmit={onSubmit} returnedText={null} />)
    rerender(<VoiceInput inputMode="hands-free" onSubmit={onSubmit} returnedText={{ id: 2, text: 'Again.' }} />)
    await advance(100)
    expect(input).toHaveValue('Again.')
  })

  it('puts a message that was handed back ahead of what has been typed since', async () => {
    const { advance } = setupHandsFree()
    const { rerender } = render(<VoiceInput inputMode="hands-free" />)
    await advance(400)
    const input = screen.getByRole('textbox', { name: /your response/i })
    fireEvent.change(input, { target: { value: 'And another thing.' } })

    rerender(<VoiceInput inputMode="hands-free" returnedText={{ id: 1, text: 'My follow-up.' }} />)
    await advance(100)

    expect(input).toHaveValue('My follow-up. And another thing.')
  })

  it('gives up on speech-to-text that never answers, says so, and listens again', async () => {
    const onSubmit = vi.fn()
    const { mic, advance, speak, quiet, deliverAudio } = setupHandsFree()
    vi.mocked(apiClient.uploadAudio).mockReturnValue(new Promise(() => {}))
    render(<VoiceInput inputMode="hands-free" onSubmit={onSubmit} />)
    await advance(400)
    await speak(800)
    await quiet(3_200)
    await deliverAudio()

    // The microphone is off while the words are worked out, however long.
    await quiet(89_000)
    expect(statusPhase()).toBe('sending')
    expect(mic.startRecording).toHaveBeenCalledOnce()

    await quiet(1_500)
    expect(onSubmit).not.toHaveBeenCalled()
    expect(screen.getByText(/could not be transcribed/i)).toBeInTheDocument()
    expect(statusPhase()).toBe('listening')
    expect(mic.startRecording).toHaveBeenCalledTimes(2)
  })

  it('stops waiting for a recording that never arrives, and listens again', async () => {
    const onSubmit = vi.fn()
    const { mic, advance, speak, quiet } = setupHandsFree()
    render(<VoiceInput inputMode="hands-free" onSubmit={onSubmit} />)
    await advance(400)
    await speak(800)
    await quiet(3_200)
    expect(mic.stopRecording).toHaveBeenCalledOnce()
    expect(statusPhase()).toBe('sending')

    // The recorder never hands its audio over.
    await quiet(10_500)

    expect(apiClient.uploadAudio).not.toHaveBeenCalled()
    expect(onSubmit).not.toHaveBeenCalled()
    expect(statusPhase()).toBe('listening')
    expect(screen.getByTestId('hands-free-notice')).toHaveTextContent(/didn’t catch that/i)
    expect(mic.startRecording).toHaveBeenCalledTimes(2)
  })

  it('says why the turn came round when the voice was given up on', async () => {
    const { advance } = setupHandsFree()
    const { rerender } = render(<VoiceInput inputMode="hands-free" counterpartBusy counterpartName="Dana" />)
    await advance(400)
    expect(statusPhase()).toBe('locked')

    rerender(
      <VoiceInput inputMode="hands-free" counterpartBusy={false} counterpartVoiceStopped counterpartName="Dana" />,
    )
    await advance(400)

    expect(statusPhase()).toBe('listening')
    expect(screen.getByTestId('hands-free-notice')).toHaveTextContent(/the voice stopped before the reply was finished/i)
  })

  it('pauses and resumes listening with Space', async () => {
    const { mic, advance } = setupHandsFree()
    render(<VoiceInput inputMode="hands-free" />)
    await advance(400)
    expect(statusPhase()).toBe('listening')
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur()

    fireEvent.keyDown(document, { code: 'Space' })
    await advance(100)
    expect(statusPhase()).toBe('paused')
    expect(mic.cancelRecording).toHaveBeenCalled()
    expect(screen.getByTestId('hands-free-mic')).toHaveTextContent(/resume listening/i)

    // Paused means paused: nothing opens the microphone again by itself.
    await advance(5_000)
    expect(mic.startRecording).toHaveBeenCalledOnce()

    fireEvent.keyDown(document, { code: 'Space' })
    await advance(100)
    expect(statusPhase()).toBe('listening')
    expect(mic.startRecording).toHaveBeenCalledTimes(2)
  })

  it('pauses and resumes listening from the microphone control', async () => {
    const { advance } = setupHandsFree()
    render(<VoiceInput inputMode="hands-free" />)
    await advance(400)

    fireEvent.click(screen.getByRole('button', { name: /pause listening/i }))
    await advance(100)
    expect(statusPhase()).toBe('paused')

    fireEvent.click(screen.getByRole('button', { name: /resume listening/i }))
    await advance(100)
    expect(statusPhase()).toBe('listening')
  })

  // A clicked button keeps the focus, and a focused button takes Space and
  // Enter for itself: the next Enter would press the microphone control
  // again and pause, when the screen says Enter sends.
  it('keeps its keys after the microphone control was clicked with the mouse', async () => {
    const onSubmit = vi.fn()
    const { mic, advance, speak, quiet, deliverAudio } = setupHandsFree()
    vi.mocked(apiClient.uploadAudio).mockResolvedValue({ ok: true, data: { transcript: 'Deal.', status: 'ok' } })
    render(<VoiceInput inputMode="hands-free" onSubmit={onSubmit} />)
    await advance(400)

    // Pause and resume with the mouse, as a click really goes: the button
    // takes the focus, and the click says a pointer made it.
    for (const name of [/pause listening/i, /resume listening/i]) {
      const control = screen.getByRole('button', { name })
      control.focus()
      fireEvent.click(control, { detail: 1 })
      await advance(100)
    }
    expect(statusPhase()).toBe('listening')
    expect(screen.getByTestId('hands-free-mic')).not.toHaveFocus()

    await speak(800)
    await quiet(600)
    fireEvent.keyDown(document.activeElement ?? document, { key: 'Enter', code: 'Enter' })
    await advance(50)
    expect(statusPhase()).not.toBe('paused')
    expect(mic.stopRecording).toHaveBeenCalledOnce()
    await deliverAudio()
    expect(onSubmit).toHaveBeenCalledWith('Deal.', { handsFree: true })
  })

  it('leaves the focus where a keyboard put it', async () => {
    const { advance } = setupHandsFree()
    render(<VoiceInput inputMode="hands-free" />)
    await advance(400)

    // Enter or Space on a focused button is a click with no pointer in it.
    const control = screen.getByRole('button', { name: /pause listening/i })
    control.focus()
    fireEvent.click(control, { detail: 0 })
    await advance(100)
    expect(statusPhase()).toBe('paused')
    expect(screen.getByTestId('hands-free-mic')).toHaveFocus()
  })

  it('leaves the focus in the text box when that is what was clicked', async () => {
    const { advance } = setupHandsFree()
    render(<VoiceInput inputMode="hands-free" />)
    await advance(400)

    const input = screen.getByRole('textbox', { name: /your response/i })
    input.focus()
    fireEvent.click(input, { detail: 1 })
    expect(input).toHaveFocus()
  })

  it('sends on Enter from the microphone control when a keyboard has it in focus', async () => {
    const onSubmit = vi.fn()
    const { mic, advance, speak, quiet, deliverAudio } = setupHandsFree()
    vi.mocked(apiClient.uploadAudio).mockResolvedValue({ ok: true, data: { transcript: 'Deal.', status: 'ok' } })
    render(<VoiceInput inputMode="hands-free" onSubmit={onSubmit} />)
    await advance(400)
    await speak(800)
    await quiet(600)

    const control = screen.getByTestId('hands-free-mic')
    control.focus()
    fireEvent.keyDown(control, { key: 'Enter', code: 'Enter' })
    await advance(50)
    expect(statusPhase()).not.toBe('paused')
    // Once, not twice: the page's own handler leaves a focused button alone.
    expect(mic.stopRecording).toHaveBeenCalledOnce()
    await deliverAudio()
    expect(onSubmit).toHaveBeenCalledWith('Deal.', { handsFree: true })
  })

  it('does not treat Space as a hotkey while the player is typing', async () => {
    const { advance } = setupHandsFree()
    render(<VoiceInput inputMode="hands-free" />)
    await advance(400)

    const input = screen.getByRole('textbox', { name: /your response/i })
    input.focus()
    fireEvent.keyDown(input, { code: 'Space' })
    await advance(100)

    expect(statusPhase()).toBe('listening')
  })

  it('sends at once with Enter, without waiting out the quiet', async () => {
    const onSubmit = vi.fn()
    const { mic, advance, speak, quiet, deliverAudio } = setupHandsFree()
    vi.mocked(apiClient.uploadAudio).mockResolvedValue({ ok: true, data: { transcript: 'Deal.', status: 'ok' } })
    render(<VoiceInput inputMode="hands-free" onSubmit={onSubmit} />)
    await advance(400)
    await speak(800)
    await quiet(600)
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur()

    fireEvent.keyDown(document, { key: 'Enter', code: 'Enter' })
    await advance(50)
    expect(mic.stopRecording).toHaveBeenCalledOnce()

    await deliverAudio()
    expect(onSubmit).toHaveBeenCalledWith('Deal.', { handsFree: true })
  })

  it('throws the utterance away with Esc and listens again', async () => {
    const onSubmit = vi.fn()
    const { mic, advance, speak, quiet } = setupHandsFree()
    render(<VoiceInput inputMode="hands-free" onSubmit={onSubmit} />)
    await advance(400)
    await speak(800)
    await quiet(600)
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur()

    fireEvent.keyDown(document, { key: 'Escape', code: 'Escape' })
    await advance(100)

    expect(mic.cancelRecording).toHaveBeenCalled()
    expect(mic.stopRecording).not.toHaveBeenCalled()
    expect(statusPhase()).toBe('listening')
    expect(mic.startRecording).toHaveBeenCalledTimes(2)

    await quiet(4_000)
    expect(vi.mocked(apiClient.uploadAudio)).not.toHaveBeenCalled()
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('offers Send now and Start over only once the player has spoken', async () => {
    const { mic, advance, speak } = setupHandsFree()
    render(<VoiceInput inputMode="hands-free" />)
    await advance(400)
    expect(screen.queryByTestId('hands-free-send-now')).not.toBeInTheDocument()
    expect(screen.queryByTestId('hands-free-start-over')).not.toBeInTheDocument()
    // Enter with nothing said does nothing.
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur()
    fireEvent.keyDown(document, { key: 'Enter', code: 'Enter' })
    await advance(100)
    expect(mic.stopRecording).not.toHaveBeenCalled()

    await speak(600)
    fireEvent.click(screen.getByTestId('hands-free-send-now'))
    await advance(50)
    expect(mic.stopRecording).toHaveBeenCalledOnce()
  })

  it('uses the wait chosen in Settings', async () => {
    localStorage.setItem(WAIT_PREF, '5000')
    const { mic, advance, speak, quiet } = setupHandsFree()
    render(<VoiceInput inputMode="hands-free" />)
    await advance(400)
    expect(screen.getByTestId('hands-free-detail')).toHaveTextContent(/after 5 s of quiet/)

    await speak(800)
    await quiet(4_500)
    expect(mic.stopRecording).not.toHaveBeenCalled()
    expect(screen.getByRole('timer')).toHaveTextContent('4.4 s / 5 s')

    await quiet(700)
    expect(mic.stopRecording).toHaveBeenCalledOnce()
  })

  it('lets a long answer run for two minutes, counts the end down, and sends it at a pause', async () => {
    const onSubmit = vi.fn()
    const { mic, advance, speak, quiet, deliverAudio } = setupHandsFree()
    vi.mocked(apiClient.uploadAudio).mockResolvedValue({ ok: true, data: { transcript: 'A very long story.', status: 'ok' } })
    render(<VoiceInput inputMode="hands-free" onSubmit={onSubmit} />)
    await advance(400)

    // Talking without a pause for a minute and a half.
    await speak(90_000)
    expect(screen.getByTestId('hands-free-detail')).toHaveTextContent('Take your time. Pauses are fine.')
    await speak(20_000)
    expect(screen.getByTestId('hands-free-detail')).toHaveTextContent('This turn has 11 s left.')
    await speak(13_000)
    expect(screen.getByTestId('hands-free-detail')).toHaveTextContent('This turn is at its limit.')
    expect(mic.stopRecording).not.toHaveBeenCalled()

    // Their first breath after that sends it.
    await quiet(500)
    expect(mic.stopRecording).toHaveBeenCalledOnce()
    await deliverAudio()
    expect(onSubmit).toHaveBeenCalledWith('A very long story.', { handsFree: true })
  })

  it('shows the words for checking first when the player asked for that', async () => {
    localStorage.setItem(REVIEW_PREF, 'true')
    const onSubmit = vi.fn()
    const { mic, advance, speak, quiet, deliverAudio } = setupHandsFree()
    vi.mocked(apiClient.uploadAudio).mockResolvedValue({ ok: true, data: { transcript: 'Fourteen thousand.', status: 'ok' } })
    render(<VoiceInput inputMode="hands-free" onSubmit={onSubmit} />)
    await advance(400)
    await speak(800)
    await quiet(3_200)
    await deliverAudio()

    expect(onSubmit).not.toHaveBeenCalled()
    expect(statusPhase()).toBe('reviewing')
    expect(screen.getByTestId('transcript-review-panel')).toBeInTheDocument()
    // The microphone stays shut while they read.
    await advance(3_000)
    expect(mic.startRecording).toHaveBeenCalledOnce()

    fireEvent.change(screen.getByRole('textbox', { name: /edit transcript/i }), {
      target: { value: 'Fifteen thousand.' },
    })
    fireEvent.click(screen.getByRole('button', { name: /submit transcript/i }))
    await advance(50)

    expect(onSubmit).toHaveBeenCalledOnce()
    expect(onSubmit).toHaveBeenCalledWith('Fifteen thousand.', { handsFree: true })
    expect(screen.queryByTestId('transcript-review-panel')).not.toBeInTheDocument()
    expect(statusPhase()).toBe('locked')
  })

  it('listens again when the checked words are thrown away', async () => {
    localStorage.setItem(REVIEW_PREF, 'true')
    const onSubmit = vi.fn()
    const { mic, advance, speak, quiet, deliverAudio } = setupHandsFree()
    vi.mocked(apiClient.uploadAudio).mockResolvedValue({ ok: true, data: { transcript: 'Fourteen thousand.', status: 'ok' } })
    render(<VoiceInput inputMode="hands-free" onSubmit={onSubmit} />)
    await advance(400)
    await speak(800)
    await quiet(3_200)
    await deliverAudio()

    fireEvent.click(screen.getByRole('button', { name: /cancel and discard transcript/i }))
    await advance(200)

    expect(onSubmit).not.toHaveBeenCalled()
    expect(statusPhase()).toBe('listening')
    expect(mic.startRecording).toHaveBeenCalledTimes(2)
  })

  it('pauses listening while the player types, and picks up again once it is sent', async () => {
    const onSubmit = vi.fn()
    const { mic, advance } = setupHandsFree()
    render(<VoiceInput inputMode="hands-free" onSubmit={onSubmit} />)
    await advance(400)
    expect(statusPhase()).toBe('listening')

    const input = screen.getByRole('textbox', { name: /your response/i })
    expect(input).toBeEnabled()
    fireEvent.change(input, { target: { value: 'typed' } })
    await advance(100)
    expect(statusPhase()).toBe('paused')
    expect(mic.cancelRecording).toHaveBeenCalled()

    fireEvent.submit(input.closest('form')!)
    await advance(400)
    expect(onSubmit).toHaveBeenCalledWith('typed')
    expect(statusPhase()).toBe('listening')
  })

  it('leaves a pause the player chose alone when they type', async () => {
    const { advance } = setupHandsFree()
    render(<VoiceInput inputMode="hands-free" onSubmit={vi.fn()} />)
    await advance(400)
    fireEvent.click(screen.getByRole('button', { name: /pause listening/i }))
    await advance(100)

    const input = screen.getByRole('textbox', { name: /your response/i })
    fireEvent.change(input, { target: { value: 'typed' } })
    fireEvent.submit(input.closest('form')!)
    await advance(1_000)

    expect(statusPhase()).toBe('paused')
  })

  it('throws the recording away and releases the microphone on switching to text only', async () => {
    const onSubmit = vi.fn()
    const { mic, advance, speak } = setupHandsFree()
    render(<VoiceInput inputMode="hands-free" onSubmit={onSubmit} />)
    await advance(400)
    await speak(600)

    fireEvent.click(screen.getByRole('button', { name: /switch to text-only/i }))
    await advance(5_000)

    expect(mic.cancelRecording).toHaveBeenCalled()
    expect(mic.stopRecording).not.toHaveBeenCalled()
    expect(mic.releaseStream).toHaveBeenCalledOnce()
    expect(screen.getByTestId('text-only-notice')).toBeInTheDocument()
    expect(screen.queryByTestId('hands-free-status')).not.toBeInTheDocument()
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('stops the loop when the composer goes away', async () => {
    const { mic, vad, advance, speak } = setupHandsFree()
    const { unmount } = render(<VoiceInput inputMode="hands-free" />)
    await advance(400)
    await speak(600)

    unmount()
    await advance(5_000)

    expect(mic.cancelRecording).toHaveBeenCalled()
    expect(vad.stopLevelMonitor).toHaveBeenCalled()
    expect(mic.stopRecording).not.toHaveBeenCalled()
    expect(mic.startRecording).toHaveBeenCalledOnce()
  })

  it('switches to push-to-talk mid-conversation without sending what was being said', async () => {
    const onSubmit = vi.fn()
    const { mic, vad, advance, speak } = setupHandsFree()
    render(<VoiceInput inputMode="hands-free" onSubmit={onSubmit} />)
    await advance(400)
    await speak(600)

    fireEvent.click(screen.getByRole('button', { name: /hands-free is on/i }))
    await advance(5_000)

    expect(vad.setMode).toHaveBeenLastCalledWith('ptt')
    expect(mic.cancelRecording).toHaveBeenCalled()
    expect(mic.stopRecording).not.toHaveBeenCalled()
    expect(screen.queryByTestId('hands-free-status')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: /push-to-talk is on/i })).toBeInTheDocument()
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('falls back to push-to-talk, and says so, when loudness cannot be measured', async () => {
    const { mic, vad, advance } = setupHandsFree({
      vad: { startLevelMonitor: vi.fn().mockReturnValue(false) },
    })
    render(<VoiceInput inputMode="hands-free" />)
    await advance(500)

    // What was recorded until then is thrown away, not sent.
    expect(mic.cancelRecording).toHaveBeenCalled()
    expect(mic.stopRecording).not.toHaveBeenCalled()
    expect(vad.setMode).toHaveBeenLastCalledWith('ptt')
    expect(screen.getByTestId('hands-free-unavailable')).toHaveTextContent(/uses push-to-talk/i)
    expect(screen.queryByTestId('hands-free-status')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: /push-to-talk is on/i })).toBeInTheDocument()
  })

  it('stands aside while the listening settings are open, and comes back after', async () => {
    const { mic, advance } = setupHandsFree()
    render(<VoiceInput inputMode="hands-free" />)
    await advance(400)
    expect(statusPhase()).toBe('listening')

    fireEvent.click(screen.getByRole('button', { name: /listening settings/i }))
    await advance(1_000)
    expect(screen.queryByTestId('hands-free-status')).not.toBeInTheDocument()
    expect(mic.cancelRecording).toHaveBeenCalled()
    expect(screen.getByTestId('hands-free-wait-inline')).toHaveValue('3000')

    // The wait is changed here too, and kept.
    fireEvent.change(screen.getByTestId('hands-free-wait-inline'), { target: { value: '4000' } })
    expect(localStorage.getItem(WAIT_PREF)).toBe('4000')

    fireEvent.click(screen.getByRole('button', { name: /listening settings/i }))
    await advance(400)
    expect(statusPhase()).toBe('listening')
    expect(screen.getByTestId('hands-free-detail')).toHaveTextContent(/after 4 s of quiet/)
  })

  it('announces the other person’s turn, and nothing while the microphone is open', async () => {
    const { advance, speak, quiet } = setupHandsFree()
    const { rerender } = render(<VoiceInput inputMode="hands-free" counterpartBusy counterpartName="Dana" />)
    await advance(500)
    const live = screen.getByTestId('hands-free-announce')
    expect(live).toHaveAttribute('aria-live', 'polite')
    expect(live).toHaveTextContent('Dana’s turn. Your microphone is off, and opens by itself when they finish.')

    // The microphone opens: a line read out now would be recorded as the
    // player's own words, so there is none. The screen still says whose turn it is.
    rerender(<VoiceInput inputMode="hands-free" counterpartBusy={false} counterpartName="Dana" />)
    await advance(400)
    expect(statusPhase()).toBe('listening')
    expect(live).toBeEmptyDOMElement()
    expect(screen.getByTestId('hands-free-title')).toHaveTextContent('Your turn')

    // Nor while the player speaks, nor while the quiet is counted.
    await speak(600)
    expect(live).toBeEmptyDOMElement()
    await quiet(1_000)
    expect(live).toBeEmptyDOMElement()
  })
})

describe('VoiceInput — hands-free before the microphone is on', () => {
  it('asks for the one tap that switches the microphone on', () => {
    const requestPermission = vi.fn()
    vi.mocked(useMicCapture).mockReturnValue(makeMicState({ permission: 'idle', requestPermission }))
    render(<VoiceInput inputMode="hands-free" />)

    expect(screen.getByTestId('hands-free-enable')).toHaveTextContent(/turn on your mic to talk hands-free/i)
    expect(screen.queryByTestId('hands-free-status')).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /enable microphone/i }))
    expect(requestPermission).toHaveBeenCalledOnce()
  })

  it('does not ask for the microphone by itself when it has not been allowed before', async () => {
    const requestPermission = vi.fn()
    vi.mocked(useMicCapture).mockReturnValue(makeMicState({ permission: 'idle', requestPermission }))
    render(<VoiceInput inputMode="hands-free" />)
    await act(async () => {})

    expect(requestPermission).not.toHaveBeenCalled()
  })

  it('switches the microphone on by itself when it was allowed before', async () => {
    const original = Object.getOwnPropertyDescriptor(navigator, 'permissions')
    Object.defineProperty(navigator, 'permissions', {
      configurable: true,
      value: { query: vi.fn().mockResolvedValue({ state: 'granted' }) },
    })
    try {
      const requestPermission = vi.fn()
      vi.mocked(useMicCapture).mockReturnValue(makeMicState({ permission: 'idle', requestPermission }))
      render(<VoiceInput inputMode="hands-free" />)
      await act(async () => {})

      expect(requestPermission).toHaveBeenCalledOnce()
    } finally {
      if (original) Object.defineProperty(navigator, 'permissions', original)
      else delete (navigator as { permissions?: unknown }).permissions
    }
  })

  it('never asks for the microphone by itself in push-to-talk', async () => {
    const original = Object.getOwnPropertyDescriptor(navigator, 'permissions')
    Object.defineProperty(navigator, 'permissions', {
      configurable: true,
      value: { query: vi.fn().mockResolvedValue({ state: 'granted' }) },
    })
    try {
      const requestPermission = vi.fn()
      vi.mocked(useMicCapture).mockReturnValue(makeMicState({ permission: 'idle', requestPermission }))
      render(<VoiceInput inputMode="push-to-talk" />)
      await act(async () => {})

      expect(requestPermission).not.toHaveBeenCalled()
    } finally {
      if (original) Object.defineProperty(navigator, 'permissions', original)
      else delete (navigator as { permissions?: unknown }).permissions
    }
  })

  it('shows no push-to-talk record button in hands-free', () => {
    const track = { enabled: true, readyState: 'live' }
    const stream = { getAudioTracks: () => [track], getTracks: () => [track] } as unknown as MediaStream
    vi.mocked(useMicCapture).mockReturnValue(makeMicState({ stream }))
    vi.mocked(useVad).mockReturnValue(
      makeVadState({ settings: { mode: 'hands-free', threshold: 0.05, silenceDurationMs: 1500, calibratedAt: null } }),
    )
    render(<VoiceInput inputMode="hands-free" />)

    expect(screen.getByTestId('hands-free-status')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /hold to record|record/i })).not.toBeInTheDocument()
    expect(screen.queryByText(/max 60s/i)).not.toBeInTheDocument()
  })
})

describe('VoiceInput — disabled prop', () => {
  it('does not call startRecording on Space keydown when disabled', () => {
    const startRecording = vi.fn()
    vi.mocked(useMicCapture).mockReturnValue(makeMicState({ startRecording }))

    render(<VoiceInput disabled />)
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur()

    fireEvent.keyDown(document, { code: 'Space' })

    expect(startRecording).not.toHaveBeenCalled()
  })

  it('does not call stopRecording on Space keyup when disabled and not recording', () => {
    const stopRecording = vi.fn()
    vi.mocked(useMicCapture).mockReturnValue(makeMicState({ stopRecording, isRecording: false }))

    render(<VoiceInput disabled />)
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur()

    fireEvent.keyUp(document, { code: 'Space' })

    expect(stopRecording).not.toHaveBeenCalled()
  })

  it('calls stopRecording on Space keyup when disabled but recording is in progress', () => {
    const stopRecording = vi.fn()
    vi.mocked(useMicCapture).mockReturnValue(makeMicState({ stopRecording, isRecording: true }))

    render(<VoiceInput disabled />)
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur()

    fireEvent.keyUp(document, { code: 'Space' })

    expect(stopRecording).toHaveBeenCalledOnce()
  })
})

describe('VoiceInput — inputMode prop (mode selection)', () => {
  it('renders text-only notice and no mic button when inputMode is text-only', () => {
    render(<VoiceInput inputMode="text-only" />)

    expect(screen.getByTestId('text-only-notice')).toBeInTheDocument()
    expect(screen.getByTestId('text-only-notice')).toHaveTextContent(/voice input disabled/i)
    expect(screen.queryByRole('button', { name: /record|mic/i })).not.toBeInTheDocument()
  })

  it('still accepts text submission in text-only mode', () => {
    const onSubmit = vi.fn()
    render(<VoiceInput inputMode="text-only" onSubmit={onSubmit} />)

    const input = screen.getByRole('textbox', { name: /your response/i })
    fireEvent.change(input, { target: { value: 'typed response' } })
    fireEvent.submit(input.closest('form')!)

    expect(onSubmit).toHaveBeenCalledWith('typed response')
  })

  it('renders mic button when inputMode is push-to-talk', () => {
    render(<VoiceInput inputMode="push-to-talk" />)

    expect(screen.queryByTestId('text-only-notice')).not.toBeInTheDocument()
    // MicButton renders as a button; any button that is not text-only notice
    // confirms mic controls are present
    expect(screen.getByRole('textbox', { name: /your response/i })).toBeInTheDocument()
  })

  it('initialises VAD mode to ptt when inputMode is push-to-talk', () => {
    const setMode = vi.fn()
    vi.mocked(useVad).mockReturnValue(makeVadState({ setMode }))

    render(<VoiceInput inputMode="push-to-talk" />)

    expect(setMode).toHaveBeenCalledWith('ptt')
  })

  it('initialises VAD mode to hands-free when inputMode is hands-free', () => {
    const setMode = vi.fn()
    vi.mocked(useVad).mockReturnValue(makeVadState({ setMode }))

    render(<VoiceInput inputMode="hands-free" />)

    expect(setMode).toHaveBeenCalledWith('hands-free')
  })

  it('does not call setMode when inputMode is text-only', () => {
    const setMode = vi.fn()
    vi.mocked(useVad).mockReturnValue(makeVadState({ setMode }))

    render(<VoiceInput inputMode="text-only" />)

    expect(setMode).not.toHaveBeenCalled()
  })

  it('does not call setMode again on re-render', () => {
    const setMode = vi.fn()
    vi.mocked(useVad).mockReturnValue(makeVadState({ setMode }))

    const { rerender } = render(<VoiceInput inputMode="push-to-talk" />)
    rerender(<VoiceInput inputMode="push-to-talk" />)

    // setMode initialises once on mount, not on every re-render
    expect(setMode).toHaveBeenCalledTimes(1)
  })
})

describe('VoiceInput — text-only fallback (voice-to-text switch)', () => {
  it('shows a Switch to text-only button when mic is granted and not in text-only mode', () => {
    vi.mocked(useMicCapture).mockReturnValue(makeMicState({ permission: 'granted' }))
    render(<VoiceInput inputMode="push-to-talk" />)

    expect(screen.getByRole('button', { name: /switch to text-only/i })).toBeInTheDocument()
  })

  it('switching to text-only shows the text-only notice and hides the mic button area', () => {
    vi.mocked(useMicCapture).mockReturnValue(makeMicState({ permission: 'granted' }))
    render(<VoiceInput inputMode="push-to-talk" />)

    fireEvent.click(screen.getByRole('button', { name: /switch to text-only/i }))

    expect(screen.getByTestId('text-only-notice')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /switch to text-only/i })).not.toBeInTheDocument()
  })

  it('throws away any in-progress recording when switching to text-only', () => {
    // Stopping it would hand the audio over to be transcribed and sent, after
    // the player said they are done with voice for this session.
    const stopRecording = vi.fn()
    const cancelRecording = vi.fn()
    vi.mocked(useMicCapture).mockReturnValue(
      makeMicState({ permission: 'granted', isRecording: true, stopRecording, cancelRecording }),
    )
    render(<VoiceInput inputMode="push-to-talk" />)

    fireEvent.click(screen.getByRole('button', { name: /switch to text-only/i }))

    expect(cancelRecording).toHaveBeenCalledOnce()
    expect(stopRecording).not.toHaveBeenCalled()
  })

  it('releases the microphone stream when switching to text-only', () => {
    const releaseStream = vi.fn()
    vi.mocked(useMicCapture).mockReturnValue(
      makeMicState({ permission: 'granted', releaseStream }),
    )
    render(<VoiceInput inputMode="push-to-talk" />)

    fireEvent.click(screen.getByRole('button', { name: /switch to text-only/i }))

    // The mic must be released so the browser/OS recording indicator turns off.
    expect(releaseStream).toHaveBeenCalledOnce()
  })

  it('text input is still functional after switching to text-only', () => {
    const onSubmit = vi.fn()
    vi.mocked(useMicCapture).mockReturnValue(makeMicState({ permission: 'granted' }))
    render(<VoiceInput inputMode="push-to-talk" onSubmit={onSubmit} />)

    fireEvent.click(screen.getByRole('button', { name: /switch to text-only/i }))

    const input = screen.getByRole('textbox', { name: /your response/i })
    fireEvent.change(input, { target: { value: 'fallback text' } })
    fireEvent.submit(input.closest('form')!)

    expect(onSubmit).toHaveBeenCalledWith('fallback text')
  })

  it('does not start recording via the Space hotkey after switching to text-only', () => {
    const startRecording = vi.fn()
    vi.mocked(useMicCapture).mockReturnValue(
      makeMicState({ permission: 'granted', startRecording }),
    )
    render(<VoiceInput inputMode="push-to-talk" />)

    fireEvent.click(screen.getByRole('button', { name: /switch to text-only/i }))
    // Blur the newly focused text input so the hotkey focus guard doesn't mask the switch guard.
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur()

    fireEvent.keyDown(document, { code: 'Space' })

    expect(startRecording).not.toHaveBeenCalled()
  })
})

// ── Steam achievement call sites (issue #494) ─────────────────────────────────
//
// VoiceInput owns the unlocks for the microphone pipeline: a spoken turn, the
// hands-free variant, an edited transcript, and a typed turn. The real hook runs
// here (no mock), with the Tauri bridge stubbed, so these assert the names that
// actually reach `steam_unlock_achievement`.

describe('VoiceInput — Steam achievement call sites', () => {
  /** Achievement names passed to `steam_unlock_achievement`, in order. */
  function unlockedNames(invoke: ReturnType<typeof vi.fn>): string[] {
    return invoke.mock.calls
      .filter(([cmd]) => cmd === 'steam_unlock_achievement')
      .map(([, args]) => (args as { name: string }).name)
  }

  function stubSteam() {
    const invoke = vi.fn((cmd: string) =>
      cmd === 'steam_unlocked_achievements'
        ? Promise.resolve([])
        : Promise.resolve(true),
    )
    ;(window as { __TAURI__?: unknown }).__TAURI__ = { core: { invoke } }
    return invoke
  }

  /** Records a push-to-talk line and lets speech-to-text answer. */
  async function speak(transcript: string, props: { disabled?: boolean } = {}) {
    let capturedOnAudioReady: ((blob: Blob) => void) | undefined
    vi.mocked(useMicCapture).mockImplementation((cb) => {
      capturedOnAudioReady = cb
      return makeMicState()
    })
    vi.mocked(apiClient.uploadAudio).mockResolvedValueOnce({
      ok: true,
      data: { transcript, status: 'ok' },
    })
    const view = render(<VoiceInput onSubmit={vi.fn()} {...props} />)
    await act(async () => {
      capturedOnAudioReady?.(new Blob(['audio'], { type: 'audio/webm' }))
    })
    return view
  }

  function count(invoke: ReturnType<typeof vi.fn>, name: string) {
    return unlockedNames(invoke).filter((n) => n === name).length
  }

  function voiceTurnsCounted(invoke: ReturnType<typeof vi.fn>) {
    return invoke.mock.calls.filter(
      ([cmd, args]) =>
        cmd === 'steam_increment_stat' && (args as { name: string }).name === 'STAT_VOICE_TURNS',
    ).length
  }

  beforeEach(() => {
    // VoiceInput reads the voice preferences from localStorage, which
    // setupTests backs with one in-memory store for the whole file.
    localStorage.clear()
  })

  afterEach(() => {
    vi.useRealTimers()
    localStorage.clear()
    delete (window as { __TAURI__?: unknown }).__TAURI__
  })

  it('counts a push-to-talk line once, when it is sent without a review', async () => {
    const invoke = stubSteam()
    await speak('  hello world  ')

    // The padding some speech engines add is not an edit, nobody typed, and
    // push-to-talk is not hands-free.
    expect(unlockedNames(invoke)).toEqual(['ACH_VOICE_TURN'])
    expect(voiceTurnsCounted(invoke)).toBe(1)
  })

  it('counts a reviewed line when the player confirms it, not before', async () => {
    localStorage.setItem('convsim.voice.reviewBeforeSend', 'true')
    const invoke = stubSteam()
    await speak('  hello world  ')
    expect(unlockedNames(invoke)).toEqual([])

    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: /submit transcript/i }))
    })

    expect(unlockedNames(invoke)).toEqual(['ACH_VOICE_TURN'])
    expect(voiceTurnsCounted(invoke)).toBe(1)
  })

  it('unlocks the edited-transcript achievement when the text really changed', async () => {
    localStorage.setItem('convsim.voice.reviewBeforeSend', 'true')
    const invoke = stubSteam()
    await speak('hello world')

    const textarea = screen.getByRole('textbox', { name: /edit transcript/i })
    fireEvent.change(textarea, { target: { value: 'hello there' } })
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: /submit transcript/i }))
    })

    expect(unlockedNames(invoke)).toContain('ACH_TRANSCRIPT_EDITED')
  })

  it('credits a spoken line left in the text box as spoken, and only once sent', async () => {
    const invoke = stubSteam()
    const { rerender } = await speak('hello world', { disabled: true })
    expect(unlockedNames(invoke)).toEqual([])

    rerender(<VoiceInput onSubmit={vi.fn()} />)
    const input = screen.getByRole('textbox', { name: /your response/i })
    expect(input).toHaveValue('hello world')
    await act(async () => {
      fireEvent.submit(input.closest('form')!)
    })

    expect(unlockedNames(invoke)).toEqual(['ACH_VOICE_TURN'])
    expect(voiceTurnsCounted(invoke)).toBe(1)
  })

  it('unlocks hands-free, and the spoken turn, for a line the loop sends', async () => {
    vi.useFakeTimers()
    const invoke = stubSteam()
    const { advance, speak: talk, quiet, deliverAudio } = setupHandsFree()
    vi.mocked(apiClient.uploadAudio).mockResolvedValue({
      ok: true,
      data: { transcript: 'I can do fourteen thousand.', status: 'ok' },
    })
    render(<VoiceInput inputMode="hands-free" onSubmit={vi.fn()} />)
    await advance(400)
    await talk(800)
    expect(unlockedNames(invoke)).toEqual([])
    await quiet(3_200)
    await deliverAudio()

    expect(count(invoke, 'ACH_HANDS_FREE')).toBe(1)
    expect(count(invoke, 'ACH_VOICE_TURN')).toBe(1)
    expect(voiceTurnsCounted(invoke)).toBe(1)
    expect(unlockedNames(invoke)).not.toContain('ACH_TRANSCRIPT_EDITED')
    expect(unlockedNames(invoke)).not.toContain('ACH_TEXT_TURN')
  })

  it('grants nothing for hands-free words that a failed turn handed back unsent', async () => {
    vi.useFakeTimers()
    const invoke = stubSteam()
    const { advance, speak: talk, quiet, deliverAudio } = setupHandsFree()
    vi.mocked(apiClient.uploadAudio).mockResolvedValue({
      ok: true,
      data: { transcript: 'One more thing.', status: 'ok' },
    })
    const props = { inputMode: 'hands-free' as const, onSubmit: vi.fn() }
    const { rerender } = render(<VoiceInput {...props} canSend={false} turnFailures={0} />)
    await advance(400)
    await talk(800)
    await quiet(3_200)
    await deliverAudio()
    rerender(<VoiceInput {...props} canSend turnFailures={1} />)
    await advance(100)

    expect(screen.getByRole('textbox', { name: /your response/i })).toHaveValue('One more thing.')
    expect(unlockedNames(invoke)).toEqual([])
  })

  it('unlocks the typed-turn achievement from the text input', async () => {
    const invoke = stubSteam()
    render(<VoiceInput onSubmit={vi.fn()} inputMode="text-only" />)

    const input = screen.getByRole('textbox', { name: /your response/i })
    fireEvent.change(input, { target: { value: 'typed answer' } })
    await act(async () => {
      fireEvent.submit(input.closest('form')!)
    })

    expect(unlockedNames(invoke)).toEqual(['ACH_TEXT_TURN'])
    expect(voiceTurnsCounted(invoke)).toBe(0)
  })
})

// What the conversation needs from the reply box to keep a player's words
// through a turn that fails, is stopped, or is left (issues #541, #540).
describe('VoiceInput — words the conversation is keeping', () => {
  const box = () => screen.getByRole('textbox', { name: /your response/i })

  it('lets go of a handed-back message the conversation sent again by itself', () => {
    const { rerender } = render(<VoiceInput inputMode="text-only" returnedText={{ id: 1, text: 'My answer.' }} />)
    expect(box()).toHaveValue('My answer.')

    rerender(
      <VoiceInput
        inputMode="text-only"
        returnedText={{ id: 1, text: 'My answer.' }}
        withdrawnText={{ id: 1, text: 'My answer.' }}
      />,
    )

    // It is on its way; left in the box it would be there to send twice.
    expect(box()).toHaveValue('')
  })

  it('keeps what was typed after the message, and leaves a rewritten box alone', () => {
    const { rerender } = render(<VoiceInput inputMode="text-only" returnedText={{ id: 1, text: 'My answer.' }} />)
    fireEvent.change(box(), { target: { value: 'My answer. And one more thing.' } })
    rerender(<VoiceInput inputMode="text-only" withdrawnText={{ id: 1, text: 'My answer.' }} />)
    expect(box()).toHaveValue('And one more thing.')

    fireEvent.change(box(), { target: { value: 'Something else entirely.' } })
    rerender(<VoiceInput inputMode="text-only" withdrawnText={{ id: 2, text: 'My answer.' }} />)
    expect(box()).toHaveValue('Something else entirely.')
  })

  it('acts on each withdrawal once', () => {
    const withdrawn = { id: 1, text: 'My answer.' }
    const { rerender } = render(<VoiceInput inputMode="text-only" withdrawnText={withdrawn} />)
    // The same words typed afresh afterwards are a new message, and stay.
    fireEvent.change(box(), { target: { value: 'My answer.' } })
    rerender(<VoiceInput inputMode="text-only" withdrawnText={{ ...withdrawn }} />)
    expect(box()).toHaveValue('My answer.')
  })

  it('says what is in the box each time it changes, and not before it has', () => {
    const onBoxText = vi.fn()
    const { rerender } = render(<VoiceInput inputMode="text-only" onBoxText={onBoxText} />)
    expect(onBoxText).not.toHaveBeenCalled()

    fireEvent.change(box(), { target: { value: 'Half a thought' } })
    expect(onBoxText).toHaveBeenLastCalledWith('Half a thought')

    // Words handed back are in the box too.
    rerender(
      <VoiceInput inputMode="text-only" onBoxText={onBoxText} returnedText={{ id: 1, text: 'My answer.' }} />,
    )
    expect(onBoxText).toHaveBeenLastCalledWith('My answer. Half a thought')

    // Sent: the box is empty, and says so.
    fireEvent.submit(box().closest('form')!)
    expect(onBoxText).toHaveBeenLastCalledWith('')
    expect(onBoxText).toHaveBeenCalledTimes(3)
  })

  it('says when a transcript is being checked, and when it no longer is', async () => {
    localStorage.setItem(REVIEW_PREF, 'true')
    const onReviewChange = vi.fn()
    const { deliver } = captureAudioReady()
    vi.mocked(apiClient.uploadAudio).mockResolvedValueOnce({ ok: true, data: { transcript: 'hello world', status: 'ok' } })
    render(<VoiceInput onReviewChange={onReviewChange} />)
    expect(onReviewChange).toHaveBeenLastCalledWith(false)

    await deliver()
    expect(screen.getByTestId('transcript-review-panel')).toBeInTheDocument()
    expect(onReviewChange).toHaveBeenLastCalledWith(true)

    // Escape in the transcript throws it away.
    fireEvent.keyDown(screen.getByRole('textbox', { name: /edit transcript/i }), { key: 'Escape' })
    expect(screen.queryByTestId('transcript-review-panel')).not.toBeInTheDocument()
    expect(onReviewChange).toHaveBeenLastCalledWith(false)
  })

  it('says the review is over when the reply box goes away with it open', async () => {
    localStorage.setItem(REVIEW_PREF, 'true')
    const onReviewChange = vi.fn()
    const { deliver } = captureAudioReady()
    vi.mocked(apiClient.uploadAudio).mockResolvedValueOnce({ ok: true, data: { transcript: 'hello world', status: 'ok' } })
    const { unmount } = render(<VoiceInput onReviewChange={onReviewChange} />)
    await deliver()
    expect(onReviewChange).toHaveBeenLastCalledWith(true)

    unmount()
    expect(onReviewChange).toHaveBeenLastCalledWith(false)
  })
})
