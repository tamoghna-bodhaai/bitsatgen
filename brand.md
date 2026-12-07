# Brand: BITSAT Paper Generator

_Status: active (graph-paper lab notebook)_

## Who it's for

Staff who set BITSAT mock papers. They start a run, watch the agents work for several minutes, then review and download the three versions. The interface should feel like an engineer's working notebook, not a SaaS dashboard.

## Palette

Tokens live in `frontend/src/app/globals.css` as shadcn CSS variables. Light is the notebook and dark is the blueprint; dark mode follows the system setting.

| Role | Token | Light | Dark |
|---|---|---|---|
| Paper | `--background` | `#FAFBF7` | `#0F1A2E` |
| Sheet (opaque block on the grid) | `--card` | `#FDFDFB` | `#122038` |
| Ink: text, filled squares, primary button | `--foreground`, `--primary` | `#1B2A4A` | `#E6ECF5` |
| Pencil: secondary text | `--muted-foreground` | `#5B6170` | `#9AA6BA` |
| Graph ruling (8 px / 40 px) | `--grid`, `--grid-major` | `#E3E9EF` / `#D2DBE5` | `#16243D` / `#1F3150` |
| Rules and borders | `--border` | `#C5D0DC` | `#2A3B5A` |
| Highlighter | `--highlight` | `#F2D54B` | `#F2D54B` |
| Red pen | `--destructive` | `#B4322B` | `#E0675F` |
| Check green | `--success` | `#2F6B4F` | `#5FB08A` |
| Focus ring | `--ring` | `#3A5FA8` | `#8FB0EA` |

Rules:

- **The highlighter means "live now"** (the current stage, questions being worked on, the running-count badge) and nothing else. Text on it is always ink `#1B2A4A`.
- Red pen is for things that need a person: errors, flagged questions, Stop.
- The graph ruling appears only on the page canvas (`.graph-paper`). Sheets (`.sheet`) are opaque and have no ruling.

## Typography

- **IBM Plex Sans** (400/500/600) for the interface. Use `tabular-nums` for every number that changes.
- **IBM Plex Serif** for page titles, sheet headings, paper titles and answer letters: the handwritten-heading voice.
- Scale: 32 / 24 / 18 / 15 / 13 px. Sentence case. No all-caps eyebrows, no monospace data labels.

## Shape and structure

- Radius 2–4 px (`--radius: 0.25rem`). Sheets sit flat on the grid: no drop shadows.
- Hierarchy comes from serif headings, rules and dotted leaders (tallies), not boxes inside boxes.
- The one bold element is the **question ledger**: the 142 questions as squares that fill with ink. Keep everything around it quiet.
- Only one motion runs without user action: a square's ink fill (150 ms) when a question is accepted. It is turned off under `prefers-reduced-motion`.

## Voice

Plain, specific, active. Name things the way a paper-setter would ("Answer key", "Flagged for review", "Stop run"), not after the system's parts. Errors say what failed and how to fix it ("Can't reach the API server on port 8000. Start it with ./run.sh.").
