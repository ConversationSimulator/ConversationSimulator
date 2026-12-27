// SPDX-License-Identifier: Apache-2.0
//
// Reading a scenario's rules out of a payload.
//
// The rules reach the screens inside event payloads typed as plain records
// (the opening event, each turn's reply) as well as in typed responses, and an
// older engine sends none at all. These turn "whatever arrived" into the shape
// the components draw, or into null, so nothing downstream has to wonder
// whether a list is there.
import type { LogicReport, LogicView } from '@convsim/shared'

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

/** Where the rules stand, as the player may see it; null when the payload has none. */
export function asLogicView(value: unknown): LogicView | null {
  if (!isRecord(value)) return null
  const view = value as Partial<LogicView>
  if (typeof view.summary !== 'string' || !Array.isArray(view.objectives)) return null
  const outcome = isRecord(view.outcome)
    ? { ...view.outcome, missing: Array.isArray(view.outcome.missing) ? view.outcome.missing : [] }
    : null
  return {
    summary: view.summary,
    facts: Array.isArray(view.facts) ? view.facts : [],
    objectives: view.objectives,
    ledger: isRecord(view.ledger) ? view.ledger : null,
    stage: isRecord(view.stage) && Array.isArray(view.stage.steps) ? view.stage : null,
    outcome,
    tab: isRecord(view.tab) && Array.isArray(view.tab.items) && Array.isArray(view.tab.menu) ? view.tab : null,
  }
}

/** How a conversation was decided, for its debrief; null when the payload has none. */
export function asLogicReport(value: unknown): LogicReport | null {
  if (!isRecord(value)) return null
  const report = value as Partial<LogicReport>
  if (typeof report.summary !== 'string' || !Array.isArray(report.moves)) return null
  const ledger = isRecord(report.ledger)
    ? {
        ...report.ledger,
        steps_text: Array.isArray(report.ledger.steps_text) ? report.ledger.steps_text : [],
        rows: Array.isArray(report.ledger.rows) ? report.ledger.rows : [],
      }
    : null
  return {
    summary: report.summary,
    explain: Array.isArray(report.explain) ? report.explain : [],
    facts: Array.isArray(report.facts) ? report.facts : [],
    moves: report.moves,
    missing: Array.isArray(report.missing) ? report.missing : [],
    stages: Array.isArray(report.stages) ? report.stages : [],
    stage_rows: Array.isArray(report.stage_rows) ? report.stage_rows : [],
    ledger,
    outcome: isRecord(report.outcome) ? report.outcome : null,
    tab: isRecord(report.tab) && Array.isArray(report.tab.items) && Array.isArray(report.tab.menu) ? report.tab : null,
  }
}
