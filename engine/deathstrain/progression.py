"""Traits that change while the game runs: conditions, HIV and BMI.

Claude-assisted (12 Dec 2026): written to Devon's design in the "Fix mortality drift with
trait progression" thread. Logged in docs/AUTHORSHIP.md.

Without this, a person keeps the traits drawn at 18 for life, so the middle-aged of 2050
would be far healthier than the middle-aged of 2026 and mortality would drift down by itself.
Here healthy people develop each condition at a rate read off the step-up in prevalence
between neighbouring age bands, HIV-negative adults catch HIV at a flat rate, and BMI bands
drift the way the BMI tables change from one age band to the next.

Nobody is cured: a rate that would be negative (prevalence falls with age, e.g. HIV)
is set to 0. Cross-sectional step-ups understate true incidence a little (the sick die
faster); the yearly renormalisation in mortality.py absorbs the rest.
"""

from dataclasses import dataclass, field

import numpy as np

from deathstrain.population import (
    CONDITION_ORDER,
    N_AGE_BANDS,
    N_BMI,
    N_SEXES,
    TRAIT_AGE_BAND_STARTS,
    TraitTables,
    trait_age_band,
)
from deathstrain.state import CONDITION_FLAGS, People, assumption

# One child generator per trait, in this order. NEVER reorder or remove a name.
PROGRESSION_ORDER = CONDITION_ORDER + ("hiv", "bmi")

# Age bands are 18-24 (width 7), 25-34, ..., 65-74 (width 10), 75+ (open). Distance between
# the midpoints of band b and band b + 1, in years, for b = 0 to 5.
_MIDPOINT_GAP = np.array([8.5, 10.0, 10.0, 10.0, 10.0, 10.0])


@dataclass(frozen=True)
class ProgressionAssumptions:
    hiv_incidence: float = assumption(
        0.005, "A-PROG-HIV", "New HIV infections per year among HIV-negative adults below the age cut-off"
    )
    hiv_max_age: float = assumption(
        50.0, "A-PROG-HIVAGE", "Age from which nobody becomes HIV positive (15-49 is the usual window)"
    )
    incidence_scale: float = assumption(
        1.0, "A-PROG-SCALE", "Multiplier on the condition incidence read from the tables (1 = as read)"
    )

    def __post_init__(self) -> None:
        if not 0 <= self.hiv_incidence <= 1:
            raise ValueError(f"hiv_incidence must be from 0 to 1, got {self.hiv_incidence!r}")
        if not self.hiv_max_age > 0:
            raise ValueError(f"hiv_max_age must be above 0, got {self.hiv_max_age!r}")
        if not self.incidence_scale >= 0:
            raise ValueError(f"incidence_scale must be 0 or more, got {self.incidence_scale!r}")


@dataclass(frozen=True)
class ProgressionRates:
    """Yearly rates, worked out once from the trait tables.

    condition[c, age band, sex, bmi]: rate of getting condition c.
    bmi_up / bmi_down [age band, sex, bmi]: rate of moving up / down one BMI band.
    """

    condition: np.ndarray = field(repr=False)
    bmi_up: np.ndarray = field(repr=False)
    bmi_down: np.ndarray = field(repr=False)


def _per_band(x: np.ndarray, gap: np.ndarray) -> np.ndarray:
    """Divide a step between band b and b + 1 (axis 0 after the first) by the midpoint gap,
    then repeat the 65-74 value for the open 75+ band."""
    shape = (-1,) + (1,) * (x.ndim - 1)
    out = x / gap.reshape(shape)
    return np.concatenate([out, out[-1:]], axis=0)


def build_progression_rates(tt: TraitTables, pa: ProgressionAssumptions | None = None) -> ProgressionRates:
    """Incidence and BMI-move rates from the prevalence tables.

    Condition: i = max(0, (P_next - P_this) / (1 - P_this)) / midpoint gap, per year.
    BMI: the cumulative BMI distribution of this band minus that of the next is the net share
    crossing each boundary over the gap. Upward flow moves people up a band at flow / P(band);
    downward flow moves them down at flow / P(band above the boundary).
    """
    pa = ProgressionAssumptions() if pa is None else pa
    p = tt.conditions  # [c, band, sex, bmi]
    step = np.maximum(0.0, (p[:, 1:] - p[:, :-1]) / (1.0 - p[:, :-1]))
    shape = (1, -1, 1, 1)
    cond = step / _MIDPOINT_GAP.reshape(shape)
    cond = np.concatenate([cond, cond[:, -1:]], axis=1) * pa.incidence_scale

    cdf = np.cumsum(tt.bmi, axis=-1)[..., :-1]  # [band, sex, 4]: P(BMI band <= m)
    flow = (cdf[:-1] - cdf[1:]) / _MIDPOINT_GAP.reshape(-1, 1, 1)  # net share moving up over boundary m
    flow = np.concatenate([flow, flow[-1:]], axis=0)
    this = tt.bmi
    up = np.zeros((N_AGE_BANDS, N_SEXES, N_BMI))
    down = np.zeros_like(up)
    pos = np.maximum(flow, 0)
    neg = np.maximum(-flow, 0)
    up[..., :-1] = np.divide(pos, this[..., :-1], out=np.zeros_like(pos), where=this[..., :-1] > 0)
    down[..., 1:] = np.divide(neg, this[..., 1:], out=np.zeros_like(neg), where=this[..., 1:] > 0)
    return ProgressionRates(condition=cond, bmi_up=up, bmi_down=down)


def progress_traits(
    people: People,
    t: float,
    dt: float,
    rng: np.random.Generator,
    rates: ProgressionRates,
    pa: ProgressionAssumptions | None = None,
) -> dict:
    """Move everyone alive forward from t to t + dt, changing people in place.

    Use rng = rng_for(seed, step, "progression"). Each trait has its own child generator and
    gets one number per slot, so appending people never changes earlier people's draws.
    Returns how many people newly got each condition, HIV, and how many moved BMI band.
    """
    from deathstrain.mortality import clear_trait_cache
    clear_trait_cache()
    pa = ProgressionAssumptions() if pa is None else pa
    if not (np.isfinite(dt) and dt > 0):
        raise ValueError(f"dt must be > 0, got {dt!r}")
    child = dict(zip(PROGRESSION_ORDER, rng.spawn(len(PROGRESSION_ORDER))))
    n = len(people)
    age = people.age(t)
    band = trait_age_band(age)
    sex = people.sex.astype(int)
    bmi = people.bmi_band.astype(int) - 1
    alive = people.alive
    out = {}

    for c, name in enumerate(CONDITION_ORDER):
        flag = np.uint8(CONDITION_FLAGS[name])
        u = child[name].random(n)
        free = alive & ((people.conditions & flag) == 0)
        p = 1 - np.exp(-rates.condition[c, band, sex, bmi] * dt)
        new = free & (u < p)
        people.conditions[new] |= flag
        out[name] = int(new.sum())

    u = child["hiv"].random(n)
    new = alive & ~people.hiv & (age < pa.hiv_max_age) & (u < 1 - np.exp(-pa.hiv_incidence * dt))
    people.hiv[new] = True
    out["hiv"] = int(new.sum())

    u = child["bmi"].random(n)
    p_up = 1 - np.exp(-rates.bmi_up[band, sex, bmi] * dt)
    p_down = 1 - np.exp(-rates.bmi_down[band, sex, bmi] * dt)
    up = alive & (u < p_up)
    down = alive & ~up & (u > 1 - p_down)
    people.bmi_band[up] += 1
    people.bmi_band[down] -= 1
    out["bmi_moves"] = int(up.sum() + down.sum())
    return out
