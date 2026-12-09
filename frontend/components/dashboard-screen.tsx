"use client";

import Link from "next/link";

import type { PostSummary, Profile, Topic } from "@/lib/api";

import {
  Badge,
  Card,
  Icon,
  LoadingState,
  Notice,
  PageHeader,
  Stat,
  buttonClass,
  pretty,
  quietButtonClass,
  today,
  useLoad,
} from "./ui";

type SubOverview = {
  plan: { code: string; name: string };
  status: string;
  is_trial: boolean;
  period_end: string;
  posts_used: number;
  posts_limit: number;
  posts_remaining: number;
  limit_reached: boolean;
  revisions_per_post: number;
};

type Analytics = {
  posts_by_status: Record<string, number>;
  total_posts: number;
  published_by_month: { month: string; platform: string; count: number }[];
  average_hours_to_decision: number | string | null;
};

type PipelineBucket = {
  key: string;
  label: string;
  color: string;
  count: number;
};

function lastSixMonths(): { key: string; label: string }[] {
  const out: { key: string; label: string }[] = [];
  const now = new Date();
  for (let i = 5; i >= 0; i -= 1) {
    const d = new Date(now.getFullYear(), now.getMonth() - i, 1);
    const key = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
    const label = d.toLocaleDateString(undefined, { month: "short" });
    out.push({ key, label });
  }
  return out;
}

function PipelineDonut({ buckets, total }: { buckets: PipelineBucket[]; total: number }) {
  const size = 168;
  const stroke = 20;
  const radius = (size - stroke) / 2;
  const circumference = 2 * Math.PI * radius;
  const nonZero = buckets.filter((b) => b.count > 0);

  const segments = nonZero.reduce<(PipelineBucket & { length: number; dashOffset: number; endFraction: number })[]>(
    (acc, bucket) => {
      const startFraction = acc.length > 0 ? acc[acc.length - 1].endFraction : 0;
      const fraction = total > 0 ? bucket.count / total : 0;
      return [
        ...acc,
        {
          ...bucket,
          length: fraction * circumference,
          dashOffset: -startFraction * circumference,
          endFraction: startFraction + fraction,
        },
      ];
    },
    [],
  );

  return (
    <div className="relative flex size-[168px] shrink-0 items-center justify-center">
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} className="-rotate-90" role="img" aria-label={`Content pipeline donut chart showing ${total} total posters`}>
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke="#EBF1F3"
          strokeWidth={stroke}
        />
        {segments.map((seg) => (
          <circle
            key={seg.key}
            cx={size / 2}
            cy={size / 2}
            r={radius}
            fill="none"
            stroke={seg.color}
            strokeWidth={stroke}
            strokeDasharray={`${Math.max(seg.length - (segments.length > 1 ? 2 : 0), 1)} ${circumference}`}
            strokeDashoffset={seg.dashOffset}
          />
        ))}
      </svg>
      <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center">
        <span className="text-3xl font-semibold tracking-tight text-[var(--text-primary)] tabular-nums">{total}</span>
        <span className="text-[11px] font-medium uppercase tracking-wider text-[var(--text-muted)]">
          {total === 1 ? "Poster" : "Posters"}
        </span>
      </div>
    </div>
  );
}

function QuotaGauge({ used, limit, danger }: { used: number; limit: number; danger: boolean }) {
  const size = 136;
  const stroke = 13;
  const radius = (size - stroke) / 2;
  const circumference = 2 * Math.PI * radius;
  const pct = limit > 0 ? Math.min(1, used / limit) : 0;
  const filled = pct * circumference;
  const remaining = Math.max(0, limit - used);

  return (
    <div className="relative flex size-[136px] shrink-0 items-center justify-center">
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} className="-rotate-90" role="img" aria-label={`${remaining} of ${limit} posts remaining`}>
        <circle cx={size / 2} cy={size / 2} r={radius} fill="none" stroke="#EBF1F3" strokeWidth={stroke} />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke={danger ? "#D96B43" : "#0D6E7A"}
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeDasharray={`${filled} ${circumference}`}
        />
      </svg>
      <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center">
        <span className="text-2xl font-semibold tracking-tight text-[var(--text-primary)] tabular-nums">
          {remaining}
        </span>
        <span className="text-[11px] font-medium text-[var(--text-muted)]">of {limit} left</span>
      </div>
    </div>
  );
}

function MonthlyBarChart({
  data,
}: {
  data: { key: string; label: string; created: number; ready: number }[];
}) {
  const maxVal = Math.max(2, ...data.flatMap((d) => [d.created, d.ready]));
  const width = 460;
  const height = 188;
  const padTop = 22;
  const padBottom = 28;
  const padLeft = 26;
  const padRight = 10;
  const chartW = width - padLeft - padRight;
  const chartH = height - padTop - padBottom;
  const groupW = chartW / data.length;
  const barW = Math.min(18, (groupW - 14) / 2);

  const ticks = [0, Math.ceil(maxVal / 2), maxVal];

  return (
    <div className="w-full overflow-x-auto">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="h-[196px] w-full min-w-[320px]"
        role="img"
        aria-label="Monthly posters created versus approved and published over the last six months"
      >
        {ticks.map((t) => {
          const y = padTop + chartH - (t / maxVal) * chartH;
          return (
            <g key={t}>
              <line
                x1={padLeft}
                x2={width - padRight}
                y1={y}
                y2={y}
                stroke="#E4ECEF"
                strokeDasharray={t === 0 ? undefined : "3 3"}
              />
              <text
                x={padLeft - 6}
                y={y + 3.5}
                textAnchor="end"
                fontSize="10"
                fill="#64748B"
                className="tabular-nums"
              >
                {t}
              </text>
            </g>
          );
        })}

        {data.map((row, idx) => {
          const cx = padLeft + idx * groupW + groupW / 2;
          const hCreated = (row.created / maxVal) * chartH;
          const hReady = (row.ready / maxVal) * chartH;
          const yCreated = padTop + chartH - hCreated;
          const yReady = padTop + chartH - hReady;
          return (
            <g key={row.key}>
              <rect
                x={cx - barW - 2}
                y={yCreated}
                width={barW}
                height={Math.max(hCreated, row.created > 0 ? 3 : 0)}
                rx="4"
                fill="#0D6E7A"
              />
              {row.created > 0 && (
                <text
                  x={cx - barW / 2 - 2}
                  y={yCreated - 5}
                  textAnchor="middle"
                  fontSize="10"
                  fontWeight="600"
                  fill="#0B2D39"
                >
                  {row.created}
                </text>
              )}

              <rect
                x={cx + 2}
                y={yReady}
                width={barW}
                height={Math.max(hReady, row.ready > 0 ? 3 : 0)}
                rx="4"
                fill="#3D9A8B"
              />
              {row.ready > 0 && (
                <text
                  x={cx + barW / 2 + 2}
                  y={yReady - 5}
                  textAnchor="middle"
                  fontSize="10"
                  fontWeight="600"
                  fill="#2C7A6E"
                >
                  {row.ready}
                </text>
              )}

              <text
                x={cx}
                y={height - 8}
                textAnchor="middle"
                fontSize="11"
                fontWeight="500"
                fill="#475569"
              >
                {row.label}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

export default function DashboardScreen() {
  const { data: profile } = useLoad<Profile>("/profile");
  const { data: topics, error } = useLoad<Topic[]>("/topics?limit=200");
  const { data: posts } = useLoad<PostSummary[]>("/posts");
  const { data: sub } = useLoad<SubOverview>("/subscription");
  const { data: analytics } = useLoad<Analytics>("/analytics");

  if (!profile || !topics || !posts) {
    return error ? <Notice>{error}</Notice> : <LoadingState label="Loading your practice overview…" />;
  }

  const planned = topics.filter((t) => t.status === "accepted");
  const scheduled = planned.filter((t) => t.scheduled_for && t.scheduled_for >= today());
  const waiting = topics.filter((t) => t.status === "suggested").length;
  const usedTopics = topics.filter((t) => t.status === "used").length;
  const count = (status: string) => posts.filter((p) => p.status === status).length;
  const toApprove = count("awaiting_approval");
  const publishedCount = count("published");
  const approvedOrScheduled = count("approved") + count("scheduled");
  const inProgress =
    count("topic_submitted") +
    count("research_in_progress") +
    count("content_generation") +
    count("changes_requested");
  const attention = count("needs_attention") + count("publishing_failed");

  const pipelineBuckets: PipelineBucket[] = [
    { key: "published", label: "Published", color: "#3D9A8B", count: publishedCount },
    { key: "ready", label: "Approved & scheduled", color: "#0D6E7A", count: approvedOrScheduled },
    { key: "review", label: "Awaiting clinical review", color: "#D97706", count: toApprove },
    { key: "working", label: "Generating / revising", color: "#0284C7", count: inProgress },
    { key: "attention", label: "Needs attention", color: "#D96B43", count: attention },
  ];

  // Build last-6-months activity chart series from posts + analytics
  const months = lastSixMonths();
  const createdByMonth: Record<string, number> = {};
  const readyByMonth: Record<string, number> = {};
  for (const p of posts) {
    const key = (p.created_at || "").slice(0, 7);
    if (key) {
      createdByMonth[key] = (createdByMonth[key] ?? 0) + 1;
      if (["approved", "scheduled", "published"].includes(p.status)) {
        readyByMonth[key] = (readyByMonth[key] ?? 0) + 1;
      }
    }
  }
  for (const row of analytics?.published_by_month ?? []) {
    const key = row.month.slice(0, 7);
    readyByMonth[key] = Math.max(readyByMonth[key] ?? 0, row.count);
  }
  const monthlySeries = months.map((m) => ({
    ...m,
    created: createdByMonth[m.key] ?? 0,
    ready: readyByMonth[m.key] ?? 0,
  }));

  const topicTotal = Math.max(1, waiting + planned.length + usedTopics);
  const hours =
    analytics?.average_hours_to_decision === null || analytics?.average_hours_to_decision === undefined
      ? null
      : Number(analytics.average_hours_to_decision);

  return (
    <>
      <PageHeader
        eyebrow="Practice overview"
        title={`Welcome back, ${profile.display_name}`}
        description="Your patient-education pipeline and visual analytics at a glance — evidence-verified posters ready for clinical approval and multi-channel distribution."
      >
        <Link href="/topics" className={buttonClass}>
          Add a topic
        </Link>
        <Link href="/posts" className={quietButtonClass}>
          View image posts
        </Link>
      </PageHeader>

      {toApprove > 0 && (
        <Link
          href="/posts"
          className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[var(--brand-accent-border)] bg-[var(--brand-accent-soft)] px-5 py-3.5 text-[#7a361d] transition duration-150 hover:border-[#e6b3a0]"
        >
          <span className="flex items-center gap-3 text-sm font-medium">
            <span className="flex size-8 items-center justify-center rounded-lg bg-[var(--brand-accent)]/15 text-[var(--brand-accent)]">
              <Icon name="image" className="size-4" />
            </span>
            <span>
              <strong className="font-semibold text-[#5a2410]">
                {toApprove} image post{toApprove > 1 ? "s" : ""}
              </strong>{" "}
              awaiting your clinical approval before publishing.
            </span>
          </span>
          <span className="inline-flex items-center gap-1 text-sm font-semibold text-[var(--brand-primary)]">
            Review now <Icon name="arrow" className="size-4" />
          </span>
        </Link>
      )}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Stat icon="topics" label="Topic suggestions" value={waiting} tone={waiting ? "teal" : "slate"} hint="Ready to accept or schedule" />
        <Stat
          icon="calendar"
          label="Scheduled ahead"
          value={scheduled.length}
          tone="cyan"
          hint={scheduled[0] ? `Next: ${scheduled[0].scheduled_for}` : "Nothing scheduled"}
        />
        <Stat
          icon="image"
          label="Awaiting approval"
          value={toApprove}
          tone={toApprove ? "amber" : "slate"}
          hint={hours === null ? "Requires clinician sign-off" : `Avg. sign-off: ${hours < 1 ? "< 1 hr" : `${hours} hrs`}`}
        />
        <Stat
          icon="share"
          label="Approved & published"
          value={publishedCount + approvedOrScheduled}
          tone="emerald"
          hint={`${publishedCount} published · ${approvedOrScheduled} ready to share`}
        />
      </div>

      {/* Visual Analytics Row */}
      <div className="grid gap-6 lg:grid-cols-2">
        <Card
          title="Content pipeline"
          description="Visual breakdown of your 1080×1080 patient posters by stage"
          aside={
            <Link href="/posts" className="text-xs font-semibold text-[var(--brand-primary)] hover:underline">
              All posts →
            </Link>
          }
        >
          {posts.length === 0 ? (
            <div className="flex flex-col items-center gap-4 py-4 sm:flex-row">
              <PipelineDonut buckets={pipelineBuckets} total={0} />
              <div className="text-sm text-[var(--text-secondary)]">
                <p className="font-medium text-[var(--text-primary)]">No posters generated yet</p>
                <p className="mt-1">
                  Open{" "}
                  <Link href="/topics" className="font-medium text-[var(--brand-primary)] underline">
                    Topics
                  </Link>{" "}
                  and press “Create image post”, or schedule topics on your{" "}
                  <Link href="/calendar" className="font-medium text-[var(--brand-primary)] underline">
                    Calendar
                  </Link>
                  .
                </p>
              </div>
            </div>
          ) : (
            <div className="flex flex-col items-center gap-6 sm:flex-row">
              <PipelineDonut buckets={pipelineBuckets} total={posts.length} />
              <ul className="flex w-full flex-1 flex-col gap-3">
                {pipelineBuckets.map((bucket) => {
                  const pct = posts.length > 0 ? Math.round((bucket.count / posts.length) * 100) : 0;
                  return (
                    <li key={bucket.key} className="flex flex-col gap-1">
                      <div className="flex items-center justify-between text-xs">
                        <span className="flex items-center gap-2 font-medium text-[var(--text-secondary)]">
                          <span className="size-2.5 rounded-full" style={{ backgroundColor: bucket.color }} />
                          {bucket.label}
                        </span>
                        <span className="font-semibold text-[var(--text-primary)] tabular-nums">
                          {bucket.count} <span className="font-normal text-[var(--text-muted)]">({pct}%)</span>
                        </span>
                      </div>
                      <div className="h-2 w-full overflow-hidden rounded-full bg-[var(--bg-subtle)]">
                        <div
                          className="h-full rounded-full transition-all duration-300"
                          style={{ width: `${pct}%`, backgroundColor: bucket.color }}
                        />
                      </div>
                    </li>
                  );
                })}
              </ul>
            </div>
          )}
        </Card>

        <Card
          title="6-month content activity"
          description="Posters created vs. approved & published each month"
          aside={
            <div className="flex items-center gap-3 text-xs text-[var(--text-secondary)]">
              <span className="inline-flex items-center gap-1.5">
                <span className="size-2.5 rounded-xs bg-[#0D6E7A]" />
                Created
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="size-2.5 rounded-xs bg-[#3D9A8B]" />
                Ready / Published
              </span>
            </div>
          }
        >
          <MonthlyBarChart data={monthlySeries} />
        </Card>
      </div>

      {/* Plan Gauge + Topic Funnel & Upcoming Schedule */}
      <div className="grid gap-6 lg:grid-cols-3">
        {sub && (
          <Card
            title={sub.plan.name}
            description={sub.is_trial ? "Trial post allowance" : "Monthly post allowance"}
            aside={
              <Badge tone={sub.limit_reached || sub.status === "expired" ? "rose" : "teal"}>
                {sub.status === "expired" ? "Expired" : sub.limit_reached ? "Limit reached" : "Active"}
              </Badge>
            }
          >
            <div className="flex flex-col items-center gap-4 text-center">
              <QuotaGauge
                used={sub.posts_used}
                limit={sub.posts_limit}
                danger={sub.limit_reached || sub.status === "expired"}
              />
              <div className="space-y-1 text-xs text-[var(--text-secondary)]">
                <p>
                  <strong className="text-[var(--text-primary)]">{sub.posts_used}</strong> of{" "}
                  <strong className="text-[var(--text-primary)]">{sub.posts_limit}</strong>{" "}
                  {sub.is_trial ? "trial" : "monthly"} posts generated
                </p>
                <p>Up to {sub.revisions_per_post} revisions per post · failed posts never deduct credits</p>
              </div>
              <Link
                href="/subscription"
                className={sub.limit_reached || sub.status === "expired" ? buttonClass : quietButtonClass}
              >
                {sub.limit_reached || sub.status === "expired" ? "Upgrade plan" : "Manage subscription"}
              </Link>
            </div>
          </Card>
        )}

        <div className={sub ? "lg:col-span-2" : "lg:col-span-3"}>
          <Card
            title="Topic queue & upcoming schedule"
            description="Pipeline balance and next topics queued on your content calendar"
            aside={
              <Link href="/calendar" className="text-xs font-semibold text-[var(--brand-primary)] hover:underline">
                Open calendar →
              </Link>
            }
          >
            {/* Topic funnel visual bar */}
            <div className="mb-5 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3.5">
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-xs">
                <span className="font-semibold text-[var(--text-primary)]">Topic funnel</span>
                <div className="flex flex-wrap items-center gap-3 text-[var(--text-secondary)]">
                  <span className="inline-flex items-center gap-1.5">
                    <span className="size-2 rounded-full bg-[#D97706]" /> Suggested ({waiting})
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <span className="size-2 rounded-full bg-[#0D6E7A]" /> Accepted ({planned.length})
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <span className="size-2 rounded-full bg-[#3D9A8B]" /> Used ({usedTopics})
                  </span>
                </div>
              </div>
              <div className="flex h-2.5 w-full overflow-hidden rounded-full bg-[var(--bg-subtle)]">
                {waiting > 0 && (
                  <div style={{ width: `${(waiting / topicTotal) * 100}%`, backgroundColor: "#D97706" }} />
                )}
                {planned.length > 0 && (
                  <div style={{ width: `${(planned.length / topicTotal) * 100}%`, backgroundColor: "#0D6E7A" }} />
                )}
                {usedTopics > 0 && (
                  <div style={{ width: `${(usedTopics / topicTotal) * 100}%`, backgroundColor: "#3D9A8B" }} />
                )}
              </div>
            </div>

            {scheduled.length === 0 ? (
              <p className="py-2 text-sm text-[var(--text-secondary)]">
                Nothing scheduled yet.{" "}
                <Link href="/calendar" className="font-medium text-[var(--brand-primary)] underline">
                  Plan your month
                </Link>{" "}
                to have verified posters prepared automatically one day ahead.
              </p>
            ) : (
              <ul className="divide-y divide-[var(--border-subtle)]">
                {scheduled.slice(0, 5).map((topic) => (
                  <li key={topic.id} className="flex items-center gap-3 py-2.5 text-sm">
                    <time
                      dateTime={topic.scheduled_for!}
                      className="w-24 shrink-0 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-2 py-1 text-center text-xs font-medium text-[var(--text-secondary)] tabular-nums"
                    >
                      {new Date(`${topic.scheduled_for}T00:00:00`).toLocaleDateString(undefined, {
                        weekday: "short",
                        day: "numeric",
                        month: "short",
                      })}
                    </time>
                    <span className="min-w-0 flex-1 truncate font-medium text-[var(--text-primary)]">{topic.title}</span>
                    <Badge tone={topic.source === "manual" ? "teal" : "slate"}>{pretty(topic.source)}</Badge>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      </div>
    </>
  );
}
