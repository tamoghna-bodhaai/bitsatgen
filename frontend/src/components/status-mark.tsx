import { Check, CircleSlash, Pause, TriangleAlert, X } from "lucide-react";
import { STATUS_LABEL } from "@/lib/constants";
import type { JobStatus } from "@/lib/types";
import { cn } from "@/lib/utils";

/** A run's status as a pill: highlighter while live, green when finished, red when it went wrong. */
export function StatusMark({ status, className }: { status: JobStatus; className?: string }) {
  const label = STATUS_LABEL[status];
  const base = "inline-flex h-6 w-fit items-center gap-1 rounded-md px-2 text-[13px] font-medium whitespace-nowrap";
  if (status === "running")
    return (
      <span className={cn(base, "bg-highlight/35 text-highlight-foreground", className)}>
        <span aria-hidden className="size-1.5 rounded-full bg-amber-500" />
        {label}
      </span>
    );
  const Icon = { paused: Pause, done: Check, error: X, cancelled: CircleSlash, interrupted: TriangleAlert }[status];
  return (
    <span
      className={cn(
        base,
        status === "done" && "text-success",
        status === "paused" && "bg-muted text-foreground",
        (status === "error" || status === "cancelled" || status === "interrupted") && "bg-destructive/10 text-destructive",
        className,
      )}
    >
      <Icon aria-hidden className="size-3.5" strokeWidth={2} />
      {label}
    </span>
  );
}
