"""Add self-hosted WAHA WhatsApp provider support (contacts, groups, status, QR pairing)."""
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    run = op.get_bind().exec_driver_sql
    run(
        """
        ALTER TABLE whatsapp_configs
            ADD COLUMN IF NOT EXISTS provider text NOT NULL DEFAULT 'cloud_api',
            ADD COLUMN IF NOT EXISTS waha_base_url text,
            ADD COLUMN IF NOT EXISTS waha_session text DEFAULT 'default';

        ALTER TABLE whatsapp_configs
            ALTER COLUMN phone_number_id DROP NOT NULL,
            ALTER COLUMN token_ciphertext DROP NOT NULL;

        ALTER TABLE whatsapp_configs DROP CONSTRAINT IF EXISTS whatsapp_configs_provider_check;
        ALTER TABLE whatsapp_configs ADD CONSTRAINT whatsapp_configs_provider_check
            CHECK (provider IN ('cloud_api', 'waha'));

        ALTER TABLE share_logs DROP CONSTRAINT IF EXISTS share_logs_channel_check;
        ALTER TABLE share_logs ADD CONSTRAINT share_logs_channel_check
            CHECK (channel IN (
                'whatsapp_cloud_api',
                'whatsapp_waha',
                'whatsapp_waha_group',
                'whatsapp_waha_status',
                'whatsapp_share_kit',
                'whatsapp_web',
                'manual_download'
            ));
        """
    )


def downgrade() -> None:
    run = op.get_bind().exec_driver_sql
    run(
        """
        ALTER TABLE share_logs DROP CONSTRAINT IF EXISTS share_logs_channel_check;
        ALTER TABLE share_logs ADD CONSTRAINT share_logs_channel_check
            CHECK (channel IN ('whatsapp_cloud_api', 'whatsapp_share_kit', 'whatsapp_web', 'manual_download'));

        ALTER TABLE whatsapp_configs DROP CONSTRAINT IF EXISTS whatsapp_configs_provider_check;
        ALTER TABLE whatsapp_configs
            DROP COLUMN IF EXISTS waha_session,
            DROP COLUMN IF EXISTS waha_base_url,
            DROP COLUMN IF EXISTS provider;
        """
    )
