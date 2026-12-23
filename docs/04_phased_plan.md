# 4. Phased plan, decisions and access

Estimated 5-6 weeks.

| Phase | Scope | Status |
|---|---|---|
| 0 | Confirm workspace, Lakebase, model and agent stack | Workspace, UC catalog `tct_demo`, warehouse and Lakebase `tct-demo-db` confirmed; model and agent stack still open |
| 1 | Data model, DDL and hero seed | Done (this repo) |
| 2 | Background data (about 5k shipments over 13 weeks: `fact_shipment_actual`, `kpi_target`, `kpi_daily`), calibrated to the UI KPIs (89.6, 92.6, 94.8, 93.6), plus the gold KPI SQL job | Done in dev (UC `tct_demo`): 5,040 loads, 5,625 tenders; gold job `ddl/03_gold_kpi_daily.sql`. KPI #42 dwell and the order-based KPIs are not yet computed |
| 3 | App API wired to the UI (FastAPI, SSE, demo control) | Not started |
| 4 | Agents and deterministic tools, Lakebase state machine, human-in-the-loop | Done and deployed to `tct-demo`: tools, state machine (approve and OVERRIDDEN), decision/task logging, sync to UC `agentic.*`, supervisor with `databricks-meta-llama-3-3-70b-instruct` (figure guard: any number the LLM writes must come from a tool, else template text), golden-run fallback, API (`/api/demo/*`, `/api/alerts/*`, `/api/stream/{run_id}`, `/api/sync`), 16 tests. Flow: reset, inject, run, simulate, propose, decision. MLflow tracing: each agent run is traced (root agent span, compute_scenarios, 6 LLM steps, build_rca) into experiment `/Users/vinoth.shankar@tigeranalytics.com/tct-demo-traces-uc`, stored in UC `tct_demo.traces` (the app's egress blocks workspace trace storage), trace id in `agentic_run.mlflow_trace_id`. Scenario C computes 27 pallets / 91%; the docs' 28 pallets / 92% (1430 cases) is inconsistent with scenario A's cargo (27 pallets, 1480 cases) and is left as is. Genie remains |
| 5 | Genie chatbot on landing and RCA | Genie space `TCT KPI assistant` (id `01f1fe9f27381c90863eb5af35716fe7`, over `tct_demo.gold`, created by `scripts/genie_space.py`) answers match gold (89.6 / 92.6 / 94.8 / 93.6); app proxy `POST /api/chat` deployed (service principal has CAN_RUN). Landing/RCA UI wiring remains |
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
Connected to the dev workspace with a CLI OAuth profile (`tct-dev`). Done in `tct_demo`: UC DDL (38 tables, 3 views), `seed/pre_state` loaded (row counts verified), Lakebase instance `tct-demo-db` with schema `ops` (18 tables), and the Phase 2 background data and gold KPI job (see below).

## Phase 2 result (computed from `gold.kpi_daily`, region All, 13 weeks to 2026-12-20)
| KPI | Computed | UI value |
|---|---|---|
| Carrier acceptance (#4) | 89.6% (5,040 / 5,625 tenders) | 89.6% |
| Tender on-time (#3) | 92.6% (4,667 / 5,040 first tenders) | 92.6% |
| OTD (#40) | 94.8% (4,778 / 5,040) | 94.8% |
| On-time dispatch (#41) | 93.6% (4,717 / 5,040) | 93.6% |

Regenerate and reload: `python3 scripts/generate_background_data.py`, `python3 scripts/databricks_sql.py load-background`, `python3 scripts/databricks_sql.py run ddl/03_gold_kpi_daily.sql`. Assumptions are listed in the generator header (freight from the assumed hero baseline, new regional carriers and lanes, 0 min grace, targets only where the docs state them).

## Next steps
2. Phase 3: app API wired to the UI. Skeleton done (`app/`: health, KPIs from UC, ops from Lakebase, SSE stub, app.yaml). Deployed to the dev workspace as app `tct-demo`; agents, approval state machine and UI wiring remain.
3. Decide on #42 dwell (needs E7/E9 for background loads, which changes the loads-clean header counter) and the order-based KPIs.
