"""Reads the mortality files: WPP life tables and the Gauteng life expectancy target.

Claude-assisted (12 Dec 2026): written to Devon's design in the "Build mortality.py" thread.
"""

import csv
from pathlib import Path

import numpy as np

from deathstrain.tables import LifeTable

DATA = Path(__file__).resolve().parent.parent / "data"
SEXES = ("male", "female")  # index = People.sex


def load_wpp_table(sex: str, folder: Path = DATA / "tables") -> LifeTable:
    """WPP 2024 South Africa single-age table for 'male' or 'female'."""
    if sex not in SEXES:
        raise ValueError(f"sex must be 'male' or 'female', got {sex!r}")
    raw = np.loadtxt(folder / f"wpp2024_za_{sex}.csv", delimiter=",", skiprows=1)
    return LifeTable(qx_table=raw[:, 1], ages=raw[:, 0].astype(int), name=f"WPP2024 ZA {sex}")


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
