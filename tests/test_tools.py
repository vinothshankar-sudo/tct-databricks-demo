from datetime import datetime, timezone

from tct import tools


def by_id(scs):
    return {s["scenario_id"][-1]: s for s in scs}


def test_hero_scenarios_match_ui_figures(facts):
    s = by_id(tools.compute_scenarios(facts))
    assert (s["A"]["utilization_pct"], s["A"]["net_vs_baseline_usd"], s["A"]["ui_headline_usd"]) == (91, 1600, 1600)
    assert s["A"]["cancel_cost_usd"] == 500 and s["A"]["incremental_cost_usd"] == 100 and s["A"]["arrival_delay_h"] == 2
    assert s["A"]["is_recommended"] and not s["B"]["is_recommended"]
    assert (s["B"]["utilization_pct"], s["B"]["ui_headline_usd"]) == (61, -2200)
    assert s["C"]["otif_fine_usd"] == 2200 and s["C"]["arrival_delay_h"] == 24


def test_later_factory_ready_breaks_accepted_delay(facts):
    late = datetime(2026, 12, 21, 20, 0, tzinfo=timezone.utc).astimezone()
    a = by_id(tools.compute_scenarios(facts, factory_ready_ts=late.replace(hour=20)))["A"]
    assert a["arrival_delay_h"] > 2 and a["otif_fine_usd"] == 2200 and a["net_vs_baseline_usd"] < 0


def test_guardrail_gr4_pass_and_fail(facts, repo):
    gr = repo.get_guardrail("GR-4")
    a = repo.get_scenario("SC-EX101-A")
    assert tools.check_guardrail(gr, a, facts)["passed"]
    assert not tools.check_guardrail(gr, {**a, "arrival_delay_h": 5}, facts)["passed"]
    assert not tools.check_guardrail(gr, {**a, "direct_cost_usd": 1600}, facts)["passed"]
    shortage = [{**i, "shortage_flag": "True"} if i["sku_id"] == "SKU-LAYS-CLS-OLD" else i for i in facts["inventory"]]
    assert not tools.check_guardrail(gr, a, {**facts, "inventory": shortage})["passed"]


def test_fleet_option_needs_driver_and_slot(facts):
    depart = datetime.fromisoformat("2026-12-21T17:00:00+01:00")
    opt = tools.fleet_option(facts, depart)
    assert opt["ok"] and opt["driver"]["driver_name"] == "M. Kowalski" and opt["yard_slot"]["dock_door"] == "B7"
    assert not tools.fleet_option(facts, datetime.fromisoformat("2026-12-21T03:00:00+01:00"))["ok"]
