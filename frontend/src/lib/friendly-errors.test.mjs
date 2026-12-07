import assert from 'node:assert/strict'
import test from 'node:test'
import { toFriendlyErrorMessage } from './friendly-errors.ts'

test('toFriendlyErrorMessage sanitizes raw Supabase 409 and auth errors cleanly', () => {
  const raw409 =
    "Pip: Client error '409 Conflict' for url 'https://wbtufhowvxcjlzhcugor.supabase.co/rest/v1/workspace_tasks' For more information check: https://developer.mozilla.org/en-US/docs/Web/HTTP/Status/409"
  const friendly409 = toFriendlyErrorMessage(raw409)
  assert.ok(!friendly409.includes('supabase.co'))
  assert.ok(!friendly409.includes('mozilla.org'))
  assert.ok(!friendly409.includes('409 Conflict'))

  const rawRecovery = 'Error sending recovery email'
  const friendlyRecovery = toFriendlyErrorMessage(rawRecovery)
  assert.ok(friendlyRecovery.toLowerCase().includes('google'))
  assert.ok(!friendlyRecovery.includes('Error sending recovery email'))

  const rawTaskType = 'Pip: Task type must be fixed or flexible.'
  const friendlyTaskType = toFriendlyErrorMessage(rawTaskType)
  assert.ok(!friendlyTaskType.includes('fixed or flexible'))
  assert.ok(friendlyTaskType.toLowerCase().includes('clarify'))
})
