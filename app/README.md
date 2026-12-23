# TCT app skeleton

FastAPI backend for the Databricks App. Endpoints:

| Path | What |
|---|---|
| `GET /api/health[?deep=true]` | Liveness; deep also checks the SQL warehouse and Lakebase |
| `GET /api/kpis?region=All&days=91&kpi=3,4,40,41` | Gold KPIs from `tct_demo.gold.kpi_daily` with targets |
| `GET /api/ops/alerts` | Live alerts from Lakebase `ops.alert_live` |
| `GET /api/stream` | SSE stub (`hello`, then `heartbeat`); agent messages later |

## Agent layer, increment 1 (no LLM yet)

`app/tct/`: `state_machine.py` (alert states, approver tiers), `tools.py` (deterministic utilization, scenario, guardrail, fleet, weather and task tools), `repo.py` (Lakebase ops access), `service.py` (propose / decide: APPROVED runs the workflow, OVERRIDDEN logs the reason and leaves the plan unchanged), `sync.py` (ops to UC `agentic.*` MERGE), `seeding.py` (reset / inject).

```bash
.venv/bin/pip install pytest && .venv/bin/python -m pytest tests -q          # 11 tests, no workspace needed
DATABRICKS_CONFIG_PROFILE=tct-dev .venv/bin/python scripts/integration_check.py approve   # or override; dev workspace
```

## Run locally

```bash
python3 -m venv .venv && .venv/bin/pip install -r app/requirements.txt
databricks auth login --profile tct-dev --host https://dbc-269fab6f-fa01.cloud.databricks.com
export DATABRICKS_CONFIG_PROFILE=tct-dev   # add DATABRICKS_AUTH_STORAGE=plaintext if the Keychain refuses
cd app && ../.venv/bin/uvicorn main:app --port 8000
curl localhost:8000/api/health?deep=true
```

No secrets are stored: locally the SDK uses the CLI OAuth profile, and Lakebase uses a short-lived OAuth database credential.

## Deploy (done, dev workspace)

App `tct-demo`: https://tct-demo-7474650254111396.aws.databricksapps.com (SSO required; call with an OAuth bearer token).

```bash
databricks apps create --json @app.json   # resources: sql_warehouse 611f911233fa6c9f CAN_USE, database tct-demo-db CAN_CONNECT_AND_CREATE
# upload app/ files to /Workspace/Users/<you>/tct-demo-app, then:
databricks apps deploy tct-demo --source-code-path /Workspace/Users/<you>/tct-demo-app
```

Grants for the app service principal (client id shown by `databricks apps get tct-demo`):
- UC: `USE CATALOG` on `tct_demo`, `USE SCHEMA` + `SELECT` on `tct_demo.gold` (widen when agents need more).
- Lakebase: `GRANT USAGE ON SCHEMA ops` and `GRANT SELECT ON ALL TABLES IN SCHEMA ops` (read only for now).
