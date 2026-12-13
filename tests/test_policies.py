import numpy as np
import pytest

from deathstrain.mortality import MortalityAssumptions, MortalityModel
from deathstrain.policies import (
    EXIT_REASONS, EXPORT_COLUMNS, POLICY_DTYPES, Policies, StubAssumptions, export_policies, run_stub_book,
)
from deathstrain.population import draw_population
from deathstrain.state import PEOPLE_DTYPES, People, assumptions, rng_for
from loaders.mortality import load_wpp_table
from loaders.traits import load_population_assumptions

ONES = MortalityAssumptions(
    income=(1,) * 5, smoker_ratio=(1,) * 7, bmi=(1,) * 5, conditions=(1,) * 4,
    hiv=1, occupation=(1,) * 4, smoker_gap=1,
)
TABLES = (load_wpp_table("male"), load_wpp_table("female"))


def plain_model():
    """Every multiplier switched off: deaths follow the WPP tables exactly."""
    return MortalityModel(TABLES, (1.0, 1.0), ONES, np.ones((11, 2)))


def plain_people(n=40_000, seed=11):
    p = draw_population(n, load_population_assumptions(), rng_for(seed, 0, "population"))
    p.frailty[:] = 1.0
    return p


@pytest.fixture(scope="module")
def book():
    people = plain_people()
    sa = StubAssumptions(buy_share=0.08, lapse_w=0.10, term_years=2)  # short term: expiries happen
    policies, died_step = run_stub_book(people, plain_model(), 16, seed=5, sa=sa)
    return policies, died_step, 16


def test_people_no_longer_has_policy_id():
    assert "policy_id" not in PEOPLE_DTYPES and not hasattr(People.empty(1), "policy_id")


def test_stub_assumptions_are_tagged_and_checked():
    assert {a["a_id"] for a in assumptions(StubAssumptions())} >= {"A-STUB-BUY", "A-STUB-LAPSE"}
    with pytest.raises(ValueError):
        StubAssumptions(buy_share=1.5)


def test_in_force_at_end_is_entries_minus_exits(book):
    policies, _, n_steps = book
    reasons = policies.exit_reason
    n_out = {name: int((reasons == code).sum()) for name, code in EXIT_REASONS.items()}
    assert len(policies) == sum(n_out.values())
    assert n_out["in_force"] == len(policies) - n_out["death"] - n_out["lapse"] - n_out["expiry"]
    assert min(n_out.values()) > 0  # the book really exercises every exit
    # the census: step 0 holds only the first buyers; the start of step n_steps holds exactly the in-force
    counts = policies.in_force_at_start(n_steps + 1)
    assert counts[0] == (policies.entry_q == 0).sum()
    assert counts[-1] == n_out["in_force"]


def test_exit_never_before_entry_and_in_force_have_no_exit(book):
    policies, _, _ = book
    out = ~policies.in_force
    assert (policies.exit_q[out] >= policies.entry_q[out]).all()
    assert (policies.exit_q[~out] == -1).all()
    gone = policies.exit_reason == EXIT_REASONS["expiry"]
    assert (policies.exit_q[gone] - policies.entry_q[gone] == policies.term_q[gone]).all()


def test_exported_deaths_are_the_simulated_deaths_of_policyholders(book):
    policies, died_step, _ = book
    death_rows = policies.exit_reason == EXIT_REASONS["death"]
    assert (died_step[policies.person[death_rows]] == policies.exit_q[death_rows]).all()
    # every simulated death who held cover when they died has exactly one death row (stub: one policy each)
    covered = np.zeros(len(died_step), dtype=bool)
    for k in np.unique(died_step[died_step >= 0]):
        at_k = died_step == k
        held = (policies.entry_q <= k) & ((policies.exit_q > k) | (policies.exit_q == -1) | death_rows)
        covered[policies.person[held & at_k[policies.person]]] = True
    assert set(policies.person[death_rows]) == set(np.flatnonzero(covered))
    assert death_rows.sum() == covered.sum()


def test_export_columns_are_exactly_the_allow_list(book):
    policies, _, _ = book
    out = export_policies(policies, insurer=0)
    assert tuple(out) == EXPORT_COLUMNS
    assert not {"frailty", "propensity", "q_true"} & set(out)
    assert all(len(v) == len(policies) for v in out.values())
    assert len(export_policies(policies, insurer=3)["policy"]) == 0  # nobody else's records
    out["exit_q"][:] = 99  # a copy: editing the export can't change the book
    assert (policies.exit_q != 99).any()


def test_a_person_can_hold_two_policies_and_both_pay_when_they_die():
    p = Policies.empty()
    p.add(person=[0, 0, 1], insurer=0, channel=0, entry_q=0, entry_age=40.0, sex=0, term_q=40, sum_insured=1.0)
    assert list(p.count_by_person(3)) == [2, 1, 0]  # derived, not stored
    assert p.close_deaths(np.array([True, False, False]), 2) == 2
    assert list(p.count_by_person(3)) == [0, 1, 0]
    assert (p.exit_reason[:2] == EXIT_REASONS["death"]).all() and (p.exit_q[:2] == 2).all()


def test_add_rejects_missing_columns():
    with pytest.raises(ValueError):
        Policies.empty().add(person=[0])


def test_same_seed_same_book():
    def run():
        return run_stub_book(plain_people(5_000, 3), plain_model(), 6, seed=9)[0]
    a, b = run(), run()
    assert all(np.array_equal(getattr(a, c), getattr(b, c)) for c in POLICY_DTYPES)


def test_selection_factor_fades_and_picks_the_strongest_cut():
    from deathstrain.policies import SelectionAssumptions, selection_factor

    sel = SelectionAssumptions()
    pol = Policies.empty()
    pol.add(person=[0, 1, 2, 2], insurer=0, channel=[0, 1, 0, 1], entry_q=[0, 0, 0, 4], entry_age=40.0,
            sex=0, term_q=40, sum_insured=1.0)
    m0 = selection_factor(4, pol, 0, 0.25, sel)
    assert m0[0] == pytest.approx(0.90) and m0[1] == pytest.approx(0.70) and m0[3] == 1.0
    assert m0[2] == pytest.approx(0.90)  # the second policy has not started yet
    m8 = selection_factor(4, pol, 8, 0.25, sel)  # two years in: cut has faded to exp(-1)
    assert m8[0] == pytest.approx(1 - 0.10 * np.exp(-1)) and m8[1] == pytest.approx(1 - 0.30 * np.exp(-1))
    assert m8[2] == pytest.approx(1 - 0.30 * np.exp(-0.5))  # direct policy, 1 year old, is the stronger cut
