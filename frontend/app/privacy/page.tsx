import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = {
  title: "Privacy Policy",
  description: "How Prolume handles doctor accounts, Google/SMS authentication, social tokens, and data deletion.",
};

export default function PrivacyPage() {
  return (
    <main className="mx-auto flex min-h-screen max-w-3xl flex-col gap-6 px-6 py-12">
      <header className="border-b border-[var(--border-subtle)] pb-6">
        <Link href="/login" className="text-xs font-semibold uppercase tracking-[0.14em] text-[var(--brand-primary)] hover:underline">
          ← Back to Prolume
        </Link>
        <h1 className="mt-3 text-3xl font-semibold tracking-[-0.025em] text-[var(--text-primary)]">Privacy Policy</h1>
        <p className="mt-1.5 text-sm text-[var(--text-secondary)]">
          How we protect clinician accounts, authentication credentials, and practice assets.
        </p>
      </header>

      <article className="space-y-6 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6 text-sm leading-relaxed text-[var(--text-secondary)] shadow-[0_1px_2px_rgba(11,45,57,0.04)] sm:p-8">
        <section>
          <h2 className="text-base font-semibold text-[var(--text-primary)]">1. No Patient Health Information (PHI)</h2>
          <p className="mt-1.5">
            Prolume is built strictly for general public health education. Doctors and clinic staff must never upload, enter, or share personally identifiable patient health information (PHI) in topics, captions, revision notes, or reference documents.
          </p>
        </section>

        <section>
          <h2 className="text-base font-semibold text-[var(--text-primary)]">2. Account &amp; Authentication Data</h2>
          <p className="mt-1.5">
            Depending on your chosen sign-in method, we store your email address, verified Google account identifier, or mobile phone number solely for authentication and account administration. One-time email and SMS verification codes are stored strictly as cryptographic HMAC hashes and expire after 10 minutes. All clinic data is isolated inside PostgreSQL using Row-Level Security.
          </p>
        </section>

        <section>
          <h2 className="text-base font-semibold text-[var(--text-primary)]">3. Facebook &amp; Instagram Integrations</h2>
          <p className="mt-1.5">
            When you connect a Facebook Page or linked Instagram Professional account via Meta Login, Page access tokens are encrypted at rest and never exposed in the browser or API responses. Disconnecting a channel immediately cancels scheduled jobs and deletes the stored token.
          </p>
        </section>

        <section id="data-deletion">
          <h2 className="text-base font-semibold text-[var(--text-primary)]">4. Data Deletion Requests</h2>
          <p className="mt-1.5">
            You can disconnect Facebook or Instagram at any time from <strong>Social channels</strong> or revoke access from your Facebook Business Integrations settings (which triggers our automated Meta Data Deletion Callback). To permanently delete your clinic account, contact platform support from your registered email or mobile number.
          </p>
        </section>
      </article>
    </main>
  );
}
