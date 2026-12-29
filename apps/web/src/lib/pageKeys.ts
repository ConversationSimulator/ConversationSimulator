// SPDX-License-Identifier: Apache-2.0
import type { MouseEvent as ReactMouseEvent } from 'react'

// The conversation has keys of its own (Space, Enter, Esc) that work wherever
// the page is, and controls that take the same keys for themselves. These two
// decide which of them a key press is for.

/** Whether `el` takes keys for itself, so the conversation's own leave them alone. */
export function takesKeys(el: Element | null): boolean {
  if (!el) return false
  const tag = el.tagName.toLowerCase()
  return (
    tag === 'input' ||
    tag === 'textarea' ||
    tag === 'select' ||
    tag === 'button' ||
    tag === 'a' ||
    tag === 'summary'
  )
}

// Controls that are done with the keyboard once they have been clicked. A
// text box is not one of them: clicking it is how typing starts.
const POINTER_CONTROLS =
  'button, summary, input[type="range"], input[type="checkbox"], input[type="radio"]'

/**
 * Gives the keyboard back after a control was clicked with a pointer.
 *
 * A clicked button keeps the focus, and a focused button takes Space and
 * Enter for itself. So the player who clicked the microphone control and then
 * pressed Enter to send would have pressed the microphone control again, and
 * paused listening instead; in push-to-talk, holding Space after clicking the
 * mode switch would have flipped the mode back. A control reached with the
 * keyboard keeps its focus, and its own keys: that click has no pointer in it.
 */
export function releasePointerFocus(e: ReactMouseEvent<HTMLElement>): void {
  if (e.detail === 0) return
  const control = (e.target as Element | null)?.closest?.(POINTER_CONTROLS)
  if (control instanceof HTMLElement && control === document.activeElement) control.blur()
}
