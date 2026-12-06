'use client'

import Link from 'next/link'
import { useEffect, useState } from 'react'
import { ArrowRight, LogOut, Menu, X } from 'lucide-react'
import { MokiLogo } from '@/components/moki-logo'
import {
  initializeAuthSession,
  signOutAuth,
  subscribeAuth,
  type AuthUser,
} from '@/lib/auth'
import { warmUpBackend } from '@/workflow/client'

const links = [
  { href: '#about', label: 'About' },
  { href: '#features', label: 'Features' },
]

export function SiteHeader() {
  const [open, setOpen] = useState(false)
  const [authUser, setAuthUser] = useState<AuthUser | null>(null)
  const [authChecked, setAuthChecked] = useState(false)

  useEffect(() => {
    void warmUpBackend()
    const unsub = subscribeAuth((user) => {
      setAuthUser(user)
      setAuthChecked(true)
    })
    void initializeAuthSession().then((user) => {
      setAuthUser(user)
      setAuthChecked(true)
    })
    return unsub
  }, [])

  const firstName = authUser?.name?.trim().split(' ')[0] || 'Workspace'

  return (
    <header className="absolute inset-x-0 top-0 z-40">
      <div className="mx-auto flex max-w-7xl items-center justify-between px-5 py-5 lg:px-8">
        <div className="flex items-center gap-10">
          <Link href="/" aria-label="Moki home">
            <MokiLogo />
          </Link>
          <nav aria-label="Main" className="hidden items-center gap-7 md:flex">
            {links.map((l) => (
              <a
                key={l.href}
                href={l.href}
                className="relative text-[15px] font-medium text-plum-soft transition-colors after:absolute after:-bottom-1 after:left-0 after:h-0.5 after:w-0 after:rounded-full after:bg-plum after:transition-all hover:text-plum hover:after:w-full"
              >
                {l.label}
              </a>
            ))}
          </nav>
        </div>

        <div className="hidden items-center gap-2.5 md:flex">
          {authChecked && authUser ? (
            <>
              <span className="inline-flex items-center gap-2 rounded-full border border-border bg-white/85 px-3 py-1.5 text-xs font-medium text-plum shadow-xs">
                {authUser.avatar ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img
                    src={authUser.avatar}
                    alt={authUser.name}
                    className="size-5 rounded-full object-cover"
                  />
                ) : (
                  <span className="flex size-5 items-center justify-center rounded-full bg-lavender font-rounded text-[10px] font-bold text-plum">
                    {(firstName[0] || 'M').toUpperCase()}
                  </span>
                )}
                <span>Hi, {firstName}</span>
              </span>
              <Link
                href="/app"
                className="inline-flex items-center gap-1.5 rounded-full bg-plum px-5 py-2.5 text-[15px] font-semibold text-ivory transition-all duration-300 hover:-translate-y-0.5 hover:shadow-lift"
              >
                Open Workspace <ArrowRight className="size-4" aria-hidden="true" />
              </Link>
              <button
                type="button"
                onClick={() => void signOutAuth()}
                title="Sign out"
                aria-label="Sign out"
                className="inline-flex size-10 items-center justify-center rounded-full border border-border bg-white/90 text-plum-soft transition-colors hover:text-plum"
              >
                <LogOut className="size-4" />
              </button>
            </>
          ) : (
            <>
              <Link
                href="/login"
                className="rounded-full px-4 py-2.5 text-[15px] font-medium text-plum transition-colors hover:bg-plum/5"
              >
                Sign In
              </Link>
              <Link
                href="/app"
                className="rounded-full bg-plum px-5 py-2.5 text-[15px] font-semibold text-ivory transition-all duration-300 hover:-translate-y-0.5 hover:shadow-lift"
              >
                Get Started
              </Link>
            </>
          )}
        </div>

        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          className="inline-flex size-10 items-center justify-center rounded-full border border-border bg-white md:hidden"
          aria-expanded={open}
          aria-controls="mobile-nav"
          aria-label={open ? 'Close menu' : 'Open menu'}
        >
          {open ? <X className="size-5" /> : <Menu className="size-5" />}
        </button>
      </div>

      {open && (
        <nav
          id="mobile-nav"
          aria-label="Mobile"
          className="mx-4 animate-pop-in rounded-3xl border border-border bg-ivory p-5 shadow-lift md:hidden"
        >
          <ul className="flex flex-col">
            {links.map((l) => (
              <li key={l.href}>
                <a href={l.href} onClick={() => setOpen(false)} className="block py-2.5 font-serif text-2xl text-plum">
                  {l.label}
                </a>
              </li>
            ))}
          </ul>
          <div className="mt-4 grid grid-cols-2 gap-2">
            {authChecked && authUser ? (
              <>
                <Link
                  href="/app"
                  onClick={() => setOpen(false)}
                  className="rounded-full bg-plum px-4 py-3 text-center font-semibold text-ivory"
                >
                  Open Workspace
                </Link>
                <button
                  type="button"
                  onClick={() => {
                    setOpen(false)
                    void signOutAuth()
                  }}
                  className="rounded-full border border-border px-4 py-3 text-center font-medium text-plum"
                >
                  Sign out
                </button>
              </>
            ) : (
              <>
                <Link href="/login" className="rounded-full border border-border px-4 py-3 text-center font-medium text-plum">
                  Sign In
                </Link>
                <Link href="/app" className="rounded-full bg-plum px-4 py-3 text-center font-semibold text-ivory">
                  Get Started
                </Link>
              </>
            )}
          </div>
        </nav>
      )}
    </header>
  )
}
