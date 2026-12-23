"""quarter_notes.py: what a quarter report should point out, and what a finished project changed.

Claude-written (22 Dec 2026). Logged in docs/AUTHORSHIP.md. Read-only: nothing here changes the game.

`quarter_check` compares a quarter's Report with the one before and returns the things that got worse, each with why (from the
report's own numbers) and where to look. It does not say what to decide: that is the player's job.

`snapshot` and `changes` compare the player's set-up before and after a step, so a finished project can show what it changed.
"""

from __future__ import annotations

import dataclasses

import numpy as np

AGES = (25, 35, 45, 55)  # male, 20-year rates shown before and after a change
TERM20 = 2

LEDGER_NAMES = {
    "salaries_underwriter": "underwriter salaries", "salaries_operations": "operations salaries", "salaries_actuary": "actuary salaries",
    "medical_evidence": "medical checks", "outsourcing": "outsourced admin", "rent": "rent", "building_upkeep": "building upkeep",
    "head_office": "head office", "marketing": "marketing", "research": "research fees", "interest": "loan interest",
    "one_offs": "one-off costs", "retention": "the retention programme", "programmes": "programme running costs", "product_upkeep": "upkeep of extra products",
}


def _rm(x: float) -> str:
    sign = "−" if x < 0 else ""
    x = abs(x)
    if x >= 1e6:
        return f"{sign}R{x / 1e6:,.1f}m"
    if x >= 1e4:
        return f"{sign}R{x / 1e3:,.0f}k"
    return f"{sign}R{x:,.0f}".replace(",", " ")


def _n(x: float) -> str:
    return f"{x:,.0f}".replace(",", " ")


def profit_drivers(r, p) -> list[tuple[str, float]]:
    """How each line moved operating profit since the quarter before (positive helped). The parts add up to the change in profit."""
    out = [
        ("premiums", r.premiums - p.premiums),
        ("investment income", r.investment_income - p.investment_income),
        ("claims", p.claims_paid - r.claims_paid),
        ("commission", (p.commission - p.commission_refund) - (r.commission - r.commission_refund)),
        ("running costs", (p.expenses + p.overhead) - (r.expenses + r.overhead)),
        ("reinsurance", (r.reinsurance_recoveries + r.reinsurance_commission - r.reinsurance_premium)
         - (p.reinsurance_recoveries + p.reinsurance_commission - p.reinsurance_premium)),
        ("money set aside in reserves", (p.reserves_end - p.reserves_start) - (r.reserves_end - r.reserves_start)),
    ]
    return out


def _cost_growth(r, p) -> str:
    """The two cost lines that grew the most."""
    grown = sorted(((r.ledger.get(k, 0.0) - p.ledger.get(k, 0.0), v) for k, v in LEDGER_NAMES.items()), reverse=True)
    parts = [f"{name} (+{_rm(d)})" for d, name in grown[:2] if d >= 10_000]
    return "The cost lines that grew most: " + " and ".join(parts) + "." if parts else ""


def _look(screen: str, label: str, section: str | None = None) -> dict:
    return {"screen": screen, "section": section, "label": label}


def _item(key: str, tone: str, title: str, why: str, look: list[dict], check: str) -> dict:
    return {"key": key, "tone": tone, "title": title, "why": why, "check": check, "look": look}


def _rival_rate(r) -> float | None:
    """Median of the rivals' published male age-40 20-year level term rates in this report."""
    rates = [float(card["level_term"][0, 40 - 18, TERM20]) for card in r.rival_premiums.values() if "level_term" in card]
    rates = [x for x in rates if np.isfinite(x)]
    return float(np.median(rates)) if rates else None


NEWS_MOVE = 0.04  # a rival's price change smaller than this is not news (a yearly refresh for inflation moves about 3%)
NEWS_LINES = 3


def rival_news(now: dict, before: dict, viewer: str, product_names: dict) -> list[str]:
    """Up to three things the public could see rivals do this quarter: closing, failing, a new product on sale, a clear
    price move. `now` and `before` are all insurers' reports for this quarter and the one before. No reasons are given."""
    if viewer not in now or viewer not in before:
        return []
    cards, old_cards = now[viewer].rival_premiums, before[viewer].rival_premiums
    closed, launched, moved = [], [], []
    for name, rep in now.items():
        old = before.get(name)
        if name == viewer or old is None:
            continue
        if rep.status != old.status and rep.status == "run_off":
            closed.append(f"{name} closed to new business.")
        elif rep.status != old.status and rep.status == "ruined":
            closed.append(f"{name} failed and was wound up.")
        card, old_card = cards.get(name, {}), old_cards.get(name, {})
        if not card or not old_card:
            continue
        launched += [f"{name} started selling {product_names.get(c, c).lower()}." for c in card if c not in old_card]
        for code, prices in card.items():
            if code not in old_card:
                continue
            both = np.isfinite(prices) & np.isfinite(old_card[code]) & (old_card[code] > 0)
            if both.any():
                change = float(np.median(prices[both] / old_card[code][both])) - 1.0
                if abs(change) >= NEWS_MOVE:
                    moved.append((abs(change), f"{name} {'cut' if change < 0 else 'raised'} its {product_names.get(code, code).lower()} prices by about {abs(change):.0%}."))
    moved.sort(key=lambda x: -x[0])
    return (closed + launched + [line for _, line in moved])[:NEWS_LINES]


def quarter_check(r, p, row: dict, prev_row: dict | None) -> list[dict]:
    """The things to look at in report `r`. `p` is the report before (None in the first quarter); `row` and `prev_row` are the
    game's log rows for the same quarters (rank, market cap, own rate). Worst first."""
    out: list[dict] = []
    in_start = float(np.sum(r.in_force_start))
    new_b = float(np.sum(r.new_business))
    deaths, expected = float(np.sum(r.deaths)), float(np.sum(r.expected_deaths))
    lapses = float(np.sum(r.lapses))
    cover = r.cover_ratio

    if cover is not None and np.isfinite(cover):
        before = p.cover_ratio if p is not None and np.isfinite(p.cover_ratio) else None
        if cover < 1.5 or (before is not None and cover < 0.9 * before and cover < 5):
            why = f"Cover is {cover:.2f}" + (f", from {before:.2f}" if before is not None else "") + f". Free assets are {_rm(r.free_assets_end)} and the capital the regulator asks for (SCR) is {_rm(r.scr)}"
            why += f", from {_rm(p.scr)}." if p is not None else "."
            out.append(_item("cover", "bad" if cover < 1.5 else "amber", "Solvency cover is below target" if cover < 1.5 else "Solvency cover fell",
                             why, [_look("decisions", "Reinsurance", "reinsurance"), _look("decisions", "Loans and financing", "financing")],
                             "Check whether growth is using capital faster than profit replaces it."))
    if row.get("treaty_ending"):
        out.append(_item("treaty_ending", "amber", "Your reinsurance ends after this quarter",
                         "Unless you choose it again now, your capital requirement goes back up and large claims are all yours.",
                         [_look("decisions", "Reinsurance", "reinsurance")], "Take out the same cover again to renew it."))
    for name in row.get("stopped", ()):
        out.append(_item("launch_stopped", "bad", f"Work on {name.lower()} has stopped",
                         "The actuary it needs has left, so the design is waiting. Nothing done so far is lost.",
                         [_look("decisions", "Staffing", "staffing")], "Hire the actuary it needs."))
    if r.lost_sales > 0:
        use = r.capacity_use.get("underwriters")
        why = f"{_n(r.lost_sales)} people wanted a policy and there was no underwriter time to assess them"
        why += f" (underwriters were {use:.0%} busy)." if use is not None and np.isfinite(use) else "."
        out.append(_item("lost_sales", "bad", f"You turned away {_n(r.lost_sales)} applicants", why,
                         [_look("decisions", "Staffing", "staffing"), _look("decisions", "Underwriting", "underwriting")],
                         "Check underwriter numbers, desks and how much checking each application gets."))
    if r.over_retention > 0:
        out.append(_item("retention_limit", "amber", f"{_n(r.over_retention)} large applications were turned away",
                         "They asked for more cover than you can keep on one life without a reinsurance treaty.",
                         [_look("decisions", "Reinsurance", "reinsurance")], "Check the reinsurers' quotes against the sales you lost."))

    if p is not None:
        profit = sum(d for _, d in profit_drivers(r, p))
        now = (r.premiums + r.investment_income - r.claims_paid - r.commission + r.commission_refund - r.expenses - r.overhead
               - r.reinsurance_premium + r.reinsurance_recoveries + r.reinsurance_commission - (r.reserves_end - r.reserves_start))
        if profit < -max(100_000.0, 0.05 * abs(now - profit)):
            worst = sorted((d, k) for k, d in profit_drivers(r, p) if d < 0)[:3]
            why = f"Profit went from {_rm(now - profit)} to {_rm(now)}. Biggest reasons: " + ", ".join(f"{k} ({_rm(d)})" for d, k in worst) + "."
            if any(k == "running costs" for _, k in worst):
                why += " " + _cost_growth(r, p)
            if any(k == "money set aside in reserves" for _, k in worst) and new_b > float(np.sum(p.new_business)):
                why += " Part of the reserve rise is normal: you sold more, and each new policy needs money held back."
            look = [_look("profit", "Profit test")]
            if any(k in ("running costs", "commission") for _, k in worst):
                look.append(_look("decisions", "Pricing", "pricing"))
            if any(k == "running costs" for _, k in worst):
                look.append(_look("decisions", "Staffing", "staffing"))
            out.append(_item("profit", "bad" if now < 0 else "amber", f"Profit fell by {_rm(-profit)}", why, look,
                             "Check whether your price still covers what a policy really costs."))

        prev_new = float(np.sum(p.new_business))
        if new_b < 0.9 * prev_new and prev_new - new_b >= 20:
            why = [f"You sold {_n(new_b)} policies, from {_n(prev_new)}."]
            mk, mk0 = r.ledger.get("marketing", 0.0), p.ledger.get("marketing", 0.0)
            if mk < 0.9 * mk0:
                why.append(f"Marketing spend fell from {_rm(mk0)} to {_rm(mk)}.")
            riv, riv0 = _rival_rate(r), _rival_rate(p)
            own, own0 = row.get("rate40"), (prev_row or {}).get("rate40")
            if own and own0 and own > own0 * 1.02:
                why.append(f"Your price for a 40-year-old man rose {own / own0 - 1:.0%}.")
            if riv and riv0 and riv < riv0 * 0.98:
                why.append(f"The typical rival cut the same price by {1 - riv / riv0:.0%}.")
            if own and riv and own > riv * 1.05:
                why.append(f"Your price is {own / riv - 1:.0%} above the typical rival's.")
            if r.lost_sales > p.lost_sales:
                why.append("Lack of underwriter time cost you more sales than last quarter.")
            out.append(_item("new_business", "amber", "Sales fell", " ".join(why),
                             [_look("market", "Market"), _look("decisions", "Marketing", "marketing"), _look("decisions", "Pricing", "pricing")],
                             "Compare your price with rivals, then look at your marketing reach."))

        p_start = float(np.sum(p.in_force_start))
        if in_start > 0 and p_start > 0 and lapses >= 10:
            rate, rate0 = lapses / in_start, float(np.sum(p.lapses)) / p_start
            if rate > 1.2 * rate0:
                out.append(_item("lapses", "amber", "More policyholders lapsed",
                                 f"{_n(lapses)} lapsed: {rate:.1%} of the book in the quarter, from {rate0:.1%}. A lapsed policy stops paying before it has repaid what it cost to sell.",
                                 [_look("market", "Market"), _look("decisions", "Distribution", "distribution"), _look("reports", "Research and studies")],
                                 "Check your price against the market and the lapse rates your profit test assumes."))
        if r.market_share < p.market_share - 0.005:
            out.append(_item("market_share", "amber", "Market share slipped",
                             f"You hold {r.market_share:.1%} of policies in force, from {p.market_share:.1%}. Rivals grew faster than you did.",
                             [_look("market", "Market")], "See where rivals are selling and at what price."))
        if r.free_assets_end < p.free_assets_end - max(500_000.0, 0.05 * abs(p.free_assets_end)) and not any(x["key"] in ("cover", "profit") for x in out):
            out.append(_item("free_assets", "amber", "Free assets fell",
                             f"They went from {_rm(p.free_assets_end)} to {_rm(r.free_assets_end)}: the spare money left after reserves and loans.",
                             [_look("profit", "Profit test"), _look("decisions", "Loans and financing", "financing")],
                             "Check what the money went on in the money table below."))

    if expected >= 3 and deaths > 1.3 * expected:
        out.append(_item("deaths", "amber", "More deaths than your prices expect",
                         f"{_n(deaths)} deaths against {expected:.1f} expected. One quarter can be chance; several in a row suggest the pricing table is too light.",
                         [_look("reports", "Research and studies"), _look("decisions", "Pricing", "pricing")],
                         "Watch the yearly A/E and consider an own mortality investigation before re-pricing."))
    ops_use = r.capacity_use.get("operations")
    if ops_use is not None and np.isfinite(ops_use) and ops_use > 1.0:
        out.append(_item("operations", "amber", "Operations staff are overloaded",
                         f"They had {ops_use:.0%} of the work they can do. The extra is outsourced at a fee ({_rm(r.ledger.get('outsourcing', 0.0))} this quarter).",
                         [_look("decisions", "Staffing", "staffing")], "Compare the outsourcing fee with another salary."))
    waited = [(k, w) for k, w in r.projects_waiting if w >= 2]
    if waited:
        out.append(_item("waiting", "amber", "Projects are stuck in the queue",
                         f"{len(waited)} project(s) have waited two quarters or more: every actuary is already busy.",
                         [_look("decisions", "Staffing", "staffing"), _look("decisions", "Research and projects", "projects")],
                         "Check whether you have enough actuaries, or queued too much at once."))
    # the rank is compared within one table (the log may rank start-ups apart at first, and has no rank before the first sale)
    key = f"rank_{row['table']}" if row.get("table") else "rank"
    total = f"n_{row['table']}" if row.get("table") else "n_ranked"
    rank, rank0 = row.get(key), (prev_row or {}).get(key)
    if p is not None and rank is not None and rank0 is not None and rank > rank0:
        cap, cap0 = row.get("market_cap"), prev_row.get("market_cap")
        why = f"You are #{rank} of {row[total]}, from #{rank0}."
        if cap is not None and cap0 is not None:
            why += f" Your market cap went from {_rm(cap0)} to {_rm(cap)}" + ("." if cap < cap0 else ": rivals added value faster.")
        out.append(_item("rank", "amber", "You dropped in the ranking", why, [_look("market", "Market")], "See which rivals moved past you."))
    return sorted(out, key=lambda x: x["tone"] != "bad")


# ---------------------------------------------------------------------------
# What a finished project changed
# ---------------------------------------------------------------------------


def snapshot(ins) -> dict:
    """The parts of the player's set-up that projects change."""
    products = {}
    for code, line in ins.products.items():
        rates = [float(line.price_list[0, a - 18, TERM20]) for a in AGES]
        products[code] = {"status": line.status, "level": line.model_level, "rates": rates,
                          "assumptions": dataclasses.asdict(line.assumptions)}
    return {"products": products, "pricing_basis": ins.pricing_basis, "reserving_basis": ins.reserving_basis,
            "reserves": float(ins.reserves), "awareness": float(ins.awareness), "queue": list(ins.operations.project_queue),
            "loadings": (ins.factor_pricing or {}).get("loadings", {})}


PROJECT_NAMES = {
    "valuation": "Valuation", "reserving_basis": "Reserving basis change", "reprice": "Repricing", "pricing_basis": "Pricing basis change",
    "launch": "Product launch work", "model_upgrade": "Profit-test model upgrade", "own_mortality_study": "Own mortality investigation",
    "own_lapse_study": "Own lapse investigation", "cox_model": "Cox model", "factor_pricing": "Pricing by factor", "alm_study": "Asset-liability matching study",
    "automated_uw": "Automated underwriting", "claims_management": "Claims management", "digital_platform": "Digital platform",
    "brand_campaign": "Brand campaign", "treaty_renegotiation": "Treaty renegotiation",
}
STUDIES = ("own_mortality_study", "own_lapse_study", "cox_model", "alm_study", "treaty_renegotiation")
REPORT_NAMES = {
    "industry_stats": "Industry statistics", "mortality_study": "External mortality data (industry pool)",
    "mortality_data_reinsurer": "External mortality data (reinsurer)", "mortality_data_rival": "External mortality data (rival block)",
    "lapse_study": "Industry lapse study", "lapse_survey": "Lapse survey", "expense_survey": "Industry expense survey", "rate_outlook": "Interest-rate outlook",
    "broker_survey": "Broker survey", "competitor_intel": "Competitor intelligence", "price_sensitivity": "Price-sensitivity study",
    "economic_scenarios": "Economic scenarios", "reinsurance_survey": "Reinsurance market survey",
}
PRODUCT_NAMES = {"level_term": "Level term", "decreasing_term": "Decreasing term", "endowment": "Endowment", "funeral": "Funeral cover"}


def _basis(b) -> str:
    return f"{b.table} × {b.multiplier:g} at {b.interest:.2%} interest"


def _row(what, before, after, fmt="text") -> dict:
    return {"what": what, "before": before, "after": after, "fmt": fmt}


def _price_rows(before, after) -> list[dict]:
    rows = []
    for code, a in after["products"].items():
        b = before["products"].get(code)
        if b is None:
            continue
        name = PRODUCT_NAMES.get(code, code)
        for age, x, y in zip(AGES, b["rates"], a["rates"]):
            if abs(x - y) > 1e-9:
                rows.append(_row(f"{name} rate per R1 000, man aged {age}, 20 years", x, y, "rate"))
        for key, label, fmt in (("margin", "profit margin", "pct"), ("initial_expense", "cost assumed to set up a policy", "rand"),
                                ("renewal_expense", "cost assumed per policy a year", "rand")):
            x, y = b["assumptions"].get(key), a["assumptions"].get(key)
            if x != y:
                rows.append(_row(f"{name} {label}", x, y, fmt))
    return rows


def changes(before: dict, after: dict, done: list[str]) -> list[dict]:
    """One entry per thing that finished: {"kind", "title", "note", "rows", "look"}. `done` is the report's projects_completed."""
    out = []
    for kind in done:
        if kind in ("report", "valuation"):
            continue  # reports show as findings; the valuation is the year-end routine
        title, note, rows, look = PROJECT_NAMES.get(kind, kind), "", [], None
        if kind in ("reprice", "pricing_basis"):
            rows = _price_rows(before, after)
            if before["pricing_basis"] != after["pricing_basis"]:
                rows.insert(0, _row("Pricing basis", _basis(before["pricing_basis"]), _basis(after["pricing_basis"])))
            note = "New buyers pay the new rates. Policies already sold keep their premium." if rows else "No rate changed."
            look = _look("profit", "Profit test")
        elif kind == "reserving_basis":
            rows = [_row("Reserving basis", _basis(before["reserving_basis"]), _basis(after["reserving_basis"])),
                    _row("Reserves held", before["reserves"], after["reserves"], "rand")]
            note = "Reserves also move with the size of your book."
            look = _look("decisions", "Reserving basis", "reserving")
        elif kind == "launch":
            if "launch" in after["queue"]:
                note = "Part of the design work is done. The rest is still in the queue."
            else:
                note = "The design work is finished. Next it is filed with the regulator, and the second half of the fee is paid."
            look = _look("decisions", "Product launches", "projects")
        elif kind == "model_upgrade":
            for code, a in after["products"].items():
                b = before["products"].get(code)
                if b and b["level"] != a["level"]:
                    rows.append(_row(f"{PRODUCT_NAMES.get(code, code)} profit-test detail", f"Level {b['level']}", f"Level {a['level']}"))
            note = "The profit test now shows more measures."
            look = _look("profit", "Profit test")
        elif kind == "factor_pricing":
            for f in sorted(set(before["loadings"]) | set(after["loadings"])):
                x, y = before["loadings"].get(f, {}), after["loadings"].get(f, {})
                for lv in sorted(set(x) | set(y)):
                    if x.get(lv, 1.0) != y.get(lv, 1.0):
                        rows.append(_row(f"Price multiplier: {f} {lv}", x.get(lv, 1.0), y.get(lv, 1.0), "times"))
            look = _look("decisions", "Pricing", "pricing")
        elif kind == "brand_campaign":
            rows = [_row("Brand awareness", before["awareness"], after["awareness"], "pct")]
            look = _look("decisions", "Marketing", "marketing")
        elif kind in STUDIES:
            note = "The findings are ready."
            look = _look("reports", "Research and studies")
        else:
            rows = [_row(title, "Not running", "Running")]
            look = _look("decisions", "Research and projects", "projects")
        out.append({"kind": kind, "title": title, "note": note, "rows": rows, "look": look})
    for code, a in after["products"].items():  # a product that has just gone on sale
        b = before["products"].get(code)
        if a["status"] == "live" and b is not None and b["status"] != "live":
            out.append({"kind": "on_sale", "title": f"{PRODUCT_NAMES.get(code, code)} is now on sale", "note": "", "rows": [], "look": _look("market", "Market")})
    return out


def approved(before: dict, after: dict) -> list[dict]:
    """Products the regulator approved this quarter."""
    new = [c for c, p in after["products"].items() if p["status"] == "ready" and before["products"].get(c, {}).get("status") != "ready"]
    return [{"kind": "launch", "title": f"{PRODUCT_NAMES.get(c, c)} approved", "rows": [_row(PRODUCT_NAMES.get(c, c), "Waiting for approval", "Ready to sell")],
             "note": "The regulator has approved it. Set its prices, then put it on sale.", "look": _look("decisions", "Product launches", "projects")}
            for c in new]


def arrived(ins, step: int) -> list[dict]:
    """Research that arrived in `step`: bought reports an analyst has now read."""
    return [{"kind": "report", "title": REPORT_NAMES.get(name, name), "note": "The findings are ready.", "rows": [], "look": _look("reports", "Research and studies")}
            for name, k in ins.operations.digest_done.items() if k == step]
