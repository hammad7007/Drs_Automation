"use client";

import type { FormOptions } from "@/lib/api";

import { BrandForm, DocumentsManager } from "./brand-form";
import { Card, LoadingState, Notice, PageHeader, useLoad } from "./ui";

export default function BrandScreen() {
  const { data: options, error } = useLoad<FormOptions>("/options");
  if (!options) return error ? <Notice>{error}</Notice> : <LoadingState label="Loading brand settings…" />;
  return (
    <>
      <PageHeader
        eyebrow="Visual identity"
        title="Brand & portrait"
        description="Configure your portrait photo, clinic logo, colours, and English typography rendered onto every single-image poster."
      />
      <Card title="Colours, fonts, portrait & clinic logo">
        <BrandForm options={options} />
      </Card>
      <Card title="Reference materials">
        <DocumentsManager />
      </Card>
    </>
  );
}
