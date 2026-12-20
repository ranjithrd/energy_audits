# Manual spot checks

Read by Claude against the PDF text on 2026-11-07; not yet checked by a person. The Alwar manual has a
full ground-truth file (`manual_alwar_oil_mills.json`, 52/52 after correcting two truth errors).

## Gujarat dairy (18 measures, 0 flags)
No summary table with rupee figures; measures checked on their own pages.
- Soft starter for ammonia compressor (p53): saving 857,459, investment 288,000, payback 0.34 y. Match.
- Screw compressor with VFD (p50): 230,790 / 800,000 / 3.47 y. Match.
- EFF1 motor replacement (p60): 1,428,942 / 2,459,000 / 1.72 y. Match.
- Condensate recovery (p51): 335,437 / 425,000 / 1.27 y. Match.

12 of 12 values correct.

## Morbi ceramic (18 measures, 38 flags before the range fix)
Every quantified measure is stated as a range across unit sizes, e.g. VFD on ball mills (p56):
investment Rs 1 lakh to 50 lakh, saving Rs 37,000 to 10 lakh, payback 10 to 40 months. The model took
the low ends, as instructed, which do not pair into a payback. Fixed by `RangeEvidence`, which recovers
the high end from the quote, and by skipping the payback check for ranged measures. 23 of 273
quantified manual measures are ranges (Morbi 16, Jodhpur 5).

## Pali textiles (34 measures)
All 14 rows of the techno-economics summary (p164) match the extracted measures, including Thermopak
excess air control 23.32 lakh / 5 lakh / 2.6 months.

Known limitation: the boiler oxygen trim measure (p98) saves fuel (Rs 8.29 lakh) and FD/ID fan power
(Rs 5.46 lakh), and its 4.36-month payback uses both. The model split it into two measures, so each
half fails the payback check. The flag is correct; the measure needs the two savings added.
