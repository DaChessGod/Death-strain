"""Commission cap and refunds (stage 2C)."""
import numpy as np
import pytest

from deathstrain.commission import paid_by_term, paid_rate, refund_share
from deathstrain.policies import CHANNELS
from deathstrain.sim import new_game, step
from deathstrain.state import GameConfig
from loaders.world import load_world_inputs


def test_cap_follows_the_term():
    np.testing.assert_allclose(paid_by_term(0.85, "level_term"), [0.325, 0.4875, 0.65])
    np.testing.assert_allclose(paid_by_term(0.40, "level_term"), [0.325, 0.40, 0.40])
    assert paid_rate(1.0, 30, "level_term") == pytest.approx(0.85)
    np.testing.assert_allclose(paid_by_term(1.0, "funeral"), [1.0, 1.0, 1.0])


def test_refund_follows_the_statutory_scale():
    months = [3, 6, 9, 12, 15, 21, 24, 36]
    np.testing.assert_allclose(refund_share(months, "level_term"), [1, 1, 0.625, 0.5, 0.375, 0.125, 0, 0])
    assert not refund_share(months, "funeral").any()


def test_game_pays_capped_commission_and_gets_refunds_on_lapses():
    st = new_game(GameConfig(n_lives=20_000, horizon_years=8), 3, load_world_inputs(), ("You",))
    ins = st.insurers["You"]
    ins.marketing_budget = 3_000_000
    ins.channels_on["broker"] = True
    ins.operations.broker_agreement_step = 0
    refunds = 0.0
    for _ in range(8):
        st, reports = step(st)
        r = reports["You"]
        pol = st.policies
        new = (pol.entry_q == r.step) & (pol.channel == CHANNELS["broker"])
        want = paid_rate(0.5, pol.term_q[new] / 4, "level_term") * pol.premium[new]
        np.testing.assert_allclose(pol.commission_paid[new], want, rtol=1e-5)
        gone = (pol.exit_reason == 2) & (pol.exit_q == r.step + 1)
        owed = pol.commission_paid[gone] * refund_share((r.step + 1 - pol.entry_q[gone]) * 3, "level_term")
        assert r.commission_refund == pytest.approx(float(owed.sum()), rel=1e-5)
        assert r.ledger["commission_refund"] == r.commission_refund
        refunds += r.commission_refund
    assert refunds > 0
    assert not st.policies.commission_paid[st.policies.channel == CHANNELS["direct"]].any()
