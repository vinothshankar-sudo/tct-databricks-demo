# TCT Databricks demo: end-to-end handoff

Self-contained status for a fresh AI session (for example Claude) to continue without prior context. Contains no secrets. Repo: `vinothshankar-sudo/tct-databricks-demo`, working branch `vinothshankar-sudo-databricks-workspace-setup` (no PR opened). Read `README.md` and `docs/01`..`05` and `TCT_Data_Model.md` for the product background.

## 1. Goal and design rules

Live demo of PepsiCo's agentic **Transportation Control Tower (TCT)** on Databricks. Hero scenario: load `LOAD-WE-9014`, Rotterdam to Carrefour Warsaw (Doritos promo), alert `EX-101`. A factory delay (dispatch 15:00 to 17:00) makes the 3PL tender (EuroTrans Benelux) miss the window. Recommended fix: own-fleet swap plus trip clubbing (scenario A, 91% utilization, net +$1,600 vs baseline).

Design rules (from the user, verbatim):
- "tools calculate and the LLM reasons (every figure comes from a deterministic tool)".
- "Approval is a Lakebase state machine, and a manager denial logs OVERRIDDEN and leaves the plan unchanged."
- "Every decision and workflow task is logged and synced to the UC agentic tables."
- "A golden-run fallback must exist so the demo can't break."
- "Don't invent guardrail limits or freight costs beyond what the docs mark as illustrative or assumed."
- "Keep answers concise, ask one question at a time, and run only against the dev workspace I name."

Confidential: the original PepsiCo docs, the HTML prototype and the meeting recording are NOT in the repo and must never be added. Everything in the repo is derived or synthetic demo data.

## 2. Status by phase

| Phase | Status | Commit(s) |
|---|---|---|
| 0 Workspace setup | Done: catalog, 4 schemas, Lakebase, warehouse confirmed | n/a (workspace work) |
| 1 Data model, DDL, hero seed | Done | `d0339e7`, `360bf31`, `8d8067e` |
| 2 Background data and gold KPIs | Done | `b4d926d` |
| App skeleton and deploy | Done, deployed as `tct-demo` | `9f4c3c4`, `69f93a2` |
| 4 Agents, tools, state machine | Done and deployed | `6f7f41a`, `f0779a2` |
| MLflow tracing | Done and deployed | `96be0df` |
| 5 Genie chatbot and `/api/chat` | Done and deployed | `a900145` |
| 3 UI wiring, 6 hardening/rehearsal | NOT started | n/a |

### Verified numbers
- Seed loaded to UC from `seed/pre_state` with row counts verified against the CSVs (38 tables, 3 views at that point; now more, see section 4).
- Phase 2 row counts (UC): `core.fact_shipment_actual` 5,040; `gold.kpi_daily` 12,012; `gold.kpi_target` 16; `gold.kpi_catalog` 42; `core.fact_load` 5,446; `core.fact_tender` 5,626.
- Gold KPIs (region All, 91 days 2026-09-21..2026-12-20, SUM(numerator)/SUM(denominator)): carrier acceptance (kpi 4) **89.6%**, tender on-time (kpi 3) **92.6%**, OTD (kpi 40) **94.8%**, on-time dispatch (kpi 41) **93.59%**. Targets match the UI. Genie reproduces the same values.
- Scenarios from the deterministic tool: A = 27 pallets, 91%, net +$1,600 (headline +1600); B keep 3PL = 61%, headline -2200; C next-day = 27 pallets, 91%, headline -2200.
- Approval flow verified live on dev and on the deployed app: approve ends RESOLVED with 7 workflow tasks and 7 QUEUED outbox rows; manager denial ends OVERRIDDEN with run status `COMPLETED_OVERRIDE`, 3 tasks, plan unchanged, no value_realized row.
- 17 unit tests pass (`tests/`), live integration check in `scripts/integration_check.py`.

## 3. Pending / open items

1. **UI wiring (Phase 3):** the HTML prototype is not in the repo. `app/static/index.html` is only a placeholder. Wire the UI to the API endpoints in section 6 (alerts, SSE agent messages, simulate sliders, propose/decision, chat, demo control).
2. **Genie as an agent tool:** docs say "Genie space ... plus an agent tool". `/api/chat` exists (proxy), but the supervisor agent does not call Genie yet. Keep "every figure from a deterministic tool": if Genie is used by an agent, treat its SQL result rows as the tool output.
3. **Scenario C mismatch (flag to user):** docs' UI shows C = 28 pallets, 92%. The golden seed itself has C = 28 pallets / 1,430 cases / 17,600 kg while A (same cargo) = 27 pallets / 1,480 cases / 17,120 kg, which is inconsistent. The tool computes C = 27 / 91%. Not fudged. The golden-run fallback replays the doc's 28/92%.
4. **Phase 6 hardening and rehearsal:** golden-run toggle in the UI, rehearsal script, timing of the SSE pause (currently 1 s between agent messages in `app/main.py`).
5. **Role identity:** decision role currently comes from the request body; map SSO user to role (Coordinator 1, Manager 2) later.
6. **KPIs not computed:** KPI 42 and the order-based KPIs; most other catalog KPIs exist in `kpi_daily` only where the generator produces them.
7. **Open decisions from the docs:** approved agent framework and LLM at PepsiCo, next-day OTIF penalty, GR-4 approver (the $1,500 GR-4 limit is illustrative).
8. **MLflow evaluation:** only tracing is done; no evals or judges.
9. **Cleanup items** in section 9.

## 4. Databricks details (dev workspace only)

- Workspace: https://dbc-269fab6f-fa01.cloud.databricks.com (id 7474650254111396, AWS). User: vinoth.shankar@tigeranalytics.com (admin). Never target any other workspace.
- CLI: `/opt/homebrew/bin/databricks`, profile `tct-dev`.
- SQL warehouse: `611f911233fa6c9f`.
- Unity Catalog `tct_demo` (created by us):
  - `ref` (9): dim_carrier, dim_customer, dim_driver, dim_equipment, dim_guardrail, dim_lane, dim_site, dim_sku, dim_track_event.
  - `core` (15): fact_delivery, fact_delivery_plan_change, fact_driver_availability, fact_freight_cost, fact_inventory_position, fact_load, fact_load_delivery, fact_order, fact_order_line, fact_route_condition, fact_shipment_actual, fact_stock_transfer, fact_tender, fact_track_event, fact_yard_slot.
  - `agentic` (11, synced from Lakebase): agentic_alert, agentic_decision, agentic_message, agentic_notification_outbox, agentic_rca_evidence, agentic_rca_finding, agentic_run, agentic_scenario, agentic_value_realized, agentic_workflow_run, agentic_workflow_task.
  - `gold`: tables kpi_catalog (42), kpi_daily, kpi_target; views v_act_now, v_loads_clean_e1_e16, v_value_protected_wtd.
  - `traces` (created for MLflow): `219528931873369_otel_spans/_otel_logs/_otel_metrics/_otel_annotations` tables and `_trace_metadata/_trace_unified` views.
- Lakebase: database instance `tct-demo-db` (CU_1, PG16, smallest), database `databricks_postgres`, schema `ops` (18 tables, DDL in `ddl/02_lakebase_ddl.sql`). Access uses short-lived OAuth database credentials (never a stored password).
- Databricks App `tct-demo`: https://tct-demo-7474650254111396.aws.databricksapps.com (needs an OAuth bearer token to call). Service principal client id `3b709101-0d23-425b-969b-0e619824bff6`. Source in workspace at `/Workspace/Users/vinoth.shankar@tigeranalytics.com/tct-demo-app`.
- Grants applied to the app service principal (all user-approved):
  - Warehouse `611f911233fa6c9f`: CAN_USE (app resource).
  - Lakebase `tct-demo-db`: CAN_CONNECT_AND_CREATE (app resource); on schema `ops`: USAGE, SELECT, INSERT, UPDATE, DELETE on all tables, USAGE/SELECT on sequences, default privileges for new tables.
  - UC: USE CATALOG on `tct_demo`; USE SCHEMA + SELECT on `gold`, `ref`, `core`; USE SCHEMA + SELECT + MODIFY on `agentic`; MODIFY on `core.fact_delivery_plan_change` (demo inject/reset); USE SCHEMA + SELECT + MODIFY on `traces`.
  - MLflow experiment 219528931873369: CAN_EDIT.
  - Genie space `01f1fe9f27381c90863eb5af35716fe7`: CAN_RUN.
  - Model serving endpoint: no explicit grant was needed, the SP could query `databricks-meta-llama-3-3-70b-instruct`.
- Genie space "TCT KPI assistant": id `01f1fe9f27381c90863eb5af35716fe7`, over `tct_demo.gold` (kpi_daily, kpi_catalog, kpi_target, v_act_now, v_value_protected_wtd). Created by `scripts/genie_space.py create`.
- MLflow: experiment `/Users/vinoth.shankar@tigeranalytics.com/tct-demo-traces-uc` (id 219528931873369), traces stored in UC schema `tct_demo.traces`. The app's network egress blocks workspace trace storage, hence UC storage (`MLFLOW_TRACE_UC_SCHEMA`, `MLFLOW_TRACING_SQL_WAREHOUSE_ID`).
- Deleted at the user's request: app `fizzco-hub` (workspace was at the 3-app limit).
- Leftover: empty/unused experiment `/Users/vinoth.shankar@tigeranalytics.com/tct-demo-traces` (id 4093402047036991, one old trace, SP has CAN_EDIT). The user can delete it.
- The app can be STOPPED by the workspace (it happened once). Fix: `databricks apps start tct-demo` then redeploy.

## 5. LLM, AI and ML used

- **LLM:** `databricks-meta-llama-3-3-70b-instruct` (Databricks Foundation Model API, pay-per-token, chosen by the user). Env `LLM_ENDPOINT`. Called with temperature 0, max_tokens 200 via `clients.llm_chat`. Other READY endpoints available: gpt-oss-120b, gpt-oss-20b, qwen3-next-80b, qwen35-122b, gemma-3-12b, llama-3-1-8b, llama-4-maverick. The PepsiCo-approved LLM and agent framework are not confirmed.
- **Agents:** a supervisor in `app/tct/agents.py` produces 6 agent-to-agent messages (Order capture, Shipment planning, Trip scheduling, Inventory & yard, Scenario engine). Each message's facts come from deterministic tools; the LLM only phrases them.
- **Figure guard:** `agents.figures_ok` rejects any LLM text containing a number not present in the tool payload and uses the template text instead.
- **Golden-run fallback:** on any LLM exception, or when demo control mode is GOLDEN_FALLBACK, `agents.golden_replay` loads the recorded run (`seed/golden_run`) into ops with run status FALLBACK.
- **Deterministic tools** (`app/tct/tools.py`): fetch_facts, late_delivery, utilization, donor_transfer_check, fleet_option, weather_traffic, compute_scenarios, check_guardrail (GR-4), approved_tasks, override_tasks. No ML models are trained; there is no ML other than the LLM.
- **Genie:** Databricks AI/BI Genie space for ad-hoc KPI questions (SQL generated by Genie, run on the warehouse).
- **MLflow Tracing:** `app/tct/tracing.py` creates spans `tct.agent_run` (AGENT), `tool.compute_scenarios`, `agent.<from> -> <to>` (LLM, x6), `tool.build_rca`; the trace id is stored in `agentic_run.mlflow_trace_id`. Tracing never breaks a run (all failures are swallowed).

Assumed or illustrative inputs: own-fleet rate $1,950 (docs assume), 3PL baseline $1,850 (from `core.fact_freight_cost`), cancellation fee $500 (`ref.dim_carrier`), OTIF fine $2,200 and lost sales (alert row), accepted delay 2 h (UI default), GR-4 limit $1,500 (illustrative). `ui_headline_usd` = net_vs_baseline if positive else -direct_cost (our display rule for +1600 / -2200).

## 6. Architecture and API

```
Browser/UI -> FastAPI app (Databricks App, SSE) -> Lakebase ops schema (live state, approval state machine)
                                   |-> UC tct_demo via warehouse (facts, gold KPIs, sync target)
                                   |-> Model Serving (llama-3.3-70b) | Genie space | MLflow traces (UC)
```

Code: `app/main.py` (routes), `app/clients.py` (UC SQL, Lakebase connection, LLM, Genie), `app/config.py`, `app/tct/{state_machine,tools,service,repo,agents,sync,seeding,tracing}.py`.

State machine: OPEN, ANALYSING, SOLUTION_READY, SIMULATING (repeatable), AWAITING_APPROVAL, then APPROVED, EXECUTING, RESOLVED; or OVERRIDDEN (terminal, from AWAITING_APPROVAL). Roles: Agent 0, Coordinator 1, Manager 2; GR-4 alerts are tier 2 so only a manager decides. Decision rows are append-only (PENDING row then final row). Outbox rows are only ever QUEUED; nothing is sent.

Endpoints: `GET /api/health?deep=true`, `GET /api/kpis`, `GET /api/ops/alerts`, `GET /api/alerts`, `GET /api/alerts/{id}`, `POST /api/alerts/{id}/run` (background agent run, returns run_id), `POST /api/alerts/{id}/simulate`, `POST /api/alerts/{id}/propose`, `POST /api/alerts/{id}/decision` (role, decision APPROVED|OVERRIDDEN, reason required for override), `GET /api/stream` (heartbeat), `GET /api/stream/{run_id}` (SSE of agent messages), `GET|POST /api/demo/control`, `POST /api/demo/reset`, `POST /api/demo/inject`, `POST /api/chat` (Genie proxy), `POST /api/sync` (ops to UC agentic tables).

Demo flow: reset, inject (creates EX-101 OPEN and plan change CHG-0001 in UC), run, simulate (must precede propose), propose, decision, sync, reset.

## 7. Run, test, deploy, reset

Auth (no secrets in chat or repo):
```
export DATABRICKS_AUTH_STORAGE=plaintext      # if the macOS Keychain refuses the token
databricks auth login --host https://dbc-269fab6f-fa01.cloud.databricks.com -p tct-dev
export DATABRICKS_CONFIG_PROFILE=tct-dev
```
The user opens the OAuth link in their own browser. Alternative: a short-lived PAT in an env var. Never commit tokens.

Local:
```
python3 -m venv /tmp/tctvenv && /tmp/tctvenv/bin/pip install -r app/requirements.txt pytest
/tmp/tctvenv/bin/python -m pytest tests -q                      # 17 tests
cd app && GENIE_SPACE_ID=01f1fe9f27381c90863eb5af35716fe7 \
  MLFLOW_EXPERIMENT_NAME=/Users/vinoth.shankar@tigeranalytics.com/tct-demo-traces-uc \
  MLFLOW_TRACE_UC_SCHEMA=tct_demo.traces MLFLOW_TRACING_SQL_WAREHOUSE_ID=611f911233fa6c9f \
  /tmp/tctvenv/bin/uvicorn main:app --port 8000
python3 scripts/integration_check.py approve|override           # live end-to-end check against dev
python3 scripts/databricks_sql.py query "select count(*) from tct_demo.core.fact_load"
```
Reset to clean: `POST /api/demo/reset` (clears ops, reloads pre_state, removes hero rows from UC agentic tables and the CHG-0001 plan change).

Deploy:
1. `mkdir -p app/seed && cp -R seed/pre_state seed/golden_run seed/golden_run_override app/seed/` (git-ignored; the deployed app only receives `app/`).
2. Upload every file under `app/` to `/Workspace/Users/vinoth.shankar@tigeranalytics.com/tct-demo-app` with `databricks workspace import <ws path> --file <f> --format AUTO --overwrite` (run `workspace mkdirs` for subfolders; use paths without a leading `./`).
3. `databricks apps deploy tct-demo --source-code-path /Workspace/Users/vinoth.shankar@tigeranalytics.com/tct-demo-app`.
4. Verify with an OAuth bearer token: `T=$(databricks auth token -o json | jq -r .access_token)` then `curl -H "Authorization: Bearer $T" <app url>/api/health?deep=true`.

Other helpers: `scripts/databricks_sql.py run <sql file>|query "<sql>"|load-background`, `scripts/generate_background_data.py` (seed/background), `scripts/generate_hero_seed.py`, `scripts/build_kpi_catalog.py`, `scripts/genie_space.py create|ask`, `ddl/03_gold_kpi_daily.sql` (gold KPI job SQL).

Gotchas: shell tool blocked nested `$()`, so put multi-step bash in a script; macOS `sed -i` is BSD; Statement API returns strings; `ddl/02_lakebase_ddl.sql` was minimally changed to allow run status `COMPLETED_OVERRIDE` and task channel `DB` (already applied live); golden seed timestamps can have seconds 60/70 (`seeding.parse_ts` tolerates this); the pre_state has no late dispatch, so the hero late message is the plan change CHG-0001 injected by `/api/demo/inject`.

## 8. Rules for the next session

- Dev workspace only; create nothing outside catalog `tct_demo`, Lakebase `tct-demo-db`, app `tct-demo` and the named experiment/Genie space without asking.
- Tell the user before changing any grants or redeploying; ask one question at a time; keep replies concise.
- No secrets in the repo; commit on the branch with trailer `Co-authored-by: Copilot App <223556219+Copilot@users.noreply.github.com>`; no PR unless asked.
- Never add confidential PepsiCo source material to the repo.

## 9. Cost and cleanup

- Lakebase instance `tct-demo-db` and the app `tct-demo` bill while running; the SQL warehouse and pay-per-token LLM calls bill on use. After the demo: stop or delete the app (`databricks apps delete tct-demo`), delete the Lakebase instance, optionally `DROP SCHEMA tct_demo.traces CASCADE` and drop catalog `tct_demo`, delete the Genie space and the experiments (including the leftover one above).
