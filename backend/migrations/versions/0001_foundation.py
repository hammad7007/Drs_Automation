"""Phase 1 foundation: tenancy, auth, plans, audit log, row-level security.

Later migrations must, for every new tenant-owned table: add it to row-level
security with the same policy, and GRANT to the app role explicitly.
"""
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

APP_ROLE = "doccontent_app"

# table -> column holding the tenant id
TENANT_SCOPED = {
    "tenants": "id",
    "users": "tenant_id",
    "subscriptions": "tenant_id",
    "doctor_profiles": "tenant_id",
    "audit_logs": "tenant_id",
}

# A row is visible/writable only for the tenant set on the current transaction.
# app.bypass_rls is set only by auth lookups and platform-admin routes.
POLICY = (
    "current_setting('app.bypass_rls', true) = 'on' "
    "OR {col} = NULLIF(current_setting('app.tenant_id', true), '')::uuid"
)

TABLES = [
    """CREATE TABLE tenants (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        name text NOT NULL,
        kind text NOT NULL DEFAULT 'solo' CHECK (kind IN ('solo', 'clinic')),
        status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'suspended')),
        created_at timestamptz NOT NULL DEFAULT now(),
        updated_at timestamptz NOT NULL DEFAULT now()
    )""",
    """CREATE TABLE users (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id uuid REFERENCES tenants(id) ON DELETE CASCADE,
        email text NOT NULL UNIQUE,
        phone text,
        role text NOT NULL CHECK (role IN ('owner', 'doctor', 'staff', 'platform_admin')),
        is_active boolean NOT NULL DEFAULT true,
        created_at timestamptz NOT NULL DEFAULT now(),
        updated_at timestamptz NOT NULL DEFAULT now(),
        CHECK ((role = 'platform_admin') = (tenant_id IS NULL))
    )""",
    "CREATE INDEX users_tenant_idx ON users (tenant_id)",
    """CREATE TABLE sessions (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        token_hash text NOT NULL UNIQUE,
        expires_at timestamptz NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now()
    )""",
    """CREATE TABLE login_codes (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        email text NOT NULL,
        code_hash text NOT NULL,
        attempts integer NOT NULL DEFAULT 0,
        expires_at timestamptz NOT NULL,
        used_at timestamptz,
        created_at timestamptz NOT NULL DEFAULT now()
    )""",
    "CREATE INDEX login_codes_email_idx ON login_codes (email, created_at)",
    """CREATE TABLE specialties (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        code text NOT NULL UNIQUE,
        name text NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now()
    )""",
    """CREATE TABLE subscription_plans (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        code text NOT NULL UNIQUE,
        name text NOT NULL,
        limits jsonb NOT NULL DEFAULT '{}',
        prices jsonb NOT NULL DEFAULT '{}',
        trial_days integer NOT NULL DEFAULT 0,
        active boolean NOT NULL DEFAULT true,
        created_at timestamptz NOT NULL DEFAULT now(),
        updated_at timestamptz NOT NULL DEFAULT now()
    )""",
    """CREATE TABLE subscriptions (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id uuid NOT NULL UNIQUE REFERENCES tenants(id) ON DELETE CASCADE,
        plan_id uuid NOT NULL REFERENCES subscription_plans(id),
        status text NOT NULL CHECK (status IN ('trialing', 'active', 'past_due', 'expired', 'cancelled')),
        period_start date NOT NULL,
        period_end date NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        updated_at timestamptz NOT NULL DEFAULT now()
    )""",
    """CREATE TABLE doctor_profiles (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
        user_id uuid NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
        specialty_id uuid REFERENCES specialties(id),
        display_name text NOT NULL,
        qualifications text,
        bio text,
        created_at timestamptz NOT NULL DEFAULT now(),
        updated_at timestamptz NOT NULL DEFAULT now()
    )""",
    "CREATE INDEX doctor_profiles_tenant_idx ON doctor_profiles (tenant_id)",
    """CREATE TABLE audit_logs (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id uuid,
        user_id uuid,
        action text NOT NULL,
        detail jsonb,
        created_at timestamptz NOT NULL DEFAULT now()
    )""",
    "CREATE INDEX audit_logs_tenant_idx ON audit_logs (tenant_id, created_at)",
]

# Seed data. Plan limits are starting values; they are edited through the admin
# dashboard (Phase 6), never read from code.
SEEDS = [
    """INSERT INTO specialties (code, name) VALUES
        ('pediatrics', 'Pediatrics'),
        ('general_medicine', 'General Medicine'),
        ('dermatology', 'Dermatology'),
        ('cardiology', 'Cardiology'),
        ('gynecology', 'Gynecology'),
        ('dentistry', 'Dentistry'),
        ('nutrition', 'Nutrition'),
        ('physiotherapy', 'Physiotherapy')""",
    """INSERT INTO subscription_plans (code, name, limits, prices, trial_days) VALUES
        ('trial', 'Free trial',
         '{"posts_per_month": 15, "social_accounts": 1, "premium_features": false}',
         '{}', 30)""",
]

ALL_TABLES = [
    "tenants", "users", "sessions", "login_codes", "specialties",
    "subscription_plans", "subscriptions", "doctor_profiles", "audit_logs",
]


def upgrade() -> None:
    run = op.get_bind().exec_driver_sql

    # In dev the role is created with a password by docker/initdb; elsewhere it is
    # created here without login and the operator sets its password.
    run(
        f"""DO $$ BEGIN
            IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
                CREATE ROLE {APP_ROLE} NOLOGIN;
            END IF;
        END $$"""
    )
    for statement in TABLES + SEEDS:
        run(statement)

    for table, col in TENANT_SCOPED.items():
        condition = POLICY.format(col=col)
        run(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        run(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        run(f"CREATE POLICY tenant_isolation ON {table} USING ({condition}) WITH CHECK ({condition})")

    for table in ALL_TABLES:
        run(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO {APP_ROLE}")
    # The audit log is append-only for the application.
    run(f"REVOKE UPDATE, DELETE ON audit_logs FROM {APP_ROLE}")


def downgrade() -> None:
    run = op.get_bind().exec_driver_sql
    for table in reversed(ALL_TABLES):
        run(f"DROP TABLE {table} CASCADE")
