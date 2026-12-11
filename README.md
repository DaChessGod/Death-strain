<!-- Scaffold README drafted by Claude; Devon owns and edits it. -->
# Death Strain

A browser sandbox of a South African life insurer, run through the actuarial control cycle: price level term with the equivalence principle, sell through channels against rival bots, and infer each simulated person's hidden mortality from A/E and credibility analysis.

Work in progress. Lecturer demo target: late January 2027.

## Layout

```
engine/deathstrain/   Devon: the simulation engine (pure Python + numpy, runs natively and in Pyodide)
tests/                Devon: pytest
data/  research/      Devon
web/                  Claude: static front end, Pyodide Web Worker, benchmark page
scripts/              build and benchmark helpers (see docs/AUTHORSHIP.md)
docs/                 brief, spec, roadmap, assumptions, ideas, AUTHORSHIP
```

## Run the site locally

```bash
python scripts/build_site.py          # copies web/ to _site/ and zips the engine if it exists
python -m http.server -d _site 8000   # then open http://localhost:8000
```

Pyodide loads from the jsDelivr CDN, so you need internet access the first time.

## Benchmark

`bench.html` times a placeholder one-year step (no actuarial content) at 500k and 1M lives in Pyodide.
Compare with native Python: `python scripts/bench_native.py 500000 1000000`.

## Deployment

Every push to `main` deploys `_site/` to GitHub Pages (`.github/workflows/pages.yml`).
One-off setup: repo Settings > Pages > Source: **GitHub Actions**.

## Authorship

See [`docs/AUTHORSHIP.md`](docs/AUTHORSHIP.md).
