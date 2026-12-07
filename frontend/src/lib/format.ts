export const money = (x: number | undefined, digits = 3) => `$${(x ?? 0).toFixed(digits)}`;

export const dur = (s: number) =>
  s < 60 ? `${Math.max(0, Math.round(s))}s` : `${Math.floor(s / 60)}m ${String(Math.round(s % 60)).padStart(2, "0")}s`;

const dateFmt = new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
export const when = (d: string | number) => dateFmt.format(typeof d === "number" ? new Date(d * 1000) : new Date(d));

/** Question numbers mentioned in a log line: "Q12-15, Q18: drafting" -> [12, 13, 14, 15, 18]. */
export function questionRefs(message: string | undefined): number[] {
  if (!message) return [];
  const out: number[] = [];
  for (const m of message.matchAll(/\bQ(\d+)(?:-(\d+))?/g)) {
    const a = Number(m[1]);
    const b = m[2] ? Number(m[2]) : a;
    for (let n = a; n <= b && n - a < 200; n++) out.push(n);
  }
  return out;
}
