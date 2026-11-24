"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { ApiError, type Topic, api } from "@/lib/api";

import { Card, Notice, PageHeader, buttonClass, inputClass, pretty, quietButtonClass, today, useAction, useLoad } from "./ui";

const TABS = [
  ["suggested", "Suggestions"],
  ["accepted", "Planned"],
  ["rejected", "Rejected"],
] as const;
type Tab = (typeof TABS)[number][0];

export default function TopicsScreen() {
  const router = useRouter();
  const { data: topics, reload, error: loadError } = useLoad<Topic[]>("/topics?limit=200");
  const { busy, error, run } = useAction();
  const [tab, setTab] = useState<Tab>("accepted");
  const [title, setTitle] = useState("");
  const [day, setDay] = useState("");
  const [similar, setSimilar] = useState(false);

  const act = (action: () => Promise<unknown>) =>
    run(async () => {
      await action();
      await reload();
    });

  function add(force: boolean) {
    setSimilar(false);
    run(async () => {
      try {
        await api("/topics", { json: { title, scheduled_for: day || null, force } });
      } catch (e) {
        if (e instanceof ApiError && e.status === 409 && e.message.startsWith("Similar")) setSimilar(true);
        throw e;
      }
      setTitle("");
      setDay("");
      setTab("accepted");
      await reload();
    });
  }

  const suggest = () =>
    run(async () => {
      await api("/topics/suggest", { json: { count: 5 } });
      setTab("suggested");
      await reload();
    });

  const shown = (topics ?? []).filter((t) => t.status === tab);
  const count = (status: Tab) => (topics ?? []).filter((t) => t.status === status).length;

  return (
    <>
      <PageHeader
        title="Topics"
        description="What you want to post about. Add your own, or let the AI suggest topics for your specialty. A planned topic becomes a post when you press “Create post” or when its calendar date arrives."
      />

      <Card title="Add your own topic">
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            add(false);
          }}
          className="grid gap-3 sm:grid-cols-[1fr_auto_auto] sm:items-end"
        >
          <label className="flex flex-col gap-1 text-sm font-medium text-slate-700">
            Topic
            <input
              required
              minLength={3}
              maxLength={200}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="For example: When is a fever an emergency?"
              className={inputClass}
            />
          </label>
          <label className="flex flex-col gap-1 text-sm font-medium text-slate-700">
            Post date (optional)
            <input type="date" min={today()} value={day} onChange={(e) => setDay(e.target.value)} className={inputClass} />
          </label>
          <button className={buttonClass} disabled={busy}>
            Add topic
          </button>
        </form>
        {similar && (
          <button type="button" className={`${quietButtonClass} mt-3`} disabled={busy} onClick={() => add(true)}>
            Add it anyway
          </button>
        )}
      </Card>

      <Notice>{error || loadError}</Notice>

      <Card>
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div role="tablist" aria-label="Topic lists" className="flex gap-1">
            {TABS.map(([value, label]) => (
              <button
                key={value}
                role="tab"
                aria-selected={tab === value}
                onClick={() => setTab(value)}
                className={`rounded-lg px-3 py-1.5 text-sm font-medium ${
                  tab === value ? "bg-teal-700 text-white" : "text-slate-600 hover:bg-slate-100"
                }`}
              >
                {label} ({count(value)})
              </button>
            ))}
          </div>
          <button className={quietButtonClass} disabled={busy} onClick={suggest}>
            {busy ? "Working…" : "Suggest 5 topics with AI"}
          </button>
        </div>

        {topics && shown.length === 0 && (
          <p className="py-6 text-center text-sm text-slate-500">
            {tab === "suggested"
              ? "No suggestions waiting. Ask the AI for ideas with the button above."
              : tab === "accepted"
                ? "No planned topics yet. Add one above or accept a suggestion."
                : "Nothing rejected."}
          </p>
        )}

        <ul className="divide-y divide-slate-200">
          {shown.map((topic) => (
            <li key={topic.id} className="flex flex-col gap-2 py-3 sm:flex-row sm:items-center sm:justify-between">
              <div className="min-w-0">
                <p className="font-medium text-slate-900">{topic.title}</p>
                <p className="text-sm text-slate-500">
                  {pretty(topic.source)}
                  {topic.notes ? ` · ${topic.notes}` : ""}
                </p>
              </div>
              <div className="flex shrink-0 items-center gap-2">
                {topic.status === "suggested" && (
                  <>
                    <button
                      className={buttonClass}
                      disabled={busy}
                      onClick={() => act(() => api(`/topics/${topic.id}/accept`, { method: "POST" }))}
                    >
                      Accept
                    </button>
                    <button
                      className={quietButtonClass}
                      disabled={busy}
                      onClick={() => act(() => api(`/topics/${topic.id}/reject`, { method: "POST" }))}
                    >
                      Reject
                    </button>
                  </>
                )}
                {topic.status === "accepted" && (
                  <>
                    <button
                      className={buttonClass}
                      disabled={busy}
                      onClick={() =>
                        run(async () => {
                          await api("/posts", { json: { topic_id: topic.id } });
                          router.push("/posts");
                        })
                      }
                    >
                      Create post
                    </button>
                    <input
                      type="date"
                      aria-label={`Post date for ${topic.title}`}
                      min={today()}
                      value={topic.scheduled_for ?? ""}
                      disabled={busy}
                      onChange={(e) =>
                        act(() =>
                          api(`/topics/${topic.id}`, {
                            method: "PATCH",
                            json: { scheduled_for: e.target.value || null },
                          }),
                        )
                      }
                      className={`${inputClass} w-auto text-sm`}
                    />
                    <button
                      className={quietButtonClass}
                      disabled={busy}
                      onClick={() => act(() => api(`/topics/${topic.id}`, { method: "DELETE" }))}
                    >
                      Delete
                    </button>
                  </>
                )}
              </div>
            </li>
          ))}
        </ul>
      </Card>
    </>
  );
}
