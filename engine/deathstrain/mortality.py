"""True (hidden) mortality: who dies each step.

Claude-assisted (12 Dec 2026): written to Devon's design in the "Build mortality.py"
thread. Logged in docs/AUTHORSHIP.md.

Plan, built in pieces:
  1. MortalityAssumptions: the multiplier values, each with an A- ID   (done, PR 30)
  2. combined trait multiplier, normalised to average 1 by age band and sex   (done)
  3. province multiplier M_prov (ages 18+ only), bisected so e0 hits the Gauteng target   (done)
  4. draw_deaths: q_i = 1 - (1 - q_base)^M_i, with q_base from tables.hqu
"""

from dataclasses import dataclass

import numpy as np

from deathstrain.population import (
    CONDITION_ORDER,
    N_AGE_BANDS,
    N_BMI,
    N_INCOME,
    N_OCCUPATION,
    N_SEXES,
    trait_age_band,
)
from deathstrain.state import CONDITION_FLAGS, People, assumption
from deathstrain.tables import LifeTable, e_complete

# Every value below is an ASSUMPTION chosen by Devon (12 Dec 2026), not data.
# Tuples are indexed like the People codes minus 1 (income_band 1 is index 0).
# Age-band tuples follow population.TRAIT_AGE_BAND_STARTS: 18-24, 25-34, ..., 65-74, 75+.


@dataclass(frozen=True)
class MortalityAssumptions:
    """The relative-risk multipliers on the WPP base mortality.

    Each multiplier is later normalised to average 1 by age band and sex, so these
    numbers only set how risk is spread between people, not the overall level.
    """

    income: tuple = assumption(
        (1.5, 1.2, 1.0, 0.7, 0.5), "A-MORT-INC",
        "Relative mortality by income band 1 to 5 (top band 30-50% of the bottom, spec 3)",
    )
    smoker_ratio: tuple = assumption(
        (1.8, 1.9, 1.9, 1.8, 1.6, 1.45, 1.3), "A-MORT-SMK",
        "Smoker / non-smoker ratio R_x by age band, before the hidden gap",
    )
    smoker_gap: float = assumption(
        1.2, "A-MORT-SMKGAP",
        "Hidden factor delta: smoker multiplier = 1 + delta (R_x - 1), so truth differs from any basis",
    )
    bmi: tuple = assumption(
        (1.4, 1.0, 0.95, 1.15, 1.5), "A-MORT-BMI",
        "Relative mortality by BMI band (<18.5, 18.5-25, 25-30, 30-35, 35+)",
    )
    conditions: tuple = assumption(
        (1.8, 1.3, 2.2, 1.6), "A-MORT-COND",
        "Relative mortality per condition (diabetes, hypertension, heart disease, cancer history); several multiply",
    )
    hiv: float = assumption(
        2.5, "A-MORT-HIV",
        "Relative mortality for HIV positive (most are on ART in Gauteng, so well below untreated)",
    )
    occupation: tuple = assumption(
        (0.9, 1.0, 1.1, 1.3), "A-MORT-OCC",
        "Relative mortality by occupation class 1 (office) to 4 (hazardous)",
    )
    age_taper: tuple = assumption(
        (1.0, 1.0, 1.0, 1.0, 1.0, 0.7, 0.4), "A-MORT-TAPER",
        "By age band: share of each excess (M - 1) kept; relative risks fade in old age",
    )

    def __post_init__(self) -> None:
        sizes = {
            "income": N_INCOME,
            "smoker_ratio": N_AGE_BANDS,
            "bmi": N_BMI,
            "conditions": len(CONDITION_ORDER),
            "occupation": N_OCCUPATION,
            "age_taper": N_AGE_BANDS,
        }
        for name, size in sizes.items():
            value = getattr(self, name)
            if len(value) != size:
                raise ValueError(f"MortalityAssumptions.{name} needs {size} values, got {len(value)}")
            if not all(isinstance(v, (int, float)) and v > 0 for v in value):
                raise ValueError(f"MortalityAssumptions.{name} values must be numbers above 0, got {value!r}")
        if not self.smoker_gap > 0:
            raise ValueError(f"smoker_gap must be above 0, got {self.smoker_gap!r}")
        if not self.hiv > 0:
            raise ValueError(f"hiv must be above 0, got {self.hiv!r}")
        if not all(0 <= v <= 1 for v in self.age_taper):
            raise ValueError(f"age_taper values must be from 0 to 1, got {self.age_taper!r}")


# ---------------------------------------------------------------------------
# Part 2: the combined trait multiplier
# Claude-assisted (12 Dec 2026): written to Devon's design in the "Build mortality.py" thread.
# ---------------------------------------------------------------------------


def raw_multiplier(people: People, t: float, ma: MortalityAssumptions) -> np.ndarray:
    """Each person's trait multiplier before normalising: the product of the six trait factors.

    Every factor f has its excess shrunk by the age taper, 1 + taper * (f - 1), so relative
    risks fade in old age. Frailty and the province multiplier are not in here.
    """
    band = trait_age_band(people.age(t))
    taper = np.asarray(ma.age_taper, dtype=float)[band]
    smoker_r = np.asarray(ma.smoker_ratio, dtype=float)[band]

    factors = [
        np.asarray(ma.income, dtype=float)[people.income_band.astype(int) - 1],
        np.where(people.smoker, 1 + ma.smoker_gap * (smoker_r - 1), 1.0),
        np.asarray(ma.bmi, dtype=float)[people.bmi_band.astype(int) - 1],
        np.where(people.hiv, ma.hiv, 1.0),
        np.asarray(ma.occupation, dtype=float)[people.occupation_class.astype(int) - 1],
    ]
    # Conditions: several multiply, so one factor per condition flag
    for name, mult in zip(CONDITION_ORDER, ma.conditions):
        has = (people.conditions & np.uint8(CONDITION_FLAGS[name])) != 0
        factors.append(np.where(has, mult, 1.0))

    product = np.ones(len(people))
    for f in factors:
        product *= 1 + taper * (f - 1)
    return product


def normalisation(people: People, t: float, ma: MortalityAssumptions) -> np.ndarray:
    """Average raw multiplier of the living in each [age band, sex] cell (1.0 if a cell is empty).

    Compute it once on the starting population and keep it in the config, so that dividing
    by it makes the average life's trait multiplier 1 at the start.
    """
    raw = raw_multiplier(people, t, ma)
    band = trait_age_band(people.age(t))
    alive = people.alive
    norm = np.ones((N_AGE_BANDS, N_SEXES))
    for b in range(N_AGE_BANDS):
        for sex in range(N_SEXES):
            cell = alive & (band == b) & (people.sex == sex)
            if cell.any():
                norm[b, sex] = raw[cell].mean()
    return norm


def trait_multiplier(
    people: People, t: float, ma: MortalityAssumptions, norm: np.ndarray
) -> np.ndarray:
    """raw_multiplier divided by its start-of-game cell average (see normalisation)."""
    band = trait_age_band(people.age(t))
    return raw_multiplier(people, t, ma) / norm[band, people.sex.astype(int)]


# ---------------------------------------------------------------------------
# Part 3: the province multiplier
# Claude-assisted (12 Dec 2026): written to Devon's design in the "Build mortality.py" thread.
# ---------------------------------------------------------------------------


def scaled_table(table: LifeTable, multiplier: float, from_age: int = 18) -> LifeTable:
    """The table with q = 1 - (1 - q)^multiplier from from_age on; younger ages unchanged.

    Same rule as the individual death probability, so multiplier 1 gives the table back.
    """
    if not multiplier > 0:
        raise ValueError(f"multiplier must be above 0, got {multiplier!r}")
    q = table.qx_table.copy()
    adult = table.ages >= from_age
    q[adult] = 1 - (1 - q[adult]) ** multiplier  # q = 1 stays 1
    return LifeTable(qx_table=q, ages=table.ages, name=f"{table.name} x{multiplier:.4f} from {from_age}")


def calibrate_province(
    table: LifeTable,
    target_e0: float,
    from_age: int = 18,
    method: str = "cfm",
    low: float = 0.5,
    high: float = 2.0,
) -> float:
    """The multiplier M_prov on adult mortality that makes e0 of the scaled table equal target_e0.

    e0 falls as the multiplier rises, so a root inside [low, high] is found by bisection.
    Below from_age the table is left as it is (children are never simulated), so only
    adult mortality absorbs the gap to the target.
    """
    if table.ages[0] != 0:
        raise ValueError(f"{table.name}: calibration needs a table that starts at age 0")

    def e0(m: float) -> float:
        return float(e_complete(scaled_table(table, m, from_age), method)[0])

    if not (e0(high) <= target_e0 <= e0(low)):
        raise ValueError(
            f"target e0 {target_e0} is outside what multipliers from {low} to {high} give "
            f"({e0(high):.2f} to {e0(low):.2f})"
        )
    for _ in range(100):
        mid = (low + high) / 2
        if e0(mid) > target_e0:
            low = mid  # still too long-lived: raise the multiplier
        else:
            high = mid
        if high - low < 1e-10:
            break
    return (low + high) / 2
