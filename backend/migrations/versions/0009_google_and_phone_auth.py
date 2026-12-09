"""Support Google OAuth sign-in and mobile-number SMS OTP sign-in."""
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.get_bind().exec_driver_sql(
        """
        ALTER TABLE users ALTER COLUMN email DROP NOT NULL;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS google_sub text UNIQUE;
        CREATE UNIQUE INDEX IF NOT EXISTS users_phone_unique ON users (phone) WHERE phone IS NOT NULL;
        ALTER TABLE users DROP CONSTRAINT IF EXISTS users_contact_check;
        ALTER TABLE users ADD CONSTRAINT users_contact_check CHECK (email IS NOT NULL OR phone IS NOT NULL);

        ALTER TABLE login_codes ALTER COLUMN email DROP NOT NULL;
        ALTER TABLE login_codes ADD COLUMN IF NOT EXISTS phone text;
        ALTER TABLE login_codes ADD COLUMN IF NOT EXISTS channel text NOT NULL DEFAULT 'email';
        ALTER TABLE login_codes DROP CONSTRAINT IF EXISTS login_codes_channel_check;
        ALTER TABLE login_codes ADD CONSTRAINT login_codes_channel_check CHECK (channel IN ('email', 'sms'));
        CREATE INDEX IF NOT EXISTS login_codes_phone_idx ON login_codes (phone, created_at) WHERE phone IS NOT NULL;
        """
    )


def downgrade() -> None:
    op.get_bind().exec_driver_sql(
        """
        DROP INDEX IF EXISTS login_codes_phone_idx;
        ALTER TABLE login_codes DROP CONSTRAINT IF EXISTS login_codes_channel_check;
        ALTER TABLE login_codes DROP COLUMN IF EXISTS channel;
        ALTER TABLE login_codes DROP COLUMN IF EXISTS phone;

        ALTER TABLE users DROP CONSTRAINT IF EXISTS users_contact_check;
        DROP INDEX IF EXISTS users_phone_unique;
        ALTER TABLE users DROP COLUMN IF EXISTS google_sub;
        """
    )
