import deathstrain
import numpy as np


def test_import():
    assert deathstrain is not None


def test_numpy_works():
    assert np.cumprod([1, 2, 3])[-1] == 6
