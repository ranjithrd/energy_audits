# Calculator library

## First implemented family: boiler combustion

Call `calculators.run("boiler_combustion", inputs)` using:

- `fuel_type`: non-empty fuel name; no fuel-specific properties are inferred.
- `annual_fuel_consumption`: finite non-negative kg/year or litres/year.
- `fuel_cost_per_unit`: finite non-negative currency per matching kg or litre.
- `baseline_efficiency_pct`, `target_efficiency_pct`: finite percentages greater than zero and at most 100.

Numbers must be numeric, not strings or booleans; unknown fields are rejected.
Both efficiencies must use the same heating-value basis and annual useful heat must remain constant.

The formula already specified in `sample_data/dprs/sample_dprs.jsonl` is:

```text
annual_fuel_savings = annual_fuel_consumption * (1 - baseline_efficiency_pct / target_efficiency_pct)
annual_cost_savings = annual_fuel_savings * fuel_cost_per_unit
```

The implementation uses the equivalent efficiency-difference form to reduce cancellation.
Equal efficiencies return zero savings; lower target efficiency returns negative savings.
Results preserve calculation precision and include assumptions, working, and units in `CalcResult.trace`.
The model does not estimate efficiency from flue-gas O2 or independently model blowdown/heat recovery.

Synthetic test example: 10,000 fuel units/year at 60% baseline efficiency delivers 6,000 useful
heat-equivalent units. At 80%, it needs 7,500 fuel units, saving 2,500 units/year.
At 5 currency/unit, annual cost savings are 12,500. These are development values, not DPR evidence.

`get_input_schema("boiler_combustion")` provides the public argument schema generated from
`BoilerInputs`. Shared contracts have not been changed.

## Verification status

The Pali fixture omits target efficiency, fuel type, and fuel price. Its exact reproduction test
remains pending verified source inputs; no values have been invented to match its answer.
The canned sample audit report also contains inconsistent boiler arithmetic and is unchanged.
Boiler, motor, pump/fan, finance, CO2, and a parameterized compressed-air estimator are implemented.
All eight registered families have implementations, with the scope and limitations documented below.
Insulation supports bare plane/cylindrical substrates as described below.
Compressed air does not independently infer savings
fractions from compressor curves, leak rates, or pressure changes.
The Ludhiana motor and Jodhpur pump DPR fixtures also omit operating hours and tariff inputs
(and motor load factor), so they are not yet reproducible from the supplied records alone.

## Efficient motor

Call `run("efficient_motor", inputs)` with `rated_kw` (mechanical shaft rating),
`load_factor_pct` (0-100), `baseline_efficiency_pct` and `target_efficiency_pct` (both >0 and <=100),
`operating_hours_per_year`, and `energy_rate_per_kwh`.

At unchanged mechanical load, the formula in the sample motor record becomes:

```text
shaft_kw = rated_kw * load_factor_pct / 100
saved_kw = shaft_kw * (100 / baseline_efficiency_pct - 100 / target_efficiency_pct)
annual_energy_savings_kwh = saved_kw * operating_hours_per_year
annual_cost_savings = annual_energy_savings_kwh * energy_rate_per_kwh
```

Use motor efficiencies at the specified load, not unrelated full-load catalogue efficiencies.
A 40 kW shaft rating at 50% load requires 25 kW electrical input at 80% efficiency and 20 kW at
100% efficiency. Over 2,000 hours, it saves 10,000 kWh. At 4 currency/kWh, that is 40,000 currency/year.
The idealized 100% efficiency is a synthetic arithmetic boundary, not an equipment recommendation.

## Pump/fan affinity estimate

Call `run("pump_fan_affinity", inputs)` with `motor_kw` (actual electrical input at current flow),
`current_flow_pct` (>0 and <=100), `required_flow_pct` (0-100), `operating_hours_per_year`, and
`energy_rate_per_kwh`. Both flow percentages must use the same reference flow.

The formula in the sample pump record is:

```text
flow_ratio = required_flow_pct / current_flow_pct
annual_energy_savings_kwh = motor_kw * (1 - flow_ratio^3) * operating_hours_per_year
annual_cost_savings = annual_energy_savings_kwh * energy_rate_per_kwh
```

The implementation factors the cube difference to retain precision near equal flows.
This is an ideal speed-change estimate for similar operating points with negligible static head and
unchanged efficiencies. It does not independently model impeller trimming or throttled systems;
mechanical capacity and minimum-speed limits need separate assessment.
Zero required flow represents complete shutdown, not a pump operating at shutoff head.
A 16 kW baseline at half flow/speed requires an ideal 2 kW, saving 28,000 kWh over 2,000 hours.

## Equipment validation and schemas

Motor and pump/fan power, annual hours, and energy rates must be finite and non-negative.
Annual hours cannot exceed 8,784 (a leap year). Percentages are converted to fractions explicitly.
Zero load/power/hours gives zero energy savings; zero tariff leaves energy savings unchanged and
cost savings zero. Lower motor efficiency or increased pump flow produces negative savings.
Invalid types (including booleans/numeric strings), unknown fields, and non-finite calculated results
are rejected. Numeric constraints are reused internally in `calculators.validation`.

`get_input_schema("efficient_motor")` and `get_input_schema("pump_fan_affinity")` provide public input
schemas. Agent-side tool registration remains the agent owner's responsibility.
All worked examples above and in the new tests are synthetic, not verified DPR evidence.

From the repository root, run:

```powershell
uv run python cli.py test --package calculators
uv run python cli.py check
```

## Additional numerical verification

`test_numerical_review.py` runs 1,000 deterministic scenarios per implemented family against
independent 60-digit Decimal energy balances, alongside invalid-input, unit-rescaling, and extreme-value tests.
These are synthetic mathematical checks, not field measurements or verified DPR examples.

To inspect coverage for just the implemented modules in PowerShell:

```powershell
$env:PYTEST_ADDOPTS = '--cov=calculators.calcs.boiler --cov=calculators.calcs.motor --cov=calculators.calcs.pump_fan --cov=calculators.validation --cov-branch --cov-report=term-missing'
uv run python cli.py test --package calculators
Remove-Item Env:PYTEST_ADDOPTS
```

The review recorded 119 calculator tests passing (2 existing DPR tests skipped), and 100% statement/branch
coverage of the four named modules. Full repository checks recorded 130 passing tests and 4 existing skips.
Coverage does not establish physical applicability or final DPR acceptance.

## Finance metrics

Call `run("finance_metrics", inputs)` with:

- `investment`: finite non-negative upfront cost in currency, paid at time zero.
- `annual_savings`: finite net currency/year, constant at each year-end; negative values represent net costs.
- `project_life_years`: strictly positive integer, not a float or boolean.
- `discount_rate_pct`: finite annual percentage greater than -100; negative rates are supported.
- `annual_debt_service`: optional non-negative currency/year; omitted or null means unavailable.

All currencies and annual periods must match. Numeric strings, booleans, and unknown fields are rejected.
No taxes, inflation, escalation, salvage value, or separate financing cash flows are inferred.

```text
payback_years = investment / annual_savings
npv = -investment + sum(annual_savings / (1 + discount_rate_pct/100)^t, t=1..project_life_years)
irr = annual fractional rate that makes npv zero (0.10 means 10%)
dscr = annual_savings / annual_debt_service
```

NPV/IRR use the periodic cash-flow definitions in the official
[NPV](https://numpy.org/numpy-financial/latest/_api_stubs/numpy_financial.npv.html) and
[IRR](https://numpy.org/numpy-financial/latest/_api_stubs/numpy_financial.irr.html) documentation.
No numpy-financial runtime dependency is required. IRR is solved by bisection in logarithmic growth space;
stable annuity evaluation avoids materializing a year-by-year cash-flow array.

DSCR here is a simplified savings-based coverage proxy, not a full lender cash-flow assessment:
the caller must supply net cash available as annual savings if that interpretation is needed.
Simple payback is undiscounted and can exceed project life; this does not indicate lifetime recovery.

Unavailable outputs are omitted from the numeric dictionary and explained in `trace`:

- Payback requires positive savings (zero investment with positive savings gives zero payback).
- IRR requires positive investment and positive flat inflows, with a root representable as a finite rate > -1.
- DSCR requires positive debt service. Missing/zero debt service does not produce zero or infinite DSCR.
- NPV is still available for zero/negative savings. No null, NaN, or infinity is inserted as a metric.
- Inputs causing an unrepresentable NPV, payback, or DSCR raise `ValueError`.

These omission semantics fit the current dictionary contract but need agent-owner review before handoff;
callers must not assume every advertised output key is present. Shared models have not changed.
`FinanceInputs.model_json_schema()` exposes the internal input schema.

Synthetic reference: investment 1,000, savings 600/year for two years, discount 10%, debt service 300/year
gives payback 1.6667 years, NPV 41.3223 currency, IRR about 13.0662%, and DSCR 2.
Finance tests include independently discounted Decimal sums and 500 deterministic IRR residual checks.
Verified DPR finance examples remain outstanding.

## CO2 savings

Call `run("co2_savings", inputs)` with `energy_source` and signed `annual_quantity_saved`.
The result is `co2_savings_tonnes_per_year`; negative quantities report increased emissions.

```text
tonnes_CO2_per_year = annual_quantity_saved * emission_factor_kg_co2_per_unit / 1000
```

The electricity default is explicitly pinned to CEA v21.0 (November 2025), Table S,
FY 2024-25 Indian grid weighted average: 0.710 tCO2/MWh = 0.710 kg CO2/kWh.
It includes renewables/captive injection and cross-border adjustment. It is an average-factor estimate,
not a marginal-displacement factor, current-year claim, or automatic choice of factor for every audit.
Reference: [CEA user guide, printed page 1, PDF page 7](https://cea.nic.in/wp-content/uploads/baseline/2025/12/User_Guide_V_21.0.pdf).
Review the appropriate year/method before final reporting. Newer editions do not silently change results.

For every fuel or custom grid factor, supply all three additional inputs:

- `quantity_unit`: `kWh` for grid, `kg` for coal/biomass, `kg` or `litre` for diesel/furnace oil.
- `emission_factor_kg_co2_per_unit`: finite non-negative kg CO2 per exactly that unit.
- `factor_source`: non-empty citation including version/year, fuel subtype, and conversion basis as relevant.

These are calculator-specific input-spec additions; shared Pydantic contracts are unchanged.
They require coordination with the agent owner before handoff. The internal model rejects incomplete
fuel/custom-factor calls even though the three fields are conditionally optional in `CalcSpec`.
`get_input_schema("co2_savings")` exposes types, source/unit restrictions and conditional factor requirements.
Runtime validation remains authoritative for numerical results and applicability.

No universal coal/biomass factor, oil density, or heating value is assumed. To derive a per-kg/litre factor
from a per-energy reference, use verified fuel properties and record that derivation in `factor_source`.
The [IPCC 2006 stationary-combustion methodology, Equation 2.1](https://www.ipcc-nggip.iges.or.jp/public/2006gl/pdf/2_Volume2/V2_2_Ch2_Stationary_Combustion.pdf)
uses fuel energy and a corresponding emission factor; mass/volume data need appropriate conversion.
This implementation accepts the resulting unit-specific factor; it does not derive fuel properties.

The trace and resolved inputs preserve the actual factor, citation, and unit. Custom citations are
caller-supplied provenance, not automatically verified. Zero factors are accepted only when explicitly
supplied with the unit and citation; no default biomass-neutrality assumption is made.
Biomass results describe direct biogenic combustion CO2 separately, not fossil CO2 avoidance or neutrality.
Outputs exclude CH4, N2O, lifecycle emissions, and CO2-equivalent accounting.

Synthetic checks cover all supported sources/units, 1,000 Decimal conversions, invalid inputs, negative/zero
savings, overflow and subnormal-number behavior. Example: 10,000 kWh at the pinned grid factor gives
7.10 tonnes CO2/year. Fuel tests use labelled synthetic factors, not verified DPR evidence.

The extended CO2 review also checks 5,000 deterministic wide-exponent conversions against 100-digit Decimal
references, all 40 source/conditional-input combinations, and a motor-to-CO2 composition example.
Conversion uses binary mantissa/exponent scaling to avoid premature overflow or lost precision from
dividing subnormal factors. Results underflowing below the float range round to zero; results exceeding
the finite range raise `ValueError`. Tested finite cases agree within two representable float steps.

## Compressed-air estimate

Call `run("compressed_air_vfd", inputs)` using the existing fields plus two new required inputs:

- `compressor_kw`: full-load electrical input, not mechanical shaft rating.
- `load_factor_pct`: representative average electrical input as a percentage of that full-load power.
  This is not air-flow demand or loaded-time percentage unless the electrical equivalence is established.
- `operating_hours_per_year`: representative annual hours, 0-8,784.
- `energy_rate_per_kwh`: matching non-negative electricity tariff.
- `vfd_savings_fraction`: an explicit finite fraction from 0 to 1 of baseline annual electrical energy.
- `savings_basis`: source page or before/after evidence supporting that combined fraction.

```text
baseline_kwh = compressor_kw * (load_factor_pct / 100) * operating_hours_per_year
annual_energy_savings_kwh = baseline_kwh * vfd_savings_fraction
annual_cost_savings = annual_energy_savings_kwh * energy_rate_per_kwh
```

This implements the structure in the sample Alwar record, correcting percentage-to-fraction notation.
The supplied fraction must already include all claimed VFD, leak, and pressure effects without overlap.
Optional `leak_pct` (0-100) and `pressure_reduction_bar` (non-negative) are recorded as context only;
they never produce additional automatic savings. Do not present this estimator as a compressor-control
simulation or a standalone leak/pressure engineering model.

Example: 50 kW full-load power at 80% average electrical loading is 40 kW. An evidenced target of 30 kW
corresponds to a 0.25 fraction. At 2,000 hours, savings are 20,000 kWh; at 5 currency/kWh, 100,000/year.
This is a synthetic reference example, not the Alwar answer key.

The [Natural Resources Canada compressed-air guide](https://natural-resources.canada.ca/energy-efficiency/energy-star/energy-efficiency-reference-guide-compressed-air)
explains that control characteristics and load profiles affect power savings; reduced air demand should
not be assumed to yield the same percentage of electricity savings.
No universal VFD saving or pressure coefficient is hardcoded. Evidence text is caller-supplied provenance,
not automatically verified. Calls without a fraction and basis are rejected rather than guessed.

`CompressedAirInputs.model_json_schema()` supplies the internal schema. The added calculator-specific
input fields require agent-owner coordination before handoff; shared Pydantic contracts are unchanged.
Zero power/load/hours/fraction yields zero energy savings. Invalid ranges/types and non-finite calculated
baseline energy or savings are rejected. The fraction model does not represent negative-savings proposals.
Full independent leak/pressure modeling remains a scope/model decision, not a claimed completed feature.

## Insulation and heat loss

Call `run("insulation_heat_loss", inputs)` with:

- `geometry`: `plane` or `cylinder`, explicitly chosen.
- `surface_area_m2`: bare substrate area; cylinder area excludes ends.
- `surface_temp_c`, `ambient_temp_c`: maintained substrate and ambient temperatures, at least -273.15 C;
  substrate must be at least as hot as ambient.
- `insulation_thickness_mm`: newly added insulation thickness; zero is permitted.
- `insulation_conductivity_w_mk`: positive conductivity at the applicable temperature.
- `surface_heat_transfer_coefficient_w_m2k`: positive, constant external coefficient used before/after.
- `heat_supply_efficiency_pct`: positive efficiency, at most 100%, on a consistent fuel-energy basis.
- `fuel_cost_per_unit_energy`: currency per kWh of fuel INPUT, not per kg or useful-heat kWh.
- `operating_hours_per_year`: annual hours from 0 to 8,784.
- `pipe_outer_diameter_m`: positive bare diameter, required only for `cylinder` and rejected for `plane`.

New calculator-specific fields and the clarified cost unit require agent-owner review before handoff;
shared contract models are unchanged. The old placeholder unit `currency_per_kWh_or_kg` is not sufficient
for a calculation. Convert a mass-based fuel price using a verified calorific value before calling.

With thickness `t` in metres, conductivity `k`, coefficient `h`, and radius `r`:

```text
R_before = 1/h
R_after_plane = t/k + 1/h
R_after_cylinder = r * ln((r+t)/r)/k + r/(h*(r+t))
baseline_W = bare_area * (surface_temp_c - ambient_temp_c) / R_before
insulated_W = bare_area * (surface_temp_c - ambient_temp_c) / R_after
annual_heat_loss_savings = (baseline_W - insulated_W) * hours / 1000
annual_cost_savings = annual_heat_loss_savings / (efficiency_pct/100) * fuel_input_price_per_kWh
```

Resistance is normalized to bare area in m2 K/W. Output `annual_heat_loss_savings` is kWh of useful
heat/year. Fuel-input savings are calculated and recorded in the trace before computing cost.
Savings are evaluated using the resistance change to avoid subtracting nearly equal heat rates.

The model assumes steady 1D heat transfer, a bare substrate whose temperature remains fixed,
uniform material properties, perfect contact, and constant supplied external coefficient.
There is no separate radiation calculation; no coefficient, conductivity, or efficiency is guessed.
Existing-insulation replacement, spherical vessels, ends, supports, thermal bridges, and cooling are excluded.
Cylindrical surface area grows after insulation: the model includes that change and preserves negative
savings when added insulation increases heat loss. Zero area/thickness/hours or zero temperature difference
returns zero heat savings. Zero fuel price leaves heat savings unchanged and gives zero cost savings.

References: MIT [combined conduction/convection](https://web.mit.edu/16.unified/www/SPRING/propulsion/notes/node123.html)
and [cylindrical conduction](https://web.mit.edu/course/16/16.unified/www/FALL/thermodynamics/notes/node119.html).

Synthetic plane example: 10 m2 at 120 C in 20 C ambient, h=10, 50 mm insulation at k=0.05,
and 2,000 hours gives about 18,181.82 kWh useful heat saved/year. At 80% supply efficiency and
2 currency/kWh fuel input, cost savings are about 45,454.55/year. These are not verified DPR values.
`get_input_schema("insulation_heat_loss")` includes the conditional diameter requirements; cross-value
temperature checks remain at runtime. The Faridabad fixture lacks conductivity, coefficient, hours and cost/efficiency
inputs, so verified reproduction is still outstanding.

## Bill-based checks

Use `run("bill_based_checks", {"check_type": ..., "billing_data": {...}})`.
Every check requires a non-empty `billing_basis` in `billing_data`, citing the tariff/version/year,
cost evidence and annual quantity or billing assumptions as applicable. This text is recorded, not verified.
All monetary inputs must use the same currency. Energy quantities are explicitly annual; months of sample
bills are not automatically extrapolated. These are scenario estimates, not a utility tariff engine.

| check_type | Additional required billing_data fields | Calculation |
| --- | --- | --- |
| `power_factor` | `annual_eligible_charge`, `baseline_adjustment_pct`, `proposed_adjustment_pct` | Eligible annual charge times the difference in adjustment percentages / 100 |
| `contract_demand` | `current_contract_demand_kva`, `proposed_contract_demand_kva`, `minimum_required_demand_kva`, `demand_rate_per_kva_per_month`, `billing_months_per_year` | Contract-kVA difference times monthly rate times explicitly supplied billed months/year |
| `time_of_day` | `annual_shiftable_kwh`, `source_rate_per_kwh`, `destination_rate_per_kwh` | Shifted annual kWh times the rate difference |
| `dg_vs_grid` | `annual_kwh_to_replace`, `diesel_litres_per_kwh`, `diesel_price_per_litre`, `dg_variable_om_per_kwh`, `grid_rate_per_kwh` | Annual replaced kWh times (litres/kWh times fuel price plus variable O&M/kWh minus grid rate) |

Outputs are numeric `annual_baseline_cost`, `annual_proposed_cost` and `annual_savings_or_penalty`.
Positive savings means lower modeled charges; negative means added cost. Baseline/proposed costs cover
only the modeled charges, not necessarily the entire bill. Text recommendations are in `trace` because
the shared `CalcResult.outputs` permits only floats. This resolves the old unusable text-output placeholder
without changing the shared model; updated output metadata and nested inputs need agent-owner review.

Important boundaries:

- Power factor: eligible charge is before PF adjustments; positive adjustment means penalty, negative means
  incentive (minimum -100%). Applicable percentages are explicit inputs, not inferred from measured PF.
  Base charge is held constant; no kWh savings, capacitor sizing, investment, or tariff-rule selection is modeled.
- Contract demand: flat charge on contract kVA only; proposed demand must meet the caller's supplied
  minimum. Billed months are an explicit integer 1-12 for the annual scenario. No measured-demand floor,
  ratchet, excess penalty, change fee, or utility approval is inferred. Peak/headroom requirements need evidence.
- Time-of-day: compares only the shifted energy at two rates with unchanged total kWh. Feasibility,
  storage losses/costs and demand-charge effects are excluded.
- DG/grid: compares avoidable variable generation cost at the same delivered kWh. Fuel intensity must be
  positive; no full-load assumption is supplied. Grid availability, avoidable costs, and load suitability need
  confirmation. Ownership, standby/idling, additional grid-demand costs and reliability value are excluded.

General billing context: [DOE utility rate options](https://www.energy.gov/cmei/femp/evaluating-your-utility-rate-options)
and [Oklahoma State utility-billing guide](https://extension.okstate.edu/fact-sheets/understanding-electric-utility-billing).
These references explain billing concepts, not the actual BESCOM or facility tariff; applicable rates must
be supplied from verified local evidence.

Synthetic reference scenarios:

- PF: eligible annual charge 100,000, baseline +5%, proposed -2% gives 7,000 annual savings.
- Demand: 400 to 300 kVA at 200 currency/kVA/month for 12 billed months gives 240,000 annual savings,
  provided the supplied minimum is no greater than 300 kVA.
- Time-of-day: 10,000 kWh shifted from 10 to 6 currency/kWh gives 40,000 annual savings.
- DG/grid: 10,000 kWh, 0.3 litres/kWh at 100 currency/litre plus 2 variable O&M/kWh, replaced by grid
  energy at 8 currency/kWh gives 240,000 annual variable-cost savings.

The four `calculators.billing` input models reject invalid types, missing/extra fields and invalid ranges.
`get_input_schema("bill_based_checks")` includes all four complete nested requests using a discriminator.
The same typed requests validate runtime dispatch. Tests use synthetic tariffs, with 2,000
independent Decimal charge comparisons, not verified facility bills or DPR acceptance records.

## Cross-library acceptance suite

`tests/test_library_acceptance.py` exercises all eight families through public `list_specs()` and `run()`
calls, including each of the four bill types. It checks independent synthetic reference outputs, declared
output names, finite numbers, repeatability, input isolation, normalized-input replay, JSON serialization,
and nesting in the existing AuditReport contract. It also checks equipment-to-finance/CO2 composition,
including 250 deterministic composed motor workflows. These checks stay on the calculator side and do
not implement or invoke the unfinished agent.

Run the full repository check through `uv run python cli.py check`.
Synthetic acceptance does not substitute for source-verified DPR reproduction or model applicability review.

## Public input-schema discovery

```python
from calculators import get_input_schema, list_specs, run

catalog = [
    {"name": spec.name, "description": spec.description, "input_schema": get_input_schema(spec.name)}
    for spec in list_specs()
]
```

`get_input_schema(name)` returns a fresh JSON-serializable Draft 2020-12 schema for each registered
family. Unknown names raise `KeyError`. `run()` and `list_specs()` signatures are unchanged.
Schemas derive from the same typed models used for calculations; whitespace-only provenance/fuel labels
are rejected using a shared nonblank-string constraint.

Bill checks use discriminated nested request schemas for `check_type` and `billing_data`.
CO2 schemas include source/unit and complete-factor requirements. Insulation schemas include the
conditional pipe diameter. They are generic JSON Schemas, not a provider-specific strict tool format:
the agent owner must adapt any provider-specific tool envelope or supported-keyword subset.

Always call `run()` after schema validation. Standard JSON Schema cannot compare arbitrary input values
such as minimum/proposed demand or surface/ambient temperatures, detect calculated overflow, verify
citations, or confirm physical applicability. Python strict integer validation also rejects `2.0` for project
life/months even though JSON Schema treats mathematically integral JSON numbers as integers.
Field descriptions and `list_specs()` retain unit/assumption context; passing a schema is not engineering verification.

Generation uses Pydantic's [JSON Schema support](https://docs.pydantic.dev/latest/concepts/json_schema/).
Tests independently validate schemas and examples with `jsonschema`, test fresh results and required/extra
fields, check all four bill types, and compare CO2 conditional rules with runtime validation.
Pydantic is now an explicit calculator dependency; jsonschema is a root development/test dependency.
The lockfile records those existing packages directly; no package versions were upgraded.
