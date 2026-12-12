"""A small text playground for the simulated population and its deaths.

Claude-assisted (12 Dec 2026): written at Devon's request, in the "Build mortality.py"
thread. Not part of the engine; it only calls it. Run it from the repo root with:

    uv run python scripts/playground.py

Pick a number from the menu. Nothing is saved; "reset" starts again from the settings.
"""

import ast
import sys
from dataclasses import fields, replace
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parent.parent / "engine"), str(Path(__file__).resolve().parent.parent)]

from deathstrain.mortality import (  # noqa: E402
    MortalityAssumptions,
    build_mortality_model,
)
from deathstrain.population import draw_population, new_entrants, trait_age_band  # noqa: E402
from deathstrain.progression import build_progression_rates, progress_traits  # noqa: E402
from deathstrain.state import rng_for  # noqa: E402
from loaders.mortality import SEXES, load_gauteng_e0_2026, load_wpp_table  # noqa: E402
from loaders.traits import load_population_assumptions  # noqa: E402

AGE_BAND_NAMES = ["18-24", "25-34", "35-44", "45-54", "55-64", "65-74", "75+"]
GROUPS = {  # label -> (function giving a category number per person, names of the categories)
    "sex": (lambda p, t: p.sex.astype(int), ["male", "female"]),
    "age band": (lambda p, t: trait_age_band(p.age(t)), AGE_BAND_NAMES),
    "income band (1 = lowest)": (lambda p, t: p.income_band.astype(int) - 1, ["1", "2", "3", "4", "5"]),
    "smoker": (lambda p, t: p.smoker.astype(int), ["no", "yes"]),
    "HIV positive": (lambda p, t: p.hiv.astype(int), ["no", "yes"]),
    "BMI band": (lambda p, t: p.bmi_band.astype(int) - 1, ["<18.5", "18.5-25", "25-30", "30-35", "35+"]),
    "occupation class": (lambda p, t: p.occupation_class.astype(int) - 1, ["1", "2", "3", "4"]),
    "heart disease": (lambda p, t: ((p.conditions & 4) != 0).astype(int), ["no", "yes"]),
}


class Game:
    def __init__(
        self, n: int, seed: int, dt: float, frailty_variance: float, ma: MortalityAssumptions, progression: bool = True
    ):
        self.n, self.seed, self.dt, self.ma, self.progression = n, seed, dt, ma, progression
        self.pa = load_population_assumptions(frailty_variance=frailty_variance)
        self.people = draw_population(n, self.pa, rng_for(seed, 0, "population"))
        e0 = load_gauteng_e0_2026()
        self.model = build_mortality_model(
            self.people, tuple(load_wpp_table(s) for s in SEXES), tuple(e0[s] for s in SEXES), ma
        )
        self.province = self.model.province
        self.rates = build_progression_rates(self.pa.traits)
        self.step = 0
        self.stats = {g: [np.zeros(len(v[1])), np.zeros(len(v[1]))] for g, v in GROUPS.items()}  # deaths, exposure
        self.deaths_by_year = []

    @property
    def t(self) -> float:
        return self.step * self.dt

    def run_years(self, years: int) -> None:
        for _ in range(round(years / self.dt)):
            p, t = self.people, self.t
            before = p.alive.copy()
            died, _ = self.model.draw_deaths(p, t, self.dt, rng_for(self.seed, self.step, "deaths"))
            for g, (cat, names) in GROUPS.items():
                c = cat(p, t)
                self.stats[g][0] += np.bincount(c[died], minlength=len(names))
                self.stats[g][1] += np.bincount(c[before], minlength=len(names)) * self.dt
            self.deaths_by_year.append((t, int(died.sum())))
            if self.progression:
                # people age their traits (conditions, HIV, BMI); norm is refreshed once a game year
                progress_traits(p, t, self.dt, rng_for(self.seed, self.step, "progression"), self.rates)
                if self.step > 0 and abs(t - round(t)) < 1e-9:
                    self.model = self.model.renormalised(p, t)
            p.append(new_entrants(t, self.dt, self.n, self.pa, rng_for(self.seed, self.step, "population")))
            self.step += 1


def show_summary(game: Game) -> None:
    p, t = game.people, game.t
    alive = p.alive
    age = p.age(t)
    print(f"\nYear {t:.2f}: {int(alive.sum()):,} alive, {int((~alive).sum()):,} dead so far, "
          f"average age {age[alive].mean():.1f}")
    print("Province multipliers (M_prov):  male %.3f   female %.3f" % game.province)
    lows = list(range(18, 99, 5))
    counts = [
        [int((alive & (p.sex == s) & (age >= lo) & (age < (lo + 5 if lo < 98 else 200))).sum()) for s in (0, 1)]
        for lo in lows
    ]
    scale = max(1, -(-max(max(c) for c in counts) // 40))  # round up so no bar passes 40 characters
    print(f"\nAge pyramid (each # is {scale:,} people):")
    for lo, (men, women) in zip(lows, counts):
        label = f"{lo}-{lo + 4}" if lo < 98 else "98+"
        print(f"  {label:>6} {'#' * (men // scale):>40} | {'#' * (women // scale):<40}")
    print(" " * 28 + "men" + " " * 40 + "women")


def show_rates(game: Game) -> None:
    if game.step == 0:
        print("\nNo deaths yet. Choose 2 to run some years first.")
        return
    total_d = game.stats["sex"][0].sum()
    total_e = game.stats["sex"][1].sum()
    overall = total_d / total_e
    print(f"\nOverall: {int(total_d):,} deaths over {total_e:,.0f} person-years = {overall * 1000:.2f} per 1,000 a year")
    print("(Each group's rate is crude: it is not adjusted for age, so an older group looks worse.)")
    for g, (_, names) in GROUPS.items():
        d, e = game.stats[g]
        print(f"\n  {g}")
        for name, di, ei in zip(names, d, e):
            if ei > 0:
                r = di / ei
                print(f"    {name:>8}: {r * 1000:7.2f} per 1,000   ({r / overall:4.2f} x overall)   {int(di):>6,} deaths")


def ask(prompt: str, default, cast):
    raw = input(f"{prompt} [{default}]: ").strip()
    if not raw:
        return default
    try:
        return cast(raw)
    except ValueError:
        print("  Couldn't read that, keeping", default)
        return default


def main() -> None:
    cfg = {"n": 100_000, "seed": 1, "dt": 0.25, "frailty_variance": 0.1, "ma": MortalityAssumptions()}
    game = Game(**cfg)
    print("Death Strain playground. Starting population drawn from the Gauteng tables.")
    show_summary(game)
    while True:
        print("\n1 show population   2 run years of deaths + new 18-year-olds   3 death rates by group")
        print("4 change settings    5 change a multiplier    6 reset    0 quit")
        choice = input("> ").strip()
        if choice == "1":
            show_summary(game)
        elif choice == "2":
            years = ask("How many years", 5, int)
            game.run_years(years)
            show_summary(game)
        elif choice == "3":
            show_rates(game)
        elif choice == "4":
            cfg["n"] = ask("Number of people", cfg["n"], int)
            cfg["seed"] = ask("Seed", cfg["seed"], int)
            cfg["dt"] = ask("Step (1 = yearly, 0.25 = quarterly)", cfg["dt"], float)
            cfg["frailty_variance"] = ask("Frailty variance (0 = no hidden frailty)", cfg["frailty_variance"], float)
            game = Game(**cfg)
            show_summary(game)
        elif choice == "5":
            ma = cfg["ma"]
            print("Multipliers:")
            for f in fields(ma):
                print(f"  {f.name} = {getattr(ma, f.name)}")
            name = input("Which one to change? ").strip()
            if name not in {f.name for f in fields(ma)}:
                print("  Not one of the names above.")
                continue
            try:
                value = ast.literal_eval(input(f"New value for {name} (same shape as above): "))
                cfg["ma"] = replace(ma, **{name: value})
            except (ValueError, SyntaxError) as e:
                print("  Not accepted:", e)
                continue
            game = Game(**cfg)
            print("  Changed, and the population was redrawn. Choose 2 then 3 to see the effect.")
        elif choice == "6":
            game = Game(**cfg)
            show_summary(game)
        elif choice == "0":
            break


if __name__ == "__main__":
    main()
