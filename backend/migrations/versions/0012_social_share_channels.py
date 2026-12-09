"""Expand share_logs channel values for WhatsApp Communities and multi-platform social sharing."""
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    run = op.get_bind().exec_driver_sql
    run(
        """
        ALTER TABLE share_logs DROP CONSTRAINT IF EXISTS share_logs_channel_check;
        ALTER TABLE share_logs ADD CONSTRAINT share_logs_channel_check
            CHECK (channel IN (
                'whatsapp_cloud_api',
                'whatsapp_waha',
                'whatsapp_waha_group',
                'whatsapp_waha_community',
                'whatsapp_waha_status',
                'whatsapp_share_kit',
                'whatsapp_web',
                'manual_download',
                'linkedin_share',
                'x_share',
                'telegram_share',
                'facebook_share',
                'instagram_share',
                'native_share'
            ));
        """
    )


def downgrade() -> None:
    run = op.get_bind().exec_driver_sql
    run(
        """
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
