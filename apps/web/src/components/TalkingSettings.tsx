// SPDX-License-Identifier: Apache-2.0
import { useState } from 'react'
import { useTranslation } from '../i18n'
import { useSteamAchievements, SteamAchievement } from '../hooks/useSteamAchievements'
import {
  DEFAULT_HANDS_FREE_WAIT_MS,
  HANDS_FREE_WAIT_CHOICES_MS,
  getHandsFreeWaitMs,
  getReviewBeforeSend,
  setHandsFreeWaitMs,
  setReviewBeforeSend,
} from '../lib/voicePrefs'

/**
 * How the player talks: the hands-free wait, and whether a spoken line is
 * shown for checking before it is sent (lib/voicePrefs.ts).
 *
 * Both are kept on this computer and ask nothing of the engine, so the same
 * two controls are in every edition: inside Settings → Voice output in the
 * full app, and as a section of their own in the demo, whose Settings has no
 * voice panel. A conversation reads them when its reply box opens.
 */
export default function TalkingSettings() {
  const { t } = useTranslation()
  const { unlock } = useSteamAchievements()
  const [waitMs, setWaitMsState] = useState(getHandsFreeWaitMs)
  const [reviewBeforeSend, setReviewBeforeSendState] = useState(getReviewBeforeSend)

  function handleWaitChange(ms: number) {
    setHandsFreeWaitMs(ms)
    setWaitMsState(getHandsFreeWaitMs())
    void unlock(SteamAchievement.VOICE_TUNED)
  }

  function handleReviewToggle() {
    const next = !reviewBeforeSend
    setReviewBeforeSendState(next)
    setReviewBeforeSend(next)
    void unlock(SteamAchievement.VOICE_TUNED)
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }} data-testid="talking-settings">
      <div>
        <label
          htmlFor="hands-free-wait"
          style={{ display: 'block', fontWeight: 500, fontSize: '0.875rem', marginBottom: '0.35rem' }}
        >
          {t('settings.talking.waitLabel')}
        </label>
        <select
          id="hands-free-wait"
          data-testid="select-hands-free-wait"
          value={waitMs}
          onChange={(e) => handleWaitChange(Number(e.target.value))}
          style={{
            padding: '0.4rem 0.6rem',
            background: 'rgba(255,255,255,0.05)',
            border: '1px solid rgba(255,255,255,0.15)',
            borderRadius: '4px',
            color: '#d4d4d8',
            fontSize: '0.875rem',
          }}
        >
          {HANDS_FREE_WAIT_CHOICES_MS.map((ms) => (
            <option key={ms} value={ms}>
              {t(
                ms === DEFAULT_HANDS_FREE_WAIT_MS
                  ? 'settings.talking.waitOptionRecommended'
                  : 'settings.talking.waitOption',
                { seconds: ms / 1000 },
              )}
            </option>
          ))}
        </select>
        <p style={{ margin: '0.25rem 0 0', fontSize: '0.8rem', color: '#71717a' }}>
          {t('settings.talking.waitHelp')}
        </p>
      </div>
      <label style={{ display: 'flex', alignItems: 'flex-start', gap: '0.6rem', cursor: 'pointer' }}>
        <input
          type="checkbox"
          data-testid="toggle-review-before-send"
          checked={reviewBeforeSend}
          onChange={handleReviewToggle}
          style={{ marginTop: '0.15rem', flexShrink: 0 }}
        />
        <span>
          <span style={{ fontWeight: 500, fontSize: '0.875rem' }}>{t('settings.talking.reviewLabel')}</span>
          <span style={{ display: 'block', fontSize: '0.8rem', color: '#71717a' }}>
            {t('settings.talking.reviewHelp')}
          </span>
        </span>
      </label>
    </div>
  )
}
