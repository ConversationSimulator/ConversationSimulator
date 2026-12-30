// SPDX-License-Identifier: Apache-2.0
//
// The hands-free status area on its own: what it shows in each state of the
// loop. How the loop gets into those states is covered in handsFreeLoop.test.ts
// (the rules), useHandsFreeLoop.test.ts (the microphone) and VoiceInput.test.tsx
// (the composer).
import { createRef } from 'react'
import { describe, it, expect, vi } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import HandsFreeStatus, { type HandsFreeStatusProps } from '../components/HandsFreeStatus'
import { I18nProvider, LOCALE_KEY } from '../i18n'

function renderStatus(props: Partial<HandsFreeStatusProps> = {}) {
  const handlers = { onTogglePause: vi.fn(), onSendNow: vi.fn(), onStartOver: vi.fn() }
  const meterRef = createRef<HTMLSpanElement>()
  const view = render(
    <HandsFreeStatus
      phase="listening"
      notice="none"
      userPaused={false}
      quietMs={0}
      waitMs={3000}
      counterpartName="Dana"
      meterRef={meterRef}
      {...handlers}
      {...props}
    />,
  )
  return { ...view, ...handlers, meterRef }
}

const title = () => screen.getByTestId('hands-free-title')
const detail = () => screen.getByTestId('hands-free-detail')
const area = () => screen.getByTestId('hands-free-status')

describe('HandsFreeStatus — whose turn it is', () => {
  it('says it is the player’s turn and that the microphone is on', () => {
    renderStatus({ phase: 'listening' })
    expect(area()).toHaveAttribute('data-phase', 'listening')
    expect(title()).toHaveTextContent('Your turn')
    expect(detail()).toHaveTextContent('Your mic is on. Just talk: Dana answers after 3 s of quiet.')
  })

  it('shows the moment before the microphone opens as the player’s turn already', () => {
    renderStatus({ phase: 'opening' })
    expect(area()).toHaveAttribute('data-phase', 'listening')
    expect(title()).toHaveTextContent('Your turn')
  })

  it('says it is the other person’s turn while the microphone is locked', () => {
    renderStatus({ phase: 'locked' })
    expect(area()).toHaveAttribute('data-phase', 'locked')
    expect(title()).toHaveTextContent('Dana’s turn')
    expect(detail()).toHaveTextContent('Your mic is off so you can’t cut in. It opens by itself when they finish.')
  })

  it('does without a name when the pack gives none', () => {
    renderStatus({ phase: 'locked', counterpartName: null })
    expect(title()).toHaveTextContent('Their turn')
    expect(screen.getByTestId('hands-free-mic')).toHaveAccessibleName('Microphone locked during the reply')

    renderStatus({ phase: 'listening', counterpartName: '   ' })
    expect(screen.getAllByTestId('hands-free-detail')[1]).toHaveTextContent(
      'Your mic is on. Just talk: the answer comes after 3 s of quiet.',
    )
  })

  it('says the player is being heard', () => {
    renderStatus({ phase: 'hearing' })
    expect(title()).toHaveTextContent('Hearing you')
    expect(detail()).toHaveTextContent('Take your time. Pauses are fine.')
  })

  it('says the words are being sent, and that the microphone is off meanwhile', () => {
    renderStatus({ phase: 'sending' })
    expect(title()).toHaveTextContent('Sending what you said')
    expect(detail()).toHaveTextContent('Your mic is off while your words are sent.')
  })

  it('says nothing is sent while the words are being checked', () => {
    renderStatus({ phase: 'reviewing' })
    expect(title()).toHaveTextContent('Check your words')
    expect(detail()).toHaveTextContent('Nothing is sent until you choose to send it.')
  })

  it('says listening is paused', () => {
    renderStatus({ phase: 'paused', userPaused: true })
    expect(title()).toHaveTextContent('Listening is paused')
    expect(detail()).toHaveTextContent('Your mic is off. Resume to carry on by voice, or type your reply.')
  })
})

describe('HandsFreeStatus — the count of quiet', () => {
  it('is not shown before the player has spoken', () => {
    renderStatus({ phase: 'listening' })
    expect(screen.queryByRole('timer')).not.toBeInTheDocument()
  })

  it('stands at zero while the player is speaking', () => {
    renderStatus({ phase: 'hearing', quietMs: 0 })
    expect(screen.getByRole('timer')).toHaveTextContent('0.0 s / 3 s')
  })

  it('counts up beside the wait, and asks whether the player is still talking', () => {
    renderStatus({ phase: 'pausing', quietMs: 1400 })
    expect(title()).toHaveTextContent('Still talking? Carry on.')
    expect(detail()).toHaveTextContent('Dana answers after 3 s of quiet.')
    expect(screen.getByRole('timer', { name: 'Quiet time before your words are sent' })).toHaveTextContent(
      '1.4 s / 3 s',
    )
  })

  it('fills the ring in step with the count', () => {
    const length = 2 * Math.PI * 18
    const offset = () =>
      Number(document.querySelector('.hands-free-ring-fill')!.getAttribute('stroke-dashoffset'))

    const { rerender, meterRef, onTogglePause, onSendNow, onStartOver } = renderStatus({
      phase: 'pausing',
      quietMs: 0,
    })
    expect(offset()).toBeCloseTo(length, 3)

    const again = (quietMs: number) =>
      rerender(
        <HandsFreeStatus
          phase="pausing"
          notice="none"
          userPaused={false}
          quietMs={quietMs}
          waitMs={3000}
          counterpartName="Dana"
          meterRef={meterRef}
          onTogglePause={onTogglePause}
          onSendNow={onSendNow}
          onStartOver={onStartOver}
        />,
      )
    again(1500)
    expect(offset()).toBeCloseTo(length / 2, 3)
    again(3000)
    expect(offset()).toBeCloseTo(0, 3)
    // Never past full, whatever the clock says.
    again(9000)
    expect(offset()).toBeCloseTo(0, 3)
    expect(screen.getByRole('timer')).toHaveTextContent('3.0 s / 3 s')
  })

  it('shows the wait the player chose', () => {
    renderStatus({ phase: 'pausing', quietMs: 2500, waitMs: 5000 })
    expect(screen.getByRole('timer')).toHaveTextContent('2.5 s / 5 s')
    expect(detail()).toHaveTextContent('Dana answers after 5 s of quiet.')
  })

  it('is gone once the words are on their way', () => {
    renderStatus({ phase: 'sending' })
    expect(screen.queryByRole('timer')).not.toBeInTheDocument()
  })
})

describe('HandsFreeStatus — the microphone control', () => {
  it('pauses listening while the microphone is open', () => {
    const { onTogglePause } = renderStatus({ phase: 'listening' })
    const mic = screen.getByRole('button', { name: 'Pause listening' })
    expect(mic).toBeEnabled()
    fireEvent.click(mic)
    expect(onTogglePause).toHaveBeenCalledOnce()
  })

  it('resumes listening when paused', () => {
    const { onTogglePause } = renderStatus({ phase: 'paused', userPaused: true })
    fireEvent.click(screen.getByRole('button', { name: 'Resume listening' }))
    expect(onTogglePause).toHaveBeenCalledOnce()
  })

  it('is locked, and does nothing, while the other person replies', () => {
    const { onTogglePause } = renderStatus({ phase: 'locked' })
    const mic = screen.getByTestId('hands-free-mic')
    expect(mic).toBeDisabled()
    expect(mic).toHaveTextContent('Mic locked')
    expect(mic).toHaveAccessibleName('Microphone locked while Dana replies')
    expect(mic).not.toHaveAttribute('aria-keyshortcuts')
    fireEvent.click(mic)
    expect(onTogglePause).not.toHaveBeenCalled()
  })

  it('shows the level meter only while the microphone is open', () => {
    const { meterRef } = renderStatus({ phase: 'hearing' })
    expect(screen.getByTestId('hands-free-meter')).toHaveAttribute('aria-hidden', 'true')
    // The loop paints this element directly.
    expect(meterRef.current).toHaveClass('hands-free-meter-fill')

    renderStatus({ phase: 'locked' })
    expect(screen.getAllByTestId('hands-free-meter')).toHaveLength(1)
  })
})

describe('HandsFreeStatus — shortcuts that are never required', () => {
  it('offers Send now and Start over once there is something said', () => {
    const { onSendNow, onStartOver } = renderStatus({ phase: 'pausing', quietMs: 500 })
    fireEvent.click(screen.getByRole('button', { name: /send now/i }))
    fireEvent.click(screen.getByRole('button', { name: /start over/i }))
    expect(onSendNow).toHaveBeenCalledOnce()
    expect(onStartOver).toHaveBeenCalledOnce()
  })

  it.each(['locked', 'listening', 'sending', 'reviewing', 'paused'] as const)(
    'offers neither while %s',
    (phase) => {
      renderStatus({ phase })
      expect(screen.queryByRole('button', { name: /send now/i })).not.toBeInTheDocument()
      expect(screen.queryByRole('button', { name: /start over/i })).not.toBeInTheDocument()
    },
  )
})

// The page takes Space, Enter and Esc when nothing has the focus
// (VoiceInput.test.tsx). A control here that has it must not turn them into
// something else.
describe('HandsFreeStatus — the keys, with a control here in focus', () => {
  it('sends on Enter from the microphone control, as the screen says Enter does', () => {
    const { onSendNow, onTogglePause } = renderStatus({ phase: 'hearing' })
    const mic = screen.getByTestId('hands-free-mic')
    mic.focus()
    // Not cancelled, the key would press the button it is on: pause.
    const pressed = fireEvent.keyDown(mic, { key: 'Enter' })
    expect(pressed).toBe(false)
    expect(onSendNow).toHaveBeenCalledOnce()
    expect(onTogglePause).not.toHaveBeenCalled()
  })

  it('starts over on Esc from any control here', () => {
    const { onStartOver } = renderStatus({ phase: 'pausing', quietMs: 500 })
    fireEvent.keyDown(screen.getByTestId('hands-free-mic'), { key: 'Escape' })
    fireEvent.keyDown(screen.getByTestId('hands-free-send-now'), { key: 'Escape' })
    expect(onStartOver).toHaveBeenCalledTimes(2)
  })

  it('leaves Enter on the other buttons to press them', () => {
    const { onSendNow, onStartOver } = renderStatus({ phase: 'pausing', quietMs: 500 })
    const startOver = screen.getByTestId('hands-free-start-over')
    expect(fireEvent.keyDown(startOver, { key: 'Enter' })).toBe(true)
    expect(onSendNow).not.toHaveBeenCalled()
    expect(onStartOver).not.toHaveBeenCalled()
  })

  it('leaves Space to the button it is on', () => {
    const { onSendNow, onStartOver } = renderStatus({ phase: 'hearing' })
    expect(fireEvent.keyDown(screen.getByTestId('hands-free-mic'), { key: ' ', code: 'Space' })).toBe(true)
    expect(onSendNow).not.toHaveBeenCalled()
    expect(onStartOver).not.toHaveBeenCalled()
  })

  it.each(['listening', 'paused', 'sending', 'reviewing'] as const)(
    'does nothing with them while %s: there is nothing said to send or drop',
    (phase) => {
      const { onSendNow, onStartOver } = renderStatus({ phase, userPaused: phase === 'paused' })
      const mic = screen.getByTestId('hands-free-mic')
      expect(fireEvent.keyDown(mic, { key: 'Enter' })).toBe(true)
      expect(fireEvent.keyDown(mic, { key: 'Escape' })).toBe(true)
      expect(onSendNow).not.toHaveBeenCalled()
      expect(onStartOver).not.toHaveBeenCalled()
    },
  )

  it('ignores a key held down, and one pressed with Ctrl', () => {
    const { onSendNow } = renderStatus({ phase: 'hearing' })
    const mic = screen.getByTestId('hands-free-mic')
    fireEvent.keyDown(mic, { key: 'Enter', repeat: true })
    fireEvent.keyDown(mic, { key: 'Enter', ctrlKey: true })
    expect(onSendNow).not.toHaveBeenCalled()
  })
})

describe('HandsFreeStatus — notices', () => {
  it('says it did not catch that once listening again', () => {
    renderStatus({ phase: 'listening', notice: 'not_heard' })
    expect(screen.getByTestId('hands-free-notice')).toHaveTextContent('Didn’t catch that. Say it again.')
    // Shown and not read out: the microphone is open again by now.
    expect(screen.getByTestId('hands-free-notice')).not.toHaveAttribute('role')
  })

  it('does not say so over the other person’s turn', () => {
    renderStatus({ phase: 'locked', notice: 'not_heard' })
    expect(screen.queryByTestId('hands-free-notice')).not.toBeInTheDocument()
  })

  it('says speech-to-text is missing for as long as that is why listening is paused', () => {
    renderStatus({ phase: 'paused', userPaused: true, notice: 'stt_unavailable' })
    expect(screen.getByTestId('hands-free-notice')).toHaveTextContent(
      'Speech-to-text is not installed, so listening is paused. Type your reply instead.',
    )
  })

  it('shows nothing when there is nothing to say', () => {
    renderStatus({ phase: 'listening', notice: 'none' })
    expect(screen.queryByTestId('hands-free-notice')).not.toBeInTheDocument()
  })

  it('says the words were kept, not sent, when the turn they answered failed', () => {
    renderStatus({ phase: 'paused', userPaused: true, notice: 'kept' })
    expect(screen.getByTestId('hands-free-notice')).toHaveTextContent(
      'The last turn was not saved, so your words were not sent. They are in the reply box: send them when you are ready.',
    )
    expect(title()).toHaveTextContent('Listening is paused')
    expect(screen.getByTestId('hands-free-mic')).toHaveTextContent('Resume listening')
  })

  it('says why it is the player’s turn when the voice was given up on', () => {
    renderStatus({ phase: 'listening', voiceStopped: true })
    expect(title()).toHaveTextContent('Your turn')
    expect(screen.getByTestId('hands-free-notice')).toHaveTextContent(
      'The voice stopped before the reply was finished, so it is your turn. The whole reply is in the transcript.',
    )
    expect(screen.getByTestId('hands-free-notice')).not.toHaveAttribute('role')
  })

  it('says that what the player was saying was not sent when the microphone went away', () => {
    const { unmount } = renderStatus({ phase: 'listening', notice: 'mic_lost' })
    expect(screen.getByTestId('hands-free-notice')).toHaveTextContent(
      'The microphone was disconnected, so what you were saying was not sent. Say it again.',
    )
    unmount()
    // Not during the other person's turn, when it would be about nothing.
    renderStatus({ phase: 'locked', notice: 'mic_lost' })
    expect(screen.queryByTestId('hands-free-notice')).not.toBeInTheDocument()
  })

  it('reads a notice out only while the microphone is off', () => {
    const role = (props: Partial<HandsFreeStatusProps>) => {
      const { unmount } = renderStatus(props)
      const value = screen.getByTestId('hands-free-notice').getAttribute('role')
      unmount()
      return value
    }
    expect(role({ phase: 'opening', notice: 'not_heard' })).toBeNull()
    expect(role({ phase: 'hearing', voiceStopped: true })).toBeNull()
    expect(role({ phase: 'pausing', voiceStopped: true })).toBeNull()
    expect(role({ phase: 'paused', userPaused: true, notice: 'kept' })).toBe('status')
    expect(role({ phase: 'paused', userPaused: true, notice: 'stt_unavailable' })).toBe('status')
  })

  it('keeps saying so through the player’s turn, and while listening is paused', () => {
    for (const phase of ['opening', 'hearing', 'pausing', 'paused'] as const) {
      const { unmount } = renderStatus({ phase, voiceStopped: true, userPaused: phase === 'paused' })
      expect(screen.getByTestId('hands-free-notice')).toHaveTextContent(/the voice stopped/i)
      unmount()
    }
  })

  it('does not say the voice stopped once the turn has passed on', () => {
    for (const phase of ['locked', 'sending', 'reviewing'] as const) {
      const { unmount } = renderStatus({ phase, voiceStopped: true })
      expect(screen.queryByTestId('hands-free-notice')).not.toBeInTheDocument()
      unmount()
    }
  })

  it('puts what happened to the player’s own words first', () => {
    renderStatus({ phase: 'paused', userPaused: true, notice: 'kept', voiceStopped: true })
    expect(screen.getByTestId('hands-free-notice')).toHaveTextContent(/your words were not sent/i)

    renderStatus({ phase: 'listening', notice: 'not_heard', voiceStopped: true })
    expect(screen.getAllByTestId('hands-free-notice')[1]).toHaveTextContent('Didn’t catch that. Say it again.')
  })
})

describe('HandsFreeStatus — what a screen reader is told', () => {
  const announced = () => screen.getByTestId('hands-free-announce').textContent

  it('announces the other person’s turn, and that the microphone will open by itself', () => {
    renderStatus({ phase: 'locked' })
    expect(announced()).toBe('Dana’s turn. Your microphone is off, and opens by itself when they finish.')

    renderStatus({ phase: 'locked', counterpartName: null })
    expect(screen.getAllByTestId('hands-free-announce')[1]).toHaveTextContent(
      'Their turn. Your microphone is off, and opens by itself when they finish.',
    )
  })

  // A screen reader speaks through the speakers the microphone listens to.
  // A line read out as the microphone opened would be recorded and sent as
  // the player's own turn, every turn.
  it('reads nothing out while the microphone is open', () => {
    const lines = (['opening', 'listening', 'hearing', 'pausing'] as const).map((phase) => {
      const { unmount } = renderStatus({ phase, quietMs: 1000 })
      const line = announced()
      unmount()
      return line
    })
    expect(lines).toEqual(['', '', '', ''])
  })

  it('still says whose turn it is on the screen, where a reader can go and find it', () => {
    renderStatus({ phase: 'listening' })
    expect(title()).toHaveTextContent('Your turn')
    expect(screen.getByTestId('hands-free-mic')).toHaveAccessibleName('Pause listening')
  })

  it('announces sending, checking and a pause', () => {
    const line = (phase: 'sending' | 'reviewing' | 'paused') => {
      const { unmount } = renderStatus({ phase, userPaused: phase === 'paused' })
      const text = announced()
      unmount()
      return text
    }
    expect(line('sending')).toBe('Sending what you said.')
    expect(line('reviewing')).toBe('Check your words before they are sent.')
    expect(line('paused')).toBe('Listening is paused. Your microphone is off.')
  })
})

describe('HandsFreeStatus — a turn near its limit', () => {
  it('says how long is left, and that it is sent at a pause and not in mid-sentence', () => {
    for (const phase of ['hearing', 'pausing'] as const) {
      const { unmount } = renderStatus({ phase, turnLeftSeconds: 18 })
      expect(detail()).toHaveTextContent(
        'This turn has 18 s left. After that it is sent at your next pause.',
      )
      expect(detail()).toHaveClass('is-limit')
      unmount()
    }
    renderStatus({ phase: 'hearing', turnLeftSeconds: 0 })
    expect(detail()).toHaveTextContent('This turn is at its limit. It is sent at your next pause.')
  })

  it('says nothing of it while there is plenty left, or nobody is speaking', () => {
    const { unmount } = renderStatus({ phase: 'hearing', turnLeftSeconds: null })
    expect(detail()).toHaveTextContent('Take your time. Pauses are fine.')
    expect(detail()).not.toHaveClass('is-limit')
    unmount()
    renderStatus({ phase: 'sending', turnLeftSeconds: 3 })
    expect(detail()).toHaveTextContent('Your mic is off while your words are sent.')
  })
})

describe('HandsFreeStatus — in German', () => {
  it('speaks German, with the formal address, and German number formatting', () => {
    localStorage.setItem(LOCALE_KEY, 'de')
    try {
      render(
        <I18nProvider>
          <HandsFreeStatus
            phase="pausing"
            notice="none"
            userPaused={false}
            quietMs={1400}
            waitMs={3000}
            counterpartName="Dana"
            meterRef={createRef<HTMLSpanElement>()}
            onTogglePause={vi.fn()}
            onSendNow={vi.fn()}
            onStartOver={vi.fn()}
          />
        </I18nProvider>,
      )
    } finally {
      localStorage.removeItem(LOCALE_KEY)
    }
    expect(screen.getByTestId('hands-free-title')).toHaveTextContent(
      'Noch nicht fertig? Sprechen Sie einfach weiter.',
    )
    expect(screen.getByTestId('hands-free-detail')).toHaveTextContent('Dana antwortet nach 3 s Stille.')
    // A decimal comma, as German writes it.
    expect(screen.getByRole('timer', { name: 'Stille, bevor Ihre Worte gesendet werden' })).toHaveTextContent(
      '1,4 s / 3 s',
    )
    expect(screen.getByRole('button', { name: 'Zuhören pausieren' })).toBeInTheDocument()
  })

  it('has the two fail-safe notices in German', () => {
    const notice = (props: Partial<HandsFreeStatusProps>) => {
      localStorage.setItem(LOCALE_KEY, 'de')
      try {
        const { unmount } = render(
          <I18nProvider>
            <HandsFreeStatus
              phase="listening"
              notice="none"
              userPaused={false}
              quietMs={0}
              waitMs={3000}
              counterpartName="Dana"
              meterRef={createRef<HTMLSpanElement>()}
              onTogglePause={vi.fn()}
              onSendNow={vi.fn()}
              onStartOver={vi.fn()}
              {...props}
            />
          </I18nProvider>,
        )
        const text = screen.getByTestId('hands-free-notice').textContent
        unmount()
        return text
      } finally {
        localStorage.removeItem(LOCALE_KEY)
      }
    }
    expect(notice({ voiceStopped: true })).toBe(
      'Die Stimme hat ausgesetzt, bevor die Antwort zu Ende gesprochen war. Sie sind deshalb wieder dran. Die ganze Antwort steht im Transkript.',
    )
    expect(notice({ phase: 'paused', userPaused: true, notice: 'kept' })).toBe(
      'Der letzte Zug wurde nicht gespeichert, deshalb wurden Ihre Worte nicht gesendet. Sie stehen im Antwortfeld: Senden Sie sie, wenn Sie so weit sind.',
    )
  })
})
