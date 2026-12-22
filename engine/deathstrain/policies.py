from dataclasses import dataclass

import numpy as np

from deathstrain.state import People, assumption, rng_for

# ---------------------------------------------------------------------------
# Policies: one row per policy (not per person)
# Claude-assisted (13 Dec 2026): written to Devon's design in the "Build policy
# records and exposure" thread. Logged in docs/AUTHORSHIP.md.
#
# A person can hold several policies at once and can lapse and buy again, so the
# Policies table (not People) is the source of truth. Time is counted in steps
# ("quarters" when dt = 1/4). Timing rules, used by exposure.py too:
#   - a policy starts at the START of step entry_q;
#   - a death in step k happens mid-step: exit_q = k, exit time (k + 1/2) dt;
#   - a lapse or expiry happens at a step boundary: exit_q = the step that
#     starts without the policy (a lapse drawn in step k has exit_q = k + 1).
# ---------------------------------------------------------------------------

CHANNELS = {"broker": 0, "direct": 1}
EXIT_REASONS = {"in_force": 0, "death": 1, "lapse": 2, "expiry": 3}

# Column name -> dtype. The single source of truth for Policies' columns.
POLICY_DTYPES = {
    "person": np.int32,  # row in People
    "insurer": np.uint8,  # insurer id (0 = the player)
    "channel": np.uint8,  # see CHANNELS
    "entry_q": np.int16,  # step at whose start the policy begins
    "entry_age": np.float32,  # exact age at entry, in years
    "sex": np.uint8,  # copied from People (0 = M, 1 = F)
    "term_q": np.int16,  # term in steps
    "sum_insured": np.float32,  # rand
    "product": np.uint8,  # position of the product in the insurer's product list
    "premium": np.float32,  # annual premium in rand, fixed at entry from the price list
    "reviewable": np.uint8,  # 1 if sold on reviewable terms (the insurer may raise the premium after the guarantee period)
    "escalate": np.uint8,
    "commission_paid": np.float32,  # rand of initial commission paid to the broker (0 for direct), for the refund on an early lapse
    "uw": np.uint8,  # underwriting level the applicant chose: 0 full, 1 simplified, 2 none (UW_CODE)
    "exit_q": np.int16,  # -1 while in force
    "exit_reason": np.uint8,  # see EXIT_REASONS
}

# The only columns an export may contain. Anything added to Policies later (a hidden
# frailty copy, a true q) stays out unless someone puts it here on purpose.
EXPORT_COLUMNS = ("policy", *POLICY_DTYPES)


@dataclass
class Policies:
    """All policies ever written, one row each. Column arrays, like People."""

    person: np.ndarray
    insurer: np.ndarray
    channel: np.ndarray
    entry_q: np.ndarray
    entry_age: np.ndarray
    sex: np.ndarray
    term_q: np.ndarray
    sum_insured: np.ndarray
    product: np.ndarray
    premium: np.ndarray
    uw: np.ndarray
    reviewable: np.ndarray
    escalate: np.ndarray
    commission_paid: np.ndarray
    exit_q: np.ndarray
    exit_reason: np.ndarray

    def __post_init__(self) -> None:
        self.check()

    def check(self) -> None:
        n = None
        for name, dtype in POLICY_DTYPES.items():
            col = getattr(self, name)
            if not isinstance(col, np.ndarray) or col.ndim != 1:
                raise TypeError(f"Policies.{name} must be a 1-D numpy array")
            if col.dtype != dtype:
                raise TypeError(f"Policies.{name} must be {np.dtype(dtype)}, got {col.dtype}")
            if n is None:
                n = col.size
            elif col.size != n:
                raise ValueError(f"Policies.{name} has {col.size} rows but the others have {n}")

    @classmethod
    def empty(cls) -> "Policies":
        return cls(**{name: np.zeros(0, dtype=dt) for name, dt in POLICY_DTYPES.items()})

    def __len__(self) -> int:
        return self.person.size

    def add(self, **columns) -> None:
        """Append new in-force policies. Give every column except exit_q and exit_reason,
        each as an array (or a single value, which is repeated). product and premium may be
        left out (0 and 0.0): the stub book has no products."""
        given = {k: np.atleast_1d(v) for k, v in columns.items()}
        given.setdefault("product", np.zeros(1, dtype=np.uint8))
        given.setdefault("premium", np.zeros(1, dtype=np.float32))
        given.setdefault("uw", np.zeros(1, dtype=np.uint8))
        given.setdefault("reviewable", np.zeros(1, dtype=np.uint8))
        given.setdefault("escalate", np.zeros(1, dtype=np.uint8))
        given.setdefault("commission_paid", np.zeros(1, dtype=np.float32))
        expected = set(POLICY_DTYPES) - {"exit_q", "exit_reason"}
        if set(given) != expected:
            raise ValueError(f"add needs exactly these columns: {sorted(expected)}")
        n = max(v.size for v in given.values())
        new = {k: np.broadcast_to(v, (n,)).astype(POLICY_DTYPES[k]) for k, v in given.items()}
        new["exit_q"] = np.full(n, -1, dtype=POLICY_DTYPES["exit_q"])
        new["exit_reason"] = np.zeros(n, dtype=POLICY_DTYPES["exit_reason"])
        for name in POLICY_DTYPES:
            setattr(self, name, np.concatenate([getattr(self, name), new[name]]))
        self.check()

    @property
    def in_force(self) -> np.ndarray:
        return self.exit_reason == EXIT_REASONS["in_force"]

    def count_by_person(self, n_people: int) -> np.ndarray:
        """In-force policies per person. Derived on demand, never stored, so it can't drift."""
        return np.bincount(self.person[self.in_force], minlength=n_people)

    def close_deaths(self, died: np.ndarray, step: int) -> int:
        """Mark every in-force policy of a person who died in this step. Returns how many."""
        hit = self.in_force & died[self.person]
        self.exit_q[hit] = step
        self.exit_reason[hit] = EXIT_REASONS["death"]
        return int(hit.sum())

    def in_force_at_start(self, n_steps: int) -> np.ndarray:
        """Policies in force at the start of each step 0 .. n_steps-1 (the census).

        A policy counts at the start of step k if it entered at or before k and has not
        left before k; a death in step k still counts at the start of k.
        """
        k = np.arange(n_steps)
        entered = np.searchsorted(np.sort(self.entry_q), k, side="right")
        gone_early = (self.exit_reason != EXIT_REASONS["in_force"]) & (
            self.exit_reason != EXIT_REASONS["death"]
        )
        left_by = np.searchsorted(np.sort(self.exit_q[gone_early]), k, side="right")
        died = self.exit_reason == EXIT_REASONS["death"]
        died_before = np.searchsorted(np.sort(self.exit_q[died]), k, side="left")
        return entered - left_by - died_before


def export_policies(policies: Policies, insurer: int) -> dict[str, np.ndarray]:
    """One insurer's policy records as plain columns, from the allow-list only.

    No file I/O. "policy" is the row number, so rows can be referred to later.
    """
    mine = policies.insurer == insurer
    out = {"policy": np.flatnonzero(mine)}
    for name in POLICY_DTYPES:
        out[name] = getattr(policies, name)[mine].copy()
    assert tuple(out) == EXPORT_COLUMNS
    return out


# ---------------------------------------------------------------------------
# Selection: policyholders die less than their trait multipliers say, at first
# Claude-assisted (13 Dec 2026): written in the "Add channel selection to mortality" thread.
#
# M_sel = 1 - d_channel * exp(-s / tau), where s is the policy's age (years since entry,
# at the start of the step). At entry the person's death rate is cut by d (broker 10%,
# direct 30%), and the cut fades to nothing over a few tau. Someone with several policies
# in force gets the strongest cut (smallest M_sel); someone with none gets 1. The result is
# the `selection` argument of death_probabilities / MortalityModel.draw_deaths.
#
# Where the values come from (scripts/selection_evidence.py, our own published tables, the
# mean of q_select / q_ultimate by entry age): direct 0.30 ~ SA85-90 heavy, duration-0 cut
# 0.22-0.38 at ages 20-60, falling to about 0.1 by duration 2 (tau about 2 at ages 30-40;
# AF92 gives tau 1.7-2.3). Broker 0.10 ~ SA85-90 light, cut 0 under 40, 0.08 at 40-50, 0.23 at
# 50-60, so about 0.08 over buying ages; AM92 male (0.17-0.24, but tau only 0.5-0.9) is the
# upper end. Only the order of magnitude is evidence-based; the round numbers are assumptions.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SelectionAssumptions:
    broker_discount: float = assumption(0.10, "A-SEL-BROKER", "Cut to the death rate at entry, broker channel")
    direct_discount: float = assumption(0.30, "A-SEL-DIRECT", "Cut to the death rate at entry, direct channel")
    tau_years: float = assumption(2.0, "A-SEL-TAU", "Time constant of the fade, years from policy entry")

    def __post_init__(self) -> None:
        for name in ("broker_discount", "direct_discount"):
            if not 0 <= getattr(self, name) < 1:
                raise ValueError(f"{name} must be at least 0 and below 1")
        if self.tau_years <= 0:
            raise ValueError("tau_years must be positive")


def selection_factor(
    n_people: int, policies: Policies, step: int, dt: float, sel: SelectionAssumptions
) -> np.ndarray:
    """M_sel for each person at this step: 1 for the uninsured, below 1 for policyholders."""
    out = np.ones(n_people)
    live = policies.in_force & (policies.entry_q <= step)
    if live.any():
        disc = np.where(policies.channel[live] == CHANNELS["broker"], sel.broker_discount, sel.direct_discount)
        s = (step - policies.entry_q[live].astype(float)) * dt
        np.minimum.at(out, policies.person[live], 1 - disc * np.exp(-s / sel.tau_years))
    return out


# ---------------------------------------------------------------------------
# Stub book: a placeholder until market.py and lapses.py
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class StubAssumptions:
    buy_share: float = assumption(0.01, "A-STUB-BUY", "Share of eligible uninsured adults who buy each step")
    lapse_w: float = assumption(0.08, "A-STUB-LAPSE", "Flat annual lapse rate; step lapse = 1-(1-w)^dt")
    term_years: int = assumption(10, "A-STUB-TERM", "Policy term in years")
    sum_insured: float = assumption(500_000.0, "A-STUB-SA", "Sum insured per policy (rand)")
    broker_share: float = assumption(0.5, "A-STUB-CHAN", "Share of new policies sold through brokers")
    max_buy_age: float = assumption(60.0, "A-STUB-AGE", "Oldest exact age at which anyone buys")

    def __post_init__(self) -> None:
        for name in ("buy_share", "lapse_w", "broker_share"):
            if not 0 <= getattr(self, name) <= 1:
                raise ValueError(f"{name} must be between 0 and 1")
        if self.term_years < 1 or self.sum_insured <= 0 or self.max_buy_age <= 18:
            raise ValueError("term_years >= 1, sum_insured > 0 and max_buy_age > 18 are required")


def stub_buy(
    people: People, policies: Policies, step: int, dt: float, rng: np.random.Generator,
    sa: StubAssumptions, insurer: int = 0,
) -> int:
    """New policies starting at the start of this step. Returns how many.

    Eligible: alive, age 18 to max_buy_age, no in-force policy with anyone. Two draws
    per slot (buy, channel), so a person's draws don't move when people are appended.
    """
    t = step * dt
    age = people.age(t)
    covered = policies.count_by_person(len(people)) > 0
    eligible = people.alive & ~covered & (age >= 18) & (age <= sa.max_buy_age)
    u_buy, u_chan = rng.random(len(people)), rng.random(len(people))
    who = np.flatnonzero(eligible & (u_buy < sa.buy_share))
    if who.size:
        policies.add(
            person=who, insurer=insurer,
            channel=np.where(u_chan[who] < sa.broker_share, CHANNELS["broker"], CHANNELS["direct"]),
            entry_q=step, entry_age=age[who], sex=people.sex[who],
            term_q=round(sa.term_years / dt), sum_insured=sa.sum_insured,
        )
    return int(who.size)


def stub_lapse_and_expire(policies: Policies, step: int, dt: float, rng: np.random.Generator,
                          sa: StubAssumptions) -> tuple[int, int]:
    """End-of-step exits for policies still in force after this step's deaths.

    Expiry first (entry + term reached), then a flat lapse 1-(1-w)^dt on the rest.
    Exits are dated step + 1. One draw per policy slot. Returns (lapses, expiries).
    """
    u = rng.random(len(policies))
    live = policies.in_force
    expiring = live & (policies.entry_q + policies.term_q == step + 1)
    lapsing = live & ~expiring & (u < 1 - (1 - sa.lapse_w) ** dt)
    for mask, reason in ((expiring, "expiry"), (lapsing, "lapse")):
        policies.exit_q[mask] = step + 1
        policies.exit_reason[mask] = EXIT_REASONS[reason]
    return int(lapsing.sum()), int(expiring.sum())


def run_stub_book(
    people: People, model, n_steps: int, seed: int, sa: StubAssumptions | None = None,
    dt: float = 0.25, insurer: int = 0, sel: SelectionAssumptions | None = None,
) -> tuple[Policies, np.ndarray]:
    """Run n_steps with the whole population dying (model.draw_deaths) and one stub insurer
    selling. No new entrants. Marks people.alive in place, like draw_deaths.
    With sel given, policyholders' deaths are scaled by selection_factor (default: off).

    Returns the Policies table and died_step (step of death per person, -1 if alive).
    """
    sa = StubAssumptions() if sa is None else sa
    policies = Policies.empty()
    died_step = np.full(len(people), -1, dtype=np.int16)
    for k in range(n_steps):
        stub_buy(people, policies, k, dt, rng_for(seed, k, "demand"), sa, insurer)
        m_sel = None if sel is None else selection_factor(len(people), policies, k, dt, sel)
        died, _ = model.draw_deaths(people, k * dt, dt, rng_for(seed, k, "deaths"), m_sel)
        died_step[died] = k
        policies.close_deaths(died, k)
        stub_lapse_and_expire(policies, k, dt, rng_for(seed, k, "lapses"), sa)
    return policies, died_step
