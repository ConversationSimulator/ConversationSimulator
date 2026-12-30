// SPDX-License-Identifier: Apache-2.0
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import VoiceSettingsPanel from '../components/VoiceSettingsPanel'
import TalkingSettings from '../components/TalkingSettings'
import { I18nProvider, LOCALE_KEY } from '../i18n'

vi.mock('../api/client', () => ({
  api: {
    listVoices: vi.fn(),
    getTtsCacheSize: vi.fn(),
    clearTtsCache: vi.fn(),
    health: vi.fn(),
    vadHealth: vi.fn(),
  },
}))

// Typed with an explicit signature (rather than letting the no-arg
// implementation infer one) so `mock.calls` destructures the name argument
// instead of inferring an empty tuple.
const mockUnlock = vi.fn<(name: string) => Promise<boolean>>(() => Promise.resolve(false))
const mockIncrementStat = vi.fn<(name: string) => Promise<boolean>>(() => Promise.resolve(false))
// Only the hook itself is stubbed. This module also exports the achievement and
// stat name maps, the unlock thresholds, and the local progress helpers that the
// panels import directly; a hand-rolled mock of those silently drifts out of
// date every time an achievement is added (and then the panel throws on an
// undefined export), so importOriginal keeps them real.
vi.mock('../hooks/useSteamAchievements', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../hooks/useSteamAchievements')>()),
  useSteamAchievements: () => ({ unlock: mockUnlock, incrementStat: mockIncrementStat }),
}))

import { api } from '../api/client'
const mockApi = vi.mocked(api)

const STUB_VOICES = {
  voices: [
    { voice_id: 'af_heart', display_name: 'Heart (US female)', engine: 'kokoro', gender: 'female' as const, locale: 'en-US' },
    { voice_id: 'am_adam', display_name: 'Adam (US male)', engine: 'kokoro', gender: 'male' as const, locale: 'en-US' },
    { voice_id: 'bf_emma', display_name: 'Emma (UK female)', engine: 'kokoro', gender: 'female' as const, locale: 'en-GB' },
  ],
}

const STUB_HEALTH_READY = {
  status: 'ok' as const,
  version: '0.1.0',
  runtime: {
    llm_ready: true,
    llm_model_name: 'Qwen3 8B',
    stt_ready: true,
    tts_ready: true,
    tts_voice_name: 'af_heart',
    network_required: false,
  },
}

const STUB_HEALTH_NO_VOICE = {
  status: 'degraded' as const,
  version: '0.1.0',
  runtime: {
    llm_ready: true,
    llm_model_name: 'Qwen3 8B',
    stt_ready: false,
    tts_ready: false,
    tts_voice_name: null,
    network_required: false,
  },
}

const STUB_VAD_READY = {
  worker_id: 'silero',
  worker_name: 'Silero VAD',
  status: 'ready' as const,
  model_path: '/models/silero.onnx',
  message: null,
  checked_at: '2026-01-01T00:00:00.000Z',
}

const STUB_VAD_UNAVAILABLE = {
  worker_id: 'silero',
  worker_name: 'Silero VAD',
  status: 'unavailable' as const,
  model_path: null,
  message: 'VAD not loaded',
  checked_at: '2026-01-01T00:00:00.000Z',
}

const STUB_CACHE_SIZE = { files: 4, size_bytes: 8192 }
const STUB_CACHE_EMPTY = { files: 0, size_bytes: 0 }

beforeEach(() => {
  vi.restoreAllMocks()
  vi.clearAllMocks()
  localStorage.clear()

  // Default: all ready
  mockApi.listVoices.mockResolvedValue({ ok: true, data: STUB_VOICES })
  mockApi.getTtsCacheSize.mockResolvedValue({ ok: true, data: STUB_CACHE_SIZE })
  mockApi.clearTtsCache.mockResolvedValue({ ok: true, data: { deleted_files: 4 } })
  mockApi.health.mockResolvedValue({ ok: true, data: STUB_HEALTH_READY })
  mockApi.vadHealth.mockResolvedValue({ ok: true, data: STUB_VAD_READY })

  // Stub navigator.permissions so tests don't depend on browser
  Object.defineProperty(navigator, 'permissions', {
    value: {
      query: vi.fn().mockResolvedValue({ state: 'granted', addEventListener: vi.fn() }),
    },
    writable: true,
    configurable: true,
  })
})

afterEach(() => {
  localStorage.clear()
})

// ---------------------------------------------------------------------------
// Voice readiness cards
// ---------------------------------------------------------------------------

describe('voice readiness cards', () => {
  it('shows the voice readiness section', async () => {
    render(<VoiceSettingsPanel />)
    await waitFor(() => expect(screen.getByTestId('voice-readiness')).toBeInTheDocument())
  })

  it('shows STT as ready when health reports stt_ready', async () => {
    render(<VoiceSettingsPanel />)
    await waitFor(() => expect(screen.getByTestId('readiness-stt')).toHaveTextContent('model loaded'))
  })

  it('shows TTS as ready when health reports tts_ready', async () => {
    render(<VoiceSettingsPanel />)
    await waitFor(() => expect(screen.getByTestId('readiness-tts')).toHaveTextContent('model loaded'))
  })

  it('shows VAD as ready when vadHealth returns ready', async () => {
    render(<VoiceSettingsPanel />)
    await waitFor(() => expect(screen.getByTestId('readiness-vad')).toHaveTextContent('ready'))
  })

  it('shows Microphone as ready when permission is granted', async () => {
    render(<VoiceSettingsPanel />)
    await waitFor(() => expect(screen.getByTestId('readiness-mic')).toHaveTextContent('permission granted'))
  })

  it('shows STT as unavailable when health reports stt_ready=false', async () => {
    mockApi.health.mockResolvedValue({ ok: true, data: STUB_HEALTH_NO_VOICE })
    render(<VoiceSettingsPanel />)
    await waitFor(() => expect(screen.getByTestId('readiness-stt')).toHaveTextContent('no model loaded'))
  })

  it('shows TTS as unavailable when health reports tts_ready=false', async () => {
    mockApi.health.mockResolvedValue({ ok: true, data: STUB_HEALTH_NO_VOICE })
    render(<VoiceSettingsPanel />)
    await waitFor(() => expect(screen.getByTestId('readiness-tts')).toHaveTextContent('no model loaded'))
    // Should show setup/fallback guidance
    expect(screen.getByText(/Install a text-to-speech model/i)).toBeInTheDocument()
  })

  it('shows VAD as unavailable when vadHealth returns unavailable', async () => {
    mockApi.vadHealth.mockResolvedValue({ ok: true, data: STUB_VAD_UNAVAILABLE })
    render(<VoiceSettingsPanel />)
    await waitFor(() => expect(screen.getByTestId('readiness-vad')).toHaveTextContent('not available'))
  })

  it('does not say hands-free needs the voice-activity model, because it does not', async () => {
    // Hands-free listens by loudness in the web view. The built-in voice
    // install does not include this model, so the row reads "not available"
    // on most machines, where hands-free works.
    mockApi.vadHealth.mockResolvedValue({ ok: true, data: STUB_VAD_UNAVAILABLE })
    render(<VoiceSettingsPanel />)
    await waitFor(() => expect(screen.getByTestId('readiness-vad')).toHaveTextContent('not available'))
    expect(screen.getByTestId('readiness-vad')).toHaveTextContent(
      'Not needed. A hands-free conversation listens by loudness, and the noise calibration of the microphone works without it.',
    )
    expect(screen.queryByText(/hands-free mode uses voice activity detection/i)).not.toBeInTheDocument()
  })

  it('shows mic denied guidance when permission is denied', async () => {
    Object.defineProperty(navigator, 'permissions', {
      value: {
        query: vi.fn().mockResolvedValue({ state: 'denied', addEventListener: vi.fn() }),
      },
      writable: true,
      configurable: true,
    })
    render(<VoiceSettingsPanel />)
    await waitFor(() => expect(screen.getByTestId('readiness-mic')).toHaveTextContent('permission denied'))
    expect(screen.getByText(/Allow microphone access/i)).toBeInTheDocument()
  })
})

// ---------------------------------------------------------------------------
// Voice selection
// ---------------------------------------------------------------------------

describe('voice selection', () => {
  it('shows the voice selection dropdown', async () => {
    render(<VoiceSettingsPanel />)
    await waitFor(() =>
      expect(screen.getByRole('combobox', { name: /default npc voice/i })).toBeInTheDocument(),
    )
  })

  it('populates dropdown with voices from the API', async () => {
    render(<VoiceSettingsPanel />)
    await waitFor(() => screen.getByRole('combobox', { name: /default npc voice/i }))
    expect(screen.getByRole('option', { name: /Heart \(US female\)/i })).toBeInTheDocument()
    expect(screen.getByRole('option', { name: /Adam \(US male\)/i })).toBeInTheDocument()
    expect(screen.getByRole('option', { name: /Emma \(UK female\)/i })).toBeInTheDocument()
  })

  it('defaults to the first voice when no preference is stored', async () => {
    render(<VoiceSettingsPanel />)
    await waitFor(() => screen.getByRole('combobox', { name: /default npc voice/i }))
    const select = screen.getByRole('combobox', { name: /default npc voice/i }) as HTMLSelectElement
    expect(select.value).toBe('af_heart')
  })

  it('restores stored preference when a valid voice_id is in localStorage', async () => {
    localStorage.setItem('convsim.voice.preferredVoiceId', 'am_adam')
    render(<VoiceSettingsPanel />)
    await waitFor(() => screen.getByRole('combobox', { name: /default npc voice/i }))
    const select = screen.getByRole('combobox', { name: /default npc voice/i }) as HTMLSelectElement
    expect(select.value).toBe('am_adam')
  })

  it('updates localStorage when the user changes the voice selection', async () => {
    render(<VoiceSettingsPanel />)
    await waitFor(() => screen.getByRole('combobox', { name: /default npc voice/i }))
    fireEvent.change(screen.getByRole('combobox', { name: /default npc voice/i }), {
      target: { value: 'bf_emma' },
    })
    expect(localStorage.getItem('convsim.voice.preferredVoiceId')).toBe('bf_emma')
  })

  it('shows an error when voice list fails to load', async () => {
    mockApi.listVoices.mockResolvedValue({ ok: false, error: { kind: 'network', message: 'network error' } })
    render(<VoiceSettingsPanel />)
    await waitFor(() =>
      expect(screen.getByText(/Connection failed/i)).toBeInTheDocument(),
    )
  })

  it('shows a note that voice selection is limited to approved voices', async () => {
    render(<VoiceSettingsPanel />)
    await waitFor(() => screen.getByRole('combobox', { name: /default npc voice/i }))
    expect(screen.getByText(/approved built-in voices/i)).toBeInTheDocument()
  })
})

// ---------------------------------------------------------------------------
// TTS cache display and clear
// ---------------------------------------------------------------------------

describe('TTS cache', () => {
  it('displays the current cache size', async () => {
    render(<VoiceSettingsPanel />)
    await waitFor(() =>
      expect(screen.getByTestId('cache-size-label')).toHaveTextContent('4 files · 8.0 KB'),
    )
  })

  it('shows "Empty" when cache has zero files', async () => {
    mockApi.getTtsCacheSize.mockResolvedValue({ ok: true, data: STUB_CACHE_EMPTY })
    render(<VoiceSettingsPanel />)
    await waitFor(() =>
      expect(screen.getByTestId('cache-size-label')).toHaveTextContent('Empty'),
    )
  })

  it('disables clear button when cache is empty', async () => {
    mockApi.getTtsCacheSize.mockResolvedValue({ ok: true, data: STUB_CACHE_EMPTY })
    render(<VoiceSettingsPanel />)
    await waitFor(() => screen.getByRole('button', { name: /clear tts cache/i }))
    expect(screen.getByRole('button', { name: /clear tts cache/i })).toBeDisabled()
  })

  it('clear button is enabled when cache has files', async () => {
    render(<VoiceSettingsPanel />)
    await waitFor(() => screen.getByRole('button', { name: /clear tts cache/i }))
    expect(screen.getByRole('button', { name: /clear tts cache/i })).not.toBeDisabled()
  })

  it('calls clearTtsCache API when clear button is clicked', async () => {
    render(<VoiceSettingsPanel />)
    await waitFor(() => screen.getByRole('button', { name: /clear tts cache/i }))
    fireEvent.click(screen.getByRole('button', { name: /clear tts cache/i }))
    await waitFor(() => expect(mockApi.clearTtsCache).toHaveBeenCalledOnce())
  })

  it('updates cache size display to empty after clearing', async () => {
    render(<VoiceSettingsPanel />)
    await waitFor(() => screen.getByRole('button', { name: /clear tts cache/i }))
    fireEvent.click(screen.getByRole('button', { name: /clear tts cache/i }))
    await waitFor(() =>
      expect(screen.getByTestId('cache-size-label')).toHaveTextContent('Empty'),
    )
  })

  it('shows success message after clearing', async () => {
    render(<VoiceSettingsPanel />)
    await waitFor(() => screen.getByRole('button', { name: /clear tts cache/i }))
    fireEvent.click(screen.getByRole('button', { name: /clear tts cache/i }))
    await waitFor(() =>
      expect(screen.getByText(/cache cleared/i)).toBeInTheDocument(),
    )
  })

  it('shows error message when clear fails', async () => {
    mockApi.clearTtsCache.mockResolvedValue({ ok: false, error: { kind: 'network', message: 'disk full' } })
    render(<VoiceSettingsPanel />)
    await waitFor(() => screen.getByRole('button', { name: /clear tts cache/i }))
    fireEvent.click(screen.getByRole('button', { name: /clear tts cache/i }))
    await waitFor(() =>
      expect(screen.getByRole('alert')).toHaveTextContent(/Connection failed/i),
    )
  })
})

// ── Steam achievement (issue #494) ────────────────────────────────────────────
//
// ACH_VOICE_TUNED is required for the ACH_CERTIFIED_EXPERT capstone and unlocks
// from any of the four voice settings. All four matter: a player who only ever
// changes one of them has still tuned their voice experience, so the achievement
// must not sit on a single control.

describe('VoiceSettingsPanel — Steam achievement', () => {
  it('does not grant it for merely opening the panel', async () => {
    render(<VoiceSettingsPanel />)
    await waitFor(() => screen.getByRole('combobox', { name: /default npc voice/i }))
    expect(mockUnlock).not.toHaveBeenCalledWith('ACH_VOICE_TUNED')
  })

  it('grants it when the preferred voice is changed', async () => {
    render(<VoiceSettingsPanel />)
    await waitFor(() => screen.getByRole('combobox', { name: /default npc voice/i }))
    fireEvent.change(screen.getByRole('combobox', { name: /default npc voice/i }), {
      target: { value: 'bf_emma' },
    })
    await waitFor(() => expect(mockUnlock).toHaveBeenCalledWith('ACH_VOICE_TUNED'))
  })

  it.each([
    'toggle-thinking-pause',
    'toggle-backchannel',
    'toggle-barge-in',
    'toggle-review-before-send',
  ])('grants it from the %s timing toggle', async (testId) => {
    render(<VoiceSettingsPanel />)
    await waitFor(() => screen.getByTestId(testId))
    fireEvent.click(screen.getByTestId(testId))
    await waitFor(() => expect(mockUnlock).toHaveBeenCalledWith('ACH_VOICE_TUNED'))
  })

  it('increments no stat — a voice setting change is not a counted event', async () => {
    render(<VoiceSettingsPanel />)
    await waitFor(() => screen.getByTestId('toggle-barge-in'))
    fireEvent.click(screen.getByTestId('toggle-barge-in'))
    await waitFor(() => expect(mockUnlock).toHaveBeenCalledWith('ACH_VOICE_TUNED'))
    expect(mockIncrementStat).not.toHaveBeenCalled()
  })
})

// ---------------------------------------------------------------------------
// Talking: the hands-free wait, and checking the words before they are sent
// ---------------------------------------------------------------------------

describe('talking settings', () => {
  const WAIT_KEY = 'convsim.voice.handsFreeWaitMs'
  const REVIEW_KEY = 'convsim.voice.reviewBeforeSend'

  it('offers the hands-free wait, three seconds unless the player chose another', async () => {
    render(<VoiceSettingsPanel />)
    const select = await screen.findByRole('combobox', { name: /quiet time before your words are sent/i })

    expect(select).toHaveValue('3000')
    expect(Array.from((select as HTMLSelectElement).options).map((o) => o.value)).toEqual([
      '2000',
      '3000',
      '4000',
      '5000',
    ])
    expect(screen.getByRole('option', { name: '3 seconds (recommended)' })).toBeInTheDocument()
    // Nothing is written until the player chooses.
    expect(localStorage.getItem(WAIT_KEY)).toBeNull()
  })

  it('keeps the wait the player chooses', async () => {
    render(<VoiceSettingsPanel />)
    const select = await screen.findByTestId('select-hands-free-wait')

    fireEvent.change(select, { target: { value: '5000' } })

    expect(select).toHaveValue('5000')
    expect(localStorage.getItem(WAIT_KEY)).toBe('5000')
  })

  it('shows a wait chosen earlier', async () => {
    localStorage.setItem(WAIT_KEY, '2000')
    render(<VoiceSettingsPanel />)
    expect(await screen.findByTestId('select-hands-free-wait')).toHaveValue('2000')
  })

  it('falls back to three seconds when the stored wait is not one of the choices', async () => {
    // The old auto-stop delay was 1.5 s. It must never come back as the wait.
    localStorage.setItem(WAIT_KEY, '1500')
    render(<VoiceSettingsPanel />)
    expect(await screen.findByTestId('select-hands-free-wait')).toHaveValue('3000')
  })

  it('leaves checking the words before sending off by default', async () => {
    render(<VoiceSettingsPanel />)
    const toggle = await screen.findByRole('checkbox', { name: /check my words before sending/i })

    expect(toggle).not.toBeChecked()
    expect(localStorage.getItem(REVIEW_KEY)).toBeNull()
  })

  it('keeps the choice to check the words before sending', async () => {
    render(<VoiceSettingsPanel />)
    const toggle = await screen.findByTestId('toggle-review-before-send')

    fireEvent.click(toggle)
    expect(toggle).toBeChecked()
    expect(localStorage.getItem(REVIEW_KEY)).toBe('true')

    fireEvent.click(toggle)
    expect(toggle).not.toBeChecked()
    expect(localStorage.getItem(REVIEW_KEY)).toBe('false')
  })

  it('shows the check as on when it was switched on earlier', async () => {
    localStorage.setItem(REVIEW_KEY, 'true')
    render(<VoiceSettingsPanel />)
    expect(await screen.findByTestId('toggle-review-before-send')).toBeChecked()
  })

  it('are the same two controls on their own, as the demo shows them, with nothing to load', () => {
    render(<TalkingSettings />)
    // No waiting for voices or health: the controls are there at once.
    const select = screen.getByRole('combobox', { name: /quiet time before your words are sent/i })
    expect(select).toHaveValue('3000')
    fireEvent.change(select, { target: { value: '4000' } })
    expect(localStorage.getItem(WAIT_KEY)).toBe('4000')
    fireEvent.click(screen.getByRole('checkbox', { name: /check my words before sending/i }))
    expect(localStorage.getItem(REVIEW_KEY)).toBe('true')
    expect(mockApi.listVoices).not.toHaveBeenCalled()
  })

  it('are in German when the app is', () => {
    localStorage.setItem(LOCALE_KEY, 'de')
    try {
      render(
        <I18nProvider>
          <TalkingSettings />
        </I18nProvider>,
      )
    } finally {
      localStorage.removeItem(LOCALE_KEY)
    }
    expect(
      screen.getByRole('combobox', { name: 'Stille, bevor Ihre Worte gesendet werden' }),
    ).toHaveValue('3000')
    expect(screen.getByRole('option', { name: '3 Sekunden (empfohlen)' })).toBeInTheDocument()
    expect(screen.getByRole('option', { name: '5 Sekunden' })).toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: /Meine Worte vor dem Senden prüfen/ })).not.toBeChecked()
  })

  it('says barge-in is a push-to-talk thing: hands-free keeps the mic off', async () => {
    render(<VoiceSettingsPanel />)
    const bargeIn = await screen.findByRole('checkbox', { name: /barge-in/i })
    expect(bargeIn).toHaveAccessibleName(/push-to-talk only/i)
    expect(bargeIn).toHaveAccessibleName(/hands-free conversation your mic stays off/i)
  })
})

describe('microphone test', () => {
  beforeEach(() => {
    vi.stubGlobal('MediaRecorder', class {})
    Object.defineProperty(navigator, 'mediaDevices', { value: { getUserMedia: vi.fn() }, configurable: true })
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    Object.defineProperty(navigator, 'mediaDevices', { value: undefined, configurable: true })
  })

  it('is offered once speech-to-text is ready', async () => {
    render(<VoiceSettingsPanel />)
    expect(await screen.findByTestId('microphone-test')).toBeInTheDocument()
  })

  it('is not offered while there is nothing to turn speech into words', async () => {
    mockApi.health.mockResolvedValue({ ok: true, data: STUB_HEALTH_NO_VOICE })
    render(<VoiceSettingsPanel />)
    await waitFor(() => expect(screen.getByTestId('readiness-stt')).toHaveTextContent('no model loaded'))
    expect(screen.queryByTestId('microphone-test')).not.toBeInTheDocument()
  })
})
