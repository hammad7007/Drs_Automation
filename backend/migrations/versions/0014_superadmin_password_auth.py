"""Add username and Argon2id password_hash columns on users for dedicated Super Admin login."""
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.get_bind().exec_driver_sql(
        """
        ALTER TABLE users ADD COLUMN IF NOT EXISTS username text;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS password_hash text;

        CREATE UNIQUE INDEX IF NOT EXISTS users_username_unique
            ON users (lower(username))
            WHERE username IS NOT NULL;

        ALTER TABLE users DROP CONSTRAINT IF EXISTS users_contact_check;
        ALTER TABLE users ADD CONSTRAINT users_contact_check
            CHECK (email IS NOT NULL OR phone IS NOT NULL OR username IS NOT NULL);
        """
    )


def downgrade() -> None:
    op.get_bind().exec_driver_sql(
        """
        DELETE FROM users WHERE email IS NULL AND phone IS NULL AND username IS NOT NULL;
        ALTER TABLE users DROP CONSTRAINT IF EXISTS users_contact_check;
        ALTER TABLE users ADD CONSTRAINT users_contact_check
            CHECK (email IS NOT NULL OR phone IS NOT NULL);
        DROP INDEX IF EXISTS users_username_unique;
        ALTER TABLE users DROP COLUMN IF EXISTS password_hash;
        ALTER TABLE users DROP COLUMN IF EXISTS username;
        """
    )
