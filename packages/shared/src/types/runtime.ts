export interface RuntimeReadiness {
  llm_ready: boolean;
  llm_model_name: string | null;
  /**
   * The model is there and the engine that runs it is not: it could not start,
   * or it stopped. `last_error` says which. What helps is starting it again
   * (POST /api/runtime/engine/start), not setting up a model. Omitted by older
   * cores.
   */
  engine_failed?: boolean;
  stt_ready: boolean;
  tts_ready: boolean;
  tts_voice_name: string | null;
  network_required: boolean;
  last_error?: string | null;
}

/** Product edition reported by convsim-core (issue #495). */
export type Edition = 'full' | 'demo';

/** What the demo edition exposes; absent (null) in the full app. */
export interface DemoInfo {
  /** Registry id of the single model the demo installs. */
  model_id: string | null;
  /** True when the model shipped in the install, so nothing is downloaded. Omitted by older cores. */
  model_bundled?: boolean;
  /** The curated demo conversations, in display order. */
  scenario_ids: string[];
  /** The packs those conversations come from. */
  pack_ids: string[];
}

export interface HealthResponse {
  status: 'ok' | 'degraded' | 'error';
  runtime: RuntimeReadiness;
  version: string;
  /** Omitted by older cores and the interim TS backend; treat as 'full'. */
  edition?: Edition;
  demo?: DemoInfo | null;
  /** The conversations Home opens on in either edition, in display order. Omitted by older cores. */
  featured_scenario_ids?: string[];
  /** The recommended model's registry id when it came with the install (store builds). Omitted by older cores. */
  bundled_model_id?: string | null;
}
