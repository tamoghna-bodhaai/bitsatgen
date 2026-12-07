import { useCallback, useEffect, useMemo, useRef, useState } from "react";

type Level = "reference" | "harder" | "hardest";

interface Config {
  api_key_configured: boolean;
  writer_model: string;
  writer_fallback_model: string;
  verifier_model: string;
  budget_hard_cap: number;
}

interface Counters {
  accepted: number;
  total: number;
  figures: number;
  written: number;
  writer_calls: number;
  critic_rejections: number;
  verify_calls: number;
  verifier_passes: number;
  verifier_rejections: number;
  arbitrations: number;
  regenerations: number;
  flagged: number;
}

interface Ev extends Partial<Counters> {
  type: string;
  ts?: number;
  cost?: number;
  agent?: string;
  level?: string;
  message?: string;
  stage?: string;
  section?: string;
  done?: number;
  file?: string;
  paper_id?: string;
}

interface JobSummary {
  id: string;
  status: "running" | "paused" | "done" | "error" | "cancelled" | "interrupted";
  source: "web" | "cli";
  level: Level;
  title: string | null;
  started_at: number;
  finished_at: number | null;
  paper_id: string | null;
  error: string | null;
  stage: string | null;
  accepted: number;
  total: number;
  cost: number;
  paused_at?: number | null;
  paused_total?: number;
  active_s?: number;
}

const STATUS_LABEL: Record<JobSummary["status"], string> = {
  running: "running",
  paused: "paused",
  done: "finished",
  error: "failed",
  cancelled: "stopped",
  interrupted: "interrupted (server restarted)",
};
const ACTIVE = ["running", "paused"];
const TERMINAL_EVENTS = ["done", "error", "cancelled"];

interface Stats {
  answer_distribution?: Record<string, number>;
  verified?: number;
  unverified_numbers?: number[];
  generator_items?: number;
  regenerations?: number;
  arbitrations?: number;
  llm?: { total_usd: number; calls: number };
}

interface PaperMeta {
  id: string;
  title: string;
  level: Level;
  created_at: string;
  cost_usd: number;
  stats: Stats;
}

const LEVELS: { id: Level; label: string; note: string }[] = [
  { id: "reference", label: "Reference", note: "Same difficulty mix as the 2025–26 BITSAT papers" },
  { id: "harder", label: "Harder", note: "More medium/hard items, more multi-concept questions" },
  { id: "hardest", label: "Hardest", note: "JEE Main upper band, close distractors" },
];

const SECTIONS = [
  { id: "physics", label: "Physics", range: "1–30 + 4 bonus" },
  { id: "chemistry", label: "Chemistry", range: "31–60 + 4 bonus" },
  { id: "english", label: "English", range: "61–70" },
  { id: "reasoning", label: "Logical Reasoning", range: "71–90" },
  { id: "mathematics", label: "Mathematics", range: "91–130 + 4 bonus" },
];

const STAGES: { id: string; label: string }[] = [
  { id: "planning", label: "Plan" },
  { id: "figures", label: "Figures" },
  { id: "writing", label: "Write & verify" },
  { id: "assembling", label: "Assemble" },
  { id: "rendering", label: "Render" },
  { id: "done", label: "Done" },
];

const VARIANTS = [
  { id: "question_paper", label: "Question paper" },
  { id: "answer_key", label: "Answer key" },
  { id: "solutions", label: "With solutions" },
];

const money = (x: number | undefined) => `$${(x ?? 0).toFixed(4)}`;
const dur = (s: number) => (s < 60 ? `${Math.round(s)}s` : `${Math.floor(s / 60)}m ${Math.round(s % 60)}s`);

export default function App() {
  const [cfg, setCfg] = useState<Config | null>(null);
  const [level, setLevel] = useState<Level>("reference");
  const [title, setTitle] = useState("");
  const [seed, setSeed] = useState("");
  const [headers, setHeaders] = useState(false);
  const [jobs, setJobs] = useState<JobSummary[]>([]);
  const [jobId, setJobId] = useState<string | null>(null);
  const [events, setEvents] = useState<Ev[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [paper, setPaper] = useState<PaperMeta | null>(null);
  const [history, setHistory] = useState<PaperMeta[]>([]);
  const [preview, setPreview] = useState("question_paper");
  const [now, setNow] = useState(Date.now() / 1000);
  const detached = useRef(false); // user opened a history paper: don't auto-attach until a new job appears
  const seenJobs = useRef<Set<string>>(new Set());
  const logRef = useRef<HTMLDivElement>(null);
  const stickToBottom = useRef(true); // follow new log lines unless the user scrolled up
  const [logFilter, setLogFilter] = useState("all");
  const [following, setFollowing] = useState(true);

  const loadHistory = useCallback(() => {
    fetch("/api/papers").then((r) => r.json()).then(setHistory).catch(() => {});
  }, []);

  const openPaper = useCallback((id: string) => {
    fetch(`/api/papers/${id}`).then((r) => r.json()).then(setPaper);
  }, []);

  useEffect(() => {
    fetch("/api/config").then((r) => r.json()).then(setCfg).catch(() => setError("Backend not reachable on :8000"));
    loadHistory();
  }, [loadHistory]);

  // Poll the job list so generations started from the CLI (or another tab) show up here too.
  const pollJobs = useCallback(
    () =>
      fetch("/api/jobs")
        .then((r) => r.json())
        .then((list: JobSummary[]) => {
          setJobs(list);
          const fresh = list.find((j) => j.status === "running" && !seenJobs.current.has(j.id));
          list.forEach((j) => seenJobs.current.add(j.id));
          setJobId((cur) => {
            if (fresh) {
              detached.current = false;
              return fresh.id; // a new job started somewhere: follow it
            }
            if (cur || detached.current) return cur;
            return list.find((j) => ACTIVE.includes(j.status))?.id ?? cur;
          });
        })
        .catch(() => {}),
    [],
  );

  useEffect(() => {
    pollJobs();
    const t = setInterval(pollJobs, 3000);
    return () => clearInterval(t);
  }, [pollJobs]);

  async function control(id: string, action: "pause" | "resume" | "stop" | "delete") {
    if (action === "stop" && !window.confirm("Stop this generation? Money spent so far is not recovered and no paper is produced.")) return;
    const r = await fetch(action === "delete" ? `/api/jobs/${id}` : `/api/jobs/${id}/${action}`, {
      method: action === "delete" ? "DELETE" : "POST",
    });
    if (!r.ok) {
      const j = await r.json().catch(() => ({ detail: r.statusText }));
      setError(j.detail ?? `${action} failed`);
    }
    if (action === "delete" && id === jobId) {
      setJobId(null);
      setEvents([]);
    }
    pollJobs();
  }

  // Stream the selected job's events (the server replays everything since the job started).
  useEffect(() => {
    if (!jobId) return;
    setEvents([]);
    setError(null);
    const es = new EventSource(`/api/jobs/${jobId}/events`);
    es.onmessage = (m) => {
      const ev: Ev = JSON.parse(m.data);
      setEvents((prev) => [...prev, ev]);
      if (ev.type === "done" && ev.paper_id) {
        openPaper(ev.paper_id);
        loadHistory();
        es.close();
      }
      if (ev.type === "error") {
        setError(ev.message ?? "generation failed");
        es.close();
      }
      if (ev.type === "cancelled") {
        es.close();
        pollJobs();
      }
    };
    es.onerror = () => es.close();
    return () => es.close();
  }, [jobId, loadHistory, openPaper, pollJobs]);

  const job = jobs.find((j) => j.id === jobId) ?? null;
  const running =
    !!jobId && !events.some((e) => TERMINAL_EVENTS.includes(e.type)) && (!job || ACTIVE.includes(job.status));
  const status: JobSummary["status"] | null = job?.status ?? null;

  useEffect(() => {
    if (!running) return;
    const t = setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => clearInterval(t);
  }, [running]);

  useEffect(() => {
    if (stickToBottom.current) logRef.current?.scrollTo({ top: logRef.current.scrollHeight });
  }, [events, logFilter]);

  const d = useMemo(() => {
    const progress: Record<string, { done: number; total: number }> = {};
    const stageStart: Record<string, number> = {};
    let stage = "";
    let cost = 0;
    let counters: Counters | null = null;
    let render = { done: 0, total: 6, file: "" };
    let start = 0;
    let end = 0;
    let pausedTotal = 0;
    let pausedAt = 0;
    for (const e of events) {
      if (e.ts && !start) start = e.ts;
      if (e.ts) end = e.ts;
      if (e.cost !== undefined) cost = e.cost;
      if (e.type === "progress" && e.section) progress[e.section] = { done: e.done ?? 0, total: (e as any).total ?? 0 };
      if (e.type === "stage" && e.stage) {
        stage = e.stage;
        if (e.ts) stageStart[e.stage] = e.ts;
      }
      if (e.type === "paused" && e.ts) pausedAt = e.ts;
      if ((e.type === "resumed" || TERMINAL_EVENTS.includes(e.type)) && e.ts && pausedAt) {
        pausedTotal += e.ts - pausedAt;
        pausedAt = 0;
      }
      if (e.type === "counters") counters = e as unknown as Counters;
      if (e.type === "render") render = { done: e.done ?? 0, total: (e as any).total ?? 6, file: e.file ?? "" };
      if (e.type === "done") {
        stage = "done";
        if (e.ts) stageStart.done = e.ts;
      }
    }
    return { progress, stage, cost, counters, render, start, end, stageStart, pausedTotal, pausedAt };
  }, [events]);

  async function generate() {
    setError(null);
    setPaper(null);
    const body = { level, title: title.trim() || null, show_section_headers: headers, seed: seed.trim() ? Number(seed) : null };
    const r = await fetch("/api/papers", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    if (!r.ok) {
      const j = await r.json().catch(() => ({ detail: r.statusText }));
      setError(j.detail ?? "request failed");
      return;
    }
    const { job_id } = await r.json();
    seenJobs.current.add(job_id);
    detached.current = false;
    setJobId(job_id);
  }

  function selectPaper(id: string) {
    detached.current = true;
    setJobId(null);
    setEvents([]);
    openPaper(id);
  }

  function selectJob(j: JobSummary) {
    detached.current = false;
    setPaper(null);
    setJobId(j.id);
    if (j.paper_id) openPaper(j.paper_id);
  }

  const cap = cfg?.budget_hard_cap ?? 0.38;
  const stats = paper?.stats;
  const c = d.counters;
  const tNow = running ? now : d.end;
  const pausedFor = d.pausedTotal + (d.pausedAt ? tNow - d.pausedAt : 0);
  const elapsed = d.start ? tNow - d.start - pausedFor : 0;
  const stageIdx = STAGES.findIndex((s) => s.id === d.stage);
  const overall =
    d.stage === "done" ? 100
    : d.stage === "rendering" ? 90 + (d.render.done / d.render.total) * 10
    : d.stage === "assembling" ? 89
    : c ? 3 + (c.accepted / c.total) * 85
    : d.stage ? 2 : 0;
  const runningJobs = jobs.filter((j) => j.status === "running");

  return (
    <div className="app">
      <header className="top">
        <div>
          <h1>BITSAT Paper Generator</h1>
          <p>142 questions (130 + 12 bonus) in the 2025–26 BITSAT pattern · two-column PDF &amp; DOCX</p>
        </div>
        {cfg && (
          <div className="models">
            <span>Writer <b>{cfg.writer_model}</b></span>
            <span>Verifier <b>{cfg.verifier_model}</b></span>
            <span>Cap <b>${cap.toFixed(2)}</b></span>
          </div>
        )}
      </header>

      <main className="grid">
        <aside className="panel form">
          <h2>New paper</h2>
          <label className="lbl">Difficulty</label>
          <div className="levels">
            {LEVELS.map((l) => (
              <button key={l.id} className={`level ${level === l.id ? "on" : ""}`} onClick={() => setLevel(l.id)}>
                <span className="lname">{l.label}</span>
                <span className="lnote">{l.note}</span>
              </button>
            ))}
          </div>
          <label className="lbl" htmlFor="title">Paper title</label>
          <input id="title" placeholder="BITSAT Practice Paper – Set 1" value={title} onChange={(e) => setTitle(e.target.value)} />
          <label className="lbl" htmlFor="seed">Seed <span className="muted">(optional, for reproducible plans)</span></label>
          <input id="seed" inputMode="numeric" placeholder="random" value={seed} onChange={(e) => setSeed(e.target.value.replace(/\D/g, ""))} />
          <label className="check">
            <input type="checkbox" checked={headers} onChange={(e) => setHeaders(e.target.checked)} />
            Print section headings (reference papers have none)
          </label>
          <button className="primary" onClick={generate} disabled={!cfg?.api_key_configured || runningJobs.length >= 3}>
            Generate paper
          </button>
          {cfg && !cfg.api_key_configured && <p className="warn">Set OPENROUTER_API_KEY in .env and restart the server.</p>}
          {error && <p className="err">{error}</p>}

          {jobs.length > 0 && (
            <>
              <h2 className="hist-h">Jobs</h2>
              <ul className="history">
                {jobs.map((j) => (
                  <li key={j.id} className="jobrow">
                    {!ACTIVE.includes(j.status) && (
                      <button className="x" title="Remove from list" aria-label="Remove job" onClick={() => control(j.id, "delete")}>×</button>
                    )}
                    <button onClick={() => selectJob(j)} className={jobId === j.id ? "on" : ""}>
                      <span className="ht">
                        <span className={`dot ${j.status}`} />
                        {j.title || `Paper ${j.id.slice(0, 6)}`}
                        <span className="tag">{j.source}</span>
                      </span>
                      <span className="hm">
                        <span className={`st ${j.status}`}>{STATUS_LABEL[j.status] ?? j.status}</span>
                        {j.status !== "done" && ` · ${j.stage ?? "starting"} · ${j.accepted}/${j.total}`} · {j.level} · {money(j.cost)}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            </>
          )}

          <h2 className="hist-h">Papers</h2>
          <ul className="history">
            {history.length === 0 && <li className="muted">No papers yet</li>}
            {history.map((h) => (
              <li key={h.id}>
                <button onClick={() => selectPaper(h.id)} className={paper?.id === h.id ? "on" : ""}>
                  <span className="ht">{h.title}</span>
                  <span className="hm">{h.level} · {money(h.cost_usd)} · {new Date(h.created_at).toLocaleString()}</span>
                </button>
              </li>
            ))}
          </ul>
        </aside>

        <section className="main">
          {jobId && (
            <div className="panel">
              <div className="row-between">
                <div>
                  <h2>
                    {job?.title || `Paper ${jobId.slice(0, 6)}`}{" "}
                    <span className="tag">{job?.source === "cli" ? "started from CLI" : "started in app"}</span>
                  </h2>
                  <p className="muted small">
                    {job?.level ?? ""} · elapsed <span className="mono">{dur(elapsed)}</span>
                    {pausedFor >= 1 && <> · paused <span className="mono">{dur(pausedFor)}</span></>}
                    {status && <> · <span className={`st ${status}`}>{STATUS_LABEL[status]}</span></>}
                    {status === "interrupted" && " – the server stopped mid-run, so this paper cannot be resumed"}
                  </p>
                  {status && ACTIVE.includes(status) && (
                    <div className="controls">
                      {status === "running" ? (
                        <button className="chip" onClick={() => control(jobId, "pause")}>❚❚ Pause</button>
                      ) : (
                        <button className="chip on" onClick={() => control(jobId, "resume")}>▶ Resume</button>
                      )}
                      <button className="chip danger" onClick={() => control(jobId, "stop")}>■ Stop</button>
                    </div>
                  )}
                </div>
                <div className="cost">
                  <span className="mono">{money(d.cost)}</span>
                  <div className="meter"><div style={{ width: `${Math.min(100, (d.cost / cap) * 100)}%` }} /></div>
                  <span className="muted">of ${cap.toFixed(2)}</span>
                </div>
              </div>

              <div className="overall">
                <div className="bar big"><div style={{ width: `${overall}%` }} /></div>
                <span className="mono small">{Math.round(overall)}%</span>
              </div>

              <ol className="stepper">
                {STAGES.map((s, i) => {
                  const state = i < stageIdx || d.stage === "done" ? "past" : i === stageIdx ? "now" : "";
                  const t0 = d.stageStart[s.id];
                  const next = STAGES.slice(i + 1).map((x) => d.stageStart[x.id]).find(Boolean);
                  const took = t0 ? (next ?? (running ? now : d.end)) - t0 : 0;
                  return (
                    <li key={s.id} className={state}>
                      <span className="sname">{s.label}</span>
                      <span className="stime mono">{t0 && s.id !== "done" ? dur(took) : ""}</span>
                    </li>
                  );
                })}
              </ol>

              <div className="agents">
                {SECTIONS.map((s) => {
                  const p = d.progress[s.id];
                  const pct = p && p.total ? (p.done / p.total) * 100 : 0;
                  return (
                    <div className="agent" key={s.id}>
                      <div className="row-between">
                        <span className="aname">{s.label}</span>
                        <span className="mono muted">{p ? `${p.done}/${p.total}` : "–"}</span>
                      </div>
                      <div className="bar"><div style={{ width: `${pct}%` }} /></div>
                      <span className="muted small">Q {s.range}</span>
                    </div>
                  );
                })}
              </div>

              <div className="pipeline">
                <div><b>{c?.figures ?? 0}</b><span>LR items · built by code</span></div>
                <div><b>{c?.written ?? 0}</b><span>Writers · drafted ({c?.writer_calls ?? 0} calls)</span></div>
                <div><b>{c?.critic_rejections ?? 0}</b><span>Critic · rejected</span></div>
                <div><b>{c ? `${c.verifier_passes}/${c.verify_calls}` : "0/0"}</b><span>Verifier · agreed / submitted</span></div>
                <div><b>{c?.regenerations ?? 0}</b><span>Rewritten</span></div>
                <div><b>{c?.arbitrations ?? 0}</b><span>Arbiter · disputes settled</span></div>
                <div><b>{c?.flagged ?? 0}</b><span>Flagged for review</span></div>
                <div><b>{d.render.done}/{d.render.total}</b><span>Renderer · files{d.render.file ? ` (${d.render.file})` : ""}</span></div>
              </div>

              <div className="logbar">
                {[["all", "All"], ...SECTIONS.map((s) => [s.id, s.label]), ["warn", "Problems"]].map(([id, label]) => (
                  <button key={id} className={`chip ${logFilter === id ? "on" : ""}`} onClick={() => setLogFilter(id)}>
                    {label}
                  </button>
                ))}
                {!following && (
                  <button className="chip" onClick={() => {
                    stickToBottom.current = true;
                    setFollowing(true);
                    logRef.current?.scrollTo({ top: logRef.current.scrollHeight });
                  }}>↓ Follow</button>
                )}
              </div>
              <div className="log" ref={logRef} onScroll={(ev) => {
                const el = ev.currentTarget;
                stickToBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 30;
                if (stickToBottom.current !== following) setFollowing(stickToBottom.current);
              }}>
                {events.filter((e) => ["log", "stage", "error", "render", "done", "paused", "resumed", "cancelled"].includes(e.type))
                  .filter((e) => logFilter === "all" || e.type !== "log"
                    ? logFilter !== "warn" || e.type === "error" || e.level === "warn" || e.level === "error"
                    : logFilter === "warn" ? e.level === "warn" || e.level === "error" : e.section === logFilter)
                  .map((e, i) => (
                  <div key={i} className={`logline ${e.level ?? ""} t-${e.type}`}>
                    <span className="mono muted">
                      {e.ts && d.start ? `${dur(e.ts - d.start).padStart(6)} ` : ""}{e.agent ?? e.stage ?? e.type}
                    </span>{" "}
                    {e.message}
                  </div>
                ))}
              </div>
            </div>
          )}

          {paper && (
            <div className="panel">
              <h2>{paper.title}</h2>
              <p className="muted">Level: {paper.level} · Cost {money(paper.cost_usd)} · {stats?.llm?.calls ?? 0} LLM calls</p>
              <div className="downloads">
                {VARIANTS.map((v) => (
                  <div className="dl" key={v.id}>
                    <span>{v.label}</span>
                    <a href={`/api/papers/${paper.id}/files/${v.id}.pdf`}>PDF</a>
                    <a href={`/api/papers/${paper.id}/files/${v.id}.docx`}>DOCX</a>
                  </div>
                ))}
              </div>
              <div className="stats">
                <div><b>{stats?.verified ?? 0}</b><span>independently verified</span></div>
                <div><b>{stats?.generator_items ?? 0}</b><span>LR items built by code (correct by construction)</span></div>
                <div><b>{stats?.arbitrations ?? 0}</b><span>disputes settled by arbiter</span></div>
                <div>
                  <b>{Object.entries(stats?.answer_distribution ?? {}).map(([k, v]) => `${k}:${v}`).join(" ")}</b>
                  <span>answer key spread</span>
                </div>
              </div>
              {!!stats?.unverified_numbers?.length && (
                <p className="warn">Review suggested for Q {stats.unverified_numbers.join(", ")}: not confirmed by the independent solver or arbiter.</p>
              )}
              <div className="tabs">
                {VARIANTS.map((v) => (
                  <button key={v.id} className={preview === v.id ? "on" : ""} onClick={() => setPreview(v.id)}>{v.label}</button>
                ))}
              </div>
              <iframe className="preview" title="preview" src={`/api/papers/${paper.id}/files/${preview}.pdf?inline=true#view=FitH`} />
            </div>
          )}

          {!jobId && !paper && (
            <div className="panel empty">
              <h2>How it works</h2>
              <ol>
                <li><b>Planner</b> samples 142 slots from a blueprint built from the four reference papers: topics, question types and difficulty mix.</li>
                <li><b>LR engine</b> builds the picture items and the rule-based reasoning items (coding, series, missing numbers, syllogisms, blood relations, …) by code, so their answers are correct by construction and their difficulty is the complexity of the rule.</li>
                <li><b>Section writers</b> (Physics, Chemistry, Maths, English, Reasoning) draft questions in parallel batches.</li>
                <li><b>Critic</b> checks format, chemical structures and similarity to the reference papers and earlier papers.</li>
                <li><b>Verifier</b>, a different model, solves each question blind. Mismatches are rewritten, and the <b>Arbiter</b> settles disputes that remain.</li>
                <li><b>Assembler</b> balances the answer key. The <b>Renderer</b> writes the three variants as two-column PDF and DOCX.</li>
              </ol>
              <p className="muted small">Jobs started from the CLI (<code>scripts/generate.py</code>) appear here automatically.</p>
            </div>
          )}
        </section>
      </main>
    </div>
  );
}
