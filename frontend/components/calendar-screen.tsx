"use client";

import { useState } from "react";

import { type Topic, api } from "@/lib/api";

import { Card, Notice, PageHeader, buttonClass, inputClass, pretty, quietButtonClass, today, useAction, useLoad } from "./ui";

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
        title="Content calendar"
        description="Your posting plan for the month. Each topic here is researched and drafted automatically one day before its date, then waits for your approval."
      />

      <Card>
        <div className="flex flex-wrap items-end justify-between gap-3">
          <label className="flex flex-col gap-1 text-sm font-medium text-slate-700">
            Month
            <input
              type="month"
              value={month}
              onChange={(e) => e.target.value && setMonth(e.target.value)}
              className={inputClass}
            />
          </label>
          <button
            className={buttonClass}
            disabled={busy}
            onClick={() => act(() => api("/topics/calendar", { json: { month } }))}
          >
            {busy ? "Working…" : `Plan ${label} with AI`}
          </button>
        </div>
        <p className="mt-3 text-sm text-slate-500">
          The AI fills your free posting days for the month, following the posts-per-week setting in your profile.
          Days that already have a topic are left alone. You can move or remove anything it suggests.
        </p>
      </Card>

      <Notice>{error || loadError}</Notice>

      <Card title={label}>
        {topics && topics.length === 0 && (
          <p className="py-6 text-center text-sm text-slate-500">Nothing scheduled for this month yet.</p>
        )}
        <ul className="divide-y divide-slate-200">
          {(topics ?? []).map((topic) => (
            <li key={topic.id} className="flex flex-col gap-2 py-3 sm:flex-row sm:items-center sm:justify-between">
              <div className="flex min-w-0 items-start gap-3">
                <time dateTime={topic.scheduled_for!} className="w-24 shrink-0 text-sm font-semibold text-teal-800">
                  {new Date(`${topic.scheduled_for}T00:00:00`).toLocaleDateString(undefined, {
                    weekday: "short",
                    day: "numeric",
                    month: "short",
                  })}
                </time>
                <div className="min-w-0">
                  <p className="font-medium text-slate-900">{topic.title}</p>
                  <p className="text-sm text-slate-500">
                    {topic.status === "used" ? "Post created" : pretty(topic.source)}
                    {topic.notes ? ` · ${topic.notes}` : ""}
                  </p>
                </div>
              </div>
              {topic.status !== "used" && (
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
                    className={`${inputClass} w-auto text-sm`}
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
