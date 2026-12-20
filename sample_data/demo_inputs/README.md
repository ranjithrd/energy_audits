# Demo inputs for the web app

Made-up but realistic plant data to feed the audit assistant (`cli.py web --live`). Not from any real
plant or DPR. Try them in this order, or mix and match:

- `pali_dyeing_description.txt`: paste into the chat as the first message.
- `pali_dyeing_equipment.xlsx` (same data as the `.csv`): attach the equipment list.
- `pali_dyeing_bills.csv`: attach twelve months of electricity and fuel bills.
- `ludhiana_forging_description.txt`: a second plant, described in words only, with gaps on purpose
  (no hours for some equipment, no bills) so the assistant has to ask.
