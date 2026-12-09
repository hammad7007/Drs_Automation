"use client";

import { Card, LoadingState, Notice, PageHeader, Stat, pretty, useLoad } from "./ui";

type Analytics = {
  posts_by_status: Record<string, number>;
  total_posts: number;
  published_by_month: { month: string; platform: string; count: number }[];
  average_hours_to_decision: number | string | null;
};

export default function AnalyticsScreen() {
  const { data, error } = useLoad<Analytics>("/analytics");
  if (!data) return error ? <Notice>{error}</Notice> : <LoadingState label="Loading analytics…" />;

  const statuses = Object.entries(data.posts_by_status).sort((a, b) => b[1] - a[1]);
  const largest = Math.max(1, ...statuses.map(([, n]) => n), ...data.published_by_month.map((r) => r.count));
  const hours = data.average_hours_to_decision === null ? null : Number(data.average_hours_to_decision);

  return (
    <>
      <PageHeader
        eyebrow="Practice metrics"
        title="Analytics"
        description="Track single-image poster output, publishing cadence, and your clinical review turnaround time."
      />

      <div className="grid gap-4 sm:grid-cols-3">
        <Stat icon="image" label="Posters created" value={data.total_posts} tone="teal" />
        <Stat icon="share" label="Published" value={data.posts_by_status.published ?? 0} tone="emerald" />
        <Stat
          icon="chart"
          label="Avg. review time"
          value={hours === null ? "—" : hours < 1 ? "< 1 hr" : `${hours} hrs`}
          tone="cyan"
          hint="From draft ready to clinical sign-off"
        />
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Posts by status">
          {statuses.length === 0 && <p className="text-sm text-[var(--text-muted)]">No posts yet.</p>}
          <ul className="flex flex-col gap-3 text-sm">
            {statuses.map(([status, count]) => (
              <li key={status} className="grid grid-cols-[10rem_1fr_2.5rem] items-center gap-3">
                <span className="truncate text-[var(--text-secondary)]">{pretty(status)}</span>
                <span className="h-2 overflow-hidden rounded-full bg-[var(--bg-subtle)]">
                  <span className="block h-full rounded-full bg-[var(--brand-primary)]" style={{ width: `${(count / largest) * 100}%` }} />
                </span>
                <span className="text-right font-semibold text-[var(--text-primary)] tabular-nums">{count}</span>
              </li>
            ))}
          </ul>
        </Card>

        <Card title="Published in the last 6 months">
          {data.published_by_month.length === 0 && <p className="text-sm text-[var(--text-muted)]">Nothing published yet.</p>}
          <ul className="flex flex-col gap-3 text-sm">
            {data.published_by_month.map((row) => (
              <li key={row.month + row.platform} className="grid grid-cols-[10rem_1fr_2.5rem] items-center gap-3">
                <span className="truncate text-[var(--text-secondary)]">
                  {row.month} · {pretty(row.platform)}
                </span>
                <span className="h-2 overflow-hidden rounded-full bg-[var(--bg-subtle)]">
                  <span
                    className={`block h-full rounded-full ${row.platform === "instagram" ? "bg-[var(--brand-accent)]" : "bg-[var(--brand-secondary)]"}`}
                    style={{ width: `${(row.count / largest) * 100}%` }}
                  />
                </span>
                <span className="text-right font-semibold text-[var(--text-primary)] tabular-nums">{row.count}</span>
              </li>
            ))}
          </ul>
          <p className="mt-4 text-xs text-[var(--text-muted)]">
            Counts reflect posts published through Prolume. Social reach and engagement insights are planned for a future release.
          </p>
        </Card>
      </div>
    </>
  );
}
