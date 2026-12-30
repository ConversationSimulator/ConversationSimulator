// SPDX-License-Identifier: Apache-2.0
//
// The hook that gives the hands-free state machine a microphone. The machine's
// own rules are tested in handsFreeLoop.test.ts; here it is what the hook does
// with them: when it records, what it sends for transcription, that it sends
// each line once and only when the conversation can take it, and that it gives
// up cleanly where it cannot hear.
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { renderHook, act } from '@testing-library/react'
import {
  useHandsFreeLoop,
  type HandsFreeTranscription,
  type UseHandsFreeLoopOptions,
} from '../hooks/useHandsFreeLoop'
import type { HandsFreeTrim } from '../lib/handsFreeLoop'
import type { VadSettings } from '../hooks/useVad'

const LOUD = 0.2
const QUIET = 0

type Props = Partial<UseHandsFreeLoopOptions>

function harness(initial: Props = {}, settings: Partial<VadSettings> = {}) {
  const track = { enabled: true, readyState: 'live' as 'live' | 'ended' }
  const stream = { getAudioTracks: () => [track] } as unknown as MediaStream
  const level = { value: QUIET }
  // What the next transcription answers, and a way to hold the answer back.
  const stt: { answer: HandsFreeTranscription; gate: Promise<void> | null } = {
    answer: { kind: 'text', transcript: 'Hello there.' },
    gate: null,
  }
  const trims: HandsFreeTrim[] = []
  const calls = {
    startRecording: vi.fn(),
    stopRecording: vi.fn(),
    cancelRecording: vi.fn(),
    startLevelMonitor: vi.fn().mockReturnValue(true),
    stopLevelMonitor: vi.fn(),
    onSend: vi.fn(),
    onKeep: vi.fn(),
    onProblem: vi.fn(),
    onUnavailable: vi.fn(),
    onMicrophoneLost: vi.fn(),
    transcribe: vi.fn(async (_audio: Blob, trim: HandsFreeTrim) => {
      trims.push(trim)
      if (stt.gate) await stt.gate
      return stt.answer
    }),
  }
  const base: UseHandsFreeLoopOptions = {
    enabled: true,
    counterpartBusy: false,
    canSend: true,
    waitMs: 3000,
    reviewBeforeSend: false,
    stream,
    startRecording: calls.startRecording,
    stopRecording: calls.stopRecording,
    cancelRecording: calls.cancelRecording,
    vad: {
      settings: {
        mode: 'hands-free',
        threshold: 0.05,
        silenceDurationMs: 1500,
        calibratedAt: '2026-01-01T00:00:00Z',
        ...settings,
      },
      startLevelMonitor: calls.startLevelMonitor,
      readLevel: () => level.value,
      stopLevelMonitor: calls.stopLevelMonitor,
    },
    transcribe: calls.transcribe,
    onSend: calls.onSend,
    onKeep: calls.onKeep,
    onProblem: calls.onProblem,
    onUnavailable: calls.onUnavailable,
    onMicrophoneLost: calls.onMicrophoneLost,
  }
  const hook = renderHook((props: Props) => useHandsFreeLoop({ ...base, ...props }), {
    initialProps: initial,
  })

  async function advance(ms: number) {
    await act(async () => {
      await vi.advanceTimersByTimeAsync(ms)
    })
  }
  async function speak(ms: number) {
    level.value = LOUD
    await advance(ms)
  }
  async function quiet(ms: number) {
    level.value = QUIET
    await advance(ms)
  }
  /** The recorder hands over its audio, as it does after it is stopped. */
  async function audio() {
    await act(async () => {
      hook.result.current.handleAudio(new Blob(['audio'], { type: 'audio/webm' }))
      await vi.advanceTimersByTimeAsync(0)
    })
  }
  /** Open the microphone, say something, wait out the quiet, hand over the audio. */
  async function sayALine() {
    await advance(300)
    await speak(800)
    await quiet(3_200)
    await audio()
  }
  return { ...hook, calls, track, level, stt, trims, advance, speak, quiet, audio, sayALine }
}

beforeEach(() => {
  vi.useFakeTimers()
})

afterEach(() => {
  vi.useRealTimers()
})

describe('useHandsFreeLoop — the microphone', () => {
  it('is open, or locked, from the first', () => {
    expect(harness().result.current.phase).toBe('listening')
    expect(harness({ counterpartBusy: true }).result.current.phase).toBe('locked')
    expect(harness({ enabled: false }).result.current.phase).toBe('off')
  })

  it('opens the instant the other person has finished, not at the next tick', async () => {
    const h = harness({ counterpartBusy: true })
    await h.advance(320)
    expect(h.calls.startRecording).not.toHaveBeenCalled()

    // No time passes between their last word and this.
    h.rerender({ counterpartBusy: false })
    expect(h.track.enabled).toBe(true)
    expect(h.calls.startRecording).toHaveBeenCalledOnce()
    expect(h.calls.startLevelMonitor).toHaveBeenCalledOnce()
    expect(h.result.current.phase).toBe('listening')
  })

  it('does not open for an instant when it is switched off as the other person finishes', async () => {
    const h = harness({ counterpartBusy: true })
    await h.advance(300)
    h.rerender({ counterpartBusy: false, enabled: false })
    await h.advance(300)
    expect(h.calls.startRecording).not.toHaveBeenCalled()
    expect(h.calls.startLevelMonitor).not.toHaveBeenCalled()
    expect(h.result.current.phase).toBe('off')
  })

  it('does not open when the microphone goes as the other person finishes', async () => {
    const h = harness({ counterpartBusy: true })
    await h.advance(300)
    h.rerender({ counterpartBusy: false, microphone: 'none' })
    await h.advance(300)
    expect(h.calls.startRecording).not.toHaveBeenCalled()
    expect(h.calls.onMicrophoneLost).not.toHaveBeenCalled()
    expect(h.result.current.phase).toBe('off')
  })

  it('records before it measures: the loudness meter takes a moment to open', async () => {
    const h = harness()
    await h.advance(100)
    const [recorded] = h.calls.startRecording.mock.invocationCallOrder
    const [measured] = h.calls.startLevelMonitor.mock.invocationCallOrder
    expect(recorded).toBeLessThan(measured)
  })

  it('carries sound only while the loop is listening', async () => {
    const h = harness({ counterpartBusy: true })
    await h.advance(300)
    // Locked: the track itself is muted, not only left unrecorded.
    expect(h.track.enabled).toBe(false)

    h.rerender({ counterpartBusy: false })
    await h.advance(300)
    expect(h.track.enabled).toBe(true)

    h.rerender({ counterpartBusy: true })
    await h.advance(100)
    expect(h.track.enabled).toBe(false)
    expect(h.calls.cancelRecording).toHaveBeenCalled()
    expect(h.calls.stopLevelMonitor).toHaveBeenCalled()
  })

  it('hands the microphone back as it found it when switched off', async () => {
    const h = harness({ counterpartBusy: true })
    await h.advance(300)
    expect(h.track.enabled).toBe(false)

    // Push-to-talk, or calibration, needs a live track.
    h.rerender({ counterpartBusy: true, enabled: false })
    await h.advance(100)
    expect(h.track.enabled).toBe(true)
    expect(h.result.current.phase).toBe('off')
  })

  it('does not tick, record or measure while switched off', async () => {
    const h = harness({ enabled: false })
    await h.speak(5_000)
    expect(h.calls.startRecording).not.toHaveBeenCalled()
    expect(h.calls.startLevelMonitor).not.toHaveBeenCalled()
  })

  it('gives up, and says so, when loudness cannot be measured', async () => {
    const h = harness({ counterpartBusy: true })
    h.calls.startLevelMonitor.mockReturnValue(false)
    h.rerender({ counterpartBusy: false })
    await h.advance(300)

    expect(h.calls.onUnavailable).toHaveBeenCalledOnce()
    // What was recorded until then is thrown away, not sent.
    expect(h.calls.cancelRecording).toHaveBeenCalled()
    expect(h.calls.stopRecording).not.toHaveBeenCalled()
    expect(h.track.enabled).toBe(true)
  })

  it('says when the microphone has gone away, and waits for another instead of giving up', async () => {
    const h = harness({ counterpartBusy: true })
    h.track.readyState = 'ended'
    h.rerender({ counterpartBusy: false })
    await h.advance(300)

    expect(h.calls.onMicrophoneLost).toHaveBeenCalledOnce()
    expect(h.calls.onUnavailable).not.toHaveBeenCalled()
    expect(h.calls.startRecording).not.toHaveBeenCalled()

    // The caller has none for now, and then finds one.
    h.rerender({ counterpartBusy: false, microphone: 'none', stream: null })
    await h.advance(5_000)
    expect(h.result.current.phase).toBe('off')
    expect(h.calls.startRecording).not.toHaveBeenCalled()

    const track = { enabled: true, readyState: 'live' }
    h.rerender({
      counterpartBusy: false,
      microphone: 'ready',
      stream: { getAudioTracks: () => [track] } as unknown as MediaStream,
    })
    await h.advance(300)
    expect(h.result.current.phase).toBe('listening')
    expect(h.calls.startRecording).toHaveBeenCalledOnce()
    expect(h.calls.onMicrophoneLost).toHaveBeenCalledOnce()
  })

  it('notices by itself that the microphone died in the middle of a sentence, and sends none of it', async () => {
    const h = harness()
    await h.advance(300)
    await h.speak(1_000)
    expect(h.result.current.phase).toBe('hearing')

    h.track.readyState = 'ended'
    await h.speak(100)

    expect(h.calls.onMicrophoneLost).toHaveBeenCalledOnce()
    expect(h.calls.cancelRecording).toHaveBeenCalled()
    expect(h.calls.stopRecording).not.toHaveBeenCalled()
    expect(h.result.current.notice).toBe('mic_lost')
    // What the recorder hands over as it dies is not theirs to send either.
    await h.audio()
    expect(h.calls.transcribe).not.toHaveBeenCalled()
    expect(h.calls.onSend).not.toHaveBeenCalled()
  })

  it('stands aside while the microphone is needed elsewhere, and leaves it switched on for that', async () => {
    const h = harness()
    await h.advance(300)
    h.rerender({ microphone: 'busy' })
    await h.advance(500)
    expect(h.calls.stopLevelMonitor).toHaveBeenCalled()
    expect(h.track.enabled).toBe(true)
    expect(h.calls.startRecording).toHaveBeenCalledOnce()

    h.rerender({ microphone: 'ready' })
    await h.advance(300)
    expect(h.result.current.phase).toBe('listening')
    expect(h.calls.startRecording).toHaveBeenCalledTimes(2)
  })

  it('is still paused after the microphone was needed elsewhere, from the first render on', async () => {
    const h = harness()
    await h.advance(300)
    act(() => h.result.current.pause())
    h.rerender({ microphone: 'busy' })
    await h.advance(300)
    h.rerender({ microphone: 'ready' })
    expect(h.result.current.phase).toBe('paused')
    await h.advance(1_000)
    expect(h.result.current).toMatchObject({ phase: 'paused', userPaused: true })
    expect(h.calls.startRecording).toHaveBeenCalledOnce()
  })

  it('gives up when a recording cannot be started', async () => {
    const h = harness({ counterpartBusy: true })
    h.calls.startRecording.mockImplementation(() => {
      throw new Error('InvalidStateError')
    })
    h.rerender({ counterpartBusy: false })
    await h.advance(300)

    expect(h.calls.onUnavailable).toHaveBeenCalledOnce()
  })

  it('shuts the microphone when the screen goes away', async () => {
    const h = harness()
    await h.advance(300)
    await h.speak(500)

    h.unmount()

    expect(h.calls.cancelRecording).toHaveBeenCalled()
    expect(h.calls.stopLevelMonitor).toHaveBeenCalled()
    expect(h.calls.stopRecording).not.toHaveBeenCalled()
  })
})

describe('useHandsFreeLoop — a long turn', () => {
  it('counts down its last seconds, in whole seconds', async () => {
    const h = harness()
    await h.advance(300)
    await h.speak(90_000)
    expect(h.result.current).toMatchObject({ phase: 'hearing', turnLeftSeconds: null })
    await h.speak(20_000)
    expect(h.result.current.turnLeftSeconds).toBe(11)
    await h.speak(12_000)
    expect(h.result.current).toMatchObject({ phase: 'hearing', turnLeftSeconds: 0 })

    // It ends at the pause, and is sent.
    await h.quiet(450)
    expect(h.calls.stopRecording).toHaveBeenCalledOnce()
    expect(h.result.current.turnLeftSeconds).toBeNull()
    await h.audio()
    expect(h.calls.onSend).toHaveBeenCalledOnce()
  })
})

describe('useHandsFreeLoop — the count of quiet', () => {
  it('is zero until the wait is showing, then counts up in tenths', async () => {
    const h = harness()
    await h.advance(300)
    await h.speak(600)
    expect(h.result.current.phase).toBe('hearing')
    expect(h.result.current.quietMs).toBe(0)

    await h.quiet(1_050)
    expect(h.result.current.phase).toBe('pausing')
    expect(h.result.current.quietMs).toBe(1_000)

    await h.quiet(1_000)
    expect(h.result.current.quietMs).toBe(2_000)
  })

  it('drops back to zero when the player carries on', async () => {
    const h = harness()
    await h.advance(300)
    await h.speak(600)
    await h.quiet(2_000)
    expect(h.result.current.quietMs).toBeGreaterThan(0)

    await h.speak(300)
    expect(h.result.current.phase).toBe('hearing')
    expect(h.result.current.quietMs).toBe(0)
  })

  it('follows a wait that is changed mid-conversation', async () => {
    const h = harness({ waitMs: 5000 })
    await h.advance(300)
    await h.speak(600)
    await h.quiet(4_000)
    expect(h.calls.stopRecording).not.toHaveBeenCalled()

    await h.quiet(1_200)
    expect(h.calls.stopRecording).toHaveBeenCalledOnce()
  })
})

describe('useHandsFreeLoop — sending', () => {
  it('closes the recording when the wait runs out and sends the words once', async () => {
    const h = harness()
    await h.sayALine()

    expect(h.calls.stopRecording).toHaveBeenCalledOnce()
    expect(h.calls.transcribe).toHaveBeenCalledOnce()
    expect(h.calls.onSend).toHaveBeenCalledOnce()
    expect(h.calls.onSend).toHaveBeenCalledWith('Hello there.', {
      transcript: 'Hello there.',
      language: undefined,
      confidence: undefined,
    })
    expect(h.result.current.phase).toBe('locked')

    // Nothing more is sent however long the lock lasts.
    h.rerender({ counterpartBusy: true, canSend: false })
    await h.speak(10_000)
    expect(h.calls.onSend).toHaveBeenCalledOnce()
    expect(h.calls.startRecording).toHaveBeenCalledOnce()
  })

  it('asks for the utterance, with a little either side, not the whole recording', async () => {
    const h = harness()
    // The microphone opens at once. Ten seconds of thinking, then speech.
    await h.advance(300)
    await h.quiet(10_000)
    await h.speak(1_000)
    await h.quiet(3_200)
    await h.audio()

    expect(h.trims).toHaveLength(1)
    const [trim] = h.trims
    // Speech began about 10 s into the recording; 0.6 s is kept before it.
    expect(trim.startMs).toBeGreaterThan(9_000)
    expect(trim.startMs).toBeLessThan(10_000)
    // It ended about a second later; 0.5 s is kept after it, and none of the
    // three seconds of quiet that followed.
    expect(trim.endMs).not.toBeNull()
    expect(trim.endMs!).toBeGreaterThan(11_000)
    expect(trim.endMs!).toBeLessThan(12_000)
  })

  it('holds the words until the conversation can take a turn', async () => {
    const h = harness({ canSend: false })
    await h.sayALine()
    await h.advance(5_000)

    expect(h.calls.onSend).not.toHaveBeenCalled()
    expect(h.result.current.phase).toBe('sending')

    h.rerender({ canSend: true })
    await h.advance(0)

    expect(h.calls.onSend).toHaveBeenCalledOnce()
    expect(h.result.current.phase).toBe('locked')
  })

  it('drops held words when the other person starts first', async () => {
    const h = harness({ canSend: false })
    await h.sayALine()

    h.rerender({ canSend: false, counterpartBusy: true })
    await h.advance(100)
    h.rerender({ canSend: true, counterpartBusy: true })
    await h.advance(100)

    expect(h.calls.onSend).not.toHaveBeenCalled()
    expect(h.result.current.phase).toBe('locked')
  })

  it('drops an answer that comes back after the player paused', async () => {
    const h = harness()
    let release = () => {}
    h.stt.gate = new Promise<void>((resolve) => {
      release = resolve
    })
    await h.sayALine()
    expect(h.result.current.phase).toBe('sending')

    // The other person starts while the recording is still being read.
    h.rerender({ counterpartBusy: true })
    await h.advance(100)
    release()
    await h.advance(100)

    expect(h.calls.onSend).not.toHaveBeenCalled()
    expect(h.result.current.phase).toBe('locked')
  })

  it('opens the microphone again if the conversation never took the turn', async () => {
    const h = harness()
    await h.sayALine()
    expect(h.result.current.phase).toBe('locked')

    // The other person never became busy: after the grace period the player
    // is not left locked out for ever.
    await h.quiet(2_500)
    expect(h.result.current.phase).toBe('listening')
    expect(h.calls.startRecording).toHaveBeenCalledTimes(2)
    expect(h.calls.onSend).toHaveBeenCalledOnce()
  })

  it('sends at once on request, and throws an utterance away on request', async () => {
    const h = harness()
    await h.advance(300)
    await h.speak(600)

    act(() => h.result.current.startOver())
    expect(h.calls.cancelRecording).toHaveBeenCalled()
    expect(h.result.current.phase).toBe('listening')

    await h.speak(600)
    act(() => h.result.current.sendNow())
    expect(h.calls.stopRecording).toHaveBeenCalledOnce()
    await h.audio()
    expect(h.calls.onSend).toHaveBeenCalledOnce()
  })
})

describe('useHandsFreeLoop — when words do not come back', () => {
  it('goes back to listening, with a notice, when nothing was said', async () => {
    const h = harness()
    h.stt.answer = { kind: 'empty' }
    await h.sayALine()
    await h.advance(100)

    expect(h.calls.onSend).not.toHaveBeenCalled()
    expect(h.result.current.notice).toBe('not_heard')
    expect(h.result.current.phase).toBe('listening')
    expect(h.calls.startRecording).toHaveBeenCalledTimes(2)
  })

  it('reports a failure, listens again, and clears the report when it works', async () => {
    const h = harness()
    h.stt.answer = { kind: 'failed', message: 'Speech could not be transcribed.' }
    await h.sayALine()
    await h.advance(100)

    expect(h.calls.onProblem).toHaveBeenLastCalledWith('Speech could not be transcribed.')
    expect(h.calls.onSend).not.toHaveBeenCalled()
    expect(h.result.current.phase).toBe('listening')

    h.stt.answer = { kind: 'text', transcript: 'Second try.' }
    await h.speak(800)
    await h.quiet(3_200)
    await h.audio()

    expect(h.calls.onProblem).toHaveBeenLastCalledWith(null)
    expect(h.calls.onSend).toHaveBeenCalledWith('Second try.', expect.anything())
  })

  it('stops listening after two failures in a row, and resumes on request', async () => {
    const h = harness()
    h.stt.answer = { kind: 'failed', message: 'Speech could not be transcribed.' }
    await h.sayALine()
    await h.advance(100)
    await h.speak(800)
    await h.quiet(3_200)
    await h.audio()
    await h.advance(1_000)

    expect(h.result.current.phase).toBe('paused')
    expect(h.result.current.userPaused).toBe(true)
    expect(h.calls.startRecording).toHaveBeenCalledTimes(2)

    act(() => h.result.current.resume())
    await h.advance(100)
    expect(h.result.current.phase).toBe('listening')
  })

  it('treats a transcription that throws as a failure', async () => {
    const h = harness()
    h.calls.transcribe.mockRejectedValueOnce(new Error('boom'))
    await h.sayALine()
    await h.advance(100)

    expect(h.calls.onSend).not.toHaveBeenCalled()
    expect(h.result.current.phase).toBe('listening')
  })

  it('pauses with its own notice when speech-to-text is not installed', async () => {
    const h = harness()
    h.stt.answer = { kind: 'unavailable', message: 'Speech-to-text is not installed.' }
    await h.sayALine()
    await h.advance(1_000)

    expect(h.result.current.phase).toBe('paused')
    expect(h.result.current.notice).toBe('stt_unavailable')
    expect(h.calls.onSend).not.toHaveBeenCalled()
  })
})

describe('useHandsFreeLoop — checking the words first', () => {
  it('holds the words for the player and sends what they confirm', async () => {
    const h = harness({ reviewBeforeSend: true })
    await h.sayALine()

    expect(h.calls.onSend).not.toHaveBeenCalled()
    expect(h.result.current.phase).toBe('reviewing')
    expect(h.result.current.review).toEqual({
      transcript: 'Hello there.',
      language: undefined,
      confidence: undefined,
    })

    act(() => h.result.current.confirmReview('Hello, there!'))

    expect(h.calls.onSend).toHaveBeenCalledOnce()
    expect(h.calls.onSend).toHaveBeenCalledWith('Hello, there!', expect.objectContaining({ transcript: 'Hello there.' }))
    expect(h.result.current.review).toBeNull()
    expect(h.result.current.phase).toBe('locked')
  })

  it('listens again when the words are thrown away', async () => {
    const h = harness({ reviewBeforeSend: true })
    await h.sayALine()

    act(() => h.result.current.discardReview())
    await h.advance(100)

    expect(h.calls.onSend).not.toHaveBeenCalled()
    expect(h.result.current.review).toBeNull()
    expect(h.result.current.phase).toBe('listening')
  })

  it('lets go of the words when the other person starts while they are being checked', async () => {
    const h = harness({ reviewBeforeSend: true })
    await h.sayALine()

    h.rerender({ reviewBeforeSend: true, counterpartBusy: true })
    await h.advance(100)

    expect(h.result.current.review).toBeNull()
    expect(h.result.current.phase).toBe('locked')
    act(() => h.result.current.confirmReview('Too late.'))
    expect(h.calls.onSend).not.toHaveBeenCalled()
  })
})

describe('useHandsFreeLoop — how loud counts as speech', () => {
  it('hears a soft voice in a quiet room when the microphone was never calibrated', async () => {
    // 0.03 is under the stored level of 0.05. In a silent room the level is
    // lowered toward the room, so it still counts.
    const h = harness({}, { calibratedAt: null })
    await h.advance(300)
    await h.quiet(1_000)

    h.level.value = 0.03
    await h.advance(600)

    expect(h.result.current.phase).toBe('hearing')
  })

  it('uses a calibrated level as it is', async () => {
    const h = harness({}, { calibratedAt: '2026-01-01T00:00:00Z' })
    await h.advance(300)
    await h.quiet(1_000)

    h.level.value = 0.03
    await h.advance(600)

    expect(h.result.current.phase).toBe('listening')
  })

  it('uses a level the player set by hand as it is', async () => {
    const h = harness({}, { calibratedAt: null, threshold: 0.1 })
    await h.advance(300)
    await h.quiet(1_000)

    h.level.value = 0.06
    await h.advance(600)

    expect(h.result.current.phase).toBe('listening')
  })
})

describe('useHandsFreeLoop — pausing', () => {
  it('pauses and resumes on request', async () => {
    const h = harness()
    await h.advance(300)

    act(() => h.result.current.togglePause())
    expect(h.result.current.phase).toBe('paused')
    expect(h.result.current.userPaused).toBe(true)
    expect(h.track.enabled).toBe(false)

    await h.speak(5_000)
    expect(h.calls.startRecording).toHaveBeenCalledOnce()

    h.level.value = QUIET
    act(() => h.result.current.togglePause())
    await h.advance(100)
    expect(h.result.current.phase).toBe('listening')
    expect(h.result.current.userPaused).toBe(false)
  })

  it('rests paused after the reply when paused during it', async () => {
    const h = harness({ counterpartBusy: true })
    await h.advance(300)
    act(() => h.result.current.pause())
    expect(h.result.current.userPaused).toBe(true)

    h.rerender({ counterpartBusy: false })
    await h.advance(1_000)

    expect(h.result.current.phase).toBe('paused')
    expect(h.calls.startRecording).not.toHaveBeenCalled()
  })
})

// The microphone can open while the turn before is still being saved: the
// reply is on screen and has been spoken, and the player may answer it. Their
// words then wait for the save. If the save fails, they answer a turn the
// conversation does not hold, and are handed back instead of sent.
describe('useHandsFreeLoop — words waiting for a turn that then failed', () => {
  it('hands held words back, instead of sending them, when that turn fails', async () => {
    const h = harness({ canSend: false })
    await h.sayALine()
    expect(h.result.current.phase).toBe('sending')
    expect(h.calls.onSend).not.toHaveBeenCalled()

    // The save fails. The conversation is idle again and could take a turn.
    h.rerender({ canSend: true, turnFailures: 1 })
    await h.advance(100)

    expect(h.calls.onSend).not.toHaveBeenCalled()
    expect(h.calls.onKeep).toHaveBeenCalledOnce()
    expect(h.calls.onKeep).toHaveBeenCalledWith(
      'Hello there.',
      expect.objectContaining({ transcript: 'Hello there.' }),
    )
    expect(h.result.current.phase).toBe('paused')
    expect(h.result.current.userPaused).toBe(true)
    expect(h.result.current.notice).toBe('kept')
    expect(h.track.enabled).toBe(false)

    // The words are the player's to deal with: nothing listens over that.
    await h.speak(6_000)
    expect(h.calls.startRecording).toHaveBeenCalledOnce()
    expect(h.calls.onSend).not.toHaveBeenCalled()
    expect(h.calls.onKeep).toHaveBeenCalledOnce()
  })

  it('hands them back at once, without waiting for the conversation to be free', async () => {
    const h = harness({ canSend: false })
    await h.sayALine()

    h.rerender({ canSend: false, turnFailures: 1 })
    await h.advance(100)

    expect(h.calls.onKeep).toHaveBeenCalledOnce()
    expect(h.calls.onSend).not.toHaveBeenCalled()
    expect(h.result.current.phase).toBe('paused')
  })

  it('keeps words the player was still saying when the turn failed', async () => {
    const h = harness({ canSend: false })
    await h.advance(300)
    await h.speak(800)
    expect(h.result.current.phase).toBe('hearing')

    // The save fails in the middle of the sentence.
    h.rerender({ canSend: true, turnFailures: 1 })
    await h.speak(400)
    expect(h.result.current.phase).toBe('hearing')
    expect(h.calls.onKeep).not.toHaveBeenCalled()

    await h.quiet(3_200)
    await h.audio()

    expect(h.calls.onSend).not.toHaveBeenCalled()
    expect(h.calls.onKeep).toHaveBeenCalledOnce()
    expect(h.result.current.phase).toBe('paused')
    expect(h.result.current.notice).toBe('kept')
  })

  it('sends words the player began after the failure', async () => {
    const h = harness({ canSend: false })
    await h.advance(300)
    expect(h.result.current.phase).toBe('listening')

    // The save fails while the microphone is open and nothing has been said.
    h.rerender({ canSend: true, turnFailures: 1 })
    await h.advance(100)
    expect(h.result.current.phase).toBe('listening')

    await h.speak(800)
    await h.quiet(3_200)
    await h.audio()

    expect(h.calls.onKeep).not.toHaveBeenCalled()
    expect(h.calls.onSend).toHaveBeenCalledOnce()
    expect(h.result.current.phase).toBe('locked')
  })

  it('does not keep an utterance the player threw away before the failure', async () => {
    const h = harness({ canSend: false })
    await h.advance(300)
    await h.speak(800)
    act(() => h.result.current.startOver())
    expect(h.result.current.phase).toBe('listening')

    h.rerender({ canSend: true, turnFailures: 1 })
    await h.speak(800)
    await h.quiet(3_200)
    await h.audio()

    expect(h.calls.onKeep).not.toHaveBeenCalled()
    expect(h.calls.onSend).toHaveBeenCalledOnce()
  })

  it('listens and sends as usual once the player resumes', async () => {
    const h = harness({ canSend: false })
    await h.sayALine()
    h.rerender({ canSend: true, turnFailures: 1 })
    await h.advance(100)
    expect(h.result.current.notice).toBe('kept')

    act(() => h.result.current.resume())
    await h.advance(100)
    expect(h.result.current.phase).toBe('listening')
    expect(h.result.current.notice).toBe('none')

    h.stt.answer = { kind: 'text', transcript: 'Let me say that again.' }
    await h.speak(800)
    await h.quiet(3_200)
    await h.audio()

    expect(h.calls.onSend).toHaveBeenCalledOnce()
    expect(h.calls.onSend).toHaveBeenCalledWith('Let me say that again.', expect.anything())
    expect(h.calls.onKeep).toHaveBeenCalledOnce()
  })

  it('keeps checked words that were confirmed before the failure', async () => {
    const h = harness({ reviewBeforeSend: true, canSend: false })
    await h.sayALine()
    expect(h.result.current.phase).toBe('reviewing')

    act(() => h.result.current.confirmReview('Hello, there!'))
    expect(h.result.current.phase).toBe('sending')
    expect(h.calls.onSend).not.toHaveBeenCalled()

    h.rerender({ reviewBeforeSend: true, canSend: true, turnFailures: 1 })
    await h.advance(100)

    expect(h.calls.onSend).not.toHaveBeenCalled()
    expect(h.calls.onKeep).toHaveBeenCalledWith('Hello, there!', expect.objectContaining({ transcript: 'Hello there.' }))
    expect(h.result.current.phase).toBe('paused')
  })

  it('sends checked words the player confirms after the failure: that is their choice', async () => {
    const h = harness({ reviewBeforeSend: true, canSend: false })
    await h.sayALine()
    expect(h.result.current.phase).toBe('reviewing')

    h.rerender({ reviewBeforeSend: true, canSend: true, turnFailures: 1 })
    await h.advance(100)
    expect(h.result.current.phase).toBe('reviewing')

    act(() => h.result.current.confirmReview('Hello, there!'))

    expect(h.calls.onKeep).not.toHaveBeenCalled()
    expect(h.calls.onSend).toHaveBeenCalledOnce()
    expect(h.calls.onSend).toHaveBeenCalledWith('Hello, there!', expect.anything())
  })
})

describe('useHandsFreeLoop — a recording that never arrives', () => {
  it('stops waiting for it, says so, and listens again', async () => {
    const h = harness()
    await h.advance(300)
    await h.speak(800)
    await h.quiet(3_200)
    expect(h.calls.stopRecording).toHaveBeenCalledOnce()
    expect(h.result.current.phase).toBe('sending')

    // The recorder never hands anything over.
    await h.quiet(9_000)
    expect(h.result.current.phase).toBe('sending')
    await h.quiet(1_500)

    expect(h.calls.transcribe).not.toHaveBeenCalled()
    expect(h.calls.onSend).not.toHaveBeenCalled()
    expect(h.result.current.notice).toBe('not_heard')
    expect(h.result.current.phase).toBe('listening')
    expect(h.calls.startRecording).toHaveBeenCalledTimes(2)
    // The recording that was closing is thrown away, not left to turn up later.
    expect(h.calls.cancelRecording).toHaveBeenCalled()
  })
})
