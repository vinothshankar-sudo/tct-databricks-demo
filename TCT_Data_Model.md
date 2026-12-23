# TCT live demo: data model and hero seed (Phase 1)

European network (Rotterdam / Amsterdam / Warsaw). Demo date default 2026-12-21, timestamps CET (+01:00).
Regenerate seeds: `python3 scripts/generate_hero_seed.py [YYYY-MM-DD]`. KPI catalogue: `python3 scripts/build_kpi_catalog.py`.

## 1. Architecture

| Layer | Where | What lives there |
|---|---|---|
| History and analytics | Unity Catalog Delta, catalog `tct_demo` | `ref` dimensions, `core` facts, `agentic` history, `gold` KPIs |
| Live operational state | Lakebase Postgres, schema `ops` | alerts, scenarios, decisions, workflow tasks, agent messages, chat, demo control |
| Sync | Lakebase to UC | `ops.*_live` flows into `agentic.*` so every decision and task is also in Delta |

Rule: agents read facts from UC (tools), write state to Lakebase, and every number shown comes from a tool call, never from the LLM.

Files: `ddl/01_uc_ddl.sql` (38 tables, 3 views), `ddl/02_lakebase_ddl.sql` (18 tables, audit trigger), `seed/` (47 CSVs).

## 2. Seed sets

| Folder | Loaded | Content |
|---|---|---|
| `seed/pre_state` | Every reset (state at 00:00) | all `ref` tables, `core` facts, 6 alerts, value realized ($10,080), KPI catalogue |
| `seed/golden_run` | Offline fallback, and as the expected result of a live run | EX-101 alert, RCA, 6 agent messages, 3 scenarios, approval, 7 workflow tasks, v2 load and updated `core` rows |
| `seed/golden_run_override` | Manager-denial variant | decision OVERRIDDEN, workflow with plan unchanged |
| `seed/golden_run/fact_delivery_plan_change.csv` | The inject trigger | the late factory message at 00:09 |

Load order: `ref` then `core` then `agentic` then `gold`. `core_delta_*` files append to the matching `core` table (new plan version 2, new tender, new events). Booleans are written as `True`/`False`; Spark CSV reader parses them with `header=true` and the DDL schema.

## 3. Table catalogue

### ref (dimensions)
| Table | Grain | Key | Purpose |
|---|---|---|---|
| dim_site | site | site_id | factories, DCs, customer ship-to |
| dim_customer | customer | customer_id | OTIF fine and grace window (Carrefour: $2,200) |
| dim_sku | SKU | sku_id | cases per pallet, case weight and cube: drive utilization |
| dim_carrier | carrier | carrier_id | 3PL vs own fleet, cancellation fee, target share |
| dim_equipment | trailer/van | equipment_id | capacity: 30 pallets, 24,000 kg, 110 m3 |
| dim_driver | driver | driver_id | |
| dim_lane | lane | lane_id | distance, standard transit |
| dim_guardrail | guardrail | guardrail_id | GR-1..5 approval tiers T0-T2 (limits illustrative) |
| dim_track_event | event | event_code | E1-E16 |

### core (facts)
| Table | Grain | Key | Feeds |
|---|---|---|---|
| fact_order / fact_order_line | order, line | order_id, line_no | E1; KPIs 24-26, 29-30 |
| fact_delivery | delivery | delivery_id | E2; factory dispatch (current vs original) |
| fact_delivery_plan_change | change | change_id | detection signal for the alert |
| fact_load | load x plan version | load_id, plan_version | E3; KPIs 1, 18, 19, 23, 31-39 |
| fact_load_delivery | load version x delivery | composite | which deliveries sit on which load |
| fact_tender | tender attempt | tender_id | E4/E5; KPIs 3, 4, 8, 27, 38 |
| fact_track_event | event occurrence | event_id | E1-E16; loads clean through E1-E16; dwell |
| fact_yard_slot | slot | slot_id | yard B opens 17:00 |
| fact_stock_transfer | STO | sto_id | low-priority STO that can be clubbed or deferred |
| fact_inventory_position | site, SKU, snapshot | composite | shortage and cover |
| fact_driver_availability | driver snapshot | composite | HOS and availability |
| fact_route_condition | route snapshot | composite | weather, traffic (monsoon, EX-105) |
| fact_freight_cost | cost line | cost_id | KPIs 2, 9-11; hero net gain |
| fact_shipment_actual | executed load | load_id | **no seed**: background generator; feeds most of the 39 KPIs |

### agentic (history; live copy in Lakebase)
agentic_alert, agentic_rca_finding, agentic_rca_evidence, agentic_run (with `mlflow_trace_id`), agentic_message, agentic_scenario, agentic_decision, agentic_workflow_run, agentic_workflow_task, agentic_notification_outbox, agentic_value_realized.

### gold
| Table / view | Purpose |
|---|---|
| kpi_catalog | 39 KPIs from the Word catalogue plus 3 extensions (40 OTD, 41 on-time dispatch, 42 dwell time). Each row has unit, direction, demo tile and `computed_from` |
| kpi_target | targets per KPI and region (**no seed yet**) |
| kpi_daily | numerator, denominator and value per KPI/day/region (**built by the gold KPI job**) |
| v_loads_clean_e1_e16, v_value_protected_wtd, v_act_now | header counters and Act-now list |

### Lakebase `ops`
alert_live (state machine), rca_finding_live, rca_evidence_live, agent_run_live, agent_message_live, run_checkpoint, scenario_live, simulation_live, decision_live (append-only), workflow_run_live, workflow_task_live, notification_outbox, guardrail_policy, value_realized_live, chat_session, chat_message, audit_event, demo_control.

Alert states: OPEN, ANALYSING, SOLUTION_READY, SIMULATING, AWAITING_APPROVAL, APPROVED or OVERRIDDEN, EXECUTING, RESOLVED. A manager denial sets OVERRIDDEN, stores the reason in `decision_live`, and leaves the plan unchanged.

## 4. KPI mapping

The full per-KPI mapping (unit, direction, demo tile, source columns) is in `seed/pre_state/gold_kpi_catalog.csv`, column `computed_from`. Notes:

- #19 and #34 are the same formula (duplicate in the source catalogue).
- #3, #4 and #8 overlap (tender acceptance variants); #5, #6, #7, #26 are simple averages.
- Demo tiles: carrier acceptance (#4), tender on-time (#3), truck utilization (#1), partial truckload (#12), loads planned vs executed (#23), OTD (#40), on-time dispatch (#41), dwell time (#42).
- Every KPI is a ratio of two columns in `core`, so `kpi_daily` stores numerator and denominator and the UI can drill into the underlying loads.
- Demo values (89.6, 92.6, 94.8, 93.6) come from the UI. The background generator must be calibrated so the computed KPIs land on them.

## 5. Hero scenario reconciliation (all asserted in the generator)

| Item | Value |
|---|---|
| Customer / product | Carrefour Warsaw, Doritos Nacho Promo Pac, 380 cases |
| Load | LOAD-WE-9014, Rotterdam to Warsaw, 1,090 km, 3PL EuroTrans Benelux, slot 15:00 (Yard A) |
| Trigger | factory packing delay received 00:09: promo dispatch 15:00 to 17:00 (alert EX-101) |
| Utilization | 3PL at 15:00 carries 18 pallets, 11.4 t: **61%**. Swap carries 27 pallets, 17.1 t, 1,480 cases: **91%** (cube is the binding limit) |
| Exposure | $3,840 = $2,200 OTIF fine + $1,640 lost sales |
| Net gain | **+$1,600** = $2,200 fine avoided - $500 3PL cancellation - $100 own-fleet premium. The $1,640 lost sales avoided is extra and not in the net |
| Scenarios | A own-fleet swap + clubbing (recommended): +$1,600, 91%. B keep 3PL: 61%, -$2,200. C next-day: 28 pallets, 92%, -$2,200 |
| Approval | manager, 00:26, guardrail GR-4 |
| Workflow | 7 tasks: re-plan in TMS (API), cancel the 15:00 EuroTrans truck (email), stop the EuroTrans driver rolling (Slack), offer the trip to M. Kowalski (driver app), move loading to 17:00 at Yard B (Teams), check weather and traffic (API), notify customer service and Carrefour Warsaw (email) |
| Header | 2 critical; act-now exposure $8,940; value protected WTD $10,080; loads clean 666/784 (84.9%) |

Plan v1 of LOAD-WE-9014 lists both deliveries (27 pallets). The 61% is the projected utilization of the 15:00 departure once the promo cases are not ready (scenario B). Plan v2 is the own-fleet load.

## 6. Open items and discrepancies

1. Simulate screen showed a 16:00 default and +1 h arrival in the recording, versus 17:00 and +2 h in other screens. Seed follows 17:00 and +2 h.
2. Factory dispatch and the 3PL slot are both 15:00 in the UI text, so the original promo dispatch is kept at 15:00 as shown.
3. Next-day option (C): Nilmadhab said OTIF should be higher than $2,200; the UI shows $2,200. The seed keeps the UI value.
4. GR-4 approver: UI says coordinator; the call says coordinator simulates and manager approves. Seed uses manager (T2).
5. Guardrail limits GR-1..5 are illustrative. Need PepsiCo policy.
6. Arrival is D+1 11:00 (13:00 after the swap) so a 1,090 km trip leaves room for mandatory driver rest.
7. "Stop driver rolling" is assumed to mean telling the 3PL driver not to depart.
8. E15/E16 source systems are uncertain (read from a video frame).
9. KPIs 40-42 are not in the 39-KPI catalogue; to be confirmed with Nilmadhab.
10. Freight cost baseline ($1,850 3PL, $1,950 own fleet) is assumed.
11. Not yet provided: Databricks workspace, Lakebase availability, catalog and schema names, approved agent stack and LLM.
12. Background data (about 5k shipments over 13 weeks, `fact_shipment_actual`, `kpi_target`, `kpi_daily`) is the next build.
