"""Reads the mortality files: WPP life tables and the Gauteng life expectancy target.

Claude-assisted (12 Dec 2026): written to Devon's design in the "Build mortality.py" thread.
"""

import csv
from pathlib import Path

import numpy as np

from deathstrain.tables import LifeTable, SelectTable, close_table

DATA = Path(__file__).resolve().parent.parent / "data"
SEXES = ("male", "female")  # index = People.sex


REFERENCE_FILES = {"male": "am92_ultimate.csv", "female": "af92_ultimate.csv"}


def load_wpp_table(sex: str, folder: Path = DATA / "tables", extend: bool = True) -> LifeTable:
    """WPP 2024 South Africa single-age table for 'male' or 'female'.

    WPP's own table stops at 100 with q = 1 (a 100+ group), so everyone reaching 100 would
    die within the step. With extend=True (default) the published ages 0 to 99 are kept and
    ages 100 to 120 are projected with tables.close_table, using AM92 (men) or AF92 (women)
    as the reference shape. Published rates are never changed.
    """
    if sex not in SEXES:
        raise ValueError(f"sex must be 'male' or 'female', got {sex!r}")
    raw = np.loadtxt(folder / f"wpp2024_za_{sex}.csv", delimiter=",", skiprows=1)
    table = LifeTable(qx_table=raw[:, 1], ages=raw[:, 0].astype(int), name=f"WPP2024 ZA {sex}")
    if not extend:
        return table
    open_table = LifeTable(qx_table=raw[:-1, 1], ages=raw[:-1, 0].astype(int), name=table.name)  # drop q100 = 1
    ref_raw = np.loadtxt(folder / REFERENCE_FILES[sex], delimiter=",", skiprows=1)
    reference = LifeTable(qx_table=ref_raw[:, 1], ages=ref_raw[:, 0].astype(int), name=REFERENCE_FILES[sex][:4].upper())
    closed, _ = close_table(open_table, reference)
    return LifeTable(qx_table=closed.qx_table, ages=closed.ages, name=f"WPP2024 ZA {sex} to {closed.last_age}")


def load_old_age_survival(first_age: int = 80, last_age: int = 110) -> np.ndarray:
    """Survival weights [sex, age] for first_age to last_age - 1, from the extended WPP tables.

    Used to spread the open 80+ group of the starting population: a stationary population
    has as many people at each age as l_x, so there are fewer 98-year-olds than 81-year-olds.
    Weights are the average of l_x and l_(x+1) over each year of age, scaled so l_80 = 1.
    """
    out = []
    for sex in SEXES:
        t = load_wpp_table(sex)
        q = t.qx_table
        l = np.concatenate([[1.0], np.cumprod(1 - q)])  # l[a] = survivors to exact age a (age 0 = 1)
        w = 0.5 * (l[first_age : last_age] + l[first_age + 1 : last_age + 1])
        out.append(w / w[0])
    return np.array(out)


def load_gauteng_e0(period: str = "2021-2026", path: Path = DATA / "population" / "gauteng_e0_by_sex.csv") -> dict:
    """Gauteng life expectancy at birth by sex for one period, as {'male': e0, 'female': e0}."""
    with open(path, newline="", encoding="utf-8") as f:
        found = {row["sex"]: float(row["e0"]) for row in csv.DictReader(f) if row["period"] == period}
    if set(found) != set(SEXES):
        raise ValueError(f"{path.name}: no male and female e0 for period {period!r}")
    return found


def load_gauteng_e0_2026(path: Path = DATA / "population" / "gauteng_e0_by_sex.csv") -> dict:
    """Gauteng life expectancy at birth for 2026 by sex, as {'male': e0, 'female': e0}.

    Stats SA publishes Gauteng only as the 2021-2026 period average, which is below 2026
    itself (it contains the 2021 COVID dip and the years of recovery). The 2026 figure is
    estimated as: national 2026 + (Gauteng 2021-2026 average - mean of national 2022 to 2026).
    The national and Gauteng numbers are both on Stats SA's basis, which is about 3 years
    above WPP for men: the province multiplier M_prov therefore moves the WPP table to Stats
    SA's level as well as to Gauteng's (WPP basis + Gauteng gap).
    """
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    out = {}
    for sex in SEXES:
        value = {r["period"]: float(r["e0"]) for r in rows if r["sex"] == sex}
        years = [value[f"{y} (national)"] for y in range(2022, 2027)]
        out[sex] = value["2026 (national)"] + (value["2021-2026"] - sum(years) / len(years))
    return out


def load_ultimate_table(stem: str, name: str, folder: Path = DATA / "tables") -> LifeTable:
    """An `age, q_x` file such as stem="am92" (reads am92_ultimate.csv) as a LifeTable."""
    raw = np.loadtxt(folder / f"{stem}_ultimate.csv", delimiter=",", skiprows=1)
    return LifeTable(qx_table=raw[:, 1], ages=raw[:, 0].astype(int), name=name)


def load_select_table(stem: str, name: str, folder: Path = DATA / "tables") -> SelectTable:
    """Select-and-ultimate table from `<stem>_select.csv` (entry_age, q_sel_0, q_sel_1, ...)
    and `<stem>_ultimate.csv`, e.g. stem="am92" or "sa8590_light". Claude-assisted (13 Dec 2026).
    """
    raw = np.loadtxt(folder / f"{stem}_select.csv", delimiter=",", skiprows=1)
    return SelectTable(
        select_q=raw[:, 1:], entry_ages=raw[:, 0].astype(int),
        ultimate=load_ultimate_table(stem, f"{name} ultimate", folder), name=name,
    )
