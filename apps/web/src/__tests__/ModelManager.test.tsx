// SPDX-License-Identifier: Apache-2.0
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { StrictMode } from 'react'
import { act, render, screen, fireEvent, waitFor } from '@testing-library/react'
import { MemoryRouter, Routes, Route, useLocation, useNavigate, type NavigateFunction } from 'react-router-dom'
import ModelManager from '../screens/ModelManager'
import { EditionContext, type EditionState } from '../edition'
import { GET_INCLUDED_MODEL_READY } from '../setup'
import type { ModelsResponse } from '@convsim/shared'

vi.mock('../api/client', () => ({
  api: {
    getModels: vi.fn(),
    preflight: vi.fn().mockResolvedValue({ ok: true, data: { overall: 'pass', checks: [], ran_at: '2026-01-01T00:00:00Z' } }),
    useModel: vi.fn(),
    installModel: vi.fn(),
    getInstallStatus: vi.fn(),
    cancelInstall: vi.fn(),
    registerGguf: vi.fn(),
    startSidecar: vi.fn(),
    benchmarkModel: vi.fn(),
    recordOnboardingOutcome: vi.fn().mockResolvedValue({ ok: true, data: undefined }),
    getSetupStatus: vi.fn().mockResolvedValue({ ok: true, data: { kind: 'ready' } }),
    startSetupInstall: vi.fn(),
    getSetupInstallStatus: vi.fn(),
    cancelSetupInstall: vi.fn(),
    getFolders: vi.fn().mockResolvedValue({ ok: true, data: { data: '/srv/convsim', logs: '/srv/convsim/logs', models: '/srv/convsim/models/llm', packs: '/srv/convsim/packs', exports: '/srv/convsim/exports', cache: '/srv/convsim/cache', crash_bundles: '/srv/convsim/crashes' } }),
    listScenarios: vi.fn().mockResolvedValue({ ok: true, data: [] }),
  },
}))

import { api } from '../api/client'
import type { BenchmarkResponse } from '@convsim/shared'
const mockApi = vi.mocked(api)

const REGISTER_GGUF_RESPONSE = {
  profile_id: 1,
  file_path: '/home/user/models/my-model.gguf',
  display_name: 'my-model.gguf',
  filename: 'my-model.gguf',
  family_guess: null,
  context_length_default: null,
  warnings: [],
  active_runtime_id: 'llama_cpp',
  active_model_id: '/home/user/models/my-model.gguf',
}

const DEFAULT_BENCHMARK: BenchmarkResponse = {
  model_id: 'llama3:latest',
  runtime_id: 'ollama',
  tokens_per_sec: 12.5,
  context_length: 4096,
  warnings: [],
  output_tokens: 5,
  benchmarked_at: '2026-01-01T00:00:00.000Z',
}

const REGISTRY_ENTRY = {
  id: 'qwen3-4b-instruct-q4_k_m',
  name: 'Qwen3 4B Instruct Q4_K_M',
  provider: 'huggingface',
  family: 'qwen3',
  role: 'starter',
  format: 'gguf',
  license_spdx: 'Apache-2.0',
  license_url: 'https://www.apache.org/licenses/LICENSE-2.0',
  source_type: 'registry',
  download_url: 'PENDING',
  sha256: 'PENDING',
  size_gb: 2.6,
  min_vram_gb: 4,
  recommended_vram_gb: 6,
  context_length: 8192,
  registered_at: '2026-01-01T00:00:00.000Z',
}

const RUNNING_JOB = {
  id: 1,
  status: 'running' as const,
  registry_id: 'qwen3-4b-instruct-q4_k_m',
  stages: [
    { id: 'engine' as const, label: 'Getting the AI engine', state: 'skipped' as const, bytes_downloaded: null, bytes_total: null, error: null },
    { id: 'model' as const, label: 'Downloading Qwen3 4B Instruct Q4_K_M', state: 'running' as const, bytes_downloaded: null, bytes_total: null, error: null },
    { id: 'verify' as const, label: 'Verifying (SHA-256)', state: 'pending' as const, bytes_downloaded: null, bytes_total: null, error: null },
    { id: 'warmup' as const, label: 'First launch of the model', state: 'pending' as const, bytes_downloaded: null, bytes_total: null, error: null },
    { id: 'packs' as const, label: 'Preparing scenarios', state: 'pending' as const, bytes_downloaded: null, bytes_total: null, error: null },
  ],
  error_message: null,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
}

function makeModelsResponse(overrides: Partial<ModelsResponse> = {}): ModelsResponse {
  return {
    registry: [REGISTRY_ENTRY],
    installed: [],
    ollama_models: [
      { id: 'llama3:latest', name: 'llama3:latest', size_category: 'medium' },
      { id: 'phi3:mini', name: 'phi3:mini', size_category: 'small' },
    ],
    active: { runtime_id: null, model_id: null },
    runtime_health: {
      runtime_id: 'none',
      runtime_name: 'llama.cpp',
      status: 'unavailable',
      model_id: null,
      latency_ms: null,
      message: 'No model configured',
      checked_at: '2026-01-01T00:00:00.000Z',
    },
    total: 1,
    last_benchmark: null,
    ...overrides,
  }
}

const FULL: EditionState = {
  edition: 'full', demo: null, featuredScenarioIds: null, bundledModelId: null, source: 'server',
}

function renderModelManager({ state, edition = {} }: { state?: object; edition?: Partial<EditionState> } = {}) {
  return render(
    <EditionContext.Provider value={{ ...FULL, ...edition }}>
      <MemoryRouter
        initialEntries={[{ pathname: '/model-manager', state }]}
        future={{ v7_startTransition: true, v7_relativeSplatPath: true }}
      >
        <Routes>
          <Route path="/model-manager" element={<ModelManager />} />
          <Route path="/" element={<div data-testid="home-page" />} />
          <Route path="/library" element={<div data-testid="library-page" />} />
        </Routes>
      </MemoryRouter>
    </EditionContext.Provider>,
  )
}

beforeEach(() => {
  vi.restoreAllMocks()
  vi.clearAllMocks()
  mockApi.getModels.mockResolvedValue({ ok: true, data: makeModelsResponse() })
  mockApi.preflight.mockResolvedValue({ ok: true, data: { overall: 'pass', checks: [], ran_at: '2026-01-01T00:00:00Z' } })
  mockApi.useModel.mockResolvedValue({ ok: true, data: {
    runtime_id: 'ollama',
    model_id: 'llama3:latest',
    runtime_name: 'Ollama',
    status: 'ready',
    message: null,
  } })
  mockApi.startSetupInstall.mockResolvedValue({ ok: true, data: RUNNING_JOB })
  mockApi.getSetupInstallStatus.mockResolvedValue({ ok: true, data: RUNNING_JOB })
  mockApi.cancelSetupInstall.mockResolvedValue({ ok: true, data: undefined })
  mockApi.getFolders.mockResolvedValue({ ok: true, data: { data: '/srv/convsim', logs: '/srv/convsim/logs', models: '/srv/convsim/models/llm', packs: '/srv/convsim/packs', exports: '/srv/convsim/exports', cache: '/srv/convsim/cache', crash_bundles: '/srv/convsim/crashes' } })
  mockApi.registerGguf.mockResolvedValue({ ok: true, data: REGISTER_GGUF_RESPONSE })
  mockApi.startSidecar.mockResolvedValue({ ok: true, data: { state: 'running', pid: 1234, log_path: '/tmp/sidecar.log', host: '127.0.0.1', port: 7356 } })
  mockApi.benchmarkModel.mockResolvedValue({ ok: true, data: DEFAULT_BENCHMARK })
  mockApi.recordOnboardingOutcome.mockResolvedValue({ ok: true, data: undefined })
  mockApi.getSetupStatus.mockResolvedValue({ ok: true, data: { kind: 'ready' } })
  mockApi.listScenarios.mockResolvedValue({ ok: true, data: [] })
})

// ── Loading state ────────────────────────────────────────────────────────────

describe('ModelManager — loading', () => {
  it('shows loading state while fetching model info', () => {
    mockApi.getModels.mockReturnValue(new Promise(() => {}))
    renderModelManager()
    expect(screen.getByText(/loading model information/i)).toBeInTheDocument()
  })
})

// ── Choose step ──────────────────────────────────────────────────────────────

describe('ModelManager — choose step', () => {
  it('shows the set up heading after loading', async () => {
    renderModelManager()
    expect(await screen.findByRole('heading', { name: /set up your model/i })).toBeInTheDocument()
  })

  it('shows the install recommended option with model name', async () => {
    renderModelManager()
    expect(
      await screen.findByRole('button', { name: /install qwen3 4b/i }),
    ).toBeInTheDocument()
  })

  it('shows the Browse Ollama models option', async () => {
    renderModelManager()
    expect(
      await screen.findByRole('button', { name: /browse ollama models/i }),
    ).toBeInTheDocument()
  })

  it('shows the Use a GGUF file option', async () => {
    renderModelManager()
    expect(
      await screen.findByRole('button', { name: /use a gguf file/i }),
    ).toBeInTheDocument()
  })

  it('offers no text-only demo option (issue #473)', async () => {
    renderModelManager()
    await screen.findByRole('heading', { name: /set up your model/i })
    expect(screen.queryByRole('button', { name: /try text-only demo/i })).not.toBeInTheDocument()
  })

  it('does not start any download on page load', async () => {
    renderModelManager()
    await screen.findByRole('heading', { name: /set up your model/i })
    expect(mockApi.startSetupInstall).not.toHaveBeenCalled()
  })
})

// ── A model that came with the install ───────────────────────────────────────

describe('ModelManager — the model came with the app', () => {
  const included = { bundledModelId: REGISTRY_ENTRY.id }
  const demo = {
    ...included,
    edition: 'demo' as const,
    demo: { model_id: REGISTRY_ENTRY.id, model_bundled: true, scenario_ids: [], pack_ids: [] },
  }

  it.each([['full app', included], ['demo', demo]])(
    'starts on it at once when Home asked for that (%s)',
    async (_name, edition) => {
      renderModelManager({ state: GET_INCLUDED_MODEL_READY, edition })
      expect(await screen.findByRole('heading', { name: /setting up your ai/i })).toBeInTheDocument()
      expect(mockApi.startSetupInstall).toHaveBeenCalledTimes(1)
      expect(mockApi.startSetupInstall).toHaveBeenCalledWith(REGISTRY_ENTRY.id)
    },
  )

  it('never starts a download that way', async () => {
    renderModelManager({ state: GET_INCLUDED_MODEL_READY })
    expect(await screen.findByRole('button', { name: /install qwen3 4b/i })).toBeInTheDocument()
    expect(mockApi.startSetupInstall).not.toHaveBeenCalled()
  })

  it('starts nothing once the player has gone back', async () => {
    let answer: (v: Awaited<ReturnType<typeof api.getModels>>) => void = () => {}
    mockApi.getModels.mockReturnValue(new Promise((resolve) => { answer = resolve }))
    const { unmount } = renderModelManager({ state: GET_INCLUDED_MODEL_READY, edition: included })
    unmount()
    await act(async () => { answer({ ok: true, data: makeModelsResponse() }) })
    expect(mockApi.startSetupInstall).not.toHaveBeenCalled()
  })

  it('starts it once on a page that is mounted twice', async () => {
    render(
      <StrictMode>
        <EditionContext.Provider value={{ ...FULL, ...included }}>
          <MemoryRouter
            initialEntries={[{ pathname: '/model-manager', state: GET_INCLUDED_MODEL_READY }]}
            future={{ v7_startTransition: true, v7_relativeSplatPath: true }}
          >
            <ModelManager />
          </MemoryRouter>
        </EditionContext.Provider>
      </StrictMode>,
    )
    expect(await screen.findByRole('heading', { name: /setting up your ai/i })).toBeInTheDocument()
    expect(mockApi.startSetupInstall).toHaveBeenCalledTimes(1)
  })

  it('offers it as what it is among the choices, with nothing to confirm', async () => {
    renderModelManager({ edition: included })
    expect(await screen.findByRole('heading', { name: /use the model that came with the app/i })).toBeInTheDocument()
    expect(screen.getByText(/nothing is downloaded/i)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /install qwen3 4b/i })).not.toBeInTheDocument()
    // The other ways in are still there.
    expect(screen.getByRole('button', { name: /browse ollama models/i })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /get it ready/i }))
    expect(await screen.findByRole('heading', { name: /setting up your ai/i })).toBeInTheDocument()
    expect(mockApi.startSetupInstall).toHaveBeenCalledWith(REGISTRY_ENTRY.id)
  })

  describe('once it is installed', () => {
    const path = '/opt/app/bundled-model/qwen3-4b.gguf'
    const installed: ModelsResponse['installed'] = [{
      id: 1, registry_id: REGISTRY_ENTRY.id, filename: 'qwen3-4b.gguf', file_path: path, size_bytes: 1,
      install_status: 'ready', progress_bytes: 1, error_message: null, verified_sha256: null,
      installed_at: '2026-01-01T00:00:00Z',
    }]
    /** On the disk; `ready` is the engine's word on which model a conversation gets now. */
    const withActive = (model_id: string | null, ready: string | null) =>
      mockApi.getModels.mockResolvedValue({ ok: true, data: makeModelsResponse({
        installed, active: { runtime_id: 'llama_cpp', model_id }, ready_model_id: ready,
      }) })

    it.each([['full app', included], ['demo', demo]])('says so and offers no second install (%s)', async (_name, edition) => {
      withActive(path, REGISTRY_ENTRY.id)
      renderModelManager({ edition })
      expect(await screen.findByTestId('recommended-model-in-use')).toHaveTextContent(/installed and ready/i)
      expect(screen.queryByRole('button', { name: /get it ready|install qwen3/i })).not.toBeInTheDocument()
      expect(screen.getAllByRole('button', { name: /back to home/i })).toHaveLength(1)
    })

    it('lets the full app switch back to it from another model', async () => {
      withActive('/home/me/other.gguf', null)
      renderModelManager({ edition: included })
      fireEvent.click(await screen.findByRole('button', { name: /get it ready/i }))
      await waitFor(() => expect(mockApi.startSetupInstall).toHaveBeenCalledWith(REGISTRY_ENTRY.id))
    })

    // The file is there and the engine could not run it, on the first launch
    // or since. The page the brief sends the player to said "Installed and
    // ready", with no button, while no conversation could be started.
    it.each([
      ['demo, first launch failed', demo, null],
      ['demo, engine down', demo, path],
      ['full app, engine down', included, path],
    ])('offers it again when it cannot answer (%s)', async (_name, edition, active) => {
      withActive(active, null)
      renderModelManager({ edition })
      fireEvent.click(await screen.findByRole('button', { name: /get it ready/i }))
      expect(screen.queryByTestId('recommended-model-in-use')).not.toBeInTheDocument()
      await waitFor(() => expect(mockApi.startSetupInstall).toHaveBeenCalledWith(REGISTRY_ENTRY.id))
    })
  })

  describe('the press that led here', () => {
    // Where the app is, and the way to somewhere else: its history lives as long as the app does.
    const at: { path: string; navigate: NavigateFunction } = { path: '', navigate: () => {} }
    function Track() {
      at.path = useLocation().pathname
      at.navigate = useNavigate()
      return null
    }
    function app(edition: Partial<EditionState>) {
      render(
        <EditionContext.Provider value={{ ...FULL, ...edition }}>
          <MemoryRouter initialEntries={['/']} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
            <Track />
            <Routes>
              <Route path="/" element={<div data-testid="home-page" />} />
              <Route path="/model-manager" element={<ModelManager />} />
              <Route path="/setup/:id" element={<div data-testid="brief" />} />
            </Routes>
          </MemoryRouter>
        </EditionContext.Provider>,
      )
    }
    const go = (to: string, options?: { state: object }) => act(async () => { at.navigate(to, options) })
    const back = () => act(async () => { at.navigate(-1) })

    it('is used once: Back through the page does not set up again', async () => {
      mockApi.getSetupInstallStatus.mockResolvedValue({ ok: true, data: { ...RUNNING_JOB, status: 'complete' } })
      app(included)
      await go('/model-manager', { state: GET_INCLUDED_MODEL_READY })
      await waitFor(() => expect(at.path).toBe('/'))
      expect(mockApi.startSetupInstall).toHaveBeenCalledTimes(1)
      // On to a conversation, back Home, and Back once more.
      await go('/setup/x')
      await back()
      await back()
      expect(at.path).toBe('/model-manager')
      expect(await screen.findByRole('heading', { name: /set up your model/i })).toBeInTheDocument()
      expect(mockApi.startSetupInstall).toHaveBeenCalledTimes(1)
    })

    it('does not start again what the player cancelled', async () => {
      app(demo)
      await go('/model-manager', { state: GET_INCLUDED_MODEL_READY })
      fireEvent.click(await screen.findByRole('button', { name: /cancel and go home/i }))
      await waitFor(() => expect(at.path).toBe('/'))
      await back()
      expect(await screen.findByRole('button', { name: /get it ready/i })).toBeInTheDocument()
      expect(mockApi.startSetupInstall).toHaveBeenCalledTimes(1)
    })
  })

  it('does not tell a demo player that the model downloads', async () => {
    renderModelManager({ edition: demo })
    expect(await screen.findByText(/it came with the demo/i)).toBeInTheDocument()
    expect(screen.queryByText(/downloads once/i)).not.toBeInTheDocument()
  })
})

// ── A setup tried again ──────────────────────────────────────────────────────

describe('ModelManager — trying a failed setup again', () => {
  const FAILED = {
    ...RUNNING_JOB, status: 'failed' as const,
    error_message: 'All connection attempts failed', error_code: 'NETWORK' as const,
  }

  // The first answer about the new job comes a moment after its id. Until then
  // the page still had the old job's, and put its failure up again, for good:
  // over a setup that was running, and that never brought the player home.
  it('shows the new one, and goes Home when that is done', async () => {
    let second: 'running' | 'complete' = 'running'
    let started = 0
    mockApi.startSetupInstall.mockImplementation(async () => ({ ok: true, data: { ...RUNNING_JOB, id: ++started } }))
    mockApi.getSetupInstallStatus.mockImplementation(async (id: number) => {
      await new Promise((r) => setTimeout(r, 20))
      return { ok: true, data: id === 1 ? { ...FAILED, id } : { ...RUNNING_JOB, id, status: second } }
    })
    renderModelManager({ state: GET_INCLUDED_MODEL_READY, edition: { bundledModelId: REGISTRY_ENTRY.id } })
    fireEvent.click(await screen.findByRole('button', { name: /confirm & install/i }))
    await waitFor(() => expect(mockApi.getSetupInstallStatus).toHaveBeenLastCalledWith(2))
    await act(async () => { await new Promise((r) => setTimeout(r, 100)) })
    expect(screen.getByRole('heading', { name: /setting up your ai/i })).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()

    second = 'complete'
    expect(await screen.findByTestId('home-page', undefined, { timeout: 3000 })).toBeInTheDocument()
  })
})

// ── Confirm install branch ───────────────────────────────────────────────────

describe('ModelManager — confirm install', () => {
  async function goToConfirm() {
    renderModelManager()
    await screen.findByRole('button', { name: /install qwen3/i })
    fireEvent.click(screen.getByRole('button', { name: /install qwen3/i }))
    await screen.findByRole('heading', { name: /confirm model install/i })
  }

  it('shows the confirm model install heading', async () => {
    await goToConfirm()
    expect(screen.getByRole('heading', { name: /confirm model install/i })).toBeInTheDocument()
  })

  it('shows the model name in the details table', async () => {
    await goToConfirm()
    expect(screen.getByText('Qwen3 4B Instruct Q4_K_M')).toBeInTheDocument()
  })

  it('shows the model size', async () => {
    await goToConfirm()
    expect(screen.getByText(/2\.6 gb/i)).toBeInTheDocument()
  })

  it('shows the license', async () => {
    await goToConfirm()
    expect(screen.getByText(/apache-2\.0/i)).toBeInTheDocument()
  })

  it('shows the SHA-256 checksum (even when PENDING)', async () => {
    await goToConfirm()
    expect(screen.getByText('PENDING')).toBeInTheDocument()
  })

  it('shows the min VRAM requirement', async () => {
    await goToConfirm()
    expect(screen.getByText('4 GB')).toBeInTheDocument()
  })

  it('shows the recommended VRAM', async () => {
    await goToConfirm()
    expect(screen.getByText('6 GB')).toBeInTheDocument()
  })

  it('shows the storage path the engine reports, never a hard-coded one', async () => {
    await goToConfirm()
    expect(
      await screen.findByText(`/srv/convsim/models/llm/${REGISTRY_ENTRY.id}.gguf`),
    ).toBeInTheDocument()
    expect(screen.getByText('Storage path')).toBeInTheDocument()
    expect(screen.queryByText(/~\/\.convsim/)).not.toBeInTheDocument()
  })

  it('does not call installModel until Confirm is clicked', async () => {
    await goToConfirm()
    expect(mockApi.startSetupInstall).not.toHaveBeenCalled()
  })

  it('calls startSetupInstall with the registry ID after confirmation', async () => {
    await goToConfirm()
    fireEvent.click(screen.getByRole('button', { name: /confirm & install/i }))
    await waitFor(() =>
      expect(mockApi.startSetupInstall).toHaveBeenCalledWith('qwen3-4b-instruct-q4_k_m'),
    )
  })

  it('shows the installing step after confirmation succeeds', async () => {
    await goToConfirm()
    fireEvent.click(screen.getByRole('button', { name: /confirm & install/i }))
    await screen.findByRole('heading', { name: /setting up your ai/i })
  })

  it('shows an error alert when startSetupInstall fails', async () => {
    mockApi.startSetupInstall.mockResolvedValue({ ok: false, error: { kind: 'network', message: 'insufficient VRAM' } })
    await goToConfirm()
    fireEvent.click(screen.getByRole('button', { name: /confirm & install/i }))
    await waitFor(() =>
      expect(screen.getByRole('alert')).toHaveTextContent(/connection failed/i),
    )
  })

  it('shows the connection failed error title when an install fails', async () => {
    mockApi.startSetupInstall.mockResolvedValue({ ok: false, error: { kind: 'network', message: 'runtime unavailable' } })
    await goToConfirm()
    fireEvent.click(screen.getByRole('button', { name: /confirm & install/i }))
    await waitFor(() =>
      expect(screen.getByRole('alert')).toHaveTextContent(/connection failed/i),
    )
  })

  it('returns to choose step when Cancel is clicked', async () => {
    await goToConfirm()
    fireEvent.click(screen.getByRole('button', { name: /cancel/i }))
    await screen.findByRole('heading', { name: /set up your model/i })
  })
})

// ── Installing step ──────────────────────────────────────────────────────────

describe('ModelManager — installing step', () => {
  it('shows the installing model heading', async () => {
    renderModelManager()
    await screen.findByRole('button', { name: /install qwen3/i })
    fireEvent.click(screen.getByRole('button', { name: /install qwen3/i }))
    await screen.findByRole('button', { name: /confirm & install/i })
    fireEvent.click(screen.getByRole('button', { name: /confirm & install/i }))
    await screen.findByRole('heading', { name: /setting up your ai/i })
    expect(screen.getByRole('heading', { name: /setting up your ai/i })).toBeInTheDocument()
  })
})

// ── Installing step: download progress polling ───────────────────────────────

describe('ModelManager — download progress', () => {
  async function goToInstalling() {
    renderModelManager()
    await screen.findByRole('button', { name: /install qwen3/i })
    fireEvent.click(screen.getByRole('button', { name: /install qwen3/i }))
    await screen.findByRole('button', { name: /confirm & install/i })
    fireEvent.click(screen.getByRole('button', { name: /confirm & install/i }))
    await screen.findByRole('heading', { name: /setting up your ai/i })
  }

  it('polls install status and renders a progress bar with percentage', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      await goToInstalling()
      mockApi.getSetupInstallStatus.mockResolvedValue({ ok: true, data: {
        id: 1,
        status: 'running' as const,
        registry_id: 'qwen3-4b-instruct-q4_k_m',
        stages: [
          { id: 'engine', label: 'Getting the AI engine', state: 'skipped', bytes_downloaded: null, bytes_total: null, error: null },
          { id: 'model', label: 'Downloading Qwen3 4B Instruct Q4_K_M', state: 'running', bytes_downloaded: 500_000_000, bytes_total: 1_000_000_000, error: null },
          { id: 'verify', label: 'Verifying (SHA-256)', state: 'pending', bytes_downloaded: null, bytes_total: null, error: null },
          { id: 'warmup', label: 'First launch of the model', state: 'pending', bytes_downloaded: null, bytes_total: null, error: null },
          { id: 'packs', label: 'Preparing scenarios', state: 'pending', bytes_downloaded: null, bytes_total: null, error: null },
        ],
        error_message: null,
        created_at: '2026-01-01T00:00:00Z',
        updated_at: '2026-01-01T00:00:00Z',
      } })

      await vi.advanceTimersByTimeAsync(2000)

      expect(mockApi.getSetupInstallStatus).toHaveBeenCalledWith(1)
      const bar = screen.getByRole('progressbar')
      expect(bar.getAttribute('aria-valuenow')).toBe('50')
    } finally {
      vi.useRealTimers()
    }
  })

  it('navigates Home when the download reaches ready', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      await goToInstalling()
      mockApi.getSetupInstallStatus.mockResolvedValue({ ok: true, data: {
        id: 1,
        status: 'complete' as const,
        registry_id: 'qwen3-4b-instruct-q4_k_m',
        stages: [
          { id: 'engine', label: 'Getting the AI engine', state: 'complete', bytes_downloaded: null, bytes_total: null, error: null },
          { id: 'model', label: 'Downloading Qwen3 4B Instruct Q4_K_M', state: 'complete', bytes_downloaded: null, bytes_total: null, error: null },
          { id: 'verify', label: 'Verifying (SHA-256)', state: 'complete', bytes_downloaded: null, bytes_total: null, error: null },
          { id: 'warmup', label: 'First launch of the model', state: 'complete', bytes_downloaded: null, bytes_total: null, error: null },
          { id: 'packs', label: 'Preparing scenarios', state: 'complete', bytes_downloaded: null, bytes_total: null, error: null },
        ],
        error_message: null,
        created_at: '2026-01-01T00:00:00Z',
        updated_at: '2026-01-01T00:00:00Z',
      } })

      await vi.advanceTimersByTimeAsync(2000)

      await waitFor(() => expect(screen.getByTestId('home-page')).toBeInTheDocument())
    } finally {
      vi.useRealTimers()
    }
  })

  it('surfaces the error and returns to confirm on checksum mismatch', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      await goToInstalling()
      mockApi.getSetupInstallStatus.mockResolvedValue({ ok: true, data: {
        id: 1,
        status: 'failed' as const,
        registry_id: 'qwen3-4b-instruct-q4_k_m',
        stages: [
          { id: 'engine', label: 'Getting the AI engine', state: 'skipped', bytes_downloaded: null, bytes_total: null, error: null },
          { id: 'model', label: 'Downloading Qwen3 4B Instruct Q4_K_M', state: 'complete', bytes_downloaded: null, bytes_total: null, error: null },
          { id: 'verify', label: 'Verifying (SHA-256)', state: 'failed', bytes_downloaded: null, bytes_total: null, error: 'SHA-256 checksum mismatch after two attempts.' },
          { id: 'warmup', label: 'First launch of the model', state: 'pending', bytes_downloaded: null, bytes_total: null, error: null },
          { id: 'packs', label: 'Preparing scenarios', state: 'pending', bytes_downloaded: null, bytes_total: null, error: null },
        ],
        error_message: 'SHA-256 checksum mismatch after two attempts.',
        created_at: '2026-01-01T00:00:00Z',
        updated_at: '2026-01-01T00:00:00Z',
      } })

      await vi.advanceTimersByTimeAsync(2000)

      await screen.findByRole('heading', { name: /confirm model install/i })
      expect(screen.getByText(/checksum mismatch/i)).toBeInTheDocument()
    } finally {
      vi.useRealTimers()
    }
  })

  it('keeps polling through transient status errors', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      await goToInstalling()
      mockApi.getSetupInstallStatus.mockResolvedValueOnce({ ok: false, error: { kind: 'network', message: 'network blip' } })

      await vi.advanceTimersByTimeAsync(2000)
      // Still on the installing screen; the poll swallowed the error.
      expect(screen.getByRole('heading', { name: /setting up your ai/i })).toBeInTheDocument()

      await vi.advanceTimersByTimeAsync(2000)
      expect(mockApi.getSetupInstallStatus.mock.calls.length).toBeGreaterThanOrEqual(2)
    } finally {
      vi.useRealTimers()
    }
  })

  it('cancels the install when Cancel and go home is clicked', async () => {
    await goToInstalling()
    fireEvent.click(screen.getByRole('button', { name: /cancel and go home/i }))
    await waitFor(() => expect(mockApi.cancelSetupInstall).toHaveBeenCalledWith(1))
    await waitFor(() => expect(screen.getByTestId('home-page')).toBeInTheDocument())
  })
})

// ── Ollama branch ─────────────────────────────────────────────────────────────

describe('ModelManager — Ollama branch', () => {
  async function goToOllama() {
    renderModelManager()
    await screen.findByRole('button', { name: /browse ollama models/i })
    fireEvent.click(screen.getByRole('button', { name: /browse ollama models/i }))
    await screen.findByRole('heading', { name: /use ollama model/i })
  }

  it('shows the use ollama model heading', async () => {
    await goToOllama()
    expect(screen.getByRole('heading', { name: /use ollama model/i })).toBeInTheDocument()
  })

  it('lists all detected Ollama model names', async () => {
    await goToOllama()
    expect(screen.getByText('llama3:latest')).toBeInTheDocument()
    expect(screen.getByText('phi3:mini')).toBeInTheDocument()
  })

  it('shows a "Use this model" button for each Ollama model', async () => {
    await goToOllama()
    const buttons = screen.getAllByRole('button', { name: /use this model/i })
    expect(buttons).toHaveLength(2)
  })

  it('calls useModel with ollama runtime when a model is selected', async () => {
    await goToOllama()
    const [firstButton] = screen.getAllByRole('button', { name: /use this model/i })
    fireEvent.click(firstButton)
    await waitFor(() =>
      expect(mockApi.useModel).toHaveBeenCalledWith({
        runtime_id: 'ollama',
        model_id: 'llama3:latest',
      }),
    )
  })

  it('shows the benchmark step after selecting an Ollama model', async () => {
    await goToOllama()
    const [firstButton] = screen.getAllByRole('button', { name: /use this model/i })
    fireEvent.click(firstButton)
    await screen.findByRole('heading', { name: /model benchmark/i })
    expect(screen.getByRole('heading', { name: /model benchmark/i })).toBeInTheDocument()
  })

  it('shows an alert when useModel fails', async () => {
    mockApi.useModel.mockResolvedValue({ ok: false, error: { kind: 'network', message: 'Ollama not running' } })
    await goToOllama()
    const [firstButton] = screen.getAllByRole('button', { name: /use this model/i })
    fireEvent.click(firstButton)
    await waitFor(() =>
      expect(screen.getByRole('alert')).toHaveTextContent(/connection failed/i),
    )
  })

  it('shows "No Ollama models detected" when the list is empty', async () => {
    mockApi.getModels.mockResolvedValue({ ok: true, data: makeModelsResponse({ ollama_models: [] }) })
    renderModelManager()
    await screen.findByRole('button', { name: /browse ollama models/i })
    fireEvent.click(screen.getByRole('button', { name: /browse ollama models/i }))
    await screen.findByText(/no ollama models detected/i)
    expect(screen.getByText(/no ollama models detected/i)).toBeInTheDocument()
  })

  it('back button returns to choose step', async () => {
    await goToOllama()
    fireEvent.click(screen.getByRole('button', { name: /back/i }))
    await screen.findByRole('heading', { name: /set up your model/i })
  })
})

// ── GGUF branch ───────────────────────────────────────────────────────────────

const winForGguf = window as unknown as { __TAURI__?: unknown }

describe('ModelManager — GGUF branch', () => {
  afterEach(() => {
    delete winForGguf.__TAURI__
  })

  async function goToGguf() {
    renderModelManager()
    await screen.findByRole('button', { name: /use a gguf file/i })
    fireEvent.click(screen.getByRole('button', { name: /use a gguf file/i }))
    await screen.findByRole('heading', { name: /use a gguf file/i })
  }

  it('shows the file path input', async () => {
    await goToGguf()
    expect(screen.getByRole('textbox', { name: /file path/i })).toBeInTheDocument()
  })

  it('shows a Browse button in the Tauri desktop shell', async () => {
    winForGguf.__TAURI__ = { core: { invoke: vi.fn().mockResolvedValue(null) } }
    await goToGguf()
    expect(screen.getByRole('button', { name: /browse for file/i })).toBeInTheDocument()
  })

  it('fills the path input when the native dialog returns a path', async () => {
    const invoke = vi.fn().mockResolvedValue('/home/user/models/my-model.gguf')
    winForGguf.__TAURI__ = { core: { invoke } }
    await goToGguf()
    fireEvent.click(screen.getByRole('button', { name: /browse for file/i }))
    await waitFor(() =>
      expect(screen.getByRole('textbox', { name: /file path/i })).toHaveValue(
        '/home/user/models/my-model.gguf',
      ),
    )
  })

  it('does not show a Browse button outside the Tauri desktop shell', async () => {
    await goToGguf()
    expect(screen.queryByRole('button', { name: /browse for file/i })).not.toBeInTheDocument()
  })

  it('shows the Use this file button', async () => {
    await goToGguf()
    expect(screen.getByRole('button', { name: /use this file/i })).toBeInTheDocument()
  })

  it('shows a license responsibility notice', async () => {
    await goToGguf()
    expect(screen.getByRole('note', { name: /license responsibility notice/i })).toBeInTheDocument()
  })

  it('states user is responsible for license and hardware fit', async () => {
    await goToGguf()
    expect(screen.getByText(/responsible for this model.*license/i)).toBeInTheDocument()
  })

  it('states the app does not claim the model is official or redistributable', async () => {
    await goToGguf()
    expect(screen.getByText(/does not claim/i)).toBeInTheDocument()
  })

  it('states the file will not be copied', async () => {
    await goToGguf()
    expect(screen.getByText(/file will not be copied/i)).toBeInTheDocument()
  })

  it('shows a validation error when path is empty', async () => {
    await goToGguf()
    fireEvent.click(screen.getByRole('button', { name: /use this file/i }))
    await waitFor(() =>
      expect(screen.getByRole('alert')).toHaveTextContent(/please enter a file path/i),
    )
  })

  it('shows a validation error when path lacks .gguf extension', async () => {
    await goToGguf()
    fireEvent.change(screen.getByRole('textbox', { name: /file path/i }), {
      target: { value: '/home/user/model.bin' },
    })
    fireEvent.click(screen.getByRole('button', { name: /use this file/i }))
    await waitFor(() =>
      expect(screen.getByRole('alert')).toHaveTextContent(/\.gguf extension/i),
    )
  })

  it('registers the GGUF and has the engine load it', async () => {
    await goToGguf()
    fireEvent.change(screen.getByRole('textbox', { name: /file path/i }), {
      target: { value: '/home/user/models/my-model.gguf' },
    })
    fireEvent.click(screen.getByRole('button', { name: /use this file/i }))
    await waitFor(() =>
      expect(mockApi.registerGguf).toHaveBeenCalledWith({
        path: '/home/user/models/my-model.gguf',
      }),
    )
    // Selecting it loads it, also in place of a model the engine has. The
    // engine's own start call answers 409 then, and the benchmark went on to
    // measure the model from before.
    await waitFor(() =>
      expect(mockApi.useModel).toHaveBeenCalledWith({
        runtime_id: 'llama_cpp',
        model_id: '/home/user/models/my-model.gguf',
      }),
    )
    expect(mockApi.startSidecar).not.toHaveBeenCalled()
  })

  it('surfaces a file the engine cannot run on the GGUF step instead of racing into the benchmark', async () => {
    mockApi.useModel.mockResolvedValue({ ok: false, error: { kind: 'http-error', message: 'The AI engine couldn\'t start with this model.', status: 503 } })
    await goToGguf()
    fireEvent.change(screen.getByRole('textbox', { name: /file path/i }), {
      target: { value: '/home/user/models/my-model.gguf' },
    })
    fireEvent.click(screen.getByRole('button', { name: /use this file/i }))
    await waitFor(() => expect(screen.getByRole('alert')).toBeInTheDocument())
    expect(screen.queryByRole('heading', { name: /model benchmark/i })).not.toBeInTheDocument()
  })

  it('shows the benchmark step after a valid GGUF path is submitted', async () => {
    await goToGguf()
    fireEvent.change(screen.getByRole('textbox', { name: /file path/i }), {
      target: { value: '/home/user/models/my-model.gguf' },
    })
    fireEvent.click(screen.getByRole('button', { name: /use this file/i }))
    await screen.findByRole('heading', { name: /model benchmark/i })
    expect(screen.getByRole('heading', { name: /model benchmark/i })).toBeInTheDocument()
  })

  it('shows an error when registerGguf fails for the GGUF path', async () => {
    mockApi.registerGguf.mockResolvedValue({ ok: false, error: { kind: 'network', message: 'GGUF_FILE_NOT_FOUND: file not found' } })
    await goToGguf()
    fireEvent.change(screen.getByRole('textbox', { name: /file path/i }), {
      target: { value: '/home/user/models/missing.gguf' },
    })
    fireEvent.click(screen.getByRole('button', { name: /use this file/i }))
    await waitFor(() =>
      expect(screen.getByRole('alert')).toHaveTextContent(/connection failed/i),
    )
  })

  it('back button returns to choose step', async () => {
    await goToGguf()
    fireEvent.click(screen.getByRole('button', { name: /back/i }))
    await screen.findByRole('heading', { name: /set up your model/i })
  })
})

// ── Benchmark step ────────────────────────────────────────────────────────────

describe('ModelManager — benchmark step', () => {
  async function goToBenchmarkViaOllama() {
    renderModelManager()
    await screen.findByRole('button', { name: /browse ollama models/i })
    fireEvent.click(screen.getByRole('button', { name: /browse ollama models/i }))
    await screen.findByRole('heading', { name: /use ollama model/i })
    const [firstButton] = screen.getAllByRole('button', { name: /use this model/i })
    fireEvent.click(firstButton)
    await screen.findByRole('heading', { name: /model benchmark/i })
  }

  it('shows the model benchmark heading after Ollama model selection', async () => {
    await goToBenchmarkViaOllama()
    expect(screen.getByRole('heading', { name: /model benchmark/i })).toBeInTheDocument()
  })

  it('automatically runs the benchmark on entering the step', async () => {
    await goToBenchmarkViaOllama()
    await waitFor(() => expect(mockApi.benchmarkModel).toHaveBeenCalledWith({}))
  })

  it('shows tokens per second after benchmark completes', async () => {
    await goToBenchmarkViaOllama()
    await waitFor(() => expect(screen.getByText(/12\.5 tokens\/sec/i)).toBeInTheDocument())
  })

  it('shows context window size after benchmark completes', async () => {
    await goToBenchmarkViaOllama()
    await waitFor(() => expect(screen.getByText(/4,096/)).toBeInTheDocument())
  })

  it('shows continue to home button', async () => {
    await goToBenchmarkViaOllama()
    const btn = await screen.findByRole('button', { name: /continue to home/i })
    expect(btn).toBeInTheDocument()
  })

  it('navigates to home when continue button is clicked', async () => {
    await goToBenchmarkViaOllama()
    const btn = await screen.findByRole('button', { name: /continue to home/i })
    fireEvent.click(btn)
    await waitFor(() => expect(screen.getByTestId('home-page')).toBeInTheDocument())
  })

  it('shows benchmark warnings when returned by the API', async () => {
    mockApi.benchmarkModel.mockResolvedValue({ ok: true, data: {
      model_id: 'llama3:latest',
      runtime_id: 'ollama',
      tokens_per_sec: 0.8,
      context_length: null,
      warnings: ['Very slow generation (0.8 tok/s). The model may be running on CPU only.'],
      output_tokens: 5,
      benchmarked_at: '2026-01-01T00:00:00.000Z',
    } satisfies BenchmarkResponse })
    await goToBenchmarkViaOllama()
    const alertEl = await screen.findByRole('alert', { name: /benchmark warnings/i })
    expect(alertEl).toBeInTheDocument()
    expect(alertEl).toHaveTextContent(/very slow/i)
  })

  it('shows error message when benchmark fails but still allows continuing', async () => {
    mockApi.benchmarkModel.mockResolvedValue({ ok: false, error: { kind: 'network', message: 'runtime unavailable' } })
    await goToBenchmarkViaOllama()
    await waitFor(() =>
      expect(screen.getByRole('alert')).toHaveTextContent(/benchmark failed/i),
    )
    expect(screen.getByRole('button', { name: /continue to home/i })).toBeInTheDocument()
  })

  it('allows navigating home even after benchmark failure', async () => {
    mockApi.benchmarkModel.mockResolvedValue({ ok: false, error: { kind: 'network', message: 'runtime unavailable' } })
    await goToBenchmarkViaOllama()
    const btn = await screen.findByRole('button', { name: /continue to home/i })
    fireEvent.click(btn)
    await waitFor(() => expect(screen.getByTestId('home-page')).toBeInTheDocument())
  })
})

// ── Choose step — last benchmark display ─────────────────────────────────────

describe('ModelManager — last benchmark in choose step', () => {
  it('shows last benchmark speed when available', async () => {
    mockApi.getModels.mockResolvedValue({ ok: true, data: makeModelsResponse({
      last_benchmark: {
        model_id: 'llama3:latest',
        runtime_id: 'ollama',
        tokens_per_sec: 18.3,
        context_length: 8192,
        warnings: [],
        output_tokens: 5,
        benchmarked_at: '2026-01-01T00:00:00.000Z',
      },
    }) })
    renderModelManager()
    expect(await screen.findByLabelText(/last benchmark result/i)).toBeInTheDocument()
    expect(screen.getByText(/18\.3 tok\/s/i)).toBeInTheDocument()
  })

  it('shows warning count when last benchmark has warnings', async () => {
    mockApi.getModels.mockResolvedValue({ ok: true, data: makeModelsResponse({
      last_benchmark: {
        model_id: 'llama3:latest',
        runtime_id: 'ollama',
        tokens_per_sec: 1.2,
        context_length: null,
        warnings: ['Slow generation (1.2 tok/s).'],
        output_tokens: 2,
        benchmarked_at: '2026-01-01T00:00:00.000Z',
      },
    }) })
    renderModelManager()
    await screen.findByRole('heading', { name: /set up your model/i })
    expect(screen.getByText(/1 warning/i)).toBeInTheDocument()
  })

  it('does not show the last benchmark section when last_benchmark is null', async () => {
    renderModelManager()
    await screen.findByRole('heading', { name: /set up your model/i })
    expect(screen.queryByLabelText(/last benchmark result/i)).not.toBeInTheDocument()
  })
})

// ── Error state ───────────────────────────────────────────────────────────────

describe('ModelManager — load error state', () => {
  it('shows an error alert when getModels fails', async () => {
    mockApi.getModels.mockResolvedValue({ ok: false, error: { kind: 'network', message: 'network error' } })
    renderModelManager()
    await waitFor(() => expect(screen.getByRole('alert')).toBeInTheDocument())
  })

  it('shows the connection failed title when getModels fails', async () => {
    mockApi.getModels.mockResolvedValue({ ok: false, error: { kind: 'network', message: 'connection refused' } })
    renderModelManager()
    await waitFor(() =>
      expect(screen.getByRole('alert')).toHaveTextContent(/connection failed/i),
    )
  })

  it('shows the connection failed error view when the runtime is unavailable', async () => {
    mockApi.getModels.mockResolvedValue({ ok: false, error: { kind: 'network', message: 'runtime unavailable' } })
    renderModelManager()
    await waitFor(() =>
      expect(screen.getByRole('alert')).toHaveTextContent(/connection failed/i),
    )
  })
})
