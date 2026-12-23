# TCT app skeleton

FastAPI backend for the Databricks App. Endpoints:

| Path | What |
|---|---|
| `GET /api/health[?deep=true]` | Liveness; deep also checks the SQL warehouse and Lakebase |
| `GET /api/kpis?region=All&days=91&kpi=3,4,40,41` | Gold KPIs from `tct_demo.gold.kpi_daily` with targets |
| `GET /api/ops/alerts` | Live alerts from Lakebase `ops.alert_live` |
| `GET /api/stream` | SSE stub (`hello`, then `heartbeat`); agent messages later |

## Run locally

```bash
python3 -m venv .venv && .venv/bin/pip install -r app/requirements.txt
databricks auth login --profile tct-dev --host https://dbc-269fab6f-fa01.cloud.databricks.com
export DATABRICKS_CONFIG_PROFILE=tct-dev   # add DATABRICKS_AUTH_STORAGE=plaintext if the Keychain refuses
cd app && ../.venv/bin/uvicorn main:app --port 8000
curl localhost:8000/api/health?deep=true
```

No secrets are stored: locally the SDK uses the CLI OAuth profile, and Lakebase uses a short-lived OAuth database credential.

## Deploy (not done yet)

`app.yaml` is ready. Deploying creates an app resource in the dev workspace, so confirm first. The app's service principal then needs `USE CATALOG`/`USE SCHEMA`/`SELECT` on `tct_demo`, `CAN USE` on warehouse `611f911233fa6c9f`, and a Lakebase role with grants on schema `ops`.
