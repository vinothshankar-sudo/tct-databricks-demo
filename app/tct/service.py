"""Approval workflow on top of the Lakebase alert state machine.

propose()  SIMULATING -> AWAITING_APPROVAL (guardrail checked, PENDING decision logged)
decide()   AWAITING_APPROVAL -> APPROVED -> EXECUTING -> RESOLVED, or -> OVERRIDDEN (plan unchanged, exposure stays open)
Every decision (append-only) and every workflow task is written to ops.*; sync.py copies them to the UC agentic tables."""
from datetime import datetime, timezone

from . import tools
from .state_machine import GuardrailViolation, InvalidTransition, NotAuthorised, check_approver, check_transition

__all__ = ["propose", "decide", "move", "GuardrailViolation", "InvalidTransition", "NotAuthorised"]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _compact(alert_id: str) -> str:
    return alert_id.replace("-", "")


def move(repo, alert_id: str, target: str, actor: str = "system", clock=_now) -> dict:
    """Validated alert transition. Raises InvalidTransition on an illegal or lost-race move."""
    alert = repo.get_alert(alert_id)
    if alert is None:
        raise KeyError(alert_id)
    check_transition(alert["status"], target)
    if not repo.transition_alert(alert_id, alert["status"], target, clock() if target == "RESOLVED" else None):
        raise InvalidTransition(f"{alert_id} changed concurrently; reload and retry")
    repo.audit("alert", alert_id, f"MOVE_{target}", actor, {"status": alert["status"]}, {"status": target})
    return repo.get_alert(alert_id)


def propose(repo, facts: dict, scenario_id: str, role: str, sim_factory_ready_ts=None,
            sim_customer_delay_h=tools.ACCEPTED_DELAY_H, clock=_now) -> dict:
    alert = repo.get_alert(facts["alert"]["alert_id"])
    scenario = repo.get_scenario(scenario_id)
    if scenario is None or scenario["alert_id"] != alert["alert_id"]:
        raise KeyError(scenario_id)
    guardrail = repo.get_guardrail(alert["guardrail_id"])
    result = tools.check_guardrail(guardrail, scenario, facts, float(sim_customer_delay_h))
    if not result["passed"]:
        raise GuardrailViolation(result["failures"])
    with repo.transaction():
        move(repo, alert["alert_id"], "AWAITING_APPROVAL", role, clock)
        n = len(repo.decisions(alert["alert_id"])) + 1
        dec = {"decision_id": f"DEC-{_compact(alert['alert_id'])}-{n:03d}", "alert_id": alert["alert_id"],
               "scenario_id": scenario_id, "proposed_by_role": role, "proposed_ts": clock(),
               "sim_factory_ready_ts": sim_factory_ready_ts, "sim_customer_delay_h": sim_customer_delay_h,
               "approver_role": None, "decision": "PENDING", "reason": None, "decided_ts": None,
               "guardrail_id": alert["guardrail_id"]}
        repo.insert_decision(dec)
    return dec


def decide(repo, facts: dict, alert_id: str, approver_role: str, decision: str, reason: str | None,
           actor_agent_clock=_now) -> dict:
    """Record the approver's decision and run the matching workflow. A denial never touches the plan."""
    clock = actor_agent_clock
    if decision not in ("APPROVED", "OVERRIDDEN"):
        raise ValueError("decision must be APPROVED or OVERRIDDEN")
    alert = repo.get_alert(alert_id)
    if alert is None:
        raise KeyError(alert_id)
    if alert["status"] != "AWAITING_APPROVAL":
        raise InvalidTransition(f"{alert_id} is {alert['status']}, not AWAITING_APPROVAL")
    check_approver(approver_role, alert["approval_tier"])
    if decision == "OVERRIDDEN" and not (reason and reason.strip()):
        raise ValueError("an override reason is required")
    pending = [d for d in repo.decisions(alert_id)]
    last = pending[-1]
    if last["decision"] != "PENDING":
        raise InvalidTransition("no pending proposal to decide")
    scenario = repo.get_scenario(last["scenario_id"])

    with repo.transaction():
        n = len(pending) + 1
        final = {**last, "decision_id": f"DEC-{_compact(alert_id)}-{n:03d}", "approver_role": approver_role,
                 "decision": decision, "reason": reason or "Approved as proposed", "decided_ts": clock()}
        repo.insert_decision(final)
        move(repo, alert_id, decision, approver_role, clock)
        if decision == "APPROVED":
            _run_workflow(repo, facts, alert, scenario, final, tools_for="approve", clock=clock)
        else:
            _run_workflow(repo, facts, alert, scenario, final, tools_for="override", clock=clock)
    return final


def _run_workflow(repo, facts, alert, scenario, decision, tools_for, clock):
    n = decision["decision_id"].rsplit("-", 1)[1]
    wf_id = f"WF-{_compact(alert['alert_id'])}-{n}"
    approve = tools_for == "approve"
    if approve:
        fleet = tools.fleet_option(facts, scenario["depart_ts"])
        if not fleet["ok"]:
            raise InvalidTransition("own-fleet option is no longer available (driver or yard slot)")
        specs = tools.approved_tasks(facts, scenario, fleet)
        move(repo, alert["alert_id"], "EXECUTING", "Execution agent", clock)
    else:
        specs = tools.override_tasks(alert, decision)
    repo.insert_workflow_run({"workflow_run_id": wf_id, "alert_id": alert["alert_id"], "decision_id": decision["decision_id"],
                              "status": "RUNNING", "started_ts": clock(), "completed_ts": None})
    for seq, spec in enumerate(specs, 1):
        task_id = f"TSK-{_compact(alert['alert_id'])}-{n}-{seq:02d}"
        repo.insert_task({"task_id": task_id, "workflow_run_id": wf_id, "seq": seq, "task_name": spec["task_name"],
                          "channel": spec["channel"], "target": spec["target"], "actor_agent": spec["actor"],
                          "status": "RUNNING", "started_ts": clock(), "completed_ts": None, "result_note": None})
        if spec.get("outbox", True) and spec["channel"] != "DB":
            # Queued only: nothing is sent during the demo
            repo.insert_outbox({"message_id": f"OUT-{_compact(alert['alert_id'])}-{n}-{seq:02d}", "task_id": task_id,
                                "channel": spec["channel"], "recipient": spec["target"], "subject": spec["subject"],
                                "body": spec["body"], "status": "QUEUED", "sent_ts": None})
        repo.update_task(task_id, status="DONE", completed_ts=clock(), result_note=spec["note"])
    repo.update_workflow_run(wf_id, status="COMPLETED" if approve else "COMPLETED_OVERRIDE", completed_ts=clock())
    if approve:
        move(repo, alert["alert_id"], "RESOLVED", "Execution agent", clock)
        repo.upsert_value({"alert_id": alert["alert_id"], "saving_usd": scenario["net_vs_baseline_usd"],
                           "avoided_lost_sales_usd": alert["lost_sales_usd"], "calculated_ts": clock(),
                           "basis": "OTIF fine avoided less cancellation and fleet premium; lost sales avoided shown separately"})
