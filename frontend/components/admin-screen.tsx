"use client";

import { useState } from "react";

import { api } from "@/lib/api";

import { Card, Notice, buttonClass, inputClass, pretty, quietButtonClass, today, useAction, useLoad } from "./ui";

/* The platform admin's dashboard. Everything here reads across all tenants. */

type Metrics = {
  doctors: number;
  tenants: number;
  subscriptions: Record<string, number>;
  monthly_recurring_revenue: Record<string, number>;
  invoices_awaiting_payment: number;
  posts_total: number;
  posts_awaiting_approval: number;
  posts_published: number;
  posts_with_problems: number;
  publishing_jobs_failed: number;
  high_safety_flags_30_days: number;
  ai_usage_this_month: Usage;
};
type Usage = {
  rows: { kind: string; model: string; calls: number; input_tokens: number; output_tokens: number; units: number; estimated_cost_usd: number | null }[];
  estimated_total_usd: number;
  models_without_a_price: string[];
};
type TenantRow = {
  id: string; name: string; status: string; created_at: string; subscription_status: string | null;
  plan: string | null; period_end: string | null; posts_this_month: number;
}; // prettier-ignore
type TenantDetail = {
  id: string; name: string; status: string;
  users: { email: string; role: string; active: boolean }[];
  posts_by_status: Record<string, number>;
  ai_usage_this_month: Usage;
}; // prettier-ignore
type Plan = {
  code: string; name: string; limits: Record<string, unknown>; prices: { currency?: string; monthly?: number; annual?: number };
  trial_days: number; active: boolean; subscribers: number;
}; // prettier-ignore
type AdminInvoice = {
  id: string; number: string; tenant: string; plan: string; cycle: string; amount: string; currency: string;
  status: string; issued_on: string; due_date: string;
}; // prettier-ignore
type Issues = {
  posts: { id: string; title: string; status: string; error: string | null; at: string; tenant: string }[];
  publishing: { id: string; platform: string; account: string; error: string | null; at: string; post: string; tenant: string }[];
  safety_flags: { category: string; message: string; at: string; post: string; post_status: string; tenant: string }[];
};

const TABS = ["Overview", "Tenants", "Plans", "Invoices", "Issues"] as const;
const day = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString(undefined, { dateStyle: "medium" }) : "—");
const cell = "px-3 py-2 text-left align-top";

export default function AdminScreen() {
  const [tab, setTab] = useState<(typeof TABS)[number]>("Overview");
  return (
    <>
      <h1 className="text-2xl font-bold text-slate-900">Platform admin</h1>
      <div role="tablist" aria-label="Admin sections" className="flex gap-1 overflow-x-auto">
        {TABS.map((name) => (
          <button
            key={name}
            role="tab"
            aria-selected={tab === name}
            onClick={() => setTab(name)}
            className={`whitespace-nowrap rounded-lg px-3 py-1.5 text-sm font-medium ${
              tab === name ? "bg-teal-700 text-white" : "text-slate-600 hover:bg-slate-100"
            }`}
          >
            {name}
          </button>
        ))}
      </div>
      {tab === "Overview" && <Overview />}
      {tab === "Tenants" && <Tenants />}
      {tab === "Plans" && <Plans />}
      {tab === "Invoices" && <Invoices />}
      {tab === "Issues" && <IssuesList />}
    </>
  );
}

function UsageTable({ usage }: { usage: Usage }) {
  return (
    <>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-slate-500">
            <tr>
              {["Step", "Model", "Calls", "Tokens in", "Tokens out", "Searches / images", "Est. cost (USD)"].map((h) => (
                <th key={h} className={cell}>
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-200">
            {usage.rows.map((row) => (
              <tr key={row.kind + row.model}>
                <td className={cell}>{pretty(row.kind)}</td>
                <td className={cell}>{row.model}</td>
                <td className={cell}>{row.calls}</td>
                <td className={cell}>{row.input_tokens.toLocaleString()}</td>
                <td className={cell}>{row.output_tokens.toLocaleString()}</td>
                <td className={cell}>{row.units}</td>
                <td className={cell}>{row.estimated_cost_usd === null ? "no price set" : row.estimated_cost_usd.toFixed(2)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-3 text-sm text-slate-700">
        Estimated total this month: <strong>${usage.estimated_total_usd.toFixed(2)}</strong>. Estimates use the
        price list in the AI_PRICES setting, not the provider&apos;s invoice.
        {usage.models_without_a_price.length > 0 && ` No price set for: ${usage.models_without_a_price.join(", ")}.`}
      </p>
    </>
  );
}

function Overview() {
  const { data: m, error } = useLoad<Metrics>("/admin/metrics");
  const { data: health } = useLoad<Record<string, string | number>>("/admin/health");
  if (!m) return <Notice>{error}</Notice>;
  const revenue = Object.entries(m.monthly_recurring_revenue).map(([c, v]) => `${v.toLocaleString()} ${c}`).join(" + ") || "0";
  const tiles: [string, string | number][] = [
    ["Registered doctors", m.doctors],
    ["Active subscriptions", m.subscriptions.active ?? 0],
    ["Trial accounts", m.subscriptions.trialing ?? 0],
    ["Expired", m.subscriptions.expired ?? 0],
    ["Monthly recurring revenue", revenue],
    ["Invoices awaiting payment", m.invoices_awaiting_payment],
    ["Posts generated", m.posts_total],
    ["Awaiting approval", m.posts_awaiting_approval],
    ["Published", m.posts_published],
    ["Posts with problems", m.posts_with_problems],
    ["Failed publishing jobs", m.publishing_jobs_failed],
    ["High safety flags (30 days)", m.high_safety_flags_30_days],
  ];
  return (
    <>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {tiles.map(([label, value]) => (
          <div key={label} className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <p className="text-2xl font-bold text-teal-800">{value}</p>
            <p className="text-sm text-slate-600">{label}</p>
          </div>
        ))}
      </div>
      <Card title="AI usage this month">
        <UsageTable usage={m.ai_usage_this_month} />
      </Card>
      <Card title="System health">
        <ul className="grid gap-2 text-sm sm:grid-cols-2">
          {Object.entries(health ?? {}).map(([name, state]) => (
            <li key={name} className="flex justify-between gap-3 rounded-lg border border-slate-200 px-3 py-2">
              <span className="text-slate-700">{pretty(name)}</span>
              <span className={String(state).startsWith("down") || String(state).startsWith("no") ? "text-red-700" : "text-emerald-700"}>
                {state}
              </span>
            </li>
          ))}
        </ul>
      </Card>
    </>
  );
}

function Tenants() {
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(0);
  const [open, setOpen] = useState<string | null>(null);
  const size = 25;
  const query = `/admin/tenants?limit=${size}&offset=${page * size}${q ? `&q=${encodeURIComponent(q)}` : ""}${status ? `&status=${status}` : ""}`;
  const { data, reload, error } = useLoad<{ items: TenantRow[]; total: number }>(query);
  const { busy, error: actionError, run } = useAction();

  const setTenant = (tenant: TenantRow) => {
    const action = tenant.status === "active" ? "suspend" : "activate";
    if (action === "suspend" && !window.confirm(`Suspend ${tenant.name}? Their users are signed out immediately.`)) return;
    run(async () => void (await api(`/admin/tenants/${tenant.id}/${action}`, { method: "POST" }), await reload()));
  };

  return (
    <Card>
      <div className="mb-4 flex flex-wrap gap-3">
        <input
          aria-label="Search tenants"
          placeholder="Search by name or email"
          value={q}
          onChange={(e) => (setQ(e.target.value), setPage(0))}
          className={`${inputClass} max-w-xs`}
        />
        <select aria-label="Subscription status" value={status} onChange={(e) => (setStatus(e.target.value), setPage(0))} className={`${inputClass} w-auto`}>
          <option value="">All subscriptions</option>
          {["trialing", "active", "expired", "cancelled"].map((s) => (
            <option key={s} value={s}>
              {pretty(s)}
            </option>
          ))}
        </select>
      </div>
      <Notice>{error || actionError}</Notice>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-slate-500">
            <tr>
              {["Tenant", "Plan", "Subscription", "Ends", "Posts this month", "Joined", ""].map((h) => (
                <th key={h} className={cell}>
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-200">
            {(data?.items ?? []).map((tenant) => (
              <tr key={tenant.id}>
                <td className={cell}>
                  <button className="text-left font-medium text-teal-800 underline" onClick={() => setOpen(open === tenant.id ? null : tenant.id)}>
                    {tenant.name}
                  </button>
                  {tenant.status !== "active" && <span className="ml-2 text-red-700">suspended</span>}
                  {open === tenant.id && <TenantPanel id={tenant.id} />}
                </td>
                <td className={cell}>{tenant.plan ?? "—"}</td>
                <td className={cell}>{tenant.subscription_status ? pretty(tenant.subscription_status) : "—"}</td>
                <td className={cell}>{day(tenant.period_end)}</td>
                <td className={cell}>{tenant.posts_this_month}</td>
                <td className={cell}>{day(tenant.created_at)}</td>
                <td className={cell}>
                  <button className={quietButtonClass} disabled={busy} onClick={() => setTenant(tenant)}>
                    {tenant.status === "active" ? "Suspend" : "Activate"}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {data && (
        <div className="mt-4 flex items-center justify-between text-sm text-slate-600">
          <span>
            {data.total === 0 ? "No tenants" : `${page * size + 1}–${Math.min((page + 1) * size, data.total)} of ${data.total}`}
          </span>
          <span className="flex gap-2">
            <button className={quietButtonClass} disabled={page === 0} onClick={() => setPage(page - 1)}>
              Previous
            </button>
            <button className={quietButtonClass} disabled={(page + 1) * size >= data.total} onClick={() => setPage(page + 1)}>
              Next
            </button>
          </span>
        </div>
      )}
    </Card>
  );
}

function TenantPanel({ id }: { id: string }) {
  const { data, error } = useLoad<TenantDetail>(`/admin/tenants/${id}`);
  if (!data) return <Notice>{error}</Notice>;
  return (
    <div className="mt-2 rounded-lg border border-slate-200 bg-slate-50 p-3 font-normal text-slate-700">
      <p>Users: {data.users.map((u) => `${u.email} (${u.role})`).join(", ")}</p>
      <p>
        Posts:{" "}
        {Object.entries(data.posts_by_status).map(([s, n]) => `${pretty(s)} ${n}`).join(" · ") || "none"}
      </p>
      <p>Estimated AI cost this month: ${data.ai_usage_this_month.estimated_total_usd.toFixed(2)}</p>
    </div>
  );
}

function Plans() {
  const { data: plans, reload, error } = useLoad<Plan[]>("/admin/plans");
  return (
    <>
      <Notice>{error}</Notice>
      <p className="text-sm text-slate-600">
        Prices and limits are set here, not in code. A plan appears to doctors once it is switched on and has a price.
        Limits the system enforces: <code>posts_per_month</code>, <code>social_accounts</code> (per post),{" "}
        <code>formats</code>, <code>languages</code>, <code>revisions_per_post</code>, <code>ai_topic_requests_per_day</code>.
        Changes apply to current subscribers immediately.
      </p>
      {(plans ?? []).map((plan) => (
        <PlanEditor key={plan.code} plan={plan} onSaved={reload} />
      ))}
    </>
  );
}

function PlanEditor({ plan, onSaved }: { plan: Plan; onSaved: () => void }) {
  const [name, setName] = useState(plan.name);
  const [active, setActive] = useState(plan.active);
  const [currency, setCurrency] = useState(plan.prices.currency ?? "PKR");
  const [monthly, setMonthly] = useState(String(plan.prices.monthly ?? ""));
  const [annual, setAnnual] = useState(String(plan.prices.annual ?? ""));
  const [trialDays, setTrialDays] = useState(String(plan.trial_days));
  const [limits, setLimits] = useState(JSON.stringify(plan.limits, null, 2));
  const [saved, setSaved] = useState(false);
  const { busy, error, setError, run } = useAction();

  const save = () => {
    let parsed: unknown;
    try {
      parsed = JSON.parse(limits);
    } catch {
      setError("Limits must be valid JSON, for example {\"posts_per_month\": 30}");
      return;
    }
    const prices: Record<string, string | number> = { currency };
    if (monthly) prices.monthly = Number(monthly);
    if (annual) prices.annual = Number(annual);
    run(async () => {
      await api(`/admin/plans/${plan.code}`, {
        method: "PUT",
        json: { name, limits: parsed, prices: plan.code === "trial" ? {} : prices, trial_days: Number(trialDays) || 0, active },
      });
      setSaved(true);
      onSaved();
    });
  };

  const field = "flex flex-col gap-1 text-sm font-medium text-slate-700";
  return (
    <Card title={`${plan.name} (${plan.code}) — ${plan.subscribers} subscriber(s)`}>
      <div className="grid gap-3 sm:grid-cols-4">
        <label className={field}>
          Name
          <input value={name} onChange={(e) => setName(e.target.value)} className={inputClass} />
        </label>
        {plan.code === "trial" ? (
          <label className={field}>
            Trial length (days)
            <input type="number" min={0} value={trialDays} onChange={(e) => setTrialDays(e.target.value)} className={inputClass} />
          </label>
        ) : (
          <>
            <label className={field}>
              Currency
              <input value={currency} onChange={(e) => setCurrency(e.target.value.toUpperCase())} maxLength={5} className={inputClass} />
            </label>
            <label className={field}>
              Monthly price
              <input type="number" min={0} value={monthly} onChange={(e) => setMonthly(e.target.value)} className={inputClass} />
            </label>
            <label className={field}>
              Annual price
              <input type="number" min={0} value={annual} onChange={(e) => setAnnual(e.target.value)} className={inputClass} />
            </label>
          </>
        )}
      </div>
      <label className={`${field} mt-3`}>
        Limits (JSON)
        <textarea rows={5} value={limits} onChange={(e) => setLimits(e.target.value)} className={`${inputClass} font-mono text-sm`} />
      </label>
      <div className="mt-3 flex flex-wrap items-center gap-4">
        <label className="flex items-center gap-2 text-sm font-medium text-slate-700">
          <input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} className="size-4 accent-teal-700" />
          Switched on
        </label>
        <button className={buttonClass} disabled={busy} onClick={save}>
          Save plan
        </button>
        {saved && !error && <span className="text-sm text-emerald-700">Saved.</span>}
      </div>
      <div className="mt-3">
        <Notice>{error}</Notice>
      </div>
    </Card>
  );
}

function Invoices() {
  const [status, setStatus] = useState("issued");
  const { data: invoices, reload, error } = useLoad<AdminInvoice[]>(`/admin/invoices${status ? `?status=${status}` : ""}`);
  const { busy, error: actionError, run } = useAction();
  const [paying, setPaying] = useState<AdminInvoice | null>(null);
  const [amount, setAmount] = useState("");
  const [reference, setReference] = useState("");
  const [received, setReceived] = useState(today());

  const act = (path: string, json?: unknown) =>
    run(async () => {
      await api(path, { method: "POST", json });
      setPaying(null);
      await reload();
    });

  return (
    <Card>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <select aria-label="Invoice status" value={status} onChange={(e) => setStatus(e.target.value)} className={`${inputClass} w-auto`}>
          <option value="issued">Awaiting payment</option>
          <option value="paid">Paid</option>
          <option value="cancelled">Cancelled</option>
          <option value="">All</option>
        </select>
        <p className="text-sm text-slate-600">Record a payment when the bank transfer has arrived. That activates the plan.</p>
      </div>
      <Notice>{error || actionError}</Notice>
      {invoices && invoices.length === 0 && <p className="py-6 text-center text-sm text-slate-500">No invoices.</p>}
      <ul className="divide-y divide-slate-200">
        {(invoices ?? []).map((invoice) => (
          <li key={invoice.id} className="flex flex-col gap-2 py-3 text-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span>
                <span className="font-medium text-slate-900">{invoice.number}</span> · {invoice.tenant} · {invoice.plan} ({invoice.cycle}) ·{" "}
                <strong>
                  {Number(invoice.amount).toLocaleString()} {invoice.currency}
                </strong>{" "}
                · issued {day(invoice.issued_on)} · {pretty(invoice.status)}
              </span>
              {invoice.status === "issued" && (
                <span className="flex gap-2">
                  <button
                    className={buttonClass}
                    disabled={busy}
                    onClick={() => (setPaying(invoice), setAmount(String(Number(invoice.amount))), setReference(""), setReceived(today()))}
                  >
                    Record payment
                  </button>
                  <button
                    className={quietButtonClass}
                    disabled={busy}
                    onClick={() => window.confirm(`Cancel ${invoice.number}?`) && act(`/admin/invoices/${invoice.id}/cancel`)}
                  >
                    Cancel
                  </button>
                </span>
              )}
            </div>
            {paying?.id === invoice.id && (
              <div className="grid gap-3 rounded-lg border border-slate-200 bg-slate-50 p-3 sm:grid-cols-4 sm:items-end">
                <label className="flex flex-col gap-1 font-medium text-slate-700">
                  Amount received
                  <input type="number" min={0} value={amount} onChange={(e) => setAmount(e.target.value)} className={inputClass} />
                </label>
                <label className="flex flex-col gap-1 font-medium text-slate-700">
                  Bank reference
                  <input value={reference} onChange={(e) => setReference(e.target.value)} className={inputClass} />
                </label>
                <label className="flex flex-col gap-1 font-medium text-slate-700">
                  Received on
                  <input type="date" max={today()} value={received} onChange={(e) => setReceived(e.target.value)} className={inputClass} />
                </label>
                <button
                  className={buttonClass}
                  disabled={busy || !amount}
                  onClick={() =>
                    act(`/admin/invoices/${invoice.id}/pay`, { amount: Number(amount), reference: reference || null, received_on: received })
                  }
                >
                  Confirm payment
                </button>
              </div>
            )}
          </li>
        ))}
      </ul>
    </Card>
  );
}

function IssuesList() {
  const { data, error } = useLoad<Issues>("/admin/issues");
  if (!data) return <Notice>{error}</Notice>;
  const empty = <p className="py-3 text-sm text-slate-500">Nothing to show.</p>;
  return (
    <>
      <Card title="Posts that failed or need attention">
        {data.posts.length === 0 && empty}
        <ul className="divide-y divide-slate-200 text-sm">
          {data.posts.map((post) => (
            <li key={post.id} className="py-2">
              <span className="font-medium text-slate-900">{post.title}</span> · {post.tenant} · {pretty(post.status)} · {day(post.at)}
              {post.error && <span className="block text-red-700">{post.error}</span>}
            </li>
          ))}
        </ul>
      </Card>
      <Card title="Failed publishing jobs">
        {data.publishing.length === 0 && empty}
        <ul className="divide-y divide-slate-200 text-sm">
          {data.publishing.map((job) => (
            <li key={job.id} className="py-2">
              <span className="font-medium text-slate-900">{job.post}</span> · {job.tenant} · {pretty(job.platform)}: {job.account} · {day(job.at)}
              {job.error && <span className="block text-red-700">{job.error}</span>}
            </li>
          ))}
        </ul>
      </Card>
      <Card title="High-severity medical safety flags">
        {data.safety_flags.length === 0 && empty}
        <ul className="divide-y divide-slate-200 text-sm">
          {data.safety_flags.map((flag, index) => (
            <li key={index} className="py-2">
              <span className="font-medium text-slate-900">{flag.post}</span> · {flag.tenant} · post is {pretty(flag.post_status)} · {day(flag.at)}
              <span className="block text-slate-700">
                {pretty(flag.category)}: {flag.message}
              </span>
            </li>
          ))}
        </ul>
      </Card>
    </>
  );
}
