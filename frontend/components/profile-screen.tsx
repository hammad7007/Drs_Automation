"use client";

import { type FormEvent, useState } from "react";

import { type FormOptions, type Profile, api } from "@/lib/api";

import { ProfileFields, SECTIONS, cleanProfile } from "./profile-form";
import { Card, LoadingState, Notice, PageHeader, buttonClass, useAction, useLoad } from "./ui";

export default function ProfileScreen() {
  const { data: options, error: optionsError } = useLoad<FormOptions>("/options");
  const { data: profile, setData: setProfile, error: profileError } = useLoad<Profile>("/profile");
  const { busy, error, run } = useAction();
  const [saved, setSaved] = useState(false);

  if (!options || !profile) {
    return optionsError || profileError ? <Notice>{optionsError || profileError}</Notice> : <LoadingState label="Loading doctor profile…" />;
  }

  function save(event: FormEvent) {
    event.preventDefault();
    run(async () => {
      setProfile(await api<Profile>("/profile", { method: "PUT", json: cleanProfile(profile!) }));
      setSaved(true);
    });
  }

  return (
    <form onSubmit={save} className="flex flex-col gap-6">
      <PageHeader
        eyebrow="Practice identity"
        title="Doctor profile"
        description="Manage your clinical credentials, target patient audience, tone, languages, and poster disclaimer."
      />
      {SECTIONS.map((title, section) => (
        <Card key={title} title={title}>
          <ProfileFields
            value={profile}
            onChange={(next) => {
              setSaved(false);
              setProfile(next);
            }}
            options={options}
            section={section}
          />
        </Card>
      ))}
      <Notice>{error}</Notice>
      {saved && <Notice kind="info">Profile saved.</Notice>}
      <button className={`${buttonClass} self-start`} disabled={busy}>
        {busy ? "Saving…" : "Save profile"}
      </button>
    </form>
  );
}
