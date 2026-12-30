// SPDX-License-Identifier: Apache-2.0
//
// "How this was decided": the rules' own account of a finished conversation.
//
// The rest of the debrief is written by a model that read the transcript.
// This part is not. The engine kept score while the conversation ran
// (services/convsim-core/convsim_core/scenario_logic), and `LogicReport` is
// that score in full: the rules in plain words, what each turn earned and
// why, every move it was looking for and the turn it found it on, and the
// figures the scenario kept back until now (a floor, the steps there were to
// give, what a deal left on the table).
//
// So it is drawn as a record, not as feedback: nothing here is rounded,
// reworded or judged by this component. Every figure arrives formatted and
// every sentence arrives written.
import type {
  LogicReport,
  LogicReportLedger,
  LogicReportMove,
  LogicReportStage,
  LogicReportStageRow,
} from '@convsim/shared'
import { useTranslation, type TranslateFn } from '../i18n'
import { RulesBill } from './ScenarioRules'
import './ScenarioRules.css'

function foundByText(t: TranslateFn, foundBy: LogicReportMove['found_by']): string {
  if (foundBy === 'code') return t('rules.report.foundBy.code')
  if (foundBy === 'model') return t('rules.report.foundBy.model')
  return t('rules.report.foundBy.either')
}

function Verdict({ report }: { report: LogicReport }) {
  const { t } = useTranslation()
  const outcome = report.outcome
  const ledgerVerdict = report.ledger?.verdict?.trim() ?? ''
  const won = outcome?.ending === 'success'
  const label = outcome?.label?.trim() ?? ''
  const text = outcome?.text?.trim() ?? ''
  const missing = outcome?.missing?.length ? outcome.missing : report.missing
  const decided = outcome !== null
  return (
    <div
      className={`rules-outcome ${decided ? (won ? 'is-success' : 'is-failure') : ''}`}
      data-testid="rules-report-verdict"
      data-ending={outcome?.ending ?? ''}
    >
      <p className="rules-outcome-label">
        {decided && <span aria-hidden="true">{won ? '✓ ' : '✕ '}</span>}
        {decided
          ? label || (won ? t('rules.outcome.success') : t('rules.outcome.failure'))
          : t('rules.report.noVerdict')}
      </p>
      {text !== '' && <p className="rules-outcome-text">{text}</p>}
      {ledgerVerdict !== '' && (
        <p className="rules-verdict" data-testid="rules-report-ledger-verdict">
          {ledgerVerdict}
        </p>
      )}
      {outcome?.failed_on && (
        <p className="rules-outcome-why" data-testid="rules-report-failed-on">
          <strong>{t('rules.outcome.failedOn')}</strong> {outcome.failed_on}
        </p>
      )}
      {missing.length > 0 && (
        <p className="rules-outcome-why" data-testid="rules-report-missing">
          <strong>{decided ? t('rules.outcome.missing') : t('rules.report.notDone')}</strong>{' '}
          {missing.join(' · ')}
        </p>
      )}
    </div>
  )
}

/** One line per turn: what the player put forward and what it earned. */
function TurnByTurn({ report }: { report: LogicReport }) {
  const { t } = useTranslation()
  const ledgerRows = report.ledger?.rows ?? []
  const stageRows: LogicReportStageRow[] = report.stage_rows ?? []
  if (ledgerRows.length === 0 && stageRows.length === 0) return null
  // A negotiation is told by its rulings. A staged conversation is told by
  // its stages, and a scenario is one or the other.
  return (
    <div className="rules-report-card" data-testid="rules-report-turns">
      <h3>{t('rules.report.turns')}</h3>
      <ol className="rules-turns">
        {ledgerRows.length > 0
          ? ledgerRows.map((row, i) => (
              <li key={`${row.turn ?? i}-${i}`} className="rules-turn" data-testid="rules-report-turn">
                <span className="rules-turn-number">
                  {t('rules.report.turn', { number: row.turn ?? i + 1 })}
                </span>
                <span className="rules-turn-body">{row.text}</span>
              </li>
            ))
          : stageRows.map((row, i) => (
              <li key={`${row.turn ?? i}-${i}`} className="rules-turn" data-testid="rules-report-turn">
                <span className="rules-turn-number">
                  {t('rules.report.turn', { number: row.turn ?? i + 1 })}
                </span>
                <span className="rules-turn-body">
                  {row.stage && <span className="rules-turn-stage">{row.stage}</span>}
                  {row.moves.length > 0 && (
                    <span className="rules-turn-moves">
                      {t('rules.report.youDid', { moves: row.moves.join('; ') })}
                    </span>
                  )}
                  {row.text !== '' && <span>{row.text}</span>}
                  {row.text === '' && row.moves.length === 0 && (
                    <span className="rules-turn-moves">{t('rules.report.nothingCounted')}</span>
                  )}
                </span>
              </li>
            ))}
      </ol>
    </div>
  )
}

function Moves({ moves }: { moves: LogicReportMove[] }) {
  const { t } = useTranslation()
  if (moves.length === 0) return null
  return (
    <div className="rules-report-card" data-testid="rules-report-moves">
      <h3>{t('rules.report.moves')}</h3>
      <ul className="rules-moves">
        {moves.map((move) => {
          // A move that works against the player is "done" when it was made;
          // the tick says it happened, not that it was good. The verdict
          // above says what it cost.
          const turns = move.turns.join(', ')
          return (
            <li
              key={move.id}
              className={`rules-move rules-objective${move.done ? ' is-done' : ' is-missed'}`}
              data-testid={`rules-report-move-${move.id}`}
              data-done={move.done ? 'true' : 'false'}
            >
              <span className="rules-objective-mark" aria-hidden="true">
                ✓
              </span>
              <span className="rules-move-body">
                <span className="rules-move-label">{move.label}</span>
                <span className="rules-move-meta">
                  <span>
                    {move.done
                      ? move.turns.length === 1
                        ? t('rules.report.onTurn', { turns })
                        : t('rules.report.onTurns', { turns })
                      : t('rules.report.never')}
                  </span>
                  {move.required && (
                    <span className="rules-tag">
                      {move.needed > 1
                        ? t('rules.report.neededTimes', { needed: move.needed })
                        : t('rules.needed')}
                    </span>
                  )}
                  {move.hidden && <span className="rules-tag is-kept">{t('rules.report.hidden')}</span>}
                  <span>{foundByText(t, move.found_by)}</span>
                </span>
              </span>
            </li>
          )
        })}
      </ul>
    </div>
  )
}

function Figures({ ledger }: { ledger: LogicReportLedger }) {
  const { t } = useTranslation()
  const rows: Array<{ key: string; label: string; text: string; kept?: boolean }> = [
    { key: 'opening', label: t('rules.report.opening'), text: ledger.opening_text },
  ]
  if (ledger.steps_text.length > 0) {
    rows.push({
      key: 'steps',
      label: t('rules.report.steps'),
      text: ledger.steps_text.join(' → '),
      kept: true,
    })
  }
  if (ledger.final_text) {
    rows.push({ key: 'final', label: t('rules.report.finalOffer'), text: ledger.final_text, kept: true })
  }
  if (ledger.limit_text) {
    rows.push({ key: 'limit', label: t('rules.report.limit'), text: ledger.limit_text, kept: true })
  }
  if (ledger.target_text) {
    rows.push({ key: 'target', label: t('rules.table.target'), text: ledger.target_text })
  }
  if (ledger.agreed_text) {
    rows.push({ key: 'agreed', label: t('rules.table.agreed'), text: ledger.agreed_text })
  } else {
    rows.push({ key: 'position', label: t('rules.report.endedAt'), text: ledger.position_text })
    if (ledger.last_offer_text) {
      rows.push({ key: 'last-offer', label: t('rules.report.yourLast'), text: ledger.last_offer_text })
    }
  }
  if (ledger.left_on_table_text) {
    rows.push({ key: 'left', label: t('rules.report.leftOnTable'), text: ledger.left_on_table_text })
  }
  return (
    <div className="rules-report-card" data-testid="rules-report-figures">
      <h3>{t('rules.report.figures')}</h3>
      <dl className="rules-ladder">
        {rows.map((row) => (
          <div key={row.key} className="rules-fact" data-testid={`rules-report-figure-${row.key}`}>
            <dt>
              {row.label}
              {row.kept && (
                <>
                  {' '}
                  <span className="rules-tag is-kept">{t('rules.report.keptBack')}</span>
                </>
              )}
            </dt>
            <dd>{row.text}</dd>
          </div>
        ))}
      </dl>
    </div>
  )
}

function stageStatus(t: TranslateFn, stage: LogicReportStage): string {
  if (stage.skipped) return t('rules.report.stageSkipped')
  if (!stage.reached) return t('rules.report.stageNotReached')
  if (stage.turn === null) return stage.completed ? t('rules.report.stageDone') : t('rules.report.stageOpen')
  const from =
    stage.turn === 0
      ? t('rules.report.stageFromOpening')
      : t('rules.report.stageFromTurn', { turn: stage.turn })
  return stage.completed ? from : `${from} ${t('rules.report.stageUnfinished')}`
}

function Stages({ stages }: { stages: LogicReportStage[] }) {
  const { t } = useTranslation()
  if (stages.length === 0) return null
  return (
    <div className="rules-report-card" data-testid="rules-report-stages">
      <h3>{t('rules.report.stages')}</h3>
      <ol className="rules-stage-list">
        {stages.map((stage, i) => (
          <li
            key={stage.id}
            className={`rules-stage-item${stage.reached ? '' : ' is-unreached'}`}
            data-testid={`rules-report-stage-${stage.id}`}
          >
            <span className="rules-stage-item-number" aria-hidden="true">
              {String(i + 1).padStart(2, '0')}
            </span>
            <span>
              <span className="rules-stage-item-label">{stage.label}</span>
              <span className="rules-stage-item-how">{stageStatus(t, stage)}</span>
              {stage.how !== '' && <span className="rules-stage-item-how">{stage.how}</span>}
            </span>
          </li>
        ))}
      </ol>
    </div>
  )
}

export default function RulesReport({ report }: { report: LogicReport }) {
  const { t } = useTranslation()
  const keptFacts = report.facts.filter((fact) => fact.private)
  const knownFacts = report.facts.filter((fact) => !fact.private)
  return (
    <section
      className="rules rules-report"
      aria-labelledby="rules-report-heading"
      data-testid="rules-report"
    >
      <div>
        <h2 id="rules-report-heading" className="rules-report-heading">
          {t('rules.report.heading')}
        </h2>
        <p className="rules-report-intro">{t('rules.report.intro')}</p>
      </div>

      <Verdict report={report} />

      {report.explain.length > 0 && (
        <div className="rules-report-card" data-testid="rules-report-explain">
          <h3>{t('rules.report.rules')}</h3>
          <ul className="rules-explain">
            {report.explain.map((line, i) => (
              <li key={i}>{line}</li>
            ))}
          </ul>
        </div>
      )}

      <TurnByTurn report={report} />

      <Moves moves={report.moves} />

      {report.ledger && <Figures ledger={report.ledger} />}

      {report.facts.length > 0 && (
        <div className="rules-report-card" data-testid="rules-report-facts">
          <h3>{t('rules.report.facts')}</h3>
          <dl className="rules-facts">
            {[...knownFacts, ...keptFacts].map((fact) => (
              <div key={fact.id} className="rules-fact" data-testid={`rules-report-fact-${fact.id}`}>
                <dt>
                  {fact.label}
                  {fact.private && (
                    <>
                      {' '}
                      <span className="rules-tag is-kept">{t('rules.report.keptBack')}</span>
                    </>
                  )}
                </dt>
                <dd>{fact.text}</dd>
              </div>
            ))}
          </dl>
        </div>
      )}

      <Stages stages={report.stages} />

      {report.tab && report.tab.items.length > 0 && (
        <div className="rules-report-card" data-testid="rules-report-bill">
          <h3>{t('rules.bill.heading')}</h3>
          <RulesBill tab={report.tab} />
        </div>
      )}
    </section>
  )
}
