"""Tests for engine/deathstrain/state.py.

Claude-written draft (12 Dec 2026) to Devon's design, reviewed by Devon.
Logged in docs/AUTHORSHIP.md. No actuarial oracle values here: these check
structure (dtypes, memory, validation) and that the random streams replay.
"""

from dataclasses import FrozenInstanceError

import numpy as np
import pytest

from deathstrain.state import (
    PEOPLE_DTYPES,
    STREAMS,
    GameConfig,
    People,
    Person,
    assumptions,
    rng_for,
)
from deathstrain.tables import LifeTable


def tiny_table():
    return LifeTable(qx_table=np.array([0.1, 0.2, 1.0]), ages=np.array([0, 1, 2]), name="tiny")


# --- GameConfig --------------------------------------------------------------


def test_config_defaults():
    c = GameConfig()
    assert c.province == "Gauteng"
    assert c.n_lives == 500_000
    assert c.dt == 0.25
    assert c.horizon_years == 20
    assert c.steps_per_year == 4
    assert c.n_steps == 80


def test_config_yearly_steps():
    c = GameConfig(dt=1, horizon_years=40)
    assert c.steps_per_year == 1
    assert c.n_steps == 40


@pytest.mark.parametrize("dt", [0.3, 0.5, 0, -1, 2, True, "1"])
def test_config_rejects_bad_dt(dt):
    with pytest.raises(ValueError, match="dt"):
        GameConfig(dt=dt)


@pytest.mark.parametrize("years", [0, 41, -5, 20.5, True])
def test_config_rejects_bad_horizon(years):
    with pytest.raises(ValueError, match="horizon_years"):
        GameConfig(horizon_years=years)


@pytest.mark.parametrize("n", [0, -1, 1.5, True])
def test_config_rejects_bad_n_lives(n):
    with pytest.raises(ValueError, match="n_lives"):
        GameConfig(n_lives=n)


def test_config_rejects_empty_province():
    with pytest.raises(ValueError, match="province"):
        GameConfig(province="  ")


def test_config_rejects_non_table():
    with pytest.raises(ValueError, match="LifeTable"):
        GameConfig(tables={"bad": [0.1, 0.2]})


def test_config_is_frozen_and_tables_read_only():
    c = GameConfig(tables={"tiny": tiny_table()})
    with pytest.raises(FrozenInstanceError):
        c.dt = 1
    with pytest.raises(TypeError):
        c.tables["other"] = tiny_table()
    assert c.tables["tiny"].name == "tiny"


def test_config_has_no_assumptions_yet():
    # Grows as modules add A- tagged fields; update this test when they do.
    assert assumptions(GameConfig()) == []


# --- People ------------------------------------------------------------------


def test_empty_people_dtypes_and_fill():
    p = People.empty(3)
    assert len(p) == 3
    for name, dtype in PEOPLE_DTYPES.items():
        assert getattr(p, name).dtype == dtype
    assert np.isnan(p.birth_time).all()
    assert not p.alive.any()
    assert (p.policy_id == -1).all()
    assert (p.frailty == 1).all()


def test_memory_per_life_under_100_bytes():
    n = 500_000
    p = People.empty(n)
    assert p.nbytes / n < 100
    assert p.nbytes / n == 16  # current plan; change if columns are added


def test_wrong_dtype_rejected():
    cols = {name: np.zeros(2, dtype=dt) for name, dt in PEOPLE_DTYPES.items()}
    cols["sex"] = np.zeros(2, dtype=np.int64)
    with pytest.raises(TypeError, match="sex"):
        People(**cols)


def test_unequal_lengths_rejected():
    cols = {name: np.zeros(2, dtype=dt) for name, dt in PEOPLE_DTYPES.items()}
    cols["alive"] = np.zeros(3, dtype=np.bool_)
    with pytest.raises(ValueError, match="alive"):
        People(**cols)


def test_age_is_t_minus_birth_time():
    p = People.empty(2)
    p.birth_time[:] = [-30.5, -18.0]
    assert np.allclose(p.age(0), [30.5, 18.0])
    assert np.allclose(p.age(2.25), [32.75, 20.25])


def test_append_keeps_dtypes_and_indices():
    p = People.empty(2)
    p.birth_time[:] = [-40.0, -50.0]
    cohort = People.empty(3)
    cohort.birth_time[:] = [-18.0, -18.5, -18.9]
    p.append(cohort)
    assert len(p) == 5
    assert p.birth_time[0] == np.float32(-40.0)  # old people keep their slot
    assert p.birth_time[2] == np.float32(-18.0)
    for name, dtype in PEOPLE_DTYPES.items():
        assert getattr(p, name).dtype == dtype


def test_person_snapshot():
    p = People.empty(2)
    p.birth_time[1] = -35.0
    p.sex[1] = 1
    p.alive[1] = True
    me = p.person(1)
    assert isinstance(me, Person)
    assert me.index == 1 and me.sex == 1 and me.alive is True
    assert me.age(5.0) == pytest.approx(40.0)
    assert p.person(-1) == me
    with pytest.raises(FrozenInstanceError):
        me.alive = False
    with pytest.raises(IndexError):
        p.person(2)


# --- Random streams ----------------------------------------------------------


def test_same_inputs_same_draws():
    a = rng_for(123, 5, "deaths").random(1000)
    b = rng_for(123, 5, "deaths").random(1000)
    assert np.array_equal(a, b)


@pytest.mark.parametrize(
    "other",
    [(124, 5, "deaths"), (123, 6, "deaths"), (123, 5, "lapses")],
)
def test_changing_seed_step_or_stream_changes_draws(other):
    a = rng_for(123, 5, "deaths").random(1000)
    b = rng_for(*other).random(1000)
    assert not np.array_equal(a, b)


def test_streams_are_independent_of_each_other():
    # Using the lapses stream (any amount) must not change the deaths draws.
    before = rng_for(7, 3, "deaths").random(100)
    rng_for(7, 3, "lapses").random(10_000)
    after = rng_for(7, 3, "deaths").random(100)
    assert np.array_equal(before, after)


def test_stream_ids_are_fixed():
    # Renumbering breaks replay of old seeds. Only add new streams at the end.
    assert dict(STREAMS) == {"population": 0, "deaths": 1, "lapses": 2, "demand": 3}


@pytest.mark.parametrize(
    "args, word",
    [((-1, 0, "deaths"), "seed"), ((1, -1, "deaths"), "step"), ((1, 0, "weather"), "stream"),
     ((1.5, 0, "deaths"), "seed")],
)
def test_rng_for_rejects_bad_inputs(args, word):
    with pytest.raises(ValueError, match=word):
        rng_for(*args)
