"""Site locations: from OpenCelliD, or a simulated layout."""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely import voronoi_polygons
from shapely.geometry import MultiPoint, Point

OPENCELLID_COLUMNS = [
    "radio", "mcc", "net", "area", "cell", "unit", "lon", "lat", "range", "samples",
    "changeable", "created", "updated", "averageSignal",
]


def read_opencellid(path: str | Path, mcc: int, net: int,
                    bbox: tuple[float, float, float, float], min_samples: int = 5) -> pd.DataFrame:
    """Turn OpenCelliD LTE cells into sites.

    OpenCelliD lists cells, not towers. An LTE cell ID packs the base station (eNodeB) number
    into its upper 20 bits and the cell number into the lower 8, so ``cell // 256`` groups
    cells into sites. Positions are crowd-sourced estimates, so each site sits at the average
    of its cells, weighted by the number of measurements.

    ``bbox`` is (west, south, east, north). Files with and without a header row both work.
    """
    first = pd.read_csv(path, nrows=1, header=None)
    header = 0 if str(first.iloc[0, 0]).strip().lower() == "radio" else None
    west, south, east, north = bbox
    parts = []
    for chunk in pd.read_csv(path, header=header, names=OPENCELLID_COLUMNS, chunksize=500_000):
        keep = (
            (chunk["radio"] == "LTE") & (chunk["mcc"] == mcc) & (chunk["net"] == net)
            & chunk["lon"].between(west, east) & chunk["lat"].between(south, north)
            & (chunk["samples"] >= min_samples)
        )
        parts.append(chunk[keep])
    cells = pd.concat(parts)
    if cells.empty:
        raise ValueError("No LTE cells match that network and area. Check mcc, net and bbox.")
    cells = cells.assign(enodeb=cells["cell"].astype("int64") // 256)
    cells["w_lat"] = cells["lat"] * cells["samples"]
    cells["w_lon"] = cells["lon"] * cells["samples"]
    g = cells.groupby("enodeb")
    total = g["samples"].sum()
    return pd.DataFrame({
        "site_id": [f"eNB-{i}" for i in total.index],
        "lat": (g["w_lat"].sum() / total).to_numpy(),
        "lon": (g["w_lon"].sum() / total).to_numpy(),
        "cells_seen": g.size().to_numpy(),
        "location_source": "OpenCelliD",
    })


def simulate_layout(lat: float, lon: float, n: int, seed: int = 11) -> pd.DataFrame:
    """Invent a plausible city layout: dense centre, spread-out edge. Not real towers."""
    rng = np.random.default_rng(seed)
    points: list[tuple[float, float]] = []
    while len(points) < n:
        radius = rng.gamma(2.0, 5200)
        angle = rng.uniform(0, 2 * np.pi)
        x, y = radius * np.cos(angle), radius * np.sin(angle)
        spacing = 350 + 0.10 * radius
        if radius < 32_000 and all(np.hypot(x - a, y - b) > spacing for a, b in points):
            points.append((x, y))
    centre = gpd.GeoSeries([Point(lon, lat)], crs=4326)
    crs = centre.estimate_utm_crs()
    origin = centre.to_crs(crs).iloc[0]
    where = gpd.GeoSeries([Point(origin.x + x, origin.y + y) for x, y in points], crs=crs)
    where = where.to_crs(4326)
    return pd.DataFrame({
        "site_id": [f"SIM-{i:03d}" for i in range(1, n + 1)],
        "lat": where.y.round(6), "lon": where.x.round(6),
        "location_source": "SIMULATED",
    })


def add_geography(sites: pd.DataFrame) -> gpd.GeoDataFrame:
    """Add neighbour spacing, area type and an approximate service area (Voronoi cell)."""
    if len(sites) < 4:
        raise ValueError("At least four sites are needed")
    gdf = gpd.GeoDataFrame(
        sites.copy(), geometry=gpd.points_from_xy(sites["lon"], sites["lat"]), crs=4326)
    metric = gdf.to_crs(gdf.estimate_utm_crs())
    xy = np.c_[metric.geometry.x, metric.geometry.y]
    distance = np.hypot(*(xy[:, None, :] - xy[None, :, :]).transpose(2, 0, 1))
    np.fill_diagonal(distance, np.inf)
    nearest = np.sort(distance, axis=1)[:, :3]
    gdf["nearest_site_m"] = nearest[:, 0].round()
    spacing = nearest.mean(axis=1)
    gdf["area_type"] = np.select([spacing < 1200, spacing < 2600], ["urban", "suburban"], "rural")

    hull = MultiPoint(xy).convex_hull.buffer(1500)
    cells = gpd.GeoDataFrame(
        geometry=list(voronoi_polygons(MultiPoint(xy), extend_to=hull).geoms), crs=metric.crs)
    joined = gpd.sjoin(metric[["geometry"]], cells, predicate="within")
    joined = joined[~joined.index.duplicated()].reindex(metric.index)
    areas = cells.geometry.iloc[joined["index_right"]].intersection(hull)
    gdf["service_km2"] = (areas.area.to_numpy() / 1e6).round(2)
    gdf["service_area"] = gpd.GeoSeries(areas.to_numpy(), crs=metric.crs).to_crs(4326).to_numpy()
    return gdf
