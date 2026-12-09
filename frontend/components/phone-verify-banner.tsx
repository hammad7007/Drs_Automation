"use client";

import { type FormEvent, useEffect, useState } from "react";

import { type Me, api } from "@/lib/api";

import { Badge, Icon, Notice, buttonClass, inputClass, quietButtonClass, useAction } from "./ui";

export function PhoneVerifyBanner({ onVerified }: { onVerified: (updated: Me) => void }) {
  const { busy, error, setError, run } = useAction();
  const [phone, setPhone] = useState("");
  const [sentPhone, setSentPhone] = useState<string | null>(null);
  const [smsPreview, setSmsPreview] = useState(false);
  const [code, setCode] = useState("");
  const [cooldown, setCooldown] = useState(0);

  useEffect(() => {
    if (cooldown <= 0) return;
    const t = window.setTimeout(() => setCooldown((c) => Math.max(0, c - 1)), 1000);
    return () => window.clearTimeout(t);
  }, [cooldown]);

  const sendOtp = (e: FormEvent) => {
    e.preventDefault();
    setError("");
    run(async () => {
      const res = await api<{ phone: string; cooldown_seconds: number; sms_preview: boolean }>("/auth/phone/link/request", {
        json: { phone: phone.trim() },
      });
      setSentPhone(res.phone);
      setSmsPreview(res.sms_preview);
      setCooldown(res.cooldown_seconds || 45);
    });
  };

  const verifyOtp = (e: FormEvent) => {
    e.preventDefault();
    if (!sentPhone) return;
    setError("");
    run(async () => {
      const updated = await api<Me>("/auth/phone/link/verify", {
        json: { phone: sentPhone, code: code.trim() },
      });
      onVerified(updated);
    });
  };

  return (
    <div className="rounded-xl border border-[var(--brand-primary-border)] bg-white p-4 shadow-xs print:hidden">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <span className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-lg bg-[var(--brand-primary-soft)] text-[var(--brand-primary)]">
            <Icon name="shield" className="size-4" />
          </span>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <p className="text-sm font-semibold text-[var(--text-primary)]">
                Verify your mobile number to unlock free trial posts
              </p>
              <Badge tone="amber">1 free trial per mobile number</Badge>
            </div>
            <p className="mt-0.5 text-xs text-[var(--text-secondary)]">
              Confirm a unique mobile number via 6-digit SMS code to generate your 5 free trial posters. Free trial posters carry a subtle trial watermark that disappears automatically on paid plans.
            </p>
          </div>
        </div>
      </div>

      {!sentPhone ? (
        <form onSubmit={sendOtp} className="mt-3 flex flex-wrap items-end gap-2.5">
          <label className="flex min-w-[220px] flex-1 flex-col gap-1 text-xs font-medium text-[var(--text-primary)] sm:max-w-xs">
            Mobile number (03xx or +923xx)
            <input
              required
              type="tel"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              placeholder="03001234567 or +923001234567"
              className={inputClass}
            />
          </label>
          <button type="submit" className={buttonClass} disabled={busy || !phone.trim()}>
            {busy ? "Sending code…" : "Send verification OTP"}
          </button>
        </form>
      ) : (
        <form onSubmit={verifyOtp} className="mt-3 flex flex-wrap items-end gap-2.5">
          <label className="flex flex-col gap-1 text-xs font-medium text-[var(--text-primary)]">
            6-digit code sent to {sentPhone}
            <input
              required
              inputMode="numeric"
              maxLength={6}
              value={code}
              onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
              placeholder="123456"
              className={`${inputClass} !w-40 tracking-[0.2em] tabular-nums`}
            />
          </label>
          <button type="submit" className={buttonClass} disabled={busy || code.length !== 6}>
            {busy ? "Verifying…" : "Verify & unlock trial"}
          </button>
          <button
            type="button"
            className={quietButtonClass}
            disabled={busy || cooldown > 0}
            onClick={sendOtp}
          >
            {cooldown > 0 ? `Resend in ${cooldown}s` : "Resend OTP"}
          </button>
          <button
            type="button"
            className="text-xs font-semibold text-[var(--text-muted)] hover:text-[var(--text-primary)] hover:underline"
            onClick={() => {
              setSentPhone(null);
              setCode("");
              setError("");
            }}
          >
            Change number
          </button>
          {smsPreview && (
            <p className="w-full text-[11px] text-[var(--text-muted)]">
              Local dev preview: SMS verification codes appear in the API log and local Mailpit inbox.
            </p>
          )}
        </form>
      )}

      {error && (
        <div className="mt-3">
          <Notice>{error}</Notice>
        </div>
      )}
    </div>
  );
}
