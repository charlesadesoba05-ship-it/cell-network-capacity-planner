"""Figures and a short written report."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import BoundaryNorm, ListedColormap

from .mapview import COLORS

INK, MUTED, GRID, BLUE = "#191919", "#666666", "#e7e7e7", "#257de0"
plt.rcParams.update({
    "font.size": 11, "text.color": INK, "axes.labelcolor": MUTED, "xtick.color": MUTED,
    "ytick.color": MUTED, "axes.edgecolor": "#c2c2c2", "axes.spines.top": False,
    "axes.spines.right": False, "figure.dpi": 140, "axes.axisbelow": True,
})


def figures(wide, mid, high, sites, ranked, out: Path, tag: str, threshold: float) -> None:
    note = " (SIMULATED)" if tag else ""
    if len(ranked):
        soon = ranked[ranked["status"] != "Full now"]
        site_id = (soon if len(soon) else ranked).iloc[0]["site_id"]
    else:
        site_id = sites.iloc[0]["site_id"]
    cap = float(sites.set_index("site_id").loc[site_id, "capacity_mbps"])
    fig, ax = plt.subplots(figsize=(8, 4.2))
    past = wide[site_id].iloc[-130:] / cap * 100
    ax.plot(past.index, past, color=MUTED, lw=1.6, label="Measured" if not tag else "History")
    ax.plot(mid.index, mid[site_id] / cap * 100, color=BLUE, lw=2, label="Forecast")
    ax.fill_between(mid.index, mid[site_id] / cap * 100, high[site_id] / cap * 100,
                    color=BLUE, alpha=0.18, lw=0, label="Up to the high-demand case")
    ax.axhline(threshold * 100, color="#dc3c3d", lw=1.5, ls="--")
    ax.text(past.index[0], threshold * 100 + 1.5, "Upgrade threshold", color=INK, fontsize=10)
    ax.set_ylabel("Busy-hour load (% of capacity)")
    ax.set_ylim(bottom=0)
    ax.grid(axis="y", color=GRID, lw=0.8)
    ax.legend(frameon=False, loc="lower right")
    ax.set_title(f"Forecast for site {site_id}{note}", loc="left", fontsize=12.5, pad=12)
    fig.tight_layout()
    fig.savefig(out / f"{tag}forecast_example.png")
    plt.close(fig)

    areas = gpd.GeoDataFrame(
        sites[["utilisation_12m_peak"]], geometry=sites["service_area"].to_numpy(), crs=4326)
    crs = areas.estimate_utm_crs()
    fig, ax = plt.subplots(figsize=(8, 7))
    blues = ListedColormap(["#cce3fd", "#9dc8f7", "#519ced", "#1b64be", "#0e3d7e"])
    areas.to_crs(crs).plot(
        "utilisation_12m_peak", ax=ax, cmap=blues, edgecolor="white", lw=0.6, alpha=0.65,
        norm=BoundaryNorm([0, 0.3, 0.5, 0.7, 0.9, 1.5], 5))
    points = sites.set_geometry("geometry").to_crs(crs)
    for status, color in reversed(COLORS.items()):
        g = points[points["status"] == status]
        ax.scatter(g.geometry.x, g.geometry.y, s=22 if status == "OK" else 64, color=color,
                   edgecolor="white", lw=1, zorder=3, label=f"{status} ({len(g)})")
    ax.set_axis_off()
    ax.legend(frameon=False, loc="upper left", bbox_to_anchor=(0.98, 0.98))
    ax.set_title(f"Where capacity runs out{note}\nDarker areas carry heavier peak loads",
                 loc="left", fontsize=12.5)
    fig.savefig(out / f"{tag}site_map.png", bbox_inches="tight")
    plt.close(fig)

    if not len(ranked):
        return
    top = ranked.head(12)[::-1]
    fig, ax = plt.subplots(figsize=(8.6, 5))
    ax.barh(np.arange(len(top)), top["overload_avoided_per_1000_usd"], height=0.62,
            color=[COLORS[s] for s in top["status"]])
    ax.set_yticks(range(len(top)), [f"{r.site_id}  {r.upgrade}" for r in top.itertuples()])
    ax.tick_params(axis="y", length=0, labelcolor=INK)
    for i, r in enumerate(top.itertuples()):
        ax.text(r.overload_avoided_per_1000_usd, i, f"  ${r.capex_usd / 1000:,.0f}k",
                va="center", fontsize=9.5, color=MUTED)
    ax.set_xlabel("Overload avoided per $1,000 (Mbps-weeks). Labels show capital cost.")
    ax.grid(axis="x", color=GRID, lw=0.8)
    used = [s for s in COLORS if s in set(top["status"])]
    ax.legend([plt.Rectangle((0, 0), 1, 1, color=COLORS[s]) for s in used], used,
              frameon=False, loc="upper left", bbox_to_anchor=(0, -0.14), ncols=len(used))
    ax.set_title(f"Upgrade these sites first{note}", loc="left", fontsize=12.5, pad=12)
    fig.tight_layout()
    fig.savefig(out / f"{tag}upgrade_first.png")
    plt.close(fig)


def markdown(info: dict, ranked: pd.DataFrame, tag: str) -> str:
    lines = [f"# Capacity plan: {info['place']}", ""]
    if info["simulated"]:
        lines += [f"> **Simulated inputs: {', '.join(info['simulated'])}.** "
                  "These results show the method. They do not describe a real network.", ""]
    lines += [f"Data runs to the week of {info['last_week_of_data']}. {info['sites']} sites.", "",
              "| Status | Sites |", "|---|---|"]
    lines += [f"| {s} | {info['status'].get(s, 0)} |" for s in COLORS]
    if not len(ranked):
        return "\n".join([*lines, "", "No site needs an upgrade in the next 12 months.", ""])
    lines += ["", f"{info['upgrades_needed']} sites need an upgrade, costing "
              f"${info['capex_for_all_usd']:,} in capital. The ${info['budget_usd']:,.0f} budget "
              f"covers {info['funded']} of them.", "", "## Upgrade these sites first", "",
              "| Rank | Site | Full from | Upgrade | Capital | Order by | In budget |",
              "|---|---|---|---|---|---|---|"]
    lines += [f"| {r.rank} | {r.site_id} | {r.full_from} | {r.upgrade}"
              f"{'' if r.holds_2_years else ' (not enough alone)'} | ${r.capex_usd:,.0f} | "
              f"{r.order_by} | {'Yes' if r.funded else 'No'} |"
              for r in ranked.head(20).itertuples()]
    lines += ["", "## Forecast check", "",
              "| Method | Average error | Full sites caught | Missed | False alarms |",
              "|---|---|---|---|---|"]
    lines += [f"| {b['method']} | {b['wape']:.1%} | {b['full_sites_caught']} | "
              f"{b['full_sites_missed']} | {b['false_alarms']} |" for b in info["backtest"]]
    lines += ["", f"The plan uses the method with the lowest error: {info['method_used']}.", "",
              f"Full list: `{tag}upgrade_list.csv`. Every option: `{tag}options_compared.csv`.", ""]
    return "\n".join(lines)
