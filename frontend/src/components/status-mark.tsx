import { Check, CircleSlash, Pause, TriangleAlert, X } from "lucide-react";
import { STATUS_LABEL } from "@/lib/constants";
import type { JobStatus } from "@/lib/types";
import { cn } from "@/lib/utils";

/** A run's status as a pen mark: highlighter while live, a tick when finished, red pen when it went wrong. */
export function StatusMark({ status, className }: { status: JobStatus; className?: string }) {
  const label = STATUS_LABEL[status];
  if (status === "running")
    return <span className={cn("highlighter px-1.5 text-sm font-medium", className)}>{label}</span>;
  const Icon = { paused: Pause, done: Check, error: X, cancelled: CircleSlash, interrupted: TriangleAlert }[status];
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 text-sm font-medium",
        status === "done" && "text-success",
        status === "paused" && "text-foreground",
        (status === "error" || status === "cancelled" || status === "interrupted") && "text-destructive",
        className,
      )}
    >
      <Icon aria-hidden className="size-3.5" strokeWidth={2.5} />
      {label}
    </span>
  );
}
