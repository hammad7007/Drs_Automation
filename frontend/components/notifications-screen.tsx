"use client";

import { useRouter } from "next/navigation";

import { type Inbox, api } from "@/lib/api";

import { Badge, Card, Notice, PageHeader, type Tone, quietButtonClass, useAction, useLoad } from "./ui";

const KIND_TONE: Record<string, Tone> = {
  draft_ready: "amber",
  revision_ready: "teal",
  published: "emerald",
  payment_received: "emerald",
  topics_suggested: "cyan",
  needs_attention: "rose",
  failed: "red",
  publishing_failed: "red",
  subscription_expiring: "amber",
  subscription_expired: "rose",
  subscription_updated: "teal",
};

function targetFor(item: Inbox["items"][number]): { href: string; label: string } | null {
  if (item.post_id) return { href: `/posts?id=${encodeURIComponent(item.post_id)}`, label: "Open post →" };
  if (item.kind === "topics_suggested") return { href: "/topics", label: "Open topics →" };
  if (item.kind.startsWith("subscription_") || item.kind === "payment_received") {
    return { href: "/subscription", label: "View subscription →" };
  }
  return null;
}

export default function NotificationsScreen() {
  const router = useRouter();
  const { data: inbox, reload, error } = useLoad<Inbox>("/notifications");
  const { busy, error: actionError, run } = useAction();

  const notifySidebar = () => {
    if (typeof window !== "undefined") {
      window.dispatchEvent(new Event("notifications-updated"));
    }
  };

  const openNotification = async (item: Inbox["items"][number]) => {
    const dest = targetFor(item);
    if (!item.read) {
      await api(`/notifications/${item.id}/read`, { method: "POST" }).catch(() => {});
      notifySidebar();
    }
    if (dest) {
      router.push(dest.href);
    } else if (!item.read) {
      await reload();
    }
  };

  const markAllRead = () =>
    run(async () => {
      await api("/notifications/read", { method: "POST" });
      notifySidebar();
      await reload();
    });

  return (
    <>
      <PageHeader
        eyebrow="Inbox"
        title="Notifications"
        description="Updates when image posters are ready for review, published to your channels, or need your attention. Click any notification to open it and mark it as read."
      >
        {inbox && inbox.unread > 0 && (
          <button type="button" className={quietButtonClass} disabled={busy} onClick={markAllRead}>
            Mark all as read ({inbox.unread})
          </button>
        )}
      </PageHeader>
      <Notice>{error || actionError}</Notice>
      <Card>
        {inbox && inbox.items.length === 0 && (
          <p className="py-10 text-center text-sm text-[var(--text-muted)]">
            All caught up. Notifications will appear here as posters are drafted and published.
          </p>
        )}
        <ul className="divide-y divide-[var(--border-subtle)]">
          {(inbox?.items ?? []).map((item) => {
            const dest = targetFor(item);
            return (
              <li key={item.id}>
                <button
                  type="button"
                  onClick={() => openNotification(item)}
                  className={`flex w-full cursor-pointer items-start gap-3.5 rounded-lg px-3 py-4 text-left transition duration-150 ${
                    item.read
                      ? "hover:bg-[var(--bg-subtle)]"
                      : "bg-[var(--brand-primary-soft)]/55 hover:bg-[var(--brand-primary-soft)]"
                  }`}
                >
                  <span
                    aria-label={item.read ? "Read" : "Unread"}
                    className={`mt-2 size-2 shrink-0 rounded-full ${item.read ? "bg-[var(--border-strong)]" : "bg-[var(--brand-primary)]"}`}
                  />
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <p className={`text-sm text-[var(--text-primary)] ${item.read ? "font-medium" : "font-semibold"}`}>
                        {item.title}
                      </p>
                      <Badge tone={KIND_TONE[item.kind] ?? "slate"}>{item.kind.replaceAll("_", " ")}</Badge>
                    </div>
                    <p className="mt-1 text-sm text-[var(--text-secondary)]">{item.body}</p>
                    <p className="mt-1.5 text-xs text-[var(--text-muted)]">
                      {new Date(item.created_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}
                      {dest && (
                        <>
                          {" · "}
                          <span className="font-semibold text-[var(--brand-primary)] underline-offset-2 hover:underline">
                            {dest.label}
                          </span>
                        </>
                      )}
                    </p>
                  </div>
                </button>
              </li>
            );
          })}
        </ul>
      </Card>
    </>
  );
}
