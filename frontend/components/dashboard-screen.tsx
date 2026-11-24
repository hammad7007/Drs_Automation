"use client";

import Link from "next/link";

import type { Topic } from "@/lib/api";

import { Card, Notice, today, useLoad } from "./ui";

export default function DashboardScreen() {
  const { data: topics, error } = useLoad<Topic[]>("/topics?limit=200");
  if (!topics) return <Notice>{error}</Notice>;

  const waiting = topics.filter((t) => t.status === "suggested").length;
  const planned = topics.filter((t) => t.status === "accepted");
  const upcoming = planned.filter((t) => t.scheduled_for && t.scheduled_for >= today());
  const next = upcoming[0]; // the API returns scheduled topics in date order

  const tiles = [
    { label: "Suggestions waiting for you", value: waiting, href: "/topics" },
    { label: "Planned topics", value: planned.length, href: "/topics" },
    { label: "Scheduled ahead", value: upcoming.length, href: "/calendar" },
  ];

  return (
    <>
      <h1 className="text-2xl font-bold text-slate-900">Overview</h1>
      <div className="grid gap-4 sm:grid-cols-3">
        {tiles.map((tile) => (
          <Link
            key={tile.label}
            href={tile.href}
            className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm hover:border-teal-600"
          >
            <p className="text-3xl font-bold text-teal-800">{tile.value}</p>
            <p className="text-sm text-slate-600">{tile.label}</p>
          </Link>
        ))}
      </div>
      <Card title="Next up">
        {next ? (
          <p className="text-slate-700">
            <strong>{next.title}</strong> —{" "}
            {new Date(`${next.scheduled_for}T00:00:00`).toLocaleDateString(undefined, { dateStyle: "full" })}
          </p>
        ) : (
          <p className="text-slate-600">
            Nothing scheduled yet. <Link href="/calendar" className="font-medium text-teal-800 underline">Plan your month</Link>{" "}
            or <Link href="/topics" className="font-medium text-teal-800 underline">add a topic</Link>.
          </p>
        )}
      </Card>
    </>
  );
}
