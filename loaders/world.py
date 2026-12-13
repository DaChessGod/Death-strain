"""Load everything new_game needs from the data folder (the engine does no file I/O).

Claude-assisted (13 Dec 2026): written in the "Merge batch and build the game loop" thread.
Logged in docs/AUTHORSHIP.md.
"""

from __future__ import annotations

from deathstrain.progression import build_progression_rates
from deathstrain.world import WorldInputs
from loaders.mortality import load_gauteng_e0_2026, load_select_table, load_ultimate_table, load_wpp_table
from loaders.traits import load_population_assumptions, load_trait_tables


def load_world_inputs(**overrides) -> WorldInputs:
    """Population, trait progression, WPP tables, Gauteng e0 targets and the pricing bases.

    Bases (male, female): SA85-90 light / heavy / combined (same table for both sexes) and
    AM92/AF92 (select, male and female).
    """
    e0 = load_gauteng_e0_2026()
    bases = {
        "SA85-90 light": (load_select_table("sa8590_light", "SA85-90 light"),) * 2,
        "SA85-90 heavy": (load_select_table("sa8590_heavy", "SA85-90 heavy"),) * 2,
        "SA85-90 combined": (load_select_table("sa8590_combined", "SA85-90 combined"),) * 2,
        "AM92/AF92": (load_select_table("am92", "AM92"), load_select_table("af92", "AF92")),
    }
    return WorldInputs(
        population=load_population_assumptions(),
        progression_rates=build_progression_rates(load_trait_tables()),
        wpp_tables=(load_wpp_table("male"), load_wpp_table("female")),
        e0_targets=(e0["male"], e0["female"]) if isinstance(e0, dict) and "male" in e0 else tuple(e0),
        bases=bases, **overrides)
