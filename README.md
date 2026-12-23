# PepsiCo Transportation Control Tower (TCT): live demo on Databricks

Goal: turn the HTML demo UI into a live demo backed by Databricks Lakebase and Unity Catalog, with real agentic workflows.

| Doc | Content |
|---|---|
| [docs/01_understanding.md](docs/01_understanding.md) | Storyline, KPI catalogue, how KPIs are built, source materials |
| [docs/02_meeting_findings.md](docs/02_meeting_findings.md) | UI flow, E1-E16 events and requirements from the demo call |
| [docs/03_architecture_and_tech_stack.md](docs/03_architecture_and_tech_stack.md) | Architecture, tech stack, design principles |
| [docs/04_phased_plan.md](docs/04_phased_plan.md) | Phases 0-6, status, decisions needed, access needed |
| [docs/05_handoff_prompt.md](docs/05_handoff_prompt.md) | Summary and a ready-to-paste prompt to continue in a new Copilot session |
| [TCT_Data_Model.md](TCT_Data_Model.md) | Table-by-table data model, hero seed reconciliation, open items |

| Folder | Content |
|---|---|
| `ddl/01_uc_ddl.sql` | Unity Catalog Delta DDL (38 tables, 3 views) |
| `ddl/02_lakebase_ddl.sql` | Lakebase Postgres DDL, schema `ops` (18 tables) |
| `seed/` | 47 CSVs: `pre_state`, `golden_run`, `golden_run_override` |
| `scripts/` | `generate_hero_seed.py`, `build_kpi_catalog.py` |

Status: Phase 1 (data model and hero seed) done. Not yet run in Databricks: workspace access is pending.

Regenerate the seeds with `python3 scripts/generate_hero_seed.py [YYYY-MM-DD]`. The KPI catalogue needs python-docx and the source KPI Word document (not in this repo).
