"""Trial limits (5 posts, 2 revisions), RBAC admin roles, AI cost/latency tracking,
generation progress stages, research cache, subscription history, and WhatsApp sharing.
"""
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

APP_ROLE = "doccontent_app"
POLICY = (
    "current_setting('app.bypass_rls', true) = 'on' "
    "OR tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid"
)


def upgrade() -> None:
    run = op.get_bind().exec_driver_sql

    # 1. Enforce strict trial limits: 5 lifetime posts, 2 revisions/post, 5 topic ideas/day.
    run(
        """
        UPDATE subscription_plans
        SET limits = jsonb_set(
            jsonb_set(
                jsonb_set(
                    jsonb_set(
                        COALESCE(limits, '{}'::jsonb),
                        '{posts_per_month}', '5'::jsonb, true
                    ),
                    '{posts_total}', '5'::jsonb, true
                ),
                '{revisions_per_post}', '2'::jsonb, true
            ),
            '{ai_topic_requests_per_day}', '5'::jsonb, true
        )
        WHERE code = 'trial'
        """
    )

    # 2. Users: canonical_email for anti-abuse + granular admin_role for RBAC.
    run(
        """
        ALTER TABLE users ADD COLUMN IF NOT EXISTS canonical_email text;
        UPDATE users SET canonical_email = lower(email) WHERE email IS NOT NULL AND canonical_email IS NULL;
        CREATE INDEX IF NOT EXISTS users_canonical_email_idx ON users (canonical_email) WHERE canonical_email IS NOT NULL;

        ALTER TABLE users ADD COLUMN IF NOT EXISTS admin_role text;
        UPDATE users SET admin_role = 'super_admin' WHERE role = 'platform_admin' AND admin_role IS NULL;
        ALTER TABLE users DROP CONSTRAINT IF EXISTS users_admin_role_check;
        ALTER TABLE users ADD CONSTRAINT users_admin_role_check
            CHECK (admin_role IS NULL OR admin_role IN ('super_admin', 'admin', 'support_ops'));
        ALTER TABLE users DROP CONSTRAINT IF EXISTS users_admin_role_match;
        ALTER TABLE users ADD CONSTRAINT users_admin_role_match
            CHECK ((role = 'platform_admin') = (admin_role IS NOT NULL));
        """
    )

    # 3. Usage records: attribute every AI call to user, post, latency, and exact estimated cost.
    run(
        """
        ALTER TABLE usage_records ADD COLUMN IF NOT EXISTS user_id uuid REFERENCES users(id) ON DELETE SET NULL;
        ALTER TABLE usage_records ADD COLUMN IF NOT EXISTS post_id uuid REFERENCES content_posts(id) ON DELETE SET NULL;
        ALTER TABLE usage_records ADD COLUMN IF NOT EXISTS duration_ms integer NOT NULL DEFAULT 0;
        ALTER TABLE usage_records ADD COLUMN IF NOT EXISTS estimated_cost_usd numeric(12, 6);
        CREATE INDEX IF NOT EXISTS usage_records_user_idx ON usage_records (user_id, created_at);
        CREATE INDEX IF NOT EXISTS usage_records_post_idx ON usage_records (post_id);
        """
    )

    # 4. Content posts: real-time progress stage, status message, and generation time.
    run(
        """
        ALTER TABLE content_posts ADD COLUMN IF NOT EXISTS progress_stage text;
        ALTER TABLE content_posts ADD COLUMN IF NOT EXISTS progress_message text;
        ALTER TABLE content_posts ADD COLUMN IF NOT EXISTS generation_ms integer;
        """
    )

    # 5. Global public medical research cache (non-PHI, trusted domains only).
    run(
        """
        CREATE TABLE IF NOT EXISTS research_cache (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            cache_key text NOT NULL UNIQUE,
            topic text NOT NULL,
            specialty text NOT NULL,
            market text NOT NULL,
            summary text NOT NULL,
            conflicts jsonb NOT NULL DEFAULT '[]',
            claims jsonb NOT NULL DEFAULT '[]',
            model text NOT NULL,
            hit_count integer NOT NULL DEFAULT 0,
            created_at timestamptz NOT NULL DEFAULT now(),
            expires_at timestamptz NOT NULL
        );
        CREATE INDEX IF NOT EXISTS research_cache_expires_idx ON research_cache (expires_at);
        """
    )
    run(f"GRANT SELECT, INSERT, UPDATE, DELETE ON research_cache TO {APP_ROLE}")

    # 6. Tenant-scoped subscription history, share history, and WhatsApp Cloud API config.
    run(
        """
        CREATE TABLE IF NOT EXISTS subscription_events (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            subscription_id uuid NOT NULL REFERENCES subscriptions(id) ON DELETE CASCADE,
            actor_user_id uuid REFERENCES users(id) ON DELETE SET NULL,
            event text NOT NULL,
            from_plan text,
            to_plan text,
            from_period_end date,
            to_period_end date,
            note text,
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX IF NOT EXISTS subscription_events_tenant_idx ON subscription_events (tenant_id, created_at DESC);

        CREATE TABLE IF NOT EXISTS share_logs (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            post_id uuid NOT NULL REFERENCES content_posts(id) ON DELETE CASCADE,
            version_id uuid REFERENCES content_versions(id) ON DELETE SET NULL,
            user_id uuid REFERENCES users(id) ON DELETE SET NULL,
            channel text NOT NULL CHECK (channel IN ('whatsapp_cloud_api', 'whatsapp_share_kit', 'whatsapp_web', 'manual_download')),
            recipient text,
            language text NOT NULL DEFAULT 'en',
            status text NOT NULL CHECK (status IN ('sent', 'shared_manually', 'failed')),
            external_id text,
            error text,
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX IF NOT EXISTS share_logs_post_idx ON share_logs (post_id, created_at DESC);
        CREATE INDEX IF NOT EXISTS share_logs_tenant_idx ON share_logs (tenant_id, created_at DESC);

        CREATE TABLE IF NOT EXISTS whatsapp_configs (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            doctor_id uuid NOT NULL UNIQUE REFERENCES doctor_profiles(id) ON DELETE CASCADE,
            phone_number_id text NOT NULL,
            business_account_id text,
            display_phone text,
            verified_name text,
            token_ciphertext bytea NOT NULL,
            status text NOT NULL DEFAULT 'connected' CHECK (status IN ('connected', 'needs_reconnect')),
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX IF NOT EXISTS whatsapp_configs_tenant_idx ON whatsapp_configs (tenant_id);
        """
    )

    for table in ("subscription_events", "share_logs", "whatsapp_configs"):
        run(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        run(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        run(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
        run(f"CREATE POLICY tenant_isolation ON {table} USING ({POLICY}) WITH CHECK ({POLICY})")
        run(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO {APP_ROLE}")


def downgrade() -> None:
    run = op.get_bind().exec_driver_sql
    for table in ("whatsapp_configs", "share_logs", "subscription_events", "research_cache"):
        run(f"DROP TABLE IF EXISTS {table} CASCADE")
    run(
        """
        ALTER TABLE content_posts DROP COLUMN IF EXISTS generation_ms;
        ALTER TABLE content_posts DROP COLUMN IF EXISTS progress_message;
        ALTER TABLE content_posts DROP COLUMN IF EXISTS progress_stage;

        ALTER TABLE usage_records DROP COLUMN IF EXISTS estimated_cost_usd;
        ALTER TABLE usage_records DROP COLUMN IF EXISTS duration_ms;
        ALTER TABLE usage_records DROP COLUMN IF EXISTS post_id;
        ALTER TABLE usage_records DROP COLUMN IF EXISTS user_id;

        ALTER TABLE users DROP CONSTRAINT IF EXISTS users_admin_role_match;
        ALTER TABLE users DROP CONSTRAINT IF EXISTS users_admin_role_check;
        ALTER TABLE users DROP COLUMN IF EXISTS admin_role;
        ALTER TABLE users DROP COLUMN IF EXISTS canonical_email;
        """
    )
