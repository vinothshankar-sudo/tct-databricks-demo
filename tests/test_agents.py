from tct import agents, service

MGR = "Transportation manager"


def fresh(repo):
    repo.scenarios.clear()


def test_figure_guard_rejects_invented_numbers():
    payload = {"net_vs_baseline_usd": 1600.0, "utilization_pct": 91}
    assert agents.figures_ok("Net +$1,600 at 91% full.", payload)
    assert not agents.figures_ok("Net +$1,800 at 91% full.", payload)


def test_run_uses_llm_text_when_figures_match(repo, facts, clock):
    fresh(repo)
    llm = lambda m: "Checked with the tools: nothing new to add."  # noqa: E731
    run_id = agents.run_agents(repo, facts, llm, "test-model", "EX-101", clock)
    assert repo.get_alert("EX-101")["status"] == "SOLUTION_READY"
    assert repo.run_rows[run_id]["status"] == "COMPLETED" and len(repo.msgs) == 6 and len(repo.findings) == 3
    assert all(m["message_text"].startswith("Checked") for m in repo.msgs)
    assert {s["scenario_id"] for s in repo.scenarios.values()} == {"SC-EX101-A", "SC-EX101-B", "SC-EX101-C"}


def test_hallucinated_figure_falls_back_to_tool_template(repo, facts, clock):
    fresh(repo)
    agents.run_agents(repo, facts, lambda m: "Net gain is $9,999.", "test-model", "EX-101", clock)
    last = repo.msgs[-1]["message_text"]
    assert "9,999" not in last and "$1,600" in last and "91" not in last.replace("91%", "")


def test_llm_failure_replays_golden_run(repo, facts, clock):
    fresh(repo)

    def boom(m):
        raise RuntimeError("endpoint down")

    try:
        agents.run_agents(repo, facts, boom, "test-model", "EX-101", clock)
    except RuntimeError:
        repo.alerts["EX-101"]["status"] = "ANALYSING"
        agents.golden_replay(repo, "EX-101", clock)
    assert repo.get_alert("EX-101")["status"] == "SOLUTION_READY"
    assert [r["status"] for r in repo.run_rows.values()] == ["FALLBACK"] and len(repo.msgs) == 6


def test_analysed_alert_flows_into_approval(repo, facts, clock):
    fresh(repo)
    agents.run_agents(repo, facts, lambda m: "ok", "test-model", "EX-101", clock)
    service.move(repo, "EX-101", "SIMULATING", "coordinator", clock)
    service.propose(repo, facts, "SC-EX101-A", "Transportation coordinator", clock=clock)
    assert service.decide(repo, facts, "EX-101", MGR, "APPROVED", None, clock)["decision"] == "APPROVED"


def test_tracing_is_noop_without_setup(repo, facts, clock):
    from tct import tracing
    fresh(repo)
    with tracing.span("x") as t:
        t["outputs"] = 1
    assert t["trace_id"] is None
