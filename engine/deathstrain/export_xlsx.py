"""export_xlsx.py: the profit test as an .xlsx with live formulas (docs/products.md §6).

Claude-assisted (13 Dec 2026): written in the "Build profit test and experience analysis" thread.
Logged in docs/AUTHORSHIP.md.

One model point, from the player's own assumptions only (never the hidden truth). Sheets:
  Read me      model point, timing, how to use
  Assumptions  every input in a yellow cell, then q, q (reserving), w, b_t, s_t, pi_t by policy year
  Reserves     A_t, D_t, the net premium and V_t as formulas (backward recursion)
  Profit test  the products.md §4.1 grid, every cell a formula, then NPV / margin / IRR / payback
  Check        the engine's own numbers next to the sheet's, and the difference (0 until you edit something)
Only plain arithmetic and SUM, MAX, MIN, IF, IFERROR, ISNUMBER, ABS and IRR are used, so Excel, LibreOffice
and Google Sheets agree. NPV is an explicit discount column, not NPV(), whose timing trips people up.
"""

from __future__ import annotations

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from deathstrain.capital import SETOFF_SHARE, TAX_RATE, TRUSTEE_TAX_RATE
from deathstrain.profit_test import ModelPoint, ProfitAssumptions, metrics, project

YELLOW = PatternFill("solid", fgColor="FFF2CC")
HEAD = Font(bold=True)
BOLD = Font(bold=True)
FIRST = 31  # first row of the by-year table on the Assumptions sheet (year 1)

# Assumptions sheet cells (column B)
CELL = {
    "sex": 3, "age": 4, "n": 5, "S": 6, "G": 7, "i": 8, "iA": 9, "r": 10, "I": 11, "e": 12, "f": 13, "c0": 14,
    "cr": 15, "pen": 16, "sv": 17, "j": 18, "zero": 19, "tax_on": 20, "tax": 21, "trustee": 22, "regime": 23, "cap": 24,
}


def _ref(name: str) -> str:
    return f"Assumptions!$B${CELL[name]}"


def write_profit_test_xlsx(path: str, mp: ModelPoint, a: ProfitAssumptions, basis_name: str = "", game_date: str = "") -> None:
    """Write the workbook for one model point at the premium mp.premium."""
    n = mp.term
    if len(a.q) != n:
        raise ValueError("assumption arrays must have the model point's term as length")
    grid = project(mp, a)
    m = metrics(grid, a.rdr)
    wb = Workbook()
    readme, ass, res, pt, chk = (wb.active, wb.create_sheet("Assumptions"), wb.create_sheet("Reserves"),
                                 wb.create_sheet("Profit test"), wb.create_sheet("Check"))
    readme.title = "Read me"

    # ---------------- Read me ----------------
    lines = [
        ("Death Strain profit test", BOLD),
        (f"Product: {mp.product.name}   Sex: {'female' if mp.sex else 'male'}   Entry age: {mp.age}   Term: {n} years", None),
        (f"Sum insured R{mp.sum_insured:,.0f}   Annual premium R{mp.premium:,.2f}   Basis: {basis_name}   Game date: {game_date}", None),
        ("", None),
        ("Timing (products.md §4.1): premium, commission and expenses at the START of each policy year; deaths at the END of the year;", None),
        ("lapses at the end of the year among survivors (none at the last year-end, where the policy expires).", None),
        ("Every number is per policy in force at the start of that year, except the Profit signature, which is weighted by the", None),
        ("probability the policy is still in force. Reserves are net premium reserves on the reserving basis (no lapses), floored at 0.", None),
        ("", None),
        ("How to use: change any yellow cell on the Assumptions sheet and everything recalculates. The Check sheet shows the game's own", None),
        ("numbers next to this sheet's; the difference is 0 until you change an input. Tax: risk products pay the tax rate on each year's", None),
        ("profit, a loss is carried forward and set off in full; individual-fund products (endowment) pay the trustee rate on investment income.", None),
        ("Observable data only: nothing here comes from the hidden true mortality.", None),
    ]
    for r, (txt, font) in enumerate(lines, 1):
        c = readme.cell(r, 1, txt)
        if font:
            c.font = font
    readme.column_dimensions["A"].width = 130

    # ---------------- Assumptions ----------------
    ass["A1"], ass["A1"].font = "Assumptions (yellow cells are inputs)", BOLD
    scalars = [
        ("sex", "Sex (0 male, 1 female)", mp.sex, ""), ("age", "Entry age (age last birthday)", mp.age, ""),
        ("n", "Term n (years)", n, "do not change: the tables below have n rows"),
        ("S", "Sum insured S (rand)", mp.sum_insured, ""), ("G", "Annual gross premium G (rand)", mp.premium, ""),
        ("i", "Reserving interest i", a.i_res, "net premium reserves"), ("iA", "Earned rate i_A", a.i_earn, "interest column"),
        ("r", "Risk discount rate r", a.rdr, "NPV and margin"), ("I", "Initial expense I (rand)", a.initial_expense, "year 1"),
        ("e", "Renewal expense e (rand a year)", a.renewal_expense, "from year 2"),
        ("f", "Claim expense f (rand)", a.claim_expense, "per death claim"),
        ("c0", "Initial commission c0", a.commission_initial, "share of first premium"),
        ("cr", "Renewal commission cr", a.commission_renewal, "share of later premiums"),
        ("pen", "Surrender penalty", a.surrender_penalty, "surrender value = (1 - penalty) x reserve"),
        ("sv", "Pays a surrender value? (1 yes, 0 no)", 1 if mp.product.surrender else 0, mp.product.name),
        ("j", "Loan rate j (decreasing term)", mp.loan_rate, "game prime"),
        ("zero", "Zeroise negative profits? (1 yes, 0 no)", 1 if a.zeroise else 0, "Level 2 feature"),
        ("tax_on", "Measures after tax? (1 yes, 0 no)", 1 if a.after_tax else 0, ""),
        ("tax", "Tax rate on profit", TAX_RATE, "risk products"),
        ("trustee", "Trustee tax rate on investment income", TRUSTEE_TAX_RATE, "individual-fund products"),
        ("regime", "Individual-fund product? (1 yes, 0 no)", 1 if mp.product.tax_regime == "individual" else 0, ""),
        ("cap", "Assessed-loss set-off cap (share of the year's profit)", SETOFF_SHARE, "R1m floor belongs to a whole company"),
    ]
    for key, label, val, note in scalars:
        r = CELL[key]
        ass.cell(r, 1, label)
        c = ass.cell(r, 2, float(val) if not isinstance(val, int) else val)
        c.fill = YELLOW
        ass.cell(r, 3, note)
    ass.cell(2, 1, "Input").font = HEAD
    ass.cell(2, 2, "Value").font = HEAD
    ass.cell(FIRST - 3, 1, "By policy year").font = BOLD
    heads = ["Year t", "q_t (projection)", "q_t (reserving)", "w_t (lapse, end of year)", "b_t (death benefit, x S)",
             "s_t (survival benefit, x S)", "pi (premium due at start of year)"]
    for k, h in enumerate(heads, 1):
        ass.cell(FIRST - 1, k, h).font = HEAD
    code = mp.product.death_benefit
    for t in range(1, n + 1):
        r = FIRST + t - 1
        ass.cell(r, 1, t)
        ass.cell(r, 2, float(a.q[t - 1])).fill = YELLOW
        ass.cell(r, 3, float(a.q_res[t - 1])).fill = YELLOW
        ass.cell(r, 4, float(a.lapse[t - 1])).fill = YELLOW
        if code == "level":
            ass.cell(r, 5, 1)
        else:  # loan balance at the start of year t: (1 - v^(n-t+1)) / (1 - v^n), v = 1 / (1 + j)
            ass.cell(r, 5, f"=IF({_ref('j')}=0,({_ref('n')}-A{r}+1)/{_ref('n')},"
                           f"(1-(1+{_ref('j')})^-({_ref('n')}-A{r}+1))/(1-(1+{_ref('j')})^-{_ref('n')}))")
        ass.cell(r, 6, 1 if (mp.product.survival_benefit == "maturity" and t == n) else 0)
        ass.cell(r, 7, 1)
    ass.column_dimensions["A"].width = 42
    for col in "BCDEFG":
        ass.column_dimensions[col].width = 24

    def y(col: str, t: int) -> str:  # a by-year assumption cell
        return f"Assumptions!${col}${FIRST + t - 1}"

    # ---------------- Reserves ----------------
    res["A1"], res["A1"].font = "Net premium reserves (reserving basis, no lapses, floored at 0)", BOLD
    for k, h in enumerate(["Time tau", "A_tau: PV of future benefits per unit S", "D_tau: PV of future premiums per rand of P",
                           "V_tau (rand per policy)"], 1):
        res.cell(3, k, h).font = HEAD
    R0 = 4  # row of tau = 0
    for tau in range(n, -1, -1):
        r = R0 + tau
        res.cell(r, 1, tau)
        if tau == n:
            res.cell(r, 2, 0)
            res.cell(r, 3, 0)
        else:
            t = tau + 1  # the policy year that follows time tau
            v = f"(1/(1+{_ref('i')}))"
            res.cell(r, 2, f"={v}*({y('C', t)}*{y('E', t)}+(1-{y('C', t)})*({y('F', t)}+B{r + 1}))")
            res.cell(r, 3, f"={y('G', t)}+{v}*(1-{y('C', t)})*C{r + 1}")
        res.cell(r, 4, 0 if tau == 0 else f"=MAX(0,{_ref('S')}*B{r}-$G$4*C{r})")
    res["F4"], res["G4"] = "Net premium P (rand a year)", f"={_ref('S')}*B{R0}/C{R0}"
    res["F5"], res["G5"] = "(equivalence on the reserving basis, no expenses)", None
    res.column_dimensions["A"].width = 10
    for col, w in zip("BCDEFG", (40, 42, 24, 4, 46, 16)):
        res.column_dimensions[col].width = w

    # ---------------- Profit test ----------------
    heads = ["Year t", "In force at start (ap)", "Reserve at start V(t-1)", "Premium", "Commission", "Expenses",
             "Base: V + prem - comm - exp", "Interest at i_A", "Death claims", "Survival / maturity", "Surrender payment",
             "Reserve carried forward", "Profit before zeroisation", "Extra reserve at start Z(t-1)", "Extra reserve c/f cost",
             "Extra reserve release", "Profit PR_t", "Signature before tax", "Assessed loss b/f", "Tax if risk product",
             "Assessed loss c/f", "Tax", "Signature used", "Discount factor", "PV of signature", "Cumulative PV",
             "Not yet paid back (year)", "PV of premium"]
    for k, h in enumerate(heads, 1):
        c = pt.cell(2, k, h)
        c.font, c.alignment = HEAD, Alignment(wrap_text=True, vertical="top")
    P0 = 3
    for t in range(1, n + 1):
        r = P0 + t - 1
        pr = r - 1
        weff = "0" if t == n else y("D", t)
        qt = y("B", t)
        vt, vprev = f"Reserves!$D${R0 + t}", f"Reserves!$D${R0 + t - 1}"
        cells = {
            1: t,
            2: 1 if t == 1 else f"=B{pr}*(1-{y('B', t - 1)})*(1-{'0' if t - 1 == n else y('D', t - 1)})",
            3: f"={vprev}",
            4: f"={_ref('G')}*{y('G', t)}",
            5: f"=D{r}*{_ref('c0') if t == 1 else _ref('cr')}",
            6: f"={_ref('I') if t == 1 else _ref('e')}",
            7: f"=C{r}+D{r}-E{r}-F{r}",
            8: f"={_ref('iA')}*G{r}",
            9: f"={qt}*({_ref('S')}*{y('E', t)}+{_ref('f')})",
            10: f"=(1-{qt})*{_ref('S')}*{y('F', t)}",
            11: f"=(1-{qt})*{weff}*{_ref('sv')}*(1-{_ref('pen')})*{vt}",
            12: f"=(1-{qt})*(1-{weff})*{vt}",
            13: f"=G{r}+H{r}-I{r}-J{r}-K{r}-L{r}",
            14: 0 if t == 1 else f"=IF({_ref('zero')}=1,MAX(0,-(M{r}-O{r})/(1+{_ref('iA')})),0)",
            15: 0 if t == n else f"=(1-{qt})*(1-{weff})*N{r + 1}",
            16: f"=N{r}*(1+{_ref('iA')})",
            17: f"=M{r}-O{r}+P{r}",
            18: f"=B{r}*Q{r}",
            19: 0 if t == 1 else f"=U{pr}",
            20: f"=IF(R{r}<=0,0,{_ref('tax')}*(R{r}-MIN(S{r},R{r},{_ref('cap')}*R{r})))",
            21: f"=IF(R{r}<=0,S{r}-R{r},S{r}-MIN(S{r},R{r},{_ref('cap')}*R{r}))",
            22: f"=IF({_ref('regime')}=1,{_ref('trustee')}*B{r}*H{r},T{r})",
            23: f"=R{r}-IF({_ref('tax_on')}=1,V{r},0)",
            24: f"=(1+{_ref('r')})^-A{r}",
            25: f"=W{r}*X{r}",
            26: f"=Y{r}" if t == 1 else f"=Z{pr}+Y{r}",
            27: f"=IF(Z{r}<-0.000000001,A{r},0)",
            28: f"=B{r}*D{r}*(1+{_ref('r')})^-(A{r}-1)",
        }
        for col, v in cells.items():
            pt.cell(r, col, v)
    last = P0 + n - 1
    S0 = last + 2
    summary = [
        ("NPV at r", f"=SUM(Y{P0}:Y{last})"),
        ("EPV of premiums at r", f"=SUM(AB{P0}:AB{last})"),
        ("Profit margin (NPV / EPV premiums)", f"=B{S0}/B{S0 + 1}"),
        ("IRR (none if no sign change)", f'=IFERROR(IRR(W{P0}:W{last},0.1),"none")'),
        ("Discounted payback year (none if never)", f'=IF(Z{last}<-0.000000001,"none",MAX(AA{P0}:AA{last})+1)'),
        ("Undiscounted expected profit before tax", f"=SUM(R{P0}:R{last})"),
        ("Undiscounted expected tax", f"=SUM(V{P0}:V{last})"),
    ]
    for k, (lab, f) in enumerate(summary):
        pt.cell(S0 + k, 1, lab).font = BOLD
        pt.cell(S0 + k, 2, f)
    pt.column_dimensions["A"].width = 40
    for col in range(2, 29):
        pt.column_dimensions[get_column_letter(col)].width = 17
    pt.row_dimensions[2].height = 60
    pt.freeze_panes = "B3"

    # ---------------- Check ----------------
    chk["A1"], chk["A1"].font = "Check: the game's numbers vs this sheet", BOLD
    for k, h in enumerate(["Item", "Game (engine)", "This sheet", "Difference"], 1):
        chk.cell(3, k, h).font = HEAD
    irr_v = m.irr
    payback = m.payback
    items = [("Net premium P", grid.net_premium, "=Reserves!$G$4"), ("NPV at r", m.npv, f"='Profit test'!B{S0}"),
             ("EPV of premiums at r", m.epv_premiums, f"='Profit test'!B{S0 + 1}"),
             ("Profit margin", m.margin, f"='Profit test'!B{S0 + 2}"),
             ("IRR (blank = none)", "none" if irr_v is None else irr_v, f"='Profit test'!B{S0 + 3}"),
             ("Discounted payback year", "none" if payback is None else payback, f"='Profit test'!B{S0 + 4}")]
    for t in range(1, n + 1):
        r = P0 + t - 1
        items += [(f"Reserve V({t}) per policy", float(grid.reserve[t]), f"=Reserves!$D${R0 + t}"),
                  (f"Profit PR_{t}", float(grid.profit[t - 1]), f"='Profit test'!Q{r}"),
                  (f"Tax_{t}", float(grid.tax[t - 1]), f"='Profit test'!V{r}"),
                  (f"Signature used Pi_{t}", float(grid.signature[t - 1]), f"='Profit test'!W{r}")]
    for k, (lab, eng, f) in enumerate(items):
        r = 4 + k
        chk.cell(r, 1, lab)
        chk.cell(r, 2, eng)
        chk.cell(r, 3, f)
        chk.cell(r, 4, f'=IF(AND(ISNUMBER(B{r}),ISNUMBER(C{r})),ABS(B{r}-C{r}),IF(B{r}=C{r},0,1))')
    end = 4 + len(items) - 1
    chk["F3"], chk["F3"].font = "Largest difference", HEAD
    chk["F4"] = f"=MAX(D4:D{end})"
    chk["F5"] = '=IF(F4<0.000001,"OK: sheet agrees with the game","DIFFERENT: you have changed an input")'
    chk.column_dimensions["A"].width = 32
    for col in "BCDF":
        chk.column_dimensions[col].width = 24
    wb.save(path)

