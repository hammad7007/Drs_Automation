// Browser-side client for the backend. Requests go to /api/v1 on the same origin and
// Next.js forwards them (see next.config.ts), so the session cookie is first-party.

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

type Options = Omit<RequestInit, "body"> & { json?: unknown; form?: FormData };

function message(data: unknown, status: number): string {
  const detail = (data as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    // FastAPI validation errors: [{ loc: ["body", "field"], msg: "..." }]
    return detail
      .map((d: { loc?: unknown[]; msg?: string }) => `${d.loc?.slice(1).join(".") ?? ""}: ${d.msg ?? ""}`)
      .join("; ");
  }
  return `Request failed (${status})`;
}

export async function api<T = unknown>(path: string, { json, form, ...init }: Options = {}): Promise<T> {
  const response = await fetch(`/api/v1${path}`, {
    ...init,
    method: init.method ?? (json !== undefined || form ? "POST" : "GET"),
    headers: json !== undefined ? { "Content-Type": "application/json" } : undefined,
    body: json !== undefined ? JSON.stringify(json) : form,
  });
  if (response.status === 204) return undefined as T;
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(response.status, message(data, response.status));
  return data as T;
}

export type QuotaSnapshot = {
  plan: string;
  plan_name: string;
  status: string;
  is_trial: boolean;
  cycle: string | null;
  period_start: string;
  period_end: string;
  posts_used: number;
  posts_limit: number;
  posts_remaining: number;
  limit_reached: boolean;
  quota_scope: "trial_lifetime" | "monthly";
  revisions_per_post: number;
};

export type Me = {
  id: string;
  username: string | null;
  email: string | null;
  phone: string | null;
  phone_verified?: boolean;
  trial_phone_required?: boolean;
  role: "owner" | "doctor" | "staff" | "platform_admin";
  admin_role: "super_admin" | "admin" | "support_ops" | null;
  tenant_id: string | null;
  subscription: QuotaSnapshot | null;
};

export type AuthProviders = {
  email: boolean;
  phone: boolean;
  google: boolean;
  sms_preview: boolean;
};

export type Profile = {
  display_name: string;
  qualifications: string | null;
  bio: string | null;
  specialty_code: string | null;
  clinic_name: string | null;
  contact_phone: string | null;
  contact_email: string | null;
  target_audience: string | null;
  languages: string[];
  tone: string | null;
  posts_per_week: number;
  post_formats: string[];
  platforms: string[];
  content_preferences: string | null;
  topics_to_avoid: string | null;
  disclaimer: string | null;
  auto_suggest_paused: boolean;
  onboarding_completed: boolean;
};

export type FormOptions = {
  specialties: { code: string; name: string }[];
  languages: string[];
  post_formats: string[];
  platforms: string[];
  fonts: string[];
};

export type Branding = {
  primary_color: string;
  secondary_color: string;
  accent_color: string;
  heading_font: string;
  body_font: string;
  logo_url: string | null;
  photo_url: string | null;
};

export type KnowledgeDocument = {
  id: string;
  kind: string;
  filename: string;
  size_bytes: number;
  created_at: string;
  url: string;
};

export type PostSummary = {
  id: string;
  title: string;
  format: "single_image";
  languages: string[];
  status: string;
  progress_stage: string | null;
  progress_message: string | null;
  generation_ms: number | null;
  error: string | null;
  scheduled_for: string | null;
  created_at: string;
};

export type ShareLogEntry = {
  id: string;
  channel: string;
  language: string;
  recipient: string | null;
  status: string;
  external_id: string | null;
  error: string | null;
  created_at: string;
};

export type WhatsAppConfig = {
  configured: boolean;
  provider: "waha" | "cloud_api" | "none";
  source: "clinic" | "platform" | "none";
  phone_number_id: string | null;
  business_account_id: string | null;
  display_phone: string | null;
  verified_name: string | null;
  waha_base_url: string | null;
  waha_session: string;
  waha_api_key_configured: boolean;
  api_version: string;
  capabilities: {
    direct_cloud_api: boolean;
    waha_contacts: boolean;
    waha_groups: boolean;
    waha_status: boolean;
    groups_communities_status: string;
  };
};

export type WahaStatus = {
  reachable: boolean;
  status: string;
  session: string;
  me: { id?: string; pushName?: string } | null;
  noweb_store_enabled?: boolean;
  error?: string;
};

export type WahaGroup = {
  id: string;
  name: string;
  kind?: "group" | "community" | "channel";
  participants_count: number | null;
};

export type PostContent = {
  title: string;
  introduction: string;
  body: string;
  key_takeaways: string[];
  practical_guidance: string[];
  warning_signs: string[];
  call_to_action: string;
  caption: string;
  hashtags: string[];
  disclaimer: string;
};

export type PostDetail = PostSummary & {
  revisions_used: number;
  revisions_limit: number;
  revisions_remaining: number;
  is_trial: boolean;
  share_logs: ShareLogEntry[];
  version: {
    id: string;
    number: number;
    created_by: "ai" | "doctor";
    approval: string | null;
    current: boolean;
    content: Record<string, PostContent> & {
      references: { number: number; claim: string; url: string; title: string }[];
    };
  } | null;
  publishing: PublishingJob[];
  history: {
    number: number;
    created_by: "ai" | "doctor";
    created_at: string;
    approval: string | null;
    current: boolean;
    feedback: { kind: "changes" | "rejection" | "edit"; text: string; response: string | null }[];
  }[];
  assets: { language: string; position: number; url: string }[];
  flags: { category: string; severity: "info" | "warning" | "high"; message: string }[];
  research: {
    summary: string;
    conflicts: string[];
    claims: { claim: string; quote: string; source_url: string; source_title: string; verified: boolean; note: string | null }[];
  } | null;
};

export type SocialAccount = {
  id: string;
  platform: "facebook" | "instagram";
  name: string;
  status: "connected" | "needs_reconnect";
};

export type PublishingJob = {
  id: string;
  platform: string;
  account: string;
  language: string;
  status: "scheduled" | "publishing" | "published" | "failed" | "cancelled" | "removed";
  scheduled_at: string;
  published_at: string | null;
  url: string | null;
  error: string | null;
};

export type ShareKit = { language: string; caption: string; images: string[] };

export type Inbox = {
  unread: number;
  items: { id: string; kind: string; title: string; body: string; post_id: string | null; read: boolean; created_at: string }[];
};

export type Topic = {
  id: string;
  title: string;
  notes: string | null;
  source: "manual" | "ai" | "calendar";
  status: "suggested" | "accepted" | "rejected" | "used";
  scheduled_for: string | null;
  created_at: string;
};
