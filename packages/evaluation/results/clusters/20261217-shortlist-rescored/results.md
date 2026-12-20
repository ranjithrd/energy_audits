## Task 1: which measures?

| method | recall@3 | precision@3 | tail_recall@3 | clusters | recall@3_ci_low | recall@3_ci_high | normalised_recall@3 | normalised_recall@3_ci_low | normalised_recall@3_ci_high | r_precision | r_precision_ci_low | r_precision_ci_high | recall@3_vs_popular_sign_flip_p | recall@3_vs_popular | recall@3_vs_popular_ci_low | recall@3_vs_popular_ci_high | recall@3_vs_popular_p | recall@3_vs_popular_holm_p | recall@3_vs_classifier_sign_flip_p | recall@3_vs_classifier | recall@3_vs_classifier_ci_low | recall@3_vs_classifier_ci_high | recall@3_vs_classifier_p | r_precision_vs_classifier_sign_flip_p | r_precision_vs_classifier | r_precision_vs_classifier_ci_low | r_precision_vs_classifier_ci_high | r_precision_vs_classifier_p |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| most_popular | 0.286 | 0.439 | 0 | 19 | 0.208 | 0.359 | 0.447 | 0.333 | 0.553 | 0.394 | 0.300 | 0.483 | – | – | – | – | – | – | – | – | – | – | – | – | – | – | – | – |
| nearest_cluster_copy | 0.391 | 0.544 | 0.266 | 19 | 0.282 | 0.521 | 0.553 | 0.439 | 0.684 | 0.338 | 0.245 | 0.450 | 0.266 | 0.104 | -0.044 | 0.294 | 0.202 | 0.531 | – | – | – | – | – | – | – | – | – | – |
| trained_classifier | 0.512 | 0.702 | 0.343 | 19 | 0.413 | 0.620 | 0.746 | 0.649 | 0.842 | 0.667 | 0.598 | 0.744 | 0.002 | 0.225 | 0.108 | 0.362 | 0 | 0.008 | – | – | – | – | – | – | – | – | – | – |
| closed_book_llm | 0.400 | 0.561 | 0.273 | 19 | 0.311 | 0.500 | 0.605 | 0.482 | 0.728 | 0.550 | 0.438 | 0.658 | 0.124 | 0.114 | -0.009 | 0.255 | 0.065 | 0.371 | – | – | – | – | – | – | – | – | – | – |
| llm_arithmetic | 0.316 | 0.456 | 0.325 | 19 | 0.212 | 0.437 | 0.491 | 0.333 | 0.649 | 0.403 | 0.298 | 0.511 | 0.729 | 0.030 | -0.112 | 0.190 | 0.702 | 0.729 | – | – | – | – | – | – | – | – | – | – |
| pipeline | 0.546 | 0.754 | 0.417 | 19 | 0.441 | 0.666 | 0.807 | 0.702 | 0.895 | 0.583 | 0.469 | 0.700 | 0.000 | 0.260 | 0.158 | 0.376 | 0 | 0.001 | 0.478 | 0.034 | -0.059 | 0.121 | 0.483 | 0.288 | -0.084 | -0.235 | 0.052 | 0.219 |
| agent_shortlist | 0.507 | 0.702 | 0.350 | 19 | 0.404 | 0.621 | 0.754 | 0.632 | 0.860 | 0.649 | 0.547 | 0.750 | 0.002 | 0.221 | 0.102 | 0.353 | 0.001 | 0.008 | 0.940 | -0.004 | -0.104 | 0.095 | 0.914 | 0.786 | -0.018 | -0.142 | 0.111 | 0.762 |
| oracle | 0.691 | – | – | 19 | 0.586 | 0.799 | 1 | 1 | 1 | 1 | 1 | 1 | – | – | – | – | – | – | – | – | – | – | – | – | – | – | – | – |

## Task 2: how much? (given the DPR's own inputs)

| method | dprs | coverage | payback_class_agreement | within_10pct | within_25pct | mape | consistent_dprs | within_10pct_consistent | within_25pct_consistent | payback_class_agreement_consistent |
|---|---|---|---|---|---|---|---|---|---|---|
| copy_median_savings | 238 | 0.950 | 0.286 | 0.059 | 0.139 | 2.097 | 141 | 0.057 | 0.163 | 0.298 |
| calculators | 238 | 0.954 | 0.828 | 0.824 | 0.857 | 0.087 | 141 | 0.851 | 0.879 | 0.872 |

## Task 3: end to end

| method | recall@3 | clusters | within_25pct | mape | unsupported_claim_rate |
|---|---|---|---|---|---|
| most_popular | 0.286 | 19 | 0.200 | 1.472 | – |
| nearest_cluster_copy | 0.391 | 19 | 0.138 | 2.101 | – |
| trained_classifier | 0.512 | 19 | 0.150 | 2.069 | – |
| pipeline | 0.546 | 19 | 0.093 | 1.039 | 0 |

## Notes

- cluster alwar-oil-mills-cluster: ['lighting', 'transmission_drive'] never appear in the training clusters
- cluster bangalore-machine-tools-cluster: ['productivity_cnc'] never appear in the training clusters
- cluster gujarat-dairy-cluster: ['biogas_methane'] never appear in the training clusters
- cluster jodhpur-lime-kiln-cluster: ['fuel_handling'] never appear in the training clusters
- closed_book_llm, llm_arithmetic: Task 1 replayed from saved rankings; Task 3 needs a rerun
- calculators: dpr-ahmedabad-chemical-cluster-ahmedabad-120000: ValidationError: 1 validation error for ConsumptionChangeInputs
  Value error, s2: give all of ['s2_carrier', 's2_unit', 's2_annual_before', 's2_annual_after', 's2_price_per_unit'] or none [type=value_error, input_value={'s1_carrier': 'wood', 's...s3_price_per_unit': 5.0}, input_type=dict]
    For further information visit https://errors.pydantic.dev/2.14/v/value_error
- calculators: dpr-batala-jalandhar-ludhiana-foundry-cluster-pf-improvement-by-installation-of-capacitor-banks-batala-jlndr-ludh-fdry-cluster: ValueError: unknown savings calculator 'bill_based_checks'
- calculators: dpr-batala-jalandhar-ludhiana-foundry-cluster-replacement-of-oil-fired-rotary-furnace-with-induction-furnace-batala-jlndr-ludh-fdry-cluster: ValidationError: 1 validation error for ConsumptionChangeInputs
  Value error, s2: give all of ['s2_carrier', 's2_unit', 's2_annual_before', 's2_annual_after', 's2_price_per_unit'] or none [type=value_error, input_value={'s1_carrier': 'furnace o...s2_price_per_unit': 5.0}, input_type=dict]
    For further information visit https://errors.pydantic.dev/2.14/v/value_error
- calculators: dpr-bhubaneshwar-brass-cluster-dpr-on-common-facility-rice-husk-gasification-2500kg: ValueError: no_calculator: fuel_switch takes one baseline fuel, but the DPR replaces two: hard coke in the melting furnace and charcoal in the reheating furnace. Both would need separate runs, and the output is a single result, so the combined saving cannot be produced in one call. consumption_change could hold three streams (hard coke to 0, charcoal to 0, rice husk added), but the 9,590 kWh/yr electricity the gasifier adds would need a fourth stream, so that calculator also cannot represent the DPR's full saving. The DPR's melting-furnace method matches fuel_switch exactly, and the reheating method would too if run separately. Also flag: DPR working uses a hard-coded 19968 kg/yr for rice_husk_reheating, which does not match its own formula (charcoal 47952 kg x 6500 kcal / (0.75 x 2500 kcal) x 0.99/25 = about 6,583 kg/yr, not 11,240 kg/yr from the melting calc). Verify that figure before using any reheating saving.
- calculators: dpr-bhubaneshwar-brass-cluster-dpr-on-rice-husk-gasification-30kg: ValueError: no_calculator: The measure replaces two baseline fuels (hard coke for melting, charcoal for reheating) with rice husk and adds grid electricity, which needs four streams. fuel_switch accepts only one baseline fuel, and consumption_change accepts only three streams, so no listed calculator can carry all four. Splitting the measure would drop either the electricity cost or one fuel stream. The DPR's total_monetary_saving also adds the baseline fuel cost a second time (main_unit_saving = fuel_saving + baseline_cost), so its stated annual saving is overstated and should not be reproduced as-is. The DPR should be corrected to net baseline fuel cost minus rice husk cost minus electricity cost before any saving is quoted.
- calculators: dpr-bhubaneshwar-brass-cluster-dpr-on-rice-husk-gasification-60kg: ValueError: no_calculator: The DPR saving combines three pieces that no single listed calculator models together: (1) two separate baseline fuels, hard coke for melting (7200 kg/yr at Rs 8.5) and charcoal for reheating (8640 kg/yr at Rs 22.5). fuel_switch takes only one baseline fuel. (2) Replacement by rice husk gasifier fuel, which the DPR sizes with an efficiency ratio (existing/proposed furnace efficiency) and a 75% gasifier efficiency. (3) An added electricity cost of 8060 kWh/yr at Rs 2.3/kWh, which is the DPR's 'added running cost'. consumption_change can model two fuel streams plus one added electricity stream, but only three streams in total, so it cannot carry coke, charcoal, rice husk and electricity together. fuel_switch could carry only one of the two furnaces. The DPR also adds a rental-share saving (50% of 2x the fuel cost), which is a rental income item and not an energy saving, so it lies outside any energy calculator. Recomputing the DPR's annual saving therefore needs a calculator that handles two baseline fuels, one new fuel and an added electricity stream, and none of the listed calculators does. The fuel_switch name above is only the nearest match, and no inputs are given because a partial fuel_switch run would misstate the saving.
- calculators: dpr-bhubaneshwar-brass-cluster-dpr-on-common-facility-rice-husk-based-mordern-unit-250kg: ValueError: no_calculator: The DPR's energy saving is mass-times-price: displaced hard coke (29,952 kg at Rs 8.5) and charcoal (47,952 kg at Rs 22.5) minus rice husk bought (17,826 kg at Rs 1.5), less the added electricity (23,924 kWh at Rs 2.3). consumption_change uses that same method, but it allows only three streams. This case needs four: coke, charcoal, rice husk and electricity, and the two displaced fuels cannot be merged because they have different prices. The DPR's net_turnover_increase (Rs 1.5 lakh) is not an energy saving and must be excluded from any recomputation. The DPR also subtracts total electricity (23,924 kWh) rather than the increment over the existing 720 kWh, so its figure would need checking. fuel_switch was rejected because it prices saving by heat delivered (calorific value times efficiency), while the DPR prices saving by mass, so its method does not match.
- calculators: dpr-howrah-galvinising-and-wire-drawing-cluster-dpr-on-lpg-gas-fired-radiation-furnace-for-annealing: ValidationError: 1 validation error for ConsumptionChangeInputs
  Value error, s2: give all of ['s2_carrier', 's2_unit', 's2_annual_before', 's2_annual_after', 's2_price_per_unit'] or none [type=value_error, input_value={'s1_carrier': 'electrici...2_price_per_unit': 41.0}, input_type=dict]
    For further information visit https://errors.pydantic.dev/2.14/v/value_error
- calculators: dpr-jagadhri-brass-and-aluminium-cluster-04-induction-furnace-for-brass-500kg-jagadhri-cluster: ValidationError: 1 validation error for ConsumptionChangeInputs
  Value error, s2: give all of ['s2_carrier', 's2_unit', 's2_annual_before', 's2_annual_after', 's2_price_per_unit'] or none [type=value_error, input_value={'s1_carrier': 'coke', 's...s2_price_per_unit': 4.5}, input_type=dict]
    For further information visit https://errors.pydantic.dev/2.14/v/value_error
- calculators: dpr-morbi-cermaic-cluster-mrv-crm8: ValueError: s2_annual_after uses the DPR's result ['ng_saved_spray_dryer']
- calculators: dpr-pali-textile-cluster-pal-txt10: ValueError: heat_recovered_kcal_per_hr uses the DPR's result ['energy_saving_pct_point']
- task 2: 32 DPRs excluded as incomplete
- task 2: 7 DPRs excluded as out_of_scope
