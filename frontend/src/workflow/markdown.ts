export function safeExternalHref(rawUrl: string): string | null {
  try {
    const parsed = new URL(rawUrl.trim())
    if (parsed.protocol === 'http:' || parsed.protocol === 'https:') {
      return parsed.toString()
    }
    return null
  } catch {
    return null
  }
}

export function stripTrailingSourcesSection(markdown: string): string {
  const lines = markdown.split(/\r?\n/)
  for (let i = 0; i < lines.length; i += 1) {
    const normalized = lines[i].trim().replace(/^[#*\s:]+|[#*\s:]+$/g, '').toLowerCase()
    if (normalized === 'sources' && i > 0) {
      return lines.slice(0, i).join('\n').trimEnd()
    }
  }
  return markdown.trim()
}
