"""True (hidden) mortality: who dies each step.

Claude-assisted (12 Dec 2026): written to Devon's design in the "Build mortality.py"
thread. Logged in docs/AUTHORSHIP.md.

Plan, built in pieces:
  1. MortalityAssumptions: the multiplier values, each with an A- ID   <- this file so far
  2. combined trait multiplier, normalised to average 1 by age band and sex
  3. province multiplier M_prov (ages 18+ only), bisected so e0 hits the Gauteng target
  4. draw_deaths: q_i = 1 - (1 - q_base)^M_i, with q_base from tables.hqu
"""

from dataclasses import dataclass

from deathstrain.population import N_AGE_BANDS, N_BMI, N_INCOME, N_OCCUPATION, CONDITION_ORDER
from deathstrain.state import assumption

# Every value below is an ASSUMPTION chosen by Devon (12 Dec 2026), not data.
# Tuples are indexed like the People codes minus 1 (income_band 1 is index 0).
# Age-band tuples follow population.TRAIT_AGE_BAND_STARTS: 18-24, 25-34, ..., 65-74, 75+.


@dataclass(frozen=True)
class MortalityAssumptions:
    """The relative-risk multipliers on the WPP base mortality.

    Each multiplier is later normalised to average 1 by age band and sex, so these
    numbers only set how risk is spread between people, not the overall level.
    """

    income: tuple = assumption(
        (1.5, 1.2, 1.0, 0.7, 0.5), "A-MORT-INC",
        "Relative mortality by income band 1 to 5 (top band 30-50% of the bottom, spec 3)",
    )
    smoker_ratio: tuple = assumption(
        (1.8, 1.9, 1.9, 1.8, 1.6, 1.45, 1.3), "A-MORT-SMK",
        "Smoker / non-smoker ratio R_x by age band, before the hidden gap",
    )
    smoker_gap: float = assumption(
        1.2, "A-MORT-SMKGAP",
        "Hidden factor delta: smoker multiplier = 1 + delta (R_x - 1), so truth differs from any basis",
    )
    bmi: tuple = assumption(
        (1.4, 1.0, 0.95, 1.15, 1.5), "A-MORT-BMI",
        "Relative mortality by BMI band (<18.5, 18.5-25, 25-30, 30-35, 35+)",
    )
    conditions: tuple = assumption(
        (1.8, 1.3, 2.2, 1.6), "A-MORT-COND",
        "Relative mortality per condition (diabetes, hypertension, heart disease, cancer history); several multiply",
    )
    hiv: float = assumption(
        2.5, "A-MORT-HIV",
        "Relative mortality for HIV positive (most are on ART in Gauteng, so well below untreated)",
    )
    occupation: tuple = assumption(
        (0.9, 1.0, 1.1, 1.3), "A-MORT-OCC",
        "Relative mortality by occupation class 1 (office) to 4 (hazardous)",
    )
    age_taper: tuple = assumption(
        (1.0, 1.0, 1.0, 1.0, 1.0, 0.7, 0.4), "A-MORT-TAPER",
        "By age band: share of each excess (M - 1) kept; relative risks fade in old age",
    )

    def __post_init__(self) -> None:
        sizes = {
            "income": N_INCOME,
            "smoker_ratio": N_AGE_BANDS,
            "bmi": N_BMI,
            "conditions": len(CONDITION_ORDER),
            "occupation": N_OCCUPATION,
            "age_taper": N_AGE_BANDS,
        }
        for name, size in sizes.items():
            value = getattr(self, name)
            if len(value) != size:
                raise ValueError(f"MortalityAssumptions.{name} needs {size} values, got {len(value)}")
            if not all(isinstance(v, (int, float)) and v > 0 for v in value):
                raise ValueError(f"MortalityAssumptions.{name} values must be numbers above 0, got {value!r}")
        if not self.smoker_gap > 0:
            raise ValueError(f"smoker_gap must be above 0, got {self.smoker_gap!r}")
        if not self.hiv > 0:
            raise ValueError(f"hiv must be above 0, got {self.hiv!r}")
        if not all(0 <= v <= 1 for v in self.age_taper):
            raise ValueError(f"age_taper values must be from 0 to 1, got {self.age_taper!r}")
