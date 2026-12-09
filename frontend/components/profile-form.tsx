"use client";

import type { FormOptions, Profile } from "@/lib/api";

import { Badge, Icon, inputClass, pretty } from "./ui";

export const SECTIONS = ["About you", "Your practice", "Content preferences"] as const;

export const EMPTY_PROFILE: Profile = {
  display_name: "",
  qualifications: null,
  bio: null,
  specialty_code: null,
  clinic_name: null,
  contact_phone: null,
  contact_email: null,
  target_audience: null,
  languages: ["en"],
  tone: null,
  posts_per_week: 3,
  post_formats: ["single_image"],
  platforms: [],
  content_preferences: null,
  topics_to_avoid: null,
  disclaimer: null,
  auto_suggest_paused: false,
  onboarding_completed: false,
};

const TONES = ["Warm and reassuring", "Simple and friendly", "Professional", "Encouraging"];

type Field = {
  name: keyof Profile;
  label: string;
  section: number;
  type: "text" | "email" | "tel" | "textarea" | "select" | "checks" | "toggle" | "fixed_format";
  hint?: string;
  required?: boolean;
  choices?: (options: FormOptions) => { value: string; label: string }[];
};

const codes = (list: string[]) => list.map((value) => ({ value, label: pretty(value) }));

const FIELDS: Field[] = [
  { name: "display_name", label: "Your name as patients know you", section: 0, type: "text", required: true, hint: "e.g. Dr Ayesha Khan" },
  { name: "qualifications", label: "Qualifications", section: 0, type: "text", hint: "e.g. MBBS, FCPS (Paediatrics)" },
  { name: "specialty_code", label: "Specialty", section: 0, type: "select", choices: (o) => o.specialties.map((s) => ({ value: s.code, label: s.name })) },
  { name: "bio", label: "Short professional biography", section: 0, type: "textarea" },
  { name: "clinic_name", label: "Clinic or hospital name", section: 1, type: "text" },
  { name: "contact_phone", label: "Clinic phone", section: 1, type: "tel" },
  { name: "contact_email", label: "Clinic email", section: 1, type: "email" },
  { name: "target_audience", label: "Who is your content for?", section: 1, type: "textarea", hint: "e.g. Parents of children under 5 in Lahore" },
  { name: "languages", label: "Content languages", section: 2, type: "checks", choices: (o) => codes(o.languages) },
  { name: "tone", label: "Writing tone", section: 2, type: "select", choices: () => TONES.map((t) => ({ value: t, label: t })) },
  { name: "posts_per_week", label: "Posts per week", section: 2, type: "select", required: true, choices: () => [1, 2, 3, 4, 5, 6, 7].map((n) => ({ value: String(n), label: String(n) })) },
  { name: "post_formats", label: "Post format", section: 2, type: "fixed_format" },
  { name: "platforms", label: "Publishing channels", section: 2, type: "checks", choices: (o) => codes(o.platforms) },
  { name: "content_preferences", label: "Topics and themes to focus on", section: 2, type: "textarea" },
  { name: "topics_to_avoid", label: "Topics to avoid", section: 2, type: "textarea" },
  { name: "disclaimer", label: "Medical disclaimer shown on posters", section: 2, type: "textarea", hint: "e.g. General health education only, not a substitute for an in-person consultation." },
  { name: "auto_suggest_paused", label: "Pause automatic topic suggestions", section: 2, type: "toggle" },
]; // prettier-ignore

/** Empty strings become null so optional fields validate on the server, and format is locked to single_image. */
export function cleanProfile(profile: Profile): Profile {
  const cleaned = Object.fromEntries(
    Object.entries(profile).map(([key, value]) => [key, value === "" ? null : value]),
  ) as Profile;
  return { ...cleaned, post_formats: ["single_image"] };
}

type Props = {
  value: Profile;
  onChange: (next: Profile) => void;
  options: FormOptions;
  section?: number;
};

export function ProfileFields({ value, onChange, options, section }: Props) {
  const set = (name: keyof Profile, next: unknown) => onChange({ ...value, [name]: next });

  return (
    <div className="flex flex-col gap-4">
      {FIELDS.filter((f) => section === undefined || f.section === section).map((field) => {
        const id = `profile-${field.name}`;
        const current = value[field.name];
        const choices = field.choices?.(options) ?? [];

        if (field.type === "fixed_format") {
          return (
            <div key={field.name} className="rounded-lg border border-[var(--brand-primary-border)] bg-[var(--brand-primary-soft)]/70 p-3.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="flex items-center gap-2 text-sm font-medium text-[var(--text-primary)]">
                  <Icon name="image" className="size-4 text-[var(--brand-primary)]" /> Post format
                </span>
                <Badge tone="teal">Single Image · 1080×1080 JPEG</Badge>
              </div>
              <p className="mt-1 text-xs text-[var(--text-secondary)]">
                Every post is rendered as a single, high-resolution educational poster sized for Facebook, Instagram, and WhatsApp (Urdu uses Jameel Noori Nastaleeq).
              </p>
            </div>
          );
        }

        if (field.type === "toggle") {
          return (
            <label key={field.name} className="flex items-center gap-2.5 text-sm font-medium text-[var(--text-primary)]">
              <input
                type="checkbox"
                checked={Boolean(current)}
                onChange={(e) => set(field.name, e.target.checked)}
                className="size-4 accent-[#0d6e7a]"
              />
              {field.label}
            </label>
          );
        }

        if (field.type === "checks") {
          const selected = current as string[];
          return (
            <fieldset key={field.name}>
              <legend className="mb-1.5 text-sm font-medium text-[var(--text-primary)]">{field.label}</legend>
              <div className="flex flex-wrap gap-2">
                {choices.map((choice) => {
                  const checked = selected.includes(choice.value);
                  return (
                    <label
                      key={choice.value}
                      className={`flex cursor-pointer items-center gap-2 rounded-lg border px-3 py-2 text-sm transition duration-150 ${
                        checked
                          ? "border-[var(--brand-primary)] bg-[var(--brand-primary-soft)] font-medium text-[var(--brand-primary)]"
                          : "border-[var(--border-strong)] bg-white text-[var(--text-secondary)] hover:border-[#aec1c9]"
                      }`}
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={(e) =>
                          set(
                            field.name,
                            e.target.checked ? [...selected, choice.value] : selected.filter((v) => v !== choice.value),
                          )
                        }
                        className="size-4 accent-[#0d6e7a]"
                      />
                      {choice.label}
                    </label>
                  );
                })}
              </div>
            </fieldset>
          );
        }

        return (
          <div key={field.name} className="flex flex-col gap-1.5">
            <label htmlFor={id} className="text-sm font-medium text-[var(--text-primary)]">
              {field.label}
            </label>
            {field.type === "textarea" ? (
              <textarea
                id={id}
                rows={3}
                value={(current as string | null) ?? ""}
                onChange={(e) => set(field.name, e.target.value)}
                className={inputClass}
              />
            ) : field.type === "select" ? (
              <select
                id={id}
                required={field.required}
                value={String(current ?? "")}
                onChange={(e) =>
                  set(field.name, field.name === "posts_per_week" ? Number(e.target.value) : e.target.value)
                }
                className={inputClass}
              >
                {!field.required && <option value="">Choose…</option>}
                {choices.map((choice) => (
                  <option key={choice.value} value={choice.value}>
                    {choice.label}
                  </option>
                ))}
              </select>
            ) : (
              <input
                id={id}
                type={field.type}
                required={field.required}
                value={(current as string | null) ?? ""}
                onChange={(e) => set(field.name, e.target.value)}
                className={inputClass}
              />
            )}
            {field.hint && <p className="text-xs text-[var(--text-muted)]">{field.hint}</p>}
          </div>
        );
      })}
    </div>
  );
}
