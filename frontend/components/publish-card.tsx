"use client";

import Link from "next/link";
import { type FormEvent, useState } from "react";

import { type PostDetail, type ShareKit, type SocialAccount, type WahaGroup, type WhatsAppConfig, api } from "@/lib/api";

import {
  Badge,
  Card,
  Icon,
  Notice,
  type Tone,
  approveButtonClass,
  buttonClass,
  dangerButtonClass,
  inputClass,
  pretty,
  quietButtonClass,
  useAction,
  useLoad,
} from "./ui";

const JOB_LABEL: Record<string, { label: string; tone: Tone }> = {
  scheduled: { label: "Scheduled", tone: "cyan" },
  publishing: { label: "Publishing…", tone: "indigo" },
  published: { label: "Published", tone: "emerald" },
  failed: { label: "Failed", tone: "red" },
  cancelled: { label: "Cancelled", tone: "slate" },
  removed: { label: "Removed", tone: "slate" },
  sent: { label: "Sent", tone: "emerald" },
  shared_manually: { label: "Shared", tone: "teal" },
};

const CHANNEL_LABEL: Record<string, string> = {
  whatsapp_waha: "WhatsApp (WAHA 1:1)",
  whatsapp_waha_group: "WhatsApp Group (WAHA)",
  whatsapp_waha_community: "WhatsApp Community (WAHA)",
  whatsapp_waha_status: "WhatsApp Status (WAHA)",
  whatsapp_cloud_api: "WhatsApp Cloud API",
  whatsapp_share_kit: "WhatsApp Share Hub",
  whatsapp_web: "WhatsApp Web",
  manual_download: "Poster Download",
  linkedin_share: "LinkedIn",
  x_share: "X (Twitter)",
  telegram_share: "Telegram",
  facebook_share: "Facebook",
  instagram_share: "Instagram",
  native_share: "Mobile Share Sheet",
};

type OtherSocialPlatform = "linkedin" | "x" | "facebook" | "instagram" | "telegram" | "native";

const OTHER_PLATFORMS: {
  id: OtherSocialPlatform;
  name: string;
  tag: string;
  hint: string;
  channel: string;
}[] = [
  { id: "linkedin", name: "LinkedIn", tag: "in", hint: "Copy caption, download poster & open composer", channel: "linkedin_share" },
  { id: "x", name: "X (Twitter)", tag: "X", hint: "Download poster & open prefilled post", channel: "x_share" },
  { id: "facebook", name: "Facebook", tag: "FB", hint: "Copy caption, download poster & open Facebook", channel: "facebook_share" },
  { id: "instagram", name: "Instagram", tag: "IG", hint: "Share poster on mobile or open Instagram web", channel: "instagram_share" },
  { id: "telegram", name: "Telegram", tag: "TG", hint: "Download poster & share caption to Telegram", channel: "telegram_share" },
  { id: "native", name: "More Apps", tag: "↗", hint: "Threads, TikTok, email & device share sheet", channel: "native_share" },
];

const when = (iso: string) => new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });

/** Publish, schedule, send via WAHA (contacts/groups/status) or Meta Cloud API, and share manually. */
export function PublishCard({ post, language, onChange }: { post: PostDetail; language: string; onChange: () => void }) {
  const { data: accounts } = useLoad<SocialAccount[]>("/social");
  const { data: waConfig } = useLoad<WhatsAppConfig>("/whatsapp/config");
  const { busy, error, setError, run } = useAction();
  const [chosen, setChosen] = useState<string[]>([]);
  const [time, setTime] = useState("");
  const [waTarget, setWaTarget] = useState<"contact" | "group" | "status">("contact");
  const [waRecipient, setWaRecipient] = useState("");
  const [groups, setGroups] = useState<WahaGroup[] | null>(null);
  const [groupFilter, setGroupFilter] = useState<"all" | "group" | "community">("all");
  const [selectedGroupId, setSelectedGroupId] = useState("");
  const [loadingGroups, setLoadingGroups] = useState(false);
  const [note, setNote] = useState("");
  const [busyLabel, setBusyLabel] = useState("");

  const isWaha = waConfig?.provider === "waha";

  const act = (label: string, action: () => Promise<unknown>) =>
    run(async () => {
      setNote("");
      setBusyLabel(label);
      try {
        await action();
        onChange();
      } finally {
        setBusyLabel("");
      }
    });

  const publish = () =>
    act(time ? "Scheduling…" : "Publishing…", async () => {
      await api(`/posts/${post.id}/publish`, {
        json: { account_ids: chosen, language, when: time ? new Date(time).toISOString() : null },
      });
      setChosen([]);
      setTime("");
    });

  const loadGroups = async () => {
    setLoadingGroups(true);
    setError("");
    try {
      const list = await api<WahaGroup[]>("/whatsapp/waha/groups");
      setGroups(list);
      if (list.length > 0 && !selectedGroupId) setSelectedGroupId(list[0].id);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load WhatsApp groups. Make sure WAHA QR is linked.");
    } finally {
      setLoadingGroups(false);
    }
  };

  const sendDirectWhatsApp = (e: FormEvent) => {
    e.preventDefault();
    const chosenGroup = (groups ?? []).find((g) => g.id === selectedGroupId);
    const effectiveTarget =
      isWaha && waTarget === "group"
        ? chosenGroup?.kind === "community"
          ? "community"
          : "group"
        : isWaha
          ? waTarget
          : "contact";
    act("Sending via WhatsApp…", async () => {
      await api(`/posts/${post.id}/whatsapp/send`, {
        json: {
          target_type: effectiveTarget,
          recipient: effectiveTarget === "contact" ? waRecipient.trim() : null,
          group_id: effectiveTarget === "group" || effectiveTarget === "community" ? selectedGroupId : null,
          group_name:
            effectiveTarget === "group" || effectiveTarget === "community" ? chosenGroup?.name ?? null : null,
          language,
        },
      });
      if (effectiveTarget === "community") {
        setNote(`Poster and ${pretty(language)} caption sent to community "${chosenGroup?.name ?? selectedGroupId}" via WAHA.`);
      } else if (effectiveTarget === "group") {
        setNote(`Poster and ${pretty(language)} caption sent to group "${chosenGroup?.name ?? selectedGroupId}" via WAHA.`);
      } else if (effectiveTarget === "status") {
        setNote(`Poster and ${pretty(language)} caption posted to WhatsApp Status via WAHA.`);
      } else {
        setNote(
          `Poster and ${pretty(language)} caption sent to ${waRecipient.trim()} via ${isWaha ? "WAHA" : "Meta WhatsApp Cloud API"}.`,
        );
        setWaRecipient("");
      }
    });
  };

  const shareToOtherSocial = (platform: OtherSocialPlatform) =>
    run(async () => {
      const meta = OTHER_PLATFORMS.find((p) => p.id === platform)!;
      setNote("");
      setBusyLabel(`Preparing ${meta.name}…`);
      try {
        const kit = await api<ShareKit>(`/posts/${post.id}/share?language=${language}`);
        const imgResp = await fetch(`/api/v1/posts/${post.id}/download?language=${encodeURIComponent(language)}`);
        const filename = `${post.title.toLowerCase().replace(/[^a-z0-9]+/g, "-").slice(0, 40)}-${language}.jpg`;
        const files = imgResp.ok ? [new File([await imgResp.blob()], filename, { type: "image/jpeg" })] : [];

        // On mobile devices supporting Web Share with files, let Instagram & More Apps attach the JPEG natively.
        if ((platform === "native" || platform === "instagram") && navigator.canShare?.({ files })) {
          await navigator.clipboard?.writeText(kit.caption).catch(() => {});
          await navigator.share({ files, text: kit.caption, title: post.title }).catch((e: Error) => {
            if (e.name !== "AbortError") throw e;
          });
          await api(`/posts/${post.id}/share-log`, {
            json: { channel: meta.channel, language, recipient: meta.name },
          }).catch(() => {});
          setNote(`Opened device share sheet for ${meta.name}. Caption also copied to clipboard.`);
          onChange();
          return;
        }

        // Download the 1080x1080 JPEG and copy the full caption + hashtags + disclaimer.
        for (const file of files) {
          const link = document.createElement("a");
          link.href = URL.createObjectURL(file);
          link.download = file.name;
          link.click();
          URL.revokeObjectURL(link.href);
        }
        await navigator.clipboard?.writeText(kit.caption).catch(() => {});

        const shortCaption = kit.caption.slice(0, 260);
        if (platform === "linkedin") {
          window.open("https://www.linkedin.com/feed/?shareActive=true", "_blank", "noopener");
        } else if (platform === "x") {
          window.open(`https://twitter.com/intent/tweet?text=${encodeURIComponent(shortCaption)}`, "_blank", "noopener");
        } else if (platform === "facebook") {
          window.open("https://www.facebook.com/", "_blank", "noopener");
        } else if (platform === "instagram") {
          window.open("https://www.instagram.com/", "_blank", "noopener");
        } else if (platform === "telegram") {
          window.open(`https://t.me/share/url?url=${encodeURIComponent(" ")}&text=${encodeURIComponent(kit.caption)}`, "_blank", "noopener");
        }

        await api(`/posts/${post.id}/share-log`, {
          json: { channel: meta.channel, language, recipient: meta.name },
        }).catch(() => {});

        setNote(
          platform === "native"
            ? "1080×1080 poster downloaded and caption copied — attach it in any social app."
            : `1080×1080 poster downloaded, caption copied to clipboard, and ${meta.name} opened — paste the caption & attach the downloaded image.`,
        );
        onChange();
      } finally {
        setBusyLabel("");
      }
    });

  const shareToWhatsAppHub = (openWeb: boolean) =>
    run(async () => {
      setNote("");
      setBusyLabel("Preparing WhatsApp kit…");
      try {
        const kit = await api<ShareKit>(`/posts/${post.id}/share?language=${language}`);
        const imgResp = await fetch(`/api/v1/posts/${post.id}/download?language=${encodeURIComponent(language)}`);
        const files = imgResp.ok
          ? [
              new File(
                [await imgResp.blob()],
                `${post.title.toLowerCase().replace(/[^a-z0-9]+/g, "-").slice(0, 40)}-${language}.jpg`,
                { type: "image/jpeg" },
              ),
            ]
          : [];
        if (!openWeb && navigator.canShare?.({ files })) {
          await navigator.clipboard?.writeText(kit.caption).catch(() => {});
          await navigator.share({ files, text: kit.caption }).catch((e: Error) => {
            if (e.name !== "AbortError") throw e;
          });
          await api(`/posts/${post.id}/share-log`, {
            json: { channel: "whatsapp_share_kit", language },
          }).catch(() => {});
          setNote("Opened native share sheet. Caption also copied to clipboard.");
        } else {
          for (const file of files) {
            const link = document.createElement("a");
            link.href = URL.createObjectURL(file);
            link.download = file.name;
            link.click();
            URL.revokeObjectURL(link.href);
          }
          await navigator.clipboard?.writeText(kit.caption).catch(() => {});
          if (openWeb) {
            window.open(`https://wa.me/?text=${encodeURIComponent(kit.caption)}`, "_blank", "noopener");
          }
          await api(`/posts/${post.id}/share-log`, {
            json: { channel: openWeb ? "whatsapp_web" : "whatsapp_share_kit", language },
          }).catch(() => {});
          setNote(
            openWeb
              ? "Poster downloaded and WhatsApp Web opened with your caption prefilled."
              : "1080×1080 poster downloaded and caption copied to clipboard.",
          );
        }
        onChange();
      } finally {
        setBusyLabel("");
      }
    });

  const usable = (accounts ?? []).filter((a) => a.status === "connected");
  const live = post.publishing.some((j) => j.status === "published" || j.status === "scheduled");

  return (
    <Card title="Publish & WhatsApp distribution" description="Send this approved 1080×1080 poster to social channels or WhatsApp">
      <div className="flex flex-col gap-5">
        {accounts && accounts.length === 0 && (
          <p className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3.5 text-sm text-[var(--text-secondary)]">
            No Facebook Page or Instagram account connected yet.{" "}
            <Link href="/social" className="font-semibold text-[var(--brand-primary)] underline">
              Connect a channel
            </Link>{" "}
            to publish directly, or use WhatsApp distribution below.
          </p>
        )}

        {(accounts ?? []).length > 0 && (
          <div className="flex flex-col gap-4">
            <fieldset>
              <legend className="mb-2 text-sm font-medium text-[var(--text-primary)]">
                Publish the {pretty(language)} poster to
              </legend>
              <div className="flex flex-wrap gap-2.5">
                {(accounts ?? []).map((account) => {
                  const selected = chosen.includes(account.id);
                  return (
                    <label
                      key={account.id}
                      className={`flex cursor-pointer items-center gap-2.5 rounded-lg border px-3.5 py-2 text-sm transition duration-150 ${
                        selected
                          ? "border-[var(--brand-primary)] bg-[var(--brand-primary-soft)] text-[var(--brand-primary)]"
                          : "border-[var(--border-strong)] bg-white text-[var(--text-secondary)] hover:border-[#aec1c9]"
                      }`}
                    >
                      <input
                        type="checkbox"
                        className="size-4 accent-[#0d6e7a]"
                        disabled={account.status !== "connected"}
                        checked={selected}
                        onChange={(e) =>
                          setChosen(e.target.checked ? [...chosen, account.id] : chosen.filter((id) => id !== account.id))
                        }
                      />
                      <span>
                        {pretty(account.platform)}: <strong className="font-semibold">{account.name}</strong>
                      </span>
                      {account.status !== "connected" && (
                        <Link href="/social" className="text-xs font-semibold text-[var(--status-error)] underline">
                          reconnect
                        </Link>
                      )}
                    </label>
                  );
                })}
              </div>
            </fieldset>

            <div className="flex flex-wrap items-end gap-3">
              <label className="flex flex-col gap-1.5 text-sm font-medium text-[var(--text-primary)]">
                Schedule time (leave blank to publish immediately)
                <input
                  type="datetime-local"
                  value={time}
                  onChange={(e) => setTime(e.target.value)}
                  className={`${inputClass} !w-auto`}
                />
              </label>
              <button className={buttonClass} disabled={busy || chosen.length === 0 || usable.length === 0} onClick={publish}>
                <Icon name="share" className="size-4" />{" "}
                {busy && busyLabel ? busyLabel : time ? "Schedule post" : "Publish now"}
              </button>
              {live && (
                <button
                  className={dangerButtonClass}
                  disabled={busy}
                  onClick={() => {
                    if (window.confirm("Remove this post and cancel any scheduled publishing jobs?")) {
                      act("Unpublishing…", () => api(`/posts/${post.id}/unpublish`, { method: "POST" }));
                    }
                  }}
                >
                  Unpublish
                </button>
              )}
            </div>
          </div>
        )}

        {/* WhatsApp Distribution Hub */}
        <div className="rounded-xl border border-[var(--brand-secondary-border)] bg-[var(--brand-secondary-soft)]/45 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-semibold text-[var(--text-primary)]">WhatsApp distribution</h3>
              <p className="text-xs text-[var(--text-secondary)]">
                {isWaha
                  ? `Connected via WAHA (${waConfig.waha_base_url} · session "${waConfig.waha_session}"). Send image + caption directly to contacts, groups, or status.`
                  : "Send approved 1080×1080 posters + captions via WAHA, Meta Cloud API, or manual Share Hub."}
              </p>
            </div>
            <Badge tone={waConfig?.configured ? "emerald" : "slate"}>
              {isWaha ? "WAHA Ready" : waConfig?.configured ? "Cloud API Ready" : "Share Hub Ready"}
            </Badge>
          </div>

          <div className="mt-4 grid gap-4 md:grid-cols-2">
            {/* A. Direct Send (WAHA or Cloud API) */}
            <div className="rounded-lg border border-[var(--border-subtle)] bg-white p-3.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-xs font-semibold uppercase tracking-wide text-[var(--text-muted)]">
                  {isWaha ? "Direct Send via WAHA" : "Direct Send (Meta Cloud API)"}
                </p>
                <Link href="/social" className="text-xs font-semibold text-[var(--brand-primary)] hover:underline">
                  {isWaha ? "QR / Settings" : "Configure"}
                </Link>
              </div>

              {waConfig?.configured ? (
                <form onSubmit={sendDirectWhatsApp} className="mt-2.5 flex flex-col gap-3">
                  {isWaha && (
                    <div className="inline-flex gap-1 self-start rounded-lg bg-[var(--bg-subtle)] p-1">
                      {(
                        [
                          ["contact", "1:1 Contact"],
                          ["group", "Group / Community"],
                          ["status", "Status"],
                        ] as const
                      ).map(([val, label]) => (
                        <button
                          key={val}
                          type="button"
                          onClick={() => setWaTarget(val)}
                          className={`rounded-md px-2.5 py-1 text-xs font-semibold transition ${
                            waTarget === val
                              ? "bg-white text-[var(--brand-primary)] shadow-xs"
                              : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                          }`}
                        >
                          {label}
                        </button>
                      ))}
                    </div>
                  )}

                  {(!isWaha || waTarget === "contact") && (
                    <label className="flex flex-col gap-1 text-xs font-medium text-[var(--text-primary)]">
                      Recipient mobile number (03xx or +923xx)
                      <input
                        required
                        value={waRecipient}
                        onChange={(e) => setWaRecipient(e.target.value)}
                        placeholder="03001234567 or +923001234567"
                        className={inputClass}
                      />
                    </label>
                  )}

                  {isWaha && waTarget === "group" && (
                    <div className="flex flex-col gap-2">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-xs font-medium text-[var(--text-primary)]">
                          Select Group, Community, or Channel
                        </span>
                        <button
                          type="button"
                          className="text-xs font-semibold text-[var(--brand-primary)] hover:underline"
                          disabled={loadingGroups}
                          onClick={loadGroups}
                        >
                          {loadingGroups ? "Loading…" : groups ? "Refresh list" : "Load groups & communities"}
                        </button>
                      </div>
                      {groups && groups.length > 0 && (
                        <div className="flex flex-wrap gap-1">
                          {(
                            [
                              ["all", `All (${groups.length})`],
                              ["community", `Communities (${groups.filter((g) => g.kind === "community").length})`],
                              ["group", `Groups (${groups.filter((g) => g.kind !== "community").length})`],
                            ] as const
                          ).map(([f, label]) => (
                            <button
                              key={f}
                              type="button"
                              onClick={() => {
                                setGroupFilter(f);
                                const matching = groups.filter((g) =>
                                  f === "all" ? true : f === "community" ? g.kind === "community" : g.kind !== "community",
                                );
                                if (matching.length > 0 && !matching.some((g) => g.id === selectedGroupId)) {
                                  setSelectedGroupId(matching[0].id);
                                }
                              }}
                              className={`rounded-md px-2 py-0.5 text-[11px] font-medium transition ${
                                groupFilter === f
                                  ? "bg-[var(--brand-primary-soft)] text-[var(--brand-primary)]"
                                  : "bg-[var(--bg-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                              }`}
                            >
                              {label}
                            </button>
                          ))}
                        </div>
                      )}
                      {groups && groups.length > 0 ? (
                        <select
                          required
                          value={selectedGroupId}
                          onChange={(e) => setSelectedGroupId(e.target.value)}
                          className={inputClass}
                        >
                          {groups
                            .filter((g) =>
                              groupFilter === "all"
                                ? true
                                : groupFilter === "community"
                                  ? g.kind === "community"
                                  : g.kind !== "community",
                            )
                            .map((g) => (
                              <option key={g.id} value={g.id}>
                                {g.kind === "community" ? "[Community] " : g.kind === "channel" ? "[Channel] " : "[Group] "}
                                {g.name} {g.participants_count ? `(${g.participants_count})` : ""}
                              </option>
                            ))}
                        </select>
                      ) : (
                        <input
                          required
                          value={selectedGroupId}
                          onChange={(e) => setSelectedGroupId(e.target.value)}
                          placeholder="Click 'Load groups & communities' above or paste JID (…@g.us)"
                          className={inputClass}
                        />
                      )}
                    </div>
                  )}

                  {isWaha && waTarget === "status" && (
                    <p className="text-xs text-[var(--text-secondary)]">
                      Posts this {pretty(language)} 1080×1080 poster and caption directly to your linked WhatsApp Status.
                    </p>
                  )}

                  <button
                    type="submit"
                    className={approveButtonClass}
                    disabled={
                      busy ||
                      ((!isWaha || waTarget === "contact") && !waRecipient.trim()) ||
                      (isWaha && waTarget === "group" && !selectedGroupId.trim())
                    }
                  >
                    <Icon name="share" className="size-4" />{" "}
                    {busy && busyLabel.includes("WhatsApp")
                      ? busyLabel
                      : isWaha && waTarget === "group"
                        ? `Send ${pretty(language)} poster to group / community`
                        : isWaha && waTarget === "status"
                          ? `Post ${pretty(language)} to Status`
                          : `Send ${pretty(language)} poster`}
                  </button>
                </form>
              ) : (
                <div className="mt-2 text-xs leading-relaxed text-[var(--text-secondary)]">
                  <p>Connect self-hosted WAHA or Meta Cloud API to send posters directly without leaving Prolume.</p>
                  <Link href="/social" className="mt-2 inline-block font-semibold text-[var(--brand-primary)] underline">
                    Set up WhatsApp →
                  </Link>
                </div>
              )}
            </div>

            {/* B. Manual Share Hub fallback */}
            <div className="rounded-lg border border-[var(--border-subtle)] bg-white p-3.5">
              <p className="text-xs font-semibold uppercase tracking-wide text-[var(--text-muted)]">
                Manual Share Kit (Phone / Web)
              </p>
              <p className="mt-1.5 text-xs leading-relaxed text-[var(--text-secondary)]">
                Prefer to post manually from your phone or WhatsApp Web? Download the poster and copy the caption in one click:
              </p>
              <div className="mt-3 flex flex-wrap gap-2">
                <button
                  type="button"
                  className={quietButtonClass}
                  disabled={busy}
                  onClick={() => shareToWhatsAppHub(false)}
                >
                  <Icon name="share" className="size-4" />{" "}
                  {busy && busyLabel.includes("kit") ? busyLabel : "Share / Download kit"}
                </button>
                <button
                  type="button"
                  className={quietButtonClass}
                  disabled={busy}
                  onClick={() => shareToWhatsAppHub(true)}
                >
                  Open WhatsApp Web ↗
                </button>
              </div>
            </div>
          </div>
        </div>

        {/* Share to Other Social Media Platforms */}
        <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-semibold text-[var(--text-primary)]">Share to other social platforms</h3>
              <p className="text-xs text-[var(--text-secondary)]">
                One-click package: downloads the {pretty(language)} 1080×1080 JPEG poster, copies your caption &amp; hashtags, and opens the platform composer.
              </p>
            </div>
            <Badge tone="teal">6 channels</Badge>
          </div>
          <div className="mt-3.5 grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
            {OTHER_PLATFORMS.map((p) => (
              <button
                key={p.id}
                type="button"
                disabled={busy}
                onClick={() => shareToOtherSocial(p.id)}
                className="flex items-center gap-3 rounded-lg border border-[var(--border-subtle)] bg-white px-3.5 py-2.5 text-left transition duration-150 hover:border-[var(--brand-primary-border)] hover:bg-[var(--brand-primary-soft)]/35 disabled:opacity-50"
              >
                <span className="flex size-8 shrink-0 items-center justify-center rounded-md border border-[var(--border-strong)] bg-[var(--bg-subtle)] text-xs font-bold text-[var(--brand-primary)]">
                  {p.tag}
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block text-xs font-semibold text-[var(--text-primary)]">
                    {busy && busyLabel.includes(p.name) ? busyLabel : p.name}
                  </span>
                  <span className="block truncate text-[11px] text-[var(--text-muted)]">{p.hint}</span>
                </span>
              </button>
            ))}
          </div>
        </div>

        <Notice>{error}</Notice>
        {note && <Notice kind="info">{note}</Notice>}

        {post.publishing.length > 0 && (
          <div>
            <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-[var(--text-muted)]">Social publishing jobs</p>
            <ul className="divide-y divide-[var(--border-subtle)] rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)]">
              {post.publishing.map((job) => {
                const meta = JOB_LABEL[job.status] ?? { label: job.status, tone: "slate" as Tone };
                return (
                  <li key={job.id} className="flex flex-col gap-1.5 px-4 py-3 text-sm sm:flex-row sm:items-center sm:justify-between">
                    <span>
                      <span className="font-semibold text-[var(--text-primary)]">
                        {pretty(job.platform)}: {job.account}
                      </span>{" "}
                      <Badge tone={meta.tone}>{meta.label}</Badge>{" "}
                      <span className="text-xs text-[var(--text-muted)]">
                        · {pretty(job.language)}
                        {job.status === "scheduled" ? ` · for ${when(job.scheduled_at)}` : ""}
                        {job.published_at && job.status === "published" ? ` · ${when(job.published_at)}` : ""}
                      </span>
                      {job.error && <span className="mt-1 block text-xs text-[var(--status-error)]">{job.error}</span>}
                    </span>
                    <span className="flex shrink-0 items-center gap-2">
                      {job.url && job.status === "published" && (
                        <a href={job.url} target="_blank" rel="noreferrer" className="text-xs font-semibold text-[var(--brand-primary)] hover:underline">
                          View live post ↗
                        </a>
                      )}
                      {job.status === "failed" && (
                        <button
                          className={quietButtonClass}
                          disabled={busy}
                          onClick={() => {
                            setError("");
                            act("Retrying…", () => api(`/publishing/${job.id}/retry`, { method: "POST" }));
                          }}
                        >
                          Retry
                        </button>
                      )}
                    </span>
                  </li>
                );
              })}
            </ul>
          </div>
        )}

        {post.share_logs && post.share_logs.length > 0 && (
          <div>
            <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-[var(--text-muted)]">WhatsApp & sharing log</p>
            <ul className="divide-y divide-[var(--border-subtle)] rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)]">
              {post.share_logs.map((entry) => {
                const meta = JOB_LABEL[entry.status] ?? { label: pretty(entry.status), tone: "slate" as Tone };
                return (
                  <li key={entry.id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 text-xs">
                    <span className="flex flex-wrap items-center gap-2">
                      <strong className="text-[var(--text-primary)]">
                        {CHANNEL_LABEL[entry.channel] ?? pretty(entry.channel)}
                      </strong>
                      <Badge tone={meta.tone}>{meta.label}</Badge>
                      <span className="text-[var(--text-muted)]">
                        · {pretty(entry.language)}
                        {entry.recipient ? ` · ${entry.recipient}` : ""}
                      </span>
                      {entry.error && <span className="text-[var(--status-error)]">{entry.error}</span>}
                    </span>
                    <span className="text-[var(--text-muted)]">{when(entry.created_at)}</span>
                  </li>
                );
              })}
            </ul>
          </div>
        )}
      </div>
    </Card>
  );
}
