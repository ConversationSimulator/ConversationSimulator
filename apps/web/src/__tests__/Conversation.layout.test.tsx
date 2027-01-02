// SPDX-License-Identifier: Apache-2.0
//
// How the conversation screen fits its window.
//
// The layout itself is a stylesheet (screens/Conversation.css), and jsdom does
// not lay a page out. These cases pin what the stylesheet hangs on (who you
// are talking to and the rules are in the one block it puts beside the
// conversation; the transcript has the class that sizes it; the foot of the
// page holds the turn's progress and the place where you answer) and the one
// part that is script: the page follows the conversation until the player
// scrolls away from its end.
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, waitFor, act } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import type { HealthResponse, LogicView, ScenarioInfo, SessionStartResponse } from '@convsim/shared'
import { carStartView } from './fixtures/logicViews'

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

const SESSION_ID = 'sess-layout0001'
const SCENARIO_ID = 'used_car_negotiation'
const OPENING = 'Fifteen five, and it is priced to move.'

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

function renderConversation() {
  return render(
    <MemoryRouter initialEntries={[{ pathname: `/conversation/${SESSION_ID}`, state: { scenario_id: SCENARIO_ID } }]}>
      <Routes>
        <Route path="/conversation/:sessionId" element={<Conversation />} />
      </Routes>
    </MemoryRouter>,
  )
}

async function opened() {
  await waitFor(() => expect(screen.getByText(OPENING)).toBeInTheDocument())
}

/**
 * A window jsdom can be told the size of: how tall the page is, how tall the
 * window is, and how far down it is scrolled. The page's observer is caught so
 * a test can say "the page changed height" as a browser would.
 */
function fakeWindow({ page, height }: { page: number; height: number }) {
  const state = { page, scrollY: 0 }
  const resized: Array<() => void> = []
  vi.stubGlobal(
    'ResizeObserver',
    class {
      constructor(callback: () => void) {
        resized.push(callback)
      }
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  )
  Object.defineProperty(document.documentElement, 'scrollHeight', { configurable: true, get: () => state.page })
  Object.defineProperty(window, 'innerHeight', { configurable: true, value: height })
  Object.defineProperty(window, 'scrollY', { configurable: true, get: () => state.scrollY })
  const scrollTo = vi.spyOn(window, 'scrollTo').mockImplementation(((_x: number, y: number) => {
    state.scrollY = y
  }) as never)
  return {
    scrollTo,
    /** The page is now this tall: a line arrived, or the place to answer changed. */
    pageIs(pixels: number) {
      state.page = pixels
      act(() => resized.forEach((callback) => callback()))
    },
    /** The player scrolls to here. */
    playerScrollsTo(y: number) {
      state.scrollY = y
      act(() => {
        window.dispatchEvent(new Event('scroll'))
      })
    },
  }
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
  mockApi.getSession.mockResolvedValue({ ok: false, error: { kind: 'network', message: 'not mocked' } } as never)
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
  // Set here, not only where the module is mocked: restoring the spies after
  // each case takes a mock's first answer away with them.
  mockApiClient.vadHealth.mockResolvedValue({} as never)
  clearTurnSamples()
})

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  // The window's own measurements come back.
  delete (document.documentElement as unknown as Record<string, unknown>).scrollHeight
  delete (window as unknown as Record<string, unknown>).innerHeight
  delete (window as unknown as Record<string, unknown>).scrollY
})

describe('what the conversation stylesheet hangs on', () => {
  it('keeps who you are talking to, the scene and the rules in the block that goes beside the conversation', async () => {
    mockApi.startSession.mockResolvedValue({ ok: true, data: startResponse(carStartView) })
    renderConversation()
    await opened()

    const page = screen.getByTestId('conversation-page')
    expect(page).toHaveClass('conversation-page')
    // The track that runs beside the conversation, and what is held in it.
    const panel = await screen.findByTestId('rules-panel')
    const held = panel.parentElement as HTMLElement
    expect(held).toHaveClass('conversation-side-pin')
    expect(held.parentElement).toHaveClass('conversation-side')
    expect(held.parentElement?.parentElement).toBe(page)
    expect(held).toContainElement(screen.getByTestId('npc-panel'))
    await waitFor(() => expect(held).toContainElement(screen.getByTestId('scene-card')))
    expect(screen.getByTestId('npc-panel').parentElement).toHaveClass('conversation-who')
    // The conversation itself is not in it: the meters, the transcript, and
    // the place where you answer.
    expect(held).not.toContainElement(screen.getByRole('log'))
    expect(held).not.toContainElement(screen.getByRole('textbox', { name: /your response/i }))
    expect(held).not.toContainElement(screen.getByRole('button', { name: /end session/i }))
  })

  it('keeps who you are talking to there in a scenario without rules', async () => {
    mockApi.startSession.mockResolvedValue({ ok: true, data: startResponse() })
    renderConversation()
    await opened()

    const held = screen.getByTestId('npc-panel').closest('.conversation-side-pin') as HTMLElement
    expect(held).not.toBeNull()
    expect(screen.queryByTestId('rules-panel')).not.toBeInTheDocument()
  })

  it('sizes the transcript from the stylesheet, not from a fixed height of its own', async () => {
    mockApi.startSession.mockResolvedValue({ ok: true, data: startResponse() })
    renderConversation()
    await opened()

    const log = screen.getByRole('log')
    expect(log).toHaveClass('conversation-transcript')
    expect(log.style.maxHeight).toBe('')
    expect(log.style.minHeight).toBe('')
  })

  it('holds the progress of the turn and the place to answer in the foot of the page', async () => {
    mockApi.startSession.mockResolvedValue({ ok: true, data: startResponse() })
    renderConversation()
    await opened()

    const input = screen.getByRole('textbox', { name: /your response/i })
    const foot = input.closest('.conversation-foot') as HTMLElement
    expect(foot).not.toBeNull()
    expect(foot.parentElement).toBe(screen.getByTestId('conversation-page'))
    expect(foot).toContainElement(screen.getByTestId('npc-turn-progress-status'))
    expect(foot).not.toContainElement(screen.getByRole('log'))
  })
})

describe('the page follows the conversation', () => {
  it('stays at its end as the page grows', async () => {
    const view = fakeWindow({ page: 800, height: 800 })
    mockApi.startSession.mockResolvedValue({ ok: true, data: startResponse() })
    renderConversation()
    await opened()

    // It fits its window: there is nothing to scroll.
    view.pageIs(800)
    expect(view.scrollTo).not.toHaveBeenCalled()

    // The place to answer grows, and a line arrives.
    view.pageIs(950)
    expect(view.scrollTo).toHaveBeenLastCalledWith(0, 150)
    view.pageIs(1100)
    expect(view.scrollTo).toHaveBeenLastCalledWith(0, 300)
  })

  it('lets go when the player scrolls up to look at something', async () => {
    const view = fakeWindow({ page: 1100, height: 800 })
    mockApi.startSession.mockResolvedValue({ ok: true, data: startResponse() })
    renderConversation()
    await opened()
    view.pageIs(1100)
    expect(view.scrollTo).toHaveBeenLastCalledWith(0, 300)
    view.scrollTo.mockClear()

    // Up to the meters, at the top of the page.
    view.playerScrollsTo(0)
    view.pageIs(1300)

    expect(view.scrollTo).not.toHaveBeenCalled()
  })

  it('takes hold again when the player scrolls back to the end', async () => {
    const view = fakeWindow({ page: 1100, height: 800 })
    mockApi.startSession.mockResolvedValue({ ok: true, data: startResponse() })
    renderConversation()
    await opened()
    view.pageIs(1100)
    view.playerScrollsTo(0)
    view.pageIs(1300)
    view.scrollTo.mockClear()

    // Near enough to the end counts as the end.
    view.playerScrollsTo(480)
    view.pageIs(1400)

    expect(view.scrollTo).toHaveBeenLastCalledWith(0, 600)
  })

  it('is not pulled back by a small scroll that stays near the end', async () => {
    const view = fakeWindow({ page: 1100, height: 800 })
    mockApi.startSession.mockResolvedValue({ ok: true, data: startResponse() })
    renderConversation()
    await opened()
    view.pageIs(1100)

    view.playerScrollsTo(270)
    view.pageIs(1200)

    expect(view.scrollTo).toHaveBeenLastCalledWith(0, 400)
  })

  it('follows a window that is made shorter', async () => {
    const view = fakeWindow({ page: 800, height: 800 })
    mockApi.startSession.mockResolvedValue({ ok: true, data: startResponse() })
    renderConversation()
    await opened()
    view.pageIs(800)
    expect(view.scrollTo).not.toHaveBeenCalled()

    Object.defineProperty(window, 'innerHeight', { configurable: true, value: 600 })
    act(() => {
      window.dispatchEvent(new Event('resize'))
    })

    expect(view.scrollTo).toHaveBeenLastCalledWith(0, 200)
  })
})
