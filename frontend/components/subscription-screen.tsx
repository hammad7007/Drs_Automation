"use client";

import { useEffect, useState } from "react";

import { api } from "@/lib/api";

import { Badge, Card, Icon, LoadingState, Notice, PageHeader, type Tone, buttonClass, pretty, quietButtonClass, useAction, useLoad } from "./ui";

type Invoice = {
  id: string; number: string; plan: string; cycle: string; amount: string; currency: string; status: string;
  issued_on: string; due_date: string; bank_details: string; payment_reference: string;
}; // prettier-ignore
type Offer = { code: string; name: string; limits: Record<string, unknown>; currency: string; monthly: string | null; annual: string | null };
type SubEvent = {
  id: string;
  event: string;
  from_plan: string | null;
  to_plan: string | null;
  from_period_end: string | null;
  to_period_end: string | null;
  note: string | null;
  created_at: string;
};
type Subscription = {
  plan: { code: string; name: string };
  status: string;
  is_trial: boolean;
  cycle: string | null;
  period_start: string;
  period_end: string;
  posts_this_month: number;
  posts_used: number;
  posts_limit: number;
  posts_remaining: number;
  limit_reached: boolean;
  quota_scope: "trial_lifetime" | "monthly";
  revisions_per_post: number;
  plans: Offer[];
  invoices: Invoice[];
  history: SubEvent[];
};

const day = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { dateStyle: "medium" });
const money = (amount: string | number, currency: string) => `${currency} ${Math.round(Number(amount)).toLocaleString()}`.trim();

function describe(limits: Record<string, unknown>): string[] {
  const lines: string[] = [];
  if (limits.posts_per_month) lines.push(`${limits.posts_per_month} verified 1080×1080 posters / month`);
  if (limits.revisions_per_post) lines.push(`Up to ${limits.revisions_per_post} AI revisions per post`);
  if (Array.isArray(limits.languages) && limits.languages.includes("ur")) {
    lines.push("English & Urdu (Jameel Noori Nastaleeq)");
  } else if (Array.isArray(limits.languages)) {
    lines.push(`Languages: ${limits.languages.map((l) => pretty(String(l))).join(", ")}`);
  } else {
    lines.push("English & Urdu (Jameel Noori Nastaleeq)");
  }
  if (limits.social_accounts) {
    lines.push(`Up to ${limits.social_accounts} connected FB/IG pages`);
  }
  lines.push("WhatsApp WAHA (1:1, Groups, Communities & Status)");
  lines.push("1-click sharing to LinkedIn, X, Telegram & more");
  return lines;
}

const STATUS_TONE: Record<string, Tone> = {
  active: "emerald",
  trialing: "amber",
  expired: "red",
  paid: "emerald",
  issued: "amber",
  cancelled: "slate",
};

export default function SubscriptionScreen() {
  const { data: sub, reload, error } = useLoad<Subscription>("/subscription");
  const { busy, error: actionError, run } = useAction();
  const [shown, setShown] = useState<string | null>(null);
  const [cycle, setCycle] = useState<"monthly" | "annual">("monthly");
  const [busyPlan, setBusyPlan] = useState<string | null>(null);
  const [copiedRef, setCopiedRef] = useState(false);

  useEffect(() => {
    if (!shown) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setShown(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [shown]);

  if (!sub) return error ? <Notice>{error}</Notice> : <LoadingState label="Loading subscription details…" />;

  const choose = (code: string, selectedCycle: "monthly" | "annual") =>
    run(async () => {
      setBusyPlan(code);
      try {
        const invoice = await api<Invoice>("/subscription/request", { json: { plan_code: code, cycle: selectedCycle } });
        await reload();
        setShown(invoice.id);
      } finally {
        setBusyPlan(null);
      }
    });

  const modalInvoice = shown ? sub.invoices.find((i) => i.id === shown) ?? null : null;
  const openIssued = sub.invoices.find((i) => i.status === "issued") ?? null;
  const usedCount = sub.posts_used ?? sub.posts_this_month;
  const used = Math.min(100, sub.posts_limit ? (usedCount / sub.posts_limit) * 100 : 0);
  const hasAnnual = sub.plans.some((p) => Boolean(p.annual));

  const copyReference = async (ref: string) => {
    try {
      await navigator.clipboard.writeText(ref);
      setCopiedRef(true);
      window.setTimeout(() => setCopiedRef(false), 2000);
    } catch {
      // Clipboard unavailable
    }
  };

  return (
    <>
      <PageHeader
        eyebrow="Billing & allowance"
        title="Subscription"
        description="Transparent, doctor-friendly plans built for verified bilingual medical content. Upgrade anytime — failed posts never consume quota."
      />
      <Notice>{actionError}</Notice>

      <div className="print:hidden">
        <Card title="Current plan">
          <div className="flex flex-wrap items-center gap-2.5 text-[var(--text-primary)]">
            <strong className="text-lg font-semibold">{sub.plan.name}</strong>
            <Badge tone={STATUS_TONE[sub.status] ?? "slate"}>{pretty(sub.status)}</Badge>
            {sub.is_trial && <Badge tone="cyan">Trial · 5 lifetime posts</Badge>}
            {sub.cycle && <Badge tone="slate">{pretty(sub.cycle)}</Badge>}
            <span className="text-sm text-[var(--text-muted)]">
              {sub.status === "expired" ? "Ended" : "Active until"} {day(sub.period_end)}
            </span>
          </div>
          {sub.status === "expired" && (
            <div className="mt-3">
              <Notice>Your plan has ended. Choose a paid plan below to continue creating and publishing posts.</Notice>
            </div>
          )}
          {sub.status !== "expired" && sub.limit_reached && (
            <div className="mt-3">
              <Notice>
                {sub.is_trial
                  ? `You have used all ${sub.posts_limit} posts in your free trial. Upgrade to a paid plan below to unlock monthly post generation and additional revisions.`
                  : `You have reached your monthly limit of ${sub.posts_limit} posts. Upgrade your plan below for a higher quota.`}
              </Notice>
            </div>
          )}
          <div className="mt-5 flex flex-wrap items-center justify-between gap-2 text-sm">
            <span className="font-medium text-[var(--text-secondary)]">
              {sub.is_trial ? "Trial post allowance (lifetime)" : "Monthly post usage"}
            </span>
            <span className="font-semibold text-[var(--brand-primary)] tabular-nums">
              {usedCount} / {sub.posts_limit} posts ({sub.posts_remaining} remaining)
            </span>
          </div>
          <div
            role="progressbar"
            aria-valuenow={usedCount}
            aria-valuemin={0}
            aria-valuemax={sub.posts_limit}
            className="mt-2 h-2 w-full overflow-hidden rounded-full bg-[var(--bg-subtle)]"
          >
            <div
              className={`h-full rounded-full transition-all duration-300 ${
                sub.limit_reached ? "bg-[var(--brand-accent)]" : "bg-[var(--brand-primary)]"
              }`}
              style={{ width: `${used}%` }}
            />
          </div>
          <p className="mt-2.5 text-xs text-[var(--text-muted)]">
            Includes up to <strong className="text-[var(--text-primary)]">{sub.revisions_per_post} revisions per post</strong>.
            Failed generations never consume your post quota.
          </p>
        </Card>
      </div>

      {openIssued && !modalInvoice && (
        <div className="print:hidden">
          <Card
            title={`Open invoice · ${openIssued.number}`}
            description={`${openIssued.plan} (${pretty(openIssued.cycle)}) · ${money(openIssued.amount, openIssued.currency)} · Due ${day(openIssued.due_date)}`}
            aside={
              <button type="button" className={buttonClass} onClick={() => setShown(openIssued.id)}>
                View invoice &amp; bank details
              </button>
            }
          >
            <p className="text-xs text-[var(--text-secondary)]">
              Transfer <strong>{money(openIssued.amount, openIssued.currency)}</strong> with reference{" "}
              <strong className="text-[var(--text-primary)]">{openIssued.payment_reference}</strong> to activate your{" "}
              <strong>{openIssued.plan}</strong> plan.
            </p>
          </Card>
        </div>
      )}

      {modalInvoice && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-[#0b2d39]/50 p-4 backdrop-blur-[1px] print:static print:bg-transparent print:p-0"
          role="dialog"
          aria-modal="true"
          aria-labelledby="invoice-modal-title"
          onClick={() => setShown(null)}
        >
          <div
            className="max-h-[90vh] w-full max-w-xl overflow-y-auto rounded-2xl border border-[var(--border-subtle)] bg-white p-6 shadow-xl print:max-h-none print:border-0 print:shadow-none"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-3 border-b border-[var(--border-subtle)] pb-4">
              <div>
                <p className="text-xs font-semibold uppercase tracking-wider text-[var(--brand-primary)]">
                  Bank-transfer invoice
                </p>
                <h2 id="invoice-modal-title" className="mt-0.5 text-xl font-semibold text-[var(--text-primary)]">
                  Invoice {modalInvoice.number}
                </h2>
              </div>
              <div className="flex items-center gap-2">
                <Badge tone={STATUS_TONE[modalInvoice.status] ?? "slate"}>{pretty(modalInvoice.status)}</Badge>
                <button
                  type="button"
                  aria-label="Close invoice"
                  onClick={() => setShown(null)}
                  className="rounded-lg border border-[var(--border-subtle)] px-2.5 py-1 text-xs font-semibold text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)] print:hidden"
                >
                  Close
                </button>
              </div>
            </div>

            <dl className="mt-4 grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
              {(
                [
                  ["Plan", `${modalInvoice.plan} (${pretty(modalInvoice.cycle)})`],
                  ["Amount", money(modalInvoice.amount, modalInvoice.currency)],
                  ["Issued", day(modalInvoice.issued_on)],
                  ["Pay by", day(modalInvoice.due_date)],
                  ["Status", pretty(modalInvoice.status)],
                  ["Payment reference", modalInvoice.payment_reference],
                ] as const
              ).map(([label, value]) => (
                <div key={label} className="flex justify-between gap-3 border-b border-[var(--border-subtle)] py-2">
                  <dt className="text-[var(--text-muted)]">{label}</dt>
                  <dd className="font-semibold text-[var(--text-primary)] tabular-nums">{value}</dd>
                </div>
              ))}
            </dl>

            {modalInvoice.status === "issued" && (
              <div className="mt-4 rounded-xl border border-[var(--brand-primary-border)] bg-[var(--brand-primary-soft)] p-4 text-sm text-[#0b4f58]">
                <p className="font-semibold">Bank transfer instructions</p>
                <p className="mt-1 whitespace-pre-line">{modalInvoice.bank_details}</p>
                <p className="mt-2">
                  Include <strong>{modalInvoice.payment_reference}</strong> in your transfer reference. Your plan activates as soon as payment is confirmed.
                </p>
              </div>
            )}

            {modalInvoice.status === "cancelled" && (
              <div className="mt-4 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3.5 text-xs text-[var(--text-secondary)]">
                This invoice was cancelled when a newer plan request was created. No payment is due on this invoice.
              </div>
            )}

            <div className="mt-5 flex flex-wrap items-center justify-between gap-2 print:hidden">
              <div className="flex flex-wrap gap-2">
                <button type="button" className={buttonClass} onClick={() => window.print()}>
                  Print or save PDF
                </button>
                <button
                  type="button"
                  className={quietButtonClass}
                  onClick={() => copyReference(modalInvoice.payment_reference)}
                >
                  {copiedRef ? "Reference copied" : "Copy reference"}
                </button>
              </div>
              <button type="button" className={quietButtonClass} onClick={() => setShown(null)}>
                Done
              </button>
            </div>
          </div>
        </div>
      )}

      <div className="flex flex-col gap-6 print:hidden">
        <Card
          title="Choose your plan"
          description="Every plan includes clinical evidence verification, bilingual EN/UR posters, and doctor-in-the-loop approval."
          aside={
            hasAnnual && (
              <div className="inline-flex items-center gap-1 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-subtle)] p-1">
                <button
                  type="button"
                  onClick={() => setCycle("monthly")}
                  className={`rounded-md px-3 py-1.5 text-xs font-semibold transition ${
                    cycle === "monthly"
                      ? "bg-white text-[var(--brand-primary)] shadow-xs"
                      : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                  }`}
                >
                  Monthly
                </button>
                <button
                  type="button"
                  onClick={() => setCycle("annual")}
                  className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition ${
                    cycle === "annual"
                      ? "bg-white text-[var(--brand-primary)] shadow-xs"
                      : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                  }`}
                >
                  Annual
                  <span className="rounded-full bg-[var(--brand-secondary-soft)] px-1.5 py-0.5 text-[10px] font-semibold text-[#1f6b5e]">
                    2 months free
                  </span>
                </button>
              </div>
            )
          }
        >
          {sub.plans.length === 0 && (
            <p className="text-sm text-[var(--text-secondary)]">No paid plans are active yet. Please contact support.</p>
          )}
          <div className="grid gap-4 md:grid-cols-2 2xl:grid-cols-4">
            {sub.plans.map((plan) => {
              const recommended = Boolean(plan.limits.recommended) || plan.code === "professional";
              const isCurrent = sub.plan.code === plan.code && sub.status === "active";
              const postsLimit = Number(plan.limits.posts_per_month ?? 0);
              const monthlyNum = plan.monthly ? Number(plan.monthly) : null;
              const annualNum = plan.annual ? Number(plan.annual) : null;
              const activeCycle: "monthly" | "annual" =
                cycle === "annual" && annualNum ? "annual" : monthlyNum ? "monthly" : "annual";
              const displayMonthly =
                activeCycle === "annual" && annualNum ? annualNum / 12 : monthlyNum ?? (annualNum ? annualNum / 12 : 0);
              const perPoster = postsLimit > 0 && displayMonthly > 0 ? Math.round(displayMonthly / postsLimit) : null;
              const annualSavings =
                monthlyNum && annualNum && monthlyNum * 12 > annualNum ? monthlyNum * 12 - annualNum : 0;
              const tagline = typeof plan.limits.tagline === "string" ? plan.limits.tagline : "";

              return (
                <div
                  key={plan.code}
                  className={`relative flex flex-col gap-4 rounded-xl border p-5 transition duration-150 ${
                    recommended
                      ? "border-[var(--brand-primary)] bg-white ring-1 ring-[var(--brand-primary)]/15"
                      : "border-[var(--border-subtle)] bg-[var(--bg-canvas)] hover:border-[var(--border-strong)]"
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <h3 className="text-base font-semibold text-[var(--text-primary)]">{plan.name}</h3>
                      {tagline && <p className="mt-1 text-xs leading-relaxed text-[var(--text-muted)]">{tagline}</p>}
                    </div>
                    {recommended && <Badge tone="teal">Most Popular</Badge>}
                    {!recommended && isCurrent && <Badge tone="emerald">Current</Badge>}
                  </div>

                  <div className="border-y border-[var(--border-subtle)] py-3.5">
                    <div className="flex flex-wrap items-baseline gap-x-1.5 gap-y-0.5">
                      <span className="text-2xl font-bold tracking-tight text-[var(--text-primary)] tabular-nums">
                        {money(displayMonthly, plan.currency)}
                      </span>
                      <span className="text-xs font-medium text-[var(--text-muted)]">/ month</span>
                    </div>
                    {activeCycle === "annual" && annualNum ? (
                      <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[11px] text-[var(--text-secondary)]">
                        <span>Billed {money(annualNum, plan.currency)} / yr</span>
                        {annualSavings > 0 && (
                          <span className="rounded-full bg-[var(--brand-secondary-soft)] px-2 py-0.5 font-semibold text-[#1f6b5e]">
                            Save {money(annualSavings, plan.currency)}
                          </span>
                        )}
                      </div>
                    ) : (
                      <p className="mt-1 text-[11px] text-[var(--text-muted)]">
                        {perPoster ? `~${money(perPoster, plan.currency)} per verified poster` : "Billed monthly"}
                      </p>
                    )}
                    {activeCycle === "annual" && perPoster && (
                      <p className="mt-1 text-[11px] text-[var(--text-muted)]">
                        ~{money(perPoster, plan.currency)} per verified poster
                      </p>
                    )}
                  </div>

                  <ul className="space-y-2 text-xs text-[var(--text-secondary)]">
                    {describe(plan.limits).map((line) => (
                      <li key={line} className="flex items-start gap-2">
                        <span className="mt-0.5 flex size-4 shrink-0 items-center justify-center rounded-full bg-[var(--brand-secondary-soft)] text-[var(--brand-primary)]">
                          <Icon name="check" className="size-2.5" />
                        </span>
                        <span className="leading-snug">{line}</span>
                      </li>
                    ))}
                  </ul>

                  <div className="mt-auto pt-3">
                    <button
                      type="button"
                      className={`w-full justify-center ${recommended ? buttonClass : quietButtonClass}`}
                      disabled={busy}
                      onClick={() => choose(plan.code, activeCycle)}
                    >
                      {busy && busyPlan === plan.code
                        ? "Issuing invoice…"
                        : isCurrent
                          ? `Renew ${activeCycle}`
                          : `Choose ${plan.name}`}
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
          <p className="mt-4 text-xs text-[var(--text-muted)]">
            Selecting a plan issues a bank-transfer invoice with your payment reference. Your plan activates immediately once payment is confirmed.
          </p>
        </Card>

        {sub.invoices.length > 0 && (
          <Card title="Invoice history">
            <ul className="divide-y divide-[var(--border-subtle)]">
              {sub.invoices.map((invoice) => (
                <li key={invoice.id} className="flex flex-wrap items-center justify-between gap-2 py-3 text-sm">
                  <span className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold text-[var(--text-primary)]">{invoice.number}</span>
                    <span className="text-[var(--text-secondary)]">
                      · {invoice.plan} ·{" "}
                      <strong className="font-semibold text-[var(--text-primary)] tabular-nums">
                        {money(invoice.amount, invoice.currency)}
                      </strong>{" "}
                      · {day(invoice.issued_on)}
                    </span>
                    <Badge tone={STATUS_TONE[invoice.status] ?? "slate"}>{pretty(invoice.status)}</Badge>
                  </span>
                  <button type="button" className={quietButtonClass} onClick={() => setShown(invoice.id)}>
                    View
                  </button>
                </li>
              ))}
            </ul>
          </Card>
        )}
        {sub.history && sub.history.length > 0 && (
          <Card title="Subscription activity">
            <ul className="divide-y divide-[var(--border-subtle)] text-sm">
              {sub.history.map((ev) => (
                <li key={ev.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                  <span className="text-[var(--text-primary)]">
                    <strong>{pretty(ev.event)}</strong>
                    {ev.to_plan ? ` · ${pretty(ev.to_plan)}` : ""}
                    {ev.note ? ` · ${ev.note}` : ""}
                  </span>
                  <span className="text-xs text-[var(--text-muted)]">
                    {new Date(ev.created_at).toLocaleDateString(undefined, { dateStyle: "medium" })}
                  </span>
                </li>
              ))}
            </ul>
          </Card>
        )}
      </div>
    </>
  );
}
