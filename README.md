# MOKI — Your Personal AI Workforce

**One assistant. A team of specialists. More organized days.**

MOKI is a collaborative AI-powered personal assistant designed to help people manage tasks, schedules, information and everyday work through a coordinated team of specialized AI agents.

Instead of treating every request as an isolated chatbot conversation, MOKI is being designed to understand the user's intent, break work into meaningful steps, coordinate specialist agents and bring everything together through one central assistant.

MOKI aims to turn scattered information into organized, actionable work — while keeping the user informed and in control.

---

## The idea behind MOKI

Modern productivity is fragmented.

Tasks live in one application, schedules in another, important updates arrive through email, and deadlines are often hidden inside different documents and messages.

Keeping everything synchronized becomes work of its own.

**MOKI is being built to solve that problem.**

It brings together:
- Task and schedule organization
- Intelligent task prioritization
- Coordinated AI specialists
- Workflow-based execution
- Context-aware assistance
- Human-reviewed scheduling decisions
- A unified workspace for everyday productivity

The goal is not simply to answer questions. It is to help users move from *understanding what needs to be done* to *knowing what to do next*.

---

## Meet MOKI's AI team

MOKI follows a central-orchestrator architecture.

The main assistant, **Moki**, acts as the coordination layer. It understands the user's request, determines which specialists may be useful, coordinates their work and presents the final response.

The planned specialist team includes:

| Agent | Responsibility |
|---|---|
| Moki | Central orchestration and user interaction |
| Scout | Research and information gathering |
| Sunny | Planning and schedule organization |
| Pip | Task management and prioritization |
| Echo | Communication and drafting assistance |
| Sage | Secret unlockable deep-learning & active-recall study mentor |

Specialists collaborate when a request requires multiple capabilities, with **Moki** planning dependencies, reviewing specialist outputs, requesting revisions when gaps appear, and delivering one coherent response.

---

## How MOKI works

The intended workflow follows a coordinated process:

1. **Understand** — Interpret the user's request and relevant context.
2. **Analyze** — Identify tasks, constraints, dependencies and relevant information.
3. **Delegate** — Involve the appropriate specialist agents.
4. **Coordinate** — Combine specialist outputs and resolve conflicts.
5. **Propose** — Present an actionable result or proposed change.
6. **Approve** — Obtain user approval where an action requires it.
7. **Verify** — Confirm that the intended change was successfully applied.

The scheduling workflow is being developed around a particularly important principle:

**A proposed change is not the same as an approved change.**

MOKI is designed to keep users in control of meaningful changes to their schedules and tasks.

---

## Scheduling intelligence

Scheduling is one of the first specialist capabilities being developed.

The current scheduling foundation uses deterministic Python logic as the source of truth for priority and overlap detection. Gemini is used as an optional reasoning layer to explain clashes and draft possible alternatives.

### Scheduling rules

| Priority | Condition |
|---|---|
| P0 | Deadline within 24 hours |
| P1 | Deadline within 72 hours, but beyond 24 hours |
| P2 | Later deadline or no deadline |

Additional rules:
- Completed tasks do not block new tasks.
- Back-to-back tasks are allowed.
- Actual time overlap is treated as a scheduling conflict.
- P0 tasks must not be moved without explicit user approval.
- A detected conflict creates a proposal, not an automatic schedule change.

See [`docs/agent-scheduling.md`](docs/agent-scheduling.md) for implementation details.

---

## Product experience

The frontend is being developed as a unified productivity workspace.

The current frontend includes:

- Public landing page (`/`)
- Integrated login & sign-up page (`/login`) and OAuth PKCE callback (`/auth/callback`) supporting Email/Password, Google Sign-In / Supabase Auth, and Local Dev Workspace mode
- MOKI dashboard (`/app`):
  - **Adaptive conversational onboarding** guided by the animated 3D clay `MokiCompanion` (one question at a time with branching paths, quick-select chips, Back/Skip/Resume, and live specialist tuning)
  - **Profile & Crew Preferences modal** to edit user context, per-agent preferences (`Moki`, `Scout`, `Echo`, `Pip`, `Sunny`), and integration readiness flags
  - Overview with personalized crew greeting proposals and live progress
  - Ask Moki natural-language chat with Markdown rendering, separate source cards, persistent run history across reloads, and a collapsible real-time execution timeline
  - Notification bell & popover synced to authenticated backend `/notifications` APIs
  - Task management view (`My Tasks`), Schedule view (`My Schedule` & Sunny weekly-plan approval flow), Agent workspace (`My Agents` including unlockable `Sage`), and Memory view
  - Compact sidebar **Your Day** card & **Focus Arena** (replacing `Activity` with server-validated Focus timers, daily targets, streaks, Moki Coins, Coin Spin milestones, and live analytics/crew log)
  - Top-left waving Moki (`"Hiii!"`) trigger & **Customize Your Moki** studio with live character & whole-app preview for seasonal themes (`Warm Ivory`, `Winter Frost`, `Diwali Golden Glow`, `New Year Midnight`, `Sakura Spring`, `Matcha Focus`), wardrobe cosmetics, and Refer-a-Friend rewards
- Responsive desktop & mobile navigation with `prefers-reduced-motion` support
- Unified clay Moki branding across navbar/sidebar marks, favicons, and `OpenGraph` metadata

---

## Technology stack

| Layer | Technologies |
|---|---|
| Frontend | Next.js 16, React 19, TypeScript, `react-markdown` + `remark-gfm` |
| Styling | Tailwind CSS 4 |
| UI icons | Lucide React |
| Backend | Python 3.12+, FastAPI |
| Validation | Pydantic |
| AI & search integrations | Groq (primary), Gemini (fallback), Tavily (Scout live web search) |
| Authentication and database | Supabase Auth (`SupabaseTokenVerifier`) & PostgreSQL (`runs`, `run_events`, `notifications`, `user_profiles`, `workspace_tasks`, `workspace_routines`, `workspace_memories`, `workspace_activities`, `sunny_proposals`) |
| Workflow communication | HTTP APIs, Server-Sent Events |
| Version control | Git and GitHub |
| Frontend deployment target | Vercel |

The stack may evolve as the project moves from its initial implementation to a more complete production architecture.

---

## Architecture overview

```text
                  USER
                    |
                    v
             NEXT.JS FRONTEND
                    |
          Authentication / UI
                    |
                    v
             MOKI BACKEND
                 FastAPI
                    |
                    v
             MOKI ORCHESTRATOR
                    |
          +---------+---------+
          |         |         |
          v         v         v
        Scout     Sunny      Pip
          |         |         |
          +---------+---------+
                    |
                   Echo
                    |
                    v
          COORDINATED RESPONSE
                    |
                    v
             USER APPROVAL
                    |
                    v
          VERIFIED WORKFLOW
                    |
                    v
           PERSISTENT STORAGE
```

*Moki orchestrates Scout, Echo, Pip, and Sunny through validated execution plans, bounded review loops, and user-approved schedule changes.*

### Backend workflow & API foundation

The FastAPI backend exposes authenticated, owner-scoped endpoints:

- `POST /runs` — Create a Moki orchestration run (`MokiRunRunner` / `MokiCoordinator`).
- `GET /runs` & `GET /runs/{id}` — List recent caller-owned runs and reload ordered conversation history.
- `GET /runs/{id}/events` — Stream ordered workflow events over SSE (with `Last-Event-ID` replay).
- `POST /runs/{id}/reply` — Submit a clarification reply to a paused run.
- `POST /runs/{id}/approval` — Approve or reject a pending Pip or Sunny proposal idempotently.
- `POST /runs/{id}/cancel` — Cancel an active run.
- `POST /agents/execute` — Direct specialist execution for `/scout`, `/echo`, and `/sage` (HTTP `403` when Sage is locked).
- `POST /sunny/weekly-plan`, `POST /sunny/weekly-plan/{id}/approval`, `POST /sunny/org-email/{connect,propose}`, & `/sunny/gmail/{status,oauth/start,oauth/callback,sync}` — Weekly/14-day collaborative Sunny+Pip planning, institutional email filtering, and optional read-only Gmail notice sync.
- `GET /progression/state`, `POST /focus/{start,id/complete,id/abandon,spin}`, `POST /progression/{daily-target/claim,weekly-challenge/claim,unlock,unlock-sage}`, `PATCH /progression/equip`, `POST /referrals/{apply,claim}` — Focus Arena, Moki Coins, Weekly Challenges, Milestones, Studio unlocks/equips, Sage gating, and Refer-a-Friend endpoints.
- `GET /workspace/state`, `/tasks`, `/routines`, `/memories`, `POST /memories/knowledge/upload`, `PATCH /memories/{id}` — Persistent workspace CRUD & 4-category Memory Centre endpoints.
- `GET /auth/me` — Verify authenticated caller identity and active storage mode.
- `GET` / `PATCH /profile` & `GET /onboarding/state`, `POST /onboarding/{answer,back,skip,restart,resume}` — User profile, adaptive onboarding, and specialist preference APIs.
- `GET /notifications`, `GET /notifications/unread-count`, `POST /notifications/{id}/read`, `POST /notifications/read-all`, `DELETE /notifications/{id}` — Persistent user-scoped notifications.
- `GET /health` — Check backend health.

The SSE event protocol supports:
- Orchestration lifecycle: `request_understood`, `context_retrieved`, `execution_plan_created`, `delegation_started`, `specialist_started`, `specialist_completed`, `specialist_failed`, `review_started`, `review_passed`, `revision_requested`, `waiting_for_approval`, `applying_changes`, `partially_completed`, `final_response_ready`, `notification_created`, `run_cancelled`
- Scheduling & approvals: `change_understood`, `conflict_found`, `proposal_ready`, `plan_saved`, `needs_clarification`, `run_failed`

**Storage note:** When `STORAGE_BACKEND=supabase`, runs, events, notifications, user profiles/onboarding, workspace tasks/routines/memories/activities, Sunny weekly proposals, and Focus/Progression/Referral state persist in Supabase PostgreSQL (migrations `0001`–`0006`). `STORAGE_BACKEND=memory` keeps fast process-local repositories for `local` development and automated tests.

---

## Repository structure

```text
MOKI/
│
├── frontend/
│   ├── src/
│   │   ├── app/                 # Next.js routes
│   │   ├── components/          # UI components
│   │   │   ├── landing/         # Landing page
│   │   │   └── dashboard/       # MOKI workspace
│   │   ├── lib/                 # Shared utilities and data
│   │   └── workflow/            # API and SSE client
│   └── package.json
│
├── backend/
│   ├── app/
│   │   ├── api/                 # Workflow API
│   │   ├── agents/              # Specialist foundations
│   │   ├── orchestration/       # Orchestration work
│   │   ├── storage/             # Storage implementations
│   │   └── main.py              # FastAPI application
│   ├── tests/
│   └── pyproject.toml
│
├── docs/
│   ├── agent-scheduling.md
│   ├── demo-flow.md
│   └── team-git.md
│
└── README.md
```

Some directories and integrations are evolving as the team develops the project.

---

## Getting started

### Prerequisites

Install the following before starting development:

- Node.js compatible with Next.js 16
- pnpm 12.3.4
- Python 3.12 or newer
- Git
- A code editor such as VS Code

### 1. Clone the repository

```powershell
git clone https://github.com/EthicalMaster/Moki-personal_AI_staff.git
cd Moki-personal_AI_staff
```

### 2. Set up the frontend

```powershell
cd frontend

corepack pnpm install
```

Create a local environment file:

```powershell
Copy-Item .env.local.example .env.local
```

Configure the required variables in `frontend/.env.local`:

```dotenv
NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000

NEXT_PUBLIC_SUPABASE_URL=
NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY=
```

The Supabase variables are needed for the authentication integration. They should contain your own project configuration.

Start the development server:

```powershell
corepack pnpm dev
```

Frontend development server:

`http://localhost:3000`

### 3. Set up the backend

Open a second terminal from the repository root:

```powershell
cd backend

py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1

python -m pip install -e ".[dev]"
```

Configure the backend environment according to the selected environment and storage configuration.

The backend reads configuration from `backend/.env`. Never commit actual credentials or API keys.

Start the FastAPI development server:

```powershell
uvicorn --factory app.main:create_app --host 127.0.0.1 --port 8000 --reload
```

Backend address:

`http://127.0.0.1:8000`

Health endpoint:

`http://127.0.0.1:8000/health`

API documentation:

`http://127.0.0.1:8000/docs`

**Important:** The backend settings default to production-oriented configuration. For local development, configure `APP_ENV=local`, choose an appropriate local storage configuration, and enable only the development authentication mode intended for local testing. Production must use real authentication and persistent storage.

---

## Environment variables

Keep credentials outside the repository.

### Frontend

| Variable | Purpose |
|---|---|
| `NEXT_PUBLIC_API_BASE_URL` | Backend API base URL |
| `NEXT_PUBLIC_ENABLE_LOCAL_DEV_AUTH` | Enable local dev workspace auth in development |
| `NEXT_PUBLIC_DEV_USER_ID` | Default local dev user identifier |
| `NEXT_PUBLIC_SUPABASE_URL` | Supabase project URL |
| `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` | Supabase publishable/anon key |
| `NEXT_PUBLIC_GOOGLE_CLIENT_ID` | Optional Google OAuth Web Client ID for GSI sign-in |

### Backend

| Variable | Purpose |
|---|---|
| `APP_ENV` | Runtime environment (`local`, `test`, `staging`, `production`) |
| `STORAGE_BACKEND` | Storage implementation (`memory` or `supabase`) |
| `CORS_ORIGINS` | Allowed frontend origins |
| `SUPABASE_URL` | Supabase project URL |
| `SUPABASE_SECRET_KEY` | Server-side Supabase secret key |
| `GOOGLE_API_KEY` | Gemini fallback AI integration |
| `GROQ_API_KEY` | Groq primary AI integration |
| `TAVILY_API_KEY` | Tavily web search integration (Scout) |
| `ALLOW_LOCAL_DEV_AUTH` | Local development authentication switch (`false` in production) |
| `GOOGLE_OAUTH_CLIENT_ID` | Optional Google OAuth Client ID for read-only Gmail notice sync (`gmail.readonly`) |
| `GOOGLE_OAUTH_CLIENT_SECRET` | Optional Google OAuth Client Secret for read-only Gmail notice sync |
| `GOOGLE_GMAIL_REDIRECT_URI` | Optional Gmail OAuth callback URL (`.../sunny/gmail/oauth/callback`) |
| `REDIS_URL` | Optional shared Redis URL for future multi-instance rate limiting |

### Supabase migrations

Run the SQL migrations in `supabase/migrations/` in order via the Supabase SQL Editor:
1. `supabase/migrations/0001_runs_and_events.sql`
2. `supabase/migrations/0002_events_and_notifications.sql`
3. `supabase/migrations/0003_user_profiles_and_onboarding.sql`
4. `supabase/migrations/0004_workspace_entities.sql`
5. `supabase/migrations/0005_focus_and_customisation.sql`
6. `supabase/migrations/0006_memory_focus_and_tasks.sql`

*(For password reset & confirmation emails without Supabase's default 2–4 emails/hour limit, enable **Custom SMTP** under **Supabase Auth → SMTP Settings**, e.g. with Brevo.)*

Use the backend configuration source for the exact accepted values and security restrictions.

Never expose backend secret keys in frontend variables, browser code, screenshots or Git commits.

### Vercel deployment notes

- **Frontend (`Root Directory: frontend`)**: Set `NEXT_PUBLIC_API_BASE_URL`, `NEXT_PUBLIC_SITE_URL`, `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` (and optional `NEXT_PUBLIC_GOOGLE_CLIENT_ID`). Keep `NEXT_PUBLIC_ENABLE_LOCAL_DEV_AUTH=false` in production. Also add your Vercel URL (`https://<frontend-domain>.vercel.app/auth/callback`) to **Supabase Auth -> URL Configuration -> Redirect URLs**.
- **Backend (`Root Directory: backend`)**: `backend/api/index.py`, `backend/vercel.json`, and `backend/requirements.txt` allow importing the `backend` folder as a Vercel Python project with `APP_ENV=production`, `STORAGE_BACKEND=supabase`, `ALLOW_LOCAL_DEV_AUTH=false`, `CORS_ORIGINS=["https://<frontend-domain>.vercel.app"]`, `SUPABASE_URL`, `SUPABASE_SECRET_KEY`, `GROQ_API_KEY`, `GOOGLE_API_KEY`, and `TAVILY_API_KEY`. *Note:* Because `POST /runs` executes multi-agent runs in background `asyncio` tasks streamed over long-lived `GET /runs/{id}/events` SSE connections, a persistent ASGI host (such as Render, Railway, or Fly.io) is recommended for full live `Ask Moki` SSE streaming without serverless lambda timeouts.

---

## Development workflow

MOKI is developed collaboratively.

To keep contributions organized:

1. Create a separate feature branch for each task.
2. Keep changes focused and reviewable.
3. Test changes before opening a pull request.
4. Preserve individual contributor history.
5. Merge reviewed work into `main`.
6. Keep documentation updated as features evolve.

Example:

```powershell
git switch main
git pull --ff-only origin main

git switch -c feat/your-feature-name
```

After making changes:

```powershell
git status
git add .
git commit -m "Describe your change"
git push -u origin HEAD
```

Open a pull request against `main` and request a review.

For the team's detailed PowerShell workflow, see [`docs/team-git.md`](docs/team-git.md).

---

## Project roadmap

MOKI is actively evolving. The following roadmap separates the product vision from the work that still needs integration.

### Core product
- [x] Initial Next.js frontend and dashboard foundation
- [x] FastAPI application foundation
- [x] Workflow run and SSE event protocol
- [x] Deterministic scheduling specialist foundation
- [x] Central Moki orchestration with DAG planning and bounded specialist review loops
- [x] Live specialist-agent execution (Scout, Echo, Pip, Sunny)
- [x] Unified user experience (Markdown rendering, execution timeline, and real-time notifications)
- [x] Adaptive conversational onboarding & animated 3D clay Moki companion (`MokiCompanion`)
- [x] Sidebar **Your Day** card & Activity analytics dashboard

### Authentication and data
- [x] Supabase authentication & `/login` UI
- [x] Google Sign-In integration support
- [x] Persistent user-specific profile & onboarding preferences (`0003` migration)
- [x] Persistent user-specific workspace task/routine/memory/activity/proposal storage (`0004` migration & `SupabaseTaskRepository`)
- [x] Persistent `Ask Moki` run/chat history reload (`GET /runs`)
- [x] Secure backend token verification (`SupabaseTokenVerifier`)
- [x] Persistent run, SSE event, and notification storage (`0001` & `0002` migrations)

### Engagement & customization
- [x] Focus Arena (replacing `Activity` with server-validated Focus timers, daily streaks, XP, Moki Coins & Coin Spin milestones)
- [x] Top-left Moki mascot wave (`"Hiii!"`) & **Customize Your Moki** studio with live wardrobe/theme previews, articulated animations, `Sage` study agent unlock, and Refer-a-Friend mystery theme rewards

### Productivity integrations
- [ ] Google Calendar OAuth integration & sync
- [ ] Gmail OAuth notification reading & triage
- [ ] Email and notice understanding
- [ ] Cancellation and postponement detection
- [ ] Automatic task reprioritization
- [ ] Schedule conflict resolution

### Reliability and deployment
- [x] Complete approval workflow (Pip clash & Sunny weekly plans)
- [x] End-to-end backend & frontend integration tests
- [ ] Production backend deployment
- [ ] Production frontend deployment
- [ ] Multi-user isolation and security verification
- [ ] Monitoring and error recovery

Roadmap checkboxes describe project progress, not a guarantee that an item is already available in a released build.

---

## Team

MOKI is being developed collaboratively by a four-member student team.

Each member contributes to a different part of the product, including frontend development, backend engineering, specialist-agent development and system integration.

The project emphasizes collaborative development, modular architecture, clear Git contribution history and iterative implementation.

---

## Project status

**MOKI is an active development project.**

The current repository contains the initial frontend workspace, backend workflow infrastructure and scheduling-specialist foundation. Authentication, full orchestration, external integrations, persistent data and production deployment are being developed and integrated.

The long-term vision is a personal AI workforce that does more than respond to prompts: it helps users understand, organize and coordinate their everyday work.

---

## License

Licensed under the **Apache License, Version 2.0**. See [`LICENSE`](LICENSE) for details.

---

**Repository:** [EthicalMaster/Moki-personal_AI_staff](https://github.com/EthicalMaster/Moki-personal_AI_staff)

*Built with curiosity, collaboration and the belief that getting organized should not become another task.*
