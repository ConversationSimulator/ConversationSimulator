// SPDX-License-Identifier: Apache-2.0
import { describe, it, expect, vi } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import { ApiErrorView } from '../components/ApiErrorView'
import { ERROR_COPY, turnErrorKey, turnLeftNothing, type ErrorKind, type ApiError } from '../api/errors'
import { I18nProvider, LOCALE_KEY } from '../i18n'

const ALL_KINDS: ErrorKind[] = [
  'runtime-unreachable',
  'network',
  'http-error',
  'schema-mismatch',
  'timeout',
]

// The offending string from issue #294 — parser internals that once reached the
// DOM ("Could not load packs: Unexpected token '<', "<!doctype "... is not valid
// JSON"). No rendered degraded state may ever contain it.
const FORBIDDEN = ['Unexpected token', '<!doctype', '<html', 'is not valid JSON']

function assertNoRawStrings(html: string) {
  for (const needle of FORBIDDEN) {
    expect(html).not.toContain(needle)
  }
}

describe('ApiErrorView — designed degraded state for every ErrorKind', () => {
  it.each(ALL_KINDS)('renders a designed title, recovery action, and Copy diagnostics for %s', (kind) => {
    const error: ApiError = { kind, message: 'low-level detail that must not be shown raw' }
    render(<ApiErrorView error={error} onRetry={() => {}} />)

    // Plain-language cause (designed title from the single copy module).
    expect(screen.getByText(ERROR_COPY[kind].title)).toBeInTheDocument()
    // Exactly one primary recovery action + a "Copy diagnostics" secondary action.
    expect(screen.getByRole('button', { name: ERROR_COPY[kind].action })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /copy diagnostics/i })).toBeInTheDocument()
    expect(screen.getByRole('alert')).toBeInTheDocument()
  })
})

// CI grep gate: for every kind whose ApiError.message carries only low-level text
// (everything except http-error, whose message is a guaranteed-clean server
// business message per the client content-type guard), the raw message must never
// reach the DOM — only the designed copy does. Feed the exact parser leak from
// issue #294 as the message and assert it can never appear in a rendered state.
describe('CI grep gate — parser internals never reach rendered UI', () => {
  const PARSER_LEAK = `Unexpected token '<', "<!doctype "... is not valid JSON`
  const LOW_LEVEL_KINDS = ALL_KINDS.filter((k) => k !== 'http-error')

  it.each(LOW_LEVEL_KINDS)('does not surface parser internals for %s (full view)', (kind) => {
    const { container } = render(
      <ApiErrorView error={{ kind, message: PARSER_LEAK }} onRetry={() => {}} />,
    )
    assertNoRawStrings(container.innerHTML)
  })

  it.each(LOW_LEVEL_KINDS)('does not surface parser internals for %s (compact view)', (kind) => {
    const { container } = render(
      <ApiErrorView error={{ kind, message: PARSER_LEAK }} onRetry={() => {}} compact />,
    )
    assertNoRawStrings(container.innerHTML)
  })
})

// Issues #541 and #540: a turn that did not happen says which of three things
// it was, in words of its own, whatever kind of error carried the news.
describe('ApiErrorView — a turn that did not happen', () => {
  const timedOut: ApiError = {
    kind: 'http-error',
    status: 504,
    code: 'TURN_TIMEOUT',
    message: 'The AI engine stopped responding partway through its reply.',
  }
  const notRunning: ApiError = {
    kind: 'http-error',
    status: 503,
    code: 'RUNTIME_UNAVAILABLE',
    message: 'The AI engine is not reachable.',
  }
  const stopped: ApiError = {
    kind: 'http-error',
    status: 409,
    code: 'TURN_STOPPED',
    message: 'The reply was stopped. Nothing was recorded.',
  }
  // What the screen reports when its own last deadline passes with no answer.
  const gaveUp: ApiError = { kind: 'timeout', code: 'TURN_TIMEOUT', message: 'The reply took too long.' }

  it('says the reply took too long, and keeps the core’s account of it as the cause', () => {
    render(<ApiErrorView error={timedOut} />)
    expect(screen.getByText('The reply took too long')).toBeInTheDocument()
    expect(screen.getByText(timedOut.message)).toBeInTheDocument()
    expect(screen.queryByText(ERROR_COPY['http-error'].title)).not.toBeInTheDocument()
  })

  it('says so in the same words when it was the screen that stopped waiting', () => {
    render(<ApiErrorView error={gaveUp} />)
    expect(screen.getByText('The reply took too long')).toBeInTheDocument()
    expect(
      screen.getByText('The model did not finish the reply in time. Nothing was recorded.'),
    ).toBeInTheDocument()
    expect(screen.queryByText(ERROR_COPY.timeout.title)).not.toBeInTheDocument()
  })

  it('says the model is not running', () => {
    render(<ApiErrorView error={notRunning} />)
    expect(screen.getByText('The model is not running')).toBeInTheDocument()
    expect(screen.getByText(notRunning.message)).toBeInTheDocument()
  })

  it('says the reply was stopped, once', () => {
    render(<ApiErrorView error={stopped} />)
    expect(screen.getByText('The reply was stopped')).toBeInTheDocument()
    // The core's sentence says the same as the catalog's; only one is shown.
    expect(screen.getByText('Nothing was recorded.')).toBeInTheDocument()
    expect(screen.queryByText(stopped.message)).not.toBeInTheDocument()
  })

  it('tells the three apart, and from a second message sent too soon', () => {
    const titles = [timedOut, notRunning, stopped, { ...stopped, code: 'TURN_IN_PROGRESS' }].map((error) => {
      const { unmount } = render(<ApiErrorView error={error} />)
      const title = screen.getByRole('alert').querySelector('p')?.textContent
      unmount()
      return title
    })
    expect(new Set(titles).size).toBe(4)
  })

  it('names the button and adds the surface’s own sentence when it is given them', () => {
    const onRetry = vi.fn()
    render(
      <ApiErrorView
        error={timedOut}
        onRetry={onRetry}
        retryLabel="Try again"
        note="Your message is back in the box."
      />,
    )
    expect(screen.getByRole('alert')).toHaveTextContent(
      'The AI engine stopped responding partway through its reply. Your message is back in the box.',
    )
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(onRetry).toHaveBeenCalledOnce()
  })

  it('carries the title, the note and the button in the compact view too', () => {
    render(<ApiErrorView error={notRunning} onRetry={() => {}} retryLabel="Try again" note="Kept." compact />)
    const alert = screen.getByRole('alert')
    expect(alert).toHaveTextContent('The model is not running')
    expect(alert).toHaveTextContent('Kept.')
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument()
  })

  it('is written in the player’s language', () => {
    localStorage.setItem(LOCALE_KEY, 'de')
    try {
      render(
        <I18nProvider>
          <ApiErrorView error={gaveUp} />
        </I18nProvider>,
      )
      expect(screen.getByText('Die Antwort hat zu lange gedauert')).toBeInTheDocument()
      expect(
        screen.getByText('Das Modell hat die Antwort nicht rechtzeitig fertig geschrieben. Es wurde nichts gespeichert.'),
      ).toBeInTheDocument()
    } finally {
      localStorage.removeItem(LOCALE_KEY)
    }
  })

  it('leaves every other error as it was', () => {
    const other: ApiError = { kind: 'http-error', status: 400, code: 'BAD_THING', message: 'Unknown scenario_id' }
    render(<ApiErrorView error={other} onRetry={() => {}} />)
    expect(screen.getByText(ERROR_COPY['http-error'].title)).toBeInTheDocument()
    expect(screen.getByText('Unknown scenario_id')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: ERROR_COPY['http-error'].action })).toBeInTheDocument()
  })
})

describe('what a turn error says about the turn', () => {
  it('reads the kind of failure from the core’s code', () => {
    expect(turnErrorKey({ kind: 'http-error', message: '', code: 'TURN_TIMEOUT' })).toBe('timedOut')
    expect(turnErrorKey({ kind: 'http-error', message: '', code: 'RUNTIME_UNAVAILABLE' })).toBe('modelUnavailable')
    expect(turnErrorKey({ kind: 'http-error', message: '', code: 'TURN_STOPPED' })).toBe('stopped')
    expect(turnErrorKey({ kind: 'http-error', message: '', code: 'TURN_IN_PROGRESS' })).toBe('inProgress')
    expect(turnErrorKey({ kind: 'http-error', message: '', code: 'SOMETHING_ELSE' })).toBeNull()
    expect(turnErrorKey({ kind: 'network', message: 'Failed to fetch' })).toBeNull()
  })

  it('takes the core’s word, and only the core’s, that nothing of the turn was saved', () => {
    expect(turnLeftNothing({ kind: 'http-error', message: '', code: 'TURN_TIMEOUT' })).toBe(true)
    expect(turnLeftNothing({ kind: 'http-error', message: '', code: 'RUNTIME_UNAVAILABLE' })).toBe(true)
    expect(turnLeftNothing({ kind: 'http-error', message: '', code: 'TURN_STOPPED' })).toBe(true)
    // Another turn is being written: that says nothing about this one.
    expect(turnLeftNothing({ kind: 'http-error', message: '', code: 'TURN_IN_PROGRESS' })).toBe(false)
    // The screen giving up is not the core saying so: the turn may yet be saved.
    expect(turnLeftNothing({ kind: 'timeout', message: '', code: 'TURN_TIMEOUT' })).toBe(false)
    expect(turnLeftNothing({ kind: 'network', message: 'Failed to fetch' })).toBe(false)
    expect(turnLeftNothing({ kind: 'http-error', message: 'boom', status: 500 })).toBe(false)
  })
})
