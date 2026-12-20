"""Tags each measure with the calculator family that would compute its saving. Families are grouped
by calculation method, not by equipment name: a 15 hp seed-cracker motor and a 75 kW machine-tool
motor are one calculator. Rules run in order, so a specific method (VFD on a compressor) is listed
before the general one (compressor). Unmatched measures stay "unclassified" rather than being
forced into a family, so the coverage table shows the real gap.

The order was set by reading every DPR title in the corpus against its assigned family."""

import re

# (family, pattern), matched against lower-cased text.
RULES: list[tuple[str, str]] = [
    # Controls whose saving is an assumed % cut in fuel or power; listed first because their
    # titles also name the VFD, furnace or stenter they control.
    (
        "monitoring_control",
        r"kwh (indicator|meter)|integrator|thermometer|pyrometer|flue gas analy|spectrometer|o2 analy"
        r"|oxygen (sensor|trim)|air[- ]fuel (ratio|controller)|excess air control|temperature control"
        r"|measurement and control|(humidity|moisture) (measurement|control)|energy monitor"
        r"|on-off controller",
    ),
    ("vfd", r"\bvfd\b|variable (frequency|speed)|frequency drive|\bvsd\b"),
    ("power_factor", r"power factor|\bapfc\b|capacitor"),
    ("demand_control", r"(maximum|contract) demand|\bmd controller"),
    (
        "voltage_optimisation",
        r"voltage (stabili[sz]er|controller|optimi)|servo stabili|lighting saver|energy saver|soft starter",
    ),
    ("biogas_methane", r"methane|biogas|anaerobic"),
    ("productivity_cnc", r"\bcnc\b|machining cent|turn[- ]mill|wire ?cut|laser cutting|turret punch"),
    # "Eco wind ventilator" is a roof ventilator, not wind power.
    ("solar_renewable", r"solar|aero generator|wind (turbine|power|energy|mill)"),
    (
        "waste_heat_recovery",
        r"waste heat|\bwhrs?\b|desuperheat|de-super|economi[sz]er|pre[- ]?heat|recuperat|heat pipe"
        r"|heat recovery|condensate recovery",
    ),
    # Electricity generated on site, priced against grid power, whatever the fuel.
    ("cogeneration_power", r"co-?generation|captive power|power generation|power plant|turbine|\bkva\b"),
    (
        "fuel_switch_gasifier",
        r"gasifier|gasification|producer gas|fuel switch|briquett|natural gas burner|biomass(?! gasifier)",
    ),
    ("insulation", r"insulat|refractory lining|ceramic fib|paint|cladding"),
    ("transmission_drive", r"\bbelts?\b|poly ?v\b"),
    # Machine replacements whose saving is the machine's own specific energy, unless the measure is
    # only its motor. Cluster names ("wire drawing cluster") must not trigger these.
    (
        "process_equipment",
        r"^(?!.*\bmotors?\b|.*ice bank|.*thermal (energy )?storage)"
        r".*(whitener|polisher|paddy cleaner|separator|elevator bucket|expeller|agitator"
        r"|filter press|\bloom|doubling|spinning|kolhu|stenter machine|hot air stenter)",
    ),
    ("pump", r"\bpumps?\b"),
    # Before furnaces: "energy efficient motor in rotary furnace" is a motor calculation.
    ("efficient_motor", r"motor|\bie[23]\b|rewound|re-?wind|star[- ]?delta|del-star"),
    ("induction_furnace", r"induction (furnace|melting|heating)|medium frequency"),
    ("kiln_process_change", r"tunnel kiln|kiln|cupola"),
    ("furnace_efficiency", r"furnace|re-?heating|melting|burner|combustion|excess air|oven"),
    (
        "boiler_thermal",
        r"boiler|thermic|thermopac|thermal fluid|hot (air|water) generator|steam|dryer|drier|heater",
    ),
    (
        "refrigeration",
        r"refrigerat|ice (plant|making|can)|block ice|tube ice|chiller|cold storage"
        r"|thermal (energy )?storage|ice bank|ammonia|condenser coil|air curtain|freezer|cold room"
        r"|air condition",
    ),
    ("compressed_air", r"compressor|compressed air|air leak"),
    ("fan_blower", r"\bfans?\b|blower|ventilat|cooling tower"),
    ("transmission_drive", r"gear ?box|transmission|direct drive|coupling|lubricat"),
    ("lighting", r"light|lamp|\bled\b|\bt5\b|\bt-5\b|cfl|hpsv|\bhps\b|\bmh\b|translucent|sky ?light"),
    ("dg_set", r"diesel generator|\bdg\b|\bd\.g\.|genset"),
    ("fuel_handling", r"pet ?coke (handling|storage)|handling (and|&|/) ?storage|fuel (storage|handling)"),
    (
        "process_equipment",
        r"press|mill|cleaner|chulha|stove|stenter|dyeing|pulper|continuous casting|withering|soaking"
        r"|foam finish|scrap[- ]bundling|rectifier|rotary cooler",
    ),
    ("housekeeping_management", r"total energy management|small group|\b5s\b|housekeeping"),
]


def _match(text: str) -> str | None:
    return next((family for family, pattern in RULES if re.search(pattern, text.lower())), None)


def tag_family(technology: str, title: str, existing: str | None = None, proposed: str | None = None) -> str:
    # The system descriptions mention neighbouring equipment ("exhaust fans near the furnace"), so
    # they are consulted only when the title and technology say nothing.
    return (
        _match(f"{technology.replace('_', ' ')} {title}")
        or _match(f"{existing or ''} {proposed or ''}")
        or "unclassified"
    )
