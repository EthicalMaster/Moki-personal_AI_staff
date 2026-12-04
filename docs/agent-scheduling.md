# Scheduling specialist — implementation notes

The scheduling specialist is based on the teammate's original `moki_schedular` prototype. Its deterministic engine remains the source of truth for priority and overlap detection; Gemini is used only to explain clashes and draft options.

## Rules carried forward
- Deadline within 24 hours: P0.
- Deadline within 72 hours (but beyond 24 hours): P1.
- Later/no deadline: P2.
- Completed tasks do not block new tasks.
- Back-to-back tasks are allowed; only actual overlap is a clash.
- P0 tasks must not be moved without explicit user approval.
- A detected clash is a proposal, not an applied change.

## Boundaries
This module is not yet an ADK agent, a calendar integration, a persistent task database, or a complete planner. The repository's top-level README previously described the agent work as "ADK with Gemini"; this package preserves the existing `google-genai` prototype instead. If ADK is a mandatory hackathon requirement, the agent owner and project lead must explicitly agree on that migration before claiming ADK integration.

## Verification
Run `python -m pytest tests/test_scheduling_agent.py -q` from `backend`. The tests are deterministic and do not require a Gemini key. A successful unit-test run does not prove that the live Gemini provider path works.
