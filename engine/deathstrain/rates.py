"""rates.py: the interest-rate path of the game (a CIR short rate) and what hangs off it.

Claude-assisted (13 Dec 2026): written in the "Polish Decisions page" thread to Devon's design (a Cox-Ingersoll-Ross
model, 13 Dec; forecasting the rates is a progression path for the player).

The short rate r follows dr = kappa (theta - r) dt + sigma sqrt(r) dW, simulated exactly at each step with the noncentral
chi-square transition: r(t+h) = c X, c = sigma^2 (1 - e^{-kappa h}) / (4 kappa), X ~ chi'^2(d = 4 kappa theta / sigma^2,
lambda = r(t) e^{-kappa h} / c). It stays positive and reverts to theta. The whole path is a function of the game seed and the
step, so a saved game (which replays decisions) sees the same rates.

Inflation (A-RATE-INFLA, A-RATE-INFLB, A-RATE-INFLKAPPA, A-RATE-INFLSIGMA) follows the rate: pi = a + b r + u, with u a mean-reverting shock (fitted to SA CPI, 2000-2025). The price level
(rates.price_index) is the running total of it and drives the company's costs and the rivals' costs.

Everything that earns or pays interest hangs off r:
  asset yield  = r + A-RATE-ASSETSPREAD   (what the insurer's assets earn; 8.05% when r = theta)
  prime        = r + A-RATE-PRIMESPREAD   (loans and mortgage; 10.48% when r = theta)
Reserving and pricing interest stay the player's own choices; the gap between them and the earned rate is the investment spread.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from deathstrain.state import assumption


@dataclass(frozen=True)
class RateAssumptions:
    start: float = assumption(0.0725, "A-RATE-START", "Short rate at the first step (the repo rate when the game was written, 7.25%)")
    kappa: float = assumption(0.22, "A-RATE-KAPPA", "CIR speed of reversion to the long-run level (a year); half-life about 3.1 years. Fitted: SA 3-month interbank rate, quarterly 2000-2026, maximum likelihood (scripts/fit_cir.py)")
    theta: float = assumption(0.068, "A-RATE-THETA", "CIR long-run level of the short rate. Fitted (as A-RATE-KAPPA); the 2000-2026 average was 7.3%")
    sigma: float = assumption(0.045, "A-RATE-SIGMA", "CIR volatility: the rate moves about sigma x sqrt(r) a year (about 1.2 points at 7%). Fitted (as A-RATE-KAPPA)")
    infl_a: float = assumption(0.018, "A-RATE-INFLA", "Inflation = a + b x short rate + u: the intercept. Judgement: with b it puts the long-run level at 3.5%, inside the 3% plus or minus 1 point target (the 2000-2025 fit covers a higher target)")
    infl_b: float = assumption(0.25, "A-RATE-INFLB", "Inflation = a + b x short rate + u: how far inflation follows the short rate (judgement)")
    infl_kappa: float = assumption(0.50, "A-RATE-INFLKAPPA", "Speed (a year) at which the inflation shock u fades (judgement)")
    infl_sigma: float = assumption(0.012, "A-RATE-INFLSIGMA", "Long-run size (standard deviation scale) of the inflation shock u (judgement)")
    asset_spread: float = assumption(0.0125, "A-RATE-ASSETSPREAD", "Asset yield above the short rate (8.05% at the long-run level). Judgement: the long government yield averaged 2.1 points above the 3-month rate in 2000-2026, and assets are part cash, part bonds")
    prime_spread: float = assumption(0.0368, "A-RATE-PRIMESPREAD", "Prime above the short rate: prime = repo + 3.5 points, and the 3-month interbank rate averaged 0.18 points below repo in 2000-2026")

    def __post_init__(self) -> None:
        if min(self.start, self.kappa, self.theta) <= 0 or self.sigma < 0:
            raise ValueError("rate parameters must be positive (sigma may be 0 for a constant rate)")


_CACHE: dict = {}


def _step(rng: np.random.Generator, r: np.ndarray | float, h: float, ra: RateAssumptions):
    """One exact CIR transition of length h (years). r may be an array of paths."""
    if ra.sigma == 0:
        return ra.theta + (np.asarray(r) - ra.theta) * np.exp(-ra.kappa * h)
    c = ra.sigma ** 2 * (1 - np.exp(-ra.kappa * h)) / (4 * ra.kappa)
    d = 4 * ra.kappa * ra.theta / ra.sigma ** 2
    lam = np.asarray(r) * np.exp(-ra.kappa * h) / c
    return c * rng.noncentral_chisquare(d, lam)


def path(seed: int, n_steps: int, dt: float, ra: RateAssumptions) -> np.ndarray:
    """Short rate at the start of each step 0..n_steps (one extra), deterministic in the seed."""
    key = (seed, n_steps, dt, ra)
    hit = _CACHE.get(key)
    if hit is not None:
        return hit
    rng = np.random.default_rng([int(seed), 7_300_001])
    out = np.empty(n_steps + 1)
    out[0] = ra.start
    for k in range(n_steps):
        out[k + 1] = float(_step(rng, out[k], dt, ra))
    out.setflags(write=False)
    if len(_CACHE) > 8:
        _CACHE.clear()
    _CACHE[key] = out
    return out


def inflation_path(seed: int, n_steps: int, dt: float, ra: RateAssumptions) -> np.ndarray:
    """Yearly inflation at the start of each step 0..n_steps: a + b r + u, u an exact Ornstein-Uhlenbeck shock. Deterministic in the seed."""
    key = ("infl", seed, n_steps, dt, ra)
    hit = _CACHE.get(key)
    if hit is not None:
        return hit
    r = path(seed, n_steps, dt, ra)
    rng = np.random.default_rng([int(seed), 7_300_003])
    decay = np.exp(-ra.infl_kappa * dt)
    sd = ra.infl_sigma * np.sqrt((1 - decay ** 2) / (2 * ra.infl_kappa))
    u = np.empty(n_steps + 1)
    u[0] = 0.0
    z = rng.standard_normal(n_steps)
    for k in range(n_steps):
        u[k + 1] = u[k] * decay + sd * z[k]
    out = ra.infl_a + ra.infl_b * r + u
    out.setflags(write=False)
    if len(_CACHE) > 16:
        _CACHE.clear()
    _CACHE[key] = out
    return out


def price_index_path(seed: int, n_steps: int, dt: float, ra: RateAssumptions) -> np.ndarray:
    """Price level at the start of each step, 1.0 at step 0: exp of the inflation accumulated so far."""
    key = ("pidx", seed, n_steps, dt, ra)
    hit = _CACHE.get(key)
    if hit is not None:
        return hit
    pi = inflation_path(seed, n_steps, dt, ra)
    out = np.exp(np.concatenate(([0.0], np.cumsum(pi[:-1] * dt))))
    out.setflags(write=False)
    _CACHE[key] = out
    return out


def _horizon(state) -> int:
    cfg = state.config
    return cfg.horizon_years * cfg.steps_per_year + 1


def inflation(state, k: int | None = None) -> float:
    """Yearly inflation at the start of step k (default: now)."""
    k = state.step if k is None else k
    p = inflation_path(state.seed, _horizon(state), state.config.dt, state.world.sim.rates)
    return float(p[min(k, p.size - 1)])


def price_index(state, k: int | None = None) -> float:
    """Price level at the start of step k, 1.0 at the start of the game. Wages, rent, head office, medical evidence and the
    rivals' costs rise with it; the player's premiums and the benefits of policies already sold do not."""
    k = state.step if k is None else k
    p = price_index_path(state.seed, _horizon(state), state.config.dt, state.world.sim.rates)
    return float(p[min(k, p.size - 1)])


def inflation_yoy(state, k: int | None = None) -> float:
    """What players are shown: the rise in the price level over the last year (the current rate until there is a year of history)."""
    k = state.step if k is None else k
    spy = state.config.steps_per_year
    return inflation(state, k) if k < spy else price_index(state, k) / price_index(state, k - spy) - 1.0


def inflation_history(state) -> list[float]:
    """Year-on-year inflation at every step from the player's start up to now."""
    return [inflation_yoy(state, k) for k in range(getattr(state, "start_step", 0), state.step + 1)]


def short_rate(state, k: int | None = None) -> float:
    """The short rate at the start of step k (default: the state's current step)."""
    cfg = state.config
    k = state.step if k is None else k
    p = path(state.seed, cfg.horizon_years * cfg.steps_per_year + 1, cfg.dt, state.world.sim.rates)
    return float(p[min(k, p.size - 1)])


def asset_yield(state, k: int | None = None) -> float:
    return short_rate(state, k) + state.world.sim.rates.asset_spread


def prime(state, k: int | None = None) -> float:
    return short_rate(state, k) + state.world.sim.rates.prime_spread


def history(state) -> list[float]:
    """Asset yield at every step from the player's start up to now (for the rate chart)."""
    cfg = state.config
    p = path(state.seed, cfg.horizon_years * cfg.steps_per_year + 1, cfg.dt, state.world.sim.rates)
    s = state.world.sim.rates.asset_spread
    return [float(x) + s for x in p[getattr(state, "start_step", 0): state.step + 1]]


def forecast(state, quarters: int = 20, n_paths: int = 2000) -> dict:
    """What the rate model itself expects from now: the mean and the 10th/90th percentile of the asset yield at each step ahead.

    This is the 'rate outlook' a player can buy (research report). It uses the true model and parameters, so it is as good
    as a forecast can be: the future is still random, which is what the band shows."""
    cfg, ra = state.config, state.world.sim.rates
    rng = np.random.default_rng([int(state.seed), 7_300_002, int(state.step)])
    r = np.full(n_paths, short_rate(state))
    mean, lo, hi = [], [], []
    s = ra.asset_spread
    for _ in range(quarters):
        r = _step(rng, r, cfg.dt, ra)
        y = r + s
        mean.append(float(y.mean())); lo.append(float(np.percentile(y, 10))); hi.append(float(np.percentile(y, 90)))
    return {"step_years": cfg.dt, "mean": mean, "p10": lo, "p90": hi, "long_run": ra.theta + s,
            "inflation_long_run": ra.infl_a + ra.infl_b * ra.theta}
