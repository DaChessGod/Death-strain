from dataclasses import dataclass, field, fields
from datetime import date, datetime, timedelta

import numpy as np

from deathstrain.tables import LifeTable

# ---------------------------------------------------------------------------
# Part 1: GameConfig
# Claude-assisted (12 Dec 2026): written to Devon's spec in the "Build state.py"
# thread. Logged in docs/AUTHORSHIP.md.
# ---------------------------------------------------------------------------

ALLOWED_DT = (1.0, 0.25)  # yearly or quarterly turns
MAX_HORIZON_YEARS = 40


def _is_whole_number(value) -> bool:
    # bool is a subclass of int in Python, so True would otherwise count as 1
    return isinstance(value, (int, np.integer)) and not isinstance(value, bool)


@dataclass(frozen=True)
class GameConfig:
    """Everything that is fixed once a game starts."""

    province: str = "Gauteng"
    n_lives: int = 500_000
    dt: float = 0.25
    horizon_years: int = 20
    start_date: date = date(2026, 1, 1)  # calendar date of t = 0; only used to show dates
    tables: dict[str, LifeTable] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.province, str) or not self.province.strip():
            raise ValueError(f"province must be a non-empty string, got {self.province!r}")

        if not _is_whole_number(self.n_lives) or self.n_lives < 1:
            raise ValueError(f"n_lives must be a whole number >= 1, got {self.n_lives!r}")

        if isinstance(self.dt, bool) or self.dt not in ALLOWED_DT:
            raise ValueError(f"dt must be 1 (yearly) or 0.25 (quarterly), got {self.dt!r}")

        if not _is_whole_number(self.horizon_years) or not (
            1 <= self.horizon_years <= MAX_HORIZON_YEARS
        ):
            raise ValueError(
                f"horizon_years must be a whole number from 1 to {MAX_HORIZON_YEARS}, "
                f"got {self.horizon_years!r}"
            )

        if not isinstance(self.start_date, date) or isinstance(self.start_date, datetime):
            raise ValueError(f"start_date must be a datetime.date, got {self.start_date!r}")

        for name, table in self.tables.items():
            if not isinstance(table, LifeTable):
                raise ValueError(
                    f"tables[{name!r}] must be a LifeTable, got {type(table).__name__}"
                )

    @property
    def steps_per_year(self) -> int:
        """4 for quarterly turns, 1 for yearly."""
        return round(1 / self.dt)

    @property
    def n_steps(self) -> int:
        """Total number of turns in the game."""
        return self.horizon_years * self.steps_per_year


# ---------------------------------------------------------------------------
# Part 2: A- tagged assumptions
# Claude-assisted (12 Dec 2026): written to Devon's spec in the "Build state.py"
# thread. Logged in docs/AUTHORSHIP.md.
# ---------------------------------------------------------------------------


def assumption(default, a_id: str, description: str):
    """A dataclass field for a model assumption, tagged with its A- ID.

    Use it inside GameConfig, e.g.
        frailty_variance: float = assumption(0.2, "A-FRA", "Variance of gamma frailty")
    The field behaves like a normal one; the ID and description sit in its metadata.
    """
    if not isinstance(a_id, str) or not a_id.startswith("A-"):
        raise ValueError(f"assumption IDs must start with 'A-', got {a_id!r}")
    return field(default=default, metadata={"a_id": a_id, "description": description})


def assumptions(config) -> list[dict]:
    """Every A- tagged field of a config: ID, field name, current value, description."""
    return [
        {
            "a_id": f.metadata["a_id"],
            "name": f.name,
            "value": getattr(config, f.name),
            "description": f.metadata["description"],
        }
        for f in fields(config)
        if "a_id" in f.metadata
    ]


# ---------------------------------------------------------------------------
# Part 3: People (one numpy array per column, one slot per person ever created)
# Claude-assisted (12 Dec 2026): written to Devon's spec in the "Build state.py"
# thread. Logged in docs/AUTHORSHIP.md.
# ---------------------------------------------------------------------------

# Column name -> dtype. The single source of truth for People's columns.
PEOPLE_DTYPES = {
    "birth_time": np.float32,  # years relative to game start; age = t - birth_time
    "sex": np.uint8,  # 0 = male, 1 = female
    "income_band": np.uint8,  # 1 to 5
    "smoker": np.bool_,
    "dependants": np.uint8,  # number of people relying on their income
    "home_loan": np.bool_,  # has a bond (drives bond cover demand)
    "bmi_band": np.uint8,  # 1 underweight, 2 normal, 3 overweight, 4 obese, 5 severely obese
    "conditions": np.uint8,  # bit flags, see CONDITION_FLAGS; 0 = none
    "hiv": np.bool_,
    "occupation_class": np.uint8,  # 1 (office) to 4 (hazardous)
    "education": np.uint8,  # 1 none/primary, 2 some secondary, 3 matric, 4 diploma/degree
    "frailty": np.float32,  # hidden: Z_i, fixed for life
    "propensity": np.float32,  # hidden: eta_i, appetite for insurance, fixed for life
    "alive": np.bool_,  # dead people stay in the arrays
    "policy_id": np.int32,  # -1 = no cover, else a row in the Policies table
}

# Never exported or shown to the player
HIDDEN_COLUMNS = ("frailty", "propensity")

# Only known to an insurer that underwrites (questionnaire, nurse exam, medical)
UNDERWRITING_COLUMNS = ("bmi_band", "conditions", "hiv", "occupation_class", "education")

# Bit values for the `conditions` column. A person can have several:
# diabetes + hypertension = 1 + 2 = 3. Test one with (conditions & flag) != 0.
# Bits 16, 32, 64 and 128 are free for later conditions.
CONDITION_FLAGS = {
    "diabetes": 1,
    "hypertension": 2,
    "heart_disease": 4,
    "cancer_history": 8,
}

# Values a blank slot gets in People.empty
EMPTY_VALUES = {
    "birth_time": np.nan,
    "sex": 0,
    "income_band": 0,
    "smoker": False,
    "dependants": 0,
    "home_loan": False,
    "bmi_band": 0,
    "conditions": 0,
    "hiv": False,
    "occupation_class": 0,
    "education": 0,
    "frailty": 1.0,
    "propensity": 0.0,
    "alive": False,
    "policy_id": -1,
}


@dataclass
class People:
    """The whole simulated population. Row i of every column is person i."""

    birth_time: np.ndarray
    sex: np.ndarray
    income_band: np.ndarray
    smoker: np.ndarray
    dependants: np.ndarray
    home_loan: np.ndarray
    bmi_band: np.ndarray
    conditions: np.ndarray
    hiv: np.ndarray
    occupation_class: np.ndarray
    education: np.ndarray
    frailty: np.ndarray
    propensity: np.ndarray
    alive: np.ndarray
    policy_id: np.ndarray

    def __post_init__(self) -> None:
        self.check()

    def check(self) -> None:
        """Raise if a column isn't a 1-D array of its dtype, or the lengths differ."""
        n = None
        for name, dtype in PEOPLE_DTYPES.items():
            col = getattr(self, name)
            if not isinstance(col, np.ndarray):
                raise TypeError(f"People.{name} must be a numpy array, got {type(col).__name__}")
            if col.dtype != dtype:
                raise TypeError(f"People.{name} must be {np.dtype(dtype)}, got {col.dtype}")
            if col.ndim != 1:
                raise ValueError(f"People.{name} must be 1-D, got {col.ndim}-D")
            if n is None:
                n = col.size
            elif col.size != n:
                raise ValueError(f"People.{name} has {col.size} rows but the others have {n}")

    @classmethod
    def empty(cls, n: int) -> "People":
        """n blank slots: not alive, no cover, frailty 1, propensity 0, birth_time NaN.

        Coded columns (sex aside) use 0 for "not set yet"; population.py fills them.
        """
        if not _is_whole_number(n) or n < 0:
            raise ValueError(f"n must be a whole number >= 0, got {n!r}")
        columns = {
            name: np.full(n, EMPTY_VALUES[name], dtype=dtype)
            for name, dtype in PEOPLE_DTYPES.items()
        }
        return cls(**columns)

    def __len__(self) -> int:
        return self.birth_time.size

    @property
    def nbytes(self) -> int:
        """Memory used by all the columns, in bytes."""
        return sum(getattr(self, name).nbytes for name in PEOPLE_DTYPES)

    def age(self, t: float) -> np.ndarray:
        """Exact age of everyone at time t (years since game start)."""
        return np.float32(t) - self.birth_time

    def append(self, other: "People") -> None:
        """Add other's people to the end (e.g. a new cohort of 18-year-olds).

        Existing people keep their index, so the dot grid never shuffles.
        """
        other.check()
        for name in PEOPLE_DTYPES:
            joined = np.concatenate([getattr(self, name), getattr(other, name)])
            setattr(self, name, joined)
        self.check()

    def validate_values(self, t: float) -> None:
        """Raise if any set-up person has an impossible value at time t.

        For tests and debug mode, not every turn. A row counts as set up once
        its birth_time is filled in; blank rows from empty() are skipped, but
        must not be alive. The error lists every failed rule, with how many
        people broke it and the first index.
        """
        ready = ~np.isnan(self.birth_time)
        known_bits = sum(CONDITION_FLAGS.values())
        age = self.age(t)

        # rule name -> True for each person who BREAKS the rule
        broken = {
            "sex must be 0 or 1": self.sex > 1,
            "income_band must be 1 to 5": (self.income_band < 1) | (self.income_band > 5),
            "bmi_band must be 1 to 5": (self.bmi_band < 1) | (self.bmi_band > 5),
            "occupation_class must be 1 to 4": (self.occupation_class < 1)
            | (self.occupation_class > 4),
            "education must be 1 to 4": (self.education < 1) | (self.education > 4),
            "conditions has unknown bits": (self.conditions & ~np.uint8(known_bits)) != 0,
            "frailty must be finite and > 0": ~np.isfinite(self.frailty) | (self.frailty <= 0),
            "propensity must be finite": ~np.isfinite(self.propensity),
            "birth_time must be finite": ~np.isfinite(self.birth_time),
            "age must be at least 18": age < 18,
            "policy_id must be -1 or more": self.policy_id < -1,
        }
        problems = []
        for rule, bad in broken.items():
            bad = bad & ready
            if bad.any():
                problems.append(f"{rule}: {int(bad.sum())} people (first at index {int(np.argmax(bad))})")
        blank_alive = ~ready & self.alive
        if blank_alive.any():
            problems.append(
                f"blank rows (no birth_time) must not be alive: {int(blank_alive.sum())} people "
                f"(first at index {int(np.argmax(blank_alive))})"
            )
        if problems:
            raise ValueError("People has invalid values:\n  " + "\n  ".join(problems))

    def person(self, i: int) -> "Person":
        """Snapshot of person i, for debugging, tests and the UI (not the engine)."""
        n = len(self)
        if isinstance(i, bool) or not isinstance(i, (int, np.integer)):
            raise TypeError(f"person index must be a whole number, got {i!r}")
        if not -n <= i < n:
            raise IndexError(f"person {i} out of range for {n} people")
        i = int(i) % n  # turn a negative index like -1 into its real position
        values = {name: getattr(self, name)[i].item() for name in PEOPLE_DTYPES}
        return Person(index=i, **values)


# ---------------------------------------------------------------------------
# Part 4: Person (read-only snapshot of one row of People)
# Claude-assisted (12 Dec 2026): written to Devon's spec in the "Build state.py"
# thread. Logged in docs/AUTHORSHIP.md.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Person:
    """Everything about one person, as plain Python values.

    Changing it does not change People; the engine never uses it.
    """

    index: int
    birth_time: float
    sex: int
    income_band: int
    smoker: bool
    dependants: int
    home_loan: bool
    bmi_band: int
    conditions: int
    hiv: bool
    occupation_class: int
    education: int
    frailty: float
    propensity: float
    alive: bool
    policy_id: int

    def age(self, t: float) -> float:
        """Exact age at time t (years since game start)."""
        return t - self.birth_time

    def has_condition(self, name: str) -> bool:
        """True if this person has the named condition, e.g. "diabetes"."""
        return (self.conditions & CONDITION_FLAGS[name]) != 0


# ---------------------------------------------------------------------------
# Part 4b: calendar dates
# Claude-assisted (12 Dec 2026): written in the "Build population.py" thread.
# Logged in docs/AUTHORSHIP.md.
# ---------------------------------------------------------------------------

DAYS_PER_YEAR = 365.25  # birth_time is in years; a year is this many days on the calendar


def date_at(t: float, start_date: date) -> date:
    """The calendar date at time t (years since game start), to the nearest day."""
    return start_date + timedelta(days=round(float(t) * DAYS_PER_YEAR))


def birth_date(person: "Person", start_date: date) -> date:
    """A person's exact birthday as a calendar date, derived from birth_time.

    Not stored: birth_time is the single source of truth, so the two can't
    disagree. Rounded to the nearest day, so exact age from birth_time can differ
    from the date by under half a day. Years are 365.25 days, so the date can
    drift a day or so from the real calendar (e.g. across 29 February).
    """
    return date_at(person.birth_time, start_date)


# ---------------------------------------------------------------------------
# Part 5: random streams
# Claude-assisted (12 Dec 2026): written to Devon's spec in the "Build state.py"
# thread. Logged in docs/AUTHORSHIP.md.
# ---------------------------------------------------------------------------

# Fixed stream IDs. NEVER renumber or reuse one: old seeds would stop replaying
# the same game. Add new streams at the end with the next number.
STREAMS = {
    "population": 0,
    "deaths": 1,
    "lapses": 2,
    "demand": 3,
    "progression": 4,
}


def rng_for(seed: int, step: int, stream: str) -> np.random.Generator:
    """A fresh random generator for one (game seed, step, stream).

    The same three inputs always give the same draws, whatever else happened in
    the game, so changing how lapses work can't change who dies.
    new_game uses step 0; step k is the k-th turn.
    """
    if not _is_whole_number(seed) or seed < 0:
        raise ValueError(f"seed must be a whole number >= 0, got {seed!r}")
    if not _is_whole_number(step) or step < 0:
        raise ValueError(f"step must be a whole number >= 0, got {step!r}")
    if stream not in STREAMS:
        raise ValueError(f"unknown stream {stream!r}; known streams: {', '.join(STREAMS)}")
    seed_sequence = np.random.SeedSequence(int(seed), spawn_key=(int(step), STREAMS[stream]))
    return np.random.default_rng(seed_sequence)
