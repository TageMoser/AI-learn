import type { Metadata, Viewport } from 'next'
import { DM_Sans, Tinos } from 'next/font/google'
import { site } from '@/lib/site'
import './globals.css'

const dmSans = DM_Sans({ subsets: ['latin'], variable: '--font-dm-sans' })
const tinos = Tinos({ subsets: ['latin'], weight: '400', variable: '--font-tinos' })
const title = `${site.name} | AI work orders for field service`
const description = 'Technicians describe the job in their own words. The AI drafts the work order, asks about billable items that tend to be forgotten, and prices each line from your own price list. A manager approves. Hosted in the EU.'

export const metadata: Metadata = { title, description, applicationName: site.name, openGraph: { title, description, siteName: site.name, locale: 'en_GB', type: 'website' }, twitter: { card: 'summary', title, description }, icons: { icon: '/icon.svg' } }
export const viewport: Viewport = { themeColor: '#F7F8FA', width: 'device-width', initialScale: 1 }

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) { return <html lang="en" className={`${dmSans.variable} ${tinos.variable}`}><body>{children}</body></html> }
