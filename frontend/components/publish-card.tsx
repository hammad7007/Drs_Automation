"use client";

import Link from "next/link";
import { useState } from "react";

import { type PostDetail, type ShareKit, type SocialAccount, api } from "@/lib/api";

import { Card, Notice, buttonClass, inputClass, pretty, quietButtonClass, useAction, useLoad } from "./ui";

const JOB_LABEL: Record<string, string> = {
  scheduled: "Scheduled",
  publishing: "Publishing…",
  published: "Published",
  failed: "Failed",
  cancelled: "Cancelled",
  removed: "Removed",
};

const when = (iso: string) => new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });

/** Publish, schedule, share to WhatsApp and unpublish. Shown only for an approved version. */
export function PublishCard({ post, language, onChange }: { post: PostDetail; language: string; onChange: () => void }) {
  const { data: accounts } = useLoad<SocialAccount[]>("/social");
  const { busy, error, setError, run } = useAction();
  const [chosen, setChosen] = useState<string[]>([]);
  const [time, setTime] = useState("");
  const [note, setNote] = useState("");

  const act = (action: () => Promise<unknown>) =>
    run(async () => {
      setNote("");
      await action();
      onChange();
    });

  const publish = () =>
    act(async () => {
      await api(`/posts/${post.id}/publish`, {
        json: { account_ids: chosen, language, when: time ? new Date(time).toISOString() : null },
      });
      setChosen([]);
      setTime("");
    });

  // WhatsApp cannot be posted to automatically, so the doctor shares from their own phone.
  const share = () =>
    run(async () => {
      setNote("");
      const kit = await api<ShareKit>(`/posts/${post.id}/share?language=${language}`);
      const files = await Promise.all(
        kit.images.map(async (url, index) => {
          const blob = await (await fetch(url)).blob();
          return new File([blob], `post-${index + 1}.jpg`, { type: "image/jpeg" });
        }),
      );
      if (navigator.canShare?.({ files })) {
        // The caption is copied too, because some apps drop the text when images are attached.
        await navigator.clipboard?.writeText(kit.caption).catch(() => {});
        await navigator.share({ files, text: kit.caption }).catch((e: Error) => {
          if (e.name !== "AbortError") throw e;
        });
        setNote("If the caption did not appear with the images, paste it: it has been copied.");
      } else if (files.length === 0) {
        window.open(`https://wa.me/?text=${encodeURIComponent(kit.caption)}`, "_blank", "noopener");
      } else {
        // Desktop browsers cannot hand images to WhatsApp: download them and copy the caption instead.
        for (const file of files) {
          const link = document.createElement("a");
          link.href = URL.createObjectURL(file);
          link.download = file.name;
          link.click();
          URL.revokeObjectURL(link.href);
        }
        await navigator.clipboard?.writeText(kit.caption).catch(() => {});
        setNote("The images were downloaded and the caption copied. Open WhatsApp, attach the images and paste. On your phone this is one tap.");
      }
    });

  const usable = (accounts ?? []).filter((a) => a.status === "connected");
  const live = post.publishing.some((j) => j.status === "published" || j.status === "scheduled");

  return (
    <Card title="Publish">
      <div className="flex flex-col gap-4">
        {accounts && accounts.length === 0 && (
          <p className="text-sm text-slate-600">
            No Facebook or Instagram account connected yet.{" "}
            <Link href="/social" className="font-medium text-teal-800 underline">
              Connect one
            </Link>{" "}
            to publish from here. You can still share to WhatsApp below.
          </p>
        )}
        {(accounts ?? []).length > 0 && (
          <>
            <fieldset>
              <legend className="mb-1 text-sm font-medium text-slate-700">Publish the {pretty(language)} version to</legend>
              <div className="flex flex-wrap gap-x-5 gap-y-2">
                {(accounts ?? []).map((account) => (
                  <label key={account.id} className="flex items-center gap-2 text-sm text-slate-700">
                    <input
                      type="checkbox"
                      className="size-4 accent-teal-700"
                      disabled={account.status !== "connected"}
                      checked={chosen.includes(account.id)}
                      onChange={(e) =>
                        setChosen(e.target.checked ? [...chosen, account.id] : chosen.filter((id) => id !== account.id))
                      }
                    />
                    {pretty(account.platform)}: {account.name}
                    {account.status !== "connected" && (
                      <Link href="/social" className="text-red-700 underline">
                        reconnect
                      </Link>
                    )}
                  </label>
                ))}
              </div>
            </fieldset>
            <div className="flex flex-wrap items-end gap-3">
              <label className="flex flex-col gap-1 text-sm font-medium text-slate-700">
                When (leave empty to publish now)
                <input
                  type="datetime-local"
                  value={time}
                  onChange={(e) => setTime(e.target.value)}
                  className={`${inputClass} w-auto`}
                />
              </label>
              <button className={buttonClass} disabled={busy || chosen.length === 0 || usable.length === 0} onClick={publish}>
                {time ? "Schedule" : "Publish now"}
              </button>
            </div>
          </>
        )}

        <div className="flex flex-wrap gap-2 border-t border-slate-200 pt-4">
          <button className={quietButtonClass} disabled={busy} onClick={share}>
            Share to WhatsApp
          </button>
          {live && (
            <button
              className={quietButtonClass}
              disabled={busy}
              onClick={() => {
                if (window.confirm("Take this post down and cancel anything still scheduled?")) {
                  act(() => api(`/posts/${post.id}/unpublish`, { method: "POST" }));
                }
              }}
            >
              Unpublish
            </button>
          )}
        </div>
        <Notice>{error}</Notice>
        {note && <Notice kind="info">{note}</Notice>}

        {post.publishing.length > 0 && (
          <ul className="divide-y divide-slate-200 rounded-lg border border-slate-200">
            {post.publishing.map((job) => (
              <li key={job.id} className="flex flex-col gap-1 px-3 py-2 text-sm sm:flex-row sm:items-center sm:justify-between">
                <span>
                  <span className="font-medium text-slate-900">
                    {pretty(job.platform)}: {job.account}
                  </span>{" "}
                  <span className="text-slate-500">
                    · {pretty(job.language)} · {JOB_LABEL[job.status] ?? job.status}
                    {job.status === "scheduled" ? ` for ${when(job.scheduled_at)}` : ""}
                    {job.published_at && job.status === "published" ? ` ${when(job.published_at)}` : ""}
                  </span>
                  {job.error && <span className="block text-red-700">{job.error}</span>}
                </span>
                <span className="flex shrink-0 items-center gap-2">
                  {job.url && job.status === "published" && (
                    <a href={job.url} target="_blank" rel="noreferrer" className="text-teal-800 underline">
                      View post
                    </a>
                  )}
                  {job.status === "failed" && (
                    <button
                      className={quietButtonClass}
                      disabled={busy}
                      onClick={() => {
                        setError("");
                        act(() => api(`/publishing/${job.id}/retry`, { method: "POST" }));
                      }}
                    >
                      Retry
                    </button>
                  )}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </Card>
  );
}
