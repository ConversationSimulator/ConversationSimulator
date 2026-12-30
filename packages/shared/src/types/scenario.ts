import type { LogicView } from './logic.js';

export type ScenarioDifficulty = 'warm' | 'standard' | 'hard' | 'adversarial';

export type LadderPosition = 'intro' | 'practice' | 'stretch';

export interface DifficultyOption {
  patience?: number;
  volatility?: number;
  disclosure?: number;
  time_pressure?: number;
  label?: string;
  description?: string;
}

export interface ScenarioDifficultyConfig {
  default: ScenarioDifficulty;
  options: Partial<Record<ScenarioDifficulty, DifficultyOption>>;
}

export interface PlayerRole {
  label: string;
  brief: string;
}

export interface ScenarioDuration {
  max_turns: number;
  soft_time_limit_minutes: number;
}

export interface StateVariable {
  type: 'integer';
  min: number;
  max: number;
  default: number;
  visible?: boolean;
}

export interface ScenarioStateConfig {
  variables: Record<string, StateVariable | number>;
  visible_to_player?: string[];
}

/**
 * The turn loop a scenario runs. 'conversation' scores once at the debrief;
 * 'flyting' scores every player turn as a volley and is played on its own
 * screens. Absent on a card served by a pre-#454 backend, which only ever
 * served conversation scenarios — so treat the absence as 'conversation'.
 */
export type ScenarioMode = 'conversation' | 'flyting';

export interface ScenarioInfo {
  scenario_id: string;
  title: string;
  summary: string;
  /** The NPC's name, resolved from the pack. Absent when the pack has none. */
  npc_name?: string | null;
  /**
   * The character's own voice, an approved built-in voice id cast by the pack.
   * The brief selects it when voice is on; null when the pack casts none, and
   * absent from an older engine.
   */
  npc_voice_id?: string | null;
  content_rating: string;
  mode?: ScenarioMode;
  pack_id: string;
  pack_name: string;
  player_role: PlayerRole;
  difficulty: ScenarioDifficultyConfig;
  supported_languages: string[];
  duration: ScenarioDuration;
  state_meters_permitted: boolean;
  voice_supported: boolean;
  safety_summary: string;
  estimated_length_label: string;
  tags?: string[];
  recommended_model?: string[];
  ladder_position?: LadderPosition;
  taught_dimensions?: string[];
  tested_dimensions?: string[];
  /**
   * What the player is trying to achieve — the scenario's
   * `goals.player_visible`, which the Conversation Brief shows as the mission
   * objective (issue #500). Optional: the scenario list endpoint carries the
   * card fields only, a pack need not declare goals, and an older engine may
   * not send the field at all.
   *
   * `goals.hidden` is the NPC's covert agenda and is deliberately absent from
   * this contract — nothing here may be rendered from it. The engine withholds
   * it from the scenario response altogether unless dev mode is active and the
   * caller asks for it explicitly.
   */
  player_visible_goals?: string[];
  /**
   * How the conversation is decided, as the player may know it before it
   * starts: the rules in a sentence, the facts both sides argue from, what
   * counts, and the figure the other side opens at. Only the scenario detail
   * endpoint carries it. Null for a scenario that declares no rules, absent
   * from the list endpoint and from an older engine.
   */
  logic?: LogicView | null;
}

export interface PackValidationError {
  rule_id?: string;
  file_path?: string;
  message: string;
}

export interface PackValidationResult {
  pack_id: string;
  valid: boolean;
  errors: PackValidationError[];
}
