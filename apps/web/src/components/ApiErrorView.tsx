// SPDX-License-Identifier: Apache-2.0
import type { ApiError } from '../api/errors'
import { ERROR_COPY, turnErrorKey } from '../api/errors'
import { useTranslation } from '../i18n'
import { CopyDiagnosticsButton } from './CopyDiagnosticsButton'

interface ApiErrorViewProps {
  error: ApiError
  onRetry?: () => void
  /** The words on the retry button, when the surface has its own. */
  retryLabel?: string
  /** One more sentence after the cause: what the surface did about it. */
  note?: string
  context?: string
  compact?: boolean
}

export function ApiErrorView({ error, onRetry, retryLabel, note, context, compact = false }: ApiErrorViewProps) {
  const { t } = useTranslation()
  const kindCopy = ERROR_COPY[error.kind]
  // A turn that did not happen has words of its own (issues #541, #540): a
  // reply that took too long, a model that is not running and a reply that
  // was stopped are three different things to a player, and "Request failed"
  // told them apart only in the small print.
  const turnKey = turnErrorKey(error)
  const copy = turnKey
    ? {
        title: t(`turnErrors.${turnKey}.title`),
        description: t(`turnErrors.${turnKey}.description`),
        action: kindCopy.action,
      }
    : kindCopy
  const action = retryLabel ?? copy.action
  // The core writes its own sentence for a reply that timed out and for a
  // model it cannot reach, saying what it saw and what to try; that stays the
  // cause. Its sentences for a stopped reply and for a second message sent too
  // soon say no more than the catalog does, and the catalog is translated.
  const keepsServerWords = turnKey === null || turnKey === 'timedOut' || turnKey === 'modelUnavailable'
  // For an http-error the server sent a clean, human-readable business message
  // (e.g. "Unknown scenario_id" or "SHA-256 checksum mismatch"). The content-type
  // guard in client.ts guarantees parser internals never reach this path, so it is
  // safe — and more useful — to surface that message as the cause. Other kinds
  // (network, runtime-unreachable, timeout, schema-mismatch) carry only low-level
  // text, so we keep the designed plain-language description instead.
  const serverWords = error.kind === 'http-error' && keepsServerWords && error.message ? error.message : null
  const detail = serverWords ?? copy.description

  if (compact) {
    return (
      <span
        role="alert"
        style={{ display: 'inline-flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}
      >
        <span style={{ color: '#f87171', fontSize: '0.8rem' }}>{copy.title}</span>
        {serverWords && (
          <span style={{ color: '#a1a1aa', fontSize: '0.8rem' }}>{serverWords}</span>
        )}
        {note && <span style={{ color: '#a1a1aa', fontSize: '0.8rem' }}>{note}</span>}
        {onRetry && (
          <button
            // Same reason as the copy button below: these cards render inside
            // forms, where an untyped <button> submits (issue #508).
            type="button"
            onClick={onRetry}
            style={{
              padding: '0.1rem 0.4rem',
              borderRadius: '3px',
              border: '1px solid rgba(239,68,68,0.4)',
              background: 'transparent',
              color: '#f87171',
              fontSize: '0.72rem',
              cursor: 'pointer',
            }}
          >
            {action}
          </button>
        )}
        <CopyDiagnosticsButton error={error} context={context} compact />
      </span>
    )
  }

  return (
    <div
      role="alert"
      style={{
        padding: '0.85rem 1rem',
        background: 'rgba(239,68,68,0.08)',
        border: '1px solid rgba(239,68,68,0.3)',
        borderRadius: '6px',
      }}
    >
      <p style={{ margin: '0 0 0.3rem', fontWeight: 600, color: '#f87171', fontSize: '0.875rem' }}>
        {copy.title}
      </p>
      <p style={{ margin: '0 0 0.75rem', fontSize: '0.825rem', color: '#a1a1aa' }}>
        {detail}
        {note && <> {note}</>}
      </p>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem' }}>
        {onRetry && (
          <button
            type="button"
            onClick={onRetry}
            style={{
              padding: '0.3rem 0.75rem',
              borderRadius: '4px',
              border: '1px solid rgba(239,68,68,0.4)',
              background: 'transparent',
              color: '#f87171',
              fontSize: '0.8rem',
              cursor: 'pointer',
            }}
          >
            {action}
          </button>
        )}
        <CopyDiagnosticsButton error={error} context={context} />
      </div>
    </div>
  )
}
