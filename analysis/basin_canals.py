#!/usr/bin/env python3
"""Canals and other open water in the basin: length, surface, and what shading them is worth.

WHY. Canal solar is the live comparison. Lall's position is that it "does not compute in terms of
economics or potential water savings", because the usual design is concrete-anchored steel truss
that shades the water while leaving the aerodynamic pathway fully open, and evaporation is driven
as much by vapour pressure deficit as by radiation. McKuin et al. (Nature Sustainability, 2021)
modelled 20-82% evaporation savings over California canals and found cable-supported spans pencil
with 20-50% higher NPV. Project Nexus is measuring it. Our own work never touched canals at all,
so the paper compared reservoir FPV against covers and against buying water, and left out the
option most often proposed alongside it.

This measures the canal network from OpenStreetMap rather than assuming it: total length, surface
water area at mapped widths, and the evaporation actually at stake. It then applies the same
physics the reservoir side uses, including the aerodynamic split, so the two are comparable.

The point is NOT to recommend canal solar. It is that a paper arguing reservoir coverage is
bounded should be able to say how the alternative compares on its own numbers.

Outputs: outputs/basin_canals.json
"""
import json, time, urllib.parse, urllib.request
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "outputs"
UA = {"User-Agent": "steps-colorado-river/1.0 (research contact mike@stepsventures.com)"}
OVERPASS = ["https://overpass-api.de/api/interpreter",
            "https://overpass.kumi.systems/api/interpreter"]

# Bounding box over the Lower Basin delivery systems and the main-stem corridor.
BBOX = (31.3, -116.6, 40.5, -106.5)      # south, west, north, east

# Named systems worth reporting individually. Matching is on the OSM name tag.
NAMED = ["All-American Canal", "Coachella Canal", "Central Arizona Project",
         "Colorado River Aqueduct", "Gila Gravity Main Canal", "Welton-Mohawk Canal",
         "Wellton-Mohawk Canal", "Yuma Main Canal", "Imperial Canal", "Palo Verde Canal"]

# Typical mapped widths where OSM has no width tag, metres. Deliberately conservative: the
# All-American is 60-70 m at its widest and far narrower in its lined reaches, so assuming the
# maximum everywhere would inflate the surface and flatter the canal-solar case.
DEFAULT_WIDTH_M = {"canal": 12.0, "ditch": 3.0, "drain": 4.0, "river": 40.0}

ACRE_PER_M2 = 1 / 4046.856


def overpass(q, tries=3):
    for host in OVERPASS:
        for a in range(tries):
            try:
                data = urllib.parse.urlencode({"data": q}).encode()
                r = urllib.request.urlopen(urllib.request.Request(host, data, UA), timeout=600)
                return json.loads(r.read())
            except Exception as e:
                print(f"    {host.split('/')[2]}: {str(e)[:70]}")
                time.sleep(15 * (a + 1))
    return None


def haversine_km(lat1, lon1, lat2, lon2):
    R = 6371.0088
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dp, dl = p2 - p1, np.radians(lon2 - lon1)
    a = np.sin(dp / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return 2 * R * np.arcsin(np.sqrt(a))


def way_length_km(geom):
    if len(geom) < 2:
        return 0.0
    la = np.array([g["lat"] for g in geom])
    lo = np.array([g["lon"] for g in geom])
    return float(haversine_km(la[:-1], lo[:-1], la[1:], lo[1:]).sum())


def main():
    s, w, n, e = BBOX
    q = f"""[out:json][timeout:550];
(
  way["waterway"~"^(canal|ditch|drain)$"]({s},{w},{n},{e});
);
out geom qt;"""
    print("querying OpenStreetMap for the basin canal network (this is a large query) ...")
    d = overpass(q)
    if not d:
        print("Overpass unavailable; nothing written.")
        return

    els = d.get("elements", [])
    print(f"  {len(els):,} mapped waterway segments returned\n")

    by_type, named, total_km, total_m2 = {}, {}, 0.0, 0.0
    widths_tagged = 0
    for el in els:
        g = el.get("geometry") or []
        t = el.get("tags", {})
        wt = t.get("waterway", "canal")
        km = way_length_km(g)
        if km <= 0:
            continue
        wid = t.get("width") or t.get("est_width")
        try:
            width = float(str(wid).split()[0])
            widths_tagged += 1
        except (TypeError, ValueError):
            width = DEFAULT_WIDTH_M.get(wt, 8.0)
        m2 = km * 1000.0 * width
        total_km += km
        total_m2 += m2
        b = by_type.setdefault(wt, dict(km=0.0, m2=0.0, n=0))
        b["km"] += km; b["m2"] += m2; b["n"] += 1
        nm = t.get("name") or ""
        for target in NAMED:
            if target.lower() in nm.lower():
                k = named.setdefault(target, dict(km=0.0, m2=0.0, n=0))
                k["km"] += km; k["m2"] += m2; k["n"] += 1
                break

    print(f"{'waterway type':14} {'segments':>9} {'length km':>11} {'surface acres':>14}")
    for k, v in sorted(by_type.items(), key=lambda kv: -kv[1]["km"]):
        print(f"  {k:12} {v['n']:>9,} {v['km']:>11,.0f} {v['m2']*ACRE_PER_M2:>14,.0f}")
    print(f"  {'TOTAL':12} {len(els):>9,} {total_km:>11,.0f} {total_m2*ACRE_PER_M2:>14,.0f}")
    print(f"\n  width tagged in OSM for {widths_tagged:,} of {len(els):,} segments "
          f"({widths_tagged/max(len(els),1):.0%}); the rest use conservative defaults")

    if named:
        print(f"\n{'named system':28} {'length km':>11} {'surface acres':>14}")
        for k, v in sorted(named.items(), key=lambda kv: -kv[1]["km"]):
            print(f"  {k:26} {v['km']:>11,.0f} {v['m2']*ACRE_PER_M2:>14,.0f}")

    canal_acres = total_m2 * ACRE_PER_M2

    # What is actually at stake, using the same physics as the reservoir side.
    wx = json.loads((OUT / "basin_weather_evap.json").read_text())["reservoirs"]
    model = json.loads((OUT / "fpv_coverage_explorer.json").read_text())
    lower = [k for k in ("Lake Mead", "Lake Mohave", "Lake Havasu") if k in wx]
    evap_ft = float(np.mean([model[k]["params"]["evap_ft"] for k in lower])) if lower else 5.7
    aero = float(np.mean([wx[k]["aerodynamic_share"] for k in lower])) if lower else 0.44

    res_acres = sum(model[k]["params"]["surface_acres"] for k in model if k != "meta")
    canal_evap_af = canal_acres * evap_ft
    res_evap_af = res_acres * evap_ft

    print(f"\n{'':34}{'canals':>14}{'seven reservoirs':>20}")
    print(f"  {'open-water surface, acres':32}{canal_acres:>14,.0f}{res_acres:>20,.0f}")
    print(f"  {'evaporation at stake, AF/yr':32}{canal_evap_af:>14,.0f}{res_evap_af:>20,.0f}")
    print(f"  {'canal share of the pair':32}{canal_acres/(canal_acres+res_acres):>13.1%}")
    print(f"\n  Aerodynamic share of evaporation at the Lower Basin reservoirs: {aero:.0%}.")
    print("  A truss-shaded canal removes radiation and leaves that share largely intact, which")
    print("  is the physical core of Lall's objection and is why shading is not the same as")
    print("  suppressing. A floating cover on still water suppresses both paths.")

    (OUT / "basin_canals.json").write_text(json.dumps(dict(
        meta=dict(source="OpenStreetMap via Overpass", bbox=BBOX,
                  width_note=("OSM tags width on a minority of segments; the rest use "
                              "conservative type defaults, canal 12 m, ditch 3 m, drain 4 m. "
                              "Assuming All-American Canal widths everywhere would inflate the "
                              "surface and flatter the canal-solar case."),
                  physics_note=("Truss-shaded canal solar removes the radiative pathway and "
                                "leaves most of the aerodynamic one open. At these reservoirs "
                                f"the aerodynamic term is {aero:.0%} of Penman evaporation, so "
                                "shading and suppressing are not interchangeable.")),
        totals=dict(segments=len(els), length_km=round(total_km), surface_acres=round(canal_acres),
                    evaporation_af_per_yr=round(canal_evap_af),
                    width_tagged_fraction=round(widths_tagged / max(len(els), 1), 3)),
        by_type={k: dict(segments=v["n"], length_km=round(v["km"]),
                         surface_acres=round(v["m2"] * ACRE_PER_M2)) for k, v in by_type.items()},
        named={k: dict(length_km=round(v["km"]), surface_acres=round(v["m2"] * ACRE_PER_M2))
               for k, v in named.items()},
        comparison=dict(reservoir_surface_acres=round(res_acres),
                        reservoir_evaporation_af_per_yr=round(res_evap_af),
                        canal_share_of_surface=round(canal_acres / (canal_acres + res_acres), 4),
                        evaporation_ft_per_yr_used=round(evap_ft, 2),
                        aerodynamic_share=round(aero, 3)),
    ), indent=1))
    print(f"\nWROTE {OUT/'basin_canals.json'}")


if __name__ == "__main__":
    main()
