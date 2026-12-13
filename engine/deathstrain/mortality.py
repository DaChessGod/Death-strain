"""True (hidden) mortality: who dies each step.

Claude-assisted (12 Dec 2026): written to Devon's design in the "Build mortality.py"
thread. Logged in docs/AUTHORSHIP.md.

Plan, built in pieces:
  1. MortalityAssumptions: the multiplier values, each with an A- ID   (done, PR 30)
  2. combined trait multiplier, normalised to average 1 by age band and sex   (done)
  3. province multiplier M_prov (ages 18+ only), bisected so e0 hits the Gauteng target   (done)
  4. draw_deaths: q_i = 1 - (1 - q_base)^M_i, with q_base from tables.hqu   (done)
"""

from dataclasses import dataclass, field, replace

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
from deathstrain.tables import LifeTable, e_complete, hqu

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
        (1.4, 1.15, 1.0, 0.8, 0.65), "A-MORT-INC",
        "Relative mortality by income band 1 to 5 (softened 12 Dec: top band about 46% of the bottom before HIV and smoking add on)",
    )
    smoker_ratio: tuple = assumption(
        (1.8, 1.9, 1.9, 1.8, 1.65, 1.5, 1.4), "A-MORT-SMK",
        "Smoker / non-smoker ratio R_x by age band, before the hidden gap (already age-graded, so not tapered)",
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
    taper_from_age: float = assumption(
        60.0, "A-MORT-TAPERFROM", "Exact age from which relative risks start to fade (share of each excess kept falls from 1)"
    )
    taper_to_age: float = assumption(
        85.0, "A-MORT-TAPERTO", "Exact age by which the share of each excess kept has fallen to the floor"
    )
    taper_floor: float = assumption(
        0.4, "A-MORT-TAPER", "Share of each excess (M - 1) kept from the end age on; falls in a straight line from 1"
    )

    def __post_init__(self) -> None:
        sizes = {
            "income": N_INCOME,
            "smoker_ratio": N_AGE_BANDS,
            "bmi": N_BMI,
            "conditions": len(CONDITION_ORDER),
            "occupation": N_OCCUPATION,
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
        if not 0 <= self.taper_floor <= 1:
            raise ValueError(f"taper_floor must be from 0 to 1, got {self.taper_floor!r}")
        if not 0 < self.taper_from_age < self.taper_to_age:
            raise ValueError(
                f"need 0 < taper_from_age < taper_to_age, got {self.taper_from_age!r} and {self.taper_to_age!r}"
            )


# ---------------------------------------------------------------------------
# Part 2: the combined trait multiplier
# Claude-assisted (12 Dec 2026): written to Devon's design in the "Build mortality.py" thread.
# ---------------------------------------------------------------------------


# Normalisation cells: the trait bands up to 75, then 5-year cells above. The taper changes
# with exact age, so a wide 75+ cell (dominated by 75-84) would leave 90-year-olds with an
# average multiplier well below 1.
NORM_AGE_STARTS = np.array([18, 25, 35, 45, 55, 65, 75, 80, 85, 90, 95], dtype=np.float32)
N_NORM_BANDS = NORM_AGE_STARTS.size


def norm_age_band(age: np.ndarray) -> np.ndarray:
    """Index (0 to 10) of each person's normalisation cell, from their exact age."""
    return np.maximum(np.searchsorted(NORM_AGE_STARTS, age, side="right") - 1, 0)


def taper(age: np.ndarray, ma: MortalityAssumptions) -> np.ndarray:
    """Share of each excess (M - 1) kept at each exact age: 1 up to taper_from_age, then a
    straight line down to taper_floor at taper_to_age, and the floor after that."""
    span = ma.taper_to_age - ma.taper_from_age
    return np.clip(1 - (1 - ma.taper_floor) * (np.asarray(age, dtype=float) - ma.taper_from_age) / span, ma.taper_floor, 1.0)


def raw_multiplier(people: People, t: float, ma: MortalityAssumptions) -> np.ndarray:
    """Each person's trait multiplier before normalising: the product of the six trait factors.

    Every factor f except smoking has its excess shrunk by the age taper, 1 + taper * (f - 1),
    so relative risks fade smoothly in old age. The smoker ratio is already graded by age
    band, so it is left out of the taper. Frailty and the province multiplier are not in here.
    """
    band = trait_age_band(people.age(t))
    shrink = taper(people.age(t), ma)
    smoker_r = np.asarray(ma.smoker_ratio, dtype=float)[band]

    factors = [
        np.asarray(ma.income, dtype=float)[people.income_band.astype(int) - 1],
        np.asarray(ma.bmi, dtype=float)[people.bmi_band.astype(int) - 1],
        np.where(people.hiv, ma.hiv, 1.0),
        np.asarray(ma.occupation, dtype=float)[people.occupation_class.astype(int) - 1],
    ]
    # Conditions: several multiply, so one factor per condition flag
    for name, mult in zip(CONDITION_ORDER, ma.conditions):
        has = (people.conditions & np.uint8(CONDITION_FLAGS[name])) != 0
        factors.append(np.where(has, mult, 1.0))

    product = np.where(people.smoker, 1 + ma.smoker_gap * (smoker_r - 1), 1.0)  # not tapered
    for f in factors:
        product *= 1 + shrink * (f - 1)
    return product


def normalisation(people: People, t: float, ma: MortalityAssumptions) -> np.ndarray:
    """Average raw multiplier of the living in each [normalisation age cell, sex] (see NORM_AGE_STARTS) (1.0 if a cell is empty).

    Computed on the starting population, and again once a game year (MortalityModel.renormalised),
    so that dividing by it keeps the average life's trait multiplier at 1.
    """
    raw = raw_multiplier(people, t, ma)
    band = norm_age_band(people.age(t))
    alive = people.alive
    norm = np.ones((N_NORM_BANDS, N_SEXES))
    for b in range(N_NORM_BANDS):
        for sex in range(N_SEXES):
            cell = alive & (band == b) & (people.sex == sex)
            if cell.any():
                norm[b, sex] = raw[cell].mean()
    return norm


def trait_multiplier(
    people: People, t: float, ma: MortalityAssumptions, norm: np.ndarray
) -> np.ndarray:
    """raw_multiplier divided by its start-of-game cell average (see normalisation)."""
    key = (id(people), len(people), float(t), id(norm), id(ma))
    hit = _TRAIT_CACHE.get("k")
    if hit is not None and hit[0] == key:
        return hit[1]
    band = norm_age_band(people.age(t))
    out = raw_multiplier(people, t, ma) / norm[band, people.sex.astype(int)]
    _TRAIT_CACHE["k"] = (key, out)
    return out


_TRAIT_CACHE: dict = {}


def clear_trait_cache() -> None:
    """Forget the memoised trait multiplier. Call whenever a trait changes in place."""
    _TRAIT_CACHE.clear()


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


# ---------------------------------------------------------------------------
# Part 4: who dies this step
# Claude-assisted (12 Dec 2026): written to Devon's design in the "Build mortality.py" thread.
# ---------------------------------------------------------------------------


def death_probabilities(
    people: People,
    t: float,
    dt: float,
    tables: tuple,
    province: tuple,
    ma: MortalityAssumptions,
    norm: np.ndarray,
    selection: np.ndarray | None = None,
) -> np.ndarray:
    """Chance that each person dies between t and t + dt: q_i = 1 - (1 - q_base)^M_i.

    tables and province are (male, female): the WPP table and the province multiplier of each
    sex. M_i = trait multiplier x province multiplier x frailty (x selection when given).
    The result has one value per slot; blank slots and the dead get 0.
    """
    n = len(people)
    in_play = people.alive
    key = (id(people), n, float(t), float(dt), id(norm), id(ma), id(tables), tuple(province), int(in_play.sum()))
    hit = _TRAIT_CACHE.get("dp")
    if hit is not None and hit[0] == key:
        q_base, base_m = hit[1], hit[2]
    else:
        exact_age = people.age(t).astype(float)
        q_base = np.zeros(n)
        base_m = np.zeros(n)
        traits = trait_multiplier(people, t, ma, norm)
        for sex in range(N_SEXES):
            cell = in_play & (people.sex == sex)
            if cell.any():
                q_base[cell] = hqu(tables[sex], exact_age[cell], dt, "cfm")
                base_m[cell] = traits[cell] * province[sex] * people.frailty[cell].astype(float)
        _TRAIT_CACHE["dp"] = (key, q_base, base_m)
    # Selection is the last factor, so a call with and without it share everything else, bit for bit.
    m = base_m if selection is None else base_m * np.asarray(selection, dtype=float)
    return np.where(in_play, 1 - (1 - q_base) ** m, 0.0)


def draw_deaths(
    people: People,
    t: float,
    dt: float,
    rng: np.random.Generator,
    tables: tuple,
    province: tuple,
    ma: MortalityAssumptions,
    norm: np.ndarray,
    selection: np.ndarray | None = None,
) -> tuple[np.ndarray, float]:
    """Draw this step's deaths for everyone alive, in one go, and mark them dead.

    Returns (died, expected): died is a True/False array with one entry per slot, expected is
    the sum of the death probabilities (the mean number of deaths). One random number is drawn
    per slot, so a person's draw does not change when new people are appended to the arrays.
    """
    q = death_probabilities(people, t, dt, tables, province, ma, norm, selection)
    died = people.alive & (rng.random(len(people)) < q)
    people.alive[died] = False
    return died, float(q.sum())


# ---------------------------------------------------------------------------
# Part 5: everything fixed at the start of the game, in one place
# Claude-assisted (12 Dec 2026): written at Devon's request, in the "Build mortality.py" thread.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MortalityModel:
    """What the deaths step needs, computed when the game starts (norm is refreshed yearly).

    tables and province are (male, female). norm is the normalisation table from the
    starting population (see normalisation). Build it with build_mortality_model.
    """

    tables: tuple
    province: tuple
    ma: MortalityAssumptions
    norm: np.ndarray = field(repr=False)

    def probabilities(self, people: People, t: float, dt: float, selection: np.ndarray | None = None) -> np.ndarray:
        return death_probabilities(people, t, dt, self.tables, self.province, self.ma, self.norm, selection)

    def draw_deaths(
        self, people: People, t: float, dt: float, rng: np.random.Generator, selection: np.ndarray | None = None
    ) -> tuple[np.ndarray, float]:
        return draw_deaths(people, t, dt, rng, self.tables, self.province, self.ma, self.norm, selection)

    def renormalised(self, people: People, t: float) -> "MortalityModel":
        """A copy with norm recomputed on the people now alive (call once a game year).

        Backstop for the drift that trait progression doesn't fully remove. Use the WHOLE
        population, never one company's book. Relative risks between people don't change.
        """
        return replace(self, norm=normalisation(people, t, self.ma))


def build_mortality_model(
    start_people: People,
    tables: tuple,
    e0_targets: tuple,
    ma: MortalityAssumptions | None = None,
    t: float = 0.0,
) -> MortalityModel:
    """Calibrate the province multipliers to e0_targets (male, female) and normalise the
    trait multipliers on the starting population. Call once, at the start of the game."""
    ma = MortalityAssumptions() if ma is None else ma
    province = tuple(calibrate_province(tab, target) for tab, target in zip(tables, e0_targets))
    return MortalityModel(tables, province, ma, normalisation(start_people, t, ma))
