import csv
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

from tct import seeding, tools  # noqa: E402
from tct.state_machine import STATES  # noqa: E402

PRE = ROOT / "seed" / "pre_state"


def rows(name):
    with open(PRE / f"{name}.csv", newline="") as f:
        return list(csv.DictReader(f))


def hero_alert():
    a = next(a for a in seeding.read_csv("golden_run/agentic_alert.csv") if a["alert_id"] == "EX-101")
    return {**a, "status": "OPEN", "resolved_ts": None, "version": 1}


@pytest.fixture
def facts():
    deliveries = {d["delivery_id"]: d for d in rows("fact_delivery")}
    changes = list(csv.DictReader(open(ROOT / "seed" / "golden_run" / "fact_delivery_plan_change.csv", newline="")))
    for c in changes:
        deliveries[c["delivery_id"]]["factory_dispatch_current_ts"] = c["new_value"]
    link = [{**d, **deliveries[d["delivery_id"]]} for d in rows("fact_load_delivery") if d["load_id"] == "LOAD-WE-9014"]
    equipment = {e["equipment_id"]: e for e in rows("dim_equipment")}
    carriers = {c["carrier_id"]: c for c in rows("dim_carrier")}
    drivers = {d["driver_id"]: d for d in rows("dim_driver")}
    avail = [{**a, **drivers[a["driver_id"]]} for a in rows("fact_driver_availability")]
    load = next(l for l in rows("fact_load") if l["load_id"] == "LOAD-WE-9014")
    return {"alert": hero_alert(), "load": load, "deliveries": link, "carriers": carriers,
            "own_equipment": {**equipment["EQ-FLT-0418"], "carrier_name": "PepsiCo Europe Fleet"},
            "current_equipment": equipment["EQ-ET-5521"], "drivers": avail,
            "stos": [s for s in rows("fact_stock_transfer") if s["status"] == "PLANNED"],
            "inventory": rows("fact_inventory_position"), "yard": rows("fact_yard_slot"),
            "route": next(r for r in rows("fact_route_condition") if r["origin_site_id"] == "NL-RTM-F1"),
            "baseline_freight_usd": 1850.0}


class MemoryRepo:
    """In-memory twin of PgRepo with the same CHECK-style guards as the ops DDL for status values."""

    def __init__(self, alert):
        self.alerts = {alert["alert_id"]: dict(alert)}
        self.scenarios, self.decision_rows, self.runs, self.tasks, self.outbox = {}, [], {}, {}, []
        self.values, self.audit_log, self.guardrails = {}, [], {}
        self.plan_writes = 0
        self.run_rows, self.msgs, self.findings, self.evidence = {}, [], [], []

    def clear_analysis(self, alert_id):
        self.scenarios = {k: v for k, v in self.scenarios.items() if v["alert_id"] != alert_id}
        self.run_rows, self.msgs, self.findings, self.evidence = {}, [], [], []

    def insert_run(self, r):
        self.run_rows[r["run_id"]] = dict(r)

    def update_run(self, i, **f):
        self.run_rows[i].update(f)

    def insert_message(self, r):
        self.msgs.append(dict(r))

    def insert_finding(self, r):
        self.findings.append(dict(r))

    def insert_evidence(self, r):
        self.evidence.append(dict(r))

    def transaction(self):
        from contextlib import nullcontext
        return nullcontext()

    def get_alert(self, i):
        a = self.alerts.get(i)
        return dict(a) if a else None

    def transition_alert(self, i, expected, new, resolved_ts=None):
        a = self.alerts[i]
        if a["status"] != expected:
            return False
        assert new in STATES
        a.update(status=new, version=a["version"] + 1, resolved_ts=resolved_ts or a["resolved_ts"])
        return True

    def get_scenario(self, i):
        return self.scenarios.get(i)

    def upsert_scenario(self, r):
        self.scenarios[r["scenario_id"]] = r

    def get_guardrail(self, i):
        return self.guardrails.get(i)

    def insert_decision(self, r):
        self.decision_rows.append(dict(r))

    def decisions(self, alert_id):
        return [d for d in self.decision_rows if d["alert_id"] == alert_id]

    def insert_workflow_run(self, r):
        self.runs[r["workflow_run_id"]] = dict(r)

    def update_workflow_run(self, i, **f):
        self.runs[i].update(f)

    def insert_task(self, r):
        self.tasks[r["task_id"]] = dict(r)

    def update_task(self, i, **f):
        self.tasks[i].update(f)

    def insert_outbox(self, r):
        self.outbox.append(dict(r))

    def upsert_value(self, r):
        self.values[r["alert_id"]] = r

    def audit(self, entity, entity_id, action, actor, before=None, after=None):
        self.audit_log.append((entity, entity_id, action, actor))


@pytest.fixture
def repo(facts):
    r = MemoryRepo(facts["alert"])
    r.guardrails["GR-4"] = next(g for g in seeding.read_csv("pre_state/dim_guardrail.csv") if g["guardrail_id"] == "GR-4")
    r.facts_scenarios = tools.compute_scenarios(facts)
    for s in r.facts_scenarios:
        r.upsert_scenario(s)
    return r


@pytest.fixture
def clock():
    t = [datetime(2026, 12, 21, 0, 24, tzinfo=timezone.utc)]

    def tick():
        t[0] = t[0].replace(second=t[0].second + 1) if t[0].second < 58 else t[0].replace(minute=t[0].minute + 1, second=0)
        return t[0]
    return tick
