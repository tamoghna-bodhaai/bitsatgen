"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn } from "@/lib/utils";
import { useJobs } from "@/hooks/use-jobs";

const NAV = [
  { href: "/", label: "New paper", match: (p: string) => p === "/" },
  { href: "/runs", label: "Runs", match: (p: string) => p.startsWith("/runs") },
  { href: "/papers", label: "Papers", match: (p: string) => p.startsWith("/papers") },
];

export function AppHeader() {
  const pathname = usePathname();
  const { jobs } = useJobs();
  const running = jobs?.filter((j) => j.status === "running" || j.status === "paused") ?? [];

  return (
    <header className="sticky top-0 z-30 border-b bg-background/95 backdrop-blur supports-[backdrop-filter]:bg-background/85">
      <div className="mx-auto flex h-16 w-full max-w-[84rem] items-center gap-6 px-4 md:px-6 lg:px-8">
        <Link
          href="/"
          className="flex items-baseline gap-2 rounded-sm font-serif text-lg font-medium tracking-tight focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
        >
          <span aria-hidden className="text-muted-foreground italic">∫</span>
          <span>
            BITSAT <span className="hidden sm:inline">Paper Generator</span>
          </span>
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
                  "relative inline-flex h-10 items-center rounded-sm px-3 text-sm transition-colors focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
                  on ? "font-medium text-foreground" : "text-muted-foreground hover:text-foreground",
                )}
              >
                {n.label}
                {on && <span aria-hidden className="absolute inset-x-3 -bottom-[13px] h-0.5 bg-foreground" />}
              </Link>
            );
          })}
        </nav>

        {running.length > 0 && (
          <Link
            href={running.length === 1 ? `/runs/${running[0].id}` : "/runs"}
            className="ml-auto inline-flex h-10 items-center gap-2 rounded-sm px-3 text-sm font-medium focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
          >
            <span className="highlighter px-1.5 tabular-nums">
              {running.length} running
            </span>
          </Link>
        )}
      </div>
    </header>
  );
}
