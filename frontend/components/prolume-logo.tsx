"use client";

import { useId } from "react";

export function ProlumeMark({ size = 36, className = "" }: { size?: number; className?: string }) {
  const uid = useId().replace(/:/g, "");
  const bgId = `prolume-bg-${uid}`;
  const starId = `prolume-star-${uid}`;

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 40 40"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={`shrink-0 ${className}`}
      aria-hidden="true"
    >
      <defs>
        <linearGradient id={bgId} x1="4" y1="2" x2="36" y2="38" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#118695" />
          <stop offset="100%" stopColor="#094D57" />
        </linearGradient>
        <linearGradient id={starId} x1="16" y1="13" x2="25" y2="23" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#A7F3D0" />
          <stop offset="100%" stopColor="#5EEAD4" />
        </linearGradient>
      </defs>
      <rect x="1" y="1" width="38" height="38" rx="10" fill={`url(#${bgId})`} />
      <rect x="1.5" y="1.5" width="37" height="37" rx="9.5" stroke="#FFFFFF" strokeOpacity="0.18" />
      <path
        d="M12.5 29.8V11.8h8.1c4.45 0 7.65 2.75 7.65 6.55 0 3.8-3.2 6.55-7.65 6.55H16"
        stroke="#FFFFFF"
        strokeWidth="3.2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <path
        d="M20.3 14.75l1.05 2.55 2.55 1.05-2.55 1.05-1.05 2.55-1.05-2.55-2.55-1.05 2.55-1.05 1.05-2.55z"
        fill={`url(#${starId})`}
      />
      <circle cx="29.6" cy="10.8" r="2.1" fill="#F28D67" />
    </svg>
  );
}

export function ProlumeLogo({
  subtitle = "Medical Content Studio",
  size = 36,
  dark = false,
}: {
  subtitle?: string;
  size?: number;
  dark?: boolean;
}) {
  return (
    <div className="flex items-center gap-3">
      <ProlumeMark size={size} className="shadow-[0_2px_6px_rgba(9,77,87,0.28)] rounded-[10px]" />
      <div className="min-w-0">
        <p
          className={`text-[15.5px] font-semibold leading-tight tracking-[-0.02em] ${
            dark ? "text-white" : "text-[var(--text-primary)]"
          }`}
        >
          Prolume
        </p>
        {subtitle && (
          <p
            className={`truncate text-[11px] font-medium ${
              dark ? "text-[#8fd3c8]" : "text-[var(--text-muted)]"
            }`}
          >
            {subtitle}
          </p>
        )}
      </div>
    </div>
  );
}
