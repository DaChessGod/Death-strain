"""Read the population CSVs into the arrays population.py expects.

Claude-written (12 Dec 2026), "Build population.py" thread. Lives outside
engine/ so the engine never touches files; uses only the csv module, so the
browser worker can use it too (with the files fetched into Pyodide's disk).
"""

import csv
from pathlib import Path

import numpy as np

from deathstrain.population import (
    CONDITION_ORDER,
    N_AGE_BANDS,
    N_BMI,
    N_DEPENDANTS,
    N_EDUCATION,
    N_INCOME,
    N_OCCUPATION,
    N_SEXES,
    AgeSexShares,
    PopulationAssumptions,
    TraitTables,
)

REPO = Path(__file__).resolve().parent.parent
TRAITS_DIR = REPO / "data" / "traits"
AGE_SEX_FILE = REPO / "data" / "population" / "gauteng_age_sex_2026.csv"

AGE_BANDS = ("18-24", "25-34", "35-44", "45-54", "55-64", "65-74", "75+")
SEXES = ("male", "female")  # index = People.sex code
BMI_BANDS = ("<18.5", "18.5-24.9", "25-29.9", "30-34.9", "35+")


def _rows(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _code(value: str, n: int) -> int:
    """'1'..'n' -> index 0..n-1"""
    i = int(value) - 1
    if not 0 <= i < n:
        raise ValueError(f"code {value!r} out of range 1 to {n}")
    return i


def _fill(path: Path, shape: tuple, index_of, keep=lambda row: True) -> np.ndarray:
    """Build an array of `shape` from a CSV; index_of(row) gives each row's cell.

    Every cell must be filled exactly once.
    """
    out = np.full(shape, np.nan)
    for row in _rows(path):
        if not keep(row):
            continue
        idx = index_of(row)
        if not np.isnan(out[idx]):
            raise ValueError(f"{path.name}: cell {idx} appears twice")
        out[idx] = float(row["p"])
    if np.isnan(out).any():
        raise ValueError(f"{path.name}: {int(np.isnan(out).sum())} cells missing")
    return out


def load_trait_tables(folder: Path = TRAITS_DIR) -> TraitTables:
    folder = Path(folder)
    age, sex, bmi = AGE_BANDS.index, SEXES.index, BMI_BANDS.index
    a, s = N_AGE_BANDS, N_SEXES

    def dep_index(value: str) -> int:
        return 5 if value == "5+" else int(value)

    return TraitTables(
        education=_fill(
            folder / "a_pop_edu.csv",
            (a, s, N_EDUCATION),
            lambda r: (age(r["age_band"]), sex(r["sex"]), _code(r["education"], N_EDUCATION)),
        ),
        income=_fill(
            folder / "a_pop_inc.csv",
            (N_EDUCATION, N_INCOME),
            lambda r: (_code(r["education"], N_EDUCATION), _code(r["income_band"], N_INCOME)),
        ),
        # Employed rows only: occupation_class is the person's usual occupation.
        # The not-employed shares in the same file are not used yet.
        occupation=_fill(
            folder / "a_pop_occ.csv",
            (N_EDUCATION, N_OCCUPATION),
            lambda r: (_code(r["education"], N_EDUCATION), _code(r["occupation_class"], N_OCCUPATION)),
            keep=lambda r: r["row_type"] == "employed",
        ),
        smoker=_fill(
            folder / "a_pop_smk.csv",
            (s, N_INCOME),
            lambda r: (sex(r["sex"]), _code(r["income_band"], N_INCOME)),
        ),
        bmi=_fill(
            folder / "a_pop_bmi.csv",
            (a, s, N_BMI),
            lambda r: (age(r["age_band"]), sex(r["sex"]), bmi(r["bmi_band"])),
        ),
        # prev_total = what a medical exam would find; diagnosed_share not used yet
        conditions=_fill(
            folder / "a_pop_cond.csv",
            (len(CONDITION_ORDER), a, s, N_BMI),
            lambda r: (
                CONDITION_ORDER.index(r["condition"]),
                age(r["age_band"]),
                sex(r["sex"]),
                bmi(r["bmi_band"]),
            ),
            keep=lambda r: r["category"] == "prev_total",
        ),
        hiv=_fill(
            folder / "a_pop_hiv.csv",
            (a, s, N_INCOME),
            lambda r: (age(r["age_band"]), sex(r["sex"]), _code(r["income_band"], N_INCOME)),
        ),
        dependants=_fill(
            folder / "a_pop_dep.csv",
            (a, s, N_DEPENDANTS),
            lambda r: (age(r["age_band"]), sex(r["sex"]), dep_index(r["dependants"])),
        ),
        home_loan=_fill(
            folder / "a_pop_bond.csv",
            (a, N_INCOME),
            lambda r: (age(r["age_band"]), _code(r["income_band"], N_INCOME)),
        ),
    )


def load_age_sex_shares(path: Path = AGE_SEX_FILE) -> AgeSexShares:
    rows = _rows(Path(path))
    groups = sorted({(float(r["age_lower"]), float(r["age_upper"])) for r in rows})
    share = np.full((len(groups), N_SEXES), np.nan)
    for r in rows:
        g = groups.index((float(r["age_lower"]), float(r["age_upper"])))
        share[g, SEXES.index(r["sex"])] = float(r["share"])
    if np.isnan(share).any():
        raise ValueError(f"{Path(path).name}: some (age group, sex) cells are missing")
    return AgeSexShares(
        lower=np.array([g[0] for g in groups]),
        upper=np.array([g[1] for g in groups]),
        share=share,
    )


def load_population_assumptions(**overrides) -> PopulationAssumptions:
    """Default assumptions from the repo's CSVs; overrides e.g. frailty_variance=0.2."""
    from loaders.mortality import load_old_age_survival  # old ages follow the WPP survival curve

    overrides.setdefault("old_age_weights", load_old_age_survival())
    return PopulationAssumptions(
        age_sex=load_age_sex_shares(), traits=load_trait_tables(), **overrides
    )
