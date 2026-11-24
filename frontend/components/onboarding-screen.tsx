"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";

import { ApiError, type FormOptions, type Profile, api } from "@/lib/api";

import { BrandForm, DocumentsManager } from "./brand-form";
import { EMPTY_PROFILE, ProfileFields, SECTIONS, cleanProfile } from "./profile-form";
import { Card, Notice, buttonClass, quietButtonClass, useAction } from "./ui";

const STEPS = [...SECTIONS, "Branding", "Your materials"];
const PROFILE_STEPS = SECTIONS.length;

export default function OnboardingScreen() {
  const router = useRouter();
  const [options, setOptions] = useState<FormOptions | null>(null);
  const [profile, setProfile] = useState<Profile>(EMPTY_PROFILE);
  const [step, setStep] = useState(0);
  const { busy, error, run } = useAction();

  useEffect(() => {
    (async () => {
      try {
        setOptions(await api<FormOptions>("/options"));
      } catch {
        router.replace("/login");
        return;
      }
      // Resume where the doctor left off.
      const existing = await api<Profile>("/profile").catch((e) => {
        if (e instanceof ApiError && e.status === 404) return null;
        throw e;
      });
      if (existing?.onboarding_completed) router.replace("/dashboard");
      else if (existing) setProfile(existing);
    })();
  }, [router]);

  if (!options) return <p className="p-8 text-slate-500">Loading…</p>;

  const last = step === STEPS.length - 1;

  function next(event: FormEvent) {
    event.preventDefault();
    run(async () => {
      if (step < PROFILE_STEPS || last) {
        const body = { ...cleanProfile(profile), onboarding_completed: last };
        setProfile(await api<Profile>("/profile", { method: "PUT", json: body }));
      }
      if (last) router.replace("/dashboard");
      else setStep(step + 1);
    });
  }

  return (
    <main className="mx-auto flex min-h-screen w-full max-w-2xl flex-col gap-6 p-4 py-8">
      <div>
        <h1 className="text-2xl font-bold text-teal-800">Welcome to DocContent AI</h1>
        <p className="text-slate-600">A few questions so your content sounds like you. You can change all of this later.</p>
      </div>
      <ol className="flex gap-1" aria-label="Progress">
        {STEPS.map((name, index) => (
          <li
            key={name}
            aria-current={index === step ? "step" : undefined}
            className={`h-2 flex-1 rounded-full ${index <= step ? "bg-teal-700" : "bg-slate-200"}`}
          >
            <span className="sr-only">{name}</span>
          </li>
        ))}
      </ol>
      <Card title={`Step ${step + 1} of ${STEPS.length}: ${STEPS[step]}`}>
        <form onSubmit={next} className="flex flex-col gap-5">
          {step < PROFILE_STEPS && (
            <ProfileFields value={profile} onChange={setProfile} options={options} section={step} />
          )}
          {step === PROFILE_STEPS && <BrandForm options={options} />}
          {last && <DocumentsManager />}
          <Notice>{error}</Notice>
          <div className="flex justify-between gap-3 border-t border-slate-200 pt-4">
            <button
              type="button"
              className={quietButtonClass}
              disabled={step === 0 || busy}
              onClick={() => setStep(step - 1)}
            >
              Back
            </button>
            <button className={buttonClass} disabled={busy}>
              {busy ? "Saving…" : last ? "Finish" : "Continue"}
            </button>
          </div>
        </form>
      </Card>
    </main>
  );
}
