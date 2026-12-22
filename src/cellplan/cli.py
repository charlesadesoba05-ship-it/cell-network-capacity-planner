"""Command line.   cellplan --help"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import geopandas as gpd
import pandas as pd
import yaml

from . import report
from .forecast import backtest, forecast
from .mapview import build_map
from .plan import fit_budget, rank_upgrades, site_status
from .sites import add_geography, read_opencellid, simulate_layout
from .traffic import lte_capacity, simulate_daily, simulate_equipment, weekly_busy_hour


def run(config: dict, out: Path, cells: Path | None = None, mcc: int | None = None,
        net: int | None = None, bbox: tuple | None = None, equipment: Path | None = None,
        traffic: Path | None = None) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    plan = config["planning"]
    if cells:
        sites = read_opencellid(cells, mcc, net, bbox)
        place = f"OpenCelliD sites, network {mcc}-{net}"
    else:
        a = config["area"]
        sites = simulate_layout(a["lat"], a["lon"], a["sites"])
        place = a["name"]
    sites = add_geography(sites)

    if equipment:
        own = pd.read_csv(equipment)[["site_id", "sectors", "carriers"]]
        dropped = len(set(sites["site_id"]) - set(own["site_id"]))
        if dropped:
            print(f"Warning: {dropped} sites have no equipment row and were left out")
        sites = sites.merge(own, on="site_id", how="inner").assign(equipment_source="Supplied")
    else:
        sites = simulate_equipment(sites)
    sites["capacity_mbps"] = lte_capacity(sites, config["carriers"])
    capacity = sites["capacity_mbps"].to_numpy()

    if traffic:
        daily = pd.read_csv(traffic, parse_dates=["date"]).assign(traffic_source="Supplied")
    else:
        daily = simulate_daily(sites, capacity)
    simulated = [name for name, flag in [
        ("site locations", not cells), ("radio equipment", not equipment), ("traffic", not traffic),
    ] if flag]
    wide = weekly_busy_hour(daily, sites["site_id"].tolist())
    area = sites.set_index("site_id")["area_type"]

    test = backtest(wide, area, capacity, plan["threshold"], plan["risk_quantile"])
    mid, high = forecast(wide, area, test, plan["risk_quantile"])
    sites = site_status(sites, wide, mid, high, plan["threshold"])
    ranked, options = rank_upgrades(sites, mid, high, config)
    if len(ranked):
        ranked["funded"] = fit_budget(ranked, plan["budget_usd"])
        worst_first = fit_budget(ranked, plan["budget_usd"], ["utilisation_now"])
    info = {
        "place": place, "simulated": simulated, "sites": len(sites),
        "last_week_of_data": str(wide.index[-1].date()),
        "status": sites["status"].value_counts().to_dict(),
        "backtest": test.summary.round(4).to_dict("records"), "method_used": test.best,
        "risk_quantile": plan["risk_quantile"],
        "share_of_weeks_under_risk_level": round(test.interval_coverage, 3),
        "budget_usd": plan["budget_usd"],
    }
    if len(ranked):
        info |= {
            "upgrades_needed": len(ranked), "capex_for_all_usd": int(ranked["capex_usd"].sum()),
            "funded": int(ranked["funded"].sum()),
            "funded_capex_usd": int(ranked.loc[ranked["funded"], "capex_usd"].sum()),
            "overload_avoided_if_all_funded": int(ranked["overload_avoided"].sum()),
            "overload_avoided_by_ranking": int(
                ranked.loc[ranked["funded"], "overload_avoided"].sum()),
            "overload_avoided_busiest_first": int(
                ranked.loc[worst_first, "overload_avoided"].sum()),
        }

    tag = "SIMULATED_" if simulated else ""
    ranked.to_csv(out / f"{tag}upgrade_list.csv", index=False)
    options.to_csv(out / f"{tag}options_compared.csv", index=False)
    table = sites.drop(columns=["geometry", "service_area"]).round(3)
    table.to_csv(out / f"{tag}site_status.csv", index=False)
    layers = out / f"{tag}sites.gpkg"
    layers.unlink(missing_ok=True)
    points = sites.drop(columns="service_area").assign(full_from=sites["full_from"].astype(str))
    points.to_file(layers, layer="sites", driver="GPKG")
    areas = gpd.GeoDataFrame(
        points.drop(columns="geometry"), geometry=sites["service_area"].to_numpy(), crs=4326)
    areas.to_file(layers, layer="service_areas", driver="GPKG")
    title = f"{place}" + (" · simulated: " + ", ".join(simulated) if simulated else "")
    build_map(sites, ranked, title).save(out / f"{tag}map.html")
    report.figures(wide, mid, high, sites, ranked, out, tag, plan["threshold"])
    (out / f"{tag}summary.json").write_text(json.dumps(info, indent=2))
    (out / f"{tag}report.md").write_text(report.markdown(info, ranked, tag))
    return info


def main() -> None:
    p = argparse.ArgumentParser(
        prog="cellplan", description="Forecast site traffic and rank capacity upgrades.")
    p.add_argument("--config", type=Path, default=Path("config.yaml"))
    p.add_argument("--out", type=Path, default=Path("outputs"))
    p.add_argument("--budget", type=float, help="capital budget in USD, overrides the config")
    g = p.add_argument_group("real data (anything left out is simulated)")
    g.add_argument("--cells", type=Path, help="OpenCelliD CSV or CSV.GZ")
    g.add_argument("--mcc", type=int, help="mobile country code")
    g.add_argument("--net", type=int, help="mobile network code")
    g.add_argument("--bbox", type=float, nargs=4, metavar=("WEST", "SOUTH", "EAST", "NORTH"))
    g.add_argument("--equipment", type=Path, help="CSV: site_id, sectors, carriers (L700+L1900)")
    g.add_argument("--traffic", type=Path, help="CSV: site_id, date, busy_hour_mbps")
    a = p.parse_args()
    if a.cells and None in (a.mcc, a.net, a.bbox):
        p.error("--cells also needs --mcc, --net and --bbox")
    if (a.traffic or a.equipment) and not a.cells:
        p.error("--traffic and --equipment need real sites, so add --cells")
    config = yaml.safe_load(a.config.read_text())
    if a.budget is not None:
        config["planning"]["budget_usd"] = a.budget
    info = run(config, a.out, a.cells, a.mcc, a.net, tuple(a.bbox) if a.bbox else None,
               a.equipment, a.traffic)
    print(json.dumps(info, indent=2))
    print(f"\nFiles are in {a.out}/")


if __name__ == "__main__":
    main()
