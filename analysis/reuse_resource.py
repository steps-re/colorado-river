#!/usr/bin/env python3
"""How much water reuse could actually supply, against what covering reservoirs could.

WHY. The capital page ranks three ways to get water: buy it from an irrigator, make it new through
reuse or desalination, or stop it evaporating. It prices all three. It sizes none of them, which
leaves an unsized option sitting next to a shortage measured in millions of acre-feet, and a reader
cannot tell whether the cheap option is also the big one.

Reuse is the one where that matters most, because it is the middle rung and because the basin has
just been surveyed properly. UCLA's Institute of the Environment and Sustainability and the NRDC
went plant by plant across the seven states for 2022 and found 26% of treated municipal wastewater
is reused: Nevada 85%, Arizona 52%, California 22%, New Mexico 18%, Wyoming 3.3%, Colorado 3.6%,
Utah under 1%. Raising the basin to 40% would free roughly 900,000 acre-feet a year, and to 50%
about 1.3 million.

This puts that beside the number this project actually owns: the water that floating solar could
suppress at the coverage bound the model computes for each reservoir. They are not close, and the
comparison is the clearest statement of the paper's conclusion that exists.

A caveat carried through from the source, because it is unusually severe. The study's authors
describe a data desert. Most states do not systematically track reuse and the researchers phoned
treatment plants one at a time; only California runs an open data portal. These are the best
figures available and they are not a measurement system.

Outputs: outputs/reuse_resource.json
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "outputs"

# UCLA IoES + NRDC, "Can water reuse save the Colorado River?", published 2 April 2025, 2022 data,
# publicly owned treatment works above 1 million gallons per day.
REUSE_PCT = {"Nevada": 85, "Arizona": 52, "California": 22, "New Mexico": 18,
             "Colorado": 3.6, "Wyoming": 3.3, "Utah": 0.9}
BASIN_AVG_PCT = 26
HEADROOM_AF = {40: 900_000, 50: 1_300_000}

# Shortage framing used elsewhere on the site.
SHORTFALL_AF = 3_000_000

# Cost per acre-foot from the project's own ladder and benchmarks.
COST = {"buy conserved water": (325, 700), "reuse or desalination": (2_500, 3_500)}


def main():
    M = json.loads((OUT / "fpv_coverage_explorer.json").read_text())
    U = json.loads((OUT / "fpv_uncertainty.json").read_text())

    print("FLOATING SOLAR: water suppressed at each reservoir's own coverage bound\n")
    print(f"{'reservoir':17} {'bound':>7} {'array MW':>10} {'AF/yr saved':>13} {'$/AF median':>12}")
    total_af = total_mw = 0.0
    rows = []
    for n, r in M.items():
        if n == "meta":
            continue
        knee = r["curtail_knee_pct"]
        row = min(r["rows"], key=lambda x: abs(x["coverage_pct"] - knee))
        af, mw = row["evap_saved_af"], row["gw"] * 1000.0
        total_af += af
        total_mw += mw
        rows.append(dict(reservoir=n, coverage_pct=knee, array_mw=round(mw),
                         evap_saved_af=round(af), usd_per_af_p50=round(U[n]["usd_per_af"]["p50"])))
        print(f"  {n:15} {knee:>6.2f}% {mw:>10,.0f} {af:>13,.0f} {U[n]['usd_per_af']['p50']:>12,.0f}")
    print(f"  {'ALL SEVEN':15} {'':>7} {total_mw:>10,.0f} {total_af:>13,.0f}")

    print("\n\nWATER REUSE: the same question, from the 2022 basin survey\n")
    print(f"{'state':14} {'share of wastewater reused':>27}")
    for s, p in sorted(REUSE_PCT.items(), key=lambda kv: -kv[1]):
        print(f"  {s:12} {p:>26}%")
    print(f"  {'BASIN':12} {BASIN_AVG_PCT:>26}%")
    print()
    for tgt, af in HEADROOM_AF.items():
        print(f"  raising the basin to {tgt}% reuse frees about {af:>9,} AF/yr")

    print("\n\nSIDE BY SIDE\n")
    best = HEADROOM_AF[50]
    print(f"  Floating solar, every reservoir at its own bound   {total_af:>12,.0f} AF/yr")
    print(f"  Reuse, basin raised from 26% to 40%                {HEADROOM_AF[40]:>12,.0f} AF/yr")
    print(f"  Reuse, basin raised from 26% to 50%                {best:>12,.0f} AF/yr")
    print(f"  Shortfall the basin is arguing about               {SHORTFALL_AF:>12,.0f} AF/yr")
    print()
    print(f"  Reuse at 50% is {best/total_af:,.0f}x the water floating solar could suppress,")
    print(f"  and costs roughly {COST['reuse or desalination'][0]/max(min(r['usd_per_af_p50'] for r in rows),1):.0%}"
          f" to {COST['reuse or desalination'][1]/max(min(r['usd_per_af_p50'] for r in rows),1):.0%}"
          " of the cheapest cover per acre-foot.")
    print(f"  Floating solar at every bound covers {total_af/SHORTFALL_AF:.2%} of the shortfall.")

    (OUT / "reuse_resource.json").write_text(json.dumps(dict(
        meta=dict(
            reuse_source=("UCLA Institute of the Environment and Sustainability with the Natural "
                          "Resources Defense Council, 'Can water reuse save the Colorado River?', "
                          "published 2 April 2025, analysing 2022 data from publicly owned "
                          "treatment works above 1 MGD across the seven basin states."),
            reuse_caveat=("The authors describe a data desert. Most states do not systematically "
                          "track reuse and the researchers contacted treatment plants "
                          "individually; only California maintains an open data portal. These are "
                          "the best available figures, not a measurement system, and the "
                          "state-level percentages should be read as survey estimates."),
            fpv_source="This project's own hourly model, at each reservoir's computed coverage bound.",
            comparison_caveat=("The two quantities are not interchangeable. Suppressed evaporation "
                               "stays in the reservoir and has no owner under the Law of the "
                               "River; reused effluent is a supply a utility can contract for. "
                               "The comparison is of scale and cost, not of legal equivalence."),
        ),
        fpv=dict(reservoirs=rows, total_evap_saved_af=round(total_af), total_array_mw=round(total_mw)),
        reuse=dict(state_pct=REUSE_PCT, basin_pct=BASIN_AVG_PCT, headroom_af=HEADROOM_AF),
        shortfall_af=SHORTFALL_AF,
        ratios=dict(reuse50_over_fpv=round(best / total_af, 1),
                    fpv_share_of_shortfall=round(total_af / SHORTFALL_AF, 5)),
    ), indent=1))
    print(f"\nWROTE {OUT/'reuse_resource.json'}")


if __name__ == "__main__":
    main()
