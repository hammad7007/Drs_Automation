"use client";

import { type FormEvent, useEffect, useState } from "react";

import { type SocialAccount, type WahaStatus, type WhatsAppConfig, api } from "@/lib/api";

import {
  Badge,
  Card,
  Icon,
  Notice,
  PageHeader,
  approveButtonClass,
  buttonClass,
  dangerButtonClass,
  inputClass,
  pretty,
  quietButtonClass,
  useAction,
  useLoad,
} from "./ui";

const RESULT: Record<string, string> = {
  cancelled: "Connecting was cancelled. Nothing was changed.",
  expired: "That sign-in attempt expired. Please try again.",
  meta: "Facebook did not complete the connection. Please try again.",
  no_pages:
    "No Facebook Page was shared. Choose at least one Page on the Facebook screen — personal profiles cannot be published to.",
};

export default function SocialScreen() {
  const { data: accounts, reload, error: loadError } = useLoad<SocialAccount[]>("/social");
  const { data: wa, reload: reloadWa } = useLoad<WhatsAppConfig>("/whatsapp/config");
  const { busy, error, run } = useAction();

  const [providerTab, setProviderTab] = useState<"waha" | "cloud_api">("waha");
  // WAHA state
  const [wahaUrl, setWahaUrl] = useState("");
  const [wahaSession, setWahaSession] = useState("");
  const [wahaApiKey, setWahaApiKey] = useState("");
  const [wahaStatus, setWahaStatus] = useState<WahaStatus | null>(null);
  const [qrStamp, setQrStamp] = useState<number | null>(null);
  const [loadingWaha, setLoadingWaha] = useState(false);

  // Meta Cloud API state
  const [phoneNumberId, setPhoneNumberId] = useState("");
  const [wabaId, setWabaId] = useState("");
  const [displayPhone, setDisplayPhone] = useState("");
  const [verifiedName, setVerifiedName] = useState("");
  const [accessToken, setAccessToken] = useState("");
  const [waSaved, setWaSaved] = useState("");

  const [result] = useState<{ kind: "info" | "error"; text: string } | null>(() => {
    if (typeof window === "undefined") return null;
    const params = new URLSearchParams(window.location.search);
    const connected = params.get("connected");
    const failed = params.get("error");
    if (connected) return { kind: "info", text: `Connected ${connected} account(s).` };
    if (failed) return { kind: "error", text: RESULT[failed] ?? "Connecting did not work. Please try again." };
    return null;
  });

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    if (params.get("connected") || params.get("error")) {
      window.history.replaceState(null, "", window.location.pathname);
    }
  }, []);

  useEffect(() => {
    if (wa?.provider !== "waha") return;
    let active = true;
    api<WahaStatus>("/whatsapp/waha/status")
      .then((st) => {
        if (!active) return;
        setWahaStatus(st);
        if (st.status === "SCAN_QR_CODE") setQrStamp(Date.now());
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [wa?.provider, wa?.waha_base_url, wa?.waha_session]);

  // Auto-poll WAHA status every 4 seconds while QR code is displayed so pairing completes automatically.
  useEffect(() => {
    if (!qrStamp || wa?.provider !== "waha" || wahaStatus?.status === "WORKING") return;
    const timer = window.setInterval(() => {
      api<WahaStatus>("/whatsapp/waha/status")
        .then((st) => {
          setWahaStatus(st);
          if (st.status === "WORKING") {
            setQrStamp(null);
            setWaSaved("WhatsApp linked and synced! You can now send to 1:1 contacts, Groups, Communities, and Status.");
          }
        })
        .catch(() => {});
    }, 4000);
    return () => window.clearInterval(timer);
  }, [qrStamp, wa?.provider, wahaStatus?.status]);

  const checkWahaStatus = async () => {
    setLoadingWaha(true);
    try {
      const st = await api<WahaStatus>("/whatsapp/waha/status");
      setWahaStatus(st);
      if (st.status === "SCAN_QR_CODE") setQrStamp(Date.now());
      if (st.status === "WORKING") setQrStamp(null);
    } finally {
      setLoadingWaha(false);
    }
  };

  const startWahaAndQr = (reset = false) =>
    run(async () => {
      setWaSaved("");
      const st = await api<WahaStatus>("/whatsapp/waha/start", {
        method: "POST",
        json: { reset },
      });
      setWahaStatus(st);
      if (st.status === "WORKING") {
        setQrStamp(null);
        setWaSaved("WAHA WhatsApp session is linked and ready to send.");
      } else {
        setQrStamp(Date.now());
        setWaSaved("WAHA session started with Groups, Communities & Status sync enabled. Scan the QR code with WhatsApp → Linked Devices.");
      }
    });

  const logoutWaha = () => {
    if (
      wahaStatus?.status === "WORKING" &&
      !window.confirm("Log out this WhatsApp number from Prolume? You will need to scan a new QR code to send messages again.")
    ) {
      return;
    }
    run(async () => {
      setWaSaved("");
      const st = await api<WahaStatus>("/whatsapp/waha/logout", { method: "POST" });
      setWahaStatus(st);
      setQrStamp(null);
      setWaSaved("WhatsApp session logged out cleanly. Click 'Start session & show QR' whenever you want to link a number.");
    });
  };

  const connect = () =>
    run(async () => {
      const { url } = await api<{ url: string }>("/social/facebook/connect");
      window.location.href = url;
    });

  const disconnect = (account: SocialAccount) => {
    if (!window.confirm(`Disconnect ${account.name}? Scheduled posts for it will be cancelled.`)) return;
    run(async () => {
      await api(`/social/${account.id}`, { method: "DELETE" });
      await reload();
    });
  };

  const saveWahaConfig = (e: FormEvent) => {
    e.preventDefault();
    setWaSaved("");
    run(async () => {
      await api("/whatsapp/config", {
        method: "PUT",
        json: {
          provider: "waha",
          waha_base_url: (wahaUrl || wa?.waha_base_url || "http://waha:3000").trim(),
          waha_session: (wahaSession || wa?.waha_session || "default").trim(),
          waha_api_key: wahaApiKey.trim() || null,
        },
      });
      setWahaApiKey("");
      setWaSaved("WAHA self-hosted gateway saved.");
      await reloadWa();
      await checkWahaStatus();
    });
  };

  const saveCloudApiConfig = (e: FormEvent) => {
    e.preventDefault();
    setWaSaved("");
    run(async () => {
      await api("/whatsapp/config", {
        method: "PUT",
        json: {
          provider: "cloud_api",
          phone_number_id: (phoneNumberId || wa?.phone_number_id || "").trim(),
          business_account_id: (wabaId || wa?.business_account_id || "").trim() || null,
          display_phone: (displayPhone || wa?.display_phone || "").trim() || null,
          verified_name: (verifiedName || wa?.verified_name || "").trim() || null,
          access_token: accessToken.trim() || null,
        },
      });
      setAccessToken("");
      setWaSaved("Meta WhatsApp Business Cloud API credentials saved and encrypted.");
      await reloadWa();
    });
  };

  const resetToDefault = () => {
    if (!window.confirm("Remove your clinic's custom WhatsApp override and revert to the platform default?")) return;
    setWaSaved("");
    run(async () => {
      await api("/whatsapp/config", { method: "DELETE" });
      setWahaUrl("");
      setWahaSession("");
      setWahaApiKey("");
      setPhoneNumberId("");
      setWabaId("");
      setDisplayPhone("");
      setVerifiedName("");
      setAccessToken("");
      setQrStamp(null);
      setWaSaved("Custom clinic WhatsApp settings removed.");
      await reloadWa();
    });
  };

  const activeProvider = wa?.provider ?? "none";

  return (
    <>
      <PageHeader
        eyebrow="Distribution"
        title="Social channels & WhatsApp"
        description="Connect Facebook Pages, Instagram Professional accounts, and WhatsApp (self-hosted WAHA or Meta Cloud API). Nothing publishes without your explicit clinical approval."
      />
      {result && <Notice kind={result.kind}>{result.text}</Notice>}
      {waSaved && <Notice kind="info">{waSaved}</Notice>}
      <Notice>{error || loadError}</Notice>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Facebook Pages & Instagram" description="Official Meta Graph API connection">
          <p className="text-sm leading-relaxed text-[var(--text-secondary)]">
            Sign in on Facebook and choose which clinic Page to grant access to. Tokens are encrypted at rest, we never see your password, and nothing publishes without your explicit sign-off.
          </p>
          <ul className="my-4 list-disc space-y-1.5 ps-5 text-sm text-[var(--text-secondary)]">
            <li>Requires a Facebook Page for your clinic or practice (personal profiles are not supported by Meta).</li>
            <li>Instagram Professional accounts linked to that Facebook Page connect automatically in the same step.</li>
          </ul>
          <button className={buttonClass} disabled={busy} onClick={connect}>
            <Icon name="share" className="size-4" />
            {busy ? "Connecting…" : accounts && accounts.length > 0 ? "Connect or refresh with Facebook" : "Connect with Facebook"}
          </button>

          {accounts && accounts.length > 0 && (
            <ul className="mt-5 divide-y divide-[var(--border-subtle)] rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)]">
              {accounts.map((account) => (
                <li key={account.id} className="flex items-center justify-between gap-3 px-4 py-3 text-sm">
                  <span className="flex items-center gap-3">
                    <span className="flex size-8 shrink-0 items-center justify-center rounded-md border border-[var(--border-strong)] bg-white text-xs font-semibold text-[var(--text-primary)]">
                      {account.platform === "instagram" ? "IG" : "FB"}
                    </span>
                    <span>
                      <span className="block font-semibold text-[var(--text-primary)]">
                        {pretty(account.platform)} — {account.name}
                      </span>
                      <Badge tone={account.status === "connected" ? "emerald" : "red"}>
                        {account.status === "connected" ? "Connected" : "Needs reconnecting"}
                      </Badge>
                    </span>
                  </span>
                  <button className={dangerButtonClass} disabled={busy} onClick={() => disconnect(account)}>
                    Disconnect
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card
          title="WhatsApp Integration"
          description="Send approved 1080×1080 posters & captions via WAHA (self-hosted) or Meta Cloud API"
        >
          <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
            <div className="inline-flex gap-1 rounded-lg bg-[var(--bg-subtle)] p-1">
              <button
                type="button"
                onClick={() => setProviderTab("waha")}
                className={`rounded-md px-3 py-1.5 text-xs font-semibold transition ${
                  providerTab === "waha"
                    ? "bg-white text-[var(--brand-primary)] shadow-xs"
                    : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                }`}
              >
                WAHA (Self-Hosted)
              </button>
              <button
                type="button"
                onClick={() => setProviderTab("cloud_api")}
                className={`rounded-md px-3 py-1.5 text-xs font-semibold transition ${
                  providerTab === "cloud_api"
                    ? "bg-white text-[var(--brand-primary)] shadow-xs"
                    : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                }`}
              >
                Meta Cloud API
              </button>
            </div>
            <Badge tone={activeProvider === "waha" ? "emerald" : activeProvider === "cloud_api" ? "teal" : "amber"}>
              {activeProvider === "waha"
                ? `Active: WAHA (${wa?.source})`
                : activeProvider === "cloud_api"
                  ? `Active: Meta Cloud API (${wa?.source})`
                  : "Share Hub only"}
            </Badge>
          </div>

          {providerTab === "waha" ? (
            <div className="flex flex-col gap-4">
              {wa?.provider === "waha" && (
                <div className="rounded-lg border border-[var(--brand-secondary-border)] bg-[var(--brand-secondary-soft)]/50 p-3.5 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-[var(--text-primary)]">
                      {wa.waha_base_url} · session &ldquo;{wa.waha_session}&rdquo;
                    </span>
                    <Badge
                      tone={
                        wahaStatus?.status === "WORKING"
                          ? "emerald"
                          : wahaStatus?.status === "SCAN_QR_CODE"
                            ? "amber"
                            : wahaStatus?.status === "FAILED"
                              ? "rose"
                              : "slate"
                      }
                    >
                      {wahaStatus?.status === "WORKING"
                        ? "Linked & Ready"
                        : wahaStatus?.status === "SCAN_QR_CODE"
                          ? "Scan QR Code"
                          : wahaStatus?.status === "FAILED"
                            ? "Disconnected (Failed)"
                            : wahaStatus?.status ?? "Checking…"}
                    </Badge>
                  </div>
                  {wahaStatus?.me?.id && (
                    <p className="mt-1 text-[var(--text-secondary)]">
                      Linked number: <strong>{wahaStatus.me.pushName ? `${wahaStatus.me.pushName} · ` : ""}{wahaStatus.me.id.replace("@c.us", "")}</strong>
                    </p>
                  )}
                  <p className="mt-1 text-[var(--text-secondary)]">
                    No templates needed — WAHA sends your approved 1080×1080 poster image + caption directly to{" "}
                    <strong>1:1 contacts, WhatsApp Groups, Communities, and Status</strong>.
                  </p>

                  {wahaStatus?.status === "FAILED" && (
                    <div className="mt-2.5 rounded-md border border-[var(--brand-accent-border)] bg-[var(--brand-accent-soft)] px-3 py-2 text-xs text-[#7a361d]">
                      This WhatsApp session was disconnected by the phone or expired. Click{" "}
                      <strong>Reset &amp; show new QR</strong> below to re-link cleanly.
                    </div>
                  )}

                  {wahaStatus?.status === "WORKING" && wahaStatus.noweb_store_enabled === false && (
                    <div className="mt-2.5 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
                      To sync <strong>Groups, Communities &amp; Status</strong>, click <strong>Log out WhatsApp</strong> once and re-scan the QR code with sync enabled.
                    </div>
                  )}

                  <div className="mt-3 flex flex-wrap gap-2">
                    {wahaStatus?.status === "FAILED" ? (
                      <button type="button" className={approveButtonClass} disabled={busy} onClick={() => startWahaAndQr(true)}>
                        {busy ? "Resetting…" : "Reset & show new QR"}
                      </button>
                    ) : (
                      <button type="button" className={approveButtonClass} disabled={busy} onClick={() => startWahaAndQr(false)}>
                        {busy ? "Starting…" : wahaStatus?.status === "WORKING" ? "Check session" : "Start session & show QR"}
                      </button>
                    )}
                    <button type="button" className={quietButtonClass} disabled={loadingWaha} onClick={checkWahaStatus}>
                      {loadingWaha ? "Checking…" : "Refresh status"}
                    </button>
                    {(wahaStatus?.status === "WORKING" ||
                      wahaStatus?.status === "SCAN_QR_CODE" ||
                      wahaStatus?.status === "FAILED") && (
                      <button type="button" className={dangerButtonClass} disabled={busy} onClick={logoutWaha}>
                        {busy ? "Logging out…" : "Log out WhatsApp"}
                      </button>
                    )}
                  </div>

                  {qrStamp && wahaStatus?.status !== "WORKING" && (
                    <div className="mt-3 flex flex-col items-center gap-2 rounded-lg border border-[var(--border-subtle)] bg-white p-3">
                      <p className="text-xs font-medium text-[var(--text-primary)]">
                        Open WhatsApp on your phone → <strong>Linked Devices → Link a Device</strong> and scan:
                      </p>
                      {/* eslint-disable-next-line @next/next/no-img-element -- dynamic WAHA QR PNG */}
                      <img
                        src={`/api/v1/whatsapp/waha/qr?t=${qrStamp}`}
                        alt="WAHA WhatsApp QR Code"
                        className="size-52 rounded-md border border-[var(--border-subtle)] object-contain"
                      />
                      <p className="text-[11px] text-[var(--text-muted)]">
                        Checking automatically every 4 seconds — status switches to Linked &amp; Ready once scanned.
                      </p>
                      <button type="button" className={quietButtonClass} onClick={() => setQrStamp(Date.now())}>
                        Reload QR
                      </button>
                    </div>
                  )}
                </div>
              )}

              <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-xs leading-relaxed text-[var(--text-secondary)]">
                <strong className="text-[var(--text-primary)]">Safety tip:</strong> WAHA connects via WhatsApp Multi-Device. Link a{" "}
                <strong>dedicated clinic WhatsApp number</strong> (not your primary personal number) and send only to opted-in patients & clinic groups.
              </div>

              <form onSubmit={saveWahaConfig} className="flex flex-col gap-3">
                <p className="text-xs font-semibold uppercase tracking-wide text-[var(--text-muted)]">
                  WAHA Gateway Settings {wa?.source === "platform" ? "(using server default — override optional)" : ""}
                </p>
                <div className="grid gap-3 sm:grid-cols-2">
                  <label className="flex flex-col gap-1 text-xs font-medium text-[var(--text-primary)]">
                    WAHA Gateway URL
                    <input
                      required
                      value={wahaUrl || wa?.waha_base_url || "http://waha:3000"}
                      onChange={(e) => setWahaUrl(e.target.value)}
                      placeholder="http://waha:3000"
                      className={inputClass}
                    />
                  </label>
                  <label className="flex flex-col gap-1 text-xs font-medium text-[var(--text-primary)]">
                    Session Name
                    <input
                      required
                      value={wahaSession || wa?.waha_session || "default"}
                      onChange={(e) => setWahaSession(e.target.value)}
                      placeholder="default"
                      className={inputClass}
                    />
                  </label>
                </div>
                <label className="flex flex-col gap-1 text-xs font-medium text-[var(--text-primary)]">
                  WAHA API Key (optional)
                  <input
                    type="password"
                    value={wahaApiKey}
                    onChange={(e) => setWahaApiKey(e.target.value)}
                    placeholder={wa?.waha_api_key_configured ? "Leave blank to keep existing key" : "Leave blank if WAHA has no key"}
                    className={inputClass}
                  />
                </label>
                <div className="flex flex-wrap gap-2 pt-1">
                  <button type="submit" className={buttonClass} disabled={busy}>
                    {busy ? "Saving…" : "Save WAHA Gateway"}
                  </button>
                  {wa?.source === "clinic" && (
                    <button type="button" className={dangerButtonClass} disabled={busy} onClick={resetToDefault}>
                      Reset to default
                    </button>
                  )}
                </div>
              </form>
            </div>
          ) : (
            <form onSubmit={saveCloudApiConfig} className="flex flex-col gap-3">
              <p className="text-xs leading-relaxed text-[var(--text-secondary)]">
                Official Meta WhatsApp Business Cloud API supports 1:1 messages to opted-in recipients with zero account-ban risk.
              </p>
              <div className="grid gap-3 sm:grid-cols-2">
                <label className="flex flex-col gap-1 text-xs font-medium text-[var(--text-primary)]">
                  Meta Phone Number ID
                  <input
                    required
                    value={phoneNumberId || wa?.phone_number_id || ""}
                    onChange={(e) => setPhoneNumberId(e.target.value)}
                    placeholder="e.g. 109283746512345"
                    className={inputClass}
                  />
                </label>
                <label className="flex flex-col gap-1 text-xs font-medium text-[var(--text-primary)]">
                  Business Account ID (optional)
                  <input
                    value={wabaId || wa?.business_account_id || ""}
                    onChange={(e) => setWabaId(e.target.value)}
                    placeholder="e.g. 987654321098765"
                    className={inputClass}
                  />
                </label>
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <label className="flex flex-col gap-1 text-xs font-medium text-[var(--text-primary)]">
                  Clinic WhatsApp Number (display)
                  <input
                    value={displayPhone || wa?.display_phone || ""}
                    onChange={(e) => setDisplayPhone(e.target.value)}
                    placeholder="+92 300 1234567"
                    className={inputClass}
                  />
                </label>
                <label className="flex flex-col gap-1 text-xs font-medium text-[var(--text-primary)]">
                  Verified Business Name (optional)
                  <input
                    value={verifiedName || wa?.verified_name || ""}
                    onChange={(e) => setVerifiedName(e.target.value)}
                    placeholder="Dr. Ahmed Clinic"
                    className={inputClass}
                  />
                </label>
              </div>
              <label className="flex flex-col gap-1 text-xs font-medium text-[var(--text-primary)]">
                Permanent System User Access Token {wa?.provider === "cloud_api" && wa?.source === "clinic" ? "(leave blank to keep existing)" : ""}
                <input
                  type="password"
                  required={!(wa?.provider === "cloud_api" && wa?.source === "clinic")}
                  value={accessToken}
                  onChange={(e) => setAccessToken(e.target.value)}
                  placeholder="EAAG…"
                  className={inputClass}
                />
              </label>
              <div className="flex flex-wrap gap-2 pt-1">
                <button type="submit" className={buttonClass} disabled={busy}>
                  {busy ? "Saving…" : "Save Meta Cloud API"}
                </button>
                {wa?.source === "clinic" && (
                  <button type="button" className={dangerButtonClass} disabled={busy} onClick={resetToDefault}>
                    Reset to default
                  </button>
                )}
              </div>
            </form>
          )}
        </Card>
      </div>
    </>
  );
}
