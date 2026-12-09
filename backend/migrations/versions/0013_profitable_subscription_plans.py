"""Seed cost-based, high-margin commercial subscription plans (Starter, Professional, Growth, Clinic)."""
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    run = op.get_bind().exec_driver_sql
    run(
        """
        INSERT INTO subscription_plans (code, name, limits, prices, trial_days, active)
        VALUES
            (
                'starter',
                'Starter',
                '{
                    "posts_per_month": 15,
                    "revisions_per_post": 3,
                    "social_accounts": 2,
                    "formats": ["single_image"],
                    "languages": ["en", "ur"],
                    "ai_topic_requests_per_day": 10,
                    "tagline": "For solo doctors building a consistent weekly patient presence"
                }'::jsonb,
                '{"currency": "PKR", "monthly": 4900, "annual": 49000}'::jsonb,
                0,
                true
            ),
            (
                'professional',
                'Professional',
                '{
                    "posts_per_month": 30,
                    "revisions_per_post": 5,
                    "social_accounts": 4,
                    "formats": ["single_image"],
                    "languages": ["en", "ur"],
                    "ai_topic_requests_per_day": 20,
                    "recommended": true,
                    "tagline": "Best value for active specialists posting daily in English & Urdu"
                }'::jsonb,
                '{"currency": "PKR", "monthly": 8900, "annual": 89000}'::jsonb,
                0,
                true
            ),
            (
                'premium',
                'Growth',
                '{
                    "posts_per_month": 60,
                    "revisions_per_post": 8,
                    "social_accounts": 6,
                    "formats": ["single_image"],
                    "languages": ["en", "ur"],
                    "ai_topic_requests_per_day": 40,
                    "tagline": "High-volume bilingual content for fast-growing practices"
                }'::jsonb,
                '{"currency": "PKR", "monthly": 15900, "annual": 159000}'::jsonb,
                0,
                true
            ),
            (
                'clinic',
                'Clinic & Hospital',
                '{
                    "posts_per_month": 150,
                    "revisions_per_post": 10,
                    "social_accounts": 12,
                    "formats": ["single_image"],
                    "languages": ["en", "ur"],
                    "ai_topic_requests_per_day": 100,
                    "tagline": "Multi-doctor clinics, medical centers & hospital communications"
                }'::jsonb,
                '{"currency": "PKR", "monthly": 34900, "annual": 349000}'::jsonb,
                0,
                true
            )
        ON CONFLICT (code) DO UPDATE SET
            name = EXCLUDED.name,
            limits = EXCLUDED.limits,
            prices = EXCLUDED.prices,
            trial_days = EXCLUDED.trial_days,
            active = EXCLUDED.active,
            updated_at = now();

        UPDATE subscription_plans
        SET limits = '{
            "posts_total": 5,
            "posts_per_month": 5,
            "revisions_per_post": 2,
            "social_accounts": 1,
            "formats": ["single_image"],
            "languages": ["en", "ur"],
            "ai_topic_requests_per_day": 5,
            "premium_features": false
        }'::jsonb,
            updated_at = now()
        WHERE code = 'trial';
        """
    )


def downgrade() -> None:
    run = op.get_bind().exec_driver_sql
    run(
        """
        UPDATE subscription_plans
        SET prices = '{}'::jsonb, active = false, updated_at = now()
        WHERE code IN ('starter', 'professional', 'premium', 'clinic');
        """
    )
