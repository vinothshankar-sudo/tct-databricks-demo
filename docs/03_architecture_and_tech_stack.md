# 3. Architecture and tech stack

The agent framework and LLM are not yet decided: PepsiCo's approved stack is unconfirmed.

```
UI (existing HTML, wired to APIs)
  Landing, Alert > RCA > Solution > Simulate > Approve > Workflow, chatbot
        | REST + SSE
Databricks App (FastAPI, same workspace, SSO)
  API layer, SSE stream of agent messages, role and approval checks,
  demo control: inject late factory message / reset / fallback
        |                     |                      |
Agent layer             Lakebase (Postgres)     Unity Catalog (Delta)
Supervisor + 6 agents   ops.*: alerts,          ref / core / agentic / gold
                        decisions, tasks,       + Genie space
                        messages, chat
        |
Deterministic tools (SQL / Python): utilization, cost, scenario calc, guardrail check,
yard slots, HOS, weather, notify
Lakeflow Jobs: seed/reset, gold KPI build, sync.   MLflow Tracing and Evaluation across agents.
```

## Tech stack
| Layer | Choice | Why |
|---|---|---|
| Hosting | Databricks Apps (FastAPI + static HTML) | Same security boundary, SSO, no extra infra |
| Live state | Lakebase (Postgres) | Low-latency reads and writes, transactional approvals |
| History and KPIs | UC Delta + `gold.kpi_daily` | Governed, Genie-queryable |
| Orchestration | LangGraph or Databricks Agent Framework, Postgres checkpoints | Resumable runs, human-in-the-loop pause |
| LLM | Databricks Model Serving (Foundation Model API) | Swappable once PepsiCo confirms its model |
| Chatbot | Genie space over `gold` and `core`, plus an agent tool | Ad-hoc questions answered with SQL |
| Streaming | SSE | Live agent-to-agent conversation in the UI |
| Observability | MLflow Tracing | Trace ID stored per run (`agentic_run.mlflow_trace_id`) |
| Jobs | Lakeflow Jobs | Seed, reset, KPI refresh |
| Deploy | Databricks Asset Bundles | One repeatable deploy |

## Design principles
1. Tools calculate, the LLM reasons. Every figure (61% to 91%, +$1,600) comes from a deterministic tool.
2. Approval is a state machine in Lakebase. The agent pauses at AWAITING_APPROVAL; approval runs the workflow tasks; a manager denial logs OVERRIDDEN and leaves the plan unchanged.
3. Everything is logged. Lakebase rows sync to the UC `agentic` tables.
4. Fallback: if the live LLM fails, the app replays the golden run so the demo cannot break.
5. Outbound notifications go to an outbox table; nothing is actually sent during the demo.

## Data layout
UC catalog `tct_demo` (placeholder name) with schemas `ref`, `core`, `agentic`, `gold`. Lakebase schema `ops`. Details in [../TCT_Data_Model.md](../TCT_Data_Model.md).
