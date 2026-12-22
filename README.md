# Cell network capacity planner

Forecasts busy-hour traffic for every cell site, finds the sites that will run out of capacity, and
ranks the upgrades that relieve the most congestion per dollar.

![Upgrade these sites first](example_output/SIMULATED_upgrade_first.png)

> **The results on this page use simulated sites, equipment and traffic.** Operators do not publish
> traffic per site. The figures show that the method works. They do not describe a real network.
> Every simulated output file has `SIMULATED` in its name.

## What you get

- **A ranked upgrade list** with cost, latest order date and whether it fits the budget
- **Every option compared** for each site: add a carrier, split sectors, add 5G, add small cells or
  build a new site, alone or in pairs
- **An interactive map** (open `SIMULATED_map.html` in a browser)
- **A GeoPackage** with sites and service areas for QGIS or ArcGIS
- **A short written report** and an example forecast chart

All of these are in [example_output](example_output).

## Example result

A simulated 150-site network with a $1.5 million budget:

- 48 sites pass the 70% load threshold within a year, and 15 of them already have.
- Fixing all 48 costs $3.09 million. The budget covers 21.
- Those 21 take away 70% of the congestion that fixing all 48 would, for 48% of the cost.
- Two of the 15 sites that are already full miss out, because their fixes cost more per unit of relief.
- Funding the busiest sites first instead would take away 67%. The ranking helps, but only a little.

![Where capacity runs out](example_output/SIMULATED_site_map.png)

### Is the forecast any good?

The planner forecasts from one and two years ago, then compares with what happened.

| Method | Average error | Full sites caught | Missed | False alarms |
|---|---|---|---|---|
| **LightGBM** (used) | 5.6% | 23 | 4 | 5 |
| Last year plus growth | 7.1% | 25 | 2 | 10 |
| No change | 10.0% | 11 | 16 | 0 |

LightGBM has the lowest error and half the false alarms of the simple growth method, but it missed
two more full sites. If missing a site costs more than an early upgrade, use the high-demand case.
The "At risk" status shows the extra sites that case flags.

Real traffic is messier than simulated traffic, so expect larger errors. The planner reruns this
test on your data and picks the method with the lowest error.

## Run it

Needs Python 3.10 or newer.

```bash
git clone https://github.com/YOUR-USERNAME/cell-network-capacity-planner
cd cell-network-capacity-planner
python -m venv .venv && source .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
cellplan
```

It takes about a minute. Results go to `outputs/`. Run the tests with `pytest`.

**With real tower locations**, follow [data/README.md](data/README.md) and then run:

```bash
cellplan --cells data/310.csv.gz --mcc 310 --net 410 --bbox -83.25 39.80 -82.75 40.15
```

`--net` picks the operator. `--bbox` is west, south, east, north. Equipment and traffic are still
simulated unless you add `--equipment` and `--traffic`.

## How it works

1. **Sites.** OpenCelliD lists cells, not towers. An LTE cell ID contains the base station number, so
   `cell // 256` groups cells into sites. The spacing between neighbours sets the area type.
2. **Capacity.** Sectors × sum of (MHz × average bits per second per Hz).
3. **Demand.** The average of the three busiest days each week, at the busy hour.
4. **Forecast.** One LightGBM model learns from all sites. It predicts change from each site's recent
   level, because tree models cannot extend a trend in raw Mbps.
5. **Running out.** A site is full when its four-week average passes the threshold. One concert does
   not trigger an upgrade.
6. **Choosing a fix.** The cheapest option that keeps the site under the threshold for two years,
   even in the high-demand case. Cost covers five years of running costs. Only traffic from 5G phones
   can move to a 5G carrier.
7. **Ranking.** Congestion removed per $1,000, counted only from the date the fix is live.

## Assumptions to replace

Costs, gains and lead times in [config.yaml](config.yaml) are planning assumptions, not vendor
quotes. Change them before using any result.

## Limits

- Downlink only. It does not model uplink, coverage, interference or backhaul.
- Service areas are Voronoi cells, which ignore terrain, antenna direction and power.
- Fixing one site does not change the load on its neighbours.
- All spectrum in the config is assumed to be available at every site.
- The budget is filled from the top of the list, which is close to the best mix but not guaranteed.

## Layout

```
config.yaml                 Threshold, budget, spectrum, costs
src/cellplan/sites.py       OpenCelliD loader, simulated layout, service areas
src/cellplan/traffic.py     Capacity, simulated equipment and traffic
src/cellplan/forecast.py    LightGBM, baselines, backtest
src/cellplan/options.py     Upgrade options and costs
src/cellplan/plan.py        Status, ranking, budget
src/cellplan/mapview.py     Folium map
example_output/             Results from the simulated network
```

## Licence

[MIT](LICENSE) for the code. Map data © OpenStreetMap contributors.
