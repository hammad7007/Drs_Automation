"use client";

import { useEffect, useState } from "react";

import { type SocialAccount, api } from "@/lib/api";

import { Card, Notice, PageHeader, buttonClass, pretty, quietButtonClass, useAction, useLoad } from "./ui";

// What the callback puts in the address bar after the Facebook round-trip.
const RESULT: Record<string, string> = {
  cancelled: "Connecting was cancelled. Nothing was changed.",
  expired: "That sign-in attempt expired. Please try again.",
  meta: "Facebook did not complete the connection. Please try again.",
  no_pages:
    "No Facebook Page was shared. Choose at least one Page on the Facebook screen. A personal profile cannot be published to.",
};

export default function SocialScreen() {
  const { data: accounts, reload, error: loadError } = useLoad<SocialAccount[]>("/social");
  const { busy, error, run } = useAction();
  const [result, setResult] = useState<{ kind: "info" | "error"; text: string } | null>(null);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const connected = params.get("connected");
    const failed = params.get("error");
    if (connected) setResult({ kind: "info", text: `Connected ${connected} account(s).` });
    else if (failed) setResult({ kind: "error", text: RESULT[failed] ?? "Connecting did not work. Please try again." });
    if (connected || failed) window.history.replaceState(null, "", window.location.pathname);
  }, []);

  const connect = () =>
    run(async () => {
      const { url } = await api<{ url: string }>("/social/facebook/connect");
      window.location.href = url; // Facebook's own sign-in page; we never see the password
    });

  const disconnect = (account: SocialAccount) => {
    if (!window.confirm(`Disconnect ${account.name}? Posts scheduled for it will be cancelled.`)) return;
    run(async () => {
      await api(`/social/${account.id}`, { method: "DELETE" });
      await reload();
    });
  };

  return (
    <>
      <PageHeader
        title="Facebook, Instagram, WhatsApp"
        description="Link the places your approved posts go. Facebook and Instagram are linked once by signing in with Facebook; WhatsApp is shared from your phone."
      />
      {result && <Notice kind={result.kind}>{result.text}</Notice>}
      <Notice>{error || loadError}</Notice>

      <Card title="Facebook and Instagram">
        <p className="text-sm text-slate-600">
          You sign in on Facebook and choose which Page to share. We never see your password, and you can disconnect
          at any time. Nothing is posted without your approval.
        </p>
        <ul className="my-4 list-disc ps-5 text-sm text-slate-600">
          <li>You need a Facebook Page for your clinic or practice (not a personal profile).</li>
          <li>
            For Instagram, switch your account to a professional account (free, in Instagram settings) and link it
            to that Page. It is then connected in the same step.
          </li>
        </ul>
        <button className={buttonClass} disabled={busy} onClick={connect}>
          {accounts && accounts.length > 0 ? "Connect or refresh with Facebook" : "Connect with Facebook"}
        </button>

        {accounts && accounts.length > 0 && (
          <ul className="mt-5 divide-y divide-slate-200 rounded-lg border border-slate-200">
            {accounts.map((account) => (
              <li key={account.id} className="flex items-center justify-between gap-3 px-3 py-2 text-sm">
                <span>
                  <span className="font-medium text-slate-900">
                    {pretty(account.platform)}: {account.name}
                  </span>
                  <span className={`block ${account.status === "connected" ? "text-emerald-700" : "text-red-700"}`}>
                    {account.status === "connected"
                      ? "Connected"
                      : "Needs reconnecting — press the button above and sign in again"}
                  </span>
                </span>
                <button className={quietButtonClass} disabled={busy} onClick={() => disconnect(account)}>
                  Disconnect
                </button>
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Card title="WhatsApp">
        <p className="text-sm text-slate-600">
          Nothing to connect. WhatsApp does not allow apps to post into your existing groups, so after you approve a
          post, open it on your phone and tap <strong>Share to WhatsApp</strong>, then pick your group.
        </p>
      </Card>
    </>
  );
}
