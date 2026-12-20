from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    env: str = "production"
    database_url: str
    migration_database_url: str
    secret_key: str
    cookie_secure: bool = True
    session_days: int = 30
    admin_session_hours: int = 12
    admin_login_max_attempts: int = 5
    platform_admin_emails: str = ""
    # Dedicated Super Admin username + password (seeded securely at startup with Argon2id hash).
    superadmin_username: str = ""
    superadmin_password: str = ""

    smtp_host: str = ""
    smtp_port: int = 587
    # Encrypt the connection to the mail server. Turn off only for a local test inbox.
    smtp_starttls: bool = True
    smtp_user: str = ""
    smtp_password: str = ""
    mail_from: str = "no-reply@localhost"

    # Google OAuth 2.0 sign-in. Redirect URI: <APP_URL>/api/v1/auth/google/callback
    google_client_id: str = ""
    google_client_secret: str = ""

    # Twilio SMS for mobile-number OTP sign-in. Without these in development, SMS codes
    # are logged and mirrored to the local Mailpit inbox.
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_from_number: str = ""

    # AI provider. Without a key, AI endpoints answer 503; nothing is faked.
    openai_api_key: str = ""
    # Primary model for web-grounded research and high-quality medical drafting.
    openai_model: str = "gpt-6.2-sol"
    # Fast, low-cost model for routine tasks (translation, safety checks, topic ideas, light revisions).
    openai_fast_model: str = "gpt-6-luna"
    default_market: str = "Pakistan"
    supported_languages: str = "en,ur"
    # 0..1 trigram similarity above which two titles count as duplicates. At 0.55, titles
    # that merely share a template ("A parent guide to X") collided; 0.8 only catches
    # near-identical wording. Tune on real data.
    topic_similarity_threshold: float = 0.8

    openai_image_model: str = "gpt-image-2"
    # "low" renders 1024x1024 storybook illustrations ~2x faster at ~65% lower cost for the 386x276 poster slot.
    openai_image_quality: str = "low"
    # Public non-PHI medical research cache TTL in days.
    research_cache_ttl_days: int = 14
    # Comma-separated admin role assignments, e.g. "ops@clinic.com:support_ops,lead@clinic.com:admin".
    platform_admin_roles: str = ""

    # Optional server-wide WhatsApp Cloud API credentials (clinics can also connect their own in /social).
    whatsapp_provider: str = "auto"  # "waha", "cloud_api", or "auto" (prefers waha if WAHA_BASE_URL is set)
    whatsapp_phone_number_id: str = ""
    whatsapp_access_token: str = ""
    whatsapp_api_version: str = "v21.0"
    waha_base_url: str = ""  # e.g. http://waha:3000
    waha_api_key: str = ""
    waha_session: str = "default"
    waha_max_sends_per_hour: int = 20  # rate limit to protect linked WhatsApp numbers
    # The platform's own WhatsApp session (in the WAHA gateway) that sends sign-in codes to
    # mobile numbers. Empty = codes go by Twilio SMS only. Use a dedicated number: this gateway
    # automates a normal WhatsApp account, which WhatsApp can ban.
    otp_whatsapp_session: str = ""
    # Research may only search and cite these sites (and their subdomains).
    # ponytail: one global list; make it per-specialty and admin-editable in Phase 6.
    trusted_domains: str = (
        "who.int,unicef.org,cdc.gov,nhs.uk,nice.org.uk,healthychildren.org,aap.org,ncbi.nlm.nih.gov,nih.gov.pk"
    )
    # Fewer verified claims than this and the post stops for the doctor's attention.
    min_verified_claims: int = 3
    # Start generating a calendar topic this many days before its post date.
    generate_days_ahead: int = 1

    # Meta app used for "Connect Facebook". Without these, connecting answers 503.
    meta_app_id: str = ""
    meta_app_secret: str = ""
    meta_graph_version: str = "v21.0"
    # Fernet key that encrypts stored social-media tokens. Generate with:
    #   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    token_encryption_key: str = ""

    # Shown on every invoice: where doctors send their bank transfer.
    bank_details: str = "Bank details have not been set. Contact support."
    # Price list for the cost estimates in the admin dashboard: model -> [USD per million input
    # tokens, USD per million output tokens], plus USD per web search and per image by quality.
    ai_prices: str = (
        '{"gpt-6.2-sol": [2, 10], "gpt-6.2-astra": [8, 40], "gpt-6-luna": [0.1, 0.5], '
        '"gpt-4o": [2.5, 10], "gpt-4o-mini": [0.15, 0.6], "gpt-image-2": [8, 30], '
        '"image_low": 0.011, "image_medium": 0.042, "image_high": 0.167, "web_search": 0.01}'
    )
    # Sign-in attempts allowed per IP address per hour (on top of the per-email limits).
    auth_requests_per_ip_per_hour: int = 30
    # Trial anti-abuse protections:
    # 1. Require a verified unique mobile number (OTP) before generating free-trial posts (1 trial per phone).
    require_phone_for_trial: bool = True
    # 2. Maximum free-trial signups allowed from the same IP address within 30 days.
    max_trials_per_ip_30d: int = 2
    # 3. Render a subtle "DocContent Trial" watermark on free-trial posters (removed automatically on paid plans).
    watermark_trial_posters: bool = True

    redis_url: str = "redis://localhost:6379/0"
    # Public address of the web app, used in email links.
    app_url: str = "http://localhost:3000"

    # S3-compatible storage. Leave the endpoint empty for AWS S3.
    s3_endpoint_url: str = ""
    # Address browsers (and Instagram) use to download files, when it differs from the address
    # the servers use. Only needed when storage is reached by an internal name, as in Docker.
    s3_public_endpoint_url: str = ""
    s3_region: str = "us-east-1"
    s3_access_key: str = ""
    s3_secret_key: str = ""
    s3_bucket: str = "doccontent"
    max_upload_mb: int = 10

    @property
    def domains(self) -> list[str]:
        return [d.strip().lower() for d in self.trusted_domains.split(",") if d.strip()]

    @property
    def languages(self) -> list[str]:
        return [code.strip() for code in self.supported_languages.split(",") if code.strip()]

    @property
    def admin_emails(self) -> set[str]:
        return {e.strip().lower() for e in self.platform_admin_emails.split(",") if e.strip()} | set(
            self.admin_role_map.keys()
        )

    @property
    def admin_role_map(self) -> dict[str, str]:
        valid = {"super_admin", "admin", "support_ops"}
        result: dict[str, str] = {}
        for item in self.platform_admin_roles.split(","):
            if ":" in item:
                email, role = item.split(":", 1)
                email, role = email.strip().lower(), role.strip().lower()
                if email and role in valid:
                    result[email] = role
        return result

    @property
    def whatsapp_configured(self) -> bool:
        return bool(self.whatsapp_phone_number_id and self.whatsapp_access_token)

    @property
    def waha_configured(self) -> bool:
        return bool(self.waha_base_url.strip())

    @property
    def google_configured(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret)

    @property
    def twilio_configured(self) -> bool:
        return bool(self.twilio_account_sid and self.twilio_auth_token and self.twilio_from_number)

    @property
    def whatsapp_otp_configured(self) -> bool:
        return bool(self.waha_configured and self.otp_whatsapp_session.strip())

    @property
    def sms_configured(self) -> bool:
        """A mobile verification code can be delivered: by Twilio SMS, or by WhatsApp."""
        return self.twilio_configured or self.whatsapp_otp_configured


settings = Settings()
