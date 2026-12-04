# MOKI
Making busy days easier · Homingo HackDays

Day-one repository scaffold with an incremental backend and frontend implementation.

| Area | Owner | First handoff |
| --- | --- | --- |
| frontend/src/components | Frontend | Approval control and plan preview in React |
| frontend/src/workflow | Frontend | Render a sample event, then connect FastAPI SSE to Motion |
| backend/app/api and storage | Backend | Start a run, stream its updates and store the approved change |
| backend/app/agents | Agent developer | Scheduling specialist foundation: deterministic scheduling rules plus optional Gemini clash analysis; see `docs/agent-scheduling.md` |
| backend/app/orchestration | Taher | Check dependencies, propose a slot, pause for approval and verify the write |
| backend/tests | Shared | Exercise the example in docs/demo-flow.md and specialist-agent tests |
| supabase/migrations | Backend | Version the SQL for tasks and plan changes |

Use one short-lived branch per task. Keep real keys in backend/.env. Only placeholder variable names belong in .env.example. See docs/team-git.md for Windows commands.
