"""The real suite for this package: one test per DPR worked example, asserting the
calculator reproduces the DPR's reported savings within 1% (exactly, for Alwar and
Pali — see the plan's "Done when" for component 2). Fill these in as calcs/*.py land;
each test should load its DPR from ../../../sample_data/dprs/ via contracts.DPRRecord."""

import pytest


@pytest.mark.skip(reason="TODO: verified Pali target efficiency, fuel type and price required")
def test_pali_boiler_dpr_reproduced_exactly():
    pass


@pytest.mark.skip(reason="TODO: verified Alwar hours, tariff, savings fraction and evidence required")
def test_alwar_compressor_dpr_reproduced_exactly():
    pass
