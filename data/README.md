# Data

Nothing here is committed. Without files, the planner simulates everything and labels it.

## Tower locations: OpenCelliD

1. Make a free account at [opencellid.org](https://opencellid.org) and get an access token.
2. Download the CSV for your country. File names use the mobile country code, for example `310.csv.gz`.
3. Save it in this folder.

OpenCelliD data is licensed [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). If you
publish maps or tables made from it, credit OpenCelliD and use the same licence for that data.

Know its limits: positions are crowd-sourced estimates, some sites are missing or closed, and it has
no equipment or traffic data.

## Your own equipment and traffic (optional)

`equipment.csv`

| site_id | sectors | carriers |
|---|---|---|
| eNB-100 | 3 | L700+L1900 |

`traffic.csv`: one row per site per day, busy-hour downlink demand in Mbps

| site_id | date | busy_hour_mbps |
|---|---|---|
| eNB-100 | 2023-01-02 | 61.4 |

Carrier names must match `config.yaml`. Traffic needs at least 195 complete weeks (just under four
years), because the planner tests itself on the last year. With 247 weeks it tests on two years. Never commit an operator's real data to a public repo.
