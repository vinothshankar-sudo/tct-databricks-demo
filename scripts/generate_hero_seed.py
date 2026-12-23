"""Generates the Carrefour / Doritos hero-scenario seed for the TCT live demo.

Output (CSV, one file per table):
  seed/pre_state/        state at 00:00 on DEMO_DATE, before any agent runs (load this on every demo reset)
  seed/golden_run/       what the agents should write for the approved path (also the offline fallback)
  seed/golden_run_override/  what is written if the manager overrides instead of approving

Usage: python generate_hero_seed.py [YYYY-MM-DD]   (default demo date 2026-12-21)
All timestamps are Central European Time (UTC+01:00 in December).
"""
import csv
import math
import sys
from datetime import date, timedelta
from pathlib import Path

DEMO = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date(2026, 12, 21)
OUT = Path(__file__).resolve().parent.parent / "seed"


def ts(day_offset, hhmm, sec="00"):
    d = DEMO + timedelta(days=day_offset)
    return f"{d.isoformat()}T{hhmm}:{sec}+01:00"


def write(folder, table, header, rows):
    p = OUT / folder
    p.mkdir(parents=True, exist_ok=True)
    with open(p / f"{table}.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        for r in rows:
            assert len(r) == len(header), (table, r)
            w.writerow(["" if v is None else v for v in r])


# ---------------------------------------------------------------- reference data
SITES = [
    ("NL-RTM-F1", "Rotterdam Factory & Warehouse", "plant_wh", "Rotterdam", "NL", "Western Europe", 51.9244, 4.4777, "Europe/Amsterdam", "PepsiCo"),
    ("NL-AMS-W1", "Amsterdam Warehouse", "dc", "Amsterdam", "NL", "Western Europe", 52.3676, 4.9041, "Europe/Amsterdam", "PepsiCo"),
    ("PL-WAW-CRF1", "Carrefour Warsaw Warehouse", "customer_dc", "Warsaw", "PL", "Central Europe", 52.2297, 21.0122, "Europe/Warsaw", "Carrefour"),
    ("GB-LEI-W1", "Leicester Warehouse", "plant_wh", "Leicester", "GB", "Western Europe", 52.6369, -1.1398, "Europe/London", "PepsiCo"),
    ("GB-BHX-D1", "Birmingham DC", "dc", "Birmingham", "GB", "Western Europe", 52.4862, -1.8904, "Europe/London", "PepsiCo"),
    ("IN-MUM-W1", "Mumbai Warehouse", "plant_wh", "Mumbai", "IN", "India", 19.0760, 72.8777, "Asia/Kolkata", "PepsiCo"),
    ("IN-BLR-D1", "Bengaluru DC", "dc", "Bengaluru", "IN", "India", 12.9716, 77.5946, "Asia/Kolkata", "PepsiCo"),
    ("IN-PNQ-W1", "Pune Warehouse", "plant_wh", "Pune", "IN", "India", 18.5204, 73.8567, "Asia/Kolkata", "PepsiCo"),
    ("SA-RUH-W1", "Riyadh Warehouse", "plant_wh", "Riyadh", "SA", "MENA", 24.7136, 46.6753, "Asia/Riyadh", "PepsiCo"),
    ("SA-JED-D1", "Jeddah DC", "dc", "Jeddah", "SA", "MENA", 21.4858, 39.1925, "Asia/Riyadh", "PepsiCo"),
]
write("pre_state", "dim_site",
      ["site_id", "site_name", "site_type", "city", "country", "region", "lat", "lon", "timezone", "owner"], SITES)

CUSTOMERS = [("CUST-CRF-PL", "Carrefour Warsaw", "PL", "PL-WAW-CRF1", "A. Nowak", "a.nowak@carrefour-demo.example",
              "customer.service@pepsico-demo.example", 2200, 0, "OTIF fine per late or short delivery")]
write("pre_state", "dim_customer",
      ["customer_id", "customer_name", "country", "primary_ship_to_site_id", "account_owner_name", "account_owner_email",
       "pepsico_cs_email", "otif_fine_usd", "otif_grace_minutes", "otif_policy_note"], CUSTOMERS)

# per-case attributes drive pallets / weight / volume, so the 61% and 91% utilisation are computed, not typed
SKUS = [
    ("SKU-LAYS-CLS-130", "Lay's Classic 130g", "Lay's", "Salty snacks", False, False, 60, 12, 10.5, 0.0620),
    ("SKU-LAYS-PAP-130", "Lay's Paprika 130g", "Lay's", "Salty snacks", False, False, 60, 12, 10.5, 0.0620),
    ("SKU-DOR-NCH-100", "Doritos Nacho Cheese 100g", "Doritos", "Salty snacks", False, False, 65, 20, 10.0, 0.0572),
    ("SKU-DOR-NCH-PROMO", "Doritos Nacho Promo Pac", "Doritos", "Salty snacks", True, False, 42.5, 24, 15.0, 0.0868),
    ("SKU-LAYS-CLS-OLD", "Lay's Classic 130g (legacy pack)", "Lay's", "Salty snacks", False, True, 60, 12, 10.5, 0.0620),
]
write("pre_state", "dim_sku",
      ["sku_id", "sku_name", "brand", "category", "is_promo", "is_obsolete", "cases_per_pallet", "pieces_per_case", "case_weight_kg", "case_volume_m3"], SKUS)
sku = {s[0]: s for s in SKUS}

CARRIERS = [
    ("CAR-ET-BENELUX", "EuroTrans Benelux", "3PL", True, 24, 500, 0.40),
    ("CAR-PEP-FLEET-EU", "PepsiCo Europe Fleet", "OWN_FLEET", True, 0, 0, 0.30),
    ("CAR-TBL", "Trans-Baltic Logistics", "3PL", True, 24, 450, 0.20),
    ("CAR-EURO-SPOT", "Euro Spot Freight", "SPOT", False, 4, 0, 0.10),
]
write("pre_state", "dim_carrier",
      ["carrier_id", "carrier_name", "carrier_type", "is_contracted", "tender_cutoff_hours", "cancellation_fee_usd", "target_share_pct"],
      CARRIERS)

CAP_PALLETS, CAP_KG, CAP_M3 = 30, 24000, 110.0
EQUIP = [
    ("EQ-ET-5521", "53ft Dry Van", "CAR-ET-BENELUX", "ET-5521", CAP_PALLETS, CAP_KG, CAP_M3, "NL-RTM-F1"),
    ("EQ-FLT-0418", "53ft Dry Van", "CAR-PEP-FLEET-EU", "FLT-NL-0418", CAP_PALLETS, CAP_KG, CAP_M3, "NL-RTM-F1"),
]
write("pre_state", "dim_equipment",
      ["equipment_id", "equipment_type", "carrier_id", "unit_number", "capacity_pallets", "capacity_weight_kg", "capacity_volume_m3", "home_site_id"],
      EQUIP)

DRIVERS = [
    ("DRV-MK-0412", "M. Kowalski", "CAR-PEP-FLEET-EU", "NL-RTM-F1", "+31-6-5550-0412"),
    ("DRV-ET-0877", "J. de Vries", "CAR-ET-BENELUX", "NL-RTM-F1", "+31-6-5550-0877"),
]
write("pre_state", "dim_driver", ["driver_id", "driver_name", "carrier_id", "home_site_id", "phone"], DRIVERS)

LANES = [("LANE-RTM-WAW", "NL-RTM-F1", "PL-WAW-CRF1", 1090, 20.0), ("LANE-RTM-AMS", "NL-RTM-F1", "NL-AMS-W1", 78, 1.5)]
write("pre_state", "dim_lane", ["lane_id", "origin_site_id", "dest_site_id", "distance_km", "standard_transit_h"], LANES)

# Guardrail wording and limits are illustrative; confirm with the business (see open items in TCT_Data_Model.md)
GUARDRAILS = [
    ("GR-1", "Proactive ETA notification", "eta_slip", 0, 0, "Notify DC receiving and customer 30-45 min ahead", True),
    ("GR-2", "Auto re-tender within routing guide", "tender_rejected", 0, 150, "Contracted carrier only, cost delta <= $150", True),
    ("GR-3", "Same-lane load consolidation", "low_utilization", 1, 2000, "Both delivery windows still met", True),
    ("GR-4", "Own-fleet swap replacing a 3PL load", "late_promo_gap", 2, 1500, "Net benefit > 0; customer delay within accepted window; donor STO has no shortage", True),
    ("GR-5", "Backup carrier from routing guide", "carrier_cancelled", 2, 5000, "Manager approves spot premium", True),
]
write("pre_state", "dim_guardrail",
      ["guardrail_id", "guardrail_name", "alert_type", "approval_tier", "cost_limit_usd", "condition_text", "is_active"], GUARDRAILS)

TRACK = [
    (1, "E1", "Order", "Scheduling", "SAP"), (2, "E2", "Delivery", "Scheduling", "SAP"),
    (3, "E3", "Load", "Scheduling", "ONE Network"), (4, "E4", "Tender requested", "Scheduling", "ONE Network"),
    (5, "E5", "Tender accepted", "Scheduling", "ONE Network"), (6, "E6", "Shipment create", "Execution", "SAP"),
    (7, "E7", "Check-in", "Execution", "SAP"), (8, "E8", "Load start", "Execution", "SAP"),
    (9, "E9", "Load end", "Execution", "SAP"), (10, "E10", "Shipment done", "Execution", "SAP"),
    (11, "E11", "Shipment start", "Execution", "SAP"), (12, "E12", "In transit", "Execution", "ONE Network"),
    (13, "E13", "Arrival", "Execution", "ONE Network"), (14, "E14", "Proof of delivery", "Execution", "ONE Network"),
    (15, "E15", "Depart", "Execution", "ONE Network"), (16, "E16", "Shipment end", "Execution", "ONE Network"),
]
write("pre_state", "dim_track_event", ["event_seq", "event_code", "event_name", "stage", "source_system"], TRACK)

# ---------------------------------------------------------------- hero orders and lines
BASE_LINES = [("SKU-LAYS-CLS-130", 480), ("SKU-LAYS-PAP-130", 360), ("SKU-DOR-NCH-100", 260)]
PROMO_LINES = [("SKU-DOR-NCH-PROMO", 380)]
ORD_BASE, ORD_PROMO = "ORD-4500231870", "ORD-4500232055"
DLV_BASE, DLV_PROMO = "DLV-8000551201", "DLV-8000551288"
LOAD = "LOAD-WE-9014"


def line_calc(sku_id, cases):
    s = sku[sku_id]
    return (math.ceil(cases / s[6]), round(cases * s[8], 1), round(cases * s[9], 3))


order_lines = []
for oid, lines in ((ORD_BASE, BASE_LINES), (ORD_PROMO, PROMO_LINES)):
    for i, (sid, cases) in enumerate(lines, 1):
        p, w, v = line_calc(sid, cases)
        order_lines.append((oid, i, sid, cases, p, w, v))
write("pre_state", "fact_order_line",
      ["order_id", "line_no", "sku_id", "cases", "pallets", "weight_kg", "volume_m3"], order_lines)

write("pre_state", "fact_order",
      ["order_id", "customer_id", "ship_to_site_id", "origin_site_id", "order_type", "is_promo", "created_ts", "planning_cutoff_ts",
       "requested_delivery_ts", "source_system", "status"],
      [(ORD_BASE, "CUST-CRF-PL", "PL-WAW-CRF1", "NL-RTM-F1", "STANDARD", False, ts(-3, "09:10"), ts(-3, "18:00"), ts(1, "11:00"), "SAP", "PLANNED"),
       (ORD_PROMO, "CUST-CRF-PL", "PL-WAW-CRF1", "NL-RTM-F1", "PROMO", True, ts(-3, "16:22"), ts(-3, "18:00"), ts(1, "11:00"), "SAP", "PLANNED")])

# UI shows factory dispatch 15:00 -> 17:00 and the 3PL slot at 15:00
base_tot = [sum(x[i] for x in order_lines if x[0] == ORD_BASE) for i in (3, 4, 5, 6)]
promo_tot = [sum(x[i] for x in order_lines if x[0] == ORD_PROMO) for i in (3, 4, 5, 6)]
write("pre_state", "fact_delivery",
      ["delivery_id", "order_id", "origin_site_id", "ship_to_site_id", "factory_dispatch_original_ts", "factory_dispatch_current_ts", "status"],
      [(DLV_BASE, ORD_BASE, "NL-RTM-F1", "PL-WAW-CRF1", ts(0, "12:00"), ts(0, "12:00"), "READY_TO_LOAD"),
       (DLV_PROMO, ORD_PROMO, "NL-RTM-F1", "PL-WAW-CRF1", ts(0, "15:00"), ts(0, "15:00"), "IN_PRODUCTION")])

# applied by the 'factory delay' trigger button in the live demo; kept out of pre_state tables so the demo can inject it
write("golden_run", "fact_delivery_plan_change",
      ["change_id", "delivery_id", "received_ts", "field_name", "old_value", "new_value", "source_system", "reason", "after_plan_freeze"],
      [("CHG-0001", DLV_PROMO, ts(0, "00:09"), "factory_dispatch_ts", ts(0, "15:00"), ts(0, "17:00"), "SAP IDoc",
        "Packing line delayed; promo packs ready 17:00", True)])

# ---------------------------------------------------------------- the 3PL load (plan v1, locked 00:00)
tot_pallets = base_tot[1] + promo_tot[1]
tot_cases = base_tot[0] + promo_tot[0]
tot_kg = round(base_tot[2] + promo_tot[2], 1)
tot_m3 = round(base_tot[3] + promo_tot[3], 3)
util_base = max(base_tot[2] / CAP_KG, base_tot[3] / CAP_M3) * 100
util_full = max(tot_kg / CAP_KG, tot_m3 / CAP_M3) * 100

LOAD_HDR = ["load_id", "plan_version", "origin_site_id", "dest_site_id", "carrier_id", "equipment_id", "driver_id", "plan_status",
            "planned_load_creation_ts", "load_created_ts", "plan_locked_ts", "planned_slot_ts", "planned_arrival_ts", "planned_pallets", "planned_cases",
            "planned_weight_kg", "planned_volume_m3", "planned_equipment_type", "distance_km", "planned_freight_usd", "drop_count"]
load_v1 = (LOAD, 1, "NL-RTM-F1", "PL-WAW-CRF1", "CAR-ET-BENELUX", "EQ-ET-5521", "DRV-ET-0877", "LOCKED",
           ts(-1, "23:45"), ts(-1, "23:40"), ts(0, "00:00"), ts(0, "15:00"), ts(1, "11:00"), tot_pallets, tot_cases, tot_kg, tot_m3, "53ft Dry Van",
           1090, 1850, 1)
other_loads = [
    ("LOAD-WE-9031", 1, "NL-RTM-F1", "PL-WAW-CRF1", "CAR-ET-BENELUX", "EQ-ET-5521", None, "TENDERED",
     ts(0, "09:00"), ts(0, "08:00"), None, ts(1, "15:00"), ts(2, "11:00"), 19, 1050, 11900.0, 70.5, "53ft Dry Van", 1090, 1850, 1),
    ("LOAD-WE-9022", 1, "NL-RTM-F1", "NL-AMS-W1", "CAR-PEP-FLEET-EU", "EQ-FLT-0418", "DRV-MK-0412", "LOCKED",
     ts(-1, "23:45"), ts(-1, "23:40"), ts(0, "00:00"), ts(0, "16:00"), ts(0, "18:00"), 20, 1200, 12600.0, 74.4, "53ft Dry Van", 78, 380, 1),
]
write("pre_state", "fact_load", LOAD_HDR, [load_v1] + other_loads)
write("pre_state", "fact_load_delivery",
      ["load_id", "plan_version", "delivery_id", "cases", "pallets", "weight_kg", "volume_m3"],
      [(LOAD, 1, DLV_BASE, *base_tot), (LOAD, 1, DLV_PROMO, *promo_tot)])

write("pre_state", "fact_tender",
      ["tender_id", "load_id", "plan_version", "carrier_id", "tender_seq", "tender_ts", "response_ts", "response", "on_time", "rate_usd", "cancellation_fee_usd"],
      [("TND-9014-1", LOAD, 1, "CAR-ET-BENELUX", 1, ts(-1, "23:45"), ts(-1, "23:52"), "ACCEPTED", True, 1850, None)])

write("pre_state", "fact_track_event",
      ["event_id", "order_id", "load_id", "event_code", "event_ts", "planned_ts", "source_system", "is_late", "note"],
      [("TE-0001", ORD_BASE, None, "E1", ts(-3, "09:10"), ts(-3, "09:10"), "SAP", False, None),
       ("TE-0002", ORD_PROMO, None, "E1", ts(-3, "16:22"), ts(-3, "16:22"), "SAP", False, "Last-minute promotion-based order"),
       ("TE-0003", ORD_BASE, LOAD, "E2", ts(-2, "10:05"), ts(-2, "10:05"), "SAP", False, None),
       ("TE-0004", ORD_PROMO, LOAD, "E2", ts(-3, "16:40"), ts(-3, "16:40"), "SAP", False, None),
       ("TE-0005", None, LOAD, "E3", ts(-1, "23:40"), ts(-1, "23:40"), "ONE Network", False, "Load built; TMS plan locked 00:00"),
       ("TE-0006", None, LOAD, "E4", ts(-1, "23:45"), ts(-1, "23:45"), "ONE Network", False, "Tendered to EuroTrans Benelux"),
       ("TE-0007", None, LOAD, "E5", ts(-1, "23:52"), ts(-1, "23:52"), "ONE Network", False, "Accepted by EuroTrans Benelux")])

write("pre_state", "fact_yard_slot",
      ["slot_id", "site_id", "yard_zone", "dock_door", "slot_start_ts", "slot_end_ts", "status", "booked_load_id"],
      [("SLOT-RTM-A3-1500", "NL-RTM-F1", "Yard A", "A3", ts(0, "15:00"), ts(0, "17:00"), "BOOKED", LOAD),
       ("SLOT-RTM-B7-1700", "NL-RTM-F1", "Yard B", "B7", ts(0, "17:00"), ts(0, "19:00"), "AVAILABLE", None),
       ("SLOT-RTM-A3-1600", "NL-RTM-F1", "Yard A", "A3", ts(0, "17:00"), ts(0, "19:00"), "BOOKED", "LOAD-WE-9022")])

write("pre_state", "fact_stock_transfer",
      ["sto_id", "load_id", "from_site_id", "to_site_id", "sku_id", "cases", "reason", "priority", "max_delay_days", "planned_ts", "status"],
      [("STO-4600078812", "LOAD-WE-9022", "NL-RTM-F1", "NL-AMS-W1", "SKU-LAYS-CLS-OLD", 1200, "OBSOLESCENCE", "LOW", 3, ts(0, "16:00"), "PLANNED")])

write("pre_state", "fact_inventory_position",
      ["site_id", "sku_id", "as_of_ts", "on_hand_cases", "days_of_cover", "shortage_flag", "note"],
      [("NL-AMS-W1", "SKU-LAYS-CLS-130", ts(0, "00:00"), 6200, 11.0, False, "Zero shortage for up to 3 days if transfer is delayed"),
       ("NL-AMS-W1", "SKU-LAYS-CLS-OLD", ts(0, "00:00"), 2400, 30.0, False, "Legacy pack, transfer triggered by obsolescence request"),
       ("PL-WAW-CRF1", "SKU-DOR-NCH-PROMO", ts(0, "00:00"), 0, 0.0, False, "Promo launches D+1 09:00; stock must arrive before launch")])

write("pre_state", "fact_driver_availability",
      ["driver_id", "as_of_ts", "available_from_ts", "available_until_ts", "hos_remaining_h", "status"],
      [("DRV-MK-0412", ts(0, "00:00"), ts(0, "06:00"), ts(1, "20:00"), 10.5, "FREE_AFTER_STO"),
       ("DRV-ET-0877", ts(0, "00:00"), ts(0, "13:00"), ts(1, "20:00"), 9.0, "ASSIGNED")])

write("pre_state", "fact_route_condition",
      ["route_id", "origin_site_id", "dest_site_id", "as_of_ts", "weather_status", "traffic_index", "note"],
      [("RC-RTM-WAW-0021", "NL-RTM-F1", "PL-WAW-CRF1", ts(0, "00:21"), "NORMAL", 1.00, "No weather alarm; traffic forecast normal"),
       ("RC-MUM-BLR-0000", "IN-MUM-W1", "IN-BLR-D1", ts(0, "00:00"), "MONSOON_RAIN", 1.25, "Heavy rain on route")])

write("pre_state", "fact_freight_cost",
      ["cost_id", "load_id", "plan_version", "cost_type", "amount_usd", "currency_note", "posted_ts"],
      [("FC-9014-1", LOAD, 1, "BASE_FREIGHT", 1850, "USD", ts(-1, "23:52"))])

# ---------------------------------------------------------------- pre-existing alerts, history, value realised
ALERT_HDR = ["alert_id", "load_id", "alert_type", "severity", "region", "origin_name", "destination_name", "headline", "detail",
             "exposure_usd", "otif_fine_usd", "lost_sales_usd", "track_event_code", "owner_role", "approval_tier", "guardrail_id",
             "detected_ts", "resolved_ts", "status"]
write("pre_state", "agentic_alert", ALERT_HDR, [
    ("EX-105", None, "eta_slip", "critical", "India", "Mumbai", "Bengaluru", "Monsoon rain slowing truck, ETA +45 min",
     "E12 in transit; delivery 20:00 IST", 3420, None, None, "E12", "Coordinator", 1, "GR-1", ts(-1, "20:00"), None, "OPEN"),
    ("EX-107", None, "pod_short", "warn", "MENA", "Riyadh", "Jeddah", "42 Lay's cases short on ePOD (2,248 of 2,290)",
     "E14 proof of delivery; dock 14:00 AST", 1680, None, None, "E14", "Coordinator", 1, None, ts(-1, "21:30"), None, "OPEN"),
    ("EX-102", None, "carrier_cancelled", "critical", "India", "Pune", "Mumbai",
     "Primary carrier cancelled, +28% spot rate risk", "Manager approved a backup carrier from the route guide (GR-5)",
     4280, None, None, "E5", "Manager", 2, "GR-5", ts(-1, "22:00"), ts(-1, "22:40"), "RESOLVED"),
    ("EX-098", None, "low_utilization", "warn", "Western Europe", "Leicester", "Birmingham", "Partial load at 58%",
     "Agent consolidated with a same-lane load; coordinator approved (GR-3)", 1950, None, None, "E3", "Coordinator", 1, "GR-3",
     ts(-1, "17:00"), ts(-1, "17:30"), "RESOLVED"),
    ("EX-094", None, "eta_slip", "warn", "MENA", "Dubai", "Abu Dhabi", "ETA slip auto-notified", "Closed this week",
     1700, None, None, "E12", "Agent", 0, "GR-1", ts(-2, "11:00"), ts(-2, "11:05"), "RESOLVED"),
    ("EX-091", None, "tender_rejected", "warn", "Western Europe", "Frankfurt", "Lyon", "Re-tendered to next carrier",
     "Closed this week", 2150, None, None, "E4", "Agent", 0, "GR-2", ts(-3, "09:00"), ts(-3, "09:10"), "RESOLVED"),
])
VAL_HDR = ["alert_id", "saving_usd", "avoided_lost_sales_usd", "calculated_ts", "basis"]
pre_value = [("EX-102", 4280, 0, ts(-1, "22:40"), "Avoided spot premium and OTIF fine"),
             ("EX-098", 1950, 0, ts(-1, "17:30"), "Truck saved by consolidation"),
             ("EX-094", 1700, 0, ts(-2, "11:05"), "Detention avoided"),
             ("EX-091", 2150, 0, ts(-3, "09:10"), "Premium avoided")]
write("pre_state", "agentic_value_realized", VAL_HDR, pre_value)
assert sum(v[1] for v in pre_value) == 10080  # matches 'Value protected, week to date' in the UI

# ---------------------------------------------------------------- golden run: EX-101
OTIF, LOST, CANCEL, FLEET_DELTA = 2200, 1640, 500, 100
write("golden_run", "agentic_alert", ALERT_HDR, [
    ("EX-101", LOAD, "late_promo_gap", "critical", "Western Europe", "Rotterdam", "Carrefour Warsaw",
     "Late promo: factory 15:00 -> 17:00, truck 61% full", "380 Doritos Nacho Promo Pac cases would be left on the dock",
     OTIF + LOST, OTIF, LOST, "E3", "Coordinator", 2, "GR-4", ts(0, "00:18"), ts(0, "00:26"), "RESOLVED")])
assert OTIF + LOST == 3840

write("golden_run", "agentic_rca_finding",
      ["alert_id", "rank", "finding_type", "title", "detail", "signal_source"],
      [("EX-101", 1, "PRIMARY", "Factory delay shared after midnight",
        "380 promo cases moved 15:00 -> 17:00 after the TMS plan freeze", "SAP trace"),
       ("EX-101", 2, "CONTRIBUTING", "3PL cut-off has passed",
        "EuroTrans cannot move the 15:00 truck same-day; cancelling costs $500", "ONE Network trace"),
       ("EX-101", 3, "CONSTRAINT", "No spare truck later today",
        "No later Rotterdam -> Warsaw trip on the roster", "GTMS trace")])
write("golden_run", "agentic_rca_evidence",
      ["alert_id", "system", "label", "value"],
      [("EX-101", "SAP order", "Customer order", "Carrefour Poland promo: 380 cases Doritos Nacho Promo Pac"),
       ("EX-101", "SAP delivery", "Factory dispatch", "15:00 -> 17:00, changed after the plan freeze"),
       ("EX-101", "TMS plan", "Load", f"{LOAD} locked to EuroTrans 15:00")])

write("golden_run", "agentic_run",
      ["run_id", "alert_id", "started_ts", "ended_ts", "status", "model_name", "mlflow_trace_id"],
      [("RUN-EX101-001", "EX-101", ts(0, "00:18"), ts(0, "00:22"), "COMPLETED", "TBD", None)])

MSG = [
    (1, "00:18:00", "Order capture", "Shipment planning", "Gap detected", "380 promo cases miss the 15:00 truck. Trailer would run 61% full."),
    (2, "00:19:00", "Shipment planning", "Trip scheduling", "Constraint", "No later Rotterdam -> Warsaw trip tomorrow. I need another truck."),
    (3, "00:20:00", "Trip scheduling", "Shipment planning", "Option found",
     "EuroTrans is past its cut-off: cancelling costs $500. Our own 53ft van is booked on a Rotterdam -> Amsterdam transfer."),
    (4, "00:20:30", "Shipment planning", "Inventory & yard", "Checking", "Can the Amsterdam transfer wait?"),
    (5, "00:21:00", "Inventory & yard", "Shipment planning", "Verified",
     "Yes: it is an obsolescence move, zero shortage for up to 3 days. Yard B is open at 17:00 and driver M. Kowalski is free."),
    (6, "00:22:00", "Shipment planning", "Scenario engine", "Plan ready",
     "Recommend: cancel 3PL, load the own-fleet van at 17:00 with all 1,480 cases. Net +$1,600. Simulate it against next-day and keep-3PL."),
]
write("golden_run", "agentic_message",
      ["message_id", "run_id", "seq", "message_ts", "from_agent", "to_agent", "label", "message_text"],
      [(f"MSG-EX101-{m[0]:02d}", "RUN-EX101-001", m[0], ts(0, m[1][:5], m[1][6:]), m[2], m[3], m[4], m[5]) for m in MSG])

# scenarios: net_vs_baseline is the benefit relative to doing nothing; ui_headline_usd mirrors the sign convention shown in the UI
SC_HDR = ["scenario_id", "alert_id", "scenario_name", "is_recommended", "risk_label", "carrier_id", "equipment_id", "pallets", "cases_on_truck",
          "weight_kg", "utilization_pct", "depart_ts", "arrival_delay_h", "cases_delivered_on_time", "otif_fine_usd", "cancel_cost_usd",
          "incremental_cost_usd", "lost_sales_usd", "direct_cost_usd", "net_vs_baseline_usd", "ui_headline_usd"]
a_direct, b_direct, c_direct = CANCEL + FLEET_DELTA, OTIF, OTIF
scen = [
    ("SC-EX101-A", "EX-101", "Own-fleet swap + trip clubbing", True, "AI recommended", "CAR-PEP-FLEET-EU", "EQ-FLT-0418", tot_pallets, tot_cases,
     tot_kg, round(util_full), ts(0, "17:00"), 2, 380, 0, CANCEL, FLEET_DELTA, 0, a_direct, OTIF - a_direct, OTIF - a_direct),
    ("SC-EX101-B", "EX-101", "Keep 3PL as planned", False, "Baseline", "CAR-ET-BENELUX", "EQ-ET-5521", base_tot[1], base_tot[0],
     base_tot[2], round(util_base), ts(0, "15:00"), 0, 0, OTIF, 0, 0, LOST, b_direct, OTIF - b_direct, -OTIF),
    ("SC-EX101-C", "EX-101", "Next-day dispatch", False, "High OTIF risk", "CAR-ET-BENELUX", "EQ-ET-5521", 28, 1430,
     17600.0, 92, ts(1, "15:00"), 24, 0, OTIF, 0, 0, LOST, c_direct, OTIF - c_direct, -OTIF),
]
write("golden_run", "agentic_scenario", SC_HDR, scen)
assert round(util_base) == 61 and round(util_full) == 91, (util_base, util_full)
assert OTIF - a_direct == 1600
assert tot_pallets == 27 and tot_cases == 1480 and abs(tot_kg - 17120) < 1 and base_tot[1] == 18

write("golden_run", "agentic_decision",
      ["decision_id", "alert_id", "scenario_id", "proposed_by_role", "proposed_ts", "sim_factory_ready_ts", "sim_customer_delay_h",
       "approver_role", "decision", "reason", "decided_ts", "guardrail_id"],
      [("DEC-EX101-001", "EX-101", "SC-EX101-A", "Transportation coordinator", ts(0, "00:24"), ts(0, "17:00"), 2,
        "Transportation manager", "APPROVED", "Net +$1,600 vs doing nothing; Amsterdam has no shortage", ts(0, "00:26"), "GR-4")])

TASKS = [
    (1, "Re-plan the trip in TMS", "API", "TMS", "Trip scheduling agent", "Load LOAD-WE-9014 re-planned to own-fleet van FLT-NL-0418, slot 17:00"),
    (2, "Cancel the 15:00 EuroTrans truck", "EMAIL", "EuroTrans Benelux dispatch", "Execution agent", "Cancellation with $500 fee noted"),
    (3, "Stop the EuroTrans driver rolling", "SLACK", "#pepsi-eurotrans (shared with carrier)", "Execution agent", "Driver J. de Vries told not to roll to Rotterdam"),
    (4, "Offer the trip to driver M. Kowalski", "DRIVER_APP", "Driver app (SMS if offline)", "Execution agent", "Rotterdam Yard B 17:00, Warsaw delivery"),
    (5, "Move loading to 17:00 at Yard B", "TEAMS", "Rotterdam Dock Ops shift lead", "Inventory & yard agent", "Yard A 15:00 released; Yard B door B7 booked 17:00"),
    (6, "Check weather and traffic en route", "API", "Weather and traffic tools", "Trip scheduling agent", "No alarm; traffic normal"),
    (7, "Notify customer service and Carrefour Warsaw", "EMAIL", "A. Nowak + Carrefour Warsaw receiving", "Order capture agent", "Arrives 2h later with all 380 cases; EDI updated; confirm by 08:00"),
]
write("golden_run", "agentic_workflow_run",
      ["workflow_run_id", "alert_id", "decision_id", "status", "started_ts", "completed_ts"],
      [("WF-EX101-001", "EX-101", "DEC-EX101-001", "COMPLETED", ts(0, "00:26"), ts(0, "00:33"))])
write("golden_run", "agentic_workflow_task",
      ["task_id", "workflow_run_id", "seq", "task_name", "channel", "target", "actor_agent", "status", "started_ts", "completed_ts", "result_note"],
      [(f"TSK-EX101-{t[0]:02d}", "WF-EX101-001", t[0], t[1], t[2], t[3], t[4], "DONE", ts(0, "00:26", f"{10 * t[0]:02d}"),
        ts(0, "00:27", f"{10 * t[0]:02d}"), t[5]) for t in TASKS])

BODY = {
    1: ("TMS re-plan", '{"load":"LOAD-WE-9014","carrier":"CAR-PEP-FLEET-EU","equipment":"FLT-NL-0418","slot":"17:00","yard":"B"}'),
    2: ("Cancellation: LOAD-WE-9014 15:00 Rotterdam -> Warsaw", "Please cancel the 15:00 pickup. Cancellation fee of $500 acknowledged."),
    3: ("Do not roll", "Driver J. de Vries: stand down, load cancelled."),
    4: ("Trip offer", "M. Kowalski: Rotterdam Staging Yard B at 17:00, delivery Carrefour Warsaw. Reply to accept."),
    5: ("Loading moved", "Load LOAD-WE-9014 moves from 15:00 (Yard A) to 17:00 (Yard B, door B7)."),
    6: ("Route check", '{"route":"RTM-WAW","weather":"NORMAL","traffic_index":1.0}'),
    7: ("Delay notice: Carrefour Warsaw promo", "Arrives 2 hours later with all 380 Doritos Nacho Promo Pac cases. EDI and receiving updated; please confirm with Carrefour by 08:00."),
}
write("golden_run", "agentic_notification_outbox",
      ["message_id", "task_id", "channel", "recipient", "subject", "body", "status", "sent_ts"],
      [(f"OUT-EX101-{t[0]:02d}", f"TSK-EX101-{t[0]:02d}", t[2], t[3], BODY[t[0]][0], BODY[t[0]][1], "SENT", ts(0, "00:27", f"{10 * t[0]:02d}"))
       for t in TASKS])

write("golden_run", "agentic_value_realized", VAL_HDR,
      [("EX-101", OTIF - a_direct, LOST, ts(0, "00:33"), "OTIF fine avoided less cancellation and fleet premium; lost sales avoided shown separately")])

# core deltas written by the approved workflow
write("golden_run", "core_delta_fact_load", LOAD_HDR,
      [(LOAD, 2, "NL-RTM-F1", "PL-WAW-CRF1", "CAR-PEP-FLEET-EU", "EQ-FLT-0418", "DRV-MK-0412", "PLANNED", ts(0, "00:26"), ts(0, "00:26"), ts(0, "00:26"),
        ts(0, "17:00"), ts(1, "13:00"), tot_pallets, tot_cases, tot_kg, tot_m3, "53ft Dry Van", 1090, 1850 + FLEET_DELTA, 1)])
write("golden_run", "core_delta_fact_load_delivery",
      ["load_id", "plan_version", "delivery_id", "cases", "pallets", "weight_kg", "volume_m3"],
      [(LOAD, 2, DLV_BASE, *base_tot), (LOAD, 2, DLV_PROMO, *promo_tot)])
write("golden_run", "core_delta_fact_tender",
      ["tender_id", "load_id", "plan_version", "carrier_id", "tender_seq", "tender_ts", "response_ts", "response", "on_time", "rate_usd", "cancellation_fee_usd"],
      [("TND-9014-1", LOAD, 1, "CAR-ET-BENELUX", 1, ts(-1, "23:45"), ts(-1, "23:52"), "CANCELLED", True, 1850, CANCEL),
       ("TND-9014-2", LOAD, 2, "CAR-PEP-FLEET-EU", 2, ts(0, "00:27"), ts(0, "00:31"), "ACCEPTED", True, 1850 + FLEET_DELTA, None)])
write("golden_run", "core_delta_fact_track_event",
      ["event_id", "order_id", "load_id", "event_code", "event_ts", "planned_ts", "source_system", "is_late", "note"],
      [("TE-0008", None, LOAD, "E4", ts(0, "00:27"), ts(0, "00:27"), "ONE Network", False, "Trip offered to own fleet driver M. Kowalski"),
       ("TE-0009", None, LOAD, "E5", ts(0, "00:31"), ts(0, "00:31"), "ONE Network", False, "Accepted by M. Kowalski")])
write("golden_run", "core_delta_fact_yard_slot",
      ["slot_id", "site_id", "yard_zone", "dock_door", "slot_start_ts", "slot_end_ts", "status", "booked_load_id"],
      [("SLOT-RTM-A3-1500", "NL-RTM-F1", "Yard A", "A3", ts(0, "15:00"), ts(0, "17:00"), "AVAILABLE", None),
       ("SLOT-RTM-B7-1700", "NL-RTM-F1", "Yard B", "B7", ts(0, "17:00"), ts(0, "19:00"), "BOOKED", LOAD)])
write("golden_run", "core_delta_fact_stock_transfer",
      ["sto_id", "load_id", "from_site_id", "to_site_id", "sku_id", "cases", "reason", "priority", "max_delay_days", "planned_ts", "status"],
      [("STO-4600078812", "LOAD-WE-9022", "NL-RTM-F1", "NL-AMS-W1", "SKU-LAYS-CLS-OLD", 1200, "OBSOLESCENCE", "LOW", 3, ts(2, "16:00"), "DEFERRED")])
write("golden_run", "core_delta_fact_freight_cost",
      ["cost_id", "load_id", "plan_version", "cost_type", "amount_usd", "currency_note", "posted_ts"],
      [("FC-9014-2", LOAD, 1, "CANCELLATION_FEE", CANCEL, "USD", ts(0, "00:27")),
       ("FC-9014-3", LOAD, 2, "BASE_FREIGHT", 1850 + FLEET_DELTA, "USD", ts(0, "00:31"))])

# ---------------------------------------------------------------- override variant: manager denies
write("golden_run_override", "agentic_decision",
      ["decision_id", "alert_id", "scenario_id", "proposed_by_role", "proposed_ts", "sim_factory_ready_ts", "sim_customer_delay_h",
       "approver_role", "decision", "reason", "decided_ts", "guardrail_id"],
      [("DEC-EX101-001", "EX-101", "SC-EX101-A", "Transportation coordinator", ts(0, "00:24"), ts(0, "17:00"), 5,
        "Transportation manager", "OVERRIDDEN", "Customer will not accept a later arrival; keep 3PL plan", ts(0, "00:27"), "GR-4")])
write("golden_run_override", "agentic_workflow_run",
      ["workflow_run_id", "alert_id", "decision_id", "status", "started_ts", "completed_ts"],
      [("WF-EX101-001", "EX-101", "DEC-EX101-001", "COMPLETED_OVERRIDE", ts(0, "00:27"), ts(0, "00:28"))])
write("golden_run_override", "agentic_workflow_task",
      ["task_id", "workflow_run_id", "seq", "task_name", "channel", "target", "actor_agent", "status", "started_ts", "completed_ts", "result_note"],
      [("TSK-EX101-01", "WF-EX101-001", 1, "Log override reason", "DB", "agentic.decision", "Execution agent", "DONE", ts(0, "00:27", "10"), ts(0, "00:27", "11"),
        "Override reason stored with manager id"),
       ("TSK-EX101-02", "WF-EX101-001", 2, "Keep load plan unchanged", "DB", "core.fact_load", "Execution agent", "DONE", ts(0, "00:27", "12"), ts(0, "00:27", "13"),
        "No change to LOAD-WE-9014 v1"),
       ("TSK-EX101-03", "WF-EX101-001", 3, "Notify coordinator of override", "TEAMS", "Transportation coordinator", "Execution agent", "DONE", ts(0, "00:27", "20"),
        ts(0, "00:27", "21"), "Exposure $3,840 stays open; OTIF fine expected")])

print(f"hero seed written to {OUT} for demo date {DEMO}")
print(f"utilisation: baseline {util_base:.2f}% (18 pallets, {base_tot[2]} kg), swap {util_full:.2f}% ({tot_pallets} pallets, {tot_kg} kg)")
