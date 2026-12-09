"use client";

import { type ChangeEvent, useState } from "react";

import { type Branding, type FormOptions, type KnowledgeDocument, api } from "@/lib/api";

import { Badge, Notice, buttonClass, dangerButtonClass, inputClass, pretty, useAction, useLoad } from "./ui";

const COLORS = [
  ["primary_color", "Primary colour"],
  ["secondary_color", "Secondary colour"],
  ["accent_color", "Accent colour"],
] as const;

const FONT_FIELDS = [
  ["heading_font", "English heading font"],
  ["body_font", "English body font"],
] as const;

export function BrandForm({ options }: { options: FormOptions }) {
  const { data: brand, setData: setBrand, error: loadError } = useLoad<Branding>("/branding");
  const { busy, error, run } = useAction();
  const [saved, setSaved] = useState(false);

  if (!brand) return <Notice>{loadError}</Notice>;

  const change = (name: keyof Branding, value: string) => {
    setSaved(false);
    setBrand({ ...brand, [name]: value });
  };

  const save = () =>
    run(async () => {
      const { logo_url: _logo, photo_url: _photo, ...body } = brand;
      void _logo;
      void _photo;
      setBrand(await api<Branding>("/branding", { method: "PUT", json: body }));
      setSaved(true);
    });

  const uploadImage =
    (endpoint: "/branding/logo" | "/branding/photo", field: "logo_url" | "photo_url") =>
    (event: ChangeEvent<HTMLInputElement>) => {
      const file = event.target.files?.[0];
      if (!file) return;
      const form = new FormData();
      form.append("file", file);
      run(async () => {
        const result = await api<Branding>(endpoint, { form });
        setBrand({ ...brand, [field]: result[field] });
        setSaved(true);
      });
      event.target.value = "";
    };

  return (
    <div className="flex flex-col gap-5">
      <div className="grid gap-4 sm:grid-cols-3">
        {COLORS.map(([name, label]) => (
          <label key={name} className="flex flex-col gap-1.5 text-sm font-medium text-[var(--text-primary)]">
            <span className="flex items-center justify-between">
              {label}
              <code className="rounded bg-[var(--bg-subtle)] px-1.5 py-0.5 text-xs font-normal text-[var(--text-secondary)]">
                {brand[name]}
              </code>
            </span>
            <input
              type="color"
              value={brand[name]}
              onChange={(e) => change(name, e.target.value)}
              className="h-11 w-full cursor-pointer rounded-lg border border-[var(--border-strong)] bg-white p-1"
            />
          </label>
        ))}
      </div>

      <div className="grid gap-4 sm:grid-cols-2">
        {FONT_FIELDS.map(([name, label]) => (
          <label key={name} className="flex flex-col gap-1.5 text-sm font-medium text-[var(--text-primary)]">
            {label}
            <select value={brand[name]} onChange={(e) => change(name, e.target.value)} className={inputClass}>
              {options.fonts.map((font) => (
                <option key={font}>{font}</option>
              ))}
            </select>
          </label>
        ))}
      </div>
      <p className="text-xs text-[var(--text-muted)]">
        Urdu posters automatically render in authentic{" "}
        <strong className="font-semibold text-[var(--text-primary)]">Jameel Noori Nastaleeq</strong> calligraphy.
      </p>

      <div className="grid gap-4 sm:grid-cols-2">
        <label className="flex flex-col gap-1.5 text-sm font-medium text-[var(--text-primary)]">
          <span>
            Doctor portrait photo <span className="font-normal text-[var(--text-muted)]">(shown in poster header)</span>
          </span>
          <input
            type="file"
            accept="image/png,image/jpeg,image/webp"
            onChange={uploadImage("/branding/photo", "photo_url")}
            className="rounded-lg border border-dashed border-[var(--border-strong)] bg-[var(--bg-canvas)] p-3 text-sm text-[var(--text-primary)] file:mr-3 file:rounded-md file:border-0 file:bg-[var(--brand-primary)] file:px-3 file:py-1.5 file:text-xs file:font-semibold file:text-white hover:border-[var(--brand-primary)]"
          />
        </label>
        <label className="flex flex-col gap-1.5 text-sm font-medium text-[var(--text-primary)]">
          <span>
            Clinic logo <span className="font-normal text-[var(--text-muted)]">(PNG, JPEG or WebP)</span>
          </span>
          <input
            type="file"
            accept="image/png,image/jpeg,image/webp"
            onChange={uploadImage("/branding/logo", "logo_url")}
            className="rounded-lg border border-dashed border-[var(--border-strong)] bg-[var(--bg-canvas)] p-3 text-sm text-[var(--text-primary)] file:mr-3 file:rounded-md file:border-0 file:bg-[var(--brand-ink-deep)] file:px-3 file:py-1.5 file:text-xs file:font-semibold file:text-white hover:border-[var(--brand-primary)]"
          />
        </label>
      </div>

      {/* Accurate miniature preview of the 1080x1080 poster layout */}
      <div className="overflow-hidden rounded-xl border border-[var(--border-subtle)] bg-gradient-to-br from-[#e2f3ff] via-[#f4fbff] to-[#e9f5ff] p-4">
        <p className="mb-2.5 text-[11px] font-semibold uppercase tracking-[0.12em] text-[#4c6273]">Poster preview</p>
        <div className="flex gap-3">
          <div className="flex w-28 shrink-0 flex-col items-center">
            <div
              className="flex h-24 w-24 items-center justify-center overflow-hidden rounded-2xl border-2 border-white shadow-sm"
              style={{ background: `linear-gradient(135deg, ${brand.primary_color}, ${brand.secondary_color})` }}
            >
              {brand.photo_url ? (
                // eslint-disable-next-line @next/next/no-img-element -- short-lived signed URL
                <img src={brand.photo_url} alt="Doctor portrait" className="size-full object-cover object-top" />
              ) : brand.logo_url ? (
                // eslint-disable-next-line @next/next/no-img-element -- short-lived signed URL
                <img src={brand.logo_url} alt="Clinic logo" className="size-16 rounded-lg bg-white object-contain p-1" />
              ) : (
                <span className="text-xs font-semibold text-white">Portrait</span>
              )}
            </div>
            <div
              className="-mt-2.5 w-full rounded-lg border border-white px-2 py-1 text-center text-[10px] font-bold text-[#fde047] shadow-xs"
              style={{ background: `linear-gradient(90deg, #0f296b, ${brand.secondary_color})` }}
            >
              Dr. Your Name
            </div>
          </div>

          <div className="flex min-w-0 flex-1 flex-col gap-2">
            <div
              className="rounded-xl border-2 border-white px-3 py-2 text-center text-sm font-bold text-white shadow-xs"
              style={{ background: `linear-gradient(135deg, #0b2a6f, ${brand.primary_color})` }}
            >
              Educational Infographic Poster
            </div>
            <div className="rounded-xl border border-sky-300 bg-white/95 px-3 py-2 text-[11px] font-semibold text-[#0f296b]">
              Warm clinician intro &amp; parent-friendly Q&amp;A bubble
            </div>
          </div>
        </div>

        <div className="mt-3 grid grid-cols-3 gap-2 text-[10px]">
          <div className="rounded-xl border-2 border-yellow-400 bg-yellow-100 p-2 font-semibold text-slate-800">
            <span className="block font-bold text-rose-700">Key Points</span>
            Pinned takeaway card
          </div>
          <div className="rounded-xl border-2 border-emerald-400 bg-emerald-50 p-2 font-semibold text-slate-800">
            <span className="inline-block rounded-full bg-emerald-600 px-2 py-0.5 text-[9px] text-white">What You Can Do</span>
            <span className="mt-1 block font-medium text-slate-600">Practical home steps</span>
          </div>
          <div className="rounded-xl border-2 border-rose-400 bg-rose-50 p-2 font-semibold text-slate-800">
            <span className="inline-block rounded-full bg-rose-700 px-2 py-0.5 text-[9px] text-white">Warning Signs</span>
            <span className="mt-1 block font-medium text-slate-600">When to see a doctor</span>
          </div>
        </div>

        <div
          className="mt-2.5 flex items-center gap-2 rounded-xl border-2 border-yellow-300 px-3 py-1.5 text-[11px] font-bold text-white"
          style={{ background: `linear-gradient(90deg, #0b2a6f, ${brand.primary_color})` }}
        >
          <span className="text-yellow-300">Remember:</span> Takeaway banner &amp; clinic footer
        </div>
      </div>

      <Notice>{error}</Notice>
      {saved && <Notice kind="info">Branding updated.</Notice>}
      <button type="button" className={`${buttonClass} self-start`} disabled={busy} onClick={save}>
        {busy ? "Saving…" : "Save branding"}
      </button>
    </div>
  );
}

const KINDS = ["previous_post", "educational_material", "medical_document", "branding_guideline"];

export function DocumentsManager() {
  const { data: documents, reload, error: loadError } = useLoad<KnowledgeDocument[]>("/knowledge");
  const { busy, error, run } = useAction();
  const [kind, setKind] = useState(KINDS[0]);

  const upload = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (!file) return;
    const form = new FormData();
    form.append("kind", kind);
    form.append("file", file);
    run(async () => {
      await api("/knowledge", { form });
      await reload();
    });
    event.target.value = "";
  };

  const remove = (id: string) =>
    run(async () => {
      await api(`/knowledge/${id}`, { method: "DELETE" });
      await reload();
    });

  return (
    <div className="flex flex-col gap-4">
      <p className="text-sm leading-relaxed text-[var(--text-secondary)]">
        Upload past posts, educational leaflets, or clinic brand guidelines (PDF, Word, text or images, up to 10 MB each).{" "}
        <strong className="font-semibold text-[var(--status-error)]">Do not upload anything that identifies a patient.</strong>
      </p>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="flex flex-col gap-1.5 text-sm font-medium text-[var(--text-primary)]">
          Document type
          <select value={kind} onChange={(e) => setKind(e.target.value)} className={inputClass}>
            {KINDS.map((k) => (
              <option key={k} value={k}>
                {pretty(k)}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1.5 text-sm font-medium text-[var(--text-primary)]">
          Choose file
          <input
            type="file"
            disabled={busy}
            onChange={upload}
            className="rounded-lg border border-dashed border-[var(--border-strong)] bg-[var(--bg-canvas)] p-2 text-sm text-[var(--text-primary)] file:mr-3 file:rounded-md file:border-0 file:bg-[var(--brand-primary)] file:px-3 file:py-1.5 file:text-xs file:font-semibold file:text-white"
          />
        </label>
      </div>
      <Notice>{error || loadError}</Notice>
      {documents && documents.length > 0 && (
        <ul className="divide-y divide-[var(--border-subtle)] rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)]">
          {documents.map((doc) => (
            <li key={doc.id} className="flex items-center justify-between gap-3 px-4 py-3 text-sm">
              <span className="min-w-0">
                <a href={doc.url} className="block truncate font-semibold text-[var(--brand-primary)] hover:underline">
                  {doc.filename}
                </a>
                <span className="mt-1 flex items-center gap-2 text-xs text-[var(--text-muted)]">
                  <Badge tone="slate">{pretty(doc.kind)}</Badge>
                  <span className="tabular-nums">{Math.max(1, Math.round(doc.size_bytes / 1024))} KB</span>
                </span>
              </span>
              <button type="button" className={dangerButtonClass} disabled={busy} onClick={() => remove(doc.id)}>
                Delete
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
