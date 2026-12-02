"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

import { cx } from "@/components/ui";
import { data, fmtLongDate } from "@/lib/data";

const NAV = [
  { href: "/", label: "Overview", icon: "M3 12l9-8 9 8M5 10v10h14V10" },
  { href: "/schedule", label: "Schedule", icon: "M4 6h10M4 12h16M4 18h7" },
  { href: "/drawings", label: "Shop drawings", icon: "M4 4h16v16H4zM4 10h16M10 4v16" },
  { href: "/submittals", label: "Submittals", icon: "M7 3h7l5 5v13H7zM14 3v5h5" },
  { href: "/procurement", label: "Procurement", icon: "M3 7l9-4 9 4-9 4-9-4zM3 7v10l9 4 9-4V7" },
  { href: "/issues", label: "Issues", icon: "M12 3l9 16H3zM12 10v4M12 17v.5" },
  {
    href: "/assistant",
    label: "Ask Coordo",
    icon: "M12 3l1.9 5.6 5.6 1.9-5.6 1.9L12 18l-1.9-5.6-5.6-1.9 5.6-1.9z",
  },
];

function Icon({ path }: { path: string }) {
  return (
    <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth={1.8}>
      <path d={path} strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function Shell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const openIssues = data.conflicts.length;

  return (
    <div className="flex min-h-screen">
      <aside className="sticky top-0 hidden h-screen w-60 shrink-0 flex-col bg-slate-950 text-slate-300 md:flex">
        <div className="flex items-center gap-2.5 px-5 py-5">
          <div className="grid h-8 w-8 place-items-center rounded-lg bg-gradient-to-br from-indigo-500 to-sky-400 text-sm font-bold text-white">
            C
          </div>
          <div>
            <div className="text-sm font-semibold text-white">Coordo</div>
            <div className="text-[11px] text-slate-400">Construction assurance</div>
          </div>
        </div>

        <div className="mx-3 mb-4 rounded-lg bg-white/5 px-3 py-2.5">
          <div className="text-[11px] tracking-wide text-slate-400 uppercase">Project</div>
          <div className="truncate text-sm font-medium text-white">{data.project.name}</div>
          <div className="text-[11px] text-slate-400">{data.project.note}</div>
        </div>

        <nav className="flex flex-col gap-0.5 px-3">
          {NAV.map((item) => {
            const active = item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                className={cx(
                  "flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition",
                  active ? "bg-white/10 text-white" : "hover:bg-white/5 hover:text-white",
                )}
              >
                <Icon path={item.icon} />
                <span className="flex-1">{item.label}</span>
                {item.href === "/issues" && (
                  <span className="rounded-full bg-rose-500/20 px-2 text-xs text-rose-300">
                    {openIssues}
                  </span>
                )}
              </Link>
            );
          })}
        </nav>

        <div className="mt-auto px-5 py-4 text-[11px] leading-relaxed text-slate-500">
          Findings come from deterministic rules. Every one cites its source records and drawings.
          The AI explains them and never computes dates or values.
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex items-center justify-between gap-4 border-b border-slate-200 bg-white/80 px-6 py-3 backdrop-blur">
          <nav className="flex gap-1 overflow-x-auto md:hidden">
            {NAV.map((item) => (
              <Link key={item.href} href={item.href} className="rounded px-2 py-1 text-sm whitespace-nowrap text-slate-600">
                {item.label}
              </Link>
            ))}
          </nav>
          <div className="hidden text-sm text-slate-500 md:block">
            {fmtLongDate(data.project.start)} – {fmtLongDate(data.project.finish)}
          </div>
          <div className="flex items-center gap-2 rounded-full bg-indigo-50 px-3 py-1 text-xs font-medium text-indigo-700">
            <span className="h-1.5 w-1.5 rounded-full bg-indigo-500" />
            Data date {fmtLongDate(data.project.data_date)}
          </div>
        </header>
        <main className="min-w-0 flex-1">{children}</main>
      </div>
    </div>
  );
}
