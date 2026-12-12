import Image from 'next/image'
import { ArrowRight, Building2, ClipboardCheck, HardHat, ListChecks, Lock, MapPin, MessageCircleQuestion, PenLine, ReceiptText, ShieldCheck, UserCheck, Wrench } from 'lucide-react'
import { SiteHeader } from '@/components/site-header'
import { SiteFooter } from '@/components/site-footer'
import { WorkOrderDemo } from '@/components/work-order-demo'
import { DemoForm } from '@/components/demo-form'
import { Motion } from '@/components/motion'
import { HeroStage } from '@/components/hero-stage'
import { site } from '@/lib/site'
import { photoPanel, photos } from '@/lib/photos'

const steps = [
  {
    icon: PenLine,
    title: 'Describe',
    text: 'The technician describes the job on site, by text or voice, and can add photos.',
  },
  {
    icon: MessageCircleQuestion,
    title: 'Check',
    text: 'Short questions catch the billable items that similar jobs usually include.',
  },
  {
    icon: ClipboardCheck,
    title: 'Approve',
    text: 'The service manager reviews, adjusts and approves, then exports the invoice.',
  },
]

const onSite = [
  ['A draft in seconds', 'Lines and prices from a short note'],
  ['Your own prices', 'Price list and past invoices'],
  ['Check questions', 'What similar jobs usually include'],
  ['A reason with every question', '“On 18 of 25 similar jobs”'],
  ['One tap to answer', 'Yes, no, or say it out loud'],
]

const review = [
  { name: 'Labour, refrigeration engineer', qty: '5 h', price: '4,475 kr', added: false },
  { name: 'Call-out, service van', qty: '1 pcs', price: '495 kr', added: false },
  { name: 'Brazing material and nitrogen', qty: '2 pcs', price: '560 kr', added: false },
  { name: 'Thermostatic expansion valve', qty: '1 pcs', price: '2,450 kr', added: true },
  { name: 'Depot time, waste oil and scrap', qty: '0.5 h', price: '448 kr', added: true },
  { name: 'Waste disposal fee', qty: '1 pcs', price: '245 kr', added: true },
]

const privacy = [
  {
    icon: MapPin,
    title: 'Hosted in the EU',
    text: 'The app and your data run in Stockholm. The AI models run in Paris.',
  },
  {
    icon: Building2,
    title: 'Separate per company',
    text: 'Your jobs, prices and sites are kept apart from everyone else’s.',
  },
  {
    icon: Lock,
    title: 'Voice recordings are not stored',
    text: 'A spoken note is turned into text and then dropped.',
  },
  {
    icon: UserCheck,
    title: 'A person decides',
    text: 'A manager approves every work order before it is invoiced.',
  },
]

const pilot = [
  ['A demo on your own price list', 'We show the product with your prices and a few of your typical jobs.'],
  ['Set up', 'We load your price list and past invoices, and create logins for the pilot group.'],
  ['Pilot on real jobs', 'A group of technicians and one service manager use it in their daily work.'],
  ['Evaluate together', 'We count the lines added, the manager time saved and what the technicians think.'],
]

const faq = [
  [
    'Which trades is it for?',
    'It is built first for refrigeration and HVAC service companies. The method is the same for any trade that bills time and materials from a price list, such as electrical, plumbing and construction, so tell us what you do when you book a demo.',
  ],
  [
    'Do technicians have to talk to it?',
    'No. They can type, talk or add a photo, whichever suits the site. Speech-to-text is set up for Swedish.',
  ],
  [
    'Is there anything to install?',
    'No. It runs in the browser on the phone and at the desk, with a personal login for everyone.',
  ],
  [
    'Where do the prices come from?',
    'From your own price list and your past invoices. The AI does not make up prices.',
  ],
  [
    'Can the AI send an invoice on its own?',
    'No. It writes a draft. A service manager can change quantities, remove lines and must approve every work order before it goes to invoice export.',
  ],
  [
    'Where is our data stored?',
    'In the EU. The app and its data are in Stockholm and the AI models run in Paris. Your data is kept separate from other companies’ data, and voice recordings are not stored.',
  ],
]

function Words({ text, start = 0 }: { text: string; start?: number }) {
  return (
    <>
      {text.split(' ').map((w, i) => (
        <span key={i} className="word" style={{ '--i': start + i } as React.CSSProperties}>
          {w}
          {i < text.split(' ').length - 1 ? ' ' : ''}
        </span>
      ))}
    </>
  )
}

function Eyebrow({ children, light = false }: { children: React.ReactNode; light?: boolean }) {
  return <p data-reveal className={`text-sm font-semibold uppercase tracking-[0.2em] ${light ? 'text-brand' : 'text-brand-strong'}`}>{children}</p>
}

export default function Page() {
  return (
    <div id="top" className="min-h-screen bg-background text-foreground">
      <SiteHeader />
      <Motion />
      <main>
        {/* Hero + how it works: one scroll scene. On desktop the demo on the right stays
            in view while the left column scrolls from the hero into the three steps. */}
        <section data-scene className="relative overflow-x-clip [--hero-h:min(calc(100vh-5rem),44rem)]">
          <div className="sensor-grid-light pointer-events-none absolute inset-x-0 top-0 h-screen lg:h-[var(--hero-h)] [mask-image:radial-gradient(ellipse_at_70%_40%,black,transparent_70%)]" />
          <div className="pointer-events-none absolute inset-x-0 bottom-0 top-[var(--hero-h)] hidden border-y border-black/5 bg-white lg:block" />
          <div className="relative mx-auto max-w-7xl px-6 lg:grid lg:grid-cols-[1.05fr_1fr] lg:gap-14 lg:px-10">
            <div>
              <div className="pb-12 pt-8 lg:h-[var(--hero-h)] lg:pb-0 lg:pt-12">
                <p className="intro text-sm font-semibold uppercase tracking-[0.2em] text-brand-strong" style={{ '--d': '0ms' } as React.CSSProperties}>AI work orders for field service</p>
                <h1 className="mt-5 max-w-2xl text-[2.35rem] sm:text-5xl font-serif font-normal leading-[1.04] tracking-tight text-balance md:text-6xl xl:text-7xl">
                  <Words text="Bill every job in full," start={1} />{' '}
                  <span className="block sm:inline">
                    <Words text="straight from the site." start={6} />
                  </span>
                </h1>
                <div className="hidden lg:block">
                <p className="intro mt-7 max-w-xl text-lg leading-8 text-muted-foreground" style={{ '--d': '650ms' } as React.CSSProperties}>
                  {site.name} is an assistant for field service companies. Technicians describe the job in their own words, by text or voice. It drafts the work order, asks about the billable items that tend to be forgotten, and prices every line from your own price list.
                </p>
                <div className="intro mt-10 flex flex-wrap items-center gap-4" style={{ '--d': '800ms' } as React.CSSProperties}>
                  <a href="#demo" className="group inline-flex items-center gap-2 rounded-full bg-ink px-6 py-3.5 font-medium text-white transition hover:bg-brand-strong active:scale-[0.97]">
                    Book a demo <ArrowRight className="size-4 transition-transform duration-300 group-hover:translate-x-1" />
                  </a>
                  <a href="#how-it-works" className="group inline-flex items-center gap-2 rounded-full bg-white px-5 py-3.5 font-medium text-foreground ring-1 ring-black/10 transition hover:bg-background active:scale-[0.97]">
                    How it works
                  </a>
                </div>
                <dl className="intro mt-12 grid max-w-lg grid-cols-3 gap-3 border-t sm:gap-6 border-black/10 pt-6" style={{ '--d': '950ms' } as React.CSSProperties}>
                  {[
                    ['Your prices', 'on every line'],
                    ['Any trade', 'time and materials'],
                    ['EU hosted', 'Stockholm'],
                  ].map(([v, l]) => (
                    <div key={l}>
                      <dt className="sr-only">{l}</dt>
                      <dd className="whitespace-nowrap font-serif text-lg tracking-tight sm:text-2xl">{v}</dd>
                      <dd className="text-sm text-muted-foreground">{l}</dd>
                    </div>
                  ))}
                </dl>
                </div>
              </div>

              <div id="how-it-works" className="scroll-mt-20 pb-6 lg:pb-[42vh] lg:pt-24">
                {/* Phones, tablets and half-screen windows: the demo pins under the header
                    and the three steps cross-fade beneath it while this track scrolls past. */}
                <div data-track className="relative lg:hidden">
                  <div data-pin className="sticky top-[4.5rem] flex flex-col items-center pt-5">
                    <div data-fit className="w-full max-w-xl">
                      <HeroStage narrow>
                        <WorkOrderDemo compact />
                      </HeroStage>
                    </div>
                    <div data-msteps className="relative mt-6 min-h-36 w-full max-w-xl">
                      {steps.map(({ title, text }, i) => (
                        <article key={title} data-mstep={i} className={`absolute inset-x-0 top-0 will-change-transform ${i ? 'opacity-0' : ''}`}>
                          <p className="text-xs font-semibold uppercase tracking-[0.2em] text-brand-strong">
                            How it works <span className="ml-1 tabular-nums text-muted-foreground">0{i + 1}</span>
                          </p>
                          <h3 className="mt-2 font-serif text-4xl font-normal tracking-tight">{title}</h3>
                          <p className="mt-2 leading-7 text-muted-foreground">{text}</p>
                        </article>
                      ))}
                    </div>
                  </div>
                  {/* scroll room while the card is pinned */}
                  <div aria-hidden="true" className="h-[190vh]" />
                </div>
                {/* Narrow screens: the hero paragraph, buttons and key facts come after the demo,
                    so the visual follows straight after the headline. */}
                <div className="pb-10 pt-6 lg:hidden">
                <p data-reveal className="max-w-xl text-lg leading-8 text-muted-foreground">
                  {site.name} is an assistant for field service companies. Technicians describe the job in their own words, by text or voice. It drafts the work order, asks about the billable items that tend to be forgotten, and prices every line from your own price list.
                </p>
                <div data-reveal className="mt-10 flex flex-wrap items-center gap-4">
                  <a href="#demo" className="group inline-flex items-center gap-2 rounded-full bg-ink px-6 py-3.5 font-medium text-white transition hover:bg-brand-strong active:scale-[0.97]">
                    Book a demo <ArrowRight className="size-4 transition-transform duration-300 group-hover:translate-x-1" />
                  </a>
                  <a href="#how-it-works" className="group inline-flex items-center gap-2 rounded-full bg-white px-5 py-3.5 font-medium text-foreground ring-1 ring-black/10 transition hover:bg-background active:scale-[0.97]">
                    How it works
                  </a>
                </div>
                <dl data-reveal className="mt-12 grid max-w-lg grid-cols-3 gap-3 border-t sm:gap-6 border-black/10 pt-6">
                  {[
                    ['Your prices', 'on every line'],
                    ['Any trade', 'time and materials'],
                    ['EU hosted', 'Stockholm'],
                  ].map(([v, l]) => (
                    <div key={l}>
                      <dt className="sr-only">{l}</dt>
                      <dd className="whitespace-nowrap font-serif text-lg tracking-tight sm:text-2xl">{v}</dd>
                      <dd className="text-sm text-muted-foreground">{l}</dd>
                    </div>
                  ))}
                </dl>
                </div>
                <div className="hidden lg:block">
                <Eyebrow>How it works</Eyebrow>
                <h2 data-reveal className="mt-4 text-3xl font-serif font-normal tracking-tight text-balance md:text-5xl">From the job on site to an approved invoice</h2>
                <p data-reveal className="mt-5 max-w-xl text-lg leading-8 text-muted-foreground">
                  The technician describes the job. A manager has the last word.
                </p>
                <div className="mt-12 grid gap-6 lg:mt-10 lg:block">
                  {steps.map(({ icon: Icon, title, text }, i) => (
                    <article key={title} data-step={i} className="rounded-3xl bg-white p-8 ring-1 ring-black/5 lg:rounded-none lg:py-10 lg:bg-transparent lg:p-0 lg:ring-0">
                      <div className="flex items-center gap-4">
                        <span className="grid size-12 place-items-center rounded-2xl bg-brand-soft text-brand-strong">
                          <Icon className="size-6" />
                        </span>
                        <span className="text-sm font-semibold tabular-nums text-muted-foreground">0{i + 1}</span>
                      </div>
                      <h3 className="mt-6 text-2xl font-medium tracking-tight lg:font-serif lg:text-5xl lg:font-normal">{title}</h3>
                      <p className="mt-3 max-w-md leading-7 text-muted-foreground lg:mt-3 lg:text-lg lg:leading-8">{text}</p>
                    </article>
                  ))}
                </div>
                </div>
              </div>
            </div>

            <div className="hidden lg:block">
              <div className="sticky top-24 pb-16 pt-14">
                <div className="intro intro-scale w-full" style={{ '--d': '400ms' } as React.CSSProperties}>
                  <HeroStage>
                    <WorkOrderDemo />
                  </HeroStage>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* On site: the technician */}
        <section id="technicians" className="mx-auto max-w-7xl px-6 py-16 lg:px-10 lg:py-20">
          <div className="grid items-center gap-14 lg:grid-cols-[1fr_1.15fr]">
            <div>
              <Eyebrow>For technicians</Eyebrow>
              <h2 data-reveal className="mt-4 text-3xl font-serif font-normal tracking-tight text-balance md:text-5xl">On the phone: describe the job, answer a question, done</h2>
              <p data-reveal className="mt-5 text-lg leading-8 text-muted-foreground">
                No form to fill in after the job. A short note is enough, and the questions take one tap.
              </p>
              <ol data-stagger className="mt-10 divide-y divide-black/10 border-y border-black/10">
                {onSite.map(([title, d], i) => (
                  <li key={title} className="flex items-baseline gap-5 py-4">
                    <span className="w-6 text-sm font-semibold tabular-nums text-brand-strong">{i + 1}</span>
                    <span className="flex-1 font-semibold">{title}</span>
                    <span className="text-right text-sm text-muted-foreground">{d}</span>
                  </li>
                ))}
              </ol>
              <div data-stagger className="mt-8 flex flex-wrap gap-3 text-sm">
                {['Text, voice or photo', 'Runs in the browser', 'Photos and rating plates per site'].map((t) => (
                  <span key={t} className="rounded-full bg-white px-4 py-2 font-medium ring-1 ring-black/5">
                    {t}
                  </span>
                ))}
              </div>
            </div>
            <div data-reveal className="mx-auto w-full max-w-[22rem]">
              <div className="relative">
              <div aria-hidden="true" style={photoPanel(photos.rooftopWalk)} className="absolute -right-16 -top-8 h-[70%] w-[85%] rounded-[1.75rem] bg-ink" />
              <div aria-hidden="true" style={photoPanel(photos.ceilingInstall)} className="absolute -bottom-8 -left-16 h-[45%] w-[80%] rounded-[1.75rem] bg-brand" />
              <div className="float-slow relative overflow-hidden rounded-[2.25rem] bg-white p-2 shadow-[0_30px_80px_-30px_rgb(19_26_38/0.45)] ring-1 ring-black/10">
                <Image src="/images/engineer-check-question.png" alt="The technician’s phone: a draft work order with prices and the check question “Did you replace the expansion valve?”" width={1170} height={1992} className="h-auto w-full rounded-[1.75rem]" />
              </div>
              </div>
              <p className="mt-14 text-center text-[11px] text-muted-foreground">Screenshot with demo data</p>
            </div>
          </div>
        </section>

        {/* At the desk: the service manager */}
        <section id="managers" className="border-y border-black/5 bg-white">
          <div className="mx-auto grid max-w-7xl items-center gap-14 px-6 py-24 lg:grid-cols-[1fr_1fr] lg:px-10">
            <div>
              <Eyebrow>For service managers</Eyebrow>
              <h2 data-reveal className="mt-4 text-3xl font-serif font-normal tracking-tight text-balance md:text-5xl">The AI writes the draft, the manager makes the decision</h2>
              <p data-reveal className="mt-5 text-lg leading-8 text-muted-foreground">
                Every job arrives as a priced draft. Lines added by a check question are marked, so you see at a glance what would have been missed. Adjust, approve and export.
              </p>
            </div>
            <div data-reveal className="rounded-[2rem] bg-background p-7 ring-1 ring-black/5">
              <div className="flex items-center gap-3">
                <ListChecks className="size-5 text-brand-strong" />
                <p className="font-semibold">Poor cooling / expansion valve</p>
                <span className="ml-auto shrink-0 rounded-full bg-brand px-2.5 py-1 text-[10px] font-semibold uppercase tracking-[0.12em] text-ink">To review</span>
              </div>
              <ul data-stagger className="mt-5 flex flex-col gap-3 text-sm leading-6">
                {review.map((l) => (
                  <li key={l.name} className="lift flex items-center gap-4 rounded-2xl bg-white p-4 ring-1 ring-black/5">
                    <span className={`flex-1 ${l.added ? 'font-semibold text-brand-strong' : 'font-medium'}`}>
                      {l.added && <span className="mr-2 inline-block size-1.5 -translate-y-0.5 rounded-full bg-brand" />}
                      {l.name}
                    </span>
                    <span className="hidden text-muted-foreground sm:inline">{l.qty}</span>
                    <span className="w-20 shrink-0 text-right font-semibold tabular-nums">{l.price}</span>
                  </li>
                ))}
              </ul>
              <div className="mt-5 flex items-end justify-between gap-4 px-1">
                <p className="text-sm font-semibold text-brand-strong">3,143 kr from check questions</p>
                <p className="font-serif text-3xl tracking-tight">8,673 kr</p>
              </div>
              <p className="mt-4 text-center text-[11px] text-muted-foreground">Illustration with demo data, not a customer result</p>
            </div>
          </div>
        </section>

        {/* What changes */}
        <section id="gain" className="mx-auto max-w-7xl px-6 py-16 lg:px-10 lg:py-20">
          <div className="max-w-2xl">
            <Eyebrow>What changes</Eyebrow>
            <h2 data-reveal className="mt-4 text-3xl font-serif font-normal tracking-tight text-balance md:text-5xl">Built to get the work that was done onto the invoice</h2>
            <p data-reveal className="mt-5 text-lg leading-8 text-muted-foreground">
              Small lines are forgotten when the paperwork comes last. How much that adds up to in your company is what a pilot measures.
            </p>
          </div>
          <div data-stagger className="mt-14 grid gap-6 md:grid-cols-3">
            {[
              [Wrench, 'Technicians', 'Answer a question on the phone instead of filling in a form afterwards.'],
              [ClipboardCheck, 'Service managers', 'Review a priced draft where every added line is marked.'],
              [ReceiptText, 'Owners', 'Get more of the work that was done onto the invoice.'],
            ].map(([Icon, t, d]) => {
              const I = Icon as typeof Wrench
              return (
                <article key={t as string} className="lift rounded-3xl bg-white p-8 ring-1 ring-black/5">
                  <span className="grid size-12 place-items-center rounded-2xl bg-brand-soft text-brand-strong">
                    <I className="size-6" />
                  </span>
                  <h3 className="mt-8 text-xl font-medium tracking-tight">{t as string}</h3>
                  <p className="mt-3 leading-7 text-muted-foreground">{d as string}</p>
                </article>
              )
            })}
          </div>
        </section>

        {/* Data */}
        <section id="data" className="relative overflow-hidden bg-ink text-white">
          <div aria-hidden="true" style={{ backgroundImage: `url(${photos.rooftopUnitsWide})` }} className="pointer-events-none absolute inset-0 bg-cover bg-center opacity-25" />
          <div className="pointer-events-none absolute inset-0 bg-[linear-gradient(90deg,var(--ink)_15%,transparent)]" />
          <div className="sensor-grid pointer-events-none absolute inset-0 [mask-image:linear-gradient(to_bottom,black,transparent)]" />
          <div className="relative mx-auto max-w-7xl px-6 py-16 lg:px-10 lg:py-20">
            <div className="grid gap-12 lg:grid-cols-[1fr_1.3fr]">
              <div>
                <Eyebrow light>Your data</Eyebrow>
                <h2 data-reveal className="mt-4 text-3xl font-serif font-normal tracking-tight text-balance md:text-5xl">Your data stays yours, and stays in the EU</h2>
                <p data-reveal className="mt-5 text-lg leading-8 text-white/70">
                  Prices and customer jobs are business secrets. They are treated that way.
                </p>
                <p data-reveal className="mt-6 flex items-center gap-3 text-sm text-white/70">
                  <ShieldCheck className="size-5 text-brand" /> Customer data is processed in Stockholm and Paris only
                </p>
              </div>
              <div data-stagger className="grid gap-5 sm:grid-cols-2">
                {privacy.map(({ icon: Icon, title, text }) => (
                  <article key={title} className="lift rounded-3xl bg-ink/70 p-7 ring-1 ring-white/10 backdrop-blur">
                    <Icon className="size-6 text-brand" />
                    <h3 className="mt-5 text-lg font-medium">{title}</h3>
                    <p className="mt-2 leading-7 text-white/65">{text}</p>
                  </article>
                ))}
              </div>
            </div>
          </div>
        </section>

        {/* Pilot */}
        <section id="pilot" className="border-y border-black/5 bg-white">
          <div className="mx-auto max-w-7xl px-6 py-16 lg:px-10 lg:py-20">
            <div className="grid gap-12 lg:grid-cols-[1fr_1.4fr]">
              <div>
                <Eyebrow>Pilot</Eyebrow>
                <h2 data-reveal className="mt-4 text-3xl font-serif font-normal tracking-tight text-balance md:text-5xl">Start with a pilot on your own jobs</h2>
                <p data-reveal className="mt-5 text-lg leading-8 text-muted-foreground">
                  We start small, with a few technicians and one service manager, and measure the result together.
                </p>
                <p className="mt-6 flex items-center gap-3 text-sm text-muted-foreground">
                  <HardHat className="size-5 text-brand-strong" /> Refrigeration and HVAC first, other trades welcome
                </p>
              </div>
              <ol data-stagger className="relative grid gap-4">
                {pilot.map(([t, d], i) => (
                  <li key={t} className="lift flex gap-6 rounded-3xl bg-background p-6 ring-1 ring-black/5">
                    <span className="grid size-10 shrink-0 place-items-center rounded-full bg-ink text-sm font-semibold text-white">{i + 1}</span>
                    <div>
                      <h3 className="font-medium">{t}</h3>
                      <p className="mt-1 leading-7 text-muted-foreground">{d}</p>
                    </div>
                  </li>
                ))}
              </ol>
            </div>
          </div>
        </section>

        {/* FAQ */}
        <section id="questions" className="mx-auto max-w-4xl px-6 py-16 lg:px-10 lg:py-20">
          <div className="text-center">
            <Eyebrow>Questions</Eyebrow>
            <h2 data-reveal className="mt-4 text-3xl font-serif font-normal tracking-tight md:text-5xl">What we are often asked</h2>
          </div>
          <div data-stagger className="mt-12 divide-y divide-black/10 border-y border-black/10">
            {faq.map(([q, a]) => (
              <details key={q} className="group py-6 [&_summary::-webkit-details-marker]:hidden">
                <summary className="flex cursor-pointer list-none items-center justify-between gap-6 text-lg font-semibold">
                  {q}
                  <span className="grid size-8 shrink-0 place-items-center rounded-full ring-1 ring-black/10 transition group-open:rotate-45">+</span>
                </summary>
                <p className="mt-4 max-w-3xl leading-7 text-muted-foreground">{a}</p>
              </details>
            ))}
          </div>
        </section>

        {/* CTA: book a demo */}
        <section id="demo" className="scroll-mt-20 px-6 pb-24 lg:px-10">
          <div data-reveal className="relative mx-auto max-w-7xl overflow-hidden rounded-[2.5rem] bg-brand px-6 py-12 text-ink sm:px-8 md:px-16 md:py-20">
            <div className="sensor-grid-light pointer-events-none absolute inset-0 [mask-image:radial-gradient(ellipse_at_right,black,transparent_70%)]" />
            <div className="relative grid gap-10 lg:grid-cols-[1fr_1.1fr] lg:items-center lg:gap-16">
              <div className="max-w-xl">
                <h2 data-reveal className="text-3xl font-serif font-normal tracking-tight text-balance md:text-5xl">See it on your own price list</h2>
                <p data-reveal className="mt-4 text-lg text-ink/80">Book a demo and we will show {site.name} with your prices and a few of your typical jobs. It takes about half an hour.</p>
              </div>
              <DemoForm />
            </div>
          </div>
        </section>
      </main>
      <SiteFooter />
    </div>
  )
}
