#We will create instances of Life_table from CSV files
#We will use Life_table as the input for our parameters
from dataclasses import dataclass
import numpy as np
@dataclass(frozen=True)
class LifeTable:
    qx_table: np.ndarray
    ages: np.ndarray
    name: str

    def __post_init__(self) -> None:
        # The name is checked first so the other error messages can use it
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError(f"Life table needs a non-empty name, got {self.name!r}")
        if self.ages is None:
            raise ValueError(f"{self.name}: ages is missing")
        if self.qx_table is None:
            raise ValueError(f"{self.name}: qx_table is missing")

        ages = np.asarray(self.ages)
        qx_table = np.asarray(self.qx_table, dtype=float)
        if ages.ndim != 1 or qx_table.ndim != 1:
            raise ValueError(f"{self.name}: ages and qx_table must be 1-D arrays")
        if ages.size == 0:
            raise ValueError(f"{self.name}: the table has no ages")
        if ages.size != qx_table.size:
            raise ValueError(
                f"{self.name}: {ages.size} ages but {qx_table.size} qx values"
            )

        # Whole numbers only; floats such as 19.0 (common from CSVs) are accepted
        if not np.issubdtype(ages.dtype, np.number) or np.any(ages != np.round(ages)):
            raise ValueError(f"{self.name}: ages must be whole numbers")
        ages = ages.astype(int)

        # Sort ages, carrying each qx with its age
        order = np.argsort(ages, kind="stable")
        ages = ages[order]
        qx_table = qx_table[order]

        # After sorting, each age must be exactly one more than the one before
        # (this also rejects repeated ages)
        steps_ok = np.diff(ages) == 1
        if not np.all(steps_ok):
            i = np.argmin(steps_ok)
            raise ValueError(
                f"{self.name}: ages must go up by 1 with no gaps or repeats; "
                f"found {ages[i]} followed by {ages[i + 1]}"
            )

        # Each qx is a probability, so it must be between 0 and 1 (inclusive).
        # Written as "not inside [0, 1]" so missing values (NaN) are caught too,
        # because any comparison with NaN is False.
        invalid = ~((qx_table >= 0) & (qx_table <= 1))
        if np.any(invalid):
            examples = [
                f"age {a}: {q}" for a, q in zip(ages[invalid][:5], qx_table[invalid][:5])
            ]
            raise ValueError(
                f"{self.name}: {np.count_nonzero(invalid)} qx value(s) not between 0 and 1, "
                f"e.g. {', '.join(examples)}"
            )

        # frozen=True only stops reassigning the fields; this stops changing values
        # inside the arrays (e.g. table.qx_table[5] = 0.9). Sorting above made new
        # arrays, so the caller's own arrays are left writable.
        ages.setflags(write=False)
        qx_table.setflags(write=False)

        # A frozen dataclass blocks normal assignment, so set the cleaned arrays this way
        object.__setattr__(self, "ages", ages)
        object.__setattr__(self, "qx_table", qx_table)

    @property
    def starting_age(self) -> int:
        return(int(self.ages[0]))
    @property
    def last_age(self) -> int:
        return(int(self.ages[-1]))

    @property
    def number_of_ages(self) -> int:
        return(self.ages.size)

    @property  #Checks if lives could live past the provided terminal age
    def is_closed(self) -> bool:
        return(bool(self.qx_table[-1] == 1))

    # One age in: a numpy integer. Array of ages in: an array of the same shape.
    def age_index(self, age: int | np.ndarray) -> np.integer | np.ndarray:
        # Checks the age(s), then turns them into positions in qx_table.
        # Works for one age or an array of ages.
        age_arr = np.asarray(age)
        if not np.issubdtype(age_arr.dtype, np.number) or np.any(age_arr != np.round(age_arr)):
            raise ValueError(f"{self.name}: age must be a whole number, got {age!r}")
        outside = (age_arr < self.starting_age) | (age_arr > self.last_age)
        if np.any(outside):
            bad = np.unique(age_arr[outside])[:5].tolist()
            raise ValueError(
                f"{self.name}: age(s) {bad} outside the table "
                f"({self.starting_age} to {self.last_age})"
            )
        return(age_arr.astype(int) - self.starting_age)

    def qx(self, age: int | np.ndarray) -> float | np.ndarray:
        # Works for one age (returns a float) or an array of ages (returns an array)
        return(self.qx_table[self.age_index(age)])

#returns array with (0px 1px 2px ... kpx)
# One age in: 1-D array of length k + 1.
# Array of ages in: 2-D array, one row per age, k + 1 columns.
def kpx(table: LifeTable, age: int | np.ndarray, k: int) -> np.ndarray:
    if not table.is_closed:
        raise ValueError(
            f"{table.name}: kpx needs a closed table (q = 1 at the last age), "
            f"but q at age {table.last_age} is {table.qx_table[-1]}"
        )
    if isinstance(k, bool) or not isinstance(k, (int, np.integer)) or k < 0:
        raise ValueError(f"k must be a whole number of years, 0 or more, got {k!r}")
    start = table.age_index(age)  # raises if any age is not in the table

    # survival[i] = chance a life at the table's first age reaches first age + i,
    # i.e. l(first age + i) / l(first age). It has number_of_ages + 1 entries; the
    # last is 0 because the table is closed.
    survival = np.concat(([1.0], np.cumprod(1 - table.qx_table)))

    # kpx = l(x+k) / l(x). Build every (age, k) position at once; positions past
    # the end are capped at the last entry, which is 0.
    positions = np.minimum(start[..., None] + np.arange(k + 1), table.number_of_ages)
    return(survival[positions] / survival[start][..., None])

    




