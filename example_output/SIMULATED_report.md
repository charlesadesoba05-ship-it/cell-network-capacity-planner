# Capacity plan: Columbus, Ohio (demo area)

> **Simulated inputs: site locations, radio equipment, traffic.** These results show the method. They do not describe a real network.

Data runs to the week of 2026-11-23. 150 sites.

| Status | Sites |
|---|---|
| Full now | 15 |
| Full within 6 months | 8 |
| Full within 12 months | 25 |
| At risk | 14 |
| OK | 88 |

48 sites need an upgrade, costing $3,088,000 in capital. The $1,500,000 budget covers 21 of them.

## Upgrade these sites first

| Rank | Site | Full from | Upgrade | Capital | Order by | In budget |
|---|---|---|---|---|---|---|
| 1 | SIM-148 | 2026-11-23 | Add L2100 carrier | $38,000 | Now | Yes |
| 2 | SIM-149 | 2026-11-23 | Add L2100 carrier | $38,000 | Now | Yes |
| 3 | SIM-071 | 2026-11-23 | Add L2100 carrier + Add L2300 carrier | $76,000 | Now | Yes |
| 4 | SIM-146 | 2026-11-23 | Add L2100 carrier + Add L2300 carrier | $76,000 | Now | Yes |
| 5 | SIM-012 | 2027-01-11 | Add L2100 carrier | $38,000 | Now | Yes |
| 6 | SIM-128 | 2026-11-23 | Add L2100 carrier + Split into 6 sectors | $108,000 | Now | Yes |
| 7 | SIM-076 | 2026-11-23 | Add 5G carrier | $145,000 | Now | Yes |
| 8 | SIM-011 | 2026-11-23 | Add L2100 carrier + Add L2300 carrier | $76,000 | Now | Yes |
| 9 | SIM-117 | 2026-11-23 | Add L2100 carrier + Split into 6 sectors | $108,000 | Now | Yes |
| 10 | SIM-035 | 2026-12-21 | Add L2100 carrier | $38,000 | Now | Yes |
| 11 | SIM-070 | 2026-11-23 | Add L1900 carrier | $38,000 | Now | Yes |
| 12 | SIM-039 | 2026-11-23 | Add L2100 carrier + Add L2300 carrier | $76,000 | Now | Yes |
| 13 | SIM-129 | 2026-11-23 | Add L2300 carrier + Split into 6 sectors | $108,000 | Now | Yes |
| 14 | SIM-127 | 2026-11-23 | Add 5G carrier | $145,000 | Now | Yes |
| 15 | SIM-005 | 2027-06-07 | Add L2100 carrier | $38,000 | 2027-03-08 | Yes |
| 16 | SIM-029 | 2027-05-03 | Add L2100 carrier | $38,000 | 2027-02-01 | Yes |
| 17 | SIM-108 | 2026-12-21 | Add L2100 carrier + Add L2300 carrier | $76,000 | Now | Yes |
| 18 | SIM-068 | 2026-11-23 | Add L2300 carrier + Split into 6 sectors | $108,000 | Now | Yes |
| 19 | SIM-007 | 2027-07-19 | Add L2100 carrier | $38,000 | 2027-04-19 | Yes |
| 20 | SIM-078 | 2027-07-26 | Add L2100 carrier | $38,000 | 2027-04-26 | Yes |

## Forecast check

| Method | Average error | Full sites caught | Missed | False alarms |
|---|---|---|---|---|
| LightGBM | 5.7% | 23 | 4 | 5 |
| Last year plus growth | 7.1% | 25 | 2 | 10 |
| No change | 10.0% | 11 | 16 | 0 |

The plan uses the method with the lowest error: LightGBM.

Full list: `SIMULATED_upgrade_list.csv`. Every option: `SIMULATED_options_compared.csv`.
