"use client";

import { type ReactNode, useCallback, useEffect, useState, useSyncExternalStore } from "react";

import { api } from "@/lib/api";

/* Medical-tech design primitives backed by CSS design tokens in app/globals.css. */

export const inputClass =
  "w-full rounded-lg border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3.5 py-2.5 text-[15px] text-[var(--text-primary)] transition duration-150 placeholder:text-[#8ba0aa] hover:border-[#aec1c9] focus:border-[var(--brand-primary)] focus:outline-none focus:ring-2 focus:ring-[#0d6e7a]/15";

export const buttonClass =
  "inline-flex items-center justify-center gap-2 rounded-lg bg-[var(--brand-primary)] px-4 py-2.5 text-sm font-semibold text-white shadow-[0_1px_2px_rgba(13,110,122,0.22)] transition duration-150 hover:bg-[var(--brand-primary-hover)] active:translate-y-px focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--brand-primary)] focus-visible:ring-offset-2 focus-visible:ring-offset-[var(--bg-canvas)] disabled:cursor-not-allowed disabled:opacity-50";

export const aiButtonClass =
  "inline-flex items-center justify-center gap-2 rounded-lg bg-[var(--brand-ink-deep)] px-4 py-2.5 text-sm font-semibold text-white shadow-[0_1px_2px_rgba(11,45,57,0.20)] transition duration-150 hover:bg-[#134252] active:translate-y-px focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--brand-ink-deep)] focus-visible:ring-offset-2 focus-visible:ring-offset-[var(--bg-canvas)] disabled:cursor-not-allowed disabled:opacity-50";

export const approveButtonClass =
  "inline-flex items-center justify-center gap-2 rounded-lg bg-[var(--status-success)] px-4 py-2.5 text-sm font-semibold text-white shadow-[0_1px_2px_rgba(20,122,88,0.22)] transition duration-150 hover:bg-[#106347] active:translate-y-px focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--status-success)] focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-50";

export const dangerButtonClass =
  "inline-flex items-center justify-center gap-2 rounded-lg border border-[var(--status-error-border)] bg-[var(--status-error-soft)] px-3.5 py-2 text-sm font-medium text-[var(--status-error)] transition duration-150 hover:border-[#e7a5a8] hover:bg-[#fce6e7] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#bd3338]/20 disabled:cursor-not-allowed disabled:opacity-50";

export const quietButtonClass =
  "inline-flex items-center justify-center gap-2 rounded-lg border border-[var(--border-strong)] bg-[var(--bg-surface)] px-3.5 py-2 text-sm font-medium text-[var(--text-secondary)] transition duration-150 hover:border-[#b3c5cd] hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0d6e7a]/20 disabled:cursor-not-allowed disabled:opacity-50";

const LABELS: Record<string, string> = {
  en: "English",
  ur: "Urdu",
  ai: "AI suggestion",
  single_image: "Single image",
};

/** "single_image" -> "Single image" */
export function pretty(code: string): string {
  const text = LABELS[code] ?? code.replaceAll("_", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export function today(): string {
  return new Date().toISOString().slice(0, 10); // UTC, same as the backend
}

// Clean 24x24 stroked line icons.
const ICONS = {
  home: "M3 11l9-8 9 8M5 10v10h5v-6h4v6h5V10",
  topics: "M9 18h6M10 21h4M12 3a6 6 0 00-4 10.5c.7.7 1 1.5 1 2.5h6c0-1 .3-1.8 1-2.5A6 6 0 0012 3z",
  calendar: "M7 3v3M17 3v3M4 9h16M5 5h14a1 1 0 011 1v13a1 1 0 01-1 1H5a1 1 0 01-1-1V6a1 1 0 011-1z",
  posts: "M7 3h7l5 5v12a1 1 0 01-1 1H7a1 1 0 01-1-1V4a1 1 0 011-1zM14 3v5h5M9 13h6M9 17h6",
  share: "M8.6 13.5l6.8 4M15.4 6.5l-6.8 4M18 8a3 3 0 100-6 3 3 0 000 6zM6 15a3 3 0 100-6 3 3 0 000 6zM18 22a3 3 0 100-6 3 3 0 000 6z",
  chart: "M4 20V10M10 20V4M16 20v-7M22 20H2",
  bell: "M6 9a6 6 0 1112 0c0 6 2 7 2 7H4s2-1 2-7zM10 20a2 2 0 004 0",
  brand: "M12 3a9 9 0 100 18c1.1 0 2-.9 2-2 0-.5-.2-1-.5-1.3-.3-.4-.5-.8-.5-1.2a2 2 0 012-2h2a4 4 0 004-4c0-4.4-4-7.5-9-7.5zM7.5 12h.01M9.5 8h.01M14.5 8h.01",
  user: "M12 12a4 4 0 100-8 4 4 0 000 8zM4 21a8 8 0 0116 0",
  card: "M3 6h18a1 1 0 011 1v10a1 1 0 01-1 1H3a1 1 0 01-1-1V7a1 1 0 011-1zM2 10h20M6 15h4",
  users: "M9 11a4 4 0 100-8 4 4 0 000 8zM2 21a7 7 0 0114 0M17 11a3 3 0 100-6M22 21a6 6 0 00-4-5.7",
  cpu: "M9 3v3M15 3v3M9 18v3M15 18v3M3 9h3M3 15h3M18 9h3M18 15h3M7 6h10a1 1 0 011 1v10a1 1 0 01-1 1H7a1 1 0 01-1-1V7a1 1 0 011-1zM10 10h4v4h-4z",
  tag: "M3 12V4a1 1 0 011-1h8l9 9-9 9-9-9zM7.5 7.5h.01",
  receipt: "M6 3h12v18l-3-2-3 2-3-2-3 2V3zM9 8h6M9 12h6",
  alert: "M12 9v4M12 17h.01M10.3 3.9L2.5 17.5a2 2 0 001.7 3h15.6a2 2 0 001.7-3L13.7 3.9a2 2 0 00-3.4 0z",
  check: "M5 12l5 5 9-10",
  menu: "M4 6h16M4 12h16M4 18h16",
  logout: "M9 4H5a1 1 0 00-1 1v14a1 1 0 001 1h4M16 8l4 4-4 4M20 12H9",
  pulse: "M3 12h4l2-5 4 10 2-5h6",
  arrow: "M5 12h14M13 6l6 6-6 6",
  shield: "M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6l8-3zM9 12l2 2 4-4",
  sparkle: "M12 4v16M4 12h16M6.3 6.3l11.4 11.4M17.7 6.3L6.3 17.7",
  image: "M4 5h16a1 1 0 011 1v12a1 1 0 01-1 1H4a1 1 0 01-1-1V6a1 1 0 011-1zM8.5 10.5a1.5 1.5 0 100-3 1.5 1.5 0 000 3zM21 15l-5-5L5 19",
  download: "M12 3v12M7 10l5 5 5-5M4 20h16",
  copy: "M8 8h10a2 2 0 012 2v10a2 2 0 01-2 2H8a2 2 0 01-2-2V10a2 2 0 012-2zM16 8V6a2 2 0 00-2-2H6a2 2 0 00-2 2v8a2 2 0 002 2h2",
  phone: "M6.5 3h3l1.5 4-2 1.5a11 11 0 005.5 5.5L16 12l4 1.5v3a2 2 0 01-2.2 2A15.5 15.5 0 014.5 5.2 2 2 0 016.5 3z",
  mail: "M4 6h16a2 2 0 012 2v8a2 2 0 01-2 2H4a2 2 0 01-2-2V8a2 2 0 012-2zm0 2l8 5 8-5",
  expand: "M15 3h6v6M9 21H3v-6M21 3l-7 7M3 21l7-7",
  close: "M6 6l12 12M18 6L6 18",
  edit: "M16.5 3.5a2.1 2.1 0 013 3L7 19l-4 1 1-4L16.5 3.5z",
} as const;
export type IconName = keyof typeof ICONS;

export function Icon({ name, className = "size-[18px]" }: { name: IconName; className?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.75}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={`shrink-0 ${className}`}
    >
      <path d={ICONS[name]} />
    </svg>
  );
}

/** Crisp medical-tech page header with clean hierarchy and actions. */
export function PageHeader({
  title,
  description,
  eyebrow,
  children,
}: {
  title: string;
  description?: string;
  eyebrow?: string;
  children?: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-4 border-b border-[var(--border-subtle)] pb-5 print:hidden">
      <div>
        {eyebrow && (
          <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-[0.14em] text-[var(--brand-primary)]">
            {eyebrow}
          </p>
        )}
        <h1 className="text-[1.65rem] font-semibold leading-tight tracking-[-0.025em] text-[var(--text-primary)] sm:text-[1.85rem]">
          {title}
        </h1>
        {description && <p className="mt-1.5 max-w-2xl text-sm leading-relaxed text-[var(--text-secondary)]">{description}</p>}
      </div>
      {children && <div className="flex flex-wrap gap-2">{children}</div>}
    </div>
  );
}

export function Notice({ kind = "error", children }: { kind?: "error" | "info"; children: ReactNode }) {
  if (!children) return null;
  const tone =
    kind === "error"
      ? "border-[var(--status-error-border)] bg-[var(--status-error-soft)] text-[var(--status-error)]"
      : "border-[var(--brand-primary-border)] bg-[var(--brand-primary-soft)] text-[#0b4f58]";
  return (
    <p role={kind === "error" ? "alert" : "status"} className={`rounded-lg border px-4 py-3 text-sm leading-relaxed ${tone}`}>
      {children}
    </p>
  );
}

const TONES = {
  teal: "bg-[var(--brand-primary-soft)] text-[var(--brand-primary)] border-[var(--brand-primary-border)]",
  cyan: "bg-[var(--status-info-soft)] text-[var(--status-info)] border-[var(--status-info-border)]",
  emerald: "bg-[var(--status-success-soft)] text-[var(--status-success)] border-[var(--status-success-border)]",
  amber: "bg-[var(--status-warning-soft)] text-[var(--status-warning)] border-[var(--status-warning-border)]",
  rose: "bg-[var(--status-error-soft)] text-[var(--status-error)] border-[var(--status-error-border)]",
  red: "bg-[var(--status-error-soft)] text-[var(--status-error)] border-[var(--status-error-border)]",
  slate: "bg-[var(--bg-subtle)] text-[var(--text-secondary)] border-[var(--border-subtle)]",
  indigo: "bg-[var(--status-info-soft)] text-[var(--status-info)] border-[var(--status-info-border)]",
  violet: "bg-[var(--brand-secondary-soft)] text-[#1f6a5f] border-[var(--brand-secondary-border)]",
};
export type Tone = keyof typeof TONES;

export function Card({
  title,
  description,
  aside,
  children,
}: {
  title?: string;
  description?: string;
  aside?: ReactNode;
  accent?: Tone;
  children: ReactNode;
}) {
  return (
    <section className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 shadow-[0_1px_2px_rgba(11,45,57,0.04),0_4px_12px_rgba(11,45,57,0.02)] sm:p-6">
      {(title || aside) && (
        <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
          <div>
            {title && <h2 className="text-[15px] font-semibold tracking-[-0.01em] text-[var(--text-primary)]">{title}</h2>}
            {description && <p className="mt-0.5 text-sm text-[var(--text-muted)]">{description}</p>}
          </div>
          {aside}
        </div>
      )}
      {children}
    </section>
  );
}

const STAT_ICON_TONE: Record<Tone, string> = {
  teal: "bg-[var(--brand-primary-soft)] text-[var(--brand-primary)]",
  cyan: "bg-[var(--status-info-soft)] text-[var(--status-info)]",
  emerald: "bg-[var(--status-success-soft)] text-[var(--status-success)]",
  amber: "bg-[var(--status-warning-soft)] text-[var(--status-warning)]",
  rose: "bg-[var(--status-error-soft)] text-[var(--status-error)]",
  red: "bg-[var(--status-error-soft)] text-[var(--status-error)]",
  slate: "bg-[var(--bg-subtle)] text-[var(--text-secondary)]",
  indigo: "bg-[var(--status-info-soft)] text-[var(--status-info)]",
  violet: "bg-[var(--brand-secondary-soft)] text-[#1f6a5f]",
};

/** Grounded KPI metric tile with crisp tabular numerals. */
export function Stat({
  label,
  value,
  hint,
  icon,
  tone = "teal",
}: {
  label: string;
  value: ReactNode;
  hint?: string;
  icon?: IconName;
  tone?: Tone;
}) {
  return (
    <div className="flex flex-col justify-between rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 shadow-[0_1px_2px_rgba(11,45,57,0.04)] transition duration-150 hover:border-[var(--border-strong)]">
      <div className="flex items-center justify-between gap-2">
        <p className="text-xs font-medium text-[var(--text-muted)]">{label}</p>
        {icon && (
          <span className={`flex size-8 shrink-0 items-center justify-center rounded-lg ${STAT_ICON_TONE[tone]}`}>
            <Icon name={icon} className="size-4" />
          </span>
        )}
      </div>
      <p className="mt-2.5 truncate text-[1.75rem] font-semibold leading-none tracking-[-0.025em] text-[var(--text-primary)] tabular-nums">
        {value}
      </p>
      {hint && <p className="mt-2 truncate text-xs text-[var(--text-muted)]">{hint}</p>}
    </div>
  );
}

export function Badge({ tone = "slate", children }: { tone?: Tone; children: ReactNode }) {
  return (
    <span className={`inline-flex items-center rounded-md border px-2 py-0.5 text-xs font-medium ${TONES[tone]}`}>
      {children}
    </span>
  );
}

export function LoadingState({ label = "Loading…" }: { label?: string }) {
  return (
    <div
      role="status"
      className="flex items-center gap-3 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-5 py-8 text-sm text-[var(--text-secondary)]"
    >
      <span className="size-4 animate-spin rounded-full border-2 border-[var(--border-strong)] border-t-[var(--brand-primary)]" />
      <span>{label}</span>
    </div>
  );
}

/** The part of the address after "#", kept in sync as it changes. */
export function useHash(): string {
  return useSyncExternalStore(
    (notify) => {
      window.addEventListener("hashchange", notify);
      return () => window.removeEventListener("hashchange", notify);
    },
    () => window.location.hash.slice(1),
    () => "",
  );
}

/** Loads `path` on mount and whenever it changes. */
export function useLoad<T>(path: string) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const reload = useCallback(
    () =>
      api<T>(path)
        .then((value) => {
          setData(value);
          setError("");
        })
        .catch((e: Error) => setError(e.message)),
    [path],
  );
  useEffect(() => {
    reload();
  }, [reload]);
  return { data, setData, error, reload };
}

/** Runs an async action with a busy flag and a readable error message. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong");
    } finally {
      setBusy(false);
    }
  }
  return { busy, error, setError, run };
}
