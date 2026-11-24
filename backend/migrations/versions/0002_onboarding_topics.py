"""Phase 2: full doctor profile, branding, uploads, topics/calendar, AI usage metering."""
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

APP_ROLE = "doccontent_app"
NEW_TABLES = ["doctor_branding", "knowledge_documents", "content_topics", "usage_records"]
POLICY = (
    "current_setting('app.bypass_rls', true) = 'on' "
    "OR tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid"
)

STATEMENTS = [
    "CREATE EXTENSION IF NOT EXISTS pg_trgm",
    """ALTER TABLE doctor_profiles
        ADD COLUMN clinic_name text,
        ADD COLUMN contact_phone text,
        ADD COLUMN contact_email text,
        ADD COLUMN target_audience text,
        ADD COLUMN languages text[] NOT NULL DEFAULT '{en}',
        ADD COLUMN tone text,
        ADD COLUMN posts_per_week integer NOT NULL DEFAULT 3 CHECK (posts_per_week BETWEEN 1 AND 7),
        ADD COLUMN post_formats text[] NOT NULL DEFAULT '{single_image}',
        ADD COLUMN platforms text[] NOT NULL DEFAULT '{}',
        ADD COLUMN content_preferences text,
        ADD COLUMN topics_to_avoid text,
        ADD COLUMN disclaimer text,
        ADD COLUMN auto_suggest_paused boolean NOT NULL DEFAULT false,
        ADD COLUMN onboarding_completed_at timestamptz""",
    """CREATE TABLE doctor_branding (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
        doctor_id uuid NOT NULL UNIQUE REFERENCES doctor_profiles(id) ON DELETE CASCADE,
        logo_key text,
        primary_color text NOT NULL DEFAULT '#0F766E',
        secondary_color text NOT NULL DEFAULT '#134E4A',
        accent_color text NOT NULL DEFAULT '#F59E0B',
        heading_font text NOT NULL DEFAULT 'Inter',
        body_font text NOT NULL DEFAULT 'Inter',
        created_at timestamptz NOT NULL DEFAULT now(),
        updated_at timestamptz NOT NULL DEFAULT now()
    )""",
    # Profiles created in Phase 1 get default branding.
    "INSERT INTO doctor_branding (tenant_id, doctor_id) SELECT tenant_id, id FROM doctor_profiles",
    """CREATE TABLE knowledge_documents (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
        doctor_id uuid NOT NULL REFERENCES doctor_profiles(id) ON DELETE CASCADE,
        kind text NOT NULL CHECK (kind IN
            ('previous_post', 'medical_document', 'educational_material', 'branding_guideline')),
        filename text NOT NULL,
        content_type text NOT NULL,
        size_bytes integer NOT NULL,
        storage_key text NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now()
    )""",
    "CREATE INDEX knowledge_documents_tenant_idx ON knowledge_documents (tenant_id, doctor_id)",
    """CREATE TABLE content_topics (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
        doctor_id uuid NOT NULL REFERENCES doctor_profiles(id) ON DELETE CASCADE,
        title text NOT NULL,
        notes text,
        source text NOT NULL CHECK (source IN ('manual', 'ai', 'calendar')),
        status text NOT NULL CHECK (status IN ('suggested', 'accepted', 'rejected', 'used')),
        scheduled_for date,
        created_at timestamptz NOT NULL DEFAULT now(),
        updated_at timestamptz NOT NULL DEFAULT now()
    )""",
    "CREATE INDEX content_topics_tenant_idx ON content_topics (tenant_id, doctor_id, status)",
    # One topic per doctor per day.
    """CREATE UNIQUE INDEX content_topics_one_per_day ON content_topics (doctor_id, scheduled_for)
        WHERE scheduled_for IS NOT NULL AND status <> 'rejected'""",
    """CREATE TABLE usage_records (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
        kind text NOT NULL,
        provider text NOT NULL,
        model text NOT NULL,
        input_tokens integer NOT NULL DEFAULT 0,
        output_tokens integer NOT NULL DEFAULT 0,
        created_at timestamptz NOT NULL DEFAULT now()
    )""",
    "CREATE INDEX usage_records_tenant_idx ON usage_records (tenant_id, kind, created_at)",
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
    # Usage records are the billing/cost trail: append-only for the application.
    run(f"REVOKE UPDATE, DELETE ON usage_records FROM {APP_ROLE}")


def downgrade() -> None:
    run = op.get_bind().exec_driver_sql
    for table in reversed(NEW_TABLES):
        run(f"DROP TABLE {table} CASCADE")
    run(
        """ALTER TABLE doctor_profiles
            DROP COLUMN clinic_name, DROP COLUMN contact_phone, DROP COLUMN contact_email,
            DROP COLUMN target_audience, DROP COLUMN languages, DROP COLUMN tone,
            DROP COLUMN posts_per_week, DROP COLUMN post_formats, DROP COLUMN platforms,
            DROP COLUMN content_preferences, DROP COLUMN topics_to_avoid, DROP COLUMN disclaimer,
            DROP COLUMN auto_suggest_paused, DROP COLUMN onboarding_completed_at"""
    )
