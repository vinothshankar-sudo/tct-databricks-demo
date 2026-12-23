"""Deterministic tools. Every figure the agents quote (utilization, costs, net gain, guardrail result)
comes from these functions, never from the LLM. Compute functions are pure; `fetch_facts` reads Unity Catalog.

Assumed (illustrative) inputs, per TCT_Data_Model.md section 5: freight baseline $1,850 3PL and $1,950 own fleet,
guardrail limits GR-1..5. The cancellation fee comes from ref.dim_carrier; the OTIF fine and lost sales from the alert."""
from datetime import datetime, timedelta

OWN_FLEET_RATE_USD = 1950.0  # assumed in the docs; 3PL base freight is read from core.fact_freight_cost
ACCEPTED_DELAY_H = 2.0       # Carrefour accepted delay in the UI (slider default)


def _ts(v) -> datetime:
    if isinstance(v, datetime):
        return v
    return datetime.fromisoformat(str(v).replace("Z", "+00:00"))


def _f(v, default=0.0) -> float:
    return default if v in (None, "") else float(v)


# ---------- UC fetch ----------
def fetch_facts(query, alert: dict) -> dict:
    """Collect the planning facts for an alert's load. `query(sql, params)` returns a list of dict rows."""
    lid = alert["load_id"]
    load = query("SELECT * FROM core.fact_load WHERE load_id = :l AND plan_version = "
                 "(SELECT MIN(plan_version) FROM core.fact_load WHERE load_id = :l)", {"l": lid})[0]
    deliveries = query("SELECT d.delivery_id, d.cases, d.pallets, d.weight_kg, d.volume_m3, x.factory_dispatch_original_ts, "
                       "x.factory_dispatch_current_ts FROM core.fact_load_delivery d JOIN core.fact_delivery x USING (delivery_id) "
                       "WHERE d.load_id = :l AND d.plan_version = :v", {"l": lid, "v": load["plan_version"]})
    # The late factory message arrives as a plan change after the plan freeze; the latest one is the current dispatch time
    for d in deliveries:
        ch = query("SELECT new_value FROM core.fact_delivery_plan_change WHERE delivery_id = :d AND field_name = "
                   "'factory_dispatch_ts' ORDER BY received_ts DESC LIMIT 1", {"d": d["delivery_id"]})
        if ch:
            d["factory_dispatch_current_ts"] = ch[0]["new_value"]
    carriers = {c["carrier_id"]: c for c in query("SELECT * FROM ref.dim_carrier")}
    own = query("SELECT e.*, c.carrier_name FROM ref.dim_equipment e JOIN ref.dim_carrier c USING (carrier_id) "
                "WHERE c.carrier_type = 'OWN_FLEET' AND e.home_site_id = :s AND e.equipment_type = :t",
                {"s": load["origin_site_id"], "t": load["planned_equipment_type"]})
    cur_eq = query("SELECT * FROM ref.dim_equipment WHERE equipment_id = :e", {"e": load["equipment_id"]})
    drivers = query("SELECT a.*, d.driver_name, d.carrier_id FROM core.fact_driver_availability a "
                    "JOIN ref.dim_driver d USING (driver_id) WHERE d.home_site_id = :s", {"s": load["origin_site_id"]})
    sto = query("SELECT * FROM core.fact_stock_transfer WHERE from_site_id = :s AND status = 'PLANNED'",
                {"s": load["origin_site_id"]})
    inv = query("SELECT * FROM core.fact_inventory_position")
    yard = query("SELECT * FROM core.fact_yard_slot WHERE site_id = :s", {"s": load["origin_site_id"]})
    route = query("SELECT * FROM core.fact_route_condition WHERE origin_site_id = :o AND dest_site_id = :d",
                  {"o": load["origin_site_id"], "d": load["dest_site_id"]})
    base = query("SELECT amount_usd FROM core.fact_freight_cost WHERE load_id = :l AND cost_type = 'BASE_FREIGHT' "
                 "ORDER BY plan_version LIMIT 1", {"l": lid})
    return {"alert": alert, "load": load, "deliveries": deliveries, "carriers": carriers,
            "own_equipment": own[0] if own else None, "current_equipment": cur_eq[0] if cur_eq else None,
            "drivers": drivers, "stos": sto, "inventory": inv, "yard": yard,
            "route": route[0] if route else None, "baseline_freight_usd": _f(base[0]["amount_usd"]) if base else None}


# ---------- compute tools ----------
def late_delivery(facts: dict) -> dict | None:
    """The delivery whose factory dispatch moved later than originally planned."""
    late = [d for d in facts["deliveries"]
            if _ts(d["factory_dispatch_current_ts"]) > _ts(d["factory_dispatch_original_ts"])]
    return max(late, key=lambda d: _ts(d["factory_dispatch_current_ts"])) if late else None


def utilization(volume_m3: float, capacity_m3: float) -> float:
    """Trailer utilization by cube, rounded to a whole percent (61% / 91% in the hero case)."""
    return round(volume_m3 / capacity_m3 * 100)


def donor_transfer_check(facts: dict, depart_delay_h: float = 0) -> dict:
    """Can the own-fleet van's planned stock transfer wait? Needs max_delay_days and no shortage at the destination."""
    for sto in facts["stos"]:
        if sto["from_site_id"] == facts["load"]["origin_site_id"]:
            shortage = any(_is_true(i["shortage_flag"]) for i in facts["inventory"]
                           if i["site_id"] == sto["to_site_id"] and i["sku_id"] == sto["sku_id"])
            ok = not shortage and _f(sto["max_delay_days"]) * 24 >= depart_delay_h
            return {"ok": ok, "sto_id": sto["sto_id"], "max_delay_days": _f(sto["max_delay_days"]), "shortage": shortage}
    return {"ok": False, "sto_id": None, "max_delay_days": 0, "shortage": None}


def _is_true(v) -> bool:
    return v is True or str(v).lower() == "true"


def fleet_option(facts: dict, depart_ts: datetime) -> dict:
    """Own-fleet van, free driver whose availability window covers the trip, and a yard slot at depart time."""
    load, eq = facts["load"], facts["own_equipment"]
    if not eq:
        return {"ok": False, "reason": "no own-fleet equipment at origin"}
    transit = _ts(load["planned_arrival_ts"]) - _ts(load["planned_slot_ts"])
    arrival = depart_ts + transit
    drivers = [d for d in facts["drivers"] if d["carrier_id"] == eq["carrier_id"]
               and _ts(d["available_from_ts"]) <= depart_ts and _ts(d["available_until_ts"]) >= arrival]
    slots = [s for s in facts["yard"] if s["status"] == "AVAILABLE" and _ts(s["slot_start_ts"]) <= depart_ts < _ts(s["slot_end_ts"])]
    return {"ok": bool(drivers and slots), "equipment": eq, "driver": drivers[0] if drivers else None,
            "yard_slot": slots[0] if slots else None, "arrival_ts": arrival}


def weather_traffic(facts: dict) -> dict:
    r = facts["route"] or {}
    return {"weather": r.get("weather_status"), "traffic_index": _f(r.get("traffic_index"), 1.0), "note": r.get("note")}


def compute_scenarios(facts: dict, factory_ready_ts: datetime | None = None,
                      accepted_delay_h: float = ACCEPTED_DELAY_H) -> list[dict]:
    """The three options for a late-promo gap: own-fleet swap, keep 3PL, next-day dispatch. All figures deterministic."""
    load, alert, eq = facts["load"], facts["alert"], facts["own_equipment"]
    late = late_delivery(facts)
    if not late:
        return []
    slot0, arr0 = _ts(load["planned_slot_ts"]), _ts(load["planned_arrival_ts"])
    ready = factory_ready_ts or _ts(late["factory_dispatch_current_ts"])
    carrier = facts["carriers"][load["carrier_id"]]
    cap = _f(facts["current_equipment"]["capacity_volume_m3"])
    cases_all = sum(_f(d["cases"]) for d in facts["deliveries"])
    pallets_all = sum(_f(d["pallets"]) for d in facts["deliveries"])
    vol_all = sum(_f(d["volume_m3"]) for d in facts["deliveries"])
    kg_all = sum(_f(d["weight_kg"]) for d in facts["deliveries"])
    keep = [d for d in facts["deliveries"] if d is not late]
    fine, lost = _f(alert["otif_fine_usd"]), _f(alert["lost_sales_usd"])
    promo = _f(late["cases"])
    cancel = _f(carrier["cancellation_fee_usd"])
    premium = OWN_FLEET_RATE_USD - (facts["baseline_freight_usd"] or 0) if eq else 0
    fleet_delay = max((ready - slot0).total_seconds() / 3600, 0)
    next_day_delay = 24.0

    def row(sid, name, rec, risk, carrier_id, equip, pallets, cases, kg, vol, depart, delay, on_time, fine_u, cancel_u, incr, lost_u):
        direct = fine_u + cancel_u + incr
        return {"scenario_id": f"SC-{alert['alert_id'].replace('-', '')}-{sid}", "alert_id": alert["alert_id"],
                "scenario_name": name, "is_recommended": rec, "risk_label": risk, "carrier_id": carrier_id,
                "equipment_id": equip, "pallets": int(pallets), "cases_on_truck": cases, "weight_kg": kg,
                "utilization_pct": utilization(vol, cap), "depart_ts": depart, "arrival_delay_h": delay,
                "cases_delivered_on_time": on_time, "otif_fine_usd": fine_u, "cancel_cost_usd": cancel_u,
                "incremental_cost_usd": incr, "lost_sales_usd": lost_u, "direct_cost_usd": direct}

    keep_direct = fine
    rows = []
    swap_fine = 0.0 if fleet_delay <= accepted_delay_h else fine
    rows.append(row("A", "Own-fleet swap + trip clubbing", True, "AI recommended", eq["carrier_id"] if eq else None,
                    eq["equipment_id"] if eq else None, pallets_all, cases_all, kg_all, vol_all, ready, fleet_delay,
                    promo if swap_fine == 0 else 0.0, swap_fine, cancel, premium, 0.0 if swap_fine == 0 else lost))
    rows.append(row("B", "Keep 3PL as planned", False, "Baseline", load["carrier_id"], load["equipment_id"],
                    sum(_f(d["pallets"]) for d in keep), sum(_f(d["cases"]) for d in keep),
                    sum(_f(d["weight_kg"]) for d in keep), sum(_f(d["volume_m3"]) for d in keep), slot0, 0.0, 0.0,
                    fine, 0.0, 0.0, lost))
    rows.append(row("C", "Next-day dispatch", False, "High OTIF risk", load["carrier_id"], load["equipment_id"],
                    pallets_all, cases_all, kg_all, vol_all, slot0 + timedelta(days=1), next_day_delay, 0.0,
                    fine, 0.0, 0.0, lost))
    for r in rows:
        r["net_vs_baseline_usd"] = keep_direct - r["direct_cost_usd"]
        # UI headline: the net gain when there is one, otherwise the cost the option leaves exposed
        r["ui_headline_usd"] = r["net_vs_baseline_usd"] if r["net_vs_baseline_usd"] > 0 else -r["direct_cost_usd"]
    best = max(rows, key=lambda r: r["net_vs_baseline_usd"])
    for r in rows:
        r["is_recommended"] = r is best
    return rows


def check_guardrail(guardrail: dict, scenario: dict, facts: dict, accepted_delay_h: float = ACCEPTED_DELAY_H) -> dict:
    """Evaluate a guardrail from ops.guardrail_policy. GR-4 (own-fleet swap) is the only one with a coded condition;
    others return a cost-limit check only. Limits are illustrative per the data model notes."""
    failures = []
    limit = _f(guardrail.get("cost_limit_usd"))
    if limit and scenario["direct_cost_usd"] > limit:
        failures.append(f"direct cost ${scenario['direct_cost_usd']:,.0f} exceeds limit ${limit:,.0f}")
    if guardrail["guardrail_id"] == "GR-4":
        if scenario["net_vs_baseline_usd"] <= 0:
            failures.append("net benefit is not positive")
        if scenario["arrival_delay_h"] > accepted_delay_h:
            failures.append(f"customer delay {scenario['arrival_delay_h']:g} h exceeds accepted {accepted_delay_h:g} h")
        donor = donor_transfer_check(facts, scenario["arrival_delay_h"])
        if not donor["ok"]:
            failures.append("donor stock transfer cannot wait or would cause a shortage")
    return {"guardrail_id": guardrail["guardrail_id"], "passed": not failures, "failures": failures,
            "approval_tier": guardrail.get("approval_tier")}


def approved_tasks(facts: dict, scenario: dict, fleet: dict) -> list[dict]:
    """Workflow tasks for an approved own-fleet swap, plus the outbox message each one writes (nothing is sent)."""
    load, alert = facts["load"], facts["alert"]
    old = facts["carriers"][load["carrier_id"]]
    old_driver = next((d for d in facts["drivers"] if d["carrier_id"] == load["carrier_id"]), None)
    drv, slot, eq = fleet["driver"], fleet["yard_slot"], fleet["equipment"]
    old_slot = next((s for s in facts["yard"] if s.get("booked_load_id") == load["load_id"]), None)
    depart = _ts(scenario["depart_ts"])
    hhmm = depart.strftime("%H:%M")
    route = weather_traffic(facts)
    delay = f"{scenario['arrival_delay_h']:g}"
    return [
        {"task_name": "Re-plan the trip in TMS", "channel": "API", "target": "TMS", "actor": "Trip scheduling agent",
         "note": f"Load {load['load_id']} re-planned to own-fleet van {eq['unit_number']}, slot {hhmm}",
         "subject": "TMS re-plan", "body": f'{{"load":"{load["load_id"]}","carrier":"{eq["carrier_id"]}","equipment":"{eq["unit_number"]}","slot":"{hhmm}","yard":"{slot["yard_zone"][-1]}"}}'},
        {"task_name": f"Cancel the {_ts(load['planned_slot_ts']).strftime('%H:%M')} {old['carrier_name'].split()[0]} truck", "channel": "EMAIL",
         "target": f"{old['carrier_name']} dispatch", "actor": "Execution agent",
         "note": f"Cancellation with ${_f(old['cancellation_fee_usd']):,.0f} fee noted",
         "subject": f"Cancellation: {load['load_id']}", "body": f"Please cancel the pickup. Cancellation fee of ${_f(old['cancellation_fee_usd']):,.0f} acknowledged."},
        {"task_name": f"Stop the {old['carrier_name'].split()[0]} driver rolling", "channel": "SLACK",
         "target": f"#pepsi-{old['carrier_name'].split()[0].lower()} (shared with carrier)", "actor": "Execution agent",
         "note": f"Driver {old_driver['driver_name'] if old_driver else 'on duty'} told not to roll to {alert['origin_name']}",
         "subject": "Do not roll", "body": f"Driver {old_driver['driver_name'] if old_driver else ''}: stand down, load cancelled."},
        {"task_name": f"Offer the trip to driver {drv['driver_name']}", "channel": "DRIVER_APP", "target": "Driver app (SMS if offline)",
         "actor": "Execution agent", "note": f"{alert['origin_name']} Yard {slot['yard_zone'][-1]} {hhmm}, {alert['destination_name']}",
         "subject": "Trip offer", "body": f"{drv['driver_name']}: {alert['origin_name']} {slot['yard_zone']} at {hhmm}, delivery {alert['destination_name']}. Reply to accept."},
        {"task_name": f"Move loading to {hhmm} at {slot['yard_zone']}", "channel": "TEAMS", "target": f"{alert['origin_name']} Dock Ops shift lead",
         "actor": "Inventory & yard agent",
         "note": f"{old_slot['yard_zone'] if old_slot else 'Old slot'} released; {slot['yard_zone']} door {slot['dock_door']} booked {hhmm}",
         "subject": "Loading moved", "body": f"Load {load['load_id']} moves to {hhmm} ({slot['yard_zone']}, door {slot['dock_door']})."},
        {"task_name": "Check weather and traffic en route", "channel": "API", "target": "Weather and traffic tools",
         "actor": "Trip scheduling agent", "note": f"Weather {route['weather']}; traffic index {route['traffic_index']:g}",
         "subject": "Route check", "body": f'{{"weather":"{route["weather"]}","traffic_index":{route["traffic_index"]:g}}}'},
        {"task_name": f"Notify customer service and {alert['destination_name']}", "channel": "EMAIL",
         "target": f"Customer service + {alert['destination_name']} receiving", "actor": "Order capture agent",
         "note": f"Arrives {delay}h later with all {scenario['cases_on_truck']:g} cases; EDI updated",
         "subject": f"Delay notice: {alert['destination_name']}",
         "body": f"Arrives {delay} hours later with all {scenario['cases_on_truck']:g} cases. EDI and receiving updated."},
    ]


def override_tasks(alert: dict, decision: dict) -> list[dict]:
    """Manager denial: log the reason, leave the plan untouched, tell the coordinator."""
    return [
        {"task_name": "Log override reason", "channel": "DB", "target": "agentic.decision", "actor": "Execution agent",
         "note": f"Override reason stored with approver role {decision['approver_role']}", "outbox": False},
        {"task_name": "Keep load plan unchanged", "channel": "DB", "target": "core.fact_load", "actor": "Execution agent",
         "note": f"No change to {alert['load_id']} plan", "outbox": False},
        {"task_name": "Notify coordinator of override", "channel": "TEAMS", "target": "Transportation coordinator",
         "actor": "Execution agent", "note": f"Exposure ${_f(alert['exposure_usd']):,.0f} stays open",
         "subject": "Override", "body": f"Proposal overridden: {decision['reason']}. Exposure ${_f(alert['exposure_usd']):,.0f} stays open.",
         "outbox": True},
    ]
