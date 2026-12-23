"""Demo control: reset the Lakebase ops state from seed CSVs and inject the hero alert.
reset  = clear ops live tables, load ref guardrails and the pre_state alerts, set demo_control.
inject = create the hero alert EX-101 (the late factory message) in status OPEN."""
import csv
from datetime import datetime, timedelta, timezone
from pathlib import Path

SEED = next((p for p in (Path(__file__).resolve().parents[1] / "seed", Path(__file__).resolve().parents[2] / "seed") if p.is_dir()), None)

# child tables first (all reference alert_live with ON DELETE CASCADE, but be explicit)
CLEAR = ["notification_outbox", "workflow_task_live", "workflow_run_live", "decision_live", "simulation_live",
         "scenario_live", "agent_message_live", "run_checkpoint", "agent_run_live", "rca_evidence_live",
         "rca_finding_live", "value_realized_live", "alert_live", "guardrail_policy", "audit_event"]

TYPES = {"exposure_usd": float, "otif_fine_usd": float, "lost_sales_usd": float, "approval_tier": int,
         "cost_limit_usd": float, "is_active": lambda v: v == "True"}


def read_csv(rel: str) -> list[dict]:
    with open(SEED / rel, newline="") as f:
        rows = list(csv.DictReader(f))
    return [{k: (None if v == "" else TYPES.get(k, lambda x: x)(v)) for k, v in r.items()} for r in rows]


def parse_ts(v):
    """Golden CSVs contain a few seconds values of 60 or 70; normalise by adding them as a duration."""
    if v in (None, ""):
        return None
    head, sec = v[:-6].rsplit(":", 1) if v[-6] in "+-" and v.count(":") >= 3 else (None, None)
    if head is None:
        return datetime.fromisoformat(v)
    return datetime.fromisoformat(f"{head}:00{v[-6:]}") + timedelta(seconds=int(sec))


def reset(repo, as_of: datetime | None = None) -> dict:
    with repo.transaction():
        for t in CLEAR:
            repo._run(f"DELETE FROM ops.{t}")
        for g in read_csv("pre_state/dim_guardrail.csv"):
            repo._insert("guardrail_policy", g)
        alerts = read_csv("pre_state/agentic_alert.csv")
        for a in alerts:
            repo._insert("alert_live", _alert_row(a))
        for v in read_csv("pre_state/agentic_value_realized.csv"):
            v["calculated_ts"] = parse_ts(v["calculated_ts"])
            repo._insert("value_realized_live", v)
        repo._run("UPDATE ops.demo_control SET mode = 'LIVE', approval_path = 'APPROVE', last_action = 'reset', "
                  "last_action_ts = now() WHERE id = 1")
    return {"alerts": len(alerts)}


def _alert_row(a: dict) -> dict:
    a = dict(a)
    a["detected_ts"] = parse_ts(a["detected_ts"])
    a["resolved_ts"] = parse_ts(a["resolved_ts"])
    return a


def inject(repo, hero_alert_id: str = "EX-101") -> dict:
    hero = next(a for a in read_csv("golden_run/agentic_alert.csv") if a["alert_id"] == hero_alert_id)
    hero.update(status="OPEN", resolved_ts=None)
    with repo.transaction():
        if repo.get_alert(hero_alert_id):
            raise ValueError(f"{hero_alert_id} already exists; reset first")
        repo._insert("alert_live", _alert_row(hero))
        repo._run("UPDATE ops.demo_control SET last_action = 'inject', last_action_ts = now() WHERE id = 1")
    return repo.get_alert(hero_alert_id)


def inject_uc(query_uc) -> None:
    """The late factory message as it reaches UC: a plan change on the delivery after the plan freeze."""
    from .sync import literal
    for c in read_csv("golden_run/fact_delivery_plan_change.csv"):
        c["received_ts"] = parse_ts(c["received_ts"])
        c["after_plan_freeze"] = c["after_plan_freeze"] == "True"
        cols = list(c)
        query_uc(f"INSERT INTO core.fact_delivery_plan_change ({', '.join(cols)}) VALUES ({', '.join(literal(c[k]) for k in cols)})")


def reset_uc(query_uc, hero_alert_id: str = "EX-101") -> None:
    """Remove everything a hero run adds in UC (history rows and the injected plan change)."""
    key = hero_alert_id.replace("-", "")
    for table, where in [("agentic_notification_outbox", f"task_id LIKE 'TSK-{key}-%'"),
                         ("agentic_workflow_task", f"workflow_run_id LIKE 'WF-{key}-%'"),
                         ("agentic_message", f"run_id LIKE 'RUN-{key}-%'"),
                         ("agentic_workflow_run", f"alert_id = '{hero_alert_id}'"),
                         ("agentic_decision", f"alert_id = '{hero_alert_id}'"),
                         ("agentic_scenario", f"alert_id = '{hero_alert_id}'"),
                         ("agentic_run", f"alert_id = '{hero_alert_id}'"),
                         ("agentic_rca_evidence", f"alert_id = '{hero_alert_id}'"),
                         ("agentic_rca_finding", f"alert_id = '{hero_alert_id}'"),
                         ("agentic_value_realized", f"alert_id = '{hero_alert_id}'"),
                         ("agentic_alert", f"alert_id = '{hero_alert_id}'")]:
        query_uc(f"DELETE FROM agentic.{table} WHERE {where}")
    query_uc("DELETE FROM core.fact_delivery_plan_change WHERE change_id = 'CHG-0001'")
