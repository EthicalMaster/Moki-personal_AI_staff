import { cn } from '@/lib/utils'

export function MokiMark({ className }: { className?: string }) {
  return (
    // eslint-disable-next-line @next/next/no-img-element
    <img
      src="/apple-icon.png"
      alt=""
      aria-hidden="true"
      className={cn(
        'size-9 shrink-0 rounded-xl object-cover shadow-soft ring-1 ring-plum/10',
        className,
      )}
    />
  )
}

export function MokiLogo({ className }: { className?: string }) {
  return (
    <span className={cn('inline-flex items-center gap-2.5', className)}>
      <MokiMark />
      <span className="font-serif text-2xl font-semibold tracking-tight text-plum">
        moki<span className="text-[#e0704f]">.</span>
      </span>
    </span>
  )
}
