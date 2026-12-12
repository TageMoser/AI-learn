# Verk AI marketing website

The public website for Verk AI. It is separate from the app in the rest of this
repository and shares no code with it.

Built on the same code as the Verdan Medical website (Next.js, Tailwind, the same
scroll scene and motion), with Verk AI content and branding.

```bash
cd website
npm install
npm run dev
```

- `lib/site.ts`: the product name, the address demo requests go to, and the app link.
- `components/brand-mark.tsx` and `public/icon.svg`: the logo.
- `app/globals.css`: the colours (`--ink`, `--brand`).
- `app/page.tsx`: all the text on the page.

To deploy on Vercel, create a project from this repository with **Root Directory**
set to `website`.
