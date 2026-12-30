// SPDX-License-Identifier: Apache-2.0
import type { KeyboardEvent, RefObject } from 'react'
import type { HandsFreeNotice, HandsFreePhase } from '../lib/handsFreeLoop'
import { formatNumber, useTranslation } from '../i18n'
import './HandsFreeStatus.css'

export interface HandsFreeStatusProps {
  /** Where the hands-free loop is (hooks/useHandsFreeLoop.ts). */
  phase: HandsFreePhase
  notice: HandsFreeNotice
  /** The player paused listening. */
  userPaused: boolean
  /** Quiet counted since the player stopped talking. */
  quietMs: number
  /** Quiet needed before the turn is sent. */
  waitMs: number
  /** Whole seconds left of a turn whose limit is near, 0 once it is reached; null until then. */
  turnLeftSeconds?: number | null
  /** The character's name when the pack gives one. */
  counterpartName?: string | null
  /**
   * The character's voice stalled and was given up on, which is why it is the
   * player's turn before the reply was heard to its end.
   */
  voiceStopped?: boolean
  /** The fill of the level meter; the loop sets its width directly. */
  meterRef: RefObject<HTMLSpanElement>
  onTogglePause: () => void
  onSendNow: () => void
  onStartOver: () => void
}

/** What the area shows. The loop's phases, less the ones that look the same. */
type Kind = 'locked' | 'listening' | 'hearing' | 'pausing' | 'sending' | 'reviewing' | 'paused'

function kindOf(phase: HandsFreePhase): Kind {
  switch (phase) {
    case 'off':
    case 'locked':
      return 'locked'
    case 'opening':
    case 'listening':
      return 'listening'
    default:
      return phase
  }
}

// The ring is drawn in a 44-unit box with a radius of 18.
const RING_RADIUS = 18
const RING_LENGTH = 2 * Math.PI * RING_RADIUS

/**
 * The one status area of the hands-free composer.
 *
 * It answers three questions without the player touching anything: whose turn
 * is it, is the microphone on, and how long until what I said is sent. The
 * last is the ring and the count next to it: it runs up while the player is
 * quiet and drops to nothing the moment they carry on, so a pause to think is
 * visibly not the end of a turn.
 *
 * While the other person replies the microphone is off and its control is
 * locked. That is said in words, not only by the colour or the padlock.
 */
export default function HandsFreeStatus({
  phase,
  notice,
  userPaused,
  quietMs,
  waitMs,
  turnLeftSeconds = null,
  counterpartName,
  voiceStopped = false,
  meterRef,
  onTogglePause,
  onSendNow,
  onStartOver,
}: HandsFreeStatusProps) {
  const { t, locale } = useTranslation()
  const kind = kindOf(phase)
  const name = counterpartName?.trim() ?? ''
  const named = name !== ''
  const seconds = formatNumber(waitMs / 1000, locale, { maximumFractionDigits: 1 })

  const title =
    kind === 'locked'
      ? named
        ? t('handsFree.title.lockedNamed', { name })
        : t('handsFree.title.lockedUnnamed')
      : t(`handsFree.title.${kind}`)

  const micOpen = kind === 'listening' || kind === 'hearing' || kind === 'pausing'
  const speaking = kind === 'hearing' || kind === 'pausing'
  // A turn can only be so long. Its last seconds are counted down, so the
  // player hears no turn end that they did not see coming.
  const nearLimit = speaking && turnLeftSeconds !== null

  const detail = nearLimit
    ? turnLeftSeconds > 0
      ? t('handsFree.detail.limitLeft', { seconds: formatNumber(turnLeftSeconds, locale) })
      : t('handsFree.detail.limitReached')
    : kind === 'listening'
      ? named
        ? t('handsFree.detail.listeningNamed', { name, seconds })
        : t('handsFree.detail.listeningUnnamed', { seconds })
      : kind === 'pausing'
        ? named
          ? t('handsFree.detail.pausingNamed', { name, seconds })
          : t('handsFree.detail.pausingUnnamed', { seconds })
        : t(`handsFree.detail.${kind}`)

  // Said aloud only while the microphone is off. A screen reader speaks
  // through the same speakers the microphone listens to: a line read out as
  // the microphone opened would be recorded as the player's own words and
  // sent as their turn. So the line for the other person's turn says ahead of
  // time that the microphone opens by itself, and nothing is read out when it
  // does, nor while the player is speaking or pausing.
  const announcement = micOpen
    ? ''
    : kind === 'locked'
      ? named
        ? t('handsFree.announce.lockedNamed', { name })
        : t('handsFree.announce.lockedUnnamed')
      : t(`handsFree.announce.${kind}`)

  const locked = kind === 'locked'

  const shown = Math.max(0, Math.min(waitMs, quietMs))
  const fraction = waitMs > 0 ? shown / waitMs : 0
  const elapsed = formatNumber(shown / 1000, locale, {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  })

  // One notice at a time. What happened to the player's own words comes
  // first; why the turn came round early is said only while it is their turn.
  const noticeText =
    notice === 'kept'
      ? t('handsFree.notice.kept')
      : notice === 'stt_unavailable'
        ? t('handsFree.notice.sttUnavailable')
        : notice === 'mic_lost' && (kind === 'listening' || kind === 'paused')
          ? t('handsFree.notice.micLost')
        : notice === 'not_heard' && (kind === 'listening' || kind === 'paused')
          ? t('handsFree.notice.notHeard')
          : voiceStopped && (micOpen || kind === 'paused')
            ? t('handsFree.notice.voiceStopped')
            : null

  const micText = locked
    ? t('handsFree.mic.locked')
    : userPaused
      ? t('handsFree.mic.resume')
      : t('handsFree.mic.pause')
  const micLabel = locked
    ? named
      ? t('handsFree.mic.lockedLabelNamed', { name })
      : t('handsFree.mic.lockedLabelUnnamed')
    : micText

  // The keys of the conversation, for a control here that has the focus. The
  // page takes them when nothing has it; a focused button would otherwise
  // take them for itself, and Enter on the microphone control would pause
  // listening when the screen says it sends. Each other button keeps its own
  // Enter and Space: that is how a keyboard presses it.
  function handleKeyDown(e: KeyboardEvent<HTMLElement>) {
    if (!speaking || e.repeat || e.ctrlKey || e.metaKey || e.altKey) return
    const onMic = (e.target as Element | null)?.closest?.('.hands-free-mic') != null
    if (e.key === 'Enter' && onMic) {
      e.preventDefault()
      onSendNow()
    } else if (e.key === 'Escape') {
      e.preventDefault()
      onStartOver()
    }
  }

  return (
    <section
      className={`hands-free is-${kind}`}
      aria-label={t('handsFree.regionLabel')}
      data-testid="hands-free-status"
      data-phase={kind}
      onKeyDown={handleKeyDown}
    >
      <div className="hands-free-row">
        <button
          type="button"
          className="hands-free-mic"
          onClick={onTogglePause}
          disabled={locked}
          aria-label={micLabel}
          aria-keyshortcuts={locked ? undefined : 'Space'}
          data-testid="hands-free-mic"
        >
          <span className="hands-free-mic-icon" aria-hidden="true">
            {locked ? '🔒' : '🎙'}
          </span>
          <span>{micText}</span>
          {!locked && (
            <kbd className="hands-free-kbd" aria-hidden="true">
              Space
            </kbd>
          )}
        </button>

        <div className="hands-free-text">
          <p className="hands-free-title" data-testid="hands-free-title">
            {micOpen && <span className="hands-free-live" aria-hidden="true" />}
            {title}
          </p>
          <p
            className={`hands-free-detail${nearLimit ? ' is-limit' : ''}`}
            data-testid="hands-free-detail"
          >
            {detail}
          </p>
        </div>

        {speaking && (
          <div
            className="hands-free-timer"
            role="timer"
            aria-label={t('handsFree.timer.label')}
            data-testid="hands-free-timer"
          >
            <svg className="hands-free-ring" viewBox="0 0 44 44" aria-hidden="true" focusable="false">
              <circle className="hands-free-ring-track" cx="22" cy="22" r={RING_RADIUS} />
              <circle
                className="hands-free-ring-fill"
                cx="22"
                cy="22"
                r={RING_RADIUS}
                strokeDasharray={RING_LENGTH}
                strokeDashoffset={RING_LENGTH * (1 - fraction)}
              />
            </svg>
            <span className="hands-free-timer-value">
              {t('handsFree.timer.value', { elapsed, total: seconds })}
            </span>
          </div>
        )}
      </div>

      {micOpen && (
        <div className="hands-free-meter" aria-hidden="true" data-testid="hands-free-meter">
          <span className="hands-free-meter-fill" ref={meterRef} />
          <span className="hands-free-meter-mark" />
        </div>
      )}

      {/* Shown, and not read out, while the microphone is open: see above. */}
      {noticeText && (
        <p
          className="hands-free-notice"
          role={micOpen ? undefined : 'status'}
          data-testid="hands-free-notice"
        >
          {noticeText}
        </p>
      )}

      {speaking && (
        <div className="hands-free-actions">
          <button
            type="button"
            className="hands-free-action is-primary"
            onClick={onSendNow}
            aria-keyshortcuts="Enter"
            data-testid="hands-free-send-now"
          >
            {t('handsFree.sendNow')}
            <kbd className="hands-free-kbd" aria-hidden="true">
              Enter
            </kbd>
          </button>
          <button
            type="button"
            className="hands-free-action"
            onClick={onStartOver}
            aria-keyshortcuts="Escape"
            data-testid="hands-free-start-over"
          >
            {t('handsFree.startOver')}
            <kbd className="hands-free-kbd" aria-hidden="true">
              Esc
            </kbd>
          </button>
        </div>
      )}

      <p className="hands-free-sr" role="status" aria-live="polite" data-testid="hands-free-announce">
        {announcement}
      </p>
    </section>
  )
}
