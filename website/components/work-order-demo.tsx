'use client'

import { useEffect, useState } from 'react'
import { Camera, Check, Keyboard, Mic, PenLine } from 'lucide-react'

// Illustrative, simulated job. Demo data, no customer data.
// One loop: the technician describes the job, Verk drafts the work order line by
// line, asks one check question, the technician answers yes and the line is added.

const TRANSCRIPT = 'Poor cooling on line 1. Found a leak at the expansion valve, brazed it, pressure tested and topped up nine kilos of CO2.'

const LINES = [
  { qty: '4.5 h', name: 'Labour, refrigeration engineer', short: 'Labour', price: 4028 },
  { qty: '1 pcs', name: 'Call-out, service van', short: 'Call-out', price: 495 },
  { qty: '1 pcs', name: 'Brazing material, silver solder', short: 'Brazing material', price: 210 },
  { qty: '9 kg', name: 'Refrigerant R744 (CO2)', short: 'R744 (CO2)', price: 855 },
]
const ADDED = { qty: '1 pcs', name: 'Thermostatic expansion valve', short: 'Expansion valve', price: 2450 }

const TICK_MS = 100
const T_STOP = 5200 // the note is finished
const T_LINE = 5700 // first line appears, then one every 500 ms
const T_ASK = 8200 // check question appears
const T_YES = 10800 // engineer taps Yes
const T_ADD = 11400 // the line is added
const T_LOOP = 17500

const kr = (n: number) => `${Math.round(n).toLocaleString('en-US')} kr`

// `compact` keeps the two-column layout on phones so the whole card fits in a pinned scroll scene.
export function WorkOrderDemo({ compact = false }: { compact?: boolean }) {
  const [ms, setMs] = useState(0)
  const [shown, setShown] = useState(0) // total on screen, eased toward the real total
  const [still, setStill] = useState(false) // "reduce motion": one finished frame, no easing

  useEffect(() => {
    // With "reduce motion" on, show the finished job instead of the loop.
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      setMs(T_ADD + 1000)
      setStill(true)
      return
    }
    const id = setInterval(() => setMs((v) => (v + TICK_MS >= T_LOOP ? 0 : v + TICK_MS)), TICK_MS)
    return () => clearInterval(id)
  }, [])

  const recording = ms < T_STOP
  const typed = Math.min(TRANSCRIPT.length, Math.floor((ms / (T_STOP - 400)) * TRANSCRIPT.length))
  const visible = ms < T_LINE ? 0 : Math.min(LINES.length, 1 + Math.floor((ms - T_LINE) / 500))
  const asked = ms >= T_ASK
  const yes = ms >= T_YES
  const added = ms >= T_ADD
  const total = LINES.slice(0, visible).reduce((s, l) => s + l.price, 0) + (added ? ADDED.price : 0)

  useEffect(() => {
    setShown((v) => (Math.abs(total - v) < 2 ? total : v + (total - v) * 0.4))
  }, [ms, total])

  const rows = [...LINES.map((l, i) => ({ ...l, on: i < visible, extra: false })), { ...ADDED, on: added, extra: true }]

  return (
    <div className={`relative rounded-[2rem] bg-white shadow-[0_30px_80px_-30px_rgb(19_26_38/0.35)] ring-1 ring-black/5 sm:p-6 ${compact ? 'p-4' : 'p-5'}`}>
      <div className="flex items-center justify-between gap-3">
        <div className="min-w-0">
          <p className="truncate text-xs font-medium uppercase tracking-[0.16em] text-muted-foreground">Plastindustrin Fagersta · Line 1</p>
          <p className="mt-1 font-semibold">New job</p>
        </div>
        <span className="flex shrink-0 items-center gap-2 rounded-full bg-background px-3 py-1 text-xs font-medium text-muted-foreground">
          <span className={`size-2 rounded-full pulse-dot bg-brand`} />
          {recording ? 'On site' : added ? 'Sent to review' : 'Drafting'}
        </span>
      </div>

      <div className={compact ? 'mt-4 grid grid-cols-[1fr_1.1fr] gap-3 sm:mt-5 sm:gap-5' : 'mt-5 grid gap-5 sm:grid-cols-[1fr_1.1fr]'}>
        <div data-focus="0" className={`flex flex-col rounded-2xl bg-background ${compact ? 'p-3 sm:p-4' : 'p-4'}`}>
          <div className="flex items-center gap-2.5">
            <span className={`grid size-9 shrink-0 place-items-center rounded-full text-white transition-colors duration-500 ${recording ? 'bg-ink' : 'bg-ink/30'}`}>
              <PenLine className="size-4" />
            </span>
            <div className="min-w-0">
              <p className="text-xs text-muted-foreground">Job note</p>
              <p className="text-sm font-semibold">Johan, technician</p>
            </div>
          </div>
          <p className={`mt-4 flex-1 text-muted-foreground ${compact ? 'min-h-[11rem] text-xs leading-5 sm:min-h-[7rem] sm:text-sm sm:leading-6' : 'min-h-[11rem] text-sm leading-6'}`}>
            <span className="text-foreground">{TRANSCRIPT.slice(0, typed)}</span>
            {recording && <span className="ml-0.5 inline-block h-4 w-[2px] translate-y-[3px] animate-pulse bg-brand" />}
          </p>
          <div className="flex items-center gap-1.5 text-muted-foreground">
            {[Keyboard, Mic, Camera].map((Icon, i) => (
              <span key={i} className={`grid size-7 place-items-center rounded-lg ring-1 ring-black/10 ${i === 0 ? 'bg-white text-foreground' : ''}`}>
                <Icon className="size-3.5" />
              </span>
            ))}
            <span className={`ml-1 text-[11px] ${compact ? 'hidden sm:inline' : ''}`}>Type, talk or add a photo</span>
          </div>
        </div>

        <div className={`flex flex-col ${compact ? 'gap-2 sm:gap-3' : 'gap-3'}`}>
          <div className={`rounded-2xl border border-dashed border-border ${compact ? 'p-3 sm:p-4' : 'p-4'}`}>
            <p className="text-xs text-muted-foreground">Draft work order</p>
            <ul className={`mt-2 flex flex-col gap-1.5 ${compact ? 'text-xs sm:text-sm' : 'text-sm'}`}>
              {rows.map((l) => (
                <li
                  key={l.name}
                  className={`flex justify-between gap-3 transition-all duration-500 ${l.on ? 'opacity-100' : 'translate-y-1 opacity-0'} ${l.extra ? 'font-semibold text-brand-strong' : ''}`}
                >
                  {compact ? (
                    <>
                      <span className="truncate sm:hidden">{l.short}</span>
                      <span className="hidden truncate sm:inline">{l.name}</span>
                    </>
                  ) : (
                    <span className="truncate">{l.name}</span>
                  )}
                  <span className="shrink-0 tabular-nums">{kr(l.price)}</span>
                </li>
              ))}
            </ul>
          </div>

          <div data-focus="1" className={`rounded-2xl transition-colors duration-500 ${asked ? 'bg-brand-soft' : 'bg-background'} ${compact ? 'p-3 sm:p-4' : 'p-4'}`}>
            <p className={`font-semibold transition-opacity duration-500 ${asked ? '' : 'opacity-40'} ${compact ? 'text-xs sm:text-sm' : 'text-sm'}`}>
              {asked ? 'Did you replace the expansion valve?' : 'Comparing with similar jobs …'}
            </p>
            <p className={`mt-1 text-[11px] text-muted-foreground transition-opacity duration-500 ${asked ? '' : 'opacity-0'}`}>On 18 of 25 similar jobs</p>
            <div className={`mt-2.5 grid grid-cols-2 gap-2 text-center text-xs font-semibold transition-opacity duration-500 sm:text-sm ${asked ? '' : 'opacity-0'}`}>
              <span className="rounded-xl bg-white py-1.5 ring-1 ring-black/10">No</span>
              <span className={`flex items-center justify-center gap-1 rounded-xl py-1.5 transition-all duration-300 ${yes ? 'scale-[0.96] bg-brand-strong text-white' : 'bg-ink text-white'}`}>
                {yes && <Check className="size-3.5" />}Yes
              </span>
            </div>
          </div>

          <div data-focus="2" className={`rounded-2xl bg-background ${compact ? 'p-3 sm:p-4' : 'p-4'}`}>
            <div className="flex items-baseline justify-between gap-3">
              <p className="text-xs text-muted-foreground">Total{compact ? <span className="hidden sm:inline"> excl. VAT</span> : ' excl. VAT'}</p>
              <p className={`whitespace-nowrap font-semibold tabular-nums tracking-tight ${compact ? 'text-lg sm:text-2xl' : 'text-2xl'}`}>{kr(still ? total : shown)}</p>
            </div>
            <p className={`mt-1 text-right text-[11px] font-semibold text-brand-strong transition-opacity duration-500 ${added ? '' : 'opacity-0'}`}>+{kr(ADDED.price)} from a check question</p>
          </div>
        </div>
      </div>
      <p className="mt-4 text-center text-[11px] text-muted-foreground">Illustration with demo data</p>
    </div>
  )
}
