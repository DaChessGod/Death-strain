# Browser game UI plan

Claude-written, agreed with Devon on 13 Dec 2026 after an external UX review of the live game.
Desktop first (1366 px). Lecturer demo is about 25 Jan 2027; the game is also a portfolio piece, so
**actuarial correctness beats fun**: every number on screen comes from an engine calculation.

Reference look: [`img/ui-reference.png`](img/ui-reference.png) (a concept image Devon picked, not live data).

## 1. Verified problems in the current front end (`web/game/`)

| Problem | Where |
|---|---|
| Unsubmitted decisions are lost: opening the Decisions tab rebuilds the form from `setup_view` | `game.js` `show()` calls `loadDecisions()`, which sets `innerHTML` |
| Header is squashed: the header and the profit-test bar both use the class `.bar` (height 1.6rem, overflow hidden, small text) | `index.html` `<header class="bar">`, `game.css` |
| Two run buttons that are easy to confuse ("Step one quarter" on Play, "Run the quarter with these decisions" on Decisions) | `index.html` |
| No responsive CSS at all; fixed 3-col and 4-col grids, 380 px drawer | `game.css`, `style.css` |
| Placeholder styling, errors shown with `alert()` | `style.css`, `game.js` |
| A new game jumps straight to Market with no explanation | `game.js` `newGame()` |

## 2. Decisions

### Goal and onboarding
- **Goal: biggest market cap.** Shown as the Play headline with your rank among all insurers. The game carries on after; there is no hard end.
- Market cap comes from a **full share price** (profit, embedded value, solvency; share issues, dividends, board), built in the engine by a separate design thread (see `docs/checklist.md`, "Shareholders and capital"). Until it lands the UI shows **embedded value** (free assets + PV of future profits on the in-force book at the valuation basis) as "company value". Bots get the same measure so the leaderboard is fair.
- **Guided first year** (4 quarters): goal card, set-up essentials on Decisions, run, walk through each quarter report. After quarter 4 a **debrief** compares how things moved over the first turns (sales, A/E, cover, value) and explains why. Skippable, replayable from Help.

### Play dashboard
- Headline: market cap (or EV) and rank.
- Tiles: policies in force, premium this quarter, profit this quarter, A/E, SCR cover, free assets, market share. Each shows ▲/▼ change since last quarter where that is meaningful.
- Profit trend chart against the industry average; solvency card.
- **Solvency colours** (driven by the engine's own rules): green when SCR cover ≥ 1.5 (target); amber from 1 to 1.5 ("below target": dearer sub loan, launches blocked); red below 1, or under supervision (free assets < 0), or ruined. Labels use SAM wording, e.g. "SCR cover 1.32 · below target".
- **No run button on Play.** A quarter is run only from Decisions.

### Decisions
- **Draft is kept** across tab switches; it resets only after a quarter runs (or "Reset to current").
- Sub-nav: **Core** (pricing, marketing, distribution, underwriting, staffing) and **Advanced** (reinsurance, research, model upgrades, loans and financing, office), Advanced collapsed.
- Change summary ("3 changes: margin 0.15 → 0.20, …").
- **Impact preview, realistic only.** Each figure is an engine calculation, labelled "expected" with its assumption:
  - expected profit, NPV, IRR: profit test on the new basis (exact);
  - premium income: new rates × current in-force and expected sales;
  - projected market share: the engine's buy-share model, *assuming rivals keep their prices*;
  - SCR cover after the change: the real capital calculation, including the cost of hires and loans.
  Never shown as a promise; the quarter still has random deaths and rival moves.
- "Key considerations" side panel with short trade-off text per section.
- One primary button: **"Run quarter (N changes)"**. No separate "Apply".

### Profit test (the actuarial centrepiece)
- Tabs: **Overview** (waterfall premium → claims → expenses → commission → interest → tax → profit, plus key metrics), **Cash flow** (income and outgo by policy year), **Stress tests** (NPV per scenario beside base), **Model upgrades**.
- The engine already gates output by model level (0 totals, 1 grid + NPV/IRR/G*, 2 stresses + capital). Locked tabs say what the next upgrade unlocks, its cost and how long it takes.
- Existing tables stay under each chart as "show the numbers".
- New **"this quarter's new business"** view: profit test over every policy actually sold, i.e. value of new business. Feeds EV and the share price. Single-policy view stays.

### Market
- Product dropdown instead of one heatmap per product; legend; Income 1–5 labelled with what they mean (income quintiles, with rand ranges where the data has them).
- Opportunity coloured **teal** (bright = gap in the market). Red is reserved for warnings everywhere in the game.
- "Your position" panel (your share, industry average, top rival), market-share trend, your rates against rivals' by age, "Key opportunity" from the existing niche finder.

### History
- Charts: free assets, cover ratio, policies in force (existing) plus premium vs claims, profit, market cap, market share, A/E, SCR cover; industry-average line where the engine has one.
- **Event markers** from the decision log (price change, reinsurance, hires, loans); hover shows what you did that quarter.

### Visual design
- Dark navy/charcoal, muted red accent, teal for good, amber for warnings; left sidebar with heartbeat logo; card panels; tabular numerals. A professional finance simulator, not a mobile game. Light theme for projectors is optional and later.
- Charts: one small hand-rolled SVG helper (line, bar, waterfall, heatmap, donut). No chart library, so the site stays offline-friendly.

### Feedback and loading
- Real progress bar with the worker's stages ("Building population…", "Warm-up year 2 of 3…").
- "Quarter run" toast with the headline change; "Autosaved 2m ago" status.
- Inline error panels instead of `alert()`.

### Phones
- Desktop first. At 768 px the layout must work; at 360 px it must not break (sidebar becomes a bottom tab bar, cards stack, tables scroll sideways, drawer full width). A designed phone experience comes after everything else is done.

## 3. Build order

Each stage is one or two PRs, built by coding threads. Every stage keeps `tests/` green and is checked in the browser at 1366, 768 and 360 px.

| Stage | Work | Depends on |
|---|---|---|
| 1 | Fixes: draft kept across tabs, `.bar` class clash, single Run button on Decisions | – |
| 2 | Design system: theme tokens, sidebar shell, cards, SVG chart helper, breakpoints, progress bar, toasts, autosave status, inline errors | 1 |
| 3 | Play dashboard: EV headline + rank, tiles with deltas, solvency colours, profit trend | 2; engine EV per insurer |
| 4 | Decisions redesign: Core/Advanced, change summary, impact preview | 2; engine preview calls (buy-share at fixed rival prices, cover after change) |
| 5 | Profit test tabs, waterfall, cash flow, stresses, upgrade info, new-business view | 2; engine VNB over the quarter's sales |
| 6 | Market (product filter, legend, position, trends, rate comparison) and History (new charts, event markers) | 2 |
| 7 | Guided first year and the debrief | 3–6 |
| 8 | Swap EV for market cap and share price once the engine delivers it | share-price thread |

Engine additions needed by stages 3–5 (EV, preview calls, VNB) go in `web/py/game_api.py` and the engine with tests, in the same PR as the screen that uses them.

## 4. Status (13 Dec 2026)

Stages 1 to 8 are built in PR 65 (the share price from PR 64 made stage 8 free: the headline is market cap and the rank is by value created).
Engine additions with tests: `preview.py` (`impact_preview`, `new_business_value`), `game_api.impact_preview`, `new_business`, `decision_history`, `last_report`, and a richer `log`.
Not done: a designed phone experience (only "does not break" at 360 px, checked), a light theme, rand ranges on the income bands (the data has quintiles only), consumer research in the preview.
