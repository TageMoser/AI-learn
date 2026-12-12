import { BrandMark } from '@/components/brand-mark'
import { site } from '@/lib/site'

const nav = [
  ['How it works', '#how-it-works'],
  ['Technicians', '#technicians'],
  ['Managers', '#managers'],
  ['Your data', '#data'],
  ['Pilot', '#pilot'],
]

export function SiteHeader() {
  return (
    <header className="sticky top-0 z-30 px-3 pt-3">
      <div className="mx-auto flex max-w-7xl items-center justify-between gap-3 rounded-2xl sm:gap-6 border border-[#E1E3E8]/70 bg-white/90 px-3.5 py-2.5 sm:px-5 shadow-[0_4px_20px_rgba(19,26,38,0.04)] backdrop-blur-xl lg:px-6">
        <a href="#top" className="flex shrink-0 items-center gap-2 whitespace-nowrap sm:gap-2.5" aria-label={`${site.name}, back to top`}>
          <BrandMark className="h-7 w-auto" />
          <span className="text-lg font-semibold tracking-tight sm:text-xl">
            Verk<span className="text-muted-foreground"> AI</span>
          </span>
        </a>
        <nav aria-label="Main menu" className="hidden items-center gap-8 text-sm font-medium text-muted-foreground lg:flex">
          {nav.map(([label, href]) => (
            <a key={href} href={href} className="transition hover:text-foreground">
              {label}
            </a>
          ))}
        </nav>
        <a href="#demo" className="shrink-0 whitespace-nowrap rounded-xl bg-ink px-3.5 py-2 text-sm sm:px-4 font-medium text-white transition hover:bg-brand-strong">
          Book a demo
        </a>
      </div>
    </header>
  )
}
