"""Drawing the simulated Gauteng population.

Claude-assisted (12 Dec 2026): written to Devon's step-by-step design in the
"Build population.py" thread. Logged in docs/AUTHORSHIP.md.

No file reading here: the tables arrive as numpy arrays (see loaders/traits.py),
so the same code runs natively and in the browser.
"""

from dataclasses import dataclass, field

import numpy as np

from deathstrain.state import People, assumption

# ---------------------------------------------------------------------------
# Part 1: bands and codes shared by every trait table
# ---------------------------------------------------------------------------

# Trait tables use these age bands: 18-24, 25-34, ..., 65-74, 75+.
# Each number is the lowest age in its band.
TRAIT_AGE_BAND_STARTS = np.array([18, 25, 35, 45, 55, 65, 75], dtype=np.float32)
N_AGE_BANDS = TRAIT_AGE_BAND_STARTS.size

ENTRY_AGE = 18  # people enter the game at this age
N_SEXES = 2  # 0 = male, 1 = female (same coding as People.sex)
N_EDUCATION = 4  # codes 1 to 4
N_INCOME = 5  # codes 1 to 5 (fixed rand ranges, see data/traits/traits-sources.md)
N_OCCUPATION = 4  # codes 1 to 4
N_BMI = 5  # codes 1 to 5
N_DEPENDANTS = 6  # 0, 1, 2, 3, 4, 5 (5 means "5 or more")

# Order of the first axis of TraitTables.conditions; matches CONDITION_FLAGS in state.py
CONDITION_ORDER = ("diabetes", "hypertension", "heart_disease", "cancer_history")


def trait_age_band(age: np.ndarray) -> np.ndarray:
    """Index (0 to 6) of each person's trait age band, from their exact age."""
    # clip: an age a hair under 18 (float32 rounding) must not wrap to the last band
    return np.maximum(np.searchsorted(TRAIT_AGE_BAND_STARTS, age, side="right") - 1, 0)


# ---------------------------------------------------------------------------
# Part 2: input tables
# ---------------------------------------------------------------------------


def _check_probabilities(name: str, p: np.ndarray, shape: tuple, rows_sum_to_one: bool) -> None:
    if not isinstance(p, np.ndarray):
        raise TypeError(f"{name} must be a numpy array, got {type(p).__name__}")
    if p.shape != shape:
        raise ValueError(f"{name} must have shape {shape}, got {p.shape}")
    if not np.all((p >= 0) & (p <= 1)):  # also catches NaN
        raise ValueError(f"{name} has values outside 0 to 1")
    if rows_sum_to_one:
        sums = p.sum(axis=-1)
        if not np.allclose(sums, 1.0, atol=1e-6):
            worst = float(sums.flat[np.argmax(np.abs(sums - 1.0))])
            raise ValueError(f"{name}: each row must sum to 1 (one sums to {worst})")


@dataclass(frozen=True)
class AgeSexShares:
    """Share of adults in each (age group, sex) cell.

    lower[g], upper[g]: the age group runs from lower to upper (upper not included).
    share[g, s]: share of all adults 18+ in group g with sex s; everything sums to 1.
    The groups must be in order and touch each other, starting at 18.
    """

    lower: np.ndarray
    upper: np.ndarray
    share: np.ndarray

    def __post_init__(self) -> None:
        for name in ("lower", "upper", "share"):
            if not isinstance(getattr(self, name), np.ndarray):
                raise TypeError(f"AgeSexShares.{name} must be a numpy array")
        k = self.lower.size
        if self.lower.ndim != 1 or self.upper.shape != (k,) or self.share.shape != (k, N_SEXES):
            raise ValueError("AgeSexShares: lower and upper must be 1-D, share must be (groups, 2)")
        if k == 0:
            raise ValueError("AgeSexShares needs at least one age group")
        if self.lower[0] != 18:
            raise ValueError(f"the first age group must start at 18, got {self.lower[0]}")
        if not np.all(self.upper > self.lower):
            raise ValueError("every age group must have upper > lower")
        if not np.array_equal(self.lower[1:], self.upper[:-1]):
            raise ValueError("age groups must be in order with no gaps or overlaps")
        if not np.all((self.share >= 0) & (self.share <= 1)):
            raise ValueError("AgeSexShares.share has values outside 0 to 1")
        if not np.isclose(self.share.sum(), 1.0, atol=1e-6):
            raise ValueError(f"AgeSexShares.share must sum to 1, got {self.share.sum()}")


@dataclass(frozen=True)
class TraitTables:
    """Every conditional probability table population.py draws from.

    Axis order is the order in each name: education[age band, sex, level] is
    P(education level | age band, sex). Codes are stored at index code - 1
    (education 1 is index 0); dependants are stored at index = count.
    """

    education: np.ndarray  # [age band, sex, 4]
    income: np.ndarray  # [education, 5]
    occupation: np.ndarray  # [education, 4]
    smoker: np.ndarray  # [sex, income]       P(smoker)
    bmi: np.ndarray  # [age band, sex, 5]
    conditions: np.ndarray  # [condition, age band, sex, bmi]  P(has it), as a medical would find
    hiv: np.ndarray  # [age band, sex, income]  P(HIV positive)
    dependants: np.ndarray  # [age band, sex, 6]
    home_loan: np.ndarray  # [age band, income]   P(has a bond)

    def __post_init__(self) -> None:
        a, s = N_AGE_BANDS, N_SEXES
        checks = {
            "education": ((a, s, N_EDUCATION), True),
            "income": ((N_EDUCATION, N_INCOME), True),
            "occupation": ((N_EDUCATION, N_OCCUPATION), True),
            "smoker": ((s, N_INCOME), False),
            "bmi": ((a, s, N_BMI), True),
            "conditions": ((len(CONDITION_ORDER), a, s, N_BMI), False),
            "hiv": ((a, s, N_INCOME), False),
            "dependants": ((a, s, N_DEPENDANTS), True),
            "home_loan": ((a, N_INCOME), False),
        }
        for name, (shape, rows_sum_to_one) in checks.items():
            _check_probabilities(f"TraitTables.{name}", getattr(self, name), shape, rows_sum_to_one)


@dataclass(frozen=True)
class PopulationAssumptions:
    """Everything draw_population needs besides n, the random generator and t."""

    age_sex: AgeSexShares = field(
        metadata={"a_id": "A-POP-AGESEX", "description": "Adult (18+) shares by age group and sex"}
    )
    traits: TraitTables = field(
        metadata={"a_id": "A-POP-TRAITS", "description": "Trait tables (data/traits, A-POP-EDU to A-POP-BOND)"}
    )
    frailty_variance: float = assumption(
        0.1, "A-POP-FRAILTY", "Variance sigma^2 of hidden gamma frailty Z (mean 1), residual after traits"
    )
    old_age_weights: np.ndarray | None = field(
        default=None,
        metadata={"a_id": "A-POP-OLDAGE", "description": "Survival weights [sex, year of age] shaping the open top age group"},
    )
    propensity_kappa: float = assumption(
        0.15, "A-POP-KAPPA", "Correlation between hidden frailty and propensity to buy cover"
    )

    def __post_init__(self) -> None:
        if not isinstance(self.age_sex, AgeSexShares):
            raise TypeError("age_sex must be an AgeSexShares")
        if not isinstance(self.traits, TraitTables):
            raise TypeError("traits must be a TraitTables")
        if not (np.isfinite(self.frailty_variance) and self.frailty_variance >= 0):
            raise ValueError(f"frailty_variance must be >= 0, got {self.frailty_variance!r}")
        w = self.old_age_weights
        if w is not None:
            width = round(float(self.age_sex.upper[-1] - self.age_sex.lower[-1]))
            if not (isinstance(w, np.ndarray) and w.shape == (N_SEXES, width) and np.all(w > 0)):
                raise ValueError(f"old_age_weights must be a positive array of shape (2, {width}) (one per year of the top group)")
        if not (-1 <= self.propensity_kappa <= 1):
            raise ValueError(f"propensity_kappa must be from -1 to 1, got {self.propensity_kappa!r}")


# ---------------------------------------------------------------------------
# Part 3: the categorical draw ("the trick")
# ---------------------------------------------------------------------------


def draw_category(rng: np.random.Generator, probs: np.ndarray) -> np.ndarray:
    """One category index per row of probs (shape (n, k)), drawn with those probabilities.

    Running totals split 0 to 1 into slices whose widths are the probabilities;
    a uniform u lands in slice j with probability probs[j]. The index is how
    many running totals are <= u. Returns indices 0 to k-1.
    """
    running = np.cumsum(probs, axis=1)
    u = rng.random(probs.shape[0])
    index = (running <= u[:, None]).sum(axis=1)
    # A row that sums to 0.9999999 could let u land past the last total
    return np.minimum(index, probs.shape[1] - 1)


# ---------------------------------------------------------------------------
# Part 4: draw_population
# ---------------------------------------------------------------------------

# One child generator per trait, in this order. NEVER reorder or remove a name:
# old seeds would stop giving the same people. Add new traits at the end.
DRAW_ORDER = (
    "age_sex",
    "age_within_group",
    "education",
    "income",
    "occupation",
    "smoker",
    "bmi",
    "conditions",
    "hiv",
    "dependants",
    "home_loan",
    "frailty",
    "propensity",
)


def _set_birth_times(people: People, t: float, age: np.ndarray) -> None:
    """Store birth_time = t - age as float32, keeping everyone at least 18 at time t.

    float32 rounding could leave someone drawn at 18.0000001 reading 17.9999999
    when age is recomputed as t - birth_time; nudge those earlier by one step
    so they stay 18 or more.
    """
    people.birth_time[:] = t - age
    too_young = people.age(t) < ENTRY_AGE
    while too_young.any():
        people.birth_time[too_young] = np.nextafter(people.birth_time[too_young], np.float32(-np.inf))
        too_young = people.age(t) < ENTRY_AGE


def draw_population(
    n: int, pa: PopulationAssumptions, rng: np.random.Generator, t: float = 0.0
) -> People:
    """Draw n living adults at time t (years since game start).

    Use rng = rng_for(seed, 0, "population"). Each trait gets its own child
    generator, so changing how one trait is drawn can't change the others.
    """
    if isinstance(n, bool) or not isinstance(n, (int, np.integer)) or n < 0:
        raise ValueError(f"n must be a whole number >= 0, got {n!r}")
    child = dict(zip(DRAW_ORDER, rng.spawn(len(DRAW_ORDER))))
    people = People.empty(n)

    # Steps 1-2: (age group, sex) cell, then exact age uniform within the group
    k = pa.age_sex.lower.size
    cell = child["age_sex"].choice(k * N_SEXES, size=n, p=pa.age_sex.share.ravel())
    group, sex = np.divmod(cell, N_SEXES)  # cell = group * 2 + sex
    lower = pa.age_sex.lower[group]
    width = pa.age_sex.upper[group] - lower
    u_age = child["age_within_group"].random(n)
    age = lower + u_age * width
    if pa.old_age_weights is not None:
        # The open top group follows survival, not a flat spread: invert the cumulative weights
        top = group == k - 1
        for s in range(N_SEXES):
            who = top & (sex == s)
            cum = np.cumsum(pa.old_age_weights[s])
            pos = u_age[who] * cum[-1]
            year = np.minimum(np.searchsorted(cum, pos, side="right"), cum.size - 1)
            before = np.where(year > 0, cum[year - 1], 0.0)
            age[who] = lower[who] + year + (pos - before) / pa.old_age_weights[s][year]
    people.sex[:] = sex
    _set_birth_times(people, t, age)

    _draw_traits(people, t, pa, child)
    return people


def _draw_traits(people: People, t: float, pa: PopulationAssumptions, child: dict) -> None:
    """Steps 3-11: everything after age and sex, from the people's sex and birth_time.

    Shared by draw_population and new_entrants, so the two can't drift apart.
    child maps each name in DRAW_ORDER to its own generator.
    """
    n = len(people)
    tt = pa.traits

    # Trait tables use the coarser 7 bands, from the age as People stores it
    band = trait_age_band(people.age(t))
    sex = people.sex

    # Step 3: education | age band, sex
    edu = draw_category(child["education"], tt.education[band, sex])  # 0 to 3
    people.education[:] = edu + 1

    # Step 4: income | education; occupation | education
    inc = draw_category(child["income"], tt.income[edu])  # 0 to 4
    people.income_band[:] = inc + 1
    people.occupation_class[:] = draw_category(child["occupation"], tt.occupation[edu]) + 1

    # Step 5: smoker | sex, income
    people.smoker[:] = child["smoker"].random(n) < tt.smoker[sex, inc]

    # Step 6: BMI band | age band, sex
    bmi = draw_category(child["bmi"], tt.bmi[band, sex])  # 0 to 4
    people.bmi_band[:] = bmi + 1

    # Step 7: each condition yes/no | age band, sex, BMI, combined as bit flags
    flags = np.zeros(n, dtype=np.uint8)
    u = child["conditions"].random((len(CONDITION_ORDER), n))
    for c in range(len(CONDITION_ORDER)):
        has_it = u[c] < tt.conditions[c, band, sex, bmi]
        flags |= has_it.astype(np.uint8) << c  # bit c has value 2**c: 1, 2, 4, 8
    people.conditions[:] = flags

    # Step 8: HIV | age band, sex, income
    people.hiv[:] = child["hiv"].random(n) < tt.hiv[band, sex, inc]

    # Step 9: dependants | age band, sex (index = count); home loan | age band, income
    people.dependants[:] = draw_category(child["dependants"], tt.dependants[band, sex])
    people.home_loan[:] = child["home_loan"].random(n) < tt.home_loan[band, inc]

    # Step 10: frailty Z ~ Gamma(shape 1/sigma^2, scale sigma^2): mean 1, variance sigma^2
    var = pa.frailty_variance
    if var == 0:
        z = np.ones(n)  # shape 1/0 is impossible, and everyone is exactly average
    else:
        z = child["frailty"].gamma(shape=1 / var, scale=var, size=n)
    people.frailty[:] = z

    # Step 11: propensity eta = kappa * (Z - 1)/sigma + sqrt(1 - kappa^2) * eps.
    # (Z - 1)/sigma has mean 0 and variance 1 exactly, so corr(eta, Z) = kappa
    # and eta has mean 0, variance 1. Uses the known sigma, not the sample's,
    # so a person's eta doesn't depend on who else was drawn.
    eps = child["propensity"].standard_normal(n)
    kappa = pa.propensity_kappa
    if var == 0:
        people.propensity[:] = eps
    else:
        people.propensity[:] = kappa * (z - 1) / np.sqrt(var) + np.sqrt(1 - kappa**2) * eps

    people.alive[:] = True


# ---------------------------------------------------------------------------
# Part 5: new 18-year-olds
# ---------------------------------------------------------------------------



def entrants_per_year(pa: PopulationAssumptions, n_start: int) -> float:
    """Expected number of people turning 18 in one year, flat for the whole game.

    n_start is the starting population size (GameConfig.n_lives). The lowest
    age group (18 to its upper age) is taken as spread evenly over its ages, so
    each single year of age holds share / width of the population.
    """
    first_share = pa.age_sex.share[0].sum()
    width = pa.age_sex.upper[0] - pa.age_sex.lower[0]
    return float(n_start * first_share / width)


def new_entrants(
    t: float,
    dt: float,
    n_start: int,
    pa: PopulationAssumptions,
    rng: np.random.Generator,
) -> People:
    """The people who turn 18 during the step from t to t + dt, valid at t + dt.

    How many: Poisson with mean entrants_per_year * dt (so counts vary a little
    from turn to turn, like real birth cohorts). Each is born so that exact age
    at t + dt is uniform in [18, 18 + dt). Traits come from the same code as
    draw_population, using the youngest sex split and the 18-24 trait rows.
    Use rng = rng_for(seed, step, "population"), then People.append the result.
    """
    if not (np.isfinite(dt) and dt > 0):
        raise ValueError(f"dt must be > 0, got {dt!r}")
    if isinstance(n_start, bool) or not isinstance(n_start, (int, np.integer)) or n_start < 0:
        raise ValueError(f"n_start must be a whole number >= 0, got {n_start!r}")
    child = dict(zip(DRAW_ORDER, rng.spawn(len(DRAW_ORDER))))
    # one extra generator for the headcount, after the traits so seeds stay stable
    count_rng = rng.spawn(1)[0]
    n = int(count_rng.poisson(entrants_per_year(pa, n_start) * dt))
    people = People.empty(n)

    sex_p = pa.age_sex.share[0] / pa.age_sex.share[0].sum()
    people.sex[:] = child["age_sex"].choice(N_SEXES, size=n, p=sex_p)
    age = ENTRY_AGE + child["age_within_group"].random(n) * dt  # age at t + dt
    _set_birth_times(people, t + dt, age)

    _draw_traits(people, t + dt, pa, child)
    return people
