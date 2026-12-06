import { Analytics } from '@vercel/analytics/next'
import type { Metadata, Viewport } from 'next'
import { DM_Sans, Fraunces, Fredoka } from 'next/font/google'
import './globals.css'

const fraunces = Fraunces({
  subsets: ['latin'],
  variable: '--font-fraunces',
  axes: ['SOFT', 'WONK', 'opsz'],
})

const dmSans = DM_Sans({
  subsets: ['latin'],
  variable: '--font-dm-sans',
})

const fredoka = Fredoka({
  subsets: ['latin'],
  variable: '--font-fredoka',
  weight: ['400', '500', '600'],
})

export const metadata: Metadata = {
  metadataBase: new URL(process.env.NEXT_PUBLIC_SITE_URL || 'http://localhost:3000'),
  title: 'Moki – Your Personal AI Staff',
  description:
    'Moki coordinates your specialist AI crew—Scout, Sunny, Pip, and Echo—to research, schedule, organize, and draft with clear human approvals.',
  applicationName: 'Moki',
  manifest: '/manifest.webmanifest',
  openGraph: {
    title: 'Moki – Your Personal AI Staff',
    description:
      'Your calm AI coordinator orchestrating Scout, Sunny, Pip, and Echo for research, tasks, scheduling, and drafting.',
    type: 'website',
    images: [
      {
        url: '/images/moki-mascot.png',
        width: 1408,
        height: 768,
        alt: 'Moki personal AI coordinator mascot',
      },
    ],
  },
  twitter: {
    card: 'summary_large_image',
    title: 'Moki – Your Personal AI Staff',
    description:
      'Your calm AI coordinator orchestrating Scout, Sunny, Pip, and Echo.',
    images: ['/images/moki-mascot.png'],
  },
  icons: {
    icon: [
      {
        url: '/icon-light-32x32.png',
        media: '(prefers-color-scheme: light)',
        sizes: '32x32',
        type: 'image/png',
      },
      {
        url: '/icon-dark-32x32.png',
        media: '(prefers-color-scheme: dark)',
        sizes: '32x32',
        type: 'image/png',
      },
      {
        url: '/icon.svg',
        type: 'image/svg+xml',
      },
    ],
    apple: [
      {
        url: '/apple-icon.png',
        sizes: '180x180',
        type: 'image/png',
      },
    ],
  },
}

export const viewport: Viewport = {
  colorScheme: 'light',
  themeColor: '#FFF9F2',
}

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode
}>) {
  return (
    <html
      lang="en"
      className={`${fraunces.variable} ${dmSans.variable} ${fredoka.variable}`}
    >
      <body className="antialiased">
        {children}
        {process.env.NODE_ENV === 'production' && <Analytics />}
      </body>
    </html>
  )
}
