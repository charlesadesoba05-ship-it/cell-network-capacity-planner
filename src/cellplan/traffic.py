"""Radio equipment and busy-hour traffic.

Operators do not publish this, so both are SIMULATED unless you supply your own files.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

AREA_LOADOUT = {  # chance that a site already has each carrier
    "urban": {"L700": 1.0, "L1900": 1.0, "L2100": 0.75, "L2300": 0.25},
    "suburban": {"L700": 1.0, "L1900": 0.9, "L2100": 0.45, "L2300": 0.10},
    "rural": {"L700": 1.0, "L1900": 0.5, "L2100": 0.10, "L2300": 0.0},
}


def simulate_equipment(sites: pd.DataFrame, seed: int = 21) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    out = sites.copy()
    out["sectors"] = 3
    out["carriers"] = [
        "+".join(c for c, p in AREA_LOADOUT[a].items() if rng.random() < p)
        for a in out["area_type"]
    ]
    out["equipment_source"] = "SIMULATED"
    return out


def lte_capacity(sites: pd.DataFrame, carriers: dict) -> np.ndarray:
    """Busy-hour downlink capacity per site in Mbps: sectors x sum of MHz x bits/s/Hz."""
    per_sector = [sum(carriers[c]["mhz"] * carriers[c]["efficiency"] for c in s.split("+"))
                  for s in sites["carriers"]]
    return sites["sectors"].to_numpy() * np.array(per_sector)


def simulate_daily(sites: pd.DataFrame, capacity: np.ndarray, weeks: int = 260,
                   end: str = "2026-11-29", seed: int = 31) -> pd.DataFrame:
    """Daily busy-hour demand with growth, weekly and yearly cycles, events and step changes."""
    rng = np.random.default_rng(seed)
    days = pd.date_range(end=end, periods=weeks * 7, freq="D")
    t = np.arange(len(days)) / 365.25
    dow, doy = days.dayofweek.to_numpy(), days.dayofyear.to_numpy()
    n, area = len(sites), sites["area_type"].to_numpy()

    # Demand is set relative to capacity on the last day, then run backwards with growth.
    final_load = np.clip(rng.lognormal(np.log(0.44), 0.33, n), 0.12, 0.95)
    growth = np.clip(rng.normal(0.20, 0.09, n), 0.0, 0.55)
    slowdown = rng.normal(0.0, 0.02, n)  # growth is not perfectly steady

    log = np.empty((n, len(days)))
    for i in range(n):
        age = t - t[-1]
        trend = (np.log(final_load[i] * capacity[i]) + np.log1p(growth[i]) * age
                 + slowdown[i] * age**2)
        weekend = -0.16 if area[i] == "urban" else 0.05
        week = np.where(dow >= 5, weekend, 0.0) + 0.03 * (dow == 4)
        peak_day = 330 if area[i] != "rural" else 200
        year = rng.uniform(0.03, 0.09) * np.cos(2 * np.pi * (doy - peak_day) / 365.25)
        walk = np.cumsum(rng.normal(0, 0.0022, len(days)))
        log[i] = trend + week + year + (walk - walk[-1]) + rng.normal(0, 0.06, len(days))
        if rng.random() < 0.12:  # new housing or offices switch on
            log[i, : rng.integers(200, len(days) - 60)] -= rng.uniform(0.15, 0.4)
        for start in rng.integers(0, len(days) - 3, rng.poisson(5)):  # concerts, matches
            log[i, start : start + 2] += rng.uniform(0.2, 0.6)
    return pd.DataFrame({
        "site_id": np.repeat(sites["site_id"].to_numpy(), len(days)),
        "date": np.tile(days, n),
        "busy_hour_mbps": np.exp(log).ravel().round(1),
        "traffic_source": "SIMULATED",
    })


def weekly_busy_hour(daily: pd.DataFrame, site_ids: list[str]) -> pd.DataFrame:
    """Average of the three busiest days each week: steadier than one peak, stricter than a mean.

    Returns weeks as rows and sites as columns. Incomplete weeks are dropped.
    """
    d = daily.assign(week=pd.to_datetime(daily["date"]).dt.to_period("W-SUN").dt.start_time)
    top = d.sort_values("busy_hour_mbps", ascending=False).groupby(["week", "site_id"])
    wide = top["busy_hour_mbps"].apply(lambda s: s.iloc[:3].mean()).unstack()
    days_seen = d.groupby("week")["date"].nunique()
    wide = wide[days_seen.reindex(wide.index) == 7]
    missing = set(site_ids) - set(wide.columns)
    if missing:
        raise ValueError(f"No traffic for {len(missing)} sites, for example {sorted(missing)[0]}")
    wide = wide[site_ids].interpolate(limit=2)
    if wide.isna().any().any():
        raise ValueError("Traffic has gaps longer than two weeks. Fill or drop those sites.")
    return wide
