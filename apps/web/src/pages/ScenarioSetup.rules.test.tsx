// SPDX-License-Identifier: Apache-2.0
//
// The brief says how the conversation will be decided.
//
// A scenario's rules are the product: a price that moves by steps, a bill
// that adds up, a checklist a manager decides on. The brief is where the
// player first meets them, before a word is said, so these cases pin that the
// brief shows the rules the engine reports for the scenario (and nothing it
// keeps back), and that a scenario with no rules has a brief with no such
// section. The reports are the engine's own (__tests__/fixtures/logicViews.ts).
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import axe from 'axe-core'
import type { HealthResponse, LogicView, ScenarioInfo } from '@convsim/shared'
import { ScenarioSetupPage } from './ScenarioSetup'
import {
  cafeMidView,
  carStartView,
  freelanceStartView,
  interviewMidView,
} from '../__tests__/fixtures/logicViews'

vi.mock('../api/client', () => ({
  api: {
    getScenario: vi.fn(),
    health: vi.fn(),
    createSession: vi.fn(),
    listVoices: vi.fn(),
  },
  getLogExcerptRaw: vi.fn().mockResolvedValue({ excerpt: '', sources: [], notice: '' }),
}))

import { api } from '../api/client'
const mockApi = vi.mocked(api)
const ok = <T,>(data: T) => ({ ok: true as const, data })

const scenario: ScenarioInfo = {
  scenario_id: 'used_car_negotiation',
  title: 'Buying a Used Car',
  summary: 'Negotiate the price of a 2019 Civic with a salesman who has a number in mind.',
  content_rating: 'PG',
  pack_id: 'official.everyday_negotiation',
  pack_name: 'Everyday Negotiation',
  npc_name: 'Ray',
  player_role: { label: 'Buyer', brief: 'You want the car, at a fair price.' },
  difficulty: {
    default: 'standard',
    options: { standard: { patience: 50, volatility: 50, disclosure: 50, time_pressure: 50 } },
  },
  supported_languages: ['en'],
  duration: { max_turns: 14, soft_time_limit_minutes: 15 },
  state_meters_permitted: true,
  voice_supported: true,
  safety_summary: 'PG content only.',
  estimated_length_label: '10–15 minutes',
  player_visible_goals: ['Agree a price at or under your target'],
}

const health: HealthResponse = {
  status: 'ok',
  version: '0.4.0',
  runtime: {
    llm_ready: true,
    llm_model_name: 'Qwen3 4B',
    stt_ready: false,
    tts_ready: false,
    tts_voice_name: null,
    network_required: false,
  },
}

function renderBrief(logic?: LogicView | null, overrides: Partial<ScenarioInfo> = {}) {
  mockApi.getScenario.mockResolvedValue(
    ok({ ...scenario, ...(logic === undefined ? {} : { logic }), ...overrides }) as never,
  )
  return render(
    <ScenarioSetupPage scenarioId={scenario.scenario_id} onSessionCreated={vi.fn()} onBack={vi.fn()} />,
  )
}

async function loaded(title = scenario.title) {
  await waitFor(() => expect(screen.getByRole('heading', { level: 1, name: title })).toBeInTheDocument())
}

beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  mockApi.health.mockResolvedValue(ok(health) as never)
  mockApi.listVoices.mockResolvedValue(ok({ voices: [] }) as never)
})

describe('conversation brief: how the conversation is decided', () => {
  it('states the scenario’s rules under its summary', async () => {
    const { container } = renderBrief(carStartView)
    await loaded()

    const rules = screen.getByTestId('brief-rules')
    expect(within(rules).getByRole('heading', { level: 2, name: 'How this is decided' })).toBeInTheDocument()
    expect(screen.getByTestId('brief-rules-summary')).toHaveTextContent(
      'The price is decided by rules, not by mood. Ray comes down one step at a time, and only for something new',
    )
    // In the lede, straight after the summary it explains.
    const summary = container.querySelector('.brief-summary')
    expect(summary).not.toBeNull()
    expect(summary!.nextElementSibling).toBe(rules)
  })

  it('shows the figure the character opens at, named as theirs, and the player’s target', async () => {
    renderBrief(carStartView)
    await loaded()

    const rules = screen.getByTestId('brief-rules')
    expect(within(rules).getByTestId('rules-ledger-theirs')).toHaveTextContent('Ray’s price')
    expect(within(rules).getByTestId('rules-ledger-theirs')).toHaveTextContent('$15,500')
    expect(within(rules).getByTestId('rules-ledger-target')).toHaveTextContent('$14,000')
    expect(within(rules).queryByTestId('rules-ledger-yours')).not.toBeInTheDocument()
  })

  it('shows the facts the player goes in knowing, and what will count', async () => {
    renderBrief(carStartView)
    await loaded()

    const rules = screen.getByTestId('brief-rules')
    expect(within(rules).getByRole('heading', { level: 3, name: 'What you know going in' })).toBeInTheDocument()
    expect(within(rules).getByTestId('rules-facts')).toHaveTextContent('Comparable Civics sell up to')
    expect(within(rules).getByRole('heading', { level: 3, name: 'What counts' })).toBeInTheDocument()
    expect(within(rules).getByTestId('rules-objective-walk_away')).toHaveTextContent('Brought up walking away')
  })

  it('never shows a figure the scenario keeps back', async () => {
    // Ray's floor ($13,800), his last offer ($13,900) and the steps he has to
    // give ($15,000, $14,600) are what the conversation is about finding.
    renderBrief(carStartView)
    await loaded()

    const text = document.body.textContent ?? ''
    for (const kept of ['13,800', '13,900', '15,000', '14,600']) {
      expect(text).not.toContain(kept)
    }
  })

  it('says in words that a client has offered nothing yet', async () => {
    renderBrief(freelanceStartView, { npc_name: 'Morgan', title: 'Scope Creep' })
    await loaded('Scope Creep')

    const theirs = screen.getByTestId('rules-ledger-theirs')
    expect(theirs).toHaveTextContent('Morgan’s fee')
    expect(theirs).toHaveTextContent('Nothing yet')
  })

  it('shows the steps of a conversation that runs in steps', async () => {
    renderBrief(interviewMidView, { npc_name: 'Dana', title: 'Behavioral Interview' })
    await loaded('Behavioral Interview')

    const rules = screen.getByTestId('brief-rules')
    expect(within(rules).getByRole('heading', { level: 3, name: 'How it runs' })).toBeInTheDocument()
    expect(within(within(rules).getByTestId('rules-steps')).getAllByRole('listitem')).toHaveLength(4)
    expect(within(rules).getByTestId('rules-objective-gave_example')).toHaveTextContent('2 times')
  })

  it('shows the menu for a scenario that keeps a bill', async () => {
    renderBrief(cafeMidView, { npc_name: 'Rosa', title: 'Un café, por favor' })
    await loaded('Un café, por favor')

    const rules = screen.getByTestId('brief-rules')
    expect(within(rules).getByRole('heading', { level: 3, name: 'On the menu' })).toBeInTheDocument()
    expect(within(rules).getByTestId('rules-menu')).toHaveTextContent('tostada con tomate')
    expect(within(rules).getByTestId('rules-menu')).toHaveTextContent('2,50 €')
  })

  it('has no such section for a scenario that declares no rules', async () => {
    renderBrief()
    await loaded()

    expect(screen.queryByTestId('brief-rules')).not.toBeInTheDocument()
    expect(screen.getByText(scenario.summary)).toBeInTheDocument()
  })

  it('has no such section when the engine sends null or something that is not a report', async () => {
    const first = renderBrief(null)
    await loaded()
    expect(screen.queryByTestId('brief-rules')).not.toBeInTheDocument()
    first.unmount()

    renderBrief({ summary: 'x' } as unknown as LogicView)
    await loaded()
    expect(screen.queryByTestId('brief-rules')).not.toBeInTheDocument()
  })

  it('has no axe violations with the rules on the brief', async () => {
    const { container } = renderBrief(carStartView)
    await loaded()
    await screen.findByTestId('brief-rules')

    const results = await axe.run(container, { rules: { 'color-contrast': { enabled: false } } })
    expect(results.violations.map((v) => `${v.id}: ${v.nodes[0]?.html ?? ''}`)).toEqual([])
  })

  it('has no axe violations with steps and a menu on the brief', async () => {
    const view: LogicView = { ...cafeMidView, stage: interviewMidView.stage }
    const { container } = renderBrief(view, { npc_name: 'Rosa' })
    await loaded()
    await screen.findByTestId('brief-rules')

    const results = await axe.run(container, { rules: { 'color-contrast': { enabled: false } } })
    expect(results.violations.map((v) => `${v.id}: ${v.nodes[0]?.html ?? ''}`)).toEqual([])
  })
})
