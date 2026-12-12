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

        # q = 1 means nobody survives the year, so it may only be the last age:
        # any later age could never be reached (and kpx would divide 0 by 0).
        early_ones = ages[:-1][qx_table[:-1] == 1]
        if early_ones.size:
            raise ValueError(
                f"{self.name}: q = 1 is only allowed at the last age ({ages[-1]}), "
                f"but found it at age(s) {early_ones[:5].tolist()}"
            )

        # Open tables (last q below 1) are kept as published: is_closed reports it,
        # and close_table() extends them explicitly (decision, 12 Dec 2026).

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
    if isinstance(k, bool) or not isinstance(k, (int, np.integer)) or k < 0:
        raise ValueError(f"k must be a whole number of years, 0 or more, got {k!r}")
    start = table.age_index(age)  # raises if any age is not in the table

    # Open table (last q below 1): its data reaches last age + 1, so x + k may not
    # go past that. Same rule as hqu.
    if not table.is_closed:
        too_far = start + k > table.number_of_ages
        if np.any(too_far):
            bad = (np.unique(np.asarray(start)[too_far]) + table.starting_age)[:5].tolist()
            raise ValueError(
                f"{table.name}: table is open (last q is below 1), so it cannot be used "
                f"past age {table.last_age + 1}; fails for age(s) {bad} with k = {k}. "
                f"Close it first with close_table()"
            )

    # survival[i] = chance a life at the table's first age reaches first age + i,
    # i.e. l(first age + i) / l(first age). It has number_of_ages + 1 entries; for a
    # closed table the last is 0 (q = 1 at the last age).
    survival = np.concat(([1.0], np.cumprod(1 - table.qx_table)))

    # kpx = l(x+k) / l(x). Build every (age, k) position at once; positions past
    # the end (closed tables only, after the check above) are capped at the last
    # entry, which is 0.
    positions = np.minimum(start[..., None] + np.arange(k + 1), table.number_of_ages)
    return(survival[positions] / survival[start][..., None])


# h_q_u: chance that a life aged exactly u dies within the next h years (any h >= 0).
# The period is split at each birthday it crosses, and the method is applied
# within each year of age. In practice that means working out l at fractional
# ages and taking h_q_u = 1 - l(u + h) / l(u), where for whole age x and 0 <= s < 1:
#   UDD: l(x + s) = l_x (1 - s q_x)      (l falls in a straight line over the year)
#   CFM: l(x + s) = l_x (1 - q_x)^s      (constant force over the year)
# Within one year of age these give the usual h q_x / (1 - t q_x) and 1 - (1 - q_x)^h.
# Past the last age of a closed table l is 0, so q = 1. An open table can only be
# used while u + h stays within its published ages (up to last age + 1).
# u and h can each be a number or an array; arrays must broadcast together.
# Numbers in: a float. Arrays in: an array of the broadcast shape.
def hqu(
    table: LifeTable, u: float | np.ndarray, h: float | np.ndarray, method: str
) -> float | np.ndarray:
    if not isinstance(method, str) or method.lower() not in ("udd", "cfm"):
        raise ValueError(f"method must be 'udd' or 'cfm', got {method!r}")
    method = method.lower()

    u_arr = np.asarray(u, dtype=float)
    h_arr = np.asarray(h, dtype=float)
    if not np.all(np.isfinite(u_arr)):
        raise ValueError(f"{table.name}: age u must be a finite number, got {u!r}")
    table.age_index(np.floor(u_arr))  # raises if u is not within the table's ages
    if np.any(~((h_arr >= 0) & np.isfinite(h_arr))):  # written this way to catch NaN too
        raise ValueError(f"h must be a finite number, 0 or more, got {h!r}")

    end_age = u_arr + h_arr
    if not table.is_closed:
        # Small tolerance so u + h landing a rounding error past last age + 1 still counts
        past_end = end_age > table.last_age + 1 + 1e-9
        if np.any(past_end):
            bad_u = np.broadcast_to(u_arr, past_end.shape)[past_end][:5].tolist()
            raise ValueError(
                f"{table.name}: table is open (last q is below 1), so it cannot be used "
                f"past age {table.last_age + 1}; fails for u = {bad_u}. Close it first "
                f"with close_table()"
            )
        end_age = np.minimum(end_age, table.last_age + 1)

    l_start = _l_at(table, u_arr, method)
    l_end = _l_at(table, end_age, method)
    # l(u) is 0 only under CFM for a life partway through the last year of a closed
    # table (infinite force of mortality there): such a life is certain to die.
    safe_start = np.where(l_start > 0, l_start, 1.0)
    out = np.where(l_start > 0, 1 - l_end / safe_start, 1.0)
    return(out[()])  # [()] turns a 0-d array (numbers in) into a plain float


def _l_at(table: LifeTable, y: np.ndarray, method: str) -> np.ndarray:
    """l at (possibly fractional) ages y, scaled so l at the table's first age is 1.

    y must be at least the first age. Ages at or past last age + 1 of a closed table
    give 0.
    """
    n = table.number_of_ages
    # l at each whole age: entry i is l(first age + i); entry n is l(last age + 1)
    l_whole = np.concat(([1.0], np.cumprod(1 - table.qx_table)))
    # q for each whole age, plus a dummy q = 1 for "last age + 1 and beyond", whose
    # l is already l_whole[n] (0 for a closed table)
    q_ext = np.concat((table.qx_table, [1.0]))

    whole = np.floor(y)
    i = np.minimum((whole - table.starting_age).astype(int), n)
    s = np.where(i < n, y - whole, 0.0)  # past the end, l stays at l_whole[n]
    if method == "udd":
        return(l_whole[i] * (1 - s * q_ext[i]))
    return(l_whole[i] * (1 - q_ext[i]) ** s)


# Complete expectation of life e̊_x for every age in the table, computed
# recursively from the last age down:
#   e̊_x = a_x + p_x * e̊_(x+1),   starting from e̊_last = a_last
# where a_x is the expected time lived during year x by a life alive at x:
#   UDD: a_x = 1 - q_x / 2
#   CFM: a_x = q_x / mu_x, with mu_x = -ln(1 - q_x)   (1 if q_x = 0, 0 if q_x = 1)
# Needs every age to the end of the table, so an open table is refused.
# Returns one value per age, in the same order as table.ages.
def e_complete(table: LifeTable, method: str) -> np.ndarray:
    if not isinstance(method, str) or method.lower() not in ("udd", "cfm"):
        raise ValueError(f"method must be 'udd' or 'cfm', got {method!r}")
    if not table.is_closed:
        raise ValueError(
            f"{table.name}: table is open (last q is below 1), and complete life expectancy needs every "
            f"age to the end of life. Close it first with close_table()"
        )

    q = table.qx_table
    p = 1 - q
    if method.lower() == "udd":
        a = 1 - q / 2
    else:
        a = np.ones_like(q)       # q = 0: the whole year is lived
        a[q == 1] = 0.0           # q = 1: infinite force, no time lived
        some = (q > 0) & (q < 1)
        # log1p(-q) is ln(1 - q), accurate even for very small q
        a[some] = q[some] / -np.log1p(-q[some])

    e = np.empty_like(q)
    e[-1] = a[-1]  # closed table: nobody survives the last year
    for i in range(q.size - 2, -1, -1):
        e[i] = a[i] + p[i] * e[i + 1]
    return(e)


# ---------------------------------------------------------------------------
# Closing an open table
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class LogitFit:
    """What close_table did, so it can be shown in the UI and logged as an assumption."""
    alpha: float              # level shift on the logit scale, anchored at the last data age
    beta: float               # slope: 1 = same age pattern as the reference
    alpha_fitted: float       # least-squares alpha before anchoring (for transparency)
    first_fit_age: int
    last_fit_age: int
    last_data_age: int        # ages above this are extrapolated, not data
    reference_name: str


def _logit(q: np.ndarray) -> np.ndarray:
    return np.log(q / (1 - q))


def _inv_logit(y: np.ndarray) -> np.ndarray:
    return 1 / (1 + np.exp(-y))


def close_table(
    table: LifeTable, reference: LifeTable, fit_years: int = 20
) -> tuple[LifeTable, LogitFit | None]:
    """Extend an open table to the end of a closed reference table.

    Relational logit model on q_x (Brass-type; Brass's original works on l_x):
        logit q_x(table) = alpha + beta * logit q_x(reference)
    beta (and a provisional alpha) are fitted by least squares over the table's
    last `fit_years` ages. alpha is then reset so the curve passes exactly through
    the last published q (decision, 12 Dec 2026): a least-squares line need not go
    through the last point, and without this q could fall where the data ends.
    The anchored curve projects q_x for every age the table is missing, up to the
    reference's last age. The reference is closed (q = 1 at its end), so the
    result is too. Published rates are never changed.

    A closed table is returned unchanged (with fit None).
    """
    if table.is_closed:
        return table, None
    if not reference.is_closed:
        raise ValueError(f"reference {reference.name} must be closed")
    if reference.last_age <= table.last_age:
        raise ValueError(
            f"reference {reference.name} ends at {reference.last_age}, so it cannot "
            f"extend {table.name} past {table.last_age}"
        )
    if (isinstance(fit_years, bool) or not isinstance(fit_years, (int, np.integer))
            or fit_years < 3):
        raise ValueError(f"fit_years must be a whole number, 3 or more, got {fit_years!r}")

    # Fit ages: the table's last `fit_years` ages that the reference also covers,
    # dropping any q of exactly 0 or 1 (their logit is infinite).
    fit_ages = np.arange(max(table.starting_age, reference.starting_age,
                             table.last_age - fit_years + 1), table.last_age + 1)
    q_tab, q_ref = table.qx(fit_ages), reference.qx(fit_ages)
    usable = (q_tab > 0) & (q_tab < 1) & (q_ref > 0) & (q_ref < 1)
    if np.count_nonzero(usable) < 3:
        raise ValueError(
            f"{table.name}: need at least 3 ages with 0 < q < 1 in both tables "
            f"to fit the logit model, found {np.count_nonzero(usable)}"
        )
    beta, alpha_fitted = np.polyfit(_logit(q_ref[usable]), _logit(q_tab[usable]), 1)
    if beta <= 0:
        raise ValueError(
            f"{table.name}: fitted beta = {beta:.3f} (must be positive; the table's "
            f"old-age pattern does not follow {reference.name})"
        )

    # Anchor: choose alpha so that alpha + beta * logit q_ref = logit q_tab at the
    # last data age. Then the first projected q is above the last published q
    # whenever the reference's q rises there (beta > 0).
    q_last, q_ref_last = table.qx(table.last_age), reference.qx(table.last_age)
    if not (0 < q_last < 1 and 0 < q_ref_last < 1):
        raise ValueError(
            f"{table.name}: cannot anchor at age {table.last_age}; need 0 < q < 1 in "
            f"both tables there, got {q_last} and {q_ref_last}"
        )
    alpha = _logit(q_last) - beta * _logit(q_ref_last)

    # Project the missing ages. Where the reference has q = 1 (its last age), the
    # logit is infinite and the projection is exactly 1.
    new_ages = np.arange(table.last_age + 1, reference.last_age + 1)
    q_ref_new = reference.qx(new_ages)
    inside = q_ref_new < 1
    q_new = np.ones_like(q_ref_new)
    q_new[inside] = _inv_logit(alpha + beta * _logit(q_ref_new[inside]))

    closed = LifeTable(
        qx_table=np.concatenate((table.qx_table, q_new)),
        ages=np.concatenate((table.ages, new_ages)),
        name=f"{table.name} (closed with logit on {reference.name})",
    )
    fit = LogitFit(
        alpha=float(alpha), beta=float(beta), alpha_fitted=float(alpha_fitted),
        first_fit_age=int(fit_ages[usable][0]), last_fit_age=int(fit_ages[usable][-1]),
        last_data_age=table.last_age, reference_name=reference.name,
    )
    return closed, fit

