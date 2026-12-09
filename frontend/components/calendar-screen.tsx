"use client";

import Link from "next/link";
import { useState } from "react";

import { type Topic, api } from "@/lib/api";

import { Badge, Card, Notice, PageHeader, aiButtonClass, inputClass, pretty, quietButtonClass, today, useAction, useLoad } from "./ui";

export default function CalendarScreen() {
  const [month, setMonth] = useState(today().slice(0, 7));
  const { data: topics, reload, error: loadError } = useLoad<Topic[]>(`/topics?month=${month}&limit=200`);
  const { busy, error, run } = useAction();

  const act = (action: () => Promise<unknown>) =>
    run(async () => {
      await action();
      await reload();
    });

  const label = new Date(`${month}-01T00:00:00`).toLocaleDateString(undefined, { month: "long", year: "numeric" });

  return (
    <>
      <PageHeader
        eyebrow="Publishing schedule"
        title="Content calendar"
        description="Your monthly editorial plan. Each scheduled topic automatically researches and designs a single-image poster one day before its date."
      />

      <Card>
        <div className="flex flex-wrap items-end justify-between gap-3">
          <label className="flex flex-col gap-1.5 text-sm font-medium text-[var(--text-primary)]">
            Month
            <input
              type="month"
              value={month}
              onChange={(e) => e.target.value && setMonth(e.target.value)}
              className={inputClass}
            />
          </label>
          <button
            className={aiButtonClass}
            disabled={busy}
            onClick={() => act(() => api("/topics/calendar", { json: { month } }))}
          >
            {busy ? "Planning month…" : `Plan ${label}`}
          </button>
        </div>
        <p className="mt-3 text-xs text-[var(--text-muted)]">
          Fills open posting days based on your posts-per-week setting without overwriting existing entries.
        </p>
      </Card>

      <Notice>{error || loadError}</Notice>

      <Card title={label}>
        {topics && topics.length === 0 && (
          <p className="py-10 text-center text-sm text-[var(--text-muted)]">Nothing scheduled for {label} yet.</p>
        )}
        <ul className="divide-y divide-[var(--border-subtle)]">
          {(topics ?? []).map((topic) => (
            <li key={topic.id} className="flex flex-col gap-3 py-4 sm:flex-row sm:items-center sm:justify-between">
              <div className="flex min-w-0 items-start gap-3.5">
                <time
                  dateTime={topic.scheduled_for!}
                  className="w-24 shrink-0 rounded-lg border border-[var(--brand-primary-border)] bg-[var(--brand-primary-soft)] px-2.5 py-2 text-center text-xs font-semibold text-[var(--brand-primary)] tabular-nums"
                >
                  {new Date(`${topic.scheduled_for}T00:00:00`).toLocaleDateString(undefined, {
                    weekday: "short",
                    day: "numeric",
                    month: "short",
                  })}
                </time>
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="font-semibold text-[var(--text-primary)]">{topic.title}</p>
                    <Badge tone={topic.status === "used" ? "emerald" : "teal"}>
                      {topic.status === "used" ? "Image post created" : pretty(topic.source)}
                    </Badge>
                  </div>
                  {topic.notes && <p className="mt-0.5 text-sm text-[var(--text-secondary)]">{topic.notes}</p>}
                </div>
              </div>
              {topic.status === "used" ? (
                <Link href="/posts" className={quietButtonClass}>
                  Open posts →
                </Link>
              ) : (
                <div className="flex shrink-0 items-center gap-2">
                  <input
                    type="date"
                    aria-label={`Move ${topic.title}`}
                    min={today()}
                    value={topic.scheduled_for ?? ""}
                    disabled={busy}
                    onChange={(e) =>
                      e.target.value &&
                      act(() => api(`/topics/${topic.id}`, { method: "PATCH", json: { scheduled_for: e.target.value } }))
                    }
                    className={`${inputClass} !w-[9.75rem] py-2 text-sm`}
                  />
                  <button
                    className={quietButtonClass}
                    disabled={busy}
                    onClick={() => act(() => api(`/topics/${topic.id}`, { method: "PATCH", json: { scheduled_for: null } }))}
                  >
                    Unschedule
                  </button>
                </div>
              )}
            </li>
          ))}
        </ul>
      </Card>
    </>
  );
}
