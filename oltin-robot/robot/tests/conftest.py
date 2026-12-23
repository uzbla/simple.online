import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from oltin_robot.synth import make_market  # noqa: E402


@pytest.fixture(scope="session")
def market():
    """Uch yillik sun'iy oltin bozori: trend, yon harakat va siqilish almashib turadi."""
    return make_market(years=3, seed=7)


@pytest.fixture(scope="session")
def m5(market):
    return market.m5
