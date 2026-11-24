# DocContent AI — Architecture & MVP Scope (Phase 1 analysis)

Status: proposal for sign-off. No code written yet. Date: 2026-11-24.
External facts (Meta limits, prices) were checked on this date and are marked **[verify]** where the source was third-party or conflicting.

---

## 0. Assumptions and missing requirements

Assumptions made so work can proceed (correct any that are wrong):

| # | Assumption | Why it matters |
|---|---|---|
| A1 | First market is Pakistan (English + Urdu, pediatricians). | Drives payments, WhatsApp pricing, Urdu rendering, regulation. |
| A2 | A **tenant is the billing account**. A solo doctor is a tenant with one doctor profile; a clinic is a tenant with many. | Clinic support later needs no schema change. |
| A3 | Content is general health education for the public. No patient data enters the system. | Keeps us out of PHI/HIPAA-class obligations. Uploads are scanned and the UI says so. |
| A4 | The platform owns one WhatsApp Business number for notifications/approvals. Doctors do not need their own WhatsApp Business Platform account in MVP. | Removes the largest onboarding obstacle. |
| A5 | Video means **scripts only** in MVP. No rendered video/reels. | Video generation is expensive and a separate product. |
| A6 | Doctors approve on a phone, mostly from a link. | Mobile-first approval screen is the most important UI. |

Decisions confirmed by the product owner (2026-11-24):

- **Market:** Pakistan first (A1 confirmed).
- **Commercial model:** packages defined by content volume and platforms. Every new account gets a **one-month free trial with premium features switched off**. After the trial, payment is by **bank transfer**: the system issues an invoice with bank details, the doctor pays, and an admin records the payment to activate the plan. No payment gateway in MVP.
- **AI provider:** OpenAI ("ChatGPT") models for research, generation, images and embeddings (§8).
- **Clinical review:** a clinician will review safety rules and sample output before launch.

Still open:

1. ~~Legal entity and payment gateway~~ — resolved: bank transfer, see above. A gateway adapter can be added later without schema changes.
2. **Liability position.** Terms must state the doctor is the publisher and clinically responsible. Needs a lawyer, and a check against PMDC rules on advertising by practitioners.
3. **Platform-side clinical reviewer.** Someone medically qualified should review the safety rules and sample output before launch. Not a software deliverable, but a launch gate.
4. **Data residency / hosting region.** Assumed none required.
5. **Price points.** The cost model in §11 sets a floor; plans are admin-configured.
6. **Who answers support** when a publish fails or a token expires.

---

## 1. Recommended product architecture

**A modular monolith, not microservices.** One FastAPI codebase, one Postgres, one Redis, one worker pool. Service boundaries are Python modules with typed inputs/outputs, so any of them can be extracted later. At hundreds to low thousands of doctors generating one post a day each, load is tiny (about one pipeline run per doctor per day); the hard problems are correctness, approval integrity and third-party APIs, not scale.

Key decisions:

| Decision | Choice | Reason |
|---|---|---|
| Tenancy | Shared database, `tenant_id` on every tenant-owned row, enforced by **Postgres Row-Level Security** | Isolation is enforced by the database even if an endpoint forgets a filter. |
| Pipeline orchestration | Explicit **state machine on `content_posts.status`** + Celery tasks per step | Auditable, resumable, easy to show to the doctor. LangGraph adds a dependency without adding anything this does not do. |
| AI providers | Thin `LLMProvider` / `ImageProvider` / `SearchProvider` interfaces, one implementation each at first | Requirement: no vendor lock-in. Interfaces are justified here because swapping is an explicit requirement. |
| Text in images | **HTML/CSS templates rendered by headless Chromium (Playwright)** | Exact text, logos and brand colors. Chromium shapes Urdu Nastaliq and RTL correctly; image models cannot. |
| Illustrations | Image model generates text-free illustration/background only; results cached and reusable | Cost control and no garbled text. |
| Research vs. content | Separate tables, separate services, separate prompts | Requirement; also lets research be reused. |
| Approval integrity | Approval row is bound to one immutable `content_version_id`; publisher refuses anything else | "Never publish unapproved content" becomes a database invariant, not a convention. |
| Auth | Email/phone one-time-code login, server-side sessions in Redis, httpOnly cookies | Non-technical users; no passwords to forget; easy revocation. |
| WhatsApp groups | One-tap share kit, not automation | See §7 — official API cannot post to existing groups. |

---

## 2. System architecture diagram

```mermaid
flowchart TB
  subgraph Clients
    D[Doctor web app<br/>Next.js, mobile-first]
    A[Admin dashboard<br/>Next.js]
    W[Doctor's WhatsApp]
  end

  subgraph Edge
    N[Reverse proxy / TLS<br/>rate limiting]
  end

  subgraph Backend["FastAPI application (modular monolith)"]
    API[REST API<br/>auth, RBAC, tenant context]
    WH[Webhooks<br/>WhatsApp, payment gateway]
  end

  subgraph Workers["Celery workers + beat"]
    P[Pipeline tasks<br/>research → generate → design → safety]
    PUB[Publishing tasks<br/>adapters + retries]
    NOTIF[Notification tasks]
    SCHED[Beat scheduler<br/>daily calendar scan, token refresh, renewals]
    R[Renderer<br/>Playwright/Chromium HTML→PNG]
  end

  subgraph Data
    PG[(PostgreSQL + pgvector<br/>RLS per tenant)]
    RD[(Redis<br/>queue, sessions, locks)]
    S3[(S3-compatible storage<br/>uploads, assets)]
  end

  subgraph External
    LLM[LLM provider]
    SRCH[Web search / fetch<br/>allow-listed medical domains]
    IMG[Image generation provider]
    META[Meta Graph API<br/>Facebook Pages, Instagram]
    WA[WhatsApp Cloud API]
    LI[LinkedIn API]
    CMS[WordPress / webhook]
    MAIL[Email provider]
    PAY[Payment gateway]
  end

  D --> N
  A --> N
  N --> API
  W <--> WA
  WA --> WH
  PAY --> WH
  API --> PG
  API --> RD
  API --> S3
  WH --> RD
  RD --> P
  RD --> PUB
  RD --> NOTIF
  SCHED --> RD
  P --> LLM
  P --> SRCH
  P --> IMG
  P --> R
  P --> PG
  R --> S3
  PUB --> META
  PUB --> LI
  PUB --> CMS
  PUB --> PG
  NOTIF --> WA
  NOTIF --> MAIL
```

Deployment units (Docker Compose): `web` (Next.js), `api`, `worker` (includes Chromium), `beat`, `postgres`, `redis`, `minio` (dev only; managed object storage in production), `proxy`.

---

## 3. Database ERD

Conventions: UUID primary keys, `created_at`/`updated_at` on every table, `tenant_id` + RLS policy on every tenant-owned table, composite indexes starting with `tenant_id`. Status columns are Postgres enums or checked text.

```mermaid
erDiagram
  tenants ||--o{ users : has
  tenants ||--o{ clinics : has
  tenants ||--o{ doctor_profiles : has
  tenants ||--|| subscriptions : has
  subscription_plans ||--o{ subscriptions : defines
  subscriptions ||--o{ invoices : bills
  invoices ||--o{ payments : paid_by
  specialties ||--o{ doctor_profiles : classifies
  clinics ||--o{ doctor_profiles : employs
  users ||--o| doctor_profiles : may_be
  doctor_profiles ||--|| doctor_branding : has
  doctor_profiles ||--o{ knowledge_documents : uploads
  knowledge_documents ||--o{ knowledge_chunks : split_into
  doctor_profiles ||--o{ social_accounts : connects
  doctor_profiles ||--o{ topic_suggestions : receives
  doctor_profiles ||--o{ content_topics : owns
  topic_suggestions ||--o| content_topics : accepted_as
  content_topics ||--o| content_calendar : scheduled_in
  content_topics ||--o{ research_sessions : researched_by
  research_sessions ||--o{ research_claims : yields
  research_claims }o--o{ research_sources : supported_by
  content_topics ||--o{ content_posts : produces
  content_posts ||--o{ content_versions : versions
  content_versions ||--o{ generated_assets : renders
  content_versions ||--o{ safety_flags : flagged_by
  content_versions ||--o| approval_requests : reviewed_in
  approval_requests ||--o{ approval_feedback : collects
  content_versions ||--o{ publishing_jobs : published_by
  social_accounts ||--o{ publishing_jobs : target
  publishing_jobs ||--o{ publishing_logs : logs
  users ||--o{ notifications : receives
  tenants ||--o{ usage_records : meters
  tenants ||--o{ audit_logs : records

  tenants { uuid id PK
    text name
    text kind "solo|clinic"
    text status }
  users { uuid id PK
    uuid tenant_id FK
    text email
    text phone
    text role "owner|doctor|staff|platform_admin" }
  doctor_profiles { uuid id PK
    uuid tenant_id FK
    uuid specialty_id FK
    text display_name
    text qualifications
    jsonb audience
    text[] languages
    text tone
    jsonb topics_to_avoid
    text disclaimer
    bool auto_suggest_paused }
  subscription_plans { uuid id PK
    text code
    jsonb limits "posts, social accounts, formats, seats"
    jsonb prices "monthly, annual, currency"
    int trial_days
    bool active }
  subscriptions { uuid id PK
    uuid tenant_id FK
    uuid plan_id FK
    text status "trialing|active|past_due|expired|cancelled"
    date period_start
    date period_end }
  social_accounts { uuid id PK
    uuid tenant_id FK
    uuid doctor_id FK
    text platform
    text external_id
    bytea token_ciphertext
    timestamptz token_expires_at
    text status }
  content_topics { uuid id PK
    uuid tenant_id FK
    uuid doctor_id FK
    text title
    text source "manual|ai|calendar|whatsapp"
    vector embedding
    text status }
  research_sessions { uuid id PK
    uuid tenant_id FK
    uuid topic_id FK
    jsonb summary
    jsonb brief
    text status }
  research_claims { uuid id PK
    uuid session_id FK
    text claim
    text verification "verified|unverified|conflicting"
    text supporting_quote }
  research_sources { uuid id PK
    text url
    text publisher
    text title
    date published_on
    timestamptz fetched_at
    text content_hash }
  content_posts { uuid id PK
    uuid tenant_id FK
    uuid topic_id FK
    uuid current_version_id FK
    text format
    text status
    timestamptz scheduled_for }
  content_versions { uuid id PK
    uuid post_id FK
    int version_no
    jsonb content "title, body, caption, hashtags, refs"
    text language
    text created_by "ai|doctor"
    text content_hash }
  approval_requests { uuid id PK
    uuid tenant_id FK
    uuid version_id FK
    text status "pending|approved|rejected|changes_requested|superseded"
    uuid decided_by FK
    timestamptz decided_at }
  publishing_jobs { uuid id PK
    uuid tenant_id FK
    uuid version_id FK
    uuid approval_id FK
    uuid social_account_id FK
    text idempotency_key UK
    text status
    int attempts
    text external_post_id
    text external_url }
  usage_records { uuid id PK
    uuid tenant_id FK
    text kind "llm|image|search|whatsapp|post"
    text provider
    numeric quantity
    numeric cost_usd
    uuid post_id }
```

Changes made during implementation (Phase 2):

- **Topics are one table.** `topic_suggestions`, `content_calendar` and `content_topics` became a single `content_topics` table: a suggestion is a row with status `suggested`, and the calendar is the accepted rows that have a `scheduled_for` date. A unique index allows one topic per doctor per day.
- **`usage_records` stores token counts**, not dollar cost; cost is computed in reports from current prices.
- **`knowledge_chunks` and embeddings are deferred to Phase 3**, when the generator first reads uploaded material. Duplicate-topic detection currently uses Postgres trigram similarity (catches near-identical wording only); the AI is also given the topic history and told not to repeat it.
- **Dev file storage** uses `adobe/s3mock`; the MinIO image is no longer published.

Changes made during implementation (Phase 3):

- **No separate `research_sources` table.** Each `research_claims` row carries its source URL, title, the quote, the verification result, and the hash and fetch time of the page it was checked against. Cross-tenant reuse of evidence (a cost lever in §11) is therefore not built yet.
- **One version row holds all languages**: `content = {"en": {...}, "ur": {...}, "references": [...]}`.
- **Trusted domains are one global list** in configuration (`TRUSTED_DOMAINS`), not yet per specialty or admin-editable.
- **One slide template** with cover, list, warning and closing variants, rather than several designs.
- **Measured on real runs (2026-11-24):** a bilingual 5-slide carousel took 166 s and a single-image post 134 s. Research used about 61k input tokens and 8 searches; the illustration about 1,750 image output tokens. At the prices in §8 that is roughly $0.30 per post before any optimisation, below the §11 estimate. Two runs is not a benchmark.

Changes made during implementation (Phases 4 and 5):

- **Approval is one row per version** (`approval_requests.version_id` is unique). Every new version, whoever made it, goes through one function that supersedes earlier approvals, cancels scheduled publishing jobs and opens a new pending approval.
- **Publishing jobs carry `version_id` and `approval_id`.** The publisher re-checks both immediately before sending; a job whose approval is no longer valid is cancelled, not sent.
- **Tokens are encrypted with one application key** (`TOKEN_ENCRYPTION_KEY`, Fernet) from the environment, not yet envelope encryption with a KMS as §3 describes. Move the key to a secret manager for production.
- **Slides are stored as JPEG** because Instagram's publishing API only accepts JPEG.
- **Plan limit `social_accounts` is applied per post** (how many accounts one post may be published to), not to how many accounts are connected.
- **Not built:** LinkedIn and website adapters, WhatsApp notifications, Meta's data-deletion callback (required before App Review).

Notes on design choices:

- **`research_sources` is a global table** (public web pages are not tenant data). `research_sessions` and `research_claims` are tenant-owned. This lets verified evidence be reused across tenants (§11) without leaking any tenant's content.
- **Added beyond the brief:** `knowledge_chunks` (pgvector needs a chunk table), `research_claims` (the claim→source link is the core governance record), `safety_flags`, `invoices`, `payments`.
- **`content_versions` is append-only.** Edits create a new row. `approval_requests.version_id` plus a check in the publisher (`approval.version_id == post.current_version_id AND approval.status = 'approved'`) means any edit after approval makes the post unpublishable until re-approved, by construction. A trigger marks the old approval `superseded`.
- **`publishing_jobs.idempotency_key`** = hash(version_id, social_account_id). Unique constraint prevents double-posting on retry.
- **Tokens** are stored as ciphertext (envelope encryption: per-row data key wrapped by a master key held in KMS/secret manager, never in the DB).
- **`audit_logs`** is insert-only (no UPDATE/DELETE grants for the app role).

---

## 4. Module breakdown

Backend layout (`backend/app/`):

| Module | Responsibility | Key inputs → outputs |
|---|---|---|
| `core/` | Config, DB session with `SET LOCAL app.tenant_id`, auth, RBAC, encryption, rate limiting, audit | — |
| `tenancy/` | Tenants, users, invitations, roles | — |
| `onboarding/` | Wizard state, profile, branding, uploads, knowledge ingestion | files → chunks + embeddings |
| `topics/` | `TopicDiscoveryService`: manual topics, AI suggestions, monthly calendar, de-duplication | profile + history → ranked topics (rejects near-duplicates by embedding similarity) |
| `research/` | `MedicalResearchService`, `SourceVerificationService` | topic + specialty + audience → `ResearchSummary{claims[], sources[], conflicts[], brief}` |
| `safety/` | `MedicalSafetyService` | version or claims → `SafetyFlags[]` with severity; high severity blocks sending for approval without a visible warning |
| `content/` | `ContentGenerationService`, `TranslationService`, `FeedbackProcessingService` | brief + profile → `ContentDraft` (JSON schema); draft + feedback → new version |
| `design/` | `ImageGenerationService` (illustration), `ImageCompositionService` (HTML→PNG), template registry | draft + branding + template → assets per platform size |
| `approval/` | `ApprovalService`: requests, decisions, signed approval links, reset on edit | — |
| `publishing/` | `PublishingService` + adapters: `facebook`, `instagram`, `whatsapp_share`, `linkedin`, `wordpress` | approved version + account → external post ID/URL |
| `notifications/` | `NotificationService`: in-app, email, WhatsApp templates | event → deliveries |
| `billing/` | Plans, subscriptions, usage metering, quota checks, invoices, gateway adapter | — |
| `admin/` | Platform metrics, tenant management, cost reports, safety flag review | — |
| `tasks/` | Celery tasks: thin wrappers that call services and advance the state machine | — |

Every AI call goes through one helper that enforces: JSON-schema output, validation, bounded retries, logging of prompt version, and a `usage_records` row with tenant and cost.

Frontend (`frontend/`): Next.js App Router, Tailwind. Doctor app with the 12 navigation items from the brief; admin app under `/admin` with a separate role guard. The approval screen is designed for a phone first.

API surface (REST, `/api/v1`, OpenAPI generated by FastAPI):

| Group | Endpoints (summary) |
|---|---|
| `auth` | request code, verify code, logout, session |
| `onboarding` | get/save step, complete |
| `profile`, `branding` | CRUD, logo upload, template preview |
| `knowledge` | upload, list, delete |
| `topics` | create, list, suggest, accept/reject suggestion, pause suggestions |
| `calendar` | generate month, list, reschedule, remove |
| `research` | get session, claims, sources for a topic |
| `posts` | list/filter by status, get, versions, regenerate text, regenerate image, edit caption, change language/length |
| `approvals` | pending list, approve, reject, request changes (free-text feedback) |
| `publishing` | schedule, publish now, jobs, retry, unpublish, share kit |
| `social` | OAuth start/callback per platform, list, disconnect |
| `notifications` | list, mark read, preferences |
| `subscription` | current plan, usage, invoices, change plan |
| `admin/*` | metrics, tenants, plans (prices and quotas), subscriptions, payments, jobs, costs, safety flags, system health |
| `webhooks/*` | WhatsApp, payment gateway |

---

## 5. End-to-end workflow

```mermaid
stateDiagram-v2
  [*] --> TopicSubmitted
  TopicSubmitted --> ResearchInProgress : pipeline picks topic
  ResearchInProgress --> ContentGeneration : research summary + brief ready
  ResearchInProgress --> NeedsAttention : no reliable sources found
  ContentGeneration --> AwaitingApproval : draft + visuals + safety checks done
  AwaitingApproval --> ChangesRequested : doctor feedback
  ChangesRequested --> AwaitingApproval : new version generated
  AwaitingApproval --> Approved : doctor approves this version
  AwaitingApproval --> Rejected
  Approved --> AwaitingApproval : any edit (approval reset)
  Approved --> Scheduled
  Scheduled --> Published : all target platforms confirmed
  Scheduled --> PublishingFailed : retries exhausted
  PublishingFailed --> Scheduled : retry / reconnect account
  Published --> Unpublished : doctor or admin pulls post
  NeedsAttention --> TopicSubmitted : doctor edits topic
```

Daily run, per doctor (Celery beat fans out one task per doctor with a Redis lock keyed on doctor + date to prevent duplicates):

1. **Pick topic** from calendar; check plan quota; skip if subscription expired.
2. **Research.** LLM with web search/fetch restricted to an allow-list of domains for the specialty. Output: claims, each with source URL and a verbatim supporting quote.
3. **Verify.** For each claim: re-fetch the page, confirm the quote actually appears in the page text (plain string match — no model involved), record publisher and date, mark `verified`, `unverified` or `conflicting`. Unverified claims are either dropped or shown to the doctor as flagged; they never appear as established fact.
4. **Brief.** Source-backed content brief built only from verified claims.
5. **Generate content** against a JSON schema: title, intro, body, takeaways, parent guidance, warning signs, CTA, caption, hashtags, references, disclaimer. Translation to Urdu is a separate step so the English can be checked independently.
6. **Safety check.** Rules + classifier flag dosage, treatment advice, emergency content, age-specific guidance, anything not traceable to a verified claim.
7. **Design.** Select template → generate or reuse illustration → render each platform size.
8. **Send for approval.** In-app + email + WhatsApp notification with a signed link to the preview (image, caption, research summary, sources, platforms, time, flags).
9. **Decision.** Approve / reject / feedback. Feedback text goes to `FeedbackProcessingService`, which classifies it (text edit, image change, language, length, topic change) and produces a new version; back to step 6.
10. **Publish** the approved version at the scheduled time through each adapter; record post IDs/URLs; retry with backoff on transient errors; mark failed and notify on permanent errors (expired token, policy rejection).
11. **Notify** the doctor of the result. For WhatsApp groups, send the share kit link.

Failure handling: each step is idempotent and re-enterable from the stored status; failed tasks land in a dead-letter view in the admin dashboard with a retry button.

---

## 6. Recommended API integrations

| Purpose | Integration | Notes |
|---|---|---|
| Facebook Pages | Graph API, Page access tokens (`pages_manage_posts`, `pages_read_engagement`) | Requires Meta App Review + Business Verification because we serve other businesses. |
| Instagram | Instagram content publishing API (professional accounts only); container → publish flow, carousels supported | Media must be at a public URL. Daily cap is 50 or 100 posts per account depending on which Meta page you read — irrelevant at our volume, but read the live `content_publishing_limit` endpoint. An AI-generated-content disclosure flag is available at publish time; we should set it. **[verify exact permission string at submission]** |
| WhatsApp | WhatsApp Cloud API on the platform's own number | Notifications, approval prompts, topic intake. See §7. |
| LinkedIn | "Share on LinkedIn" (`w_member_social`) for personal profiles | Company pages need the Community Management API, which requires separate approval. Post-MVP. |
| Website | WordPress REST API (application passwords) + a generic signed webhook | Post-MVP. |
| Email | Any transactional provider behind an adapter | — |
| Payments | Adapter; gateway depends on entity (see §0) | Manual payment recording in MVP. |
| Trusted sources | WHO, UNICEF, AAP (aap.org, healthychildren.org), NHS, CDC, NICE, PubMed; national guidelines per market | Allow-list is per specialty and admin-editable. PubMed has a free API (E-utilities) worth using directly for journal lookups. |

**Start Meta App Review and Business Verification in week 1.** It is the longest external lead time (weeks, unpredictable) and needs a working demo plus privacy policy and data-deletion endpoint.

---

## 7. WhatsApp group publishing: feasibility and alternatives

**Finding: automated posting into a doctor's existing WhatsApp group is not possible through official APIs.**

What Meta's Groups API actually offers (Meta docs updated June 2026):

- Available only to businesses with **Official Business Account** status (the verified "blue tick"), which most individual doctors and small clinics will not have.
- **Maximum 8 participants per group**; up to 10,000 groups per number.
- Works only with **groups created through the API**. Existing groups cannot be adopted.
- Invite-only: the business cannot add people; users join via invite link.
- Reported as unavailable to numbers using Coexistence (the WhatsApp Business app and API on the same number) **[verify — from a provider's docs]**.

A patient/parent community group typically has dozens to hundreds of members and already exists. The Groups API serves a different use case (small support or concierge groups). Unofficial WhatsApp Web automation gets numbers banned and is excluded by the brief.

Delivery methods, in recommended order:

| # | Method | Feasible? | Role |
|---|---|---|---|
| 1 | **One-tap share kit.** After approval the doctor gets a link; the page uses the phone's native share sheet (Web Share API with the image file and caption) so they pick their group and send. Two taps. Fallback: download image + copy caption. | Yes, today, no approvals needed | **Primary for groups (MVP)** |
| 2 | **WhatsApp notifications and approval** from the platform's number: template message "Your post for today is ready" with a link; the doctor can reply with feedback or a new topic within the 24-hour window, handled by webhook. | Yes; templates need Meta approval | **MVP** |
| 3 | **WhatsApp Channel / Status.** Doctor posts via the share kit. I found no official publishing API for Channels. | Manual only | Document as a tip |
| 4 | **Opt-in broadcast** to patients' individual chats from the doctor's own WhatsApp Business Platform number (marketing templates, per-message fees, explicit opt-in required). | Yes, but each doctor needs their own business account and onboarding (embedded signup; we would need Tech Provider status) | Later, paid add-on |
| 5 | **Groups API** for eligible verified accounts | Only OBA holders, 8 members | Not worth building now |
| 6 | Manual publishing | Always | Fallback |

Costs and policy points:

- Pricing is per message since July 2025. Pakistan utility/authentication rate is reported as **$0.015 per message** from October 2026, and free-form service replies are reported as now charged at the utility rate **[verify against Meta's rate card]**. At ~3 messages per post this is about $0.05 per post.
- Meta decides template category. A "draft ready" message should qualify as utility; anything promotional is billed as marketing at a much higher rate.
- WhatsApp is a notification channel, never the only one: email and in-app always fire too.

---

## 8. AI model and service recommendations

All behind provider interfaces; model IDs are configuration per pipeline step.

| Step | Recommendation | Notes |
|---|---|---|
| Research + claim extraction | OpenAI `gpt-6.2-sol` with the built-in web search tool, restricted to the specialty allow-list **[verify the domain-filter option when implementing]** | The step where quality matters most. If the clinician-reviewed evaluation shows it missing or misreading guidance, move this step to `gpt-6.2-astra` (4× the price). |
| Source verification | Deterministic quote match first; a model only for judging conflicts and outdated guidance | Do not use a model to check a model when a string match will do. |
| Content generation, feedback revisions, Urdu | `gpt-6.2-sol` with structured outputs | Urdu quality needs a native-speaker check in Phase 3. |
| Safety classification, feedback intent, topic de-dup judging | Rules + `gpt-6-luna` | High volume, simple judgments. Evaluate recall on a labelled set of unsafe examples before trusting the cheap model. |
| Embeddings (topic history, knowledge base) | `text-embedding-3-small` | Check Urdu retrieval quality; `text-embedding-3-large` is the fallback. |
| Illustrations | `gpt-image-2` family via `ImageProvider`; prompt for text-free flat medical illustration in brand palette | Build a reusable illustration library keyed by topic + style; reuse before generating. Reduces cost and the chance of anatomically wrong art. |
| Composition | Playwright/Chromium rendering Jinja HTML templates; Noto Nastaliq Urdu / Noto Naskh fonts bundled | Sizes: 1080×1080, 1080×1350, 1080×1920, 1200×630. Carousels are N renders of one template. |

One vendor covers text, search, images and embeddings, which keeps MVP integration small; the provider interfaces remain so any step can move later.

Cost levers, in order of value: cached input for the stable system prompt and doctor profile; reuse of verified evidence across tenants for the same topic; the Batch API (half price) for the overnight calendar pipeline, where nothing is latency-sensitive; then model choice per step.

Prices used in §11, from OpenAI's pricing page on 2026-11-24 (per million tokens, input/output): `gpt-6.2-astra` $8/$40, `gpt-6.2-sol` $2/$10, `gpt-6-luna` $0.10/$0.50, `text-embedding-3-small` $0.02. Web search: $10 per 1,000 calls plus search-content tokens at model rates. Images are billed per token (`gpt-image-2`: $30 per million image output tokens); the page gives no per-image price.

---

## 9. Security and medical governance

Security:

- **Tenant isolation:** RLS on every tenant table; the app DB role cannot bypass RLS; tenant ID comes from the session, never from the request body. Celery tasks carry the tenant ID and set it the same way. Automated test: for every endpoint, a second tenant's token must get 404.
- **Auth and roles:** one-time codes, server-side sessions, roles `owner`, `doctor`, `staff` (cannot approve), `platform_admin` (separate login, MFA required, all access audited).
- **Secrets:** OAuth tokens envelope-encrypted; master key outside the database; tokens never logged or returned by the API.
- **Uploads:** size and type limits, content-type sniffing, stored under tenant-prefixed keys, served via short-lived signed URLs, malware scan.
- **Input and abuse:** Pydantic validation everywhere; per-IP and per-tenant rate limits; webhook signature verification.
- **Prompt injection:** fetched web pages and uploaded documents are untrusted input to the model; restricted to allow-listed domains, passed as data, and nothing the model outputs can trigger a publish.
- **Audit log:** approvals, edits, publishes, unpublishes, logins, admin access, plan changes.
- **Backups:** daily Postgres backups with point-in-time recovery, restore tested; object storage versioning. Retention and deletion rules per tenant; account deletion endpoint (Meta requires one).

Medical governance:

- **The doctor is the publisher.** Nothing is published without an approval record tied to the exact version; edits reset approval (§3).
- **Evidence chain:** every factual claim in a draft links to a claim record, source URL, quote and fetch date. The doctor sees it in the preview.
- **No fabricated citations:** references shown are only ones fetched and quote-matched by our system; the content model is never asked to produce URLs from memory.
- **Safety flags** shown prominently at approval: dosages, treatment advice, emergencies, age-specific guidance, unverified or conflicting claims. Default policy: no specific medication doses in generated content unless the doctor adds them.
- **Scope limits:** educational content only, mandatory disclaimer, no diagnosis, no response to individual patient questions.
- **No patient data:** onboarding states it; uploads are screened for obvious identifiers and flagged.
- **Unpublish and correction:** one action removes a post from platforms that support deletion and flags it; admin can pause a tenant's publishing.
- **Prompt and rule versioning:** each version records the prompt version and model used, so a bad rule can be traced to affected posts.
- **AI disclosure:** set Instagram's AI-content flag; decide on a visible label policy.

---

## 10. MVP scope and roadmap

**MVP (what a paying pediatrician needs):** onboarding, branding and 3–4 templates, manual topics + AI suggestions + monthly calendar, research with verified sources, English and Urdu content, single image / carousel / text formats, approval with feedback and version history on a phone, Facebook + Instagram publishing, WhatsApp share kit and notifications, plans with quotas and trials configured in admin, manually recorded payments, basic admin dashboard.

**Deferred, with the trigger for building each:**

| Deferred | Build when |
|---|---|
| Clinic accounts UI (multi-doctor, staff, custom approval chains) | First clinic customer. Schema already supports it. |
| LinkedIn, WordPress/CMS adapters | Customers ask; each is a small adapter. |
| Rendered video/reels | Demand at a price that covers it. Scripts ship in MVP. |
| Online payment gateway and automated dunning | Entity/gateway decided, or manual payment tracking takes more than a few hours a month. |
| Engagement analytics from platform insights | After publishing is stable; MVP shows counts and statuses. |
| Opt-in WhatsApp broadcast, Groups API | Tech Provider status and proven demand. |
| Template editor | When the fixed template set is the main complaint. |
| Kubernetes or multi-node deployment | When one worker VM is measurably saturated. |

Roadmap (one small team; estimates, not commitments):

| Phase | Weeks | Deliverables |
|---|---|---|
| 1. Foundation | 1–3 | Repo, Docker Compose, schema + migrations, RLS, auth, roles, audit log, CI, isolation tests. **Submit Meta Business Verification and prepare App Review.** |
| 2. Onboarding and topics | 4–6 | Wizard, profile, branding, uploads + knowledge ingestion, topics, suggestions, calendar, de-duplication. |
| 3. Research and generation | 7–10 | Research, verification, safety, content generation, Urdu, templates, illustration, renderer. Evaluation set of ~50 pediatric topics reviewed by a clinician. |
| 4. Approval | 11–12 | Preview, approve/reject/feedback, versions, approval reset, notifications (in-app, email, WhatsApp). |
| 5. Publishing | 13–15 | Facebook, Instagram, share kit, scheduling, retries, unpublish. |
| 6. Commercial | 16–18 | Plans, quotas, trials, invoices, admin dashboard, cost reporting, monitoring, backups, production deployment, docs. |

Pilot with 5–10 friendly doctors from the end of Phase 5; Meta review timing may move Phase 5.

---

## 11. Estimated operating costs

Estimates. Token counts are assumptions to be replaced with measured values from `usage_records` in the first month.

**AI cost per post (`gpt-6.2-sol` throughout, no optimisations):**

| Step | Assumed usage | Cost |
|---|---|---|
| Research with web search | ~60k input, ~6k output tokens, ~5 searches | ~$0.23 |
| Verification + safety | ~15k in, ~2k out | ~$0.05 |
| Content generation + translation | ~10k in, ~4k out | ~$0.06 |
| One revision on average | ~10k in, ~3k out | ~$0.05 |
| Illustration | ~1.5 images | ~$0.05–0.20 **[measure — billed per token, no per-image price published]** |
| **Total** | | **~$0.45–0.60** |

With evidence reuse across tenants, cached input, batch processing for the overnight run and illustration reuse: roughly **$0.20–0.30 per post**. Moving research to `gpt-6.2-astra` adds about $0.70 per post.

| Plan | Posts/month | AI cost, unoptimised | AI cost, optimised | WhatsApp notifications |
|---|---|---|---|---|
| Starter | 15 | ~$7–9 | ~$3–5 | ~$0.70 |
| Professional | 30 | ~$14–18 | ~$6–9 | ~$1.40 |
| Premium | 60 | ~$27–36 | ~$12–18 | ~$2.70 |

This is the pricing floor, and the free trial month costs the same per post as a paid one, so the trial plan should cap posts and regenerations. Regeneration limits per post should be a plan quota.

**Infrastructure:**

| Scale | Setup | Monthly |
|---|---|---|
| MVP, up to ~200 doctors | One 4 vCPU / 8–16 GB VM (Compose), managed Postgres, object storage, email, error tracking | ~$100–200 |
| ~1,000 doctors | Separate API and worker VMs, larger Postgres, backups, monitoring | ~$600–1,200 |

At 1,000 doctors averaging 30 posts, AI is roughly $9k–27k per month and dominates everything else. Infrastructure is a rounding error; AI cost per post is the number to manage.

---

## 12. Major risks

| Risk | Impact | Mitigation |
|---|---|---|
| Incorrect medical content published under a doctor's name | Patient harm, reputational and legal exposure | Verified-claims-only generation, safety flags, mandatory approval, clinician-reviewed evaluation set, unpublish, clear terms. |
| Doctors approve without reading | The approval gate becomes nominal | Short previews, flags at the top, sources one tap away; monitor time-to-approve; never offer auto-approve. |
| Meta App Review / Business Verification delay or rejection | Publishing phase blocked | Start week 1; share kit and manual download work without Meta approval. |
| WhatsApp group expectation | Buyers expect automatic group posting; it is not officially possible | Say so in sales material; make the share kit fast. |
| Meta health-content and AI-content policy changes; account restrictions | Doctors' pages penalised | Educational tone, no cures or guarantees, AI disclosure, per-tenant kill switch. |
| AI unit cost vs. local pricing | Negative margin on low plans | §11 levers, regeneration quotas, measured cost per tenant from day one. |
| Urdu quality (language and typography) | Core market rejects output | Native-speaker review in Phase 3; separate translation step; proper Nastaliq rendering. |
| Payments for a Pakistan entity | Cannot collect recurring revenue easily | Decide gateway early; manual payments in MVP. |
| Token expiry and silent publishing failures | Missed posts, churn | Scheduled token health checks, proactive reconnect prompts, failed-job alerts. |
| Source sites blocking automated fetch or changing | Research fails | Multiple sources per topic, PubMed API, cached evidence, "needs attention" state rather than guessing. |
| Regulatory rules on doctor advertising | Doctors exposed to their regulator | Legal review per market; educational content, not promotion; configurable disclaimers. |
| Low willingness to pay / churn | Business model | Pilot before building Phase 6 extras; measure posts actually published per doctor. |
| Scope | 19 deliverables, 6 phases | MVP cut in §10; each deferred item has a trigger. |

---

## Sources

- Meta, Groups API: https://developers.facebook.com/documentation/business-messaging/whatsapp/groups/
- Meta, Groups API get started: https://developers.facebook.com/documentation/business-messaging/whatsapp/groups/get-started/
- Meta developer community thread on the 8-participant cap: https://developers.facebook.com/community/threads/1084199161066371/
- Gupshup, WhatsApp Groups API: https://docs.gupshup.io/docs/whatsapp-groups-api
- Meta, WhatsApp Business Platform pricing: https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing
- Gupshup changelog, October 2026 rates: https://partner-docs.gupshup.io/changelog/october-2026
- ProPakistani on Pakistan WhatsApp rates: https://propakistani.pk/2026/09/15/meta-charges-pakistan-11x-more-than-india-for-whatsapp-business-messages/
- Meta, Instagram content publishing: https://developers.facebook.com/documentation/instagram-platform/content-publishing
- Meta, Instagram app review: https://developers.facebook.com/documentation/instagram-platform/app-review
- Meta, Instagram Platform changelog: https://developers.facebook.com/documentation/instagram-platform/changelog
- OpenAI API pricing: https://developers.openai.com/api/docs/pricing
