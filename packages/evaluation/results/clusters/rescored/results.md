## Task 1: which measures?

| method | recall@3 | precision@3 | tail_recall@3 | clusters | recall@3_ci_low | recall@3_ci_high | normalised_recall@3 | normalised_recall@3_ci_low | normalised_recall@3_ci_high | recall@3_vs_popular_sign_flip_p | recall@3_vs_popular | recall@3_vs_popular_ci_low | recall@3_vs_popular_ci_high | recall@3_vs_popular_p | recall@3_vs_popular_holm_p | recall@3_vs_classifier_sign_flip_p | recall@3_vs_classifier | recall@3_vs_classifier_ci_low | recall@3_vs_classifier_ci_high | recall@3_vs_classifier_p |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| most_popular | 0.286 | 0.439 | 0 | 19 | 0.208 | 0.359 | 0.447 | 0.333 | 0.553 | – | – | – | – | – | – | – | – | – | – | – |
| nearest_cluster_copy | 0.391 | 0.544 | 0.266 | 19 | 0.282 | 0.521 | 0.553 | 0.439 | 0.684 | 0.266 | 0.104 | -0.044 | 0.294 | 0.202 | 0.531 | – | – | – | – | – |
| trained_classifier | 0.512 | 0.702 | 0.343 | 19 | 0.413 | 0.620 | 0.746 | 0.649 | 0.842 | 0.002 | 0.225 | 0.108 | 0.362 | 0 | 0.006 | – | – | – | – | – |
| closed_book_llm | 0.400 | 0.561 | 0.273 | 19 | 0.311 | 0.500 | 0.605 | 0.482 | 0.728 | 0.124 | 0.114 | -0.009 | 0.255 | 0.065 | 0.371 | – | – | – | – | – |
| llm_arithmetic | 0.316 | 0.456 | 0.325 | 19 | 0.212 | 0.437 | 0.491 | 0.333 | 0.649 | 0.729 | 0.030 | -0.112 | 0.190 | 0.702 | 0.729 | – | – | – | – | – |
| pipeline | 0.482 | 0.728 | 0.395 | 19 | 0.383 | 0.595 | 0.711 | 0.605 | 0.807 | 0.001 | 0.196 | 0.097 | 0.320 | 0 | 0.005 | 0.414 | -0.030 | -0.099 | 0.034 | 0.385 |
| oracle | 0.691 | – | – | 19 | 0.586 | 0.799 | 1 | 1 | 1 | – | – | – | – | – | – | – | – | – | – | – |

## Task 2: how much? (given the DPR's own inputs)

| method | dprs | coverage | payback_class_agreement | within_10pct | within_25pct | mape | consistent_dprs | within_10pct_consistent | within_25pct_consistent | payback_class_agreement_consistent |
|---|---|---|---|---|---|---|---|---|---|---|
| copy_median_savings | 244 | 0.947 | 0.280 | 0.057 | 0.139 | 2.092 | 141 | 0.057 | 0.163 | 0.298 |
| calculators | 244 | 0.844 | 0.741 | 0.730 | 0.762 | 0.088 | 141 | 0.766 | 0.794 | 0.794 |

## Task 3: end to end

| method | recall@3 | clusters | within_25pct | mape | unsupported_claim_rate |
|---|---|---|---|---|---|
| most_popular | 0.286 | 19 | 0.200 | 1.472 | – |
| nearest_cluster_copy | 0.391 | 19 | 0.138 | 2.101 | – |
| trained_classifier | 0.512 | 19 | 0.150 | 2.069 | – |
| pipeline | 0.482 | 19 | 0 | 1.139 | 0 |

## Notes

- cluster alwar-oil-mills-cluster: ['lighting', 'transmission_drive'] never appear in the training clusters
- cluster bangalore-machine-tools-cluster: ['productivity_cnc'] never appear in the training clusters
- cluster gujarat-dairy-cluster: ['biogas_methane'] never appear in the training clusters
- cluster jodhpur-lime-kiln-cluster: ['fuel_handling'] never appear in the training clusters
- closed_book_llm, llm_arithmetic: Task 1 replayed from saved rankings; Task 3 needs a rerun
- calculators: dpr-ahmedabad-chemical-cluster-ah-96: ValueError: s2_annual_before = 0 has numbers [0.0] that are not unit conversions
- calculators: dpr-ahmedabad-chemical-cluster-ahmedabad-120000: ValueError: s1_annual_after = 0 has numbers [0.0] that are not unit conversions
- calculators: dpr-ahmedabad-chemical-cluster-ahmedabad-60000: ValueError: s1_annual_after = 0 has numbers [0.0] that are not unit conversions
- calculators: dpr-alwar-oil-mills-cluster-energy-cost-reduction-with-power-factor-improvement-alwar-om-cluster: ValueError: no calculator inputs mapped for this DPR
- calculators: dpr-alwar-oil-mills-cluster-energy-cost-reduction-with-translucent-sheet-alwar-om-cluster: ValueError: s1_annual_after = 0 has numbers [0.0] that are not unit conversions
- calculators: dpr-batala-jalandhar-ludhiana-foundry-cluster-pf-improvement-by-installation-of-capacitor-banks-batala-jlndr-ludh-fdry-cluster: ValueError: no calculator inputs mapped for this DPR
- calculators: dpr-batala-jalandhar-ludhiana-foundry-cluster-replacement-of-oil-fired-rotary-furnace-with-induction-furnace-batala-jlndr-ludh-fdry-cluster: ValueError: s1_annual_after = 0 has numbers [0.0] that are not unit conversions
- calculators: dpr-bhubaneshwar-brass-cluster-dpr-on-common-facility-rice-husk-gasification-2500kg: ValueError: s1_annual_after = 0 has numbers [0.0] that are not unit conversions
- calculators: dpr-bhubaneshwar-brass-cluster-dpr-on-common-facility-rice-husk-gasification-5000kg: ValueError: no_calculator: The DPR replaces two baseline fuels (hard coke for melting, charcoal for reheating) with rice husk producer gas and also adds electricity for the blower. fuel_switch models only one baseline fuel, so it cannot represent both furnaces. consumption_change could carry the two old fuels and the electricity, but it supports only three streams, and the rice husk consumption would need a fourth. No listed calculator models all four streams, so no inputs are given.
- calculators: dpr-bhubaneshwar-brass-cluster-dpr-on-rice-husk-gasification-30kg: ValueError: no_calculator: consumption_change matches the DPR's method: a net of before-minus-after consumption times price, per stream. But the DPR's saving involves four streams: hard coke (3600 kg to 0 at 8.5), charcoal (5760 kg to 0 at 22.5), rice husk (0 to 1351+791 kg at 1.5), and electricity (121 to 2627 kWh at 2.3). The calculator accepts only three streams, so the electricity cost cannot be carried in the same calculation. Fuel_switch cannot take two baseline fuels, and the other calculators do not model this switch. The DPR's own working also appears to double count: main_unit_saving adds the coke and charcoal costs back on top of the fuel saving, so its total_monetary_saving of about Rs 3.17 lakh is overstated. The DPR's electricity_cost uses the full 2627 kWh rather than the increase over 121 kWh. A correct net figure from its own inputs would be about Rs 1.51 lakh per year (coke 30,600 + charcoal 129,600 − rice husk 3,213 − electricity 6,042), but that needs a four-stream model, so no listed calculator can reproduce the DPR's saving as stated.
- calculators: dpr-bhubaneshwar-brass-cluster-dpr-on-rice-husk-gasification-60kg: ValueError: no_calculator: The DPR's saving combines two separate furnaces with different baseline fuels (hard coke for melting, charcoal for reheating), one new fuel (rice husk gasifier), added electricity, and a rent saving. fuel_switch takes one baseline fuel, so it cannot cover both furnaces. consumption_change takes three streams, which cannot hold the coke, charcoal, rice husk and electricity together. The rent saving is not an energy saving. No listed calculator models the full DPR saving.
- calculators: dpr-bhubaneshwar-brass-cluster-dpr-on-common-facility-rice-husk-based-mordern-unit-250kg: ValueError: no_calculator: The DPR's energy saving has four fuel and electricity streams: hard coke and charcoal are displaced, rice husk is added, and electricity rises from 720 to 23,924 kWh/yr. consumption_change accepts at most three streams, so the electricity cost change cannot be modelled alongside the three fuel streams. The DPR's net_turnover_increase is not an energy saving and is excluded from the calculation, so the result is not the DPR's annual_savings figure. fuel_switch was also rejected because the DPR gives no calorific values for hard coke, charcoal or rice husk, and it models a single fuel switch rather than two displaced fuels plus a new fuel.
- calculators: dpr-east-and-west-godavari-refractories-cluster-03-biomass-gasifier-system-up-to-200ton-capacity-kiln-godavari-refr-cluster: ValueError: s1_annual_after = 0 has numbers [0.0] that are not unit conversions
- calculators: dpr-east-and-west-godavari-refractories-cluster-05-coal-gasifier-system-100-tons-capacity-kiln-godavari-refr-cluster: ValueError: s2_annual_before = 0.0 has numbers [0.0] that are not unit conversions
- calculators: dpr-east-and-west-godavari-refractories-cluster-06-coal-gasifier-system-200-tons-capacity-kiln-godavari-refractr-cluster: ValueError: s3_annual_before = 0 has numbers [0.0] that are not unit conversions
- calculators: dpr-east-and-west-godavari-refractories-cluster-07-tunnel-kiln-10-tpd: ValueError: s3_annual_before = 0 has numbers [0.0] that are not unit conversions
- calculators: dpr-east-and-west-godavari-refractories-cluster-08-tunnel-kiln-20-tpd-godavari-refr-cluster: ValueError: s2_annual_before = 0 has numbers [0.0] that are not unit conversions
- calculators: dpr-howrah-galvinising-and-wire-drawing-cluster-dpr-on-dc-motor-of-260-kw-with-ac-motor-of-180-kw-with-vfd: ValueError: no_calculator: The DPR's saving (total_power_reduction_kw x 12 h/day x 350 days x Rs 8.17/kWh) is 9.2 kW. That total has two parts: the efficiency gain (6.7 kW) and the reduction in DC-conversion and VFD losses (2.4 kW). motor_input_power models only the efficiency part (80.7 x (1 - 87.8/95.8), about 6.7 kW), so it cannot reproduce the DPR's total. The pump_fan_affinity assignment does not fit a DC-to-AC motor-plus-VFD replacement. No listed calculator models DC conversion or VFD loss reduction, and the 9.2 kW total is a stated result that must not be used as an input.
- calculators: dpr-howrah-galvinising-and-wire-drawing-cluster-dpr-on-lpg-gas-fired-radiation-furnace-for-annealing: ValidationError: 1 validation error for ConsumptionChangeInputs
  Value error, s2: give all of ['s2_carrier', 's2_unit', 's2_annual_before', 's2_annual_after', 's2_price_per_unit'] or none [type=value_error, input_value={'s1_carrier': 'electrici...2_price_per_unit': 41.0}, input_type=dict]
    For further information visit https://errors.pydantic.dev/2.14/v/value_error
- calculators: dpr-jagadhri-brass-and-aluminium-cluster-01-bogies-brass-anneling-funace36kw-jagadhri-cluster: ValueError: s1_annual_after = 0 has numbers [0.0] that are not unit conversions
- calculators: dpr-jagadhri-brass-and-aluminium-cluster-04-induction-furnace-for-brass-500kg-jagadhri-cluster: ValidationError: 1 validation error for ConsumptionChangeInputs
  Value error, s2: give all of ['s2_carrier', 's2_unit', 's2_annual_before', 's2_annual_after', 's2_price_per_unit'] or none [type=value_error, input_value={'s1_carrier': 'coke', 's...s2_price_per_unit': 4.5}, input_type=dict]
    For further information visit https://errors.pydantic.dev/2.14/v/value_error
- calculators: dpr-jagadhri-brass-and-aluminium-cluster-05-modified-pit-furnace-for-brass-600-kg-jagadhri-cluster: ValueError: s1_annual_after uses the DPR's result ['coke_saving_pct']
- calculators: dpr-jagadhri-brass-and-aluminium-cluster-06-induction-furnace-for-brass-750kg-jagadhri-cluster: ValueError: s1_annual_after = 0 has numbers [0.0] that are not unit conversions
- calculators: dpr-jagadhri-brass-and-aluminium-cluster-08-wood-gasifier-aluminium-400kg-jagadhri-cluster: ValueError: s1_annual_after = 0 has numbers [0.0] that are not unit conversions
- calculators: dpr-jagadhri-brass-and-aluminium-cluster-09-wood-gasifier-aluminium-600kg-jagadhri-cluster: ValueError: s1_annual_after = fo_base_consumption*0 has numbers [0.0] that are not unit conversions
- calculators: dpr-jamnagar-brass-cluster-dpr-on-energy-efficient-gas-fired-pit-furnace-200-20kg: ValueError: s1_annual_after = 0*specific_fuel_consumption_existing has numbers [0.0] that are not unit conversions
- calculators: dpr-jamnagar-brass-cluster-dpr-on-energy-efficient-gas-fired-pit-furnace-350-kg: ValueError: s1_annual_after = 0 has numbers [0.0] that are not unit conversions
- calculators: dpr-jamnagar-brass-cluster-dpr-on-energy-efficient-gas-fired-reheating-furnace-750-kg: ValueError: s1_annual_after = 0 has numbers [0.0] that are not unit conversions
- calculators: dpr-jodhpur-lime-kiln-cluster-01-energy-cost-reduction-with-power-factor-correction-jodhpur-cluster: ValueError: no calculator inputs mapped for this DPR
- calculators: dpr-jodhpur-lime-kiln-cluster-03-energy-cost-reduction-by-installling-gasifier-for-kilns-30tpd-jodhpur-cluster: ValueError: s1_annual_after = 0 has numbers [0.0] that are not unit conversions
- calculators: dpr-jorhat-tea-cluster-03-tech-upgradation-with-coal-gasification-for-thermal-captive-generation-jorhat: ValueError: s2_annual_before = 0 has numbers [0.0] that are not unit conversions
- calculators: dpr-morbi-cermaic-cluster-mrv-crm15: ValueError: no calculator inputs mapped for this DPR
- calculators: dpr-morbi-cermaic-cluster-mrv-crm8: ValueError: s1_annual_before uses the DPR's result ['ng_saved_spray_dryer']
- calculators: dpr-orissa-sponge-iron-cluster-waste-heat-recovery-power-plant-4mw-200tpd-orissa: ValueError: s1_annual_after = power_generation_kwh_day * 0 has numbers [0.0] that are not unit conversions
- calculators: dpr-pali-textile-cluster-pal-txt10: ValueError: heat_recovered_kcal_per_hr uses the DPR's result ['energy_saving_pct_point']
- calculators: dpr-pali-textile-cluster-pal-txt5: ValueError: operating_hours_per_year = shifts_per_day*8*working_days has numbers [8.0] that are not unit conversions
- calculators: dpr-solapur-textile-cluster-dpr-1000lpd: ValueError: s1_annual_after = 0 has numbers [0.0] that are not unit conversions
- calculators: dpr-surat-textile-cluster-surat-800kw: ValueError: s1_annual_after = 0 has numbers [0.0] that are not unit conversions
- task 2: 27 DPRs excluded as incomplete
- task 2: 6 DPRs excluded as out_of_scope
