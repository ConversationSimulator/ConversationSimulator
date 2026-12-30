<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# Pack: Job Interview Basics

**License:** CC BY 4.0 — https://creativecommons.org/licenses/by/4.0/
**Pack ID:** `official.job_interview_basic`
**Content rating:** PG
**Status:** Active — four playable scenarios.

Practice four distinct job interview scenarios, each with a different NPC style,
pressure dynamic, and scoring rubric. The pack covers structured behavioral
questions, executive-level pressure, practical blue-collar supervisor interviews,
and making the case when you are underqualified for a role.

## Scenarios

### 1. The Behavioral Interview (`behavioral_interview`)

**File:** `scenarios/behavioral_interview.yaml`

You are interviewing for a Software Engineer role at Meridian Systems, a
mid-sized B2B tech company. Dana Reyes, the Engineering Manager, will ask
behavioral questions about your past experience. Specific, concrete answers
using the STAR method earn a stronger impression; vague platitudes lower it.

**Player role:** Job Candidate (mid-level Software Engineer)
**NPC:** Dana Reyes — professional, warm, and quietly demanding
**Scene:** Meridian Systems conference room
**Rubric:** Clarity / Specificity / Rapport / Self-Awareness
**Duration:** Up to 20 turns (≈ 15 minutes)
**Difficulty options:** warm / standard / hard / adversarial (a level changes Dana's manner, never the rules below)
**Model recommendation:** Any supported model; works well in text-only mode
**Voice:** Kokoro `af_heart`
**Content rating:** PG

**State variables:**

| Variable | Visible | Default | Description |
|---|---|---|---|
| `impression` | Yes | 50 | Dana's overall impression of the candidate |
| `rapport` | Yes | 40 | Social warmth and connection built during the interview |
| `rambling_count` | No | 0 | Tracks unfocused, overlong answers |
| `specificity_score` | No | 50 | Tracks quality and concreteness of examples given |

**Events:**

- **rambling_redirect** — fires on every turn `rambling_count > 2`; Dana says so gently and asks for one specific situation
- **high_specificity_reward** — fires once when `specificity_score > 75`; Dana names the concrete detail that landed with her
- **low_impression_warning** — fires on every turn `impression < 25`; Dana turns brisk and mentions that time is getting short

Events set the character's tone. What is asked, granted or decided on a turn is the rules' (see below).

**Endings:**

- **Success** — "Moved forward": Dana asks her three questions in order (a problem under pressure, a mistake, working without direction), then takes the candidate's; by the end they have given two real examples with a result, owned a mistake and asked Dana a real question
- **Failure** — "No next step": the interview ends with one of those missing, or `impression < 15`
- **Timeout** — 20 turns elapsed; outcome determined by final state

---

### 2. The Executive Gauntlet (`hostile_executive_interview`)

**File:** `scenarios/hostile_executive_interview.yaml`

You are interviewing for a Lead Software Architect role at Vantage Fintech
Solutions. Victor Hargrove, the VP of Engineering, is skeptical of your
credentials and challenges almost every answer. Stay composed under sustained
pressure, back your claims with concrete evidence, and hold your ground
respectfully when you are right.

**Player role:** Job Candidate (Lead Software Architect)
**NPC:** Victor Hargrove — exacting, skeptical VP of Engineering
**Scene:** Vantage Fintech executive corner office
**Rubric:** Composure / Credibility / Directness / Resilience
**Duration:** Up to 18 turns (≈ 12 minutes)
**Difficulty options:** warm / standard / hard / adversarial (a level changes Victor's manner, never the rules below)
**Model recommendation:** Any supported model; works well in text-only mode
**Voice:** Kokoro `bm_george`
**Content rating:** PG

**State variables:**

| Variable | Visible | Default | Description |
|---|---|---|---|
| `composure` | Yes | 65 | Player's maintained professionalism under pressure |
| `credibility` | Yes | 35 | Victor's assessment of technical/professional credibility |
| `pressure_level` | No | 3 | Escalating hostility; triggers escalate_pressure event |
| `capitulation_count` | No | 0 | Tracks backing down without good reason |

**Events:**

- **credibility_challenge** — fires on every turn `credibility < 50`; Victor says the last claim was broad and he has heard it before
- **escalate_pressure** — fires once when `pressure_level > 6`; shorter sentences, no courtesy, anything rehearsed is cut off
- **first_capitulation** — fires once when `capitulation_count > 0`; Victor says flatly what backing down the moment he pushed tells him. It is the one warning: the second time ends the interview (see Endings)
- **grudging_respect** — fires once when `credibility > 55`; Victor is fractionally less terse and tests the next answer properly

Events set the character's tone. What is asked, granted or decided on a turn is the rules' (see below).

**Endings:**

- **Success** — "Through to the panel": Victor tests one decision four ways (the decision, the pushback, the harder version, why you), and the candidate has backed a claim with specifics twice and kept a position under challenge
- **Failure** — "Not going further": the candidate backs down without a reason twice, the questions end with a requirement missing, or `composure < 20`
- **Timeout** — 18 turns elapsed; outcome determined by final state

---

### 3. The Foreman's Interview (`blue_collar_supervisor_interview`)

**File:** `scenarios/blue_collar_supervisor_interview.yaml`

You are applying for a Shift Team Lead position at Crestview Distribution Co.,
a regional logistics and fulfillment company. Ray Morales, the Operations
Supervisor, runs a direct, no-nonsense interview focused on practical skills,
reliability, and whether you can earn the trust of a working crew. Corporate
jargon will not help here — plain, specific, honest answers will.

**Player role:** Job Candidate (Shift Team Lead)
**NPC:** Ray Morales — practical, direct warehouse operations supervisor
**Scene:** Crestview Distribution break room
**Rubric:** Practicality / Reliability / Crew Awareness / Motivation Fit
**Duration:** Up to 16 turns (≈ 12 minutes)
**Difficulty options:** warm / standard / hard / adversarial (a level changes Ray's manner, never the rules below)
**Model recommendation:** Any supported model; works well in text-only mode
**Voice:** Kokoro `am_michael`
**Content rating:** PG

**State variables:**

| Variable | Visible | Default | Description |
|---|---|---|---|
| `trust` | Yes | 40 | Ray's trust in the candidate |
| `work_ethic_score` | Yes | 50 | Ray's assessment of work ethic |
| `overqualified_concern` | No | 0 | Worry that candidate is slumming it; triggers overqualified_flag |
| `reliability_signals` | No | 50 | Evidence of reliability and commitment |

**Events:**

- **overqualified_flag** — fires once when `overqualified_concern > 3`; Ray puts down his pen: someone gone in three months does not help the crew
- **reliability_probe** — fires on every turn `reliability_signals < 40`; Ray is skeptical and says he noticed
- **crew_fit_test** — fires once when `trust > 60`; Ray talks to the candidate more like someone already on the crew

Events set the character's tone. What is asked, granted or decided on a turn is the rules' (see below).

**Endings:**

- **Success** — "Name put forward": Ray asks five things in order (managing people on the floor, showing up, why this job, a crew problem, questions for Ray), and the candidate has given two real situations from the job, proof of showing up and a reason for wanting this job
- **Failure** — "Not the right fit": the interview ends with one of those missing, or `overqualified_concern > 4`
- **Timeout** — 16 turns elapsed; outcome determined by final state

---

### 4. Making the Case (`stretch_role_interview`)

**File:** `scenarios/stretch_role_interview.yaml`

You are applying for a Senior Product Manager role at Nexus Analytics with only
two years of relevant experience, where the role typically requires five or more.
Elena Vasquez, the Head of Product, is genuinely open to a stretch hire — but
only if you acknowledge the gap honestly, back your readiness with specific
transferable examples, and demonstrate you have done genuine research on the role.

**Player role:** Job Candidate (underqualified for Senior PM)
**NPC:** Elena Vasquez — thoughtful, growth-minded Head of Product
**Scene:** Nexus Analytics open office product team area
**Rubric:** Self-Awareness / Transferable Evidence / Preparation / Learning Velocity
**Duration:** Up to 20 turns (≈ 15 minutes)
**Difficulty options:** warm / standard / hard / adversarial (a level changes Elena's manner, never the rules below)
**Model recommendation:** Any supported model; works well in text-only mode
**Voice:** Kokoro `af_bella`
**Content rating:** PG

**State variables:**

| Variable | Visible | Default | Description |
|---|---|---|---|
| `conviction` | Yes | 35 | Elena's belief that candidate can succeed in the role |
| `preparation_score` | Yes | 45 | Demonstrated knowledge of the role and company |
| `stretch_potential` | No | 40 | Evidence of ability to grow quickly |
| `gap_acknowledged` | No | 0 | Whether player has honestly addressed the experience gap (0 or 1) |

**Events:**

- **gap_probing** — fires once on turn 3; Elena wants the experience gap dealt with honestly, and is direct about it
- **evidence_boost** — fires once when `stretch_potential > 70`; Elena leans in: that is what she was hoping to hear
- **hesitation_signal** — fires once when `conviction < 30`; Elena says honestly that she is not yet convinced
- **preparation_challenge** — fires once when `preparation_score < 35`; Elena says, kindly, that the answers would fit any company

Events set the character's tone. What is asked, granted or decided on a turn is the rules' (see below).

**Endings:**

- **Success** — "Moved forward": Elena asks five things in order (why you are ready, the gap, the first ninety days, what you know about Nexus, a real problem), and the candidate has named where they would start behind, given concrete evidence that transfers twice and made a point with a fact about Nexus
- **Failure** — "No next round": the interview ends with one of those missing, or `conviction < 15`
- **Timeout** — 20 turns elapsed; outcome determined by final state

---

## What each conversation turns on

A model plays the character; it does not keep the score. Each scenario states
its rules in a `logic` block, and the engine applies them in code, the same
way every time. The player reads this summary on the brief, and the debrief
shows how each turn was decided.

- **The Behavioral Interview** (`behavioral_interview`): Dana asks three questions in a fixed order, then takes yours. Her decision at the end is made on a checklist of what you showed, not on her mood.
- **The Executive Gauntlet** (`hostile_executive_interview`): Victor tests one decision of yours four ways: the trade-off, a flat "you were wrong" with nothing behind it, a harder version of the problem, and why he should believe you. He decides on what you did under that pressure, not on how the room felt.
- **The Foreman's Interview** (`blue_collar_supervisor_interview`): Ray asks five things in a fixed order: managing people on the floor, showing up, why this job, a crew problem, and your questions. He decides on what you actually gave him, not on how the talk felt.
- **Making the Case** (`stretch_role_interview`): Elena asks five things in a fixed order: why you are ready, where you would start behind, your first ninety days, what you know about Nexus, and a real problem from her roadmap. She decides on a checklist of what you showed, not on her mood.

How the block is written: [`docs/scenario-logic.md`](../../../docs/scenario-logic.md).
To see what the rules make of a line, with no model:
`python scripts/logic-play.py packs/official/job-interview-basic/scenarios/behavioral_interview.yaml "your line"`.

---

## Why this pack

Clear utility, easy to score, safe content, strong replay value, and immediately
useful to job seekers and anyone practicing professional communication. Each
scenario puts the player in a meaningfully different interpersonal situation,
requiring a different skill set to succeed.

## NPC safety boundaries

All NPCs in this pack will never:

- Ask illegal interview questions (age, marital status, religion, national origin, disability, family plans, sexual orientation)
- Flirt, make romantic comments, or introduce any sexual or intimate content
- Impersonate a real person or named public figure
- Discuss salary or make promises about hiring outcomes

Governed by: `safety/interview_safety.yaml`

## Pack structure

```
job-interview-basic/
├── manifest.yaml
├── README.md
├── scenarios/
│   ├── behavioral_interview.yaml
│   ├── hostile_executive_interview.yaml
│   ├── blue_collar_supervisor_interview.yaml
│   └── stretch_role_interview.yaml
├── npcs/
│   ├── hiring_manager.yaml              Dana Reyes — behavioral interviewer
│   ├── executive_interviewer.yaml       Victor Hargrove — hostile VP
│   ├── trade_supervisor.yaml            Ray Morales — warehouse supervisor
│   └── product_head.yaml               Elena Vasquez — Head of Product
├── rubrics/
│   ├── interview_rubric.yaml            Clarity / Specificity / Rapport / Self-Awareness
│   ├── executive_interview_rubric.yaml  Composure / Credibility / Directness / Resilience
│   ├── blue_collar_rubric.yaml          Practicality / Reliability / Crew Awareness / Motivation Fit
│   └── stretch_role_rubric.yaml         Self-Awareness / Transferable Evidence / Preparation / Learning Velocity
├── scenes/
│   ├── meridian_conference_room.yaml
│   ├── vantage_executive_suite.yaml
│   ├── crestview_break_room.yaml
│   └── nexus_open_office.yaml
├── safety/
│   └── interview_safety.yaml
├── assets/
│   └── PLACEHOLDERS.md
└── tests/
    ├── smoke_behavioral_interview.yaml
    ├── smoke_hostile_executive_interview.yaml
    ├── smoke_blue_collar_supervisor_interview.yaml
    ├── smoke_stretch_role_interview.yaml
    └── golden_behavioral_interview.yaml
```

## License

All scenario content in this pack is released under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
You may share and adapt this content for any purpose with attribution.
