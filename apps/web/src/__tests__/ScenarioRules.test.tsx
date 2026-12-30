// SPDX-License-Identifier: Apache-2.0
//
// The rules on the brief and above the transcript.
//
// Every view drawn here is one the engine really reported
// (fixtures/logicViews.ts, written by scripts/gen-logic-view-fixtures.py), so
// these cases pin what the player is shown for real conversations: a price
// being negotiated, a bill, a conversation with steps, and each kind of
// verdict.
import { describe, it, expect } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import axe from 'axe-core'
import type { LogicView } from '@convsim/shared'
import { RulesBrief, RulesLive } from '../components/ScenarioRules'
import { asLogicReport, asLogicView } from '../lib/logicView'
import {
  cafeMidView,
  carDealView,
  carMidView,
  carStartView,
  freelanceStartView,
  interviewMidView,
  raiseWithdrawnView,
} from './fixtures/logicViews'

function objective(id: string): HTMLElement {
  return screen.getByTestId(`rules-objective-${id}`)
}

describe('the rules on the brief', () => {
  it('says how the conversation is decided before it starts', () => {
    render(<RulesBrief view={carStartView} counterpartName="Ray" />)

    const brief = screen.getByTestId('brief-rules')
    expect(within(brief).getByRole('heading', { name: 'How this is decided' })).toBeInTheDocument()
    expect(screen.getByTestId('brief-rules-summary')).toHaveTextContent(
      'The price is decided by rules, not by mood.',
    )
  })

  it('shows the figure the other side opens at and the one to aim for, and no offer of the player’s', () => {
    render(<RulesBrief view={carStartView} counterpartName="Ray" />)

    const theirs = screen.getByTestId('rules-ledger-theirs')
    expect(theirs).toHaveTextContent('Ray’s price')
    expect(theirs).toHaveTextContent('$15,500')
    expect(screen.getByTestId('rules-ledger-target')).toHaveTextContent('Your target')
    expect(screen.getByTestId('rules-ledger-target')).toHaveTextContent('$14,000')
    // Nothing has been said yet, so there is no offer to show.
    expect(screen.queryByTestId('rules-ledger-yours')).not.toBeInTheDocument()
  })

  it('lists the facts both sides argue from', () => {
    render(<RulesBrief view={carStartView} counterpartName="Ray" />)

    const facts = screen.getByTestId('rules-facts')
    expect(facts).toHaveTextContent('List price')
    expect(facts).toHaveTextContent('$15,500')
    expect(facts).toHaveTextContent('Comparable Civics sell from')
    expect(facts).toHaveTextContent('$13,500')
  })

  it('lists what counts with nothing ticked', () => {
    render(<RulesBrief view={carStartView} counterpartName="Ray" />)

    expect(objective('cited_comps')).toHaveTextContent('Cited comparable sales, with a figure')
    expect(objective('cash_today')).toHaveTextContent('Offered cash, today')
    expect(objective('walk_away')).toHaveTextContent('Brought up walking away')
    for (const item of screen.getAllByRole('listitem')) {
      if (item.dataset.testid?.startsWith('rules-objective-')) {
        expect(item).toHaveAttribute('data-done', 'false')
      }
    }
    // The brief is a list of what will count, not of what has been done.
    expect(screen.queryByText('Done:')).not.toBeInTheDocument()
    expect(screen.queryByText('Not yet:')).not.toBeInTheDocument()
  })

  it('never ticks anything on the brief, whatever the view says has been done', () => {
    // The brief is given the view of a conversation not yet started, but a
    // view from later on must still read as a list and not as progress.
    render(<RulesBrief view={carMidView} counterpartName="Ray" />)

    expect(objective('cited_comps')).toHaveAttribute('data-done', 'false')
    expect(objective('cited_comps')).not.toHaveClass('is-done')
  })

  it('says so in words when the other side has offered nothing yet', () => {
    render(<RulesBrief view={freelanceStartView} counterpartName="Morgan" />)

    const theirs = screen.getByTestId('rules-ledger-theirs')
    expect(theirs).toHaveTextContent('Morgan’s fee')
    expect(theirs).toHaveTextContent('Nothing yet')
    expect(theirs).not.toHaveTextContent('$0')
    expect(theirs).toHaveClass('is-empty')
  })

  it('names the other side as "their" when the pack gives no name', () => {
    render(<RulesBrief view={carStartView} />)

    expect(screen.getByTestId('rules-ledger-theirs')).toHaveTextContent('Their price')
  })

  it('shows the steps of a conversation that has them, with none marked as current', () => {
    render(<RulesBrief view={interviewMidView} counterpartName="Dana" />)

    const steps = within(screen.getByTestId('rules-steps')).getAllByRole('listitem')
    expect(steps.map((step) => step.textContent)).toEqual([
      '1A problem under pressure',
      '2A mistake',
      '3Working without direction',
      '4Questions for Dana',
    ])
    for (const step of steps) expect(step).not.toHaveAttribute('aria-current')
    // Where the conversation is belongs to the conversation screen.
    expect(screen.queryByTestId('rules-stage-position')).not.toBeInTheDocument()
  })

  it('says how often something has to be done, and what the verdict depends on', () => {
    render(<RulesBrief view={interviewMidView} counterpartName="Dana" />)

    const example = objective('gave_example')
    expect(example).toHaveTextContent('Gave a real example with a result')
    expect(example).toHaveTextContent('2 times')
    expect(example).toHaveTextContent('needed')
    // Needed once: no count, still needed.
    expect(objective('owned_mistake')).not.toHaveTextContent('times')
    expect(objective('owned_mistake')).toHaveTextContent('needed')
  })

  it('does not call a move needed when it only helps', () => {
    render(<RulesBrief view={carStartView} counterpartName="Ray" />)

    expect(objective('cited_comps')).not.toHaveTextContent('needed')
  })

  it('shows the menu, with prices, for a scenario that keeps a bill', () => {
    render(<RulesBrief view={cafeMidView} counterpartName="Rosa" />)

    const menu = within(screen.getByTestId('rules-menu')).getAllByRole('listitem')
    expect(menu).toHaveLength(11)
    expect(menu[2]).toHaveTextContent('café con leche')
    expect(menu[2]).toHaveTextContent('1,80 €')
  })
})

describe('the rules above the transcript', () => {
  it('shows both figures on the table and the target', () => {
    render(<RulesLive view={carMidView} counterpartName="Ray" />)

    const panel = screen.getByTestId('rules-panel')
    expect(panel).toHaveAccessibleName('How this conversation is decided')
    expect(screen.getByTestId('rules-ledger-theirs')).toHaveTextContent('Ray’s price')
    expect(screen.getByTestId('rules-ledger-theirs')).toHaveTextContent('$14,200')
    expect(screen.getByTestId('rules-ledger-yours')).toHaveTextContent('Your offer')
    expect(screen.getByTestId('rules-ledger-yours')).toHaveTextContent('$13,700')
    expect(screen.getByTestId('rules-ledger-target')).toHaveTextContent('$14,000')
  })

  it('says the player has made no offer until they have', () => {
    render(<RulesLive view={carStartView} counterpartName="Ray" />)

    expect(screen.getByTestId('rules-ledger-yours')).toHaveTextContent('None yet')
    expect(screen.getByTestId('rules-ledger-yours')).toHaveClass('is-empty')
  })

  it('never shows a figure the scenario keeps back', () => {
    // Ray's floor is $13,800 and his last offer $13,900. Neither is said to
    // the player until the character says it or the conversation is over.
    for (const view of [carStartView, carMidView, carDealView]) {
      const { unmount } = render(<RulesLive view={view} counterpartName="Ray" />)
      const text = screen.getByTestId('rules-panel').textContent ?? ''
      expect(text).not.toContain('13,800')
      expect(text).not.toContain('13,900')
      unmount()
    }
  })

  it('ticks what has been done and says so to a screen reader', () => {
    render(<RulesLive view={carMidView} counterpartName="Ray" />)

    expect(objective('cited_comps')).toHaveAttribute('data-done', 'true')
    expect(objective('cited_comps')).toHaveTextContent('Done: Cited comparable sales, with a figure')
    expect(objective('cash_today')).toHaveAttribute('data-done', 'true')
    expect(objective('walk_away')).toHaveAttribute('data-done', 'false')
    expect(objective('walk_away')).toHaveTextContent('Not yet: Brought up walking away')
  })

  it('marks a last offer as the last', () => {
    const final: LogicView = {
      ...carMidView,
      ledger: { ...carMidView.ledger!, npc_final: true, npc_text: '$13,900', npc_figure: 13900 },
    }
    render(<RulesLive view={final} counterpartName="Ray" />)

    expect(screen.getByTestId('rules-ledger-theirs')).toHaveTextContent('Final offer')
  })

  it('shows the figure a deal was made at in place of the two it was made from', () => {
    render(<RulesLive view={carDealView} counterpartName="Ray" />)

    expect(screen.getByTestId('rules-ledger-agreed')).toHaveTextContent('Agreed')
    expect(screen.getByTestId('rules-ledger-agreed')).toHaveTextContent('$14,200')
    expect(screen.queryByTestId('rules-ledger-theirs')).not.toBeInTheDocument()
    expect(screen.queryByTestId('rules-ledger-yours')).not.toBeInTheDocument()
  })

  it('states a verdict in the scenario’s own words', () => {
    render(<RulesLive view={carDealView} counterpartName="Ray" />)

    const outcome = screen.getByTestId('rules-outcome')
    expect(outcome).toHaveAttribute('data-ending', 'success')
    expect(outcome).toHaveTextContent('A fair deal')
    expect(outcome).toHaveTextContent('Inside what comparable Civics sell for, though over your target.')
    expect(outcome).toHaveAttribute('role', 'status')
  })

  it('says what ended a conversation that went against the player', () => {
    render(<RulesLive view={raiseWithdrawnView} counterpartName="Diane" />)

    const outcome = screen.getByTestId('rules-outcome')
    expect(outcome).toHaveAttribute('data-ending', 'failure')
    expect(outcome).toHaveTextContent('Nothing she can act on')
    expect(screen.getByTestId('rules-outcome-failed-on')).toHaveTextContent(
      'What ended it: Withdrew the ask',
    )
  })

  it('lists what was still missing when a verdict went against the player', () => {
    const view: LogicView = {
      ...raiseWithdrawnView,
      outcome: {
        ...raiseWithdrawnView.outcome!,
        failed_on: null,
        missing: ['Named a number', 'Said what the number is based on'],
      },
    }
    render(<RulesLive view={view} counterpartName="Diane" />)

    expect(screen.getByTestId('rules-outcome-missing')).toHaveTextContent(
      'Still missing: Named a number · Said what the number is based on',
    )
    expect(screen.queryByTestId('rules-outcome-failed-on')).not.toBeInTheDocument()
  })

  it('falls back to plain words for a verdict the scenario gave no label', () => {
    const view: LogicView = {
      ...carDealView,
      outcome: { ...carDealView.outcome!, label: '', text: '' },
    }
    render(<RulesLive view={view} counterpartName="Ray" />)

    expect(screen.getByTestId('rules-outcome')).toHaveTextContent('Decided in your favour')
  })

  it('keeps the bill: what was ordered, each amount, and the total', () => {
    render(<RulesLive view={cafeMidView} counterpartName="Rosa" />)

    const rows = within(screen.getByTestId('rules-bill')).getAllByRole('listitem')
    expect(rows.map((row) => row.textContent)).toEqual([
      '1 × café con leche1,80 €',
      '1 × magdalena1,20 €',
      'Total3,00 €',
    ])
  })

  it('says nothing has been ordered before anything has', () => {
    const view: LogicView = {
      ...cafeMidView,
      tab: { ...cafeMidView.tab!, items: [], total_text: null, billed: false },
    }
    render(<RulesLive view={view} counterpartName="Rosa" />)

    expect(screen.getByTestId('rules-bill-empty')).toHaveTextContent('Nothing ordered yet.')
    expect(screen.queryByTestId('rules-bill')).not.toBeInTheDocument()
  })

  it('says which step is being played and marks it', () => {
    render(<RulesLive view={interviewMidView} counterpartName="Dana" />)

    expect(screen.getByTestId('rules-stage-position')).toHaveTextContent('Step 2 of 4: A mistake')
    const steps = within(screen.getByTestId('rules-steps')).getAllByRole('listitem')
    expect(steps[0]).toHaveClass('is-past')
    expect(steps[1]).toHaveAttribute('aria-current', 'step')
    expect(steps[2]).not.toHaveAttribute('aria-current')
    expect(steps[2]).not.toHaveClass('is-past')
  })

  it('says when every step has been played', () => {
    const view: LogicView = {
      ...interviewMidView,
      stage: { ...interviewMidView.stage!, index: 4, done: true },
    }
    render(<RulesLive view={view} counterpartName="Dana" />)

    expect(screen.getByTestId('rules-stage-position')).toHaveTextContent('Every step has been played.')
    const steps = within(screen.getByTestId('rules-steps')).getAllByRole('listitem')
    for (const step of steps) {
      expect(step).toHaveClass('is-past')
      expect(step).not.toHaveAttribute('aria-current')
    }
  })

  it('counts something that has to be done more than once', () => {
    const once: LogicView = {
      ...interviewMidView,
      objectives: interviewMidView.objectives.map((o) =>
        o.id === 'gave_example' ? { ...o, count: 1, done: false } : o,
      ),
    }
    const { rerender } = render(<RulesLive view={once} counterpartName="Dana" />)
    expect(objective('gave_example')).toHaveTextContent('1 of 2')
    expect(objective('gave_example')).toHaveAttribute('data-done', 'false')

    rerender(<RulesLive view={interviewMidView} counterpartName="Dana" />)
    expect(objective('gave_example')).toHaveTextContent('2 of 2')
    expect(objective('gave_example')).toHaveAttribute('data-done', 'true')
  })

  it('never counts past what was asked for', () => {
    const over: LogicView = {
      ...interviewMidView,
      objectives: interviewMidView.objectives.map((o) =>
        o.id === 'gave_example' ? { ...o, count: 5 } : o,
      ),
    }
    render(<RulesLive view={over} counterpartName="Dana" />)

    expect(objective('gave_example')).toHaveTextContent('2 of 2')
  })

  it('lights what the latest turn earned, and nothing on the first view', () => {
    const { rerender } = render(<RulesLive view={carStartView} counterpartName="Ray" />)
    // A resumed conversation shows what it had already earned without lighting it.
    expect(objective('cited_comps')).not.toHaveClass('is-new')

    rerender(<RulesLive view={carMidView} counterpartName="Ray" />)
    expect(objective('cited_comps')).toHaveClass('is-new')
    expect(objective('cash_today')).toHaveClass('is-new')
    expect(objective('walk_away')).not.toHaveClass('is-new')

    // The same standing arriving a second time (by socket, then with the
    // reply) is not a new turn: what was lit stays lit, and is not lit again.
    rerender(<RulesLive view={{ ...carMidView }} counterpartName="Ray" />)
    expect(objective('cited_comps')).toHaveClass('is-new')
    expect(objective('cash_today')).toHaveClass('is-new')

    // The next thing earned is lit alone.
    const walked: LogicView = {
      ...carMidView,
      objectives: carMidView.objectives.map((o) =>
        o.id === 'walk_away' ? { ...o, done: true, count: 1 } : o,
      ),
    }
    rerender(<RulesLive view={walked} counterpartName="Ray" />)
    expect(objective('walk_away')).toHaveClass('is-new')
    expect(objective('cited_comps')).not.toHaveClass('is-new')
    expect(objective('cash_today')).not.toHaveClass('is-new')
  })

  it('does not light anything when a conversation is shown part-way through', () => {
    render(<RulesLive view={carMidView} counterpartName="Ray" />)

    expect(objective('cited_comps')).toHaveClass('is-done')
    expect(objective('cited_comps')).not.toHaveClass('is-new')
  })

  it('keeps the rules themselves one click away, closed until asked for', () => {
    render(<RulesLive view={carMidView} counterpartName="Ray" />)

    const details = screen.getByTestId('rules-details') as HTMLDetailsElement
    expect(details.open).toBe(false)
    expect(within(details).getByText('Show the rules')).toBeInTheDocument()
    expect(details).toHaveTextContent('The price is decided by rules, not by mood.')
    expect(within(details).getByTestId('rules-facts')).toHaveTextContent('List price')
  })

  it('puts the menu with the rules, not over the bill', () => {
    render(<RulesLive view={cafeMidView} counterpartName="Rosa" />)

    const details = screen.getByTestId('rules-details')
    expect(within(details).getByTestId('rules-menu')).toHaveTextContent('cortado')
  })
})

describe('the rules panels and assistive technology', () => {
  async function violations(container: HTMLElement): Promise<string[]> {
    const results = await axe.run(container, { rules: { 'color-contrast': { enabled: false } } })
    return results.violations.map((v) => `${v.id}: ${v.nodes[0]?.html ?? ''}`)
  }

  it('has no axe violations above the transcript, with a negotiation and a verdict', async () => {
    const { container } = render(
      <main>
        <h1>Buying a used car</h1>
        <RulesLive view={carDealView} counterpartName="Ray" />
      </main>,
    )
    expect(await violations(container)).toEqual([])
  })

  it('has no axe violations above the transcript, with steps, a bill and a menu', async () => {
    const view: LogicView = { ...cafeMidView, stage: interviewMidView.stage }
    const { container } = render(
      <main>
        <h1>Un café, por favor</h1>
        <RulesLive view={view} counterpartName="Rosa" />
      </main>,
    )
    expect(await violations(container)).toEqual([])
  })

  it('has no axe violations on the brief', async () => {
    const view: LogicView = { ...cafeMidView, stage: interviewMidView.stage, ledger: carStartView.ledger }
    const { container } = render(
      <main>
        <h1>A brief</h1>
        <RulesBrief view={view} counterpartName="Rosa" />
      </main>,
    )
    expect(await violations(container)).toEqual([])
  })

  it('reads a tick as a word, not as a symbol', () => {
    render(<RulesLive view={carMidView} counterpartName="Ray" />)

    // The tick itself is decoration; the state is in the text.
    const done = objective('cited_comps')
    expect(done.querySelector('.rules-objective-mark')).toHaveAttribute('aria-hidden', 'true')
    expect(done.querySelector('.rules-sr')).toHaveTextContent('Done:')
  })
})

describe('reading the rules out of a payload', () => {
  it('takes a view the engine sent', () => {
    expect(asLogicView(carMidView)).toEqual({ ...carMidView, tab: null })
    expect(asLogicView(cafeMidView)?.tab?.total_text).toBe('3,00 €')
  })

  it('answers null for a payload with no rules in it', () => {
    expect(asLogicView(undefined)).toBeNull()
    expect(asLogicView(null)).toBeNull()
    expect(asLogicView('nope')).toBeNull()
    expect(asLogicView([])).toBeNull()
    expect(asLogicView({})).toBeNull()
    expect(asLogicView({ summary: 'x' })).toBeNull()
    expect(asLogicView({ objectives: [] })).toBeNull()
  })

  it('fills in what an older or partial payload leaves out', () => {
    const view = asLogicView({ summary: 'Rules.', objectives: [], outcome: { ending: 'failure' } })
    expect(view).toEqual({
      summary: 'Rules.',
      facts: [],
      objectives: [],
      ledger: null,
      stage: null,
      outcome: { ending: 'failure', missing: [] },
      tab: null,
    })
  })

  it('drops a part that is not the shape it should be', () => {
    const view = asLogicView({
      summary: 'Rules.',
      objectives: [],
      ledger: 'not a ledger',
      stage: { index: 1 },
      tab: { items: 'x' },
    })
    expect(view?.ledger).toBeNull()
    expect(view?.stage).toBeNull()
    expect(view?.tab).toBeNull()
  })

  it('reads a debrief report the same way', () => {
    expect(asLogicReport(undefined)).toBeNull()
    expect(asLogicReport({ summary: 'x' })).toBeNull()
    const report = asLogicReport({ summary: 'Rules.', moves: [], ledger: { verdict: 'No deal.' } })
    expect(report).toMatchObject({
      explain: [],
      facts: [],
      missing: [],
      stages: [],
      stage_rows: [],
      outcome: null,
      tab: null,
      ledger: { verdict: 'No deal.', steps_text: [], rows: [] },
    })
  })
})
