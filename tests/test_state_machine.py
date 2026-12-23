import pytest

from tct import service, tools
from tct.state_machine import GuardrailViolation, InvalidTransition, NotAuthorised

MGR, COORD = "Transportation manager", "Transportation coordinator"


def to_awaiting(repo, facts, clock):
    for s in ("ANALYSING", "SOLUTION_READY", "SIMULATING"):
        service.move(repo, "EX-101", s, "agent", clock)
    return service.propose(repo, facts, "SC-EX101-A", COORD, clock=clock)


def test_illegal_transitions_are_rejected(repo, clock):
    with pytest.raises(InvalidTransition):
        service.move(repo, "EX-101", "AWAITING_APPROVAL", "x", clock)
    with pytest.raises(InvalidTransition):
        service.move(repo, "EX-101", "RESOLVED", "x", clock)


def test_propose_logs_pending_and_awaits(repo, facts, clock):
    d = to_awaiting(repo, facts, clock)
    assert d["decision"] == "PENDING" and repo.get_alert("EX-101")["status"] == "AWAITING_APPROVAL"


def test_failing_guardrail_blocks_proposal(repo, facts, clock):
    for s in ("ANALYSING", "SOLUTION_READY", "SIMULATING"):
        service.move(repo, "EX-101", s, "agent", clock)
    with pytest.raises(GuardrailViolation):
        service.propose(repo, facts, "SC-EX101-A", COORD, sim_customer_delay_h=1, clock=clock)
    assert repo.get_alert("EX-101")["status"] == "SIMULATING"


def test_approval_executes_workflow_and_resolves(repo, facts, clock):
    to_awaiting(repo, facts, clock)
    final = service.decide(repo, facts, "EX-101", MGR, "APPROVED", None, clock)
    a = repo.get_alert("EX-101")
    assert final["decision"] == "APPROVED" and a["status"] == "RESOLVED" and a["resolved_ts"]
    assert [d["decision"] for d in repo.decisions("EX-101")] == ["PENDING", "APPROVED"]
    assert len(repo.tasks) == 7 and all(t["status"] == "DONE" for t in repo.tasks.values())
    assert all(m["status"] == "QUEUED" and m["sent_ts"] is None for m in repo.outbox) and len(repo.outbox) == 7
    assert repo.values["EX-101"]["saving_usd"] == 1600 and repo.values["EX-101"]["avoided_lost_sales_usd"] == 1640
    assert [x[2] for x in repo.audit_log if x[2].startswith("MOVE_")][-4:] == [
        "MOVE_AWAITING_APPROVAL", "MOVE_APPROVED", "MOVE_EXECUTING", "MOVE_RESOLVED"]


def test_manager_denial_logs_overridden_and_leaves_plan_unchanged(repo, facts, clock):
    to_awaiting(repo, facts, clock)
    scenario_before = dict(repo.get_scenario("SC-EX101-A"))
    final = service.decide(repo, facts, "EX-101", MGR, "OVERRIDDEN", "Customer will not accept a later arrival; keep 3PL plan", clock)
    a = repo.get_alert("EX-101")
    assert final["decision"] == "OVERRIDDEN" and final["reason"].startswith("Customer will not accept")
    assert a["status"] == "OVERRIDDEN" and a["resolved_ts"] is None
    assert not any(x[2] in ("MOVE_EXECUTING", "MOVE_RESOLVED") for x in repo.audit_log)
    assert repo.get_scenario("SC-EX101-A") == scenario_before and "EX-101" not in repo.values
    assert [t["task_name"] for t in repo.tasks.values()] == [
        "Log override reason", "Keep load plan unchanged", "Notify coordinator of override"]
    assert list(repo.runs.values())[0]["status"] == "COMPLETED_OVERRIDE"
    assert len(repo.outbox) == 1 and repo.outbox[0]["status"] == "QUEUED"


def test_override_needs_reason_and_authority(repo, facts, clock):
    to_awaiting(repo, facts, clock)
    with pytest.raises(NotAuthorised):
        service.decide(repo, facts, "EX-101", COORD, "APPROVED", None, clock)
    with pytest.raises(ValueError):
        service.decide(repo, facts, "EX-101", MGR, "OVERRIDDEN", "  ", clock)
    assert repo.get_alert("EX-101")["status"] == "AWAITING_APPROVAL"


def test_decision_cannot_be_repeated(repo, facts, clock):
    to_awaiting(repo, facts, clock)
    service.decide(repo, facts, "EX-101", MGR, "OVERRIDDEN", "no", clock)
    with pytest.raises(InvalidTransition):
        service.decide(repo, facts, "EX-101", MGR, "APPROVED", None, clock)
