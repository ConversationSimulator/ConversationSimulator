// SPDX-License-Identifier: Apache-2.0
//
// A scenario's rules, shown to the player before and during a conversation.
//
// What decides a conversation is not the model's mood. Each scenario declares
// rules (its `logic` block) and the engine plays them: it reads the player's
// line, rules on it, and only then lets the model speak. The engine reports
// where things stand as a `LogicView`, and these two components draw it:
//
//   RulesBrief  on the conversation brief: the rules in a sentence, the facts
//               both sides argue from, the figure the other side opens at,
//               and what counts.
//   RulesLive   on the conversation screen, beside the conversation (above
//               the transcript in a narrow window): the figures on the table, the bill,
//               the step being played, and each thing that counts ticked off
//               as the engine finds it.
//
// Neither works anything out. Every figure arrives formatted, every label is
// the scenario's own, and a thing is "done" because the engine says so. A
// screen that did its own arithmetic could disagree with the ruling the
// character was just given, and the point of the rules is that nothing can.
import { useEffect, useRef, useState } from 'react'
import type {
  LogicFact,
  LogicLedgerView,
  LogicObjective,
  LogicOutcomeView,
  LogicStageView,
  LogicTabView,
  LogicView,
} from '@convsim/shared'
import { useTranslation, type TranslateFn } from '../i18n'
import { releasePointerFocus } from '../lib/pageKeys'
import './ScenarioRules.css'

function theirLabel(t: TranslateFn, name: string, label: string): string {
  return name !== ''
    ? t('rules.table.theirsNamed', { name, label })
    : t('rules.table.theirsUnnamed', { label })
}

// ---------------------------------------------------------------------------
// The pieces
// ---------------------------------------------------------------------------

export function RulesFacts({ facts }: { facts: LogicFact[] }) {
  if (facts.length === 0) return null
  return (
    <dl className="rules-facts" data-testid="rules-facts">
      {facts.map((fact) => (
        <div key={fact.id} className="rules-fact">
          <dt>{fact.label}</dt>
          <dd>{fact.text}</dd>
        </div>
      ))}
    </dl>
  )
}

/**
 * What counts, as a checklist.
 *
 * `live` draws the tick and the count so far; the brief lists the same things
 * with nothing ticked. `fresh` holds the ids ticked by the latest turn, which
 * are lit for a moment.
 */
export function RulesObjectives({
  objectives,
  live,
  fresh,
}: {
  objectives: LogicObjective[]
  live: boolean
  fresh?: ReadonlySet<string>
}) {
  const { t } = useTranslation()
  if (objectives.length === 0) return null
  return (
    <ul className="rules-objectives" data-testid="rules-objectives">
      {objectives.map((objective) => {
        const done = live && objective.done
        const counted = objective.needed > 1
        const classes = ['rules-objective']
        if (done) classes.push('is-done')
        if (fresh?.has(objective.id)) classes.push('is-new')
        return (
          <li
            key={objective.id}
            className={classes.join(' ')}
            data-testid={`rules-objective-${objective.id}`}
            data-done={done ? 'true' : 'false'}
          >
            <span className="rules-objective-mark" aria-hidden="true">
              ✓
            </span>
            <span className="rules-objective-text">
              {live && (
                <span className="rules-sr">
                  {done ? t('rules.doneWord') : t('rules.notDoneWord')}{' '}
                </span>
              )}
              {objective.label}
            </span>
            <span className="rules-objective-tags">
              {counted && (
                <span className="rules-tag is-count">
                  {live
                    ? t('rules.progress', {
                        count: Math.min(objective.count, objective.needed),
                        needed: objective.needed,
                      })
                    : t('rules.times', { needed: objective.needed })}
                </span>
              )}
              {objective.required && <span className="rules-tag">{t('rules.needed')}</span>}
            </span>
          </li>
        )
      })}
    </ul>
  )
}

/** The two figures on the table. On the brief only the other side has one yet. */
export function RulesLedger({
  ledger,
  counterpartName,
  live,
}: {
  ledger: LogicLedgerView
  counterpartName: string
  live: boolean
}) {
  const { t } = useTranslation()
  const agreed = ledger.agreed_text
  return (
    <dl className="rules-figures" data-testid="rules-ledger">
      {agreed ? (
        <div className="rules-figure is-agreed" data-testid="rules-ledger-agreed">
          <dt>{t('rules.table.agreed')}</dt>
          <dd>{agreed}</dd>
        </div>
      ) : (
        <>
          <div
            className={`rules-figure is-theirs${ledger.npc_figure === 0 ? ' is-empty' : ''}`}
            data-testid="rules-ledger-theirs"
          >
            <dt>{theirLabel(t, counterpartName, ledger.label)}</dt>
            <dd>
              {ledger.npc_text}
              {ledger.npc_final && (
                <span className="rules-figure-note">{t('rules.table.final')}</span>
              )}
            </dd>
          </div>
          {live && (
            <div
              className={`rules-figure is-yours${ledger.player_text ? '' : ' is-empty'}`}
              data-testid="rules-ledger-yours"
            >
              <dt>{t('rules.table.yours')}</dt>
              <dd>{ledger.player_text ?? t('rules.table.noOffer')}</dd>
            </div>
          )}
        </>
      )}
      {ledger.target_text && (
        <div className="rules-figure" data-testid="rules-ledger-target">
          <dt>{t('rules.table.target')}</dt>
          <dd>{ledger.target_text}</dd>
        </div>
      )}
    </dl>
  )
}

/** The steps of a conversation that shows them, with the one being played marked. */
export function RulesStage({ stage, live }: { stage: LogicStageView; live: boolean }) {
  const { t } = useTranslation()
  return (
    <>
      {live && (
        <p className="rules-stage-position" data-testid="rules-stage-position">
          {stage.done
            ? t('rules.stage.done')
            : t('rules.stage.position', {
                index: stage.index,
                total: stage.total,
                label: stage.label,
              })}
        </p>
      )}
      <ol className="rules-steps" data-testid="rules-steps">
        {stage.steps.map((label, i) => {
          const number = i + 1
          const current = live && !stage.done && number === stage.index
          const past = live && (stage.done || number < stage.index)
          return (
            <li
              key={`${number}-${label}`}
              className={`rules-step${current ? ' is-current' : ''}${past ? ' is-past' : ''}`}
              aria-current={current ? 'step' : undefined}
            >
              <span className="rules-step-number" aria-hidden="true">
                {number}
              </span>
              {label}
            </li>
          )
        })}
      </ol>
    </>
  )
}

/** What has been ordered and what it comes to. */
export function RulesBill({ tab }: { tab: LogicTabView }) {
  const { t } = useTranslation()
  if (tab.items.length === 0) {
    return (
      <p className="rules-bill-empty" data-testid="rules-bill-empty">
        {t('rules.bill.empty')}
      </p>
    )
  }
  return (
    <ul className="rules-bill" data-testid="rules-bill">
      {tab.items.map((item) => (
        <li key={item.id} className="rules-bill-row">
          <span>
            {item.count} × {item.label}
          </span>
          <span>{item.amount_text}</span>
        </li>
      ))}
      {tab.total_text && (
        <li className="rules-bill-row rules-bill-total" data-testid="rules-bill-total">
          <span>{t('rules.bill.total')}</span>
          <span>{tab.total_text}</span>
        </li>
      )}
    </ul>
  )
}

export function RulesMenu({ tab }: { tab: LogicTabView }) {
  if (tab.menu.length === 0) return null
  return (
    <ul className="rules-menu" data-testid="rules-menu">
      {tab.menu.map((item) => (
        <li key={item.id} className="rules-menu-item">
          <span>{item.label}</span>
          <span className="rules-menu-price">{item.price_text}</span>
        </li>
      ))}
    </ul>
  )
}

/** The verdict, once the rules have reached one. */
export function RulesOutcome({ outcome }: { outcome: LogicOutcomeView }) {
  const { t } = useTranslation()
  const won = outcome.ending === 'success'
  const label = outcome.label?.trim() || (won ? t('rules.outcome.success') : t('rules.outcome.failure'))
  return (
    <div
      className={`rules-outcome ${won ? 'is-success' : 'is-failure'}`}
      role="status"
      data-testid="rules-outcome"
      data-ending={outcome.ending ?? ''}
    >
      <p className="rules-outcome-label">
        <span aria-hidden="true">{won ? '✓ ' : '✕ '}</span>
        {label}
      </p>
      {outcome.text && <p className="rules-outcome-text">{outcome.text}</p>}
      {outcome.failed_on && (
        <p className="rules-outcome-why" data-testid="rules-outcome-failed-on">
          <strong>{t('rules.outcome.failedOn')}</strong> {outcome.failed_on}
        </p>
      )}
      {outcome.missing.length > 0 && (
        <p className="rules-outcome-why" data-testid="rules-outcome-missing">
          <strong>{t('rules.outcome.missing')}</strong> {outcome.missing.join(' · ')}
        </p>
      )}
    </div>
  )
}

// ---------------------------------------------------------------------------
// On the brief
// ---------------------------------------------------------------------------

export function RulesBrief({
  view,
  counterpartName,
}: {
  view: LogicView
  counterpartName?: string | null
}) {
  const { t } = useTranslation()
  const name = counterpartName?.trim() ?? ''
  return (
    <section className="rules rules-brief" aria-labelledby="rules-brief-heading" data-testid="brief-rules">
      <h2 id="rules-brief-heading" className="rules-eyebrow">
        {t('rules.heading')}
      </h2>
      <p className="rules-summary" data-testid="brief-rules-summary">
        {view.summary}
      </p>
      {view.ledger && (
        <div className="rules-block">
          <h3 className="rules-label">{t('rules.table.opening')}</h3>
          <RulesLedger ledger={view.ledger} counterpartName={name} live={false} />
        </div>
      )}
      {view.facts.length > 0 && (
        <div className="rules-block">
          <h3 className="rules-label">{t('rules.facts')}</h3>
          <RulesFacts facts={view.facts} />
        </div>
      )}
      {view.stage && (
        <div className="rules-block">
          <h3 className="rules-label">{t('rules.stage.steps')}</h3>
          <RulesStage stage={view.stage} live={false} />
        </div>
      )}
      {view.tab && view.tab.menu.length > 0 && (
        <div className="rules-block">
          <h3 className="rules-label">{t('rules.bill.menu')}</h3>
          <RulesMenu tab={view.tab} />
        </div>
      )}
      {view.objectives.length > 0 && (
        <div className="rules-block">
          <h3 className="rules-label">{t('rules.counts')}</h3>
          <RulesObjectives objectives={view.objectives} live={false} />
        </div>
      )}
    </section>
  )
}

// ---------------------------------------------------------------------------
// On the conversation screen
// ---------------------------------------------------------------------------

/**
 * The ids of the objectives the latest view ticked further than the one
 * before it. Empty for the first view a conversation shows, so a resumed
 * session does not light everything it had already earned.
 */
function useFreshlyEarned(objectives: LogicObjective[]): ReadonlySet<string> {
  const seenRef = useRef<Map<string, number> | null>(null)
  const [fresh, setFresh] = useState<ReadonlySet<string>>(() => new Set())
  // A stable description of the counts, so the effect runs when one changes
  // and not on every render that happens to rebuild the array.
  const signature = objectives.map((o) => `${o.id}:${o.count}`).join('|')
  useEffect(() => {
    const seen = seenRef.current
    const next = new Map<string, number>()
    const earned = new Set<string>()
    for (const objective of objectives) {
      next.set(objective.id, objective.count)
      if (seen !== null && objective.count > (seen.get(objective.id) ?? 0)) earned.add(objective.id)
    }
    seenRef.current = next
    // Nothing lit and nothing to light is the usual case: keep the same set,
    // so the first view of every conversation does not render twice.
    setFresh((lit) => (earned.size === 0 && lit.size === 0 ? lit : earned))
    // `objectives` is read through `signature`.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [signature])
  return fresh
}

export function RulesLive({
  view,
  counterpartName,
}: {
  view: LogicView
  counterpartName?: string | null
}) {
  const { t } = useTranslation()
  const name = counterpartName?.trim() ?? ''
  const fresh = useFreshlyEarned(view.objectives)
  const hasDetails = view.summary.trim() !== '' || view.facts.length > 0 || (view.tab?.menu.length ?? 0) > 0
  return (
    <section className="rules rules-live" aria-label={t('rules.regionLabel')} data-testid="rules-panel">
      <div className="rules-live-head">
        <h2 className="rules-eyebrow">{t('rules.liveHeading')}</h2>
        <p className="rules-live-note">{t('rules.liveNote')}</p>
      </div>

      {view.outcome && <RulesOutcome outcome={view.outcome} />}

      <div className="rules-live-grid">
        {view.ledger && (
          <div className="rules-block">
            <h3 className="rules-label">{t('rules.table.heading')}</h3>
            <RulesLedger ledger={view.ledger} counterpartName={name} live />
          </div>
        )}
        {view.tab && (
          <div className="rules-block">
            <h3 className="rules-label">{t('rules.bill.heading')}</h3>
            <RulesBill tab={view.tab} />
          </div>
        )}
        {view.stage && (
          <div className="rules-block">
            <h3 className="rules-label">{t('rules.stage.heading')}</h3>
            <RulesStage stage={view.stage} live />
          </div>
        )}
        {view.objectives.length > 0 && (
          <div className="rules-block">
            <h3 className="rules-label">{t('rules.counts')}</h3>
            <RulesObjectives objectives={view.objectives} live fresh={fresh} />
          </div>
        )}
      </div>

      {hasDetails && (
        <details className="rules-details" data-testid="rules-details">
          {/* Clicked with a pointer, it gives the keyboard back to the
              conversation: Space and Enter are the reply box's again. */}
          <summary onClick={releasePointerFocus}>{t('rules.showRules')}</summary>
          <div className="rules-details-body">
            {view.summary.trim() !== '' && <p className="rules-summary">{view.summary}</p>}
            <RulesFacts facts={view.facts} />
            {view.tab && <RulesMenu tab={view.tab} />}
          </div>
        </details>
      )}
    </section>
  )
}
