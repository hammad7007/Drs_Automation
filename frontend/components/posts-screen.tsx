"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";

import { type PostContent, type PostDetail, type PostSummary, api } from "@/lib/api";

import { PublishCard } from "./publish-card";
import {
  Badge,
  Card,
  Icon,
  LoadingState,
  Notice,
  PageHeader,
  type Tone,
  aiButtonClass,
  approveButtonClass,
  buttonClass,
  dangerButtonClass,
  inputClass,
  pretty,
  quietButtonClass,
  useAction,
  useLoad,
} from "./ui";

const STATUS: Record<string, { label: string; tone: Tone; working?: boolean }> = {
  topic_submitted: { label: "Topic submitted", tone: "slate", working: true },
  research_in_progress: { label: "Researching sources", tone: "indigo", working: true },
  content_generation: { label: "Designing poster", tone: "violet", working: true },
  awaiting_approval: { label: "Awaiting approval", tone: "amber" },
  changes_requested: { label: "Applying changes", tone: "cyan", working: true },
  approved: { label: "Approved", tone: "emerald" },
  scheduled: { label: "Scheduled", tone: "teal" },
  published: { label: "Published", tone: "emerald" },
  publishing_failed: { label: "Publishing failed", tone: "red" },
  needs_attention: { label: "Needs attention", tone: "rose" },
  failed: { label: "Failed", tone: "red" },
  rejected: { label: "Rejected", tone: "slate" },
  unpublished: { label: "Unpublished", tone: "slate" },
};

const APPROVED_STATES = ["approved", "scheduled", "published", "publishing_failed", "unpublished"];

const FLAG_TONE = {
  high: "border-[var(--status-error-border)] bg-[var(--status-error-soft)] text-[var(--status-error)]",
  warning: "border-[var(--status-warning-border)] bg-[var(--status-warning-soft)] text-[var(--status-warning)]",
  info: "border-[var(--status-info-border)] bg-[var(--status-info-soft)] text-[var(--status-info)]",
};

const APPROVAL_LABEL: Record<string, string> = {
  pending: "Waiting for your decision",
  approved: "Approved",
  rejected: "Rejected",
  changes_requested: "Changes requested",
  superseded: "Replaced by newer version",
};

const EXAMPLES = [
  "Make it simpler for parents",
  "Add more detail about warning signs",
  "Make it shorter",
  "Use Urdu",
  "Change the illustration",
  "Make it more formal",
];

const PIPELINE_STAGES: { key: string; label: string }[] = [
  { key: "queued", label: "Queued" },
  { key: "researching", label: "Medical Research" },
  { key: "verifying_sources", label: "Source Verification" },
  { key: "writing_draft", label: "Clinical Drafting" },
  { key: "producing", label: "Safety, Translation & Artwork" },
  { key: "rendering_poster", label: "Rendering 1080×1080 Poster" },
  { key: "ready", label: "Ready for Approval" },
];

function stageIndex(post: PostSummary): number {
  const stage = post.progress_stage;
  if (stage === "revising") return 3;
  const idx = PIPELINE_STAGES.findIndex((s) => s.key === stage);
  if (idx >= 0) return idx;
  if (post.status === "topic_submitted") return 0;
  if (post.status === "research_in_progress") return 1;
  if (post.status === "content_generation") return 3;
  if (post.status === "changes_requested") return 4;
  return 6;
}

function GenerationStepper({ post }: { post: PostDetail }) {
  const [elapsedSec, setElapsedSec] = useState(0);
  useEffect(() => {
    const start = Date.now();
    const t = setInterval(() => setElapsedSec(Math.floor((Date.now() - start) / 1000)), 1000);
    return () => clearInterval(t);
  }, [post.id, post.status]);

  const currentIdx = stageIndex(post);
  const isRevision = post.status === "changes_requested";

  return (
    <Card
      title={isRevision ? "Applying your revision request" : "Generating your verified medical poster"}
      description={
        post.progress_message ||
        (isRevision
          ? "Updating content and re-rendering your 1080×1080 poster…"
          : "Researching trusted medical guidelines and rendering your branded poster…")
      }
      aside={
        <span className="inline-flex items-center gap-2 rounded-full border border-[var(--brand-primary-border)] bg-[var(--brand-primary-soft)] px-3 py-1 text-xs font-semibold text-[var(--brand-primary)] tabular-nums">
          <span className="size-2 animate-pulse rounded-full bg-[var(--brand-primary)]" />
          Live · {elapsedSec}s
        </span>
      }
    >
      <ol className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
        {PIPELINE_STAGES.slice(0, 6).map((step, idx) => {
          const done = idx < currentIdx;
          const active = idx === currentIdx;
          return (
            <li
              key={step.key}
              className={`flex items-center gap-2.5 rounded-lg border px-3 py-2.5 text-xs font-medium transition ${
                active
                  ? "border-[var(--brand-primary)] bg-[var(--brand-primary-soft)] text-[var(--brand-primary)]"
                  : done
                    ? "border-[var(--brand-secondary-border)] bg-[var(--brand-secondary-soft)]/50 text-[#1b5a50]"
                    : "border-[var(--border-subtle)] bg-[var(--bg-canvas)] text-[var(--text-muted)]"
              }`}
            >
              <span
                className={`flex size-5 shrink-0 items-center justify-center rounded-full text-[11px] font-semibold ${
                  done
                    ? "bg-[var(--brand-secondary)] text-white"
                    : active
                      ? "bg-[var(--brand-primary)] text-white"
                      : "border border-[var(--border-strong)] bg-white text-[var(--text-muted)]"
                }`}
              >
                {done ? <Icon name="check" className="size-3" /> : idx + 1}
              </span>
              <span className="truncate">{step.label}</span>
            </li>
          );
        })}
      </ol>
      <p className="mt-3 text-xs text-[var(--text-muted)]">
        This page updates automatically every few seconds as each stage completes — you do not need to refresh.
      </p>
    </Card>
  );
}

function StatusBadge({ status }: { status: string }) {
  const meta = STATUS[status] ?? { label: pretty(status), tone: "slate" as Tone };
  return <Badge tone={meta.tone}>{meta.label}</Badge>;
}

export default function PostsScreen() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const selected = searchParams.get("id");
  const { data: posts, reload, error } = useLoad<PostSummary[]>("/posts");
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");

  const working = (posts ?? []).some((p) => STATUS[p.status]?.working);
  useEffect(() => {
    if (!working) return;
    const timer = setInterval(reload, 3500);
    return () => clearInterval(timer);
  }, [working, reload]);

  function openPost(id: string) {
    router.push(`/posts?id=${encodeURIComponent(id)}`);
  }

  function closePost() {
    router.push("/posts");
    reload();
  }

  if (selected) return <PostView id={selected} onBack={closePost} />;

  const filtered = (posts ?? []).filter((post) => {
    if (statusFilter !== "all" && post.status !== statusFilter) return false;
    if (search.trim() && !post.title.toLowerCase().includes(search.trim().toLowerCase())) return false;
    return true;
  });

  return (
    <>
      <PageHeader
        eyebrow="Single-image posters · 1080×1080"
        title="Image posts & approvals"
        description="Every post is researched against trusted medical guidelines and rendered as a branded single-image poster. Open any post to inspect the artwork, review clinical flags, approve, or publish."
      >
        <Link href="/topics" className={buttonClass}>
          Create from topic
        </Link>
      </PageHeader>

      <Notice>{error}</Notice>

      <Card>
        {posts && posts.length > 0 && (
          <div className="mb-4 flex flex-wrap items-center gap-3 border-b border-[var(--border-subtle)] pb-4">
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search posts by title…"
              aria-label="Search posts"
              className={`${inputClass} max-w-xs py-2 text-sm`}
            />
            <select
              aria-label="Filter by status"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className={`${inputClass} !w-auto py-2 text-sm`}
            >
              <option value="all">All statuses ({posts.length})</option>
              <option value="awaiting_approval">Awaiting approval</option>
              <option value="approved">Approved</option>
              <option value="scheduled">Scheduled</option>
              <option value="published">Published</option>
              <option value="research_in_progress">In progress</option>
              <option value="failed">Failed</option>
              <option value="rejected">Rejected</option>
            </select>
          </div>
        )}

        {posts && posts.length === 0 && (
          <div className="flex flex-col items-center gap-2 py-12 text-center">
            <span className="flex size-11 items-center justify-center rounded-xl border border-[var(--brand-primary-border)] bg-[var(--brand-primary-soft)] text-[var(--brand-primary)]">
              <Icon name="image" className="size-5" />
            </span>
            <p className="font-semibold text-[var(--text-primary)]">No image posts yet</p>
            <p className="max-w-md text-sm text-[var(--text-secondary)]">
              Open Topics and choose “Create image post” on any planned topic. Calendar topics also generate automatically the day before their scheduled date.
            </p>
          </div>
        )}
        {posts && posts.length > 0 && filtered.length === 0 && (
          <p className="py-10 text-center text-sm text-[var(--text-muted)]">No posts match your search or filter.</p>
        )}
        <ul className="divide-y divide-[var(--border-subtle)]">
          {filtered.map((post) => (
            <li key={post.id}>
              <button
                onClick={() => openPost(post.id)}
                className="flex w-full flex-col gap-2 rounded-lg px-3 py-4 text-left transition duration-150 hover:bg-[var(--bg-subtle)] sm:flex-row sm:items-center sm:justify-between"
              >
                <span className="flex items-center gap-3.5">
                  <span className="flex size-10 shrink-0 items-center justify-center rounded-lg border border-[var(--brand-primary-border)] bg-[var(--brand-primary-soft)] text-[var(--brand-primary)]">
                    <Icon name="image" className="size-[18px]" />
                  </span>
                  <span>
                    <span className="block font-semibold text-[var(--text-primary)]">{post.title}</span>
                    <span className="text-xs text-[var(--text-muted)]">
                      Single image · {post.languages.map(pretty).join(" + ")}
                      {post.generation_ms ? ` · ${Math.max(1, Math.round(post.generation_ms / 1000))}s` : ""}
                      {post.scheduled_for ? ` · scheduled for ${post.scheduled_for}` : ""}
                      {STATUS[post.status]?.working && post.progress_message ? ` · ${post.progress_message}` : ""}
                    </span>
                  </span>
                </span>
                <StatusBadge status={post.status} />
              </button>
            </li>
          ))}
        </ul>
      </Card>
    </>
  );
}

function PostView({ id, onBack }: { id: string; onBack: () => void }) {
  const router = useRouter();
  const [viewing, setViewing] = useState<number | null>(null);
  const { data: post, reload, error } = useLoad<PostDetail>(`/posts/${id}${viewing ? `?version=${viewing}` : ""}`);
  const { busy, error: actionError, run } = useAction();
  const [language, setLanguage] = useState<string | null>(null);
  const [request, setRequest] = useState("");
  const [caption, setCaption] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [rejecting, setRejecting] = useState(false);
  const [rejectReason, setRejectReason] = useState("");
  const [lightbox, setLightbox] = useState(false);

  const working = post ? STATUS[post.status]?.working : false;
  useEffect(() => {
    if (!post?.id) return;
    window.dispatchEvent(new Event("notifications-updated"));
  }, [post?.id]);

  useEffect(() => {
    if (!working) return;
    const timer = setInterval(reload, 3000);
    return () => clearInterval(timer);
  }, [working, reload]);

  useEffect(() => {
    if (!lightbox) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setLightbox(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [lightbox]);

  if (!post) return error ? <Notice>{error}</Notice> : <LoadingState label="Loading poster details…" />;

  const lang = language && post.version?.content[language] ? language : post.languages[0];
  const content: PostContent | undefined = post.version?.content[lang];
  const imageAsset = post.assets.find((a) => a.language === lang) ?? post.assets[0];
  const rtl = lang === "ur";
  const isCurrent = post.version?.current ?? true;
  const canReview = isCurrent && ["awaiting_approval", "approved", "scheduled"].includes(post.status);
  const canPublish = isCurrent && APPROVED_STATES.includes(post.status);

  const act = (path: string, init: Parameters<typeof api>[1]) =>
    run(async () => {
      await api(`/posts/${id}${path}`, init);
      setRequest("");
      setCaption(null);
      setRejecting(false);
      setRejectReason("");
      await reload();
    });

  async function copyCaption() {
    if (!content) return;
    const full = [content.caption, content.hashtags.join(" ")].filter(Boolean).join("\n\n");
    await navigator.clipboard?.writeText(full).catch(() => {});
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  }

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex flex-wrap items-center gap-2.5">
          <button className={quietButtonClass} onClick={onBack}>
            ← All posts
          </button>
          <StatusBadge status={post.status} />
          <Badge tone="slate">Single image · 1080×1080</Badge>
          {post.generation_ms ? (
            <Badge tone="teal">Generated in {Math.max(1, Math.round(post.generation_ms / 1000))}s</Badge>
          ) : null}
        </div>
        <button
          type="button"
          className={quietButtonClass}
          disabled={busy}
          onClick={() =>
            run(async () => {
              await api(`/posts/${post.id}/duplicate`, { method: "POST" });
              router.push("/topics");
            })
          }
        >
          Reuse topic
        </button>
      </div>

      <h1 className="text-[1.65rem] font-semibold leading-tight tracking-[-0.025em] text-[var(--text-primary)] sm:text-[1.85rem]">
        {post.title}
      </h1>
      <Notice>{actionError}</Notice>

      {working && <GenerationStepper post={post} />}

      {!isCurrent && post.version && (
        <Notice kind="info">
          Viewing earlier version {post.version.number}.{" "}
          <button className="font-semibold underline" onClick={() => setViewing(null)}>
            Return to current version
          </button>
        </Notice>
      )}

      {(post.status === "failed" || post.status === "needs_attention") && (
        <Card>
          <Notice>{post.error}</Notice>
          <button className={`${buttonClass} mt-3`} disabled={busy} onClick={() => act("/retry", { method: "POST" })}>
            Try again
          </button>
        </Card>
      )}
      {post.status === "awaiting_approval" && post.error && <Notice>{post.error}</Notice>}

      {post.flags.length > 0 && (
        <Card title="Clinical safety notes" description="Review before approving for publication">
          <ul className="flex flex-col gap-2">
            {post.flags.map((flag, index) => (
              <li key={index} className={`rounded-lg border px-3.5 py-2.5 text-sm ${FLAG_TONE[flag.severity]}`}>
                <strong className="font-semibold">{pretty(flag.category)}:</strong> {flag.message}
              </li>
            ))}
          </ul>
        </Card>
      )}

      {content && (
        <Card>
          <div className="mb-5 flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border-subtle)] pb-4">
            {post.languages.length > 1 ? (
              <div role="tablist" aria-label="Language" className="inline-flex gap-1 rounded-lg bg-[var(--bg-subtle)] p-1">
                {post.languages.map((code) => (
                  <button
                    key={code}
                    role="tab"
                    aria-selected={code === lang}
                    onClick={() => (setLanguage(code), setCaption(null))}
                    className={`rounded-md px-3.5 py-1.5 text-sm font-medium transition duration-150 ${
                      code === lang
                        ? "bg-white text-[var(--brand-primary)] shadow-[0_1px_2px_rgba(11,45,57,0.08)]"
                        : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                    }`}
                  >
                    {pretty(code)}
                  </button>
                ))}
              </div>
            ) : (
              <Badge tone="teal">{pretty(lang)}</Badge>
            )}

            {imageAsset && (
              <div className="flex flex-wrap gap-2">
                <button type="button" className={quietButtonClass} onClick={() => setLightbox(true)}>
                  <Icon name="expand" className="size-4" /> Inspect full size
                </button>
                <a
                  href={`/api/v1/posts/${post.id}/download?language=${encodeURIComponent(lang)}${viewing ? `&version=${viewing}` : ""}`}
                  download={`${post.title.toLowerCase().replace(/[^a-z0-9]+/g, "-")}-${lang}.jpg`}
                  className={quietButtonClass}
                >
                  <Icon name="download" className="size-4" /> Download JPEG
                </a>
              </div>
            )}
          </div>

          <div className="grid gap-6 lg:grid-cols-[minmax(0,430px)_1fr] lg:items-start">
            {imageAsset && (
              <button
                type="button"
                onClick={() => setLightbox(true)}
                className="group relative overflow-hidden rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-subtle)] p-2 text-left transition duration-150 hover:border-[var(--brand-primary)]"
              >
                {/* eslint-disable-next-line @next/next/no-img-element -- short-lived signed URL */}
                <img
                  src={imageAsset.url}
                  alt={content.title}
                  className="aspect-square w-full rounded-lg object-cover"
                />
                <span className="mt-2 block text-center text-xs font-medium text-[var(--text-muted)] group-hover:text-[var(--brand-primary)]">
                  Click to view full 1080×1080 resolution
                </span>
              </button>
            )}

            <div dir={rtl ? "rtl" : "ltr"} className={`flex flex-col gap-3 text-[var(--text-primary)] ${rtl ? "font-urdu text-lg" : ""}`}>
              <div className="flex flex-wrap items-center justify-between gap-2 font-sans" dir="ltr">
                <h2 className="text-xs font-semibold uppercase tracking-[0.12em] text-[var(--text-muted)]">Post caption</h2>
                <div className="flex items-center gap-2">
                  <button type="button" className={quietButtonClass} onClick={copyCaption}>
                    <Icon name={copied ? "check" : "copy"} className="size-4" /> {copied ? "Copied" : "Copy caption"}
                  </button>
                  {canReview && caption === null && (
                    <button className={quietButtonClass} onClick={() => setCaption(content.caption)}>
                      Edit
                    </button>
                  )}
                </div>
              </div>

              {caption === null ? (
                <p className="whitespace-pre-line rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-4 leading-relaxed">
                  {content.caption}
                </p>
              ) : (
                <div className="flex flex-col gap-2 font-sans" dir="ltr">
                  <textarea
                    aria-label="Caption"
                    dir={rtl ? "rtl" : "ltr"}
                    rows={7}
                    maxLength={3000}
                    value={caption}
                    onChange={(e) => setCaption(e.target.value)}
                    className={`${inputClass} ${rtl ? "font-urdu text-lg" : ""}`}
                  />
                  <p className="text-xs text-[var(--text-muted)]">
                    Saving creates a new version. If this post was already approved, it will require re-approval.
                  </p>
                  <div className="flex gap-2">
                    <button
                      className={buttonClass}
                      disabled={busy || !caption.trim()}
                      onClick={() => act("/caption", { method: "PUT", json: { language: lang, caption } })}
                    >
                      Save caption
                    </button>
                    <button className={quietButtonClass} onClick={() => setCaption(null)}>
                      Cancel
                    </button>
                  </div>
                </div>
              )}

              <p className="text-sm font-medium text-[var(--brand-primary)]">{content.hashtags.join(" ")}</p>
              <p className="font-sans text-xs text-[var(--text-muted)]" dir="auto">
                {content.disclaimer}
              </p>

              <details className="rounded-lg border border-[var(--border-subtle)] bg-white p-3.5 font-sans" dir="ltr">
                <summary className="cursor-pointer text-sm font-medium text-[var(--text-primary)]">
                  View full structured clinical notes
                </summary>
                <div dir={rtl ? "rtl" : "ltr"} className={`mt-3 flex flex-col gap-3 text-sm ${rtl ? "font-urdu text-base" : ""}`}>
                  <p>{content.introduction}</p>
                  <p className="whitespace-pre-line">{content.body}</p>
                  {(
                    [
                      ["Key points", content.key_takeaways],
                      ["What you can do", content.practical_guidance],
                      ["When to see a doctor", content.warning_signs],
                    ] as const
                  ).map(([heading, items]) => (
                    <div key={heading}>
                      <h3 className="font-sans text-xs font-semibold uppercase tracking-wide text-[var(--text-muted)]" dir="ltr">
                        {heading}
                      </h3>
                      <ul className="mt-1 list-disc space-y-1 ps-5">
                        {items.map((item) => (
                          <li key={item}>{item}</li>
                        ))}
                      </ul>
                    </div>
                  ))}
                  <p className="font-semibold text-[var(--brand-primary)]">{content.call_to_action}</p>
                </div>
              </details>
            </div>
          </div>
        </Card>
      )}

      {canPublish && <PublishCard post={post} language={lang} onChange={reload} />}

      {canReview && (
        <Card title={post.status === "awaiting_approval" ? "Clinical sign-off" : "Revise this post"}>
          {post.status !== "awaiting_approval" ? (
            <Notice kind="info">
              You approved this version. Requesting changes or editing the caption withdraws that approval and cancels scheduled jobs until you approve the new version.
            </Notice>
          ) : (
            <div className="flex flex-col gap-3">
              <div className="flex flex-wrap gap-2.5">
                <button className={approveButtonClass} disabled={busy} onClick={() => act("/approve", { method: "POST" })}>
                  <Icon name="check" className="size-4" /> Approve this image post
                </button>
                <button
                  type="button"
                  className={dangerButtonClass}
                  disabled={busy}
                  onClick={() => setRejecting(!rejecting)}
                >
                  {rejecting ? "Cancel rejection" : "Reject post"}
                </button>
              </div>

              {rejecting && (
                <div className="rounded-lg border border-[var(--status-error-border)] bg-[var(--status-error-soft)] p-4">
                  <label htmlFor="reject-reason" className="block text-sm font-medium text-[var(--status-error)]">
                    Reason for rejecting (optional)
                  </label>
                  <textarea
                    id="reject-reason"
                    rows={2}
                    maxLength={500}
                    value={rejectReason}
                    onChange={(e) => setRejectReason(e.target.value)}
                    placeholder="e.g. Clinical nuance does not match our clinic protocol"
                    className={`${inputClass} mt-2`}
                  />
                  <div className="mt-3 flex gap-2">
                    <button
                      type="button"
                      className={dangerButtonClass}
                      disabled={busy}
                      onClick={() => act("/reject", { json: { reason: rejectReason.trim() || null } })}
                    >
                      Confirm rejection
                    </button>
                    <button type="button" className={quietButtonClass} onClick={() => setRejecting(false)}>
                      Cancel
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}

          <div className="mt-5 flex flex-col gap-2.5 border-t border-[var(--border-subtle)] pt-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <label htmlFor="change-request" className="text-sm font-medium text-[var(--text-primary)]">
                Request revisions in plain words
              </label>
              <Badge tone={post.revisions_remaining === 0 ? "rose" : "teal"}>
                {post.revisions_remaining} of {post.revisions_limit} {post.is_trial ? "trial " : ""}revisions left
              </Badge>
            </div>
            {post.revisions_remaining === 0 ? (
              <div className="rounded-lg border border-[var(--brand-accent-border)] bg-[var(--brand-accent-soft)] p-3.5 text-sm text-[#7a361d]">
                You have used all {post.revisions_limit} AI revisions for this post. You can still edit the caption directly above
                {post.is_trial ? (
                  <>
                    , or{" "}
                    <Link href="/subscription" className="font-semibold text-[var(--brand-primary)] underline">
                      upgrade your plan
                    </Link>{" "}
                    for more revisions per post.
                  </>
                ) : (
                  "."
                )}
              </div>
            ) : (
              <>
                <textarea
                  id="change-request"
                  rows={2}
                  maxLength={1000}
                  value={request}
                  onChange={(e) => setRequest(e.target.value)}
                  placeholder="e.g. Simplify the wording for parents, or replace the illustration"
                  className={inputClass}
                />
                <div className="flex flex-wrap gap-1.5">
                  {EXAMPLES.map((example) => (
                    <button
                      key={example}
                      type="button"
                      className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-subtle)] px-2.5 py-1 text-xs font-medium text-[var(--text-secondary)] transition duration-150 hover:border-[var(--brand-primary-border)] hover:text-[var(--brand-primary)]"
                      onClick={() => setRequest(example)}
                    >
                      {example}
                    </button>
                  ))}
                </div>
                <button
                  className={`${aiButtonClass} mt-1 self-start`}
                  disabled={busy || request.trim().length < 3}
                  onClick={() => act("/feedback", { json: { text: request } })}
                >
                  {busy ? "Submitting revision…" : "Send revision request"}
                </button>
              </>
            )}
          </div>
        </Card>
      )}

      {post.history.length > 0 && (
        <Card title="Version history">
          <ol className="divide-y divide-[var(--border-subtle)]">
            {post.history.map((entry) => (
              <li key={entry.number} className="py-3.5 text-sm first:pt-0 last:pb-0">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="font-semibold text-[var(--text-primary)]">
                    Version {entry.number}
                    {entry.current ? " (current)" : ""} · {entry.created_by === "ai" ? "AI drafted" : "Doctor edited"} ·{" "}
                    <span className="font-normal text-[var(--text-muted)]">
                      {new Date(entry.created_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}
                    </span>
                  </p>
                  {post.version?.number !== entry.number && (
                    <button className={quietButtonClass} onClick={() => setViewing(entry.current ? null : entry.number)}>
                      View
                    </button>
                  )}
                </div>
                <p className="mt-0.5 text-xs text-[var(--text-muted)]">{APPROVAL_LABEL[entry.approval ?? ""] ?? "No decision recorded"}</p>
                {entry.feedback.map((note, index) => (
                  <p key={index} className="mt-1 text-[var(--text-secondary)]">
                    <span className="font-medium text-[var(--text-primary)]">
                      {note.kind === "rejection" ? "Reason: " : note.kind === "edit" ? "" : "Requested: "}
                    </span>
                    {note.text}
                    {note.response ? <span className="text-[var(--text-muted)]"> → {note.response}</span> : null}
                  </p>
                ))}
              </li>
            ))}
          </ol>
        </Card>
      )}

      {post.research && (
        <Card title="Verified research & citations" description="Every claim checked verbatim against its medical reference">
          <p className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3.5 text-sm leading-relaxed text-[var(--text-secondary)]">
            {post.research.summary}
          </p>
          <ul className="mt-4 divide-y divide-[var(--border-subtle)]">
            {post.research.claims.map((claim, index) => (
              <li key={index} className="py-3.5 text-sm first:pt-0 last:pb-0">
                <p className="font-medium text-[var(--text-primary)]">
                  <Badge tone={claim.verified ? "emerald" : "rose"}>{claim.verified ? "Verified" : "Not used"}</Badge>{" "}
                  <span className="ml-1.5">{claim.claim}</span>
                </p>
                <blockquote className="mt-2 border-s-2 border-[var(--brand-primary)]/40 ps-3 text-[var(--text-secondary)]">
                  “{claim.quote}”
                </blockquote>
                <a
                  href={claim.source_url}
                  target="_blank"
                  rel="noreferrer"
                  className="mt-1.5 inline-block text-xs font-semibold text-[var(--brand-primary)] hover:underline"
                >
                  {claim.source_title} ↗
                </a>
                {claim.note && <p className="mt-1 text-xs text-[var(--status-error)]">{claim.note}</p>}
              </li>
            ))}
          </ul>
        </Card>
      )}

      {/* Full-resolution lightbox */}
      {lightbox && imageAsset && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Full resolution poster preview"
          className="fixed inset-0 z-50 flex items-center justify-center bg-[#0b2d39]/85 p-4 backdrop-blur-xs"
          onClick={() => setLightbox(false)}
        >
          <div className="relative flex max-h-[92vh] max-w-[92vh] flex-col gap-3" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between gap-4 text-white">
              <span className="truncate text-sm font-medium">
                {post.title} ({pretty(lang)})
              </span>
              <div className="flex items-center gap-2">
                <a
                  href={`/api/v1/posts/${post.id}/download?language=${encodeURIComponent(lang)}${viewing ? `&version=${viewing}` : ""}`}
                  download={`${post.title.toLowerCase().replace(/[^a-z0-9]+/g, "-")}-${lang}.jpg`}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-white/15 px-3 py-1.5 text-xs font-medium text-white hover:bg-white/25"
                >
                  <Icon name="download" className="size-3.5" /> Download
                </a>
                <button
                  type="button"
                  aria-label="Close preview"
                  onClick={() => setLightbox(false)}
                  className="inline-flex items-center justify-center rounded-lg bg-white/15 p-1.5 text-white hover:bg-white/25"
                >
                  <Icon name="close" className="size-4" />
                </button>
              </div>
            </div>
            {/* eslint-disable-next-line @next/next/no-img-element -- short-lived signed URL */}
            <img
              src={imageAsset.url}
              alt={content?.title ?? post.title}
              className="max-h-[82vh] w-auto rounded-lg object-contain shadow-2xl"
            />
          </div>
        </div>
      )}
    </>
  );
}
