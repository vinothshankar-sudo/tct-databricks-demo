"""End-to-end check against the dev workspace (UC via the warehouse, Lakebase ops, no LLM):
reset -> inject -> tools -> propose -> approve or override -> sync to UC -> verify -> reset.
Usage: DATABRICKS_CONFIG_PROFILE=tct-dev python3 scripts/integration_check.py [approve|override]"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import clients  # noqa: E402
from tct import seeding, service, sync, tools  # noqa: E402
from tct.repo import PgRepo  # noqa: E402

path = sys.argv[1] if len(sys.argv) > 1 else "approve"
repo = PgRepo(clients.lakebase_connection)
seeding.reset_uc(clients.query_uc)
print("reset", seeding.reset(repo))
seeding.inject_uc(clients.query_uc)
alert = seeding.inject(repo)
facts = tools.fetch_facts(clients.query_uc, {k: (float(v) if k.endswith("_usd") else v) for k, v in alert.items()})
scenarios = tools.compute_scenarios(facts)
for s in scenarios:
    print(s["scenario_id"], s["utilization_pct"], s["net_vs_baseline_usd"], s["ui_headline_usd"], s["is_recommended"])
    repo.upsert_scenario(s)
for st in ("ANALYSING", "SOLUTION_READY", "SIMULATING"):
    service.move(repo, "EX-101", st, "agent")
best = next(s for s in scenarios if s["is_recommended"])
print("proposed", service.propose(repo, facts, best["scenario_id"], "Transportation coordinator")["decision_id"])
if path == "approve":
    final = service.decide(repo, facts, "EX-101", "Transportation manager", "APPROVED", None)
else:
    final = service.decide(repo, facts, "EX-101", "Transportation manager", "OVERRIDDEN",
                           "Customer will not accept a later arrival; keep 3PL plan")
print("decided", final["decision"], repo.get_alert("EX-101")["status"])
print("synced", sync.sync_all(lambda q: repo._run(q), clients.query_uc))
for t in ("agentic_alert", "agentic_decision", "agentic_workflow_task", "agentic_notification_outbox"):
    print(t, clients.query_uc(f"SELECT COUNT(*) AS n FROM agentic.{t} WHERE "
                              + ("task_id LIKE 'TSK-EX101-%'" if "task" in t or "outbox" in t else "alert_id = 'EX-101'")))
