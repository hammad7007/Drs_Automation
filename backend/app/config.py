from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    env: str = "production"
    database_url: str
    migration_database_url: str
    secret_key: str
    cookie_secure: bool = True
    session_days: int = 30
    platform_admin_emails: str = ""

    smtp_host: str = ""
    smtp_port: int = 587
    # Encrypt the connection to the mail server. Turn off only for a local test inbox.
    smtp_starttls: bool = True
    smtp_user: str = ""
    smtp_password: str = ""
    mail_from: str = "no-reply@localhost"

    # AI provider. Without a key, AI endpoints answer 503; nothing is faked.
    openai_api_key: str = ""
    openai_model: str = "gpt-6.2-sol"
    default_market: str = "Pakistan"
    supported_languages: str = "en,ur"
    # 0..1 trigram similarity above which two titles count as duplicates. At 0.55, titles
    # that merely share a template ("A parent guide to X") collided; 0.8 only catches
    # near-identical wording. Tune on real data.
    topic_similarity_threshold: float = 0.8

    openai_image_model: str = "gpt-image-2"
    openai_image_quality: str = "medium"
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
    # tokens, USD per million output tokens], plus USD per web search. Update when prices change.
    ai_prices: str = '{"gpt-6.2-sol": [2, 10], "gpt-6.2-astra": [8, 40], "gpt-6-luna": [0.1, 0.5], "gpt-image-2": [8, 30], "web_search": 0.01}'
    # Sign-in attempts allowed per IP address per hour (on top of the per-email limits).
    auth_requests_per_ip_per_hour: int = 30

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
        return {e.strip().lower() for e in self.platform_admin_emails.split(",") if e.strip()}


settings = Settings()
