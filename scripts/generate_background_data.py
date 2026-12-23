#!/usr/bin/env python3
"""Phase 2 background data: about 5k executed shipments over 13 weeks (2026-09-21 to 2026-12-20).

Writes seed/background/*.csv (stdlib only, deterministic). The hero seed is untouched: all ids are
prefixed LOAD-BG / TND-BG / FC-BG and every background load is planned before the demo day.

Calibration (exact integer counts, so the computed KPIs land on the UI values):
  carrier acceptance  5040 accepted / 5625 tenders        = 89.6%
  tender on-time      4667 first tenders on time / 5040   = 92.6%
  OTD                 4778 on-time arrivals / 5040        = 94.8%
  on-time dispatch    4717 on-time departures / 5040      = 93.6%
Regional differences come from per-region biases when picking which loads miss; totals stay exact.

Assumptions (all marked illustrative in the docs or derived from the hero seed):
  freight  = max(distance_km * rate, 380); rate = 1850/1090 $/km for 3PL and spot, 1950/1090 for own fleet
             (the docs' assumed hero baseline; 380 is the hero short-haul own-fleet freight)
  weight 634 kg, volume 3.7 m3, 54.8 cases per pallet (hero load LOAD-WE-9014: 27 pallets)
  lane distance for new lanes = haversine * 1.25; standard transit = distance / 54.5 km/h (hero lane)
  grace for OTD and on-time dispatch = 0 min (dim_customer.otif_grace_minutes for the hero customer)
  KPI targets are only the four stated in the docs; warn values are not given so they stay empty.
"""
import csv
import math
import os
import random
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

OUT = os.path.join(os.path.dirname(__file__), "..", "seed", "background")
rng = random.Random(20261221)

N_LOADS = 5040
START, END = date(2026, 9, 21), date(2026, 12, 20)
N_FIRST_REJECT, N_SECOND_REJECT = 540, 45          # rejected tenders = 585 -> 5625 tenders
N_FIRST_LATE_TENDER = 5040 - 4667
N_LATE_DISPATCH = 5040 - 4717
N_LATE_ARRIVAL = 5040 - 4778

SITES = {  # site_id: (lat, lon, tz, region)
    "NL-RTM-F1": (51.9244, 4.4777, "Europe/Amsterdam", "Western Europe"),
    "NL-AMS-W1": (52.3676, 4.9041, "Europe/Amsterdam", "Western Europe"),
    "PL-WAW-CRF1": (52.2297, 21.0122, "Europe/Warsaw", "Central Europe"),
    "GB-LEI-W1": (52.6369, -1.1398, "Europe/London", "Western Europe"),
    "GB-BHX-D1": (52.4862, -1.8904, "Europe/London", "Western Europe"),
    "IN-MUM-W1": (19.076, 72.8777, "Asia/Kolkata", "India"),
    "IN-BLR-D1": (12.9716, 77.5946, "Asia/Kolkata", "India"),
    "IN-PNQ-W1": (18.5204, 73.8567, "Asia/Kolkata", "India"),
    "SA-RUH-W1": (24.7136, 46.6753, "Asia/Riyadh", "MENA"),
    "SA-JED-D1": (21.4858, 39.1925, "Asia/Riyadh", "MENA"),
}
# lane_id, origin, dest, existing distance (hero seed) or None, share of the region's loads
LANES = [
    ("LANE-RTM-WAW", "NL-RTM-F1", "PL-WAW-CRF1", 1090, 0.35),
    ("LANE-RTM-AMS", "NL-RTM-F1", "NL-AMS-W1", 78, 0.25),
    ("LANE-AMS-WAW", "NL-AMS-W1", "PL-WAW-CRF1", None, 0.15),
    ("LANE-LEI-BHX", "GB-LEI-W1", "GB-BHX-D1", None, 0.25),
    ("LANE-MUM-BLR", "IN-MUM-W1", "IN-BLR-D1", None, 0.45),
    ("LANE-PNQ-BLR", "IN-PNQ-W1", "IN-BLR-D1", None, 0.35),
    ("LANE-MUM-PNQ", "IN-MUM-W1", "IN-PNQ-W1", None, 0.20),
    ("LANE-RUH-JED", "SA-RUH-W1", "SA-JED-D1", None, 1.0),
]
REGION_SHARE = {"Western Europe": 0.55, "India": 0.25, "MENA": 0.20}
REGION_BIAS = {"Western Europe": 0.0, "India": 0.04, "MENA": 0.03}  # higher = misses more often

# carrier_id, type, contracted, tender cutoff h, region, target share
CARRIERS = [
    ("CAR-ET-BENELUX", "3PL", True, 24, "Western Europe", 0.4),
    ("CAR-PEP-FLEET-EU", "OWN_FLEET", True, 0, "Western Europe", 0.3),
    ("CAR-TBL", "3PL", True, 24, "Western Europe", 0.2),
    ("CAR-EURO-SPOT", "SPOT", False, 4, "Western Europe", 0.1),
    ("CAR-IN-3PL-A", "3PL", True, 24, "India", 0.5),
    ("CAR-IN-FLEET", "OWN_FLEET", True, 0, "India", 0.3),
    ("CAR-IN-3PL-B", "3PL", True, 24, "India", 0.2),
    ("CAR-MENA-3PL-A", "3PL", True, 24, "MENA", 0.5),
    ("CAR-MENA-FLEET", "OWN_FLEET", True, 0, "MENA", 0.3),
    ("CAR-MENA-3PL-B", "3PL", True, 24, "MENA", 0.2),
]
NEW_CARRIERS = {
    "CAR-IN-3PL-A": "India 3PL A", "CAR-IN-FLEET": "PepsiCo India Fleet", "CAR-IN-3PL-B": "India 3PL B",
    "CAR-MENA-3PL-A": "MENA 3PL A", "CAR-MENA-FLEET": "PepsiCo MENA Fleet", "CAR-MENA-3PL-B": "MENA 3PL B",
}  # CAR-TBL and CAR-EURO-SPOT already exist in the hero dim_carrier
CARRIER = {c[0]: c for c in CARRIERS}
HAS_EQUIPMENT = {"CAR-ET-BENELUX": "EQ-ET-5521", "CAR-PEP-FLEET-EU": "EQ-FLT-0418"}
RATE = {"3PL": 1850 / 1090, "SPOT": 1850 / 1090, "OWN_FLEET": 1950 / 1090}
MIN_FREIGHT = 380
KG_PP, M3_PP, CASES_PP = 634.0, 3.7, 54.8
CAP_P, CAP_KG, CAP_M3 = 30, 24000.0, 110.0


def hav(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (SITES[a][0], SITES[a][1], SITES[b][0], SITES[b][1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))


def iso(dt):
    return dt.replace(microsecond=0).isoformat()


def wchoice(items, weights):
    return rng.choices(items, weights=weights, k=1)[0]


def write(name, header, rows):
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, name + ".csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    print(f"{name}.csv: {len(rows)} rows")


def pick_top(candidates, k, bias_of):
    """Pick exactly k candidates; a higher bias makes a candidate more likely to be picked."""
    scored = sorted(candidates, key=lambda i: rng.random() + bias_of(i), reverse=True)
    return set(scored[:k])


def main():
    lane = {}
    for lid, o, d, dist, share in LANES:
        km = dist if dist else round(hav(o, d) * 1.25)
        lane[lid] = dict(o=o, d=d, km=km, transit=round(km / 54.5, 1), region=SITES[o][3], share=share)

    # ---- skeleton: day, lane, slot
    days = [START + timedelta(n) for n in range((END - START).days + 1)]
    dayw = [{5: 0.6, 6: 0.3}.get(d.weekday(), 1.0) for d in days]
    region_of = [wchoice(list(REGION_SHARE), list(REGION_SHARE.values())) for _ in range(N_LOADS)]
    loads = []
    for i in range(N_LOADS):
        reg = region_of[i]
        lanes = [k for k, v in lane.items() if v["region"] == reg]
        lid = wchoice(lanes, [lane[k]["share"] for k in lanes])
        day = wchoice(days, dayw)
        tz = ZoneInfo(SITES[lane[lid]["o"]][2])
        slot = datetime(day.year, day.month, day.day, rng.randint(6, 20), rng.choice([0, 15, 30, 45]), tzinfo=tz)
        loads.append(dict(region=reg, lane=lid, slot=slot, tz=tz))
    loads.sort(key=lambda x: x["slot"].astimezone(ZoneInfo("UTC")))
    for n, ld in enumerate(loads, 1):
        ld["id"] = f"LOAD-BG-{n:05d}"
        ld["pallets"] = max(14, min(30, round(rng.triangular(15, 30, 27))))
    idx = range(N_LOADS)

    # ---- tenders: carriers, rejections, lateness
    def pool(reg):
        return [c for c in CARRIERS if c[4] == reg]

    first = {}
    for i in idx:
        p = pool(loads[i]["region"])
        first[i] = wchoice([c[0] for c in p], [c[5] for c in p])
    nonfleet = [i for i in idx if CARRIER[first[i]][1] != "OWN_FLEET"]
    rej1 = pick_top(nonfleet, N_FIRST_REJECT, lambda i: REGION_BIAS[loads[i]["region"]] + (0.1 if CARRIER[first[i]][1] == "SPOT" else 0))
    seq = {i: [first[i]] for i in idx}
    for i in rej1:
        p = [c[0] for c in pool(loads[i]["region"]) if c[0] != first[i]]
        seq[i].append(wchoice(p, [CARRIER[c][5] for c in p]))
    rej2 = pick_top([i for i in rej1 if CARRIER[seq[i][1]][1] != "OWN_FLEET"], N_SECOND_REJECT, lambda i: 0)
    for i in rej2:
        p = [c[0] for c in pool(loads[i]["region"]) if c[0] not in seq[i]]
        seq[i].append(wchoice(p, [CARRIER[c][5] for c in p]))
    late_tender = pick_top([i for i in idx if CARRIER[first[i]][3] >= 24], N_FIRST_LATE_TENDER,
                           lambda i: REGION_BIAS[loads[i]["region"]])
    late_dispatch = pick_top(list(idx), N_LATE_DISPATCH, lambda i: REGION_BIAS[loads[i]["region"]])
    late_arrival = pick_top(list(idx), N_LATE_ARRIVAL,
                            lambda i: REGION_BIAS[loads[i]["region"]] + (0.1 if i in late_dispatch else 0))
    replan = pick_top(list(idx), round(0.08 * N_LOADS), lambda i: 0)
    changed = pick_top(list(idx), round(0.15 * N_LOADS), lambda i: 0)  # actual differs from plan

    r_load, r_tender, r_ship, r_cost = [], [], [], []
    for i in idx:
        ld = loads[i]
        L = lane[ld["lane"]]
        slot, tz = ld["slot"], ld["tz"]
        transit = timedelta(hours=L["transit"])
        planned_arrival = slot + transit

        # tenders
        t0 = slot - timedelta(hours=rng.uniform(4, 23.5) if i in late_tender else rng.uniform(30, 60))
        ts, tid = t0, 0
        accepted_ts = None
        for s, cid in enumerate(seq[i], 1):
            c = CARRIER[cid]
            ok = s == len(seq[i])
            lead = timedelta(minutes=rng.uniform(1, 4) if c[1] == "OWN_FLEET" else rng.uniform(3, 25))
            rts = ts + lead
            on_time = (slot - ts) >= timedelta(hours=c[3])
            r_tender.append([f"TND-BG-{i + 1:05d}-{s}", ld["id"], 1, cid, s, iso(ts), iso(rts),
                             "ACCEPTED" if ok else "REJECTED", on_time,
                             round(max(L["km"] * RATE[c[1]], MIN_FREIGHT)), ""])
            if ok:
                accepted_ts, final = rts, cid
            ts = rts + timedelta(minutes=rng.uniform(5, 40))
        c = CARRIER[final]
        freight = round(max(L["km"] * RATE[c[1]], MIN_FREIGHT))
        eq = HAS_EQUIPMENT.get(final, f"EQ-{final}-BG")

        # plan v1
        created = t0 - timedelta(minutes=rng.uniform(10, 60))
        if rng.random() < 0.96:
            planned_creation = created + timedelta(minutes=rng.uniform(0, 120))
        else:
            planned_creation = created - timedelta(minutes=rng.uniform(5, 90))
        locked = accepted_ts + timedelta(minutes=rng.uniform(5, 30))
        p = ld["pallets"]
        kg = round(p * KG_PP * rng.uniform(0.97, 1.03), 1)
        m3 = round(min(CAP_M3, p * M3_PP * rng.uniform(0.98, 1.02)), 3)
        cs = float(round(p * CASES_PP * rng.uniform(0.98, 1.02)))
        drops = 2 if rng.random() < 0.10 else 1
        base = [ld["id"], 1, L["o"], L["d"], final, eq, "", "LOCKED", iso(planned_creation), iso(created), iso(locked),
                iso(slot), iso(planned_arrival), p, cs, kg, m3, "53ft Dry Van", L["km"], freight, drops]
        r_load.append(base)
        final_v, pp, pkg, pm3, pcs = 1, p, kg, m3, cs
        if i in replan:
            final_v = 2
            pp = max(14, min(30, p + rng.choice([-2, -1, 1, 2])))
            pkg = round(pp * KG_PP * rng.uniform(0.97, 1.03), 1)
            pm3 = round(min(CAP_M3, pp * M3_PP * rng.uniform(0.98, 1.02)), 3)
            pcs = float(round(pp * CASES_PP * rng.uniform(0.98, 1.02)))
            v2 = list(base)
            v2[1], v2[9] = 2, iso(locked + timedelta(hours=rng.uniform(1, 6)))
            v2[13:17] = [pp, pcs, pkg, pm3]
            r_load.append(v2)

        # actuals
        if i in changed:
            f = rng.uniform(0.92, 1.04)
            ap, akg, am3, acs = max(1, round(pp * f)), round(pkg * f, 1), round(pm3 * f, 3), float(round(pcs * f))
        else:
            ap, akg, am3, acs = pp, pkg, pm3, pcs
        if i in late_dispatch:
            delay = rng.uniform(5, min(120, max(6, 0.15 * transit.total_seconds() / 60)))
            depart = slot + timedelta(minutes=delay)
        else:
            depart = slot - timedelta(minutes=rng.uniform(0, 20))
        if i in late_arrival:
            arrival = planned_arrival + timedelta(minutes=rng.uniform(10, 180))
        else:
            arrival = planned_arrival - timedelta(minutes=rng.uniform(0, 45))
        pickup = depart - timedelta(minutes=rng.uniform(30, 120))
        pod = arrival + timedelta(minutes=rng.uniform(15, 90))
        manual = rng.choice([1, 2, 3, 4]) if rng.random() < 0.25 else 0
        r_ship.append([ld["id"], final_v, final, "48ft Dry Van" if rng.random() < 0.04 else "53ft Dry Van",
                       ap, acs, akg, am3, L["km"], round(L["km"] * rng.uniform(0, 0.2), 1), drops,
                       iso(pickup), iso(depart), iso(arrival), iso(pod),
                       rng.choice([1, 2, 3]) if final_v == 2 else 0, manual,
                       final_v == 2 or rng.random() < 0.02])
        r_cost.append([f"FC-BG-{i + 1:05d}", ld["id"], final_v, "BASE_FREIGHT", freight, "USD",
                       iso(pod + timedelta(days=1))])

    # ---- dimension additions (appended to the hero dimensions)
    dim_lane = [[k, v["o"], v["d"], v["km"], v["transit"]] for k, v in lane.items() if k not in ("LANE-RTM-WAW", "LANE-RTM-AMS")]
    dim_carrier = [[c[0], NEW_CARRIERS[c[0]], c[1], c[2], c[3], "", c[5]] for c in CARRIERS if c[0] in NEW_CARRIERS]
    dim_equipment = [[f"EQ-{c[0]}-BG", "53ft Dry Van", c[0], f"BG-{c[0]}", CAP_P, CAP_KG, CAP_M3, ""]
                     for c in CARRIERS if c[0] not in HAS_EQUIPMENT]

    write("dim_lane", ["lane_id", "origin_site_id", "dest_site_id", "distance_km", "standard_transit_h"], dim_lane)
    write("dim_carrier", ["carrier_id", "carrier_name", "carrier_type", "is_contracted", "tender_cutoff_hours",
                          "cancellation_fee_usd", "target_share_pct"], dim_carrier)
    write("dim_equipment", ["equipment_id", "equipment_type", "carrier_id", "unit_number", "capacity_pallets",
                            "capacity_weight_kg", "capacity_volume_m3", "home_site_id"], dim_equipment)
    write("fact_load", ["load_id", "plan_version", "origin_site_id", "dest_site_id", "carrier_id", "equipment_id", "driver_id",
                        "plan_status", "planned_load_creation_ts", "load_created_ts", "plan_locked_ts", "planned_slot_ts",
                        "planned_arrival_ts", "planned_pallets", "planned_cases", "planned_weight_kg", "planned_volume_m3",
                        "planned_equipment_type", "distance_km", "planned_freight_usd", "drop_count"], r_load)
    write("fact_tender", ["tender_id", "load_id", "plan_version", "carrier_id", "tender_seq", "tender_ts", "response_ts",
                          "response", "on_time", "rate_usd", "cancellation_fee_usd"], r_tender)
    write("fact_shipment_actual", ["load_id", "final_plan_version", "carrier_id", "actual_equipment_type", "actual_pallets",
                                   "actual_cases", "actual_weight_kg", "actual_volume_m3", "loaded_km", "empty_km",
                                   "drop_locations", "actual_pickup_ts", "actual_depart_ts", "actual_arrival_ts", "pod_ts",
                                   "load_changes_after_freeze", "manual_touch_count", "rework_flag"], r_ship)
    write("fact_freight_cost", ["cost_id", "load_id", "plan_version", "cost_type", "amount_usd", "currency_note", "posted_ts"], r_cost)
    targets = [[kpi, reg, val, ""] for kpi, val in ((4, 93.0), (3, 94.0), (40, 96.0), (41, 95.0))
               for reg in ("All", "Western Europe", "India", "MENA")]
    write("gold_kpi_target", ["kpi_no", "region", "target_value", "warn_value"], targets)


if __name__ == "__main__":
    main()
