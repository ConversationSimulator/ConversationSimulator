// SPDX-License-Identifier: Apache-2.0
import { useEffect, useRef, useState } from 'react'
import { useParams, useNavigate, useLocation } from 'react-router-dom'
import { api } from '../api/client'
import { speechAudioUrl, ttsAudioUrl } from '../api/origin'
import type {
  SessionEvent,
  InputMode,
  LogicView,
  RollingSpeeds,
  ScenarioInfo,
  SessionCreateRequest,
  TurnCancelResponse,
  TurnResponse,
  TurnStage,
  WsEvent,
} from '@convsim/shared'
import VoiceInput, { type HandsFreeListening, type SttReviewMeta } from '../components/VoiceInput'
import DebugDrawer, { type DebugTurnEntry } from '../components/DebugDrawer'
import NpcTurnProgress from '../components/NpcTurnProgress'
import { useLatencyMetrics } from '../hooks/useLatencyMetrics'
import {
  useSteamAchievements,
  SteamAchievement,
  SteamStat,
  DEEP_CONVERSATION_TURNS,
} from '../hooks/useSteamAchievements'
import { useApiHealth } from '../api/useApiHealth'
import {
  estimateReplyStartMs,
  estimateTurnMs,
  readTurnSamples,
  recordTurnSample,
  replyStartRange,
  REPLY_START_THRESHOLD_MS,
  UNKNOWN_MODEL_KEY,
} from '../lib/turnEstimate'
import { useTranslation } from '../i18n'
import { isDevModeEnabled } from '../privacyPrefs'
import { getVoiceTimingPrefs } from '../components/VoiceSettingsPanel'
import { turnLeftNothing, type ApiError } from '../api/errors'
import type { ApiResult, WsConnection } from '../api/client'
import { newTurnId } from '../lib/turnId'
import { clearTurnDraft, readTurnDraft, writeTurnDraft } from '../lib/turnDraft'
import { ApiErrorView } from '../components/ApiErrorView'
import { useIsDemo } from '../edition'
import { useUiLanguageLevel } from '../hooks/useUiLanguageLevel'
import { humanizeEndingType, humanizeFlags, plainEnding, plainFlowState } from '../lib/plainLanguage'
import StateMeters from '../components/StateMeters'
import { RulesLive } from '../components/ScenarioRules'
import { asLogicView } from '../lib/logicView'
import './Conversation.css'

// When to stop trusting the in-flight request and start asking convsim-core what
// it actually recorded. It is NOT a latency budget: a local model on CPU-only
// hardware spends real minutes on one turn — the Windows machine in issue #489
// measured ~24 s of prompt eval plus ~6.5 tokens/s of generation, so a single
// 250-token reply took 62 s and tripped the old 60 s deadline, cancelling a turn
// convsim-core had already committed.
const TURN_TIMEOUT_MS = 300_000
// Past that point the turn may still be legitimately in flight, so the deadline
// is a cue to start reconciling rather than a verdict. The prompt itself is
// bounded — compose_turn_prompt caps the transcript window at six rows and a
// ~4 096-token budget — so the issue #489 machine plateaus around 3.5 min per
// turn (~47 s of prompt eval at its measured 87 tok/s, plus a full 1024-token
// reply at 6.5 tok/s) and lands inside the deadline. The core's own ceiling does
// not: it allows the engine CONVSIM_LLAMA_CPP_CHAT_TIMEOUT (180 s) of silence
// *and then* that whole reply, so hardware slower than the machine reported — or
// an engine that stalls and recovers — is still working when the deadline fires.
// Keep asking the server on this grid so a reply that lands late is adopted
// within a few seconds of existing.
const TURN_RECONCILE_INTERVAL_MS = 15_000
// Absolute ceiling, so a wedged connection can never pin the UI in "submitting"
// forever. Sized above anything the core itself permits (180 s of silence plus a
// 1024-token reply at ~3 tokens/s is ~8.5 min), so giving up here really does
// mean the request, not the model, is stuck.
const TURN_ABANDON_MS = 600_000

// After a reply is stopped, the player's next message waits for the core to
// answer the cancel before it goes out, so it is never refused as a second
// turn while the first is still being unwound. This is the longest it waits:
// a cancel that never answers must not hold the conversation.
//
// It also waits for what the cancel found out. A turn the core had already
// saved is never stopped, and is put back on the screen (see
// _turnStoodAfterStop); the next message goes out after that, not into the
// middle of it.
const CANCEL_SETTLE_MS = 5_000

// How near its end the page has to be for it to go on following the
// conversation. Past this the player has scrolled up to look at something,
// and the page is left where they put it.
const PAGE_END_SLACK_PX = 48

// The watchdog on the character's voice. A sentence that never starts, stops
// part-way or never ends would otherwise count as "still speaking" for ever,
// and the hands-free microphone is off for as long as the character speaks.
//
// How often the sentence that is playing is looked at.
const TTS_WATCH_INTERVAL_MS = 1_000
// A sentence may wait this long to start. Its audio is fetched from an address
// that answers once the sentence is synthesised, and convsim-core gives that
// 90 seconds before it answers with an error (which moves on to the next
// sentence by itself). Past this the request itself is stuck.
const TTS_START_LIMIT_MS = 100_000
// Once a sentence has started, its position must keep moving. This long
// without movement and it is not playing: stalled, or paused from outside
// the app (a media key, a headset that went away).
const TTS_STALL_LIMIT_MS = 8_000
// No one sentence is this long. A backstop for audio that never ends.
const TTS_SENTENCE_LIMIT_MS = 600_000
// The last sentence's voice is announced on the socket just after the line
// is reported complete. For this long after that, the reply still counts as
// about to be spoken, so the hands-free microphone does not open in the gap.
const REPLY_VOICE_SETTLE_MS = 500

const BASELINE_STATE_VARS: Record<string, number> = {
  trust: 50,
  patience: 75,
  pressure: 25,
  rapport: 50,
  openness: 50,
  objective_progress: 0,
}

type TurnEntry = {
  id: number
  role: 'npc_opening' | 'npc' | 'player'
  content: string
  emotion?: string
  eventFlags?: string[]
  /**
   * Whole-turn number (issue #501 §4): one turn is the player's message plus
   * the NPC's reply, so both rows of an exchange carry the same number. The
   * opening line is turn 0 — it belongs to no exchange and is labelled
   * "Opening" rather than "Turn 1".
   *
   * This is the same number convsim-core counts in `turn_count`, that
   * `duration.max_turns` is measured in, and that debrief key moments point
   * at. The transcript used to number half-turns, so "Turn 3" in a debrief and
   * "Turn 3" in the transcript were different moments.
   */
  turnNum: number
}

/** Whole-turn number for a persisted transcript row.
 *
 *  convsim-core stores the opening at turn_number 0 and then alternates:
 *  player at 2n-1, NPC at 2n for whole turn n. */
function wholeTurnFromRow(rowTurnNumber: number): number {
  return Math.ceil(rowTurnNumber / 2)
}

type Phase = 'starting' | 'active' | 'submitting' | 'ending' | 'ended' | 'error'

/** What the core says a running turn is doing (issue #538: `turn.progress`). */
type TurnProgress = {
  stage: TurnStage
  prompt: { processed: number | null; total: number | null; cached: number | null } | null
  outputTokens: number
  elapsedMs: number
  /** When this report arrived, on the screen's own wait clock: the estimate
   *  built from it counts down from here, not from whenever it is drawn. */
  receivedAtMs: number
}

type Banner = {
  id: number
  kind: 'event' | 'safety'
  /** Pre-formatted text (safety reasons), or raw flags to humanize at render. */
  text?: string
  flags?: string[]
  /** What the scenario's author says each flag changed, by flag. */
  labels?: Record<string, string>
}

/** Result of one post-deadline check of what the session's transcript holds. */
type ReconcileOutcome = 'adopted' | 'pending' | 'unavailable'

/**
 * One message on its way to the core (issues #541, #540), from the moment it
 * is sent until it is answered, fails or is stopped.
 */
type TurnAttempt = {
  /** The id the core keeps the turn under. The same id never runs a turn twice. */
  turnId: string
  text: string
  bargedIn: boolean
  /** The player's row, put in the transcript before the reply exists. */
  playerRowId: number
  /** Drops the request when the reply is stopped or the screen is left. */
  abort: AbortController
  /** Set once the turn was stopped. Whatever its request says after that is not applied. */
  stopped: boolean
  /** Set once the request has gone out. A message held behind a stop has not been sent yet. */
  sent: boolean
  /** Ends the wait for the request when the turn is stopped. */
  release: () => void
  /** Where this reply's sentences are spoken from, as far as they were queued. */
  audioUrls: string[]
  /** Sentences of this same turn the player heard on an earlier try. */
  heardBefore: string[]
}

/** A turn that failed with its words handed back, so the same words go out again as the same turn. */
type FailedTurn = { turnId: string; text: string; bargedIn: boolean; heard: string[] }

// What the screen's own deadline says of a turn request that has gone quiet.
// It carries the core's code for a reply that timed out, so the two read the
// same to the player whichever of them noticed (api/errors.ts).
const GAVE_UP_WAITING: ApiResult<TurnResponse> = {
  ok: false,
  error: { kind: 'timeout', message: 'The reply took too long.', code: 'TURN_TIMEOUT' },
}

// Stands in for the answer of a turn that was stopped before its request
// answered, or before it was sent at all. Never shown: a stopped turn is put
// right where it is stopped, and its wait only has to end.
const NEVER_SENT: ApiResult<TurnResponse> = {
  ok: false,
  error: { kind: 'network', message: 'The reply was stopped.' },
}

/** What the wait after the deadline came to. */
type DeadlineVerdict =
  /** The core holds the turn: this is its stored result. */
  | { kind: 'committed'; response: TurnResponse }
  /** The turn is on screen with no response to carry it (an older core: the stream, or its transcript). */
  | { kind: 'adopted' }
  /** The core holds no such turn and is not writing one. */
  | { kind: 'nothing-saved' }
  /** Still not known: the request answered meanwhile, the ceiling passed, or the wait was cut short. */
  | { kind: 'undecided' }

function NpcAvatar() {
  return (
    <div
      style={{
        width: 52,
        height: 52,
        borderRadius: '50%',
        background: '#27272a',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        flexShrink: 0,
        border: '2px solid #3f3f46',
      }}
      aria-hidden="true"
    >
      <svg width="30" height="30" viewBox="0 0 30 30" fill="none">
        <circle cx="15" cy="10" r="6" fill="#71717a" />
        <path d="M2 28c0-7.2 5.8-13 13-13s13 5.8 13 13" fill="#71717a" />
      </svg>
    </div>
  )
}

/**
 * What the other person is doing, for the line under their name.
 *
 * `state` is whose turn it is as the screen has it (see `turnState` in the
 * component), not the session's stored state alone: a reply is spoken while
 * the turn that carries it is still being saved, and once it has been spoken
 * it is the player's turn, saved or not.
 */
function npcStatusLabel(state: string, isPlain: boolean): string {
  if (state === 'NpcSpeaking') return 'Speaking…'
  if (state === 'NpcThinking') return 'Thinking…'
  // "Event" is one of the four words the playtest named as unexplained jargon
  // (issue #501 §2), so the plain level says what is happening instead.
  if (state === 'ScenarioEvent') {
    return isPlain ? 'Something is changing…' : 'Event in progress…'
  }
  if (state === 'PlayerTurnListening') return 'Listening'
  return ''
}

/**
 * The flow states a session has finished in — the same set as
 * ENDED_FLOW_STATES in convsim-core. A turn that lands after the player ended
 * the session reports the state the session kept (Ended, or the debrief's
 * DebriefGenerating / DebriefReady / Error), not a listening state, so the
 * screen must read any of them as the conversation being over.
 */
function isFinishedFlowState(state: string | null | undefined): boolean {
  return state === 'Ended' || state === 'DebriefGenerating' || state === 'DebriefReady' || state === 'Error'
}

export default function Conversation() {
  const { sessionId } = useParams<{ sessionId: string }>()
  const navigate = useNavigate()
  // Demo edition (issue #495): there is no library to go back to.
  const isDemo = useIsDemo()
  const { state } = useLocation()
  const routeState = state as {
    language?: string
    show_state_meters?: boolean
    scenario_id?: string
    input_mode?: InputMode
    tts_enabled?: boolean
  } | null

  // Wording level (issue #501 §2): `plain` keeps session ids, flow-state
  // identifiers and event flags off this screen entirely.
  const { isPlain } = useUiLanguageLevel()

  // The setup convsim-core recorded when the session was created. Only fetched
  // when the route state is missing — which is exactly the resume case
  // (issue #501 §1): navigating to Settings and back, a reload, or a relaunch
  // all arrive here with no router state, and before this the screen fell back
  // to defaults and dropped the scene card, the chosen language and the voice
  // settings the player had picked.
  const [serverSetup, setServerSetup] = useState<SessionCreateRequest | null>(null)

  const language = routeState?.language ?? serverSetup?.language
  const showStateMeters = routeState?.show_state_meters ?? serverSetup?.show_state_meters ?? true
  const scenarioId = routeState?.scenario_id ?? serverSetup?.scenario_id
  const inputMode = routeState?.input_mode ?? serverSetup?.input_mode ?? 'text-only'
  const ttsEnabled = routeState?.tts_enabled ?? serverSetup?.tts_enabled ?? false

  // Voice timing preferences (issue #308) — read once at mount from localStorage.
  const voiceTimingPrefs = getVoiceTimingPrefs()

  const { unlock, incrementStat } = useSteamAchievements()
  const deepConversationGrantedRef = useRef(false)
  // Read `unlock` through a ref so the check below touches nothing reactive: it
  // is called from inside the start-session effect, which must not re-run for a
  // live session.
  const unlockRef = useRef(unlock)
  unlockRef.current = unlock
  // ACH_DEEP_CONVERSATION: `gameTurnRef` counts whole turns, so it is the number
  // of turns the player has taken. Call this only once a turn has settled, never
  // at submit time: a failed turn gives its number back, so an optimistic check
  // could grant the achievement for a message that was never answered.
  function _checkDeepConversation() {
    if (deepConversationGrantedRef.current) return
    if (gameTurnRef.current < DEEP_CONVERSATION_TURNS) return
    deepConversationGrantedRef.current = true
    void unlockRef.current(SteamAchievement.DEEP_CONVERSATION)
  }
  const bargeInGrantedRef = useRef(false)
  const modeStatCountedRef = useRef(false)
  // Read the input mode through a ref inside the start-session effect. Listing
  // it as a dependency would let a change to the route state re-run that
  // effect for a live session, which re-POSTs /start and rehydrates the
  // transcript from the server — far too much to risk for a stat increment.
  const inputModeRef = useRef(inputMode)
  inputModeRef.current = inputMode

  const [phase, setPhase] = useState<Phase>('starting')
  // Whether the reply box is in a hands-free conversation (components/VoiceInput.tsx).
  const [handsFreeListening, setHandsFreeListening] = useState<HandsFreeListening>('off')
  const [sessionState, setSessionState] = useState('NotStarted')
  const [endingType, setEndingType] = useState<string | null>(null)
  const [turns, setTurns] = useState<TurnEntry[]>([])
  // Populated from the server's visible_state snapshots (scenario-specific).
  const [stateVars, setStateVars] = useState<Record<string, number>>({})
  // Where the scenario's rules stand, as the engine last reported it: the
  // figures on the table, the bill, the step being played, what counts and
  // whether it has been done (components/ScenarioRules.tsx). Null for a
  // scenario with no rules, and until the first report arrives. It is only
  // ever replaced by a whole report, never worked out here.
  const [logicView, setLogicView] = useState<LogicView | null>(null)
  // Change the most recent turn applied, per variable — the "tick" the tutorial
  // talks about and that nothing on screen used to show (issue #501 §3).
  // Derived by diffing successive snapshots rather than read from the model's
  // requested state_delta: a delta the reducer clamped at 0 or 100, or asked for
  // a variable this scenario does not track, did not move the meter, and an
  // arrow claiming it did is exactly the kind of thing the playtest called
  // hallucinated.
  const [stateDeltas, setStateDeltas] = useState<Record<string, number>>({})
  const [allEventFlags, setAllEventFlags] = useState<string[]>([])
  const [error, setError] = useState<ApiError | null>(null)
  const [devMode] = useState(() => isDevModeEnabled())
  const [debugEntries, setDebugEntries] = useState<DebugTurnEntry[]>([])
  const [scenario, setScenario] = useState<ScenarioInfo | null>(null)
  const [npcEmotion, setNpcEmotion] = useState<string | null>(null)
  const [streamingText, setStreamingText] = useState('')
  // The stage the running turn is in, from the core's turn.progress events
  // (issue #538). Null between turns and with no socket. Kept here for the
  // progress panel (#539 reads it); this screen uses it to keep the request's
  // deadline alive while the core is visibly working.
  const [turnProgress, setTurnProgress] = useState<TurnProgress | null>(null)
  // Whether the session socket is open, so the panel can tell a turn whose
  // first stage report is still on its way from a turn with no socket at all.
  const [socketOpen, setSocketOpen] = useState(false)
  // True once the NPC's whole line has arrived over the socket but the turn
  // has not committed yet (issue #538). The reply box works again from here:
  // the player can read and answer while the core finishes its bookkeeping.
  const [lineComplete, setLineComplete] = useState(false)
  const lineCompleteRef = useRef(false)
  // A message the player sent while the turn was still committing. Sent once,
  // the moment the turn lands (issue #538, design question 4 on #518).
  const [queuedMessage, setQueuedMessage] = useState<string | null>(null)
  const queuedMessageRef = useRef<string | null>(null)
  // The turn's state change (meters, emotion, flags, ending) has been applied
  // once, from whichever arrived first: the socket's scenario.state_delta or
  // the REST response. Appending the flags twice would duplicate them.
  const commitAppliedRef = useRef(false)
  // The transcript row the socket committed from npc.final, so the emotion
  // and flags that arrive at commit can be written onto it.
  const streamedRowIdRef = useRef<number | null>(null)
  // Re-arms the in-flight request's deadline: while turn.progress events
  // arrive the core is demonstrably working, so the reconcile polling
  // (issue #489) must not start.
  const deadlineArmRef = useRef<(() => void) | null>(null)
  const [banners, setBanners] = useState<Banner[]>([])
  // Scenario events already announced, so one cannot be banner'd twice if it
  // arrives over both the socket and the REST reply.
  const announcedEventsRef = useRef<Set<string>>(new Set())
  // Milliseconds the current turn has been waiting on the NPC. Drives the
  // progress panel, including the moment its reply-speed footnote appears, so
  // one clock answers "how long has the player been waiting on this turn" — and,
  // once the turn lands, is the measurement the next turn's estimate is built
  // from.
  const [waitElapsedMs, setWaitElapsedMs] = useState(0)
  // What a turn is expected to cost on this machine, from the turns it has
  // already finished (issue #488). Null until one has been timed.
  const [turnEstimateMs, setTurnEstimateMs] = useState<number | null>(null)

  const { snapshot: latencySnapshot, mark, recordInterval, recordValue } = useLatencyMetrics()
  const { t } = useTranslation()
  // This machine's recent turn speeds (issue #519), read when the screen opens
  // and again after every turn, so the panel's "reply starts in" estimate
  // (issue #539) is built from measurements of this machine and nothing else.
  const [rollingSpeeds, setRollingSpeeds] = useState<RollingSpeeds | null>(null)
  const [turnsLanded, setTurnsLanded] = useState(0)
  // Turn timings are only comparable within one model, so the estimate is filed
  // under the loaded model's name — swapping in a smaller model (the app's own
  // advice when turns are slow) must not keep quoting the old one's minutes.
  const { runtime } = useApiHealth()
  const modelKey = runtime?.llm_model_name ?? UNKNOWN_MODEL_KEY
  const modelKeyRef = useRef(modelKey)
  const firstTokenMarkedRef = useRef(false)
  const turnTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  // Ticks once a second while a turn is in flight to advance waitElapsedMs.
  const waitClockRef = useRef<ReturnType<typeof setInterval> | null>(null)
  const waitStartedAtRef = useRef(0)
  // Spaces out the post-deadline transcript re-checks. The resolver is kept so
  // unmount can release the loop's pending wait instead of leaving a promise
  // (and the closure around it) hanging forever.
  const reconcileTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const reconcileWakeRef = useRef<(() => void) | null>(null)
  // False once the screen unmounts, so the reconcile loop stops touching state.
  const mountedRef = useRef(true)
  // What the meters read at the start of the current exchange. The movement
  // shown on each meter is measured against THIS, not against the previous
  // snapshot, because one turn produces two snapshots: the WebSocket npc.final
  // applies the delta optimistically, and then session.state (and, without a
  // socket, the REST reply) delivers the authoritative numbers. Diffing
  // consecutive snapshots makes the second one a move of zero, which wiped the
  // arrow the first one had just earned.
  const turnBaselineRef = useRef<Record<string, number> | null>(null)

  // TTS audio queue — plays synthesized sentence chunks in order.
  const ttsQueueRef = useRef<string[]>([])
  const ttsPlayingRef = useRef<HTMLAudioElement | null>(null)
  // Holds a setTimeout ID while the NPC thinking-pause delay is active.
  const ttsHoldTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  // True when the player started recording while TTS was playing (barge-in).
  const bargedInRef = useRef(false)
  // The WebSocket handler is installed once per session, so it captures the
  // first render's _enqueueTtsChunk. A resumed session learns it had voice
  // enabled only when the setup fetch lands, after that render — hence a ref
  // rather than the render-scope value (issue #501 §1).
  const ttsEnabledRef = useRef(false)
  // Ids of the `tts_audio_chunk` events already queued for playback.
  const ttsPlayedEventIdsRef = useRef<Set<number>>(new Set())
  // Audio addresses already queued. A sentence announced on the socket as it
  // streams (issue #544) is listed again in the turn's REST response at the
  // same address; it is played once, from whichever arrived first.
  const ttsQueuedUrlsRef = useRef<Set<string>>(new Set())
  // True from the moment a turn is sent until its first sentence is heard, so
  // time-to-first-audio is recorded once per turn.
  const ttsAwaitingFirstAudioRef = useRef(false)
  // The queue above, as something a render can see: true while a sentence is
  // waiting, playing, or held back by the thinking pause. The hands-free
  // composer keeps its microphone off for as long as this is true, so the
  // player cannot talk over the character (see `counterpartBusy` below). It
  // mirrors the refs and decides nothing about playback.
  const [ttsActive, setTtsActive] = useState(false)
  // The watchdog on the sentence that is playing (see TTS_START_LIMIT_MS).
  const ttsWatchdogRef = useRef<ReturnType<typeof setInterval> | null>(null)
  // Set when the watchdog gave up on this reply's voice. Nothing more of the
  // reply is spoken, so the turn that was handed back is not taken away
  // again, and the hands-free status says why it is the player's turn. Both
  // are cleared when the next turn is sent.
  const ttsGaveUpRef = useRef(false)
  const [voiceStopped, setVoiceStopped] = useState(false)
  // True from the moment a turn is sent, when the character has a voice,
  // until the reply's voice has had its chance to be queued: a moment after
  // the line is complete on the socket, or when the turn request answers.
  // Without it there is an instant, between the last word arriving and its
  // audio being announced, in which nothing is playing and nothing is queued,
  // and the hands-free microphone would open over a sentence about to start.
  const [replyVoicePending, setReplyVoicePending] = useState(false)
  const replyVoiceTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  // Turn requests that failed, counted for the hands-free loop: words it was
  // holding for a turn that then failed are given back, not sent.
  const [turnFailures, setTurnFailures] = useState(0)
  // A queued message that could not be sent, on its way back to the text box.
  // Each hand-back gets a new id, so the composer can tell two apart.
  const [returnedText, setReturnedText] = useState<{ id: number; text: string } | null>(null)
  const returnedTextSeqRef = useRef(0)
  // The message on its way to the core, while there is one (issues #541, #540).
  const turnAttemptRef = useRef<TurnAttempt | null>(null)
  // The last turn that failed and gave its words back. Its id is kept so that
  // the same words, sent again from the error card or from the box, are the
  // same turn to the core: joined if it is still being written, answered from
  // the record if it was saved after all, and never run twice. The state is
  // what the error card's "Try again" is drawn from.
  const failedTurnRef = useRef<FailedTurn | null>(null)
  const [failedTurn, setFailedTurn] = useState<FailedTurn | null>(null)
  // Handed-back words the screen has sent again itself, for the box to let go of.
  const [withdrawnText, setWithdrawnText] = useState<{ id: number; text: string } | null>(null)
  const withdrawnTextSeqRef = useRef(0)
  // The session socket, for the one message this screen sends on it.
  const connRef = useRef<WsConnection | null>(null)
  // The cancel the core has yet to answer (see CANCEL_SETTLE_MS).
  const cancelSettlingRef = useRef<Promise<void> | null>(null)
  // Set when a reply is stopped here: until the core confirms it, or the next
  // message goes out, words and voice still arriving belong to the stopped
  // reply and are not shown or spoken.
  const discardStreamRef = useRef(false)
  // The one line Stop leaves: the reply was stopped and the words are back
  // in the box, or it had already been saved and was kept.
  const [stopNotice, setStopNotice] = useState<'cancelled' | 'kept' | null>(null)
  // How many turn requests have gone out, so a stop can tell whether another
  // message was sent after it.
  const sendsRef = useRef(0)
  // A transcript is being checked in the reply box, or "End session" is
  // waiting for its answer: either one answers Escape, so Stop does not.
  const [reviewOpen, setReviewOpen] = useState(false)
  const [confirmingEnd, setConfirmingEnd] = useState(false)
  const endButtonRef = useRef<HTMLButtonElement>(null)
  const keepGoingRef = useRef<HTMLButtonElement>(null)
  // What is in the reply box, and whether it is being kept as this session's
  // draft (lib/turnDraft.ts): words left unanswered when the screen was closed.
  const boxTextRef = useRef('')
  const draftActiveRef = useRef(false)
  // Where the keyboard was when the turn was sent, and whether the turn ended
  // by giving words back: together they say where focus goes when it ends.
  const focusBeforeTurnRef = useRef<HTMLElement | null>(null)
  const wordsReturnedRef = useRef(false)
  const dockRef = useRef<HTMLDivElement>(null)

  const transcriptRef = useRef<HTMLDivElement>(null)
  // The whole page, and whether it is following the conversation (see the
  // effect that keeps it scrolled to its end).
  const pageRef = useRef<HTMLDivElement>(null)
  const pageHeldRef = useRef(true)
  const turnUidRef = useRef(0)
  // Transcript ROWS this view holds (opening + every player and NPC message).
  // The reconcile loop compares this against the server's row count, so it must
  // stay a row count even though the labels now number whole turns.
  const rowCountRef = useRef(0)
  // Whole turns played — the number shown in the labels (issue #501 §4).
  const gameTurnRef = useRef(0)
  const bannerUidRef = useRef(0)
  const streamingRef = useRef('')
  const phaseRef = useRef<Phase>('starting')
  const npcTurnCommittedRef = useRef(false)
  const pendingRawSttRef = useRef<SttReviewMeta | null>(null)
  // Mirrors of state the async turn handlers read after awaiting, where the
  // values captured by their closure are already stale.
  const sessionStateRef = useRef(sessionState)
  // The unmount cleanup and the socket handler are made once; they read the
  // session's id here.
  const sessionIdRef = useRef(sessionId)
  sessionIdRef.current = sessionId
  phaseRef.current = phase
  sessionStateRef.current = sessionState
  ttsEnabledRef.current = ttsEnabled

  // Clean up any pending timers and TTS audio when the component unmounts.
  useEffect(() => {
    // Set on every setup, not just the first: React re-runs mount effects (in
    // StrictMode, and on any future remount of this route), and a mountedRef
    // left false by the previous cleanup would make the reconcile loop below
    // bail on its first check — reintroducing issue #489 in dev builds, where
    // the deadline would again discard a reply the core had committed.
    mountedRef.current = true
    return () => {
      mountedRef.current = false
      // Before the timers go: a reply still being written is stopped, and the
      // words it was answering are kept for the player's return (issue #540).
      _leaveMidTurn(true)
      if (turnTimeoutRef.current) clearTimeout(turnTimeoutRef.current)
      if (waitClockRef.current) clearInterval(waitClockRef.current)
      if (reconcileTimerRef.current) clearTimeout(reconcileTimerRef.current)
      reconcileWakeRef.current?.()
      if (ttsHoldTimerRef.current) clearTimeout(ttsHoldTimerRef.current)
      if (ttsWatchdogRef.current) clearInterval(ttsWatchdogRef.current)
      if (replyVoiceTimerRef.current) clearTimeout(replyVoiceTimerRef.current)
      if (ttsPlayingRef.current) {
        ttsPlayingRef.current.pause()
        ttsPlayingRef.current = null
      }
      ttsQueueRef.current = []
    }
    // _leaveMidTurn reads refs only, so the first render's copy is as good as any.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // The window is closing or reloading with a reply still being written. The
  // request dies with the page, so the core is told now, and the words are
  // kept: a reload comes back to this conversation with them in the box.
  useEffect(() => {
    const onPageHide = () => _leaveMidTurn(false)
    window.addEventListener('pagehide', onPageHide)
    return () => window.removeEventListener('pagehide', onPageHide)
    // _leaveMidTurn reads refs only, so the first render's copy is as good as any.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // Words left unanswered when this conversation was last closed go back in
  // the reply box (lib/turnDraft.ts). From here the draft follows the box,
  // until the words are sent or the player clears them.
  useEffect(() => {
    if (!sessionId) return
    const draft = readTurnDraft(sessionId)
    if (draft === null) return
    draftActiveRef.current = true
    returnedTextSeqRef.current += 1
    setReturnedText({ id: returnedTextSeqRef.current, text: draft })
  }, [sessionId])

  useEffect(() => {
    if (!sessionId) return
    let cancelled = false
    void api.getRollingSpeeds().then((r) => {
      if (!cancelled && r.ok) setRollingSpeeds(r.data)
    })
    return () => { cancelled = true }
  }, [sessionId, turnsLanded])

  // Load the estimate for whichever model is loaded, and re-load it if the name
  // arrives late (health answers after mount) or changes mid-session.
  useEffect(() => {
    modelKeyRef.current = modelKey
    setTurnEstimateMs(estimateTurnMs(readTurnSamples(modelKey)))
  }, [modelKey])

  /** Fold a finished turn's duration into the estimate shown on the next one. */
  function _learnTurnDuration(ms: number) {
    setTurnEstimateMs(estimateTurnMs(recordTurnSample(modelKeyRef.current, ms)))
  }

  function _startWaitClock() {
    if (waitClockRef.current) clearInterval(waitClockRef.current)
    waitStartedAtRef.current = Date.now()
    setWaitElapsedMs(0)
    waitClockRef.current = setInterval(
      () => setWaitElapsedMs(Date.now() - waitStartedAtRef.current),
      1_000,
    )
  }

  function _stopWaitClock() {
    if (waitClockRef.current) {
      clearInterval(waitClockRef.current)
      waitClockRef.current = null
    }
    setWaitElapsedMs(0)
  }

  /** Replace the transcript with the server's copy, renumbering from the top.
   *
   *  The server's own `turn_number` is authoritative for the whole-turn labels:
   *  it stores the opening at 0 and then alternates player (2n-1) / NPC (2n)
   *  for whole turn n. Deriving the label from it keeps a resumed or reconciled
   *  transcript numbered identically to one built turn by turn, and identically
   *  to the debrief's key moments. */
  function _hydrateTurnsFromServer(
    serverTurns: Array<{
      turn_number?: number
      role: TurnEntry['role']
      content: string
      emotion?: string | null
    }>,
  ) {
    rowCountRef.current = serverTurns.length
    let highestTurn = 0
    const rows = serverTurns.map((t, idx) => {
      // Fall back to position when a row arrives without its number: the
      // opening is first, and every pair after it is one whole turn.
      const rowNumber = t.turn_number ?? idx
      const turnNum = t.role === 'npc_opening' ? 0 : wholeTurnFromRow(rowNumber)
      if (turnNum > highestTurn) highestTurn = turnNum
      return {
        id: ++turnUidRef.current,
        role: t.role,
        content: t.content,
        emotion: t.emotion ?? undefined,
        turnNum,
      }
    })
    gameTurnRef.current = highestTurn
    setTurns(rows)
  }

  /**
   * Take the rules' standing from whichever payload brought it: the opening
   * event, a turn's reply, the socket, or the session read back on resume.
   * Each report is the whole standing, so one applied twice changes nothing,
   * and a payload with none (a scenario without rules, an older engine)
   * leaves what is shown alone.
   */
  function _applyLogicView(value: unknown) {
    const view = asLogicView(value)
    if (view && mountedRef.current) setLogicView(view)
  }

  /**
   * Read the rules' standing back from the session itself. Best effort: for a
   * turn that landed with no response to carry it.
   */
  async function _refreshLogicView() {
    try {
      const sr = await api.getSession(sessionId!)
      if (sr?.ok) _applyLogicView(sr.data.logic)
    } catch {
      // The next turn's reply brings it.
    }
  }

  /** Bring `ttsActive` up to date. Call after anything that changes the TTS refs. */
  function _syncTtsActive() {
    if (!mountedRef.current) return
    setTtsActive(
      ttsQueueRef.current.length > 0 ||
        ttsPlayingRef.current !== null ||
        ttsHoldTimerRef.current !== null,
    )
  }

  function _clearTtsWatchdog() {
    if (ttsWatchdogRef.current) {
      clearInterval(ttsWatchdogRef.current)
      ttsWatchdogRef.current = null
    }
  }

  /**
   * Watch one sentence until it ends, so a voice that never starts, stops
   * part-way or never ends cannot hold the turn for ever.
   *
   * `advance` moves on to the next sentence, as the element's own ended and
   * error events do. Time the watch itself did not see (the computer slept,
   * the window was in the background and its timers were held back) is not
   * counted against the audio.
   */
  function _watchTtsChunk(audio: HTMLAudioElement, advance: () => void) {
    _clearTtsWatchdog()
    let lastLookAt = Date.now()
    let lastPosition = 0
    let started = false
    let stillMs = 0
    let totalMs = 0
    ttsWatchdogRef.current = setInterval(() => {
      if (ttsPlayingRef.current !== audio) {
        _clearTtsWatchdog()
        return
      }
      // The sentence is over and its event went missing: carry on as if it
      // had been delivered.
      if (audio.ended || audio.error) {
        advance()
        return
      }
      const now = Date.now()
      const seen = Math.max(0, Math.min(now - lastLookAt, TTS_WATCH_INTERVAL_MS * 2))
      lastLookAt = now
      totalMs += seen
      const position =
        typeof audio.currentTime === 'number' && Number.isFinite(audio.currentTime) ? audio.currentTime : 0
      if (position > lastPosition) {
        lastPosition = position
        started = true
        stillMs = 0
      } else {
        stillMs += seen
      }
      const limit = started ? TTS_STALL_LIMIT_MS : TTS_START_LIMIT_MS
      if (stillMs >= limit || totalMs >= TTS_SENTENCE_LIMIT_MS) _giveUpOnTts()
    }, TTS_WATCH_INTERVAL_MS)
  }

  /**
   * The character's voice has stalled. Fail safe: stop it, speak no more of
   * this reply, and let the turn pass to the player, who is told why. The
   * reply's words are all on screen whether or not they were heard.
   */
  function _giveUpOnTts() {
    ttsGaveUpRef.current = true
    _stopTtsPlayback()
    if (mountedRef.current) setVoiceStopped(true)
  }

  function _playNextTtsChunk() {
    const url = ttsQueueRef.current.shift()
    if (!url) {
      _clearTtsWatchdog()
      ttsPlayingRef.current = null
      _syncTtsActive()
      return
    }
    const audio = new Audio(url)
    ttsPlayingRef.current = audio
    _syncTtsActive()
    // A failed load can fire both the error event and reject the play() promise;
    // guard so this element advances the queue at most once — otherwise two
    // chunks start playing at the same time and one is skipped.
    let advanced = false
    const advance = () => {
      if (advanced) return
      advanced = true
      _playNextTtsChunk()
    }
    audio.onended = advance
    audio.onerror = advance
    _watchTtsChunk(audio, advance)
    audio
      .play()
      .then(() => {
        // The moment the character is first heard this turn: the one figure
        // the server cannot measure (issue #533).
        if (ttsAwaitingFirstAudioRef.current) {
          ttsAwaitingFirstAudioRef.current = false
          recordInterval('tts_first_sentence_ms', 'turn_submit')
        }
      })
      .catch(() => {
        // Autoplay blocked or resource unavailable — skip to next chunk.
        advance()
      })
  }

  // The start and turn responses carry the reply's audio as `tts_audio_chunk`
  // events, in sentence order. That is the only delivery there is: the socket
  // event this queue was first written for is never emitted by the core, which
  // left a voice session silent (issue #533). Each event is played once, by its
  // id, so a socket delivery added later cannot double a sentence.
  //
  // The words arrive before the audio exists. Each event names where its
  // sentence will be spoken from (`audio_path`); a request there waits until
  // the sentence is synthesised, so queueing the URL is all it takes for the
  // first sentence to be heard as soon as it is ready and the rest in order.
  // An engine that still synthesises before answering sends `cache_path`
  // instead, and that is played as before.
  //
  // `waitedMs` is how long the player has already waited for this reply. The
  // thinking pause is a target, not an addition: what the wait has already
  // used is taken off it, so a slow machine adds no artificial delay.
  function _enqueueTtsFromResponse(events: SessionEvent[], waitedMs = 0) {
    for (const event of events) {
      if (event.event_type !== 'tts_audio_chunk') continue
      if (ttsPlayedEventIdsRef.current.has(event.event_id)) continue
      ttsPlayedEventIdsRef.current.add(event.event_id)
      const audioPath = event.payload['audio_path']
      const cachePath = event.payload['cache_path']
      const url =
        typeof audioPath === 'string' && audioPath !== ''
          ? speechAudioUrl(audioPath)
          : typeof cachePath === 'string' && cachePath !== ''
          ? ttsAudioUrl(cachePath)
          : null
      if (!url || ttsQueuedUrlsRef.current.has(url)) continue
      ttsQueuedUrlsRef.current.add(url)
      turnAttemptRef.current?.audioUrls.push(url)
      const pause = event.payload['thinking_pause_ms']
      const pauseLeft = typeof pause === 'number' ? Math.max(0, pause - waitedMs) : undefined
      _enqueueTtsUrl(url, pauseLeft)
    }
  }

  // A sentence announced on the socket while the reply is still being written
  // (issue #544). The core has already taken the wait off its thinking pause.
  function _enqueueStreamedSentence(audioPath: string, thinkingPauseMs?: number) {
    const url = speechAudioUrl(audioPath)
    if (!url || ttsQueuedUrlsRef.current.has(url)) return
    ttsQueuedUrlsRef.current.add(url)
    // Kept with the turn: if it is stopped or fails, a second try is spoken
    // from these same addresses, and must not be taken for a repeat.
    turnAttemptRef.current?.audioUrls.push(url)
    _enqueueTtsUrl(url, thinkingPauseMs)
  }

  function _enqueueTtsChunk(cachePath: string, thinkingPauseMs?: number) {
    const url = ttsAudioUrl(cachePath)
    if (url) _enqueueTtsUrl(url, thinkingPauseMs)
  }

  function _enqueueTtsUrl(url: string, thinkingPauseMs?: number) {
    // Only play TTS audio when the session was started with TTS enabled.
    // The text transcript remains authoritative regardless of this flag.
    if (!ttsEnabledRef.current) return
    // The watchdog gave up on this reply's voice and handed the turn to the
    // player. A sentence of the same reply that turns up later is not spoken
    // over them.
    if (ttsGaveUpRef.current) return
    ttsQueueRef.current.push(url)
    if (ttsPlayingRef.current === null && ttsHoldTimerRef.current === null) {
      // Apply the NPC thinking pause before starting the first chunk, but only
      // when the player has left the "NPC thinking pause" setting enabled. The
      // backend always sends thinking_pause_ms (its own toggle is not wired
      // through session setup), so this client-side gate is what actually
      // honors the Voice settings toggle.
      const pause =
        voiceTimingPrefs.thinkingPauseEnabled && thinkingPauseMs && thinkingPauseMs > 0
          ? thinkingPauseMs
          : 0
      if (pause > 0) {
        ttsHoldTimerRef.current = setTimeout(() => {
          ttsHoldTimerRef.current = null
          _playNextTtsChunk()
        }, pause)
      } else {
        _playNextTtsChunk()
      }
    }
    _syncTtsActive()
  }

  function _fadeTtsOut(durationMs: number, onDone: () => void) {
    const audio = ttsPlayingRef.current
    if (!audio) { onDone(); _syncTtsActive(); return }
    const startVol = audio.volume
    const steps = 10
    const stepMs = durationMs / steps
    let step = 0
    const interval = setInterval(() => {
      step++
      if (!ttsPlayingRef.current || step >= steps) {
        clearInterval(interval)
        if (ttsPlayingRef.current) {
          ttsPlayingRef.current.pause()
          ttsPlayingRef.current = null
        }
        onDone()
        _syncTtsActive()
        return
      }
      audio.volume = Math.max(0, startVol * (1 - step / steps))
    }, stepMs)
  }

  function _stopTtsPlayback() {
    _clearTtsWatchdog()
    if (ttsHoldTimerRef.current) {
      clearTimeout(ttsHoldTimerRef.current)
      ttsHoldTimerRef.current = null
    }
    ttsQueueRef.current = []
    if (ttsPlayingRef.current) {
      ttsPlayingRef.current.pause()
      ttsPlayingRef.current = null
    }
    _syncTtsActive()
  }

  /** A turn was sent: until told otherwise, its reply is about to be spoken. */
  function _expectReplyVoice() {
    if (replyVoiceTimerRef.current) {
      clearTimeout(replyVoiceTimerRef.current)
      replyVoiceTimerRef.current = null
    }
    setReplyVoicePending(ttsEnabledRef.current)
  }

  /**
   * The line is complete on the socket. The audio for its last sentence is
   * announced just after, so the reply stops counting as "about to be spoken"
   * only once that has had a moment to arrive.
   */
  function _replyVoiceSettlesSoon() {
    if (!ttsEnabledRef.current) return
    if (replyVoiceTimerRef.current) clearTimeout(replyVoiceTimerRef.current)
    replyVoiceTimerRef.current = setTimeout(() => {
      replyVoiceTimerRef.current = null
      if (mountedRef.current) setReplyVoicePending(false)
    }, REPLY_VOICE_SETTLE_MS)
  }

  /** The turn request has answered: whatever voice the reply has is queued by now. */
  function _replyVoiceSettled() {
    if (replyVoiceTimerRef.current) {
      clearTimeout(replyVoiceTimerRef.current)
      replyVoiceTimerRef.current = null
    }
    if (mountedRef.current) setReplyVoicePending(false)
  }

  /** Put words the conversation could not send back in the reply box, as one hand-back. */
  function _returnWords(parts: Array<string | null>) {
    const text = parts
      .map((part) => (part ?? '').trim())
      .filter((part) => part !== '')
      .join(' ')
    if (text === '') return
    returnedTextSeqRef.current += 1
    setReturnedText({ id: returnedTextSeqRef.current, text })
    wordsReturnedRef.current = true
  }

  /**
   * Take a turn that did not happen off the screen: the player's row, the
   * reply as far as it had come, and the turn number they shared. Its voice
   * is stopped, and the addresses its sentences were spoken from are
   * forgotten: a second try is spoken from the same ones, and would
   * otherwise be taken for sentences already heard and stay silent.
   */
  function _takeTurnBack(attempt: TurnAttempt) {
    _stopTtsPlayback()
    for (const url of attempt.audioUrls) ttsQueuedUrlsRef.current.delete(url)
    ttsAwaitingFirstAudioRef.current = false
    // The row the socket put up from npc.final, when the line had got that far.
    const replyRowId = npcTurnCommittedRef.current ? streamedRowIdRef.current : null
    setTurns((prev) => prev.filter((t) => t.id !== attempt.playerRowId && t.id !== replyRowId))
    if (devMode) {
      setDebugEntries((prev) => prev.filter((e) => e.turnId !== attempt.playerRowId && e.turnId !== replyRowId))
    }
    rowCountRef.current -= replyRowId !== null ? 2 : 1
    gameTurnRef.current -= 1
    npcTurnCommittedRef.current = false
    streamedRowIdRef.current = null
    streamingRef.current = ''
    setStreamingText('')
    setTurnProgress(null)
    lineCompleteRef.current = false
    setLineComplete(false)
  }

  /**
   * Tell the core to stop the reply (issue #540): on the socket when it is
   * open, which is the shortest way in, and over REST either way, which is
   * the one that is sure to arrive and the one that answers. Nobody waits for
   * that answer except the next message (see CANCEL_SETTLE_MS).
   */
  function _sendCancel(
    turnId: string,
    // What the answer is used for, when it is used at all. The next message
    // waits for this too, so it finds the screen already put right.
    onAnswer?: (answer: ApiResult<TurnCancelResponse>) => void | Promise<void>,
  ) {
    const id = sessionIdRef.current
    if (!id) return
    connRef.current?.cancelTurn(turnId)
    let giveUp: ReturnType<typeof setTimeout> | null = null
    const answered = Promise.resolve(api.cancelTurn(id, turnId))
      .then((answer) => onAnswer?.(answer))
      .then(
        () => undefined,
        () => undefined,
      )
    const settled: Promise<void> = Promise.race([
      answered,
      new Promise<void>((resolve) => {
        giveUp = setTimeout(resolve, CANCEL_SETTLE_MS)
      }),
    ]).then(() => {
      if (giveUp !== null) clearTimeout(giveUp)
      if (cancelSettlingRef.current === settled) cancelSettlingRef.current = null
    })
    cancelSettlingRef.current = settled
  }

  /**
   * The reply was stopped before the turn was saved (issue #540): by the
   * player here, by the core because the session ended or nobody was left
   * waiting, or by another window. Nothing of the turn exists, so nothing of
   * it stays: the screen goes back to the player's turn at once, with their
   * message in the reply box, without waiting for the core to say so.
   *
   * It is not a failure: there is no error card, and nothing is learned about
   * how long turns take. The hands-free loop is still told the turn did not
   * happen, the way it is for one that failed, so words it was holding for
   * the reply come back too.
   *
   * Called from the socket handler as well, which is made once, so it reads
   * refs and sets state and nothing else.
   */
  function _turnWasStopped(attempt: TurnAttempt, announce = true) {
    if (attempt.stopped) return
    attempt.stopped = true
    if (turnAttemptRef.current === attempt) turnAttemptRef.current = null
    discardStreamRef.current = true
    attempt.abort.abort()
    if (turnTimeoutRef.current) clearTimeout(turnTimeoutRef.current)
    deadlineArmRef.current = null
    if (reconcileTimerRef.current) clearTimeout(reconcileTimerRef.current)
    _stopWaitClock()
    _takeTurnBack(attempt)
    _replyVoiceSettled()
    // A message queued behind the reply goes back with the one it followed.
    const queued = queuedMessageRef.current
    queuedMessageRef.current = null
    setQueuedMessage(null)
    _returnWords([attempt.text, queued])
    setStopNotice(announce ? 'cancelled' : null)
    setTurnFailures((n) => n + 1)
    setPhase('active')
    phaseRef.current = 'active'
    // Last: this lets the wait in handleSubmit end, and it must find the
    // screen already put right.
    attempt.release()
  }

  /** Stop: the player does not want the reply being written. */
  function handleStopTurn() {
    const attempt = turnAttemptRef.current
    const id = sessionIdRef.current
    if (!attempt || attempt.stopped) return
    const sendsAtStop = sendsRef.current
    _sendCancel(attempt.turnId, async (answer) => {
      // "Nothing was stopped" has two meanings: there was no such turn, or
      // it had already been saved, and a saved turn is never stopped. Only
      // the core can say which. Anything but a plain "it is saved, and here
      // it is" leaves the stop standing: still being written, unknown, no
      // answer, or a core from before the question existed.
      if (!id || !answer.ok || answer.data.cancelled !== false) return
      const found = await api.getTurn(id, attempt.turnId)
      if (!found.ok || found.data.status !== 'committed' || !found.data.response) return
      _turnStoodAfterStop(attempt, found.data.response, sendsAtStop)
    })
    _turnWasStopped(attempt)
  }

  /**
   * Stop came too late: the core had already saved the turn (issue #540).
   *
   * The screen took the exchange off and put the words back in the box, as
   * Stop does, while the session holds the exchange. Left like that, the
   * player sends the words again and the conversation has the message twice.
   * So the turn goes back on the screen as the saved turn it is, the way a
   * turn answered from the core's record does: the player's row, the reply,
   * the state change, the ending, the rules. It is not timed and not spoken:
   * the player asked for it to stop. The words come out of the box again,
   * and the line about the stop says what happened instead.
   *
   * A message the player sent meanwhile has not gone out (it waits for this,
   * see CANCEL_SETTLE_MS). It is taken back first, so the saved turn is not
   * put after it. The same words again were the handed-back message, which
   * is in the saved turn, and are dropped; different words go back in the
   * box, for the player to send once they have seen the reply that was kept.
   *
   * If a message has gone out since the stop (this answer came later than
   * that wait allows), nothing is changed: a turn is not slid in underneath
   * one that is being written.
   */
  function _turnStoodAfterStop(attempt: TurnAttempt, saved: TurnResponse, sendsAtStop: number) {
    if (!mountedRef.current) return
    if (phaseRef.current !== 'active' && phaseRef.current !== 'submitting') return
    if (sendsRef.current !== sendsAtStop) return
    const waiting = turnAttemptRef.current
    if (waiting) {
      if (waiting.sent || waiting.stopped) return
      _turnWasStopped(waiting, false)
    }
    // The words went back in the box when the reply was stopped. They are in
    // the saved turn, so they come out: left there they would be sent twice.
    withdrawnTextSeqRef.current += 1
    setWithdrawnText({ id: withdrawnTextSeqRef.current, text: attempt.text })
    const id = sessionIdRef.current
    if (id && draftActiveRef.current && readTurnDraft(id)?.trim() === attempt.text.trim()) {
      clearTurnDraft(id)
      draftActiveRef.current = false
    }
    setStopNotice('kept')
    // The player's row again, under the number the stop gave back.
    const said = saved.events.find((e) => e.event_type === 'player_turn')?.payload['content']
    const content = typeof said === 'string' && said.trim() !== '' ? said : attempt.text
    const rowId = ++turnUidRef.current
    const turnNum = ++gameTurnRef.current
    rowCountRef.current += 1
    setTurns((prev) => [...prev, { id: rowId, role: 'player', content, turnNum }])
    if (devMode) {
      setDebugEntries((prev) => [...prev, { turnId: rowId, role: 'player', rawPayload: { content } }])
    }
    _commitTurn(saved, { stored: true, waitedMs: 0, heardBefore: [], speak: false })
  }

  /**
   * The screen is being left with a reply still being written (issue #540).
   * The core is told to stop it, so the turn is not saved behind the player's
   * back, and the words it was answering are kept as this session's draft.
   *
   * `unmounting` is false when the whole window is going (a reload, a close):
   * the page may be kept by the browser and shown again, so it is left as it
   * would be after Stop.
   */
  function _leaveMidTurn(unmounting: boolean) {
    const attempt = turnAttemptRef.current
    const id = sessionIdRef.current
    if (!attempt || attempt.stopped || !id) return
    writeTurnDraft(
      id,
      [attempt.text, queuedMessageRef.current ?? '', boxTextRef.current]
        .map((part) => part.trim())
        .filter((part) => part !== '')
        .join(' '),
    )
    if (!unmounting) {
      draftActiveRef.current = true
      _sendCancel(attempt.turnId)
      _turnWasStopped(attempt)
      return
    }
    // Marked to outlive the page (api.cancelTurn), so it still goes out.
    void api.cancelTurn(id, attempt.turnId)
    attempt.stopped = true
    turnAttemptRef.current = null
    attempt.abort.abort()
    attempt.release()
  }

  /** The reply box says what is in it. While a draft is kept, the draft follows. */
  function handleBoxText(text: string) {
    boxTextRef.current = text
    const id = sessionIdRef.current
    if (!draftActiveRef.current || !id) return
    if (text.trim() === '') {
      // Sent, or cleared by the player: either way it is no longer unsent words.
      clearTurnDraft(id)
      draftActiveRef.current = false
    } else {
      writeTurnDraft(id, text)
    }
  }

  function handleBargeIn() {
    if (!ttsEnabledRef.current || !voiceTimingPrefs.bargeInEnabled) return
    const isTtsActive = ttsPlayingRef.current !== null || ttsHoldTimerRef.current !== null
    // Reset the flag on every recording start so it always reflects whether THIS
    // recording began during NPC playback. Otherwise a barge-in the player then
    // discards or re-records in transcript review would leave the flag set and be
    // mis-attributed to a later, non-interrupting turn — over-counting
    // interruption_count in the debrief.
    bargedInRef.current = isTtsActive
    if (!isTtsActive) return
    // Talking over the NPC is the real barge-in — reaching this line means TTS
    // was actually playing, not merely that voice mode is on.
    if (!bargeInGrantedRef.current) {
      bargeInGrantedRef.current = true
      void unlock(SteamAchievement.BARGE_IN)
    }
    _fadeTtsOut(180, () => {
      ttsQueueRef.current = []
    })
  }

  // Resume (issue #501 §1): with no router state — after a trip to Settings, a
  // reload, or a relaunch — read the setup back from the session convsim-core
  // already holds. Best effort: the conversation itself still works from the
  // defaults if this fails.
  const hasRouteState = routeState != null
  useEffect(() => {
    if (!sessionId || hasRouteState) return
    let cancelled = false
    void api.getSession(sessionId).then((r) => {
      if (!cancelled && r.ok) setServerSetup(r.data.setup)
    })
    return () => { cancelled = true }
  }, [sessionId, hasRouteState])

  // Fetch scenario for NPC panel and scene card — best effort
  useEffect(() => {
    if (!scenarioId) return
    let cancelled = false
    api.getScenario(scenarioId).then(
      (r) => { if (!cancelled && r.ok) setScenario(r.data) },
    )
    return () => { cancelled = true }
  }, [scenarioId])

  // Start session
  useEffect(() => {
    if (!sessionId) return
    let cancelled = false

    mark('session_start')
    void (async () => {
      const startResult = await api.startSession(sessionId)
      if (cancelled) return
      if (!startResult.ok) {
        // A 409 / INVALID_TRANSITION means the session was already started
        // (dev-mode double mount, or a page reload). That is fully
        // recoverable: rehydrate the transcript (opening + any prior turns)
        // and continue silently. Showing an error card here put a scary red
        // "Request failed" banner over a perfectly working conversation and
        // dropped Alex's opening message on the floor.
        const e = startResult.error
        const alreadyStarted =
          e.status === 409 || e.message.includes('INVALID_TRANSITION')
        if (alreadyStarted) {
          const tr = await api.getSessionTranscript(sessionId)
          if (cancelled) return
          const hydrated = tr.ok && tr.data.turns.length > 0
          if (hydrated) {
            _hydrateTurnsFromServer(tr.data.turns)
            _checkDeepConversation()
          }
          const lastState = tr.ok
            ? tr.data.turns[tr.data.turns.length - 1]?.flow_state_after
            : null
          setSessionState(lastState ?? 'PlayerTurnListening')
          setPhase('active')
          // Meter values only ever arrived with a turn, so a resumed session
          // came back with the meters missing entirely until the player sent
          // another message — on the very screen whose opening line says
          // "above this conversation you'll see two meters" (issue #501 §1).
          // After setPhase so a slow or failing read never holds up the input.
          const sr = await api.getSession(sessionId)
          if (!cancelled && sr.ok) {
            if (sr.data.visible_state) {
              setStateVars({ ...sr.data.visible_state })
            }
            // The rules' standing is read back the same way, so a resumed
            // negotiation shows the figures it had reached.
            _applyLogicView(sr.data.logic)
            // A session started with transcript saving off answers the
            // transcript endpoint with no rows, always, so there is nothing to
            // count the resumed turns from and the labels would restart at
            // "Turn 1" over a session the server is several turns into — the
            // debrief-says-3-transcript-says-1 mismatch of issue #501 §4, back
            // again on the screen resume was added for. `turn_count` is the
            // same whole-turn number the labels, `max_turns` and the debrief
            // all use. Skipped once the player has sent a message, which owns
            // the counter from then on, so a slow read cannot renumber a turn
            // already in flight.
            if (!hydrated && gameTurnRef.current === 0 && rowCountRef.current === 0) {
              gameTurnRef.current = sr.data.turn_count ?? 0
              _checkDeepConversation()
            }
          }
        } else {
          setError(e)
          setPhase('error')
        }
        return
      }
      const startData = startResult.data
      recordInterval('session_start_ms', 'session_start')
      const opening = startData.events.find((e) => e.event_type === 'npc_opening')
      if (opening) {
        const uid = ++turnUidRef.current
        rowCountRef.current = 1
        gameTurnRef.current = 0
        setTurns([
          {
            id: uid,
            role: 'npc_opening',
            content: opening.payload['content'] as string,
            emotion: opening.payload['emotion'] as string | undefined,
            // Turn 0: the opening precedes the first exchange, so it is labelled
            // "Opening" rather than consuming a turn number (issue #501 §4).
            turnNum: 0,
          },
        ])
        if (devMode) {
          setDebugEntries([
            {
              turnId: uid,
              role: 'npc_opening',
              rawPayload: opening.payload,
              appliedDelta: {},
            },
          ])
        }
      }
      // Count the session against its input mode exactly once, at the start
      // boundary the Steam framework documents. A count only — which scenario,
      // language, or NPC is involved never leaves the device.
      if (!modeStatCountedRef.current) {
        modeStatCountedRef.current = true
        void incrementStat(
          inputModeRef.current === 'text-only'
            ? SteamStat.TEXT_MODE_SESSIONS
            : SteamStat.VOICE_MODE_SESSIONS,
        )
      }
      // The opening line, spoken.
      _enqueueTtsFromResponse(startData.events)
      setSessionState(startData.state)
      const openingVisible = opening?.payload['visible_state']
      if (openingVisible && typeof openingVisible === 'object') {
        setStateVars({ ...(openingVisible as Record<string, number>) })
      }
      // Where the rules start: the figure the other side opens at, and
      // everything that counts, not yet done.
      _applyLogicView(opening?.payload['logic'])
      setPhase('active')
    })()

    return () => {
      cancelled = true
    }
    // _enqueueTtsFromResponse is a ref-only helper, like _enqueueTtsChunk in
    // the socket effect below; starting the session must not re-run because a
    // render made a new copy of it.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessionId, devMode, mark, recordInterval, incrementStat])

  // WebSocket connection — best effort; REST fallback continues to work
  useEffect(() => {
    if (!sessionId) return

    let conn: ReturnType<typeof api.connectSession> | null = null
    try {
      conn = api.connectSession(sessionId, (event: WsEvent) => {
        switch (event.type) {
          case 'session.state':
            setSessionState(event.payload.state)
            if (event.payload.state_vars) {
              setStateVars((prev) => ({ ...prev, ...event.payload.state_vars! }))
            }
            _applyLogicView(event.payload.logic)
            break
          case 'turn.progress':
            if (phaseRef.current === 'submitting') {
              setTurnProgress({
                stage: event.payload.stage,
                prompt: event.payload.prompt,
                outputTokens: event.payload.output_tokens,
                elapsedMs: event.payload.elapsed_ms,
                receivedAtMs: Date.now() - waitStartedAtRef.current,
              })
              // The core is working on this turn: give the request its full
              // deadline again rather than starting to poll for a reply that
              // is demonstrably still being written.
              deadlineArmRef.current?.()
            }
            break
          case 'turn.stopped': {
            // The reply was stopped and nothing of the turn was saved (issue
            // #540). When this screen stopped it, everything is already put
            // right; when the core did (the session ended, or nobody was
            // left waiting) or another window did, it is put right now, the
            // same way and as quietly.
            const attempt = turnAttemptRef.current
            const stoppedId = event.payload.turn_id
            if (attempt && !attempt.stopped && (stoppedId === null || stoppedId === attempt.turnId)) {
              _turnWasStopped(attempt)
            }
            // Nothing more of that reply is coming: what arrives from here
            // belongs to the next turn.
            discardStreamRef.current = false
            break
          }
          case 'npc.token':
            // A word of a reply that was stopped here, still on its way when
            // the core was told: it is not shown.
            if (discardStreamRef.current) break
            // One checked sentence of the line (issue #538): nothing shown
            // here is ever withdrawn.
            if (!firstTokenMarkedRef.current) {
              firstTokenMarkedRef.current = true
              recordInterval('first_token_ms', 'turn_submit')
            }
            streamingRef.current += event.payload.text
            setStreamingText(streamingRef.current)
            break
          case 'npc.final':
            if (discardStreamRef.current) break
            // The spoken line is complete; the turn's bookkeeping (emotion,
            // state change, flags) is still being written and arrives on
            // scenario.state_delta at commit (issue #538). Older servers sent
            // those fields here, so they are applied when present.
            if (event.payload.emotion !== undefined) setNpcEmotion(event.payload.emotion)
            streamingRef.current = ''
            setStreamingText('')
            // During an active turn submission, commit the NPC response immediately
            // so the transcript is populated as soon as streaming finishes rather
            // than waiting for the REST round-trip to complete.
            if (phaseRef.current === 'submitting' && !npcTurnCommittedRef.current) {
              npcTurnCommittedRef.current = true
              const { content, emotion: npcEmotion, state_delta, event_flags } = event.payload
              const flags = event_flags ?? []
              rowCountRef.current += 1
              const rowId = ++turnUidRef.current
              streamedRowIdRef.current = rowId
              setTurns((prev) => [
                ...prev,
                {
                  id: rowId,
                  role: 'npc',
                  content,
                  emotion: npcEmotion && npcEmotion !== 'neutral' ? npcEmotion : undefined,
                  eventFlags: flags.length > 0 ? flags : undefined,
                  // The reply closes the turn the player's message opened, so
                  // it shares that number rather than taking a new one.
                  turnNum: gameTurnRef.current,
                },
              ])
              if (Object.keys(state_delta ?? {}).length > 0) {
                setStateVars((prev) => {
                  const next = { ...prev }
                  for (const [k, d] of Object.entries(state_delta ?? {})) {
                    if (k in next) next[k] = Math.max(0, Math.min(100, next[k] + d))
                  }
                  return next
                })
              }
              if (flags.length > 0) {
                setAllEventFlags((prev) => [...prev, ...flags])
              }
              // Let the player get ahead: the whole line is on screen, so the
              // reply box works again while the core finishes the turn.
              lineCompleteRef.current = true
              setLineComplete(true)
              // Its last sentence is still to be announced and spoken.
              _replyVoiceSettlesSoon()
            }
            break
          case 'scenario.state_delta':
            // Where the rules stand after this turn. A whole standing, not a
            // change, so it is taken whenever it arrives.
            _applyLogicView(event.payload.logic)
            // The commit (issue #538): the authoritative meters, and the
            // emotion and flags that belong on the row npc.final committed.
            if (phaseRef.current === 'submitting') {
              _applyTurnCommit({
                visibleState: event.payload.state_vars,
                delta: event.payload.delta,
                emotion: event.payload.emotion,
                flags: event.payload.event_flags ?? [],
                triggered: event.payload.triggered_scenario_events ?? [],
                labels: event.payload.scenario_event_labels,
                endingType: event.payload.ending_type ?? null,
              })
            }
            break
          case 'scenario.event':
            if (event.payload.flags.length > 0) {
              setBanners((prev) => [
                ...prev,
                {
                  id: ++bannerUidRef.current,
                  kind: 'event',
                  flags: event.payload.flags,
                },
              ])
            }
            break
          case 'safety.redirect':
            setBanners((prev) => [
              ...prev,
              { id: ++bannerUidRef.current, kind: 'safety', text: event.payload.reason },
            ])
            break
          case 'tts.audio_chunk':
            // Nor is a sentence of a stopped reply spoken.
            if (discardStreamRef.current) break
            if (event.payload.audio_path) {
              _enqueueStreamedSentence(event.payload.audio_path, event.payload.thinking_pause_ms)
            } else if (event.payload.cache_path) {
              _enqueueTtsChunk(
                event.payload.cache_path,
                event.payload.thinking_pause_ms,
              )
            }
            break
          case 'stt.partial':
          case 'stt.final':
            // STT streaming events — handled by VoiceInput via REST; these WS events
            // are emitted by future streaming STT backends and are safe to ignore here.
            break
        }
      }, { onStatus: (status) => setSocketOpen(status === 'open') })
      connRef.current = conn
    } catch {
      // WS unavailable — REST-only mode
    }

    return () => {
      if (connRef.current === conn) connRef.current = null
      conn?.close()
    }
    // _enqueueTtsChunk is a ref-only helper; the WS connection must not be
    // torn down and re-established on every render, so it is deliberately
    // excluded from the dependency array.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessionId, recordInterval])

  // Recompute this turn's meter movement whenever the meters change.
  useEffect(() => {
    const baseline = turnBaselineRef.current
    // The first snapshot is where the meters start, not a change from anything.
    if (baseline === null) {
      turnBaselineRef.current = stateVars
      return
    }
    const moved: Record<string, number> = {}
    for (const [key, value] of Object.entries(stateVars)) {
      const was = baseline[key]
      if (was !== undefined && was !== value) moved[key] = value - was
    }
    setStateDeltas(moved)
  }, [stateVars])

  // Auto-scroll transcript
  useEffect(() => {
    const el = transcriptRef.current
    if (el && typeof el.scrollTo === 'function') {
      el.scrollTo(0, el.scrollHeight)
    }
  }, [turns, streamingText])

  // The page follows the conversation. As lines arrive and the place where
  // you answer changes height, the page stays scrolled to its end, so a
  // player who is talking, not scrolling, has the newest line and whose turn
  // it is on screen. Scrolling up to look at something lets go of it;
  // scrolling back to the end takes hold again. Where the page fits its
  // window there is nothing to scroll and this does nothing.
  useEffect(() => {
    const page = pageRef.current
    if (!page || typeof ResizeObserver === 'undefined') return
    const end = () => document.documentElement.scrollHeight - window.innerHeight
    const onScroll = () => {
      pageHeldRef.current = end() - window.scrollY <= PAGE_END_SLACK_PX
    }
    const follow = () => {
      if (pageHeldRef.current && end() > window.scrollY) window.scrollTo(0, end())
    }
    const observer = new ResizeObserver(follow)
    observer.observe(page)
    window.addEventListener('scroll', onScroll, { passive: true })
    window.addEventListener('resize', follow)
    return () => {
      observer.disconnect()
      window.removeEventListener('scroll', onScroll)
      window.removeEventListener('resize', follow)
    }
  }, [])

  /**
   * Reconcile the transcript with convsim-core after a turn deadline expires.
   *
   * This is the older way of asking, kept for a core that cannot be asked for
   * a turn by its id (see _awaitServerTurnAfterDeadline).
   *
   * The core commits the player turn and the NPC reply in one transaction
   * before it answers the request, so a reply that lands just after the
   * deadline is a reply the session already holds. Reporting a timeout there
   * both hid a finished turn and left the view one turn behind the session the
   * core was actually running — the bug in issue #489, where a 62 s turn missed
   * a 60 s deadline by two seconds.
   *
   * State meters are not refreshed here (the transcript carries no variable
   * snapshot); the next turn's `visible_state` is authoritative and restores
   * them.
   *
   * Returns 'adopted' when the turn is complete and the caller must not report
   * an error, 'pending' when the server has nothing yet and asking again later
   * could still succeed, and 'unavailable' when the transcript will never be
   * able to answer, so there is no point asking it again.
   */
  async function _adoptServerTurnAfterDeadline(): Promise<ReconcileOutcome> {
    const tr = await api.getSessionTranscript(sessionId!)
    // A failed fetch says nothing either way — core may be briefly busy — so
    // keep asking rather than turning a transient blip into a lost turn.
    if (!tr.ok) return 'pending'
    // A session started with transcript saving off answers this endpoint with no
    // turns, always, so asking it again is pure waste. The caller still waits on
    // the request itself: the core commits the turn either way, and only the
    // transcript *endpoint* is withheld.
    if (!tr.data.transcript_saved) return 'unavailable'
    const serverTurns = tr.data.turns
    const last = serverTurns[serverTurns.length - 1]
    // rowCountRef counts every row this view holds, the optimistic player turn
    // included, so the reply only landed if the server is ahead of that.
    if (!last || last.role !== 'npc' || serverTurns.length <= rowCountRef.current) return 'pending'

    _hydrateTurnsFromServer(serverTurns)
    _checkDeepConversation()
    setNpcEmotion(last.emotion ?? null)
    npcTurnCommittedRef.current = true
    streamingRef.current = ''
    setStreamingText('')
    recordInterval('full_response_ms', 'turn_submit')
    const flowState = last.flow_state_after ?? 'PlayerTurnListening'
    setSessionState(flowState)
    setPhase(isFinishedFlowState(flowState) ? 'ended' : 'active')
    return 'adopted'
  }

  /**
   * Keep reconciling past the deadline until the turn lands or we give up.
   *
   * The deadline is not evidence that the turn failed — the core's own budget
   * runs past it (see TURN_RECONCILE_INTERVAL_MS): it allows 180 s of engine
   * silence and then a full reply, which hardware slower than the machine in
   * issue #489 genuinely takes. Failing there would reintroduce the reported
   * bug at a longer timescale: a turn the session holds, reported as lost and
   * rolled back. So the deadline only starts the asking; a verdict waits for
   * the core to give one, or for TURN_ABANDON_MS, by which point nothing the
   * core permits can still be running and the request itself must be wedged.
   *
   * The core is asked for the turn by the id it was sent with (issue #541),
   * and it answers one of three things. `committed`: the turn is saved, and
   * here is its stored result, which the caller applies exactly as it would
   * the request's own answer (state change, ending, rules). `in_flight`: it
   * is still being written, so keep waiting. `unknown`: it holds no such
   * turn and is writing none, so nothing was saved and the player can send
   * the message again.
   *
   * A core from before that question existed answers it 404 or 405. For that
   * core alone the older way stands: the transcript is read and compared by
   * row count, and a reply the stream put on screen counts as landed.
   *
   * `request` is the submitTurn call the deadline raced, still in flight. Its
   * own answer outranks anything else, so the loop stops the moment it lands
   * and hands the verdict back to the caller: a real failure (the core's own
   * 504 TURN_TIMEOUT, or a 503 for an unreachable engine) names its cause
   * instead of being replaced by a vaguer "took too long" minutes later.
   */
  async function _awaitServerTurnAfterDeadline(
    attempt: TurnAttempt,
    request: Promise<ApiResult<TurnResponse>>,
    hasAnswered: () => boolean,
    stopped: Promise<unknown>,
  ): Promise<DeadlineVerdict> {
    // Who can still be asked: the core by the turn's id, an older core's
    // transcript, or nobody. Whoever it is, the wait on the request goes on:
    // convsim-core commits the turn whether or not the session saves a
    // transcript, so giving up early there would roll back a turn the session
    // holds — issue #489 again, at the five-minute mark.
    let ask: 'id' | 'transcript' | 'nobody' = 'id'
    const cutShort = () => !mountedRef.current || hasAnswered() || attempt.stopped
    while (!cutShort()) {
      if (ask === 'id') {
        const found = await api.getTurn(sessionId!, attempt.turnId)
        if (cutShort()) break
        if (found.ok) {
          if (found.data.status === 'committed' && found.data.response) {
            return { kind: 'committed', response: found.data.response }
          }
          if (found.data.status === 'unknown') return { kind: 'nothing-saved' }
          // in_flight: the core is still working on it.
        } else if (found.error.status === 404 || found.error.status === 405) {
          ask = 'transcript'
        }
        // Any other failure says nothing either way — the core may be briefly
        // busy — so it is asked again on the next round.
      }
      if (ask !== 'id') {
        // A WebSocket npc.final may already have put the reply on screen, in which
        // case the turn is done. rowCountRef counts that NPC row too, so the
        // transcript comparison could never see the server pull ahead: left to the
        // loop this would poll to the ceiling and then report a timeout over a
        // reply the player is looking at.
        if (npcTurnCommittedRef.current) {
          setPhase(isFinishedFlowState(sessionStateRef.current) ? 'ended' : 'active')
          // The stream put the turn on screen and the caller returns on
          // `adopted`, so this exit has to count it itself.
          _checkDeepConversation()
          return { kind: 'adopted' }
        }
        if (ask === 'transcript') {
          const outcome = await _adoptServerTurnAfterDeadline()
          if (outcome === 'adopted') return { kind: 'adopted' }
          if (outcome === 'unavailable') ask = 'nobody'
        }
      }
      if (cutShort()) break
      if (Date.now() - waitStartedAtRef.current >= TURN_ABANDON_MS) break
      // Wake on whichever comes first: the next scheduled re-check, the request
      // finally answering, the reply being stopped, or unmount releasing the wait.
      await Promise.race([
        new Promise<void>((resolve) => {
          reconcileWakeRef.current = resolve
          reconcileTimerRef.current = setTimeout(resolve, TURN_RECONCILE_INTERVAL_MS)
        }),
        request,
        stopped,
      ])
      if (reconcileTimerRef.current) clearTimeout(reconcileTimerRef.current)
      reconcileWakeRef.current = null
    }
    return { kind: 'undecided' }
  }

  // `fromHandsFree` is set for a line the hands-free loop sent. Its microphone
  // was off for the whole of the character's reply, so such a line is never a
  // barge-in, whatever an earlier push-to-talk recording left behind.
  async function handleSubmit(text: string, fromHandsFree = false) {
    if (!text) return
    const currentPhase = phaseRef.current
    if (currentPhase === 'submitting' && lineCompleteRef.current) {
      // The line is on screen but the turn has not committed: hold the
      // message and send it the moment it does (issue #538). Only one can be
      // queued; a second replaces it, so the player's latest words win.
      queuedMessageRef.current = text
      setQueuedMessage(text)
      return
    }
    if (currentPhase !== 'active') return

    // One id per message (issue #541). The same words sent again after a
    // failure, from the error card or from the box they were put back in, are
    // the same message and keep the id: the core joins them to the turn if it
    // is still being written, answers from its record if the turn was saved
    // after all, and otherwise writes the reply afresh. Never twice.
    const again = failedTurnRef.current !== null && failedTurnRef.current.text === text ? failedTurnRef.current : null
    const turnId = again?.turnId ?? newTurnId()
    failedTurnRef.current = null
    setFailedTurn(null)
    // Where the keyboard is now is where it goes back to when the turn ends.
    focusBeforeTurnRef.current = document.activeElement instanceof HTMLElement ? document.activeElement : null
    wordsReturnedRef.current = false
    setStopNotice(null)

    // Capture any pending STT metadata before resetting it (set synchronously by onRawStt).
    const rawSttMeta = pendingRawSttRef.current
    pendingRawSttRef.current = null

    // Add the player turn immediately so it appears before the NPC response
    // regardless of whether the NPC turn is committed by WebSocket or REST.
    const playerTurnId = ++turnUidRef.current
    // The player's message opens a new whole turn; the NPC's reply will close
    // it under the same number (issue #501 §4).
    const playerTurnNum = ++gameTurnRef.current
    // Every meter movement from here belongs to this turn, however many
    // snapshots arrive to report it.
    turnBaselineRef.current = stateVars
    setStateDeltas({})
    rowCountRef.current += 1
    setTurns((prev) => [
      ...prev,
      {
        id: playerTurnId,
        role: 'player',
        content: text,
        turnNum: playerTurnNum,
      },
    ])

    if (devMode) {
      const playerDebugEntry: DebugTurnEntry = {
        turnId: playerTurnId,
        role: 'player',
        rawPayload: { content: text },
        ...(rawSttMeta && rawSttMeta.rawTranscript !== rawSttMeta.finalTranscript
          ? { rawStt: rawSttMeta.rawTranscript }
          : {}),
      }
      setDebugEntries((prev) => [...prev, playerDebugEntry])
    }

    // Capture barge-in state and reset for next turn. A second try says what
    // the first did: it is the same message.
    const didBargeIn = again ? again.bargedIn : bargedInRef.current && !fromHandsFree
    bargedInRef.current = false

    _stopTtsPlayback()
    // A new turn: its reply is spoken afresh, whatever became of the last one's voice.
    ttsGaveUpRef.current = false
    setVoiceStopped(false)
    _expectReplyVoice()
    setReturnedText(null)
    setPhase('submitting')
    phaseRef.current = 'submitting'
    setError(null)
    streamingRef.current = ''
    setStreamingText('')
    npcTurnCommittedRef.current = false
    firstTokenMarkedRef.current = false
    lineCompleteRef.current = false
    setLineComplete(false)
    commitAppliedRef.current = false
    streamedRowIdRef.current = null
    setTurnProgress(null)

    mark('turn_submit')
    ttsAwaitingFirstAudioRef.current = true

    // Drives the staged "this is taking a while" notice while the turn is out.
    _startWaitClock()

    // The turn, for as long as it is on its way. Stop, "End session" and
    // leaving the screen all act on this (issue #540).
    let release: () => void = () => {}
    const stopped = new Promise<void>((resolve) => {
      release = resolve
    })
    const attempt: TurnAttempt = {
      turnId,
      text,
      bargedIn: didBargeIn,
      playerRowId: playerTurnId,
      abort: new AbortController(),
      stopped: false,
      sent: false,
      release,
      audioUrls: [],
      heardBefore: again?.heard ?? [],
    }
    turnAttemptRef.current = attempt

    // Wrap the API call with a deadline so the UI is never stuck indefinitely on a
    // request that will never answer. Expiry hands over to the reconcile loop
    // below rather than failing the turn outright, and the request itself is kept
    // so its real answer is still honoured if it lands after the deadline.
    const send = (): Promise<ApiResult<TurnResponse>> => {
      // From here what arrives on the socket is this turn's, not a stopped one's.
      discardStreamRef.current = false
      attempt.sent = true
      sendsRef.current += 1
      return api.submitTurn(sessionId!, text, didBargeIn, { turnId, signal: attempt.abort.signal })
    }
    // A reply was stopped a moment ago and the core has not yet said so: this
    // message goes out once it has (see CANCEL_SETTLE_MS). If it is itself
    // stopped before then, it is never sent at all.
    const settling = cancelSettlingRef.current
    const request: Promise<ApiResult<TurnResponse>> =
      settling === null ? send() : settling.then(() => (attempt.stopped ? NEVER_SENT : send()))
    const late: { result: ApiResult<TurnResponse> | null } = { result: null }
    void request.then((r) => {
      late.result = r
    })

    let deadlineExpired = false
    const raced = await Promise.race([
      request,
      stopped.then(() => NEVER_SENT),
      new Promise<ApiResult<TurnResponse>>((resolve) => {
        // Armed once here and again on every turn.progress event: while the
        // core reports stages the turn is alive, and the deadline measures
        // silence, not work (issue #538).
        const arm = () => {
          if (turnTimeoutRef.current) clearTimeout(turnTimeoutRef.current)
          turnTimeoutRef.current = setTimeout(() => {
            deadlineExpired = true
            resolve(GAVE_UP_WAITING)
          }, TURN_TIMEOUT_MS)
        }
        deadlineArmRef.current = arm
        arm()
      }),
    ])
    // Stopped (issue #540). Everything was put right where it was stopped, and
    // the player may already be on their next message: nothing here is touched.
    if (attempt.stopped) return
    let result = raced
    deadlineArmRef.current = null
    if (turnTimeoutRef.current) clearTimeout(turnTimeoutRef.current)

    // The reply was found by asking the core after the deadline, not delivered
    // by the request; and whether the core has said nothing of the turn exists.
    let foundByAsking = false
    let nothingSaved = false
    if (!result.ok && deadlineExpired) {
      // The deadline expiring says nothing about whether the turn failed:
      // convsim-core commits the player turn and the NPC reply in one
      // transaction *before* it answers the request, so ask the server what it
      // actually has before declaring the turn lost (issue #489). The wait clock
      // keeps running through this, so the player still sees a live "still
      // waiting" notice rather than a screen that goes quiet.
      const verdict = await _awaitServerTurnAfterDeadline(attempt, request, () => late.result !== null, stopped)
      if (attempt.stopped) return
      if (verdict.kind === 'adopted') {
        turnAttemptRef.current = null
        // No response to carry audio: what was spoken came over the socket.
        _replyVoiceSettled()
        // Nor to carry where the rules now stand. The socket normally has;
        // where it has not, the session itself is asked.
        void _refreshLogicView()
        // Deliberately not timed: the reply was found by polling, so the wait
        // measures when the screen *noticed* the turn (and, if the request was
        // wedged, nothing about the model at all). Feeding that to the estimate
        // would quote minutes for turns that take seconds.
        _stopWaitClock()
        // The turn did land, though, and the core recorded its timing: count
        // it, so the measured speeds are read again and "Your turn." is
        // announced, as they are for a reply the request itself delivered.
        setTurnsLanded((n) => n + 1)
        return
      }
      if (verdict.kind === 'committed') {
        // The core holds the turn. Its stored result takes the normal commit
        // path below, exactly as the request's own answer would have: state
        // change, ending and rules intact (issue #541).
        result = { ok: true, data: verdict.response }
        foundByAsking = true
      } else if (late.result !== null) {
        // The request answered while the screen was asking. That answer replaces
        // the deadline's placeholder: a late reply takes the normal commit path
        // below with its state delta and ending type intact, and a real failure
        // reports its own cause now instead of a vague timeout at the ceiling.
        result = late.result
      } else if (verdict.kind === 'nothing-saved') {
        // The core holds no such turn and is writing none. The wait ends as a
        // reply that took too long, which the player can send again.
        nothingSaved = true
      }
    }
    // Read the clock before stopping it: a finished turn is the one measurement
    // the next turn's estimate can be built from.
    const waitedMs = Date.now() - waitStartedAtRef.current
    _stopWaitClock()

    if (!result.ok) {
      if (result.error.kind === 'http-error' && result.error.code === 'TURN_STOPPED') {
        // Stopped, and not from here: the session was ended, nobody was left
        // waiting, or another window stopped it. Handled as Stop is, and as
        // quietly: it is not a failure (issue #540).
        _turnWasStopped(attempt)
        return
      }
      turnAttemptRef.current = null
      setError(result.error)
      // A queued message is not sent into a failed turn; it goes back to the
      // player as the box's text rather than vanishing. Left queued it would
      // never be sent, and the hands-free microphone stays off for as long
      // as a message is queued.
      const unsent = queuedMessageRef.current
      queuedMessageRef.current = null
      setQueuedMessage(null)
      // Nothing of the turn exists when the core has said so itself: its
      // answer was a reply that timed out or a model it cannot reach, or it
      // was asked for the turn and holds none. Otherwise a reply the socket
      // put on screen is taken for a turn that happened, as before.
      const turnDidNotHappen = nothingSaved || turnLeftNothing(result.error) || !npcTurnCommittedRef.current
      if (turnDidNotHappen) {
        // Take the player's row back with whatever of the reply was on screen,
        // so a retry doesn't leave an orphaned failed message or skip a turn
        // number, and put their words back where they typed them (issue
        // #541). Sent again, they are the same turn.
        const heard = [...attempt.heardBefore, ...attempt.audioUrls]
        _takeTurnBack(attempt)
        _returnWords([text, unsent])
        const failed: FailedTurn = { turnId, text, bargedIn: didBargeIn, heard }
        failedTurnRef.current = failed
        setFailedTurn(failed)
      } else {
        // The NPC already answered over the WebSocket, so the player turn
        // stays in the transcript even though the REST call reported an error.
        _checkDeepConversation()
        // Discard any partial streamed tokens so a failed turn doesn't leave a
        // phantom "Responding…" bubble alongside the error.
        streamingRef.current = ''
        setStreamingText('')
        setTurnProgress(null)
        lineCompleteRef.current = false
        setLineComplete(false)
        _returnWords([unsent])
      }
      _replyVoiceSettled()
      // The hands-free loop holds spoken words the same way, and is told the
      // same thing: the turn they were waiting for failed.
      setTurnFailures((n) => n + 1)
      setPhase('active')
      phaseRef.current = 'active'
      return
    }
    turnAttemptRef.current = null
    _commitTurn(result.data, {
      stored: foundByAsking || result.data.replayed === true,
      waitedMs,
      heardBefore: attempt.heardBefore,
      speak: true,
    })
  }

  /**
   * Put a turn the core has saved on the screen: the reply, the state change,
   * the ending and where the rules stand. The player's row is already there.
   *
   * `stored` marks a stored result: the core already held this turn, and
   * nothing was written for this request (a second try at a turn that had
   * been saved after all, one found by asking after the deadline, or one
   * that was saved before Stop reached the core). It is the turn itself and
   * is applied as one, but it is not a second turn, and the wait was not its
   * writing: it is not timed, and sentences of it the player has already
   * heard (`heardBefore`) are not spoken again. `speak` false speaks none of
   * it: the player asked for the reply to stop.
   */
  function _commitTurn(
    turnData: TurnResponse,
    how: { stored: boolean; waitedMs: number; heardBefore: string[]; speak: boolean },
  ) {
    _checkDeepConversation()
    const storedResult = how.stored
    const waitedMs = how.waitedMs
    if (storedResult) {
      for (const url of how.heardBefore) ttsQueuedUrlsRef.current.add(url)
    } else {
      _learnTurnDuration(waitedMs)
    }
    setTurnsLanded((n) => n + 1)

    if (!storedResult && !firstTokenMarkedRef.current) {
      recordInterval('first_token_ms', 'turn_submit')
      firstTokenMarkedRef.current = true
    }
    if (!storedResult) recordInterval('full_response_ms', 'turn_submit')

    const npcEvent = turnData.events.find((e) => e.event_type === 'npc_turn')

    // The reply, spoken. Not gated on the commit guard below either: the text
    // may have arrived by socket, the audio only ever arrives here. A stored
    // result takes no thinking pause: the reply is not being thought of now.
    if (how.speak) {
      _enqueueTtsFromResponse(turnData.events, storedResult ? Number.POSITIVE_INFINITY : waitedMs)
    }
    _replyVoiceSettled()

    // Outside the commit guard below: the reply itself may already be on screen
    // from the socket, but the scenario events it fired only ever travel on
    // this payload.
    const firedEvents = npcEvent?.payload['triggered_scenario_events']
    if (Array.isArray(firedEvents)) {
      announceScenarioEvents(
        firedEvents as string[],
        npcEvent?.payload['scenario_event_labels'] as Record<string, string> | undefined,
      )
    }

    if (npcEvent) {
      const payload = npcEvent.payload
      // Where the rules stand after this turn. Not behind the commit guard:
      // the socket may not have delivered it, and it is the same either way.
      _applyLogicView(payload['logic'])
      const delta = (payload['state_delta'] ?? {}) as Record<string, number>
      const flags = (payload['event_flags'] ?? []) as string[]
      const emotion = payload['emotion'] as string | undefined

      // Only add the transcript row from REST if the WebSocket npc.final handler
      // has not already done so (to avoid duplicate transcript entries). The
      // turn's state is applied either way: the socket-first path used to skip
      // the REST response's snapshot entirely (issue #538).
      if (!npcTurnCommittedRef.current) {
        npcTurnCommittedRef.current = true
        const uid = ++turnUidRef.current
        rowCountRef.current += 1
        streamedRowIdRef.current = null
        setTurns((prev) => [
          ...prev,
          {
            id: uid,
            role: 'npc',
            content: payload['content'] as string,
            emotion: emotion !== 'neutral' ? emotion : undefined,
            eventFlags: flags.length > 0 ? flags : undefined,
            // Closes the turn the player's message opened.
            turnNum: gameTurnRef.current,
          },
        ])

        if (devMode) {
          // Split the model's requested delta into entries that target tracked
          // state variables (applied) and entries for unknown variables that the
          // reducer below silently drops (rejected) — surfacing model drift.
          const appliedDelta: Record<string, number> = {}
          const rejectedDelta: Record<string, number> = {}
          for (const [k, d] of Object.entries(delta)) {
            if (k in BASELINE_STATE_VARS) appliedDelta[k] = d
            else rejectedDelta[k] = d
          }
          setDebugEntries((prev) => [
            ...prev,
            { turnId: uid, role: 'npc', rawPayload: payload, appliedDelta, rejectedDelta },
          ])
        }
      } else {
        // The line was shown from the socket as it was written. When the
        // conversation ended on it with a question, the engine added a closing
        // line after it (issue #586), which only this response carries.
        const closing = payload['closing_line']
        const stored = payload['content']
        const turnNum = gameTurnRef.current
        const replyRow = (rows: TurnEntry[]) => {
          for (let i = rows.length - 1; i >= 0; i--) {
            if (rows[i].role === 'npc' && rows[i].turnNum === turnNum) return i
          }
          return -1
        }
        if (storedResult && typeof stored === 'string' && stored.trim() !== '') {
          // A stored result carries the whole line, closing line included, and
          // names no closing line apart from it. The row on screen is not
          // doubled; where the two differ, what was saved is what is shown.
          setTurns((prev) => {
            const at = replyRow(prev)
            if (at < 0 || prev[at].content === stored) return prev
            const next = prev.slice()
            next[at] = { ...prev[at], content: stored }
            return next
          })
        } else if (typeof closing === 'string' && closing.trim() !== '') {
          setTurns((prev) => {
            const at = replyRow(prev)
            if (at < 0 || prev[at].content.endsWith(closing)) return prev
            const next = prev.slice()
            next[at] = { ...prev[at], content: `${prev[at].content.trimEnd()} ${closing}` }
            return next
          })
        }
      }

      _applyTurnCommit({
        visibleState: payload['visible_state'] as Record<string, number> | undefined,
        delta,
        emotion,
        flags,
        // Already announced above, before the commit guard.
        triggered: [],
        endingType: (payload['ending_type'] as string | null | undefined) ?? null,
      })
    }

    setSessionState(turnData.state)
    streamingRef.current = ''
    setStreamingText('')
    setTurnProgress(null)
    lineCompleteRef.current = false
    setLineComplete(false)

    if (isFinishedFlowState(turnData.state)) {
      const npcPayload = npcEvent?.payload
      setEndingType((npcPayload?.['ending_type'] as string | null | undefined) ?? null)
      setPhase('ended')
      phaseRef.current = 'ended'
      // The conversation is over; a message queued for it has nowhere to go.
      queuedMessageRef.current = null
      setQueuedMessage(null)
    } else {
      setPhase('active')
      phaseRef.current = 'active'
      _flushQueuedMessage()
    }
  }

  /**
   * "Try again" on the error card (issue #541): the message that failed goes
   * out again as it was, under the id it had. It is in the reply box too,
   * where the failure put it, so the box is told to let go of it.
   */
  function handleTryAgain() {
    const failed = failedTurnRef.current
    if (!failed || phaseRef.current !== 'active') return
    withdrawnTextSeqRef.current += 1
    setWithdrawnText({ id: withdrawnTextSeqRef.current, text: failed.text })
    void handleSubmit(failed.text)
  }

  /**
   * "End session" was pressed. It works while a reply is being written too
   * (issue #540), but ending then throws that reply away, so the player is
   * asked first.
   */
  function requestEndSession() {
    if (phaseRef.current === 'submitting') {
      setConfirmingEnd(true)
      return
    }
    void handleEndSession()
  }

  /** "Keep going": the question goes, and the keyboard goes back to the button that asked it. */
  function dismissEndConfirm() {
    setConfirmingEnd(false)
    endButtonRef.current?.focus({ preventScroll: true })
  }

  async function handleEndSession() {
    const current = phaseRef.current
    if (current !== 'active' && current !== 'submitting') return
    setConfirmingEnd(false)
    // A reply still being written is discarded with the session. The core
    // stops it before it ends the session; it is stopped here as well, so
    // the screen is right at once and stays right if ending then fails. No
    // line about the message being back in the box: there may be no box.
    const attempt = turnAttemptRef.current
    if (attempt && !attempt.stopped) {
      _sendCancel(attempt.turnId)
      _turnWasStopped(attempt, false)
    }
    // "Try again" belongs to a turn's failure, not to this one.
    setFailedTurn(null)
    setPhase('ending')
    phaseRef.current = 'ending'
    setError(null)
    const endResult = await api.endSession(sessionId!)
    if (endResult.ok) {
      setSessionState(endResult.data.state)
      setEndingType(endResult.data.ending_type)
      setPhase('ended')
    } else {
      // Surface the failure and return to the active conversation rather than
      // leaving the UI stuck in the 'ending' (busy) phase.
      setError(endResult.error)
      setPhase('active')
    }
  }

  /**
   * Apply a committed turn's state change exactly once (issue #538).
   *
   * One turn can report its commit twice: the socket's scenario.state_delta
   * and the REST response both carry the meters, the emotion, the flags and
   * the ending. The meters and emotion are absolute values, so applying them
   * twice is harmless; the flags are appended, so they are not. Whichever
   * arrives first wins, and the row the socket committed from npc.final gets
   * the emotion and flags it did not have when the line closed.
   */
  function _applyTurnCommit(commit: {
    visibleState?: Record<string, number> | null
    delta?: Record<string, number> | null
    emotion?: string | null
    flags: string[]
    triggered: string[]
    labels?: Record<string, string>
    endingType: string | null
  }) {
    if (commit.triggered.length > 0) announceScenarioEvents(commit.triggered, commit.labels)
    if (commitAppliedRef.current) return
    commitAppliedRef.current = true
    const emotion = commit.emotion ?? undefined
    setNpcEmotion(emotion ?? null)
    const rowId = streamedRowIdRef.current
    if (rowId !== null) {
      setTurns((prev) =>
        prev.map((t) =>
          t.id === rowId
            ? {
                ...t,
                emotion: emotion && emotion !== 'neutral' ? emotion : undefined,
                eventFlags: commit.flags.length > 0 ? commit.flags : undefined,
              }
            : t,
        ),
      )
    }
    const visible = commit.visibleState
    if (visible && typeof visible === 'object' && Object.keys(visible).length > 0) {
      setStateVars({ ...visible })
    } else if (commit.delta && Object.keys(commit.delta).length > 0) {
      const delta = commit.delta
      setStateVars((prev) => {
        const next = { ...prev }
        for (const [k, d] of Object.entries(delta)) {
          if (k in next) next[k] = Math.max(0, Math.min(100, next[k] + d))
        }
        return next
      })
    }
    if (commit.flags.length > 0) setAllEventFlags((prev) => [...prev, ...commit.flags])
    if (commit.endingType) setEndingType(commit.endingType)
  }

  /** Send the message the player queued while the turn was committing (#538). */
  function _flushQueuedMessage() {
    const queued = queuedMessageRef.current
    if (!queued) return
    queuedMessageRef.current = null
    setQueuedMessage(null)
    void handleSubmit(queued)
  }

  /** Raise the "Something changed" note for scenario events that just fired.
   *
   *  The engine's own events — a meter crossing a threshold, a flag being set
   *  — arrive on the npc_turn payload as `triggered_scenario_events`, and
   *  nothing read them: the banner was fed only by the WebSocket
   *  `scenario.event` frame, which carries the NPC's self-declared
   *  `event_flags` and which convsim-core never sends at all. So the First
   *  Words tutorial crossed Engagement 60, fired `warm_moment`, and then told
   *  the player "you would have seen a short note above the transcript saying
   *  something changed" about a note that never appeared — the tutorial
   *  claiming something happened that did not, which is issue #501 §3.
   *
   *  `labels` is what the scenario's author says each one changed ("Ray
   *  respects how well prepared you are"). Without it the player is shown the
   *  event's id as words. */
  function announceScenarioEvents(ids: string[], labels?: Record<string, string>) {
    const fresh = ids.filter((id) => !announcedEventsRef.current.has(id))
    if (fresh.length === 0) return
    for (const id of fresh) announcedEventsRef.current.add(id)
    setBanners((prev) => [
      ...prev,
      { id: ++bannerUidRef.current, kind: 'event', flags: fresh, labels },
    ])
  }

  function dismissBanner(id: number) {
    setBanners((prev) => prev.filter((b) => b.id !== id))
  }

  // A queued message is normally sent, or handed back, by the request of the
  // turn it was queued behind, when that request answers (handleSubmit). One
  // ending never gets there: a reply the screen adopted after the request's
  // deadline, with the request itself still out. Nothing else would send the
  // message. It would sit under "Queued" for good, and the hands-free
  // microphone stays off for as long as a message is queued. So a message
  // still queued once the conversation is idle is sent here, and one left
  // over when the conversation is finished is dropped.
  useEffect(() => {
    if (queuedMessage === null) return
    if (phase === 'active') {
      _flushQueuedMessage()
    } else if (phase === 'ended' || phase === 'error') {
      queuedMessageRef.current = null
      setQueuedMessage(null)
    }
    // _flushQueuedMessage is remade on every render and reads only refs and
    // this render's state; the effect must run on the two values it watches.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [phase, queuedMessage])

  // The question "End session" asked was about a reply being written. Once
  // that reply has landed, failed or been stopped there is nothing to ask.
  useEffect(() => {
    if (phase !== 'submitting') setConfirmingEnd(false)
  }, [phase])

  // The question takes the keyboard when it appears, on the answer that
  // changes nothing: a second press of the button that asked must not be the
  // one that ends the conversation.
  useEffect(() => {
    if (confirmingEnd) keepGoingRef.current?.focus({ preventScroll: true })
  }, [confirmingEnd])

  // A conversation that is over has no reply box for a draft to go back to.
  useEffect(() => {
    if (phase !== 'ended' || !sessionId) return
    clearTurnDraft(sessionId)
    draftActiveRef.current = false
  }, [phase, sessionId])

  const isIdle = phase === 'active'
  // The reply box works while the turn commits, once the whole line is on
  // screen (issue #538): a message sent then is queued, not refused.
  const canCompose = isIdle || (phase === 'submitting' && lineComplete)
  // Hands-free turn-taking (hooks/useHandsFreeLoop.ts). The character has the
  // floor from the moment a turn is sent until the reply is written in full
  // AND every sentence of it has been spoken, including one whose audio is
  // still on its way (`replyVoicePending`); a typed message waiting to be
  // sent counts too. The microphone is off for exactly that long, and opens by
  // itself when this turns false. Every part of this is React state on
  // purpose: the loop is told by a render, never by polling a ref.
  const counterpartBusy = !canCompose || ttsActive || replyVoicePending || queuedMessage !== null
  // Whether a spoken line can be sent this instant. Narrower than canCompose:
  // while the turn is still being saved a typed message is queued (#538), but
  // the loop holds its words instead, so it never adds a second message.
  const canSendSpoken = isIdle && queuedMessage === null
  // Hands-free with the microphone open, or a moment from it. What changes on
  // the screen then is not read out: a screen reader speaks through the
  // speakers the microphone listens to, and its words would be sent as the
  // player's. One thing still is: what the other person says. When it has no
  // voice it reaches the transcript just as the turn passes, and a player who
  // does not see the screen has no other way to know it.
  const keepQuiet = handsFreeListening === 'on' && !counterpartBusy
  const quietly = keepQuiet ? ('off' as const) : undefined
  const isBusy = phase === 'submitting' || phase === 'ending'
  const isEnded = phase === 'ended'
  // The NPC row the stream committed, while the REST request that carries the
  // state delta is still out. There is nothing left to wait for on screen, so
  // the turn panel must not go on asking the player to wait for a reply they
  // are already reading — and after the turn deadline that gap is up to one
  // reconcile interval long.
  const npcReplyOnScreen = turns[turns.length - 1]?.role === 'npc'
  const isAwaitingNpc = phase === 'submitting' && !npcReplyOnScreen
  // Something else on the screen answers Escape, so Stop does not.
  const escapeTaken = reviewOpen || confirmingEnd
  // During the wait the keyboard rests on Stop (components/NpcTurnProgress.tsx).
  // When the wait ends, Stop goes, and the keyboard would be left on nothing.
  // It goes back to the reply box: to the text box when the turn ended by
  // giving the player's words back, since that is where they are; otherwise
  // to the control it was on when the message was sent. A player who sent
  // the message with nothing focused (push-to-talk's Space, hands-free) is
  // left as they were, so those keys go on working; and focus the player
  // has since moved somewhere themselves is not taken from there.
  const wasAwaitingRef = useRef(false)
  useEffect(() => {
    if (isAwaitingNpc) {
      wasAwaitingRef.current = true
      return
    }
    if (!wasAwaitingRef.current) return
    // Whatever holds Escape holds the keyboard too. This waits until it lets go.
    if (escapeTaken) return
    wasAwaitingRef.current = false
    const focused = document.activeElement
    if (focused && focused !== document.body && !focused.closest('[data-testid="npc-turn-progress"]')) return
    const dock = dockRef.current
    if (!dock) return
    const usable = (el: HTMLElement | null): el is HTMLElement =>
      el !== null && el.isConnected && !(el as HTMLButtonElement).disabled
    const textBox = dock.querySelector<HTMLElement>('input[type="text"]')
    const before = focusBeforeTurnRef.current
    const target = wordsReturnedRef.current
      ? textBox
      : before === null || before === document.body
        ? null
        : dock.contains(before) && usable(before)
          ? before
          : textBox
    if (usable(target)) target.focus({ preventScroll: true })
  }, [isAwaitingNpc, escapeTaken])
  // Whose turn it is, for the line under the title and the one under the
  // other person's name. The session's own state only changes when a turn is
  // saved, so on its own it reads "Your turn" and "Listening" all the while
  // the other person is writing and speaking, which is when the hands-free
  // microphone is off; and it goes on reading as their turn after a reply
  // has been spoken, until the turn is saved, when the player may already
  // answer.
  const turnState = isAwaitingNpc
    ? 'NpcThinking'
    : (phase === 'active' || phase === 'submitting') && (ttsActive || replyVoicePending)
    ? 'NpcSpeaking'
    : sessionState
  // The stage the panel shows. Between submit and the core's first report
  // (the input checks and prompt composition, tens of milliseconds) there is
  // no stage yet; with the socket open that gap is the start of getting
  // ready, not a turn without stage events. Treating it as the no-socket case
  // made the panel say "thinking", quote and announce the whole-turn median,
  // and step back to "getting ready" a moment later. If no report has come by
  // the first tick of the clock the core is not sending any (an older core),
  // and the panel falls back as before.
  const panelStage: TurnStage | null =
    turnProgress?.stage ?? (socketOpen && isAwaitingNpc && waitElapsedMs < 1_000 ? 'waiting' : null)
  // When the reply will start (issue #539): from the engine's own progress
  // report and this machine's measured speeds, as a range, only while nothing
  // has arrived yet and only when the wait is worth a number.
  const replyStart = (() => {
    if (!isAwaitingNpc || streamingText.length > 0 || lineComplete) return null
    // Only while the engine has yet to start the reply. Writing means words are
    // on their way, and finishing and voice come after them. Checking is a
    // second, unstreamed generation after the first one failed its check: the
    // last progress report described the first one, and this machine's time to
    // first words describes neither, so any number here would be invented.
    if (panelStage !== 'waiting' && panelStage !== 'reading') return null
    const prompt = turnProgress?.prompt ?? null
    const unread =
      prompt && prompt.total !== null && prompt.processed !== null
        ? Math.max(0, prompt.total - prompt.processed)
        : null
    // Time from now, so it is recomputed on every tick of the wait clock: a
    // figure that stood still while the clock beside it ran would be wrong
    // by however long the player had already waited.
    const ms = estimateReplyStartMs({
      unreadPromptTokens: unread,
      sinceReportMs: turnProgress ? Math.max(0, waitElapsedMs - turnProgress.receivedAtMs) : 0,
      waitedMs: waitElapsedMs,
      readingTps: rollingSpeeds?.reading_tps ?? null,
      writingTps: rollingSpeeds?.writing_tps ?? null,
      measuredFirstWordsMs: rollingSpeeds?.first_words_ms ?? null,
    })
    if (ms === null || ms < REPLY_START_THRESHOLD_MS) return null
    return replyStartRange(ms)
  })()
  const npcStatus = npcStatusLabel(turnState, isPlain)
  // How it ended, in the words of the scenario's own rules where they have
  // any: "Paid over the market" says more than "failure".
  const endingLabel =
    endingType &&
    (isPlain ? logicView?.outcome?.label?.trim() || plainEnding(endingType) : humanizeEndingType(endingType))
  // The character's name when the pack provides one. "NPC" is the most
  // technical word on this screen and the only reason it was here is that the
  // name was never exposed over the API (issue #501 §2).
  const npcLabel = scenario?.npc_name ?? 'NPC'

  return (
    <div
      ref={pageRef}
      data-testid="conversation-page"
      data-turn-stage={turnProgress?.stage ?? undefined}
      className="conversation-page"
    >
      {/* Header */}
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          flexWrap: 'wrap',
          gap: '0.5rem',
        }}
      >
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
            <h1 style={{ margin: 0 }}>{scenario?.title ?? 'Conversation'}</h1>
          </div>
          {/* Plain wording keeps the session id and the raw flow-state
              identifier off the screen entirely: "Session: sess-a1b2c3d4 |
              State: PlayerTurnListening" was the first thing a new player read
              (issue #501 §2). Technical wording puts both back, because the
              id is what a bug report needs. */}
          <p data-testid="conversation-subhead" style={{ margin: 0, fontSize: '0.8rem', color: '#71717a' }}>
            {isPlain ? (
              <span>{plainFlowState(turnState)}</span>
            ) : (
              <>
                Session: <code>{sessionId}</code> &nbsp;|&nbsp; State:{' '}
                <code>{sessionState}</code>
              </>
            )}
            {endingLabel && (
              <span style={{ marginLeft: '0.5rem', color: '#a1a1aa' }}>({endingLabel})</span>
            )}
          </p>
        </div>
        {!isEnded && phase !== 'error' && (
          <button
            ref={endButtonRef}
            onClick={requestEndSession}
            // Not while a reply is being written: the player can end then too,
            // after being asked (issue #540).
            disabled={phase === 'ending' || phase === 'starting'}
            style={{
              padding: '0.4rem 1rem',
              borderRadius: 6,
              border: '1px solid #52525b',
              background: '#18181b',
              color: '#f4f4f5',
              cursor: 'pointer',
            }}
            aria-label="End session"
          >
            End session
          </button>
        )}
      </div>

      {/* "End session", pressed while a reply is being written (issue #540).
          Asked on the page, not in a browser dialog: a controller can answer
          it, and so can a webview that shows no such dialogs. */}
      {confirmingEnd && (
        <div
          role="alertdialog"
          aria-labelledby="end-session-question"
          data-testid="end-session-confirm"
          // Escape answers "Keep going", and is not also taken as Stop.
          onKeyDown={(e) => {
            if (e.key !== 'Escape') return
            e.preventDefault()
            e.stopPropagation()
            dismissEndConfirm()
          }}
          style={{
            display: 'flex',
            flexWrap: 'wrap',
            alignItems: 'center',
            gap: '0.75rem',
            padding: '0.75rem 1rem',
            borderRadius: 6,
            border: '1px solid #52525b',
            background: '#18181b',
            color: '#e4e4e7',
            fontSize: '0.875rem',
          }}
        >
          <span id="end-session-question" style={{ flex: '1 1 16rem' }}>
            {t('conversation.endConfirm.question')}
          </span>
          <button
            ref={keepGoingRef}
            type="button"
            onClick={dismissEndConfirm}
            style={{
              padding: '0.4rem 1rem',
              borderRadius: 6,
              border: '1px solid #52525b',
              background: 'transparent',
              color: '#f4f4f5',
              cursor: 'pointer',
            }}
          >
            {t('conversation.endConfirm.cancel')}
          </button>
          <button
            type="button"
            onClick={() => void handleEndSession()}
            style={{
              padding: '0.4rem 1rem',
              borderRadius: 6,
              border: '1px solid #7f1d1d',
              background: '#450a0a',
              color: '#fecaca',
              cursor: 'pointer',
            }}
          >
            {t('conversation.endConfirm.confirm')}
          </button>
        </div>
      )}

      {/* Beside the conversation in a wide window, above it in a narrow one
          (Conversation.css): who you are talking to, the scene, and what
          decides the conversation. */}
      <div className="conversation-side">
        <div className="conversation-side-pin">
          {/* NPC panel + scene card */}
          <div className="conversation-who">
            <div
              data-testid="npc-panel"
              style={{
                display: 'flex',
                gap: '0.75rem',
                alignItems: 'center',
                padding: '0.75rem',
                borderRadius: 8,
                border: '1px solid #27272a',
                background: '#18181b',
                minWidth: 180,
              }}
            >
              <NpcAvatar />
              <div>
                <div style={{ fontWeight: 600, color: '#e4e4e7', fontSize: '0.95rem' }}>
                  {scenario?.npc_name ?? 'NPC'}
                </div>
                {/* "Mood:" is the whole point: the emotion used to be rendered as a
                    bare parenthetical next to the meters, so it read as one of them
                    — "unclear which meter (if any) the emotions in parentheses
                    are" (issue #501 §3). */}
                {npcEmotion && npcEmotion !== 'neutral' && (
                  <div
                    data-testid="npc-emotion"
                    style={{ fontSize: '0.8rem', color: '#6ee7b7', marginTop: 2 }}
                  >
                    <span style={{ color: '#71717a' }}>Mood: </span>
                    <span style={{ textTransform: 'capitalize' }}>{npcEmotion}</span>
                  </div>
                )}
                {/* Always mounted so screen readers announce status transitions;
                    a conditionally-rendered live region is re-inserted rather than
                    updated and often goes unannounced. */}
                <div
                  data-testid="npc-status"
                  aria-live={quietly ?? 'polite'}
                  style={{
                    fontSize: '0.75rem',
                    color: '#71717a',
                    marginTop: npcStatus ? 2 : 0,
                  }}
                >
                  {npcStatus}
                </div>
              </div>
            </div>

            {scenario && (
              <div
                data-testid="scene-card"
                style={{
                  flex: 1,
                  padding: '0.75rem',
                  borderRadius: 8,
                  border: '1px solid #27272a',
                  background: '#18181b',
                  minWidth: 160,
                }}
              >
                <div style={{ fontWeight: 600, color: '#e4e4e7', fontSize: '0.9rem', marginBottom: 4 }}>
                  {scenario.title}
                </div>
                <div style={{ fontSize: '0.8rem', color: '#71717a', lineHeight: 1.4 }}>
                  {scenario.summary}
                </div>
              </div>
            )}
          </div>

          {/* What decides this conversation, as the engine keeps it: the
              figures on the table, the bill, the step being played, and
              what counts. Shown whether or not the meters are: the meters
              are how the character feels, this is how the conversation is
              ruled. */}
          {logicView && <RulesLive view={logicView} counterpartName={scenario?.npc_name} />}
        </div>
      </div>

      {/* Error alert. A turn that failed with its words put back can be sent
          again from here, as the same turn (issue #541). */}
      {error && (
        <ApiErrorView
          error={error}
          context="Conversation"
          onRetry={failedTurn && phase === 'active' ? handleTryAgain : undefined}
          retryLabel={t('turnErrors.tryAgain')}
          note={failedTurn ? t('turnErrors.messageReturned') : undefined}
        />
      )}

      {/* Event and safety banners */}
      {banners.map((banner) => (
        <div
          key={banner.id}
          role={banner.kind === 'safety' ? 'alert' : 'status'}
          aria-live={banner.kind === 'safety' ? undefined : quietly}
          data-testid={`banner-${banner.kind}`}
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            padding: '0.6rem 1rem',
            borderRadius: 6,
            border: `1px solid ${banner.kind === 'safety' ? '#7f1d1d' : '#451a03'}`,
            background: banner.kind === 'safety' ? '#450a0a' : '#1c0a00',
            color: banner.kind === 'safety' ? '#fca5a5' : '#fbbf24',
            fontSize: '0.85rem',
          }}
        >
          <span>
            {banner.kind === 'safety'
              ? 'Safety redirect: '
              : isPlain
              ? 'Something changed: '
              : 'Scenario event: '}
            {banner.flags
              ? isPlain
                ? humanizeFlags(banner.flags, banner.labels)
                : banner.flags.join(' · ')
              : banner.text}
          </span>
          <button
            onClick={() => dismissBanner(banner.id)}
            aria-label="Dismiss"
            style={{
              background: 'none',
              border: 'none',
              color: 'inherit',
              cursor: 'pointer',
              padding: '0 0 0 0.75rem',
              opacity: 0.7,
              fontSize: '1rem',
              lineHeight: 1,
            }}
          >
            ×
          </button>
        </div>
      ))}

      {phase === 'starting' && (
        <p aria-live="polite" aria-busy="true" style={{ color: '#71717a' }}>
          Starting session…
        </p>
      )}

      {/* The meters, above the transcript — where the tutorial's opening line
          has always said they are ("Notice the two meters at the top") and
          where they were not (issue #501 §3). */}
      {showStateMeters && (
        <StateMeters stateVars={stateVars} deltas={stateDeltas} isPlain={isPlain} />
      )}

      {/* Transcript */}
      <div
        ref={transcriptRef}
        role="log"
        aria-label="Conversation transcript"
        aria-live="polite"
        className="conversation-transcript"
        style={{
          padding: '1rem',
          borderRadius: 8,
          border: '1px solid #27272a',
          display: 'flex',
          flexDirection: 'column',
          gap: '0.75rem',
        }}
      >
        {turns.length === 0 && phase !== 'starting' && (
          <em style={{ color: '#52525b', fontSize: '0.875rem' }}>No turns yet.</em>
        )}
        {turns.map((turn) => (
          <div key={turn.id} data-role={turn.role}>
            <div
              style={{
                fontSize: '0.7rem',
                color: turn.role === 'player' ? '#a78bfa' : '#6ee7b7',
                marginBottom: 2,
                textTransform: 'uppercase',
                letterSpacing: '0.05em',
              }}
            >
              {/* One turn is the player's message plus the reply to it, so
                  both rows share a number, and the opening — which answers
                  nothing — is labelled rather than numbered (issue #501 §4). */}
              <span>{turn.turnNum === 0 ? 'Opening' : `Turn ${turn.turnNum}`}</span>
              {' · '}
              <span>{turn.role === 'player' ? 'You' : npcLabel}</span>
            </div>
            <div
              style={{
                padding: '0.5rem 0.75rem',
                borderRadius: 6,
                background: turn.role === 'player' ? '#1e1b4b' : '#052e16',
                color: '#f4f4f5',
                fontSize: '0.9rem',
                lineHeight: 1.5,
              }}
            >
              {turn.content}
            </div>
            {/* Labelled, and below the bubble rather than beside the turn
                number: as a bare parenthetical next to the meters it read as
                one of them (issue #501 §3). */}
            {turn.emotion && turn.emotion !== 'neutral' && (
              <div
                data-testid="turn-mood"
                aria-live={quietly}
                style={{ fontSize: '0.7rem', color: '#71717a', marginTop: 2 }}
              >
                Mood: <span style={{ color: '#6ee7b7' }}>{turn.emotion}</span>
              </div>
            )}
            {/* "Flag" is one of the four words the playtest named as
                unexplained jargon, and the raw identifiers mean nothing to a
                player, so plain wording leaves them out entirely
                (issue #501 §2). */}
            {!isPlain && turn.eventFlags && turn.eventFlags.length > 0 && (
              <div aria-live={quietly} style={{ fontSize: '0.7rem', color: '#fbbf24', marginTop: 2 }}>
                Flags: {turn.eventFlags.join(', ')}
              </div>
            )}
          </div>
        ))}

        {/* Live streaming NPC response */}
        {streamingText && (
          <div data-testid="streaming-turn">
            <div
              style={{
                fontSize: '0.7rem',
                color: '#6ee7b7',
                marginBottom: 2,
                textTransform: 'uppercase',
                letterSpacing: '0.05em',
              }}
            >
              {npcLabel} · Responding…
            </div>
            <div
              style={{
                padding: '0.5rem 0.75rem',
                borderRadius: 6,
                background: '#052e16',
                color: '#f4f4f5',
                fontSize: '0.9rem',
                lineHeight: 1.5,
                opacity: 0.85,
              }}
            >
              {streamingText}
            </div>
          </div>
        )}

        {/* The two waits the turn panel below does not cover. While the NPC is
            actually out, that panel is the status — a second "NPC is responding…"
            here would only repeat it in different words. What is left is the gap
            after the stream has delivered the reply but before the request
            carrying the state delta answers, and ending the session. Both leave
            the composer disabled, so both need saying. */}
        {isBusy && !streamingText && !isAwaitingNpc && (
          <div
            data-testid="turn-finishing-indicator"
            aria-live={quietly ?? 'polite'}
            aria-busy="true"
            style={{ color: '#71717a', fontSize: '0.875rem', fontStyle: 'italic' }}
          >
            {phase === 'submitting' ? t('turnProgress.unnamed.finishing') : 'Ending session…'}
          </div>
        )}
      </div>

      {/* The running list of raw flag identifiers is a developer's view of the
          session, not a player's — "Event flags: honesty_demonstrated,
          player_demonstrates_knowledge" told the playtester nothing. The
          per-turn "Something changed" banner already reports the ones that
          matter in words (issue #501 §2). */}
      {!isPlain && allEventFlags.length > 0 && (
        <div
          role="status"
          aria-live={quietly ?? 'polite'}
          style={{
            padding: '0.5rem 0.75rem',
            borderRadius: 6,
            border: '1px solid #451a03',
            background: '#1c0a00',
            fontSize: '0.8rem',
            color: '#fbbf24',
          }}
        >
          Event flags: {allEventFlags.join(', ')}
        </div>
      )}

      {devMode && <DebugDrawer entries={debugEntries} latencySnapshot={latencySnapshot} />}

      {/* The foot of the page: how the turn is going, and where you answer.
          One block, so that in a hands-free conversation it can keep the
          height of its tallest state (nothing above it moves when the count
          of quiet starts or the other person begins to reply) and stay at
          the bottom of the window (Conversation.css). */}
      <div className="conversation-foot">
        {/* How long this turn is taking, and how long it usually takes (issue #488).
            Deliberately outside the transcript: that region is a polite live region,
            and a clock ticking inside it would be re-announced every second. The
            panel is the whole of the wait's status: what the turn is doing, the
            clock, and from five seconds on the reply-speed footnote issue #501
            put here, so no second notice repeats it in other words (issue #539).
            Rendered on every pass rather than only while a turn is out: the panel
            itself draws nothing between turns, but its live regions have to be
            mounted before they have anything to say, or the announcement carrying
            the estimate is one a screen reader may never make. They are absolutely
            positioned, so an idle panel costs no layout. */}
        <NpcTurnProgress
          active={isAwaitingNpc}
          elapsedMs={waitElapsedMs}
          estimateMs={turnEstimateMs}
          streaming={streamingText.length > 0 || turnProgress?.stage === 'writing'}
          npcName={scenario?.npc_name ?? null}
          stage={panelStage}
          prompt={turnProgress?.prompt ?? null}
          replyStart={replyStart}
          onStop={handleStopTurn}
          escapeTaken={escapeTaken}
          // Hands-free tells the player whose turn it is itself.
          yourTurn={
            handsFreeListening === 'off' &&
            phase === 'active' &&
            sessionState === 'PlayerTurnListening' &&
            turnsLanded > 0
          }
          demo={isDemo}
        />

        {/* Input / end section */}
        {isEnded ? (
          <div
            style={{
              padding: '1rem',
              borderRadius: 8,
              border: '1px solid #27272a',
              textAlign: 'center',
            }}
          >
            <p style={{ margin: '0 0 0.75rem', color: '#a1a1aa' }}>
              Session ended.
              {endingLabel ? ` Outcome: ${endingLabel}.` : ''}
            </p>
            <button
              onClick={() => navigate(`/debrief/${sessionId}`)}
              style={{
                padding: '0.5rem 1.5rem',
                borderRadius: 6,
                border: 'none',
                background: '#4f46e5',
                color: '#fff',
                fontWeight: 600,
                cursor: 'pointer',
                marginRight: '0.5rem',
              }}
            >
              Generate debrief
            </button>
            <button
              onClick={() => navigate(isDemo ? '/' : '/library')}
              style={{
                padding: '0.5rem 1rem',
                borderRadius: 6,
                border: '1px solid #52525b',
                background: 'transparent',
                color: '#a1a1aa',
                cursor: 'pointer',
              }}
            >
              {isDemo ? 'Back to home' : 'Back to library'}
            </button>
          </div>
        ) : phase === 'error' ? (
          <div style={{ textAlign: 'center' }}>
            <button
              onClick={() => navigate(isDemo ? '/' : '/library')}
              style={{
                padding: '0.5rem 1rem',
                borderRadius: 6,
                border: '1px solid #52525b',
                background: 'transparent',
                color: '#a1a1aa',
                cursor: 'pointer',
              }}
            >
              {isDemo ? 'Back to home' : 'Back to library'}
            </button>
          </div>
        ) : (
          // Where you answer.
          <div ref={dockRef} className="conversation-dock">
            {/* The one line Stop leaves (issue #540): the reply was stopped,
                or it had already been saved and was kept. Mounted before it
                has anything to say, as a live region has to be, and out of
                the layout until it does. */}
            <div
              data-testid="stop-notice"
              data-notice={stopNotice ?? undefined}
              role="status"
              aria-live={quietly ?? 'polite'}
              style={
                stopNotice
                  ? { color: '#a1a1aa', fontSize: '0.8rem' }
                  : { position: 'absolute', width: 1, height: 1, overflow: 'hidden', clip: 'rect(0,0,0,0)' }
              }
            >
              {stopNotice === 'cancelled'
                ? t('conversation.replyCancelled')
                : stopNotice === 'kept'
                  ? t('conversation.replyKept')
                  : ''}
            </div>
            {queuedMessage !== null && (
              <div
                data-testid="queued-message"
                role="status"
                style={{
                  padding: '0.5rem 0.75rem',
                  borderRadius: 6,
                  border: '1px solid #3f3f46',
                  background: '#18181b',
                  color: '#a1a1aa',
                  fontSize: '0.8rem',
                  display: 'flex',
                  justifyContent: 'space-between',
                  gap: '0.75rem',
                  alignItems: 'center',
                }}
              >
                <span>
                  Queued — sends as soon as this turn is saved:{' '}
                  <span style={{ color: '#e4e4e7' }}>{queuedMessage}</span>
                </span>
                <button
                  type="button"
                  onClick={() => {
                    queuedMessageRef.current = null
                    setQueuedMessage(null)
                  }}
                  aria-label="Remove queued message"
                  style={{
                    background: 'none',
                    border: '1px solid #52525b',
                    borderRadius: 4,
                    color: '#a1a1aa',
                    cursor: 'pointer',
                    padding: '0.15rem 0.5rem',
                    fontSize: '0.75rem',
                  }}
                >
                  Remove
                </button>
              </div>
            )}
            {/* Keyed on the input mode: VoiceInput decides text-only versus mic
                once, at mount. On the resume path the mode is read back from the
                server after the first render (issue #501 §1), so without the key a
                resumed push-to-talk session came back as a text-only composer. */}
            <VoiceInput
              key={inputMode}
              onSubmit={(text, meta) => void handleSubmit(text, meta?.handsFree === true)}
              onRawStt={devMode ? (meta) => { pendingRawSttRef.current = meta } : undefined}
              onSttLatency={(ms) => recordValue('stt_final_ms', ms)}
              // Push-to-talk only. Hands-free never calls this: there is no
              // barge-in when the microphone is off during the reply.
              onRecordingStart={handleBargeIn}
              disabled={!canCompose}
              language={language}
              sessionId={sessionId}
              inputMode={inputMode}
              backchannelEnabled={ttsEnabled && voiceTimingPrefs.backchannelEnabled}
              counterpartBusy={counterpartBusy}
              canSend={canSendSpoken}
              counterpartName={scenario?.npc_name}
              turnFailures={turnFailures}
              counterpartVoiceStopped={voiceStopped}
              onHandsFreeChange={setHandsFreeListening}
              returnedText={returnedText}
              withdrawnText={withdrawnText}
              onBoxText={handleBoxText}
              onReviewChange={setReviewOpen}
            />
          </div>
        )}
      </div>

    </div>
  )
}
