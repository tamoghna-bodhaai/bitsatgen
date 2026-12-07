import { money } from "@/lib/format";
import { cn } from "@/lib/utils";

/**
 * Spend drawn as an engineer's ruler: a tick every cent, a labelled tick every 5 cents, the budget cap at the end.
 */
export function CostRuler({ cost, cap, className }: { cost: number; cap: number; className?: string }) {
  const cents = Math.round(cap * 100);
  const pct = Math.min(100, (cost / cap) * 100);
  const near = pct > 85;
  return (
    <div className={cn("grid gap-1.5", className)}>
      <div className="flex items-baseline justify-between gap-3">
        <span className="text-sm text-muted-foreground">Spent</span>
        <span className="text-sm tabular-nums">
          <span className={cn("text-base font-medium", near && "text-destructive")}>{money(cost, 4)}</span>
          <span className="text-muted-foreground"> of {money(cap, 2)} cap</span>
        </span>
      </div>
      <div
        role="meter"
        aria-label="Spend against budget cap"
        aria-valuemin={0}
        aria-valuemax={cap}
        aria-valuenow={Number(cost.toFixed(4))}
        aria-valuetext={`${money(cost, 4)} of ${money(cap, 2)}`}
        className="relative h-7"
      >
        {/* filled length */}
        <div className="absolute inset-x-0 top-0 h-1.5 rounded-[1px] bg-muted" />
        <div
          className={cn("absolute top-0 left-0 h-1.5 rounded-[1px] transition-[width] duration-300", near ? "bg-destructive" : "bg-primary")}
          style={{ width: `${pct}%` }}
        />
        {/* ticks */}
        {Array.from({ length: cents + 1 }, (_, c) => {
          const major = c % 5 === 0;
          return (
            <span
              key={c}
              aria-hidden
              className={cn("absolute top-1.5 w-px", major ? "h-2.5 bg-foreground/70" : "h-1.5 bg-foreground/30")}
              style={{ left: `${(c / cents) * 100}%` }}
            />
          );
        })}
        {Array.from({ length: Math.floor(cents / 5) + 1 }, (_, k) => k * 5)
          .filter((c) => c > 0 && cents - c >= 4)
          .map((c) => (
            <span
              key={c}
              aria-hidden
              className="absolute top-4 hidden -translate-x-1/2 text-[10px] text-muted-foreground tabular-nums sm:block"
              style={{ left: `${(c / cents) * 100}%` }}
            >
              {(c / 100).toFixed(2).replace(/^0/, "")}
            </span>
          ))}
        <span aria-hidden className="absolute top-4 right-0 text-[10px] font-medium tabular-nums">cap</span>
      </div>
    </div>
  );
}
