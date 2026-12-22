import copy
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
import yaml

from cellplan.cli import run
from cellplan.forecast import HORIZON, MIN_WEEKS, growth_naive, lightgbm_forecast, sustained
from cellplan.options import Site, Upgrade, candidates, choose, compare, utilisation_after
from cellplan.plan import fit_budget, two_years
from cellplan.sites import add_geography, read_opencellid, simulate_layout
from cellplan.traffic import lte_capacity, simulate_daily, simulate_equipment, weekly_busy_hour

CONFIG = yaml.safe_load((Path(__file__).parents[1] / "config.yaml").read_text())
SITE = Site(capacity=120, per_sector=40, sectors=3, carriers=("L700", "L1900"),
            area_type="urban", nearest_site_m=900)


def cell_rows():
    """Four made-up sites in OpenCelliD's format, plus rows that must be ignored."""
    rows = []
    for enb, (lon, lat) in enumerate([(-83.0, 39.95), (-82.98, 39.96), (-83.02, 39.97),
                                      (-82.99, 39.99)], start=100):
        for sector in (1, 2, 3):
            rows.append(["LTE", 1, 1, 7, enb * 256 + sector, 0, lon + sector * 1e-4, lat, 1000,
                         50, 1, 0, 0, 0])
    rows.append(["GSM", 1, 1, 7, 5, 0, -83.0, 39.95, 1000, 50, 1, 0, 0, 0])      # not LTE
    rows.append(["LTE", 1, 2, 7, 999 * 256, 0, -83.0, 39.95, 1000, 50, 1, 0, 0, 0])  # other network
    rows.append(["LTE", 1, 1, 7, 998 * 256, 0, 10.0, 50.0, 1000, 50, 1, 0, 0, 0])    # elsewhere
    rows.append(["LTE", 1, 1, 7, 997 * 256, 0, -83.0, 39.95, 1000, 1, 1, 0, 0, 0])   # one sample
    return pd.DataFrame(rows)


@pytest.mark.parametrize("header", [True, False])
def test_opencellid_cells_become_sites(tmp_path, header):
    from cellplan.sites import OPENCELLID_COLUMNS
    path = tmp_path / "cells.csv.gz"
    cell_rows().to_csv(path, index=False, header=OPENCELLID_COLUMNS if header else False)
    got = read_opencellid(path, 1, 1, (-84, 39, -82, 41))
    assert got["site_id"].tolist() == ["eNB-100", "eNB-101", "eNB-102", "eNB-103"]
    assert (got["cells_seen"] == 3).all()
    assert got["lon"].iloc[0] == pytest.approx(-82.9998)


def test_opencellid_with_no_match_says_so(tmp_path):
    path = tmp_path / "cells.csv"
    cell_rows().to_csv(path, index=False, header=False)
    with pytest.raises(ValueError, match="No LTE cells"):
        read_opencellid(path, 310, 1, (-84, 39, -82, 41))


def test_service_areas_cover_each_site():
    g = add_geography(simulate_layout(40, -83, 30))
    areas = gpd.GeoSeries(g["service_area"].to_numpy(), crs=4326)
    assert areas.contains(gpd.GeoSeries(g.geometry.to_numpy(), crs=4326)).all()


def test_capacity_formula():
    s = pd.DataFrame({"sectors": [3], "carriers": ["L700+L1900"]})
    assert lte_capacity(s, CONFIG["carriers"])[0] == pytest.approx(3 * (10 * 1.5 + 15 * 1.7))


def test_weekly_value_is_mean_of_three_busiest_days():
    days = pd.date_range("2026-01-05", periods=9)  # Monday; the second week is incomplete
    d = pd.DataFrame({"site_id": "a", "date": days, "busy_hour_mbps": range(9)})
    assert weekly_busy_hour(d, ["a"])["a"].tolist() == [5.0]


def test_missing_site_traffic_is_an_error():
    d = pd.DataFrame({"site_id": "a", "date": pd.date_range("2026-01-05", periods=7),
                      "busy_hour_mbps": 1.0})
    with pytest.raises(ValueError, match="No traffic"):
        weekly_busy_hour(d, ["a", "b"])


def test_sustained_ignores_a_single_spike():
    load = np.full((20, 2), 0.5)
    load[5, 0] = 1.0
    load[10:, 1] = 0.9
    first = sustained(load, 0.7)
    assert first[0] == -1 and first[1] == 11


def test_forecast_follows_steady_growth():
    weeks = pd.date_range("2022-01-03", periods=MIN_WEEKS + 60, freq="7D")
    rate = np.linspace(0.05, 0.35, 12)
    values = 100 * np.exp(np.log1p(rate) * np.arange(len(weeks))[:, None] / 52)
    wide = pd.DataFrame(values, weeks, [f"s{i}" for i in range(12)])
    area = pd.Series("urban", wide.columns)
    truth = values[-1] * (1 + rate)  # exactly 52 weeks later
    for method in (growth_naive, lightgbm_forecast):
        assert method(wide, area).shape == (HORIZON, 12)
        assert method(wide, area)[-1] == pytest.approx(truth, rel=0.05)


def test_short_history_is_refused():
    wide = pd.DataFrame(np.ones((30, 2)), pd.date_range("2026-01-05", periods=30, freq="7D"))
    with pytest.raises(ValueError, match="weeks of traffic"):
        lightgbm_forecast(wide, pd.Series("urban", wide.columns))


def test_5g_only_takes_5g_phones():
    up = Upgrade("5g", 0, 0, 0, capacity=100, capacity_5g=10_000)
    assert utilisation_after(np.array([100.0]), up, 0.6, 0.7)[0] == pytest.approx(0.4)
    small = Upgrade("5g", 0, 0, 0, capacity=100, capacity_5g=20)
    assert utilisation_after(np.array([100.0]), small, 0.6, 0.7)[0] == pytest.approx(0.86)


def test_only_possible_upgrades_are_offered():
    names = {p for u in candidates(SITE, CONFIG) for p in u.parts}
    assert "carrier:L700" not in names and "carrier:L2100" in names
    close = Site(120, 40, 6, ("L700",), "rural", 200)
    names = {p for u in candidates(close, CONFIG) for p in u.parts}
    assert not names & {"sector_split", "small_cells", "cell_split"}


def test_picks_the_cheapest_upgrade_that_holds():
    demand = np.full(104, 90.0)  # 75% of 120 Mbps
    rows = compare(SITE, demand, demand, CONFIG)
    best = choose(rows)
    assert best["holds"]
    assert best["upgrade"].lifetime_cost == min(
        r["upgrade"].lifetime_cost for r in rows if r["holds"])
    assert best["upgrade"].capex == CONFIG["options"]["add_carrier"]["capex"]


def test_nothing_is_saved_before_the_upgrade_is_live():
    demand = np.zeros(104)
    demand[0] = 1000
    assert all(r["overload_avoided"] == 0 for r in compare(SITE, demand, demand, CONFIG))


def test_second_year_grows():
    assert two_years(np.full((52, 1), 100.0), np.array([0.2]))[-1, 0] == pytest.approx(120)


def test_budget_is_never_exceeded():
    t = pd.DataFrame({"capex_usd": [60, 50, 40], "x": [1, 2, 3]})
    assert fit_budget(t, 100).tolist() == [True, False, True]


def test_whole_run_and_labels(tmp_path):
    config = copy.deepcopy(CONFIG)
    config["area"]["sites"] = 25
    info = run(config, tmp_path)
    assert info["simulated"] == ["site locations", "radio equipment", "traffic"]
    assert sum(info["status"].values()) == 25
    assert info["funded_capex_usd"] <= info["budget_usd"]
    assert all(f.name.startswith("SIMULATED_") for f in tmp_path.iterdir())
    assert "Simulated inputs" in (tmp_path / "SIMULATED_report.md").read_text()
    layers = gpd.list_layers(tmp_path / "SIMULATED_sites.gpkg")["name"].tolist()
    assert layers == ["sites", "service_areas"]


def test_run_with_real_inputs_drops_the_label(tmp_path):
    cells = tmp_path / "cells.csv"
    cell_rows().to_csv(cells, index=False, header=False)
    ids = [f"eNB-{i}" for i in range(100, 104)]
    equipment = pd.DataFrame({"site_id": ids, "sectors": 3, "carriers": "L700+L1900"})
    equipment.to_csv(tmp_path / "equipment.csv", index=False)
    sites = simulate_equipment(add_geography(simulate_layout(40, -83, 4)))
    sites["site_id"], sites["carriers"] = ids, "L700+L1900"
    simulate_daily(sites, lte_capacity(sites, CONFIG["carriers"])).to_csv(
        tmp_path / "traffic.csv", index=False)
    out = tmp_path / "out"
    info = run(CONFIG, out, cells, 1, 1, (-84, 39, -82, 41), tmp_path / "equipment.csv",
               tmp_path / "traffic.csv")
    assert info["simulated"] == []
    assert (out / "upgrade_list.csv").exists()
