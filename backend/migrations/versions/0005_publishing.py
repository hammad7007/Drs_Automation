"""Phase 5: connected social accounts (encrypted tokens), publishing jobs and their log."""
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

APP_ROLE = "doccontent_app"
NEW_TABLES = ["social_accounts", "publishing_jobs", "publishing_logs"]
POLICY = (
    "current_setting('app.bypass_rls', true) = 'on' "
    "OR tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid"
)
TENANT = "tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE"
ID = "id uuid PRIMARY KEY DEFAULT gen_random_uuid()"
CREATED = "created_at timestamptz NOT NULL DEFAULT now()"
STATUSES = (
    "'topic_submitted', 'research_in_progress', 'content_generation', 'awaiting_approval', "
    "'changes_requested', 'approved', 'scheduled', 'published', 'publishing_failed', "
    "'needs_attention', 'failed', 'rejected'"
)

STATEMENTS = [
    "ALTER TABLE content_posts DROP CONSTRAINT content_posts_status_check",
    f"ALTER TABLE content_posts ADD CONSTRAINT content_posts_status_check CHECK (status IN ({STATUSES}, 'unpublished'))",
    # token_ciphertext is the Page access token encrypted by the application; the key is not in the database.
    f"""CREATE TABLE social_accounts (
        {ID}, {TENANT},
        doctor_id uuid NOT NULL REFERENCES doctor_profiles(id) ON DELETE CASCADE,
        platform text NOT NULL CHECK (platform IN ('facebook', 'instagram')),
        external_id text NOT NULL,
        name text NOT NULL,
        token_ciphertext bytea NOT NULL,
        status text NOT NULL DEFAULT 'connected' CHECK (status IN ('connected', 'needs_reconnect')),
        {CREATED},
        updated_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE (doctor_id, platform, external_id)
    )""",
    # A job is tied to one version AND the approval given for that version.
    f"""CREATE TABLE publishing_jobs (
        {ID}, {TENANT},
        post_id uuid NOT NULL REFERENCES content_posts(id) ON DELETE CASCADE,
        version_id uuid NOT NULL REFERENCES content_versions(id) ON DELETE CASCADE,
        approval_id uuid NOT NULL REFERENCES approval_requests(id) ON DELETE CASCADE,
        social_account_id uuid REFERENCES social_accounts(id) ON DELETE SET NULL,
        platform text NOT NULL,
        account_name text NOT NULL,
        language text NOT NULL,
        idempotency_key text NOT NULL UNIQUE,
        status text NOT NULL DEFAULT 'scheduled' CHECK (status IN
            ('scheduled', 'publishing', 'published', 'failed', 'cancelled', 'removed')),
        attempts integer NOT NULL DEFAULT 0,
        scheduled_at timestamptz NOT NULL DEFAULT now(),
        published_at timestamptz,
        external_post_id text,
        external_url text,
        error text,
        {CREATED},
        updated_at timestamptz NOT NULL DEFAULT now()
    )""",
    "CREATE INDEX publishing_jobs_post_idx ON publishing_jobs (post_id)",
    "CREATE INDEX publishing_jobs_due_idx ON publishing_jobs (status, scheduled_at)",
    f"""CREATE TABLE publishing_logs (
        {ID}, {TENANT},
        job_id uuid NOT NULL REFERENCES publishing_jobs(id) ON DELETE CASCADE,
        event text NOT NULL,
        detail text,
        {CREATED}
    )""",
    "CREATE INDEX publishing_logs_job_idx ON publishing_logs (job_id, created_at)",
]


def upgrade() -> None:
    run = op.get_bind().exec_driver_sql
    for statement in STATEMENTS:
        run(statement)
    for table in NEW_TABLES:
        run(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        run(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        run(f"CREATE POLICY tenant_isolation ON {table} USING ({POLICY}) WITH CHECK ({POLICY})")
    run(f"GRANT SELECT, INSERT, UPDATE, DELETE ON social_accounts TO {APP_ROLE}")
    run(f"GRANT SELECT, INSERT, UPDATE ON publishing_jobs TO {APP_ROLE}")
    run(f"GRANT SELECT, INSERT ON publishing_logs TO {APP_ROLE}")  # append-only record of what was sent


def downgrade() -> None:
    run = op.get_bind().exec_driver_sql
    for table in reversed(NEW_TABLES):
        run(f"DROP TABLE {table} CASCADE")
    run("UPDATE content_posts SET status = 'approved' WHERE status = 'unpublished'")
    run("ALTER TABLE content_posts DROP CONSTRAINT content_posts_status_check")
    run(f"ALTER TABLE content_posts ADD CONSTRAINT content_posts_status_check CHECK (status IN ({STATUSES}))")
