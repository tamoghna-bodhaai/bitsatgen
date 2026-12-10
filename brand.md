# Brand: BITSAT Paper Generator

_Status: active (sage paper, pine ink)_

## Who it's for

Staff who set BITSAT mock papers. They start a run, watch the agents work for several minutes, then review and download the three versions. The interface should feel like a calm, well-lit exam desk: tinted sage paper, pine ink, a highlighter for what's live. Easy on the eyes over long runs; nothing saturated or oversized.

## Palette

Tokens live in `frontend/src/app/globals.css` as shadcn CSS variables. Light theme only, but **no pure white**: the user found white surfaces glaring. Everything sits on a tinted sage-paper base.

| Role | Token | Value |
|---|---|---|
| Canvas | `--background` | `#E6E9E3` |
| Panel (`.sheet`), header | `--card` | `#F0F2ED` |
| Ink: text | `--foreground` | `#232925` |
| Pine: primary button, links (filled squares at 75%) | `--primary` | `#3D6358` |
| Pine tint: selected nav, chips, radio tiles | `--accent` / `--accent-foreground` | `#DBE4DE` / `#2E4D44` |
| Secondary text | `--muted-foreground` | `#5D665F` |
| Hairlines | `--border` / `--input` | `#D3D9CF` / `#C6CDC2` |
| Highlighter | `--highlight` | `#E8C95F` |
| Red pen | `--destructive` | `#A5473F` |
| Check green | `--success` | `#4D7A44` |

Rules:

- **The highlighter means "live now"** (the current stage, questions being worked on, the running pill) and nothing else.
- Red pen is for things that need a person: errors, flagged questions, Stop.
- Pine is the one accent, and it stays muted: nothing saturated, no pure white. Green only confirms something finished.

## Typography

- **Hanken Grotesk** for everything. Page titles 30 px semibold, tracking -0.02em; panel headings 15 px semibold; body 14–15 px. No bold (700+) anywhere: it read as cartoonish.
- Use `tabular-nums` for counters and timers that tick. Money and strings with punctuation ("12 of 142,") use proportional figures.
- Sentence case. No all-caps eyebrows, no monospace data labels.

## Shape and structure

- Radius by level: panels 12 px, controls 8 px, nav/chips/status 6 px, ledger squares 4 px. No fully round pills, no drop shadows.
- Panels are a lighter sage on the sage canvas with a hairline edge. Hierarchy comes from type weight and spacing, not boxes inside boxes.
- The one bold element is the **question ledger**: the 142 questions as squares that fill with muted pine. Keep everything around it quiet.
- Only two motions run without user action: a square's fill (150 ms) when a question is accepted, and the pulsing dot on the header's running pill. Both respect `prefers-reduced-motion`.

## Voice

Plain, specific, active. Name things the way a paper-setter would ("Answer key", "Flagged for review", "Stop run"), not after the system's parts. Errors say what failed and how to fix it ("Can't reach the API server on port 8000. Start it with ./run.sh.").
