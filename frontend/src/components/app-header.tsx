"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn } from "@/lib/utils";
import { useJobs } from "@/hooks/use-jobs";

const NAV = [
  { href: "/", label: "New paper", match: (p: string) => p === "/" },
  { href: "/runs", label: "Runs", match: (p: string) => p.startsWith("/runs") },
  { href: "/papers", label: "Papers", match: (p: string) => p.startsWith("/papers") },
  { href: "/brands", label: "Brands", match: (p: string) => p.startsWith("/brands") },
];

/** Four ledger squares, three filled: the app's mark. */
function Mark() {
  return (
    <svg aria-hidden viewBox="0 0 20 20" className="size-5 shrink-0">
      <rect x="1" y="1" width="8" height="8" rx="2" className="fill-primary" />
      <rect x="11" y="1" width="8" height="8" rx="2" className="fill-primary" />
      <rect x="1" y="11" width="8" height="8" rx="2" className="fill-primary" />
      <rect x="11.75" y="11.75" width="6.5" height="6.5" rx="1.5" className="fill-none stroke-primary/45" strokeWidth="1.5" />
    </svg>
  );
}

export function AppHeader() {
  const pathname = usePathname();
  const { jobs } = useJobs();
  const running = jobs?.filter((j) => j.status === "running" || j.status === "paused") ?? [];

  return (
    <header className="sticky top-0 z-30 border-b bg-card/90 backdrop-blur-md supports-[backdrop-filter]:bg-card/80">
      <div className="mx-auto flex h-16 w-full max-w-[84rem] items-center gap-4 px-4 sm:gap-8 md:px-6 lg:px-8">
        <Link
          href="/"
          className="flex items-center gap-2.5 rounded-md text-[15px] focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:outline-none"
        >
          <Mark />
          <span className="font-semibold">BITSAT</span>
          <span className="-ml-1 hidden text-muted-foreground sm:inline">Paper Generator</span>
        </Link>

        <nav aria-label="Main" className="flex items-center gap-1">
          {NAV.map((n) => {
            const on = n.match(pathname);
            return (
              <Link
                key={n.href}
                href={n.href}
                aria-current={on ? "page" : undefined}
                className={cn(
                  "inline-flex h-8 items-center rounded-md px-3 text-sm transition-colors focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
                  on ? "bg-accent font-medium text-accent-foreground" : "text-muted-foreground hover:bg-muted hover:text-foreground",
                )}
              >
                {n.label}
              </Link>
            );
          })}
        </nav>

        {running.length > 0 && (
          <Link
            href={running.length === 1 ? `/runs/${running[0].id}` : "/runs"}
            className="ml-auto inline-flex h-8 items-center gap-2 rounded-md bg-highlight/30 px-3 text-sm font-medium text-highlight-foreground ring-1 ring-highlight ring-inset transition-colors hover:bg-highlight/60 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
          >
            <span aria-hidden className="relative flex size-2">
              <span className="absolute inline-flex size-full rounded-full bg-amber-500 opacity-60 motion-safe:animate-ping" />
              <span className="relative inline-flex size-2 rounded-full bg-amber-500" />
            </span>
            <span className="tabular-nums">{running.length} running</span>
          </Link>
        )}
      </div>
    </header>
  );
}
