import assert from 'node:assert/strict'
import test from 'node:test'
import { safeExternalHref, stripTrailingSourcesSection } from './markdown.ts'
import { deriveExecutionTimeline, mapSpecialistToRoleId } from './timeline.ts'

test('safeExternalHref allows http/https and rejects unsafe protocols', () => {
  assert.equal(safeExternalHref('https://example.com/docs'), 'https://example.com/docs')
  assert.equal(safeExternalHref('http://localhost:3000/test'), 'http://localhost:3000/test')
  assert.equal(safeExternalHref('javascript:alert(1)'), null)
  assert.equal(safeExternalHref('data:text/html,<script>alert(1)</script>'), null)
  assert.equal(safeExternalHref('not-a-url'), null)
})

test('stripTrailingSourcesSection removes trailing Sources block without harming main report', () => {
  const md = [
    '## Summary',
    'LangGraph and CrewAI are leading frameworks.',
    '',
    '## Key findings',
    '- Stateful graphs work well for review loops.',
    '',
    'Sources',
    '- Guide (https://example.com): details',
  ].join('\n')

  const stripped = stripTrailingSourcesSection(md)
  assert.ok(stripped.includes('## Summary'))
  assert.ok(stripped.includes('## Key findings'))
  assert.ok(!stripped.includes('Guide (https://example.com)'))
})

test('deriveExecutionTimeline tracks active, review, revision, and accepted specialist states', () => {
  const events = [
    {
      run_id: 'run-1',
      seq: 1,
      type: 'request_understood',
      data: { summary: "I've got your objective." },
    },
    {
      run_id: 'run-1',
      seq: 2,
      type: 'execution_plan_created',
      data: {
        goal: 'Research and email summary',
        required_agents: ['scout', 'echo'],
        tasks: [
          { task_id: 't1', assigned_agent: 'scout', instruction: 'Search frameworks', depends_on: [] },
          { task_id: 't2', assigned_agent: 'echo', instruction: 'Draft email', depends_on: ['t1'] },
        ],
      },
    },
    {
      run_id: 'run-1',
      seq: 3,
      type: 'specialist_started',
      data: { task_id: 't1', agent: 'scout', attempt_number: 1 },
    },
  ]

  const runningState = deriveExecutionTimeline(events, 'running')
  assert.equal(runningState.goal, 'Research and email summary')
  assert.deepEqual(runningState.activeAgents, ['research'])
  assert.equal(runningState.tasks[0].status, 'running')
  assert.equal(runningState.tasks[1].status, 'pending')

  const revisedEvents = [
    ...events,
    {
      run_id: 'run-1',
      seq: 4,
      type: 'review_started',
      data: { task_id: 't1', agent: 'scout', attempt_number: 1 },
    },
    {
      run_id: 'run-1',
      seq: 5,
      type: 'revision_requested',
      data: {
        task_id: 't1',
        agent: 'scout',
        attempt_number: 1,
        issues: ['Needs comparison details'],
      },
    },
    {
      run_id: 'run-1',
      seq: 6,
      type: 'specialist_started',
      data: { task_id: 't1', agent: 'scout', attempt_number: 2 },
    },
    {
      run_id: 'run-1',
      seq: 7,
      type: 'review_passed',
      data: { task_id: 't1', agent: 'scout', attempt_number: 2, summary: 'Verified.' },
    },
    {
      run_id: 'run-1',
      seq: 8,
      type: 'specialist_completed',
      data: { task_id: 't1', agent: 'scout', attempt_number: 2, passed_review: true },
    },
  ]

  const completedStepState = deriveExecutionTimeline(revisedEvents, 'completed')
  assert.equal(completedStepState.hasRevisions, true)
  assert.equal(completedStepState.tasks[0].attemptNumber, 2)
  assert.equal(completedStepState.tasks[0].status, 'accepted')
  assert.deepEqual(completedStepState.activeAgents, [])
})

test('mapSpecialistToRoleId maps backend specialist identifiers cleanly', () => {
  assert.equal(mapSpecialistToRoleId('scout'), 'research')
  assert.equal(mapSpecialistToRoleId('echo'), 'communication')
  assert.equal(mapSpecialistToRoleId('pip'), 'task')
  assert.equal(mapSpecialistToRoleId('sunny'), 'planner')
  assert.equal(mapSpecialistToRoleId('unknown'), null)
})

test('deriveExecutionTimeline captures context retrieval, waiting approval, applying, and partial completion', () => {
  const events = [
    { run_id: 'r2', seq: 1, type: 'request_understood', data: { summary: 'Understood.' } },
    {
      run_id: 'r2',
      seq: 2,
      type: 'context_retrieved',
      data: {
        context_sources: [
          { source: 'workspace_tasks', count: 3 },
          { source: 'memory_centre', count: 2 },
        ],
      },
    },
    { run_id: 'r2', seq: 3, type: 'waiting_for_approval', data: { summary: 'Awaiting your approval' } },
    { run_id: 'r2', seq: 4, type: 'applying_changes', data: { summary: 'Applying change' } },
    { run_id: 'r2', seq: 5, type: 'partially_completed', data: { summary: 'Partial notes' } },
  ]
  const state = deriveExecutionTimeline(events, 'completed')
  assert.equal(state.contextSources?.length, 2)
  assert.equal(state.contextSources?.[0]?.source, 'workspace_tasks')
  assert.equal(state.isPartiallyCompleted, true)
  assert.equal(state.phaseLabel, 'Partially completed')
})
