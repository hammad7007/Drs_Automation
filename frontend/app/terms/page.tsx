import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = {
  title: "Terms of Service",
  description: "Clinical governance, publishing responsibility, and terms of use for Prolume.",
};

export default function TermsPage() {
  return (
    <main className="mx-auto flex min-h-screen max-w-3xl flex-col gap-6 px-6 py-12">
      <header className="border-b border-[var(--border-subtle)] pb-6">
        <Link href="/login" className="text-xs font-semibold uppercase tracking-[0.14em] text-[var(--brand-primary)] hover:underline">
          ← Back to Prolume
        </Link>
        <h1 className="mt-3 text-3xl font-semibold tracking-[-0.025em] text-[var(--text-primary)]">Terms of Service</h1>
        <p className="mt-1.5 text-sm text-[var(--text-secondary)]">Clinical governance, publishing responsibility, and service terms.</p>
      </header>

      <article className="space-y-6 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6 text-sm leading-relaxed text-[var(--text-secondary)] shadow-[0_1px_2px_rgba(11,45,57,0.04)] sm:p-8">
        <section>
          <h2 className="text-base font-semibold text-[var(--text-primary)]">1. The Clinician Is the Publisher</h2>
          <p className="mt-1.5">
            Prolume assists with researching trusted public medical sources and rendering single-image educational posters. Nothing is published without the clinician&apos;s explicit approval of the exact version. By approving a poster, you confirm clinical accuracy, compliance with local medical regulations, and accept full responsibility as the publisher.
          </p>
        </section>

        <section>
          <h2 className="text-base font-semibold text-[var(--text-primary)]">2. Educational Scope Only</h2>
          <p className="mt-1.5">
            All content created on the platform is general health education for the public and is not a substitute for individual clinical diagnosis or treatment. You agree not to enter patient-identifying data into the service.
          </p>
        </section>

        <section>
          <h2 className="text-base font-semibold text-[var(--text-primary)]">3. Subscriptions &amp; Billing</h2>
          <p className="mt-1.5">
            New accounts begin with a free trial period and monthly poster quota. Paid plans are billed by bank-transfer invoice and activate upon payment confirmation. Expired or suspended accounts cannot generate or publish new posts.
          </p>
        </section>
      </article>
    </main>
  );
}
