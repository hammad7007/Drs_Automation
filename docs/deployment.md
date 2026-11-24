# Deployment

One Linux server running Docker is enough to start (4 vCPU / 8 GB RAM; the worker runs Chromium).
File storage is an external S3-compatible bucket. Everything else runs from `docker-compose.prod.yml`.

## What runs

| Service | Purpose |
|---|---|
| `proxy` (Caddy) | Public entry on ports 80/443. Gets and renews the TLS certificate. Sends `/api/*` to the API, everything else to the web app. Rejects request bodies over 12 MB. |
| `web` | The Next.js web app. |
| `api` | The FastAPI backend. |
| `worker` | Generates posts, applies change requests, publishes. |
| `beat` | The scheduler: publishing every minute, calendar topics hourly, topic suggestions and subscription expiry daily. Run exactly one. |
| `migrate` | Runs once per deploy: database migrations, then sets the application role's password. |
| `postgres`, `redis` | Database and job queue. |

## Before the first deploy

1. **Domain:** point a DNS A record (for example `app.yourdomain.com`) at the server. Ports 80 and 443 must be open.
2. **Storage:** create a private S3-compatible bucket and an access key that can read and write it. Instagram
   downloads images through signed links to this bucket, so it must be reachable from the internet.
3. **Email:** an SMTP account. Sign-in codes are sent by email, so nothing works in production without it.
4. **OpenAI:** an API key with access to the models in `backend/app/config.py` (`OPENAI_MODEL`, `OPENAI_IMAGE_MODEL`).
5. **Meta app:** in the app's Facebook Login settings allow `https://<DOMAIN>/api/v1/social/facebook/callback`.
   Until Meta approves the app (Business Verification and App Review), only its admins and testers can connect.
6. **Bank details** for invoices.

## Deploy

```bash
git clone <your repository> doccontent && cd doccontent
cp .env.prod.example .env.prod      # fill in every value; see the comments in the file
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build
docker compose -f docker-compose.prod.yml --env-file .env.prod logs migrate   # should end with "application database role is ready"
```

Then open `https://<DOMAIN>`, sign in with an address listed in `PLATFORM_ADMIN_EMAILS`, and in the admin
dashboard: check **System health**, set prices on the plans and switch them on.

To update: `git pull`, then the same `up -d --build` command. Migrations run automatically.

## Backups

Nothing in this stack backs up the database for you. At minimum, run this daily from cron and copy the file off
the server:

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod exec -T postgres \
  pg_dump -U postgres -Fc doccontent > /backups/doccontent-$(date +%F).dump
```

Restore with `pg_restore -U postgres -d doccontent --clean`. Test a restore before you rely on it. Turn on
versioning on the storage bucket. Keep `.env.prod` backed up separately: without `TOKEN_ENCRYPTION_KEY`
every doctor has to reconnect Facebook and Instagram.

## Watching it

- **Admin dashboard → Overview:** system health (database, queue, storage, configuration), jobs waiting, AI usage and estimated cost.
- **Admin dashboard → Issues:** failed posts, failed publishing jobs, high-severity safety flags.
- **Logs:** `docker compose -f docker-compose.prod.yml logs -f api worker beat`.
- There is no external alerting or error tracking yet. Add an uptime check on `https://<DOMAIN>/login` and
  watch the Issues page until one is in place.

## Settings worth knowing

All settings are environment variables; defaults are in `backend/app/config.py`.

| Setting | What it does |
|---|---|
| `TRUSTED_DOMAINS` | The only sites research may search and cite. |
| `AI_PRICES` | Price list used for the cost estimates in the admin dashboard. Update it when provider prices change. |
| `MIN_VERIFIED_CLAIMS` | Fewer verified claims than this stops a post for the doctor's attention (default 3). |
| `GENERATE_DAYS_AHEAD` | How long before its date a calendar topic is generated (default 1 day). |
| `AUTH_REQUESTS_PER_IP_PER_HOUR` | Sign-in attempts allowed per address (default 30). |
| `SUPPORTED_LANGUAGES` | Language codes doctors may choose. A new language also needs slide headings in `backend/app/design.py`. |

## Known limits of this setup

- One server: if it is down, the product is down. The database, Redis and the app can be moved to managed
  services later without code changes (they are all addressed by URL).
- Slide fonts are downloaded from Google Fonts when an image is rendered, so the worker needs outbound internet.
- The worker runs two jobs at a time. Raise `--concurrency` in the compose file when posts start queuing
  (the admin dashboard shows jobs waiting).
