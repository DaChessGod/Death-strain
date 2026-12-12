"""Tests for engine/deathstrain/state.py.

Claude-assisted draft (12 Dec 2026), reviewed by Devon. Logged in docs/AUTHORSHIP.md.
Structural tests: no actuarial oracle values in this file.
"""

from dataclasses import FrozenInstanceError, dataclass

import numpy as np
import pytest

from datetime import date, datetime

from deathstrain.state import (
    CONDITION_FLAGS,
    EMPTY_VALUES,
    HIDDEN_COLUMNS,
    PEOPLE_DTYPES,
    STREAMS,
    UNDERWRITING_COLUMNS,
    GameConfig,
    birth_date,
    date_at,
    People,
    Person,
    assumption,
    assumptions,
    rng_for,
)
from deathstrain.tables import LifeTable


def tiny_table():
    return LifeTable(qx_table=np.array([0.1, 0.2, 1.0]), ages=np.array([0, 1, 2]), name="tiny")


# --- Part 1: GameConfig ------------------------------------------------------


def test_config_defaults():
    c = GameConfig()
    assert c.province == "Gauteng"
    assert c.n_lives == 500_000
    assert c.dt == 0.25
    assert c.horizon_years == 20
    assert c.tables == {}
    assert c.start_date == date(2026, 1, 1)


def test_quarterly_steps():
    c = GameConfig(dt=0.25, horizon_years=20)
    assert c.steps_per_year == 4
    assert c.n_steps == 80


def test_yearly_steps():
    c = GameConfig(dt=1, horizon_years=40)
    assert c.steps_per_year == 1
    assert c.n_steps == 40


@pytest.mark.parametrize("dt", [0.3, 0.5, 0, -1, 2, True, "1"])
def test_bad_dt_refused(dt):
    with pytest.raises(ValueError, match="dt"):
        GameConfig(dt=dt)


@pytest.mark.parametrize("years", [0, 41, -5, 20.5, True])
def test_bad_horizon_refused(years):
    with pytest.raises(ValueError, match="horizon_years"):
        GameConfig(horizon_years=years)


@pytest.mark.parametrize("n", [0, -1, 1.5, True])
def test_bad_n_lives_refused(n):
    with pytest.raises(ValueError, match="n_lives"):
        GameConfig(n_lives=n)


def test_empty_province_refused():
    with pytest.raises(ValueError, match="province"):
        GameConfig(province="  ")


def test_tables_must_be_life_tables():
    c = GameConfig(tables={"tiny": tiny_table()})
    assert c.tables["tiny"].name == "tiny"
    with pytest.raises(ValueError, match="LifeTable"):
        GameConfig(tables={"bad": [0.1, 0.2]})


def test_config_is_frozen():
    c = GameConfig()
    with pytest.raises(FrozenInstanceError):
        c.dt = 1


# --- Part 2: A- tagged assumptions -------------------------------------------


@dataclass(frozen=True)
class ToyConfig:
    # A made-up config: two tagged assumptions and one plain setting.
    n_lives: int = 10
    frailty_variance: float = assumption(0.2, "A-FRA", "Variance of gamma frailty")
    smoker_share: float = assumption(0.15, "A-SMK", "Share of smokers")


def test_tagged_field_behaves_normally():
    assert ToyConfig().frailty_variance == 0.2
    assert ToyConfig(frailty_variance=0.5).frailty_variance == 0.5


def test_assumptions_lists_only_tagged_fields_in_order():
    listed = assumptions(ToyConfig(smoker_share=0.2))
    assert listed == [
        {"a_id": "A-FRA", "name": "frailty_variance", "value": 0.2,
         "description": "Variance of gamma frailty"},
        {"a_id": "A-SMK", "name": "smoker_share", "value": 0.2,
         "description": "Share of smokers"},
    ]


def test_game_config_has_no_assumptions_yet():
    # Update when population.py adds the first tagged field.
    assert assumptions(GameConfig()) == []


@pytest.mark.parametrize("bad_id", ["FRA", "a-fra", "", 5])
def test_assumption_id_must_start_with_A(bad_id):
    with pytest.raises(ValueError, match="A-"):
        assumption(0.2, bad_id, "x")


# --- Part 3: People ----------------------------------------------------------


def columns_of_length(n):
    """A dict of valid zero columns, for building People by hand in tests."""
    return {name: np.zeros(n, dtype=dtype) for name, dtype in PEOPLE_DTYPES.items()}


def test_empty_has_right_dtypes_and_fill_values():
    p = People.empty(3)
    assert len(p) == 3
    for name, dtype in PEOPLE_DTYPES.items():
        col = getattr(p, name)
        assert col.dtype == dtype
        if name == "birth_time":
            assert np.isnan(col).all()
        else:
            assert (col == EMPTY_VALUES[name]).all()


def test_empty_zero_people():
    assert len(People.empty(0)) == 0


@pytest.mark.parametrize("n", [-1, 2.5, True])
def test_empty_refuses_bad_n(n):
    with pytest.raises(ValueError, match="n must"):
        People.empty(n)


def test_memory_per_life():
    n = 500_000
    p = People.empty(n)
    assert p.nbytes / n < 100
    assert p.nbytes / n == 27  # current column list; update if columns change


def test_wrong_dtype_refused():
    cols = columns_of_length(2)
    cols["sex"] = np.zeros(2, dtype=np.int64)
    with pytest.raises(TypeError, match="sex"):
        People(**cols)


def test_non_array_refused():
    cols = columns_of_length(2)
    cols["alive"] = [True, False]
    with pytest.raises(TypeError, match="alive"):
        People(**cols)


def test_2d_column_refused():
    cols = columns_of_length(2)
    cols["frailty"] = np.zeros((2, 1), dtype=np.float32)
    with pytest.raises(ValueError, match="frailty"):
        People(**cols)


def test_unequal_lengths_refused():
    cols = columns_of_length(2)
    cols["policy_id"] = np.zeros(3, dtype=np.int32)
    with pytest.raises(ValueError, match="policy_id"):
        People(**cols)


def test_age_is_t_minus_birth_time():
    p = People.empty(2)
    p.birth_time[:] = [-30.5, -18.0]
    assert np.allclose(p.age(0), [30.5, 18.0])
    assert np.allclose(p.age(2.25), [32.75, 20.25])


def test_append_adds_to_the_end():
    p = People.empty(2)
    p.birth_time[:] = [-40.0, -50.0]
    p.alive[:] = True
    cohort = People.empty(3)
    cohort.birth_time[:] = [-18.0, -18.5, -18.9]
    p.append(cohort)
    assert len(p) == 5
    assert np.array_equal(p.birth_time[:2], np.float32([-40.0, -50.0]))  # old rows unchanged
    assert p.alive[:2].all() and not p.alive[2:].any()
    assert np.array_equal(p.birth_time[2:], np.float32([-18.0, -18.5, -18.9]))
    for name, dtype in PEOPLE_DTYPES.items():
        assert getattr(p, name).dtype == dtype


def test_hidden_and_underwriting_columns_are_real_and_separate():
    assert set(HIDDEN_COLUMNS) <= set(PEOPLE_DTYPES)
    assert set(UNDERWRITING_COLUMNS) <= set(PEOPLE_DTYPES)
    assert not set(HIDDEN_COLUMNS) & set(UNDERWRITING_COLUMNS)


def test_condition_flags_are_distinct_single_bits_that_fit_uint8():
    values = list(CONDITION_FLAGS.values())
    assert len(set(values)) == len(values)
    for v in values:
        assert v > 0 and v & (v - 1) == 0  # exactly one bit set
        assert v <= 128


def test_conditions_combine_and_test_by_bit():
    p = People.empty(3)
    p.conditions[0] = CONDITION_FLAGS["diabetes"] | CONDITION_FLAGS["hypertension"]
    p.conditions[1] = CONDITION_FLAGS["heart_disease"]
    diabetic = (p.conditions & CONDITION_FLAGS["diabetes"]) != 0
    assert diabetic.tolist() == [True, False, False]
    assert p.conditions.dtype == np.uint8


def test_dataclass_fields_match_dtype_list():
    # The People fields and PEOPLE_DTYPES must list the same columns in the same order.
    from dataclasses import fields as dc_fields
    assert [f.name for f in dc_fields(People)] == list(PEOPLE_DTYPES)
    assert list(EMPTY_VALUES) == list(PEOPLE_DTYPES)



# --- validate_values ---------------------------------------------------------


def valid_people(n=3):
    """n set-up people with valid values everywhere, aged 30 at t = 0."""
    p = People.empty(n)
    p.birth_time[:] = -30.0
    p.income_band[:] = 3
    p.bmi_band[:] = 2
    p.occupation_class[:] = 1
    p.education[:] = 3
    p.alive[:] = True
    return p


def test_valid_people_pass():
    valid_people().validate_values(t=0)


def test_blank_rows_are_skipped():
    p = valid_people(2)
    p.append(People.empty(3))  # blank: band 0, NaN birth_time, not alive
    p.validate_values(t=0)


@pytest.mark.parametrize(
    "column, value, rule",
    [
        ("sex", 2, "sex"),
        ("income_band", 7, "income_band"),
        ("income_band", 0, "income_band"),
        ("bmi_band", 6, "bmi_band"),
        ("occupation_class", 5, "occupation_class"),
        ("education", 0, "education"),
        ("conditions", 16, "conditions"),
        ("frailty", -0.3, "frailty"),
        ("frailty", 0.0, "frailty"),
        ("frailty", np.inf, "frailty"),
        ("propensity", np.nan, "propensity"),
        ("policy_id", -2, "policy_id"),
    ],
)
def test_each_bad_value_is_caught(column, value, rule):
    p = valid_people()
    getattr(p, column)[1] = value
    with pytest.raises(ValueError, match=rule) as err:
        p.validate_values(t=0)
    assert "1 people (first at index 1)" in str(err.value)


def test_under_18_is_caught_at_time_t():
    p = valid_people()
    p.birth_time[2] = -17.5  # 17.5 at t = 0, 18.5 at t = 1
    with pytest.raises(ValueError, match="age"):
        p.validate_values(t=0)
    p.validate_values(t=1)


def test_known_condition_bits_are_fine():
    p = valid_people()
    p.conditions[:] = sum(CONDITION_FLAGS.values())
    p.validate_values(t=0)


def test_alive_blank_row_is_caught():
    p = valid_people(2)
    p.append(People.empty(1))
    p.alive[2] = True
    with pytest.raises(ValueError, match="blank rows"):
        p.validate_values(t=0)


def test_all_problems_reported_together():
    p = valid_people()
    p.sex[0] = 3
    p.income_band[:] = 9
    with pytest.raises(ValueError) as err:
        p.validate_values(t=0)
    msg = str(err.value)
    assert "sex must be 0 or 1: 1 people (first at index 0)" in msg
    assert "income_band must be 1 to 5: 3 people (first at index 0)" in msg


# --- Part 4: Person snapshot -------------------------------------------------


def test_person_matches_the_arrays():
    p = People.empty(3)
    p.birth_time[1] = -35.0
    p.sex[1] = 1
    p.alive[1] = True
    p.policy_id[1] = 7
    p.conditions[1] = CONDITION_FLAGS["diabetes"] | CONDITION_FLAGS["heart_disease"]
    me = p.person(1)
    assert isinstance(me, Person)
    assert me.index == 1
    assert me.sex == 1 and me.alive is True and me.policy_id == 7
    assert type(me.sex) is int and type(me.alive) is bool  # plain Python, not numpy
    assert me.age(5.0) == pytest.approx(40.0)
    assert me.has_condition("diabetes") and me.has_condition("heart_disease")
    assert not me.has_condition("hypertension")


def test_person_negative_index_counts_from_the_end():
    p = People.empty(3)
    p.birth_time[:] = [-20.0, -30.0, -40.0]  # NaN != NaN, so blanks never compare equal
    assert p.person(-1) == p.person(2)
    assert p.person(-1).index == 2


def test_person_is_read_only_and_separate_from_people():
    p = People.empty(2)
    me = p.person(0)
    with pytest.raises(FrozenInstanceError):
        me.alive = True
    p.alive[0] = True
    assert me.alive is False  # a snapshot: later changes to People don't reach it


@pytest.mark.parametrize("i", [2, -3, 100])
def test_person_out_of_range(i):
    with pytest.raises(IndexError):
        People.empty(2).person(i)


@pytest.mark.parametrize("i", [1.0, True, "0"])
def test_person_index_must_be_whole_number(i):
    with pytest.raises(TypeError):
        People.empty(2).person(i)


def test_person_fields_match_people_columns():
    from dataclasses import fields as dc_fields
    assert [f.name for f in dc_fields(Person)] == ["index", *PEOPLE_DTYPES]


# --- Part 5: random streams --------------------------------------------------


def test_same_inputs_give_same_draws():
    a = rng_for(123, 5, "deaths").random(1000)
    b = rng_for(123, 5, "deaths").random(1000)
    assert np.array_equal(a, b)


@pytest.mark.parametrize(
    "other",
    [(124, 5, "deaths"), (123, 6, "deaths"), (123, 5, "lapses")],
    ids=["other seed", "other step", "other stream"],
)
def test_changing_any_input_changes_draws(other):
    a = rng_for(123, 5, "deaths").random(1000)
    b = rng_for(*other).random(1000)
    assert not np.array_equal(a, b)


def test_using_one_stream_does_not_affect_another():
    before = rng_for(7, 3, "deaths").random(100)
    rng_for(7, 3, "lapses").random(10_000)  # use lots of lapse numbers
    after = rng_for(7, 3, "deaths").random(100)
    assert np.array_equal(before, after)


def test_stream_ids_never_change():
    # Renumbering breaks replay of old games. Only add new streams at the end.
    assert STREAMS == {"population": 0, "deaths": 1, "lapses": 2, "demand": 3, "progression": 4}
    assert sorted(STREAMS.values()) == list(range(len(STREAMS)))


def test_streams_look_uniform():
    # Sanity check, not a full randomness test: mean of 100k uniforms near 1/2.
    x = rng_for(1, 0, "population").random(100_000)
    assert abs(x.mean() - 0.5) < 0.005  # about 5.5 standard errors


@pytest.mark.parametrize(
    "args, word",
    [
        ((-1, 0, "deaths"), "seed"),
        ((1.5, 0, "deaths"), "seed"),
        ((1, -1, "deaths"), "step"),
        ((1, True, "deaths"), "step"),
        ((1, 0, "weather"), "stream"),
    ],
)
def test_rng_for_refuses_bad_inputs(args, word):
    with pytest.raises(ValueError, match=word):
        rng_for(*args)


# --- Calendar dates ----------------------------------------------------------


@pytest.mark.parametrize("bad", ["2026-01-01", 2026, None, datetime(2026, 1, 1)])
def test_bad_start_date_refused(bad):
    with pytest.raises(ValueError, match="start_date"):
        GameConfig(start_date=bad)


def _person(birth_time):
    p = People.empty(1)
    p.birth_time[:] = birth_time
    return p.person(0)


def test_date_at_whole_years():
    start = date(2026, 1, 1)
    assert date_at(0, start) == start
    assert date_at(1, start) == date(2027, 1, 1)  # 365.25 days rounds to 365 here
    assert date_at(4, start) == date(2030, 1, 1)  # 4 * 365.25 = 1461 days, one leap day


def test_birth_date_a_40_year_old_at_the_start():
    # born exactly 40 years before 1 Jan 2026 -> 1 Jan 1986
    assert birth_date(_person(-40.0), date(2026, 1, 1)) == date(1986, 1, 1)


def test_birth_date_fractional():
    # 31.5 years * 365.25 = 11505.4 days, rounded to 11505 days before 1 Jan 2026
    assert birth_date(_person(-31.5), date(2026, 1, 1)) == date(1994, 7, 3)


def test_birth_date_ordering_matches_birth_time():
    start = date(2026, 1, 1)
    older, younger = _person(-50.2), _person(-30.7)
    assert birth_date(older, start) < birth_date(younger, start)


def test_birth_date_moves_with_start_date():
    p = _person(-25.0)
    assert birth_date(p, date(2030, 1, 1)).year == birth_date(p, date(2026, 1, 1)).year + 4
