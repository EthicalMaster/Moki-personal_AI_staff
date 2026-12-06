import Link from 'next/link'
import { ArrowRight, Compass, Wrench } from 'lucide-react'
import { MokiCompanion } from '@/components/moki-companion'
import { MokiLogo } from '@/components/moki-logo'

export default function NotFoundPage() {
  return (
    <div className="flex min-h-dvh flex-col items-center justify-center bg-ivory px-4 py-12 text-plum">
      <div className="w-full max-w-lg rounded-[2rem] border border-border bg-white p-8 text-center shadow-lift">
        <div className="flex justify-center">
          <MokiLogo />
        </div>

        <div className="mt-6 flex justify-center">
          <MokiCompanion expression="asking" size="md" label="Moki looking for missing page" />
        </div>

        <p className="mt-4 font-rounded text-xs uppercase tracking-[0.25em] text-[#c45a3c]">
          404 · Page Not Found
        </p>
        <h1 className="mt-2 font-serif text-3xl text-plum">Moki checked every folder</h1>
        <p className="mt-2 text-sm leading-relaxed text-plum-soft">
          That link doesn&apos;t exist or may have moved. Let&apos;s get you back to your workspace or home page.
        </p>

        <div className="mt-6 flex flex-wrap items-center justify-center gap-2.5">
          <Link
            href="/app"
            className="inline-flex items-center gap-1.5 rounded-full bg-plum px-5 py-2.5 text-sm font-semibold text-ivory shadow-soft transition-transform hover:-translate-y-0.5"
          >
            Open Workspace <ArrowRight className="size-4" aria-hidden="true" />
          </Link>
          <Link
            href="/"
            className="inline-flex items-center gap-1.5 rounded-full border border-border bg-ivory px-5 py-2.5 text-sm font-medium text-plum hover:bg-muted"
          >
            <Compass className="size-4" aria-hidden="true" /> Home
          </Link>
          <Link
            href="/status"
            className="inline-flex items-center gap-1.5 rounded-full border border-border bg-white px-4 py-2.5 text-sm font-medium text-plum-soft hover:text-plum"
          >
            <Wrench className="size-4" aria-hidden="true" /> System Status
          </Link>
        </div>
      </div>
    </div>
  )
}
