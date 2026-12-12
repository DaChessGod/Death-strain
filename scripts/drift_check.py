"""40-year drift check: does simulated mortality stay on the calibrated table?

Claude-assisted (12 Dec 2026). Adapted from the mortality.py review scripts.
Run:  uv run python scripts/drift_check.py [n_lives] [years] [progress=1] [renorm=1]
Prints A/E (simulated deaths / deaths expected from the calibrated table on the simulated
exposure) by age band and period e18 by 5-year window, for each sex.
"""

import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "engine"), str(REPO)]

from deathstrain.mortality import build_mortality_model, scaled_table  # noqa: E402
from deathstrain.population import draw_population, new_entrants  # noqa: E402
from deathstrain.progression import build_progression_rates, progress_traits  # noqa: E402
from deathstrain.state import rng_for  # noqa: E402
from loaders.mortality import SEXES, load_gauteng_e0_2026, load_wpp_table  # noqa: E402
from loaders.traits import load_population_assumptions  # noqa: E402

N = int(sys.argv[1]) if len(sys.argv) > 1 else 200_000
YEARS = int(sys.argv[2]) if len(sys.argv) > 2 else 40
PROGRESS = (sys.argv[3] if len(sys.argv) > 3 else "1") == "1"
RENORM = (sys.argv[4] if len(sys.argv) > 4 else "1") == "1"
DT, SEED, A = 0.25, 1, 121

pa = load_population_assumptions()
people = draw_population(N, pa, rng_for(SEED, 0, "population"))
tables = tuple(load_wpp_table(s) for s in SEXES)
e0 = load_gauteng_e0_2026()
model = build_mortality_model(people, tables, tuple(e0[s] for s in SEXES))
rates = build_progression_rates(pa.traits)

D = np.zeros((YEARS, 2, A))
E = np.zeros((YEARS, 2, A))
for step in range(YEARS * 4):
    t = step * DT
    yr = step // 4
    if RENORM and step % 4 == 0 and step > 0:
        model = model.renormalised(people, t)
    alive = people.alive.copy()
    ia = np.minimum(people.age(t).astype(int), A - 1)
    sex = people.sex.astype(int)
    died, _ = model.draw_deaths(people, t, DT, rng_for(SEED, step, "deaths"))
    np.add.at(D[yr], (sex[died], ia[died]), 1)
    np.add.at(E[yr], (sex[alive], ia[alive]), DT)
    if PROGRESS:
        progress_traits(people, t, DT, rng_for(SEED, step, "progression"), rates)
    people.append(new_entrants(t, DT, N, pa, rng_for(SEED, step, "population")))

target = [scaled_table(tab, p) for tab, p in zip(tables, model.province)]
mu = [np.concatenate([-np.log(1 - np.minimum(t.qx_table[:100], 0.999)), np.full(A - 100, 0.6)]) for t in target]
bands = [(18, 25), (25, 35), (35, 45), (45, 55), (55, 65), (65, 75), (75, 85), (85, 100)]


def e18(m):
    q = 1 - np.exp(-m)
    l = np.concatenate([[1], np.cumprod(1 - q)])
    return (0.5 * (l[:-1] + l[1:])).sum()


print(f"n={N} years={YEARS} progress={PROGRESS} renorm={RENORM}")
print("bands:", " ".join(f"{a}-{b}" for a, b in bands))
for s in range(2):
    print(SEXES[s], f"e18 target {e18(mu[s][18:]):.2f}")
    for w in range(0, YEARS, 5):
        d, e = D[w : w + 5, s].sum(0), E[w : w + 5, s].sum(0)
        row = []
        for a, b in bands:
            ex = (e[a:b] * mu[s][a:b]).sum()
            row.append(d[a:b].sum() / ex if ex > 0 else np.nan)
        m = np.where(e > 200, d / np.maximum(e, 1e-9), mu[s])[18:]
        print(f"  yrs {w:2d}-{w + 5:2d}: " + " ".join(f"{x:5.2f}" for x in row) + f" | e18 {e18(m):.2f}")
print("living at end:", int(people.alive.sum()))
