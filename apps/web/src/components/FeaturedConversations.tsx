// SPDX-License-Identifier: Apache-2.0
//
// What Home opens on in both editions: five cards, each one click from a real
// conversation. No search, no filters, no folders. In the demo (issue #495) they
// are all there is; in the full app the Scenario Library holds the rest.
//
// The five come from the engine (GET /api/health → featured_scenario_ids),
// rendered in the engine's curated order. When a demo's engine has not named
// them (older core, or a bundle built as demo against a full engine in dev) the
// cards fall back to whatever the scenario list returns, so the screen never
// dead-ends. The full app then shows no cards: its library link is still there.
import { Link } from 'react-router-dom'
import type { ScenarioInfo } from '@convsim/shared'
import type { ScenariosResult } from '../api/useScenarios'
import { useEdition } from '../edition'
import { useTranslation } from '../i18n'
import { languageLabel } from '../lib/languageLabel'

// The scripted tutorial is internal content (issue #473) and never a card.
const _HIDDEN_SCENARIO_IDS = new Set(['first_words_tutorial'])

function playable(scenarios: ScenarioInfo[]): ScenarioInfo[] {
  return scenarios.filter((s) => !_HIDDEN_SCENARIO_IDS.has(s.scenario_id))
}

export function orderFeaturedScenarios(
  scenarios: ScenarioInfo[],
  curatedIds: string[] | null,
): ScenarioInfo[] {
  const visible = playable(scenarios)
  if (!curatedIds || curatedIds.length === 0) return visible
  const byId = new Map(visible.map((s) => [s.scenario_id, s]))
  return curatedIds.map((id) => byId.get(id)).filter((s): s is ScenarioInfo => s != null)
}

/**
 * The cards Home opens on, once the scenario list is in; null where the section
 * is not shown at all. The demo always shows it. The full app does without when
 * the engine names no list or none of it is installed: its Home already says
 * when the engine is down or no packs are installed.
 */
export function useFeaturedCards(result: ScenariosResult): ScenarioInfo[] | null {
  const { edition, featuredScenarioIds } = useEdition()
  const isDemo = edition === 'demo'
  if (!isDemo && featuredScenarioIds == null) return null
  const cards = orderFeaturedScenarios(result.scenarios, featuredScenarioIds)
  return !isDemo && result.state !== 'loading' && cards.length === 0 ? null : cards
}

export default function FeaturedConversations({ result }: { result: ScenariosResult }) {
  const { t } = useTranslation()
  const isDemo = useEdition().edition === 'demo'
  const cards = useFeaturedCards(result)
  if (cards == null) return null

  const words = isDemo ? 'demo.conversations' : 'home.featured'
  return (
    <section aria-label={t(`${words}.heading`)} data-testid="featured-conversations">
      <h2 style={{ fontSize: '1rem', fontWeight: 600, marginBottom: '0.25rem' }}>
        {t(`${words}.heading`)}
      </h2>
      <p style={{ margin: '0 0 0.85rem', color: '#a1a1aa', fontSize: '0.875rem' }}>
        {t(`${words}.subheading`)}
      </p>

      {result.state === 'loading' && (
        <p style={{ color: '#71717a', fontSize: '0.875rem' }} aria-busy="true">
          {t('home.featured.loading')}
        </p>
      )}
      {result.state === 'error' && (
        <p role="alert" style={{ color: '#f87171', fontSize: '0.875rem' }}>
          {t('demo.conversations.error')}
        </p>
      )}
      {result.state === 'ready' && cards.length === 0 && (
        <p role="status" style={{ color: '#fbbf24', fontSize: '0.875rem' }}>
          {t('demo.conversations.empty')}
        </p>
      )}

      {cards.length > 0 && (
        <ol
          // Explicit list role: WebKit drops list semantics from `list-style:
          // none` lists, and in the demo this list IS the navigation.
          role="list"
          style={{
            listStyle: 'none',
            padding: 0,
            margin: 0,
            display: 'grid',
            // Never more than three to a row: five cards are then three and
            // two, not four and a stray one, and the text stays readable.
            gridTemplateColumns: 'repeat(auto-fill, minmax(max(17rem, 32%), 1fr))',
            gap: '0.75rem',
          }}
        >
          {cards.map((s, i) => (
            <li
              key={s.scenario_id}
              data-testid="featured-conversation-card"
              style={{
                display: 'flex',
                flexDirection: 'column',
                gap: '0.4rem',
                padding: '1rem 1.1rem',
                border: '1px solid rgba(255,255,255,0.1)',
                borderRadius: '10px',
                background: 'rgba(255,255,255,0.03)',
              }}
            >
              <p
                style={{
                  margin: 0,
                  fontSize: '0.75rem',
                  color: '#a5b4fc',
                  textTransform: 'uppercase',
                  letterSpacing: '0.06em',
                  fontWeight: 600,
                }}
              >
                {isDemo ? `${t('demo.conversations.ordinal', { n: i + 1 })} · ` : ''}
                {s.pack_name}
              </p>
              <h3 style={{ margin: 0, fontSize: '1.05rem', color: '#f4f4f5' }}>{s.title}</h3>
              <p style={{ margin: 0, fontSize: '0.825rem', color: '#a1a1aa', lineHeight: 1.5 }}>
                {s.summary}
              </p>
              <p style={{ margin: '0.15rem 0 0', fontSize: '0.8rem', color: '#71717a' }}>
                {t('home.featured.role', { role: s.player_role.label })} ·{' '}
                {s.estimated_length_label}
                {s.supported_languages.length > 0 && s.supported_languages[0] !== 'en'
                  ? ` · ${t('home.featured.language', { language: languageLabel(s.supported_languages[0]) })}`
                  : ''}
              </p>
              <Link
                to={`/setup/${s.scenario_id}`}
                aria-label={t('home.featured.startLabel', { title: s.title })}
                style={{
                  marginTop: 'auto',
                  alignSelf: 'flex-start',
                  padding: '0.4rem 0.9rem',
                  borderRadius: '4px',
                  background: 'rgba(99,102,241,0.85)',
                  color: '#fff',
                  fontWeight: 600,
                  fontSize: '0.85rem',
                  textDecoration: 'none',
                }}
              >
                {t('home.featured.start')}
              </Link>
            </li>
          ))}
          {!isDemo && (
            <li style={{ display: 'flex' }}>
              <Link
                to="/library"
                data-testid="featured-see-all"
                style={{
                  flex: 1,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  minHeight: '5rem',
                  padding: '1rem 1.1rem',
                  border: '1px dashed rgba(255,255,255,0.2)',
                  borderRadius: '10px',
                  color: '#c7d2fe',
                  fontWeight: 600,
                  textAlign: 'center',
                  textDecoration: 'none',
                }}
              >
                {t('home.featured.seeAll', { count: playable(result.scenarios).length })}
              </Link>
            </li>
          )}
        </ol>
      )}
    </section>
  )
}
