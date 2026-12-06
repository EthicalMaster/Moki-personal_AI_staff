'use client'

export default function GlobalError({
  reset,
}: {
  error: Error & { digest?: string }
  reset: () => void
}) {
  return (
    <html lang="en">
      <body className="flex min-h-dvh items-center justify-center bg-[#fff9f2] p-6 font-sans text-[#30243d]">
        <div className="w-full max-w-md rounded-3xl border border-[#ece4ef] bg-white p-8 text-center shadow-lg">
          <p className="text-xs font-semibold uppercase tracking-widest text-[#c45a3c]">MOKI</p>
          <h1 className="mt-2 font-serif text-2xl font-medium">Unexpected application error</h1>
          <p className="mt-2 text-sm text-[#6b5c7b]">
            Please reload to restore your workspace cleanly.
          </p>
          <div className="mt-6 flex justify-center gap-3">
            <button
              type="button"
              onClick={() => reset()}
              className="rounded-full bg-[#30243d] px-5 py-2.5 text-sm font-semibold text-[#fff9f2]"
            >
              Reload Moki
            </button>
            <a
              href="/status"
              className="rounded-full border border-[#ece4ef] bg-[#fff9f2] px-5 py-2.5 text-sm font-medium text-[#30243d]"
            >
              System Status
            </a>
          </div>
        </div>
      </body>
    </html>
  )
}
