import type { Counters } from "@/lib/types";

/** What each agent has done so far, as a notebook tally with dotted leaders. */
export function PipelineCounters({ c, render }: { c: Counters | null; render: { done: number; total: number; file: string } }) {
  const rows: [string, React.ReactNode][] = [
    ["Reasoning items built by code", c?.figures ?? 0],
    ["Drafted by the writers", <>{c?.written ?? 0} <span className="text-muted-foreground">in {c?.writer_calls ?? 0} calls</span></>],
    ["Rejected by the critic", c?.critic_rejections ?? 0],
    ["Confirmed by the blind solver", <>{c?.verifier_passes ?? 0} <span className="text-muted-foreground">of {c?.verify_calls ?? 0}</span></>],
    ["Rewritten", c?.regenerations ?? 0],
    ["Disputes settled by the arbiter", c?.arbitrations ?? 0],
    ["Flagged for review", c?.flagged ?? 0],
    ["Files rendered", <>{render.done} <span className="text-muted-foreground">of {render.total}</span></>],
  ];
  return (
    <dl className="grid gap-y-2.5 text-sm">
      {rows.map(([label, value]) => (
        <div key={label} className="flex items-baseline gap-2">
          <dt className="text-muted-foreground">{label}</dt>
          <span aria-hidden className="mb-1 flex-1 border-b border-dotted border-foreground/20" />
          <dd className="font-medium tabular-nums">{value}</dd>
        </div>
      ))}
    </dl>
  );
}
