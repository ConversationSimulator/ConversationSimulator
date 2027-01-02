// SPDX-License-Identifier: Apache-2.0
//
// The rules panel on the conversation screen.
//
// The engine reports where a scenario's rules stand with the opening line,
// with every reply (in the response and over the socket) and when a session
// is read back. These cases pin that the screen shows that report whichever
// way it arrives, replaces it whole each time, and never shows one it was not
// sent. The reports themselves are the engine's own (fixtures/logicViews.ts).
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor, act, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import type {
  HealthResponse,
  LogicView,
  ScenarioInfo,
  SessionStartResponse,
  TurnResponse,
  WsEvent,
} from '@convsim/shared'
import { carDealView, carMidView, carStartView, interviewMidView } from './fixtures/logicViews'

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
import { clearTurnSamples } from '../lib/turnEstimate'

const mockApi = vi.mocked(api)
const mockApiClient = vi.mocked(apiClient)

const SESSION_ID = 'sess-rules0001'
const SCENARIO_ID = 'used_car_negotiation'
const OPENING = 'Fifteen five, and it is priced to move.'
const REPLY = 'Let me sharpen the pencil. I could do $14,200.'

function startResponse(logic?: LogicView): SessionStartResponse {
  return {
    session_id: SESSION_ID,
    state: 'PlayerTurnListening',
    events: [
      {
        event_id: 1,
        session_id: SESSION_ID,
        event_type: 'npc_opening',
        payload: {
          content: OPENING,
          visible_state: { deal_progress: 0, concession_level: 0 },
          ...(logic ? { logic } : {}),
        },
        created_at: '2026-07-01T00:00:00Z',
      },
    ],
  }
}

function turnResponse(
  logic?: LogicView,
  ending: { state: TurnResponse['state']; ending_type: string | null } = {
    state: 'PlayerTurnListening',
    ending_type: null,
  },
): TurnResponse {
  return {
    session_id: SESSION_ID,
    state: ending.state,
    events: [
      {
        event_id: 2,
        session_id: SESSION_ID,
        event_type: 'player_turn',
        payload: { content: 'I can pay cash today at 13,700.' },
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
          ending_type: ending.ending_type,
          ...(logic ? { logic } : {}),
        },
        created_at: '2026-07-01T00:00:02Z',
      },
    ],
  }
}

const scenario = {
  scenario_id: SCENARIO_ID,
  title: 'Buying a used car',
  summary: 'Negotiate the price of a used car.',
  content_rating: 'G',
  pack_id: 'official.everyday_negotiation',
  pack_name: 'Everyday Negotiation',
  npc_name: 'Ray',
  player_role: { label: 'Buyer', brief: 'You want the car for less.' },
  difficulty: { default: 'standard', options: {} },
  supported_languages: ['en'],
  duration: { max_turns: 20, soft_time_limit_minutes: 15 },
  state_meters_permitted: true,
  voice_supported: false,
  safety_summary: '',
  estimated_length_label: '10 min',
} as unknown as ScenarioInfo

const health: HealthResponse = {
  status: 'ok',
  version: '0.1.0',
  runtime: {
    llm_ready: true,
    llm_model_name: 'test-model',
    stt_ready: false,
    tts_ready: false,
    tts_voice_name: null,
    network_required: false,
  },
}

function renderConversation(routeState: Record<string, unknown> | null = { scenario_id: SCENARIO_ID }) {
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

/** Capture the socket handler so a test can deliver events as the core would. */
function connectSocket(): { fire: (event: WsEvent) => void } {
  let handler: ((event: WsEvent) => void) | null = null
  mockApi.connectSession.mockImplementation((_id, cb) => {
    handler = cb
    return { close: vi.fn(), cancelTurn: vi.fn() }
  })
  return { fire: (event) => act(() => handler?.(event)) }
}

function ev<T extends WsEvent['type']>(
  type: T,
  payload: Extract<WsEvent, { type: T }>['payload'],
  seq = 1,
): WsEvent {
  return { type, seq, session_id: SESSION_ID, ts: '2026-07-01T00:01:00Z', payload } as WsEvent
}

async function opened() {
  await waitFor(() => expect(screen.getByText(OPENING)).toBeInTheDocument())
}

async function send(text = 'I can pay cash today at 13,700.') {
  fireEvent.change(screen.getByRole('textbox', { name: /your response/i }), { target: { value: text } })
  fireEvent.click(screen.getByRole('button', { name: /submit/i }))
}

function figure(which: 'theirs' | 'yours' | 'target' | 'agreed'): HTMLElement {
  return screen.getByTestId(`rules-ledger-${which}`)
}

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  // A test that ends with a reply still being written leaves its message as
  // the session's draft (issue #540), and every test here uses one session id.
  sessionStorage.clear()
  mockApi.connectSession.mockReturnValue({ close: vi.fn(), cancelTurn: vi.fn() })
  // A core from before a turn could be asked for by its id (issue #541):
  // past the deadline the screen reads the transcript instead.
  mockApi.getTurn.mockResolvedValue({
    ok: false,
    error: { kind: 'http-error', message: '404 Not Found', status: 404 },
  })
  mockApi.getScenario.mockResolvedValue({ ok: true, data: scenario } as never)
  mockApi.getSession.mockResolvedValue({
    ok: false,
    error: { kind: 'network', message: 'not mocked' },
  } as never)
  mockApi.getRollingSpeeds.mockResolvedValue({
    ok: true,
    data: {
      runtime_id: 'fake',
      model_id: null,
      samples: 0,
      reading_tps: null,
      writing_tps: null,
      first_token_ms: null,
      first_words_ms: null,
      total_ms: null,
    },
  })
  mockApiClient.health.mockResolvedValue({ ok: true, data: health })
  mockApiClient.uploadAudio.mockResolvedValue({ ok: true, data: { transcript: null, status: 'unavailable' } })
  clearTurnSamples()
})

describe('the rules panel on the conversation screen', () => {
  it('is not shown for a conversation whose scenario declares no rules', async () => {
    mockApi.startSession.mockResolvedValue({ ok: true, data: startResponse() })
    mockApi.submitTurn.mockResolvedValue({ ok: true, data: turnResponse() })
    renderConversation()
    await opened()

    expect(screen.queryByTestId('rules-panel')).not.toBeInTheDocument()

    await send()
    await waitFor(() => expect(screen.getByText(REPLY)).toBeInTheDocument())
    expect(screen.queryByTestId('rules-panel')).not.toBeInTheDocument()
  })

  it('shows where the rules start, from the opening line', async () => {
    mockApi.startSession.mockResolvedValue({ ok: true, data: startResponse(carStartView) })
    renderConversation()
    await opened()

    const panel = await screen.findByTestId('rules-panel')
    expect(panel).toHaveAccessibleName('How this conversation is decided')
    expect(figure('theirs')).toHaveTextContent('$15,500')
    expect(figure('yours')).toHaveTextContent('None yet')
    expect(figure('target')).toHaveTextContent('$14,000')
    expect(screen.getByTestId('rules-objective-cited_comps')).toHaveAttribute('data-done', 'false')
  })

  it('names the character whose figure it is, once the scenario is known', async () => {
    mockApi.startSession.mockResolvedValue({ ok: true, data: startResponse(carStartView) })
    renderConversation()
    await opened()

    await waitFor(() => expect(figure('theirs')).toHaveTextContent('Ray’s price'))
  })

  it('sits above the transcript, so the figures are in view while the player talks', async () => {
    mockApi.startSession.mockResolvedValue({ ok: true, data: startResponse(carStartView) })
    renderConversation()
    await opened()

    const panel = await screen.findByTestId('rules-panel')
    const log = screen.getByRole('log')
    expect(panel.compareDocumentPosition(log) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('is shown even when the meters are switched off', async () => {
    // The meters are how the character feels. The rules are how the
    // conversation is decided, and that is not something to hide.
    mockApi.startSession.mockResolvedValue({ ok: true, data: startResponse(carStartView) })
    renderConversation({ scenario_id: SCENARIO_ID, show_state_meters: false })
    await opened()

    expect(await screen.findByTestId('rules-panel')).toBeInTheDocument()
    expect(screen.queryByTestId('state-vars')).not.toBeInTheDocument()
  })

  it('moves to where the reply left things', async () => {
    mockApi.startSession.mockResolvedValue({ ok: true, data: startResponse(carStartView) })
    mockApi.submitTurn.mockResolvedValue({ ok: true, data: turnResponse(carMidView) })
    renderConversation()
    await opened()
    await send()

    await waitFor(() => expect(figure('theirs')).toHaveTextContent('$14,200'))
    expect(figure('yours')).toHaveTextContent('$13,700')
    expect(screen.getByTestId('rules-objective-cited_comps')).toHaveAttribute('data-done', 'true')
    expect(screen.getByTestId('rules-objective-cash_today')).toHaveAttribute('data-done', 'true')
    expect(screen.getByTestId('rules-objective-walk_away')).toHaveAttribute('data-done', 'false')
  })

  it('keeps what it shows when a reply brings no report', async () => {
    mockApi.startSession.mockResolvedValue({ ok: true, data: startResponse(carStartView) })
    mockApi.submitTurn.mockResolvedValue({ ok: true, data: turnResponse() })
    renderConversation()
    await opened()
    await send()

    await waitFor(() => expect(screen.getByText(REPLY)).toBeInTheDocument())
    expect(figure('theirs')).toHaveTextContent('$15,500')
    expect(figure('yours')).toHaveTextContent('None yet')
  })

  it('takes the report from the socket before the request has answered', async () => {
    const { fire } = connectSocket()
    mockApi.startSession.mockResolvedValue({ ok: true, data: startResponse(carStartView) })
    mockApi.submitTurn.mockReturnValue(new Promise(() => {}))
    renderConversation()
    await opened()
    await send()

    fire(ev('npc.token', { text: REPLY }, 1))
    fire(ev('npc.final', { content: REPLY }, 2))
    fire(
      ev(
        'scenario.state_delta',
        {
          delta: {},
          state_vars: { deal_progress: 86, concession_level: 81 },
          turn_number: 1,
          emotion: 'neutral',
          event_flags: [],
          triggered_scenario_events: [],
          ending_type: null,
          logic: carMidView,
        },
        3,
      ),
    )

    await waitFor(() => expect(figure('theirs')).toHaveTextContent('$14,200'))
    expect(figure('yours')).toHaveTextContent('$13,700')
  })

  it('shows the same standing once when it arrives by socket and again with the reply', async () => {
    const { fire } = connectSocket()
    let answer: (r: { ok: true; data: TurnResponse }) => void = () => {}
    mockApi.startSession.mockResolvedValue({ ok: true, data: startResponse(carStartView) })
    mockApi.submitTurn.mockReturnValue(new Promise((resolve) => { answer = resolve }) as never)
    renderConversation()
    await opened()
    await send()

    fire(ev('npc.token', { text: REPLY }, 1))
    fire(ev('npc.final', { content: REPLY }, 2))
    fire(
      ev(
        'scenario.state_delta',
        {
          delta: {},
          state_vars: { deal_progress: 86, concession_level: 81 },
          turn_number: 1,
          emotion: 'neutral',
          event_flags: [],
          triggered_scenario_events: [],
          ending_type: null,
          logic: carMidView,
        },
        3,
      ),
    )
    await waitFor(() => expect(figure('theirs')).toHaveTextContent('$14,200'))
    // What this turn earned is lit.
    expect(screen.getByTestId('rules-objective-cash_today')).toHaveClass('is-new')

    await act(async () => {
      answer({ ok: true, data: turnResponse(carMidView) })
    })

    expect(screen.getAllByTestId('rules-panel')).toHaveLength(1)
    expect(figure('theirs')).toHaveTextContent('$14,200')
    // The second copy is not a second turn: nothing is lit again or put out.
    expect(screen.getByTestId('rules-objective-cash_today')).toHaveClass('is-new')
  })

  it('takes a report sent with the session state', async () => {
    const { fire } = connectSocket()
    mockApi.startSession.mockResolvedValue({ ok: true, data: startResponse(carStartView) })
    renderConversation()
    await opened()

    fire(ev('session.state', { state: 'PlayerTurnListening', logic: carMidView }, 1))

    await waitFor(() => expect(figure('yours')).toHaveTextContent('$13,700'))
  })

  it('states the verdict when a turn ends the conversation', async () => {
    mockApi.startSession.mockResolvedValue({ ok: true, data: startResponse(carStartView) })
    mockApi.submitTurn.mockResolvedValue({
      ok: true,
      data: turnResponse(carDealView, { state: 'Ended', ending_type: 'success' }),
    })
    renderConversation()
    await opened()
    await send('OK, 14,200. Deal.')

    const outcome = await screen.findByTestId('rules-outcome')
    expect(outcome).toHaveAttribute('data-ending', 'success')
    expect(outcome).toHaveTextContent('A fair deal')
    expect(figure('agreed')).toHaveTextContent('$14,200')
    // The figure the scenario kept back is still not here: that is the debrief's.
    expect(screen.getByTestId('rules-panel')).not.toHaveTextContent('13,900')
    // The page says it the way the rules do, not "success".
    expect(screen.getByText('Session ended. Outcome: A fair deal.')).toBeInTheDocument()
    expect(screen.getByTestId('conversation-subhead')).toHaveTextContent('Finished(A fair deal)')
  })

  it('keeps the ending’s own name in technical wording', async () => {
    localStorage.setItem('convsim.ui.languageLevel', 'technical')
    mockApi.submitTurn.mockResolvedValue({
      ok: true,
      data: turnResponse(carDealView, { state: 'Ended', ending_type: 'success' }),
    })
    renderConversation()
    await opened()
    await send('OK, 14,200. Deal.')

    expect(await screen.findByText('Session ended. Outcome: success.')).toBeInTheDocument()
  })

  it('shows the step being played for a conversation that runs in steps', async () => {
    mockApi.startSession.mockResolvedValue({ ok: true, data: startResponse(interviewMidView) })
    renderConversation()
    await opened()

    expect(await screen.findByTestId('rules-stage-position')).toHaveTextContent('Step 2 of 4: A mistake')
    const steps = within(screen.getByTestId('rules-steps')).getAllByRole('listitem')
    expect(steps[1]).toHaveAttribute('aria-current', 'step')
  })

  it('reads the standing back when a conversation is resumed', async () => {
    // Back from Settings, a reload, a relaunch: the session was already
    // started, so there is no opening event to carry the report.
    mockApi.startSession.mockResolvedValue({
      ok: false,
      error: { kind: 'network', message: 'INVALID_TRANSITION' },
    })
    mockApi.getSessionTranscript.mockResolvedValue({
      ok: true,
      data: {
        session_id: SESSION_ID,
        scenario_id: SCENARIO_ID,
        transcript_saved: true,
        turns: [
          { turn_number: 0, role: 'npc_opening', content: OPENING, flow_state_after: 'PlayerTurnListening' },
          { turn_number: 1, role: 'player', content: 'I can do 12,000.', flow_state_after: 'NpcThinking' },
          { turn_number: 2, role: 'npc', content: REPLY, flow_state_after: 'PlayerTurnListening' },
        ],
      },
    })
    mockApi.getSession.mockResolvedValue({
      ok: true,
      data: {
        session_id: SESSION_ID,
        scenario_id: SCENARIO_ID,
        state: 'PlayerTurnListening',
        created_at: '2026-07-01T00:00:00Z',
        setup: {},
        turn_count: 3,
        visible_state: { deal_progress: 86 },
        logic: carMidView,
      },
    } as never)
    renderConversation(null)

    await waitFor(() => expect(figure('theirs')).toHaveTextContent('$14,200'))
    expect(figure('yours')).toHaveTextContent('$13,700')
    // What had been earned before is shown as done, and not lit as if new.
    const cited = screen.getByTestId('rules-objective-cited_comps')
    expect(cited).toHaveAttribute('data-done', 'true')
    expect(cited).not.toHaveClass('is-new')
  })

  it('asks the session where the rules stand when a reply is recovered without its response', async () => {
    // The request is wedged, but the core committed the turn. The reply is
    // adopted from the transcript, which carries no report, so the session is
    // asked for it: a figure the character just moved to must not go unshown.
    mockApi.startSession.mockResolvedValue({ ok: true, data: startResponse(carStartView) })
    mockApi.submitTurn.mockReturnValue(new Promise(() => {}))
    mockApi.getSessionTranscript.mockResolvedValue({
      ok: true,
      data: {
        session_id: SESSION_ID,
        scenario_id: SCENARIO_ID,
        transcript_saved: true,
        turns: [
          { turn_number: 0, role: 'npc_opening', content: OPENING, flow_state_after: 'PlayerTurnListening' },
          { turn_number: 1, role: 'player', content: 'I can pay cash today at 13,700.', flow_state_after: 'NpcThinking' },
          { turn_number: 2, role: 'npc', content: REPLY, emotion: 'neutral', flow_state_after: 'PlayerTurnListening' },
        ],
      },
    })
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      renderConversation()
      await opened()
      mockApi.getSession.mockResolvedValue({
        ok: true,
        data: {
          session_id: SESSION_ID,
          scenario_id: SCENARIO_ID,
          state: 'PlayerTurnListening',
          created_at: '2026-07-01T00:00:00Z',
          setup: {},
          turn_count: 1,
          visible_state: { deal_progress: 86 },
          logic: carMidView,
        },
      } as never)
      await send()
      await waitFor(() => expect(screen.getByText('I can pay cash today at 13,700.')).toBeInTheDocument())
      expect(figure('theirs')).toHaveTextContent('$15,500')

      await vi.advanceTimersByTimeAsync(300_000)

      await waitFor(() => expect(screen.getByText(REPLY)).toBeInTheDocument())
      await waitFor(() => expect(figure('theirs')).toHaveTextContent('$14,200'))
      expect(figure('yours')).toHaveTextContent('$13,700')
    } finally {
      vi.useRealTimers()
    }
  })
})
