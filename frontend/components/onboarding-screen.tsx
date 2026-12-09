"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";

import { ApiError, type FormOptions, type Profile, api } from "@/lib/api";

import { BrandForm, DocumentsManager } from "./brand-form";
import { EMPTY_PROFILE, ProfileFields, SECTIONS, cleanProfile } from "./profile-form";
import { Card, Icon, Notice, buttonClass, quietButtonClass, useAction } from "./ui";

const STEPS = [...SECTIONS, "Brand & portrait", "Reference materials"];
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
      const existing = await api<Profile>("/profile").catch((e) => {
        if (e instanceof ApiError && e.status === 404) return null;
        throw e;
      });
      if (existing?.onboarding_completed) router.replace("/dashboard");
      else if (existing) setProfile({ ...existing, post_formats: ["single_image"] });
    })();
  }, [router]);

  if (!options) {
    return (
      <div className="flex min-h-screen items-center justify-center gap-3 text-sm text-[var(--text-secondary)]">
        <Icon name="pulse" className="size-4 text-[var(--brand-primary)]" /> Loading setup…
      </div>
    );
  }

  const last = step === STEPS.length - 1;

  function next(event: FormEvent) {
    event.preventDefault();
    run(async () => {
      if (step < PROFILE_STEPS || last) {
        const body = { ...cleanProfile(profile), post_formats: ["single_image"], onboarding_completed: last };
        setProfile(await api<Profile>("/profile", { method: "PUT", json: body }));
      }
      if (last) router.replace("/dashboard");
      else setStep(step + 1);
    });
  }

  return (
    <main className="mx-auto flex min-h-screen w-full max-w-2xl flex-col gap-6 px-4 py-10 sm:px-6">
      <div className="border-b border-[var(--border-subtle)] pb-5">
        <div className="flex items-center gap-2.5">
          <span className="flex size-8 items-center justify-center rounded-lg bg-[var(--brand-primary)] text-white">
            <Icon name="pulse" className="size-4" />
          </span>
          <span className="text-xs font-semibold uppercase tracking-[0.14em] text-[var(--brand-primary)]">
            Practice setup
          </span>
        </div>
        <h1 className="mt-3 text-2xl font-semibold tracking-[-0.025em] text-[var(--text-primary)] sm:text-3xl">
          Set up your clinical profile
        </h1>
        <p className="mt-1.5 text-sm leading-relaxed text-[var(--text-secondary)]">
          Share a few details about your practice so every single-image poster reflects your specialty, voice, and visual brand.
        </p>
      </div>

      <ol className="grid grid-cols-5 gap-2" aria-label="Setup steps">
        {STEPS.map((name, index) => {
          const active = index === step;
          const done = index < step;
          return (
            <li key={name} aria-current={active ? "step" : undefined} className="flex flex-col gap-1.5">
              <div
                className={`h-1.5 rounded-full transition-colors ${
                  active ? "bg-[var(--brand-primary)]" : done ? "bg-[var(--brand-secondary)]" : "bg-[var(--border-subtle)]"
                }`}
              />
              <span
                className={`truncate text-[11px] font-medium ${
                  active ? "text-[var(--brand-primary)]" : done ? "text-[var(--text-primary)]" : "text-[var(--text-muted)]"
                }`}
              >
                {index + 1}. {name}
              </span>
            </li>
          );
        })}
      </ol>

      <Card
        title={`Step ${step + 1} of ${STEPS.length} — ${STEPS[step]}`}
        description={
          step === PROFILE_STEPS
            ? "Portrait photo and clinic logo uploads save immediately. Press Save branding if you customize colours or fonts."
            : undefined
        }
      >
        <form onSubmit={next} className="flex flex-col gap-5">
          {step < PROFILE_STEPS && (
            <ProfileFields value={profile} onChange={setProfile} options={options} section={step} />
          )}
          {step === PROFILE_STEPS && <BrandForm options={options} />}
          {last && <DocumentsManager />}
          <Notice>{error}</Notice>
          <div className="flex justify-between gap-3 border-t border-[var(--border-subtle)] pt-4">
            <button
              type="button"
              className={quietButtonClass}
              disabled={step === 0 || busy}
              onClick={() => setStep(step - 1)}
            >
              Back
            </button>
            <button className={buttonClass} disabled={busy}>
              {busy ? "Saving…" : last ? "Finish & open workspace" : "Continue"}
            </button>
          </div>
        </form>
      </Card>
    </main>
  );
}
