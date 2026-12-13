"""Run one insurer for the full horizon and print a year-end summary.

Claude-assisted (13 Dec 2026). Usage: python scripts/run_single.py [n_lives] [seed] [years]
"""

import sys
import time
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "engine"), str(Path(__file__).resolve().parents[1])]

from deathstrain.sim import new_game, step  # noqa: E402
from deathstrain.state import GameConfig  # noqa: E402
from loaders.world import load_world_inputs  # noqa: E402

n = int(sys.argv[1]) if len(sys.argv) > 1 else 100_000
seed = int(sys.argv[2]) if len(sys.argv) > 2 else 1
years = int(sys.argv[3]) if len(sys.argv) > 3 else 20
t0 = time.time()
state = new_game(GameConfig(n_lives=n, horizon_years=years), seed, load_world_inputs())
print(f"new_game {time.time() - t0:.1f}s, {n} lives")
while not state.game_over:
    _, reps = step(state)
    r = reps["You"]
    if r.year_end is not None:
        ye = r.year_end
        print(f"yr {state.step // 4:2d}  in force {r.in_force_end.sum():7.0f}  assets {r.assets / 1e6:9.1f}m  "
              f"V {r.reserves_end / 1e6:8.1f}m  SCR {r.scr / 1e6:7.1f}m  cover {r.cover_ratio:6.2f}  "
              f"A/E cum {ye.ae_count_cum:5.2f}  mort.profit {ye.mortality_profit / 1e6:6.2f}m  {r.status}")
print(f"done in {time.time() - t0:.1f}s")
