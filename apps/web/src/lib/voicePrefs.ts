// SPDX-License-Identifier: Apache-2.0
//
// Voice input preferences kept in this browser: how long the hands-free loop
// waits after the player stops talking, and whether a spoken line is shown for
// checking before it is sent.
//
// They live here, not in the settings panel that edits them, so the composer
// can read them without pulling the whole panel in.

/** How long the player must be quiet before a hands-free turn is sent. */
export const VOICE_PREF_HANDS_FREE_WAIT_MS = 'convsim.voice.handsFreeWaitMs'
/** Show the transcript for checking before a spoken line is sent. */
export const VOICE_PREF_REVIEW_BEFORE_SEND = 'convsim.voice.reviewBeforeSend'

/** The wait a new player gets: long enough that a thinking pause is not a turn. */
export const DEFAULT_HANDS_FREE_WAIT_MS = 3000
/** The waits offered in Settings, in milliseconds. */
export const HANDS_FREE_WAIT_CHOICES_MS: readonly number[] = [2000, 3000, 4000, 5000]

function readItem(key: string): string | null {
  try {
    return localStorage.getItem(key)
  } catch {
    // Storage unavailable: the defaults apply.
    return null
  }
}

function writeItem(key: string, value: string): void {
  try {
    localStorage.setItem(key, value)
  } catch {
    // Best effort: the choice then lasts for this visit only.
  }
}

/** The stored wait, or the default when none is stored or it is not one of the choices. */
export function getHandsFreeWaitMs(): number {
  const stored = Number(readItem(VOICE_PREF_HANDS_FREE_WAIT_MS))
  return HANDS_FREE_WAIT_CHOICES_MS.includes(stored) ? stored : DEFAULT_HANDS_FREE_WAIT_MS
}

export function setHandsFreeWaitMs(ms: number): void {
  if (!HANDS_FREE_WAIT_CHOICES_MS.includes(ms)) return
  writeItem(VOICE_PREF_HANDS_FREE_WAIT_MS, String(ms))
}

/** Off unless the player switched it on: a spoken line is sent as it was heard. */
export function getReviewBeforeSend(): boolean {
  return readItem(VOICE_PREF_REVIEW_BEFORE_SEND) === 'true'
}

export function setReviewBeforeSend(on: boolean): void {
  writeItem(VOICE_PREF_REVIEW_BEFORE_SEND, String(on))
}
