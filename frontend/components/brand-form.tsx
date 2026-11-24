"use client";

import { type ChangeEvent, useState } from "react";

import { type Branding, type FormOptions, type KnowledgeDocument, api } from "@/lib/api";

import { Notice, buttonClass, inputClass, pretty, quietButtonClass, useAction, useLoad } from "./ui";

const COLORS = [
  ["primary_color", "Primary colour"],
  ["secondary_color", "Secondary colour"],
  ["accent_color", "Accent colour"],
] as const;

const FONT_FIELDS = [
  ["heading_font", "Heading font"],
  ["body_font", "Body font"],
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
      const { logo_url: _unused, ...body } = brand;
      void _unused;
      setBrand(await api<Branding>("/branding", { method: "PUT", json: body }));
      setSaved(true);
    });

  const uploadLogo = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (!file) return;
    const form = new FormData();
    form.append("file", file);
    run(async () => {
      const result = await api<Branding>("/branding/logo", { form });
      setBrand({ ...brand, logo_url: result.logo_url });
    });
    event.target.value = "";
  };

  return (
    <div className="flex flex-col gap-5">
      <div className="grid gap-4 sm:grid-cols-3">
        {COLORS.map(([name, label]) => (
          <label key={name} className="flex flex-col gap-1 text-sm font-medium text-slate-700">
            {label}
            <input
              type="color"
              value={brand[name]}
              onChange={(e) => change(name, e.target.value)}
              className="h-11 w-full cursor-pointer rounded-lg border border-slate-300 bg-white p-1"
            />
          </label>
        ))}
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        {FONT_FIELDS.map(([name, label]) => (
          <label key={name} className="flex flex-col gap-1 text-sm font-medium text-slate-700">
            {label}
            <select value={brand[name]} onChange={(e) => change(name, e.target.value)} className={inputClass}>
              {options.fonts.map((font) => (
                <option key={font}>{font}</option>
              ))}
            </select>
          </label>
        ))}
      </div>
      <label className="flex flex-col gap-1 text-sm font-medium text-slate-700">
        Clinic logo (PNG, JPEG or WebP)
        <input type="file" accept="image/png,image/jpeg,image/webp" onChange={uploadLogo} className="text-sm" />
      </label>

      {/* A rough preview of how the colours and logo sit together. Real post templates arrive in Phase 3. */}
      <div
        className="flex items-center gap-4 rounded-xl p-5"
        style={{ backgroundColor: brand.primary_color, borderBottom: `6px solid ${brand.accent_color}` }}
      >
        {brand.logo_url ? (
          // eslint-disable-next-line @next/next/no-img-element -- short-lived signed URL, not optimisable
          <img src={brand.logo_url} alt="Your logo" className="size-16 rounded-lg bg-white object-contain p-1" />
        ) : (
          <div className="flex size-16 items-center justify-center rounded-lg bg-white/90 text-xs text-slate-500">
            Logo
          </div>
        )}
        <div className="text-white">
          <p className="text-lg font-bold">Sample post heading</p>
          <p className="text-sm" style={{ color: "#ffffffcc" }}>
            Body text preview
          </p>
        </div>
        <span className="ml-auto rounded-full px-3 py-1 text-xs text-white" style={{ backgroundColor: brand.secondary_color }}>
          Tag
        </span>
      </div>

      <Notice>{error}</Notice>
      {saved && <Notice kind="info">Branding saved.</Notice>}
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
      <p className="text-sm text-slate-600">
        Upload previous posts, educational material or brand guidelines so your content matches your style. PDF, Word,
        text or images, up to 10 MB each. <strong>Do not upload anything that identifies a patient.</strong>
      </p>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="flex flex-col gap-1 text-sm font-medium text-slate-700">
          What is it?
          <select value={kind} onChange={(e) => setKind(e.target.value)} className={inputClass}>
            {KINDS.map((k) => (
              <option key={k} value={k}>
                {pretty(k)}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-sm font-medium text-slate-700">
          File
          <input type="file" disabled={busy} onChange={upload} className="py-2 text-sm" />
        </label>
      </div>
      <Notice>{error || loadError}</Notice>
      {documents && documents.length > 0 && (
        <ul className="divide-y divide-slate-200 rounded-lg border border-slate-200">
          {documents.map((doc) => (
            <li key={doc.id} className="flex items-center justify-between gap-3 px-3 py-2 text-sm">
              <span className="min-w-0">
                <a href={doc.url} className="block truncate font-medium text-teal-800 underline">
                  {doc.filename}
                </a>
                <span className="text-slate-500">
                  {pretty(doc.kind)} · {Math.max(1, Math.round(doc.size_bytes / 1024))} KB
                </span>
              </span>
              <button type="button" className={quietButtonClass} disabled={busy} onClick={() => remove(doc.id)}>
                Delete
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
