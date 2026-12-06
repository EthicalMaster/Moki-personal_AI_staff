import assert from 'node:assert/strict'
import test from 'node:test'
import { HELP_TEXT, parseSlashCommand } from './commands.ts'

test('parses ordinary non-slash messages as moki workflow requests', () => {
  assert.deepEqual(parseSlashCommand('  Move my review to Thursday at 10 AM  '), {
    kind: 'moki',
    message: 'Move my review to Thursday at 10 AM',
  })
})

test('parses /scout command and preserves question text', () => {
  assert.deepEqual(parseSlashCommand('/scout latest FastAPI SSE best practices'), {
    kind: 'scout',
    query: 'latest FastAPI SSE best practices',
  })
  assert.deepEqual(parseSlashCommand('/SCOUT   '), {
    kind: 'scout',
    query: '',
  })
})

test('parses /echo command and preserves multi-line instruction', () => {
  assert.deepEqual(parseSlashCommand('/echo Rewrite politely:\nCan we meet Friday?'), {
    kind: 'echo',
    instruction: 'Rewrite politely:\nCan we meet Friday?',
  })
})

test('parses /sage command and preserves study topic', () => {
  assert.deepEqual(parseSlashCommand('/sage Eigenvalues and PCA'), {
    kind: 'sage',
    query: 'Eigenvalues and PCA',
  })
  assert.deepEqual(parseSlashCommand('/SAGE  '), {
    kind: 'sage',
    query: '',
  })
})

test('parses /pip command and extracts task text', () => {
  assert.deepEqual(parseSlashCommand('/pip Schedule dentist Friday 4 PM for 30 minutes'), {
    kind: 'pip',
    task: 'Schedule dentist Friday 4 PM for 30 minutes',
  })
})

test('parses /sunny with optional YYYY-MM-DD start date or flags invalid arg', () => {
  assert.deepEqual(parseSlashCommand('/sunny'), { kind: 'sunny' })
  assert.deepEqual(parseSlashCommand('/sunny 2026-12-07'), {
    kind: 'sunny',
    startDate: '2026-12-07',
  })
  assert.deepEqual(parseSlashCommand('/sunny next-week'), {
    kind: 'sunny',
    invalidArg: 'next-week',
  })
})

test('parses /help and rejects unknown slash commands', () => {
  assert.deepEqual(parseSlashCommand('/help'), { kind: 'help' })
  assert.match(HELP_TEXT, /\/scout/)
  assert.match(HELP_TEXT, /\/echo/)
  assert.match(HELP_TEXT, /\/pip/)
  assert.match(HELP_TEXT, /\/sunny/)
  assert.match(HELP_TEXT, /\/sage/)
  assert.match(HELP_TEXT, /\/help/)

  assert.deepEqual(parseSlashCommand('/unknown do something'), {
    kind: 'unknown',
    command: '/unknown',
  })
})
