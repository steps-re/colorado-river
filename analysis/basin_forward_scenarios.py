#!/usr/bin/env python3
"""Two things the historical record could not give us: the inflow error bound, and the future.

PART 1, UNGAUGED INFLOW. Adding published bank storage took Lake Powell's water-balance residual
from 1.25 to 3.07 ft/yr against an expected 5.83, so it went from broken to half-closed. What is
left is ungauged inflow and gauging error, and until now that was a hand-wave. USGS publishes
daily discharge at the main tributary gauges, so the gauged fraction of inflow can be measured and
the gap named rather than gestured at.

PART 2, FORWARD SCENARIOS. Every area in this model is historical. Anyone deciding on a
twenty-five year asset wants to know what it looks like at the elevations these reservoirs are
projected to reach, and Reclamation's 24-Month Study publishes exactly that. It publishes it as
PDF only, and lifting numbers out of PDF tables is the kind of step that fails silently.

We do not need to. The hypsometry fitted in fetch_basin_daily.py, V = a(h-h0)^b, gives area at ANY
elevation in closed form, so the model can be evaluated at whatever pool level the question calls
for. That is strictly more useful than one projection scraped from one PDF: it answers minimum
power pool, dead pool, the 2007 shortage tiers, or any elevation a reader supplies.

Outputs: outputs/basin_forward_scenarios.json
"""
import json, urllib.parse, urllib.request
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "outputs"
UA = {"User-Agent": "steps-colorado-river/1.0 (research contact mike@stepsventures.com)"}

# Main gauged tributaries above each reservoir. Not exhaustive by design: the point is to measure
# what IS gauged so the ungauged remainder can be stated as a number.
# Main gauged tributaries ABOVE each reservoir. Station names were checked against the USGS site
# service rather than assumed: the first version of this list counted SAN JUAN NEAR ARCHULETA and
# GUNNISON BELOW BLUE MESA DAM as inflow, and both are release gauges sitting BELOW their dams.
# That produced 115% gauged inflow at Navajo, which is the kind of impossible number that only
# looks like a rounding issue until you read the station name.
GAUGES = {
    "Lake Powell": [("09379500", "San Juan R near Bluff UT"),
                    ("09315000", "Green R at Green River UT"),
                    ("09180500", "Colorado R near Cisco UT")],
    "Flaming Gorge": [("09217000", "Green R near Green River WY")],
    "Blue Mesa": [("09114500", "Gunnison R near Gunnison CO"),
                  ("09124500", "Lake Fork at Gateview CO")],
    "Navajo Reservoir": [("09346400", "San Juan R near Carracas CO")],
}

# Operationally defined elevations. These are the levels the basin argues about, so the model
# should be able to answer at them rather than only at whatever happened historically.
SCENARIOS = {
    "Lake Mead": [("2024 operating mean", None), ("1,075 ft shortage tier 1", 1075.0),
                  ("1,025 ft shortage tier 3", 1025.0), ("950 ft minimum power pool", 950.0),
                  ("895 ft dead pool", 895.0)],
    "Lake Powell": [("2024 operating mean", None), ("3,525 ft target", 3525.0),
                    ("3,490 ft minimum power pool", 3490.0), ("3,370 ft dead pool", 3370.0)],
}


def station_name(site):
    """USGS station name, so a gauge cannot be silently used on the wrong side of a dam."""
    u = f"https://waterservices.usgs.gov/nwis/site/?format=rdb&sites={site}&siteOutput=expanded"
    try:
        r = urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=90).read().decode()
        rows = [l for l in r.split("\n") if l and not l.startswith("#")]
        return dict(zip(rows[0].split("\t"), rows[2].split("\t"))).get("station_nm") if len(rows) > 2 else None
    except Exception:
        return None


def nwis_daily(site, start="2015-01-01", end="2026-08-08"):
    u = ("https://waterservices.usgs.gov/nwis/dv/?format=json&sites=" + site
         + f"&startDT={start}&endDT={end}&parameterCd=00060&siteStatus=all")
    try:
        j = json.loads(urllib.request.urlopen(
            urllib.request.Request(u, headers=UA), timeout=240).read())
        ts = j["value"]["timeSeries"]
        if not ts:
            return {}
        out = {}
        for v in ts[0]["values"][0]["value"]:
            try:
                val = float(v["value"])
            except (TypeError, ValueError):
                continue
            if val > -1e5:
                out[v["dateTime"][:10]] = val
        return out
    except Exception as e:
        print(f"    {site}: {str(e)[:60]}")
        return {}


def area_at(hyp, h):
    """Surface area in acres at pool elevation h, from the fitted hypsometry."""
    a, b, h0 = hyp["a"], hyp["b"], hyp["h0"]
    if h <= h0:
        return 0.0
    return float(a * b * (h - h0) ** (b - 1))


def main():
    bd = json.loads((OUT / "basin_daily.json").read_text())["reservoirs"]
    model = json.loads((OUT / "fpv_coverage_explorer.json").read_text())

    # ---------------- Part 1: how much inflow is actually gauged ----------------
    print("PART 1 -- gauged fraction of reservoir inflow\n")
    print(f"{'reservoir':17} {'Reclamation inflow':>19} {'gauged tributaries':>20} {'gauged %':>9}")
    inflow_rows = {}
    for name, gs in GAUGES.items():
        r = bd.get(name)
        if not r:
            continue
        rec = [v for v in (r["daily"].get("inflow_cfs") or []) if v is not None and np.isfinite(v)]
        if not rec:
            continue
        rec_mean = float(np.mean(rec))
        tot, detail = 0.0, []
        for site, lbl in gs:
            nm = station_name(site)
            if nm and ("BELOW" in nm.upper() or "BLW" in nm.upper()):
                print(f"    SKIP {site}: '{nm}' is a release gauge, not inflow")
                continue
            d = nwis_daily(site)
            if not d:
                detail.append(dict(site=site, label=lbl, mean_cfs=None))
                continue
            m = float(np.mean(list(d.values())))
            tot += m
            detail.append(dict(site=site, label=lbl, mean_cfs=round(m), days=len(d)))
        frac = tot / rec_mean if rec_mean else float("nan")
        inflow_rows[name] = dict(reclamation_inflow_cfs=round(rec_mean),
                                 gauged_tributary_cfs=round(tot),
                                 gauged_fraction=round(frac, 3), gauges=detail)
        print(f"  {name:15} {rec_mean:>19,.0f} {tot:>20,.0f} {frac:>8.0%}")
    print("\n  The shortfall is ungauged: side canyons, small tributaries, groundwater and")
    print("  gauging error, the term left over after bank storage in the water balance.")
    print("  One caveat that limits how far this can be pushed: Reclamation's published inflow is")
    print("  itself partly computed from these same gauges, so a high gauged fraction is closer to")
    print("  a consistency check than to an independent measurement of what is ungauged.")

    # ---------------- Part 2: the model at any pool elevation ----------------
    print("\n\nPART 2 -- surface area and coverage bound at operationally defined elevations\n")
    MW_PER_KM2, ACRE_KM2 = 120.0, 0.00404686
    out_scen = {}
    for name, rows in SCENARIOS.items():
        r = bd.get(name)
        if not r or "hypsometry" not in r["stage_area"]:
            continue
        hyp = r["stage_area"]["hypsometry"]
        now_area = model[name]["params"]["surface_acres"]
        knee = model[name]["curtail_knee_pct"]
        tie = model[name]["params"]["tie_mw"]
        print(f"  {name}   (line {tie:,.0f} MW, current ceiling {knee:.2f}% of "
              f"{now_area:,.0f} acres)")
        print(f"    {'scenario':32} {'elevation':>10} {'area ac':>10} {'MW at ceiling':>14}")
        rows_out = []
        for lbl, h in rows:
            if h is None:
                a, hh = now_area, float(np.median(r["daily"]["elevation_ft"]))
            else:
                a, hh = area_at(hyp, h), h
            mw = knee / 100.0 * a * ACRE_KM2 * MW_PER_KM2
            rows_out.append(dict(scenario=lbl, elevation_ft=round(hh, 1),
                                 area_acres=round(a), mw_at_current_ceiling=round(mw)))
            print(f"    {lbl:32} {hh:>10,.0f} {a:>10,.0f} {mw:>14,.0f}")
        out_scen[name] = dict(hypsometry=hyp, scenarios=rows_out)
        print()
    print("  Read the MW column as what the SAME coverage percentage buys as the lake shrinks,")
    print("  not as a new bound. A falling reservoir also frees line capacity as the plant loses")
    print("  head, and that second effect is not in this table.")

    (OUT / "basin_forward_scenarios.json").write_text(json.dumps(dict(
        meta=dict(
            inflow_source="USGS NWIS daily discharge, parameter 00060",
            scenario_method=("Surface area evaluated from the hypsometry V=a(h-h0)^b fitted in "
                             "fetch_basin_daily.py, so any pool elevation can be answered in "
                             "closed form. Reclamation's 24-Month Study publishes projections as "
                             "PDF only; rather than lift numbers out of PDF tables, which fails "
                             "silently, the model is made elevation-parametric and evaluated at "
                             "the elevations the basin actually argues about."),
            caveat=("Extrapolating the hypsometry far below the observed range is extrapolation. "
                    "Dead-pool figures at Mead and Powell sit well under any level in the record "
                    "and should be read as indicative."),
        ),
        gauged_inflow=inflow_rows, scenarios=out_scen), indent=1))
    print(f"\nWROTE {OUT/'basin_forward_scenarios.json'}")


if __name__ == "__main__":
    main()
