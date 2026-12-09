"""Add trial anti-abuse protections: verified phone ledger, signup IP hashing, and phone_verified_at."""
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None

APP_ROLE = "doccontent_app"


def upgrade() -> None:
    run = op.get_bind().exec_driver_sql
    run(
        f"""
        ALTER TABLE users ADD COLUMN IF NOT EXISTS phone_verified_at timestamptz;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS signup_ip_hash text;

        UPDATE users
        SET phone_verified_at = created_at
        WHERE phone IS NOT NULL AND phone_verified_at IS NULL;

        CREATE INDEX IF NOT EXISTS users_signup_ip_created_idx
            ON users (signup_ip_hash, created_at)
            WHERE signup_ip_hash IS NOT NULL;

        CREATE TABLE IF NOT EXISTS trial_claims (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            phone_hash text NOT NULL UNIQUE,
            tenant_id uuid REFERENCES tenants(id) ON DELETE SET NULL,
            user_id uuid REFERENCES users(id) ON DELETE SET NULL,
            ip_hash text,
            created_at timestamptz NOT NULL DEFAULT now()
        );

        CREATE INDEX IF NOT EXISTS trial_claims_ip_created_idx
            ON trial_claims (ip_hash, created_at)
            WHERE ip_hash IS NOT NULL;

        GRANT SELECT, INSERT, UPDATE ON trial_claims TO {APP_ROLE};
        """
    )


def downgrade() -> None:
    run = op.get_bind().exec_driver_sql
    run(
        """
        DROP TABLE IF EXISTS trial_claims;
        DROP INDEX IF EXISTS users_signup_ip_created_idx;
        ALTER TABLE users DROP COLUMN IF EXISTS signup_ip_hash;
        ALTER TABLE users DROP COLUMN IF EXISTS phone_verified_at;
        """
    )
