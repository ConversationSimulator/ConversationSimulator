// SPDX-License-Identifier: Apache-2.0
import { useState, useEffect, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api/client'
import { SETUP_KEYS } from '../privacyPrefs'
import { useSetupInstall } from './useSetupInstall'
import { useIsDemo } from '../edition'
import { useSteamAchievements, SteamAchievement } from '../hooks/useSteamAchievements'
import type {
  ModelsResponse,
  ModelRegistryEntry,
  DetectedOllamaModel,
  InstalledModelInfo,
  BenchmarkResponse,
  PreflightResponse,
  SetupInstallJob,
} from '@convsim/shared'
import type { ApiError } from '../api/errors'

export type SetupFlowStep =
  | 'welcome'
  | 'loading'
  | 'preflight'
  | 'choose'
  | 'confirm-install'
  | 'installing'
  | 'benchmark'
  | 'ollama-select'
  | 'gguf-path'
  | 'load-error'

/** What the player asked for before the 'loading' step looks at the machine. */
export type SetupIntent = 'set-me-up' | 'ollama' | 'gguf'

/** Link state for "get the model that came with the app ready": pressing the link is the choice. */
export const GET_INCLUDED_MODEL_READY = { getIncludedModelReady: true }

/**
 * Check IDs that represent genuine blockers requiring a human decision.
 * Auto-fixable checks (engine, model, packs) are resolved silently by the
 * setup pipeline and must never appear here.
 *
 * @deprecated Prefer checking `check.severity === 'needs-human'` from the API
 * response. This set is kept as a fallback for API responses that predate the
 * severity field.
 */
export const BLOCKING_CHECK_IDS = new Set(['disk-space', 'data-dir-writable'])

export interface UseSetupFlowReturn {
  step: SetupFlowStep
  setStep: (s: SetupFlowStep) => void

  modelsData: ModelsResponse | null
  loadError: ApiError | null
  selectedModel: ModelRegistryEntry | null
  setSelectedModel: (m: ModelRegistryEntry | null) => void
  ggufPath: string
  setGgufPath: (p: string) => void
  ggufPathError: string | null
  setGgufPathError: (e: string | null) => void
  actionError: ApiError | null
  setActionError: (e: ApiError | null) => void
  actionLoading: boolean
  setActionLoading: (b: boolean) => void
  /** ID of the active setup-install pipeline job (set by handleStartInstall). */
  installId: number | null
  /** Live snapshot of the active setup-install job; null until first poll. */
  setupInstallJob: SetupInstallJob | null
  /** @deprecated Legacy per-model install record; null in the pipeline path. */
  installRecord: InstalledModelInfo | null
  benchmarkRunning: boolean
  benchmarkResult: BenchmarkResponse | null
  benchmarkError: ApiError | null
  preflightResult: PreflightResponse | null

  stepHeadingRef: React.RefObject<HTMLHeadingElement>
  recommendedModel: ModelRegistryEntry | null
  resetAction: () => void
  navigate: ReturnType<typeof useNavigate>

  handleSetMeUp: () => void
  handleAdvancedOllama: () => void
  handleAdvancedGguf: () => void
  handleStartInstall: (registryId: string) => Promise<void>
  handleSelectOllama: (m: DetectedOllamaModel) => Promise<void>
  handleUseGguf: () => Promise<void>
  handleCancelInstall: () => Promise<void>
  handleFinishBenchmark: () => void
  reloadModels: () => Promise<void>
}

// Persist the onboarding outcome server-side BEFORE navigating into a guarded
// route. The write must be awaited: FirstRunGuard mounts on the destination and
// immediately revalidates via GET /setup/status. If that GET is served before
// this POST commits, the server still reports 'never-run' and the guard would
// clear the mirror and bounce the user straight back to the wizard's Welcome —
// right after they finished installing a model. Awaiting the commit closes that
// race; the localStorage mirror still covers the offline case (a failed write
// leaves the guard's fast-path 'ready' intact rather than downgrading it).
async function markFirstRunComplete(): Promise<void> {
  try { localStorage.setItem(SETUP_KEYS.firstRunComplete, 'true') } catch { /* ignore */ }
  try { await api.recordOnboardingOutcome('completed-with-model') } catch { /* best-effort */ }
}

/**
 * The model "Set me up" installs. The registry's starter tier in the full app;
 * in the demo the engine already narrowed the registry to its one curated
 * model, which is whatever it is (issue #495).
 */
export function pickRecommendedModel(models: ModelsResponse, isDemo: boolean): ModelRegistryEntry | null {
  const starter = models.registry.find((m) => m.role === 'starter') ?? null
  if (starter) return starter
  return isDemo ? (models.registry[0] ?? null) : null
}

export function useSetupFlow(
  initialStep: SetupFlowStep,
  initialInstallId?: number,
  /** What the player already chose on the page before, for a flow that opens on 'loading'. */
  initialIntent: SetupIntent | null = null,
): UseSetupFlowReturn {
  const navigate = useNavigate()
  // Demo edition (issue #495): the engine serves exactly one registry model
  // (not necessarily role=starter when CONVSIM_DEMO_MODEL_ID pins another
  // tier), and a finished install lands on the demo Home — there is no library.
  const isDemo = useIsDemo()
  // Read through a ref inside the async effects below: the edition can still
  // flip while 'loading' is in flight (a bundle without a build flag adopting
  // the engine's answer), and re-running that effect would race two
  // model/preflight pipelines against one `intentRef`.
  const isDemoRef = useRef(isDemo)
  isDemoRef.current = isDemo
  const { unlock } = useSteamAchievements()
  const [step, setStep] = useState<SetupFlowStep>(initialStep)
  const [modelsData, setModelsData] = useState<ModelsResponse | null>(null)
  const [loadError, setLoadError] = useState<ApiError | null>(null)

  const [selectedModel, setSelectedModel] = useState<ModelRegistryEntry | null>(null)
  const [ggufPath, setGgufPath] = useState('')
  const [ggufPathError, setGgufPathError] = useState<string | null>(null)

  const [actionError, setActionError] = useState<ApiError | null>(null)
  const [actionLoading, setActionLoading] = useState(false)

  // installId now refers to the setup-install pipeline job ID.
  // Seeded from initialInstallId so resuming mid-install (forwarded via URL
  // by FirstRunGuard) opens straight to the installing step.
  const [installId, setInstallId] = useState<number | null>(initialInstallId ?? null)
  const setupInstallJob = useSetupInstall(installId)
  // installRecord kept for backwards-compat (Ollama/GGUF paths never use it now).
  const [installRecord] = useState<InstalledModelInfo | null>(null)

  const [benchmarkRunning, setBenchmarkRunning] = useState(false)
  const [benchmarkResult, setBenchmarkResult] = useState<BenchmarkResponse | null>(null)
  const [benchmarkError, setBenchmarkError] = useState<ApiError | null>(null)
  const benchmarkStartedRef = useRef(false)

  const [preflightResult, setPreflightResult] = useState<PreflightResponse | null>(null)

  // Tracks what the user chose on the welcome screen so the loading step can
  // route to the right destination without exposing the detail as UI state.
  const intentRef = useRef<SetupIntent | null>(initialIntent)

  const stepHeadingRef = useRef<HTMLHeadingElement>(null)
  const isInitialStep = useRef(true)
  useEffect(() => {
    if (isInitialStep.current) { isInitialStep.current = false; return }
    stepHeadingRef.current?.focus()
  }, [step])

  // Pre-fetch the model registry when on the welcome step so the WelcomeStep
  // can render model size + license before any user action, satisfying the
  // acceptance criterion that these values come from the registry, not
  // hardcoded strings.
  useEffect(() => {
    if (step !== 'welcome') return
    let cancelled = false
    void api.getModels().then((r) => {
      if (!cancelled && r.ok) setModelsData(r.data)
    })
    return () => { cancelled = true }
  }, [step])

  // Fetch models + preflight when entering loading step, then route based on intent
  useEffect(() => {
    if (step !== 'loading') return
    // Set once the player has left the page: an install nobody is looking at
    // must not start then. It also keeps one answer per visit where React
    // mounts a page twice (the dev server), so the choice is used up once.
    let left = false
    void Promise.all([api.getModels(), api.preflight()]).then(async ([modelsResult, preflightRes]) => {
      if (left) return
      if (!modelsResult.ok) {
        setLoadError(modelsResult.error)
        setStep('load-error')
        return
      }
      setModelsData(modelsResult.data)
      if (preflightRes.ok) {
        setPreflightResult(preflightRes.data)
        // Only block on checks that genuinely require human intervention.
        // Auto-fixable failures (engine, model, packs) are handled silently by
        // the setup pipeline and must never route to the preflight step.
        const blockingFails = preflightRes.data.checks.filter(
          (c) =>
            c.status === 'fail' &&
            (c.severity
              ? c.severity === 'needs-human'
              : BLOCKING_CHECK_IDS.has(c.id)), // fallback for older API
        )
        if (blockingFails.length > 0) { setStep('preflight'); return }
      }

      const intent = intentRef.current
      intentRef.current = null

      if (intent === 'set-me-up') {
        const rec = pickRecommendedModel(modelsResult.data, isDemoRef.current)
        if (!rec) { setStep('choose'); return }
        setSelectedModel(rec)
        setActionLoading(true)
        setActionError(null)
        try {
          const resp = await api.startSetupInstall(rec.id)
          if (!resp.ok) {
            setActionError(resp.error)
            setStep('confirm-install')
          } else {
            setInstallId(resp.data.id)
            setStep('installing')
          }
        } catch (err: unknown) {
          setActionError({ kind: 'network', message: err instanceof Error ? err.message : 'Install failed. Please try again.' })
          setStep('confirm-install')
        } finally {
          setActionLoading(false)
        }
        return
      }

      if (intent === 'ollama') {
        setStep('ollama-select')
        return
      }

      if (intent === 'gguf') {
        setStep('gguf-path')
        return
      }

      setStep('choose')
    }).catch((err: unknown) => {
      if (left) return
      setLoadError({ kind: 'network', message: err instanceof Error ? err.message : 'Failed to load model information.' })
      setStep('load-error')
    })
    return () => { left = true }
  }, [step])

  // Resume path: the wizard can open straight on 'installing' with a job id
  // forwarded by FirstRunGuard, in which case nothing above has fetched the
  // registry and no model is selected. Fetch it once and seed the selection
  // from the job's registry_id, so a failure on the resumed job still has a
  // model to Retry (otherwise Retry → confirm-install rendered an empty page;
  // in the demo that was the only exit, issue #495).
  useEffect(() => {
    if (step !== 'installing' || modelsData != null) return
    let cancelled = false
    void api.getModels().then((r) => {
      if (!cancelled && r.ok) setModelsData(r.data)
    })
    return () => { cancelled = true }
  }, [step, modelsData])

  useEffect(() => {
    if (step !== 'installing' || selectedModel != null || modelsData == null) return
    const wanted = setupInstallJob?.registry_id ?? null
    const fromJob = wanted ? modelsData.registry.find((m) => m.id === wanted) ?? null : null
    const model = fromJob ?? pickRecommendedModel(modelsData, isDemoRef.current)
    if (model) setSelectedModel(model)
  }, [step, selectedModel, modelsData, setupInstallJob])

  // React to pipeline job terminal states while on the 'installing' step.
  useEffect(() => {
    if (step !== 'installing' || setupInstallJob == null) return
    const { status } = setupInstallJob
    if (status === 'complete') {
      // The real model is live. Land the player on Home, which opens on
      // conversations to start: one click from their first real one (issue
      // #473: no tutorial gate in between), in either edition.
      void markFirstRunComplete().then(() => {
        navigate('/')
      })
    } else if (status === 'failed' || status === 'cancelled') {
      // Carry the engine's error_code with the message: InstallingStep decides
      // which recovery panel to show from the code, not from the prose.
      setActionError({
        kind: 'http-error',
        message: setupInstallJob.error_message ?? 'Install failed. Please try again.',
        code: setupInstallJob.error_code ?? undefined,
      })
    }
  }, [step, setupInstallJob, navigate])

  // Auto-run benchmark once on entering the 'benchmark' step
  useEffect(() => {
    if (step !== 'benchmark' || benchmarkStartedRef.current) return
    benchmarkStartedRef.current = true
    setBenchmarkRunning(true)
    setBenchmarkResult(null)
    setBenchmarkError(null)
    void api.benchmarkModel({}).then((r) => {
      if (r.ok) {
        setBenchmarkResult(r.data)
        void unlock(SteamAchievement.BENCHMARKED)
      } else setBenchmarkError(r.error)
    }).finally(() => { setBenchmarkRunning(false) })
  }, [step, unlock])

  const recommendedModel = modelsData ? pickRecommendedModel(modelsData, isDemo) : null

  function resetAction() {
    setActionError(null)
    setActionLoading(false)
  }

  async function reloadModels() {
    setStep('loading')
  }

  function handleSetMeUp() {
    intentRef.current = 'set-me-up'
    setStep('loading')
  }

  function handleAdvancedOllama() {
    intentRef.current = 'ollama'
    setStep('loading')
  }

  function handleAdvancedGguf() {
    // Route through 'loading' (like the Ollama path) so preflight runs silently
    // and any genuine blocker surfaces before the user picks a .gguf file.
    setGgufPath('')
    setGgufPathError(null)
    resetAction()
    intentRef.current = 'gguf'
    setStep('loading')
  }

  async function handleStartInstall(registryId: string) {
    setActionLoading(true)
    setActionError(null)
    try {
      const resp = await api.startSetupInstall(registryId)
      if (!resp.ok) {
        setActionError(resp.error)
      } else {
        setInstallId(resp.data.id)
        setStep('installing')
      }
    } catch (err: unknown) {
      setActionError({ kind: 'network', message: err instanceof Error ? err.message : 'Install failed. Please try again.' })
    } finally {
      setActionLoading(false)
    }
  }

  async function handleSelectOllama(m: DetectedOllamaModel) {
    setActionLoading(true)
    setActionError(null)
    const r = await api.useModel({ runtime_id: 'ollama', model_id: m.id })
    if (!r.ok) { setActionError(r.error); setActionLoading(false); return }
    void unlock(SteamAchievement.BYO_MODEL)
    benchmarkStartedRef.current = false
    setStep('benchmark')
    setActionLoading(false)
  }

  async function handleUseGguf() {
    const trimmed = ggufPath.trim()
    if (!trimmed) { setGgufPathError('Please enter a file path.'); return }
    if (!trimmed.toLowerCase().endsWith('.gguf')) { setGgufPathError('The file must have a .gguf extension.'); return }
    setGgufPathError(null)
    setActionLoading(true)
    setActionError(null)
    const reg = await api.registerGguf({ path: trimmed })
    if (!reg.ok) { setActionError(reg.error); setActionLoading(false); return }
    // Selecting it loads it, in place of the model the engine has, and
    // answers once it is loaded: the benchmark never races a half-started
    // engine or measures the model from before, and a file the engine cannot
    // run is said to be one here and not one screen later.
    const used = await api.useModel({ runtime_id: 'llama_cpp', model_id: reg.data.file_path })
    if (!used.ok) {
      setActionError(used.error)
      setActionLoading(false)
      return
    }
    void unlock(SteamAchievement.BYO_MODEL)
    benchmarkStartedRef.current = false
    setStep('benchmark')
    setActionLoading(false)
  }

  async function handleCancelInstall() {
    if (installId != null) {
      try { await api.cancelSetupInstall(installId) } catch { /* best-effort */ }
    }
    await markFirstRunComplete()
    navigate('/')
  }

  // Completing the benchmark (reached via the Ollama and GGUF paths) is a valid
  // way to finish onboarding, so it must persist the server-side outcome — not
  // just the localStorage mirror — otherwise clearing the cache resurrects the
  // wizard for a working install (issue #380).
  async function handleFinishBenchmark() {
    await markFirstRunComplete()
    navigate('/')
  }

  return {
    step, setStep,
    modelsData, loadError,
    selectedModel, setSelectedModel,
    ggufPath, setGgufPath,
    ggufPathError, setGgufPathError,
    actionError, setActionError,
    actionLoading, setActionLoading,
    installId, installRecord, setupInstallJob,
    benchmarkRunning, benchmarkResult, benchmarkError,
    preflightResult,
    stepHeadingRef,
    recommendedModel,
    resetAction,
    navigate,
    handleSetMeUp,
    handleAdvancedOllama,
    handleAdvancedGguf,
    handleStartInstall,
    handleSelectOllama,
    handleUseGguf,
    handleCancelInstall,
    handleFinishBenchmark,
    reloadModels,
  }
}
