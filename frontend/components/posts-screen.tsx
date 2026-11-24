"use client";

import { useEffect, useState } from "react";

import { type PostContent, type PostDetail, type PostSummary, api } from "@/lib/api";

import { PublishCard } from "./publish-card";
import { Card, Notice, PageHeader, buttonClass, inputClass, pretty, quietButtonClass, useAction, useLoad } from "./ui";

// What the doctor sees for each pipeline status, and whether work is still going on.
const STATUS: Record<string, { label: string; tone: string; working?: boolean }> = {
  topic_submitted: { label: "Topic submitted", tone: "bg-slate-100 text-slate-700", working: true },
  research_in_progress: { label: "Research in progress", tone: "bg-sky-100 text-sky-800", working: true },
  content_generation: { label: "Writing and designing", tone: "bg-sky-100 text-sky-800", working: true },
  awaiting_approval: { label: "Awaiting your approval", tone: "bg-amber-100 text-amber-900" },
  changes_requested: { label: "Applying your changes", tone: "bg-sky-100 text-sky-800", working: true },
  approved: { label: "Approved", tone: "bg-emerald-100 text-emerald-800" },
  scheduled: { label: "Scheduled", tone: "bg-emerald-100 text-emerald-800" },
  published: { label: "Published", tone: "bg-emerald-100 text-emerald-800" },
  publishing_failed: { label: "Publishing failed", tone: "bg-red-100 text-red-800" },
  needs_attention: { label: "Needs your attention", tone: "bg-red-100 text-red-800" },
  failed: { label: "Failed", tone: "bg-red-100 text-red-800" },
  rejected: { label: "Rejected", tone: "bg-slate-200 text-slate-700" },
  unpublished: { label: "Unpublished", tone: "bg-slate-200 text-slate-700" },
};

// Statuses in which the current version carries the doctor's approval.
const APPROVED_STATES = ["approved", "scheduled", "published", "publishing_failed", "unpublished"];

const FLAG_TONE = {
  high: "border-red-300 bg-red-50 text-red-900",
  warning: "border-amber-300 bg-amber-50 text-amber-900",
  info: "border-slate-200 bg-slate-50 text-slate-700",
};

const APPROVAL_LABEL: Record<string, string> = {
  pending: "Waiting for your decision",
  approved: "Approved",
  rejected: "Rejected",
  changes_requested: "You asked for changes",
  superseded: "Replaced by a newer version",
};

const EXAMPLES = [
  "Make it simpler for parents",
  "Add more detail about warning signs",
  "Make it shorter",
  "Use Urdu",
  "Change the image",
  "Make it more professional",
];

function StatusBadge({ status }: { status: string }) {
  const meta = STATUS[status] ?? { label: pretty(status), tone: "bg-slate-100 text-slate-700" };
  return <span className={`rounded-full px-2.5 py-1 text-xs font-medium ${meta.tone}`}>{meta.label}</span>;
}

export default function PostsScreen() {
  const { data: posts, reload, error } = useLoad<PostSummary[]>("/posts");
  const [selected, setSelected] = useState<string | null>(null);

  // Keep the list fresh while anything is still being generated.
  const working = (posts ?? []).some((p) => STATUS[p.status]?.working);
  useEffect(() => {
    if (!working) return;
    const timer = setInterval(reload, 5000);
    return () => clearInterval(timer);
  }, [working, reload]);

  if (selected) return <PostView id={selected} onBack={() => (setSelected(null), reload())} />;

  return (
    <>
      <PageHeader
        title="Posts and approvals"
        description="Every post and where it is: being researched, waiting for your approval, scheduled or published. Open one to review it."
      />
      <Notice>{error}</Notice>
      <Card>
        {posts && posts.length === 0 && (
          <p className="py-6 text-center text-sm text-slate-500">
            No posts yet. Open Topics and choose “Create post” on a planned topic. Topics on your calendar are
            started automatically the day before they are due.
          </p>
        )}
        <ul className="divide-y divide-slate-200">
          {(posts ?? []).map((post) => (
            <li key={post.id}>
              <button
                onClick={() => setSelected(post.id)}
                className="flex w-full flex-col gap-1 py-3 text-left hover:bg-slate-50 sm:flex-row sm:items-center sm:justify-between"
              >
                <span>
                  <span className="block font-medium text-slate-900">{post.title}</span>
                  <span className="text-sm text-slate-500">
                    {pretty(post.format)} · {post.languages.map(pretty).join(" + ")}
                    {post.scheduled_for ? ` · for ${post.scheduled_for}` : ""}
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
  const [viewing, setViewing] = useState<number | null>(null); // an earlier version, or null for the current one
  const { data: post, reload, error } = useLoad<PostDetail>(`/posts/${id}${viewing ? `?version=${viewing}` : ""}`);
  const { busy, error: actionError, run } = useAction();
  const [language, setLanguage] = useState<string | null>(null);
  const [request, setRequest] = useState("");
  const [caption, setCaption] = useState<string | null>(null); // non-null while editing

  const working = post ? STATUS[post.status]?.working : false;
  useEffect(() => {
    if (!working) return;
    const timer = setInterval(reload, 5000);
    return () => clearInterval(timer);
  }, [working, reload]);

  if (!post) return <Notice>{error}</Notice>;

  const lang = language && post.version?.content[language] ? language : post.languages[0];
  const content: PostContent | undefined = post.version?.content[lang];
  const slides = post.assets.filter((a) => a.language === lang);
  const rtl = lang === "ur";
  const isCurrent = post.version?.current ?? true;
  const canReview = isCurrent && ["awaiting_approval", "approved", "scheduled"].includes(post.status);
  const canPublish = isCurrent && APPROVED_STATES.includes(post.status);

  const act = (path: string, init: Parameters<typeof api>[1]) =>
    run(async () => {
      await api(`/posts/${id}${path}`, init);
      setRequest("");
      setCaption(null);
      await reload();
    });

  return (
    <>
      <div className="flex flex-wrap items-center gap-3">
        <button className={quietButtonClass} onClick={onBack}>
          ← All posts
        </button>
        <StatusBadge status={post.status} />
      </div>
      <h1 className="text-2xl font-bold text-slate-900">{post.title}</h1>
      <Notice>{actionError}</Notice>

      {working && (
        <Notice kind="info">
          {post.status === "changes_requested"
            ? "Applying your changes. This usually takes under a minute; the page updates itself."
            : "Working on it. Research usually takes two to three minutes; this page updates itself."}
        </Notice>
      )}

      {!isCurrent && post.version && (
        <Notice kind="info">
          You are looking at version {post.version.number}, which is not the current one.{" "}
          <button className="font-medium underline" onClick={() => setViewing(null)}>
            Back to the current version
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
        <Card title="Check before approving">
          <ul className="flex flex-col gap-2">
            {post.flags.map((flag, index) => (
              <li key={index} className={`rounded-lg border px-3 py-2 text-sm ${FLAG_TONE[flag.severity]}`}>
                <strong>{pretty(flag.category)}:</strong> {flag.message}
              </li>
            ))}
          </ul>
        </Card>
      )}

      {content && (
        <Card>
          {post.languages.length > 1 && (
            <div role="tablist" aria-label="Language" className="mb-4 flex gap-1">
              {post.languages.map((code) => (
                <button
                  key={code}
                  role="tab"
                  aria-selected={code === lang}
                  onClick={() => (setLanguage(code), setCaption(null))}
                  className={`rounded-lg px-3 py-1.5 text-sm font-medium ${
                    code === lang ? "bg-teal-700 text-white" : "text-slate-600 hover:bg-slate-100"
                  }`}
                >
                  {pretty(code)}
                </button>
              ))}
            </div>
          )}
          {slides.length > 0 && (
            <div className="mb-5 flex snap-x gap-3 overflow-x-auto pb-2">
              {slides.map((slide) => (
                // eslint-disable-next-line @next/next/no-img-element -- short-lived signed URL
                <img
                  key={slide.position}
                  src={slide.url}
                  alt={`Slide ${slide.position} of ${slides.length}`}
                  className="w-72 shrink-0 snap-start rounded-lg border border-slate-200 sm:w-80"
                />
              ))}
            </div>
          )}
          <div dir={rtl ? "rtl" : "ltr"} className="flex flex-col gap-3 text-slate-800">
            <div className="flex items-center justify-between gap-3" dir="ltr">
              <h2 className="text-lg font-semibold">Caption</h2>
              {canReview && caption === null && (
                <button className={quietButtonClass} onClick={() => setCaption(content.caption)}>
                  Edit caption
                </button>
              )}
            </div>
            {caption === null ? (
              <p className="whitespace-pre-line">{content.caption}</p>
            ) : (
              <div className="flex flex-col gap-2" dir="ltr">
                <textarea
                  aria-label="Caption"
                  dir={rtl ? "rtl" : "ltr"}
                  rows={7}
                  maxLength={3000}
                  value={caption}
                  onChange={(e) => setCaption(e.target.value)}
                  className={inputClass}
                />
                <p className="text-sm text-slate-500">
                  Saving creates a new version. If this post was already approved, it will need your approval again.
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
            <p className="text-teal-800">{content.hashtags.join(" ")}</p>
            <p className="text-sm text-slate-500">{content.disclaimer}</p>
            <details className="rounded-lg border border-slate-200 p-3">
              <summary className="cursor-pointer text-sm font-medium">Full text</summary>
              <div className="mt-3 flex flex-col gap-3 text-sm">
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
                    <h3 className="font-semibold" dir="ltr">
                      {heading}
                    </h3>
                    <ul className="list-disc ps-5">
                      {items.map((item) => (
                        <li key={item}>{item}</li>
                      ))}
                    </ul>
                  </div>
                ))}
                <p>{content.call_to_action}</p>
              </div>
            </details>
          </div>
        </Card>
      )}

      {canPublish && <PublishCard post={post} language={lang} onChange={reload} />}

      {canReview && (
        <Card title={post.status === "awaiting_approval" ? "Your decision" : "Change this post"}>
          {post.status !== "awaiting_approval" ? (
            <Notice kind="info">
              You approved this version. Asking for changes or editing the caption withdraws that approval and
              cancels anything scheduled; the new version will need your approval again.
            </Notice>
          ) : (
            <div className="flex flex-wrap gap-2">
              <button className={buttonClass} disabled={busy} onClick={() => act("/approve", { method: "POST" })}>
                Approve this version
              </button>
              <button
                className={quietButtonClass}
                disabled={busy}
                onClick={() => {
                  const reason = window.prompt("Reject this post? You can add a reason (optional).");
                  if (reason !== null) act("/reject", { json: { reason: reason.trim() || null } });
                }}
              >
                Reject
              </button>
            </div>
          )}
          <div className="mt-5 flex flex-col gap-2 border-t border-slate-200 pt-4">
            <label htmlFor="change-request" className="text-sm font-medium text-slate-700">
              Ask for changes in your own words
            </label>
            <textarea
              id="change-request"
              rows={2}
              maxLength={1000}
              value={request}
              onChange={(e) => setRequest(e.target.value)}
              placeholder="For example: make it simpler for parents"
              className={inputClass}
            />
            <div className="flex flex-wrap gap-2">
              {EXAMPLES.map((example) => (
                <button
                  key={example}
                  type="button"
                  className="rounded-full border border-slate-300 px-3 py-1 text-xs text-slate-700 hover:bg-slate-50"
                  onClick={() => setRequest(example)}
                >
                  {example}
                </button>
              ))}
            </div>
            <button
              className={`${quietButtonClass} self-start`}
              disabled={busy || request.trim().length < 3}
              onClick={() => act("/feedback", { json: { text: request } })}
            >
              Send change request
            </button>
          </div>
        </Card>
      )}

      {post.history.length > 0 && (
        <Card title="Version history">
          <ol className="flex flex-col gap-3">
            {post.history.map((entry) => (
              <li key={entry.number} className="rounded-lg border border-slate-200 p-3 text-sm">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="font-medium text-slate-900">
                    Version {entry.number}
                    {entry.current ? " (current)" : ""} · {entry.created_by === "ai" ? "written by AI" : "edited by you"} ·{" "}
                    {new Date(entry.created_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}
                  </p>
                  {post.version?.number !== entry.number && (
                    <button className={quietButtonClass} onClick={() => setViewing(entry.current ? null : entry.number)}>
                      View
                    </button>
                  )}
                </div>
                <p className="text-slate-600">{APPROVAL_LABEL[entry.approval ?? ""] ?? "No decision recorded"}</p>
                {entry.feedback.map((note, index) => (
                  <p key={index} className="mt-1 text-slate-700">
                    <span className="font-medium">
                      {note.kind === "rejection" ? "Reason: " : note.kind === "edit" ? "" : "You asked: "}
                    </span>
                    {note.text}
                    {note.response ? <span className="text-slate-500"> → {note.response}</span> : null}
                  </p>
                ))}
              </li>
            ))}
          </ol>
        </Card>
      )}

      {post.research && (
        <Card title="Research and sources">
          <p className="text-slate-700">{post.research.summary}</p>
          <ul className="mt-4 flex flex-col gap-3">
            {post.research.claims.map((claim, index) => (
              <li key={index} className="rounded-lg border border-slate-200 p-3 text-sm">
                <p className="font-medium text-slate-900">
                  <span className={claim.verified ? "text-emerald-700" : "text-red-700"}>
                    {claim.verified ? "✓ Verified" : "✗ Not used"}
                  </span>{" "}
                  — {claim.claim}
                </p>
                <blockquote className="mt-1 border-s-2 border-slate-300 ps-3 text-slate-600">“{claim.quote}”</blockquote>
                <a href={claim.source_url} target="_blank" rel="noreferrer" className="mt-1 inline-block text-teal-800 underline">
                  {claim.source_title}
                </a>
                {claim.note && <p className="text-red-700">{claim.note}</p>}
              </li>
            ))}
          </ul>
        </Card>
      )}
    </>
  );
}
