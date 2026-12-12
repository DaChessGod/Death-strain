"""Build tidy mortality-table CSVs for Death Strain.

CLAUDE-WRITTEN data-cleaning script (not engine code). See data/README.md.

Sources
  SOA mortality table database (XTbML exports), https://mort.soa.org
    2360  AM92  (CMI, assured lives, male, 2-year select)          D-05
    2361  AF92  (CMI, assured lives, female, 2-year select)        D-11
     993  SA85-90 light (ASSA, 3-year select, unisex)              D-04
     994  SA85-90 heavy                                            D-04
     995  SA85-90 combined                                         D-04
  UN World Population Prospects 2024, complete (single-age) life
  tables, medium variant, 1950-2023 estimates, South Africa (LocID 710)  D-03

Usage
  python scripts/build_tables.py fetch     # download raw files into data/raw/
  python scripts/build_tables.py build     # raw -> data/tables/*.csv
  python scripts/build_tables.py check     # AM92 vs Formulae and Tables
  python scripts/build_tables.py all

Only the standard library and numpy are used.

Output conventions (all CSVs)
  *_ultimate.csv  age, q_x                     q_x = P(die before x+1 | alive at x)
  *_select.csv    entry_age, q_sel_0, q_sel_1[, q_sel_2]
                  q_sel_d = q_{[x]+d}: probability that a life selected at
                  age x dies in policy year d+1. After the select period use
                  the ultimate column at attained age x + d.
  wpp2024_za_{male,female}.csv  age, q_x, m_x, l_x, e_x  (age 100 = 100+, q = 1)
"""
from __future__ import annotations

import csv
import gzip
import io
import sys
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "tables"

SOA_URL = "https://mort.soa.org/Export.aspx?Type=xml&TableIdentity={id}"
SOA_TABLES = {
    # name: (SOA id, how the select block is indexed in the SOA file)
    # "attained": row x holds q[x], q[x-1]+1 (the Formulae and Tables layout).
    #   AF92's SOA description says so ("q[x-t]+t"). AM92 is the same: only that
    #   reading reproduces the printed a_[40] = 20.009 and a_[60] = 14.167 at 4%.
    # "entry": row x holds q[x], q[x]+1, q[x]+2. For SA85-90 only this reading keeps
    #   every select rate at or below the ultimate rate at the same attained age.
    "am92": (2360, "attained"),
    "af92": (2361, "attained"),
    "sa8590_light": (993, "entry"),
    "sa8590_heavy": (994, "entry"),
    "sa8590_combined": (995, "entry"),
}

WPP_URL = ("https://population.un.org/wpp/assets/Excel%20Files/1_Indicator%20(Standard)/"
           "CSV_FILES/WPP2024_Life_Table_Complete_Medium_{sex}_1950-2023.csv.gz")
WPP_LOCID = "710"   # South Africa
WPP_YEAR = "2023"   # latest estimate year in WPP 2024


# --------------------------------------------------------------------------- fetch
def fetch() -> None:
    (RAW / "soa").mkdir(parents=True, exist_ok=True)
    (RAW / "wpp").mkdir(parents=True, exist_ok=True)
    for name, (tid, _) in SOA_TABLES.items():
        dest = RAW / "soa" / f"{tid}.xml"
        print(f"SOA {tid} ({name}) -> {dest}")
        urllib.request.urlretrieve(SOA_URL.format(id=tid), dest)
    # The WPP files are about 200 MB each, so only the South Africa rows are kept.
    for sex in ("Male", "Female"):
        dest = RAW / "wpp" / f"wpp2024_complete_{sex.lower()}_ZA.csv"
        print(f"WPP {sex} (about 200 MB download, keeping LocID {WPP_LOCID}) -> {dest}")
        with urllib.request.urlopen(WPP_URL.format(sex=sex)) as resp:
            # GzipFile handles the multi-member gzip that UN publishes.
            text = io.TextIOWrapper(gzip.GzipFile(fileobj=resp), encoding="utf-8", newline="")
            header = next(text)
            with open(dest, "w", encoding="utf-8", newline="") as f:
                f.write(header)
                for line in text:
                    if line.split(",", 2)[1] == WPP_LOCID:
                        f.write(line)


# --------------------------------------------------------------------------- SOA
def parse_xtbml(path: Path) -> tuple[dict, dict]:
    """Return (select, ultimate) from an SOA XTbML file.

    select:   {row_age: {duration: q}}   (durations as numbered in the file, 1-based)
    ultimate: {age: q}
    """
    root = ET.parse(path).getroot()
    select: dict[int, dict[int, float]] = {}
    ultimate: dict[int, float] = {}
    for table in root.findall("Table"):
        values = table.find("Values")
        outer = list(values)
        if len(outer) == 1 and outer[0].get("t") is None:       # 1-D: ultimate
            for y in outer[0]:
                ultimate[int(y.get("t"))] = float(y.text)
        else:                                                    # 2-D: select
            for ax in outer:
                row = {int(y.get("t")): float(y.text) for y in ax[0] if y.text}
                select[int(ax.get("t"))] = row
    return select, ultimate


def select_to_entry(select: dict, layout: str) -> np.ndarray:
    """Return array [[entry_age, q_sel_0, q_sel_1, ...], ...] in entry-age layout."""
    ages = sorted(select)
    n_dur = max(max(r) for r in select.values())
    rows = []
    for x in ages:
        if layout == "entry":
            qs = [select[x].get(d, np.nan) for d in range(1, n_dur + 1)]
        else:  # attained: duration d for entry age x sits in row x + d - 1
            qs = [select.get(x + d - 1, {}).get(d, np.nan) for d in range(1, n_dur + 1)]
        if np.isnan(qs).any():      # incomplete select row at the table edge
            continue
        rows.append([x, *qs])
    return np.array(rows, dtype=float)


def write_csv(path: Path, header: list[str], rows, fmts: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        for r in rows:
            w.writerow(["" if (isinstance(v, float) and np.isnan(v)) else fmt.format(v)
                        for v, fmt in zip(r, fmts)])


# Values the SOA copy lacks, typed from the printed CM1 *Formulae and Tables*
# (AM92 ultimate pages) by Devon on 12 Dec 2026. The SOA XTbML for table 2360
# starts the ultimate column at 19; F&T extends it back to 17 (radix l_17 = 10,000).
# Check: with these two values, 10,000 x prod(1 - q_17..q_19) gives l_20 = 9982.2006,
# exactly as printed.
FT_EXTRA_ULTIMATE = {"am92": {17: 0.000600, 18: 0.000594}}


def build_soa() -> None:
    for name, (tid, layout) in SOA_TABLES.items():
        select, ult = parse_xtbml(RAW / "soa" / f"{tid}.xml")
        for age, q_extra in FT_EXTRA_ULTIMATE.get(name, {}).items():
            assert age not in ult, f"{name}: F&T extra age {age} already in the SOA data"
            ult[age] = q_extra
        ages = sorted(ult)
        assert ages == list(range(ages[0], ages[-1] + 1)), f"{name}: gap in ultimate ages"
        q = np.array([ult[a] for a in ages])
        assert np.all((q > 0) & (q <= 1)), f"{name}: q outside (0, 1]"
        write_csv(OUT / f"{name}_ultimate.csv", ["age", "q_x"],
                  zip(ages, q), ["{:d}", "{:.6g}"])
        sel = select_to_entry(select, layout)
        nd = sel.shape[1] - 1
        write_csv(OUT / f"{name}_select.csv",
                  ["entry_age"] + [f"q_sel_{d}" for d in range(nd)],
                  [[int(r[0]), *r[1:]] for r in sel], ["{:d}"] + ["{:.6g}"] * nd)
        # Select rates should not exceed the ultimate rate at the same attained age.
        over = [(int(r[0]), d) for r in sel for d in range(nd)
                if not np.isnan(r[1 + d]) and int(r[0]) + d in ult
                and r[1 + d] > ult[int(r[0]) + d] + 1e-12]
        print(f"{name:16s} ult ages {ages[0]}-{ages[-1]}, select entry ages "
              f"{int(sel[0, 0])}-{int(sel[-1, 0])} x {nd} durations"
              + (f"; WARNING select > ultimate at {over[:6]}{'...' if len(over) > 6 else ''}"
                 if over else ""))


# --------------------------------------------------------------------------- WPP
def build_wpp() -> None:
    for sex in ("male", "female"):
        src = RAW / "wpp" / f"wpp2024_complete_{sex}_ZA.csv"
        with open(src, newline="", encoding="utf-8") as f:
            rows = [r for r in csv.DictReader(f)
                    if r["LocID"] == WPP_LOCID and r["Time"] == WPP_YEAR
                    and r["Variant"] == "Medium"]
        rows.sort(key=lambda r: int(r["AgeGrpStart"]))
        ages = [int(r["AgeGrpStart"]) for r in rows]
        assert ages == list(range(0, 101)), f"WPP {sex}: unexpected ages {ages[:3]}..{ages[-3:]}"
        out = [[int(r["AgeGrpStart"]), float(r["qx"]), float(r["mx"]),
                float(r["lx"]), float(r["ex"])] for r in rows]
        out[-1][1] = 1.0  # open interval 100+
        write_csv(OUT / f"wpp2024_za_{sex}.csv", ["age", "q_x", "m_x", "l_x", "e_x"],
                  out, ["{:d}", "{:.6g}", "{:.6g}", "{:.3f}", "{:.4f}"])
        print(f"wpp2024_za_{sex:6s} {WPP_YEAR}: e_0 = {out[0][4]:.2f}, "
              f"45q15 = {1 - out[60][3] / out[15][3]:.3f}")


# --------------------------------------------------------------------------- checks
def load(name: str):
    def read(p):
        with open(p) as f:
            r = list(csv.reader(f))
        return np.array(r[1:], dtype=float)
    return read(OUT / f"{name}_ultimate.csv"), read(OUT / f"{name}_select.csv")


def annuity_due(q_path: np.ndarray, i: float) -> float:
    """Whole-life annuity-due from a path of one-year q's ending in q = 1."""
    v = 1 / (1 + i)
    p = np.concatenate([[1.0], np.cumprod(1 - q_path)[:-1]])
    return float(np.sum(p * v ** np.arange(len(p))))


def check() -> None:
    """Compare AM92 with values printed in Formulae and Tables (4%).

    Reference values are from the AM92 4% pages of the CM1 Formulae and Tables
    (2002 edition), as quoted widely in exam material: l_x with radix
    l_17 = 10,000 on the ultimate table, and the 4% annuity/assurance functions.
    """
    ult, sel = load("am92")
    a0 = int(ult[0, 0])
    q = ult[:, 1]
    i = 0.04
    d = i / (1 + i)
    # l_x ultimate, radix 10,000 at 17 (ages 17-18 added from F&T, see
    # FT_EXTRA_ULTIMATE), so l_x can be compared directly.
    l = np.concatenate([[1.0], np.cumprod(1 - q)])
    lx = lambda x: l[x - a0]
    print("AM92 ultimate checks at 4% (F&T value in brackets):")
    print(f"  l_60 / l_40      = {lx(60) / lx(40):.6f}   [9287.2164 / 9856.2863 = "
          f"{9287.2164 / 9856.2863:.6f}]")
    ref = {40: (20.005, 0.23056), 50: (17.444, 0.32907), 60: (14.134, 0.45640)}
    ok = True
    for x, (a_ref, A_ref) in ref.items():
        a = annuity_due(q[x - a0:], i)
        A = 1 - d * a
        flag = "ok" if (round(a, 3) == a_ref and round(A, 5) == A_ref) else "MISMATCH"
        ok &= flag == "ok"
        print(f"  x={x}: a_x = {a:.3f} [{a_ref}]   A_x = {A:.5f} [{A_ref:.5f}]  {flag}")
    # Select: q[x], q[x]+1, then ultimate from x+2.
    print("AM92 select at 4% (F&T value in brackets):")
    ref_sel = {40: 20.009, 60: 14.167}
    for x in (40, 50, 60):
        r = sel[sel[:, 0] == x][0]
        path = np.concatenate([r[1:3], q[x + 2 - a0:]])
        a = annuity_due(path, i)
        tag = ""
        if x in ref_sel:
            tag = f" [{ref_sel[x]}] " + ("ok" if round(a, 3) == ref_sel[x] else "MISMATCH")
            ok &= round(a, 3) == ref_sel[x]
        print(f"  x={x}: a_[x] = {a:.3f}{tag}  A_[x] = {1 - d * a:.5f}  "
              f"(q_[x] = {r[1]:.6f}, q_[x]+1 = {r[2]:.6f}, q_x+2 = {q[x + 2 - a0]:.6f})")
    print("All checks pass." if ok else "SOME CHECKS FAILED.")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "all"
    if cmd in ("fetch", "all"):
        fetch()
    if cmd in ("build", "all"):
        build_soa()
        build_wpp()
    if cmd in ("check", "all"):
        check()
