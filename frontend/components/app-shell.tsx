"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { type ReactNode, useEffect, useState } from "react";

import { ApiError, type Inbox, type Me, type Profile, api } from "@/lib/api";

import { quietButtonClass } from "./ui";

// Only pages that exist. Research, posts, approvals, publishing, analytics and
// subscription pages are added by the phases that build them.
const NAV = [
  ["/dashboard", "Overview"],
  ["/topics", "Topics"],
  ["/calendar", "Calendar"],
  ["/posts", "Posts"],
  ["/notifications", "Notifications"],
  ["/social", "Accounts"],
  ["/analytics", "Analytics"],
  ["/subscription", "Subscription"],
  ["/brand", "Brand"],
  ["/profile", "Profile"],
] as const;

export default function AppShell({ children }: { children: ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const [me, setMe] = useState<Me | null>(null);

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

  // Platform admins only have the admin area; everyone else is kept out of it.
  useEffect(() => {
    if (!me) return;
    const admin = me.role === "platform_admin";
    if (admin && !pathname.startsWith("/admin")) router.replace("/admin");
    if (!admin && pathname.startsWith("/admin")) router.replace("/dashboard");
  }, [me, pathname, router]);

  // Unread count for the navigation badge: on every page change and once a minute.
  const [unread, setUnread] = useState(0);
  useEffect(() => {
    if (!me || me.role === "platform_admin") return;
    const check = () => api<Inbox>("/notifications").then((inbox) => setUnread(inbox.unread)).catch(() => {});
    check();
    const timer = setInterval(check, 60000);
    return () => clearInterval(timer);
  }, [me, pathname]);

  async function logout() {
    await api("/auth/logout", { method: "POST" });
    router.replace("/login");
  }

  if (!me) return <p className="p-8 text-slate-500">Loading…</p>;

  const trial = me.subscription?.status === "trialing" ? me.subscription : null;

  return (
    <div className="min-h-screen bg-slate-50">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-5xl items-center justify-between gap-4 px-4 py-3">
          <span className="text-lg font-bold text-teal-800">DocContent AI</span>
          <div className="flex items-center gap-3">
            <span className="hidden text-sm text-slate-500 sm:inline">{me.email}</span>
            <button className={quietButtonClass} onClick={logout}>
              Sign out
            </button>
          </div>
        </div>
        {me.role !== "platform_admin" && (
          <nav aria-label="Main" className="mx-auto flex max-w-5xl gap-1 overflow-x-auto px-2">
            {NAV.map(([href, label]) => {
              const active = pathname === href;
              return (
                <Link
                  key={href}
                  href={href}
                  aria-current={active ? "page" : undefined}
                  className={`whitespace-nowrap border-b-2 px-3 py-2 text-sm font-medium ${
                    active ? "border-teal-700 text-teal-800" : "border-transparent text-slate-600 hover:text-slate-900"
                  }`}
                >
                  {label}
                  {href === "/notifications" && unread > 0 && (
                    <span className="ml-1.5 rounded-full bg-teal-700 px-1.5 py-0.5 text-xs text-white">{unread}</span>
                  )}
                </Link>
              );
            })}
          </nav>
        )}
      </header>
      {trial && (
        <p className="bg-amber-50 px-4 py-2 text-center text-sm text-amber-900">
          Free trial — ends {new Date(trial.period_end).toLocaleDateString(undefined, { dateStyle: "medium" })}.{" "}
          <Link href="/subscription" className="font-medium underline">
            See plans
          </Link>
        </p>
      )}
      <main className="mx-auto flex max-w-5xl flex-col gap-6 p-4">
        {(me.role === "platform_admin") === pathname.startsWith("/admin") ? children : null}
      </main>
    </div>
  );
}
