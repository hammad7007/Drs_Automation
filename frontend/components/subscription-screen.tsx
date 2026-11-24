"use client";

import { useState } from "react";

import { api } from "@/lib/api";

import { Card, Notice, buttonClass, pretty, quietButtonClass, useAction, useLoad } from "./ui";

type Invoice = {
  id: string; number: string; plan: string; cycle: string; amount: string; currency: string; status: string;
  issued_on: string; due_date: string; bank_details: string; payment_reference: string;
}; // prettier-ignore
type Offer = { code: string; name: string; limits: Record<string, unknown>; currency: string; monthly: string | null; annual: string | null };
type Subscription = {
  plan: { code: string; name: string };
  status: string;
  cycle: string | null;
  period_end: string;
  posts_this_month: number;
  posts_limit: number;
  plans: Offer[];
  invoices: Invoice[];
};

const day = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { dateStyle: "medium" });
const money = (amount: string | number, currency: string) => `${Number(amount).toLocaleString()} ${currency}`;

function describe(limits: Record<string, unknown>): string[] {
  const lines = [];
  if (limits.posts_per_month) lines.push(`${limits.posts_per_month} posts per month`);
  if (limits.social_accounts) lines.push(`Publish each post to up to ${limits.social_accounts} account(s)`);
  if (Array.isArray(limits.formats)) lines.push(`Formats: ${limits.formats.map((f) => pretty(String(f))).join(", ")}`);
  else lines.push("All post formats");
  if (Array.isArray(limits.languages)) lines.push(`Languages: ${limits.languages.map((l) => pretty(String(l))).join(", ")}`);
  else lines.push("All languages");
  return lines;
}

export default function SubscriptionScreen() {
  const { data: sub, reload, error } = useLoad<Subscription>("/subscription");
  const { busy, error: actionError, run } = useAction();
  const [shown, setShown] = useState<string | null>(null); // invoice id being viewed

  if (!sub) return <Notice>{error}</Notice>;

  const choose = (code: string, cycle: "monthly" | "annual") =>
    run(async () => {
      const invoice = await api<Invoice>("/subscription/request", { json: { plan_code: code, cycle } });
      await reload();
      setShown(invoice.id);
    });

  const open = sub.invoices.find((i) => i.id === shown) ?? sub.invoices.find((i) => i.status === "issued");
  const used = Math.min(100, sub.posts_limit ? (sub.posts_this_month / sub.posts_limit) * 100 : 0);

  return (
    <>
      <h1 className="text-2xl font-bold text-slate-900 print:hidden">Subscription</h1>
      <Notice>{actionError}</Notice>

      <div className="print:hidden">
        <Card title="Your plan">
          <p className="text-slate-800">
            <strong>{sub.plan.name}</strong> · {pretty(sub.status)}
            {sub.cycle ? ` · ${sub.cycle}` : ""} · {sub.status === "expired" ? "ended" : "until"} {day(sub.period_end)}
          </p>
          {sub.status === "expired" && (
            <div className="mt-3">
              <Notice>Your plan has ended. Choose a plan below to keep creating and publishing posts.</Notice>
            </div>
          )}
          <p className="mt-4 text-sm text-slate-600">
            Posts this month: {sub.posts_this_month} of {sub.posts_limit}
          </p>
          <div
            role="progressbar"
            aria-valuenow={sub.posts_this_month}
            aria-valuemin={0}
            aria-valuemax={sub.posts_limit}
            className="mt-1 h-2 w-full overflow-hidden rounded-full bg-slate-200"
          >
            <div className="h-full bg-teal-700" style={{ width: `${used}%` }} />
          </div>
        </Card>
      </div>

      {open && (
        <Card title={`Invoice ${open.number}`}>
          <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
            {(
              [
                ["Plan", `${open.plan} (${open.cycle})`],
                ["Amount", money(open.amount, open.currency)],
                ["Issued", day(open.issued_on)],
                ["Pay by", day(open.due_date)],
                ["Status", pretty(open.status)],
                ["Payment reference", open.payment_reference],
              ] as const
            ).map(([label, value]) => (
              <div key={label} className="flex justify-between gap-3 border-b border-slate-100 py-1">
                <dt className="text-slate-500">{label}</dt>
                <dd className="font-medium text-slate-900">{value}</dd>
              </div>
            ))}
          </dl>
          {open.status === "issued" && (
            <div className="mt-4 rounded-lg border border-teal-200 bg-teal-50 p-3 text-sm text-teal-900">
              <p className="font-semibold">How to pay</p>
              <p className="whitespace-pre-line">{open.bank_details}</p>
              <p className="mt-2">
                Put <strong>{open.payment_reference}</strong> in the transfer reference. Your plan starts when we
                confirm the payment, usually within one working day.
              </p>
            </div>
          )}
          <button className={`${quietButtonClass} mt-4 print:hidden`} onClick={() => window.print()}>
            Print or save as PDF
          </button>
        </Card>
      )}

      <div className="flex flex-col gap-6 print:hidden">
        <Card title="Choose a plan">
          {sub.plans.length === 0 && <p className="text-sm text-slate-600">No plans are on sale yet. Please contact support.</p>}
          <div className="grid gap-4 sm:grid-cols-2">
            {sub.plans.map((plan) => (
              <div key={plan.code} className="flex flex-col gap-3 rounded-xl border border-slate-200 p-4">
                <h3 className="text-lg font-semibold text-slate-900">{plan.name}</h3>
                <ul className="list-disc ps-5 text-sm text-slate-600">
                  {describe(plan.limits).map((line) => (
                    <li key={line}>{line}</li>
                  ))}
                </ul>
                <div className="mt-auto flex flex-wrap gap-2">
                  {plan.monthly && (
                    <button className={buttonClass} disabled={busy} onClick={() => choose(plan.code, "monthly")}>
                      {money(plan.monthly, plan.currency)} / month
                    </button>
                  )}
                  {plan.annual && (
                    <button className={quietButtonClass} disabled={busy} onClick={() => choose(plan.code, "annual")}>
                      {money(plan.annual, plan.currency)} / year
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
          <p className="mt-4 text-sm text-slate-500">
            Choosing a plan creates an invoice to pay by bank transfer. Nothing changes until your payment is confirmed.
          </p>
        </Card>

        {sub.invoices.length > 0 && (
          <Card title="Invoices">
            <ul className="divide-y divide-slate-200 text-sm">
              {sub.invoices.map((invoice) => (
                <li key={invoice.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                  <span>
                    <span className="font-medium text-slate-900">{invoice.number}</span> · {invoice.plan} ·{" "}
                    {money(invoice.amount, invoice.currency)} · {pretty(invoice.status)} · {day(invoice.issued_on)}
                  </span>
                  <button className={quietButtonClass} onClick={() => setShown(invoice.id)}>
                    View
                  </button>
                </li>
              ))}
            </ul>
          </Card>
        )}
      </div>
    </>
  );
}
