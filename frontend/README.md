# PodFlow frontend

Next.js, React, TypeScript, and Tailwind application shell managed with Bun.

```powershell
bun install --frozen-lockfile
bun run dev
```

The public marketing page can run without frontend environment variables. Account sign-in requires the public Supabase settings described below. Do not copy the repository-root `.env.example` into this directory: it contains server-side configuration and credentials placeholders. Set only browser-safe `NEXT_PUBLIC_*` values here when a specific frontend feature requires them.

Run `bun run lint`, `bun run typecheck`, and `bun run build` before review.

Only `NEXT_PUBLIC_*` values are available to browser code. Do not put Supabase
service-role keys, database URLs, JWT-signing secrets, OAuth client secrets, or
model-provider keys in `.env.local`.

## Public marketing page

`/` is the public marketing page (spec: `docs/14_Marketing_Landing_Page_UI_UX_Spec.md`).
The homepage opens an illustrative citation and research brief in the browser
without calling the backend. **Get started** goes directly to account creation,
and **Sign in** opens the returning-user form.

### Production configuration

**Production deployments must set `NEXT_PUBLIC_SITE_URL`** to the canonical origin
(origin only, for example `https://example.com`). It drives the canonical URL, the
`sitemap.xml` entry, `robots.txt`'s sitemap line, JSON-LD `url`, and absolute
`og:image`/`twitter:image` URLs. If it is unset, a production build prints a warning,
emits no canonical URL or sitemap entry, and Next.js falls back to `localhost` for
the share-image URL, which is wrong for a public site.

Only production deployments are indexable: Vercel previews (`VERCEL_ENV` other than
`production`) and non-production builds send `noindex` and disallow crawling.

Optional: `NEXT_PUBLIC_VITALS_ENDPOINT` makes the page send Core Web Vitals to that URL
via `sendBeacon` (its origin is added to the CSP `connect-src`). Unset, nothing is sent;
in development the metrics are logged to the console.

### Security headers

`next.config.ts` sets a Content-Security-Policy (no nonces; the page is statically
prerendered), `Referrer-Policy`, `X-Content-Type-Options`, `X-Frame-Options` and
`Permissions-Policy` in production builds. Extend `connect-src` deliberately when the
authenticated app starts calling the API or Supabase.

### Checks

```powershell
bun run lint
bun run typecheck
bun run build
bunx playwright install chromium   # once
bun run test:e2e                   # runs against `next start`; build first
```

`test:e2e` covers horizontal overflow at 375/768/1280px, axe WCAG A/AA, the skip link,
mobile navigation, sample citation and preview interaction, account entry,
`prefers-reduced-motion`, no-JavaScript visibility, metadata/JSON-LD and security
headers. If Playwright's Chromium is not installed, use an installed browser:
`$env:PW_CHANNEL="msedge"; bun run test:e2e`.

### Developer preview sign-in

In development, select Developer preview sign in on the sign-in page. The email and password are in `backend/data/user.json`. The preview session is tab-scoped and does not provide a Supabase token for protected backend APIs. The sign-in endpoint is available only from the local development frontend. Sign out or close the tab to clear the preview session.

### Account sign-in

Set `NEXT_PUBLIC_SUPABASE_URL` and `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` in `frontend/.env.local`, and `NEXT_PUBLIC_API_URL` to the backend origin. Set backend `SUPABASE_URL` to the same project and `APP_URL` to the frontend origin for CORS. Use only a publishable key in the frontend; keep secret keys on the server. The backend also requires its configured database, migrations, restricted runtime role, and asymmetric Supabase signing keys.

Use **Get started** to create an account and **Sign in** to return. Add the
frontend's absolute `/login` and `/login?mode=reset` URLs to the Supabase Auth
redirect allow list for each deployment. The first is used for signup
confirmation, and the second for the **Forgot your password?** flow. Configure
Supabase Auth email delivery for the environments that send these emails.
Sign out ends the Supabase session. The development preview remains available
through its separate sign-in option and does not authenticate backend requests.
