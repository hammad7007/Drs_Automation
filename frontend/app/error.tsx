"use client";

export default function GlobalError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <main className="flex min-h-screen flex-col items-center justify-center bg-[var(--bg-canvas)] px-6 text-center">
      <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--status-error)]">Unexpected error</p>
      <h1 className="mt-3 text-3xl font-semibold tracking-[-0.025em] text-[var(--text-primary)]">Something went wrong</h1>
      <p className="mt-2 max-w-md text-sm leading-relaxed text-[var(--text-secondary)]">
        {error.message || "An unexpected error occurred while loading this view."}
      </p>
      <button
        onClick={reset}
        className="mt-6 inline-flex items-center justify-center rounded-lg bg-[var(--brand-primary)] px-5 py-2.5 text-sm font-semibold text-white shadow-[0_1px_2px_rgba(13,110,122,0.22)] transition hover:bg-[var(--brand-primary-hover)]"
      >
        Try again
      </button>
    </main>
  );
}
