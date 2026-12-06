export type ParsedSlashCommand =
  | { kind: 'moki'; message: string }
  | { kind: 'scout'; query: string }
  | { kind: 'echo'; instruction: string }
  | { kind: 'sage'; query: string }
  | { kind: 'pip'; task: string }
  | { kind: 'sunny'; startDate?: string; invalidArg?: string }
  | { kind: 'help' }
  | { kind: 'unknown'; command: string }

const ISO_DATE_RE = /^\d{4}-\d{2}-\d{2}$/

export const HELP_TEXT = [
  'Just tell Moki what you need in natural language — Moki automatically coordinates Scout, Echo, Pip, and Sunny for you.',
  '',
  'Optional direct slash commands (still supported):',
  '• `/scout <question>` — Research the web directly with Scout.',
  '• `/echo <instruction>` — Draft or rewrite text directly with Echo.',
  '• `/pip <task>` — Schedule or check a task directly with Pip.',
  '• `/sunny [YYYY-MM-DD]` — Generate a weekly plan proposal directly with Sunny.',
  '• `/sage <topic>` — Study with Sage (unlockable via Focus Arena).',
  '• `/help` — Show this command list.',
].join('\n')

export function parseSlashCommand(input: string): ParsedSlashCommand {
  const trimmed = input.trim()
  if (!trimmed.startsWith('/')) {
    return { kind: 'moki', message: trimmed }
  }

  const firstSpace = trimmed.search(/\s/)
  const command = (firstSpace === -1 ? trimmed : trimmed.slice(0, firstSpace)).toLowerCase()
  const arg = firstSpace === -1 ? '' : trimmed.slice(firstSpace + 1).trim()

  switch (command) {
    case '/scout':
      return { kind: 'scout', query: arg }
    case '/echo':
      return { kind: 'echo', instruction: arg }
    case '/sage':
      return { kind: 'sage', query: arg }
    case '/pip':
      return { kind: 'pip', task: arg }
    case '/sunny': {
      if (!arg) {
        return { kind: 'sunny' }
      }
      if (ISO_DATE_RE.test(arg)) {
        return { kind: 'sunny', startDate: arg }
      }
      return { kind: 'sunny', invalidArg: arg }
    }
    case '/help':
      return { kind: 'help' }
    default:
      return { kind: 'unknown', command }
  }
}
