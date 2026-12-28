// SPDX-License-Identifier: Apache-2.0
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { renderHook, act } from '@testing-library/react'
import { useMicCapture, MAX_RECORDING_SECONDS } from '../hooks/useMicCapture'

// --- mock MediaStream ---

function makeMockStream(): MediaStream {
  return {
    getTracks: () => [{ stop: vi.fn() }],
  } as unknown as MediaStream
}

// --- mock MediaRecorder ---

class MockMediaRecorder {
  state: 'inactive' | 'recording' | 'paused' = 'inactive'
  mimeType: string
  stream: MediaStream
  ondataavailable: ((event: { data: Blob }) => void) | null = null
  onstop: (() => void) | null = null

  constructor(stream: MediaStream, options?: { mimeType?: string }) {
    this.stream = stream
    this.mimeType = options?.mimeType ?? 'audio/webm'
  }

  start(): void {
    this.state = 'recording'
  }

  stop(): void {
    this.state = 'inactive'
    this.ondataavailable?.({ data: new Blob(['chunk'], { type: this.mimeType }) })
    this.onstop?.()
  }

  static isTypeSupported(): boolean {
    return true
  }
}

/** A recorder that, like a real one, reports that it stopped a moment later. */
class SlowStopMediaRecorder extends MockMediaRecorder {
  stop(): void {
    this.state = 'inactive'
    setTimeout(() => {
      this.ondataavailable?.({ data: new Blob(['chunk'], { type: this.mimeType }) })
      this.onstop?.()
    }, 30)
  }
}

// --- setup ---

beforeEach(() => {
  vi.useFakeTimers()
  vi.stubGlobal('MediaRecorder', MockMediaRecorder)

  const mockStream = makeMockStream()
  vi.stubGlobal('navigator', {
    ...navigator,
    mediaDevices: {
      getUserMedia: vi.fn().mockResolvedValue(mockStream),
    },
  })
})

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

// --- tests ---

describe('useMicCapture — initial state', () => {
  it('reports idle when browser is supported', () => {
    const { result } = renderHook(() => useMicCapture())
    expect(result.current.permission).toBe('idle')
    expect(result.current.isRecording).toBe(false)
    expect(result.current.recordingSeconds).toBe(0)
    expect(result.current.error).toBeNull()
  })

  it('reports unsupported when MediaRecorder is unavailable', () => {
    vi.stubGlobal('MediaRecorder', undefined)
    const { result } = renderHook(() => useMicCapture())
    expect(result.current.permission).toBe('unsupported')
  })
})

describe('useMicCapture — permission request', () => {
  it('transitions to granted when getUserMedia succeeds', async () => {
    const { result } = renderHook(() => useMicCapture())

    await act(async () => {
      await result.current.requestPermission()
    })

    expect(result.current.permission).toBe('granted')
    expect(result.current.error).toBeNull()
  })

  it('transitions to denied on NotAllowedError', async () => {
    const denied = Object.assign(new Error('Denied'), { name: 'NotAllowedError' })
    vi.stubGlobal('navigator', {
      ...navigator,
      mediaDevices: {
        getUserMedia: vi.fn().mockRejectedValue(denied),
      },
    })

    const { result } = renderHook(() => useMicCapture())

    await act(async () => {
      await result.current.requestPermission()
    })

    expect(result.current.permission).toBe('denied')
    expect(result.current.error).toBe('Microphone access was denied.')
  })

  it('stays idle on non-permission errors', async () => {
    const err = Object.assign(new Error('Device not found'), { name: 'NotFoundError' })
    vi.stubGlobal('navigator', {
      ...navigator,
      mediaDevices: {
        getUserMedia: vi.fn().mockRejectedValue(err),
      },
    })

    const { result } = renderHook(() => useMicCapture())

    await act(async () => {
      await result.current.requestPermission()
    })

    expect(result.current.permission).toBe('idle')
    expect(result.current.error).toBe('Could not access microphone.')
  })
})

describe('useMicCapture — recording', () => {
  it('toggles isRecording when startRecording and stopRecording are called', async () => {
    const { result } = renderHook(() => useMicCapture())

    await act(async () => {
      await result.current.requestPermission()
    })

    act(() => {
      result.current.startRecording()
    })
    expect(result.current.isRecording).toBe(true)

    act(() => {
      result.current.stopRecording()
    })
    expect(result.current.isRecording).toBe(false)
  })

  it('increments recordingSeconds while recording', async () => {
    const { result } = renderHook(() => useMicCapture())

    await act(async () => {
      await result.current.requestPermission()
    })

    act(() => {
      result.current.startRecording()
    })

    act(() => {
      vi.advanceTimersByTime(3000)
    })

    expect(result.current.recordingSeconds).toBe(3)

    act(() => {
      result.current.stopRecording()
    })
    expect(result.current.recordingSeconds).toBe(0)
  })

  it('does not start recording before permission is granted', () => {
    const { result } = renderHook(() => useMicCapture())

    act(() => {
      result.current.startRecording()
    })

    expect(result.current.isRecording).toBe(false)
  })

  it('calls onAudioReady with a Blob when recording stops', async () => {
    const onAudioReady = vi.fn()
    const { result } = renderHook(() => useMicCapture(onAudioReady))

    await act(async () => {
      await result.current.requestPermission()
    })

    act(() => {
      result.current.startRecording()
    })

    act(() => {
      result.current.stopRecording()
    })

    expect(onAudioReady).toHaveBeenCalledOnce()
    expect(onAudioReady.mock.calls[0][0]).toBeInstanceOf(Blob)
  })

  it('auto-stops after MAX_RECORDING_SECONDS', async () => {
    const { result } = renderHook(() => useMicCapture())

    await act(async () => {
      await result.current.requestPermission()
    })

    act(() => {
      result.current.startRecording()
    })
    expect(result.current.isRecording).toBe(true)

    act(() => {
      vi.advanceTimersByTime(MAX_RECORDING_SECONDS * 1000)
    })

    expect(result.current.isRecording).toBe(false)
  })
})

describe('useMicCapture — a microphone that goes away', () => {
  /** A track that can be unplugged, and that says so to whoever listens. */
  class PluggedTrack extends EventTarget {
    readyState: 'live' | 'ended' = 'live'
    stop = vi.fn()
    unplug() {
      this.readyState = 'ended'
      this.dispatchEvent(new Event('ended'))
    }
  }

  async function granted(Recorder: typeof MockMediaRecorder = MockMediaRecorder) {
    vi.stubGlobal('MediaRecorder', Recorder)
    const tracks: PluggedTrack[] = []
    const getUserMedia = vi.fn(async () => {
      const track = new PluggedTrack()
      tracks.push(track)
      return { getTracks: () => [track], getAudioTracks: () => [track] } as unknown as MediaStream
    })
    vi.stubGlobal('navigator', { ...navigator, mediaDevices: { getUserMedia } })
    const onAudioReady = vi.fn()
    const hook = renderHook(() => useMicCapture(onAudioReady))
    await act(async () => {
      await hook.result.current.requestPermission()
    })
    return { ...hook, tracks, getUserMedia, onAudioReady }
  }

  it('lets go of it, and can be asked for another', async () => {
    const { result, tracks, getUserMedia } = await granted()
    expect(result.current.lost).toBeNull()

    act(() => tracks[0].unplug())
    expect(result.current).toMatchObject({
      permission: 'idle',
      stream: null,
      error: null,
      lost: { whileRecording: false },
    })

    await act(async () => {
      await result.current.requestPermission()
    })
    expect(getUserMedia).toHaveBeenCalledTimes(2)
    expect(result.current).toMatchObject({ permission: 'granted', lost: null })
    expect(result.current.stream).not.toBeNull()
  })

  it('throws away a recording it was in the middle of, and says that it did', async () => {
    const { result, tracks, onAudioReady } = await granted()
    act(() => result.current.startRecording())
    expect(result.current.isRecording).toBe(true)

    act(() => tracks[0].unplug())
    expect(result.current).toMatchObject({
      isRecording: false,
      recordingSeconds: 0,
      lost: { whileRecording: true },
    })
    act(() => vi.advanceTimersByTime(MAX_RECORDING_SECONDS * 1000))
    expect(onAudioReady).not.toHaveBeenCalled()
  })

  it('does the same when the recorder is the first to say so', async () => {
    const recorders: MockMediaRecorder[] = []
    class Kept extends MockMediaRecorder {
      constructor(stream: MediaStream, options?: { mimeType?: string }) {
        super(stream, options)
        recorders.push(this)
      }
    }
    const { result, tracks, onAudioReady } = await granted(Kept)
    act(() => result.current.startRecording())
    act(() => {
      // Chromium stops a recorder whose track has ended.
      tracks[0].readyState = 'ended'
      recorders[0].stop()
    })
    expect(result.current).toMatchObject({ permission: 'idle', lost: { whileRecording: true } })
    act(() => tracks[0].unplug())
    expect(onAudioReady).not.toHaveBeenCalled()
  })

  it('still hands over a recording that had been stopped before it went', async () => {
    const { result, tracks, onAudioReady } = await granted(SlowStopMediaRecorder)
    act(() => result.current.startRecording())
    act(() => result.current.stopRecording())
    act(() => tracks[0].unplug())
    expect(result.current.lost).toEqual({ whileRecording: false })
    expect(onAudioReady).not.toHaveBeenCalled()
    act(() => vi.advanceTimersByTime(30))
    expect(onAudioReady).toHaveBeenCalledOnce()
  })

  it('finds out when a recording is started on it, and does not throw', async () => {
    const { result, tracks } = await granted()
    tracks[0].readyState = 'ended'
    expect(() => act(() => result.current.startRecording())).not.toThrow()
    expect(result.current).toMatchObject({ permission: 'idle', isRecording: false })
    expect(result.current.lost).toEqual({ whileRecording: false })
  })

  it('takes nothing for a loss that was meant: releasing it, or one already replaced', async () => {
    const { result, tracks } = await granted()
    await act(async () => {
      await result.current.requestPermission()
    })
    act(() => tracks[0].unplug())
    expect(result.current).toMatchObject({ permission: 'granted', lost: null })

    act(() => result.current.releaseStream())
    act(() => tracks[1].unplug())
    expect(result.current.lost).toBeNull()
  })

  it('keeps a failed try to itself when asked to', async () => {
    const { result, tracks, getUserMedia } = await granted()
    act(() => tracks[0].unplug())
    getUserMedia.mockRejectedValueOnce(Object.assign(new Error('none'), { name: 'NotFoundError' }))
    await act(async () => {
      await result.current.requestPermission({ quiet: true })
    })
    expect(result.current).toMatchObject({ permission: 'idle', error: null, lost: { whileRecording: false } })

    getUserMedia.mockRejectedValueOnce(Object.assign(new Error('none'), { name: 'NotFoundError' }))
    await act(async () => {
      await result.current.requestPermission()
    })
    expect(result.current.error).toBe('Could not access microphone.')
  })
})

describe('useMicCapture — how long a recording may run', () => {
  it('is up to whoever starts it', async () => {
    const onAudioReady = vi.fn()
    const { result } = renderHook(() => useMicCapture(onAudioReady))
    await act(async () => {
      await result.current.requestPermission()
    })
    act(() => result.current.startRecording(MAX_RECORDING_SECONDS + 45))
    act(() => vi.advanceTimersByTime(MAX_RECORDING_SECONDS * 1000))
    expect(result.current.isRecording).toBe(true)
    act(() => vi.advanceTimersByTime(45_000))
    expect(result.current.isRecording).toBe(false)
    expect(onAudioReady).toHaveBeenCalledOnce()
  })
})

describe('useMicCapture — releaseStream', () => {
  it('stops all stream tracks and clears the stream', async () => {
    const trackStop = vi.fn()
    const stream = { getTracks: () => [{ stop: trackStop }] } as unknown as MediaStream
    vi.stubGlobal('navigator', {
      ...navigator,
      mediaDevices: { getUserMedia: vi.fn().mockResolvedValue(stream) },
    })

    const { result } = renderHook(() => useMicCapture())

    await act(async () => {
      await result.current.requestPermission()
    })
    expect(result.current.stream).not.toBeNull()

    act(() => {
      result.current.releaseStream()
    })

    // The mic track must be stopped so the browser/OS recording indicator turns off.
    expect(trackStop).toHaveBeenCalled()
    expect(result.current.stream).toBeNull()
  })

  it('stops an in-progress recording before releasing the stream', async () => {
    const { result } = renderHook(() => useMicCapture())

    await act(async () => {
      await result.current.requestPermission()
    })

    act(() => {
      result.current.startRecording()
    })
    expect(result.current.isRecording).toBe(true)

    act(() => {
      result.current.releaseStream()
    })

    expect(result.current.isRecording).toBe(false)
    expect(result.current.recordingSeconds).toBe(0)
    expect(result.current.stream).toBeNull()
  })
})

describe('useMicCapture — cancelRecording', () => {
  it('stops the recording and throws the audio away', async () => {
    const onAudioReady = vi.fn()
    const { result } = renderHook(() => useMicCapture(onAudioReady))

    await act(async () => {
      await result.current.requestPermission()
    })
    act(() => {
      result.current.startRecording()
    })
    expect(result.current.isRecording).toBe(true)

    act(() => {
      result.current.cancelRecording()
    })

    expect(result.current.isRecording).toBe(false)
    expect(result.current.recordingSeconds).toBe(0)
    expect(onAudioReady).not.toHaveBeenCalled()
  })

  it('does nothing when there is no recording', async () => {
    const onAudioReady = vi.fn()
    const { result } = renderHook(() => useMicCapture(onAudioReady))

    await act(async () => {
      await result.current.requestPermission()
    })
    act(() => {
      result.current.cancelRecording()
    })

    expect(result.current.isRecording).toBe(false)
    expect(onAudioReady).not.toHaveBeenCalled()
  })

  it('lets a new recording start in the same breath, and delivers only that one', async () => {
    const onAudioReady = vi.fn()
    const { result } = renderHook(() => useMicCapture(onAudioReady))

    await act(async () => {
      await result.current.requestPermission()
    })
    act(() => {
      result.current.startRecording()
    })
    // Cancel and restart without a render in between, as the hands-free loop
    // does when it starts an utterance over.
    act(() => {
      result.current.cancelRecording()
      result.current.startRecording()
    })
    expect(result.current.isRecording).toBe(true)
    expect(onAudioReady).not.toHaveBeenCalled()

    act(() => {
      result.current.stopRecording()
    })

    expect(result.current.isRecording).toBe(false)
    expect(onAudioReady).toHaveBeenCalledOnce()
  })

  it('is not ended by a cancelled recorder that reports in late', async () => {
    vi.stubGlobal('MediaRecorder', SlowStopMediaRecorder)
    const onAudioReady = vi.fn()
    const { result } = renderHook(() => useMicCapture(onAudioReady))

    await act(async () => {
      await result.current.requestPermission()
    })
    act(() => {
      result.current.startRecording()
    })
    act(() => {
      result.current.cancelRecording()
      result.current.startRecording()
    })

    // The cancelled recorder says it has stopped. The new one is still going.
    act(() => {
      vi.advanceTimersByTime(50)
    })
    expect(result.current.isRecording).toBe(true)
    expect(onAudioReady).not.toHaveBeenCalled()

    act(() => {
      result.current.stopRecording()
    })
    act(() => {
      vi.advanceTimersByTime(50)
    })
    expect(result.current.isRecording).toBe(false)
    expect(onAudioReady).toHaveBeenCalledOnce()
  })

  it('does not start a second recorder while one is recording', async () => {
    const onAudioReady = vi.fn()
    const { result } = renderHook(() => useMicCapture(onAudioReady))

    await act(async () => {
      await result.current.requestPermission()
    })
    act(() => {
      result.current.startRecording()
      result.current.startRecording()
    })
    act(() => {
      result.current.stopRecording()
    })

    expect(onAudioReady).toHaveBeenCalledOnce()
  })
})

describe('useMicCapture — unmount', () => {
  it('does not hand over a recording cut short by the screen going away', async () => {
    const onAudioReady = vi.fn()
    const trackStop = vi.fn()
    const stream = { getTracks: () => [{ stop: trackStop }] } as unknown as MediaStream
    vi.stubGlobal('navigator', {
      ...navigator,
      mediaDevices: { getUserMedia: vi.fn().mockResolvedValue(stream) },
    })
    const { result, unmount } = renderHook(() => useMicCapture(onAudioReady))

    await act(async () => {
      await result.current.requestPermission()
    })
    act(() => {
      result.current.startRecording()
    })

    unmount()

    expect(onAudioReady).not.toHaveBeenCalled()
    // The microphone is released, so the recording indicator turns off.
    expect(trackStop).toHaveBeenCalled()
  })
})

/** A microphone the browser is still opening: resolved by the test when it likes. */
function pendingMicrophone() {
  const trackStop = vi.fn()
  const stream = { getTracks: () => [{ stop: trackStop }] } as unknown as MediaStream
  let open: () => void = () => {}
  let fail: (error: Error) => void = () => {}
  const getUserMedia = vi.fn(
    () =>
      new Promise<MediaStream>((resolve, reject) => {
        open = () => resolve(stream)
        fail = reject
      }),
  )
  vi.stubGlobal('navigator', { ...navigator, mediaDevices: { getUserMedia } })
  return { trackStop, stream, getUserMedia, open: () => open(), fail: (error: Error) => fail(error) }
}

// Hands-free asks for the microphone by itself as the conversation opens, so
// the player can leave the screen, or switch to typing, before it has arrived.
describe('useMicCapture — a microphone that arrives late', () => {
  it('is closed when the screen went away while it was being opened', async () => {
    const mic = pendingMicrophone()
    const { result, unmount } = renderHook(() => useMicCapture())

    let asked: Promise<void> = Promise.resolve()
    act(() => {
      asked = result.current.requestPermission()
    })
    expect(result.current.permission).toBe('requesting')

    unmount()
    expect(mic.trackStop).not.toHaveBeenCalled()

    mic.open()
    await asked

    // Nobody is left to use it or to close it: it must not stay live.
    expect(mic.trackStop).toHaveBeenCalledTimes(1)
  })

  it('is closed when the microphone was released while it was being opened', async () => {
    const mic = pendingMicrophone()
    const { result } = renderHook(() => useMicCapture())

    let asked: Promise<void> = Promise.resolve()
    act(() => {
      asked = result.current.requestPermission()
    })
    act(() => {
      result.current.releaseStream()
    })
    // The wait is over: the composer is not left saying it is asking.
    expect(result.current.permission).toBe('idle')

    await act(async () => {
      mic.open()
      await asked
    })

    expect(mic.trackStop).toHaveBeenCalledTimes(1)
    expect(result.current.stream).toBeNull()
    expect(result.current.permission).toBe('idle')
  })

  it('says nothing of a refusal that comes after the screen went away', async () => {
    const mic = pendingMicrophone()
    const { result, unmount } = renderHook(() => useMicCapture())

    let asked: Promise<void> = Promise.resolve()
    act(() => {
      asked = result.current.requestPermission()
    })
    unmount()

    const denied = new Error('denied')
    denied.name = 'NotAllowedError'
    mic.fail(denied)
    await expect(asked).resolves.toBeUndefined()
  })

  it('is kept when the screen is still there', async () => {
    const mic = pendingMicrophone()
    const { result } = renderHook(() => useMicCapture())

    let asked: Promise<void> = Promise.resolve()
    act(() => {
      asked = result.current.requestPermission()
    })
    await act(async () => {
      mic.open()
      await asked
    })

    expect(mic.trackStop).not.toHaveBeenCalled()
    expect(result.current.stream).toBe(mic.stream)
    expect(result.current.permission).toBe('granted')
  })

  it('keeps only the last of two that were asked for', async () => {
    const first = pendingMicrophone()
    const { result } = renderHook(() => useMicCapture())
    let askedFirst: Promise<void> = Promise.resolve()
    act(() => {
      askedFirst = result.current.requestPermission()
    })

    const second = pendingMicrophone()
    let askedSecond: Promise<void> = Promise.resolve()
    act(() => {
      askedSecond = result.current.requestPermission()
    })

    await act(async () => {
      second.open()
      await askedSecond
      first.open()
      await askedFirst
    })

    expect(first.trackStop).toHaveBeenCalledTimes(1)
    expect(second.trackStop).not.toHaveBeenCalled()
    expect(result.current.stream).toBe(second.stream)
  })
})
