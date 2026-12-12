# Authorship

*Started by Claude on 11 Dec 2026; Devon owns this file and keeps it current.*

Death Strain is built by Devon with help from Claude (Anthropic). This file records who wrote what, for transparency and for any Generative AI declaration (for example UP NPN 780).

| Path | Author | Notes |
|---|---|---|
| `engine/` | Devon | Devon designs and owns all engine code. Since 11 Dec 2026 Claude may write scoped pieces when Devon asks (see below); otherwise Claude explains, hints and reviews. |
| `tests/` | Devon | Tests of actuarial values; Devon writes them or reviews any Claude drafts line by line. |
| `research/` | Devon | Research runners and analysis. |
| `data/` | Devon | Raw and processed tables, except the files below. |
| `scripts/build_tables.py`, `data/README.md`, `data/raw/`, `data/tables/` | Claude | Data-cleaning script and the mortality CSVs it builds from public sources (SOA, UN WPP). Values are copied from the sources, not computed. |
| `docs/` (brief, spec, roadmap, assumptions, ideas) | Devon | Drafted in conversation with Claude; decisions are Devon's. |
| `docs/game-loop.md`, `docs/checklist.md` | Claude | Plan and task list drafted by Claude from Devon's spec; Devon ticks tasks and makes the decisions. |
| `web/` | Claude | Front end, Pyodide worker, benchmark page. Every file starts with a "Claude-written" comment. |
| `scripts/build_site.py`, `scripts/bench_native.py` | Claude | Build and benchmark helpers. |
| `.github/workflows/` | Claude | GitHub Pages deployment. |

`web/mockup/` is a clickable gameplay mockup that Devon asked for on 11 Dec 2026 to see what he is aiming for. Every number in it is fake (toy curves and seeded random jitter); it contains no actuarial maths and no engine logic, and the real game will not reuse its simulation code.

`web/py/bench_step.py` is a placeholder workload for the week 1 benchmark. It has no actuarial content and is not part of the engine.

## AI-assisted engine code

Rule changed by Devon on 11 Dec 2026: Claude may write engine code in scoped pieces (a function, refactor or fix) that Devon has designed and asked for, never whole modules. Devon must understand every merged line. Each such piece is listed here and noted in its commit message (e.g. "Claude-assisted: …").

| Date | File / function | What Claude wrote | Devon's part |
|---|---|---|---|
| 12 Dec 2026 | `engine/deathstrain/tables.py`, `Life_table.name` | Added the `name: str` field (one line) | Designed the class and asked for the field |
| 12 Dec 2026 | `engine/deathstrain/tables.py`, `Life_table.__post_init__` and `Life_table.qx` | Input checks: missing fields, 1-D, equal sizes, whole-number ages, sort ages with their qx, ages consecutive; range and whole-number checks in `qx()` | Specified each check; `qx()` lookup logic was Devon's |
| 12 Dec 2026 | `engine/deathstrain/tables.py`, `LifeTable.__post_init__` | Check that every qx is between 0 and 1 (NaN included), with an error naming the bad ages | Specified the check |

Conversations with Claude are kept in the Death Strain Claude Project and exported from time to time.
