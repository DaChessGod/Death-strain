import pytest

from deathstrain.mortality import MortalityAssumptions
from deathstrain.state import assumptions


def test_defaults_and_ids():
    ma = MortalityAssumptions()
    ids = [a["a_id"] for a in assumptions(ma)]
    assert len(ids) == 8 and len(set(ids)) == 8
    assert all(i.startswith("A-MORT-") for i in ids)


@pytest.mark.parametrize(
    "bad",
    [{"income": (1.0, 1.0)}, {"bmi": (1, 1, 1, 1, 0)}, {"smoker_gap": 0}, {"hiv": -1}, {"age_taper": (1, 1, 1, 1, 1, 1.5, 0.4)}],
)
def test_rejects_bad_values(bad):
    with pytest.raises(ValueError):
        MortalityAssumptions(**bad)
