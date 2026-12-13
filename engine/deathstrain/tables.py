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



# ===========================================================================
# Part 2: select tables, assurances, annuities, premiums, uploads, ratio borrowing
# Claude-assisted (13 Dec 2026) to Devon's checklist; logged in docs/AUTHORSHIP.md.
# Notation follows A213/CM1 and Formulae and Tables (F&T):
#   q_[x]+k   mortality at duration k for a life selected (underwritten) at age x
#   kp_[x]    probability the life survives k years = prod_{r<k} (1 - q_[x]+r)
#   A1(x:n)   = sum_{k=0}^{n-1} v^(k+1) kp_x q_[x]+k     (term assurance, paid at end of year of death)
#   a..(x:n)  = sum_{k=0}^{n-1} v^k kp_x                  (n-year annuity-due)
# Age convention: age last birthday (Devon's decision, 13 Dec 2026): x is a whole number.
# ===========================================================================

@dataclass(frozen=True)
class SelectTable:
    """A select-and-ultimate table: q_[x]+d for entry age x and duration d < s, then ultimate.

    select_q[i, d] = q_[x_i]+d for entry_ages[i] = x_i, d = 0..s-1 (entry age x duration,
    the layout of data/tables/*_select.csv). For d >= s the rate is the ultimate
    q_(x+d) taken from `ultimate`. s is 2 for AM92/AF92 and 3 for SA85-90.
    """
    select_q: np.ndarray
    entry_ages: np.ndarray
    ultimate: LifeTable
    name: str

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError(f"Select table needs a non-empty name, got {self.name!r}")
        if not isinstance(self.ultimate, LifeTable):
            raise ValueError(f"{self.name}: ultimate must be a LifeTable")
        sel = np.asarray(self.select_q, dtype=float)
        ages = np.asarray(self.entry_ages)
        if sel.ndim != 2 or ages.ndim != 1:
            raise ValueError(f"{self.name}: select_q must be 2-D (entry age x duration), entry_ages 1-D")
        if sel.shape[0] != ages.size or sel.shape[0] == 0 or sel.shape[1] == 0:
            raise ValueError(
                f"{self.name}: select_q has shape {sel.shape} but {ages.size} entry ages"
            )
        if not np.issubdtype(ages.dtype, np.number) or np.any(ages != np.round(ages)):
            raise ValueError(f"{self.name}: entry ages must be whole numbers")
        ages = ages.astype(int)
        order = np.argsort(ages, kind="stable")
        ages, sel = ages[order], sel[order]
        if not np.all(np.diff(ages) == 1):
            raise ValueError(f"{self.name}: entry ages must go up by 1 with no gaps or repeats")
        if not np.all((sel >= 0) & (sel <= 1)):  # also catches NaN
            raise ValueError(f"{self.name}: select q values must be between 0 and 1")
        if ages[0] < self.ultimate.starting_age:
            raise ValueError(
                f"{self.name}: entry ages start at {ages[0]} but the ultimate table starts at "
                f"{self.ultimate.starting_age}"
            )
        ages.setflags(write=False)
        sel.setflags(write=False)
        object.__setattr__(self, "select_q", sel)
        object.__setattr__(self, "entry_ages", ages)

    @property
    def select_period(self) -> int:
        return int(self.select_q.shape[1])

    @property
    def first_entry_age(self) -> int:
        return int(self.entry_ages[0])

    @property
    def last_entry_age(self) -> int:
        return int(self.entry_ages[-1])


Basis = LifeTable | SelectTable  # anything the pricing functions accept


def _check_n(n, what: str = "n") -> int:
    if isinstance(n, bool) or not isinstance(n, (int, np.integer)) or n < 1:
        raise ValueError(f"{what} must be a whole number of years, 1 or more, got {n!r}")
    return int(n)


def _check_i(i) -> float:
    if isinstance(i, bool) or not np.isscalar(i) or not np.isfinite(i) or i <= -1:
        raise ValueError(f"interest rate i must be a finite number above -1, got {i!r}")
    return float(i)


def _check_mult(m) -> float:
    if isinstance(m, bool) or not np.isscalar(m) or not np.isfinite(m) or m < 0:
        raise ValueError(f"basis multiplier m must be a finite number, 0 or more, got {m!r}")
    return float(m)


def apply_multiplier(q: float | np.ndarray, mult: float) -> float | np.ndarray:
    """Basis multiplier: q^b = min(1, m q^tab). m = 0 gives no deaths; m large caps at 1."""
    return np.minimum(1.0, _check_mult(mult) * np.asarray(q, dtype=float))[()]


def _ultimate_q(table: LifeTable, attained: np.ndarray) -> np.ndarray:
    """q at attained ages. Past the end of a closed table q = 1; an open table refuses."""
    past = attained > table.last_age
    if np.any(past) and not table.is_closed:
        raise ValueError(
            f"{table.name}: table is open (last q is below 1) but ages up to "
            f"{int(attained.max())} are needed (last age {table.last_age}). "
            f"Close it first with close_table()"
        )
    q = table.qx(np.where(past, table.last_age, attained))  # age_index raises below the start
    return np.where(past, 1.0, q)


def q_path(basis: Basis, ages: int | np.ndarray, n: int, mult: float = 1.0) -> np.ndarray:
    """q_[x]+k for k = 0..n-1, for every entry age x at once: shape (len(ages), n).

    A LifeTable gives q_(x+k) (ultimate: no selection). A SelectTable gives q_[x]+k for
    k below the select period and q_(x+k) after it. The basis multiplier is applied
    last: min(1, m q). A single age gives a 1-D array of length n.
    """
    n = _check_n(n)
    ages_arr = np.asarray(ages)
    scalar = ages_arr.ndim == 0
    ages_arr = np.atleast_1d(ages_arr)
    if not np.issubdtype(ages_arr.dtype, np.number) or np.any(ages_arr != np.round(ages_arr)):
        raise ValueError(f"ages must be whole numbers, got {ages!r}")
    ages_arr = ages_arr.astype(int)
    d = np.arange(n)
    attained = ages_arr[:, None] + d  # shape (N, n)

    if isinstance(basis, SelectTable):
        outside = (ages_arr < basis.first_entry_age) | (ages_arr > basis.last_entry_age)
        if np.any(outside):
            raise ValueError(
                f"{basis.name}: entry age(s) {np.unique(ages_arr[outside])[:5].tolist()} outside "
                f"the select table ({basis.first_entry_age} to {basis.last_entry_age}); "
                f"use the ultimate table there"
            )
        q = _ultimate_q(basis.ultimate, attained)
        s = min(basis.select_period, n)
        rows = ages_arr - basis.first_entry_age
        q[:, :s] = basis.select_q[rows, :s]
    elif isinstance(basis, LifeTable):
        q = _ultimate_q(basis, attained)
    else:
        raise ValueError(f"basis must be a LifeTable or SelectTable, got {type(basis).__name__}")
    q = apply_multiplier(q, mult)
    return q[0] if scalar else q


class _Cohort:
    """Survival and discount arrays for one set of entry ages (internal helper)."""

    def __init__(self, basis: Basis, ages, n: int, i: float, mult: float):
        self.n = _check_n(n)
        self.i = _check_i(i)
        self.v = 1.0 / (1.0 + self.i)
        self.scalar = np.asarray(ages).ndim == 0
        self.q = np.atleast_2d(q_path(basis, ages, n, mult))          # (N, n)
        p = 1.0 - self.q
        # kp[:, k] = kp_[x] for k = 0..n-1
        self.kp = np.concat((np.ones((p.shape[0], 1)), np.cumprod(p, axis=1)[:, :-1]), axis=1)
        self.np_x = self.kp[:, -1] * p[:, -1]                          # n p_[x]
        self.k = np.arange(n)

    def out(self, x: np.ndarray) -> float | np.ndarray:
        return x[0] if self.scalar else x


def assurance(basis: Basis, ages, n: int, i: float, mult: float = 1.0) -> float | np.ndarray:
    """A¹(x:n) = sum_k v^(k+1) kp_[x] q_[x]+k : term assurance, 1 paid at end of year of death.

    Vectorised over entry ages. With n beyond the table's last age on a closed table the
    life is certain to die by then (whole-life-like). mult is the basis multiplier.
    """
    c = _Cohort(basis, ages, n, i, mult)
    return c.out((c.v ** (c.k + 1) * c.kp * c.q).sum(axis=1))


def assurance_squared(basis: Basis, ages, n: int, i: float, mult: float = 1.0) -> float | np.ndarray:
    """²A¹(x:n): the same sum at the doubled force of interest, i.e. at rate (1+i)² - 1.

    Used for Var(Z) = ²A¹ - (A¹)², the variance of the present value of the benefit
    and so of the loss at issue.
    """
    i = _check_i(i)
    return assurance(basis, ages, n, (1.0 + i) ** 2 - 1.0, mult)


def annuity_due(basis: Basis, ages, n: int, i: float, mult: float = 1.0) -> float | np.ndarray:
    """ä(x:n) = sum_{k=0}^{n-1} v^k kp_[x] : n-year annuity-due of 1 a year."""
    c = _Cohort(basis, ages, n, i, mult)
    return c.out((c.v ** c.k * c.kp).sum(axis=1))


def annuity_due_mthly(
    basis: Basis, ages, n: int, i: float, mult: float = 1.0,
    frequency: int = 4, method: str = "udd",
) -> float | np.ndarray:
    """ä^(m)(x:n): n-year annuity-due paying 1/m at the start of each m-th of a year.

    ä^(m) = (1/m) sum_{k=0}^{n-1} sum_{j=0}^{m-1} v^(k+j/m) kp_[x] * (j/m)p_[x]+k, with the
    survival within year of age k+1 given by:
      "udd"       (j/m)p = 1 - (j/m) q                  (uniform distribution of deaths)
      "cfm"       (j/m)p = (1 - q)^(j/m)                (constant force)
      "woolhouse" the first-order approximation  ä - (m-1)/(2m) (1 - v^n np_[x])
                  (the form in F&T/A213; ignores the second-order term)
    The interest rate i is the effective annual rate, so the j/m exponent is exact
    (no rounding of i^(m)). frequency = 1 returns ä(x:n) for every method.
    """
    if isinstance(frequency, bool) or not isinstance(frequency, (int, np.integer)) or frequency < 1:
        raise ValueError(f"frequency must be a whole number, 1 or more, got {frequency!r}")
    if not isinstance(method, str) or method.lower() not in ("udd", "cfm", "woolhouse"):
        raise ValueError(f"method must be 'udd', 'cfm' or 'woolhouse', got {method!r}")
    method = method.lower()
    m = int(frequency)
    c = _Cohort(basis, ages, n, i, mult)
    a = (c.v ** c.k * c.kp).sum(axis=1)
    if method == "woolhouse":
        return c.out(a - (m - 1) / (2 * m) * (1.0 - c.v ** c.n * c.np_x))
    frac = np.arange(m) / m                                   # j/m
    if method == "udd":
        within = 1.0 - frac[None, None, :] * c.q[:, :, None]  # (N, n, m)
    else:
        within = (1.0 - c.q[:, :, None]) ** frac[None, None, :]
    pv = (c.v ** c.k * c.kp)[:, :, None] * c.v ** frac[None, None, :] * within
    return c.out(pv.sum(axis=(1, 2)) / m)


def net_premium(
    basis: Basis, ages, n: int, i: float, sum_assured: float = 1.0, mult: float = 1.0,
    pay_term: int | None = None, frequency: int = 1, method: str = "udd",
) -> float | np.ndarray:
    """Annual net premium P from the equivalence principle: P ä = S A¹(x:n).

    pay_term t <= n gives a limited-pay policy (premiums for t years, cover for n):
    P = S A¹(x:n) / ä(x:t). frequency m > 1 means the annual premium is paid in m
    instalments of P/m at the start of each m-th year, so the divisor is ä^(m)(x:t)
    (see annuity_due_mthly for `method`). The result is always the ANNUAL amount.
    """
    n = _check_n(n)
    t = n if pay_term is None else _check_n(pay_term, "pay_term")
    if t > n:
        raise ValueError(f"pay_term ({t}) cannot exceed the term n ({n})")
    if not np.isscalar(sum_assured) or not np.isfinite(sum_assured) or sum_assured < 0:
        raise ValueError(f"sum_assured must be a finite number, 0 or more, got {sum_assured!r}")
    a = annuity_due_mthly(basis, ages, t, i, mult, frequency, method)
    return sum_assured * assurance(basis, ages, n, i, mult) / a


# ---------------------------------------------------------------------------
# Uploaded tables
# ---------------------------------------------------------------------------

# Age range an uploaded table must cover for the game (assumed): population enters at 18
# and policies are sold to about 60 with terms up to 40, so cover to 100.
A_TAB_UPLOAD_AGES = (18, 100)
# How far an uploaded table's average level may sit from the reference before a warning
# (ratio of geometric means of q over the common ages). Assumption A-TAB-FAR.
A_TAB_FAR_RATIO = (0.2, 5.0)


@dataclass(frozen=True)
class UploadResult:
    table: LifeTable
    warnings: tuple[str, ...]
    fit: LogitFit | None        # set when an open table was closed
    join_age: int | None        # first extrapolated age (for charting the join)


def upload_table(
    ages, qx, name: str, reference: LifeTable | None = None,
    required_ages: tuple[int, int] = A_TAB_UPLOAD_AGES,
) -> UploadResult:
    """Validate a player's (age, q_x) upload and turn it into a LifeTable basis.

    Rejects (ValueError, message names the problem): fewer than 2 rows, ages or q that are
    not numbers, repeated/gapped ages, q outside [0, 1] or NaN, an early q = 1, or a table
    that does not cover `required_ages` once closed. An open table (last q < 1) is closed
    with close_table on `reference` (required in that case); the result reports
    the fit and the first extrapolated age so the front end can chart the join.
    Warnings (not errors): the table's level is far from the reference (geometric-mean ratio
    outside A_TAB_FAR_RATIO), q falls with age over the last published ages, q falls at
    the join, or the table covers more than the game range only by extrapolation.
    A SelectTable cannot be uploaded: use a LifeTable (ultimate).
    """
    try:
        a = np.asarray(ages, dtype=float)
        q = np.asarray(qx, dtype=float)
    except (TypeError, ValueError):
        raise ValueError("upload: ages and q_x must all be numbers") from None
    if a.ndim != 1 or q.ndim != 1 or a.size < 2:
        raise ValueError("upload: need two columns (age, q_x) with at least 2 rows")
    if not (np.all(np.isfinite(a)) and np.all(np.isfinite(q))):
        raise ValueError("upload: ages and q_x must be finite numbers (no blanks or NaN)")
    table = LifeTable(qx_table=q, ages=a, name=name)  # raises on gaps, range, early q = 1

    warnings: list[str] = []
    fit, join_age = None, None
    if not table.is_closed:
        if reference is None:
            raise ValueError(f"{name}: table is open and no reference table was given to close it")
        table, fit = close_table(table, reference)
        join_age = fit.last_data_age + 1
        warnings.append(
            f"{name}: the table stops at age {fit.last_data_age} with q below 1, so ages "
            f"{join_age} onwards are extrapolated with a logit fit on {reference.name} "
            f"(beta = {fit.beta:.2f}); this is an assumption, not your data"
        )
        published_last = table.qx(fit.last_data_age)
        if table.qx(join_age) < published_last:
            warnings.append(
                f"{name}: q falls from {published_last:.4f} at age {fit.last_data_age} to "
                f"{table.qx(join_age):.4f} at {join_age}, where the extrapolation joins"
            )

    lo, hi = required_ages
    if table.starting_age > lo or table.last_age < hi:
        raise ValueError(
            f"{name}: the game needs ages {lo} to {hi} but the table covers "
            f"{table.starting_age} to {table.last_age}"
        )

    # q falling with age over the published ages (after 30, where mortality should rise)
    order = np.argsort(a)
    a_s, q_s = a[order], q[order]
    later = (a_s[1:] >= 30) & (q_s[1:] < q_s[:-1] * 0.999) & (q_s[1:] < 1)
    if np.any(later):
        warnings.append(
            f"{name}: q falls with age at {int(later.sum())} age(s) after 30, first at "
            f"{int(a_s[1:][later][0])}; check the file"
        )

    if reference is not None:
        common = np.arange(max(table.starting_age, reference.starting_age, 30),
                           min(int(a.max()), reference.last_age) + 1)
        qt, qr = table.qx(common), reference.qx(common)
        ok = (qt > 0) & (qr > 0) & (qt < 1) & (qr < 1)
        if np.any(ok):
            ratio = float(np.exp(np.mean(np.log(qt[ok]) - np.log(qr[ok]))))
            if not (A_TAB_FAR_RATIO[0] <= ratio <= A_TAB_FAR_RATIO[1]):
                warnings.append(
                    f"{name}: on average q is {ratio:.2f} times {reference.name} over ages "
                    f"{common[ok][0]}-{common[ok][-1]}; far from the reference, check units"
                )
    return UploadResult(table=table, warnings=tuple(warnings), fit=fit, join_age=join_age)


# ---------------------------------------------------------------------------
# Ratio borrowing (spec 4.2.1)
# ---------------------------------------------------------------------------

# Share of category 1 (female) in the 1985-90 SA data that SA85-90 is built from.
# NO SOURCE FOUND: assumption A-TAB-PFEM, to be confirmed by Devon (default 0.25 = a
# male-dominated insured book; p = 0.5 gives a 50/50 mix, p = 0 treats SA85-90 as male).
A_TAB_PFEM = 0.25


def ratio_borrow(
    q_sa: float | np.ndarray, ratio: float | np.ndarray, p: float | np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """Split a unisex rate into two categories using a borrowed ratio R = q1 / q0.

    The mix is constrained to reproduce the original: q_SA = p q1 + (1-p) q0 with q1 = R q0,
        q0 = q_SA / (1 + p (R - 1)),   q1 = R q0.
    Returns (q0, q1) (e.g. male, female). p is the share of category 1 in the data the
    table was built from. Both outputs are capped at 1; if the cap binds the weighted
    average falls short of q_SA there.
    """
    q_sa = np.asarray(q_sa, dtype=float)
    r = np.asarray(ratio, dtype=float)
    p = np.asarray(p, dtype=float)
    if np.any(~np.isfinite(r)) or np.any(r < 0):
        raise ValueError("ratio must be finite and 0 or more")
    if np.any(~((p >= 0) & (p <= 1))):
        raise ValueError(f"p must be between 0 and 1, got {p!r}")
    q0 = q_sa / (1.0 + p * (r - 1.0))
    q1 = r * q0
    return np.minimum(q0, 1.0)[()], np.minimum(q1, 1.0)[()]


def ratio_borrow_table(
    sa: Basis, num: LifeTable, den: LifeTable, p: float = A_TAB_PFEM,
    names: tuple[str, str] | None = None,
) -> tuple[Basis, Basis]:
    """Category tables (q0, q1) from a unisex table, e.g. male and female SA85-90.

    R_x = num_x / den_x at ATTAINED age x (e.g. AF92 / AM92 ultimate), held at the first
    common age below it and at the last common age above it (assumption A-TAB-RATIO). The same
    R and p are used for select and ultimate rates, so the weighted average equals the
    original at every (entry age, duration) cell. `sa` may be a LifeTable or SelectTable
    and the result has the same type. names = (name0, name1).
    """
    lo, hi = max(num.starting_age, den.starting_age), min(num.last_age, den.last_age)
    if lo > hi:
        raise ValueError("ratio tables have no ages in common")
    common = np.arange(lo, hi + 1)
    r_common = num.qx(common) / np.where(den.qx(common) > 0, den.qx(common), np.nan)
    if np.any(~np.isfinite(r_common)):
        raise ValueError(f"{den.name} has q = 0 at some age, so the ratio is undefined")

    def ratio_at(age: np.ndarray) -> np.ndarray:
        return r_common[np.clip(age, lo, hi) - lo]

    n0, n1 = names or (f"{sa.name} (cat 0)", f"{sa.name} (cat 1)")
    ult = sa.ultimate if isinstance(sa, SelectTable) else sa
    ult0, ult1 = ratio_borrow(ult.qx_table, ratio_at(ult.ages), p)
    t0 = LifeTable(qx_table=ult0, ages=ult.ages, name=n0)
    t1 = LifeTable(qx_table=ult1, ages=ult.ages, name=n1)
    if isinstance(sa, LifeTable):
        return t0, t1
    attained = sa.entry_ages[:, None] + np.arange(sa.select_period)
    s0, s1 = ratio_borrow(sa.select_q, ratio_at(attained), p)
    return (SelectTable(s0, sa.entry_ages, t0, n0), SelectTable(s1, sa.entry_ages, t1, n1))
