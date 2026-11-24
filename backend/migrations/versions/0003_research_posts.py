"""Phase 3: research with verified claims, posts, versions, rendered assets, safety flags."""
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

APP_ROLE = "doccontent_app"
NEW_TABLES = [
    "content_posts", "content_versions", "generated_assets", "safety_flags",
    "research_sessions", "research_claims",
]  # fmt: skip
POLICY = (
    "current_setting('app.bypass_rls', true) = 'on' "
    "OR tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid"
)
TENANT = "tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE"
ID = "id uuid PRIMARY KEY DEFAULT gen_random_uuid()"
CREATED = "created_at timestamptz NOT NULL DEFAULT now()"

STATEMENTS = [
    # Searches and images are billed per call, not per token.
    "ALTER TABLE usage_records ADD COLUMN units integer NOT NULL DEFAULT 0",
    f"""CREATE TABLE content_posts (
        {ID}, {TENANT},
        doctor_id uuid NOT NULL REFERENCES doctor_profiles(id) ON DELETE CASCADE,
        topic_id uuid NOT NULL UNIQUE REFERENCES content_topics(id) ON DELETE CASCADE,
        title text NOT NULL,
        format text NOT NULL CHECK (format IN ('single_image', 'carousel', 'text')),
        languages text[] NOT NULL,
        status text NOT NULL CHECK (status IN (
            'topic_submitted', 'research_in_progress', 'content_generation', 'awaiting_approval',
            'changes_requested', 'approved', 'scheduled', 'published', 'publishing_failed',
            'needs_attention', 'failed')),
        error text,
        current_version_id uuid,
        scheduled_for date,
        {CREATED},
        updated_at timestamptz NOT NULL DEFAULT now()
    )""",
    "CREATE INDEX content_posts_tenant_idx ON content_posts (tenant_id, doctor_id, status)",
    # Append-only: an edit is a new row. content = {"en": {...}, "ur": {...}}
    f"""CREATE TABLE content_versions (
        {ID}, {TENANT},
        post_id uuid NOT NULL REFERENCES content_posts(id) ON DELETE CASCADE,
        version_no integer NOT NULL,
        content jsonb NOT NULL,
        content_hash text NOT NULL,
        created_by text NOT NULL CHECK (created_by IN ('ai', 'doctor')),
        {CREATED},
        UNIQUE (post_id, version_no)
    )""",
    f"""CREATE TABLE generated_assets (
        {ID}, {TENANT},
        version_id uuid NOT NULL REFERENCES content_versions(id) ON DELETE CASCADE,
        kind text NOT NULL CHECK (kind IN ('illustration', 'slide')),
        language text,
        position integer NOT NULL DEFAULT 0,
        storage_key text NOT NULL,
        width integer NOT NULL,
        height integer NOT NULL,
        {CREATED}
    )""",
    "CREATE INDEX generated_assets_version_idx ON generated_assets (version_id)",
    f"""CREATE TABLE safety_flags (
        {ID}, {TENANT},
        version_id uuid NOT NULL REFERENCES content_versions(id) ON DELETE CASCADE,
        category text NOT NULL,
        severity text NOT NULL CHECK (severity IN ('info', 'warning', 'high')),
        message text NOT NULL,
        {CREATED}
    )""",
    "CREATE INDEX safety_flags_version_idx ON safety_flags (version_id)",
    f"""CREATE TABLE research_sessions (
        {ID}, {TENANT},
        post_id uuid NOT NULL REFERENCES content_posts(id) ON DELETE CASCADE,
        summary text NOT NULL,
        conflicts jsonb NOT NULL DEFAULT '[]',
        model text NOT NULL,
        {CREATED}
    )""",
    "CREATE INDEX research_sessions_post_idx ON research_sessions (post_id)",
    # One claim, the page it came from, and the verbatim quote we looked for on that page.
    f"""CREATE TABLE research_claims (
        {ID}, {TENANT},
        session_id uuid NOT NULL REFERENCES research_sessions(id) ON DELETE CASCADE,
        position integer NOT NULL,
        claim text NOT NULL,
        quote text NOT NULL,
        source_url text NOT NULL,
        source_title text NOT NULL,
        verification text NOT NULL CHECK (verification IN ('verified', 'unverified')),
        note text,
        page_hash text,
        fetched_at timestamptz,
        {CREATED}
    )""",
    "CREATE INDEX research_claims_session_idx ON research_claims (session_id)",
]


def upgrade() -> None:
    run = op.get_bind().exec_driver_sql
    for statement in STATEMENTS:
        run(statement)
    for table in NEW_TABLES:
        run(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        run(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        run(f"CREATE POLICY tenant_isolation ON {table} USING ({POLICY}) WITH CHECK ({POLICY})")
        run(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO {APP_ROLE}")
    # Versions and the research record are evidence: the application cannot rewrite them.
    for table in ("content_versions", "research_sessions", "research_claims"):
        run(f"REVOKE UPDATE ON {table} FROM {APP_ROLE}")


def downgrade() -> None:
    run = op.get_bind().exec_driver_sql
    for table in reversed(NEW_TABLES):
        run(f"DROP TABLE {table} CASCADE")
    run("ALTER TABLE usage_records DROP COLUMN units")
