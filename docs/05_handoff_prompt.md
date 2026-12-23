# 5. Handoff: summary and prompt for a new Copilot session

## Summary
- **Goal:** live demo of PepsiCo's agentic Transportation Control Tower. The HTML UI is wired to Databricks (Lakebase for live state, Unity Catalog for history, Mosaic AI agents).
- **Done (Phase 1):** European network (Rotterdam, Amsterdam, Warsaw). Hero scenario: Carrefour Warsaw, Doritos promo, load LOAD-WE-9014. A factory delay leads to an own-fleet swap: utilization 61% to 91%, net gain +$1,600, exposure $3,840. 38 UC tables, 18 Lakebase tables, 47 seed CSVs (headers match the DDL; both DDL files parse). Docs 01-04 and TCT_Data_Model.md.
- **Not done:** never connected to Databricks (OAuth failed on the macOS Keychain and a browser timeout). Nothing created in the workspace. Phase 2 background data not built.
- **Open decisions:** agent framework and LLM, Lakebase availability, KPIs 40-42, next-day OTIF penalty, GR-4 approver.

## Prompt to paste

```
Context: I'm building a live demo of PepsiCo's agentic Transportation Control Tower (TCT) on Databricks. The project is in my private GitHub repo vinothshankar-sudo/tct-databricks-demo (clone it with `gh repo clone vinothshankar-sudo/tct-databricks-demo`; sign in with `gh auth login` as vinothshankar-sudo first). Read README.md, docs/01-04 and TCT_Data_Model.md before doing anything.

Where we are:
- Phase 1 is done: data model (ddl/01_uc_ddl.sql, ddl/02_lakebase_ddl.sql), hero seed CSVs (seed/pre_state, seed/golden_run, seed/golden_run_override) and generators (scripts/).
- Nothing has been run in Databricks yet. My workspace is AWS. I'll give you the workspace URL; use OAuth login through the Databricks CLI (set DATABRICKS_AUTH_STORAGE=plaintext if the macOS Keychain refuses the token, and open the auth link in my browser myself), or a short-lived PAT that I'll set as an environment variable. Never ask me to paste secrets into chat and never commit them.

What I want next, in order:
1. Connect to the workspace and list SQL warehouses, catalogs and Lakebase instances. Change nothing until I confirm names (the placeholder catalog is tct_demo).
2. Create the UC schemas and tables from ddl/01_uc_ddl.sql, load seed/pre_state, and verify row counts against the CSVs.
3. If Lakebase is available, create the ops schema from ddl/02_lakebase_ddl.sql.
4. Build Phase 2: about 5k background shipments over 13 weeks (core.fact_shipment_actual, gold.kpi_target, gold.kpi_daily) and a gold KPI SQL job. Calibrate so the computed KPIs land on the UI values: carrier acceptance 89.6%, tender on-time 92.6%, OTD 94.8%, on-time dispatch 93.6%.
5. Later phases: Databricks App (FastAPI + SSE), agents with deterministic tools, a Genie chatbot, MLflow tracing.

Design rules: tools calculate and the LLM reasons (every figure comes from a deterministic tool). Approval is a Lakebase state machine, and a manager denial logs OVERRIDDEN and leaves the plan unchanged. Every decision and workflow task is logged and synced to the UC agentic tables. A golden-run fallback must exist so the demo can't break.

Constraints: the original PepsiCo docs, the HTML prototype and the meeting recording are confidential and are not in the repo. Don't invent guardrail limits or freight costs beyond what the docs mark as illustrative or assumed. Keep answers concise, ask one question at a time, and run only against the dev workspace I name.
```
