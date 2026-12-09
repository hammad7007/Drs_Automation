"""Add doctor portrait photo_key to doctor_branding for infographic post headers."""
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.get_bind().exec_driver_sql("ALTER TABLE doctor_branding ADD COLUMN IF NOT EXISTS photo_key text")


def downgrade() -> None:
    op.get_bind().exec_driver_sql("ALTER TABLE doctor_branding DROP COLUMN IF EXISTS photo_key")
