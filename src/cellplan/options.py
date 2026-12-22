"""Work out which upgrade fixes a site for the least money."""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import combinations

import numpy as np

LABELS = {"sector_split": "Split into 6 sectors", "add_5g": "Add 5G carrier",
          "small_cells": "Add 3 small cells", "cell_split": "Build a new site nearby"}
WEEKS_PER_MONTH = 52 / 12


@dataclass(frozen=True)
class Site:
    capacity: float           # LTE Mbps today
    per_sector: float         # LTE Mbps per sector
    sectors: int
    carriers: tuple[str, ...]
    area_type: str
    nearest_site_m: float


@dataclass(frozen=True)
class Upgrade:
    name: str
    capex: float
    lifetime_cost: float      # capex plus discounted running costs
    lead_weeks: int
    capacity: float = 0.0     # LTE Mbps after the upgrade
    demand_factor: float = 1.0  # share of traffic still on this site
    capacity_5g: float = 0.0
    parts: tuple[str, ...] = field(default=())


def lifetime_cost(capex: float, opex: float, years: int, rate: float) -> float:
    return capex + sum(opex / (1 + rate) ** y for y in range(1, years + 1))


def utilisation_after(demand: np.ndarray, up: Upgrade, nr_share: float,
                      threshold: float) -> np.ndarray:
    """LTE utilisation once the upgrade is live. Only 5G phones can move to the 5G carrier."""
    left = demand * up.demand_factor
    moved = np.minimum(left * nr_share, up.capacity_5g * threshold)
    return (left - moved) / up.capacity


def candidates(site: Site, config: dict) -> list[Upgrade]:
    """Every single upgrade this site can take, and every pair of them."""
    opts, plan = config["options"], config["planning"]
    singles: dict[str, tuple[str, dict]] = {}
    for carrier in config["carriers"]:
        if carrier not in site.carriers:
            singles[f"carrier:{carrier}"] = (f"Add {carrier} carrier", opts["add_carrier"])
    if site.sectors == 3:
        singles["sector_split"] = (LABELS["sector_split"], opts["sector_split"])
    singles["add_5g"] = (LABELS["add_5g"], opts["add_5g"])
    if site.area_type != "rural":
        singles["small_cells"] = (LABELS["small_cells"], opts["small_cells"])
    if site.nearest_site_m >= opts["cell_split"]["min_spacing_m"]:
        singles["cell_split"] = (LABELS["cell_split"], opts["cell_split"])

    out = []
    for parts in [*combinations(singles, 1), *combinations(singles, 2)]:
        per_sector, sectors, demand, nr = site.per_sector, float(site.sectors), 1.0, 0.0
        for key in parts:
            spec = singles[key][1]
            if key.startswith("carrier:"):
                c = config["carriers"][key.split(":")[1]]
                per_sector += c["mhz"] * c["efficiency"]
            elif key == "sector_split":
                sectors *= spec["gain"]
            elif key == "add_5g":
                nr = site.sectors * spec["mhz"] * spec["efficiency"] * spec["downlink_share"]
            else:
                demand *= 1 - spec["offload"]
        specs = [singles[k][1] for k in parts]
        capex = sum(s["capex"] for s in specs)
        out.append(Upgrade(
            name=" + ".join(singles[k][0] for k in parts), capex=capex,
            lifetime_cost=lifetime_cost(capex, sum(s["opex_per_year"] for s in specs),
                                        plan["appraisal_years"], plan["discount_rate"]),
            lead_weeks=round(max(s["lead_months"] for s in specs) * WEEKS_PER_MONTH),
            capacity=per_sector * sectors, demand_factor=demand, capacity_5g=nr, parts=parts))
    return out


def compare(site: Site, middle: np.ndarray, high: np.ndarray, config: dict) -> list[dict]:
    """Score every candidate over two years. ``middle`` and ``high`` are weekly Mbps.

    ``holds`` means peak demand at the risk level stays under the threshold for both years.
    ``overload_avoided`` counts Mbps-weeks above the threshold that go away once the fix is live.
    """
    limit, nr = config["planning"]["threshold"], config["planning"]["nr_device_share"]
    before = np.maximum(middle - limit * site.capacity, 0)
    rows = []
    for up in candidates(site, config):
        after = utilisation_after(middle, up, nr, limit)
        peak = float(utilisation_after(high, up, nr, limit).max())
        remaining = np.maximum(after - limit, 0) * up.capacity
        saved = np.maximum(before - remaining, 0)
        saved[: up.lead_weeks] = 0
        rows.append({"upgrade": up, "holds": peak <= limit, "peak_after": peak,
                     "overload_avoided": float(saved.sum())})
    return rows


def choose(rows: list[dict]) -> dict:
    """The cheapest upgrade that holds. If none does, the one that leaves the lowest peak."""
    good = [r for r in rows if r["holds"]]
    if good:
        return min(good, key=lambda r: r["upgrade"].lifetime_cost)
    return min(rows, key=lambda r: r["peak_after"])
