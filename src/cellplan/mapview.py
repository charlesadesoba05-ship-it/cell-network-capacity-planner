"""Interactive map of sites, service areas and recommended upgrades."""

from __future__ import annotations

from html import escape

import folium
import geopandas as gpd
import pandas as pd
from branca.colormap import StepColormap

COLORS = {"Full now": "#dc3c3d", "Full within 6 months": "#f18a59",
          "Full within 12 months": "#fbb315", "At risk": "#6aabf1", "OK": "#0aac23"}


def build_map(sites: gpd.GeoDataFrame, ranked: pd.DataFrame, title: str) -> folium.Map:
    m = folium.Map(location=[sites["lat"].mean(), sites["lon"].mean()], zoom_start=11,
                   tiles="OpenStreetMap", control_scale=True)
    scale = StepColormap(["#cce3fd", "#9dc8f7", "#519ced", "#1b64be", "#0e3d7e"],
                         index=[0, 0.3, 0.5, 0.7, 0.9, 1.5], vmin=0, vmax=1.5)
    areas = gpd.GeoDataFrame(
        sites[["site_id", "utilisation_12m_peak"]], geometry=sites["service_area"], crs=4326)
    layer = folium.FeatureGroup("Service areas, by peak load in the next 12 months")
    folium.GeoJson(
        areas, style_function=lambda f: {
            "fillColor": scale(min(f["properties"]["utilisation_12m_peak"], 1.49)),
            "color": "#ffffff", "weight": 1, "fillOpacity": 0.45},
    ).add_to(layer)
    layer.add_to(m)

    fixes = ranked.set_index("site_id") if len(ranked) else pd.DataFrame()
    for status, color in COLORS.items():
        group = sites[sites["status"] == status]
        points = folium.FeatureGroup(f"{status} ({len(group)})")
        for s in group.itertuples():
            text = (f"<b>{escape(s.site_id)}</b> · {s.area_type}<br>{status}<br>"
                    f"Load now {s.utilisation_now:.0%}, peak in 12 months "
                    f"{s.utilisation_12m_peak:.0%}<br>Carriers {escape(s.carriers)}")
            if s.site_id in fixes.index:
                f = fixes.loc[s.site_id]
                when = ("order now" if f["order_by"] == "Now"
                        else f"order by {f['order_by']}")
                text += (f"<hr style='margin:4px 0'><b>#{f['rank']} {escape(f['upgrade'])}</b><br>"
                         f"${f['capex_usd']:,.0f} capital · {when}<br>"
                         f"{'In budget' if f['funded'] else 'Not in this budget'}")
            folium.CircleMarker(
                [s.lat, s.lon], radius=5 if status == "OK" else 8, color="#ffffff", weight=1.5,
                fill=True, fill_color=color, fill_opacity=1,
                tooltip=f"{escape(s.site_id)}: {status}", popup=folium.Popup(text, max_width=280),
            ).add_to(points)
        points.add_to(m)

    key = "".join(
        f"<div><span style='display:inline-block;width:11px;height:11px;border-radius:50%;"
        f"background:{c};margin-right:7px'></span>{s} ({(sites['status'] == s).sum()})</div>"
        for s, c in COLORS.items())
    m.get_root().html.add_child(folium.Element(
        "<div style='position:fixed;bottom:70px;left:12px;z-index:999;background:#fff;"
        "padding:10px 14px;border-radius:6px;box-shadow:0 1px 5px rgba(0,0,0,.3);"
        f"font:13px/1.6 system-ui,sans-serif;max-width:290px'><b>{escape(title)}</b>{key}"
        "<div style='color:#666;margin-top:4px'>Darker areas carry heavier loads. "
        "Click a site for its fix.</div></div>"))
    folium.LayerControl(collapsed=True).add_to(m)
    return m
