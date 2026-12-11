# Claude-written (web/ benchmark scaffolding). NOT ENGINE CODE.
#
# PLACEHOLDER WORKLOAD ONLY. This file exists to answer one question from
# roadmap.md week 1: can Pyodide in a browser tab push 500k (target) and
# 1M (headroom) simulated lives through one yearly step fast enough, and in
# little enough memory?
#
# It deliberately has NO actuarial content: the "mortality" is a made-up
# Gompertz-ish curve, the multipliers are arbitrary, and nothing here should be
# copied into engine/. Devon writes the real step() in engine/deathstrain/.
# What it does mimic is the *shape* of the real work in spec.md, so the
# timings and memory are representative:
#   - per-life arrays in the compact dtypes from spec.md §2 (memory budget)
#   - one vectorised pass for each phase in the order of events of spec.md §0
#     (new business, premiums, deaths, lapses, aggregate reports, ageing)
#   - a seeded numpy Generator, as the engine rules require
#   - a uint8 dot-grid sample of N/50 lives, as spec.md §13 describes
#
# It runs unchanged under native CPython (scripts/bench_native.py) and in
# Pyodide (web/worker.js), so the two can be compared.

import time
import tracemalloc

import numpy as np

N_INSURERS = 3  # player + two bots, as in the demo build
DOT_RATIO = 50  # 1 dot = 50 lives


def make_fake_population(n, seed):
    """Fake per-life arrays with the dtypes from spec.md §2. Values are noise."""
    rng = np.random.default_rng(seed)
    pop = {
        "age": rng.integers(18, 66, n, dtype=np.uint8),
        "sex": rng.integers(0, 2, n, dtype=np.uint8),
        "band": rng.integers(1, 6, n, dtype=np.uint8),
        "flags": np.zeros(n, dtype=np.uint8),  # bit 0 smoker, bit 1 alive
        "frailty": rng.gamma(4.0, 0.25, n).astype(np.float32),
        "sum_insured": np.zeros(n, dtype=np.float32),
        "insurer": np.full(n, -1, dtype=np.int8),  # -1 = no cover
        "start_year": np.zeros(n, dtype=np.int16),
    }
    pop["flags"] |= (rng.random(n, dtype=np.float32) < 0.2).astype(np.uint8)  # "smoker"
    pop["flags"] |= np.uint8(2)  # everyone starts alive
    dots_idx = np.sort(rng.choice(n, size=n // DOT_RATIO, replace=False)).astype(np.int32)
    return pop, dots_idx


# Arbitrary placeholder curve so the step has a table lookup to do.
_FAKE_MU = (0.0002 * np.exp(0.09 * np.arange(130))).astype(np.float32)


def dummy_step(pop, dots_idx, year, rng):
    """One fake year over every life. Mutates pop in place. Returns timings and reports."""
    t = {}
    t0 = time.perf_counter()
    n = pop["age"].size
    alive = (pop["flags"] & 2) > 0
    insured = pop["insurer"] >= 0

    # 1. "New business": uninsured living people pick an insurer or none.
    # Fake logit choice over (no cover, insurer 0..2) for every life, as an
    # N x 4 float32 array, so the cost resembles a real multinomial-logit step.
    shopping = alive & ~insured & (rng.random(n, dtype=np.float32) < 0.08)
    util = np.empty((n, N_INSURERS + 1), dtype=np.float32)
    util[:, 0] = 0.0
    fake_price = _FAKE_MU[pop["age"]] * np.float32(1000)
    for j in range(N_INSURERS):  # loop over 3 insurers, not over people
        util[:, j + 1] = np.float32(0.5 - 0.1 * j) - fake_price * pop["frailty"]
    np.exp(util, out=util)
    util /= util.sum(axis=1, keepdims=True)
    np.cumsum(util, axis=1, out=util)
    pick = (rng.random(n, dtype=np.float32)[:, None] > util).sum(axis=1)  # 0 = no cover
    del util
    choice = (pick - 1).astype(np.int8)
    buy = shopping & (pick > 0)
    pop["insurer"] = np.where(buy, choice, pop["insurer"])
    pop["sum_insured"] = np.where(buy, np.float32(1_000_000), pop["sum_insured"]).astype(np.float32)
    pop["start_year"] = np.where(buy, np.int16(year), pop["start_year"]).astype(np.int16)
    insured = pop["insurer"] >= 0
    t1 = time.perf_counter(); t["new_business"] = t1 - t0

    # 2. "Premiums": per-life fake premium, summed by insurer.
    prem = pop["sum_insured"] * _FAKE_MU[pop["age"]] * np.float32(1.3)
    ins_idx = np.where(insured, pop["insurer"], N_INSURERS).astype(np.intp)
    premiums = np.bincount(ins_idx, weights=prem, minlength=N_INSURERS + 1)[:N_INSURERS]
    t2 = time.perf_counter(); t["premiums"] = t2 - t1

    # 3. "Deaths": mu -> q -> Bernoulli draw, as in spec.md §3 (shape only).
    mult = np.where(pop["flags"] & 1, np.float32(2.0), np.float32(1.0))
    mult *= np.float32(1.0) + np.float32(0.1) * (np.float32(3) - pop["band"].astype(np.float32))
    mu = _FAKE_MU[pop["age"]] * mult * pop["frailty"]
    q = -np.expm1(-mu)
    died = alive & (rng.random(n, dtype=np.float32) < q)
    t3 = time.perf_counter(); t["deaths"] = t3 - t2

    # 4. "Lapses" among insured survivors.
    lapsed = insured & alive & ~died & (rng.random(n, dtype=np.float32) < 0.05)
    t4 = time.perf_counter(); t["lapses"] = t4 - t3

    # 5. "Reports": expected vs actual deaths and amounts by insurer.
    w = insured & alive
    exp_d = np.bincount(ins_idx[w], weights=q[w], minlength=N_INSURERS + 1)[:N_INSURERS]
    act_d = np.bincount(ins_idx[w & died], minlength=N_INSURERS + 1)[:N_INSURERS]
    claims = np.bincount(ins_idx[w & died], weights=pop["sum_insured"][w & died],
                         minlength=N_INSURERS + 1)[:N_INSURERS]
    in_force = np.bincount(ins_idx[w], minlength=N_INSURERS + 1)[:N_INSURERS]
    t5 = time.perf_counter(); t["reports"] = t5 - t4

    # 6. Update state, age everyone, build dot-grid arrays.
    pop["flags"] &= np.where(died, np.uint8(0xFD), np.uint8(0xFF))
    pop["insurer"] = np.where(lapsed | died, np.int8(-1), pop["insurer"])
    pop["age"] += alive.astype(np.uint8)
    np.minimum(pop["age"], 129, out=pop["age"])
    dots = {
        "insurer": (pop["insurer"][dots_idx] + 1).astype(np.uint8),
        "alive": ((pop["flags"][dots_idx] & 2) > 0).astype(np.uint8),
        "just_died": died[dots_idx].astype(np.uint8),
        "just_bought": buy[dots_idx].astype(np.uint8),
    }
    t6 = time.perf_counter(); t["update_and_dots"] = t6 - t5

    t["total"] = t6 - t0
    report = {
        "in_force": in_force.tolist(),
        "expected_deaths": exp_d.tolist(),
        "actual_deaths": act_d.tolist(),
        "premiums": premiums.tolist(),
        "claims": claims.tolist(),
    }
    return t, report, dots


def population_bytes(pop):
    return int(sum(a.nbytes for a in pop.values()))


def run_benchmark(n, seed=20261211, years=5):
    """Build a fake population of n lives, run `years` dummy steps, return a results dict.

    Peak memory is measured with tracemalloc, which numpy reports its array
    allocations to, so it captures the temporaries inside a step.
    """
    tracemalloc.start()
    t0 = time.perf_counter()
    pop, dots_idx = make_fake_population(n, seed)
    t_setup = time.perf_counter() - t0
    resident = population_bytes(pop) + dots_idx.nbytes
    _, peak_setup = tracemalloc.get_traced_memory()
    tracemalloc.reset_peak()

    rng = np.random.default_rng(seed + 1)
    steps = []
    report = dots = None
    for year in range(years):
        timings, report, dots = dummy_step(pop, dots_idx, year, rng)
        steps.append(timings)
    _, peak_step = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    totals = sorted(s["total"] for s in steps)
    return {
        "n": n,
        "years": years,
        "setup_s": t_setup,
        "step_first_s": steps[0]["total"],
        "step_median_s": totals[len(totals) // 2],
        "step_min_s": totals[0],
        "step_max_s": totals[-1],
        "phases_median_s": {k: sorted(s[k] for s in steps)[len(steps) // 2] for k in steps[0]},
        "resident_bytes": resident,
        "bytes_per_life_resident": resident / n,
        "peak_bytes_setup": peak_setup,
        "peak_bytes_step": peak_step,
        "bytes_per_life_peak": peak_step / n,
        "dots": int(dots_idx.size),
        "last_report": report,
        "numpy": np.__version__,
    }
