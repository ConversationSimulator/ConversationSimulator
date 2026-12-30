// SPDX-License-Identifier: Apache-2.0
import { describe, it, expect } from 'vitest'
import {
  DEFAULT_HANDS_FREE_CONFIG,
  HANDS_FREE_RECORDER_SECONDS,
  MIN_ADAPTIVE_THRESHOLD,
  adaptiveThreshold,
  handsFreeStep,
  hasSpokenWords,
  initialHandsFreeState,
  isMicOpen,
  learnAmbient,
  silenceElapsedMs,
  turnLeftMs,
  type HandsFreeConfig,
  type HandsFreeEffect,
  type HandsFreeEvent,
  type HandsFreeState,
} from '../lib/handsFreeLoop'

// Loudness well above, between and below the two levels of the default
// config (speech at 0.05, quiet below 0.03).
const LOUD = 0.2
const HOVER = 0.04
const QUIET = 0

const WAIT = DEFAULT_HANDS_FREE_CONFIG.waitMs

type EventBody = HandsFreeEvent extends infer E ? (E extends { now: number } ? Omit<E, 'now'> : never) : never

/** One loop, driven the way the hook drives it: an event at a time, 50 ms a tick. */
function makeLoop(overrides: Partial<HandsFreeConfig> = {}) {
  const config = { ...DEFAULT_HANDS_FREE_CONFIG, ...overrides }
  let state: HandsFreeState = initialHandsFreeState()
  let now = 1_000_000
  const effects: HandsFreeEffect[] = []

  function send(event: EventBody): HandsFreeEffect[] {
    const step = handsFreeStep(state, { ...event, now } as HandsFreeEvent, config)
    state = step.state
    effects.push(...step.effects)
    return step.effects
  }

  /** Let `ms` pass, sampling the microphone at `level` every 50 ms. */
  function run(ms: number, level: number = QUIET): HandsFreeEffect[] {
    const seen: HandsFreeEffect[] = []
    for (let passed = 0; passed < ms; passed += 50) {
      now += 50
      seen.push(...send({ type: 'tick', level }))
    }
    return seen
  }

  return {
    send,
    run,
    effects,
    count: (type: HandsFreeEffect['type']) => effects.filter((e) => e.type === type).length,
    get state() {
      return state
    },
    get now() {
      return now
    },
    get quiet() {
      return silenceElapsedMs(state, now, config.waitMs)
    },
    get left() {
      return turnLeftMs(state, now, config)
    },
  }
}

/** A loop whose microphone has just opened. */
function listening(overrides: Partial<HandsFreeConfig> = {}) {
  const loop = makeLoop(overrides)
  loop.send({ type: 'configure', running: true })
  loop.send({ type: 'counterpart', busy: false })
  loop.run(50)
  expect(loop.state.phase).toBe('listening')
  return loop
}

/** A loop that has heard the player start to speak. */
function hearing(overrides: Partial<HandsFreeConfig> = {}) {
  const loop = listening(overrides)
  loop.run(200, QUIET)
  loop.run(200, LOUD)
  expect(loop.state.phase).toBe('hearing')
  return loop
}

/** A loop whose wait ran out: the recording is closing. */
function sending(overrides: Partial<HandsFreeConfig> = {}) {
  const loop = hearing(overrides)
  loop.run(WAIT + 50, QUIET)
  expect(loop.state.phase).toBe('sending')
  return loop
}

/** A loop that sent a turn and is waiting for the other person. */
function submitted() {
  const loop = sending()
  loop.send({ type: 'audio' })
  loop.send({ type: 'transcript', outcome: 'submitted' })
  expect(loop.state.phase).toBe('locked')
  return loop
}

describe('handsFreeLoop: opening the microphone', () => {
  it('starts switched off and assumes the other person has the floor', () => {
    const state = initialHandsFreeState()
    expect(state.phase).toBe('off')
    expect(state.counterpartBusy).toBe(true)
  })

  it('is locked, not listening, when it is switched on while the other person is busy', () => {
    const loop = makeLoop()
    expect(loop.send({ type: 'configure', running: true })).toEqual([])
    expect(loop.state.phase).toBe('locked')
    expect(loop.run(5_000, LOUD)).toEqual([])
    expect(loop.state.phase).toBe('locked')
  })

  // People answer within a fifth of a second. What is said before the
  // microphone opens is lost, and with it the first word of the answer.
  it('opens the microphone by itself the moment the other person has finished', () => {
    const loop = makeLoop()
    loop.send({ type: 'configure', running: true })
    loop.send({ type: 'counterpart', busy: false })
    expect(isMicOpen(loop.state.phase)).toBe(false)
    // The very next event, with no time gone by.
    expect(loop.send({ type: 'tick' })).toEqual([{ type: 'open_mic' }])
    expect(loop.state.phase).toBe('listening')
    expect(loop.state.recordingStartedAt).toBe(loop.now)
    expect(loop.count('open_mic')).toBe(1)
  })

  it('does not open if the other person has started again by then', () => {
    const loop = makeLoop()
    loop.send({ type: 'configure', running: true })
    loop.send({ type: 'counterpart', busy: false })
    // One more sentence was queued a moment after the line was complete.
    expect(loop.send({ type: 'counterpart', busy: true })).toEqual([])
    expect(loop.state.phase).toBe('locked')
    expect(loop.run(2_000, LOUD)).toEqual([])
    expect(loop.count('open_mic')).toBe(0)
  })

  it('does nothing while switched off', () => {
    const loop = makeLoop()
    loop.send({ type: 'counterpart', busy: false })
    expect(loop.run(2_000, LOUD)).toEqual([])
    expect(loop.send({ type: 'resume' })).toEqual([])
    expect(loop.send({ type: 'pause' })).toEqual([])
    expect(loop.state.phase).toBe('off')
  })
})

describe('handsFreeLoop: hearing speech', () => {
  it('needs 150 ms above the speech level, so a click does not start a turn', () => {
    const loop = listening()
    loop.run(50, LOUD)
    loop.run(50, QUIET)
    loop.run(1_000, QUIET)
    expect(loop.state.phase).toBe('listening')

    // Sustained: the first loud sample starts the count, the fourth ends it.
    loop.run(150, LOUD)
    expect(loop.state.phase).toBe('listening')
    loop.run(50, LOUD)
    expect(loop.state.phase).toBe('hearing')
  })

  it('is not started by the last of the other person’s voice in the room', () => {
    const loop = listening()
    loop.run(200, LOUD)
    expect(loop.state.phase).toBe('listening')
    loop.run(1_000, QUIET)
    expect(loop.state.phase).toBe('listening')
    expect(loop.state.loudSince).toBeNull()
    // That is over: what comes now is the player, and needs no more than usual.
    loop.run(200, LOUD)
    expect(loop.state.phase).toBe('hearing')
  })

  it('hears a player who answers as the microphone opens, from the first word', () => {
    const loop = listening()
    const openedAt = loop.now
    loop.run(250, LOUD)
    expect(loop.state.phase).toBe('hearing')
    expect(loop.state.speechStartedAt).toBe(openedAt + 50)
    loop.run(800, LOUD)
    loop.run(WAIT + 50, QUIET)
    expect(loop.send({ type: 'audio' })).toEqual([
      { type: 'transcribe', trim: { startMs: 0, endMs: expect.any(Number) } },
    ])
  })

  it('dates the start of speech from the first loud sample', () => {
    const loop = listening()
    loop.run(1_000, QUIET)
    const firstLoudAt = loop.now + 50
    loop.run(200, LOUD)
    expect(loop.state.speechStartedAt).toBe(firstLoudAt)
  })

  it('is not started by sound between the two levels', () => {
    const loop = listening()
    loop.run(3_000, HOVER)
    expect(loop.state.phase).toBe('listening')
  })

  it('keeps the player speaking through sound between the two levels', () => {
    const loop = hearing()
    loop.run(2_000, HOVER)
    expect(loop.state.phase).toBe('hearing')
    expect(loop.state.silenceSince).toBeNull()
    expect(loop.quiet).toBe(0)
  })

  it('does not show the wait for the short gaps between words', () => {
    const loop = hearing()
    loop.run(300, QUIET)
    expect(loop.state.phase).toBe('hearing')
    loop.run(100, LOUD)
    loop.run(300, QUIET)
    expect(loop.state.phase).toBe('hearing')
    expect(loop.count('stop_recording')).toBe(0)
  })

  it('starts the recording again after 20 s with nothing heard, without sending it', () => {
    const loop = listening()
    expect(loop.run(19_950, QUIET)).toEqual([])
    expect(loop.run(50, QUIET)).toEqual([{ type: 'restart_recording' }])
    expect(loop.state.phase).toBe('listening')
    expect(loop.state.recordingStartedAt).toBe(loop.now)
    expect(loop.count('stop_recording')).toBe(0)
  })
})

describe('handsFreeLoop: the wait after the player stops talking', () => {
  it('shows the wait once the quiet has lasted a moment, counting from when it began', () => {
    const loop = hearing()
    loop.run(350, QUIET)
    expect(loop.state.phase).toBe('hearing')
    loop.run(50, QUIET)
    expect(loop.state.phase).toBe('pausing')
    // The first quiet sample started the count; seven more have passed.
    expect(loop.quiet).toBe(350)
    loop.run(1_000, QUIET)
    expect(loop.quiet).toBe(1_350)
  })

  it('sends when the quiet has lasted the whole wait, and only once', () => {
    const loop = hearing()
    loop.run(WAIT, QUIET)
    expect(loop.state.phase).toBe('pausing')
    expect(loop.quiet).toBe(WAIT - 50)
    expect(loop.count('stop_recording')).toBe(0)

    expect(loop.run(50, QUIET)).toEqual([{ type: 'stop_recording' }])
    expect(loop.state.phase).toBe('sending')

    // Nothing more is sent while the recording is on its way.
    expect(loop.run(8_000, QUIET)).toEqual([])
    expect(loop.count('stop_recording')).toBe(1)

    expect(loop.send({ type: 'audio' }).map((e) => e.type)).toEqual(['transcribe'])
    // A second delivery of audio is not a second turn.
    expect(loop.send({ type: 'audio' })).toEqual([])
    expect(loop.count('transcribe')).toBe(1)
  })

  it('starts the wait again from nothing when the player carries on', () => {
    const loop = hearing()
    loop.run(2_000, QUIET)
    expect(loop.state.phase).toBe('pausing')
    expect(loop.quiet).toBe(1_950)

    // Speech again, for long enough to count.
    loop.run(150, LOUD)
    expect(loop.state.phase).toBe('hearing')
    expect(loop.state.silenceSince).toBeNull()
    expect(loop.quiet).toBe(0)

    // The quiet that follows needs the whole wait again, not the remaining second.
    loop.run(WAIT, QUIET)
    expect(loop.count('stop_recording')).toBe(0)
    expect(loop.quiet).toBe(WAIT - 50)
    loop.run(50, QUIET)
    expect(loop.count('stop_recording')).toBe(1)
  })

  it('is not called off by one loud sample', () => {
    const loop = hearing()
    loop.run(1_000, QUIET)
    loop.run(50, LOUD)
    loop.run(50, QUIET)
    expect(loop.state.phase).toBe('pausing')
    expect(loop.quiet).toBe(1_050)
  })

  it('is not called off by sound between the two levels, and still sends on time', () => {
    const loop = hearing()
    loop.run(400, QUIET)
    expect(loop.state.phase).toBe('pausing')
    loop.run(WAIT - 400, HOVER)
    expect(loop.state.phase).toBe('pausing')
    expect(loop.count('stop_recording')).toBe(0)
    loop.run(50, HOVER)
    expect(loop.count('stop_recording')).toBe(1)
  })

  it('does not cut the player off when they start again in the last instant', () => {
    const loop = hearing()
    loop.run(WAIT, QUIET)
    // The wait would end on this very sample, and the player speaks.
    loop.run(50, LOUD)
    expect(loop.state.phase).toBe('pausing')
    expect(loop.count('stop_recording')).toBe(0)
    loop.run(100, LOUD)
    expect(loop.state.phase).toBe('hearing')
    expect(loop.count('stop_recording')).toBe(0)
  })

  it('sends after a last-instant click that was not speech', () => {
    const loop = hearing()
    loop.run(WAIT, QUIET)
    loop.run(50, LOUD)
    expect(loop.count('stop_recording')).toBe(0)
    loop.run(50, QUIET)
    expect(loop.count('stop_recording')).toBe(1)
  })

  it('honours a longer wait', () => {
    const loop = hearing({ waitMs: 5_000 })
    loop.run(5_000, QUIET)
    expect(loop.count('stop_recording')).toBe(0)
    loop.run(50, QUIET)
    expect(loop.count('stop_recording')).toBe(1)
  })

  it('never reports more quiet than the wait', () => {
    const loop = hearing()
    loop.run(1_000, QUIET)
    expect(silenceElapsedMs(loop.state, loop.now + 60_000, WAIT)).toBe(WAIT)
  })

  it('cuts the recording to the utterance, with a little either side', () => {
    const loop = listening()
    const startedAt = loop.now
    loop.run(1_000, QUIET)
    loop.run(1_200, LOUD)
    const lastHeardAt = loop.now
    loop.run(WAIT + 50, QUIET)
    expect(loop.state.phase).toBe('sending')
    expect(loop.send({ type: 'audio' })).toEqual([
      {
        type: 'transcribe',
        trim: {
          // Speech began 1050 ms in; 600 ms is kept before it.
          startMs: 450,
          // 500 ms is kept after the last moment the player was heard.
          endMs: lastHeardAt - startedAt + 500,
        },
      },
    ])
  })
})

describe('handsFreeLoop: sending', () => {
  it('locks the microphone the moment the turn is sent', () => {
    const loop = submitted()
    expect(isMicOpen(loop.state.phase)).toBe(false)
    expect(loop.state.notice).toBe('none')
  })

  it('goes back to listening, sending nothing, when the recording held no words', () => {
    const loop = sending()
    loop.send({ type: 'audio' })
    expect(loop.send({ type: 'transcript', outcome: 'empty' })).toEqual([])
    expect(loop.state.notice).toBe('not_heard')
    expect(loop.state.awaitingReplySince).toBeNull()
    expect(loop.run(50)).toEqual([{ type: 'open_mic' }])
    expect(loop.state.phase).toBe('listening')
  })

  it('clears the notice when the player is heard again', () => {
    const loop = sending()
    loop.send({ type: 'audio' })
    loop.send({ type: 'transcript', outcome: 'empty' })
    loop.run(500)
    loop.run(200, LOUD)
    expect(loop.state.phase).toBe('hearing')
    expect(loop.state.notice).toBe('none')
  })

  it('goes back to listening when speech-to-text failed on the recording', () => {
    const loop = sending()
    loop.send({ type: 'audio' })
    loop.send({ type: 'transcript', outcome: 'failed' })
    expect(loop.state.notice).toBe('stt_failed')
    expect(loop.run(50)).toEqual([{ type: 'open_mic' }])
  })

  it('stops listening when there is no speech-to-text to send recordings to', () => {
    const loop = sending()
    loop.send({ type: 'audio' })
    loop.send({ type: 'transcript', outcome: 'unavailable' })
    expect(loop.state.phase).toBe('paused')
    expect(loop.state.notice).toBe('stt_unavailable')
    expect(loop.run(5_000, LOUD)).toEqual([])
    // The player can still ask for another try.
    loop.send({ type: 'resume' })
    expect(loop.state.notice).toBe('none')
    expect(loop.run(50)).toEqual([{ type: 'open_mic' }])
  })

  it('ignores a transcript when nothing is being sent', () => {
    const loop = listening()
    expect(loop.send({ type: 'transcript', outcome: 'submitted' })).toEqual([])
    expect(loop.state.phase).toBe('listening')
  })

  it('sends at once when asked, without waiting out the quiet', () => {
    const loop = hearing()
    loop.run(1_000, LOUD)
    expect(loop.send({ type: 'send_now' })).toEqual([{ type: 'stop_recording' }])
    expect(loop.state.phase).toBe('sending')
  })

  it('has nothing to send before any speech was heard', () => {
    const loop = listening()
    expect(loop.send({ type: 'send_now' })).toEqual([])
    expect(loop.state.phase).toBe('listening')
  })

  it('throws the utterance away and listens again when asked to start over', () => {
    const loop = hearing()
    loop.run(1_000, QUIET)
    expect(loop.state.phase).toBe('pausing')
    expect(loop.send({ type: 'start_over' })).toEqual([{ type: 'restart_recording' }])
    expect(loop.state.phase).toBe('listening')
    expect(loop.state.speechStartedAt).toBeNull()
    expect(loop.quiet).toBe(0)
    // The old quiet does not come back to send an empty turn.
    expect(loop.run(WAIT + 1_000, QUIET)).toEqual([])
  })

  it('waits for the player to check the words when asked to', () => {
    const loop = sending()
    loop.send({ type: 'audio' })
    loop.send({ type: 'transcript', outcome: 'review' })
    expect(loop.state.phase).toBe('reviewing')
    expect(loop.run(10_000, LOUD)).toEqual([])

    loop.send({ type: 'review', outcome: 'confirmed' })
    expect(loop.state.phase).toBe('sending')
    loop.send({ type: 'transcript', outcome: 'submitted' })
    expect(loop.state.phase).toBe('locked')
  })

  it('listens again when the player discards the words they were checking', () => {
    const loop = sending()
    loop.send({ type: 'audio' })
    loop.send({ type: 'transcript', outcome: 'review' })
    loop.send({ type: 'review', outcome: 'discarded' })
    expect(loop.state.phase).toBe('opening')
    expect(loop.run(50)).toEqual([{ type: 'open_mic' }])
  })
})

describe('handsFreeLoop: a recording that never arrives', () => {
  const GRACE = DEFAULT_HANDS_FREE_CONFIG.audioGraceMs

  it('gives the utterance up and listens again, instead of sending for ever', () => {
    const loop = sending()
    expect(loop.state.closingSince).not.toBeNull()

    // The recorder was told to stop and never handed anything over.
    expect(loop.run(GRACE - 50)).toEqual([])
    expect(loop.state.phase).toBe('sending')

    // The recording is thrown away, so audio that turns up late is not a turn.
    expect(loop.run(50)).toEqual([{ type: 'close_mic' }])
    expect(loop.state.phase).toBe('opening')
    expect(loop.state.notice).toBe('not_heard')
    expect(loop.state.pendingTrim).toBeNull()
    expect(loop.state.closingSince).toBeNull()

    expect(loop.run(50)).toEqual([{ type: 'open_mic' }])
    expect(loop.state.phase).toBe('listening')
    expect(loop.send({ type: 'audio' })).toEqual([{ type: 'restart_recording' }])
    expect(loop.count('transcribe')).toBe(0)
  })

  it('does not give up once the audio has arrived, however long the words take', () => {
    const loop = sending()
    loop.run(1_000)
    expect(loop.send({ type: 'audio' }).map((e) => e.type)).toEqual(['transcribe'])
    expect(loop.state.closingSince).toBeNull()

    // Turning the audio into words has its own limit, in the composer.
    expect(loop.run(GRACE * 6)).toEqual([])
    expect(loop.state.phase).toBe('sending')
  })

  it('counts the grace from when the recording was told to stop, for Send now too', () => {
    const loop = hearing()
    loop.run(1_000, LOUD)
    loop.send({ type: 'send_now' })
    expect(loop.state.closingSince).toBe(loop.now)
    expect(loop.run(GRACE - 50)).toEqual([])
    expect(loop.run(50)).toEqual([{ type: 'close_mic' }])
  })

  it('rests paused, not listening, when the player paused while it was closing', () => {
    const loop = sending()
    loop.send({ type: 'pause' })
    expect(loop.run(GRACE)).toEqual([{ type: 'close_mic' }])
    expect(loop.state.phase).toBe('paused')
    expect(loop.run(5_000, LOUD)).toEqual([])
  })
})

describe('handsFreeLoop: words kept because the turn they answered failed', () => {
  /** Words are ready and waiting for the conversation to take them. */
  function holding() {
    const loop = sending()
    loop.send({ type: 'audio' })
    expect(loop.state.phase).toBe('sending')
    return loop
  }

  it('stops listening and says the words were kept', () => {
    const loop = holding()
    expect(loop.send({ type: 'transcript', outcome: 'kept' })).toEqual([])
    expect(loop.state.phase).toBe('paused')
    expect(loop.state.userPaused).toBe(true)
    expect(loop.state.notice).toBe('kept')
    expect(loop.state.awaitingReplySince).toBeNull()
    // Nothing opens the microphone over the player's decision.
    expect(loop.run(10_000, LOUD)).toEqual([])
    expect(loop.state.phase).toBe('paused')
  })

  it('listens again, with the notice gone, when the player resumes', () => {
    const loop = holding()
    loop.send({ type: 'transcript', outcome: 'kept' })
    loop.send({ type: 'resume' })
    expect(loop.state.notice).toBe('none')
    expect(loop.state.userPaused).toBe(false)
    expect(loop.run(50)).toEqual([{ type: 'open_mic' }])
    expect(loop.state.phase).toBe('listening')
  })

  it('forgets the notice once a new turn is under way', () => {
    const loop = holding()
    loop.send({ type: 'transcript', outcome: 'kept' })
    // The player sent the kept words from the text box.
    loop.send({ type: 'counterpart', busy: true })
    expect(loop.state.notice).toBe('none')
    expect(loop.state.phase).toBe('paused')
    // Resuming while the reply is under way waits for it, as ever.
    loop.send({ type: 'resume' })
    expect(loop.state.phase).toBe('locked')
  })

  it('is ignored when nothing is being sent', () => {
    const loop = listening()
    expect(loop.send({ type: 'transcript', outcome: 'kept' })).toEqual([])
    expect(loop.state.phase).toBe('listening')
    expect(loop.state.notice).toBe('none')
  })
})

describe('handsFreeLoop: locked while the other person replies', () => {
  it('ignores every request to start while locked', () => {
    const loop = submitted()
    loop.send({ type: 'counterpart', busy: true })

    expect(loop.send({ type: 'send_now' })).toEqual([])
    expect(loop.send({ type: 'start_over' })).toEqual([])
    expect(loop.send({ type: 'resume' })).toEqual([])
    expect(loop.send({ type: 'audio' })).toEqual([])
    expect(loop.send({ type: 'review', outcome: 'confirmed' })).toEqual([])
    // However loud and however long the player talks.
    expect(loop.run(30_000, LOUD)).toEqual([])
    expect(loop.state.phase).toBe('locked')
    expect(loop.count('open_mic')).toBe(1)
  })

  it('opens again only when the other person has finished, and then at once', () => {
    const loop = submitted()
    loop.send({ type: 'counterpart', busy: true })
    loop.run(8_000, LOUD)

    loop.send({ type: 'counterpart', busy: false })
    expect(loop.run(50, LOUD)).toEqual([{ type: 'open_mic' }])
    expect(loop.state.phase).toBe('listening')
    // What was loud before it opened is not counted as speech already under way.
    expect(loop.state.loudSince).toBeNull()
  })

  it('stays locked between sending and the reply starting', () => {
    const loop = submitted()
    // The conversation has not reported the turn as started yet.
    expect(loop.run(1_500, LOUD)).toEqual([])
    expect(loop.state.phase).toBe('locked')
    loop.send({ type: 'counterpart', busy: true })
    expect(loop.state.awaitingReplySince).toBeNull()
    expect(loop.run(10_000, LOUD)).toEqual([])
    expect(loop.state.phase).toBe('locked')
  })

  it('is not unlocked by being told again that the other person is free', () => {
    const loop = submitted()
    const before = loop.state
    // The conversation has not caught up with the turn that was just sent.
    expect(loop.send({ type: 'counterpart', busy: false })).toEqual([])
    expect(loop.state).toBe(before)
    expect(loop.state.phase).toBe('locked')
  })

  it('does not wait for ever for a reply to a turn the conversation refused', () => {
    const loop = submitted()
    expect(loop.run(1_950)).toEqual([])
    expect(loop.state.phase).toBe('locked')
    loop.run(50)
    expect(loop.state.phase).toBe('opening')
    expect(loop.run(50)).toEqual([{ type: 'open_mic' }])
  })

  it('shuts the microphone and drops what was being said when the other person starts', () => {
    const loop = hearing()
    expect(loop.send({ type: 'counterpart', busy: true })).toEqual([{ type: 'close_mic' }])
    expect(loop.state.phase).toBe('locked')
    expect(loop.state.speechStartedAt).toBeNull()
    // Audio that still arrives from that recording is not a turn.
    expect(loop.send({ type: 'audio' })).toEqual([])
    expect(loop.count('transcribe')).toBe(0)
  })

  it('drops a recording that is still closing when the other person starts', () => {
    const loop = sending()
    expect(loop.send({ type: 'counterpart', busy: true })).toEqual([{ type: 'close_mic' }])
    expect(loop.state.phase).toBe('locked')
    expect(loop.send({ type: 'audio' })).toEqual([])
  })

  it('drops a transcript that arrives after the other person started', () => {
    const loop = sending()
    loop.send({ type: 'audio' })
    expect(loop.send({ type: 'counterpart', busy: true })).toEqual([])
    expect(loop.state.phase).toBe('locked')
    loop.send({ type: 'transcript', outcome: 'submitted' })
    expect(loop.state.phase).toBe('locked')
    expect(loop.state.awaitingReplySince).toBeNull()
  })

  it('forgets a "did not catch that" once a new turn is under way', () => {
    const loop = sending()
    loop.send({ type: 'audio' })
    loop.send({ type: 'transcript', outcome: 'empty' })
    loop.run(50)
    loop.send({ type: 'counterpart', busy: true })
    expect(loop.state.notice).toBe('none')
  })
})

describe('handsFreeLoop: pausing and resuming', () => {
  it('shuts the microphone when paused and opens it when resumed', () => {
    const loop = listening()
    expect(loop.send({ type: 'pause' })).toEqual([{ type: 'close_mic' }])
    expect(loop.state.phase).toBe('paused')
    expect(loop.run(10_000, LOUD)).toEqual([])
    expect(loop.state.phase).toBe('paused')

    expect(loop.send({ type: 'resume' })).toEqual([])
    expect(loop.state.phase).toBe('opening')
    expect(loop.run(50)).toEqual([{ type: 'open_mic' }])
    expect(loop.state.phase).toBe('listening')
  })

  it('drops the utterance when paused in the middle of it', () => {
    const loop = hearing()
    loop.run(1_000, QUIET)
    expect(loop.send({ type: 'pause' })).toEqual([{ type: 'close_mic' }])
    expect(loop.state.phase).toBe('paused')
    expect(loop.run(WAIT + 1_000, QUIET)).toEqual([])
    expect(loop.count('stop_recording')).toBe(0)
  })

  it('stays paused when the other person finishes', () => {
    const loop = submitted()
    loop.send({ type: 'counterpart', busy: true })
    expect(loop.send({ type: 'pause' })).toEqual([])
    expect(loop.state.phase).toBe('locked')
    loop.send({ type: 'counterpart', busy: false })
    expect(loop.state.phase).toBe('paused')
    expect(loop.run(5_000, LOUD)).toEqual([])
  })

  it('is still locked when resumed while the other person replies', () => {
    const loop = submitted()
    loop.send({ type: 'counterpart', busy: true })
    loop.send({ type: 'pause' })
    expect(loop.send({ type: 'resume' })).toEqual([])
    expect(loop.state.phase).toBe('locked')
    expect(loop.run(5_000, LOUD)).toEqual([])
    loop.send({ type: 'counterpart', busy: false })
    expect(loop.state.phase).toBe('opening')
  })

  it('finishes sending a turn that was already on its way, then rests paused', () => {
    const loop = sending()
    expect(loop.send({ type: 'pause' })).toEqual([])
    expect(loop.state.phase).toBe('sending')
    loop.send({ type: 'audio' })
    loop.send({ type: 'transcript', outcome: 'submitted' })
    loop.send({ type: 'counterpart', busy: true })
    loop.send({ type: 'counterpart', busy: false })
    expect(loop.state.phase).toBe('paused')
  })

  it('pausing twice or resuming twice changes nothing', () => {
    const loop = listening()
    loop.send({ type: 'pause' })
    expect(loop.send({ type: 'pause' })).toEqual([])
    loop.send({ type: 'resume' })
    const before = loop.state
    expect(loop.send({ type: 'resume' })).toEqual([])
    expect(loop.state).toBe(before)
  })
})

describe('handsFreeLoop: a microphone that goes away', () => {
  it('stops listening, and listens again when there is one', () => {
    const loop = listening()
    expect(loop.send({ type: 'microphone', microphone: 'none' })).toEqual([{ type: 'close_mic' }])
    expect(loop.state.phase).toBe('off')
    // Nothing was being said, so there is nothing to tell.
    expect(loop.state.notice).toBe('none')
    // No microphone is opened that is not there.
    loop.run(10_000, QUIET)
    expect(loop.count('open_mic')).toBe(1)

    loop.send({ type: 'microphone', microphone: 'ready' })
    expect(loop.state.phase).toBe('opening')
    loop.run(250)
    expect(loop.state.phase).toBe('listening')
    expect(loop.count('open_mic')).toBe(2)
  })

  it('does not send half a sentence, and says that it was not sent', () => {
    for (const pauseFirst of [false, true]) {
      const loop = hearing()
      loop.run(1_500, LOUD)
      if (pauseFirst) loop.run(1_000, QUIET)
      expect(loop.state.phase).toBe(pauseFirst ? 'pausing' : 'hearing')
      expect(loop.send({ type: 'microphone', microphone: 'none' })).toEqual([{ type: 'close_mic' }])
      expect(loop.state).toMatchObject({ phase: 'off', notice: 'mic_lost' })
      expect(loop.count('transcribe')).toBe(0)
      expect(loop.count('stop_recording')).toBe(0)

      // Still said once listening again, until the player speaks.
      loop.send({ type: 'microphone', microphone: 'ready' })
      loop.run(1_000, QUIET)
      expect(loop.state).toMatchObject({ phase: 'listening', notice: 'mic_lost' })
      loop.run(300, LOUD)
      expect(loop.state).toMatchObject({ phase: 'hearing', notice: 'none' })
    }
  })

  it('goes before the microphone was open: nothing to close', () => {
    const loop = makeLoop()
    loop.send({ type: 'configure', running: true })
    loop.send({ type: 'counterpart', busy: false })
    expect(loop.state.phase).toBe('opening')
    expect(loop.send({ type: 'microphone', microphone: 'none' })).toEqual([])
    expect(loop.state.phase).toBe('off')
    loop.run(1_000)
    expect(loop.count('open_mic')).toBe(0)
  })

  it('goes during the other person’s turn: they are heard out, and the turn waits for a microphone', () => {
    const loop = submitted()
    loop.send({ type: 'counterpart', busy: true })
    expect(loop.send({ type: 'microphone', microphone: 'none' })).toEqual([])
    expect(loop.state.phase).toBe('locked')
    loop.send({ type: 'counterpart', busy: false })
    expect(loop.state.phase).toBe('off')
    loop.run(2_000)
    loop.send({ type: 'microphone', microphone: 'ready' })
    loop.run(250)
    expect(loop.state.phase).toBe('listening')
  })

  it('goes and comes back during the other person’s turn: nothing is different', () => {
    const loop = submitted()
    loop.send({ type: 'counterpart', busy: true })
    loop.send({ type: 'microphone', microphone: 'none' })
    loop.send({ type: 'microphone', microphone: 'ready' })
    expect(loop.state.phase).toBe('locked')
    loop.run(5_000, LOUD)
    expect(loop.state.phase).toBe('locked')
    loop.send({ type: 'counterpart', busy: false })
    loop.run(250)
    expect(loop.state.phase).toBe('listening')
  })

  it('goes after the player had finished: their words are still sent', () => {
    const loop = sending()
    expect(loop.send({ type: 'microphone', microphone: 'none' })).toEqual([])
    expect(loop.state.phase).toBe('sending')
    expect(loop.send({ type: 'audio' }).map((e) => e.type)).toEqual(['transcribe'])
    loop.send({ type: 'transcript', outcome: 'submitted' })
    expect(loop.state).toMatchObject({ phase: 'locked', notice: 'none' })
  })

  it('goes with the last of the recording: given up like any that never arrives', () => {
    const loop = sending()
    loop.send({ type: 'microphone', microphone: 'none' })
    loop.run(DEFAULT_HANDS_FREE_CONFIG.audioGraceMs + 50)
    expect(loop.state).toMatchObject({ phase: 'off', notice: 'not_heard' })
  })

  it('goes while the player is checking their words: they can still send them', () => {
    const loop = sending()
    loop.send({ type: 'audio' })
    loop.send({ type: 'transcript', outcome: 'review' })
    expect(loop.send({ type: 'microphone', microphone: 'none' })).toEqual([])
    expect(loop.state.phase).toBe('reviewing')
    loop.send({ type: 'review', outcome: 'confirmed' })
    expect(loop.state.phase).toBe('sending')
  })

  it('leaves a pause the player chose as it is, however the microphone comes and goes', () => {
    for (const microphone of ['none', 'busy'] as const) {
      const loop = listening()
      loop.send({ type: 'pause' })
      expect(loop.state.phase).toBe('paused')
      expect(loop.send({ type: 'microphone', microphone })).toEqual([])
      loop.send({ type: 'microphone', microphone: 'ready' })
      loop.run(2_000, LOUD)
      expect(loop.state).toMatchObject({ phase: 'paused', userPaused: true })
      expect(loop.count('open_mic')).toBe(1)
      loop.send({ type: 'resume' })
      loop.run(50)
      expect(loop.state.phase).toBe('listening')
    }
  })

  it('remembers a pause, and the end of one, that came while there was none', () => {
    const loop = listening()
    loop.send({ type: 'microphone', microphone: 'none' })
    loop.send({ type: 'pause' })
    loop.send({ type: 'microphone', microphone: 'ready' })
    expect(loop.state.phase).toBe('paused')

    loop.send({ type: 'microphone', microphone: 'none' })
    loop.send({ type: 'resume' })
    expect(loop.state).toMatchObject({ phase: 'off', userPaused: false })
    loop.send({ type: 'microphone', microphone: 'ready' })
    expect(loop.state.phase).toBe('opening')
  })

  it('lent out for a moment, it drops what was being said without calling it a fault', () => {
    const loop = hearing()
    expect(loop.send({ type: 'microphone', microphone: 'busy' })).toEqual([{ type: 'close_mic' }])
    expect(loop.state).toMatchObject({ phase: 'off', notice: 'none' })
    loop.send({ type: 'microphone', microphone: 'ready' })
    loop.run(250)
    expect(loop.state.phase).toBe('listening')
  })

  it('takes being told twice, or before it is running, in its stride', () => {
    const loop = listening()
    const before = loop.state
    expect(loop.send({ type: 'microphone', microphone: 'ready' })).toEqual([])
    expect(loop.state).toBe(before)

    const idle = makeLoop()
    expect(idle.send({ type: 'microphone', microphone: 'none' })).toEqual([])
    expect(idle.state.phase).toBe('off')
    idle.send({ type: 'configure', running: true })
    idle.send({ type: 'counterpart', busy: false })
    expect(idle.state.phase).toBe('off')
  })
})

describe('handsFreeLoop: how long a turn can be', () => {
  const { maxSpeechMs, limitNoticeMs, limitGraceMs, pauseShowMs } = DEFAULT_HANDS_FREE_CONFIG
  /** Talk without a pause until `ms` after the first word. */
  function talkUntil(loop: ReturnType<typeof makeLoop>, ms: number) {
    loop.run(loop.state.speechStartedAt! + ms - loop.now, LOUD)
  }

  it('is two minutes from the first word, and then ends at the next pause, not in the middle of a word', () => {
    const loop = hearing()
    talkUntil(loop, maxSpeechMs)
    expect(maxSpeechMs).toBe(120_000)
    expect(loop.state.phase).toBe('hearing')
    // Past the limit, and still talking: nobody is cut off mid-sentence.
    loop.run(4_000, LOUD)
    expect(loop.state.phase).toBe('hearing')
    expect(loop.count('stop_recording')).toBe(0)
    // The first breath ends it, without the three seconds.
    expect(loop.run(pauseShowMs + 50, QUIET)).toEqual([{ type: 'stop_recording' }])
    expect(loop.state.phase).toBe('sending')
  })

  it('is counted from the first word, not from when the microphone opened', () => {
    const loop = listening()
    // A long think first, during which the microphone is open.
    loop.run(19_000, QUIET)
    loop.run(200, LOUD)
    expect(loop.state.phase).toBe('hearing')
    talkUntil(loop, maxSpeechMs - 100)
    loop.run(1_000, QUIET)
    // A pause just inside the limit is still a pause until the limit itself.
    expect(loop.count('stop_recording')).toBe(1)
    expect(loop.now - loop.state.speechStartedAt!).toBeGreaterThanOrEqual(maxSpeechMs)
  })

  it('lets the wait run as usual for as long as the limit is not reached', () => {
    const loop = hearing()
    talkUntil(loop, 60_000)
    loop.run(WAIT - 100, QUIET)
    expect(loop.state.phase).toBe('pausing')
    loop.run(1_000, LOUD)
    expect(loop.state.phase).toBe('hearing')
    expect(loop.count('stop_recording')).toBe(0)
  })

  it('does not end a pause at the limit while the player is starting again', () => {
    const loop = hearing()
    talkUntil(loop, maxSpeechMs - 500)
    loop.run(450, QUIET)
    expect(loop.state.phase).toBe('pausing')
    // The limit passes on the first loud sample of what they go on to say.
    loop.run(100, LOUD)
    expect(loop.state.phase).toBe('pausing')
    loop.run(200, LOUD)
    expect(loop.state.phase).toBe('hearing')
    expect(loop.count('stop_recording')).toBe(0)
  })

  it('ends a turn that never pauses ten seconds past the limit', () => {
    const loop = hearing()
    talkUntil(loop, maxSpeechMs + limitGraceMs - 50)
    expect(loop.count('stop_recording')).toBe(0)
    expect(loop.run(50, LOUD)).toEqual([{ type: 'stop_recording' }])
    expect(loop.state.phase).toBe('sending')
    // And only once.
    loop.run(5_000, LOUD)
    expect(loop.count('stop_recording')).toBe(1)
  })

  it('counts down the last twenty seconds, and nothing before them', () => {
    const loop = hearing()
    talkUntil(loop, maxSpeechMs - limitNoticeMs - 50)
    expect(loop.left).toBeNull()
    loop.run(50, LOUD)
    expect(loop.left).toBe(limitNoticeMs)
    loop.run(5_000, LOUD)
    expect(loop.left).toBe(limitNoticeMs - 5_000)
    // In a pause as well.
    loop.run(1_000, QUIET)
    expect(loop.state.phase).toBe('pausing')
    expect(loop.left).toBe(limitNoticeMs - 6_000)
    loop.run(200, LOUD)
    talkUntil(loop, maxSpeechMs + 2_000)
    expect(loop.left).toBe(0)
  })

  it('has nothing to count down while nobody is speaking', () => {
    const loop = listening()
    loop.run(110_000, QUIET)
    expect(loop.state.phase).toBe('listening')
    expect(loop.left).toBeNull()
    expect(sending().left).toBeNull()
    expect(submitted().left).toBeNull()
  })

  it('never runs into the ends of the recording itself', () => {
    const { maxRecordingMs, listenWindowMs, onsetMs } = DEFAULT_HANDS_FREE_CONFIG
    const longest = listenWindowMs + onsetMs + maxSpeechMs + limitGraceMs
    expect(maxRecordingMs).toBeGreaterThan(longest)
    expect(HANDS_FREE_RECORDER_SECONDS * 1000).toBeGreaterThan(maxRecordingMs)
  })

  it('closes a recording that reached its own end all the same', () => {
    const loop = hearing({ maxRecordingMs: 5_000 })
    loop.run(5_000, LOUD)
    expect(loop.count('stop_recording')).toBe(1)
    expect(loop.state.phase).toBe('sending')
  })

  it('sends what the recorder captured when it stopped at its own cap', () => {
    const loop = hearing()
    loop.run(2_000, LOUD)
    const effects = loop.send({ type: 'audio' })
    expect(effects.map((e) => e.type)).toEqual(['release_mic', 'transcribe'])
    expect(loop.state.phase).toBe('sending')
    loop.send({ type: 'transcript', outcome: 'submitted' })
    expect(loop.state.phase).toBe('locked')
  })

  it('starts a new recording when the recorder stopped before anything was said', () => {
    const loop = listening()
    loop.run(1_000, QUIET)
    expect(loop.send({ type: 'audio' })).toEqual([{ type: 'restart_recording' }])
    expect(loop.state.phase).toBe('listening')
    expect(loop.count('transcribe')).toBe(0)
  })
})

describe('handsFreeLoop: switching off', () => {
  it('shuts the microphone and throws the recording away', () => {
    const loop = hearing()
    expect(loop.send({ type: 'configure', running: false })).toEqual([{ type: 'close_mic' }])
    expect(loop.state.phase).toBe('off')
    expect(loop.run(WAIT + 1_000, QUIET)).toEqual([])
  })

  it('has nothing to shut when the microphone was not open', () => {
    const loop = submitted()
    expect(loop.send({ type: 'configure', running: false })).toEqual([])
    expect(loop.state.phase).toBe('off')
  })

  it('forgets a pause, so switching on again listens', () => {
    const loop = listening()
    loop.send({ type: 'pause' })
    loop.send({ type: 'configure', running: false })
    loop.send({ type: 'configure', running: true })
    expect(loop.state.phase).toBe('opening')
    loop.run(250)
    expect(loop.state.phase).toBe('listening')
  })
})

describe('handsFreeLoop: the level that counts as speech', () => {
  it('takes the first sample as the room', () => {
    expect(learnAmbient(null, 0.004, 0.03)).toBe(0.004)
  })

  it('believes a quieter sample quickly and a louder one slowly', () => {
    expect(learnAmbient(0.1, 0, 0.03)).toBeCloseTo(0.07)
    expect(learnAmbient(0.01, 0.02, 0.03)).toBeCloseTo(0.0105)
  })

  it('is barely moved by a sample loud enough to be speech', () => {
    expect(learnAmbient(0.01, 0.5, 0.03)).toBeCloseTo(0.011225)
  })

  it('ignores samples that are not loudness', () => {
    expect(learnAmbient(0.01, Number.NaN, 0.03)).toBe(0.01)
    expect(learnAmbient(0.01, -1, 0.03)).toBe(0.01)
  })

  it('leaves the stored level alone until the room has been heard', () => {
    expect(adaptiveThreshold(0.05, null)).toBe(0.05)
  })

  it('lowers the level in a quiet room, but not below the floor', () => {
    expect(adaptiveThreshold(0.05, 0.001)).toBe(MIN_ADAPTIVE_THRESHOLD)
    expect(adaptiveThreshold(0.05, 0.008)).toBeCloseTo(0.032)
  })

  it('never raises the stored level', () => {
    expect(adaptiveThreshold(0.05, 0.02)).toBe(0.05)
    expect(adaptiveThreshold(0.03, 0.2)).toBe(0.03)
  })

  it('learns a noise that came on and stayed on, so it stops counting as speech', () => {
    // A quiet room, then a fan at exactly the lowered speech level.
    let ambient: number | null = 0.003
    const fan = 0.02
    expect(fan).toBeGreaterThanOrEqual(adaptiveThreshold(0.05, ambient))
    // Fifteen seconds at twenty samples a second.
    for (let sample = 0; sample < 300; sample++) {
      const threshold = adaptiveThreshold(0.05, ambient)
      ambient = learnAmbient(ambient, fan, threshold * DEFAULT_HANDS_FREE_CONFIG.releaseRatio)
    }
    const threshold = adaptiveThreshold(0.05, ambient)
    expect(threshold).toBe(0.05)
    expect(fan).toBeLessThan(threshold * DEFAULT_HANDS_FREE_CONFIG.releaseRatio)
  })

  it('is hardly moved by ten seconds of someone talking', () => {
    let ambient: number | null = 0.003
    for (let sample = 0; sample < 200; sample++) {
      const threshold = adaptiveThreshold(0.05, ambient)
      // Mostly voice, with the gaps between words.
      const level = sample % 5 === 4 ? 0.003 : 0.15
      ambient = learnAmbient(ambient, level, threshold * DEFAULT_HANDS_FREE_CONFIG.releaseRatio)
    }
    expect(adaptiveThreshold(0.05, ambient)).toBeLessThan(0.03)
  })
})

describe('handsFreeLoop: whether a transcript holds words', () => {
  it.each([null, undefined, '', '   ', '[BLANK_AUDIO]', ' [ Silence ] ', '(silence)', '*sighs*', '...', '[MUSIC] (applause)'])(
    'finds none in %j',
    (transcript) => {
      expect(hasSpokenWords(transcript)).toBe(false)
    },
  )

  it.each(['Yes.', '15000', '[laughs] okay', 'Ça va ?', '好', 'I can do fourteen (and a half).'])(
    'finds some in %j',
    (transcript) => {
      expect(hasSpokenWords(transcript)).toBe(true)
    },
  )
})
