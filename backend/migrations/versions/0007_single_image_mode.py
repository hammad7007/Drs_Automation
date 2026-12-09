"""Enforce single_image format on existing doctor profiles and subscription plan limits."""
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    run = op.get_bind().exec_driver_sql
    run("UPDATE doctor_profiles SET post_formats = '{single_image}' WHERE post_formats <> '{single_image}'")
    run(
        """UPDATE subscription_plans
           SET limits = jsonb_set(limits, '{formats}', '["single_image"]'::jsonb, true)
           WHERE limits ? 'formats'"""
    )


def downgrade() -> None:
    pass
