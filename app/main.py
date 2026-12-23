"""TCT demo API skeleton: health, gold KPIs (Unity Catalog), ops state (Lakebase) and an SSE stream stub.
Agents, the approval state machine and the golden-run fallback are later phases."""
import asyncio
import json
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import clients
import config
from tct import agents, seeding, service, sync, tools, tracing
from tct.repo import PgRepo
from tct.state_machine import GuardrailViolation, InvalidTransition, NotAuthorised

app = FastAPI(title="TCT demo API", version="0.1.0")

KPI_SQL = """
SELECT d.kpi_no, c.kpi_name, c.unit, c.direction, d.region, d.numerator, d.denominator,
       CASE WHEN d.denominator IS NULL THEN d.numerator
            ELSE d.numerator / NULLIF(d.denominator, 0) * CASE WHEN c.unit = '%' THEN 100 ELSE 1 END END AS value,
       t.target_value
FROM (SELECT kpi_no, region, SUM(numerator) AS numerator, SUM(denominator) AS denominator
      FROM gold.kpi_daily
      WHERE region = :region AND kpi_date > date_sub((SELECT MAX(kpi_date) FROM gold.kpi_daily), :days)
      GROUP BY kpi_no, region) d
JOIN gold.kpi_catalog c ON c.kpi_no = d.kpi_no
LEFT JOIN gold.kpi_target t ON t.kpi_no = d.kpi_no AND t.region = d.region
ORDER BY d.kpi_no
"""


def _check(fn) -> dict:
    start = time.time()
    try:
        fn()
        return {"ok": True, "ms": round((time.time() - start) * 1000)}
    except Exception as exc:  # health must report, not raise
        return {"ok": False, "error": str(exc)[:200]}


@app.get("/api/health")
def health(deep: bool = False):
    """Liveness by default; deep=true also checks the warehouse and Lakebase."""
    body = {"status": "ok", "time": datetime.now(timezone.utc).isoformat()}
    if deep:
        body["unity_catalog"] = _check(lambda: clients.query_uc("SELECT 1"))
        body["lakebase"] = _check(lambda: clients.query_ops("SELECT 1"))
        body["status"] = "ok" if all(body[k]["ok"] for k in ("unity_catalog", "lakebase")) else "degraded"
    return body


@app.get("/api/kpis")
def kpis(region: str = "All", days: int = Query(91, ge=1, le=366), kpi: str | None = None):
    """Gold KPIs aggregated over the last `days` days, with targets where defined. Every figure comes from gold.kpi_daily."""
    rows = clients.query_uc(KPI_SQL, {"region": region, "days": days})
    if kpi:
        wanted = {k.strip() for k in kpi.split(",")}
        rows = [r for r in rows if r["kpi_no"] in wanted]
    return {"region": region, "days": days, "kpis": rows}


@app.get("/api/ops/alerts")
def alerts(limit: int = Query(50, ge=1, le=200)):
    """Live alerts from Lakebase ops.alert_live (empty until the reset job loads pre_state into Lakebase)."""
    try:
        return {"alerts": clients.query_ops("SELECT * FROM ops.alert_live ORDER BY alert_id LIMIT %s", (limit,))}
    except Exception as exc:
        raise HTTPException(503, f"Lakebase unavailable: {str(exc)[:200]}")


tracing.setup()


def repo() -> PgRepo:
    return PgRepo(clients.lakebase_connection)


_FACTS: dict[str, dict] = {}


def facts_for(alert_id: str) -> dict:
    """Planning facts for an alert, read once from Unity Catalog and cached until reset or injection."""
    if alert_id not in _FACTS:
        alert = repo().get_alert(alert_id)
        if alert is None:
            raise HTTPException(404, "alert not found")
        _FACTS[alert_id] = tools.fetch_facts(clients.query_uc, {k: (float(v) if k.endswith("_usd") and v is not None else v)
                                                                 for k, v in alert.items()})
    return _FACTS[alert_id]


def _guard(fn):
    try:
        return fn()
    except (InvalidTransition,) as exc:
        raise HTTPException(409, str(exc))
    except NotAuthorised as exc:
        raise HTTPException(403, str(exc))
    except GuardrailViolation as exc:
        raise HTTPException(422, {"guardrail_failures": exc.failures})
    except (ValueError, KeyError) as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/alerts")
def list_alerts():
    return {"alerts": repo().list_alerts()}


@app.get("/api/alerts/{alert_id}")
def alert_detail(alert_id: str):
    r = repo()
    alert = r.get_alert(alert_id)
    if alert is None:
        raise HTTPException(404, "alert not found")
    return {"alert": alert, "run": r.latest_run(alert_id), **r.alert_detail(alert_id)}


class DemoControl(BaseModel):
    mode: str | None = None  # LIVE or GOLDEN_FALLBACK
    approval_path: str | None = None  # APPROVE or OVERRIDE (which path the scripted demo takes)


@app.get("/api/demo/control")
def get_control():
    return repo().demo_control()


@app.post("/api/demo/control")
def set_control(body: DemoControl):
    _guard(lambda: repo().set_demo_control(body.mode, body.approval_path))
    return repo().demo_control()


@app.post("/api/demo/reset")
def demo_reset():
    _FACTS.clear()
    seeding.reset_uc(clients.query_uc)
    return seeding.reset(repo())


@app.post("/api/demo/inject")
def demo_inject():
    """The late factory message: writes the plan change to UC and creates the hero alert EX-101 (OPEN)."""
    _FACTS.clear()
    alert = _guard(lambda: seeding.inject(repo()))
    seeding.inject_uc(clients.query_uc)
    return alert


@app.post("/api/alerts/{alert_id}/run")
def run_alert(alert_id: str):
    """Start the agent run in the background; follow it on /api/stream/{run_id}. Falls back to the golden run on failure."""
    r = repo()
    alert = r.get_alert(alert_id)
    if alert is None:
        raise HTTPException(404, "alert not found")
    if alert["status"] != "OPEN":
        raise HTTPException(409, f"alert is {alert['status']}, not OPEN")
    run_id = agents.new_run_id(alert_id)
    use_golden = r.demo_control()["mode"] == "GOLDEN_FALLBACK"

    def work():
        rr = repo()
        try:
            if use_golden:
                raise RuntimeError("golden fallback mode")
            agents.run_agents(rr, facts_for(alert_id), clients.llm_chat, config.LLM_ENDPOINT, alert_id,
                              pause=lambda: time.sleep(1.0), run_id=run_id)
        except Exception:
            agents.golden_replay(rr, alert_id, run_id=run_id)

    threading.Thread(target=work, daemon=True).start()
    return {"started": True, "mode": "GOLDEN_FALLBACK" if use_golden else "LIVE", "run_id": run_id}


class Simulation(BaseModel):
    factory_ready_ts: datetime | None = None
    customer_delay_h: float = tools.ACCEPTED_DELAY_H
    role: str = "Transportation coordinator"


@app.post("/api/alerts/{alert_id}/simulate")
def simulate(alert_id: str, body: Simulation):
    """Re-run the scenario tool with the slider values; every figure comes from tools.compute_scenarios."""
    def go():
        r = repo()
        alert = r.get_alert(alert_id)
        if alert["status"] == "SOLUTION_READY":
            service.move(r, alert_id, "SIMULATING", body.role)
        elif alert["status"] not in ("SIMULATING", "AWAITING_APPROVAL"):
            raise InvalidTransition(f"cannot simulate while {alert['status']}")
        elif alert["status"] == "AWAITING_APPROVAL":
            service.move(r, alert_id, "SIMULATING", body.role)
        scenarios = tools.compute_scenarios(facts_for(alert_id), body.factory_ready_ts, body.customer_delay_h)
        for s in scenarios:
            r.upsert_scenario({**s, "params_json": {"factory_ready_ts": str(body.factory_ready_ts),
                                                     "customer_delay_h": body.customer_delay_h}})
        return {"scenarios": scenarios}
    return _guard(go)


class Proposal(BaseModel):
    scenario_id: str
    role: str = "Transportation coordinator"
    factory_ready_ts: datetime | None = None
    customer_delay_h: float = tools.ACCEPTED_DELAY_H


@app.post("/api/alerts/{alert_id}/propose")
def propose(alert_id: str, body: Proposal):
    return _guard(lambda: service.propose(repo(), facts_for(alert_id), body.scenario_id, body.role,
                                          body.factory_ready_ts, body.customer_delay_h))


class Decision(BaseModel):
    role: str
    decision: str  # APPROVED or OVERRIDDEN
    reason: str | None = None


@app.post("/api/alerts/{alert_id}/decision")
def decision(alert_id: str, body: Decision):
    """Approval is the Lakebase state machine: APPROVED runs the workflow; OVERRIDDEN logs the reason and keeps the plan."""
    return _guard(lambda: service.decide(repo(), facts_for(alert_id), alert_id, body.role, body.decision, body.reason))


class Chat(BaseModel):
    question: str
    conversation_id: str | None = None


@app.post("/api/chat")
def chat(body: Chat):
    """KPI chatbot: proxies the Genie space over tct_demo.gold (ad-hoc questions answered with SQL)."""
    if not config.GENIE_SPACE_ID:
        raise HTTPException(503, "GENIE_SPACE_ID is not configured")
    try:
        return clients.genie_ask(body.question, body.conversation_id)
    except Exception as exc:
        raise HTTPException(502, f"Genie request failed: {exc}")


@app.post("/api/sync")
def sync_to_uc():
    """Copy ops history to the UC agentic tables."""
    return sync.sync_all(lambda q: repo()._run(q), clients.query_uc)


@app.get("/api/stream")
async def stream_stub(interval: float = Query(5.0, ge=0.1, le=60), max_events: int | None = Query(None, ge=1)):
    """Heartbeat stream (kept for connectivity checks)."""
    async def gen():
        yield f"event: hello\ndata: {json.dumps({'message': 'tct stream connected'})}\n\n"
        n = 0
        while max_events is None or n < max_events:
            await asyncio.sleep(interval)
            n += 1
            yield f"event: heartbeat\ndata: {json.dumps({'n': n, 'time': datetime.now(timezone.utc).isoformat()})}\n\n"
    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/stream/{run_id}")
async def stream_run(run_id: str, wait_s: float = Query(120, ge=1, le=600)):
    """SSE of the agent-to-agent messages of a run, in order, until the run completes."""
    r = repo()

    async def gen():
        seq, deadline = 0, time.time() + wait_s
        while time.time() < deadline:
            for m in await asyncio.to_thread(r.messages, run_id, seq):
                seq = m["seq"]
                yield f"event: message\ndata: {json.dumps(m, default=str)}\n\n"
            run = await asyncio.to_thread(r.run, run_id)
            if run and run["status"] != "RUNNING":
                if not await asyncio.to_thread(r.messages, run_id, seq):
                    yield f"event: done\ndata: {json.dumps({'status': run['status']})}\n\n"
                    return
            await asyncio.sleep(0.5)
        yield "event: timeout\ndata: {}\n\n"
    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


STATIC = Path(__file__).parent / "static"
if STATIC.is_dir():
    app.mount("/", StaticFiles(directory=STATIC, html=True), name="ui")
