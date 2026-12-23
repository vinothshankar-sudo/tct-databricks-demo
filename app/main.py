"""TCT demo API skeleton: health, gold KPIs (Unity Catalog), ops state (Lakebase) and an SSE stream stub.
Agents, the approval state machine and the golden-run fallback are later phases."""
import asyncio
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles

import clients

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


@app.get("/api/stream")
async def stream(interval: float = Query(5.0, ge=0.1, le=60), max_events: int | None = Query(None, ge=1)):
    """SSE stub. Later this streams agent-to-agent messages for a run; for now it sends `hello` then `heartbeat` events."""
    async def gen():
        yield f"event: hello\ndata: {json.dumps({'message': 'tct stream connected'})}\n\n"
        n = 0
        while max_events is None or n < max_events:
            await asyncio.sleep(interval)
            n += 1
            yield f"event: heartbeat\ndata: {json.dumps({'n': n, 'time': datetime.now(timezone.utc).isoformat()})}\n\n"
    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


STATIC = Path(__file__).parent / "static"
if STATIC.is_dir():
    app.mount("/", StaticFiles(directory=STATIC, html=True), name="ui")
