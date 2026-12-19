#!/usr/bin/env python3
"""Open water in the basin from the National Hydrography Dataset, as measured polygons.

WHY THIS REPLACES PART OF THE OSM ESTIMATE. Our canal surface came from OpenStreetMap centrelines
multiplied by an assumed width, because OSM tags width on 1% of segments. Sentinel-2 could not
check it: at 10 m a canal is one to six pixels across and nearly every pixel mixes water and bank,
so the same recipe that recovers Lake Havasu to a tenth of a percent returned 5.9 m for a canal
60 to 70 m wide.

NHD sidesteps both problems for the reaches it polygonises. Its Area and Waterbody layers carry
surveyed polygons with an AREASQKM attribute, so canal surface is measured rather than inferred
from a width guess or a mask that cannot see it. Where NHD has only a centreline, the width
assumption still applies and is reported separately, so the two are never mixed.

Layers used (hydro.nationalmap.gov/arcgis/rest/services/nhd/MapServer):
    9   Area - Large Scale       polygonal water including wide canals
    12  Waterbody - Large Scale  lakes, reservoirs, ponds
    6   Flowline - Large Scale   linear features, used only for length context

FType 336 is CanalDitch, 558 ArtificialPath, 460 StreamRiver, 390 LakePond, 436 Reservoir.

Outputs: outputs/basin_nhd_water.json
"""
import json, time, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "outputs"
UA = {"User-Agent": "steps-colorado-river/1.0 (research contact mike@stepsventures.com)"}
BASE = "https://hydro.nationalmap.gov/arcgis/rest/services/nhd/MapServer"

# Tiles keep each query under the service's 1000-feature ceiling and its geometry limits.
BBOX = (-116.6, 31.3, -106.5, 40.5)
NX, NY = 8, 8

CANAL_FTYPE = 336
WATERBODY_FTYPES = (390, 436)


def query(layer, where, box, offset=0):
    p = dict(where=where, geometry=",".join(f"{v}" for v in box),
             geometryType="esriGeometryEnvelope", inSR="4326",
             outFields="GNIS_NAME,FTYPE,FCODE,AREASQKM", returnGeometry="false",
             f="json", resultOffset=offset, resultRecordCount=1000)
    u = f"{BASE}/{layer}/query?" + urllib.parse.urlencode(p)
    for a in range(4):
        try:
            return json.loads(urllib.request.urlopen(
                urllib.request.Request(u, headers=UA), timeout=240).read())
        except Exception:
            time.sleep(8 * (a + 1))
    return {}


def collect(layer, where):
    x0, y0, x1, y1 = BBOX
    dx, dy = (x1 - x0) / NX, (y1 - y0) / NY
    feats, seen = [], set()
    for i in range(NX):
        for j in range(NY):
            box = (x0 + i * dx, y0 + j * dy, x0 + (i + 1) * dx, y0 + (j + 1) * dy)
            off = 0
            while True:
                r = query(layer, where, box, off)
                got = r.get("features", [])
                for f in got:
                    a = f.get("attributes", {})
                    key = (a.get("GNIS_NAME"), a.get("AREASQKM"), a.get("FCODE"))
                    if key in seen:            # tiles overlap at their edges
                        continue
                    seen.add(key)
                    feats.append(a)
                if len(got) < 1000:
                    break
                off += 1000
        print(f"    column {i+1}/{NX}: {len(feats):,} features", flush=True)
    return feats


def summarise(feats, label):
    tot = sum((f.get("AREASQKM") or 0) for f in feats)
    named = {}
    for f in feats:
        n = f.get("GNIS_NAME")
        if n:
            named[n] = named.get(n, 0) + (f.get("AREASQKM") or 0)
    print(f"\n  {label}: {len(feats):,} polygons, {tot:,.1f} km2 = {tot*247.105:,.0f} acres")
    for n, a in sorted(named.items(), key=lambda kv: -kv[1])[:10]:
        print(f"     {n[:44]:44} {a*247.105:>10,.0f} ac")
    return tot, named


def main():
    print("querying NHD for canal polygons across the basin ...")
    canals = collect(9, f"FTYPE={CANAL_FTYPE}")
    c_km2, c_named = summarise(canals, "NHD canal/ditch POLYGONS")

    print("\nquerying NHD for waterbody polygons ...")
    wb = collect(12, "FTYPE=436")
    w_km2, w_named = summarise(wb, "NHD reservoirs")

    prior = json.loads((OUT / "basin_canals.json").read_text())
    osm_ac = prior["totals"]["surface_acres"]
    nhd_ac = c_km2 * 247.105
    print(f"\n  OSM centreline x assumed width : {osm_ac:>10,.0f} acres")
    print(f"  NHD measured canal polygons    : {nhd_ac:>10,.0f} acres")
    print("  These are NOT the same quantity. NHD polygonises only reaches wide enough to")
    print("  survey as area; everything narrower exists only as a centreline. The OSM figure")
    print("  covers the whole network at an assumed width. Treat NHD as a measured LOWER bound")
    print("  on canal surface and OSM as an assumption-based estimate of the full network.")

    (OUT / "basin_nhd_water.json").write_text(json.dumps(dict(
        meta=dict(source="USGS/EPA National Hydrography Dataset, hydro.nationalmap.gov",
                  bbox=BBOX, layers={"9": "Area - Large Scale", "12": "Waterbody - Large Scale"},
                  note=("NHD polygons are surveyed area, not width x length. Only reaches wide "
                        "enough to be mapped as area appear, so the canal total is a measured "
                        "lower bound on canal surface, not a replacement for the network-wide "
                        "OSM estimate.")),
        canal_polygons=dict(n=len(canals), km2=round(c_km2, 3), acres=round(nhd_ac),
                            named={k: round(v * 247.105) for k, v in
                                   sorted(c_named.items(), key=lambda kv: -kv[1])[:40]}),
        reservoir_polygons=dict(n=len(wb), km2=round(w_km2, 3), acres=round(w_km2 * 247.105),
                                named={k: round(v * 247.105) for k, v in
                                       sorted(w_named.items(), key=lambda kv: -kv[1])[:40]}),
        comparison=dict(osm_assumed_width_acres=osm_ac, nhd_measured_polygon_acres=round(nhd_ac)),
    ), indent=1))
    print(f"\nWROTE {OUT/'basin_nhd_water.json'}")


if __name__ == "__main__":
    main()
