# Verk AI marketing website

The public website for Verk AI. It is separate from the app in the rest of this
repository and shares no code with it.

Next.js and Tailwind, with a scroll scene in the hero and reveal animations.

```bash
cd website
npm install
npm run dev
```

- `lib/site.ts`: the product name, the address demo requests go to, and the app link.
- `components/brand-mark.tsx`, `public/brand/` and `public/icon.svg`: the logo.
- `app/globals.css`: the colours (`--ink`, `--brand`).
- `app/page.tsx`: all the text on the page.
- `lib/photos.ts`: the field photos behind the hero card and the data section.

To deploy on Vercel, create a project from this repository with **Root Directory**
set to `website`.
