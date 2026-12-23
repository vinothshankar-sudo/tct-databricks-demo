"""Builds seed/pre_state/gold_kpi_catalog.csv from the MandalaAI KPI Word document.

Needs python-docx.  Usage: python build_kpi_catalog.py "<path to KPI docx>"
Adds: unit, direction, demo tile flag, and the UC columns each KPI is computed from (our mapping, to be confirmed).
Rows 40-42 are KPIs the live demo shows but the 39-KPI catalogue does not define.
"""
import csv
import sys
from pathlib import Path

import docx

SRC = sys.argv[1] if len(sys.argv) > 1 else (
    "/Users/vinoth/Downloads/Transport_Control_Tower/SC-MandalaAI - Key Performance Indicators-301126-032911 (1).docx")
OUT = Path(__file__).resolve().parent.parent / "seed" / "pre_state" / "gold_kpi_catalog.csv"

# kpi_no: (unit, direction, demo_tile, computed_from)
META = {
    1: ("%", "higher", "Truck utilization", "fact_shipment_actual.actual_weight_kg/actual_volume_m3 vs dim_equipment capacity; max of the two"),
    2: ("$/mi", "lower", "", "fact_freight_cost.amount_usd / ((loaded_km + empty_km) * 0.621371)"),
    3: ("%", "higher", "Tender on-time performance", "fact_tender.on_time (tender_seq = first tender)"),
    4: ("%", "higher", "Carrier acceptance", "fact_tender.response = 'ACCEPTED' / all tenders"),
    5: ("m3", "higher", "", "avg fact_shipment_actual.actual_volume_m3 per load"),
    6: ("kg", "higher", "", "avg fact_shipment_actual.actual_weight_kg per load"),
    7: ("pallets", "higher", "", "avg fact_shipment_actual.actual_pallets per load"),
    8: ("%", "higher", "", "fact_tender tender_seq = 1 and response = 'ACCEPTED' / loads tendered"),
    9: ("$/kg-km", "lower", "", "fact_freight_cost / (actual_weight_kg * distance_km)"),
    10: ("$/m3-km", "lower", "", "fact_freight_cost / (actual_volume_m3 * distance_km)"),
    11: ("$/pallet-km", "lower", "", "fact_freight_cost / (actual_pallets * distance_km)"),
    12: ("%", "lower", "Partial truckload", "loads with utilization below threshold (default 80%) / loads shipped"),
    13: ("count", "lower", "", "loads with utilization below threshold"),
    14: ("count", "neutral", "", "avg fact_shipment_actual.drop_locations"),
    15: ("%", "neutral", "", "fact_load.planned_equipment_type / actual_equipment_type split"),
    16: ("count", "lower", "", "fact_shipment_actual.load_changes_after_freeze / loads"),
    17: ("%", "lower", "", "fact_shipment_actual.manual_touch_count > 0 / loads"),
    18: ("%", "higher", "", "fact_load.load_created_ts <= planned_load_creation_ts"),
    19: ("%", "higher", "", "fact_load.planned_cases = fact_shipment_actual.actual_cases"),
    20: ("%", "higher", "", "dim_carrier.is_contracted on fact_load.carrier_id"),
    21: ("%", "neutral", "", "actual carrier share / dim_carrier.target_share_pct"),
    22: ("%", "lower", "", "fact_shipment_actual.rework_flag"),
    23: ("%", "higher", "Loads planned vs executed", "fact_shipment_actual actual volume / fact_load planned volume (final plan_version)"),
    24: ("h", "lower", "", "fact_shipment_actual.actual_pickup_ts - fact_order.created_ts"),
    25: ("h", "lower", "", "fact_shipment_actual.pod_ts - fact_order.created_ts"),
    26: ("pieces", "neutral", "", "fact_order_line.cases * dim_sku.pieces_per_case / pallets"),
    27: ("min", "lower", "", "fact_tender.response_ts - tender_ts for accepted tenders"),
    28: ("count", "lower", "", "actual weight or volume above dim_equipment capacity"),
    29: ("%", "higher", "", "fact_order.created_ts <= planning_cutoff_ts"),
    30: ("count", "lower", "", "fact_order.created_ts > planning_cutoff_ts"),
    31: ("%", "lower", "", "(sum actual - sum planned weight) / sum planned weight by lane"),
    32: ("%", "higher", "", "planned weight = actual weight per shipment"),
    33: ("%", "higher", "", "planned volume = actual volume per shipment"),
    34: ("%", "higher", "", "same as #19 (duplicate in the catalogue)"),
    35: ("%", "lower", "", "(actual - planned weight) / planned weight per shipment"),
    36: ("%", "lower", "", "(actual - planned volume) / planned volume per shipment"),
    37: ("%", "lower", "", "(actual - planned cases) / planned cases per shipment"),
    38: ("%", "higher", "", "#29 x first-pass load acceptance (fact_tender seq 1) x #4"),
    39: ("%", "higher", "", "fact_load.planned_equipment_type = fact_shipment_actual.actual_equipment_type"),
}
EXTRA = [
    (40, "On-time delivery (OTD)", "Delivery at the customer within the appointment window", "(Loads with arrival <= planned arrival + grace) / loads delivered",
     "ONE Network", "%", "higher", "On-time delivery", "fact_shipment_actual.actual_arrival_ts <= fact_load.planned_arrival_ts + grace"),
    (41, "On-time dispatch", "Truck leaves the origin within the planned slot", "(Loads departed <= planned slot + grace) / loads departed",
     "ONE Network", "%", "higher", "On-time dispatch", "fact_shipment_actual.actual_depart_ts <= fact_load.planned_slot_ts + grace"),
    (42, "Carrier dwell time", "Hours a carrier waits to load or unload", "Avg (E9 load end - E7 check-in) in hours",
     "SAP", "h", "lower", "Dwell time", "fact_track_event E7 -> E9 (and E13 -> E15 at destination)"),
]

d = docx.Document(SRC)
rows = [[c.text.strip() for c in r.cells] for r in d.tables[0].rows][1:]
assert len(rows) == 39, len(rows)

OUT.parent.mkdir(parents=True, exist_ok=True)
with open(OUT, "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["kpi_no", "kpi_name", "definition", "formula", "source_system", "unit", "direction", "demo_tile", "computed_from", "origin"])
    for r in rows:
        n = int(r[0])
        unit, direction, tile, comp = META[n]
        w.writerow([n, r[1], r[2], r[3], r[4], unit, direction, tile, comp, "MandalaAI catalogue"])
    for n, name, definition, formula, src, unit, direction, tile, comp in EXTRA:
        w.writerow([n, name, definition, formula, src, unit, direction, tile, comp, "Demo extension (not in 39-KPI catalogue)"])
print(f"wrote {OUT} with {len(rows) + len(EXTRA)} KPIs")
