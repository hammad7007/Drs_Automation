"use client";

import { useState } from "react";

import { api } from "@/lib/api";

import {
  Badge, Card, Icon, type IconName, Notice, PageHeader, Stat, type Tone, buttonClass, inputClass, pretty,
  quietButtonClass, today, useAction, useHash, useLoad,
} from "./ui"; // prettier-ignore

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

type UsageReport = {
  provider: {
    name: string; key_configured: boolean; key_ending: string | null; text_model: string; image_model: string;
    price_list: Record<string, number[] | number>;
  }; // prettier-ignore
  this_month: Usage & { calls: number; input_tokens: number; output_tokens: number; posts: number; estimated_cost_per_post_usd: number | null };
  daily: { date: string; calls: number; tokens: number; estimated_cost_usd: number }[];
  tenants: { tenant: string; calls: number; tokens: number; estimated_cost_usd: number }[];
};

// The sidebar links to /admin#<section>.
const SECTIONS: Record<string, { title: string; description: string }> = {
  "": { title: "Overview", description: "The business at a glance: doctors, revenue, content and anything that needs attention." },
  tenants: { title: "Doctors and clinics", description: "Every account on the platform. Search, inspect usage, suspend or re-activate." },
  plans: { title: "Plans and pricing", description: "Set what each package costs and includes. Doctors only see plans that are switched on and priced." },
  invoices: { title: "Invoices and payments", description: "Record bank transfers as they arrive. Recording a payment activates the doctor's plan." },
  usage: { title: "AI usage and cost", description: "Your AI provider key, the tokens used, and what it is costing: this month, per day and per account." },
  issues: { title: "Issues and safety flags", description: "Posts that failed, publishing that failed, and high-severity medical safety flags." },
  health: { title: "System health", description: "Whether each service the product depends on is reachable and configured right now." },
};
const day = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString(undefined, { dateStyle: "medium" }) : "—");
const cell = "px-3 py-2 text-left align-top";

export default function AdminScreen() {
  const hash = useHash();
  const section = hash in SECTIONS ? hash : "";
  return (
    <>
      <PageHeader title={SECTIONS[section].title} description={SECTIONS[section].description} />
      {section === "" && <Overview />}
      {section === "tenants" && <Tenants />}
      {section === "plans" && <Plans />}
      {section === "invoices" && <Invoices />}
      {section === "usage" && <UsageSection />}
      {section === "issues" && <IssuesList />}
      {section === "health" && <HealthSection />}
    </>
  );
}

function UsageSection() {
  const { data, error } = useLoad<UsageReport>("/admin/usage");
  if (!data) return <Notice>{error}</Notice>;
  const { provider, this_month: month, daily, tenants } = data;
  const peak = Math.max(0.0001, ...daily.map((d) => d.estimated_cost_usd));
  return (
    <>
      <Card title="AI provider" description="The key and models the platform is using">
        <dl className="grid gap-x-8 gap-y-3 text-sm sm:grid-cols-2 lg:grid-cols-4">
          {(
            [
              ["Provider", provider.name],
              ["API key", provider.key_configured ? (provider.key_ending ? `Configured · ends in ${provider.key_ending}` : "Configured") : "Not configured"],
              ["Text model", provider.text_model],
              ["Image model", provider.image_model],
            ] as const
          ).map(([label, value]) => (
            <div key={label}>
              <dt className="text-slate-500">{label}</dt>
              <dd className={`font-semibold ${value === "Not configured" ? "text-red-700" : "text-slate-900"}`}>{value}</dd>
            </div>
          ))}
        </dl>
        <p className="mt-4 text-xs text-slate-500">
          The key itself is never shown. Change it in the server environment (OPENAI_API_KEY) and restart the services.
        </p>
      </Card>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Stat icon="cpu" label="Estimated cost this month" value={`$${month.estimated_total_usd.toFixed(2)}`} />
        <Stat icon="posts" label="Cost per post" value={month.estimated_cost_per_post_usd === null ? "—" : `$${month.estimated_cost_per_post_usd.toFixed(2)}`} hint={`${month.posts} post(s) this month`} />
        <Stat icon="chart" label="Tokens used" value={(month.input_tokens + month.output_tokens).toLocaleString()} hint={`${month.input_tokens.toLocaleString()} in · ${month.output_tokens.toLocaleString()} out`} />
        <Stat icon="share" label="AI requests" value={month.calls.toLocaleString()} />
      </div>

      <Card title="Daily cost" description="Estimated spend per day, last 30 days">
        {daily.length === 0 ? (
          <p className="text-sm text-slate-500">No AI usage yet.</p>
        ) : (
          <div className="flex h-44 items-end gap-1.5 overflow-x-auto">
            {daily.map((d) => (
              <div key={d.date} className="flex min-w-8 max-w-14 flex-1 flex-col items-center gap-1" title={`${d.date}: $${d.estimated_cost_usd.toFixed(2)}, ${d.tokens.toLocaleString()} tokens, ${d.calls} requests`}>
                <span className="text-[11px] font-medium text-slate-600">${d.estimated_cost_usd.toFixed(2)}</span>
                <div className="w-full rounded-t-md bg-teal-600" style={{ height: `${Math.max(4, (d.estimated_cost_usd / peak) * 120)}px` }} />
                <span className="text-[11px] text-slate-400">{d.date.slice(5)}</span>
              </div>
            ))}
          </div>
        )}
      </Card>

      <Card title="By step and model" description="This month">
        <UsageTable usage={month} />
      </Card>

      <Card title="By account" description="Which doctors and clinics the cost comes from, this month">
        {tenants.length === 0 && <p className="text-sm text-slate-500">No AI usage yet.</p>}
        <ul className="flex flex-col gap-2 text-sm">
          {tenants.map((t) => (
            <li key={t.tenant} className="grid grid-cols-[minmax(0,1fr)_6rem_5rem] items-center gap-3 sm:grid-cols-[14rem_1fr_7rem_5rem]">
              <span className="truncate text-slate-700">{t.tenant}</span>
              <span className="hidden h-2.5 overflow-hidden rounded-full bg-slate-100 sm:block">
                <span className="block h-full rounded-full bg-teal-600" style={{ width: `${(t.estimated_cost_usd / Math.max(0.0001, tenants[0].estimated_cost_usd)) * 100}%` }} />
              </span>
              <span className="text-right text-slate-500">{t.tokens.toLocaleString()} tokens</span>
              <span className="text-right font-semibold text-slate-900">${t.estimated_cost_usd.toFixed(2)}</span>
            </li>
          ))}
        </ul>
      </Card>

      <Card title="Price list used for these estimates" description="USD per million tokens (input / output). Set in AI_PRICES; update it when your provider changes prices.">
        <ul className="grid gap-2 text-sm sm:grid-cols-2 lg:grid-cols-3">
          {Object.entries(provider.price_list).map(([model, price]) => (
            <li key={model} className="flex justify-between gap-3 rounded-lg border border-slate-200 px-3 py-2">
              <span className="text-slate-700">{model === "web_search" ? "Web search (per search)" : model}</span>
              <span className="font-medium text-slate-900">{Array.isArray(price) ? `$${price[0]} / $${price[1]}` : `$${price}`}</span>
            </li>
          ))}
        </ul>
      </Card>
    </>
  );
}

function HealthSection() {
  const { data: health, error } = useLoad<Record<string, string | number>>("/admin/health");
  if (!health) return <Notice>{error}</Notice>;
  return (
    <Card>
      <ul className="grid gap-2 text-sm sm:grid-cols-2">
        {Object.entries(health).map(([name, state]) => {
          const bad = /^(down|no|not)/.test(String(state));
          return (
            <li key={name} className="flex items-center justify-between gap-3 rounded-lg border border-slate-200 px-3.5 py-2.5">
              <span className="font-medium text-slate-700">{pretty(name)}</span>
              <Badge tone={bad ? "red" : "teal"}>{state}</Badge>
            </li>
          );
        })}
      </ul>
    </Card>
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
  if (!m) return <Notice>{error}</Notice>;
  const revenue = Object.entries(m.monthly_recurring_revenue).map(([c, v]) => `${v.toLocaleString()} ${c}`).join(" + ") || "0";
  const problems = m.posts_with_problems + m.publishing_jobs_failed + m.high_safety_flags_30_days;
  const groups: { title: string; tiles: { label: string; value: string | number; icon: IconName; tone?: Tone; href?: string }[] }[] = [
    {
      title: "Business",
      tiles: [
        { label: "Monthly recurring revenue", value: revenue, icon: "card" },
        { label: "Active subscriptions", value: m.subscriptions.active ?? 0, icon: "users" },
        { label: "Trial accounts", value: m.subscriptions.trialing ?? 0, icon: "user", tone: "indigo" },
        { label: "Invoices awaiting payment", value: m.invoices_awaiting_payment, icon: "receipt", tone: m.invoices_awaiting_payment ? "amber" : "slate", href: "#invoices" },
      ],
    },
    {
      title: "Content",
      tiles: [
        { label: "Registered doctors", value: m.doctors, icon: "users" },
        { label: "Posts generated", value: m.posts_total, icon: "posts" },
        { label: "Awaiting doctor approval", value: m.posts_awaiting_approval, icon: "posts", tone: "amber" },
        { label: "Published", value: m.posts_published, icon: "share" },
      ],
    },
    {
      title: "Needs attention",
      tiles: [
        { label: "Posts with problems", value: m.posts_with_problems, icon: "alert", tone: m.posts_with_problems ? "red" : "slate", href: "#issues" },
        { label: "Failed publishing jobs", value: m.publishing_jobs_failed, icon: "alert", tone: m.publishing_jobs_failed ? "red" : "slate", href: "#issues" },
        { label: "High safety flags (30 days)", value: m.high_safety_flags_30_days, icon: "shield", tone: m.high_safety_flags_30_days ? "red" : "slate", href: "#issues" },
        { label: "AI cost this month (est.)", value: `$${m.ai_usage_this_month.estimated_total_usd.toFixed(2)}`, icon: "cpu", href: "#usage" },
      ],
    },
  ];
  return (
    <>
      {problems > 0 && (
        <a href="#issues" className="flex items-center gap-3 rounded-2xl border border-red-200 bg-red-50 p-4 font-medium text-red-900 shadow-sm">
          <Icon name="alert" /> {problems} item{problems > 1 ? "s need" : " needs"} attention. Open issues and safety flags.
        </a>
      )}
      {groups.map((group) => (
        <section key={group.title} className="flex flex-col gap-3">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">{group.title}</h2>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            {group.tiles.map((tile) =>
              tile.href ? (
                <a key={tile.label} href={tile.href} className="rounded-2xl transition hover:ring-2 hover:ring-teal-600/30">
                  <Stat label={tile.label} value={tile.value} icon={tile.icon} tone={tile.tone} />
                </a>
              ) : (
                <Stat key={tile.label} label={tile.label} value={tile.value} icon={tile.icon} tone={tile.tone} />
              ),
            )}
          </div>
        </section>
      ))}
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
