# Security and medical governance

What the system does today, and what it does not. Each control names where it lives so it can be checked.

## Tenant isolation

- Every tenant-owned table has a `tenant_id` and a Postgres row-level-security policy
  (`backend/migrations/versions/`). The API connects as `doccontent_app`, a role that is not a superuser, does
  not own the tables and cannot bypass row-level security.
- Each request runs in one transaction that sets the tenant from the signed-in session
  (`session_scope` in `backend/app/db.py`). The tenant is never taken from the request body.
- With no tenant set, tenant tables appear empty; inserting a row for another tenant is rejected by the database.
- Row-level security is bypassed in exactly three places: sign-in lookups, platform-admin routes, and
  cross-tenant background jobs (`session_scope(bypass=True)`).
- Tested in `backend/tests/` for every resource: a second tenant gets 404, never another tenant's data.

## Sign-in and roles

- Passwordless: a 6-digit code by email, valid 10 minutes, locked after 5 wrong guesses, 5 codes per email per
  hour, 30 attempts per IP address per hour.
- Sessions are random tokens stored hashed, in an `httpOnly`, `Secure`, `SameSite=Lax` cookie, valid 30 days.
- Roles: `owner`, `doctor`, `staff` (cannot approve content), `platform_admin` (named in `PLATFORM_ADMIN_EMAILS`).
- A suspended tenant's users are locked out immediately.
- **Not built:** a second factor for platform admins; self-service removal of other sessions.

## Secrets and tokens

- Facebook/Instagram Page tokens are encrypted before storage (`TOKEN_ENCRYPTION_KEY`) and never returned by the API or logged.
- All credentials come from environment variables. `.env` and `.env.prod` are git-ignored.
- **Limit:** one application key in the environment, not a key-management service. Rotating it requires
  doctors to reconnect.

## Uploads

- File type is decided from the file's content, not its name; only images, PDF, Word and plain text are accepted; 10 MB limit.
- Files are stored under a per-tenant prefix in a private bucket and served through 15-minute signed links,
  as downloads rather than rendered pages.
- **Not built:** malware scanning.

## Medical governance

- **Nothing is published without the doctor's approval of that exact version.** An approval belongs to one
  version; any edit creates a new version needing its own approval; the publisher re-checks immediately before
  sending (`run_job` in `backend/app/publishing.py`).
- **Citations are checked, not trusted.** Research may only use the sites in `TRUSTED_DOMAINS`. For every claim
  the system fetches the page itself and confirms the quoted sentence is on it. Unconfirmed claims are recorded
  as "not used" and never reach the writer. References shown to the doctor are built from confirmed claims.
- **The writer only sees confirmed claims** and is instructed to add no other medical fact. This instruction is
  not a guarantee, which is why the safety review and the doctor's approval follow it.
- **Safety flags** are shown above the content: doses, urgent-care wording and age thresholds (fixed rules),
  conflicting or unverified sources, plus a model review. Flags inform the doctor; they do not block approval.
- **Version history is append-only**; the application cannot rewrite a version or a research record.
- **Unpublish:** removes a post from Facebook; Instagram posts must be deleted in the app. An admin can suspend a tenant.
- **No patient data:** the product is for general education. Upload screens say not to upload anything that
  identifies a patient. There is no automated screening for patient identifiers.
- **Audit log:** approvals, edits, publishing, sign-ins, plan changes, payments and admin actions are recorded
  in `audit_logs`, which the application can add to but not change.

## Before launch (not software)

- A clinician reviews the safety rules and a sample of generated posts, including Urdu.
- Legal review of the terms: the doctor is the publisher and is clinically responsible; local rules on
  advertising by medical practitioners.
- Meta Business Verification and App Review. Meta also requires a privacy policy page and a data-deletion
  route, neither of which exists yet.
- Reset any credential that was ever shared in chat or email.

## Known gaps

| Gap | Risk | When to close |
|---|---|---|
| No admin second factor | A compromised admin mailbox gives full access | Before onboarding paying customers |
| No malware scan on uploads | A harmful file could be stored and later downloaded by its uploader | Before opening sign-up to the public |
| No external error tracking or alerting | Failures are only seen on the Issues page | Before launch |
| No automated backups | Data loss if the server is lost | Before the first real customer; see `deployment.md` |
| Data retention and account deletion are manual | Cannot yet honour a deletion request in one step | Before Meta App Review |
| Encryption key in an environment variable | Server compromise exposes tokens | When moving to managed infrastructure |
