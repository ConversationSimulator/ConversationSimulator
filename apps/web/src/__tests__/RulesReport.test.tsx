// SPDX-License-Identifier: Apache-2.0
//
// "How this was decided", on the debrief.
//
// The reports drawn here are the engine's own for real scripted conversations
// (fixtures/logicViews.ts, written by scripts/gen-logic-view-fixtures.py):
// a car deal that left money on the table, a negotiation that stopped short,
// a client who had offered nothing, a café order, an interview part-way
// through, and a raise request withdrawn.
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import axe from 'axe-core'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import type { LogicReport, SessionDebriefResponse } from '@convsim/shared'
import RulesReport from '../components/RulesReport'
import {
  cafeMidReport,
  carDealReport,
  carMidReport,
  freelanceStartReport,
  interviewMidReport,
  raiseWithdrawnReport,
} from './fixtures/logicViews'

vi.mock('../api/client', () => ({
  api: {
    generateDebrief: vi.fn(),
    exportSession: vi.fn(),
    exportTranscriptText: vi.fn(),
    createSession: vi.fn(),
    listScenarios: vi.fn(() => Promise.resolve({ ok: true, data: [] })),
  },
}))

vi.mock('../privacyPrefs', () => ({
  isDevModeEnabled: vi.fn(() => false),
  readVoiceInviteState: vi.fn(() => 'dismissed'),
  writeVoiceInviteState: vi.fn(),
}))

vi.mock('../hooks/useSteamAchievements', () => ({
  useSteamAchievements: () => ({
    unlock: vi.fn(() => Promise.resolve(false)),
    incrementStat: vi.fn(() => Promise.resolve(false)),
  }),
  SteamAchievement: {
    FIRST_SCENARIO: 'ACH_FIRST_SCENARIO',
    FIRST_DEBRIEF: 'ACH_FIRST_DEBRIEF',
    PRACTICE_STREAK: 'ACH_PRACTICE_STREAK',
  },
  SteamStat: {
    SCENARIOS_COMPLETED: 'STAT_SCENARIOS_COMPLETED',
    DEBRIEFS_GENERATED: 'STAT_DEBRIEFS_GENERATED',
  },
}))

import Debrief from '../screens/Debrief'
import { api } from '../api/client'

const mockApi = vi.mocked(api)

function figureRow(key: string): HTMLElement {
  return screen.getByTestId(`rules-report-figure-${key}`)
}

function move(id: string): HTMLElement {
  return screen.getByTestId(`rules-report-move-${id}`)
}

describe('How this was decided', () => {
  it('is headed as the simulator’s record, not the model’s opinion', () => {
    render(<RulesReport report={carDealReport} />)

    const report = screen.getByTestId('rules-report')
    expect(within(report).getByRole('heading', { level: 2, name: 'How this was decided' })).toBeInTheDocument()
    expect(report).toHaveTextContent('The simulator kept this record while you talked, turn by turn.')
    expect(report).toHaveTextContent('it did not keep the score')
    expect(report).toHaveAccessibleName('How this was decided')
  })

  it('states the verdict in the scenario’s words, and what the deal left on the table', () => {
    render(<RulesReport report={carDealReport} />)

    const verdict = screen.getByTestId('rules-report-verdict')
    expect(verdict).toHaveAttribute('data-ending', 'success')
    expect(verdict).toHaveClass('is-success')
    expect(verdict).toHaveTextContent('A fair deal')
    expect(verdict).toHaveTextContent('Inside what comparable Civics sell for, though over your target.')
    expect(screen.getByTestId('rules-report-ledger-verdict')).toHaveTextContent(
      'You agreed $14,200. Ray would have gone to $13,900, out the door, with four new tires: $300 was still there.',
    )
    expect(screen.queryByTestId('rules-report-missing')).not.toBeInTheDocument()
    expect(screen.queryByTestId('rules-report-failed-on')).not.toBeInTheDocument()
  })

  it('says so when the conversation stopped before the rules reached a verdict', () => {
    render(<RulesReport report={carMidReport} />)

    const verdict = screen.getByTestId('rules-report-verdict')
    expect(verdict).toHaveAttribute('data-ending', '')
    expect(verdict).not.toHaveClass('is-success')
    expect(verdict).not.toHaveClass('is-failure')
    expect(verdict).toHaveTextContent('The conversation ended before the rules reached a verdict.')
    // Where both sides stood is still told, with what was there to be had.
    expect(screen.getByTestId('rules-report-ledger-verdict')).toHaveTextContent(
      'No deal. Ray stood at $14,200 and you at $13,700. Ray would have gone to $13,900, out the door, with four new tires.',
    )
  })

  it('lists the rules in plain words', () => {
    render(<RulesReport report={carDealReport} />)

    const rules = within(screen.getByTestId('rules-report-explain')).getAllByRole('listitem')
    expect(rules).toHaveLength(carDealReport.explain.length)
    expect(rules.length).toBeGreaterThan(4)
    expect(rules[0]).toHaveTextContent('Ray opened at $15,500 and had three steps to give')
    expect(screen.getByTestId('rules-report-explain')).toHaveTextContent(
      'An offer under $12,000 was a lowball. It earned nothing',
    )
  })

  it('tells a negotiation turn by turn: each offer and what it earned', () => {
    render(<RulesReport report={carDealReport} />)

    const turns = screen.getAllByTestId('rules-report-turn')
    expect(turns.map((turn) => turn.textContent)).toEqual([
      'Turn 1Your first offer, $12,000. Ray came down to $15,000.',
      'Turn 2You improved your offer to $13,500. Ray came down to $14,600.',
      'Turn 3You improved your offer to $13,700. Ray came down to $14,200.',
      'Turn 4You accepted $14,200.',
    ])
  })

  it('shows the figures the scenario kept back, and marks each one as kept back', () => {
    render(<RulesReport report={carDealReport} />)

    expect(figureRow('opening')).toHaveTextContent('Opening')
    expect(figureRow('opening')).toHaveTextContent('$15,500')
    expect(figureRow('opening')).not.toHaveTextContent('kept back until now')

    expect(figureRow('steps')).toHaveTextContent('$15,000 → $14,600 → $14,200')
    expect(figureRow('steps')).toHaveTextContent('kept back until now')
    expect(figureRow('final')).toHaveTextContent('$13,900, out the door, with four new tires')
    expect(figureRow('final')).toHaveTextContent('kept back until now')
    expect(figureRow('limit')).toHaveTextContent('Would never go past')
    expect(figureRow('limit')).toHaveTextContent('$13,800')
    expect(figureRow('limit')).toHaveTextContent('kept back until now')

    expect(figureRow('target')).toHaveTextContent('$14,000')
    expect(figureRow('agreed')).toHaveTextContent('$14,200')
    expect(figureRow('left')).toHaveTextContent('Left on the table')
    expect(figureRow('left')).toHaveTextContent('$300')
    // A deal was made: where each side stopped is the agreed figure.
    expect(screen.queryByTestId('rules-report-figure-position')).not.toBeInTheDocument()
    expect(screen.queryByTestId('rules-report-figure-last-offer')).not.toBeInTheDocument()
  })

  it('shows where each side stopped when there was no deal', () => {
    render(<RulesReport report={carMidReport} />)

    expect(figureRow('position')).toHaveTextContent('Where it stopped')
    expect(figureRow('position')).toHaveTextContent('$14,200')
    expect(figureRow('last-offer')).toHaveTextContent('Your last offer')
    expect(figureRow('last-offer')).toHaveTextContent('$13,700')
    expect(screen.queryByTestId('rules-report-figure-agreed')).not.toBeInTheDocument()
    expect(screen.queryByTestId('rules-report-figure-left')).not.toBeInTheDocument()
  })

  it('says in words that a payer had offered nothing, never as an amount', () => {
    render(<RulesReport report={freelanceStartReport} />)

    expect(figureRow('opening')).toHaveTextContent('Nothing')
    expect(figureRow('position')).toHaveTextContent('Nothing yet')
    expect(screen.getByTestId('rules-report')).not.toHaveTextContent('$0')
    // Nothing was said, so there is no turn to tell.
    expect(screen.queryByTestId('rules-report-turns')).not.toBeInTheDocument()
    expect(screen.queryByTestId('rules-report-figure-last-offer')).not.toBeInTheDocument()
  })

  it('lists every move the rules looked for, the turn it was found on and how it was recognised', () => {
    render(<RulesReport report={carDealReport} />)

    expect(move('cited_comps')).toHaveAttribute('data-done', 'true')
    expect(move('cited_comps')).toHaveTextContent('Cited comparable sales, with a figure')
    expect(move('cited_comps')).toHaveTextContent('Turn 2')
    expect(move('cited_comps')).toHaveTextContent('Recognised by fixed rules.')
    expect(move('cash_today')).toHaveTextContent('Turn 3')

    expect(move('walk_away')).toHaveAttribute('data-done', 'false')
    expect(move('walk_away')).toHaveClass('is-missed')
    expect(move('walk_away')).toHaveTextContent('Never')
  })

  it('says how many times a move was needed, and every turn it was made on', () => {
    render(<RulesReport report={interviewMidReport} />)

    const example = move('gave_example')
    expect(example).toHaveTextContent('Turns 1, 2')
    expect(example).toHaveTextContent('needed 2 times')
    expect(example).toHaveTextContent('Judged by the model, against a written definition.')

    expect(move('owned_mistake')).toHaveTextContent('Turn 2')
    expect(move('owned_mistake')).toHaveTextContent('needed')
    expect(move('owned_mistake')).not.toHaveTextContent('times')
    expect(move('asked_question')).toHaveTextContent('Never')
  })

  it('shows a move that was not shown while the conversation ran, marked as such', () => {
    render(<RulesReport report={raiseWithdrawnReport} />)

    const withdrew = move('backed_down')
    expect(withdrew).toHaveAttribute('data-done', 'true')
    expect(withdrew).toHaveTextContent('Withdrew the ask')
    expect(withdrew).toHaveTextContent('Turn 2')
    expect(withdrew).toHaveTextContent('not shown while you talked')
    expect(withdrew).toHaveTextContent('Recognised by fixed rules, or judged by the model.')
    // A move the player could see all along carries no such mark.
    expect(move('named_number')).not.toHaveTextContent('not shown while you talked')
  })

  it('says what ended a conversation, and what a success was still missing', () => {
    render(<RulesReport report={raiseWithdrawnReport} />)

    const verdict = screen.getByTestId('rules-report-verdict')
    expect(verdict).toHaveAttribute('data-ending', 'failure')
    expect(verdict).toHaveClass('is-failure')
    expect(verdict).toHaveTextContent('Nothing she can act on')
    expect(screen.getByTestId('rules-report-failed-on')).toHaveTextContent('What ended it: Withdrew the ask')
    expect(screen.getByTestId('rules-report-missing')).toHaveTextContent(
      'Still missing: Backed the case with something specific · Named a number · Said what the number is based on',
    )
  })

  it('says what was not done when there was no verdict to miss', () => {
    render(<RulesReport report={interviewMidReport} />)

    expect(screen.getByTestId('rules-report-missing')).toHaveTextContent('Not done: Asked Dana a real question')
  })

  it('marks the fact that was kept back and lists it after the ones the player knew', () => {
    render(<RulesReport report={carDealReport} />)

    const facts = within(screen.getByTestId('rules-report-facts')).getAllByTestId(/^rules-report-fact-/)
    expect(facts.map((fact) => fact.dataset.testid)).toEqual([
      'rules-report-fact-list_price',
      'rules-report-fact-comps_low',
      'rules-report-fact-comps_high',
      'rules-report-fact-floor',
    ])
    expect(facts[3]).toHaveTextContent('$13,800')
    expect(facts[3]).toHaveTextContent('kept back until now')
    expect(facts[0]).not.toHaveTextContent('kept back until now')
  })

  it('tells a conversation that runs in steps by the step each turn was played in', () => {
    render(<RulesReport report={interviewMidReport} />)

    const turns = screen.getAllByTestId('rules-report-turn')
    expect(turns).toHaveLength(2)
    expect(turns[0]).toHaveTextContent('Turn 1')
    expect(turns[0]).toHaveTextContent('A problem under pressure')
    expect(turns[0]).toHaveTextContent('You: gave a real example with a result.')
    expect(turns[1]).toHaveTextContent('A mistake')
    expect(turns[1]).toHaveTextContent('You: owned a mistake; gave a real example with a result.')
    expect(turns[1]).toHaveTextContent('Moved on by: your reply.')
  })

  it('says so when a turn earned nothing the rules count', () => {
    render(<RulesReport report={cafeMidReport} />)

    const turns = screen.getAllByTestId('rules-report-turn')
    expect(turns).toHaveLength(3)
    expect(turns[0]).toHaveTextContent('At the counter')
    expect(turns[0]).toHaveTextContent('Nothing the rules count.')
    expect(turns[1]).toHaveTextContent('You ordered: 1 × café con leche, 1 × magdalena.')
    expect(turns[1]).not.toHaveTextContent('Nothing the rules count.')
    expect(turns[2]).toHaveTextContent('Moved on by: asked for the bill. The bill came to 3,00 €.')
  })

  it('lists each step with whether it was reached and what completes it', () => {
    render(<RulesReport report={raiseWithdrawnReport} />)

    const stages = within(screen.getByTestId('rules-report-stages')).getAllByRole('listitem')
    expect(stages).toHaveLength(5)
    const played = screen.getByTestId('rules-report-stage-case')
    expect(played).toHaveTextContent('The case')
    expect(played).toHaveTextContent('Played from turn 1. Not completed.')
    expect(played).not.toHaveClass('is-unreached')

    const unreached = screen.getByTestId('rules-report-stage-number')
    expect(unreached).toHaveClass('is-unreached')
    expect(unreached).toHaveTextContent('Not reached.')
    expect(unreached).toHaveTextContent('Completed when you: named a number.')
  })

  it('says a completed step was completed, a passed-over one why, and an opening one from where', () => {
    const report: LogicReport = {
      ...raiseWithdrawnReport,
      stages: raiseWithdrawnReport.stages.map((stage, i) => {
        if (i === 0) return { ...stage, completed: true, turn: 0 }
        if (i === 1) return { ...stage, reached: true, completed: true, skipped: true, turn: null }
        if (i === 2) return { ...stage, reached: true, completed: false, turn: 0 }
        if (i === 3) return { ...stage, reached: true, completed: true, turn: null }
        return { ...stage, reached: true, completed: false, turn: null }
      }),
    }
    render(<RulesReport report={report} />)

    expect(screen.getByTestId('rules-report-stage-case')).toHaveTextContent('Played from the opening line.')
    expect(screen.getByTestId('rules-report-stage-case')).not.toHaveTextContent('Not completed.')
    expect(screen.getByTestId('rules-report-stage-number')).toHaveTextContent(
      'Passed over: what completes it had already been done.',
    )
    expect(screen.getByTestId('rules-report-stage-basis')).toHaveTextContent(
      'Played from the opening line. Not completed.',
    )
    expect(screen.getByTestId('rules-report-stage-pushback')).toHaveTextContent('Completed.')
    expect(screen.getByTestId('rules-report-stage-next_steps')).toHaveTextContent('Reached, not completed.')
  })

  it('shows the bill as it stood', () => {
    render(<RulesReport report={cafeMidReport} />)

    const bill = screen.getByTestId('rules-report-bill')
    expect(within(bill).getByRole('heading', { name: 'The bill' })).toBeInTheDocument()
    expect(bill).toHaveTextContent('1 × café con leche')
    expect(bill).toHaveTextContent('1 × magdalena')
    expect(within(bill).getByTestId('rules-bill-total')).toHaveTextContent('3,00 €')
  })

  it('leaves out what a scenario does not have', () => {
    render(<RulesReport report={carDealReport} />)
    expect(screen.queryByTestId('rules-report-stages')).not.toBeInTheDocument()
    expect(screen.queryByTestId('rules-report-bill')).not.toBeInTheDocument()
  })

  it.each([
    ['a negotiation that ended in a deal', carDealReport],
    ['a conversation in steps that ended against the player', raiseWithdrawnReport],
    ['an order with a bill', cafeMidReport],
  ])('has no axe violations for %s', async (_name, report) => {
    const { container } = render(
      <main>
        <h1>Debrief</h1>
        <RulesReport report={report} />
      </main>,
    )
    const results = await axe.run(container, { rules: { 'color-contrast': { enabled: false } } })
    expect(results.violations.map((v) => `${v.id}: ${v.nodes[0]?.html ?? ''}`)).toEqual([])
  })

  it('leaves out the figures and the facts for a conversation with no negotiation', () => {
    render(<RulesReport report={interviewMidReport} />)
    expect(screen.queryByTestId('rules-report-figures')).not.toBeInTheDocument()
    expect(screen.queryByTestId('rules-report-facts')).not.toBeInTheDocument()
    expect(screen.queryByTestId('rules-report-ledger-verdict')).not.toBeInTheDocument()
  })
})

// ---------------------------------------------------------------------------
// On the debrief screen
// ---------------------------------------------------------------------------

const SESSION_ID = 'sess-rulesdebrief'

const debrief: SessionDebriefResponse = {
  session_id: SESSION_ID,
  state: 'Ended',
  summary: 'You agreed a price with Ray after four turns.',
  outcome: 'success',
  total_turns: 4,
  scenario_id: 'used_car_negotiation',
  strengths: ['Cited comparable sales'],
  improvements: ['Hold out for the last offer'],
  missed_opportunities: [],
  replay_suggestions: [],
  scores: { clarity: 70 },
  overall_score: 70,
  turning_points: [],
  used_fallback: false,
  transcript_saving_disabled: false,
}

function renderDebrief() {
  return render(
    <MemoryRouter initialEntries={[`/debrief/${SESSION_ID}`]}>
      <Routes>
        <Route path="/debrief/:sessionId" element={<Debrief />} />
        <Route path="/library" element={<div>Library page</div>} />
        <Route path="/setup/:scenarioId" element={<div>Setup page</div>} />
        <Route path="/settings" element={<div>Settings page</div>} />
        <Route path="/conversation/:sessionId" element={<div>Conversation page</div>} />
      </Routes>
    </MemoryRouter>,
  )
}

describe('the rules’ record on the debrief screen', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.clear()
    mockApi.listScenarios.mockResolvedValue({ ok: true, data: [] } as never)
    mockApi.exportSession.mockResolvedValue({
      ok: false,
      error: { kind: 'network', message: 'not mocked' },
    } as never)
    mockApi.exportTranscriptText.mockResolvedValue({
      ok: false,
      error: { kind: 'network', message: 'not mocked' },
    } as never)
  })

  it('shows how the conversation was decided, between the summary and the scorecard', async () => {
    mockApi.generateDebrief.mockResolvedValue({ ok: true, data: { ...debrief, logic: carDealReport } })
    renderDebrief()

    const report = await screen.findByTestId('rules-report')
    expect(report).toHaveTextContent('A fair deal')
    expect(report).toHaveTextContent('$300 was still there')
    expect(within(report).getByTestId('rules-report-figure-limit')).toHaveTextContent('$13,800')

    const summary = screen.getByTestId('summary-section')
    expect(summary.compareDocumentPosition(report) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    const scorecard = screen.getByRole('heading', { name: /scorecard/i })
    expect(report.compareDocumentPosition(scorecard) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('shows no record for a conversation whose scenario declares no rules', async () => {
    mockApi.generateDebrief.mockResolvedValue({ ok: true, data: debrief })
    renderDebrief()

    await waitFor(() => expect(screen.getByTestId('summary-section')).toBeInTheDocument())
    expect(screen.queryByTestId('rules-report')).not.toBeInTheDocument()
  })

  it('shows no record when the engine sent something that is not one', async () => {
    mockApi.generateDebrief.mockResolvedValue({
      ok: true,
      data: { ...debrief, logic: { summary: 'x' } as unknown as LogicReport },
    })
    renderDebrief()

    await waitFor(() => expect(screen.getByTestId('summary-section')).toBeInTheDocument())
    expect(screen.queryByTestId('rules-report')).not.toBeInTheDocument()
  })
})
