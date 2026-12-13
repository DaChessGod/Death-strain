"""A Cox proportional hazards fit, in numpy.

The hazard of person i at age t is h0(t) x exp(x_i . beta). Age is the time scale and every policy
enters the risk set at its entry age (left truncation: a person is only watched from the day they buy
cover, so they are not at risk, and cannot be seen to die, before that). The partial likelihood has no
baseline in it, so beta is found by Newton-Raphson on the partial log-likelihood with Breslow's
handling of tied death ages.

Claude-assisted (13 Dec 2026). Logged in docs/AUTHORSHIP.md.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np


@dataclass
class CoxFit:
    beta: np.ndarray
    se: np.ndarray
    cov: np.ndarray
    loglik: float
    loglik0: float  # at beta = 0
    n_events: int
    iterations: int
    converged: bool

    @property
    def hr(self) -> np.ndarray:
        return np.exp(self.beta)

    def hr_range(self, z: float = 1.96) -> tuple[np.ndarray, np.ndarray]:
        return np.exp(self.beta - z * self.se), np.exp(self.beta + z * self.se)

    @property
    def p_value(self) -> np.ndarray:
        with np.errstate(divide="ignore", invalid="ignore"):
            z = np.abs(self.beta / self.se)
        return np.array([math.erfc(x / math.sqrt(2.0)) if np.isfinite(x) else float("nan") for x in z])


def _risk_sums(w: np.ndarray, x: np.ndarray, in_order: np.ndarray, out_order: np.ndarray, in_pos: np.ndarray, out_pos: np.ndarray):
    """S0, S1, S2 at each death age: sums of w, w x and w x x' over the policies at risk then.

    A policy is at risk at age t when entry <= t <= exit. With the entries and the exits sorted, the sum over
    the at-risk set is (sum over entries <= t) minus (sum over exits < t), both read off cumulative sums."""
    p = x.shape[1]
    d = in_pos.size

    def pick(col_in: np.ndarray, col_out: np.ndarray) -> np.ndarray:
        ci = np.concatenate(([0.0], np.cumsum(col_in[in_order])))
        co = np.concatenate(([0.0], np.cumsum(col_out[out_order])))
        return ci[in_pos] - co[out_pos]

    s0 = pick(w, w)
    s1 = np.empty((d, p))
    s2 = np.empty((d, p, p))
    for a in range(p):
        wa = w * x[:, a]
        s1[:, a] = pick(wa, wa)
        for b in range(a, p):
            wab = wa * x[:, b]
            s2[:, a, b] = s2[:, b, a] = pick(wab, wab)
    return s0, s1, s2


def cox_fit(entry: np.ndarray, exit_: np.ndarray, event: np.ndarray, x: np.ndarray, max_iter: int = 30, tol: float = 1e-9) -> CoxFit:
    """Fit beta by Newton-Raphson on the Breslow partial likelihood.

    entry, exit_ are the ages a policy is first and last watched (entry < exit_); event is True when it ended
    in death; x is n x p covariates. Returns the estimates, standard errors and log-likelihoods."""
    entry, exit_ = np.asarray(entry, float), np.asarray(exit_, float)
    event = np.asarray(event, bool)
    x = np.asarray(x, float)
    n, p = x.shape
    ages, counts = np.unique(exit_[event], return_counts=True)  # distinct death ages and the deaths at each
    if ages.size == 0:
        raise ValueError("no deaths to fit")
    in_order, out_order = np.argsort(entry, kind="stable"), np.argsort(exit_, kind="stable")
    in_pos = np.searchsorted(entry[in_order], ages, side="right")  # entries <= age
    out_pos = np.searchsorted(exit_[out_order], ages, side="left")  # exits < age
    sum_x_events = x[event].sum(axis=0)

    def evaluate(beta: np.ndarray):
        eta = x @ beta
        shift = eta.max()  # keeps exp() in range; cancels in every ratio below
        w = np.exp(eta - shift)
        s0, s1, s2 = _risk_sums(w, x, in_order, out_order, in_pos, out_pos)
        loglik = float(sum_x_events @ beta - (counts * (np.log(s0) + shift)).sum())
        mean = s1 / s0[:, None]
        grad = sum_x_events - (counts[:, None] * mean).sum(axis=0)
        info = (counts[:, None, None] * (s2 / s0[:, None, None] - mean[:, :, None] * mean[:, None, :])).sum(axis=0)
        return loglik, grad, info

    beta = np.zeros(p)
    ll0, grad, info = evaluate(beta)
    ll, converged, it = ll0, False, 0
    for it in range(1, max_iter + 1):
        try:
            step = np.linalg.solve(info, grad)
        except np.linalg.LinAlgError:
            break
        new, scale = beta + step, 1.0
        ll_new, g_new, i_new = evaluate(new)
        while ll_new < ll - 1e-10 and scale > 1e-4:  # step halving keeps the likelihood from falling
            scale *= 0.5
            new = beta + scale * step
            ll_new, g_new, i_new = evaluate(new)
        beta, ll, grad, info = new, ll_new, g_new, i_new
        if np.max(np.abs(scale * step)) < tol:
            converged = True
            break
    try:
        cov = np.linalg.inv(info)
        se = np.sqrt(np.clip(np.diag(cov), 0.0, None))
    except np.linalg.LinAlgError:
        cov, se = np.full((p, p), np.nan), np.full(p, np.nan)
    return CoxFit(beta=beta, se=se, cov=cov, loglik=ll, loglik0=ll0, n_events=int(event.sum()), iterations=it, converged=converged)
