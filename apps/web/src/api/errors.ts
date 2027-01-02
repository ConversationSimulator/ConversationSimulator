// SPDX-License-Identifier: Apache-2.0

export type ErrorKind =
  | 'runtime-unreachable'
  | 'http-error'
  | 'schema-mismatch'
  | 'timeout'
  | 'network'

export interface ApiError {
  kind: ErrorKind
  message: string
  status?: number
  /** Machine-readable kind the service recorded for this failure, when it has
   *  one (a setup-install job's error_code). Surfaces decide from it; the
   *  message is for people. */
  code?: string
}

export type ApiResult<T> = { ok: true; data: T } | { ok: false; error: ApiError }

interface ErrorCopy {
  title: string
  description: string
  action: string
}

export const ERROR_COPY: Record<ErrorKind, ErrorCopy> = {
  'runtime-unreachable': {
    title: 'The AI engine is unavailable',
    description:
      'The local service is not responding. Make sure the application started correctly, then try again.',
    action: 'Try again',
  },
  network: {
    title: 'Connection failed',
    description:
      'Could not reach the local service. Check that the application is running, then try again.',
    action: 'Try again',
  },
  'http-error': {
    title: 'Request failed',
    description: 'The local service returned an error. Copy diagnostics for details.',
    action: 'Try again',
  },
  'schema-mismatch': {
    title: 'Unexpected response format',
    description:
      'The service returned data in an unexpected format. This may be a version mismatch between the UI and the runtime.',
    action: 'Try again',
  },
  timeout: {
    title: 'Request timed out',
    description:
      'The service did not respond in time. It may be busy starting up — wait a moment and try again.',
    action: 'Try again',
  },
}

/**
 * The turn failures that have words of their own (issues #541, #540): a reply
 * that ran out of time, a model that is not running, a reply that was stopped,
 * and a message sent while another reply was still being written.
 */
export type TurnErrorKey = 'timedOut' | 'modelUnavailable' | 'stopped' | 'inProgress'

// By the code convsim-core names each failure with. The conversation screen
// gives its own deadline the core's code for a timeout, so a reply that ran
// out of time reads the same whichever of the two noticed.
const TURN_ERROR_KEYS: Record<string, TurnErrorKey> = {
  TURN_TIMEOUT: 'timedOut',
  RUNTIME_UNAVAILABLE: 'modelUnavailable',
  TURN_STOPPED: 'stopped',
  TURN_IN_PROGRESS: 'inProgress',
}

/** Which of those an error is, or null for every other failure. The words are in the `turnErrors` catalog. */
export function turnErrorKey(error: ApiError): TurnErrorKey | null {
  return (error.code !== undefined && TURN_ERROR_KEYS[error.code]) || null
}

/**
 * True when the core itself has said that nothing of the turn was saved: its
 * answer was one of the three failures above that end a turn. The screen's
 * own deadline does not count, since it only knows that it stopped waiting.
 */
export function turnLeftNothing(error: ApiError): boolean {
  if (error.kind !== 'http-error') return false
  const key = turnErrorKey(error)
  return key === 'timedOut' || key === 'modelUnavailable' || key === 'stopped'
}

// A single-line, plain-language headline for an error, used by compact inline
// surfaces that render their own markup instead of a full ApiErrorView. Mirrors
// ApiErrorView's logic: an http-error carries a clean server message worth
// showing; every other kind maps to its designed title (never a raw string).
export function errorHeadline(error: ApiError): string {
  if (error.kind === 'http-error' && error.message) return error.message
  return ERROR_COPY[error.kind].title
}

export function buildDiagnosticsText(error: ApiError, context?: string): string {
  const lines: string[] = ['ConversationSimulator diagnostics', `kind: ${error.kind}`]
  if (error.status !== undefined) lines.push(`status: ${error.status}`)
  if (error.code !== undefined) lines.push(`code: ${error.code}`)
  lines.push(`message: ${error.message}`)
  if (context) lines.push(`context: ${context}`)
  lines.push(`time: ${new Date().toISOString()}`)
  return lines.join('\n')
}
