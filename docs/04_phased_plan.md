# 4. Phased plan, decisions and access

Estimated 5-6 weeks.

| Phase | Scope | Status |
|---|---|---|
| 0 | Confirm workspace, Lakebase, model and agent stack | Blocked: workspace login not completed |
| 1 | Data model, DDL and hero seed | Done (this repo) |
| 2 | Background data (about 5k shipments over 13 weeks: `fact_shipment_actual`, `kpi_target`, `kpi_daily`), calibrated to the UI KPIs (89.6, 92.6, 94.8, 93.6), plus the gold KPI SQL job | Not started |
| 3 | App API wired to the UI (FastAPI, SSE, demo control) | Not started |
| 4 | Agents and deterministic tools, Lakebase state machine, human-in-the-loop | Not started |
| 5 | Genie chatbot on landing and RCA | Not started |
| 6 | Hardening, golden-run fallback, rehearsal | Not started |

## Decisions needed
1. Is the agent framework mandated by PepsiCo, or can LangGraph be used?
2. Which LLM is approved?
3. Is Lakebase enabled in the workspace? Instance name and region?
4. Chatbot: Genie, or a custom agent?
5. Are KPIs 40-42 (OTD, on-time dispatch, dwell time) valid additions? (Nilmadhab)
6. Next-day option OTIF: keep $2,200 as in the UI, or higher as Nilmadhab said?
7. GR-4 approver: coordinator (UI) or manager (call)? The seed uses manager.

## Access needed to create tables and load mock data
- Workspace URL and cloud (AWS), catalog and schema names or permission to create `tct_demo`, a SQL warehouse ID (serverless preferred).
- Auth: OAuth login through the Databricks CLI (preferred) or a short-lived personal access token, on a dev workspace.
- Permissions: USE CATALOG, CREATE SCHEMA, CREATE TABLE, a volume for CSVs or CAN USE on the warehouse.
- Lakebase: permission to create the database and the `ops` schema.
- Later: Apps deploy rights, Model Serving access, a Genie space.

## Connection status
The Databricks CLI was installed and OAuth login was attempted. The macOS Keychain refused the token, and the browser sign-in timed out. Not connected yet. Nothing has been created in the workspace.

## Next steps
1. Complete the Databricks login (plaintext token cache or a personal access token).
2. List warehouses, catalogs and Lakebase instances; confirm names.
3. Run the UC and Lakebase DDL, load `seed/pre_state`, verify row counts.
4. Build Phase 2 background data.
