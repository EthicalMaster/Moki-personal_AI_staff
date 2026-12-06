'use client'

import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { ExternalLink } from 'lucide-react'
import { cn } from '@/lib/utils'
import { safeExternalHref, stripTrailingSourcesSection } from '@/workflow/markdown'

export function MarkdownContent({
  content,
  stripSources = false,
  className,
}: {
  content: string
  stripSources?: boolean
  className?: string
}) {
  const prepared = stripSources ? stripTrailingSourcesSection(content) : content.trim()
  if (!prepared) return null

  return (
    <div
      className={cn(
        'moki-markdown max-w-[72ch] break-words text-[15px] leading-relaxed text-plum',
        className,
      )}
    >
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          h1: ({ children }) => (
            <h1 className="mt-4 mb-2 font-serif text-xl font-semibold tracking-tight text-plum first:mt-0">
              {children}
            </h1>
          ),
          h2: ({ children }) => (
            <h2 className="mt-4 mb-1.5 font-serif text-lg font-semibold tracking-tight text-plum first:mt-0">
              {children}
            </h2>
          ),
          h3: ({ children }) => (
            <h3 className="mt-3 mb-1 font-serif text-base font-semibold text-plum first:mt-0">
              {children}
            </h3>
          ),
          h4: ({ children }) => (
            <h4 className="mt-3 mb-1 text-sm font-semibold uppercase tracking-wide text-plum-soft first:mt-0">
              {children}
            </h4>
          ),
          p: ({ children }) => (
            <p className="mb-3 leading-relaxed text-plum/95 last:mb-0">{children}</p>
          ),
          ul: ({ children }) => (
            <ul className="mb-3 list-disc space-y-1.5 pl-5 text-plum/95 last:mb-0">{children}</ul>
          ),
          ol: ({ children }) => (
            <ol className="mb-3 list-decimal space-y-1.5 pl-5 text-plum/95 last:mb-0">{children}</ol>
          ),
          li: ({ children }) => <li className="leading-relaxed">{children}</li>,
          strong: ({ children }) => (
            <strong className="font-semibold text-plum">{children}</strong>
          ),
          em: ({ children }) => <em className="italic text-plum/90">{children}</em>,
          blockquote: ({ children }) => (
            <blockquote className="my-3 rounded-r-xl border-l-4 border-lavender-deep bg-ivory/80 px-3.5 py-2 text-sm text-plum/90">
              {children}
            </blockquote>
          ),
          hr: () => <hr className="my-4 border-border" />,
          a: ({ href, children }) => {
            const safe = typeof href === 'string' ? safeExternalHref(href) : null
            if (!safe) {
              return <span className="font-medium text-plum">{children}</span>
            }
            return (
              <a
                href={safe}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 break-all font-medium text-[#5e44c7] underline decoration-[#8f78e8]/60 underline-offset-2 hover:text-[#452da8]"
              >
                <span>{children}</span>
                <ExternalLink className="inline size-3 shrink-0" aria-hidden="true" />
              </a>
            )
          },
          code: ({ className: codeClassName, children }) => {
            const isBlock = Boolean(codeClassName && codeClassName.includes('language-'))
            if (isBlock) {
              return <code className={cn('font-mono text-[13px]', codeClassName)}>{children}</code>
            }
            return (
              <code className="rounded-md bg-muted px-1.5 py-0.5 font-mono text-[13px] text-plum">
                {children}
              </code>
            )
          },
          pre: ({ children }) => (
            <pre className="my-3 max-w-full overflow-x-auto rounded-2xl border border-border bg-[#241b2f] p-3.5 text-[13px] leading-relaxed text-ivory">
              {children}
            </pre>
          ),
          table: ({ children }) => (
            <div className="my-3 max-w-full overflow-x-auto rounded-xl border border-border">
              <table className="w-full border-collapse text-left text-sm">{children}</table>
            </div>
          ),
          th: ({ children }) => (
            <th className="border-b border-border bg-ivory px-3 py-2 font-semibold text-plum">
              {children}
            </th>
          ),
          td: ({ children }) => (
            <td className="border-b border-border/60 px-3 py-2 text-plum/90">{children}</td>
          ),
        }}
      >
        {prepared}
      </ReactMarkdown>
    </div>
  )
}
