"""Put it together: status per site, best fix, ranking and budget."""

from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd

from .forecast import sustained
from .options import Site, choose, compare

STATUS = ["Full now", "Full within 6 months", "Full within 12 months", "At risk", "OK"]


def two_years(first: np.ndarray, growth: np.ndarray) -> np.ndarray:
    """Extend a one-year forecast by repeating it with each site's own growth."""
    return np.vstack([first, first * (1 + growth)])


def site_status(sites: gpd.GeoDataFrame, wide: pd.DataFrame, mid: pd.DataFrame,
                high: pd.DataFrame, threshold: float) -> gpd.GeoDataFrame:
    out = sites.copy()
    cap = out["capacity_mbps"].to_numpy()
    out["utilisation_now"] = wide.iloc[-4:].mean().to_numpy() / cap
    out["utilisation_12m_peak"] = (mid.to_numpy() / cap).max(0)
    out["growth_per_year"] = np.clip(
        mid.mean().to_numpy() / wide.iloc[-52:].mean().to_numpy() - 1, 0, 0.6)
    week = sustained(mid.to_numpy() / cap, threshold)
    risky = sustained(high.to_numpy() / cap, threshold) >= 0
    out["full_from"] = [mid.index[w].date() if w >= 0 else None for w in week]
    now = out["utilisation_now"] >= threshold
    out.loc[now, "full_from"] = wide.index[-1].date()
    out["status"] = np.select(
        [now, (week >= 0) & (week < 26), week >= 26, risky], STATUS[:4], STATUS[4])
    return out


def rank_upgrades(sites: gpd.GeoDataFrame, mid: pd.DataFrame, high: pd.DataFrame,
                  config: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return the ranked list, and every option that was compared."""
    ranked, every = [], []
    start = mid.index[0]
    for s in sites[sites["status"].isin(STATUS[:3])].itertuples():
        growth = np.array([s.growth_per_year])
        m = two_years(mid[[s.site_id]].to_numpy(), growth).ravel()
        h = two_years(high[[s.site_id]].to_numpy(), growth).ravel()
        site = Site(s.capacity_mbps, s.capacity_mbps / s.sectors, s.sectors,
                    tuple(s.carriers.split("+")), s.area_type, s.nearest_site_m)
        rows = compare(site, m, h, config)
        best = choose(rows)
        for r in rows:
            every.append({
                "site_id": s.site_id, "option": r["upgrade"].name, "capex_usd": r["upgrade"].capex,
                "lifetime_cost_usd": round(r["upgrade"].lifetime_cost),
                "live_after_weeks": r["upgrade"].lead_weeks,
                "peak_utilisation_after": round(r["peak_after"], 3), "holds_2_years": r["holds"],
                "chosen": r is best})
        up = best["upgrade"]
        order_by = pd.Timestamp(s.full_from) - pd.Timedelta(weeks=up.lead_weeks)
        ranked.append({
            "site_id": s.site_id, "area_type": s.area_type, "status": s.status,
            "full_from": s.full_from, "utilisation_now": round(s.utilisation_now, 3),
            "utilisation_12m_peak": round(s.utilisation_12m_peak, 3), "upgrade": up.name,
            "capex_usd": up.capex, "lifetime_cost_usd": round(up.lifetime_cost),
            "order_by": "Now" if order_by <= start else str(order_by.date()),
            "peak_utilisation_after": round(best["peak_after"], 3),
            "holds_2_years": best["holds"], "overload_avoided": round(best["overload_avoided"]),
            "overload_avoided_per_1000_usd": round(
                best["overload_avoided"] / up.lifetime_cost * 1000, 2)})
    if not ranked:
        return pd.DataFrame(), pd.DataFrame()
    table = pd.DataFrame(ranked).sort_values(
        ["overload_avoided_per_1000_usd", "utilisation_12m_peak"], ascending=False)
    table.insert(0, "rank", range(1, len(table) + 1))
    return table.reset_index(drop=True), pd.DataFrame(every)


def fit_budget(table: pd.DataFrame, budget: float, order: list[str] | None = None) -> pd.Series:
    """Go down the list and fund each upgrade that still fits the capital budget."""
    t = table.sort_values(order, ascending=False) if order else table
    left, funded = budget, {}
    for i, cost in t["capex_usd"].items():
        funded[i] = cost <= left
        left -= cost if funded[i] else 0
    return pd.Series(funded).reindex(table.index)
