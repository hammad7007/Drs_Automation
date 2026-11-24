"use client";

import Link from "next/link";

import type { Branding, PostSummary, Profile, SocialAccount, Topic } from "@/lib/api";

import { Badge, Card, Icon, type IconName, Notice, PageHeader, Stat, type Tone, buttonClass, pretty, today, useLoad } from "./ui";

// The content pipeline, in the order a post moves through it.
const PIPELINE: { status: string; label: string; tone: Tone }[] = [
  { status: "research_in_progress", label: "Research in progress", tone: "indigo" },
  { status: "content_generation", label: "Writing and designing", tone: "indigo" },
  { status: "awaiting_approval", label: "Awaiting your approval", tone: "amber" },
  { status: "changes_requested", label: "Changes being applied", tone: "indigo" },
  { status: "approved", label: "Approved", tone: "teal" },
  { status: "scheduled", label: "Scheduled", tone: "teal" },
  { status: "published", label: "Published", tone: "teal" },
  { status: "publishing_failed", label: "Publishing failed", tone: "red" },
  { status: "needs_attention", label: "Needs your attention", tone: "red" },
];

export default function DashboardScreen() {
  const { data: profile } = useLoad<Profile>("/profile");
  const { data: brand } = useLoad<Branding>("/branding");
  const { data: accounts } = useLoad<SocialAccount[]>("/social");
  const { data: topics, error } = useLoad<Topic[]>("/topics?limit=200");
  const { data: posts } = useLoad<PostSummary[]>("/posts");

  if (!profile || !brand || !accounts || !topics || !posts) return <Notice>{error}</Notice>;

  const planned = topics.filter((t) => t.status === "accepted");
  const scheduled = planned.filter((t) => t.scheduled_for && t.scheduled_for >= today());
  const waiting = topics.filter((t) => t.status === "suggested").length;
  const count = (status: string) => posts.filter((p) => p.status === status).length;
  const toApprove = count("awaiting_approval");

  // The setup guide: each step links to the screen where it is done.
  const steps: { done: boolean; title: string; text: string; href: string; action: string; icon: IconName }[] = [
    { done: profile.onboarding_completed, title: "Complete your doctor profile", text: "Name, specialty, audience, languages and tone.", href: "/profile", action: "Open profile", icon: "user" },
    { done: Boolean(brand.logo_url), title: "Add your logo and brand colours", text: "Used on every image we design for you.", href: "/brand", action: "Open brand", icon: "brand" },
    { done: accounts.length > 0, title: "Link Facebook and Instagram", text: "Sign in with Facebook once; WhatsApp needs no linking.", href: "/social", action: "Link accounts", icon: "share" },
    { done: topics.length > 0, title: "Add your first topics", text: "Type your own or let the AI suggest some.", href: "/topics", action: "Add topics", icon: "topics" },
    { done: scheduled.length > 0 || posts.length > 0, title: "Plan your month", text: "Fill the calendar so posts are prepared automatically.", href: "/calendar", action: "Open calendar", icon: "calendar" },
    { done: posts.some((p) => !["awaiting_approval", "research_in_progress", "content_generation", "topic_submitted"].includes(p.status)), title: "Review and approve a post", text: "Nothing is published until you approve it.", href: "/posts", action: "Review posts", icon: "posts" },
  ]; // prettier-ignore
  const completed = steps.filter((s) => s.done).length;
  const nextStep = steps.find((s) => !s.done);

  return (
    <>
      <PageHeader
        title={`Welcome, ${profile.display_name}`}
        description="Your content pipeline at a glance: what is planned, what is waiting for you, and what has gone out."
      >
        <Link href="/topics" className={buttonClass}>
          <Icon name="topics" className="size-4" /> Add a topic
        </Link>
      </PageHeader>

      {toApprove > 0 && (
        <Link href="/posts" className="flex items-center justify-between gap-3 rounded-2xl border border-amber-200 bg-amber-50 p-4 text-amber-900 shadow-sm hover:border-amber-300">
          <span className="flex items-center gap-3 font-medium">
            <Icon name="posts" /> {toApprove} post{toApprove > 1 ? "s are" : " is"} waiting for your approval
          </span>
          <span className="flex items-center gap-1 text-sm font-semibold">
            Review now <Icon name="arrow" className="size-4" />
          </span>
        </Link>
      )}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Stat icon="topics" label="AI suggestions to review" value={waiting} tone={waiting ? "amber" : "slate"} />
        <Stat icon="calendar" label="Scheduled ahead" value={scheduled.length} hint={scheduled[0] ? `Next: ${scheduled[0].scheduled_for}` : "Nothing scheduled"} />
        <Stat icon="posts" label="Awaiting your approval" value={toApprove} tone={toApprove ? "amber" : "slate"} />
        <Stat icon="share" label="Published" value={count("published")} />
      </div>

      {nextStep && (
        <Card
          title="Getting started"
          description={`${completed} of ${steps.length} steps done`}
          aside={
            <div className="h-2 w-40 overflow-hidden rounded-full bg-slate-200" role="progressbar" aria-valuenow={completed} aria-valuemin={0} aria-valuemax={steps.length}>
              <div className="h-full rounded-full bg-teal-600" style={{ width: `${(completed / steps.length) * 100}%` }} />
            </div>
          }
        >
          <ol className="grid gap-3 md:grid-cols-2">
            {steps.map((step, index) => (
              <li key={step.title} className={`flex items-start gap-3 rounded-xl border p-3.5 ${step.done ? "border-slate-200 bg-slate-50" : "border-teal-200 bg-white"}`}>
                <span className={`flex size-9 shrink-0 items-center justify-center rounded-full text-sm font-bold ${step.done ? "bg-teal-600 text-white" : "bg-teal-50 text-teal-700"}`}>
                  {step.done ? <Icon name="check" className="size-4" /> : index + 1}
                </span>
                <div className="min-w-0 flex-1">
                  <p className={`font-medium ${step.done ? "text-slate-500 line-through" : "text-slate-900"}`}>{step.title}</p>
                  <p className="text-sm text-slate-500">{step.text}</p>
                  {!step.done && (
                    <Link href={step.href} className="mt-1.5 inline-flex items-center gap-1 text-sm font-semibold text-teal-700 hover:text-teal-900">
                      {step.action} <Icon name="arrow" className="size-4" />
                    </Link>
                  )}
                </div>
              </li>
            ))}
          </ol>
        </Card>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Content pipeline" description="Where every post is right now">
          {posts.length === 0 ? (
            <p className="text-sm text-slate-500">No posts yet. Add a topic and press “Create post”, or plan your calendar.</p>
          ) : (
            <ul className="flex flex-col gap-2">
              {PIPELINE.filter((stage) => count(stage.status) > 0).map((stage) => (
                <li key={stage.status} className="flex items-center justify-between rounded-lg border border-slate-100 px-3 py-2 text-sm">
                  <span className="text-slate-700">{stage.label}</span>
                  <Badge tone={stage.tone}>{count(stage.status)}</Badge>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card
          title="Coming up"
          description="Your next scheduled topics"
          aside={
            <Link href="/calendar" className="text-sm font-semibold text-teal-700 hover:text-teal-900">
              Open calendar
            </Link>
          }
        >
          {scheduled.length === 0 ? (
            <p className="text-sm text-slate-500">
              Nothing scheduled.{" "}
              <Link href="/calendar" className="font-semibold text-teal-700 underline">
                Plan your month with AI
              </Link>
              .
            </p>
          ) : (
            <ul className="flex flex-col gap-2">
              {scheduled.slice(0, 5).map((topic) => (
                <li key={topic.id} className="flex items-center gap-3 rounded-lg border border-slate-100 px-3 py-2 text-sm">
                  <time dateTime={topic.scheduled_for!} className="w-24 shrink-0 font-semibold text-teal-800">
                    {new Date(`${topic.scheduled_for}T00:00:00`).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" })}
                  </time>
                  <span className="min-w-0 flex-1 truncate text-slate-700">{topic.title}</span>
                  <span className="text-xs text-slate-400">{pretty(topic.source)}</span>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </>
  );
}
