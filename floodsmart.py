"""
Flood-Smart Permit Review
Pulls Miami-Dade County open data from its ArcGIS REST services, tags code
violations and building permits with their FEMA flood zone, and saves the
results to SQLite for SQL analysis.

Run:  python floodsmart.py
"""

import sqlite3

import geopandas as gpd
import pandas as pd
import requests

BASE = "https://services.arcgis.com/8Pc9XBTAsYuxx9Ny/arcgis/rest/services"
FLOOD_URL = f"{BASE}/FEMAFloodZone_gdb/FeatureServer/0/query"
VIOLATIONS_URL = f"{BASE}/CCVIOL_gdb/FeatureServer/0/query"
PROPERTIES_URL = f"{BASE}/PaGISView_gdb/FeatureServer/0/query"
PERMITS_URL = f"{BASE}/miamidade_permit_data/FeatureServer/0/query"

# Study area (longitude/latitude box): the Brownsville area from the QGIS work.
# Change these four numbers to analyze a different neighborhood.
STUDY_AREA = (-80.255, 25.78, -80.21, 25.815)  # xmin, ymin, xmax, ymax

STATE_PLANE_FL_EAST_FT = 2236
PAGE_SIZE = 2000  # the county services return at most 2,000 records per request

# FEMA Special Flood Hazard Area zones (1% annual chance of flooding)
HIGH_RISK_ZONES = {"A", "AE", "AH", "AO", "V", "VE"}


def is_high_risk(zone):
    """Return True if a FEMA flood zone code is high risk."""
    if zone is None or pd.isna(zone):
        return False
    return str(zone).strip().upper() in HIGH_RISK_ZONES


def query_features(url, where="1=1", fields="*", bbox=None):
    """Download features from an ArcGIS REST layer as a GeoDataFrame, page by page."""
    params = {
        "where": where,
        "outFields": fields,
        "outSR": 4326,
        "f": "geojson",
        "resultOffset": 0,
        "resultRecordCount": PAGE_SIZE,
    }
    if bbox:
        params.update(
            geometry=",".join(str(v) for v in bbox),
            geometryType="esriGeometryEnvelope",
            inSR=4326,
            spatialRel="esriSpatialRelIntersects",
        )

    pages = []
    while True:
        resp = requests.post(url, data=params, timeout=120)
        resp.raise_for_status()
        data = resp.json()
        if "error" in data:  # ArcGIS reports bad requests inside a normal 200 response
            raise RuntimeError(f"ArcGIS error from {url}: {data['error']}")
        features = data.get("features", [])
        if not features:
            break
        pages.append(gpd.GeoDataFrame.from_features(features, crs=4326))
        if len(features) < PAGE_SIZE:
            break
        params["resultOffset"] += PAGE_SIZE

    if not pages:
        return gpd.GeoDataFrame(geometry=[], crs=4326)
    return gpd.GeoDataFrame(pd.concat(pages, ignore_index=True), crs=4326)


def query_table(url, where, fields="*"):
    """Download rows from an ArcGIS REST table (no geometry) as a DataFrame."""
    params = {
        "where": where,
        "outFields": fields,
        "f": "json",
        "resultOffset": 0,
        "resultRecordCount": PAGE_SIZE,
    }
    rows = []
    while True:
        resp = requests.post(url, data=params, timeout=120)
        resp.raise_for_status()
        data = resp.json()
        if "error" in data:
            raise RuntimeError(data["error"])
        batch = [f["attributes"] for f in data.get("features", [])]
        rows.extend(batch)
        if len(batch) < PAGE_SIZE:
            break
        params["resultOffset"] += PAGE_SIZE
    return pd.DataFrame(rows)


def load_flood_zones():
    print("Downloading flood zones...")
    flood = query_features(FLOOD_URL, fields="FZONE", bbox=STUDY_AREA)
    # Same fix as in QGIS: repair invalid polygons before any spatial join
    flood["geometry"] = flood.geometry.make_valid()
    flood = flood.explode(index_parts=False)
    flood = flood[flood.geom_type.isin(["Polygon", "MultiPolygon"])]
    return flood.to_crs(STATE_PLANE_FL_EAST_FT)


def tag_with_flood_zone(points, flood, id_column):
    """Spatial join: add each point's flood zone (one zone per point)."""
    joined = gpd.sjoin(points, flood[["FZONE", "geometry"]], how="left", predicate="intersects")
    joined = joined.drop_duplicates(subset=id_column).drop(columns="index_right")
    joined["HighRisk"] = joined["FZONE"].apply(is_high_risk)
    return joined


def load_violations(flood):
    print("Downloading code violations...")
    fields = "OBJECTID,CASE_NUM,CASE_DATE,STAT_DESC,PROBLEM_DESC,ADDRESS,FOLIO"
    viol = query_features(VIOLATIONS_URL, fields=fields, bbox=STUDY_AREA)
    viol["CASE_DATE"] = pd.to_datetime(viol["CASE_DATE"], unit="ms")
    viol["FOLIO"] = viol["FOLIO"].str.strip()   # Bug 7: remove padding so folios match permits
    # Bug 7: remove padding so folios match permits
    viol = viol.to_crs(STATE_PLANE_FL_EAST_FT)
    return tag_with_flood_zone(viol, flood, "OBJECTID")


def load_permits(flood):
    print("Downloading properties in the study area...")
    props = query_features(PROPERTIES_URL, fields="FOLIO", bbox=STUDY_AREA)
    props = props.dropna(subset=["FOLIO"]).drop_duplicates(subset="FOLIO")
    folios = props["FOLIO"].tolist()
    print(f"  {len(folios)} properties found")

    print("Downloading permits for those properties (by folio)...")
    fields = "PermitNumber,PermitType,PermitIssuedDate,FolioNumber,PropertyAddress,EstimatedValue"
    chunks = []
    for i in range(0, len(folios), 300):
        batch = folios[i:i + 300]
        in_list = ",".join(f"'{folio}'" for folio in batch)
        chunks.append(query_table(PERMITS_URL, where=f"FolioNumber IN ({in_list})", fields=fields))
    permits = pd.concat(chunks, ignore_index=True) if chunks else pd.DataFrame()
    print(f"  {len(permits)} permits found")

    # Attribute join: permits (a table) get a location from the property layer
    permits = permits.merge(props, left_on="FolioNumber", right_on="FOLIO", how="inner")
    permits = gpd.GeoDataFrame(permits, geometry="geometry", crs=4326).to_crs(STATE_PLANE_FL_EAST_FT)
    return tag_with_flood_zone(permits, flood, "PermitNumber")


def summarize(df, label):
    total = len(df)
    risky = int(df["HighRisk"].sum())
    pct = round(risky / total * 100, 1) if total else 0
    print(f"\n{label}: {risky} of {total} in high-risk flood zones ({pct}%)")
    print(df["FZONE"].fillna("none").value_counts().to_string())


def save_to_sqlite(violations, permits, path="floodsmart.db"):
    with sqlite3.connect(path) as con:
        violations.drop(columns="geometry").to_sql("violations", con, if_exists="replace", index=False)
        permits.drop(columns="geometry").to_sql("permits", con, if_exists="replace", index=False)
    print(f"\nSaved tables 'violations' and 'permits' to {path}")


def main():
    flood = load_flood_zones()
    violations = load_violations(flood)
    permits = load_permits(flood)

    summarize(violations, "Violations")
    summarize(permits, "Permits")

    save_to_sqlite(violations, permits)
    violations.to_file("floodsmart_results.gpkg", layer="violations", driver="GPKG")
    permits.to_file("floodsmart_results.gpkg", layer="permits", driver="GPKG")
    print("Saved map layers to floodsmart_results.gpkg (open it in QGIS)")


if __name__ == "__main__":
    main()
