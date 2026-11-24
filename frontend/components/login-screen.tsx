"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { api } from "@/lib/api";

import { Card, Notice, buttonClass, inputClass, quietButtonClass, useAction } from "./ui";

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
      router.replace("/dashboard"); // the app shell sends new doctors to onboarding
    });
  }

  return (
    <main className="mx-auto flex min-h-screen w-full max-w-md flex-col justify-center gap-6 p-4">
      <div>
        <h1 className="text-2xl font-bold text-teal-800">DocContent AI</h1>
        <p className="text-slate-600">Patient education content, reviewed and approved by you.</p>
      </div>
      <Card title={sent ? "Enter your code" : "Sign in or create an account"}>
        {!sent ? (
          <form onSubmit={requestCode} className="flex flex-col gap-4">
            <label className="flex flex-col gap-1 text-sm font-medium text-slate-700">
              Email address
              <input
                type="email"
                required
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className={inputClass}
              />
            </label>
            <Notice>{error}</Notice>
            <button className={buttonClass} disabled={busy}>
              {busy ? "Sending…" : "Email me a login code"}
            </button>
            <p className="text-sm text-slate-500">No password needed. New here? Your first month is free.</p>
          </form>
        ) : (
          <form onSubmit={verify} className="flex flex-col gap-4">
            <p className="text-sm text-slate-600">
              We sent a 6-digit code to <strong>{email}</strong>. It expires in 10 minutes.
            </p>
            <label className="flex flex-col gap-1 text-sm font-medium text-slate-700">
              Login code
              <input
                required
                inputMode="numeric"
                autoComplete="one-time-code"
                pattern="\d{6}"
                maxLength={6}
                value={code}
                onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
                className={`${inputClass} text-center text-2xl tracking-widest`}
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
      </Card>
    </main>
  );
}
