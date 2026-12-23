"""Agent orchestration: a supervisor runs six agent steps in order. Each step calls deterministic tools first, then asks the
LLM to word a short message from the tool output only. A guard rejects any figure the tools did not produce (the
deterministic template is used instead). If the LLM or a tool fails, the golden run is replayed so the demo cannot break."""
import json
import re
from datetime import datetime, timezone

from . import tracing, seeding, service, tools

SYSTEM = ("You are the {agent} agent in a logistics control tower. Write one or two plain sentences addressed to the "
          "{to} agent. Use only the facts given. Do not add or compute any number. Do not use dashes as pauses.")


def _num(s: str) -> float:
    return float(s.replace(",", "").rstrip("."))


def numbers(text: str) -> set[float]:
    return {_num(m) for m in re.findall(r"\d[\d,]*\.?\d*", text)}


def figures_ok(text: str, payload: dict) -> bool:
    """True when every number in the LLM text also appears in the tool payload."""
    return numbers(text) <= numbers(json.dumps(payload, default=str))


def _hhmm(v) -> str:
    return tools._ts(v).strftime("%H:%M")


def build_steps(facts: dict, scenarios: list[dict]) -> list[dict]:
    """Deterministic content of the six agent messages: payload (tool output) and a template used if the LLM is skipped."""
    load, alert = facts["load"], facts["alert"]
    late = tools.late_delivery(facts)
    best = max(scenarios, key=lambda s: s["net_vs_baseline_usd"])
    base = next(s for s in scenarios if s["risk_label"] == "Baseline")
    carrier = facts["carriers"][load["carrier_id"]]
    hours_to_slot = (tools._ts(load["planned_slot_ts"]) - tools._ts(alert["detected_ts"])).total_seconds() / 3600
    cutoff_passed = hours_to_slot < tools._f(carrier["tender_cutoff_hours"])
    fleet = tools.fleet_option(facts, best["depart_ts"])
    donor = tools.donor_transfer_check(facts, best["arrival_delay_h"])
    sto = next((s for s in facts["stos"] if s["sto_id"] == donor["sto_id"]), {})
    cases = lambda v: f"{tools._f(v):,.0f}"  # noqa: E731
    return [
        {"from": "Order capture", "to": "Shipment planning", "label": "Gap detected",
         "payload": {"late_cases": tools._f(late["cases"]), "old_dispatch": _hhmm(late["factory_dispatch_original_ts"]),
                     "new_dispatch": _hhmm(late["factory_dispatch_current_ts"]), "truck_utilization_pct": base["utilization_pct"]},
         "text": f"{cases(late['cases'])} promo cases miss the {_hhmm(late['factory_dispatch_original_ts'])} truck. Trailer would run {base['utilization_pct']:g}% full."},
        {"from": "Shipment planning", "to": "Trip scheduling", "label": "Constraint",
         "payload": {"carrier": carrier["carrier_name"], "hours_to_slot": round(hours_to_slot, 1),
                     "tender_cutoff_hours": tools._f(carrier["tender_cutoff_hours"]), "cutoff_passed": cutoff_passed},
         "text": f"{carrier['carrier_name']} cannot change a load {hours_to_slot:.1f} hours before pickup (cut-off {tools._f(carrier['tender_cutoff_hours']):g} hours). I need another truck."},
        {"from": "Trip scheduling", "to": "Shipment planning", "label": "Option found",
         "payload": {"cancellation_fee_usd": best["cancel_cost_usd"], "own_van": fleet.get("equipment", {}).get("unit_number"),
                     "van_booked_on_sto": sto.get("sto_id"), "sto_cases": tools._f(sto.get("cases"))},
         "text": f"Cancelling {carrier['carrier_name']} costs ${best['cancel_cost_usd']:,.0f}. Own van {fleet.get('equipment', {}).get('unit_number')} is booked on transfer {sto.get('sto_id')}."},
        {"from": "Shipment planning", "to": "Inventory & yard", "label": "Checking",
         "payload": {"question": "Can the stock transfer wait?", "sto_id": sto.get("sto_id")},
         "text": f"Can transfer {sto.get('sto_id')} wait?"},
        {"from": "Inventory & yard", "to": "Shipment planning", "label": "Verified",
         "payload": {"transfer_can_wait": donor["ok"], "max_delay_days": donor["max_delay_days"], "shortage": donor["shortage"],
                     "yard_zone": (fleet.get("yard_slot") or {}).get("yard_zone"), "slot": _hhmm(best["depart_ts"]),
                     "driver": (fleet.get("driver") or {}).get("driver_name")},
         "text": f"{'Yes' if donor['ok'] else 'No'}: no shortage for up to {donor['max_delay_days']:g} days. "
                 f"{(fleet.get('yard_slot') or {}).get('yard_zone')} is open at {_hhmm(best['depart_ts'])} and driver {(fleet.get('driver') or {}).get('driver_name')} is free."},
        {"from": "Shipment planning", "to": "Scenario engine", "label": "Plan ready",
         "payload": {"cases": best["cases_on_truck"], "net_vs_baseline_usd": best["net_vs_baseline_usd"],
                     "utilization_pct": best["utilization_pct"], "options": [s["scenario_name"] for s in scenarios]},
         "text": f"Recommend: cancel 3PL, load the own-fleet van at {_hhmm(best['depart_ts'])} with all {cases(best['cases_on_truck'])} cases. "
                 f"Net +${best['net_vs_baseline_usd']:,.0f}. Simulate it against next-day and keep-3PL."},
    ]


def build_rca(facts: dict, steps: list[dict]):
    load, alert = facts["load"], facts["alert"]
    late = tools.late_delivery(facts)
    carrier = facts["carriers"][load["carrier_id"]]
    findings = [
        ("PRIMARY", "Factory delay shared after midnight", f"{tools._f(late['cases']):,.0f} promo cases moved {_hhmm(late['factory_dispatch_original_ts'])} -> {_hhmm(late['factory_dispatch_current_ts'])} after the TMS plan freeze", "SAP trace"),
        ("CONTRIBUTING", "3PL cut-off has passed", f"{carrier['carrier_name']} cannot move the {_hhmm(load['planned_slot_ts'])} truck same-day; cancelling costs ${tools._f(carrier['cancellation_fee_usd']):,.0f}", "ONE Network trace"),
        ("CONSTRAINT", "No 3PL option inside the cut-off", "Only the own fleet can still cover the promo window", "GTMS trace"),
    ]
    evidence = [("SAP delivery", "Factory dispatch", f"{_hhmm(late['factory_dispatch_original_ts'])} -> {_hhmm(late['factory_dispatch_current_ts'])}, changed after the plan freeze"),
                ("TMS plan", "Load", f"{load['load_id']} locked to {carrier['carrier_name']} {_hhmm(load['planned_slot_ts'])}"),
                ("SAP order", "Alert", alert["headline"])]
    return findings, evidence


def _llm_text(llm, step: dict) -> tuple[str, bool]:
    """(text, llm_used). Falls back to the template when the LLM output cites a figure the tools did not produce."""
    reply = llm([{"role": "system", "content": SYSTEM.format(agent=step["from"], to=step["to"])},
                 {"role": "user", "content": "FACTS: " + json.dumps(step["payload"], default=str)}]).strip()
    return (reply, True) if reply and figures_ok(reply, step["payload"]) else (step["text"], False)


def new_run_id(alert_id: str, clock=lambda: datetime.now(timezone.utc)) -> str:
    return f"RUN-{alert_id.replace('-', '')}-{clock().strftime('%H%M%S%f')}"


def run_agents(repo, facts: dict, llm, model_name: str, alert_id: str, clock=lambda: datetime.now(timezone.utc),
               pause=lambda: None, run_id: str | None = None) -> str:
    """Supervisor: analyse the alert and leave it SOLUTION_READY. Raises on any failure (caller falls back to the golden run)."""
    key = alert_id.replace("-", "")
    run_id = run_id or new_run_id(alert_id, clock)
    with repo.transaction():
        repo.clear_analysis(alert_id)
        repo.insert_run({"run_id": run_id, "alert_id": alert_id, "started_ts": clock(), "ended_ts": None,
                         "status": "RUNNING", "model_name": model_name, "mlflow_trace_id": None})
        service.move(repo, alert_id, "ANALYSING", "Supervisor", clock)
    with tracing.span("tct.agent_run", "AGENT", inputs={"alert_id": alert_id, "run_id": run_id, "model": model_name}) as root:
        if root["trace_id"]:
            repo.update_run(run_id, mlflow_trace_id=root["trace_id"])
        with tracing.span("tool.compute_scenarios", inputs={"alert_id": alert_id}) as t:
            scenarios = tools.compute_scenarios(facts)
            t["outputs"] = [{k: sc[k] for k in ("scenario_id", "pallets", "utilization_pct", "net_vs_baseline_usd")} for sc in scenarios]
        steps = build_steps(facts, scenarios)
        for seq, step in enumerate(steps, 1):
            with tracing.span(f"agent.{step['from']} -> {step['to']}", "LLM", inputs=step["payload"]) as t:
                text, used = _llm_text(llm, step)
                t["outputs"] = {"text": text, "llm_text_used": used, "label": step["label"]}
            repo.insert_message({"message_id": f"MSG-{key}-{run_id[-6:]}-{seq:02d}", "run_id": run_id, "seq": seq,
                                 "message_ts": clock(), "from_agent": step["from"], "to_agent": step["to"],
                                 "label": step["label"], "message_text": text})
            pause()
        with tracing.span("tool.build_rca") as t:
            findings, evidence = build_rca(facts, steps)
            t["outputs"] = [f[1] for f in findings]
        with repo.transaction():
            for rank, (ft, title, detail, src) in enumerate(findings, 1):
                repo.insert_finding({"alert_id": alert_id, "rank": rank, "finding_type": ft, "title": title, "detail": detail, "signal_source": src})
            for system, label, value in evidence:
                repo.insert_evidence({"alert_id": alert_id, "system": system, "label": label, "value": value})
            for s in scenarios:
                repo.upsert_scenario({**s, "computed_by_run_id": run_id, "params_json": None})
            service.move(repo, alert_id, "SOLUTION_READY", "Supervisor", clock)
            repo.update_run(run_id, ended_ts=clock(), status="COMPLETED")
    return run_id


def golden_replay(repo, alert_id: str, clock=lambda: datetime.now(timezone.utc), run_id: str | None = None) -> str:
    """Fallback: load the recorded hero run (messages, RCA, scenarios) into ops and mark the run FALLBACK."""
    g = lambda n: seeding.read_csv(f"golden_run/{n}.csv")  # noqa: E731
    run = next(r for r in g("agentic_run") if r["alert_id"] == alert_id)
    with repo.transaction():
        repo.clear_analysis(alert_id)
        alert = repo.get_alert(alert_id)
        if alert["status"] == "OPEN":
            service.move(repo, alert_id, "ANALYSING", "Golden run", clock)
        run_id = run_id or run["run_id"]
        repo.insert_run({**run, "run_id": run_id, "started_ts": seeding.parse_ts(run["started_ts"]), "ended_ts": clock(),
                         "status": "FALLBACK", "model_name": "golden_run"})
        for m in g("agentic_message"):
            repo.insert_message({**m, "run_id": run_id, "message_ts": seeding.parse_ts(m["message_ts"]), "seq": int(m["seq"])})
        for f in g("agentic_rca_finding"):
            repo.insert_finding({**f, "rank": int(f["rank"])})
        for e in g("agentic_rca_evidence"):
            repo.insert_evidence(e)
        for s in g("agentic_scenario"):
            repo.upsert_scenario({**s, "depart_ts": seeding.parse_ts(s["depart_ts"]), "computed_by_run_id": run_id, "params_json": None})
        service.move(repo, alert_id, "SOLUTION_READY", "Golden run", clock)
    return run_id
