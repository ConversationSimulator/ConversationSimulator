// SPDX-License-Identifier: Apache-2.0
//
// A turn that goes wrong, and a reply the player does not want.
//
// Issue #541: every message goes out under an id of its own, so the same
// message sent twice is one turn; a turn that fails gives the player their
// words back and a "Try again" that sends them as the same turn; and past the
// deadline the core is asked for the turn by that id.
//
// Issue #540: Stop ends a reply that is being written and leaves nothing of
// it; "End session" works during a reply, after asking; and leaving the
// screen mid-reply stops it and keeps the words as a draft.
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, fireEvent, waitFor, act, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import Conversation from '../screens/Conversation'
import type {
  HealthResponse,
  SessionStartResponse,
  TurnLookupResponse,
  TurnResponse,
  WsEvent,
} from '@convsim/shared'
import type { ApiError, ApiResult } from '../api/errors'

vi.mock('../api/client', () => ({
  api: {
    startSession: vi.fn(),
    submitTurn: vi.fn(),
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
  },
  apiClient: {
    health: vi.fn(),
    uploadAudio: vi.fn(),
    vadHealth: vi.fn().mockResolvedValue({}),
    vadCalibrate: vi.fn(),
  },
}))

// The same two functions on every render, as the real hook gives: the screen
// lists them as dependencies.
const mockUnlock = vi.fn<(name: string) => Promise<boolean>>(() => Promise.resolve(false))
const mockIncrementStat = vi.fn<(name: string) => Promise<boolean>>(() => Promise.resolve(false))
vi.mock('../hooks/useSteamAchievements', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../hooks/useSteamAchievements')>()),
  useSteamAchievements: () => ({ unlock: mockUnlock, incrementStat: mockIncrementStat }),
}))

import { api, apiClient } from '../api/client'
import { clearTurnSamples, readTurnSamples } from '../lib/turnEstimate'

const mockApi = vi.mocked(api)
const mockApiClient = vi.mocked(apiClient)

const SESSION_ID = 'sess-turns0001'
const MODEL_NAME = 'test-model-7b'
const OPENING = 'Thanks for coming in. Tell me about yourself.'
const REPLY = 'Hello there. I am a simulated NPC.'
const DRAFT_KEY = `convsim.turnDraft.${SESSION_ID}`
// When the screen stops trusting the request and asks the core instead.
const DEADLINE_MS = 300_000
// How often it asks again.
const ASK_AGAIN_MS = 15_000

const startResponse: SessionStartResponse = {
  session_id: SESSION_ID,
  state: 'PlayerTurnListening',
  events: [
    {
      event_id: 1,
      session_id: SESSION_ID,
      event_type: 'npc_opening',
      payload: {
        content: OPENING,
        visible_state: { trust: 50, patience: 75, rapport: 50, openness: 50, objective_progress: 0 },
      },
      created_at: '2026-07-01T00:00:00Z',
    },
  ],
}

function turnResponse(over: Partial<TurnResponse> = {}, npc: Record<string, unknown> = {}): TurnResponse {
  return {
    session_id: SESSION_ID,
    state: 'PlayerTurnListening',
    events: [
      {
        event_id: 2,
        session_id: SESSION_ID,
        event_type: 'player_turn',
        payload: { content: 'My answer.' },
        created_at: '2026-07-01T00:00:01Z',
      },
      {
        event_id: 3,
        session_id: SESSION_ID,
        event_type: 'npc_turn',
        payload: {
          content: REPLY,
          emotion: 'neutral',
          state_delta: {},
          event_flags: [],
          safety: { status: 'ok' },
          ending_type: null,
          ...npc,
        },
        created_at: '2026-07-01T00:00:02Z',
      },
    ],
    ...over,
  }
}

const health: HealthResponse = {
  status: 'ok',
  version: '0.1.0',
  runtime: {
    llm_ready: true,
    llm_model_name: MODEL_NAME,
    stt_ready: false,
    tts_ready: false,
    tts_voice_name: null,
    network_required: false,
  },
}

/** The core's own words for a turn that left nothing behind. */
const TIMED_OUT: ApiError = {
  kind: 'http-error',
  status: 504,
  code: 'TURN_TIMEOUT',
  message: 'The AI engine stopped responding partway through its reply.',
}
const NOT_RUNNING: ApiError = {
  kind: 'http-error',
  status: 503,
  code: 'RUNTIME_UNAVAILABLE',
  message: 'The AI engine is not reachable.',
}
const STOPPED: ApiError = {
  kind: 'http-error',
  status: 409,
  code: 'TURN_STOPPED',
  message: 'The reply was stopped. Nothing was recorded.',
}

function failed(error: ApiError): ApiResult<TurnResponse> {
  return { ok: false, error }
}

function renderConversation(routeState?: Record<string, unknown>) {
  return render(
    <MemoryRouter
      initialEntries={[
        routeState
          ? { pathname: `/conversation/${SESSION_ID}`, state: routeState }
          : `/conversation/${SESSION_ID}`,
      ]}
    >
      <Routes>
        <Route path="/conversation/:sessionId" element={<Conversation />} />
        <Route path="/debrief/:sessionId" element={<div>Debrief page</div>} />
        <Route path="/library" element={<div>Library page</div>} />
      </Routes>
    </MemoryRouter>,
  )
}

/** The socket this screen is on: what the core sends down it, and what the screen sends up. */
function connectWith() {
  let wsCallback: ((event: WsEvent) => void) | null = null
  const conn = { close: vi.fn(), cancelTurn: vi.fn().mockReturnValue(true) }
  mockApi.connectSession.mockImplementation((_id, cb) => {
    wsCallback = cb
    return conn
  })
  return { conn, fire: (event: WsEvent) => act(() => wsCallback?.(event)) }
}

function ev(type: string, payload: Record<string, unknown>, seq = 1): WsEvent {
  return { type, seq, session_id: SESSION_ID, ts: '2026-07-01T00:01:00Z', payload } as unknown as WsEvent
}

/** A request the test answers when it chooses. */
function pendingTurn() {
  let answer: (r: ApiResult<TurnResponse>) => void = () => {}
  const promise = new Promise<ApiResult<TurnResponse>>((resolve) => {
    answer = resolve
  })
  return { promise, answer: (r: ApiResult<TurnResponse>) => answer(r) }
}

const box = () => screen.getByRole('textbox', { name: /your response/i }) as HTMLInputElement

async function opened() {
  await waitFor(() => expect(screen.getByText(OPENING)).toBeInTheDocument())
  await waitFor(() => expect(box()).not.toBeDisabled())
}

function send(text: string) {
  fireEvent.change(box(), { target: { value: text } })
  fireEvent.click(screen.getByRole('button', { name: /submit/i }))
}

/** What the nth message went out with: its id, and the handle that drops the request. */
function sent(n: number): { turnId: string; signal: AbortSignal } {
  return mockApi.submitTurn.mock.calls[n]![3] as { turnId: string; signal: AbortSignal }
}

/** The rows of the conversation that are the other person's replies. */
const replyRows = (text: string) => screen.queryAllByText(text)

beforeEach(() => {
  vi.clearAllMocks()
  // Answers a test queued and did not use must not be the next test's.
  mockApi.submitTurn.mockReset()
  localStorage.clear()
  sessionStorage.clear()
  clearTurnSamples()
  mockApi.connectSession.mockReturnValue({ close: vi.fn(), cancelTurn: vi.fn() })
  mockApi.startSession.mockResolvedValue({ ok: true, data: startResponse })
  mockApi.getScenario.mockResolvedValue({ ok: true, data: null } as never)
  mockApi.getSession.mockResolvedValue({ ok: false, error: { kind: 'network', message: 'not mocked' } } as never)
  mockApi.getRollingSpeeds.mockResolvedValue({
    ok: true,
    data: { runtime_id: 'fake', model_id: null, samples: 0, reading_tps: null, writing_tps: null, first_token_ms: null, first_words_ms: null, total_ms: null },
  })
  mockApi.getTurn.mockResolvedValue({
    ok: true,
    data: { session_id: SESSION_ID, turn_id: 'unset', status: 'in_flight', response: null },
  })
  mockApi.cancelTurn.mockResolvedValue({
    ok: true,
    data: { session_id: SESSION_ID, cancelled: true, state: 'PlayerTurnListening' },
  })
  mockApi.endSession.mockResolvedValue({
    ok: true,
    data: { session_id: SESSION_ID, state: 'Ended', ending_type: 'player_exit' },
  })
  mockApiClient.health.mockResolvedValue({ ok: true, data: health })
  mockApiClient.uploadAudio.mockResolvedValue({ ok: true, data: { transcript: null, status: 'unavailable' } })
})

afterEach(() => {
  vi.useRealTimers()
})

describe('one id for each message (issue #541)', () => {
  it('sends each message under an id of its own, in the form the core accepts', async () => {
    mockApi.submitTurn.mockResolvedValue({ ok: true, data: turnResponse() })
    renderConversation()
    await opened()

    send('First answer.')
    await waitFor(() => expect(replyRows(REPLY)).toHaveLength(1))
    await waitFor(() => expect(box()).not.toBeDisabled())
    send('Second answer.')
    await waitFor(() => expect(mockApi.submitTurn).toHaveBeenCalledTimes(2))

    expect(mockApi.submitTurn.mock.calls[0]!.slice(0, 3)).toEqual([SESSION_ID, 'First answer.', false])
    expect(sent(0).turnId).toMatch(/^[A-Za-z0-9_-]{8,64}$/)
    expect(sent(1).turnId).toMatch(/^[A-Za-z0-9_-]{8,64}$/)
    expect(sent(1).turnId).not.toBe(sent(0).turnId)
    expect(sent(0).signal).toBeInstanceOf(AbortSignal)
  })
})

describe('a turn that fails (issue #541)', () => {
  it('puts the message back in the reply box and sends it again, as the same turn, from "Try again"', async () => {
    mockApi.submitTurn
      .mockResolvedValueOnce(failed(TIMED_OUT))
      .mockResolvedValueOnce({ ok: true, data: turnResponse() })
    renderConversation()
    await opened()
    send('My answer.')

    const card = await screen.findByRole('alert')
    expect(card).toHaveTextContent('The reply took too long')
    expect(card).toHaveTextContent('Your message is back in the box.')
    // The words are where they were typed, and no longer a row of the conversation.
    expect(box()).toHaveValue('My answer.')
    expect(box()).not.toBeDisabled()
    expect(screen.queryByText('My answer.')).not.toBeInTheDocument()

    fireEvent.click(within(card).getByRole('button', { name: 'Try again' }))

    await waitFor(() => expect(mockApi.submitTurn).toHaveBeenCalledTimes(2))
    expect(mockApi.submitTurn.mock.calls[1]!.slice(0, 3)).toEqual([SESSION_ID, 'My answer.', false])
    expect(sent(1).turnId).toBe(sent(0).turnId)
    await waitFor(() => expect(screen.getByText(REPLY)).toBeInTheDocument())
    // Sent from the card, so it has left the box: it is not there to send twice.
    expect(box()).toHaveValue('')
    expect(screen.getAllByText('My answer.')).toHaveLength(1)
    // One turn: the message and its reply share the number, and there is no second.
    expect(screen.getAllByText('Turn 1')).toHaveLength(2)
    expect(screen.queryByText('Turn 2')).not.toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('keeps the id when the same words are sent again from the box, and not when they are changed', async () => {
    mockApi.submitTurn
      .mockResolvedValueOnce(failed(NOT_RUNNING))
      .mockResolvedValueOnce(failed(NOT_RUNNING))
      .mockResolvedValueOnce({ ok: true, data: turnResponse() })
    renderConversation()
    await opened()
    send('My answer.')
    await screen.findByRole('alert')

    // The words are in the box already; the player presses Send.
    fireEvent.click(screen.getByRole('button', { name: /submit/i }))
    await waitFor(() => expect(mockApi.submitTurn).toHaveBeenCalledTimes(2))
    expect(sent(1).turnId).toBe(sent(0).turnId)

    // Different words are a different message.
    await screen.findByRole('alert')
    await waitFor(() => expect(box()).toHaveValue('My answer.'))
    send('A better answer.')
    await waitFor(() => expect(mockApi.submitTurn).toHaveBeenCalledTimes(3))
    expect(sent(2).turnId).not.toBe(sent(0).turnId)
  })

  it.each([
    ['a reply that timed out', TIMED_OUT, 'The reply took too long'],
    ['a model that is not running', NOT_RUNNING, 'The model is not running'],
  ])('says what happened for %s, in its own words, with the core’s account under them', async (_what, error, title) => {
    mockApi.submitTurn.mockResolvedValue(failed(error))
    renderConversation()
    await opened()
    send('My answer.')

    const card = await screen.findByRole('alert')
    expect(card).toHaveTextContent(title)
    expect(card).not.toHaveTextContent('Request failed')
    // The core wrote what it saw and what to try; that stays the cause.
    expect(card).toHaveTextContent(error.message)
    expect(card).toHaveTextContent('Your message is back in the box.')
    expect(within(card).getByRole('button', { name: 'Try again' })).toBeInTheDocument()
  })

  it('treats a reply the core stopped as stopped, not as an error', async () => {
    // The session was ended elsewhere, or nobody was left waiting: every
    // request attached to the turn is answered 409 TURN_STOPPED.
    mockApi.submitTurn.mockResolvedValue(failed(STOPPED))
    renderConversation()
    await opened()
    send('My answer.')

    await waitFor(() =>
      expect(screen.getByTestId('stop-notice')).toHaveTextContent(
        'Reply cancelled. Your message is back in the box.',
      ),
    )
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(box()).toHaveValue('My answer.')
    expect(screen.queryByText('My answer.')).not.toBeInTheDocument()
    // The core stopped it; there is nothing to ask it to stop.
    expect(mockApi.cancelTurn).not.toHaveBeenCalled()
  })

  it('does not time a turn the core answers from its record, or show it twice', async () => {
    // The first try's answer was lost on the way; the turn had been saved.
    // The second try, under the same id, is answered from the record.
    const fromRecord = pendingTurn()
    const written = pendingTurn()
    mockApi.submitTurn
      .mockResolvedValueOnce(failed({ kind: 'network', message: 'Failed to fetch' }))
      .mockReturnValueOnce(fromRecord.promise)
      .mockReturnValueOnce(written.promise)
    vi.useFakeTimers({ shouldAdvanceTime: true })
    renderConversation()
    await opened()
    send('My answer.')
    const card = await screen.findByRole('alert')
    fireEvent.click(within(card).getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(mockApi.submitTurn).toHaveBeenCalledTimes(2))
    await vi.advanceTimersByTimeAsync(20_000)
    await act(async () => {
      fromRecord.answer({ ok: true, data: turnResponse({ turn_id: sent(1).turnId, replayed: true }) })
      await Promise.resolve()
    })

    await waitFor(() => expect(replyRows(REPLY)).toHaveLength(1))
    expect(screen.getAllByText('My answer.')).toHaveLength(1)
    expect(screen.getAllByText('Turn 1')).toHaveLength(2)
    expect(screen.queryByText('Turn 2')).not.toBeInTheDocument()
    // Reading a record back says nothing about how long a reply takes.
    expect(readTurnSamples(MODEL_NAME)).toEqual([])

    // A reply that is written now is timed, as ever.
    await waitFor(() => expect(box()).not.toBeDisabled())
    send('Second answer.')
    await waitFor(() => expect(mockApi.submitTurn).toHaveBeenCalledTimes(3))
    await vi.advanceTimersByTimeAsync(20_000)
    await act(async () => {
      written.answer({ ok: true, data: turnResponse({ turn_id: sent(2).turnId, replayed: false }) })
      await Promise.resolve()
    })
    await waitFor(() => expect(replyRows(REPLY)).toHaveLength(2))
    expect(readTurnSamples(MODEL_NAME)).toHaveLength(1)
  })
})

describe('a reply that is late (issue #541)', () => {
  function lookup(status: TurnLookupResponse['status'], response: TurnResponse | null = null) {
    return (_sessionId: string, turnId: string): Promise<ApiResult<TurnLookupResponse>> =>
      Promise.resolve({ ok: true, data: { session_id: SESSION_ID, turn_id: turnId, status, response } })
  }

  async function sendAndWait(ms: number) {
    renderConversation()
    await opened()
    send('My answer.')
    await waitFor(() => expect(screen.getByText('My answer.')).toBeInTheDocument())
    await vi.advanceTimersByTimeAsync(ms)
  }

  it('asks the core for the turn by its id, and takes what it saved as the turn', async () => {
    mockApi.submitTurn.mockReturnValue(new Promise(() => {}))
    mockApi.getTurn.mockImplementation(
      lookup('committed', turnResponse({ replayed: true }, { emotion: 'impressed' })),
    )
    vi.useFakeTimers({ shouldAdvanceTime: true })
    await sendAndWait(DEADLINE_MS)

    await waitFor(() => expect(screen.getByText(REPLY)).toBeInTheDocument())
    expect(mockApi.getTurn).toHaveBeenCalledWith(SESSION_ID, sent(0).turnId)
    // The stored result is applied whole, as the request's own answer is.
    expect(screen.getByTestId('npc-emotion')).toHaveTextContent(/impressed/i)
    expect(replyRows(REPLY)).toHaveLength(1)
    expect(screen.getAllByText('My answer.')).toHaveLength(1)
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(box()).not.toBeDisabled()
    // A core that answers the question is not asked for its transcript.
    expect(mockApi.getSessionTranscript).not.toHaveBeenCalled()
    // Found by asking, so the wait measured the asking, not the model.
    expect(readTurnSamples(MODEL_NAME)).toEqual([])
  })

  it('goes on waiting while the core says the turn is still being written', async () => {
    mockApi.submitTurn.mockReturnValue(new Promise(() => {}))
    mockApi.getTurn.mockImplementation(lookup('in_flight'))
    vi.useFakeTimers({ shouldAdvanceTime: true })
    await sendAndWait(DEADLINE_MS + 3 * ASK_AGAIN_MS)

    expect(mockApi.getTurn.mock.calls.length).toBeGreaterThanOrEqual(3)
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(screen.getByTestId('npc-turn-progress')).toBeInTheDocument()
    expect(screen.getByText('My answer.')).toBeInTheDocument()

    mockApi.getTurn.mockImplementation(lookup('committed', turnResponse({ replayed: true })))
    await vi.advanceTimersByTimeAsync(ASK_AGAIN_MS)
    await waitFor(() => expect(screen.getByText(REPLY)).toBeInTheDocument())
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('ends as a reply that took too long when the core holds no such turn, and can be sent again', async () => {
    mockApi.submitTurn.mockReturnValueOnce(new Promise(() => {}))
    mockApi.getTurn.mockImplementation(lookup('unknown'))
    vi.useFakeTimers({ shouldAdvanceTime: true })
    await sendAndWait(DEADLINE_MS)

    const card = await screen.findByRole('alert')
    // The screen's own verdict reads as the core's timeout does.
    expect(card).toHaveTextContent('The reply took too long')
    expect(card).toHaveTextContent('The model did not finish the reply in time. Nothing was recorded.')
    expect(card).toHaveTextContent('Your message is back in the box.')
    expect(screen.queryByText('My answer.')).not.toBeInTheDocument()
    expect(box()).toHaveValue('My answer.')

    mockApi.submitTurn.mockResolvedValueOnce({ ok: true, data: turnResponse() })
    fireEvent.click(within(card).getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(mockApi.submitTurn).toHaveBeenCalledTimes(2))
    expect(sent(1).turnId).toBe(sent(0).turnId)
    await waitFor(() => expect(screen.getByText(REPLY)).toBeInTheDocument())
  })

  it('shows the line as it was saved, once, when the socket had already shown it', async () => {
    // The conversation ended on a question, so the core added a closing line
    // to what it saved. The socket showed the line without it.
    const { fire } = connectWith()
    const saved = 'Is that your final word? Then we are done here.'
    mockApi.submitTurn.mockReturnValue(new Promise(() => {}))
    mockApi.getTurn.mockImplementation(
      lookup('committed', turnResponse({ replayed: true }, { content: saved, closing_line: null })),
    )
    vi.useFakeTimers({ shouldAdvanceTime: true })
    renderConversation()
    await opened()
    send('My answer.')
    fire(ev('npc.token', { text: 'Is that your final word?' }, 1))
    fire(ev('npc.final', { content: 'Is that your final word?' }, 2))
    await waitFor(() => expect(screen.getByText('Is that your final word?')).toBeInTheDocument())

    await vi.advanceTimersByTimeAsync(DEADLINE_MS)

    await waitFor(() => expect(screen.getByText(saved)).toBeInTheDocument())
    expect(screen.queryByText('Is that your final word?')).not.toBeInTheDocument()
    expect(replyRows(saved)).toHaveLength(1)
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })
})

describe('stopping a reply (issue #540)', () => {
  it('takes the turn back: the message returns to the box and nothing of the reply stays', async () => {
    const { conn, fire } = connectWith()
    const turn = pendingTurn()
    mockApi.submitTurn.mockReturnValue(turn.promise)
    renderConversation()
    await opened()
    send('Tell me more.')
    fire(ev('npc.token', { text: 'Half a sen' }, 1))
    await waitFor(() => expect(screen.getByTestId('streaming-turn')).toHaveTextContent('Half a sen'))

    fireEvent.click(screen.getByRole('button', { name: 'Stop the reply' }))

    // The core is told both ways, and the request is dropped.
    expect(conn.cancelTurn).toHaveBeenCalledWith(sent(0).turnId)
    expect(mockApi.cancelTurn).toHaveBeenCalledWith(SESSION_ID, sent(0).turnId)
    expect(sent(0).signal.aborted).toBe(true)
    // Control is back at once, without waiting for the core to answer.
    expect(box()).not.toBeDisabled()
    await waitFor(() => expect(box()).toHaveValue('Tell me more.'))
    expect(screen.queryByText('Tell me more.')).not.toBeInTheDocument()
    expect(screen.queryByTestId('streaming-turn')).not.toBeInTheDocument()
    expect(screen.queryByTestId('npc-turn-stop')).not.toBeInTheDocument()
    expect(screen.getByTestId('stop-notice')).toHaveTextContent(
      'Reply cancelled. Your message is back in the box.',
    )
    // Stopping is not a failure.
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()

    // What the core still sends of the stopped reply commits nothing.
    fire(ev('npc.token', { text: 'tence.' }, 2))
    fire(ev('npc.final', { content: 'Half a sentence.' }, 3))
    await act(async () => {
      turn.answer({ ok: true, data: turnResponse() })
      await Promise.resolve()
    })
    expect(screen.queryByTestId('streaming-turn')).not.toBeInTheDocument()
    expect(screen.queryByText('Half a sentence.')).not.toBeInTheDocument()
    expect(screen.queryByText(REPLY)).not.toBeInTheDocument()
  })

  it('teaches the estimate nothing: a stopped reply is not a measure of how long replies take', async () => {
    const written = pendingTurn()
    mockApi.submitTurn.mockReturnValueOnce(new Promise(() => {})).mockReturnValueOnce(written.promise)
    vi.useFakeTimers({ shouldAdvanceTime: true })
    renderConversation()
    await opened()
    send('Tell me more.')
    await screen.findByTestId('npc-turn-stop')
    await vi.advanceTimersByTimeAsync(20_000)

    fireEvent.click(screen.getByTestId('npc-turn-stop'))
    await waitFor(() => expect(box()).toHaveValue('Tell me more.'))
    expect(readTurnSamples(MODEL_NAME)).toEqual([])

    // The reply that is then written is the first one measured.
    fireEvent.click(screen.getByRole('button', { name: /submit/i }))
    await waitFor(() => expect(mockApi.submitTurn).toHaveBeenCalledTimes(2))
    await vi.advanceTimersByTimeAsync(30_000)
    await act(async () => {
      written.answer({ ok: true, data: turnResponse() })
      await Promise.resolve()
    })
    await waitFor(() => expect(screen.getByText(REPLY)).toBeInTheDocument())
    // One sample, of the second wait alone: the twenty seconds are not in it.
    const samples = readTurnSamples(MODEL_NAME)
    expect(samples).toHaveLength(1)
    expect(samples[0]).toBeGreaterThanOrEqual(30_000)
    expect(samples[0]).toBeLessThan(45_000)
  })

  it('gives the turn number back, and sends the message again as a new turn', async () => {
    mockApi.submitTurn
      .mockReturnValueOnce(new Promise(() => {}))
      .mockResolvedValueOnce({ ok: true, data: turnResponse() })
    renderConversation()
    await opened()
    send('Tell me more.')
    fireEvent.click(await screen.findByTestId('npc-turn-stop'))
    await waitFor(() => expect(box()).toHaveValue('Tell me more.'))

    fireEvent.click(screen.getByRole('button', { name: /submit/i }))

    await waitFor(() => expect(screen.getByText(REPLY)).toBeInTheDocument())
    expect(mockApi.submitTurn).toHaveBeenCalledTimes(2)
    expect(sent(1).turnId).not.toBe(sent(0).turnId)
    // The stopped turn took no number with it.
    expect(screen.getAllByText('Turn 1')).toHaveLength(2)
    expect(screen.queryByText('Turn 2')).not.toBeInTheDocument()
    // The line about the stopped reply goes when the next message does.
    expect(screen.getByTestId('stop-notice')).toBeEmptyDOMElement()
  })

  it('holds the next message until the core has answered the stop', async () => {
    let cancelled: () => void = () => {}
    mockApi.cancelTurn.mockReturnValue(
      new Promise((resolve) => {
        cancelled = () =>
          resolve({ ok: true, data: { session_id: SESSION_ID, cancelled: true, state: 'PlayerTurnListening' } })
      }),
    )
    mockApi.submitTurn
      .mockReturnValueOnce(new Promise(() => {}))
      .mockResolvedValueOnce({ ok: true, data: turnResponse() })
    renderConversation()
    await opened()
    send('Tell me more.')
    fireEvent.click(await screen.findByTestId('npc-turn-stop'))
    await waitFor(() => expect(box()).toHaveValue('Tell me more.'))
    fireEvent.click(screen.getByRole('button', { name: /submit/i }))

    // On screen at once; on its way only when the turn before it is gone, so
    // the core does not refuse it as a second turn.
    await waitFor(() => expect(screen.getByText('Tell me more.')).toBeInTheDocument())
    expect(mockApi.submitTurn).toHaveBeenCalledTimes(1)

    await act(async () => {
      cancelled()
      await Promise.resolve()
    })
    await waitFor(() => expect(mockApi.submitTurn).toHaveBeenCalledTimes(2))
    await waitFor(() => expect(screen.getByText(REPLY)).toBeInTheDocument())
  })

  it('puts the keyboard on Stop while the reply is written, and Escape presses it', async () => {
    mockApi.submitTurn.mockReturnValue(new Promise(() => {}))
    renderConversation()
    await opened()
    box().focus()
    send('Tell me more.')

    const stop = await screen.findByTestId('npc-turn-stop')
    await waitFor(() => expect(document.activeElement).toBe(stop))

    // A controller's B button arrives as this same key, on whatever has focus.
    fireEvent.keyDown(document.activeElement!, { key: 'Escape' })

    expect(mockApi.cancelTurn).toHaveBeenCalledWith(SESSION_ID, sent(0).turnId)
    await waitFor(() => expect(screen.queryByTestId('npc-turn-stop')).not.toBeInTheDocument())
    // The keyboard goes back to the reply box, where the message now is.
    await waitFor(() => expect(document.activeElement).toBe(box()))
    expect(box()).toHaveValue('Tell me more.')
  })

  it('stops on Escape wherever the keyboard is, and only once for a key held down', async () => {
    mockApi.submitTurn.mockReturnValue(new Promise(() => {}))
    renderConversation()
    await opened()
    send('Tell me more.')
    await screen.findByTestId('npc-turn-stop')

    fireEvent.keyDown(document.body, { key: 'Escape', repeat: true })
    expect(mockApi.cancelTurn).not.toHaveBeenCalled()
    fireEvent.keyDown(document.body, { key: 'Escape' })
    expect(mockApi.cancelTurn).toHaveBeenCalledTimes(1)
    // Nothing is being written now, so the key means nothing here.
    fireEvent.keyDown(document.body, { key: 'Escape' })
    expect(mockApi.cancelTurn).toHaveBeenCalledTimes(1)
  })

  it('returns the keyboard to the reply box when the reply lands', async () => {
    const turn = pendingTurn()
    mockApi.submitTurn.mockReturnValue(turn.promise)
    renderConversation()
    await opened()
    box().focus()
    send('Tell me more.')
    await waitFor(() => expect(document.activeElement).toBe(screen.getByTestId('npc-turn-stop')))

    await act(async () => {
      turn.answer({ ok: true, data: turnResponse() })
      await Promise.resolve()
    })

    await waitFor(() => expect(screen.getByText(REPLY)).toBeInTheDocument())
    await waitFor(() => expect(document.activeElement).toBe(box()))
  })

  it('leaves the keyboard on nothing when that is where it was: the talk keys go on working', async () => {
    const turn = pendingTurn()
    mockApi.submitTurn.mockReturnValue(turn.promise)
    renderConversation()
    await opened()
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur()
    send('Tell me more.')
    await waitFor(() => expect(document.activeElement).toBe(screen.getByTestId('npc-turn-stop')))

    await act(async () => {
      turn.answer({ ok: true, data: turnResponse() })
      await Promise.resolve()
    })

    await waitFor(() => expect(screen.getByText(REPLY)).toBeInTheDocument())
    expect(document.activeElement).toBe(document.body)
  })

  it('is told by the core that the reply was stopped, and does the same, quietly', async () => {
    const { fire } = connectWith()
    mockApi.submitTurn.mockReturnValue(new Promise(() => {}))
    renderConversation()
    await opened()
    send('Tell me more.')
    await screen.findByTestId('npc-turn-stop')
    fire(ev('npc.token', { text: 'Half a sen' }, 1))

    fire(ev('turn.stopped', { turn_id: sent(0).turnId, reason: 'left' }, 2))

    await waitFor(() => expect(box()).toHaveValue('Tell me more.'))
    expect(screen.queryByText('Tell me more.')).not.toBeInTheDocument()
    expect(screen.queryByTestId('streaming-turn')).not.toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(sent(0).signal.aborted).toBe(true)
    // Already stopped: the core is not asked to stop it again.
    expect(mockApi.cancelTurn).not.toHaveBeenCalled()
  })

  it('takes no notice of a stop that names some other turn', async () => {
    const { fire } = connectWith()
    mockApi.submitTurn.mockReturnValue(new Promise(() => {}))
    renderConversation()
    await opened()
    send('Tell me more.')
    await screen.findByTestId('npc-turn-stop')

    fire(ev('turn.stopped', { turn_id: 'some-other-turn-0001', reason: 'player' }, 1))

    expect(screen.getByTestId('npc-turn-stop')).toBeInTheDocument()
    expect(screen.getByText('Tell me more.')).toBeInTheDocument()
    expect(sent(0).signal.aborted).toBe(false)
  })
})

describe('a stop that reaches the core after the turn was saved (issue #540)', () => {
  // A saved turn is never stopped: the cancel answers `cancelled: false`, and
  // only asking for the turn by its id says whether that was why.
  const nothingStopped = {
    ok: true as const,
    data: { session_id: SESSION_ID, cancelled: false, state: 'PlayerTurnListening' as const },
  }

  function lookup(status: TurnLookupResponse['status'], response: TurnResponse | null = null) {
    return (_sessionId: string, turnId: string): Promise<ApiResult<TurnLookupResponse>> =>
      Promise.resolve({ ok: true, data: { session_id: SESSION_ID, turn_id: turnId, status, response } })
  }

  /** A cancel the test answers when it chooses. */
  function pendingCancel() {
    let answer: () => void = () => {}
    mockApi.cancelTurn.mockReturnValue(
      new Promise((resolve) => {
        answer = () => resolve(nothingStopped)
      }),
    )
    return () =>
      act(async () => {
        answer()
        await Promise.resolve()
      })
  }

  const notice = () => screen.getByTestId('stop-notice')

  it('keeps the turn: the exchange is on screen once, the box is empty, and the line says it was kept', async () => {
    mockApi.submitTurn.mockReturnValue(new Promise(() => {}))
    mockApi.cancelTurn.mockResolvedValue(nothingStopped)
    mockApi.getTurn.mockImplementation(
      lookup('committed', turnResponse({ replayed: true }, { emotion: 'impressed' })),
    )
    renderConversation()
    await opened()
    send('My answer.')

    fireEvent.click(await screen.findByTestId('npc-turn-stop'))

    await waitFor(() => expect(screen.getByText(REPLY)).toBeInTheDocument())
    expect(mockApi.getTurn).toHaveBeenCalledWith(SESSION_ID, sent(0).turnId)
    // The saved turn, whole and once: the message, its reply, what it changed.
    expect(replyRows(REPLY)).toHaveLength(1)
    expect(screen.getAllByText('My answer.')).toHaveLength(1)
    expect(screen.getAllByText('Turn 1')).toHaveLength(2)
    expect(screen.getByTestId('npc-emotion')).toHaveTextContent(/impressed/i)
    // The words are in the turn, so they are not also in the box to send twice.
    await waitFor(() => expect(box()).toHaveValue(''))
    expect(box()).not.toBeDisabled()
    expect(notice()).toHaveTextContent('The reply had already been saved, so it was kept.')
    expect(notice()).not.toHaveTextContent('Reply cancelled')
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(mockApi.submitTurn).toHaveBeenCalledTimes(1)

    // The conversation goes on from it: the next message is the next turn.
    send('And then?')
    await waitFor(() => expect(screen.getByText('Turn 2')).toBeInTheDocument())
    expect(sent(1).turnId).not.toBe(sent(0).turnId)
    expect(notice()).toBeEmptyDOMElement()
  })

  it.each([
    ['holds no such turn', 'unknown' as const],
    ['says the turn is still being written', 'in_flight' as const],
  ])('leaves the stop standing when the core %s', async (_what, status) => {
    mockApi.submitTurn.mockReturnValue(new Promise(() => {}))
    mockApi.cancelTurn.mockResolvedValue(nothingStopped)
    mockApi.getTurn.mockImplementation(lookup(status))
    renderConversation()
    await opened()
    send('My answer.')

    fireEvent.click(await screen.findByTestId('npc-turn-stop'))

    await waitFor(() => expect(mockApi.getTurn).toHaveBeenCalledWith(SESSION_ID, sent(0).turnId))
    await act(async () => {
      await Promise.resolve()
    })
    expect(box()).toHaveValue('My answer.')
    expect(screen.queryByText('My answer.')).not.toBeInTheDocument()
    expect(screen.queryByText(REPLY)).not.toBeInTheDocument()
    expect(notice()).toHaveTextContent('Reply cancelled. Your message is back in the box.')
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('leaves the stop standing on a core that cannot be asked', async () => {
    mockApi.submitTurn.mockReturnValue(new Promise(() => {}))
    mockApi.cancelTurn.mockResolvedValue(nothingStopped)
    mockApi.getTurn.mockResolvedValue({
      ok: false,
      error: { kind: 'http-error', message: '404 Not Found', status: 404 },
    })
    renderConversation()
    await opened()
    send('My answer.')

    fireEvent.click(await screen.findByTestId('npc-turn-stop'))

    await waitFor(() => expect(mockApi.getTurn).toHaveBeenCalledTimes(1))
    await act(async () => {
      await Promise.resolve()
    })
    expect(box()).toHaveValue('My answer.')
    expect(screen.queryByText(REPLY)).not.toBeInTheDocument()
    expect(notice()).toHaveTextContent('Reply cancelled. Your message is back in the box.')
    // The transcript is not read for this: the stop simply stands.
    expect(mockApi.getSessionTranscript).not.toHaveBeenCalled()
  })

  it('does not ask when the core says it stopped the reply', async () => {
    mockApi.submitTurn.mockReturnValue(new Promise(() => {}))
    renderConversation()
    await opened()
    send('My answer.')

    fireEvent.click(await screen.findByTestId('npc-turn-stop'))

    await waitFor(() => expect(mockApi.cancelTurn).toHaveBeenCalledTimes(1))
    await act(async () => {
      await Promise.resolve()
    })
    expect(mockApi.getTurn).not.toHaveBeenCalled()
    expect(box()).toHaveValue('My answer.')
    expect(notice()).toHaveTextContent('Reply cancelled. Your message is back in the box.')
  })

  it('does not send the handed-back words a second time when the player had already pressed Send', async () => {
    const answerCancel = pendingCancel()
    mockApi.submitTurn.mockReturnValue(new Promise(() => {}))
    mockApi.getTurn.mockImplementation(lookup('committed', turnResponse({ replayed: true })))
    renderConversation()
    await opened()
    send('My answer.')
    fireEvent.click(await screen.findByTestId('npc-turn-stop'))
    await waitFor(() => expect(box()).toHaveValue('My answer.'))

    // Sent again before the core has answered the stop: it waits.
    fireEvent.click(screen.getByRole('button', { name: /submit/i }))
    await waitFor(() => expect(screen.getByText('My answer.')).toBeInTheDocument())
    expect(mockApi.submitTurn).toHaveBeenCalledTimes(1)

    await answerCancel()

    await waitFor(() => expect(screen.getByText(REPLY)).toBeInTheDocument())
    // One exchange, and the message went out once.
    expect(screen.getAllByText('My answer.')).toHaveLength(1)
    expect(replyRows(REPLY)).toHaveLength(1)
    expect(screen.getAllByText('Turn 1')).toHaveLength(2)
    expect(screen.queryByText('Turn 2')).not.toBeInTheDocument()
    await waitFor(() => expect(box()).toHaveValue(''))
    expect(box()).not.toBeDisabled()
    expect(notice()).toHaveTextContent('The reply had already been saved, so it was kept.')
    await act(async () => {
      await Promise.resolve()
    })
    expect(mockApi.submitTurn).toHaveBeenCalledTimes(1)
  })

  it('hands a different message sent meanwhile back to the box, after the turn that was kept', async () => {
    const answerCancel = pendingCancel()
    mockApi.submitTurn.mockReturnValue(new Promise(() => {}))
    mockApi.getTurn.mockImplementation(lookup('committed', turnResponse({ replayed: true })))
    renderConversation()
    await opened()
    send('My answer.')
    fireEvent.click(await screen.findByTestId('npc-turn-stop'))
    await waitFor(() => expect(box()).toHaveValue('My answer.'))
    send('Put another way.')
    await waitFor(() => expect(screen.getByText('Put another way.')).toBeInTheDocument())

    await answerCancel()

    await waitFor(() => expect(screen.getByText(REPLY)).toBeInTheDocument())
    expect(screen.getAllByText('My answer.')).toHaveLength(1)
    // Written before the reply that was kept had been seen: the player's to send.
    expect(screen.queryByText('Put another way.')).not.toBeInTheDocument()
    await waitFor(() => expect(box()).toHaveValue('Put another way.'))
    expect(box()).not.toBeDisabled()
    expect(notice()).toHaveTextContent('The reply had already been saved, so it was kept.')
    expect(mockApi.submitTurn).toHaveBeenCalledTimes(1)

    fireEvent.click(screen.getByRole('button', { name: /submit/i }))
    await waitFor(() => expect(mockApi.submitTurn).toHaveBeenCalledTimes(2))
    expect(mockApi.submitTurn.mock.calls[1]![1]).toBe('Put another way.')
    expect(screen.getByText('Turn 2')).toBeInTheDocument()
  })

  it('ends the conversation when the turn that was kept ended it', async () => {
    mockApi.submitTurn.mockReturnValue(new Promise(() => {}))
    mockApi.cancelTurn.mockResolvedValue(nothingStopped)
    mockApi.getTurn.mockImplementation(
      lookup('committed', turnResponse({ replayed: true, state: 'Ended' }, { ending_type: 'objective_met' })),
    )
    renderConversation()
    await opened()
    send('My answer.')

    fireEvent.click(await screen.findByTestId('npc-turn-stop'))

    await waitFor(() => expect(screen.getByText(REPLY)).toBeInTheDocument())
    await waitFor(() => expect(screen.getByRole('button', { name: /generate debrief/i })).toBeInTheDocument())
    expect(screen.queryByRole('textbox', { name: /your response/i })).not.toBeInTheDocument()
  })

  it('is not asked about when it was "End session" that stopped the reply', async () => {
    mockApi.submitTurn.mockReturnValue(new Promise(() => {}))
    mockApi.cancelTurn.mockResolvedValue(nothingStopped)
    renderConversation()
    await opened()
    send('My answer.')
    await screen.findByTestId('npc-turn-stop')
    fireEvent.click(screen.getByRole('button', { name: /end session/i }))
    fireEvent.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'End the conversation' }))

    await waitFor(() => expect(screen.getByRole('button', { name: /generate debrief/i })).toBeInTheDocument())
    expect(mockApi.cancelTurn).toHaveBeenCalledTimes(1)
    expect(mockApi.getTurn).not.toHaveBeenCalled()
  })
})

describe('the other person’s voice when a reply is stopped (issue #540)', () => {
  let audioSpy: { mockRestore: () => void } | null = null
  afterEach(() => {
    audioSpy?.mockRestore()
    audioSpy = null
  })

  /** A speaker: every sentence the screen plays. */
  function spyOnAudio() {
    const created: { url: string; el: { play: ReturnType<typeof vi.fn>; pause: ReturnType<typeof vi.fn>; onended: (() => void) | null } }[] = []
    audioSpy = vi.spyOn(window, 'Audio').mockImplementation((url?: string) => {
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
    return created
  }

  const sentence = (index: number, seq: number) =>
    ev('tts.audio_chunk', {
      chunk_index: index,
      total_chunks: 2,
      text: 'A sentence.',
      voice_id: 'af_heart',
      cache_path: null,
      audio_path: `/sessions/${SESSION_ID}/speech/1/${index}`,
      error: null,
    }, seq)

  it('is silenced, what was queued is dropped, and a second try is spoken afresh', async () => {
    const created = spyOnAudio()
    const { fire } = connectWith()
    mockApi.submitTurn.mockReturnValue(new Promise(() => {}))
    renderConversation({ tts_enabled: true })
    await opened()
    send('Tell me more.')
    await screen.findByTestId('npc-turn-stop')
    fire(ev('npc.token', { text: 'A sentence. A sentence.' }, 1))
    fire(sentence(0, 2))
    fire(sentence(1, 3))
    // The first sentence is playing; the second waits its turn.
    expect(created).toHaveLength(1)
    expect(created[0]!.el.play).toHaveBeenCalled()

    fireEvent.click(screen.getByTestId('npc-turn-stop'))

    expect(created[0]!.el.pause).toHaveBeenCalled()
    // Nothing follows it: the queue went with the reply.
    act(() => created[0]!.el.onended?.())
    expect(created).toHaveLength(1)
    // Nor is a sentence of the stopped reply that turns up late.
    fire(sentence(1, 4))
    expect(created).toHaveLength(1)

    // The same message again: its reply is spoken from the same addresses,
    // and is not taken for one already heard.
    await waitFor(() => expect(box()).toHaveValue('Tell me more.'))
    fireEvent.click(screen.getByRole('button', { name: /submit/i }))
    await waitFor(() => expect(mockApi.submitTurn).toHaveBeenCalledTimes(2))
    fire(sentence(0, 5))
    expect(created).toHaveLength(2)
    expect(created[1]!.url).toBe(created[0]!.url)
    expect(created[1]!.el.play).toHaveBeenCalled()
  })

  it('stays silent for a turn that was kept: the player asked for the reply to stop', async () => {
    const created = spyOnAudio()
    const spoken = {
      event_id: 4,
      session_id: SESSION_ID,
      event_type: 'tts_audio_chunk',
      payload: {
        chunk_index: 0,
        total_chunks: 1,
        text: REPLY,
        voice_id: 'af_heart',
        cache_path: null,
        audio_path: `/sessions/${SESSION_ID}/speech/1/0`,
        error: null,
      },
      created_at: '2026-07-01T00:00:02Z',
    }
    const saved = turnResponse({ replayed: true })
    saved.events = [...saved.events, spoken]
    mockApi.submitTurn.mockReturnValue(new Promise(() => {}))
    mockApi.cancelTurn.mockResolvedValue({
      ok: true,
      data: { session_id: SESSION_ID, cancelled: false, state: 'PlayerTurnListening' },
    })
    mockApi.getTurn.mockImplementation((_sessionId, turnId) =>
      Promise.resolve({
        ok: true,
        data: { session_id: SESSION_ID, turn_id: turnId, status: 'committed', response: saved },
      }),
    )
    renderConversation({ tts_enabled: true })
    await opened()
    send('My answer.')

    fireEvent.click(await screen.findByTestId('npc-turn-stop'))

    await waitFor(() => expect(screen.getByText(REPLY)).toBeInTheDocument())
    expect(created).toHaveLength(0)
  })
})

describe('ending the conversation while a reply is written (issue #540)', () => {
  it('asks first, and Escape there answers "Keep going" without stopping the reply', async () => {
    mockApi.submitTurn.mockReturnValue(new Promise(() => {}))
    renderConversation()
    await opened()
    send('Tell me more.')
    await screen.findByTestId('npc-turn-stop')
    const end = screen.getByRole('button', { name: /end session/i })
    expect(end).not.toBeDisabled()

    fireEvent.click(end)

    const question = screen.getByRole('alertdialog')
    expect(question).toHaveTextContent('End the conversation now? The reply being written will be discarded.')
    expect(mockApi.endSession).not.toHaveBeenCalled()
    const keepGoing = within(question).getByRole('button', { name: 'Keep going' })
    await waitFor(() => expect(document.activeElement).toBe(keepGoing))

    fireEvent.keyDown(keepGoing, { key: 'Escape' })

    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
    expect(mockApi.endSession).not.toHaveBeenCalled()
    expect(mockApi.cancelTurn).not.toHaveBeenCalled()
    expect(screen.getByTestId('npc-turn-stop')).toBeInTheDocument()
    expect(screen.getByText('Tell me more.')).toBeInTheDocument()
    expect(document.activeElement).toBe(end)
  })

  it('ends it on a yes: the reply is stopped and discarded with it', async () => {
    const { conn } = connectWith()
    mockApi.submitTurn.mockReturnValue(new Promise(() => {}))
    renderConversation()
    await opened()
    send('Tell me more.')
    await screen.findByTestId('npc-turn-stop')
    fireEvent.click(screen.getByRole('button', { name: /end session/i }))

    fireEvent.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'End the conversation' }))

    await waitFor(() => expect(mockApi.endSession).toHaveBeenCalledWith(SESSION_ID))
    expect(mockApi.cancelTurn).toHaveBeenCalledWith(SESSION_ID, sent(0).turnId)
    expect(conn.cancelTurn).toHaveBeenCalledWith(sent(0).turnId)
    expect(sent(0).signal.aborted).toBe(true)
    await waitFor(() => expect(screen.getByRole('button', { name: /generate debrief/i })).toBeInTheDocument())
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
    // The turn that was never saved is not left in the conversation.
    expect(screen.queryByText('Tell me more.')).not.toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('does not ask when no reply is being written', async () => {
    renderConversation()
    await opened()

    fireEvent.click(screen.getByRole('button', { name: /end session/i }))

    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
    await waitFor(() => expect(mockApi.endSession).toHaveBeenCalledWith(SESSION_ID))
  })

  it('takes the question away when the reply lands before it is answered', async () => {
    const turn = pendingTurn()
    mockApi.submitTurn.mockReturnValue(turn.promise)
    renderConversation()
    await opened()
    send('Tell me more.')
    await screen.findByTestId('npc-turn-stop')
    fireEvent.click(screen.getByRole('button', { name: /end session/i }))
    expect(screen.getByRole('alertdialog')).toBeInTheDocument()

    await act(async () => {
      turn.answer({ ok: true, data: turnResponse() })
      await Promise.resolve()
    })

    await waitFor(() => expect(screen.getByText(REPLY)).toBeInTheDocument())
    await waitFor(() => expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument())
    expect(mockApi.endSession).not.toHaveBeenCalled()
  })
})

describe('leaving while a reply is written (issue #540)', () => {
  it('stops the reply, and has the message waiting in the box on return', async () => {
    mockApi.submitTurn.mockReturnValue(new Promise(() => {}))
    const first = renderConversation()
    await opened()
    send('Tell me more.')
    await screen.findByTestId('npc-turn-stop')

    first.unmount()

    expect(mockApi.cancelTurn).toHaveBeenCalledWith(SESSION_ID, sent(0).turnId)
    expect(sent(0).signal.aborted).toBe(true)
    expect(sessionStorage.getItem(DRAFT_KEY)).toBe('Tell me more.')

    // Back to the same conversation.
    renderConversation()
    await opened()
    await waitFor(() => expect(box()).toHaveValue('Tell me more.'))
    // It is a draft, not a row of the conversation, and nothing was sent.
    expect(screen.queryByText('Tell me more.')).not.toBeInTheDocument()
    expect(mockApi.submitTurn).toHaveBeenCalledTimes(1)
  })

  it('forgets the draft once it is sent', async () => {
    sessionStorage.setItem(DRAFT_KEY, 'Tell me more.')
    mockApi.submitTurn.mockResolvedValue({ ok: true, data: turnResponse() })
    const first = renderConversation()
    await opened()
    await waitFor(() => expect(box()).toHaveValue('Tell me more.'))

    fireEvent.click(screen.getByRole('button', { name: /submit/i }))
    await waitFor(() => expect(screen.getByText(REPLY)).toBeInTheDocument())
    expect(sessionStorage.getItem(DRAFT_KEY)).toBeNull()

    first.unmount()
    renderConversation()
    await opened()
    expect(box()).toHaveValue('')
  })

  it('follows the box while the draft is there, and forgets it when the box is cleared', async () => {
    sessionStorage.setItem(DRAFT_KEY, 'Tell me more.')
    renderConversation()
    await opened()
    await waitFor(() => expect(box()).toHaveValue('Tell me more.'))

    fireEvent.change(box(), { target: { value: 'Tell me more, please.' } })
    await waitFor(() => expect(sessionStorage.getItem(DRAFT_KEY)).toBe('Tell me more, please.'))

    fireEvent.change(box(), { target: { value: '' } })
    await waitFor(() => expect(sessionStorage.getItem(DRAFT_KEY)).toBeNull())
  })

  it('keeps no draft for a conversation left between turns', async () => {
    const first = renderConversation()
    await opened()
    fireEvent.change(box(), { target: { value: 'Half a thought' } })

    first.unmount()

    expect(sessionStorage.getItem(DRAFT_KEY)).toBeNull()
    expect(mockApi.cancelTurn).not.toHaveBeenCalled()
  })

  it('does the same when the window itself is closing', async () => {
    mockApi.submitTurn.mockReturnValue(new Promise(() => {}))
    renderConversation()
    await opened()
    send('Tell me more.')
    await screen.findByTestId('npc-turn-stop')

    act(() => {
      window.dispatchEvent(new Event('pagehide'))
    })

    expect(mockApi.cancelTurn).toHaveBeenCalledWith(SESSION_ID, sent(0).turnId)
    expect(sent(0).signal.aborted).toBe(true)
    expect(sessionStorage.getItem(DRAFT_KEY)).toBe('Tell me more.')
    // A page the browser keeps and shows again is as it would be after Stop.
    await waitFor(() => expect(box()).toHaveValue('Tell me more.'))
    expect(screen.queryByTestId('npc-turn-stop')).not.toBeInTheDocument()
  })
})
