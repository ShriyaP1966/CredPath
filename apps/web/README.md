# CredPath web app (`apps/web`)

React + TypeScript frontend owned by M2. This is the T0 scaffold: design tokens,
i18n, accessible application shell, lint/test/build/locale gates.

## Requirements

- Node.js 22.12+ (CI uses the LTS line)
- npm 10+

## Quick start

```bash
cd apps/web
npm ci
npm run dev
```

The app starts on `http://localhost:5173`. There is no mock API in T0; the only
route data is static UI text from the locale files.

## Environment

| Variable            | Default | Meaning                                   |
| ------------------- | ------- | ----------------------------------------- |
| `VITE_API_BASE_URL` | empty   | API origin. Empty = same-origin requests. |
| `PORT`              | `5173`  | Vite dev-server port.                     |
| `PREVIEW_PORT`      | `4173`  | Vite preview port.                        |
| `E2E_PORT`          | `4173`  | Playwright dev-server port.               |

Copy `.env.example` to `.env` only if you need to point at a separate dev API.
Never commit `.env`.

## Scripts

| Script              | What it does                                                    |
| ------------------- | --------------------------------------------------------------- |
| `npm run dev`       | Vite dev server                                                 |
| `npm run lint`      | ESLint (jsx-a11y + `i18next/no-literal-string`)                 |
| `npm run typecheck` | TypeScript project build with no emit                           |
| `npm run test`      | Vitest + Testing Library                                        |
| `npm run test:e2e`  | Playwright + axe (needs `npx playwright install chromium`)      |
| `npm run build`     | Type-check, Vite production build, then the no-MSW bundle guard |
| `npm run preview`   | Serve `dist/` locally                                           |
| `npm run lhci`      | Lighthouse CI budgets (accessibility, LCP, initial JS)          |
| `npm run format`    | Prettier write                                                  |

## Locales

- Every user-visible string lives in `src/locales/en.json` and `hi.json`.
- Hindi is marked `_meta.status = "draft"` until a fluent reviewer signs off.
- ESLint fails the build on raw JSX text and on `alt` / `aria-label` /
  `aria-description` / `title` / `placeholder` literals.
- The root gate `make check-locales` compares:
  1. `contracts/emitted_keys.json` (keys M1/M3 can emit),
  2. every `label_key` in `configs/schemas/*.schema.yaml`,
  3. English and Hindi.
     It fails on any missing key and on any locale drift from English.

`contracts/emitted_keys.json` accepts `{"keys": [...]}`, `{"emitted_keys":
[...]}`, or a bare array. Keys use dot paths (`status.approved.label`). Metadata
segments starting with `_` are ignored.

## Design tokens and accessibility baseline

- `src/styles/tokens.css` is the only place with hex colors. Components use
  Tailwind utilities mapped from those tokens.
- `src/styles/tokens.test.ts` recomputes every text pair (>= 4.5:1) and UI border
  pair (>= 3:1), and fails if a hex value appears in TS/TSX.
- Status badges render a distinct icon shape plus text, never color alone.
- Skip link is the first tab stop; focus is always visible; the disclaimer
  footer is on every route; no external font/CDN requests.
- Layout is checked at 360 px by Playwright and must survive 200% zoom.

## Serving the built app from FastAPI (`make demo`)

Build with the API base left empty:

```bash
VITE_API_BASE_URL= npm run build
```

Serve `apps/web/dist/` from the FastAPI process so the UI and API share an
origin. Because the app uses `BrowserRouter`, the server needs an SPA fallback:
unknown non-`/v1` paths return `index.html`, while `/v1/*` stays with the API.

## T0 definition of done

```bash
npm run lint
npm run test
npm run build
cd ../.. && make check-locales
```

Plus the four manual checks in the T0 checklist (keyboard/skip link, contrast,
360 px + 200% zoom, locale switch). Record them in `docs/manual-test-log.md`
once QA runs them.
