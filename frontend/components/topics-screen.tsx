"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { ApiError, type Topic, api } from "@/lib/api";

import {
  Badge,
  Card,
  Icon,
  Notice,
  PageHeader,
  aiButtonClass,
  approveButtonClass,
  buttonClass,
  dangerButtonClass,
  inputClass,
  pretty,
  quietButtonClass,
  today,
  useAction,
  useLoad,
} from "./ui";

const TABS = [
  ["accepted", "Planned"],
  ["suggested", "AI Suggestions"],
  ["used", "Used"],
  ["rejected", "Rejected"],
] as const;
type Tab = (typeof TABS)[number][0];

const MEDICAL_TEMPLATES = [
  { label: "Myth vs Fact", starter: "Myth vs Fact: " },
  { label: "Warning Signs", starter: "Warning signs of " },
  { label: "Parent / Patient Tip", starter: "Practical tips for parents on " },
  { label: "Seasonal Care", starter: "Seasonal health guide: preventing " },
  { label: "Preventive Care", starter: "How to prevent " },
  { label: "Common FAQ", starter: "Common patient question: " },
];

type SubQuota = {
  is_trial: boolean;
  status: string;
  posts_used: number;
  posts_limit: number;
  posts_remaining: number;
  limit_reached: boolean;
};

export default function TopicsScreen() {
  const router = useRouter();
  const { data: topics, reload, error: loadError } = useLoad<Topic[]>("/topics?limit=200");
  const { data: sub } = useLoad<SubQuota>("/subscription");
  const { busy, error, run } = useAction();
  const [creatingId, setCreatingId] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("accepted");
  const [title, setTitle] = useState("");
  const [day, setDay] = useState("");
  const [similar, setSimilar] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editingTitle, setEditingTitle] = useState("");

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

  const saveEdit = (topicId: string) =>
    run(async () => {
      await api(`/topics/${topicId}`, { method: "PATCH", json: { title: editingTitle.trim() } });
      setEditingId(null);
      setEditingTitle("");
      await reload();
    });

  const shown = (topics ?? []).filter((t) => t.status === tab);
  const count = (status: Tab) => (topics ?? []).filter((t) => t.status === status).length;

  return (
    <>
      <PageHeader
        eyebrow="Content planning"
        title="Topics"
        description="Add patient questions from your clinic or generate specialty topic ideas. Press “Create image post” on any planned topic to research and render its poster right away."
      >
        {sub && (
          <Badge tone={sub.limit_reached || sub.status === "expired" ? "rose" : "teal"}>
            {sub.status === "expired"
              ? "Plan expired"
              : `${sub.posts_remaining} of ${sub.posts_limit} ${sub.is_trial ? "trial" : "monthly"} posts left`}
          </Badge>
        )}
        <button className={aiButtonClass} disabled={busy} onClick={suggest}>
          {busy && !creatingId ? "Generating ideas…" : "Suggest 5 topics"}
        </button>
      </PageHeader>

      {sub && (sub.limit_reached || sub.status === "expired") && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[var(--brand-accent-border)] bg-[var(--brand-accent-soft)] px-5 py-3.5 text-sm text-[#7a361d]">
          <span>
            {sub.status === "expired"
              ? "Your subscription has ended. Upgrade to generate new posts."
              : `You have used all ${sub.posts_limit} posts in your ${sub.is_trial ? "free trial" : "current plan"}. Upgrade to generate additional posters.`}
          </span>
          <Link href="/subscription" className={buttonClass}>
            Upgrade plan
          </Link>
        </div>
      )}

      <Card title="Add a topic">
        <div className="mb-3 flex flex-wrap items-center gap-1.5">
          <span className="text-xs font-medium text-[var(--text-muted)]">Quick medical templates:</span>
          {MEDICAL_TEMPLATES.map((tpl) => (
            <button
              key={tpl.label}
              type="button"
              onClick={() => setTitle(tpl.starter)}
              className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-2.5 py-1 text-xs font-medium text-[var(--text-secondary)] transition duration-150 hover:border-[var(--brand-primary-border)] hover:text-[var(--brand-primary)]"
            >
              {tpl.label}
            </button>
          ))}
        </div>
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            add(false);
          }}
          className="grid gap-3 sm:grid-cols-[1fr_auto_auto] sm:items-end"
        >
          <label className="flex flex-col gap-1.5 text-sm font-medium text-[var(--text-primary)]">
            Topic title
            <input
              required
              minLength={3}
              maxLength={200}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g. When is a child's fever an emergency?"
              className={inputClass}
            />
          </label>
          <label className="flex flex-col gap-1.5 text-sm font-medium text-[var(--text-primary)]">
            Post date (optional)
            <input type="date" min={today()} value={day} onChange={(e) => setDay(e.target.value)} className={inputClass} />
          </label>
          <button className={buttonClass} disabled={busy}>
            Add topic
          </button>
        </form>
        {similar && (
          <button type="button" className={`${quietButtonClass} mt-3`} disabled={busy} onClick={() => add(true)}>
            Add anyway
          </button>
        )}
      </Card>

      <Notice>{error || loadError}</Notice>

      <Card>
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div role="tablist" aria-label="Topic lists" className="inline-flex flex-wrap gap-1 rounded-lg bg-[var(--bg-subtle)] p-1">
            {TABS.map(([value, label]) => (
              <button
                key={value}
                role="tab"
                aria-selected={tab === value}
                onClick={() => {
                  setTab(value);
                  setEditingId(null);
                }}
                className={`rounded-md px-3 py-1.5 text-sm font-medium transition duration-150 tabular-nums ${
                  tab === value
                    ? "bg-white text-[var(--brand-primary)] shadow-[0_1px_2px_rgba(11,45,57,0.08)]"
                    : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                }`}
              >
                {label} ({count(value)})
              </button>
            ))}
          </div>
        </div>

        {topics && shown.length === 0 && (
          <p className="py-10 text-center text-sm text-[var(--text-muted)]">
            {tab === "suggested"
              ? "No suggestions waiting. Click “Suggest 5 topics” above."
              : tab === "accepted"
                ? "No planned topics yet. Add one above or accept a suggestion."
                : tab === "used"
                  ? "Topics appear here once an image post has been created from them."
                  : "No rejected topics."}
          </p>
        )}

        <ul className="divide-y divide-[var(--border-subtle)]">
          {shown.map((topic) => (
            <li key={topic.id} className="flex flex-col gap-3 py-4 sm:flex-row sm:items-center sm:justify-between">
              <div className="min-w-0 flex-1">
                {editingId === topic.id ? (
                  <div className="flex flex-wrap items-center gap-2">
                    <input
                      aria-label="Edit topic title"
                      value={editingTitle}
                      onChange={(e) => setEditingTitle(e.target.value)}
                      minLength={3}
                      maxLength={200}
                      className={`${inputClass} max-w-md py-1.5 text-sm`}
                    />
                    <button
                      type="button"
                      className={buttonClass}
                      disabled={busy || editingTitle.trim().length < 3}
                      onClick={() => saveEdit(topic.id)}
                    >
                      Save
                    </button>
                    <button
                      type="button"
                      className={quietButtonClass}
                      onClick={() => {
                        setEditingId(null);
                        setEditingTitle("");
                      }}
                    >
                      Cancel
                    </button>
                  </div>
                ) : (
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="font-semibold text-[var(--text-primary)]">{topic.title}</p>
                    <Badge tone={topic.source === "ai" ? "cyan" : topic.source === "calendar" ? "teal" : "slate"}>
                      {pretty(topic.source)}
                    </Badge>
                    {topic.scheduled_for && topic.status === "used" && (
                      <span className="text-xs text-[var(--text-muted)] tabular-nums">{topic.scheduled_for}</span>
                    )}
                  </div>
                )}
                {topic.notes && <p className="mt-1 text-sm text-[var(--text-secondary)]">{topic.notes}</p>}
              </div>

              <div className="flex shrink-0 flex-wrap items-center gap-2">
                {topic.status === "suggested" && (
                  <>
                    <button
                      className={approveButtonClass}
                      disabled={busy}
                      onClick={() => act(() => api(`/topics/${topic.id}/accept`, { method: "POST" }))}
                    >
                      <Icon name="check" className="size-4" /> Accept
                    </button>
                    <button
                      className={dangerButtonClass}
                      disabled={busy}
                      onClick={() => act(() => api(`/topics/${topic.id}/reject`, { method: "POST" }))}
                    >
                      Dismiss
                    </button>
                  </>
                )}

                {topic.status === "accepted" && (
                  <>
                    <button
                      className={buttonClass}
                      disabled={busy || Boolean(sub && (sub.limit_reached || sub.status === "expired"))}
                      onClick={() =>
                        run(async () => {
                          setCreatingId(topic.id);
                          try {
                            const created = await api<{ id: string }>("/posts", {
                              json: { topic_id: topic.id, format: "single_image" },
                            });
                            router.push(`/posts?id=${created.id}`);
                          } finally {
                            setCreatingId(null);
                          }
                        })
                      }
                    >
                      <Icon name="image" className="size-4" />{" "}
                      {creatingId === topic.id ? "Starting generation…" : "Create image post"}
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
                      className={`${inputClass} !w-[9.75rem] py-2 text-sm`}
                    />
                    <button
                      type="button"
                      className={quietButtonClass}
                      disabled={busy}
                      onClick={() => {
                        setEditingId(topic.id);
                        setEditingTitle(topic.title);
                      }}
                    >
                      <Icon name="edit" className="size-4" /> Rename
                    </button>
                    <button
                      className={dangerButtonClass}
                      disabled={busy}
                      onClick={() => act(() => api(`/topics/${topic.id}`, { method: "DELETE" }))}
                    >
                      Delete
                    </button>
                  </>
                )}

                {topic.status === "used" && (
                  <Link href="/posts" className={quietButtonClass}>
                    View posts →
                  </Link>
                )}
              </div>
            </li>
          ))}
        </ul>
      </Card>
    </>
  );
}
