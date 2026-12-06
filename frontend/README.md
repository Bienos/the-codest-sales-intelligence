# Frontend

React 18 + TypeScript single-page app, built with Vite. In production the API serves the built files from `dist/`.

## Commands

```bash
npm ci
npm run dev         # dev server; forwards /api and /webhooks to http://localhost:8000 (change with RI_API=...)
npm run build       # type check + production build into dist/
npm run typecheck
npm run check:ui    # headless check of every screen (needs a running API, BASE and TOKEN set; see .github/workflows/ci.yml)
```

## Folders

```
frontend/
├── index.html
├── src/
│   ├── main.tsx, App.tsx   start-up and routes (every page and its permission is listed in App.tsx)
│   ├── api.ts              all calls to the backend
│   ├── locale.tsx, locales/  translations (Polish)
│   ├── pages/              one file per screen (Today, Accounts, Tenders, Competitors, Admin…)
│   ├── components/         shared pieces (Sidebar, Signals, Markdown, ui.tsx…)
│   └── styles/             CSS per screen; styles.css and components.css are the base
├── design-system/          tokens, fonts, landing styles and HTML previews of components
├── public/                 favicons, social image, brand files (see public/brand/README.md)
└── visual/                 UI check script and its sample-data seeder
```

## Where to change things

- **Menu**: `src/components/Sidebar.tsx` (`sections()`).
- **A new page**: add a file in `src/pages/`, its route in `src/App.tsx`, its styles in `src/styles/`.
- **Colours, spacing, fonts**: `design-system/tokens.css` and `design-system/fonts.css`.
