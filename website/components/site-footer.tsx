import { BrandMark } from '@/components/brand-mark'
import { site } from '@/lib/site'

export function SiteFooter() {
  return (
    <footer className="bg-ink text-white/70">
      <div className="mx-auto grid max-w-7xl gap-10 px-6 py-14 md:grid-cols-[1.4fr_1fr_1fr] lg:px-10">
        <div>
          <div className="flex items-center gap-2.5 text-white">
            <BrandMark className="h-7 w-auto" onDark />
            <span className="text-lg font-semibold">{site.name}</span>
          </div>
          <p className="mt-4 max-w-sm text-sm leading-6">
            AI work orders for field service. Built first for refrigeration and HVAC, and made for any trade that bills time and materials.
          </p>
        </div>
        <div className="text-sm">
          <p className="font-semibold text-white">Contact</p>
          <a href="#demo" className="mt-3 block hover:text-white">
            Book a demo
          </a>
          {site.contactEmail && (
            <a href={`mailto:${site.contactEmail}`} className="mt-2 block hover:text-white">
              {site.contactEmail}
            </a>
          )}
          <a href={site.appUrl} className="mt-2 block hover:text-white">
            Sign in
          </a>
        </div>
        <div className="text-sm leading-6">
          <p className="font-semibold text-white">Where your data is</p>
          <p className="mt-3">
            Customer data is processed in the EU only: the app and its data in Stockholm, the AI models in Paris. Voice recordings are not stored.
          </p>
        </div>
      </div>
      <div className="border-t border-white/10">
        <p className="mx-auto max-w-7xl px-6 py-6 text-xs lg:px-10">© {new Date().getFullYear()} {site.name}</p>
      </div>
    </footer>
  )
}
