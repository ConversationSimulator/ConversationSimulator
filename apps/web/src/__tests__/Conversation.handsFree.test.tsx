// SPDX-License-Identifier: Apache-2.0
//
// A hands-free conversation, end to end on the conversation screen: the real
// screen, the real composer and the real loop, with a microphone whose
// loudness the test sets, a speaker the test can finish, and a clock the test
// moves. What is under test is turn-taking: the microphone opens by itself
// when it is the player's turn, their words are sent by themselves after the
// wait, and from then until the character has finished thinking AND speaking
// the microphone is off.
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, fireEvent, act } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import type {
  HealthResponse,
  ScenarioInfo,
  SessionStartResponse,
  TurnResponse,
  WsEvent,
} from '@convsim/shared'
import type { ApiResult } from '../api/errors'

vi.mock('../hooks/useMicCapture', () => ({
  useMicCapture: vi.fn(),
  MAX_RECORDING_SECONDS: 60,
}))

vi.mock('../hooks/useVad', () => ({
  useVad: vi.fn(),
}))

vi.mock('../api/client', () => ({
  api: {
    startSession: vi.fn(),
    submitTurn: vi.fn(),
    // Asking for a turn by its id, and stopping one (issues #541, #540).
    getTurn: vi.fn(),
    cancelTurn: vi.fn(),
    endSession: vi.fn(),
    generateDebrief: vi.fn(),
    connectSession: vi.fn(),
    getScenario: vi.fn(),
    getSetupInstallStatus: vi.fn(),
    getSessionTranscript: vi.fn(),
    getSession: vi.fn(),
    getRollingSpeeds: vi.fn(),
    getBackchannels: vi.fn(),
  },
  apiClient: {
    health: vi.fn(),
    uploadAudio: vi.fn(),
    vadHealth: vi.fn().mockResolvedValue({}),
    vadCalibrate: vi.fn(),
  },
}))

import Conversation from '../screens/Conversation'
import { api, apiClient } from '../api/client'
import { useMicCapture } from '../hooks/useMicCapture'
import { useVad } from '../hooks/useVad'
import type { UseVadReturn } from '../hooks/useVad'
import { clearTurnSamples } from '../lib/turnEstimate'
import { carMidView } from './fixtures/logicViews'

const mockApi = vi.mocked(api)

// Every message goes out with an id of its own and a way to drop the request
// (issues #541, #540). Tests that are about neither match them with this.
const A_TURN = expect.objectContaining({ turnId: expect.any(String) })
const mockApiClient = vi.mocked(apiClient)

const SESSION_ID = 'sess-handsfree01'
const SCENARIO_ID = 'car-negotiation'
const LOUD = 0.2
const QUIET = 0
// One tick of the hands-free loop.
const STEP_MS = 50

const startResponse: SessionStartResponse = {
  session_id: SESSION_ID,
  state: 'PlayerTurnListening',
  events: [
    {
      event_id: 1,
      session_id: SESSION_ID,
      event_type: 'npc_opening',
      payload: {
        content: 'Welcome in. What brings you by today?',
        visible_state: { trust: 50, patience: 75 },
      },
      created_at: '2026-07-01T00:00:00Z',
    },
  ],
}

function turnResponse(reply: string, state: TurnResponse['state'] = 'PlayerTurnListening'): TurnResponse {
  return {
    session_id: SESSION_ID,
    state,
    events: [
      {
        event_id: 3,
        session_id: SESSION_ID,
        event_type: 'npc_turn',
        payload: {
          content: reply,
          emotion: 'neutral',
          state_delta: {},
          event_flags: [],
          safety: { status: 'ok' },
          ending_type: null,
        },
        created_at: '2026-07-01T00:00:02Z',
      },
    ],
  }
}

function ttsChunk(eventId: number, file: string) {
  return {
    event_id: eventId,
    session_id: SESSION_ID,
    event_type: 'tts_audio_chunk',
    payload: {
      chunk_index: 0,
      total_chunks: 1,
      text: 'A sentence.',
      voice_id: 'af_heart',
      cache_path: `/cache/tts/${file}`,
      error: null,
    },
    created_at: '2026-07-01T00:00:02Z',
  }
}

const scenario = {
  scenario_id: SCENARIO_ID,
  title: 'Buying a used car',
  summary: 'Negotiate the price of a used car.',
  content_rating: 'G',
  pack_id: 'negotiation',
  pack_name: 'Negotiation',
  npc_name: 'Dana',
  player_role: { label: 'Buyer', brief: 'You want the car for less.' },
  difficulty: { default: 'standard', options: {} },
  supported_languages: ['en'],
  duration: { max_turns: 20, soft_time_limit_minutes: 15 },
  state_meters_permitted: true,
  voice_supported: true,
  safety_summary: '',
  estimated_length_label: '10 min',
} as unknown as ScenarioInfo

const health: HealthResponse = {
  status: 'ok',
  version: '0.1.0',
  runtime: {
    llm_ready: true,
    llm_model_name: 'test-model',
    stt_ready: true,
    tts_ready: true,
    tts_voice_name: 'af_heart',
    network_required: false,
  },
}

/** A promise the test settles when it chooses, for a turn the engine is still working on. */
function deferred<T>() {
  let resolve!: (value: T) => void
  const promise = new Promise<T>((r) => {
    resolve = r
  })
  return { promise, resolve }
}

/**
 * A speaker: every sentence the screen plays, and a way to finish it.
 *
 * `currentTime` is how far into the sentence the speaker is. It stands still
 * unless the test moves it, which is what a sentence that never starts, or
 * stops part-way, looks like to the screen.
 */
function spyOnAudio() {
  const created: {
    url: string
    el: {
      play: ReturnType<typeof vi.fn>
      pause: ReturnType<typeof vi.fn>
      onended: (() => void) | null
      volume: number
      currentTime: number
      ended: boolean
    }
  }[] = []
  const spy = vi.spyOn(window, 'Audio').mockImplementation((url?: string) => {
    const el = {
      play: vi.fn().mockResolvedValue(undefined),
      pause: vi.fn(),
      onended: null,
      onerror: null,
      volume: 1,
      currentTime: 0,
      ended: false,
      error: null,
    }
    created.push({ url: url ?? '', el })
    return el as unknown as HTMLAudioElement
  })
  return { created, spy }
}

function setup() {
  const track = { enabled: true, readyState: 'live' }
  const stream = { getAudioTracks: () => [track], getTracks: () => [track] } as unknown as MediaStream
  const level = { value: QUIET }
  const captured: { onAudioReady?: (blob: Blob) => void } = {}
  const mic = {
    permission: 'granted' as const,
    isRecording: false,
    recordingSeconds: 0,
    error: null,
    stream,
    lost: null,
    requestPermission: vi.fn(),
    startRecording: vi.fn(),
    stopRecording: vi.fn(),
    cancelRecording: vi.fn(),
    releaseStream: vi.fn(),
    loseStream: vi.fn(),
  }
  vi.mocked(useMicCapture).mockImplementation((cb) => {
    captured.onAudioReady = cb
    return mic
  })
  const vad: UseVadReturn = {
    settings: { mode: 'ptt', threshold: 0.05, silenceDurationMs: 1500, calibratedAt: '2026-01-01T00:00:00Z' },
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
    readLevel: vi.fn(() => level.value),
    stopLevelMonitor: vi.fn(),
  }
  vi.mocked(useVad).mockReturnValue(vad)

  /**
   * Move the clock, one tick of the loop at a time. React applies what each
   * tick changed before the next one runs, as it does in the app: the screen
   * tells the loop whose turn it is by rendering, so a test that moved the
   * clock in one jump would hold that news back until the jump was over.
   */
  async function advance(ms: number) {
    let left = ms
    do {
      const step = Math.min(STEP_MS, left)
      await act(async () => {
        await vi.advanceTimersByTimeAsync(step)
      })
      left -= step
    } while (left > 0)
  }
  async function speak(ms: number) {
    level.value = LOUD
    await advance(ms)
  }
  async function quiet(ms: number) {
    level.value = QUIET
    await advance(ms)
  }
  /**
   * Move the clock a long way, a second at a time, with the player talking
   * throughout. For stretches in which nothing is meant to change hands.
   */
  async function talkThrough(ms: number) {
    level.value = LOUD
    let left = ms
    while (left > 0) {
      const step = Math.min(1_000, left)
      await act(async () => {
        await vi.advanceTimersByTimeAsync(step)
      })
      left -= step
    }
  }
  /** The recorder hands over what it captured, as it does when it is stopped. */
  async function deliverAudio() {
    await act(async () => {
      captured.onAudioReady?.(new Blob(['audio'], { type: 'audio/webm' }))
      await vi.advanceTimersByTimeAsync(0)
    })
    await advance(STEP_MS)
  }
  /** Say a line: talk, stop, and wait out the three seconds. */
  async function sayALine(transcript: string) {
    mockApiClient.uploadAudio.mockResolvedValueOnce({ ok: true, data: { transcript, status: 'ok' } })
    const stopsBefore = mic.stopRecording.mock.calls.length
    await speak(800)
    await quiet(3_200)
    expect(mic.stopRecording).toHaveBeenCalledTimes(stopsBefore + 1)
    await deliverAudio()
    // Every recording says which conversation it is part of: a price said
    // short is written in full by that conversation's own figures.
    expect(mockApiClient.uploadAudio.mock.lastCall?.[2]).toBe(SESSION_ID)
  }
  return { mic, vad, level, track, advance, speak, quiet, talkThrough, deliverAudio, sayALine }
}

function renderConversation(routeState: Record<string, unknown>) {
  return render(
    <MemoryRouter initialEntries={[{ pathname: `/conversation/${SESSION_ID}`, state: routeState }]}>
      <Routes>
        <Route path="/conversation/:sessionId" element={<Conversation />} />
        <Route path="/debrief/:sessionId" element={<div>Debrief page</div>} />
        <Route path="/library" element={<div>Library page</div>} />
      </Routes>
    </MemoryRouter>,
  )
}

const statusPhase = () => screen.getByTestId('hands-free-status').getAttribute('data-phase')

let wsCallback: ((event: WsEvent) => void) | null = null

function socketEvent(type: string, payload: Record<string, unknown>, seq = 1): WsEvent {
  return { type, seq, session_id: SESSION_ID, ts: '2026-07-01T00:00:00Z', payload } as unknown as WsEvent
}

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  // A test that ends with a reply still being written leaves its message as
  // the session's draft (issue #540), and every test here uses one session id.
  sessionStorage.clear()
  clearTurnSamples()
  wsCallback = null
  mockApi.connectSession.mockImplementation((_id, cb, opts) => {
    wsCallback = cb
    opts?.onStatus?.('open')
    return { close: vi.fn(), cancelTurn: vi.fn() }
  })
  mockApi.getScenario.mockResolvedValue({ ok: true, data: scenario })
  mockApi.getSession.mockResolvedValue({ ok: false, error: { kind: 'network', message: 'not mocked' } } as never)
  mockApi.cancelTurn.mockResolvedValue({
    ok: true,
    data: { session_id: SESSION_ID, cancelled: true, state: 'PlayerTurnListening' },
  })
  // A core from before a turn could be asked for by its id (issue #541):
  // past the deadline the screen reads the transcript instead.
  mockApi.getTurn.mockResolvedValue({
    ok: false,
    error: { kind: 'http-error', message: '404 Not Found', status: 404 },
  })
  mockApi.getRollingSpeeds.mockResolvedValue({
    ok: true,
    data: { runtime_id: 'fake', model_id: null, samples: 0, reading_tps: null, writing_tps: null, first_token_ms: null, first_words_ms: null, total_ms: null },
  })
  mockApi.startSession.mockResolvedValue({ ok: true, data: startResponse })
  mockApiClient.health.mockResolvedValue({ ok: true, data: health })
  mockApiClient.uploadAudio.mockResolvedValue({ ok: true, data: { transcript: null, status: 'unavailable' } })
  vi.useFakeTimers()
})

afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
})

describe('hands-free conversation: whose turn it is', () => {
  it('opens the microphone by itself once the opening line is on screen, when the character has no voice', async () => {
    const { mic, advance } = setup()
    renderConversation({ input_mode: 'hands-free', tts_enabled: false, scenario_id: SCENARIO_ID })
    await advance(600)

    expect(screen.getByText('Welcome in. What brings you by today?')).toBeInTheDocument()
    expect(mic.startRecording).toHaveBeenCalledOnce()
    expect(statusPhase()).toBe('listening')
    expect(screen.getByTestId('hands-free-title')).toHaveTextContent('Your turn')
    expect(screen.getByTestId('hands-free-detail')).toHaveTextContent('Dana answers after 3 s of quiet.')
  })

  it('keeps the microphone off while the opening line is spoken, and opens it when that ends', async () => {
    const { created } = spyOnAudio()
    const { mic, vad, advance, speak, quiet } = setup()
    mockApi.startSession.mockResolvedValue({
      ok: true,
      data: { ...startResponse, events: [...startResponse.events, ttsChunk(10, 'opening.wav')] },
    })
    renderConversation({ input_mode: 'hands-free', tts_enabled: true, scenario_id: SCENARIO_ID })
    await advance(600)

    // Dana is speaking. Talking now does nothing: nothing is recording.
    expect(created).toHaveLength(1)
    await speak(3_000)
    expect(mic.startRecording).not.toHaveBeenCalled()
    expect(vad.startLevelMonitor).not.toHaveBeenCalled()
    expect(statusPhase()).toBe('locked')
    expect(screen.getByTestId('hands-free-title')).toHaveTextContent('Dana’s turn')
    expect(screen.getByTestId('hands-free-mic')).toBeDisabled()
    await quiet(100)

    // She finishes.
    act(() => created[0].el.onended?.())
    // At once: whoever answers straight away is heard from the first word.
    expect(mic.startRecording).toHaveBeenCalledOnce()
    await advance(300)

    expect(mic.startRecording).toHaveBeenCalledOnce()
    expect(statusPhase()).toBe('listening')
  })

  it('does not start a recording from Space while the character is speaking', async () => {
    const { created } = spyOnAudio()
    const { mic, advance } = setup()
    mockApi.startSession.mockResolvedValue({
      ok: true,
      data: { ...startResponse, events: [...startResponse.events, ttsChunk(10, 'opening.wav')] },
    })
    renderConversation({ input_mode: 'hands-free', tts_enabled: true, scenario_id: SCENARIO_ID })
    await advance(600)
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur()

    fireEvent.keyDown(document, { code: 'Space' })
    fireEvent.keyUp(document, { code: 'Space' })
    fireEvent(document, new Event('gamepad-ptt-start'))
    await advance(1_000)

    expect(mic.startRecording).not.toHaveBeenCalled()
    // Nothing interrupted her: the sentence is still playing at full volume.
    expect(created[0].el.pause).not.toHaveBeenCalled()
    expect(created[0].el.volume).toBe(1)
    expect(statusPhase()).toBe('locked')
  })
})

describe('hands-free conversation: a whole turn with nothing pressed', () => {
  it('sends the line, locks the microphone through thinking and speaking, then listens again', async () => {
    const { created } = spyOnAudio()
    const { mic, advance, speak, sayALine, quiet } = setup()
    const turn = deferred<ApiResult<TurnResponse>>()
    mockApi.submitTurn.mockReturnValue(turn.promise)
    renderConversation({ input_mode: 'hands-free', tts_enabled: true, scenario_id: SCENARIO_ID })
    await advance(600)
    expect(statusPhase()).toBe('listening')

    await sayALine('I can do fourteen thousand.')

    // Sent by itself: no review box, nothing typed, nothing pressed.
    expect(mockApi.submitTurn).toHaveBeenCalledOnce()
    expect(mockApi.submitTurn).toHaveBeenCalledWith(SESSION_ID, 'I can do fourteen thousand.', false, A_TURN)
    expect(screen.getByText('I can do fourteen thousand.')).toBeInTheDocument()
    expect(screen.queryByTestId('transcript-review-panel')).not.toBeInTheDocument()
    expect(screen.getByRole('textbox', { name: /your response/i })).toHaveValue('')

    // Dana is thinking. The microphone is off however loudly the player talks.
    await speak(6_000)
    expect(statusPhase()).toBe('locked')
    expect(mic.startRecording).toHaveBeenCalledOnce()
    expect(mockApi.submitTurn).toHaveBeenCalledOnce()

    // Her reply arrives, and she starts to speak it.
    await act(async () => {
      turn.resolve({
        ok: true,
        data: {
          ...turnResponse('Fourteen is a long way under the sticker.'),
          events: [...turnResponse('Fourteen is a long way under the sticker.').events, ttsChunk(20, 'reply.wav')],
        },
      })
      await vi.advanceTimersByTimeAsync(0)
    })
    expect(screen.getByText('Fourteen is a long way under the sticker.')).toBeInTheDocument()
    expect(created).toHaveLength(1)

    // Still her turn: she is speaking.
    await speak(4_000)
    expect(statusPhase()).toBe('locked')
    expect(mic.startRecording).toHaveBeenCalledOnce()
    await quiet(100)

    // She finishes, and it is the player's turn again without a tap.
    act(() => created[0].el.onended?.())
    await advance(400)
    expect(mic.startRecording).toHaveBeenCalledTimes(2)
    expect(statusPhase()).toBe('listening')
    expect(mockApi.submitTurn).toHaveBeenCalledOnce()
  })

  it('does not send a turn when no words were heard, and says so', async () => {
    const { mic, advance, speak, quiet, deliverAudio } = setup()
    mockApiClient.uploadAudio.mockResolvedValue({ ok: true, data: { transcript: '[BLANK_AUDIO]', status: 'ok' } })
    renderConversation({ input_mode: 'hands-free', tts_enabled: false, scenario_id: SCENARIO_ID })
    await advance(600)

    await speak(800)
    await quiet(3_200)
    await deliverAudio()
    await advance(300)

    expect(mockApi.submitTurn).not.toHaveBeenCalled()
    expect(screen.getByTestId('hands-free-notice')).toHaveTextContent(/didn’t catch that/i)
    expect(statusPhase()).toBe('listening')
    expect(mic.startRecording).toHaveBeenCalledTimes(2)
  })

  it('stops for good when the conversation ends', async () => {
    const { mic, vad, advance, speak, sayALine } = setup()
    mockApi.submitTurn.mockResolvedValue({ ok: true, data: turnResponse('We are done here.', 'Ended') })
    renderConversation({ input_mode: 'hands-free', tts_enabled: false, scenario_id: SCENARIO_ID })
    await advance(600)

    await sayALine('Then I will walk.')
    await advance(200)
    expect(mockApi.submitTurn).toHaveBeenCalledOnce()

    // The composer is gone, and the microphone does not come back.
    expect(screen.queryByTestId('hands-free-status')).not.toBeInTheDocument()
    await speak(8_000)
    expect(mic.startRecording).toHaveBeenCalledOnce()
    expect(vad.stopLevelMonitor).toHaveBeenCalled()
    expect(mockApi.submitTurn).toHaveBeenCalledOnce()
  })
})

describe('hands-free conversation: what the screen says of whose turn it is', () => {
  it('says the other person is writing, then speaking, then that it is the player’s turn', async () => {
    const { created } = spyOnAudio()
    const { advance, sayALine } = setup()
    const turn = deferred<ApiResult<TurnResponse>>()
    mockApi.submitTurn.mockReturnValue(turn.promise)
    renderConversation({ input_mode: 'hands-free', tts_enabled: true, scenario_id: SCENARIO_ID })
    await advance(600)
    const underTheTitle = () => screen.getByTestId('conversation-subhead')
    const underTheirName = () => screen.getByTestId('npc-status')
    expect(underTheTitle()).toHaveTextContent('Your turn')
    expect(underTheirName()).toHaveTextContent('Listening')

    // The line is sent. The session's own state does not change until the
    // turn is saved, and the microphone is already off: the screen may not
    // go on saying "Your turn".
    await sayALine('I can do fourteen thousand.')
    expect(statusPhase()).toBe('locked')
    expect(underTheTitle()).toHaveTextContent('Writing a reply')
    expect(underTheirName()).toHaveTextContent('Thinking…')

    // Her reply arrives, and she speaks it.
    await act(async () => {
      turn.resolve({
        ok: true,
        data: {
          ...turnResponse('Fourteen is a long way under the sticker.'),
          events: [...turnResponse('Fourteen is a long way under the sticker.').events, ttsChunk(20, 'reply.wav')],
        },
      })
      await vi.advanceTimersByTimeAsync(0)
    })
    expect(created).toHaveLength(1)
    expect(statusPhase()).toBe('locked')
    expect(underTheTitle()).toHaveTextContent('Speaking')
    expect(underTheirName()).toHaveTextContent('Speaking…')

    // She finishes.
    act(() => created[0].el.onended?.())
    await advance(400)
    expect(statusPhase()).toBe('listening')
    expect(underTheTitle()).toHaveTextContent('Your turn')
    expect(underTheirName()).toHaveTextContent('Listening')
  })

  it('says the other person is speaking while the opening line is spoken', async () => {
    const { created } = spyOnAudio()
    const { advance } = setup()
    mockApi.startSession.mockResolvedValue({
      ok: true,
      data: { ...startResponse, events: [...startResponse.events, ttsChunk(10, 'opening.wav')] },
    })
    renderConversation({ input_mode: 'hands-free', tts_enabled: true, scenario_id: SCENARIO_ID })
    await advance(600)

    expect(created).toHaveLength(1)
    expect(screen.getByTestId('conversation-subhead')).toHaveTextContent('Speaking')
    expect(screen.getByTestId('npc-status')).toHaveTextContent('Speaking…')

    act(() => created[0].el.onended?.())
    await advance(400)
    expect(screen.getByTestId('conversation-subhead')).toHaveTextContent('Your turn')
  })

  it('keeps the status in the foot of the page, with the progress of the turn and the place to type', async () => {
    // The stylesheet holds the foot at the bottom of the window in a
    // hands-free conversation (screens/Conversation.css). It can only do that
    // if the status is inside the foot, and the foot is the page's own child.
    const { advance } = setup()
    renderConversation({ input_mode: 'hands-free', tts_enabled: true, scenario_id: SCENARIO_ID })
    await advance(600)

    const foot = screen.getByTestId('hands-free-status').closest('.conversation-foot') as HTMLElement
    expect(foot).not.toBeNull()
    expect(foot.parentElement).toBe(screen.getByTestId('conversation-page'))
    expect(foot).toContainElement(screen.getByTestId('npc-turn-progress-status'))
    expect(foot).toContainElement(screen.getByRole('textbox', { name: /your response/i }))
    expect(foot).not.toContainElement(screen.getByRole('log'))
  })
})

describe('hands-free conversation: a reply that is spoken while the turn is still being saved', () => {
  it('stays locked until the last sentence has been spoken, then holds the next line until it can be sent', async () => {
    const { created } = spyOnAudio()
    const { mic, advance, speak, sayALine, quiet } = setup()
    const first = deferred<ApiResult<TurnResponse>>()
    const second = deferred<ApiResult<TurnResponse>>()
    mockApi.submitTurn.mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise)
    renderConversation({ input_mode: 'hands-free', tts_enabled: true, scenario_id: SCENARIO_ID })
    await advance(600)

    await sayALine('What is your best price?')
    expect(mockApi.submitTurn).toHaveBeenCalledTimes(1)

    // The reply streams: its words, where its voice will come from, and the
    // end of the line. The turn itself is still being written up.
    act(() => {
      wsCallback?.(socketEvent('npc.token', { text: 'Seventeen five.' }, 1))
      wsCallback?.(
        socketEvent(
          'tts.audio_chunk',
          { chunk_index: 0, text: 'Seventeen five.', voice_id: 'af_heart', cache_path: null, error: null, audio_path: `/sessions/${SESSION_ID}/speech/1/0` },
          2,
        ),
      )
    })
    await advance(100)
    expect(created).toHaveLength(1)
    act(() => {
      wsCallback?.(socketEvent('npc.final', { content: 'Seventeen five.', event_flags: [] }, 3))
    })
    await advance(100)
    expect(screen.getByText('Seventeen five.')).toBeInTheDocument()

    // The line is complete on screen, and typing works again, but Dana is
    // still saying it: the microphone stays off.
    await speak(3_000)
    expect(screen.getByRole('textbox', { name: /your response/i })).toBeEnabled()
    expect(statusPhase()).toBe('locked')
    expect(mic.startRecording).toHaveBeenCalledOnce()
    // And the screen says so: speaking, not still thinking.
    expect(screen.getByTestId('npc-status')).toHaveTextContent('Speaking…')
    expect(screen.getByTestId('conversation-subhead')).toHaveTextContent('Speaking')
    await quiet(100)

    // She finishes. It is the player's turn, though the turn is not saved yet.
    act(() => created[0].el.onended?.())
    await advance(400)
    expect(mic.startRecording).toHaveBeenCalledTimes(2)
    expect(statusPhase()).toBe('listening')
    expect(screen.getByTestId('npc-status')).toHaveTextContent('Listening')
    expect(screen.getByTestId('conversation-subhead')).toHaveTextContent('Your turn')

    // The player answers. Their words wait: they are not queued as a second
    // message behind the turn that is still being saved.
    await sayALine('Sixteen, and I take it today.')
    await advance(1_000)
    expect(mockApi.submitTurn).toHaveBeenCalledTimes(1)
    expect(screen.queryByText(/queued/i)).not.toBeInTheDocument()
    expect(statusPhase()).toBe('sending')

    // The turn is saved, and the held line goes out, once.
    await act(async () => {
      first.resolve({ ok: true, data: turnResponse('Seventeen five.') })
      await vi.advanceTimersByTimeAsync(50)
    })
    expect(mockApi.submitTurn).toHaveBeenCalledTimes(2)
    expect(mockApi.submitTurn).toHaveBeenLastCalledWith(SESSION_ID, 'Sixteen, and I take it today.', false, A_TURN)
    expect(statusPhase()).toBe('locked')

    await speak(5_000)
    expect(mockApi.submitTurn).toHaveBeenCalledTimes(2)
    expect(mic.startRecording).toHaveBeenCalledTimes(2)
  })
})

describe('hands-free conversation: no barge-in', () => {
  it('never reports an interruption, even after a push-to-talk recording that cut in', async () => {
    // Barge-in is on (its default). The player starts in push-to-talk, cuts
    // into the opening line with a recording that comes to nothing, then
    // switches to hands-free. The hands-free turn that follows did not
    // interrupt anyone, and must not say it did.
    const { created } = spyOnAudio()
    const { mic, advance, deliverAudio, sayALine } = setup()
    mockApi.startSession.mockResolvedValue({
      ok: true,
      data: { ...startResponse, events: [...startResponse.events, ttsChunk(10, 'opening.wav')] },
    })
    mockApi.submitTurn.mockReturnValue(new Promise(() => {}))
    renderConversation({ input_mode: 'push-to-talk', tts_enabled: true, scenario_id: SCENARIO_ID })
    await advance(600)
    expect(created).toHaveLength(1)
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur()

    // Push-to-talk over her voice: this is a barge-in, and fades her out.
    fireEvent.keyDown(document, { code: 'Space' })
    expect(mic.startRecording).toHaveBeenCalledOnce()
    await advance(400)
    expect(created[0].el.pause).toHaveBeenCalled()
    fireEvent.keyUp(document, { code: 'Space' })
    // Nothing was heard in that recording, so nothing was sent.
    mockApiClient.uploadAudio.mockResolvedValueOnce({ ok: true, data: { transcript: '', status: 'ok' } })
    await deliverAudio()
    expect(mockApi.submitTurn).not.toHaveBeenCalled()

    // Over to hands-free for the rest of the conversation.
    fireEvent.click(screen.getByRole('button', { name: /push-to-talk is on/i }))
    await advance(600)
    expect(statusPhase()).toBe('listening')
    expect(mic.startRecording).toHaveBeenCalledTimes(2)

    await sayALine('Sorry, go on.')

    expect(mockApi.submitTurn).toHaveBeenCalledOnce()
    expect(mockApi.submitTurn).toHaveBeenCalledWith(SESSION_ID, 'Sorry, go on.', false, A_TURN)
  })

  it('still reports a push-to-talk barge-in, as before', async () => {
    const { created } = spyOnAudio()
    const { mic, advance, deliverAudio } = setup()
    mockApi.startSession.mockResolvedValue({
      ok: true,
      data: { ...startResponse, events: [...startResponse.events, ttsChunk(10, 'opening.wav')] },
    })
    mockApi.submitTurn.mockReturnValue(new Promise(() => {}))
    renderConversation({ input_mode: 'push-to-talk', tts_enabled: true, scenario_id: SCENARIO_ID })
    await advance(600)
    expect(created).toHaveLength(1)
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur()

    fireEvent.keyDown(document, { code: 'Space' })
    expect(mic.startRecording).toHaveBeenCalledOnce()
    await advance(400)
    fireEvent.keyUp(document, { code: 'Space' })
    mockApiClient.uploadAudio.mockResolvedValueOnce({ ok: true, data: { transcript: 'Hold on.', status: 'ok' } })
    await deliverAudio()

    // Sent straight away (no review box), and marked as the interruption it was.
    expect(mockApi.submitTurn).toHaveBeenCalledOnce()
    expect(mockApi.submitTurn).toHaveBeenCalledWith(SESSION_ID, 'Hold on.', true, A_TURN)
  })
})

describe('hands-free conversation: typing still works', () => {
  it('sends a typed line, and locks the microphone for the reply to it', async () => {
    const { mic, advance, speak, quiet } = setup()
    const turn = deferred<ApiResult<TurnResponse>>()
    mockApi.submitTurn.mockReturnValue(turn.promise)
    renderConversation({ input_mode: 'hands-free', tts_enabled: false, scenario_id: SCENARIO_ID })
    await advance(600)
    expect(statusPhase()).toBe('listening')
    expect(mic.startRecording).toHaveBeenCalledOnce()

    const input = screen.getByRole('textbox', { name: /your response/i })
    fireEvent.change(input, { target: { value: 'I would rather type this.' } })
    fireEvent.submit(input.closest('form')!)
    await advance(100)

    expect(mockApi.submitTurn).toHaveBeenCalledWith(SESSION_ID, 'I would rather type this.', false, A_TURN)
    expect(statusPhase()).toBe('locked')
    await speak(4_000)
    expect(mic.startRecording).toHaveBeenCalledOnce()

    await act(async () => {
      turn.resolve({ ok: true, data: turnResponse('Type away.') })
      await vi.advanceTimersByTimeAsync(0)
    })
    await quiet(400)
    expect(statusPhase()).toBe('listening')
    expect(mic.startRecording).toHaveBeenCalledTimes(2)
  })
})

/** The opening line with a voice: one sentence, announced with the session. */
function startWithSpokenOpening() {
  mockApi.startSession.mockResolvedValue({
    ok: true,
    data: { ...startResponse, events: [...startResponse.events, ttsChunk(10, 'opening.wav')] },
  })
}

function streamedSentence(index: number, seq: number): WsEvent {
  return socketEvent(
    'tts.audio_chunk',
    {
      chunk_index: index,
      text: 'A sentence.',
      voice_id: 'af_heart',
      cache_path: null,
      error: null,
      audio_path: `/sessions/${SESSION_ID}/speech/1/${index}`,
    },
    seq,
  )
}

const turnFailure: ApiResult<TurnResponse> = {
  ok: false,
  error: { kind: 'http-error', message: 'The turn could not be saved.', status: 500 },
}

const voiceStoppedNotice = /the voice stopped before the reply was finished/i

// The microphone is off for as long as the character is speaking. A sentence
// that never starts, stops part-way or never ends would hold it off for good,
// so the screen watches the sentence that is playing and, when it has plainly
// stalled, gives the turn to the player and says why.
describe('hands-free conversation: a voice that stalls', () => {
  it('gives the turn back, and says why, when a sentence never starts playing', async () => {
    const { created } = spyOnAudio()
    const { mic, advance, quiet, talkThrough } = setup()
    startWithSpokenOpening()
    renderConversation({ input_mode: 'hands-free', tts_enabled: true, scenario_id: SCENARIO_ID })
    await advance(600)
    expect(created).toHaveLength(1)
    expect(statusPhase()).toBe('locked')

    // The request for the sentence's audio is stuck: nothing plays, nothing
    // ends, nothing fails. Slow is not stalled, so the wait is a long one.
    await talkThrough(98_000)
    expect(statusPhase()).toBe('locked')
    expect(mic.startRecording).not.toHaveBeenCalled()
    expect(created[0].el.pause).not.toHaveBeenCalled()
    expect(screen.queryByTestId('hands-free-notice')).not.toBeInTheDocument()

    await quiet(3_000)
    expect(created[0].el.pause).toHaveBeenCalled()
    expect(statusPhase()).toBe('listening')
    expect(mic.startRecording).toHaveBeenCalledOnce()
    expect(screen.getByTestId('hands-free-title')).toHaveTextContent('Your turn')
    expect(screen.getByTestId('hands-free-notice')).toHaveTextContent(voiceStoppedNotice)
  })

  it('gives the turn back when a sentence stops part-way', async () => {
    const { created } = spyOnAudio()
    const { mic, advance, speak, quiet } = setup()
    startWithSpokenOpening()
    renderConversation({ input_mode: 'hands-free', tts_enabled: true, scenario_id: SCENARIO_ID })
    await advance(600)

    // It plays for three seconds...
    for (let second = 1; second <= 3; second++) {
      created[0].el.currentTime = second
      await speak(1_000)
    }
    expect(statusPhase()).toBe('locked')

    // ...and then stands still. A few seconds is a hiccup, not a stall.
    await speak(7_000)
    expect(statusPhase()).toBe('locked')
    expect(mic.startRecording).not.toHaveBeenCalled()

    await quiet(2_000)
    expect(created[0].el.pause).toHaveBeenCalled()
    expect(statusPhase()).toBe('listening')
    expect(mic.startRecording).toHaveBeenCalledOnce()
    expect(screen.getByTestId('hands-free-notice')).toHaveTextContent(voiceStoppedNotice)
  })

  it('leaves a long sentence alone for as long as it keeps playing', async () => {
    const { created } = spyOnAudio()
    const { mic, advance, quiet, talkThrough } = setup()
    startWithSpokenOpening()
    renderConversation({ input_mode: 'hands-free', tts_enabled: true, scenario_id: SCENARIO_ID })
    await advance(600)

    for (let second = 1; second <= 150; second++) {
      created[0].el.currentTime = second
      await talkThrough(1_000)
    }
    expect(created[0].el.pause).not.toHaveBeenCalled()
    expect(statusPhase()).toBe('locked')
    expect(mic.startRecording).not.toHaveBeenCalled()

    act(() => created[0].el.onended?.())
    await quiet(400)
    expect(statusPhase()).toBe('listening')
    expect(screen.queryByTestId('hands-free-notice')).not.toBeInTheDocument()
  })

  it('moves on when a sentence is over and its ended event never came', async () => {
    const { created } = spyOnAudio()
    const { mic, advance } = setup()
    mockApi.startSession.mockResolvedValue({
      ok: true,
      data: {
        ...startResponse,
        events: [...startResponse.events, ttsChunk(10, 'opening-1.wav'), ttsChunk(11, 'opening-2.wav')],
      },
    })
    renderConversation({ input_mode: 'hands-free', tts_enabled: true, scenario_id: SCENARIO_ID })
    await advance(600)
    expect(created).toHaveLength(1)

    // The first sentence is over, and nothing said so.
    created[0].el.currentTime = 2
    created[0].el.ended = true
    await advance(1_200)

    // The next sentence is spoken: this is not a stall, and nothing is given up.
    expect(created).toHaveLength(2)
    expect(statusPhase()).toBe('locked')
    expect(mic.startRecording).not.toHaveBeenCalled()

    act(() => created[1].el.onended?.())
    await advance(400)
    expect(statusPhase()).toBe('listening')
    expect(screen.queryByTestId('hands-free-notice')).not.toBeInTheDocument()
  })

  it('speaks no more of a reply it gave up on, and speaks the next reply as usual', async () => {
    const { created } = spyOnAudio()
    const { mic, advance, quiet, talkThrough, sayALine } = setup()
    startWithSpokenOpening()
    const turn = deferred<ApiResult<TurnResponse>>()
    mockApi.submitTurn.mockReturnValue(turn.promise)
    renderConversation({ input_mode: 'hands-free', tts_enabled: true, scenario_id: SCENARIO_ID })
    await advance(600)
    await talkThrough(98_000)
    await quiet(3_000)
    expect(statusPhase()).toBe('listening')
    expect(screen.getByTestId('hands-free-notice')).toHaveTextContent(voiceStoppedNotice)

    // Another sentence of the reply that was given up on turns up late. The
    // turn has been handed to the player: it is not spoken over them.
    act(() => wsCallback?.(streamedSentence(1, 1)))
    await quiet(300)
    expect(created).toHaveLength(1)
    expect(statusPhase()).toBe('listening')
    expect(mic.startRecording).toHaveBeenCalledOnce()

    // The player answers, and the reply to that is spoken as any other.
    await sayALine('Are you still there?')
    expect(mockApi.submitTurn).toHaveBeenCalledOnce()
    expect(statusPhase()).toBe('locked')
    expect(screen.queryByTestId('hands-free-notice')).not.toBeInTheDocument()

    await act(async () => {
      turn.resolve({
        ok: true,
        data: {
          ...turnResponse('Sorry about that. I am here.'),
          events: [...turnResponse('Sorry about that. I am here.').events, ttsChunk(20, 'reply.wav')],
        },
      })
      await vi.advanceTimersByTimeAsync(0)
    })
    expect(created).toHaveLength(2)
    await quiet(2_000)
    expect(statusPhase()).toBe('locked')

    act(() => created[1].el.onended?.())
    await quiet(400)
    expect(statusPhase()).toBe('listening')
    expect(screen.queryByTestId('hands-free-notice')).not.toBeInTheDocument()
  })
})

// The core reports the line complete first and announces the voice of its
// last sentence just after. In between, nothing is playing and nothing is
// queued. That must not look like the end of the character's turn.
describe('hands-free conversation: the last sentence of a streamed reply', () => {
  it('keeps the microphone off between the end of the line and its voice being announced', async () => {
    const { created } = spyOnAudio()
    const { mic, advance, speak, quiet, sayALine } = setup()
    mockApi.submitTurn.mockReturnValue(new Promise(() => {}))
    renderConversation({ input_mode: 'hands-free', tts_enabled: true, scenario_id: SCENARIO_ID })
    await advance(600)
    await sayALine('What is your best price?')
    expect(mockApi.submitTurn).toHaveBeenCalledOnce()

    act(() => {
      wsCallback?.(socketEvent('npc.token', { text: 'Seventeen five.' }, 1))
      wsCallback?.(socketEvent('npc.final', { content: 'Seventeen five.', event_flags: [] }, 2))
    })
    // The whole line is on screen. Nothing is being spoken yet.
    await speak(300)
    expect(screen.getByText('Seventeen five.')).toBeInTheDocument()
    expect(created).toHaveLength(0)
    expect(statusPhase()).toBe('locked')
    expect(screen.getByTestId('hands-free-title')).toHaveTextContent('Dana’s turn')
    expect(mic.startRecording).toHaveBeenCalledOnce()

    // Its voice is announced, and she says it.
    act(() => wsCallback?.(streamedSentence(0, 3)))
    await speak(3_000)
    expect(created).toHaveLength(1)
    expect(statusPhase()).toBe('locked')
    expect(mic.startRecording).toHaveBeenCalledOnce()

    act(() => created[0].el.onended?.())
    await quiet(400)
    expect(statusPhase()).toBe('listening')
    expect(mic.startRecording).toHaveBeenCalledTimes(2)
  })

  it('opens the microphone a moment after the line when no voice comes for it', async () => {
    const { created } = spyOnAudio()
    const { mic, advance, quiet, sayALine } = setup()
    mockApi.submitTurn.mockReturnValue(new Promise(() => {}))
    renderConversation({ input_mode: 'hands-free', tts_enabled: true, scenario_id: SCENARIO_ID })
    await advance(600)
    await sayALine('What is your best price?')

    act(() => {
      wsCallback?.(socketEvent('npc.token', { text: 'Seventeen five.' }, 1))
      wsCallback?.(socketEvent('npc.final', { content: 'Seventeen five.', event_flags: [] }, 2))
    })
    await quiet(400)
    expect(statusPhase()).toBe('locked')

    // The voice failed for this line: there is nothing to wait for.
    await quiet(600)
    expect(created).toHaveLength(0)
    expect(statusPhase()).toBe('listening')
    expect(mic.startRecording).toHaveBeenCalledTimes(2)
  })

  it('does not wait at all when the character has no voice', async () => {
    const { mic, advance, quiet, sayALine } = setup()
    mockApi.submitTurn.mockReturnValue(new Promise(() => {}))
    renderConversation({ input_mode: 'hands-free', tts_enabled: false, scenario_id: SCENARIO_ID })
    await advance(600)
    await sayALine('What is your best price?')

    act(() => {
      wsCallback?.(socketEvent('npc.token', { text: 'Seventeen five.' }, 1))
      wsCallback?.(socketEvent('npc.final', { content: 'Seventeen five.', event_flags: [] }, 2))
    })
    await quiet(350)

    expect(statusPhase()).toBe('listening')
    expect(mic.startRecording).toHaveBeenCalledTimes(2)
  })
})

// The player may answer while the turn before is still being saved. If that
// save then fails, what they said answers a turn the conversation does not
// hold. It is not sent, and it is not thrown away.
describe('hands-free conversation: a turn that fails while the next line is waiting', () => {
  /** A first turn whose reply is on screen and whose save is still out. */
  async function replyOnScreenWhileSaving(tools: ReturnType<typeof setup>) {
    const first = deferred<ApiResult<TurnResponse>>()
    mockApi.submitTurn.mockReturnValueOnce(first.promise)
    renderConversation({ input_mode: 'hands-free', tts_enabled: false, scenario_id: SCENARIO_ID })
    await tools.advance(600)
    await tools.sayALine('What is your best price?')
    act(() => {
      wsCallback?.(socketEvent('npc.token', { text: 'Seventeen five.' }, 1))
      wsCallback?.(socketEvent('npc.final', { content: 'Seventeen five.', event_flags: [] }, 2))
    })
    await tools.quiet(400)
    expect(statusPhase()).toBe('listening')
    return first
  }

  it('does not send the held line into the failed turn: it goes back to the player', async () => {
    const tools = setup()
    const { mic, advance, speak, quiet, sayALine } = tools
    const first = await replyOnScreenWhileSaving(tools)

    await sayALine('Sixteen, and I take it today.')
    await quiet(500)
    expect(statusPhase()).toBe('sending')
    expect(mockApi.submitTurn).toHaveBeenCalledTimes(1)

    // The save fails.
    await act(async () => {
      first.resolve(turnFailure)
      await vi.advanceTimersByTimeAsync(50)
    })
    await quiet(300)

    expect(mockApi.submitTurn).toHaveBeenCalledTimes(1)
    const input = screen.getByRole('textbox', { name: /your response/i })
    expect(input).toHaveValue('Sixteen, and I take it today.')
    expect(statusPhase()).toBe('paused')
    expect(screen.getByTestId('hands-free-notice')).toHaveTextContent(/your words were not sent/i)
    expect(screen.getByRole('alert')).toBeInTheDocument()

    // Nothing is heard, and nothing is sent, until the player decides.
    await speak(6_000)
    expect(mic.startRecording).toHaveBeenCalledTimes(2)
    expect(mockApi.submitTurn).toHaveBeenCalledTimes(1)

    // They send the words: an ordinary turn, with the microphone off for its reply.
    mockApi.submitTurn.mockReturnValueOnce(new Promise(() => {}))
    fireEvent.submit(input.closest('form')!)
    await advance(300)
    expect(mockApi.submitTurn).toHaveBeenCalledTimes(2)
    expect(mockApi.submitTurn).toHaveBeenLastCalledWith(SESSION_ID, 'Sixteen, and I take it today.', false, A_TURN)
    expect(input).toHaveValue('')
    expect(statusPhase()).toBe('locked')
    expect(screen.queryByTestId('hands-free-notice')).not.toBeInTheDocument()
  })

  it('keeps a line the player was still saying when the turn failed', async () => {
    const tools = setup()
    const { speak, quiet, deliverAudio } = tools
    const first = await replyOnScreenWhileSaving(tools)

    await speak(800)
    expect(statusPhase()).toBe('hearing')
    await act(async () => {
      first.resolve(turnFailure)
      await vi.advanceTimersByTimeAsync(50)
    })
    // The player is not cut off: they finish the sentence.
    await speak(600)
    expect(statusPhase()).toBe('hearing')

    mockApiClient.uploadAudio.mockResolvedValueOnce({ ok: true, data: { transcript: 'Sixteen, then.', status: 'ok' } })
    await quiet(3_200)
    await deliverAudio()
    await quiet(300)

    expect(mockApi.submitTurn).toHaveBeenCalledTimes(1)
    expect(screen.getByRole('textbox', { name: /your response/i })).toHaveValue('Sixteen, then.')
    expect(statusPhase()).toBe('paused')
  })

  it('sends a line as usual when the player starts it after the failure', async () => {
    const tools = setup()
    const { quiet, sayALine } = tools
    const first = await replyOnScreenWhileSaving(tools)

    await act(async () => {
      first.resolve(turnFailure)
      await vi.advanceTimersByTimeAsync(50)
    })
    await quiet(300)
    expect(statusPhase()).toBe('listening')

    mockApi.submitTurn.mockReturnValueOnce(new Promise(() => {}))
    await sayALine('Let me ask that again.')

    expect(mockApi.submitTurn).toHaveBeenCalledTimes(2)
    expect(mockApi.submitTurn).toHaveBeenLastCalledWith(SESSION_ID, 'Let me ask that again.', false, A_TURN)
    expect(statusPhase()).toBe('locked')
  })

  it('hands back a typed message that was queued, and does not stay locked', async () => {
    const tools = setup()
    const { mic, advance, quiet } = tools
    const first = await replyOnScreenWhileSaving(tools)

    // The player types ahead instead. The message waits for the save.
    const input = screen.getByRole('textbox', { name: /your response/i })
    fireEvent.change(input, { target: { value: 'Sixteen.' } })
    fireEvent.submit(input.closest('form')!)
    await advance(300)
    expect(screen.getByTestId('queued-message')).toHaveTextContent('Sixteen.')
    expect(statusPhase()).toBe('locked')

    await act(async () => {
      first.resolve(turnFailure)
      await vi.advanceTimersByTimeAsync(50)
    })
    await quiet(300)

    // Not sent, not left queued: back in the box, where the player can see it.
    expect(mockApi.submitTurn).toHaveBeenCalledTimes(1)
    expect(screen.queryByTestId('queued-message')).not.toBeInTheDocument()
    expect(input).toHaveValue('Sixteen.')
    // Text in the box holds the microphone off, as typing does. It is the
    // player's turn, not the character's.
    expect(statusPhase()).toBe('paused')

    const recordingsBefore = mic.startRecording.mock.calls.length
    fireEvent.change(input, { target: { value: '' } })
    await quiet(400)
    expect(statusPhase()).toBe('listening')
    expect(mic.startRecording).toHaveBeenCalledTimes(recordingsBefore + 1)
  })
})

// A screen reader speaks through the speakers the microphone listens to, so
// what it says while the microphone is open is recorded, and three seconds
// later it is sent as the player's line.
describe('hands-free conversation: what a screen reader is given to say', () => {
  const LIVE = '[role="status"],[role="alert"],[role="log"],[aria-live]'
  const OPEN = new Set(['listening', 'hearing', 'pausing'])

  /**
   * Everything announced from now on, and whether the microphone was open
   * then: text that is new or changed, in the nearest region that says whether
   * its changes are to be read out.
   */
  function screenReader() {
    const said: { open: boolean; where: string; text: string }[] = []
    const read = (node: Node) => {
      const element = node instanceof Element ? node : node.parentElement
      if (!element?.isConnected) return
      const region = element.closest(LIVE)
      if (!region || region.getAttribute('aria-live') === 'off') return
      const copy = node.cloneNode(true)
      if (copy instanceof Element) copy.querySelectorAll('[aria-live="off"]').forEach((quiet) => quiet.remove())
      const words = (copy.textContent ?? '').trim()
      if (words === '') return
      said.push({
        open: OPEN.has(screen.queryByTestId('hands-free-status')?.getAttribute('data-phase') ?? ''),
        where:
          region.getAttribute('data-testid') ?? region.getAttribute('aria-label') ?? region.getAttribute('role') ?? '',
        text: words,
      })
    }
    const observer = new MutationObserver((records) => {
      const changed = new Set<Node>()
      for (const record of records) {
        if (record.type === 'characterData') changed.add(record.target)
        for (const node of Array.from(record.addedNodes)) {
          changed.add(node)
          // A region that arrives with its words already in it.
          if (node instanceof Element && !node.closest(LIVE)) node.querySelectorAll(LIVE).forEach((r) => changed.add(r))
        }
      }
      changed.forEach(read)
    })
    observer.observe(document.body, { subtree: true, childList: true, characterData: true })
    return {
      said,
      whileOpen: () => said.filter((s) => s.open),
      forget: () => {
        observer.takeRecords()
        said.length = 0
      },
    }
  }

  /** A reply that changes everything a reply can change on the screen. */
  function eventful(content: string): TurnResponse {
    const reply = turnResponse(content)
    const npc = reply.events[0]
    return {
      ...reply,
      events: [
        {
          ...npc,
          payload: {
            ...npc.payload,
            emotion: 'amused',
            event_flags: ['price_named'],
            state_delta: { trust: 5 },
            visible_state: { trust: 55, patience: 75 },
          },
        } as (typeof reply.events)[number],
      ],
    }
  }

  it('is nothing at all while the microphone is open, when the character has a voice', async () => {
    const { created } = spyOnAudio()
    const { advance, quiet, sayALine } = setup()
    mockApi.startSession.mockResolvedValue({
      ok: true,
      data: { ...startResponse, events: [...startResponse.events, ttsChunk(2, 'opening.wav')] },
    })
    const reader = screenReader()
    const turn = deferred<ApiResult<TurnResponse>>()
    mockApi.submitTurn.mockReturnValue(turn.promise)
    renderConversation({ input_mode: 'hands-free', tts_enabled: true, scenario_id: SCENARIO_ID })
    await advance(600)
    expect(statusPhase()).toBe('locked')
    act(() => created[0].el.onended?.())
    await quiet(1_000)
    expect(statusPhase()).toBe('listening')

    await sayALine('I can do fourteen thousand.')
    expect(statusPhase()).toBe('locked')
    const reply = eventful('Fourteen is low.')
    await act(async () => {
      turn.resolve({ ok: true, data: { ...reply, events: [...reply.events, ttsChunk(20, 'reply.wav')] } })
      await vi.advanceTimersByTimeAsync(0)
    })
    await quiet(1_000)
    act(() => created[1].el.onended?.())
    await quiet(1_500)
    expect(statusPhase()).toBe('listening')

    expect(reader.whileOpen()).toEqual([])
    // Whose turn it is was said while it was off, ahead of time.
    expect(reader.said.map((s) => s.text)).toContain(
      'Dana’s turn. Your microphone is off, and opens by itself when they finish.',
    )
  })

  it('is the character’s line, once, when they have no voice, and nothing that follows it', async () => {
    const { advance, quiet, sayALine } = setup()
    const reader = screenReader()
    renderConversation({ input_mode: 'hands-free', tts_enabled: false, scenario_id: SCENARIO_ID })
    await advance(600)
    // With nothing to hear it in, the opening line has to be read out.
    const lines = () => reader.said.filter((s) => s.where === 'Conversation transcript').map((s) => s.text)
    const notLines = () => reader.whileOpen().filter((s) => s.where !== 'Conversation transcript')
    expect(lines()).toEqual([expect.stringContaining('Welcome in. What brings you by today?')])
    expect(notLines()).toEqual([])

    const turn = deferred<ApiResult<TurnResponse>>()
    mockApi.submitTurn.mockReturnValue(turn.promise)
    await sayALine('I can do fourteen thousand.')
    const line = 'Seventeen five is where I am.'
    act(() => {
      wsCallback?.(socketEvent('npc.token', { text: line }, 1))
      wsCallback?.(socketEvent('npc.final', { content: line, event_flags: [] }, 2))
    })
    await quiet(400)
    expect(statusPhase()).toBe('listening')
    expect(lines().pop()).toContain(line)
    expect(notLines()).toEqual([])

    // The turn is saved a moment later: a mood, a flag, meters, a new status.
    // All of it is on the screen, and none of it is read out.
    reader.forget()
    await act(async () => {
      turn.resolve({ ok: true, data: eventful(line) })
      await vi.advanceTimersByTimeAsync(0)
    })
    await quiet(1_500)
    expect(screen.getByRole('log')).toHaveTextContent(/amused/)
    expect(statusPhase()).toBe('listening')
    expect(reader.said).toEqual([])
  })

  it('is nothing about a recording that came to nothing: that is on the screen', async () => {
    const { advance, speak, quiet, deliverAudio } = setup()
    renderConversation({ input_mode: 'hands-free', tts_enabled: false, scenario_id: SCENARIO_ID })
    await advance(600)
    const reader = screenReader()

    mockApiClient.uploadAudio.mockResolvedValueOnce({ ok: true, data: { transcript: '[BLANK_AUDIO]', status: 'ok' } })
    await speak(800)
    await quiet(3_200)
    await deliverAudio()
    await advance(400)
    expect(screen.getByTestId('hands-free-notice')).toHaveTextContent('Didn’t catch that. Say it again.')

    mockApiClient.uploadAudio.mockResolvedValueOnce({ ok: true, data: { transcript: null, status: 'error' } })
    await speak(800)
    await quiet(3_200)
    await deliverAudio()
    await advance(400)
    expect(screen.getByText(/could not be transcribed/i)).toBeInTheDocument()
    expect(statusPhase()).toBe('listening')

    expect(reader.whileOpen()).toEqual([])
  })

  it('is everything, as before, in push-to-talk, where nothing listens by itself', async () => {
    const { advance } = setup()
    mockApi.submitTurn.mockResolvedValue({ ok: true, data: eventful('Fourteen is low.') })
    renderConversation({ input_mode: 'push-to-talk', tts_enabled: false, scenario_id: SCENARIO_ID })
    await advance(600)
    const reader = screenReader()
    const input = screen.getByRole('textbox', { name: /your response/i })
    fireEvent.change(input, { target: { value: 'I can do fourteen thousand.' } })
    fireEvent.submit(input.closest('form')!)
    await advance(1_000)

    const where = new Set(reader.said.map((s) => s.where))
    expect(where).toContain('Conversation transcript')
    expect(where).toContain('npc-turn-progress-status')
    expect(reader.said.map((s) => s.text)).toContain('Your turn.')
    expect(screen.getByRole('log')).toHaveAttribute('aria-live', 'polite')
  })
})

describe('the keyboard on "Show the rules"', () => {
  async function withRules(inputMode: 'hands-free' | 'push-to-talk') {
    const tools = setup()
    const [opening] = startResponse.events
    mockApi.startSession.mockResolvedValue({
      ok: true,
      data: {
        ...startResponse,
        events: [{ ...opening, payload: { ...opening.payload, logic: carMidView } }],
      } as SessionStartResponse,
    })
    renderConversation({ input_mode: inputMode, tts_enabled: false, scenario_id: SCENARIO_ID })
    await tools.advance(600)
    const summary = screen.getByText('Show the rules')
    return { ...tools, summary }
  }

  it('opens the rules with Space, and leaves listening as it was', async () => {
    const { advance, summary } = await withRules('hands-free')
    summary.focus()
    // True: nothing stopped the browser from acting on it.
    expect(fireEvent.keyDown(summary, { key: ' ', code: 'Space' })).toBe(true)
    await advance(200)
    expect(statusPhase()).toBe('listening')
  })

  it('opens the rules with Enter, and does not send what is being said', async () => {
    const { advance, speak, mic, summary } = await withRules('hands-free')
    await speak(800)
    expect(statusPhase()).toBe('hearing')
    summary.focus()
    expect(fireEvent.keyDown(summary, { key: 'Enter', code: 'Enter' })).toBe(true)
    await advance(100)
    expect(statusPhase()).toBe('hearing')
    expect(mic.stopRecording).not.toHaveBeenCalled()
  })

  it('does not start a push-to-talk recording', async () => {
    const { mic, summary } = await withRules('push-to-talk')
    summary.focus()
    expect(fireEvent.keyDown(summary, { key: ' ', code: 'Space' })).toBe(true)
    expect(mic.startRecording).not.toHaveBeenCalled()
  })

  it('goes back to the conversation after they were opened with the mouse', async () => {
    const { advance, speak, mic, summary } = await withRules('hands-free')
    summary.focus()
    fireEvent.click(summary, { detail: 1 })
    expect(document.activeElement).toBe(document.body)
    await speak(800)
    fireEvent.keyDown(document.body, { key: 'Enter', code: 'Enter' })
    await advance(100)
    expect(mic.stopRecording).toHaveBeenCalledOnce()
  })
})

// Issue #540. Stop is a button and a key; the hands-free loop has to be told
// the turn it was locked for is gone, and a transcript being checked has its
// own use for the key.
describe('stopping a reply, by voice and by key (issue #540)', () => {
  const turnIdSent = () => (mockApi.submitTurn.mock.calls[0]![3] as { turnId: string }).turnId

  it('hands-free: Stop puts the line back in the box and sends nothing more by itself', async () => {
    const { advance, speak, sayALine } = setup()
    mockApi.submitTurn.mockReturnValue(new Promise(() => {}))
    renderConversation({ input_mode: 'hands-free', tts_enabled: false, scenario_id: SCENARIO_ID })
    await advance(600)
    await sayALine('I can do fourteen thousand.')
    expect(mockApi.submitTurn).toHaveBeenCalledOnce()
    expect(statusPhase()).toBe('locked')

    fireEvent.click(screen.getByTestId('npc-turn-stop'))
    await advance(300)

    expect(mockApi.cancelTurn).toHaveBeenCalledWith(SESSION_ID, turnIdSent())
    const input = screen.getByRole('textbox', { name: /your response/i })
    expect(input).toHaveValue('I can do fourteen thousand.')
    expect(screen.getByTestId('stop-notice')).toHaveTextContent(/reply cancelled/i)
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    // The words are the player's to send or change: the loop waits for them.
    expect(statusPhase()).toBe('paused')
    await speak(6_000)
    expect(mockApi.submitTurn).toHaveBeenCalledOnce()

    // Sent from the box, it is an ordinary turn again.
    fireEvent.submit(input.closest('form')!)
    await advance(300)
    expect(mockApi.submitTurn).toHaveBeenCalledTimes(2)
    expect(mockApi.submitTurn).toHaveBeenLastCalledWith(SESSION_ID, 'I can do fourteen thousand.', false, A_TURN)
    expect(statusPhase()).toBe('locked')
  })

  it('leaves Escape to a transcript that is being checked: the review goes, the reply does not', async () => {
    localStorage.setItem('convsim.voice.reviewBeforeSend', 'true')
    const { advance, deliverAudio } = setup()
    const heard = deferred<ApiResult<{ transcript: string | null; status: string }>>()
    mockApiClient.uploadAudio.mockReturnValueOnce(heard.promise as never)
    mockApi.submitTurn.mockReturnValue(new Promise(() => {}))
    renderConversation({ input_mode: 'push-to-talk', tts_enabled: false, scenario_id: SCENARIO_ID })
    await advance(600)

    // A recording is still with speech-to-text when the player types the
    // message instead, and sends that.
    await deliverAudio()
    const input = screen.getByRole('textbox', { name: /your response/i })
    fireEvent.change(input, { target: { value: 'Typed instead.' } })
    fireEvent.submit(input.closest('form')!)
    await advance(100)
    expect(mockApi.submitTurn).toHaveBeenCalledOnce()
    expect(document.activeElement).toBe(screen.getByTestId('npc-turn-stop'))

    // The transcript arrives while the reply is being written.
    await act(async () => {
      heard.resolve({ ok: true, data: { transcript: 'What I said.', status: 'ok' } })
      await vi.advanceTimersByTimeAsync(0)
    })
    await advance(100)
    const review = screen.getByRole('textbox', { name: /edit transcript/i })
    // The keyboard is in the transcript, and Stop does not take it back.
    expect(document.activeElement).toBe(review)

    fireEvent.keyDown(review, { key: 'Escape' })
    await advance(100)

    expect(screen.queryByTestId('transcript-review-panel')).not.toBeInTheDocument()
    expect(mockApi.cancelTurn).not.toHaveBeenCalled()
    expect(screen.getByTestId('npc-turn-stop')).toBeInTheDocument()
    expect(screen.getByText('Typed instead.')).toBeInTheDocument()

    // With the transcript gone the key is Stop's again, and so is the keyboard.
    expect(document.activeElement).toBe(screen.getByTestId('npc-turn-stop'))
    fireEvent.keyDown(document.activeElement!, { key: 'Escape' })
    expect(mockApi.cancelTurn).toHaveBeenCalledWith(SESSION_ID, turnIdSent())
  })
})
