### spec: 50 DPRs in every run

| run | found | quantified | within 10% | 95% interval | median error | unsupported | typed inputs | better / worse than baseline | McNemar p |
|---|---|---|---|---|---|---|---|---|---|
| baseline | 50 | 47 | 72% | 58%–83% | 1% | 0 | 0 | – | – |
| final | 50 | 47 | 74% | 60%–84% | 1% | 0 | 0 | 3 / 2 | 1.000 |
| no_retrieval | 49 | 46 | 72% | 58%–83% | 1% | 0 | 0 | 3 / 3 | 1.000 |
| free_inputs | 49 | 48 | 76% | 63%–86% | 1% | 0 | 33 | 5 / 3 | 0.727 |
| no_calculators | 38 | 34 | 52% | 39%–65% | 1% | 52 | 0 | 3 / 13 | 0.021 |

### full: 50 DPRs in every run

| run | found | quantified | within 10% | 95% interval | median error | unsupported | typed inputs | better / worse than baseline | McNemar p |
|---|---|---|---|---|---|---|---|---|---|
| baseline | 44 | 19 | 16% | 8%–29% | 16% | 0 | 0 | – | – |
| final | 43 | 19 | 14% | 7%–26% | 23% | 0 | 0 | 0 / 1 | 1.000 |
| no_retrieval | 41 | 1 | 0% | 0%–7% | 89% | 0 | 0 | 0 / 8 | 0.008 |
| free_inputs | 44 | 37 | 26% | 16%–40% | 26% | 0 | 59 | 6 / 1 | 0.125 |
| no_calculators | 44 | 23 | 10% | 4%–21% | 37% | 45 | 0 | 1 / 4 | 0.375 |
