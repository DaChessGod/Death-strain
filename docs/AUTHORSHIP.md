# Authorship

*Started by Claude on 11 Dec 2026; Devon owns this file and keeps it current.*

Death Strain is built by Devon with help from Claude (Anthropic). This file records who wrote what, for transparency and for any Generative AI declaration (for example UP NPN 780).

| Path | Author | Notes |
|---|---|---|
| `engine/` | Devon | All engine code. Claude explains, hints and reviews, but never writes engine functions. |
| `tests/` | Devon | All tests of actuarial values. |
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

Conversations with Claude are kept in the Death Strain Claude Project and exported from time to time.
