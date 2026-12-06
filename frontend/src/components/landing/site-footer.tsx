import Link from 'next/link'
import { MokiLogo } from '@/components/moki-logo'

export function SiteFooter() {
  return (
    <footer className="border-t border-border bg-ivory/80">
      <div className="mx-auto max-w-6xl px-5 py-12 sm:px-8">
        <div className="flex flex-col justify-between gap-8 md:flex-row md:items-start">
          <div className="max-w-sm space-y-3">
            <Link href="/" aria-label="Moki home" className="inline-flex">
              <MokiLogo />
            </Link>
            <p className="text-sm leading-relaxed text-plum-soft">
              Moki is your personal AI coordinator, orchestrating Scout, Sunny, Pip, and Echo with explicit
              approvals and transparent workspace state.
            </p>
          </div>

          <div className="grid grid-cols-2 gap-8 sm:gap-12">
            <div>
              <p className="font-rounded text-xs uppercase tracking-widest text-plum-soft">Explore</p>
              <ul className="mt-3 space-y-2 text-sm">
                <li>
                  <Link href="#about" className="text-plum-soft transition-colors hover:text-plum">
                    Meet Moki
                  </Link>
                </li>
                <li>
                  <Link href="#features" className="text-plum-soft transition-colors hover:text-plum">
                    The crew
                  </Link>
                </li>
              </ul>
            </div>

            <div>
              <p className="font-rounded text-xs uppercase tracking-widest text-plum-soft">Workspace</p>
              <ul className="mt-3 space-y-2 text-sm">
                <li>
                  <Link href="/app" className="text-plum-soft transition-colors hover:text-plum">
                    Open dashboard
                  </Link>
                </li>
                <li>
                  <Link href="/login" className="text-plum-soft transition-colors hover:text-plum">
                    Sign in
                  </Link>
                </li>
              </ul>
            </div>
          </div>
        </div>

        <div className="mt-10 flex flex-col justify-between gap-3 border-t border-border/80 pt-6 font-rounded text-xs text-plum-soft sm:flex-row sm:items-center">
          <p>© {new Date().getFullYear()} Moki · Personal AI Staff · v0.1.0</p>
          <p>Apache 2.0 License · Built with human-in-the-loop approvals</p>
        </div>
      </div>
    </footer>
  )
}
