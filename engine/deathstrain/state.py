"""Game state: the fixed settings, the population columns and the random streams.

Claude-written to Devon's design (12 Dec 2026, thread "Build state.py").
Logged in docs/AUTHORSHIP.md.

Three pieces live here for now (Insurer, Decisions, Report come in week 3):

* GameConfig - everything fixed once a game starts (the new-game page plus
  hidden assumptions). Each assumption field carries its A- ID in metadata.
* People     - one numpy array per column, one slot per person ever created.
  Exact age = t - birth_time (continuous ages, PR 19).
* rng_for    - a fresh random generator for one (seed, step, stream), so each
  stream is reproducible on its own.
"""

from dataclasses import dataclass, field, fields
from types import MappingProxyType

import numpy as np

from deathstrain.tables import LifeTable

# ---------------------------------------------------------------------------
# GameConfig
# ---------------------------------------------------------------------------

ALLOWED_DT = (1.0, 0.25)  # yearly or quarterly turns
MAX_HORIZON_YEARS = 40


def assumption(default, a_id: str, description: str):
    """A GameConfig field for a model assumption, tagged with its A- ID.

    The ID and description sit in the field's metadata, so the assumptions
    page can list them with `assumptions(config)` instead of a separate list.
    """
    return field(default=default, metadata={"a_id": a_id, "description": description})


@dataclass(frozen=True)
class GameConfig:
    province: str = "Gauteng"
    n_lives: int = 500_000
    dt: float = 0.25
    horizon_years: int = 20
    # Tables by name, e.g. {"am92_ultimate": LifeTable(...)}. Read-only once built.
    tables: dict[str, LifeTable] = field(default_factory=dict)
    # Assumption parameters are added here as each module needs them, e.g.
    # frailty_variance: float = assumption(0.2, "A-FRA", "Variance of gamma frailty")

    def __post_init__(self) -> None:
        if not isinstance(self.province, str) or not self.province.strip():
            raise ValueError(f"province must be a non-empty string, got {self.province!r}")
        if isinstance(self.n_lives, bool) or not isinstance(self.n_lives, (int, np.integer)):
            raise ValueError(f"n_lives must be a whole number, got {self.n_lives!r}")
        if self.n_lives < 1:
            raise ValueError(f"n_lives must be at least 1, got {self.n_lives}")
        if isinstance(self.dt, bool) or self.dt not in ALLOWED_DT:
            raise ValueError(f"dt must be 1 (yearly) or 0.25 (quarterly), got {self.dt!r}")
        if isinstance(self.horizon_years, bool) or not isinstance(
            self.horizon_years, (int, np.integer)
        ):
            raise ValueError(f"horizon_years must be a whole number, got {self.horizon_years!r}")
        if not 1 <= self.horizon_years <= MAX_HORIZON_YEARS:
            raise ValueError(
                f"horizon_years must be between 1 and {MAX_HORIZON_YEARS}, "
                f"got {self.horizon_years}"
            )
        for name, table in self.tables.items():
            if not isinstance(table, LifeTable):
                raise ValueError(f"tables[{name!r}] must be a LifeTable, got {type(table).__name__}")
        # Frozen only stops reassigning the field; this stops editing the dict too.
        object.__setattr__(self, "tables", MappingProxyType(dict(self.tables)))

    @property
    def steps_per_year(self) -> int:
        return round(1 / self.dt)

    @property
    def n_steps(self) -> int:
        return self.horizon_years * self.steps_per_year


def assumptions(config: GameConfig) -> list[dict]:
    """Every assumption in the config: A- ID, field name, value and description."""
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
# People
# ---------------------------------------------------------------------------

# Column name -> dtype. Order is the order columns are listed in.
# Hidden columns are never exported or shown to the player.
PEOPLE_DTYPES = {
    "birth_time": np.float32,  # years relative to game start; negative if born before it
    "sex": np.uint8,  # 0 = male, 1 = female
    "income_band": np.uint8,  # 1 to 5
    "smoker": np.bool_,
    "frailty": np.float32,  # hidden: Z_i, fixed for life
    "alive": np.bool_,
    "policy_id": np.int32,  # -1 = no cover, else a row in the Policies table
}
HIDDEN_COLUMNS = ("frailty",)

# Value an empty slot gets in People.empty
_EMPTY_FILL = {
    "birth_time": np.nan,
    "sex": 0,
    "income_band": 0,
    "smoker": False,
    "frailty": 1.0,
    "alive": False,
    "policy_id": -1,
}


@dataclass(frozen=True)
class Person:
    """Read-only snapshot of one person, for debugging, tests and the UI.

    The engine never uses this; it works on whole People columns.
    """

    index: int
    birth_time: float
    sex: int
    income_band: int
    smoker: bool
    frailty: float
    alive: bool
    policy_id: int

    def age(self, t: float) -> float:
        """Exact age at time t (years since game start)."""
        return t - self.birth_time


@dataclass
class People:
    birth_time: np.ndarray
    sex: np.ndarray
    income_band: np.ndarray
    smoker: np.ndarray
    frailty: np.ndarray
    alive: np.ndarray
    policy_id: np.ndarray

    def __post_init__(self) -> None:
        self.check()

    def check(self) -> None:
        """Raise if any column has the wrong dtype, isn't 1-D, or lengths differ."""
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
        """n blank slots: not alive, no cover, frailty 1, birth_time NaN."""
        if n < 0:
            raise ValueError(f"n must be at least 0, got {n}")
        return cls(
            **{
                name: np.full(n, _EMPTY_FILL[name], dtype=dtype)
                for name, dtype in PEOPLE_DTYPES.items()
            }
        )

    def __len__(self) -> int:
        return self.birth_time.size

    @property
    def nbytes(self) -> int:
        """Memory used by the columns, in bytes."""
        return sum(getattr(self, name).nbytes for name in PEOPLE_DTYPES)

    def age(self, t: float) -> np.ndarray:
        """Exact age of everyone at time t (years since game start)."""
        return np.float32(t) - self.birth_time

    def append(self, other: "People") -> None:
        """Add other's people to the end (e.g. a new cohort of 18-year-olds).

        Existing people keep their indices, so dot-grid samples never move.
        """
        other.check()
        for name in PEOPLE_DTYPES:
            setattr(self, name, np.concatenate([getattr(self, name), getattr(other, name)]))
        self.check()

    def person(self, i: int) -> Person:
        """Snapshot of person i (not for use inside the engine)."""
        n = len(self)
        if not -n <= i < n:
            raise IndexError(f"person {i} out of range for {n} people")
        i = i % n
        return Person(
            index=i,
            **{name: getattr(self, name)[i].item() for name in PEOPLE_DTYPES},
        )


# ---------------------------------------------------------------------------
# Random streams
# ---------------------------------------------------------------------------

# Fixed stream IDs. Never renumber or reuse one; only add new IDs at the end,
# otherwise old seeds stop replaying the same game.
STREAMS = MappingProxyType(
    {
        "population": 0,
        "deaths": 1,
        "lapses": 2,
        "demand": 3,
    }
)


def rng_for(seed: int, step: int, stream: str) -> np.random.Generator:
    """A fresh generator for one (seed, step, stream).

    Same inputs always give the same draws, whatever else happened in the game,
    so changing how lapses work can't change who dies. new_game uses step 0.
    """
    if isinstance(seed, bool) or not isinstance(seed, (int, np.integer)) or seed < 0:
        raise ValueError(f"seed must be a whole number >= 0, got {seed!r}")
    if isinstance(step, bool) or not isinstance(step, (int, np.integer)) or step < 0:
        raise ValueError(f"step must be a whole number >= 0, got {step!r}")
    if stream not in STREAMS:
        raise ValueError(f"unknown stream {stream!r}; known: {', '.join(STREAMS)}")
    ss = np.random.SeedSequence(int(seed), spawn_key=(int(step), STREAMS[stream]))
    return np.random.default_rng(ss)
