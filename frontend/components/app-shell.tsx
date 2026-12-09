"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { type ReactNode, useEffect, useState } from "react";

import { ApiError, type Inbox, type Me, type Profile, api } from "@/lib/api";

import { PhoneVerifyBanner } from "./phone-verify-banner";
import { ProlumeLogo, ProlumeMark } from "./prolume-logo";
import { Icon, type IconName, useHash } from "./ui";

type Item = { href: string; label: string; icon: IconName };
type Group = { title?: string; items: Item[] };

const DOCTOR_NAV: Group[] = [
  { items: [{ href: "/dashboard", label: "Overview", icon: "home" }] },
  {
    title: "Plan",
    items: [
      { href: "/topics", label: "Topics", icon: "topics" },
      { href: "/calendar", label: "Content calendar", icon: "calendar" },
    ],
  },
  {
    title: "Publish",
    items: [
      { href: "/posts", label: "Image posts", icon: "image" },
      { href: "/social", label: "Social channels", icon: "share" },
    ],
  },
  {
    title: "Insights",
    items: [
      { href: "/analytics", label: "Analytics", icon: "chart" },
      { href: "/notifications", label: "Notifications", icon: "bell" },
    ],
  },
  {
    title: "Practice",
    items: [
      { href: "/profile", label: "Doctor profile", icon: "user" },
      { href: "/brand", label: "Brand & portrait", icon: "brand" },
      { href: "/subscription", label: "Subscription", icon: "card" },
    ],
  },
];

const ADMIN_NAV: Group[] = [
  { items: [{ href: "/admin", label: "Overview", icon: "home" }] },
  {
    title: "Users & Billing",
    items: [
      { href: "/admin#users", label: "Doctors & users", icon: "users" },
      { href: "/admin#subscriptions", label: "Subscriptions", icon: "card" },
      { href: "/admin#plans", label: "Plans & pricing", icon: "tag" },
      { href: "/admin#invoices", label: "Invoices & payments", icon: "receipt" },
    ],
  },
  {
    title: "AI & Operations",
    items: [
      { href: "/admin#usage", label: "AI tokens & cost", icon: "cpu" },
      { href: "/admin#issues", label: "Issues & safety", icon: "alert" },
      { href: "/admin#health", label: "System health", icon: "shield" },
    ],
  },
];

const ROLE_LABEL: Record<string, string> = {
  super_admin: "Super Admin",
  admin: "Admin",
  support_ops: "Support / Ops",
};

export default function AppShell({ children }: { children: ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const hash = useHash();
  const [me, setMe] = useState<Me | null>(null);
  const [menuKey, setMenuKey] = useState<string | null>(null);
  const currentKey = `${pathname}#${hash}`;
  const menuOpen = menuKey === currentKey;

  useEffect(() => {
    (async () => {
      let user: Me;
      try {
        user = await api<Me>("/auth/me");
      } catch {
        router.replace("/login");
        return;
      }
      if (user.role !== "platform_admin") {
        const profile = await api<Profile>("/profile").catch((e) => {
          if (e instanceof ApiError && e.status === 404) return null;
          throw e;
        });
        if (!profile?.onboarding_completed) {
          router.replace("/onboarding");
          return;
        }
      }
      setMe(user);
    })();
  }, [router]);

  const admin = me?.role === "platform_admin";

  useEffect(() => {
    if (!me) return;
    if (admin && !pathname.startsWith("/admin")) router.replace("/admin");
    if (!admin && pathname.startsWith("/admin")) router.replace("/dashboard");
  }, [me, admin, pathname, router]);

  const [unread, setUnread] = useState(0);
  useEffect(() => {
    if (!me || admin) return;
    const check = () => api<Inbox>("/notifications").then((inbox) => setUnread(inbox.unread)).catch(() => {});
    check();
    const timer = setInterval(check, 60000);
    window.addEventListener("notifications-updated", check);
    return () => {
      clearInterval(timer);
      window.removeEventListener("notifications-updated", check);
    };
  }, [me, admin, pathname]);

  async function logout() {
    await api("/auth/logout", { method: "POST" });
    router.replace("/login");
  }

  if (!me) {
    return (
      <div className="flex min-h-screen items-center justify-center gap-3 text-sm text-[var(--text-secondary)]">
        <ProlumeMark size={32} />
        <span className="font-medium">Opening Prolume…</span>
      </div>
    );
  }

  const groups = admin ? ADMIN_NAV : DOCTOR_NAV;
  const isActive = (href: string) => (admin ? href === `/admin${hash ? `#${hash}` : ""}` : pathname === href);
  const sub = me.subscription;
  const trial = sub?.is_trial ? sub : null;
  const accountLabel = me.email || me.phone || "Signed-in account";

  const sidebar = (
    <div className="flex h-full flex-col border-r border-[var(--border-subtle)] bg-[var(--bg-sidebar)] text-[var(--text-primary)]">
      <div className="border-b border-[var(--border-subtle)] px-5 py-4">
        <ProlumeLogo
          subtitle={admin ? ROLE_LABEL[me.admin_role ?? "super_admin"] ?? "Platform control" : "Medical content studio"}
        />
      </div>

      <nav aria-label="Main" className="flex-1 overflow-y-auto px-3 py-4">
        {groups.map((group, index) => (
          <div key={index} className="mt-5 first:mt-0">
            {group.title && (
              <p className="px-3 pb-1.5 text-[11px] font-semibold uppercase tracking-[0.12em] text-[#7c9099]">
                {group.title}
              </p>
            )}
            <ul className="flex flex-col gap-0.5">
              {group.items.map((item) => {
                const active = isActive(item.href);
                const className = `group relative flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm transition duration-150 ${
                  active
                    ? "border border-[var(--brand-primary-border)] bg-white font-semibold text-[var(--brand-primary)] shadow-[0_1px_2px_rgba(11,45,57,0.05)]"
                    : "border border-transparent font-medium text-[var(--text-secondary)] hover:bg-[#e8eff1] hover:text-[var(--text-primary)]"
                }`;
                const body = (
                  <>
                    <Icon
                      name={item.icon}
                      className={`size-[17px] ${active ? "text-[var(--brand-primary)]" : "text-[#6f848e] group-hover:text-[var(--text-primary)]"}`}
                    />
                    <span className="flex-1 truncate">{item.label}</span>
                    {item.href === "/notifications" && unread > 0 && (
                      <span className="rounded-full bg-[var(--brand-accent)] px-2 py-0.5 text-[11px] font-semibold text-white tabular-nums">
                        {unread}
                      </span>
                    )}
                  </>
                );
                return (
                  <li key={item.href}>
                    {admin ? (
                      <a href={item.href} aria-current={active ? "page" : undefined} className={className}>
                        {body}
                      </a>
                    ) : (
                      <Link href={item.href} aria-current={active ? "page" : undefined} className={className}>
                        {body}
                      </Link>
                    )}
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </nav>

      <div className="border-t border-[var(--border-subtle)] p-3">
        <div className="rounded-lg border border-[var(--border-subtle)] bg-white px-3 py-2.5">
          <p className="truncate text-xs font-medium text-[var(--text-primary)]" title={accountLabel}>
            {accountLabel}
          </p>
          {me.email && me.phone && (
            <p className="truncate text-[11px] text-[var(--text-muted)]" title={me.phone}>
              {me.phone}
            </p>
          )}
          <p className="mt-1 text-[11px] text-[var(--text-muted)]">
            <Link href="/privacy" className="hover:text-[var(--brand-primary)] hover:underline">
              Privacy
            </Link>{" "}
            ·{" "}
            <Link href="/terms" className="hover:text-[var(--brand-primary)] hover:underline">
              Terms
            </Link>
          </p>
        </div>
        <button
          onClick={logout}
          className="mt-1.5 flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium text-[var(--text-secondary)] transition duration-150 hover:bg-[#e8eff1] hover:text-[var(--status-error)]"
        >
          <Icon name="logout" className="size-[17px]" /> Sign out
        </button>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-60 lg:block print:hidden">{sidebar}</aside>
      {menuOpen && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <button
            aria-label="Close menu"
            className="absolute inset-0 bg-[#0b2d39]/45 backdrop-blur-[1px]"
            onClick={() => setMenuKey(null)}
          />
          <div className="absolute inset-y-0 left-0 w-68 max-w-[85%] shadow-xl">{sidebar}</div>
        </div>
      )}

      <div className="lg:pl-60 print:pl-0">
        <header className="sticky top-0 z-20 flex items-center gap-3 border-b border-[var(--border-subtle)] bg-[var(--bg-canvas)]/95 px-4 py-3 backdrop-blur-sm lg:hidden print:hidden">
          <button
            aria-label="Open menu"
            onClick={() => setMenuKey(currentKey)}
            className="rounded-lg p-1.5 text-[var(--text-primary)] hover:bg-[#e8eff1]"
          >
            <Icon name="menu" className="size-5" />
          </button>
          <ProlumeMark size={28} />
          <span className="text-sm font-semibold tracking-[-0.015em] text-[var(--text-primary)]">Prolume</span>
        </header>

        {trial && (
          <div
            className={`border-b px-4 py-2 text-center text-xs font-medium print:hidden ${
              trial.limit_reached || trial.status === "expired"
                ? "border-[var(--brand-accent-border)] bg-[var(--brand-accent-soft)] text-[#7a361d]"
                : "border-[var(--brand-secondary-border)] bg-[var(--brand-secondary-soft)] text-[#1b5a50]"
            }`}
          >
            {trial.status === "expired" ? (
              <>Your free trial has ended.</>
            ) : trial.limit_reached ? (
              <>
                Free trial limit reached ({trial.posts_used}/{trial.posts_limit} posts used). Upgrade to keep generating medical posts.
              </>
            ) : (
              <>
                Free trial: <strong>{trial.posts_remaining}</strong> of {trial.posts_limit} posts left ·{" "}
                {trial.revisions_per_post} revisions/post · ends{" "}
                {new Date(`${trial.period_end}T00:00:00`).toLocaleDateString(undefined, { dateStyle: "medium" })}.
              </>
            )}{" "}
            <Link
              href="/subscription"
              className="ml-1 font-semibold text-[var(--brand-primary)] underline underline-offset-2 hover:text-[var(--brand-primary-hover)]"
            >
              {trial.limit_reached || trial.status === "expired" ? "Upgrade now" : "View plans"}
            </Link>
          </div>
        )}

        <main className="mx-auto flex max-w-5xl flex-col gap-6 px-4 py-7 sm:px-8 sm:py-9">
          {!admin && me.trial_phone_required && (
            <PhoneVerifyBanner onVerified={(updated) => setMe(updated)} />
          )}
          {admin === pathname.startsWith("/admin") ? children : null}
        </main>
      </div>
    </div>
  );
}
