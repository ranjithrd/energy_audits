from contracts import CaseChunk
from evaluation.memorisation_probe import perturb_case, probe_sensitivity
from loco_fixtures import record


def _chunk(text: str) -> CaseChunk:
    return CaseChunk(
        chunk_id="c1", text=text, source_id="s", source_type="dpr", cluster="pali", technology="boiler"
    )


def test_perturb_scales_quantities_but_not_years():
    perturbed = perturb_case(_chunk("In 2018 the unit saved Rs 1,38,000 at 71.5% efficiency"), scale=2)
    assert perturbed.text == "In 2018 the unit saved Rs 276000 at 143% efficiency"
    assert perturbed.chunk_id == "c1-x2"


def test_perturb_small_values_keep_three_significant_figures_and_names_untouched():
    assert perturb_case(_chunk("payback 1.25 yr, CO2 cut 3 t")).text == "payback 1.5 yr, CO2 cut 3.6 t"


def test_probe_sensitivity():
    original = record("a", "motor", 100_000)
    assert probe_sensitivity(original, record("a", "motor", 120_000))
    assert not probe_sensitivity(original, record("a", "motor", 100_000))
    assert probe_sensitivity(original, original.model_copy(update={"annual_savings_value": None}))


def test_perturb_scales_numbers_with_units_but_not_names():
    assert perturb_case(_chunk("45kW motor, 3600hrs, CO2 and O2 trim, IE3")).text == (
        "54kW motor, 4320hrs, CO2 and O2 trim, IE3"
    )
