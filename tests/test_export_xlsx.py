"""Tests for export_xlsx.py: recalculate the workbook with LibreOffice headless and compare every
formula cell with the engine.

Claude-assisted (13 Dec 2026). Logged in docs/AUTHORSHIP.md. Skipped when LibreOffice is not installed
(CI installs it).
"""

import shutil
import subprocess

import numpy as np
import pytest
from openpyxl import load_workbook

from deathstrain.export_xlsx import write_profit_test_xlsx
from deathstrain.game_state import BasisChoice, PricingAssumptions, ProfitCriterion
from deathstrain.products import DECREASING_TERM, ENDOWMENT, LEVEL_TERM
from deathstrain.profit_test import ModelPoint, ProfitSetup, project
from loaders.mortality import load_select_table

SOFFICE = shutil.which("soffice") or shutil.which("libreoffice")
pytestmark = pytest.mark.skipif(SOFFICE is None, reason="LibreOffice not installed")

I4 = 0.04


def recalc(src, tmp_path):
    out = tmp_path / "out"
    out.mkdir(exist_ok=True)
    subprocess.run([SOFFICE, "--headless", "--norestore", f"-env:UserInstallation=file://{tmp_path}/lo",
                    "--convert-to", "xlsx", "--outdir", str(out), str(src)], check=True, capture_output=True, timeout=180)
    return load_workbook(out / src.name, data_only=True)


def build(product, zeroise=False, after_tax=True, lapse=None, n=15, age=40, sex=0, G=None):
    base = (load_select_table("am92", "AM92"), load_select_table("af92", "AF92"))
    pa = PricingAssumptions(initial_expense=1500, renewal_expense=100, claim_expense=300,
                            commission_initial=0.5, commission_renewal=0.05)
    su = ProfitSetup(base, base, BasisChoice("AM92/AF92", 1.1, I4), BasisChoice("AM92/AF92", 1.2, 0.03), pa,
                     ProfitCriterion("margin", 0.05, 0.12), i_earn=0.085, lapse=lapse, zeroise=zeroise, after_tax=after_tax)
    a = su.assumptions(sex, age, n)
    S = 250_000.0
    mp = ModelPoint(product, sex, age, n, S, G if G is not None else S * (0.011 if product is LEVEL_TERM else 0.05))
    return mp, a


@pytest.mark.parametrize("name,kw", [
    ("level", dict(product=LEVEL_TERM)),
    ("decreasing_lapses", dict(product=DECREASING_TERM, lapse=(0.15, 0.10, 0.08, 0.05))),
    ("endowment_lapses", dict(product=ENDOWMENT, lapse=(0.12, 0.08, 0.05), sex=1, age=35, n=10)),
    ("zeroised", dict(product=LEVEL_TERM, zeroise=True, G=2_000.0)),
    ("pretax", dict(product=ENDOWMENT, after_tax=False, n=12)),
])
def test_every_formula_cell_matches_engine(tmp_path, name, kw):
    mp, a = build(**kw)
    path = tmp_path / f"{name}.xlsx"
    write_profit_test_xlsx(str(path), mp, a, "AM92/AF92", "Q1 2027")
    wb = recalc(path, tmp_path)
    g = project(mp, a)
    n = mp.term
    pt, rs, ck = wb["Profit test"], wb["Reserves"], wb["Check"]
    for t in range(1, n + 1):
        r = 2 + t
        assert pt.cell(r, 2).value == pytest.approx(g.in_force[t - 1], abs=1e-12)
        assert pt.cell(r, 17).value == pytest.approx(g.profit[t - 1], rel=1e-9, abs=1e-9)
        assert pt.cell(r, 23).value == pytest.approx(g.signature[t - 1], rel=1e-9, abs=1e-9)
        assert pt.cell(r, 22).value == pytest.approx(g.tax[t - 1], rel=1e-9, abs=1e-9)
        assert rs.cell(4 + t, 4).value == pytest.approx(g.reserve[t], rel=1e-9, abs=1e-9)
        for col, arr in ((4, g.premium), (5, g.commission), (8, g.interest), (9, g.death_claims),
                         (11, g.surrenders), (12, g.reserve_cf)):
            assert pt.cell(r, col).value == pytest.approx(arr[t - 1], rel=1e-9, abs=1e-9)
    # the Check sheet: no difference anywhere
    assert ck["F4"].value < 1e-6 and str(ck["F5"].value).startswith("OK")
    diffs = [ck.cell(r, 4).value for r in range(4, ck.max_row + 1) if ck.cell(r, 4).value is not None and r >= 4]
    diffs = [d for d in diffs if isinstance(d, (int, float))]
    assert max(diffs) < 1e-6
    from deathstrain.profit_test import metrics
    m = metrics(g, a.rdr)
    base = 3 + n + 1
    assert pt.cell(base, 2).value == pytest.approx(m.npv, rel=1e-9, abs=1e-9)
    assert pt.cell(base + 2, 2).value == pytest.approx(m.margin, rel=1e-9, abs=1e-12)
    if m.irr is None:
        assert pt.cell(base + 3, 2).value == "none"
    else:
        assert pt.cell(base + 3, 2).value == pytest.approx(m.irr, abs=1e-6)  # spreadsheet IRR iterates to ~1e-7
    assert (pt.cell(base + 4, 2).value == "none") == (m.payback is None)
    if m.payback is not None:
        assert pt.cell(base + 4, 2).value == m.payback


def test_editing_an_input_makes_the_check_differ(tmp_path):
    mp, a = build(LEVEL_TERM)
    path = tmp_path / "edit.xlsx"
    write_profit_test_xlsx(str(path), mp, a)
    wb = load_workbook(path)
    wb["Assumptions"]["B7"] = mp.premium * 1.5  # change the premium G
    wb.save(path)
    ck = recalc(path, tmp_path)["Check"]
    assert ck["F4"].value > 1 and str(ck["F5"].value).startswith("DIFFERENT")


def test_rejects_wrong_length_assumptions():
    mp, a = build(LEVEL_TERM)
    bad = ModelPoint(LEVEL_TERM, 0, 40, 10, 1e5, 1e3)
    with pytest.raises(ValueError):
        write_profit_test_xlsx("/tmp/never.xlsx", bad, a)
