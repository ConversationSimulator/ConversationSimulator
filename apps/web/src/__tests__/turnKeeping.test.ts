// SPDX-License-Identifier: Apache-2.0
//
// The two small things the conversation keeps for a message: its id (issue
// #541) and, when the screen is left mid-reply, its words (issue #540).
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { newTurnId } from '../lib/turnId'
import { clearTurnDraft, readTurnDraft, writeTurnDraft } from '../lib/turnDraft'

// What the core accepts for a turn id.
const ACCEPTED = /^[A-Za-z0-9_-]{8,64}$/

describe('newTurnId', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('makes an id the core accepts, and a different one each time', () => {
    const ids = Array.from({ length: 50 }, () => newTurnId())
    for (const id of ids) expect(id).toMatch(ACCEPTED)
    expect(new Set(ids).size).toBe(50)
  })

  it('still makes one on a page the browser gives no randomUUID', () => {
    vi.stubGlobal('crypto', {
      getRandomValues: (bytes: Uint8Array) => {
        bytes.forEach((_, i) => {
          bytes[i] = (i * 37 + 11) % 256
        })
        return bytes
      },
    })
    const id = newTurnId()
    expect(id).toMatch(ACCEPTED)
    expect(id).toHaveLength(32)
  })

  it('still makes one with no crypto at all', () => {
    vi.stubGlobal('crypto', undefined)
    const a = newTurnId()
    const b = newTurnId()
    expect(a).toMatch(ACCEPTED)
    expect(b).not.toBe(a)
  })
})

describe('the draft kept for a conversation', () => {
  beforeEach(() => {
    sessionStorage.clear()
  })

  it('is kept per conversation', () => {
    writeTurnDraft('sess-a', 'Tell me more.')
    writeTurnDraft('sess-b', 'Something else.')
    expect(readTurnDraft('sess-a')).toBe('Tell me more.')
    expect(readTurnDraft('sess-b')).toBe('Something else.')
    expect(readTurnDraft('sess-c')).toBeNull()
  })

  it('goes when it is cleared, and when it is overwritten with nothing', () => {
    writeTurnDraft('sess-a', 'Tell me more.')
    clearTurnDraft('sess-a')
    expect(readTurnDraft('sess-a')).toBeNull()

    writeTurnDraft('sess-a', 'Tell me more.')
    writeTurnDraft('sess-a', '   ')
    expect(readTurnDraft('sess-a')).toBeNull()
    expect(sessionStorage.length).toBe(0)
  })

  it('is for this sitting only: it is not written where it would outlive the window', () => {
    localStorage.clear()
    writeTurnDraft('sess-a', 'Tell me more.')
    expect(localStorage.length).toBe(0)
  })

  it('costs nothing but the draft when storage is withheld', () => {
    const refuse = () => {
      throw new Error('storage is disabled')
    }
    const get = vi.spyOn(Storage.prototype, 'getItem').mockImplementation(refuse)
    const set = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(refuse)
    const remove = vi.spyOn(Storage.prototype, 'removeItem').mockImplementation(refuse)
    try {
      expect(() => writeTurnDraft('sess-a', 'Tell me more.')).not.toThrow()
      expect(readTurnDraft('sess-a')).toBeNull()
      expect(() => clearTurnDraft('sess-a')).not.toThrow()
    } finally {
      get.mockRestore()
      set.mockRestore()
      remove.mockRestore()
    }
  })
})
