"use client";

import Link from "next/link";

import { type Inbox, api } from "@/lib/api";

import { Card, Notice, quietButtonClass, useAction, useLoad } from "./ui";

export default function NotificationsScreen() {
  const { data: inbox, reload, error } = useLoad<Inbox>("/notifications");
  const { busy, error: actionError, run } = useAction();

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-bold text-slate-900">Notifications</h1>
        {inbox && inbox.unread > 0 && (
          <button
            className={quietButtonClass}
            disabled={busy}
            onClick={() => run(async () => void (await api("/notifications/read", { method: "POST" }), await reload()))}
          >
            Mark all as read
          </button>
        )}
      </div>
      <Notice>{error || actionError}</Notice>
      <Card>
        {inbox && inbox.items.length === 0 && (
          <p className="py-6 text-center text-sm text-slate-500">Nothing yet. You will be told here when a draft is ready.</p>
        )}
        <ul className="divide-y divide-slate-200">
          {(inbox?.items ?? []).map((item) => (
            <li key={item.id} className="flex items-start gap-3 py-3">
              <span
                aria-label={item.read ? "Read" : "Unread"}
                className={`mt-2 size-2 shrink-0 rounded-full ${item.read ? "bg-transparent" : "bg-teal-600"}`}
              />
              <div className="min-w-0">
                <p className={`text-slate-900 ${item.read ? "" : "font-semibold"}`}>{item.title}</p>
                <p className="text-sm text-slate-600">{item.body}</p>
                <p className="text-xs text-slate-400">
                  {new Date(item.created_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}
                  {item.post_id || item.kind === "topics_suggested" ? " · " : ""}
                  {item.post_id && (
                    <Link href="/posts" className="text-teal-800 underline">
                      Open posts
                    </Link>
                  )}
                  {item.kind === "topics_suggested" && (
                    <Link href="/topics" className="text-teal-800 underline">
                      Open topics
                    </Link>
                  )}
                </p>
              </div>
            </li>
          ))}
        </ul>
      </Card>
    </>
  );
}
