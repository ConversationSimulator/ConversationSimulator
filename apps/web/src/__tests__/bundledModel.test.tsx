// SPDX-License-Identifier: Apache-2.0
//
// A store build of the demo can ship its AI model in the install. The engine
// says so in health (`demo.model_bundled`); nothing may then talk about
// downloading it, and a build without it keeps every download word.
import { describe, expect, it, vi, beforeEach, afterEach } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { EditionContext, type EditionState } from '../edition'
import DemoUpsellCard from '../components/DemoUpsellCard'
import { WelcomeStep } from '../setup/steps/WelcomeStep'
import { ConfirmInstallStep } from '../setup/steps/ConfirmInstallStep'
import type { UseSetupFlowReturn } from '../setup/useSetupFlow'

const MODEL = {
  id: 'qwen3-4b-instruct-2507-q4_k_m', name: 'Qwen3 4B Instruct 2507', license_spdx: 'Apache-2.0',
  license_url: null, size_gb: 2.5, sha256: 'a'.repeat(64), min_vram_gb: 4, recommended_vram_gb: 6,
  source_type: 'registry',
}

const flow = {
  recommendedModel: MODEL, selectedModel: MODEL, actionLoading: false, actionError: null,
  stepHeadingRef: { current: null }, setStep: vi.fn(),
} as unknown as UseSetupFlowReturn

function state(edition: 'demo' | 'full', bundled: boolean, bundledId = MODEL.id): EditionState {
  return {
    edition,
    demo: edition === 'demo' ? { model_id: MODEL.id, model_bundled: bundled, scenario_ids: [], pack_ids: [] } : null,
    featuredScenarioIds: null,
    bundledModelId: bundled ? bundledId : null,
    source: 'server',
  }
}

function show(node: React.ReactNode, edition: EditionState) {
  return render(
    <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <EditionContext.Provider value={edition}>{node}</EditionContext.Provider>
    </MemoryRouter>,
  )
}

beforeEach(() => {
  vi.stubGlobal('fetch', vi.fn(() => new Promise(() => {})))
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('the demo with its model in the install', () => {
  it('says on the Welcome screen that the model is included', () => {
    show(<WelcomeStep flow={flow} />, state('demo', true))
    expect(screen.getByText(/2\.5 GB, Apache-2\.0\) is included/)).toBeInTheDocument()
    expect(screen.queryByText(/downloads the demo's ai model/i)).not.toBeInTheDocument()
  })

  it('shows no download and no save path on the confirm screen', () => {
    show(<ConfirmInstallStep flow={flow} mode="wizard" />, state('demo', true))
    expect(screen.getByText(/nothing is downloaded/i)).toBeInTheDocument()
    expect(screen.queryByText(/before starting the download/i)).not.toBeInTheDocument()
    expect(screen.queryByText(`${MODEL.id}.gguf`)).not.toBeInTheDocument()
  })

  it('does not promise that a downloaded model carries over', () => {
    show(<DemoUpsellCard />, state('demo', true))
    expect(screen.getByText(/your sessions and logbook stay/i)).toBeInTheDocument()
    expect(screen.queryByText(/downloaded model/i)).not.toBeInTheDocument()
  })
})

describe('the full app with its model in the install', () => {
  it('says on the Welcome screen that the model is included', () => {
    show(<WelcomeStep flow={flow} />, state('full', true))
    expect(screen.getByText(/^The AI model \(2\.5 GB, Apache-2\.0\) is included/)).toBeInTheDocument()
  })

  it('shows no download for the included model on the confirm screen', () => {
    show(<ConfirmInstallStep flow={flow} mode="manager" />, state('full', true))
    expect(screen.getByText(/nothing is downloaded/i)).toBeInTheDocument()
  })

  it('still shows the download for another tier the player picks', () => {
    show(<ConfirmInstallStep flow={flow} mode="wizard" />, state('full', true, 'a-different-model'))
    expect(screen.getByText(/before starting the download/i)).toBeInTheDocument()
    expect(screen.getByText(`${MODEL.id}.gguf`)).toBeInTheDocument()
  })
})

describe('without a shipped model', () => {
  it.each([
    ['demo', /downloads the demo's ai model/i],
    ['full', /downloads the ai model/i],
  ] as const)('the %s edition still states the download', (edition, text) => {
    show(<WelcomeStep flow={flow} />, state(edition, false))
    expect(screen.getByText(text)).toBeInTheDocument()
  })

  it('keeps the save path on the confirm screen', () => {
    show(<ConfirmInstallStep flow={flow} mode="wizard" />, state('demo', false))
    expect(screen.getByText(`${MODEL.id}.gguf`)).toBeInTheDocument()
  })
})
