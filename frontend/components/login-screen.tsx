"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";

import { type AuthProviders, type Me, api } from "@/lib/api";

import { ProlumeLogo, ProlumeMark } from "./prolume-logo";
import { Icon, Notice, buttonClass, inputClass, quietButtonClass, useAction, useLoad } from "./ui";

const PILLARS = [
  {
    number: "01",
    title: "Verified clinical evidence",
    text: "Every claim is sourced from WHO, NHS, CDC, AAP, and national clinical guidelines, verified verbatim before drafting.",
  },
  {
    number: "02",
    title: "Branded single-image posters",
    text: "Rendered at 1080×1080 with your portrait, credentials, and Jameel Noori Nastaleeq typography for Urdu.",
  },
  {
    number: "03",
    title: "Clinician-in-the-loop publishing",
    text: "Nothing goes live on Facebook, Instagram, or WhatsApp until you review and explicitly approve the poster.",
  },
];

const COUNTRIES = [
  { code: "+92", label: "PK +92", placeholder: "300 1234567" },
  { code: "+971", label: "AE +971", placeholder: "50 123 4567" },
  { code: "+966", label: "SA +966", placeholder: "50 123 4567" },
  { code: "+44", label: "UK +44", placeholder: "7700 900123" },
  { code: "+1", label: "US/CA +1", placeholder: "415 555 0199" },
  { code: "+91", label: "IN +91", placeholder: "98765 43210" },
  { code: "+974", label: "QA +974", placeholder: "5512 3456" },
  { code: "+61", label: "AU +61", placeholder: "412 345 678" },
  { code: "", label: "Other (+)", placeholder: "+49 151 23456789" },
] as const;

const OAUTH_ERRORS: Record<string, string> = {
  google_cancelled: "Google sign-in was cancelled. You can try again or sign in with a one-time code.",
  google_expired: "That Google sign-in session expired. Please try again.",
  google_failed: "Could not complete Google sign-in right now. Please try again or use mobile/email.",
  google_unverified: "Your Google account must have a verified email address to sign in.",
  duplicate_trial: "An account already exists for this email address. Sign in with your original email instead of creating another trial.",
  google_not_configured: "Google sign-in is not configured on this server yet. Add GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET to enable it.",
  account_disabled: "This account is currently suspended. Please contact support.",
};

function GoogleMark() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" className="size-[18px] shrink-0">
      <path
        fill="#4285F4"
        d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z"
      />
      <path
        fill="#34A853"
        d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"
      />
      <path
        fill="#FBBC05"
        d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z"
      />
      <path
        fill="#EA4335"
        d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z"
      />
    </svg>
  );
}

function buildPhone(countryCode: string, localInput: string): string {
  const trimmed = localInput.trim();
  if (!countryCode || trimmed.startsWith("+") || trimmed.startsWith("00")) {
    return trimmed;
  }
  const digits = trimmed.replace(/\D/g, "");
  const national = digits.startsWith("0") ? digits.slice(1) : digits;
  return `${countryCode}${national}`;
}

type Method = "phone" | "email";

export default function LoginScreen() {
  const router = useRouter();
  const { data: providers } = useLoad<AuthProviders>("/auth/providers");
  const [method, setMethod] = useState<Method>("phone");
  const [country, setCountry] = useState<string>("+92");
  const [phone, setPhone] = useState("");
  const [normalizedPhone, setNormalizedPhone] = useState("");
  const [smsPreview, setSmsPreview] = useState(false);
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [sent, setSent] = useState(false);
  const [cooldown, setCooldown] = useState(0);
  const [info, setInfo] = useState("");
  const [oauthError, setOauthError] = useState<string>(() => {
    if (typeof window === "undefined") return "";
    const codeParam = new URLSearchParams(window.location.search).get("error");
    return codeParam ? (OAUTH_ERRORS[codeParam] ?? "Sign-in could not be completed. Please try again.") : "";
  });
  const { busy, error, setError, run } = useAction();

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    if (params.get("error")) {
      window.history.replaceState(null, "", window.location.pathname);
    }
  }, []);

  useEffect(() => {
    if (cooldown <= 0) return;
    const timer = setInterval(() => setCooldown((c) => Math.max(0, c - 1)), 1000);
    return () => clearInterval(timer);
  }, [cooldown]);

  function switchMethod(next: Method) {
    setMethod(next);
    setSent(false);
    setCode("");
    setInfo("");
    setError("");
    setOauthError("");
    setCooldown(0);
  }

  function startGoogle() {
    setError("");
    setOauthError("");
    if (providers && !providers.google) {
      setOauthError(OAUTH_ERRORS.google_not_configured);
      return;
    }
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- server-side OAuth redirect
    window.location.assign(`${window.location.origin}/api/v1/auth/google/start`);
  }

  function requestCode(event: FormEvent) {
    event.preventDefault();
    setOauthError("");
    setInfo("");
    run(async () => {
      if (method === "phone") {
        const fullPhone = buildPhone(country, phone);
        const res = await api<{ status: string; phone: string; cooldown_seconds?: number; sms_preview?: boolean }>(
          "/auth/request-phone-code",
          { json: { phone: fullPhone } },
        );
        setNormalizedPhone(res.phone);
        setSmsPreview(Boolean(res.sms_preview));
        setCooldown(res.cooldown_seconds ?? 45);
        setSent(true);
      } else {
        await api("/auth/request-code", { json: { email } });
        setCooldown(45);
        setSent(true);
      }
    });
  }

  function resendCode() {
    if (cooldown > 0) return;
    setInfo("");
    run(async () => {
      if (method === "phone") {
        const res = await api<{ status: string; phone: string; cooldown_seconds?: number; sms_preview?: boolean }>(
          "/auth/request-phone-code",
          { json: { phone: normalizedPhone || buildPhone(country, phone) } },
        );
        setNormalizedPhone(res.phone);
        setSmsPreview(Boolean(res.sms_preview));
        setCooldown(res.cooldown_seconds ?? 45);
        setInfo("A fresh 6-digit verification code has been sent on WhatsApp.");
      } else {
        await api("/auth/request-code", { json: { email } });
        setCooldown(45);
        setInfo("A fresh 6-digit login code has been emailed.");
      }
    });
  }

  function verify(event: FormEvent) {
    event.preventDefault();
    setOauthError("");
    run(async () => {
      if (method === "phone") {
        await api("/auth/verify-phone", { json: { phone: normalizedPhone || buildPhone(country, phone), code } });
      } else {
        await api("/auth/verify", { json: { email, code } });
      }
      const me = await api<Me>("/auth/me");
      router.replace(me.role === "platform_admin" ? "/admin" : "/dashboard");
    });
  }

  const activeCountry = COUNTRIES.find((c) => c.code === country) ?? COUNTRIES[0];
  const targetDisplay = method === "phone" ? normalizedPhone || buildPhone(country, phone) : email;

  return (
    <main className="grid min-h-screen lg:grid-cols-[1.08fr_1fr]">
      {/* Left deep marine-teal medical showcase */}
      <section className="hidden flex-col justify-between bg-[var(--brand-ink-deep)] px-12 py-11 text-[#eef5f7] lg:flex">
        <ProlumeLogo subtitle="Medical Content Studio" size={40} dark />

        <div className="my-auto max-w-lg py-10">
          <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[#7ed2c3]">
            Built for practising doctors &amp; specialists
          </p>
          <h1 className="mt-4 text-[2.45rem] font-semibold leading-[1.14] tracking-[-0.03em] text-white">
            Patient education families can trust, in your clinical voice.
          </h1>
          <p className="mt-4 text-sm leading-relaxed text-[#bdd2d9]">
            Research medical topics, generate bilingual English &amp; Urdu single-image posters, and grow your clinic&apos;s digital presence without sacrificing clinical accuracy.
          </p>

          <ol className="mt-10 divide-y divide-white/12 border-y border-white/12">
            {PILLARS.map((pillar) => (
              <li key={pillar.number} className="grid grid-cols-[2.25rem_1fr] gap-3 py-4">
                <span className="text-xs font-semibold tracking-wider text-[#7ed2c3] tabular-nums">{pillar.number}</span>
                <div>
                  <p className="text-sm font-semibold text-white">{pillar.title}</p>
                  <p className="mt-0.5 text-sm leading-relaxed text-[#aec5cd]">{pillar.text}</p>
                </div>
              </li>
            ))}
          </ol>
        </div>

        <p className="text-xs text-[#88a4ae]">
          General health education only · Always reviewed and approved by the doctor before publication.
        </p>
      </section>

      {/* Right clean medical-tech sign-in panel */}
      <section className="flex flex-col justify-center bg-[var(--bg-canvas)] px-6 py-12 sm:px-10">
        <div className="mx-auto w-full max-w-[420px]">
          <div className="mb-8 flex items-center gap-2.5 lg:hidden">
            <ProlumeMark size={34} />
            <span className="text-base font-semibold tracking-[-0.02em] text-[var(--text-primary)]">Prolume</span>
          </div>

          <h2 className="text-[1.75rem] font-semibold leading-tight tracking-[-0.025em] text-[var(--text-primary)]">
            {sent ? "Enter verification code" : "Sign in to your practice"}
          </h2>
          <p className="mt-1.5 text-sm leading-relaxed text-[var(--text-secondary)]">
            {sent ? (
              <>
                We sent a 6-digit code to <strong className="font-semibold text-[var(--text-primary)]">{targetDisplay}</strong>. It expires in 10 minutes.
              </>
            ) : (
              "Sign in or create your clinic workspace. New accounts start with a 30-day free trial."
            )}
          </p>

          <div className="mt-6 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6 shadow-[0_1px_2px_rgba(11,45,57,0.04),0_4px_12px_rgba(11,45,57,0.02)]">
            {!sent ? (
              <div className="flex flex-col gap-5">
                <button
                  type="button"
                  onClick={startGoogle}
                  disabled={busy}
                  className="flex w-full items-center justify-center gap-2.5 rounded-lg border border-[var(--border-strong)] bg-white px-4 py-2.5 text-sm font-medium text-[var(--text-primary)] shadow-[0_1px_2px_rgba(11,45,57,0.04)] transition duration-150 hover:border-[#b3c5cd] hover:bg-[var(--bg-subtle)] disabled:opacity-50"
                >
                  <GoogleMark />
                  Continue with Google
                </button>

                <div className="relative flex items-center">
                  <div className="flex-1 border-t border-[var(--border-subtle)]" />
                  <span className="px-3 text-xs text-[var(--text-muted)]">or continue with one-time code</span>
                  <div className="flex-1 border-t border-[var(--border-subtle)]" />
                </div>

                <div role="tablist" aria-label="Sign-in method" className="grid grid-cols-2 gap-1 rounded-lg bg-[var(--bg-subtle)] p-1">
                  <button
                    type="button"
                    role="tab"
                    aria-selected={method === "phone"}
                    onClick={() => switchMethod("phone")}
                    className={`flex items-center justify-center gap-1.5 whitespace-nowrap rounded-md px-3 py-1.5 text-sm font-medium transition duration-150 ${
                      method === "phone"
                        ? "bg-white text-[var(--brand-primary)] shadow-[0_1px_2px_rgba(11,45,57,0.08)]"
                        : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                    }`}
                  >
                    <Icon name="phone" className="size-4" /> Mobile
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={method === "email"}
                    onClick={() => switchMethod("email")}
                    className={`flex items-center justify-center gap-1.5 whitespace-nowrap rounded-md px-3 py-1.5 text-sm font-medium transition duration-150 ${
                      method === "email"
                        ? "bg-white text-[var(--brand-primary)] shadow-[0_1px_2px_rgba(11,45,57,0.08)]"
                        : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                    }`}
                  >
                    <Icon name="mail" className="size-4" /> Email
                  </button>
                </div>

                <form onSubmit={requestCode} className="flex flex-col gap-4">
                  {method === "phone" ? (
                    <div className="flex flex-col gap-1.5">
                      <label htmlFor="login-phone" className="text-sm font-medium text-[var(--text-primary)]">
                        Mobile number
                      </label>
                      <div className="grid grid-cols-[6.75rem_1fr] gap-2">
                        <select
                          aria-label="Country code"
                          value={country}
                          onChange={(e) => setCountry(e.target.value)}
                          className={`${inputClass} px-2.5 text-sm`}
                        >
                          {COUNTRIES.map((c) => (
                            <option key={c.label} value={c.code}>
                              {c.label}
                            </option>
                          ))}
                        </select>
                        <input
                          id="login-phone"
                          type="tel"
                          required
                          autoComplete="tel-national"
                          placeholder={activeCountry.placeholder}
                          value={phone}
                          onChange={(e) => setPhone(e.target.value)}
                          className={inputClass}
                        />
                      </div>
                      <span className="text-xs text-[var(--text-muted)]">
                        We will send a 6-digit one-time verification code to this number on WhatsApp.
                      </span>
                    </div>
                  ) : (
                    <label className="flex flex-col gap-1.5 text-sm font-medium text-[var(--text-primary)]">
                      Work or clinic email
                      <input
                        type="email"
                        required
                        autoComplete="email"
                        placeholder="dr.ayesha@yourclinic.com"
                        value={email}
                        onChange={(e) => setEmail(e.target.value)}
                        className={inputClass}
                      />
                    </label>
                  )}

                  <Notice>{oauthError || error}</Notice>

                  <button className={buttonClass} disabled={busy}>
                    {busy
                      ? "Sending code…"
                      : method === "phone"
                        ? "Send code on WhatsApp"
                        : "Send email login code"}
                  </button>
                </form>
              </div>
            ) : (
              <form onSubmit={verify} className="flex flex-col gap-4">
                {method === "phone" && smsPreview && (
                  <Notice kind="info">
                    Development preview mode: Twilio SMS credentials are not configured locally, so your 6-digit code was mirrored to the local preview inbox (localhost:8025) and API logs.
                  </Notice>
                )}
                <label className="flex flex-col gap-1.5 text-sm font-medium text-[var(--text-primary)]">
                  6-digit verification code
                  <input
                    required
                    autoFocus
                    inputMode="numeric"
                    autoComplete="one-time-code"
                    pattern="\d{6}"
                    maxLength={6}
                    placeholder="000000"
                    value={code}
                    onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
                    className={`${inputClass} text-center font-mono text-2xl font-semibold tracking-[0.45em] tabular-nums`}
                  />
                </label>

                <Notice>{error}</Notice>
                {info && <Notice kind="info">{info}</Notice>}

                <button className={buttonClass} disabled={busy || code.length !== 6}>
                  {busy ? "Verifying…" : "Verify & sign in"}
                </button>

                <div className="flex items-center justify-between gap-2 pt-1">
                  <button
                    type="button"
                    className="text-xs font-medium text-[var(--brand-primary)] hover:underline disabled:cursor-not-allowed disabled:text-[var(--text-muted)] disabled:no-underline"
                    disabled={busy || cooldown > 0}
                    onClick={resendCode}
                  >
                    {cooldown > 0 ? `Resend code in ${cooldown}s` : "Resend code"}
                  </button>
                  <button
                    type="button"
                    className={quietButtonClass}
                    disabled={busy}
                    onClick={() => {
                      setSent(false);
                      setCode("");
                      setInfo("");
                      setError("");
                      setCooldown(0);
                    }}
                  >
                    {method === "phone" ? "Change number" : "Change email"}
                  </button>
                </div>
              </form>
            )}
          </div>

          <p className="mt-6 text-center text-xs text-[var(--text-muted)]">
            By continuing, you agree to our{" "}
            <Link href="/terms" className="font-medium text-[var(--brand-primary)] hover:underline">
              Terms of Service
            </Link>{" "}
            and{" "}
            <Link href="/privacy" className="font-medium text-[var(--brand-primary)] hover:underline">
              Privacy Policy
            </Link>
            .
          </p>
        </div>
      </section>
    </main>
  );
}
