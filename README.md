# DocContent AI

AI-assisted healthcare content for doctors: research, drafting, design, doctor approval, publishing.
Architecture, MVP scope and decisions: [docs/architecture.md](docs/architecture.md).

## Status

**Phase 6 (commercial) — plans, bank-transfer billing, admin dashboard, analytics, deployment.**

- Plans, prices, trial length and limits are edited in the admin dashboard, not in code.
  Four plans are seeded switched off and without prices; set prices and switch them on.
- Billing by bank transfer: the doctor chooses a plan and gets an invoice with the bank
  details and a reference; an admin records the payment, which activates the plan. Renewals
  extend the paid period. A daily job reminds owners 5 days before the end and expires
  ended plans; an expired account cannot create or publish posts.
- Plan limits enforced: posts per month, accounts per post, formats, languages, change
  requests per post, AI topic requests per day.
- Admin dashboard (sign in with an email in `PLATFORM_ADMIN_EMAILS`): metrics and monthly
  recurring revenue, tenants (search, filter, suspend), plans, invoices and payments, failed
  posts and publishing, high-severity safety flags, AI usage with estimated cost, system health.
- Admin "AI usage and cost": which API key is in use (last four characters only), models,
  tokens and requests, estimated cost this month, per day, per step and per account, and
  cost per post. Estimates come from the `AI_PRICES` price list, not the provider's invoice.
- Interface: sidebar navigation grouped by task (plan content, review and publish, insights,
  account) and a home screen with a setup guide that links to each step.
- Doctor pages: Subscription (plan, usage, invoices) and Analytics.
- Sign-in attempts are limited per IP address; a suspended tenant's users are locked out.
- Production stack: `docker-compose.prod.yml` (TLS proxy, web, API, worker, scheduler,
  database, queue). See [docs/deployment.md](docs/deployment.md).

Documents: [deployment](docs/deployment.md), [security and medical governance](docs/security.md),
[user guide](docs/user-guide.md), [architecture](docs/architecture.md). API reference: `/docs`
on the running API.

Not built: online card payments, a second sign-in factor for admins, malware scanning of
uploads, automated backups, error tracking and alerting, platform engagement analytics,
LinkedIn and website publishing, WhatsApp notifications, clinic accounts with several doctors.

**Phase 5 (publishing) — approved posts go out. Tested against a fake Meta; not yet proven on a real Page.**

- Social accounts page: "Connect with Facebook" sends the doctor to Facebook's own login.
  Their Page, and the Instagram professional account linked to it, are stored with the
  Page token encrypted. Tokens are never returned by the API.
- Publish now or schedule, to Facebook (text, single image, multi-image) and Instagram
  (single image, carousel). One job per version, account and language, so nothing posts twice.
- Only an approved version is ever sent: each job names the exact version and its approval,
  and both are re-checked immediately before sending. Editing a scheduled post cancels it.
- Failures: temporary errors retry after 1, 5 and 15 minutes; an expired token marks the
  account "needs reconnecting"; a timeout is never retried automatically (it could post twice).
- Unpublish removes the post from Facebook. Instagram's API has no delete; the doctor is told
  to remove it in the app.
- WhatsApp: a "Share to WhatsApp" button on approved posts (the phone's share sheet with
  images and caption; on desktop it downloads the images and copies the caption). Automatic
  posting into existing WhatsApp groups is not possible through official APIs.

To use it: set `META_APP_ID`, `META_APP_SECRET` and `TOKEN_ENCRYPTION_KEY` in `backend/.env`,
enable Facebook Login and the Page/Instagram permissions on the Meta app, and run the worker
and the scheduler. While the Meta app is in development mode, only its admins and testers
can connect. Instagram needs images at a public address, so it does not work with the local
storage stand-in.

Not built: LinkedIn, website/CMS publishing, Instagram's AI-content disclosure flag,
engagement analytics.

**Phase 4 (approval, feedback, versions, notifications) — the doctor reviews and decides.**

- Approve, reject, or ask for changes in plain words ("make it simpler", "use Urdu",
  "change the image", "change the topic"). The AI applies the request and produces a new
  version, still using only the verified claims; anything it could not do is reported.
- The doctor can edit the caption directly. Every change is a new version; versions are
  never overwritten and earlier ones stay viewable.
- An approval belongs to one exact version. Any edit or change request after approval
  creates a new version that needs its own approval. Staff accounts cannot approve.
- Notifications in the app and by email: draft ready, changes ready, needs attention,
  failed, new topic suggestions. A daily job suggests topics unless the doctor paused it.
- Limits: 5 change requests per post by default (plan setting `revisions_per_post`).

Not built: WhatsApp notifications (needs a Meta WhatsApp Business number and approved
templates), approving from an email link without signing in.

**Phase 3 (research, content, design) — a topic becomes a draft post awaiting approval.**

- Research: the AI searches only trusted medical sites and returns claims with verbatim
  quotes. The system then fetches each page itself and keeps only claims whose quote is
  really on the page. Fewer than 3 verified claims stops the post for the doctor's attention.
- Writing: the draft is written from verified claims only, then translated (Urdu) if needed.
  References are built from the verified claims, never written by the model.
- Safety flags: fixed rules (doses, urgent-care wording, age thresholds, conflicting or
  unverified sources) plus a model review, shown at the top of the post.
- Design: a text-free AI illustration, composed with exact text, brand colours and logo by
  headless Chromium. Formats: single image, 5-slide carousel, text only.
- Background worker (Celery + Redis) runs the pipeline; an hourly job starts calendar topics
  one day before they are due. Monthly post quota from the plan is enforced.
- Web app: Posts page with live status, preview, flags, research and sources.

**Phase 2 (onboarding, branding, topics, calendar) — backend and web app.**

- Web app (Next.js): sign-in, 5-step onboarding wizard, overview, topics, content calendar,
  brand settings, profile settings.
- Doctor profile with audience, languages, tone, posting frequency, formats, platforms,
  topics to avoid and disclaimer.
- Branding: colours, fonts, logo upload. Uploads of previous posts and other material
  (type checked from file content, 10 MB limit, private per tenant).
- Topics: manual entry with near-duplicate warning, AI suggestions to accept or reject,
  AI monthly calendar that fills free posting days, one topic per day.
- AI usage is recorded per tenant; AI requests are limited per day and need an active
  subscription or trial. AI features need `OPENAI_API_KEY`; without it they answer 503.

Uploaded documents are stored but still not read by the AI. Uploaded documents are stored but not yet read by the AI. See the roadmap in the
architecture document.

**Phase 1 (foundation):**

- Multi-tenant data model with Postgres row-level security: the API connects as a restricted
  role and every tenant-owned table is filtered by the database itself.
- Passwordless login (6-digit email code), server-side sessions, roles
  (`owner`, `doctor`, `staff`, `platform_admin`).
- First login creates the tenant on the one-month free trial plan.
- Append-only audit log.
- Endpoints: `/api/v1/auth/*`, `/api/v1/profile`, `/api/v1/admin/tenants`, `/health`.
  Interactive API docs at `/docs` when the server is running.

## Try it locally in Docker (nothing else to install)

Needs Docker Desktop and a `backend/.env` containing at least `SECRET_KEY`, `OPENAI_API_KEY` and
`TOKEN_ENCRYPTION_KEY` (see `backend/.env.example`).

```bash
docker compose -p doccontent-local -f docker-compose.local.yml up -d --build
```

- Web app: http://localhost:3000
- Email inbox: http://localhost:8025 — sign-in codes and notifications arrive here, not in real email.
- Admin dashboard: sign in as `admin@doccontent-local.com`.

Stop with `docker compose -p doccontent-local -f docker-compose.local.yml down` (add `-v` to erase the
data). Uploaded files and generated images are lost when the storage container is removed. Instagram
publishing cannot work locally; Facebook publishing and everything else can.

## Run for development (code reloads as you edit)

Requirements: Docker Desktop, [uv](https://docs.astral.sh/uv/), Node.js 22.

```bash
docker compose up -d                 # Postgres :5433, S3 stand-in :9000, Redis :6379 (dev only)
cd backend
cp .env.example .env                 # then set SECRET_KEY, and OPENAI_API_KEY for AI features
uv sync
uv run playwright install chromium   # once; renders the post images
uv run alembic upgrade head
uv run uvicorn app.main:app --reload # API on http://localhost:8000

# in a second terminal, from backend/: the worker that generates posts
uv run celery -A app.worker worker --loglevel=info --pool=solo   # --pool=solo is for Windows
# third terminal: the scheduler (scheduled publishing every minute, hourly calendar topics,
# daily topic suggestions). Needed for scheduled posts and automatic retries.
uv run celery -A app.worker beat --loglevel=info

cd ../frontend
npm install
npm run dev                          # web app on http://localhost:3000
```

The web app forwards `/api/*` to the backend (`API_URL`, default `http://localhost:8000`).

With `ENV=development` and no `SMTP_HOST`, login codes are written to the API log instead of
being emailed. In any other environment a missing `SMTP_HOST` is an error.

To become a platform admin, put your email in `PLATFORM_ADMIN_EMAILS` before your first login.

## Tests

```bash
cd backend
uv run pytest
```

Tests use the separate `doccontent_test` database created by `docker/initdb` and truncate it
between tests. They never use `DATABASE_URL`; override with `TEST_DATABASE_URL` and
`TEST_MIGRATION_DATABASE_URL` if needed.

## Layout

```
frontend/             Next.js web app (app/ routes, components/ screens, lib/api.ts client)
backend/app/          FastAPI application (auth, onboarding, topics, llm, storage, admin routes)
backend/migrations/   Alembic migrations, hand-written SQL
backend/tests/        pytest suite (needs the dev Postgres)
docker/initdb/        dev-only database bootstrap
docs/                 architecture and decisions
```
