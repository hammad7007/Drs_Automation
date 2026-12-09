"use client";

import Link from "next/link";
import { type FormEvent, useEffect, useState } from "react";

import { type Me, api } from "@/lib/api";

import AdminScreen from "./admin-screen";
import { ProlumeLogo, ProlumeMark } from "./prolume-logo";
import { Icon, type IconName, Notice, buttonClass, inputClass, quietButtonClass, useHash } from "./ui";

type NavItem = { href: string; label: string; icon: IconName };
type NavGroup = { title?: string; items: NavItem[] };

const ADMIN_NAV: NavGroup[] = [
  { items: [{ href: "/admin", label: "Dashboard", icon: "home" }] },
  {
    title: "Users & Billing",
    items: [
      { href: "/admin#users", label: "User management", icon: "users" },
      { href: "/admin#subscriptions", label: "Subscriptions", icon: "card" },
      { href: "/admin#plans", label: "Plans & pricing", icon: "tag" },
      { href: "/admin#invoices", label: "Invoices & payments", icon: "receipt" },
    ],
  },
  {
    title: "AI, Security & Ops",
    items: [
      { href: "/admin#usage", label: "AI tokens & cost", icon: "cpu" },
      { href: "/admin#issues", label: "Issues & safety", icon: "alert" },
      { href: "/admin#audit", label: "Audit logs", icon: "shield" },
      { href: "/admin#health", label: "System config & health", icon: "chart" },
    ],
  },
];

const ROLE_LABEL: Record<string, string> = {
  super_admin: "Super Admin",
  admin: "Admin",
  support_ops: "Support / Ops",
};

export default function AdminPortal() {
  const hash = useHash();
  const [me, setMe] = useState<Me | null>(null);
  const [checked, setChecked] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);

  // Super Admin login form state
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [loginBusy, setLoginBusy] = useState(false);
  const [loginError, setLoginError] = useState("");

  useEffect(() => {
    let active = true;
    api<Me>("/auth/me")
      .then((user) => {
        if (active) setMe(user);
      })
      .catch(() => {
        if (active) setMe(null);
      })
      .finally(() => {
        if (active) setChecked(true);
      });
    return () => {
      active = false;
    };
  }, []);

  async function handleLogin(e: FormEvent) {
    e.preventDefault();
    setLoginError("");
    setLoginBusy(true);
    try {
      await api("/auth/admin/login", {
        method: "POST",
        json: { username: username.trim(), password },
      });
      const user = await api<Me>("/auth/me");
      setMe(user);
      setPassword("");
    } catch (err) {
      setLoginError(err instanceof Error ? err.message : "Unable to sign in. Please try again.");
    } finally {
      setLoginBusy(false);
    }
  }

  async function handleLogout() {
    await api("/auth/logout", { method: "POST" }).catch(() => {});
    setMe(null);
    setUsername("");
    setPassword("");
    setLoginError("");
    setMenuOpen(false);
  }

  if (!checked) {
    return (
      <div className="flex min-h-screen items-center justify-center gap-3 bg-[var(--bg-canvas)] text-sm text-[var(--text-secondary)]">
        <ProlumeMark size={32} />
        <span className="font-medium">Verifying Prolume administrator session…</span>
      </div>
    );
  }

  // Authenticated as a regular doctor/staff user -> block admin access cleanly.
  if (me && me.role !== "platform_admin") {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[var(--bg-canvas)] px-4 py-12">
        <div className="w-full max-w-md rounded-2xl border border-[var(--border-subtle)] bg-white p-7 shadow-sm">
          <div className="flex items-center gap-3">
            <span className="flex size-10 items-center justify-center rounded-xl bg-[var(--brand-accent-soft)] text-[var(--brand-accent)]">
              <Icon name="shield" className="size-5" />
            </span>
            <div>
              <p className="text-xs font-semibold uppercase tracking-wider text-[var(--text-muted)]">Access restricted</p>
              <h1 className="text-lg font-semibold text-[var(--text-primary)]">Administrator role required</h1>
            </div>
          </div>
          <p className="mt-4 text-sm leading-relaxed text-[var(--text-secondary)]">
            You are currently signed in as <strong>{me.email || me.phone}</strong>, which is a practice account. To access the Super Admin portal, sign out and authenticate with administrator credentials.
          </p>
          <div className="mt-6 flex flex-wrap gap-2.5">
            <Link href="/dashboard" className={quietButtonClass}>
              Back to practice dashboard
            </Link>
            <button type="button" onClick={handleLogout} className={buttonClass}>
              Sign out &amp; switch to Admin
            </button>
          </div>
        </div>
      </div>
    );
  }

  // Unauthenticated -> Dedicated Super Admin Username & Password Login Screen at /admin
  if (!me) {
    return (
      <div className="grid min-h-screen bg-[var(--bg-canvas)] lg:grid-cols-12">
        <div className="hidden flex-col justify-between bg-[#0b2d39] p-10 text-white lg:col-span-5 lg:flex">
          <ProlumeLogo subtitle="Platform Administration Console" size={40} dark />

          <div className="max-w-md space-y-4">
            <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[#6dc4b5]">
              Restricted Super Admin Access
            </p>
            <h1 className="text-3xl font-semibold leading-tight tracking-tight">
              Centralized governance for practices, billing, AI cost &amp; security.
            </h1>
            <p className="text-sm leading-relaxed text-[#bdd4db]">
              Dedicated administrator authentication protected by Argon2id password verification, brute-force lockout, HttpOnly sessions, and full audit logging.
            </p>
          </div>

          <div className="flex items-center justify-between border-t border-white/10 pt-5 text-xs text-[#8cb1bc]">
            <span>Prolume · Platform Control</span>
            <Link href="/login" className="font-medium text-white/90 hover:underline">
              Doctor sign-in →
            </Link>
          </div>
        </div>

        <div className="flex flex-col items-center justify-center px-5 py-12 lg:col-span-7">
          <div className="w-full max-w-md">
            <div className="mb-8 lg:hidden">
              <ProlumeLogo subtitle="Platform Administration Console" size={36} />
            </div>

            <div className="rounded-2xl border border-[var(--border-subtle)] bg-white p-7 shadow-[0_2px_10px_rgba(11,45,57,0.05)] sm:p-8">
              <p className="text-xs font-semibold uppercase tracking-[0.14em] text-[var(--brand-primary)]">
                Super Admin Portal
              </p>
              <h2 className="mt-1.5 text-2xl font-semibold tracking-tight text-[var(--text-primary)]">
                Administrator sign in
              </h2>
              <p className="mt-1.5 text-sm text-[var(--text-secondary)]">
                Enter your administrator username and password to access the control plane.
              </p>

              <form onSubmit={handleLogin} className="mt-6 flex flex-col gap-4" noValidate>
                <label className="flex flex-col gap-1.5 text-sm font-medium text-[var(--text-primary)]">
                  Username
                  <input
                    name="username"
                    type="text"
                    required
                    autoComplete="username"
                    autoFocus
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    placeholder="Enter admin username"
                    className={inputClass}
                  />
                </label>

                <label className="flex flex-col gap-1.5 text-sm font-medium text-[var(--text-primary)]">
                  Password
                  <div className="relative">
                    <input
                      name="password"
                      type={showPassword ? "text" : "password"}
                      required
                      autoComplete="current-password"
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder="Enter admin password"
                      className={`${inputClass} !pr-16`}
                    />
                    <button
                      type="button"
                      onClick={() => setShowPassword((prev) => !prev)}
                      aria-label={showPassword ? "Hide password" : "Show password"}
                      className="absolute inset-y-0 right-2 my-auto h-7 rounded-md px-2 text-xs font-semibold text-[var(--brand-primary)] hover:bg-[var(--brand-primary-soft)]"
                    >
                      {showPassword ? "Hide" : "Show"}
                    </button>
                  </div>
                </label>

                {loginError && <Notice>{loginError}</Notice>}

                <button
                  type="submit"
                  disabled={loginBusy || !username.trim() || !password}
                  className={`${buttonClass} mt-1 w-full justify-center py-2.5`}
                >
                  <Icon name="shield" className="size-4" />
                  {loginBusy ? "Authenticating…" : "Sign in to Admin Portal"}
                </button>
              </form>

              <div className="mt-6 border-t border-[var(--border-subtle)] pt-4 text-center text-xs text-[var(--text-muted)]">
                Looking for the doctor workspace?{" "}
                <Link href="/login" className="font-semibold text-[var(--brand-primary)] hover:underline">
                  Doctor sign-in
                </Link>
              </div>
            </div>
          </div>
        </div>
      </div>
    );
  }

  // Authenticated Super Admin / Platform Admin -> Separate Dedicated Admin Shell
  const activeHref = `/admin${hash ? `#${hash}` : ""}`;
  const adminLabel = me.username || me.email || "Administrator";
  const roleLabel = ROLE_LABEL[me.admin_role ?? "super_admin"] ?? "Super Admin";

  const sidebar = (
    <div className="flex h-full flex-col bg-[#0b2d39] text-white">
      <div className="border-b border-white/10 px-5 py-4">
        <ProlumeLogo subtitle={roleLabel} size={36} dark />
      </div>

      <nav aria-label="Admin navigation" className="flex-1 overflow-y-auto px-3 py-4">
        {ADMIN_NAV.map((group, idx) => (
          <div key={idx} className="mt-5 first:mt-0">
            {group.title && (
              <p className="px-3 pb-1.5 text-[11px] font-semibold uppercase tracking-[0.12em] text-[#7fa4b0]">
                {group.title}
              </p>
            )}
            <ul className="flex flex-col gap-0.5">
              {group.items.map((item) => {
                const active = activeHref === item.href;
                return (
                  <li key={item.href}>
                    <a
                      href={item.href}
                      onClick={() => setMenuOpen(false)}
                      aria-current={active ? "page" : undefined}
                      className={`flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm transition duration-150 ${
                        active
                          ? "bg-[#0d6e7a] font-semibold text-white shadow-xs"
                          : "font-medium text-[#c5dce3] hover:bg-white/10 hover:text-white"
                      }`}
                    >
                      <Icon
                        name={item.icon}
                        className={`size-[17px] ${active ? "text-white" : "text-[#8eb2bd]"}`}
                      />
                      <span className="flex-1 truncate">{item.label}</span>
                    </a>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </nav>

      <div className="border-t border-white/10 p-3">
        <div className="rounded-lg border border-white/10 bg-white/5 px-3 py-2.5">
          <p className="truncate text-xs font-semibold text-white" title={adminLabel}>
            {adminLabel}
          </p>
          <p className="mt-0.5 text-[11px] text-[#8fd3c8]">{roleLabel}</p>
        </div>
        <button
          type="button"
          onClick={handleLogout}
          className="mt-2 flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium text-[#d8e7ec] transition duration-150 hover:bg-white/10 hover:text-[#ffb4a2]"
        >
          <Icon name="logout" className="size-[17px]" /> Log out
        </button>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen bg-[var(--bg-canvas)]">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-60 lg:block print:hidden">{sidebar}</aside>
      {menuOpen && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <button
            aria-label="Close admin menu"
            className="absolute inset-0 bg-[#0b2d39]/55 backdrop-blur-[1px]"
            onClick={() => setMenuOpen(false)}
          />
          <div className="absolute inset-y-0 left-0 w-68 max-w-[85%] shadow-xl">{sidebar}</div>
        </div>
      )}

      <div className="lg:pl-60 print:pl-0">
        <header className="sticky top-0 z-20 flex items-center justify-between border-b border-[var(--border-subtle)] bg-white/95 px-4 py-3 backdrop-blur-sm lg:hidden print:hidden">
          <div className="flex items-center gap-2.5">
            <button
              type="button"
              aria-label="Open admin menu"
              onClick={() => setMenuOpen(true)}
              className="rounded-lg p-1.5 text-[var(--text-primary)] hover:bg-[var(--bg-subtle)]"
            >
              <Icon name="menu" className="size-5" />
            </button>
            <ProlumeMark size={28} />
            <span className="text-sm font-semibold text-[var(--text-primary)]">Prolume Admin</span>
          </div>
          <button type="button" onClick={handleLogout} className="text-xs font-semibold text-[var(--status-error)]">
            Log out
          </button>
        </header>

        <main className="mx-auto flex max-w-6xl flex-col gap-6 px-4 py-7 sm:px-8 sm:py-9">
          <AdminScreen />
        </main>
      </div>
    </div>
  );
}
