import Link from "next/link";

export default function NotFound() {
  return (
    <main className="flex min-h-screen flex-col items-center justify-center bg-[var(--bg-canvas)] px-6 text-center">
      <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--brand-primary)]">404 · Not found</p>
      <h1 className="mt-3 text-3xl font-semibold tracking-[-0.025em] text-[var(--text-primary)]">We could not find that page</h1>
      <p className="mt-2 max-w-md text-sm leading-relaxed text-[var(--text-secondary)]">
        The link may have moved or expired. Return to your Prolume workspace to continue.
      </p>
      <Link
        href="/dashboard"
        className="mt-6 inline-flex items-center justify-center rounded-lg bg-[var(--brand-primary)] px-5 py-2.5 text-sm font-semibold text-white shadow-[0_1px_2px_rgba(13,110,122,0.22)] transition hover:bg-[var(--brand-primary-hover)]"
      >
        Return to overview
      </Link>
    </main>
  );
}
