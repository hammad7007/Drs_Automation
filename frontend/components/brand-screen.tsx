"use client";

import type { FormOptions } from "@/lib/api";

import { BrandForm, DocumentsManager } from "./brand-form";
import { Card, Notice, useLoad } from "./ui";

export default function BrandScreen() {
  const { data: options, error } = useLoad<FormOptions>("/options");
  if (!options) return <Notice>{error}</Notice>;
  return (
    <>
      <h1 className="text-2xl font-bold text-slate-900">Brand settings</h1>
      <Card title="Colours, fonts and logo">
        <BrandForm options={options} />
      </Card>
      <Card title="Your materials">
        <DocumentsManager />
      </Card>
    </>
  );
}
