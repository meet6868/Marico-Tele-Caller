"""Every scenario script (19 provided + 6 surprise + edge cases + design-16 tests), in scripted mode."""
import asyncio

import pytest

from sim import retailer_sim

SCENARIOS = retailer_sim.load_scenarios()


@pytest.mark.parametrize("scn", SCENARIOS, ids=[s["id"] for s in SCENARIOS])
def test_scenario(scn, tmp_path):
    res = asyncio.run(retailer_sim.run(scn, runs_dir=tmp_path))
    assert res.passed, "\n".join(res.failures + ["--- transcript ---"] + res.transcript)
