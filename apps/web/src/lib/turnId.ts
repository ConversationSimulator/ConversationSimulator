// SPDX-License-Identifier: Apache-2.0

/**
 * A new id for one message the player sends (issue #541).
 *
 * The core keeps the turn under this id, so sending the same message again
 * with the same id can never run the turn twice: it joins the turn while it
 * is being written, and gets the stored reply once it has been saved. The
 * core takes 8 to 64 characters of `[A-Za-z0-9_-]`; a UUID is 36.
 */
export function newTurnId(): string {
  const source = globalThis.crypto as Crypto | undefined
  if (source && typeof source.randomUUID === 'function') return source.randomUUID()
  // randomUUID exists only on a page the browser counts as secure. The app is
  // always served from this machine, which does count, but an id is needed
  // either way, so build one of the same strength from the same source.
  const bytes = new Uint8Array(16)
  if (source && typeof source.getRandomValues === 'function') {
    source.getRandomValues(bytes)
  } else {
    for (let i = 0; i < bytes.length; i++) bytes[i] = Math.floor(Math.random() * 256)
  }
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('')
}
