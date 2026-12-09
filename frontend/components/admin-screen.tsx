"use client";

import { useState } from "react";

import { type Me, api } from "@/lib/api";

import {
  Badge,
  Card,
  Icon,
  type IconName,
  LoadingState,
  Notice,
  PageHeader,
  Stat,
  type Tone,
  approveButtonClass,
  buttonClass,
  dangerButtonClass,
  inputClass,
  pretty,
  quietButtonClass,
  today,
  useAction,
  useHash,
  useLoad,
} from "./ui";

/* Complete Platform Admin Portal with 3-tier RBAC (super_admin, admin, support_ops). */

type UsageRows = {
  rows: { kind: string; model: string; calls: number; input_tokens: number; output_tokens: number; units: number; estimated_cost_usd: number | null }[];
  estimated_total_usd: number;
  models_without_a_price: string[];
};

type Metrics = {
  admin_role: "super_admin" | "admin" | "support_ops";
  window_days: number;
  doctors: number;
  tenants: number;
  active_users: number;
  trial_users: number;
  paid_users: number;
  expired_subscriptions: number;
  expiring_soon_7d: number;
  conversion_rate_pct: number;
  subscriptions: Record<string, number>;
  monthly_recurring_revenue: Record<string, number>;
  revenue_collected: Record<string, number>;
  invoices_awaiting_payment: number;
  posts_total: number;
  posts_awaiting_approval: number;
  posts_published: number;
  posts_with_problems: number;
  publishing_jobs_failed: number;
  high_safety_flags_30_days: number;
  ai_usage_this_month: UsageRows;
  total_tokens_window: number;
  total_ai_cost_window_usd: number;
  avg_cost_per_post_usd: number | null;
  avg_cost_per_user_usd: number | null;
  avg_generation_ms: number | null;
  research_cache_hits: number;
};

type AdminUserRow = {
  id: string;
  tenant_id: string | null;
  display_name: string;
  clinic_name: string | null;
  email: string | null;
  phone: string | null;
  phone_verified?: boolean;
  abuse_flags?: string[];
  role: string;
  admin_role: "super_admin" | "admin" | "support_ops" | null;
  is_active: boolean;
  tenant_status: string | null;
  account_status: "active" | "deactivated" | "suspended";
  created_at: string;
  plan_code: string | null;
  plan_name: string | null;
  subscription_status: string | null;
  is_trial: boolean;
  period_end: string | null;
  posts_generated: number;
  revisions_count: number;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  estimated_cost_usd: number;
};

type AdminUserDetail = {
  id: string;
  tenant_id: string | null;
  display_name: string;
  clinic_name: string | null;
  qualifications: string | null;
  email: string | null;
  phone: string | null;
  phone_verified?: boolean;
  abuse_flags?: string[];
  role: string;
  admin_role: "super_admin" | "admin" | "support_ops" | null;
  is_active: boolean;
  tenant_status: string | null;
  created_at: string;
  subscription: {
    plan: string;
    plan_name: string;
    status: string;
    is_trial: boolean;
    period_end: string;
    posts_used: number;
    posts_limit: number;
    posts_remaining: number;
    revisions_per_post: number;
  } | null;
  usage_by_model: {
    model: string;
    calls: number;
    input_tokens: number;
    output_tokens: number;
    total_tokens: number;
    estimated_cost_usd: number;
  }[];
  posts: {
    id: string;
    title: string;
    status: string;
    languages: string[];
    generation_ms: number | null;
    revisions: number;
    input_tokens: number;
    output_tokens: number;
    total_tokens: number;
    models: string[];
    estimated_cost_usd: number;
    created_at: string;
  }[];
  activity: { action: string; detail: Record<string, unknown>; created_at: string }[];
};

type AdminSubscriptionRow = {
  tenant_id: string;
  tenant_name: string;
  doctor_name: string;
  email: string | null;
  phone: string | null;
  tenant_status: string;
  plan_code: string;
  plan_name: string;
  is_trial: boolean;
  status: string;
  cycle: string | null;
  period_start: string;
  period_end: string;
  days_remaining: number;
  posts_used: number;
  posts_limit: number;
  posts_remaining: number;
  revisions_per_post: number;
  latest_invoice_status: string | null;
  total_paid: number;
};

type SubHistory = {
  events: {
    id: string;
    event: string;
    from_plan: string | null;
    to_plan: string | null;
    from_period_end: string | null;
    to_period_end: string | null;
    note: string | null;
    created_at: string;
  }[];
  payments: {
    id: string;
    invoice_number: string;
    plan: string;
    amount: number;
    currency: string;
    reference: string | null;
    received_on: string;
  }[];
};

type Plan = {
  code: string;
  name: string;
  limits: Record<string, unknown>;
  prices: { currency?: string; monthly?: number; annual?: number };
  trial_days: number;
  active: boolean;
  subscribers: number;
};

type AdminInvoice = {
  id: string;
  number: string;
  tenant: string;
  plan: string;
  cycle: string;
  amount: string;
  currency: string;
  status: string;
  issued_on: string;
  due_date: string;
};

type Issues = {
  posts: { id: string; title: string; status: string; error: string | null; at: string; tenant: string }[];
  publishing: { id: string; platform: string; account: string; error: string | null; at: string; post: string; tenant: string }[];
  safety_flags: { category: string; message: string; at: string; post: string; post_status: string; tenant: string }[];
};

type UsageReport = {
  provider: {
    name: string;
    key_configured: boolean;
    key_ending: string | null;
    text_model: string;
    fast_model: string;
    image_model: string;
    image_quality: string;
    research_cache_ttl_days: number;
    price_list: Record<string, number[] | number>;
  };
  this_month: UsageRows & {
    calls: number;
    input_tokens: number;
    output_tokens: number;
    posts: number;
    estimated_cost_per_post_usd: number | null;
  };
  window: {
    days: number;
    period: string;
    calls: number;
    input_tokens: number;
    output_tokens: number;
    total_tokens: number;
    estimated_total_usd: number;
    posts: number;
    active_users: number;
    avg_cost_per_post_usd: number | null;
    avg_cost_per_user_usd: number | null;
    avg_generation_ms: number | null;
  };
  cache_stats: { entries: number; total_hits: number };
  series: { date: string; calls: number; input_tokens: number; output_tokens: number; tokens: number; estimated_cost_usd: number }[];
  by_model: { model: string; calls: number; input_tokens: number; output_tokens: number; total_tokens: number; estimated_cost_usd: number; avg_duration_ms: number }[];
  by_workflow: { kind: string; calls: number; input_tokens: number; output_tokens: number; total_tokens: number; estimated_cost_usd: number; avg_duration_ms: number }[];
  top_users: {
    tenant_id: string;
    user_id: string | null;
    display_name: string;
    email: string | null;
    phone: string | null;
    plan: string;
    posts: number;
    revisions: number;
    calls: number;
    input_tokens: number;
    output_tokens: number;
    total_tokens: number;
    models: string[];
    estimated_cost_usd: number;
    avg_cost_per_post_usd: number | null;
  }[];
};

const SECTIONS: Record<string, { title: string; description: string }> = {
  "": { title: "Platform overview", description: "Business KPIs, doctor growth, trial-to-paid conversion, AI spend, and operational health." },
  users: { title: "Doctors & users", description: "Manage registered doctors, inspect individual post history & token usage, and control account status." },
  tenants: { title: "Doctors & users", description: "Manage registered doctors, inspect individual post history & token usage, and control account status." },
  subscriptions: { title: "Subscription management", description: "Monitor trial, active paid, expired, and soon-to-expire plans. Upgrade, downgrade, extend, or deactivate directly." },
  plans: { title: "Plans & pricing", description: "Configure subscription tiers, post quotas, revision caps, and pricing (Super Admin required)." },
  invoices: { title: "Invoices & payments", description: "Track bank-transfer invoices and record incoming payments to activate subscriptions." },
  usage: { title: "AI tokens & cost monitoring", description: "Exact provider token consumption, cost per doctor/model/workflow, cache savings, and spend trends." },
  issues: { title: "Issues & clinical safety", description: "Failed generations, failed publishing jobs, and high-severity clinical safety flags." },
  audit: { title: "Audit logs", description: "Immutable security and administrative event trail across logins, plan edits, payments, and user actions." },
  health: { title: "System config & health", description: "Live connectivity and configuration status for every platform dependency." },
};

const day = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString(undefined, { dateStyle: "medium" }) : "—");
const dt = (iso: string | null) => (iso ? new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "—");
const usd = (n: number | null | undefined) => (n == null ? "—" : `$${n.toFixed(n < 1 && n > 0 ? 4 : 2)}`);
const formatMrr = (mrr: Record<string, number>) =>
  Object.entries(mrr)
    .map(([currency, amount]) => `${amount.toLocaleString()} ${currency}`.trim())
    .join(" · ") || "—";

const STATUS_TONE: Record<string, Tone> = {
  active: "emerald",
  trialing: "amber",
  expired: "red",
  cancelled: "slate",
  suspended: "red",
  deactivated: "rose",
  paid: "emerald",
  issued: "amber",
};

const ROLE_BADGE: Record<string, { label: string; tone: Tone }> = {
  super_admin: { label: "Super Admin", tone: "teal" },
  admin: { label: "Admin", tone: "cyan" },
  support_ops: { label: "Support / Ops (Read-only)", tone: "slate" },
};

function CsvLink({ kind, days = 30, label }: { kind: "users" | "usage" | "subscriptions" | "invoices"; days?: number; label: string }) {
  return (
    <a href={`/api/v1/admin/export/${kind}?days=${days}`} className={quietButtonClass} download>
      <Icon name="download" className="size-4" /> {label}
    </a>
  );
}

export default function AdminScreen() {
  const hash = useHash();
  const { data: me } = useLoad<Me>("/auth/me");
  const section = hash in SECTIONS ? hash : "";
  const header = SECTIONS[section];
  const adminRole = me?.admin_role ?? "super_admin";
  const canWrite = adminRole === "admin" || adminRole === "super_admin";
  const isSuper = adminRole === "super_admin";
  const roleMeta = ROLE_BADGE[adminRole] ?? ROLE_BADGE.super_admin;

  return (
    <>
      <PageHeader eyebrow="Platform control" title={header.title} description={header.description}>
        <Badge tone={roleMeta.tone}>{roleMeta.label}</Badge>
      </PageHeader>
      {section === "" && <Overview />}
      {(section === "users" || section === "tenants") && <UsersSection canWrite={canWrite} isSuper={isSuper} />}
      {section === "subscriptions" && <SubscriptionsSection canWrite={canWrite} />}
      {section === "plans" && <Plans isSuper={isSuper} />}
      {section === "invoices" && <Invoices canWrite={canWrite} />}
      {section === "usage" && <UsageSection />}
      {section === "issues" && <IssuesSection />}
      {section === "audit" && <AuditLogsSection />}
      {section === "health" && <Health />}
    </>
  );
}

/* --- 1. Overview Dashboard ------------------------------------------------------- */

function Overview() {
  const [days, setDays] = useState(30);
  const { data: m, error } = useLoad<Metrics>(`/admin/metrics?days=${days}`);
  if (!m) return error ? <Notice>{error}</Notice> : <LoadingState label="Loading platform metrics…" />;

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="inline-flex gap-1 rounded-lg bg-[var(--bg-subtle)] p-1">
          {[7, 30, 90, 365].map((d) => (
            <button
              key={d}
              type="button"
              onClick={() => setDays(d)}
              className={`rounded-md px-3 py-1.5 text-xs font-semibold transition ${
                days === d
                  ? "bg-white text-[var(--brand-primary)] shadow-xs"
                  : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
              }`}
            >
              Last {d}d
            </button>
          ))}
        </div>
        <div className="flex flex-wrap gap-2">
          <CsvLink kind="users" label="Users CSV" />
          <CsvLink kind="usage" days={days} label="AI Spend CSV" />
          <CsvLink kind="subscriptions" label="Subscriptions CSV" />
        </div>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat icon="users" label="Registered doctors" value={m.doctors} tone="teal" hint={`${m.active_users} active · ${m.tenants} practices`} />
        <Stat icon="card" label="Trial vs Paid" value={`${m.trial_users} / ${m.paid_users}`} tone="cyan" hint={`${m.conversion_rate_pct}% paid conversion`} />
        <Stat icon="alert" label="Expired / Expiring 7d" value={`${m.expired_subscriptions} / ${m.expiring_soon_7d}`} tone={m.expiring_soon_7d > 0 ? "amber" : "slate"} hint="Subscriptions needing renewal" />
        <Stat icon="receipt" label="Monthly recurring revenue" value={formatMrr(m.monthly_recurring_revenue)} tone="emerald" hint={`Collected (${days}d): ${formatMrr(m.revenue_collected)}`} />
        <Stat icon="image" label="Total posts generated" value={m.posts_total} tone="teal" hint={`${m.posts_published} published · ${m.posts_awaiting_approval} pending`} />
        <Stat icon="cpu" label={`AI tokens (${days}d)`} value={m.total_tokens_window.toLocaleString()} tone="indigo" hint={`Cache hits saved: ${m.research_cache_hits}`} />
        <Stat icon="cpu" label={`AI spend (${days}d)`} value={usd(m.total_ai_cost_window_usd)} tone="amber" hint={`Avg/post: ${usd(m.avg_cost_per_post_usd)} · Avg/user: ${usd(m.avg_cost_per_user_usd)}`} />
        <Stat
          icon="shield"
          label="Avg generation & alerts"
          value={m.avg_generation_ms ? `${Math.max(1, Math.round(m.avg_generation_ms / 1000))}s` : "—"}
          tone={m.posts_with_problems > 0 ? "rose" : "emerald"}
          hint={`${m.posts_with_problems} post issues · ${m.high_safety_flags_30_days} high flags`}
        />
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Subscription breakdown" description="Current status across all practices" aside={<a href="#subscriptions" className="text-xs font-semibold text-[var(--brand-primary)] hover:underline">Manage →</a>}>
          <ul className="divide-y divide-[var(--border-subtle)] text-sm">
            {[
              ["Active trial accounts", m.trial_users, "amber" as Tone],
              ["Active paid subscriptions", m.paid_users, "emerald" as Tone],
              ["Expiring in next 7 days", m.expiring_soon_7d, "cyan" as Tone],
              ["Expired subscriptions", m.expired_subscriptions, "red" as Tone],
              ["Open invoices awaiting payment", m.invoices_awaiting_payment, "slate" as Tone],
            ].map(([label, val, tone]) => (
              <li key={label as string} className="flex items-center justify-between py-2.5">
                <span className="text-[var(--text-secondary)]">{label as string}</span>
                <Badge tone={tone as Tone}>{val as number}</Badge>
              </li>
            ))}
          </ul>
        </Card>

        <Card
          title="AI spend this month"
          description="Actual provider token counts priced via AI_PRICES"
          aside={<a href="#usage" className="text-xs font-semibold text-[var(--brand-primary)] hover:underline">Full token analytics →</a>}
        >
          <p className="mb-3 text-sm text-[var(--text-secondary)]">
            Month-to-date estimate:{" "}
            <strong className="font-semibold text-[var(--text-primary)] tabular-nums">
              {usd(m.ai_usage_this_month.estimated_total_usd)}
            </strong>
          </p>
          {m.ai_usage_this_month.rows.length === 0 ? (
            <p className="py-4 text-sm text-[var(--text-muted)]">No AI calls recorded this month yet.</p>
          ) : (
            <UsageTable rows={m.ai_usage_this_month.rows} />
          )}
        </Card>
      </div>
    </>
  );
}

/* --- 2. Doctors & Users Management ----------------------------------------------- */

function UsersSection({ canWrite, isSuper }: { canWrite: boolean; isSuper: boolean }) {
  const [q, setQ] = useState("");
  const [tier, setTier] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const params = new URLSearchParams();
  if (q.trim()) params.set("q", q.trim());
  if (tier) params.set("tier", tier);
  if (statusFilter) params.set("status", statusFilter);

  const { data, reload, error } = useLoad<{ items: AdminUserRow[]; total: number }>(`/admin/users?${params.toString()}`);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<AdminUserDetail | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const { busy, error: actionError, run } = useAction();

  const inspect = async (userId: string) => {
    if (selectedId === userId) {
      setSelectedId(null);
      setDetail(null);
      return;
    }
    setSelectedId(userId);
    setLoadingDetail(true);
    try {
      const res = await api<AdminUserDetail>(`/admin/users/${userId}`);
      setDetail(res);
    } finally {
      setLoadingDetail(false);
    }
  };

  const changeStatus = (userId: string, action: "activate" | "deactivate" | "suspend") => {
    if (action !== "activate" && !window.confirm(`Are you sure you want to ${action} this account? Active sessions will be revoked immediately.`)) {
      return;
    }
    run(async () => {
      await api(`/admin/users/${userId}/status`, { json: { action } });
      await reload();
      if (selectedId === userId) {
        setDetail(await api<AdminUserDetail>(`/admin/users/${userId}`));
      }
    });
  };

  const changeRole = (userId: string, admin_role: "super_admin" | "admin" | "support_ops") => {
    run(async () => {
      await api(`/admin/users/${userId}/admin-role`, { json: { admin_role } });
      await reload();
      if (selectedId === userId) {
        setDetail(await api<AdminUserDetail>(`/admin/users/${userId}`));
      }
    });
  };

  return (
    <>
      <Card>
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2.5">
            <input
              type="search"
              placeholder="Search name, clinic, email, or mobile…"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              className={`${inputClass} w-64 py-2 text-sm`}
            />
            <select value={tier} onChange={(e) => setTier(e.target.value)} className={`${inputClass} !w-auto py-2 text-sm`}>
              <option value="">All tiers</option>
              <option value="trial">Trial</option>
              <option value="paid">Paid</option>
              <option value="expired">Expired</option>
              <option value="flagged">Flagged / suspicious</option>
              <option value="admin">Platform admins</option>
            </select>
            <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} className={`${inputClass} !w-auto py-2 text-sm`}>
              <option value="">All account statuses</option>
              <option value="active">Active</option>
              <option value="deactivated">Deactivated</option>
              <option value="suspended">Suspended</option>
            </select>
          </div>
          <CsvLink kind="users" label="Export Users CSV" />
        </div>

        <Notice>{error || actionError}</Notice>
        {!data && !error && <LoadingState label="Loading registered doctors…" />}

        {data && (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-[var(--border-subtle)] text-xs font-semibold uppercase tracking-wide text-[var(--text-muted)]">
                <tr>
                  <th className="py-2.5 pe-4">Doctor / Contact</th>
                  <th className="py-2.5 pe-4">Plan & Tier</th>
                  <th className="py-2.5 pe-4">Status</th>
                  <th className="py-2.5 pe-4 text-right">Posts</th>
                  <th className="py-2.5 pe-4 text-right">Tokens</th>
                  <th className="py-2.5 pe-4 text-right">AI Cost</th>
                  <th className="py-2.5 pe-4">Registered</th>
                  <th className="py-2.5 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-subtle)]">
                {data.items.map((u) => (
                  <tr key={u.id} className="hover:bg-[var(--bg-canvas)]">
                    <td className="py-3 pe-4">
                      <p className="font-semibold text-[var(--text-primary)]">{u.display_name}</p>
                      <p className="text-xs text-[var(--text-muted)]">
                        {u.email || "—"} {u.phone ? `· ${u.phone}` : ""}
                      </p>
                      {u.abuse_flags && u.abuse_flags.length > 0 && (
                        <div className="mt-1 flex flex-wrap gap-1">
                          {u.abuse_flags.map((flag) => (
                            <Badge key={flag} tone={flag.startsWith("Shared") ? "rose" : "amber"}>
                              {flag}
                            </Badge>
                          ))}
                        </div>
                      )}
                    </td>
                    <td className="py-3 pe-4">
                      {u.role === "platform_admin" ? (
                        <Badge tone="teal">{ROLE_BADGE[u.admin_role ?? "super_admin"]?.label ?? "Admin"}</Badge>
                      ) : (
                        <div className="flex flex-wrap items-center gap-1.5">
                          <Badge tone={u.is_trial ? "amber" : "emerald"}>{u.is_trial ? "Trial" : "Paid"}</Badge>
                          <span className="text-xs text-[var(--text-secondary)]">{u.plan_name ?? "—"}</span>
                        </div>
                      )}
                    </td>
                    <td className="py-3 pe-4">
                      <Badge tone={STATUS_TONE[u.account_status] ?? "slate"}>{pretty(u.account_status)}</Badge>
                    </td>
                    <td className="py-3 pe-4 text-right tabular-nums text-[var(--text-secondary)]">{u.posts_generated}</td>
                    <td className="py-3 pe-4 text-right tabular-nums text-[var(--text-secondary)]">{u.total_tokens.toLocaleString()}</td>
                    <td className="py-3 pe-4 text-right font-semibold tabular-nums text-[var(--text-primary)]">{usd(u.estimated_cost_usd)}</td>
                    <td className="py-3 pe-4 text-xs text-[var(--text-muted)]">{day(u.created_at)}</td>
                    <td className="py-3 text-right">
                      <div className="flex justify-end gap-1.5">
                        <button type="button" className={quietButtonClass} onClick={() => inspect(u.id)}>
                          {selectedId === u.id ? "Close" : "Inspect"}
                        </button>
                        {canWrite && u.role !== "platform_admin" && (
                          u.account_status === "active" ? (
                            <button
                              type="button"
                              className={dangerButtonClass}
                              disabled={busy}
                              onClick={() => changeStatus(u.id, "suspend")}
                            >
                              Suspend
                            </button>
                          ) : (
                            <button
                              type="button"
                              className={approveButtonClass}
                              disabled={busy}
                              onClick={() => changeStatus(u.id, "activate")}
                            >
                              Activate
                            </button>
                          )
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {data.items.length === 0 && <p className="py-8 text-center text-sm text-[var(--text-muted)]">No matching users found.</p>}
          </div>
        )}
      </Card>

      {loadingDetail && <LoadingState label="Loading doctor activity and post history…" />}

      {detail && !loadingDetail && (
        <Card
          title={detail.display_name}
          description={`${detail.email ?? "No email"}${detail.phone ? ` · ${detail.phone}` : ""} · Joined ${day(detail.created_at)}`}
          aside={
            <div className="flex flex-wrap items-center gap-2">
              {canWrite && detail.role !== "platform_admin" && (
                <>
                  {detail.is_active && (
                    <button type="button" className={quietButtonClass} disabled={busy} onClick={() => changeStatus(detail.id, "deactivate")}>
                      Deactivate
                    </button>
                  )}
                  {detail.tenant_status !== "suspended" ? (
                    <button type="button" className={dangerButtonClass} disabled={busy} onClick={() => changeStatus(detail.id, "suspend")}>
                      Suspend clinic
                    </button>
                  ) : (
                    <button type="button" className={approveButtonClass} disabled={busy} onClick={() => changeStatus(detail.id, "activate")}>
                      Reactivate
                    </button>
                  )}
                </>
              )}
              {isSuper && detail.role === "platform_admin" && (
                <select
                  aria-label="Admin RBAC role"
                  value={detail.admin_role ?? "super_admin"}
                  disabled={busy}
                  onChange={(e) => changeRole(detail.id, e.target.value as "super_admin" | "admin" | "support_ops")}
                  className={`${inputClass} !w-auto py-1.5 text-xs`}
                >
                  <option value="super_admin">Super Admin</option>
                  <option value="admin">Admin</option>
                  <option value="support_ops">Support / Ops</option>
                </select>
              )}
            </div>
          }
        >
          {detail.subscription && (
            <div className="mb-5 grid gap-3 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3.5 text-xs sm:grid-cols-4">
              <div>
                <p className="text-[var(--text-muted)]">Plan</p>
                <p className="mt-0.5 font-semibold text-[var(--text-primary)]">{detail.subscription.plan_name}</p>
              </div>
              <div>
                <p className="text-[var(--text-muted)]">Status / Ends</p>
                <p className="mt-0.5 font-semibold text-[var(--text-primary)]">
                  {pretty(detail.subscription.status)} · {day(detail.subscription.period_end)}
                </p>
              </div>
              <div>
                <p className="text-[var(--text-muted)]">Post Quota</p>
                <p className="mt-0.5 font-semibold text-[var(--text-primary)] tabular-nums">
                  {detail.subscription.posts_used} / {detail.subscription.posts_limit} ({detail.subscription.posts_remaining} left)
                </p>
              </div>
              <div>
                <p className="text-[var(--text-muted)]">Revision Cap</p>
                <p className="mt-0.5 font-semibold text-[var(--text-primary)]">{detail.subscription.revisions_per_post} / post</p>
              </div>
            </div>
          )}

          <div className="grid gap-6 lg:grid-cols-2">
            <div>
              <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-[var(--text-muted)]">
                Post-generation history ({detail.posts.length})
              </h3>
              {detail.posts.length === 0 ? (
                <p className="text-sm text-[var(--text-muted)]">No posts generated yet.</p>
              ) : (
                <ul className="divide-y divide-[var(--border-subtle)] rounded-lg border border-[var(--border-subtle)] text-xs">
                  {detail.posts.map((p) => (
                    <li key={p.id} className="flex flex-col gap-1 px-3 py-2.5">
                      <div className="flex items-center justify-between gap-2">
                        <strong className="truncate text-[var(--text-primary)]">{p.title}</strong>
                        <Badge tone={p.status === "failed" ? "red" : p.status === "published" ? "emerald" : "teal"}>
                          {pretty(p.status)}
                        </Badge>
                      </div>
                      <p className="text-[var(--text-muted)] tabular-nums">
                        {day(p.created_at)} · {p.total_tokens.toLocaleString()} tokens ({p.input_tokens.toLocaleString()} in / {p.output_tokens.toLocaleString()} out) ·{" "}
                        <strong className="text-[var(--text-primary)]">{usd(p.estimated_cost_usd)}</strong> · {p.revisions} rev
                        {p.generation_ms ? ` · ${Math.max(1, Math.round(p.generation_ms / 1000))}s` : ""}
                      </p>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div className="flex flex-col gap-5">
              <div>
                <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-[var(--text-muted)]">AI usage by model</h3>
                {detail.usage_by_model.length === 0 ? (
                  <p className="text-sm text-[var(--text-muted)]">No AI calls recorded.</p>
                ) : (
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-[var(--border-subtle)] text-[var(--text-muted)]">
                      <tr>
                        <th className="py-1.5 pe-3">Model</th>
                        <th className="py-1.5 pe-3 text-right">Calls</th>
                        <th className="py-1.5 pe-3 text-right">Tokens</th>
                        <th className="py-1.5 text-right">Cost</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[var(--border-subtle)]">
                      {detail.usage_by_model.map((m) => (
                        <tr key={m.model}>
                          <td className="py-2 pe-3 font-medium text-[var(--text-primary)]">{m.model}</td>
                          <td className="py-2 pe-3 text-right tabular-nums">{m.calls}</td>
                          <td className="py-2 pe-3 text-right tabular-nums">{m.total_tokens.toLocaleString()}</td>
                          <td className="py-2 text-right font-semibold tabular-nums">{usd(m.estimated_cost_usd)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>

              <div>
                <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-[var(--text-muted)]">Recent activity</h3>
                <ul className="max-h-48 divide-y divide-[var(--border-subtle)] overflow-y-auto rounded-lg border border-[var(--border-subtle)] text-xs">
                  {detail.activity.slice(0, 15).map((ev, i) => (
                    <li key={i} className="flex items-center justify-between gap-2 px-3 py-2">
                      <span className="font-medium text-[var(--text-primary)]">{ev.action}</span>
                      <span className="text-[var(--text-muted)]">{dt(ev.created_at)}</span>
                    </li>
                  ))}
                  {detail.activity.length === 0 && <li className="px-3 py-3 text-[var(--text-muted)]">No activity recorded yet.</li>}
                </ul>
              </div>
            </div>
          </div>
        </Card>
      )}
    </>
  );
}

/* --- 3. Subscription Management -------------------------------------------------- */

function SubscriptionsSection({ canWrite }: { canWrite: boolean }) {
  const [status, setStatus] = useState("");
  const [expiringOnly, setExpiringOnly] = useState(false);
  const [q, setQ] = useState("");
  const params = new URLSearchParams();
  if (status) params.set("status", status);
  if (expiringOnly) params.set("expiring_days", "7");
  if (q.trim()) params.set("q", q.trim());

  const { data: subs, reload, error } = useLoad<AdminSubscriptionRow[]>(`/admin/subscriptions?${params.toString()}`);
  const { data: plans } = useLoad<Plan[]>("/admin/plans");
  const { busy, error: actionError, run } = useAction();

  const [editing, setEditing] = useState<AdminSubscriptionRow | null>(null);
  const [targetPlan, setTargetPlan] = useState("professional");
  const [targetCycle, setTargetCycle] = useState<"monthly" | "annual">("monthly");
  const [extendDays, setExtendDays] = useState("30");
  const [note, setNote] = useState("");
  const [history, setHistory] = useState<SubHistory | null>(null);
  const [message, setMessage] = useState("");

  const openManage = async (row: AdminSubscriptionRow) => {
    setEditing(row);
    setTargetPlan(row.plan_code);
    setTargetCycle((row.cycle as "monthly" | "annual") || "monthly");
    setNote("");
    setMessage("");
    setHistory(await api<SubHistory>(`/admin/subscriptions/${row.tenant_id}/history`));
  };

  const applyAction = (action: "change_plan" | "extend" | "activate" | "deactivate") => {
    if (!editing) return;
    run(async () => {
      await api(`/admin/subscriptions/${editing.tenant_id}/manage`, {
        json: {
          action,
          plan_code: action === "change_plan" ? targetPlan : undefined,
          cycle: action === "change_plan" ? targetCycle : undefined,
          extend_days: action === "extend" ? Number(extendDays) || 30 : undefined,
          note: note.trim() || undefined,
        },
      });
      setMessage(`Subscription updated (${pretty(action)}).`);
      await reload();
      setHistory(await api<SubHistory>(`/admin/subscriptions/${editing.tenant_id}/history`));
    });
  };

  return (
    <>
      <Card>
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2.5">
            <input
              type="search"
              placeholder="Search doctor, email, or plan…"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              className={`${inputClass} w-60 py-2 text-sm`}
            />
            <select value={status} onChange={(e) => setStatus(e.target.value)} className={`${inputClass} !w-auto py-2 text-sm`}>
              <option value="">All statuses</option>
              <option value="trialing">Trialing</option>
              <option value="active">Active paid</option>
              <option value="expired">Expired</option>
              <option value="cancelled">Deactivated</option>
            </select>
            <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-xs font-medium text-[var(--text-primary)]">
              <input type="checkbox" className="accent-[#0d6e7a]" checked={expiringOnly} onChange={(e) => setExpiringOnly(e.target.checked)} />
              Expiring within 7 days
            </label>
          </div>
          <CsvLink kind="subscriptions" label="Export Subscriptions CSV" />
        </div>

        <Notice>{error || actionError}</Notice>
        {message && <Notice kind="info">{message}</Notice>}
        {!subs && !error && <LoadingState label="Loading subscriptions…" />}

        {subs && (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-[var(--border-subtle)] text-xs font-semibold uppercase tracking-wide text-[var(--text-muted)]">
                <tr>
                  <th className="py-2.5 pe-4">Doctor / Practice</th>
                  <th className="py-2.5 pe-4">Plan</th>
                  <th className="py-2.5 pe-4">Status</th>
                  <th className="py-2.5 pe-4">Start → Expiry</th>
                  <th className="py-2.5 pe-4 text-right">Quota</th>
                  <th className="py-2.5 pe-4 text-right">Total Paid</th>
                  <th className="py-2.5 text-right">Manage</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-subtle)]">
                {subs.map((s) => (
                  <tr key={s.tenant_id} className="hover:bg-[var(--bg-canvas)]">
                    <td className="py-3 pe-4">
                      <p className="font-semibold text-[var(--text-primary)]">{s.doctor_name}</p>
                      <p className="text-xs text-[var(--text-muted)]">{s.email || s.phone || "—"}</p>
                    </td>
                    <td className="py-3 pe-4">
                      <span className="font-medium text-[var(--text-primary)]">{s.plan_name}</span>
                      {s.cycle && <span className="ml-1 text-xs text-[var(--text-muted)]">({s.cycle})</span>}
                    </td>
                    <td className="py-3 pe-4">
                      <Badge tone={STATUS_TONE[s.status] ?? "slate"}>{pretty(s.status)}</Badge>
                    </td>
                    <td className="py-3 pe-4 text-xs text-[var(--text-secondary)] tabular-nums">
                      {day(s.period_start)} → {day(s.period_end)}
                      <span className={`ml-1.5 font-semibold ${s.days_remaining <= 7 ? "text-[var(--brand-accent)]" : "text-[var(--text-muted)]"}`}>
                        ({s.days_remaining >= 0 ? `${s.days_remaining}d left` : `${Math.abs(s.days_remaining)}d ago`})
                      </span>
                    </td>
                    <td className="py-3 pe-4 text-right tabular-nums text-[var(--text-secondary)]">
                      {s.posts_used} / {s.posts_limit}
                    </td>
                    <td className="py-3 pe-4 text-right tabular-nums font-medium text-[var(--text-primary)]">
                      {s.total_paid > 0 ? s.total_paid.toLocaleString() : "—"}
                    </td>
                    <td className="py-3 text-right">
                      <button type="button" className={quietButtonClass} onClick={() => openManage(s)}>
                        {editing?.tenant_id === s.tenant_id ? "Selected" : "Manage"}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {subs.length === 0 && <p className="py-8 text-center text-sm text-[var(--text-muted)]">No matching subscriptions.</p>}
          </div>
        )}
      </Card>

      {editing && (
        <Card
          title={`Manage subscription — ${editing.doctor_name}`}
          description={`Current: ${editing.plan_name} (${pretty(editing.status)}) · ends ${day(editing.period_end)}`}
          aside={
            <button type="button" className={quietButtonClass} onClick={() => setEditing(null)}>
              Close
            </button>
          }
        >
          {canWrite ? (
            <div className="mb-6 grid gap-4 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-4 lg:grid-cols-2">
              <div className="flex flex-col gap-3">
                <p className="text-xs font-semibold uppercase tracking-wide text-[var(--text-muted)]">Upgrade / Downgrade Plan</p>
                <div className="flex flex-wrap gap-2">
                  <select value={targetPlan} onChange={(e) => setTargetPlan(e.target.value)} className={`${inputClass} !w-auto py-2 text-sm`}>
                    {(plans ?? []).map((p) => (
                      <option key={p.code} value={p.code}>
                        {p.name} ({p.code})
                      </option>
                    ))}
                  </select>
                  <select value={targetCycle} onChange={(e) => setTargetCycle(e.target.value as "monthly" | "annual")} className={`${inputClass} !w-auto py-2 text-sm`}>
                    <option value="monthly">Monthly (30d)</option>
                    <option value="annual">Annual (365d)</option>
                  </select>
                  <button type="button" className={buttonClass} disabled={busy} onClick={() => applyAction("change_plan")}>
                    {busy ? "Applying…" : "Assign plan"}
                  </button>
                </div>
              </div>

              <div className="flex flex-col gap-3">
                <p className="text-xs font-semibold uppercase tracking-wide text-[var(--text-muted)]">Extend / Status Controls</p>
                <div className="flex flex-wrap items-center gap-2">
                  <input
                    type="number"
                    min={1}
                    max={365}
                    value={extendDays}
                    onChange={(e) => setExtendDays(e.target.value)}
                    className={`${inputClass} !w-24 py-2 text-sm`}
                  />
                  <button type="button" className={approveButtonClass} disabled={busy} onClick={() => applyAction("extend")}>
                    Extend days
                  </button>
                  <button type="button" className={quietButtonClass} disabled={busy} onClick={() => applyAction("activate")}>
                    Activate
                  </button>
                  <button type="button" className={dangerButtonClass} disabled={busy} onClick={() => applyAction("deactivate")}>
                    Deactivate
                  </button>
                </div>
              </div>

              <input
                value={note}
                onChange={(e) => setNote(e.target.value)}
                placeholder="Optional admin note recorded in subscription audit history…"
                className={`${inputClass} lg:col-span-2`}
              />
            </div>
          ) : (
            <Notice kind="info">Support / Ops accounts have read-only access. Contact an Admin to modify subscriptions.</Notice>
          )}

          {history && (
            <div className="grid gap-6 lg:grid-cols-2">
              <div>
                <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-[var(--text-muted)]">Subscription events</h3>
                <ul className="divide-y divide-[var(--border-subtle)] rounded-lg border border-[var(--border-subtle)] text-xs">
                  {history.events.map((ev) => (
                    <li key={ev.id} className="flex items-center justify-between gap-2 px-3 py-2">
                      <span>
                        <strong className="text-[var(--text-primary)]">{pretty(ev.event)}</strong>
                        {ev.to_plan ? ` → ${ev.to_plan}` : ""}
                        {ev.note ? ` · ${ev.note}` : ""}
                      </span>
                      <span className="text-[var(--text-muted)]">{dt(ev.created_at)}</span>
                    </li>
                  ))}
                  {history.events.length === 0 && <li className="px-3 py-3 text-[var(--text-muted)]">No events yet.</li>}
                </ul>
              </div>
              <div>
                <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-[var(--text-muted)]">Payment history</h3>
                <ul className="divide-y divide-[var(--border-subtle)] rounded-lg border border-[var(--border-subtle)] text-xs">
                  {history.payments.map((p) => (
                    <li key={p.id} className="flex items-center justify-between gap-2 px-3 py-2">
                      <span>
                        <strong className="text-[var(--text-primary)]">{p.invoice_number}</strong> · {p.plan} ·{" "}
                        {p.amount.toLocaleString()} {p.currency}
                      </span>
                      <span className="text-[var(--text-muted)]">{day(p.received_on)}</span>
                    </li>
                  ))}
                  {history.payments.length === 0 && <li className="px-3 py-3 text-[var(--text-muted)]">No recorded payments yet.</li>}
                </ul>
              </div>
            </div>
          )}
        </Card>
      )}
    </>
  );
}

/* --- 4. AI Token & Cost Monitoring ----------------------------------------------- */

function UsageSection() {
  const [days, setDays] = useState(30);
  const [period, setPeriod] = useState<"daily" | "weekly" | "monthly">("daily");
  const { data: u, error } = useLoad<UsageReport>(`/admin/usage?days=${days}&period=${period}`);
  if (!u) return error ? <Notice>{error}</Notice> : <LoadingState label="Loading AI token and cost analytics…" />;

  const peakCost = Math.max(...u.series.map((d) => d.estimated_cost_usd), 0.001);

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex gap-1 rounded-lg bg-[var(--bg-subtle)] p-1">
            {(["daily", "weekly", "monthly"] as const).map((p) => (
              <button
                key={p}
                type="button"
                onClick={() => setPeriod(p)}
                className={`rounded-md px-3 py-1.5 text-xs font-semibold transition ${
                  period === p
                    ? "bg-white text-[var(--brand-primary)] shadow-xs"
                    : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                }`}
              >
                {pretty(p)}
              </button>
            ))}
          </div>
          <div className="inline-flex gap-1 rounded-lg bg-[var(--bg-subtle)] p-1">
            {[7, 30, 90, 365].map((d) => (
              <button
                key={d}
                type="button"
                onClick={() => setDays(d)}
                className={`rounded-md px-3 py-1.5 text-xs font-semibold transition ${
                  days === d
                    ? "bg-white text-[var(--brand-primary)] shadow-xs"
                    : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                }`}
              >
                {d}d
              </button>
            ))}
          </div>
        </div>
        <CsvLink kind="usage" days={days} label="Export AI Usage CSV" />
      </div>

      <Card title="AI cost optimization & provider routing">
        <div className="grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-5">
          <div>
            <p className="text-xs text-[var(--text-muted)]">Provider key</p>
            <p className="mt-0.5 font-semibold text-[var(--text-primary)]">
              {u.provider.key_configured ? `Active (…${u.provider.key_ending ?? "set"})` : "Not configured"}
            </p>
          </div>
          <div>
            <p className="text-xs text-[var(--text-muted)]">Primary model (writing / fallback)</p>
            <p className="mt-0.5 font-semibold text-[var(--text-primary)]">{u.provider.text_model}</p>
          </div>
          <div>
            <p className="text-xs text-[var(--text-muted)]">Fast model (research/translate/safety)</p>
            <p className="mt-0.5 font-semibold text-[var(--brand-primary)]">{u.provider.fast_model}</p>
          </div>
          <div>
            <p className="text-xs text-[var(--text-muted)]">Image model & quality</p>
            <p className="mt-0.5 font-semibold text-[var(--text-primary)]">
              {u.provider.image_model} ({u.provider.image_quality})
            </p>
          </div>
          <div>
            <p className="text-xs text-[var(--text-muted)]">Research cache</p>
            <p className="mt-0.5 font-semibold text-[var(--brand-secondary)]">
              {u.cache_stats.entries} topics · {u.cache_stats.total_hits} hits saved
            </p>
          </div>
        </div>
      </Card>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat icon="cpu" label={`Total tokens (${days}d)`} value={u.window.total_tokens.toLocaleString()} tone="indigo" hint={`${u.window.input_tokens.toLocaleString()} in · ${u.window.output_tokens.toLocaleString()} out`} />
        <Stat icon="receipt" label={`Estimated AI spend (${days}d)`} value={usd(u.window.estimated_total_usd)} tone="amber" hint={`${u.window.calls.toLocaleString()} API calls`} />
        <Stat icon="image" label="Avg cost per post" value={usd(u.window.avg_cost_per_post_usd)} tone="teal" hint={`${u.window.posts} posts · ${u.window.avg_generation_ms ? `${Math.round(u.window.avg_generation_ms / 1000)}s avg` : "—"}`} />
        <Stat icon="users" label="Avg cost per doctor" value={usd(u.window.avg_cost_per_user_usd)} tone="cyan" hint={`${u.window.active_users} active doctors in window`} />
      </div>

      <Card title={`AI spend & tokens (${pretty(period)}, last ${days} days)`}>
        {u.series.length === 0 ? (
          <p className="py-6 text-sm text-[var(--text-muted)]">No AI calls in this date range.</p>
        ) : (
          <ul className="flex flex-col gap-2 text-xs">
            {u.series.map((row) => (
              <li key={row.date} className="grid grid-cols-[6.5rem_1fr_9rem] items-center gap-3">
                <span className="font-medium text-[var(--text-secondary)] tabular-nums">{row.date}</span>
                <div className="h-2.5 overflow-hidden rounded-full bg-[var(--bg-subtle)]">
                  <div
                    className="h-full rounded-full bg-[var(--brand-primary)]"
                    style={{ width: `${Math.max(2, (row.estimated_cost_usd / peakCost) * 100)}%` }}
                  />
                </div>
                <span className="text-right font-semibold text-[var(--text-primary)] tabular-nums">
                  {usd(row.estimated_cost_usd)} · {row.tokens.toLocaleString()} tok
                </span>
              </li>
            ))}
          </ul>
        )}
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Cost & latency by model">
          {u.by_model.length === 0 ? (
            <p className="py-4 text-sm text-[var(--text-muted)]">No model usage yet.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-[var(--border-subtle)] text-[var(--text-muted)]">
                  <tr>
                    <th className="py-2 pe-3">Model</th>
                    <th className="py-2 pe-3 text-right">Calls</th>
                    <th className="py-2 pe-3 text-right">Tokens</th>
                    <th className="py-2 pe-3 text-right">Avg Time</th>
                    <th className="py-2 text-right">Est. Cost</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border-subtle)]">
                  {u.by_model.map((m) => (
                    <tr key={m.model}>
                      <td className="py-2 pe-3 font-semibold text-[var(--text-primary)]">{m.model}</td>
                      <td className="py-2 pe-3 text-right tabular-nums">{m.calls}</td>
                      <td className="py-2 pe-3 text-right tabular-nums">{m.total_tokens.toLocaleString()}</td>
                      <td className="py-2 pe-3 text-right tabular-nums">{m.avg_duration_ms ? `${(m.avg_duration_ms / 1000).toFixed(1)}s` : "—"}</td>
                      <td className="py-2 text-right font-semibold tabular-nums">{usd(m.estimated_cost_usd)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>

        <Card title="Most expensive workflows">
          {u.by_workflow.length === 0 ? (
            <p className="py-4 text-sm text-[var(--text-muted)]">No workflow data yet.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-[var(--border-subtle)] text-[var(--text-muted)]">
                  <tr>
                    <th className="py-2 pe-3">Workflow step</th>
                    <th className="py-2 pe-3 text-right">Calls</th>
                    <th className="py-2 pe-3 text-right">Tokens</th>
                    <th className="py-2 pe-3 text-right">Avg Time</th>
                    <th className="py-2 text-right">Est. Cost</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border-subtle)]">
                  {u.by_workflow.map((w) => (
                    <tr key={w.kind}>
                      <td className="py-2 pe-3 font-semibold text-[var(--text-primary)]">{pretty(w.kind)}</td>
                      <td className="py-2 pe-3 text-right tabular-nums">{w.calls}</td>
                      <td className="py-2 pe-3 text-right tabular-nums">{w.total_tokens.toLocaleString()}</td>
                      <td className="py-2 pe-3 text-right tabular-nums">{w.avg_duration_ms ? `${(w.avg_duration_ms / 1000).toFixed(1)}s` : "—"}</td>
                      <td className="py-2 text-right font-semibold tabular-nums">{usd(w.estimated_cost_usd)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      </div>

      <Card title="Per-doctor token consumption & cost" description="Sorted by highest AI spend in selected timeframe">
        {u.top_users.length === 0 ? (
          <p className="py-4 text-sm text-[var(--text-muted)]">No doctor AI consumption in this window.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-[var(--border-subtle)] text-xs font-semibold uppercase tracking-wide text-[var(--text-muted)]">
                <tr>
                  <th className="py-2 pe-4">Doctor</th>
                  <th className="py-2 pe-4">Plan</th>
                  <th className="py-2 pe-4 text-right">Posts / Rev</th>
                  <th className="py-2 pe-4 text-right">Input Tok</th>
                  <th className="py-2 pe-4 text-right">Output Tok</th>
                  <th className="py-2 pe-4 text-right">Cost / Post</th>
                  <th className="py-2 text-right">Total Cost</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-subtle)]">
                {u.top_users.map((row) => (
                  <tr key={row.tenant_id}>
                    <td className="py-2.5 pe-4">
                      <p className="font-semibold text-[var(--text-primary)]">{row.display_name}</p>
                      <p className="text-xs text-[var(--text-muted)]">{row.email || row.phone || "—"}</p>
                    </td>
                    <td className="py-2.5 pe-4">
                      <Badge tone={row.plan === "trial" ? "amber" : "emerald"}>{pretty(row.plan)}</Badge>
                    </td>
                    <td className="py-2.5 pe-4 text-right tabular-nums text-[var(--text-secondary)]">
                      {row.posts} / {row.revisions}
                    </td>
                    <td className="py-2.5 pe-4 text-right tabular-nums text-[var(--text-secondary)]">{row.input_tokens.toLocaleString()}</td>
                    <td className="py-2.5 pe-4 text-right tabular-nums text-[var(--text-secondary)]">{row.output_tokens.toLocaleString()}</td>
                    <td className="py-2.5 pe-4 text-right tabular-nums text-[var(--text-secondary)]">{usd(row.avg_cost_per_post_usd)}</td>
                    <td className="py-2.5 text-right font-semibold tabular-nums text-[var(--text-primary)]">{usd(row.estimated_cost_usd)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </>
  );
}

function UsageTable({ rows }: { rows: UsageRows["rows"] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-xs">
        <thead className="border-b border-[var(--border-subtle)] text-[var(--text-muted)]">
          <tr>
            <th className="py-1.5 pe-3">Step</th>
            <th className="py-1.5 pe-3">Model</th>
            <th className="py-1.5 pe-3 text-right">Calls</th>
            <th className="py-1.5 pe-3 text-right">Tokens</th>
            <th className="py-1.5 text-right">Cost</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-[var(--border-subtle)]">
          {rows.map((r) => (
            <tr key={`${r.kind}-${r.model}`}>
              <td className="py-2 pe-3 font-medium text-[var(--text-primary)]">{pretty(r.kind)}</td>
              <td className="py-2 pe-3 text-[var(--text-secondary)]">{r.model}</td>
              <td className="py-2 pe-3 text-right tabular-nums">{r.calls}</td>
              <td className="py-2 pe-3 text-right tabular-nums">{(r.input_tokens + r.output_tokens).toLocaleString()}</td>
              <td className="py-2 text-right font-semibold tabular-nums">{usd(r.estimated_cost_usd)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/* --- 5. Plans & Pricing (Super Admin) -------------------------------------------- */

const BLENDED_AI_COST_USD_PER_POST = 0.045; // Measured $0.0272 base + safety buffer for revisions & fallback
const PKR_PER_USD = 280;

function planMargin(posts: number, monthlyPrice: number, currency: string) {
  const estAiUsd = posts * BLENDED_AI_COST_USD_PER_POST;
  const isPkr = currency.toUpperCase() === "PKR";
  const revUsd = isPkr ? monthlyPrice / PKR_PER_USD : monthlyPrice;
  const marginPct = revUsd > 0 ? Math.max(0, ((revUsd - estAiUsd) / revUsd) * 100) : 0;
  return {
    estAiUsd,
    estAiLocal: isPkr ? Math.round(estAiUsd * PKR_PER_USD) : Number(estAiUsd.toFixed(2)),
    marginPct,
  };
}

function Plans({ isSuper }: { isSuper: boolean }) {
  const { data: plans, reload, error } = useLoad<Plan[]>("/admin/plans");
  const { busy, error: actionError, run } = useAction();
  const [editing, setEditing] = useState<string | null>(null);
  const [form, setForm] = useState({
    code: "",
    name: "",
    currency: "PKR",
    monthly: "",
    annual: "",
    posts: "30",
    revisions: "5",
    accounts: "4",
    trial_days: "0",
    tagline: "",
    recommended: false,
    active: true,
  });

  if (!plans) return error ? <Notice>{error}</Notice> : <LoadingState label="Loading subscription plans…" />;

  const orderedPlans = [...plans].sort((a, b) => {
    if (a.code === "trial") return -1;
    if (b.code === "trial") return 1;
    return Number(a.prices.monthly ?? 0) - Number(b.prices.monthly ?? 0);
  });

  const startEdit = (p?: Plan) => {
    if (!p) {
      setEditing("__new__");
      setForm({
        code: "",
        name: "",
        currency: "PKR",
        monthly: "8900",
        annual: "89000",
        posts: "30",
        revisions: "5",
        accounts: "4",
        trial_days: "0",
        tagline: "",
        recommended: false,
        active: true,
      });
    } else {
      setEditing(p.code);
      setForm({
        code: p.code,
        name: p.name,
        currency: p.prices.currency ?? "PKR",
        monthly: p.prices.monthly ? String(p.prices.monthly) : "",
        annual: p.prices.annual ? String(p.prices.annual) : "",
        posts: String(p.limits.posts_per_month ?? 5),
        revisions: String(p.limits.revisions_per_post ?? (p.code === "trial" ? 2 : 5)),
        accounts: String(p.limits.social_accounts ?? 1),
        trial_days: String(p.trial_days ?? 0),
        tagline: typeof p.limits.tagline === "string" ? p.limits.tagline : "",
        recommended: Boolean(p.limits.recommended),
        active: p.active,
      });
    }
  };

  const save = () => {
    run(async () => {
      const prices: Record<string, unknown> = {};
      if (form.code !== "trial") {
        prices.currency = form.currency || "PKR";
        if (form.monthly) prices.monthly = Number(form.monthly);
        if (form.annual) prices.annual = Number(form.annual);
      }
      const limits: Record<string, unknown> = {
        posts_per_month: Number(form.posts) || 5,
        revisions_per_post: Number(form.revisions) || 2,
        social_accounts: Number(form.accounts) || 1,
        formats: ["single_image"],
        languages: ["en", "ur"],
      };
      if (form.tagline.trim()) limits.tagline = form.tagline.trim();
      if (form.recommended) limits.recommended = true;
      await api(`/admin/plans/${form.code.trim().toLowerCase()}`, {
        method: "PUT",
        json: {
          name: form.name.trim(),
          active: form.active,
          trial_days: Number(form.trial_days) || 0,
          prices,
          limits,
        },
      });
      setEditing(null);
      await reload();
    });
  };

  const previewMargin =
    form.code !== "trial" && Number(form.monthly) > 0
      ? planMargin(Number(form.posts) || 0, Number(form.monthly), form.currency || "PKR")
      : null;

  return (
    <>
      <Notice>{actionError}</Notice>
      {!isSuper && <Notice kind="info">Only Super Admins can create or edit subscription plans and pricing.</Notice>}

      <Card
        title="Subscription plans & unit economics"
        description="Profitability estimates use a conservative blended AI cost of $0.045 (~PKR 13) per verified bilingual poster including revisions."
        aside={
          isSuper && (
            <button type="button" className={buttonClass} onClick={() => startEdit()}>
              New plan
            </button>
          )
        }
      >
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {orderedPlans.map((p) => {
            const postsNum = Number(p.limits.posts_per_month ?? 0);
            const monthlyNum = Number(p.prices.monthly ?? 0);
            const currency = p.prices.currency ?? "PKR";
            const econ = p.code !== "trial" && monthlyNum > 0 ? planMargin(postsNum, monthlyNum, currency) : null;
            return (
              <div key={p.code} className="flex flex-col gap-2.5 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-4">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <h3 className="font-semibold text-[var(--text-primary)]">{p.name}</h3>
                    {Boolean(p.limits.recommended) && <Badge tone="teal">Popular</Badge>}
                  </div>
                  <Badge tone={p.active ? "emerald" : "slate"}>{p.active ? "Active" : "Off"}</Badge>
                </div>
                <p className="text-xs text-[var(--text-muted)]">
                  Code: <code>{p.code}</code> · {p.subscribers} subscriber(s)
                </p>
                <ul className="space-y-1 text-xs text-[var(--text-secondary)]">
                  <li>Quota: <strong>{postsNum}</strong> posts {p.code === "trial" ? "(lifetime)" : "/ month"}</li>
                  <li>Revisions: <strong>{String(p.limits.revisions_per_post ?? (p.code === "trial" ? 2 : 5))}</strong> / post</li>
                  <li>Social channels: <strong>{String(p.limits.social_accounts ?? 1)}</strong></li>
                  {p.code === "trial" ? (
                    <li>Trial duration: <strong>{p.trial_days} days</strong> · Max AI cost ~${(postsNum * BLENDED_AI_COST_USD_PER_POST).toFixed(2)}</li>
                  ) : (
                    <li>
                      Price: <strong>{monthlyNum ? `${currency} ${monthlyNum.toLocaleString()}/mo` : "Unpriced"}</strong>
                      {p.prices.annual ? ` · ${currency} ${Number(p.prices.annual).toLocaleString()}/yr` : ""}
                    </li>
                  )}
                </ul>
                {econ && (
                  <div className="mt-1 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--border-subtle)] bg-white px-3 py-2 text-[11px]">
                    <span className="text-[var(--text-secondary)]">
                      Max AI cost: <strong className="text-[var(--text-primary)]">{currency} {econ.estAiLocal.toLocaleString()}</strong> (~${econ.estAiUsd.toFixed(2)})
                    </span>
                    <Badge tone={econ.marginPct >= 80 ? "emerald" : econ.marginPct >= 60 ? "amber" : "rose"}>
                      {econ.marginPct.toFixed(1)}% margin
                    </Badge>
                  </div>
                )}
                {isSuper && (
                  <button type="button" className={`${quietButtonClass} mt-auto self-start`} onClick={() => startEdit(p)}>
                    Edit plan
                  </button>
                )}
              </div>
            );
          })}
        </div>
      </Card>

      {editing && isSuper && (
        <Card title={editing === "__new__" ? "Create plan" : `Edit plan: ${form.code}`}>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            <label className="flex flex-col gap-1 text-xs font-medium text-[var(--text-primary)]">
              Plan code
              <input disabled={editing !== "__new__"} value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} placeholder="starter" className={inputClass} />
            </label>
            <label className="flex flex-col gap-1 text-xs font-medium text-[var(--text-primary)]">
              Display name
              <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="Professional" className={inputClass} />
            </label>
            <label className="flex flex-col gap-1 text-xs font-medium text-[var(--text-primary)]">
              Posts limit ({form.code === "trial" ? "lifetime" : "per month"})
              <input type="number" min={0} value={form.posts} onChange={(e) => setForm({ ...form, posts: e.target.value })} className={inputClass} />
            </label>
            <label className="flex flex-col gap-1 text-xs font-medium text-[var(--text-primary)]">
              Revisions per post
              <input type="number" min={0} value={form.revisions} onChange={(e) => setForm({ ...form, revisions: e.target.value })} className={inputClass} />
            </label>
            <label className="flex flex-col gap-1 text-xs font-medium text-[var(--text-primary)]">
              Social accounts
              <input type="number" min={1} value={form.accounts} onChange={(e) => setForm({ ...form, accounts: e.target.value })} className={inputClass} />
            </label>
            {form.code === "trial" ? (
              <label className="flex flex-col gap-1 text-xs font-medium text-[var(--text-primary)]">
                Trial days
                <input type="number" min={1} max={365} value={form.trial_days} onChange={(e) => setForm({ ...form, trial_days: e.target.value })} className={inputClass} />
              </label>
            ) : (
              <>
                <label className="flex flex-col gap-1 text-xs font-medium text-[var(--text-primary)]">
                  Currency
                  <input value={form.currency} onChange={(e) => setForm({ ...form, currency: e.target.value })} placeholder="PKR" className={inputClass} />
                </label>
                <label className="flex flex-col gap-1 text-xs font-medium text-[var(--text-primary)]">
                  Monthly price
                  <input type="number" min={0} value={form.monthly} onChange={(e) => setForm({ ...form, monthly: e.target.value })} className={inputClass} />
                </label>
                <label className="flex flex-col gap-1 text-xs font-medium text-[var(--text-primary)]">
                  Annual price
                  <input type="number" min={0} value={form.annual} onChange={(e) => setForm({ ...form, annual: e.target.value })} className={inputClass} />
                </label>
                <label className="flex flex-col gap-1 text-xs font-medium text-[var(--text-primary)] sm:col-span-2 lg:col-span-3">
                  Tagline (shown on doctor pricing card)
                  <input value={form.tagline} onChange={(e) => setForm({ ...form, tagline: e.target.value })} placeholder="Best value for active specialists posting daily" className={inputClass} />
                </label>
              </>
            )}
          </div>
          {previewMargin && (
            <div className="mt-3 rounded-lg border border-[var(--brand-primary-border)] bg-[var(--brand-primary-soft)] px-3.5 py-2.5 text-xs text-[#0b4f58]">
              <strong>Live profitability preview:</strong> Max AI spend ~{form.currency} {previewMargin.estAiLocal.toLocaleString()}/mo (~${previewMargin.estAiUsd.toFixed(2)}) · Estimated AI gross margin <strong>{previewMargin.marginPct.toFixed(1)}%</strong>.
            </div>
          )}
          <div className="mt-3 flex flex-wrap gap-5">
            <label className="flex items-center gap-2 text-sm text-[var(--text-primary)]">
              <input type="checkbox" className="accent-[#0d6e7a]" checked={form.active} disabled={form.code === "trial"} onChange={(e) => setForm({ ...form, active: e.target.checked })} />
              Active and visible to doctors
            </label>
            {form.code !== "trial" && (
              <label className="flex items-center gap-2 text-sm text-[var(--text-primary)]">
                <input type="checkbox" className="accent-[#0d6e7a]" checked={form.recommended} onChange={(e) => setForm({ ...form, recommended: e.target.checked })} />
                Highlight as &ldquo;Most Popular&rdquo;
              </label>
            )}
          </div>
          <div className="mt-4 flex gap-2">
            <button type="button" className={buttonClass} disabled={busy || !form.code || !form.name} onClick={save}>
              {busy ? "Saving…" : "Save plan"}
            </button>
            <button type="button" className={quietButtonClass} onClick={() => setEditing(null)}>
              Cancel
            </button>
          </div>
        </Card>
      )}
    </>
  );
}

/* --- 6. Invoices & Payments ------------------------------------------------------ */

function Invoices({ canWrite }: { canWrite: boolean }) {
  const [status, setStatus] = useState("issued");
  const { data: invoices, reload, error } = useLoad<AdminInvoice[]>(`/admin/invoices${status ? `?status=${status}` : ""}`);
  const { busy, error: actionError, run } = useAction();
  const [paying, setPaying] = useState<AdminInvoice | null>(null);
  const [amount, setAmount] = useState("");
  const [ref, setRef] = useState("");
  const [dateVal, setDateVal] = useState(today());

  const pay = () => {
    if (!paying) return;
    run(async () => {
      await api(`/admin/invoices/${paying.id}/pay`, {
        json: { amount: Number(amount), reference: ref.trim() || null, received_on: dateVal },
      });
      setPaying(null);
      await reload();
    });
  };

  return (
    <Card>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="inline-flex gap-1 rounded-lg bg-[var(--bg-subtle)] p-1">
          {[
            ["issued", "Awaiting payment"],
            ["paid", "Paid"],
            ["cancelled", "Cancelled"],
            ["", "All"],
          ].map(([val, label]) => (
            <button
              key={label}
              type="button"
              onClick={() => setStatus(val)}
              className={`rounded-md px-3 py-1.5 text-xs font-semibold transition ${
                status === val ? "bg-white text-[var(--brand-primary)] shadow-xs" : "text-[var(--text-secondary)]"
              }`}
            >
              {label}
            </button>
          ))}
        </div>
        <CsvLink kind="invoices" label="Export Invoices CSV" />
      </div>

      <Notice>{error || actionError}</Notice>
      {!invoices && !error && <LoadingState label="Loading invoices…" />}

      {invoices && (
        <ul className="divide-y divide-[var(--border-subtle)] text-sm">
          {invoices.map((inv) => (
            <li key={inv.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
              <div>
                <p className="font-semibold text-[var(--text-primary)]">
                  {inv.number} · {inv.tenant}
                </p>
                <p className="text-xs text-[var(--text-muted)]">
                  {inv.plan} ({inv.cycle}) · <strong>{Number(inv.amount).toLocaleString()} {inv.currency}</strong> · due {day(inv.due_date)}
                </p>
              </div>
              <div className="flex items-center gap-2">
                <Badge tone={STATUS_TONE[inv.status] ?? "slate"}>{pretty(inv.status)}</Badge>
                {canWrite && inv.status === "issued" && (
                  <>
                    <button
                      type="button"
                      className={approveButtonClass}
                      disabled={busy}
                      onClick={() => {
                        setPaying(inv);
                        setAmount(inv.amount);
                        setRef("");
                        setDateVal(today());
                      }}
                    >
                      Record payment
                    </button>
                    <button
                      type="button"
                      className={dangerButtonClass}
                      disabled={busy}
                      onClick={() =>
                        run(async () => {
                          await api(`/admin/invoices/${inv.id}/cancel`, { method: "POST" });
                          await reload();
                        })
                      }
                    >
                      Cancel
                    </button>
                  </>
                )}
              </div>
            </li>
          ))}
          {invoices.length === 0 && <li className="py-8 text-center text-[var(--text-muted)]">No invoices in this status.</li>}
        </ul>
      )}

      {paying && (
        <div className="mt-4 rounded-xl border border-[var(--brand-primary-border)] bg-[var(--brand-primary-soft)] p-4">
          <p className="text-sm font-semibold text-[var(--text-primary)]">Record payment for {paying.number}</p>
          <div className="mt-3 grid gap-3 sm:grid-cols-3">
            <label className="flex flex-col gap-1 text-xs font-medium text-[var(--text-primary)]">
              Amount ({paying.currency})
              <input type="number" value={amount} onChange={(e) => setAmount(e.target.value)} className={inputClass} />
            </label>
            <label className="flex flex-col gap-1 text-xs font-medium text-[var(--text-primary)]">
              Bank reference
              <input value={ref} onChange={(e) => setRef(e.target.value)} placeholder="TXN-12345" className={inputClass} />
            </label>
            <label className="flex flex-col gap-1 text-xs font-medium text-[var(--text-primary)]">
              Received date
              <input type="date" max={today()} value={dateVal} onChange={(e) => setDateVal(e.target.value)} className={inputClass} />
            </label>
          </div>
          <div className="mt-3 flex gap-2">
            <button type="button" className={buttonClass} disabled={busy} onClick={pay}>
              {busy ? "Recording…" : "Confirm payment & activate"}
            </button>
            <button type="button" className={quietButtonClass} onClick={() => setPaying(null)}>
              Cancel
            </button>
          </div>
        </div>
      )}
    </Card>
  );
}

/* --- 7. Issues & Safety Flags ---------------------------------------------------- */

function IssuesSection() {
  const { data: issues, error } = useLoad<Issues>("/admin/issues");
  if (!issues) return error ? <Notice>{error}</Notice> : <LoadingState label="Loading issues & safety flags…" />;

  return (
    <div className="flex flex-col gap-6">
      <Card title={`Failed & stuck posts (${issues.posts.length})`}>
        {issues.posts.length === 0 ? (
          <p className="text-sm text-[var(--text-muted)]">No failed posts.</p>
        ) : (
          <ul className="divide-y divide-[var(--border-subtle)] text-sm">
            {issues.posts.map((p) => (
              <li key={p.id} className="py-2.5">
                <p className="font-semibold text-[var(--text-primary)]">
                  {p.title} <Badge tone="red">{pretty(p.status)}</Badge> · <span className="font-normal text-[var(--text-muted)]">{p.tenant}</span>
                </p>
                {p.error && <p className="mt-0.5 text-xs text-[var(--status-error)]">{p.error}</p>}
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Card title={`Failed social publishing (${issues.publishing.length})`}>
        {issues.publishing.length === 0 ? (
          <p className="text-sm text-[var(--text-muted)]">No failed publishing jobs.</p>
        ) : (
          <ul className="divide-y divide-[var(--border-subtle)] text-sm">
            {issues.publishing.map((j) => (
              <li key={j.id} className="py-2.5">
                <p className="font-semibold text-[var(--text-primary)]">
                  {pretty(j.platform)} ({j.account}) · {j.post} · <span className="font-normal text-[var(--text-muted)]">{j.tenant}</span>
                </p>
                {j.error && <p className="mt-0.5 text-xs text-[var(--status-error)]">{j.error}</p>}
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Card title={`High-severity safety flags (${issues.safety_flags.length})`}>
        {issues.safety_flags.length === 0 ? (
          <p className="text-sm text-[var(--text-muted)]">No high-severity clinical safety flags.</p>
        ) : (
          <ul className="divide-y divide-[var(--border-subtle)] text-sm">
            {issues.safety_flags.map((f, i) => (
              <li key={i} className="py-2.5">
                <p className="font-semibold text-[var(--text-primary)]">
                  <Badge tone="rose">{pretty(f.category)}</Badge> {f.post} · <span className="font-normal text-[var(--text-muted)]">{f.tenant}</span>
                </p>
                <p className="mt-0.5 text-xs text-[var(--text-secondary)]">{f.message}</p>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

/* --- 8. Audit Logs --------------------------------------------------------------- */

type AuditRow = {
  id: string;
  action: string;
  detail: Record<string, unknown> | null;
  created_at: string;
  actor: string;
  actor_role: string | null;
  tenant: string | null;
};

function AuditLogsSection() {
  const [q, setQ] = useState("");
  const [actionFilter, setActionFilter] = useState("");
  const params = new URLSearchParams();
  if (q.trim()) params.set("q", q.trim());
  if (actionFilter) params.set("action", actionFilter);
  const path = `/admin/audit-logs${params.toString() ? `?${params.toString()}` : ""}`;
  const { data: logs, reload, error } = useLoad<AuditRow[]>(path);

  return (
    <Card
      title="Security & administrative audit trail"
      description="Newest 100 events recorded across authentication, user management, subscriptions, plans, and payments."
      aside={
        <button type="button" className={quietButtonClass} onClick={reload}>
          Refresh
        </button>
      }
    >
      <div className="mb-4 flex flex-wrap gap-2">
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Search actor, tenant, or event…"
          className={`${inputClass} !w-64`}
        />
        <select value={actionFilter} onChange={(e) => setActionFilter(e.target.value)} className={`${inputClass} !w-52`}>
          <option value="">All event types</option>
          <option value="admin.login">Admin logins</option>
          <option value="admin.">All admin actions</option>
          <option value="superadmin.">Super Admin setup</option>
          <option value="payment">Payments</option>
          <option value="subscription">Subscriptions</option>
          <option value="whatsapp">WhatsApp events</option>
        </select>
      </div>

      <Notice>{error}</Notice>
      {!logs && !error && <LoadingState label="Loading audit trail…" />}

      {logs && logs.length === 0 && (
        <p className="py-6 text-center text-sm text-[var(--text-muted)]">No matching audit entries.</p>
      )}

      {logs && logs.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-[var(--border-subtle)] text-[11px] font-semibold uppercase tracking-wide text-[var(--text-muted)]">
              <tr>
                <th className="py-2.5 pe-4">Timestamp</th>
                <th className="py-2.5 pe-4">Action</th>
                <th className="py-2.5 pe-4">Actor</th>
                <th className="py-2.5 pe-4">Practice</th>
                <th className="py-2.5">Details</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-subtle)]">
              {logs.map((row) => {
                const tone: Tone = row.action.includes("failed")
                  ? "rose"
                  : row.action.startsWith("admin.") || row.action.startsWith("superadmin.")
                    ? "teal"
                    : "slate";
                return (
                  <tr key={row.id} className="hover:bg-[var(--bg-canvas)]">
                    <td className="whitespace-nowrap py-2.5 pe-4 text-[var(--text-muted)] tabular-nums">{dt(row.created_at)}</td>
                    <td className="py-2.5 pe-4">
                      <Badge tone={tone}>{row.action}</Badge>
                    </td>
                    <td className="py-2.5 pe-4 font-medium text-[var(--text-primary)]">{row.actor}</td>
                    <td className="py-2.5 pe-4 text-[var(--text-secondary)]">{row.tenant ?? "Platform"}</td>
                    <td className="max-w-xs truncate py-2.5 font-mono text-[11px] text-[var(--text-muted)]" title={row.detail ? JSON.stringify(row.detail) : ""}>
                      {row.detail ? JSON.stringify(row.detail) : "—"}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}

/* --- 9. System Health ------------------------------------------------------------ */

function Health() {
  const { data: h, error } = useLoad<Record<string, string | number>>("/admin/health");
  if (!h) return error ? <Notice>{error}</Notice> : <LoadingState label="Checking system health…" />;

  const icons: Record<string, IconName> = {
    database: "shield",
    queue: "cpu",
    storage: "image",
    ai_provider: "cpu",
    facebook_connect: "share",
    whatsapp_provider: "share",
    whatsapp_cloud_api: "share",
    google_login: "user",
    sms_login: "bell",
    email: "bell",
  };

  return (
    <Card title="Live service checks">
      <ul className="divide-y divide-[var(--border-subtle)] text-sm">
        {Object.entries(h).map(([k, v]) => {
          const text = String(v);
          const ok =
            text === "ok" ||
            text.startsWith("configured") ||
            text.includes("active") ||
            text.includes("WORKING") ||
            text.includes("WAHA") ||
            typeof v === "number";
          return (
            <li key={k} className="flex items-center justify-between gap-4 py-3">
              <span className="flex items-center gap-2.5 font-medium text-[var(--text-primary)]">
                <Icon name={icons[k] ?? "shield"} className="size-4 text-[var(--brand-primary)]" />
                {pretty(k)}
              </span>
              <Badge tone={ok ? "emerald" : "amber"}>{text}</Badge>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}
