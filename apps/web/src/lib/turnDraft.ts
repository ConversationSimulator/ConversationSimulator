// SPDX-License-Identifier: Apache-2.0

// A message the player sent and never got an answer to, because they left the
// conversation while the reply was still being written (issue #540). Leaving
// stops the reply and nothing of the turn is saved, so the words would be gone
// from both the transcript and the reply box. They are kept here instead, per
// session, and put back in the box when the player returns.
//
// sessionStorage, not localStorage: the draft belongs to this sitting. It
// survives a trip to Settings and a reload, and goes when the window closes.
const DRAFT_KEY_PREFIX = 'convsim.turnDraft.'

/** The words kept for this session, or null when there are none. */
export function readTurnDraft(sessionId: string): string | null {
  try {
    const text = sessionStorage.getItem(`${DRAFT_KEY_PREFIX}${sessionId}`)
    return text !== null && text.trim() !== '' ? text : null
  } catch {
    // No storage in this webview: there is simply no draft.
    return null
  }
}

/** Keep these words for this session. Empty words clear the draft. */
export function writeTurnDraft(sessionId: string, text: string): void {
  if (text.trim() === '') {
    clearTurnDraft(sessionId)
    return
  }
  try {
    sessionStorage.setItem(`${DRAFT_KEY_PREFIX}${sessionId}`, text)
  } catch {
    // Storage is full or withheld. The words are lost, as they were before.
  }
}

/** The words were sent, or the player cleared them. */
export function clearTurnDraft(sessionId: string): void {
  try {
    sessionStorage.removeItem(`${DRAFT_KEY_PREFIX}${sessionId}`)
  } catch {
    // Nothing to clear.
  }
}
