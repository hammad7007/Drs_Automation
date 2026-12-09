# WhatsApp Integration Guide (WAHA Self-Hosted & Meta Cloud API)

DocContent AI supports **self-hosted WAHA (WhatsApp HTTP API)** as its primary local/Docker WhatsApp provider — identical to `http://waha:3000 · session "default"` — plus **Official Meta WhatsApp Business Cloud API** and the manual **Share Hub**.

---

## Option 1: WAHA (Self-Hosted Docker Gateway — Default in Local & Prod Compose)

WAHA runs inside your Docker Compose stack (`devlikeapro/waha:latest`) and sends your approved `1080×1080` JPEG posters + captions directly without Meta template approvals or webhooks.

### How to Link Your Clinic WhatsApp Number
1. Start the stack (`docker compose -p doccontent-local -f docker-compose.local.yml up -d --build`).
   - Internal gateway URL: `http://waha:3000` (session `"default"`).
   - Optional local WAHA dashboard: `http://localhost:3001`.
2. Sign in to DocContent AI and open **Social channels & WhatsApp** (`/social`).
3. Under **WAHA (Self-Hosted)**, click **Start session & show QR**.
4. On your clinic's dedicated WhatsApp phone, open **WhatsApp → Linked Devices → Link a Device** and scan the QR code shown inside DocContent AI.
5. Click **Refresh status** — the badge updates to **Linked & Ready** with your linked number.

### Sending Approved Posts via WAHA
Open any **Approved** post on `/posts`:
- **1:1 Contact:** Enter a recipient number (`03001234567` or `+923001234567`) and send the `1080×1080` JPEG poster + caption.
- **WhatsApp Group:** Click **Load groups**, pick any joined clinic/parent group, and send directly.
- **WhatsApp Status:** Post the poster + caption to your linked WhatsApp Status (when supported by your WAHA engine/tier).

### Important Safety Guidelines for WAHA
- Always link a **dedicated secondary clinic WhatsApp number**, never a personal primary WhatsApp account.
- Send only to opted-in patients and clinic groups. DocContent AI enforces a built-in hourly safety limit (`WAHA_MAX_SENDS_PER_HOUR=20`) to protect your number.
- WAHA Core (free) supports 1 session (`default`). For separate per-doctor sessions in a multi-tenant SaaS, upgrade the WAHA container to WAHA Plus and set each clinic's session name in `/social`.

---

## Option 2: Official Meta WhatsApp Business Cloud API (Optional)

For zero ban-risk 1:1 messaging at scale:
1. Create a Business App on [Meta for Developers](https://developers.facebook.com/), add **WhatsApp**, and verify a dedicated WhatsApp Business number.
2. Generate a Permanent System User token with `whatsapp_business_messaging` in [Meta Business Settings](https://business.facebook.com/settings).
3. In DocContent AI → **Social channels & WhatsApp** (`/social`), switch to **Meta Cloud API**, paste your **Phone Number ID** and **Permanent Access Token**, and save (encrypted at rest via `TOKEN_ENCRYPTION_KEY`).
