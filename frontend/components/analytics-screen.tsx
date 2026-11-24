"use client";

import { Card, Notice, pretty, useLoad } from "./ui";

type Analytics = {
  posts_by_status: Record<string, number>;
  total_posts: number;
  published_by_month: { month: string; platform: string; count: number }[];
  average_hours_to_decision: number | string | null;
};

export default function AnalyticsScreen() {
  const { data, error } = useLoad<Analytics>("/analytics");
  if (!data) return <Notice>{error}</Notice>;

  const statuses = Object.entries(data.posts_by_status).sort((a, b) => b[1] - a[1]);
  const largest = Math.max(1, ...statuses.map(([, n]) => n), ...data.published_by_month.map((r) => r.count));
  const hours = data.average_hours_to_decision === null ? null : Number(data.average_hours_to_decision);

  return (
    <>
      <h1 className="text-2xl font-bold text-slate-900">Analytics</h1>
      <div className="grid gap-4 sm:grid-cols-3">
        {(
          [
            ["Posts created", data.total_posts],
            ["Published", data.posts_by_status.published ?? 0],
            ["Average time to your decision", hours === null ? "—" : hours < 1 ? "under 1 hour" : `${hours} hours`],
          ] as const
        ).map(([label, value]) => (
          <div key={label} className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <p className="text-2xl font-bold text-teal-800">{value}</p>
            <p className="text-sm text-slate-600">{label}</p>
          </div>
        ))}
      </div>

      <Card title="Posts by status">
        {statuses.length === 0 && <p className="text-sm text-slate-500">No posts yet.</p>}
        <ul className="flex flex-col gap-2 text-sm">
          {statuses.map(([status, count]) => (
            <li key={status} className="grid grid-cols-[10rem_1fr_2rem] items-center gap-3">
              <span className="text-slate-700">{pretty(status)}</span>
              <span className="h-3 rounded-full bg-teal-700" style={{ width: `${(count / largest) * 100}%` }} />
              <span className="text-right font-medium text-slate-900">{count}</span>
            </li>
          ))}
        </ul>
      </Card>

      <Card title="Published in the last six months">
        {data.published_by_month.length === 0 && <p className="text-sm text-slate-500">Nothing published yet.</p>}
        <ul className="flex flex-col gap-2 text-sm">
          {data.published_by_month.map((row) => (
            <li key={row.month + row.platform} className="grid grid-cols-[10rem_1fr_2rem] items-center gap-3">
              <span className="text-slate-700">
                {row.month} · {pretty(row.platform)}
              </span>
              <span className="h-3 rounded-full bg-teal-700" style={{ width: `${(row.count / largest) * 100}%` }} />
              <span className="text-right font-medium text-slate-900">{row.count}</span>
            </li>
          ))}
        </ul>
        <p className="mt-4 text-sm text-slate-500">
          These numbers come from this app. Likes, comments and reach from Facebook and Instagram are not collected yet.
        </p>
      </Card>
    </>
  );
}
