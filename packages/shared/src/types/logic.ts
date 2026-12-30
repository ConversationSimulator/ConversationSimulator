// SPDX-License-Identifier: Apache-2.0
//
// What a scenario's rules tell the screens.
//
// A scenario's `logic` block is played by the engine, not by the model
// (services/convsim-core/convsim_core/scenario_logic). It reports to the
// player twice, and these are the shapes of the two reports:
//
//   LogicView    during the conversation, and on the brief before it starts:
//                the facts, the objectives ticked off as they are met, the two
//                figures on the table, the bill. Nothing the scenario keeps
//                from the player is in it (`scenario_logic.public_view`).
//   LogicReport  afterwards, in the debrief: everything. The rules in plain
//                words, each turn's ruling and why, the figures that were kept
//                back, and what was there to be had (`scenario_logic.report`).
//
// Every `*_text` field is already formatted by the engine in the scenario's
// own unit ("$15,500", "1,80 €", "460円"). Screens show it as it is and never
// format an amount themselves: one place decides how a figure reads.

/** A fact of the conversation the player may know. */
export interface LogicFact {
  id: string;
  label: string;
  text: string;
}

/** Something the player can do that the rules count. */
export interface LogicObjective {
  id: string;
  /** Past tense, as the engine records it: "Named a number". */
  label: string;
  /** Made as often as the scenario asks. */
  done: boolean;
  /** How often it has been made so far. */
  count: number;
  /** How often the scenario asks for it; 1 when nothing depends on a count. */
  needed: number;
  /** The verdict, or a stage, depends on it. False for a move that only helps. */
  required: boolean;
}

/** Where a staged conversation is. Present only for a scenario that shows its stages. */
export interface LogicStageView {
  /** 1-based position of the stage being played. */
  index: number;
  total: number;
  label: string;
  /** Every stage has been played. */
  done: boolean;
  steps: string[];
}

/** The two figures on the table in a negotiation. */
export interface LogicLedgerView {
  /** What is being negotiated: "price", "rent", "raise". */
  label: string;
  unit: string;
  player_wants: 'lower' | 'higher';
  npc_figure: number | null;
  /** The character's figure, or "Nothing yet" for a payer who has offered nothing. */
  npc_text: string;
  /** The character has made their last offer. */
  npc_final: boolean;
  player_figure: number | null;
  /** The player's last offer; null before they have named a figure. */
  player_text: string | null;
  target_figure: number | null;
  /** The figure the brief gives the player to aim for, when it gives one. */
  target_text: string | null;
  agreed_figure: number | null;
  agreed_text: string | null;
}

export interface LogicMenuItem {
  id: string;
  label: string;
  price_text: string;
}

export interface LogicTabItem {
  id: string;
  label: string;
  count: number;
  amount_text: string;
}

/** The bill the engine keeps in a scenario with a menu. */
export interface LogicTabView {
  unit: string;
  menu: LogicMenuItem[];
  /** What has been ordered so far. */
  items: LogicTabItem[];
  /** Null while nothing has been ordered. */
  total_text: string | null;
  /** The character has been asked for the total, and given it. */
  billed: boolean;
}

/** How the conversation was decided, once it has been. */
export interface LogicOutcomeView {
  id: string | null;
  label: string | null;
  text: string;
  /** "success" or "failure". */
  ending: string | null;
  /** What was still missing when the verdict went against the player. */
  missing: string[];
  /** The one thing that ended it, when one thing did. */
  failed_on: string | null;
}

export interface LogicView {
  /** The rules in a sentence or two. */
  summary: string;
  facts: LogicFact[];
  objectives: LogicObjective[];
  ledger: LogicLedgerView | null;
  stage: LogicStageView | null;
  outcome: LogicOutcomeView | null;
  /** Only in a scenario with a menu. */
  tab?: LogicTabView | null;
}

// ---------------------------------------------------------------------------
// The debrief
// ---------------------------------------------------------------------------

export interface LogicReportFact extends LogicFact {
  /** The scenario kept this from the player until now. */
  private: boolean;
}

export interface LogicReportMove {
  id: string;
  label: string;
  /** Not shown during the conversation. */
  hidden: boolean;
  done: boolean;
  /** The turns it was made on. */
  turns: number[];
  needed: number;
  /** The verdict depends on it. */
  required: boolean;
  /** Who recognises it: fixed rules ("code"), the model, or either. */
  found_by: 'code' | 'model' | 'code or model';
}

export interface LogicReportStage {
  id: string;
  label: string;
  reached: boolean;
  completed: boolean;
  /** The turn it was first played on; null if it never was. */
  turn: number | null;
  /** Completed without being played: what completes it had already been done. */
  skipped: boolean;
  /** What completes it, in a sentence. */
  how: string;
  withheld: string[];
}

/** One turn of a staged conversation. */
export interface LogicReportStageRow {
  turn: number | null;
  stage: string | null;
  /** What the player did that turn, in lower case. */
  moves: string[];
  /** What it led to; empty when nothing moved. */
  text: string;
}

/** One turn of a negotiation. */
export interface LogicReportLedgerRow {
  turn: number | null;
  offer_text: string | null;
  ruling: string;
  why: string | null;
  position_text: string | null;
  /** The turn in a sentence: what was offered, what it earned, and why. */
  text: string;
}

export interface LogicReportLedger {
  label: string;
  opening_text: string;
  /** The steps the character had to give, in order. */
  steps_text: string[];
  final_text: string | null;
  /** The figure the character would never pass. Kept from the player until now. */
  limit_text: string | null;
  /** The best figure there was to be had. */
  best_text: string;
  target_text: string | null;
  position_text: string;
  last_offer_text: string | null;
  agreed_text: string | null;
  rows: LogicReportLedgerRow[];
  /** What a deal left behind; null when it left nothing or there was no deal. */
  left_on_table_text: string | null;
  /** The whole negotiation in a sentence or two. */
  verdict: string;
}

export interface LogicReportOutcome {
  id?: string | null;
  label?: string | null;
  text?: string | null;
  ending?: string | null;
  missing?: string[];
  failed_on?: string | null;
  /** The figure a negotiation settled at, as a number and as the engine writes it. */
  agreed?: number | null;
  agreed_text?: string | null;
  /** The terms that came with the last offer, when the deal was made on them. */
  terms?: string | null;
}

export interface LogicReport {
  summary: string;
  /** The rules in plain words, one line each. */
  explain: string[];
  facts: LogicReportFact[];
  moves: LogicReportMove[];
  /** Labels of the required moves that were never made. */
  missing: string[];
  stages: LogicReportStage[];
  stage_rows?: LogicReportStageRow[];
  ledger: LogicReportLedger | null;
  outcome: LogicReportOutcome | null;
  tab?: LogicTabView | null;
}
