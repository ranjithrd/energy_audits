import pytest
from data_pipeline.families import tag_family

# Titles as extracted from the corpus.
CASES = [
    ("Energy Efficient Motor in Rotary Furnace (10 HP)", "efficient_motor"),
    ("Variable Frequency Drive for Compressor Motor - 60 HP", "vfd"),
    ("Energy cost reduction by replacing V-belts with flat belts on expeller motors", "transmission_drive"),
    ("Replacement of Cone Polishers with Whiteners 1 TPH", "process_equipment"),
    ("Thermal energy storage system in place of conventional ice bank tank (IBT)", "refrigeration"),
    (
        "Biomass gasifier system (up to 50 ton/batch) for heat supply to down draft kiln",
        "fuel_switch_gasifier",
    ),
    ("Replacement of conventional milling machine by CNC milling machine", "productivity_cnc"),
    ("WHRS in Refrigeration System by De-super Heater Technology (210 TR)", "waste_heat_recovery"),
    ("Installation of APFC to maintain unity power factor", "power_factor"),
]


@pytest.mark.parametrize(("title", "family"), CASES)
def test_measure_titles_map_to_their_calculation_family(title, family):
    assert tag_family("", title) == family


def test_system_descriptions_are_only_a_fallback():
    # The existing system mentions a furnace, but the measure is a ventilator.
    assert (
        tag_family("eco_ventilator", "Eco ventilators in place of exhaust fans", "fans near furnace")
        == "fan_blower"
    )
    assert tag_family("", "Project 7", existing="old reciprocating compressor") == "compressed_air"


def test_unknown_measures_are_not_forced_into_a_family():
    assert tag_family("", "Replacement of iron buckets with plastic ones") == "unclassified"
