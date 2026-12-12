'use client'

import { useState } from 'react'
import { ArrowRight } from 'lucide-react'
import { site } from '@/lib/site'

// "Book a demo" form. There is no backend behind this site, so sending opens the
// visitor's own email program with the request filled in, addressed to site.contactEmail.
export function DemoForm() {
  const [sent, setSent] = useState(false)

  function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const f = new FormData(e.currentTarget)
    const get = (k: string) => String(f.get(k) ?? '').trim()
    const body = [
      `Name: ${get('name')}`,
      `Company: ${get('company')}`,
      `Email: ${get('email')}`,
      `Phone: ${get('phone') || '-'}`,
      `Technicians in the field: ${get('engineers') || '-'}`,
      '',
      get('message'),
    ].join('\n')
    const subject = `Demo of ${site.name} for ${get('company')}`
    window.location.href = `mailto:${site.contactEmail}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`
    setSent(true)
  }

  const field = 'mt-1.5 w-full rounded-xl bg-white px-4 py-3 text-ink placeholder:text-ink/40 ring-1 ring-ink/15 outline-none transition focus:ring-2 focus:ring-ink'
  const label = 'block text-sm font-semibold text-ink'

  return (
    <form onSubmit={onSubmit} className="grid gap-4 rounded-[1.75rem] bg-white/55 p-5 ring-1 ring-ink/10 backdrop-blur sm:grid-cols-2 sm:p-7">
      <label className={label}>
        Name
        <input name="name" required autoComplete="name" className={field} />
      </label>
      <label className={label}>
        Company
        <input name="company" required autoComplete="organization" className={field} />
      </label>
      <label className={label}>
        Work email
        <input name="email" type="email" required autoComplete="email" className={field} />
      </label>
      <label className={label}>
        Phone <span className="font-normal text-ink/60">(optional)</span>
        <input name="phone" type="tel" autoComplete="tel" className={field} />
      </label>
      <label className={`${label} sm:col-span-2`}>
        Technicians in the field <span className="font-normal text-ink/60">(optional)</span>
        <select name="engineers" defaultValue="" className={field}>
          <option value="">Choose</option>
          <option>1 to 5</option>
          <option>6 to 20</option>
          <option>21 to 50</option>
          <option>More than 50</option>
        </select>
      </label>
      <label className={`${label} sm:col-span-2`}>
        Anything we should know? <span className="font-normal text-ink/60">(optional)</span>
        <textarea name="message" rows={3} className={field} />
      </label>
      <div className="flex flex-col gap-3 sm:col-span-2 sm:flex-row sm:items-center sm:justify-between">
        <button type="submit" className="group inline-flex shrink-0 items-center whitespace-nowrap justify-center gap-2 rounded-full bg-ink px-7 py-4 font-semibold text-white transition hover:bg-black active:scale-[0.97]">
          Book a demo <ArrowRight className="size-4 transition-transform duration-300 group-hover:translate-x-1" />
        </button>
        <p className="text-sm text-ink/75" aria-live="polite">
          {sent ? 'Your email program should have opened with the request.' : 'Sending opens your email program with the request filled in.'}
          {site.contactEmail && (
            <>
              {' '}Or write to{' '}
              <a href={`mailto:${site.contactEmail}?subject=${encodeURIComponent(`Demo of ${site.name}`)}`} className="font-semibold underline underline-offset-4">
                {site.contactEmail}
              </a>
              .
            </>
          )}
        </p>
      </div>
    </form>
  )
}
