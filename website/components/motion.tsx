'use client'

import { useEffect } from 'react'

// Scroll-driven motion for the landing page:
// - [data-reveal] elements fade up and sharpen when they enter the viewport.
// - Children of [data-stagger] reveal one after another.
// - <html> gets .scrolled once the page leaves the top (header styling).
export function Motion() {
  useEffect(() => {
    const root = document.documentElement
    document.querySelectorAll<HTMLElement>('[data-stagger]').forEach((group) => {
      Array.from(group.children).forEach((child, i) => {
        const el = child as HTMLElement
        el.setAttribute('data-reveal', '')
        el.style.setProperty('--i', String(i))
      })
    })

    const els = document.querySelectorAll<HTMLElement>('[data-reveal]')
    const io = new IntersectionObserver(
      (entries) => {
        for (const e of entries) {
          if (e.isIntersecting) {
            const el = e.target as HTMLElement
            el.classList.add('is-in')
            io.unobserve(el)
            // Once revealed, drop the stagger delay so hover effects respond instantly.
            window.setTimeout(() => el.classList.add('revealed'), 2600)
          }
        }
      },
      { rootMargin: '0px 0px -8% 0px', threshold: 0.12 },
    )
    els.forEach((el) => io.observe(el))
    root.classList.add('motion-ready')

    const onScroll = () => root.classList.toggle('scrolled', window.scrollY > 12)
    onScroll()
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => {
      io.disconnect()
      window.removeEventListener('scroll', onScroll)
    }
  }, [])
  return null
}
