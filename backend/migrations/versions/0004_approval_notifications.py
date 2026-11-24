"""Phase 4: approvals bound to a version, feedback, notifications."""
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

APP_ROLE = "doccontent_app"
NEW_TABLES = ["approval_requests", "approval_feedback", "notifications"]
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
    "'needs_attention', 'failed'"
)

STATEMENTS = [
    "ALTER TABLE content_posts DROP CONSTRAINT content_posts_status_check",
    f"ALTER TABLE content_posts ADD CONSTRAINT content_posts_status_check CHECK (status IN ({STATUSES}, 'rejected'))",
    # One approval per version. An approval never moves to another version, so editing
    # approved content (which creates a new version) can never inherit an approval.
    f"""CREATE TABLE approval_requests (
        {ID}, {TENANT},
        post_id uuid NOT NULL REFERENCES content_posts(id) ON DELETE CASCADE,
        version_id uuid NOT NULL UNIQUE REFERENCES content_versions(id) ON DELETE CASCADE,
        status text NOT NULL CHECK (status IN
            ('pending', 'approved', 'rejected', 'changes_requested', 'superseded')),
        decided_by uuid REFERENCES users(id),
        decided_at timestamptz,
        {CREATED}
    )""",
    "CREATE INDEX approval_requests_post_idx ON approval_requests (post_id)",
    # Drafts created before this migration are waiting for a decision too.
    """INSERT INTO approval_requests (tenant_id, post_id, version_id, status)
        SELECT tenant_id, id, current_version_id, 'pending' FROM content_posts
        WHERE current_version_id IS NOT NULL""",
    f"""CREATE TABLE approval_feedback (
        {ID}, {TENANT},
        post_id uuid NOT NULL REFERENCES content_posts(id) ON DELETE CASCADE,
        approval_id uuid NOT NULL REFERENCES approval_requests(id) ON DELETE CASCADE,
        user_id uuid NOT NULL REFERENCES users(id),
        kind text NOT NULL CHECK (kind IN ('changes', 'rejection', 'edit')),
        text text NOT NULL,
        response text,
        resulting_version_id uuid REFERENCES content_versions(id),
        {CREATED}
    )""",
    "CREATE INDEX approval_feedback_post_idx ON approval_feedback (post_id)",
    f"""CREATE TABLE notifications (
        {ID}, {TENANT},
        user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        kind text NOT NULL,
        title text NOT NULL,
        body text NOT NULL,
        post_id uuid REFERENCES content_posts(id) ON DELETE CASCADE,
        read_at timestamptz,
        emailed_at timestamptz,
        {CREATED}
    )""",
    "CREATE INDEX notifications_user_idx ON notifications (user_id, created_at)",
]


def upgrade() -> None:
    run = op.get_bind().exec_driver_sql
    for statement in STATEMENTS:
        run(statement)
    for table in NEW_TABLES:
        run(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        run(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        run(f"CREATE POLICY tenant_isolation ON {table} USING ({POLICY}) WITH CHECK ({POLICY})")
        run(f"GRANT SELECT, INSERT, UPDATE ON {table} TO {APP_ROLE}")  # approval records are never deleted


def downgrade() -> None:
    run = op.get_bind().exec_driver_sql
    for table in reversed(NEW_TABLES):
        run(f"DROP TABLE {table} CASCADE")
    run("UPDATE content_posts SET status = 'failed' WHERE status = 'rejected'")
    run("ALTER TABLE content_posts DROP CONSTRAINT content_posts_status_check")
    run(f"ALTER TABLE content_posts ADD CONSTRAINT content_posts_status_check CHECK (status IN ({STATUSES}))")
