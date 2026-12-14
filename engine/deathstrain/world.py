"""world.py: the models and assumptions a game needs besides State's tables.

Claude-assisted (13 Dec 2026): written in the "Merge batch and build the game loop" thread.
Logged in docs/AUTHORSHIP.md.

The engine does no file I/O, so whoever starts a game (a script, the browser worker) loads the
data and passes it in as WorldInputs; new_game turns it into a World stored in State.world.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from deathstrain.lapses import LapseAssumptions
from deathstrain.market import MarketAssumptions
from deathstrain.mortality import MortalityModel
from deathstrain.operations import OpsAssumptions
from deathstrain.policies import SelectionAssumptions, StubAssumptions
from deathstrain.population import PopulationAssumptions
from deathstrain.rates import RateAssumptions
from deathstrain.progression import ProgressionAssumptions, ProgressionRates
from deathstrain.state import assumption
from deathstrain.tables import Basis


@dataclass(frozen=True)
class SimAssumptions:
    """Placeholders for the parts that are not built yet (market.py, operations.py)."""

    start_capital: float = assumption(50_000_000.0, "A-SIM-CAPITAL", "Starting capital of a new insurer (rand). Devon, 13 Dec: R100m gave SCR cover of 50 to 300 for years, so capital was never managed")
    scr_floor: float = assumption(15_000_000.0, "A-SIM-SCRFLOOR", "Minimum SCR (rand): a licensed insurer needs a minimum amount of capital however small its book (stands in for the minimum capital requirement and the risks the mortality-only SCR leaves out: lapse, expense, operational). Placeholder: check the Prudential Standard figure")
    asset_yield: float = assumption(0.0805, "A-SIM-YIELD", "Long-run asset yield (long-run short rate 6.8% + 1.25%): used for valuation and as the default earned rate in the profit test. Assets actually earn the CIR path in rates.py, which reverts to it")
    rates: RateAssumptions = field(default_factory=RateAssumptions)
    initial_expense: float = assumption(1_500.0, "A-SIM-INIT", "Actual cost of writing a policy (rand)")
    renewal_expense: float = assumption(350.0, "A-SIM-RENEW", "Actual cost of servicing a policy (rand a year)")
    claim_expense: float = assumption(500.0, "A-SIM-CLAIMEXP", "Actual cost of handling a claim (rand)")
    overhead: float = assumption(6_000_000.0, "A-SIM-OVERHEAD", "Unused since operations.py (head office is A-OPS-HEADOFF)")
    sum_insured_choices: tuple = assumption((250_000.0, 500_000.0, 1_000_000.0, 2_000_000.0, 5_000_000.0), "A-SIM-SA", "Sums insured of new policies (the R5m cases are above the retention limit, so they need reinsurance)")
    sum_insured_probs: tuple = assumption((0.40, 0.35, 0.19, 0.05, 0.01), "A-SIM-SAP", "Probability of each sum insured")
    term_choices: tuple = assumption((10, 15, 20), "A-SIM-TERMS", "Terms (years) of new policies")
    term_probs: tuple = assumption((0.3, 0.3, 0.4), "A-SIM-TERMP", "Probability of each term")
    funeral_sums: tuple = assumption((10_000.0, 20_000.0, 50_000.0, 100_000.0), "A-SIM-FUNSA", "Sums insured of new funeral policies (products.md: R10k to R100k)")
    funeral_ref_sum: float = assumption(30_000.0, "A-SIM-FUNREF", "Sum insured the funeral starter price list is worked out for (fixed expenses weigh on small sums)")
    price_ref_sum: float = assumption(500_000.0, "A-SIM-REFSUM", "Sum insured the starter price list is worked out for")
    max_buy_age: int = assumption(65, "A-SIM-MAXAGE", "Oldest age last birthday at which anyone buys")
    notable_claim: float = assumption(1_000_000.0, "A-SIM-NOTABLE", "Claims at or above this appear as notable")
    reserve_method: str = assumption("gross", "A-SIM-RESMETH", "Reserve method: gross or net")
    zeroise: bool = assumption(True, "A-SIM-ZERO", "Floor each policy's reserve at 0")
    surrender_penalty: float = assumption(0.10, "A-PT-SURR", "Surrender value of an endowment = (1 - penalty) x reserve (the same as the profit test)")
    launch_steps: int = assumption(2, "A-SIM-LAUNCH", "Steps from launching a product to selling it, until operations.py")
    starter_margin: float = assumption(0.15, "A-SIM-MARGIN", "Loading in the starter price list")

    def __post_init__(self) -> None:
        if abs(sum(self.sum_insured_probs) - 1) > 1e-9 or len(self.sum_insured_probs) != len(self.sum_insured_choices):
            raise ValueError("sum_insured_probs must match sum_insured_choices and add up to 1")
        if abs(sum(self.term_probs) - 1) > 1e-9 or len(self.term_probs) != len(self.term_choices):
            raise ValueError("term_probs must match term_choices and add up to 1")
        if self.reserve_method not in ("gross", "net"):
            raise ValueError("reserve_method must be 'gross' or 'net'")


@dataclass(frozen=True)
class WorldInputs:
    """Everything new_game needs that comes from files. bases maps a table name to (male, female)."""

    population: PopulationAssumptions
    progression_rates: ProgressionRates
    wpp_tables: tuple  # (male, female) life tables for the population's mortality
    e0_targets: tuple  # (male, female) target life expectancy at birth
    bases: dict[str, tuple[Basis, Basis]]
    progression: ProgressionAssumptions = field(default_factory=ProgressionAssumptions)
    selection: SelectionAssumptions = field(default_factory=SelectionAssumptions)
    stub: StubAssumptions = field(default_factory=lambda: StubAssumptions(buy_share=0.01, term_years=20))
    sim: SimAssumptions = field(default_factory=SimAssumptions)
    market: MarketAssumptions = field(default_factory=MarketAssumptions)
    lapse: LapseAssumptions = field(default_factory=LapseAssumptions)
    ops: OpsAssumptions = field(default_factory=OpsAssumptions)


@dataclass
class World:
    """Fixed inputs plus the mortality model, whose normalisation is refreshed once a year."""

    mortality: MortalityModel
    population: PopulationAssumptions
    progression_rates: ProgressionRates
    progression: ProgressionAssumptions
    bases: dict[str, tuple[Basis, Basis]]
    selection: SelectionAssumptions
    stub: StubAssumptions
    sim: SimAssumptions
    table_cache: dict = field(default_factory=dict)  # (table, m, i, dt) -> BasisTables
    market: MarketAssumptions = field(default_factory=MarketAssumptions)
    lapse: LapseAssumptions = field(default_factory=LapseAssumptions)
    ops: OpsAssumptions = field(default_factory=OpsAssumptions)
