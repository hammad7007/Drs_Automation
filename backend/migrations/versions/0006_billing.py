"""Phase 6: invoices and payments (bank transfer), billing cycle, purchasable plans."""
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

APP_ROLE = "doccontent_app"
NEW_TABLES = ["invoices", "payments"]
POLICY = (
    "current_setting('app.bypass_rls', true) = 'on' "
    "OR tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid"
)
TENANT = "tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE"
ID = "id uuid PRIMARY KEY DEFAULT gen_random_uuid()"
CREATED = "created_at timestamptz NOT NULL DEFAULT now()"

STATEMENTS = [
    "ALTER TABLE subscriptions ADD COLUMN cycle text CHECK (cycle IN ('monthly', 'annual'))",
    "CREATE SEQUENCE invoice_number_seq",
    f"""CREATE TABLE invoices (
        {ID}, {TENANT},
        number text NOT NULL UNIQUE,
        plan_id uuid NOT NULL REFERENCES subscription_plans(id),
        cycle text NOT NULL CHECK (cycle IN ('monthly', 'annual')),
        amount numeric(12, 2) NOT NULL CHECK (amount > 0),
        currency text NOT NULL,
        status text NOT NULL CHECK (status IN ('issued', 'paid', 'cancelled')),
        due_date date NOT NULL,
        paid_at timestamptz,
        {CREATED}
    )""",
    "CREATE INDEX invoices_tenant_idx ON invoices (tenant_id, created_at)",
    f"""CREATE TABLE payments (
        {ID}, {TENANT},
        invoice_id uuid NOT NULL UNIQUE REFERENCES invoices(id),
        amount numeric(12, 2) NOT NULL,
        method text NOT NULL DEFAULT 'bank_transfer',
        reference text,
        received_on date NOT NULL,
        recorded_by uuid NOT NULL REFERENCES users(id),
        {CREATED}
    )""",
    # Starting points only. They are inactive and have no price: an admin sets prices and
    # limits in the dashboard and switches each plan on. Limits the code understands:
    # posts_per_month, social_accounts, formats, languages, revisions_per_post, ai_topic_requests_per_day.
    """INSERT INTO subscription_plans (code, name, limits, prices, trial_days, active) VALUES
        ('starter', 'Starter',
         '{"posts_per_month": 15, "social_accounts": 1, "formats": ["single_image", "text"], "languages": ["en"]}', '{}', 0, false),
        ('professional', 'Professional',
         '{"posts_per_month": 30, "social_accounts": 3, "languages": ["en", "ur"]}', '{}', 0, false),
        ('premium', 'Premium',
         '{"posts_per_month": 60, "social_accounts": 5, "revisions_per_post": 10}', '{}', 0, false),
        ('clinic', 'Clinic / Enterprise',
         '{"posts_per_month": 200, "social_accounts": 10, "revisions_per_post": 10}', '{}', 0, false)""",
]


def upgrade() -> None:
    run = op.get_bind().exec_driver_sql
    for statement in STATEMENTS:
        run(statement)
    for table in NEW_TABLES:
        run(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        run(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        run(f"CREATE POLICY tenant_isolation ON {table} USING ({POLICY}) WITH CHECK ({POLICY})")
    run(f"GRANT SELECT, INSERT, UPDATE ON invoices TO {APP_ROLE}")
    run(f"GRANT SELECT, INSERT ON payments TO {APP_ROLE}")  # a recorded payment is never edited
    run(f"GRANT USAGE ON SEQUENCE invoice_number_seq TO {APP_ROLE}")


def downgrade() -> None:
    run = op.get_bind().exec_driver_sql
    for table in reversed(NEW_TABLES):
        run(f"DROP TABLE {table} CASCADE")
    run("DROP SEQUENCE invoice_number_seq")
    run("ALTER TABLE subscriptions DROP COLUMN cycle")
    run("DELETE FROM subscription_plans WHERE code IN ('starter', 'professional', 'premium', 'clinic')")
