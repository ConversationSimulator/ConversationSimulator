// SPDX-License-Identifier: Apache-2.0
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { act, render, screen, fireEvent, waitFor } from '@testing-library/react'

vi.mock('../api/client', () => ({ apiClient: { uploadAudio: vi.fn() } }))

import { apiClient } from '../api/client'
import MicrophoneTest from '../components/MicrophoneTest'

const mockUpload = vi.mocked(apiClient.uploadAudio)
const stopTrack = vi.fn()
const getUserMedia = vi.fn()

class MockMediaRecorder {
  state: 'inactive' | 'recording' = 'inactive'
  mimeType = 'audio/webm'
  ondataavailable: ((event: { data: Blob }) => void) | null = null
  onstop: (() => void) | null = null
  start() {
    this.state = 'recording'
  }
  stop() {
    this.state = 'inactive'
    this.ondataavailable?.({ data: new Blob(['chunk'], { type: this.mimeType }) })
    this.onstop?.()
  }
  static isTypeSupported() {
    return true
  }
}

function heard(transcript: string | null, status: 'ok' | 'unavailable' | 'error' = 'ok') {
  return {
    ok: true as const,
    data: { transcript, status, language: 'en', confidence: null, duration_ms: null, processing_ms: null },
  }
}

function named(name: string): Error {
  const err = new Error(name)
  err.name = name
  return err
}

const button = () => screen.getByRole('button')
const result = () => screen.getByTestId('microphone-test-result')

async function record() {
  fireEvent.click(button())
  await waitFor(() => expect(button()).toHaveTextContent(/stop and check/i))
  fireEvent.click(button())
}

beforeEach(() => {
  vi.clearAllMocks()
  getUserMedia.mockReset().mockResolvedValue({ getTracks: () => [{ stop: stopTrack }] })
  vi.stubGlobal('MediaRecorder', MockMediaRecorder)
  vi.stubGlobal('navigator', { ...navigator, mediaDevices: { getUserMedia } })
})

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('MicrophoneTest', () => {
  it('opens no microphone until it is asked to', () => {
    render(<MicrophoneTest />)
    expect(getUserMedia).not.toHaveBeenCalled()
  })

  it('shows the words it heard and lets the microphone go', async () => {
    mockUpload.mockResolvedValue(heard(' Hello there. '))
    render(<MicrophoneTest />)
    await record()
    await waitFor(() => expect(result()).toHaveTextContent('Heard: “Hello there.”'))
    expect(stopTrack).toHaveBeenCalled()
  })

  it('can be run again', async () => {
    mockUpload.mockResolvedValueOnce(heard('One.')).mockResolvedValueOnce(heard('Two.'))
    render(<MicrophoneTest />)
    await record()
    await waitFor(() => expect(result()).toHaveTextContent('One.'))
    await record()
    await waitFor(() => expect(result()).toHaveTextContent('Two.'))
    expect(getUserMedia).toHaveBeenCalledTimes(2)
  })

  it('ends by itself after ten seconds', async () => {
    vi.useFakeTimers()
    mockUpload.mockResolvedValue(heard('Hello.'))
    render(<MicrophoneTest />)
    fireEvent.click(button())
    // The recording starts once the microphone has opened.
    await act(async () => { await vi.advanceTimersByTimeAsync(0) })
    await act(async () => { await vi.advanceTimersByTimeAsync(9_000) })
    expect(mockUpload).not.toHaveBeenCalled()
    await act(async () => { await vi.advanceTimersByTimeAsync(1_500) })
    expect(result()).toHaveTextContent('Hello.')
  })

  it.each([
    ['no words', heard('[BLANK_AUDIO]'), /no words were heard/i],
    ['an engine that failed', heard(null, 'error'), /could not be turned into words/i],
    ['a request that failed', { ok: false as const, error: { kind: 'network' as const, message: 'down' } }, /could not be turned into words/i],
  ])('says so for %s', async (_what, answer, text) => {
    mockUpload.mockResolvedValue(answer)
    render(<MicrophoneTest />)
    await record()
    await waitFor(() => expect(result()).toHaveTextContent(text))
  })

  it.each([
    ['blocked', 'NotAllowedError', /microphone is blocked/i],
    ['missing', 'NotFoundError', /no microphone could be opened/i],
  ])('says so when the microphone is %s, and can be tried again', async (_what, name, text) => {
    getUserMedia.mockRejectedValueOnce(named(name))
    mockUpload.mockResolvedValue(heard('Better now.'))
    render(<MicrophoneTest />)
    fireEvent.click(button())
    await waitFor(() => expect(result()).toHaveTextContent(text))
    await record()
    await waitFor(() => expect(result()).toHaveTextContent('Better now.'))
  })

  it('closes the microphone and sends nothing when the screen goes away', async () => {
    const { unmount } = render(<MicrophoneTest />)
    fireEvent.click(button())
    await waitFor(() => expect(button()).toHaveTextContent(/stop and check/i))
    unmount()
    expect(stopTrack).toHaveBeenCalled()
    expect(mockUpload).not.toHaveBeenCalled()
  })
})
