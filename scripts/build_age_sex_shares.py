"""Build data/population/gauteng_age_sex_2026.csv from Stats SA P0302 (typed counts).

Claude-written (12 Dec 2026). Source: Stats SA, Mid-year population estimates 2026
(P0302), Table 10(a) "Provincial mid-year population estimates by age and sex, 2026",
page 21, Gauteng rows. https://www.statssa.gov.za/publications/P0302/P03022026.pdf
Run: python scripts/build_age_sex_shares.py
"""

import csv
from pathlib import Path

# (lower age, male, female) for each 5-year group; 80+ is the open top group
GAUTENG_2026 = [
    (15, 616905, 607342),
    (20, 646296, 615963),
    (25, 668769, 631175),
    (30, 763326, 732475),
    (35, 833067, 803519),
    (40, 751592, 737974),
    (45, 576946, 531103),
    (50, 473318, 411626),
    (55, 355438, 335615),
    (60, 288109, 287792),
    (65, 222891, 235421),
    (70, 155435, 175856),
    (75, 89015, 115832),
    (80, 47003, 84827),
]
TOP_UPPER = 110  # the 80+ group is spread over 80 to 110, shaped by survival (spec section 2)
OUT = Path(__file__).resolve().parent.parent / "data" / "population" / "gauteng_age_sex_2026.csv"


def main() -> None:
    rows = []  # (lower, upper, sex, count)
    for i, (lo, m, f) in enumerate(GAUTENG_2026):
        hi = GAUTENG_2026[i + 1][0] if i + 1 < len(GAUTENG_2026) else TOP_UPPER
        if lo == 15:
            # People under 18 are not in the game. Only 15-19 is published, so
            # 18-19 gets 2/5 of it (ASSUMED: births even across the five years).
            lo, m, f = 18, round(m * 2 / 5), round(f * 2 / 5)
            hi = 20
        rows.append((lo, hi, "male", m))
        rows.append((lo, hi, "female", f))
    total = sum(r[3] for r in rows)
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["age_lower", "age_upper", "sex", "count", "share", "tag", "note"])
        for lo, hi, sex, count in rows:
            if lo == 18:
                tag, note = "adjusted", "2/5 of the published 15-19 group (even births assumed)"
            else:
                tag, note = "data", "Stats SA P0302 2026 Table 10(a), Gauteng"
                if lo == 80:
                    note += "; open 80+ group spread over 80-110, shaped by WPP survival"
            w.writerow([lo, hi, sex, count, f"{count / total:.6f}", tag, note])
    print(f"wrote {OUT} ({total:,} adults 18+)")


if __name__ == "__main__":
    main()
