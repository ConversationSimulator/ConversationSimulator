// SPDX-License-Identifier: Apache-2.0
//
// The reply box and a microphone that goes away: unplugged, or taken back by
// the system. The real recording hook and the real loop, on a recorder and a
// track that behave as Chromium's do (checked in one): a recorder whose track
// ends stops by itself and hands over what it has, and one started on an
// ended track throws.
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, fireEvent, act } from '@testing-library/react'

vi.mock('../api/client', () => ({
  apiClient: {
    uploadAudio: vi.fn(),
    vadHealth: vi.fn().mockResolvedValue({
      ok: true,
      data: { status: 'unavailable', worker_id: 'fake', worker_name: 'Fake VAD', checked_at: '' },
    }),
    vadCalibrate: vi.fn(),
  },
}))
vi.mock('../hooks/useVad', () => ({ useVad: vi.fn() }))

import { useVad, type UseVadReturn } from '../hooks/useVad'
import { apiClient } from '../api/client'
import VoiceInput from '../components/VoiceInput'

const LOUD = 0.2
const QUIET = 0

class FakeTrack extends EventTarget {
  enabled = true
  readyState: 'live' | 'ended' = 'live'
  stop = vi.fn(() => {
    // Stopping it ourselves ends it without an event, as browsers do.
    this.readyState = 'ended'
  })
}

type FakeStream = MediaStream & { track: FakeTrack }

class FakeRecorder {
  static all: FakeRecorder[] = []
  static isTypeSupported() {
    return true
  }
  static get last() {
    return FakeRecorder.all[FakeRecorder.all.length - 1]
  }
  state: 'inactive' | 'recording' = 'inactive'
  mimeType = 'audio/webm'
  ondataavailable: ((e: { data: Blob }) => void) | null = null
  onstop: (() => void) | null = null
  constructor(public stream: FakeStream) {
    FakeRecorder.all.push(this)
  }
  start() {
    if (this.stream.track.readyState === 'ended') {
      throw new DOMException("Failed to execute 'start' on 'MediaRecorder'", 'NotSupportedError')
    }
    this.state = 'recording'
  }
  stop() {
    this.state = 'inactive'
    this.ondataavailable?.({ data: new Blob(['chunk'], { type: this.mimeType }) })
    this.onstop?.()
  }
}

let level = QUIET
let streams: FakeStream[]
let getUserMedia: ReturnType<typeof vi.fn>
let mediaDevices: EventTarget & { getUserMedia?: unknown }
/** Whether there is a microphone in the computer. */
let pluggedIn = true
const pageErrors: string[] = []
const onPageError = (e: ErrorEvent) => {
  pageErrors.push(String(e.error ?? e.message))
  e.preventDefault()
}

function makeVad(): UseVadReturn {
  return {
    settings: {
      mode: 'hands-free',
      threshold: 0.05,
      silenceDurationMs: 1500,
      calibratedAt: '2026-01-01T00:00:00Z',
    },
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
    readLevel: vi.fn(() => level),
    stopLevelMonitor: vi.fn(),
  }
}

beforeEach(() => {
  vi.useFakeTimers()
  vi.clearAllMocks()
  localStorage.clear()
  FakeRecorder.all = []
  level = QUIET
  streams = []
  pluggedIn = true
  pageErrors.length = 0
  window.addEventListener('error', onPageError)
  getUserMedia = vi.fn(async () => {
    if (!pluggedIn) throw Object.assign(new Error('Requested device not found'), { name: 'NotFoundError' })
    const track = new FakeTrack()
    const stream = { track, getAudioTracks: () => [track], getTracks: () => [track] } as unknown as FakeStream
    streams.push(stream)
    return stream
  })
  mediaDevices = Object.assign(new EventTarget(), { getUserMedia })
  vi.stubGlobal('MediaRecorder', FakeRecorder)
  Object.defineProperty(navigator, 'mediaDevices', { configurable: true, value: mediaDevices })
  vi.mocked(useVad).mockReturnValue(makeVad())
  vi.mocked(apiClient.uploadAudio).mockResolvedValue({
    ok: true,
    data: { transcript: 'I led the team for two years.', status: 'ok' },
  } as never)
})

afterEach(() => {
  window.removeEventListener('error', onPageError)
  vi.useRealTimers()
  vi.unstubAllGlobals()
  Reflect.deleteProperty(navigator, 'mediaDevices')
  // Nothing here may be left to the console: a throw in a click is a button that does nothing.
  expect(pageErrors).toEqual([])
})

/** One tick at a time, so React applies what each tick changed before the next, as in the app. */
async function advance(ms: number) {
  let left = ms
  do {
    const step = Math.min(50, left)
    await act(async () => {
      await vi.advanceTimersByTimeAsync(step)
    })
    left -= step
  } while (left > 0)
}

/**
 * The headset is pulled out. `recorderFirst`: browsers do not promise the
 * order of the two events. `another`: the computer has a second microphone.
 */
async function unplug({ recorderFirst = false, another = false } = {}) {
  pluggedIn = another
  const track = streams[streams.length - 1].track
  track.readyState = 'ended'
  await act(async () => {
    const dying = () => {
      if (FakeRecorder.last?.state === 'recording') FakeRecorder.last.stop()
    }
    if (recorderFirst) dying()
    track.dispatchEvent(new Event('ended'))
    if (!recorderFirst) dying()
    await vi.advanceTimersByTimeAsync(0)
  })
}

/** A headset is plugged in, which the browser tells every page about. */
async function plugIn() {
  pluggedIn = true
  await act(async () => {
    mediaDevices.dispatchEvent(new Event('devicechange'))
    await vi.advanceTimersByTimeAsync(0)
  })
}

const phase = () => screen.queryByTestId('hands-free-status')?.getAttribute('data-phase') ?? null
const lostNotice = () => screen.queryByTestId('microphone-lost')
const enable = () => screen.getByRole('button', { name: /enable microphone access/i })

async function startHandsFree() {
  const onSubmit = vi.fn()
  render(<VoiceInput inputMode="hands-free" counterpartName="Dana" onSubmit={onSubmit} />)
  fireEvent.click(enable())
  await advance(500)
  expect(phase()).toBe('listening')
  return { onSubmit }
}

async function startPushToTalk() {
  const onSubmit = vi.fn()
  render(<VoiceInput inputMode="push-to-talk" onSubmit={onSubmit} />)
  fireEvent.click(enable())
  await advance(100)
  return { onSubmit, hold: () => screen.getByRole('button', { name: /hold to record/i }) }
}

describe('hands-free, and the microphone is unplugged', () => {
  it('says so, and listens again by itself when one is plugged in', async () => {
    await startHandsFree()
    await unplug()
    await advance(1_000)

    expect(phase()).toBeNull()
    expect(lostNotice()).toHaveTextContent(
      'The microphone was disconnected. It is switched on again by itself when there is one to use. You can also type your reply.',
    )
    // It looked for another microphone once, and did not go on asking.
    expect(getUserMedia).toHaveBeenCalledTimes(2)
    // That there is none is what the notice says already.
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    // Still hands-free: nothing was switched over behind the player's back.
    expect(screen.queryByTestId('hands-free-unavailable')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: /hands-free is on/i })).toBeInTheDocument()

    await plugIn()
    await advance(500)
    expect(lostNotice()).not.toBeInTheDocument()
    expect(phase()).toBe('listening')
    expect(FakeRecorder.last.state).toBe('recording')
    expect(FakeRecorder.last.stream).toBe(streams[1])
  })

  it('moves to another microphone at once when there is one', async () => {
    await startHandsFree()
    await unplug({ another: true })
    await advance(500)
    expect(phase()).toBe('listening')
    expect(streams).toHaveLength(2)
    expect(FakeRecorder.last.stream).toBe(streams[1])
    expect(getUserMedia).toHaveBeenCalledTimes(2)
  })

  it.each([false, true])(
    'does not send half a sentence as if the player had finished (recorder first: %s)',
    async (recorderFirst) => {
      const { onSubmit } = await startHandsFree()
      level = LOUD
      await advance(1_500)
      expect(phase()).toBe('hearing')

      await unplug({ recorderFirst })
      await advance(5_000)
      expect(lostNotice()).toHaveTextContent('What you were saying was not sent.')
      expect(apiClient.uploadAudio).not.toHaveBeenCalled()
      expect(onSubmit).not.toHaveBeenCalled()

      level = QUIET
      await plugIn()
      await advance(500)
      expect(phase()).toBe('listening')
      expect(screen.getByTestId('hands-free-notice')).toHaveTextContent(
        'The microphone was disconnected, so what you were saying was not sent. Say it again.',
      )

      // And the next thing they say is sent as always.
      level = LOUD
      await advance(800)
      level = QUIET
      await advance(3_400)
      expect(onSubmit).toHaveBeenCalledWith('I led the team for two years.', { handsFree: true })
    },
  )

  it('notices a microphone that died without a word from the browser', async () => {
    await startHandsFree()
    pluggedIn = false
    streams[0].track.readyState = 'ended'
    await advance(200)
    expect(lostNotice()).toBeInTheDocument()
    await plugIn()
    await advance(500)
    expect(phase()).toBe('listening')
  })

  it('can be switched on with the button as well', async () => {
    await startHandsFree()
    await unplug()
    await advance(200)
    pluggedIn = true
    fireEvent.click(enable())
    await advance(500)
    expect(phase()).toBe('listening')
  })

  it('leaves the other ways of answering within reach meanwhile', async () => {
    await startHandsFree()
    await unplug()
    await advance(200)
    fireEvent.click(screen.getByTestId('switch-to-text-only'))
    await plugIn()
    await advance(500)
    // Text only means the microphone stays off, whatever is plugged in.
    expect(getUserMedia).toHaveBeenCalledTimes(2)
    expect(screen.getByTestId('text-only-notice')).toBeInTheDocument()
  })
})

describe('push-to-talk, and the microphone is unplugged', () => {
  it('can be used again once one is plugged in', async () => {
    const { onSubmit, hold } = await startPushToTalk()
    await unplug()
    await advance(200)
    expect(lostNotice()).toBeInTheDocument()

    await plugIn()
    await advance(200)
    expect(lostNotice()).not.toBeInTheDocument()
    fireEvent.pointerDown(hold())
    await advance(800)
    fireEvent.pointerUp(screen.getByRole('button', { name: /release to stop/i }))
    await advance(200)
    expect(onSubmit).toHaveBeenCalledWith('I led the team for two years.')
  })

  it('does not send what was cut off, and says so even when another microphone takes over', async () => {
    const { onSubmit, hold } = await startPushToTalk()
    fireEvent.pointerDown(hold())
    await advance(1_000)
    await unplug({ another: true })
    await advance(500)
    expect(lostNotice()).not.toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent(
      'The microphone was disconnected, so what you were saying was not sent. Say it again.',
    )
    expect(apiClient.uploadAudio).not.toHaveBeenCalled()
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('says so when the button is held on a microphone that is already dead', async () => {
    const { hold } = await startPushToTalk()
    pluggedIn = false
    streams[0].track.readyState = 'ended'
    fireEvent.pointerDown(hold())
    await advance(200)
    expect(lostNotice()).toBeInTheDocument()
  })
})

describe('the microphone cannot be had', () => {
  it('can be tried again after access was denied, without starting the app again', async () => {
    getUserMedia.mockRejectedValueOnce(Object.assign(new Error('Permission denied'), { name: 'NotAllowedError' }))
    render(<VoiceInput inputMode="hands-free" counterpartName="Dana" />)
    fireEvent.click(enable())
    await advance(100)
    expect(screen.getByText(/microphone access denied/i)).toHaveTextContent(/privacy settings/i)

    // They allowed it in the system's settings.
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await advance(500)
    expect(phase()).toBe('listening')
  })

  it('says why the first time there is none, and takes one that is plugged in when it may', async () => {
    const query = vi.fn().mockResolvedValue({ state: 'granted' })
    Object.defineProperty(navigator, 'permissions', { configurable: true, value: { query } })
    try {
      pluggedIn = false
      render(<VoiceInput inputMode="hands-free" counterpartName="Dana" />)
      await advance(200)
      expect(screen.getByRole('alert')).toHaveTextContent('Could not access microphone.')
      expect(lostNotice()).not.toBeInTheDocument()

      await plugIn()
      await advance(500)
      expect(phase()).toBe('listening')
      expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    } finally {
      Reflect.deleteProperty(navigator, 'permissions')
    }
  })
})

describe('a pause the player chose', () => {
  it('is still a pause after the listening settings were opened and closed', async () => {
    await startHandsFree()
    fireEvent.click(screen.getByRole('button', { name: /pause listening/i }))
    await advance(200)
    expect(phase()).toBe('paused')
    const recorders = FakeRecorder.all.length

    fireEvent.click(screen.getByRole('button', { name: /listening settings/i }))
    await advance(500)
    fireEvent.click(screen.getByRole('button', { name: /listening settings/i }))
    await advance(1_000)
    expect(phase()).toBe('paused')
    expect(FakeRecorder.all).toHaveLength(recorders)

    fireEvent.click(screen.getByRole('button', { name: /resume listening/i }))
    await advance(200)
    expect(phase()).toBe('listening')
  })

  it('is still a pause after the microphone went away and came back', async () => {
    await startHandsFree()
    fireEvent.click(screen.getByRole('button', { name: /pause listening/i }))
    await unplug()
    await advance(200)
    await plugIn()
    await advance(1_000)
    expect(phase()).toBe('paused')
  })

  it('that typing made for them ends when the box is empty, though the microphone went away meanwhile', async () => {
    await startHandsFree()
    const box = screen.getByRole('textbox', { name: /your response/i })
    fireEvent.change(box, { target: { value: 'Fourteen' } })
    await advance(100)
    expect(phase()).toBe('paused')
    await unplug()
    await plugIn()
    await advance(500)
    expect(phase()).toBe('paused')

    fireEvent.change(box, { target: { value: '' } })
    await advance(200)
    expect(phase()).toBe('listening')
  })
})
