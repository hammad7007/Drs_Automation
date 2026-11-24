"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { type ReactNode, useEffect, useState } from "react";

import { ApiError, type Inbox, type Me, type Profile, api } from "@/lib/api";

import { Icon, type IconName, useHash } from "./ui";

type Item = { href: string; label: string; icon: IconName };
type Group = { title?: string; items: Item[] };

// What a doctor sees. Grouped the way the work flows: plan, review, publish.
const DOCTOR_NAV: Group[] = [
  { items: [{ href: "/dashboard", label: "Home", icon: "home" }] },
  {
    title: "Plan content",
    items: [
      { href: "/topics", label: "Topics", icon: "topics" },
      { href: "/calendar", label: "Content calendar", icon: "calendar" },
    ],
  },
  {
    title: "Review and publish",
    items: [
      { href: "/posts", label: "Posts and approvals", icon: "posts" },
      { href: "/social", label: "Facebook, Instagram, WhatsApp", icon: "share" },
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
    title: "Your account",
    items: [
      { href: "/profile", label: "Doctor profile", icon: "user" },
      { href: "/brand", label: "Brand and materials", icon: "brand" },
      { href: "/subscription", label: "Subscription", icon: "card" },
    ],
  },
];

// What the platform admin sees. All on one page; the part after # picks the section.
const ADMIN_NAV: Group[] = [
  { items: [{ href: "/admin", label: "Overview", icon: "home" }] },
  {
    title: "Business",
    items: [
      { href: "/admin#tenants", label: "Doctors and clinics", icon: "users" },
      { href: "/admin#plans", label: "Plans and pricing", icon: "tag" },
      { href: "/admin#invoices", label: "Invoices and payments", icon: "receipt" },
    ],
  },
  {
    title: "Operations",
    items: [
      { href: "/admin#usage", label: "AI usage and cost", icon: "cpu" },
      { href: "/admin#issues", label: "Issues and safety flags", icon: "alert" },
      { href: "/admin#health", label: "System health", icon: "shield" },
    ],
  },
];

export default function AppShell({ children }: { children: ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const hash = useHash();
  const [me, setMe] = useState<Me | null>(null);
  const [menuOpen, setMenuOpen] = useState(false);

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

  // Platform admins only have the admin area; everyone else is kept out of it.
  useEffect(() => {
    if (!me) return;
    if (admin && !pathname.startsWith("/admin")) router.replace("/admin");
    if (!admin && pathname.startsWith("/admin")) router.replace("/dashboard");
  }, [me, admin, pathname, router]);

  // Unread count for the navigation badge: on every page change and once a minute.
  const [unread, setUnread] = useState(0);
  useEffect(() => {
    if (!me || admin) return;
    const check = () => api<Inbox>("/notifications").then((inbox) => setUnread(inbox.unread)).catch(() => {});
    check();
    const timer = setInterval(check, 60000);
    return () => clearInterval(timer);
  }, [me, admin, pathname]);

  useEffect(() => setMenuOpen(false), [pathname, hash]);

  async function logout() {
    await api("/auth/logout", { method: "POST" });
    router.replace("/login");
  }

  if (!me) {
    return (
      <div className="flex min-h-screen items-center justify-center text-slate-500">
        <Icon name="pulse" className="mr-2 size-5 animate-pulse text-teal-700" /> Loading…
      </div>
    );
  }

  const groups = admin ? ADMIN_NAV : DOCTOR_NAV;
  const isActive = (href: string) => (admin ? href === `/admin${hash ? `#${hash}` : ""}` : pathname === href);
  const trial = me.subscription?.status === "trialing" ? me.subscription : null;

  const sidebar = (
    <div className="flex h-full flex-col bg-slate-900 text-slate-300">
      <div className="flex items-center gap-2.5 px-5 py-5">
        <span className="flex size-9 items-center justify-center rounded-xl bg-teal-500 text-white">
          <Icon name="pulse" />
        </span>
        <div>
          <p className="font-semibold leading-tight text-white">DocContent AI</p>
          <p className="text-xs text-slate-400">{admin ? "Platform admin" : "Content assistant"}</p>
        </div>
      </div>
      <nav aria-label="Main" className="flex-1 overflow-y-auto px-3 pb-4">
        {groups.map((group, index) => (
          <div key={index} className="mt-4 first:mt-0">
            {group.title && <p className="px-3 pb-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-500">{group.title}</p>}
            <ul className="flex flex-col gap-0.5">
              {group.items.map((item) => {
                const active = isActive(item.href);
                const className = `flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition ${
                  active ? "bg-teal-600 text-white shadow-sm" : "text-slate-300 hover:bg-slate-800 hover:text-white"
                }`;
                const body = (
                  <>
                    <Icon name={item.icon} className="size-[18px]" />
                    <span className="flex-1">{item.label}</span>
                    {item.href === "/notifications" && unread > 0 && (
                      <span className="rounded-full bg-amber-400 px-1.5 py-0.5 text-[11px] font-bold text-slate-900">{unread}</span>
                    )}
                  </>
                );
                return (
                  <li key={item.href}>
                    {admin ? (
                      // A plain link, so the browser reports the # change to the admin page.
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
      <div className="border-t border-slate-800 p-3">
        <p className="truncate px-3 text-xs text-slate-400" title={me.email}>
          {me.email}
        </p>
        <button onClick={logout} className="mt-1 flex w-full items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium text-slate-300 hover:bg-slate-800 hover:text-white">
          <Icon name="logout" className="size-[18px]" /> Sign out
        </button>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen bg-slate-50">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 lg:block print:hidden">{sidebar}</aside>
      {menuOpen && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <button aria-label="Close menu" className="absolute inset-0 bg-slate-900/50" onClick={() => setMenuOpen(false)} />
          <div className="absolute inset-y-0 left-0 w-72 max-w-[85%] shadow-xl">{sidebar}</div>
        </div>
      )}

      <div className="lg:pl-64 print:pl-0">
        <header className="sticky top-0 z-20 flex items-center gap-3 border-b border-slate-200 bg-white/90 px-4 py-3 backdrop-blur lg:hidden print:hidden">
          <button aria-label="Open menu" onClick={() => setMenuOpen(true)} className="rounded-lg p-1.5 text-slate-700 hover:bg-slate-100">
            <Icon name="menu" className="size-6" />
          </button>
          <span className="font-semibold text-slate-900">DocContent AI</span>
        </header>

        {trial && (
          <p className="border-b border-amber-200 bg-amber-50 px-4 py-2 text-center text-sm text-amber-900 print:hidden">
            Free trial — ends {new Date(trial.period_end).toLocaleDateString(undefined, { dateStyle: "medium" })}.{" "}
            <Link href="/subscription" className="font-semibold underline">
              See plans
            </Link>
          </p>
        )}

        <main className="mx-auto flex max-w-6xl flex-col gap-6 px-4 py-6 sm:px-8 sm:py-8">
          {admin === pathname.startsWith("/admin") ? children : null}
        </main>
      </div>
    </div>
  );
}
