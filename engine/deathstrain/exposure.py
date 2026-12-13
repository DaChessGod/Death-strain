from dataclasses import dataclass

import numpy as np

from deathstrain.policies import EXIT_REASONS, Policies

# ---------------------------------------------------------------------------
# Exposure: what the player (and the in-app graduation tests) do with the export
# Claude-assisted (13 Dec 2026): written to Devon's design in the "Build policy
# records and exposure" thread. Logged in docs/AUTHORSHIP.md.
#
# Age definition (Devon, 13 Dec): age last birthday everywhere. Rate age x covers the exact
# ages [x, x + 1). Mixed definitions were considered and dropped as needless complication.
#
# Timing (see policies.py): a policy is observed from entry to exit. A death in step k is
# placed MID-step, at (k + 1/2) dt: the engine only records the step of death, so the
# midpoint is the unbiased guess if the force is flat inside the step. Lapses and expiries
# sit at step boundaries. The valuation step V is the end of observation: nothing at or
# after the start of step V is seen, and policies still in force are censored there.
#
# Central exposure Ec_x  = time observed while the age falls in cell x.
# Initial exposure E_x   = Ec_x + for each death in the cell, the time from death to the
#                          end of the cell (the death is treated as if observed to the end).
# Crude q_x = A_x / E_x;  crude mu_(x + 1/2) = A_x / Ec_x.
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Exposure:
    ages: np.ndarray  # rate ages x (integers)
    central: np.ndarray  # Ec_x, in years
    initial: np.ndarray  # E_x, in years
    deaths: np.ndarray  # A_x

    @property
    def mid_age(self) -> np.ndarray:
        """Exact age at the middle of each cell: the age mu-hat belongs to."""
        return self.ages + 0.5

    @property
    def crude_q(self) -> np.ndarray:
        with np.errstate(divide="ignore", invalid="ignore"):
            return np.where(self.initial > 0, self.deaths / self.initial, np.nan)

    @property
    def crude_mu(self) -> np.ndarray:
        with np.errstate(divide="ignore", invalid="ignore"):
            return np.where(self.central > 0, self.deaths / self.central, np.nan)


def exposure(
    policies: Policies, valuation_q: int, dt: float = 0.25,
    select: np.ndarray | None = None,
) -> Exposure:
    """Exposure and deaths by rate age for the policies chosen by `select` (default all).

    Policies entering at or after valuation_q are ignored; deaths in or after step
    valuation_q are not seen; other exits at valuation_q or later are treated as censored.
    """
    keep = policies.entry_q < valuation_q
    if select is not None:
        keep &= np.asarray(select, dtype=bool)
    entry_q = policies.entry_q[keep].astype(float)
    a0 = policies.entry_age[keep].astype(float)
    reason = policies.exit_reason[keep]
    exit_q = policies.exit_q[keep].astype(float)

    died = (reason == EXIT_REASONS["death"]) & (exit_q < valuation_q)
    left = (reason != EXIT_REASONS["in_force"]) & ~died & (exit_q <= valuation_q)
    exit_time = np.where(died, (exit_q + 0.5) * dt, np.where(left, exit_q * dt, valuation_q * dt))
    a1 = a0 + (exit_time - entry_q * dt)  # exact age at exit

    first = np.floor(a0).astype(int)
    last = np.floor(np.nextafter(a1, -np.inf)).astype(int)  # cell holding the last instant
    lo_x = first.min() if first.size else 0
    n_cells = (last.max() - lo_x + 1) if first.size else 0
    central = np.zeros(n_cells)
    initial = np.zeros(n_cells)
    deaths = np.zeros(n_cells)
    for j in range(int((last - first).max()) + 1 if first.size else 0):
        x = first + j
        live = x <= last
        cell_lo = x
        overlap = np.clip(np.minimum(a1, cell_lo + 1) - np.maximum(a0, cell_lo), 0, None)
        central += np.bincount((x - lo_x)[live], weights=overlap[live], minlength=n_cells)
    # deaths: counted in the cell of the death age; initial exposure runs to the cell's end
    x_death = last[died]
    deaths += np.bincount(x_death - lo_x, minlength=n_cells)
    to_end = (x_death + 1) - a1[died]
    initial = central + np.bincount(x_death - lo_x, weights=to_end, minlength=n_cells)
    return Exposure(np.arange(lo_x, lo_x + n_cells), central, initial, deaths)
