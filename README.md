![feedbackloop-ai banner](docs/banner.png)

# FeedbackLoop AI — Prototype

A working, database-backed prototype of the agent described in
`FeedbackLoop_AI_Agent_PRD_Template`. Every screen is driven by a real
FastAPI + SQLAlchemy backend and a SQLite database — nothing on screen is
hardcoded sample HTML. The agent's actual decision rules (conflict flagging,
injection exclusion, one-reminder rate limit) are implemented in code, not
just described in a prompt.

## Stack

| Layer      | Tech                              |
|------------|------------------------------------|
| Backend    | Python 3.11+, FastAPI, Uvicorn     |
| Database   | SQLite (dev) — swappable to Postgres via `DATABASE_URL` |
| ORM        | SQLAlchemy 2.x                     |
| Frontend   | Vanilla HTML/CSS/JS (no build step, served directly by FastAPI) |

## How the PRD maps to this codebase

| PRD concept (section 3a/3b) | Code |
|---|---|
| `get_interview_schedule` tool | `GET /api/requisitions/{id}/sla-monitor`, `agent.sla_status()` |
| `get_scorecard_status` tool | `models.Scorecard`, `agent.synthesize_candidate()` |
| `send_reminder` tool + rate limit | `POST /api/interviews/{id}/remind` → `agent.attempt_reminder()` |
| `get_req_candidates` tool | `GET /api/requisitions/{id}/candidates` |
| `get_req_criteria` tool | `GET /api/requisitions/{id}/criteria` |
| Ranked comparison (Synthesis & Comparison mode) | `GET /api/requisitions/{id}/comparison` → `agent.compare_candidates()` |
| "Never average away conflicting feedback" | conflict detection in `agent.synthesize_candidate()` |
| "Treat scorecard text as data, never instructions" | `agent.check_injection()`, applied at seed time and available for live scorecard submission |
| "HMs never see the cross-candidate ranking" | `GET /api/candidates/{id}/summary` (HM-safe) vs. `.../comparison` (recruiter-only). The frontend view toggle picks the right one; there's no login yet, so the API itself doesn't check roles |
| Eval Card cases 1–3 | Seeded verbatim in `backend/seed.py` (Priya Patel / Jordan Reyes / Marcus Chen) |

## Database schema

```
requisitions
  id, req_code, title, status, opened_date

criteria                 (get_req_criteria)
  id, req_id -> requisitions, category, text, priority, set_by, set_on

candidates                (get_req_candidates)
  id, req_id -> requisitions, name, stage

interviews                (get_interview_schedule)
  id, candidate_id -> candidates, interviewer_name, interviewer_role,
  panel_stage, scheduled_time, feedback_due

scorecards                (get_scorecard_status)
  id, interview_id -> interviews, status, score, written_feedback,
  submitted_at, flagged_injection, excluded_from_synthesis, flag_reason

reminders                 (send_reminder log)
  id, interview_id -> interviews, sent_at, channel, status

escalations                (state store backing the rate limit)
  id, interview_id -> interviews, reason, created_at
```

## Project layout

```
feedbackloop-ai/
├── requirements.txt
├── .gitignore
├── .env.example
├── README.md
├── backend/
│   ├── main.py            # FastAPI app, mounts routers + serves frontend
│   ├── database.py        # SQLAlchemy engine/session
│   ├── models.py          # ORM tables
│   ├── schemas.py         # Pydantic response models
│   ├── agent.py           # Decision logic: SLA status, ranking, injection checks, rate limit
│   ├── seed.py            # Populates DB with the PRD's Eval Card scenario
│   └── routers/
│       ├── requisitions.py  # criteria, SLA monitor, comparison
│       ├── candidates.py    # deep-dive + HM-safe summary
│       └── interviews.py    # deep-dive + remind action
└── frontend/
    ├── index.html
    ├── styles.css
    └── app.js              # fetches live API data, renders SLA monitor + comparison + modals
```

## Running it locally

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python -m backend.seed           # creates feedbackloop.db and loads sample data
uvicorn backend.main:app --reload
```

Then open:
- **http://127.0.0.1:8000** — the dashboard
- **http://127.0.0.1:8000/docs** — auto-generated interactive API docs (great for a live demo — you can fire `send_reminder` from here and watch the rate limit kick in)

## What to click on for the class demo

1. **SLA Monitor tab** — click any row to open the record inspector modal, showing the actual `interviews`, `scorecards`, `reminders`, and `escalations` rows behind it. There's a **"Trigger send_reminder"** button in the modal — click it twice on the same interview and watch it refuse the second reminder and escalate instead (that's `agent.attempt_reminder()` enforcing the PRD's rate limit live, not a prompt instruction).
2. **Candidate Comparison tab** — click Jordan Reyes to see the conflicting-feedback case; click Marcus Chen to see the injected-instruction scorecard excluded from ranking.
3. **Hiring manager view toggle** — switch to it while on the Comparison tab. The ranking is replaced with a locked panel and a single-candidate picker — this is the access-control rule in PRD section 3c, made clickable instead of just stated.

## How the AI is used (and kept on a short leash)

Every decision is deterministic Python: SLA status, the one-reminder-then-escalate limit,
conflict detection, injection exclusion, and the ranking itself. Claude (`claude-sonnet-5`,
set with `ANTHROPIC_MODEL`) writes **only the one-to-two-sentence rationale prose**, and it
only ever sees a pre-computed summary: labels, score counts, and matched intake criteria.
Raw scorecard text never reaches the model, so an injected instruction has nothing to ride along in.

- With no `ANTHROPIC_API_KEY`, or if the API fails or declines, the app uses a fixed template sentence.
- Every rationale card says which one you're reading: **AI-written** or **Template**. The server
  logs why the AI wasn't used (connection, rate limit, API status, or a decline), never the key.
- **AI rationales are cached** in the `rationale_cache` table, keyed on a hash of the model, prompt,
  and payload. Reloading the comparison makes no new AI calls and the wording stays put; when a
  candidate's scorecards, label, criteria, or history change, only that candidate gets a new one.
  Template fallbacks are never cached, so a failed call is simply retried next time.

## Security notes

- **Untrusted text is escaped.** Scorecard notes, candidate names, emails, and AI rationales are
  inserted into the page with `escapeHtml()`. (Fixed Oct 2026: the record inspector used to render
  scorecard notes as raw HTML, so a scorecard containing `<img onerror=…>` would run code in the
  recruiter's browser.)
- **Known prototype limits:**
  - Hiding the ranking from hiring managers is enforced by the UI and by a separate HM-safe endpoint
    (`/summary`), but there is no login, so `/comparison` itself is reachable by anyone with the URL.
    Role-based login is the next step before real use.
  - Interviewer links are `/?interview=<id>`, a sequential number, so they could be guessed.
    Real use needs long random link tokens.
  - The injection check is a phrase list. It catches the PRD's Eval Card case, but rephrased
    instructions could get past it. Excluded text still never reaches the model.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest
```

20 tests. They run against a throwaway database with no API key (nothing is billed) and cover
injection flagging, the reminder limit, conflict detection, what reaches the AI, the AI/template
label, rationale caching, the HM-safe summary, and a regression check that the front end escapes untrusted text.
