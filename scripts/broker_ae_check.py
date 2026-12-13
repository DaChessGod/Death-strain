"""Broker-book A/E check: does a broker-style book land between SA85-90 light and heavy?

Claude-assisted (13 Dec 2026), "Add channel selection to mortality" thread.
Run:  uv run python scripts/broker_ae_check.py [n_lives] [years] [selection=1] [improvement=0.01]
Book: income bands 4-5, HIV-negative, everyone buys through brokers (full engine mortality,
M_sel on). Expected deaths use the SA85-90 SELECT tables (3-year select then ultimate, entry
age at the policy's entry, sexes pooled), integrated over each policy's steps in force.
A/E vs light should be above 1 and A/E vs heavy below 1 for "between".

SA85-90 is a 1985-90 table, so it is a rough guide (Devon, 13 Dec: keep our base mortality). The
expected deaths are also shown improved to the calendar year of each policy-step:
q x (1 - i)^(year - 1987.5), i = improvement per year (A-CHK-IMPR, default 1% a year).
There is NO sourced South African rate for i: the ASSA 1995-98 assured-lives study (Section 4.1,
6.2.8) reports male mortality WORSE than SA85-90 below age 50 (HIV) and no annual rate, so
treat i as an assumption. The script also prints the i at which male A/E vs light would be 1.
"""

import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "engine"), str(REPO)]

from deathstrain.mortality import build_mortality_model  # noqa: E402
from deathstrain.policies import EXIT_REASONS, SelectionAssumptions, StubAssumptions, run_stub_book  # noqa: E402
from deathstrain.population import draw_population  # noqa: E402
from deathstrain.state import rng_for  # noqa: E402
from loaders.mortality import DATA, SEXES, load_gauteng_e0_2026, load_wpp_table  # noqa: E402
from loaders.traits import load_population_assumptions  # noqa: E402

N = int(sys.argv[1]) if len(sys.argv) > 1 else 300_000
YEARS = int(sys.argv[2]) if len(sys.argv) > 2 else 10
SEL_ON = (sys.argv[3] if len(sys.argv) > 3 else "1") == "1"
IMPR = float(sys.argv[4]) if len(sys.argv) > 4 else 0.01
DT, SEED, START_YEAR, TABLE_YEAR = 0.25, 1, 2026.0, 1987.5
steps = int(YEARS / DT)

pa = load_population_assumptions()
people = draw_population(N, pa, rng_for(SEED, 0, "population"))
tables = tuple(load_wpp_table(s) for s in SEXES)
e0 = load_gauteng_e0_2026()
model = build_mortality_model(people, tables, tuple(e0[s] for s in SEXES))
people.alive &= (people.income_band >= 4) & ~people.hiv  # the broker-style book's market

sa = StubAssumptions(buy_share=0.05, broker_share=1.0, term_years=YEARS + 1, lapse_w=0.0, max_buy_age=55.0)
policies, _ = run_stub_book(people, model, steps, SEED, sa, DT, sel=SelectionAssumptions() if SEL_ON else None)


def select_q(name):
    sel = np.loadtxt(DATA / "tables" / f"sa8590_{name}_select.csv", delimiter=",", skiprows=1)
    ult = np.loadtxt(DATA / "tables" / f"sa8590_{name}_ultimate.csv", delimiter=",", skiprows=1)
    ult_q = dict(zip(ult[:, 0].astype(int), ult[:, 1]))
    sel_q = {int(r[0]): r[1:] for r in sel}

    def q(entry_age, dur_years, att_age):
        e = np.floor(entry_age).astype(int)
        d = np.minimum(dur_years, 3).astype(int)
        out = np.empty(len(e))
        for i, (ea, di, aa) in enumerate(zip(e, d, np.floor(att_age).astype(int))):
            out[i] = sel_q[ea][di] if di < 3 and ea in sel_q else ult_q.get(aa, 1.0)
        return out
    return q


# Expected deaths: every policy-step in force at the start of the step (a death counts in its step).
exp = {"light": np.zeros(2), "heavy": np.zeros(2)}
exp_impr = {"light": np.zeros(2), "heavy": np.zeros(2)}  # by sex (0 male, 1 female)
qs = {k: select_q(k) for k in exp}
reason = policies.exit_reason
for k in range(steps):
    seen = (policies.entry_q <= k) & ((policies.exit_q > k) | (reason == EXIT_REASONS["in_force"])
                                      | ((reason == EXIT_REASONS["death"]) & (policies.exit_q == k)))
    dur = (k - policies.entry_q[seen]) * DT
    age_e = policies.entry_age[seen].astype(float)
    for name in exp:
        qa = qs[name](age_e, dur, age_e + dur)
        qstep = 1 - (1 - qa) ** DT
        exp[name] += np.bincount(policies.sex[seen], weights=qstep, minlength=2)
        factor = (1 - IMPR) ** (START_YEAR + k * DT - TABLE_YEAR)
        exp_impr[name] += np.bincount(policies.sex[seen], weights=qstep * factor, minlength=2)
dead = (reason == EXIT_REASONS["death"]) & (policies.exit_q < steps)
actual = np.bincount(policies.sex[dead], minlength=2)
print(f"book: {len(policies)} policies, {actual.sum()} deaths, selection {'on' if SEL_ON else 'off'}")
for name, e in exp.items():
    print(f"  SA85-90 {name:5s}: A/E all {actual.sum() / e.sum():.2f}, male {actual[0] / e[0]:.2f}, female {actual[1] / e[1]:.2f}")
print(f"improved at {IMPR:.1%} a year since {TABLE_YEAR}:")
for name, e in exp_impr.items():
    print(f"  SA85-90 {name:5s}: A/E all {actual.sum() / e.sum():.2f}, male {actual[0] / e[0]:.2f}, female {actual[1] / e[1]:.2f}")
yrs = START_YEAR + YEARS / 2 - TABLE_YEAR  # typical gap in years
need = 1 - (actual[0] / exp["light"][0]) ** (1 / yrs)
print(f"male A/E vs light = 1 needs about {need:.2%} a year improvement over {yrs:.0f} years")
