"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { api } from "@/lib/api";

import { Icon, type IconName, Notice, buttonClass, inputClass, quietButtonClass, useAction } from "./ui";

const POINTS: { icon: IconName; title: string; text: string }[] = [
  { icon: "shield", title: "Researched from trusted sources", text: "WHO, NHS, CDC, AAP and more — every claim checked against the page it came from." },
  { icon: "posts", title: "You approve everything", text: "Nothing is published until you have read it and said yes." },
  { icon: "share", title: "Ready for your channels", text: "Designed in your brand for Facebook, Instagram and WhatsApp, in English and Urdu." },
];

export default function LoginScreen() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [sent, setSent] = useState(false);
  const { busy, error, run } = useAction();

  function requestCode(event: FormEvent) {
    event.preventDefault();
    run(async () => {
      await api("/auth/request-code", { json: { email } });
      setSent(true);
    });
  }

  function verify(event: FormEvent) {
    event.preventDefault();
    run(async () => {
      await api("/auth/verify", { json: { email, code } });
      router.replace("/dashboard"); // the app shell sends new doctors to onboarding and admins to the admin area
    });
  }

  return (
    <main className="grid min-h-screen lg:grid-cols-2">
      <section className="hidden flex-col justify-between bg-slate-900 p-12 text-white lg:flex">
        <div className="flex items-center gap-2.5">
          <span className="flex size-10 items-center justify-center rounded-xl bg-teal-500">
            <Icon name="pulse" />
          </span>
          <span className="text-lg font-semibold">DocContent AI</span>
        </div>
        <div>
          <h1 className="max-w-md text-4xl font-bold leading-tight tracking-tight">Patient education your patients can trust, in your voice.</h1>
          <ul className="mt-10 flex max-w-md flex-col gap-6">
            {POINTS.map((point) => (
              <li key={point.title} className="flex gap-4">
                <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-slate-800 text-teal-400">
                  <Icon name={point.icon} />
                </span>
                <div>
                  <p className="font-semibold">{point.title}</p>
                  <p className="text-sm text-slate-400">{point.text}</p>
                </div>
              </li>
            ))}
          </ul>
        </div>
        <p className="text-sm text-slate-500">General health education. Not a substitute for individual medical care.</p>
      </section>

      <section className="flex flex-col justify-center bg-slate-50 px-6 py-12">
        <div className="mx-auto w-full max-w-sm">
          <div className="mb-8 flex items-center gap-2.5 lg:hidden">
            <span className="flex size-10 items-center justify-center rounded-xl bg-teal-600 text-white">
              <Icon name="pulse" />
            </span>
            <span className="text-lg font-semibold text-slate-900">DocContent AI</span>
          </div>
          <h2 className="text-2xl font-bold tracking-tight text-slate-900">{sent ? "Enter your code" : "Sign in or create your account"}</h2>
          <p className="mt-1 text-sm text-slate-600">
            {sent ? (
              <>
                We sent a 6-digit code to <strong>{email}</strong>. It expires in 10 minutes.
              </>
            ) : (
              "No password needed. New here? Your first month is free."
            )}
          </p>

          <div className="mt-6 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
            {!sent ? (
              <form onSubmit={requestCode} className="flex flex-col gap-4">
                <label className="flex flex-col gap-1.5 text-sm font-medium text-slate-700">
                  Email address
                  <input
                    type="email"
                    required
                    autoComplete="email"
                    placeholder="you@yourclinic.com"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    className={inputClass}
                  />
                </label>
                <Notice>{error}</Notice>
                <button className={buttonClass} disabled={busy}>
                  {busy ? "Sending…" : "Email me a login code"}
                </button>
              </form>
            ) : (
              <form onSubmit={verify} className="flex flex-col gap-4">
                <label className="flex flex-col gap-1.5 text-sm font-medium text-slate-700">
                  Login code
                  <input
                    required
                    inputMode="numeric"
                    autoComplete="one-time-code"
                    pattern="\d{6}"
                    maxLength={6}
                    value={code}
                    onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
                    className={`${inputClass} text-center text-2xl tracking-[0.5em]`}
                  />
                </label>
                <Notice>{error}</Notice>
                <button className={buttonClass} disabled={busy || code.length !== 6}>
                  {busy ? "Checking…" : "Sign in"}
                </button>
                <button type="button" className={quietButtonClass} onClick={() => setSent(false)}>
                  Use a different email
                </button>
              </form>
            )}
          </div>
        </div>
      </section>
    </main>
  );
}
