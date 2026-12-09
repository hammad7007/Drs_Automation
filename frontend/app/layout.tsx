import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: {
    default: "Prolume — Medical Content Studio",
    template: "%s · Prolume",
  },
  description: "Evidence-backed, single-image patient education posts for doctors: researched, designed, and approved by you.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className="h-full antialiased">
      <body className="min-h-full font-sans text-[var(--text-primary)] selection:bg-[#0d6e7a]/15 selection:text-[#0d6e7a]">
        {children}
      </body>
    </html>
  );
}
