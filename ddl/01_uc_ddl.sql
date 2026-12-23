-- TCT live demo: Unity Catalog (Delta) DDL
-- Catalog tct_demo; schemas ref (dimensions), core (facts), agentic (agent history), gold (KPIs)
-- Column lists match seed/**/*.csv headers exactly. Primary keys are informational (not enforced).
-- Replace tct_demo if the approved catalog name differs.

CREATE CATALOG IF NOT EXISTS tct_demo;
USE CATALOG tct_demo;
CREATE SCHEMA IF NOT EXISTS ref;
CREATE SCHEMA IF NOT EXISTS core;
CREATE SCHEMA IF NOT EXISTS agentic;
CREATE SCHEMA IF NOT EXISTS gold;

-- ===================================================================== ref

CREATE TABLE IF NOT EXISTS ref.dim_site (
  site_id STRING NOT NULL, site_name STRING, site_type STRING, city STRING, country STRING, region STRING,
  lat DOUBLE, lon DOUBLE, timezone STRING, owner STRING,
  CONSTRAINT pk_dim_site PRIMARY KEY (site_id)
) COMMENT 'Factories, DCs, cross-docks and customer ship-to sites';

CREATE TABLE IF NOT EXISTS ref.dim_customer (
  customer_id STRING NOT NULL, customer_name STRING, country STRING, primary_ship_to_site_id STRING,
  account_owner_name STRING, account_owner_email STRING, pepsico_cs_email STRING,
  otif_fine_usd DOUBLE, otif_grace_minutes INT, otif_policy_note STRING,
  CONSTRAINT pk_dim_customer PRIMARY KEY (customer_id)
) COMMENT 'Customers with OTIF penalty terms';

CREATE TABLE IF NOT EXISTS ref.dim_sku (
  sku_id STRING NOT NULL, sku_name STRING, brand STRING, category STRING, is_promo BOOLEAN, is_obsolete BOOLEAN,
  cases_per_pallet DOUBLE, pieces_per_case INT, case_weight_kg DOUBLE, case_volume_m3 DOUBLE,
  CONSTRAINT pk_dim_sku PRIMARY KEY (sku_id)
) COMMENT 'SKU master with packing attributes used for weight/cube/utilization';

CREATE TABLE IF NOT EXISTS ref.dim_carrier (
  carrier_id STRING NOT NULL, carrier_name STRING, carrier_type STRING, is_contracted BOOLEAN,
  tender_cutoff_hours INT, cancellation_fee_usd DOUBLE, target_share_pct DOUBLE,
  CONSTRAINT pk_dim_carrier PRIMARY KEY (carrier_id)
) COMMENT '3PL carriers and PepsiCo own fleet';

CREATE TABLE IF NOT EXISTS ref.dim_equipment (
  equipment_id STRING NOT NULL, equipment_type STRING, carrier_id STRING, unit_number STRING,
  capacity_pallets INT, capacity_weight_kg DOUBLE, capacity_volume_m3 DOUBLE, home_site_id STRING,
  CONSTRAINT pk_dim_equipment PRIMARY KEY (equipment_id)
) COMMENT 'Trailers/vans with capacity (utilization denominators)';

CREATE TABLE IF NOT EXISTS ref.dim_driver (
  driver_id STRING NOT NULL, driver_name STRING, carrier_id STRING, home_site_id STRING, phone STRING,
  CONSTRAINT pk_dim_driver PRIMARY KEY (driver_id)
) COMMENT 'Drivers';

CREATE TABLE IF NOT EXISTS ref.dim_lane (
  lane_id STRING NOT NULL, origin_site_id STRING, dest_site_id STRING, distance_km DOUBLE, standard_transit_h DOUBLE,
  CONSTRAINT pk_dim_lane PRIMARY KEY (lane_id)
) COMMENT 'Origin-destination lanes';

CREATE TABLE IF NOT EXISTS ref.dim_guardrail (
  guardrail_id STRING NOT NULL, guardrail_name STRING, alert_type STRING, approval_tier INT,
  cost_limit_usd DOUBLE, condition_text STRING, is_active BOOLEAN,
  CONSTRAINT pk_dim_guardrail PRIMARY KEY (guardrail_id)
) COMMENT 'Approval guardrails (illustrative limits). Live copy is in Lakebase ops.guardrail_policy';

CREATE TABLE IF NOT EXISTS ref.dim_track_event (
  event_seq INT NOT NULL, event_code STRING NOT NULL, event_name STRING, stage STRING, source_system STRING,
  CONSTRAINT pk_dim_track_event PRIMARY KEY (event_code)
) COMMENT 'The 16 tracking events E1-E16 (SAP / ONE Network)';

-- ===================================================================== core

CREATE TABLE IF NOT EXISTS core.fact_order (
  order_id STRING NOT NULL, customer_id STRING, ship_to_site_id STRING, origin_site_id STRING, order_type STRING,
  is_promo BOOLEAN, created_ts TIMESTAMP, planning_cutoff_ts TIMESTAMP, requested_delivery_ts TIMESTAMP,
  source_system STRING, status STRING,
  CONSTRAINT pk_fact_order PRIMARY KEY (order_id)
) COMMENT 'E1 order header';

CREATE TABLE IF NOT EXISTS core.fact_order_line (
  order_id STRING NOT NULL, line_no INT NOT NULL, sku_id STRING, cases DOUBLE, pallets INT, weight_kg DOUBLE, volume_m3 DOUBLE,
  CONSTRAINT pk_fact_order_line PRIMARY KEY (order_id, line_no)
) COMMENT 'Order lines';

CREATE TABLE IF NOT EXISTS core.fact_delivery (
  delivery_id STRING NOT NULL, order_id STRING, origin_site_id STRING, ship_to_site_id STRING,
  factory_dispatch_original_ts TIMESTAMP, factory_dispatch_current_ts TIMESTAMP, status STRING,
  CONSTRAINT pk_fact_delivery PRIMARY KEY (delivery_id)
) COMMENT 'E2 delivery with factory readiness (current value changes on plan change)';

CREATE TABLE IF NOT EXISTS core.fact_delivery_plan_change (
  change_id STRING NOT NULL, delivery_id STRING, received_ts TIMESTAMP, field_name STRING, old_value TIMESTAMP,
  new_value TIMESTAMP, source_system STRING, reason STRING, after_plan_freeze BOOLEAN,
  CONSTRAINT pk_fact_delivery_plan_change PRIMARY KEY (change_id)
) COMMENT 'Inbound changes to a delivery after planning; the detection signal for the hero alert';

CREATE TABLE IF NOT EXISTS core.fact_load (
  load_id STRING NOT NULL, plan_version INT NOT NULL, origin_site_id STRING, dest_site_id STRING, carrier_id STRING,
  equipment_id STRING, driver_id STRING, plan_status STRING,
  planned_load_creation_ts TIMESTAMP, load_created_ts TIMESTAMP, plan_locked_ts TIMESTAMP,
  planned_slot_ts TIMESTAMP, planned_arrival_ts TIMESTAMP,
  planned_pallets INT, planned_cases DOUBLE, planned_weight_kg DOUBLE, planned_volume_m3 DOUBLE,
  planned_equipment_type STRING, distance_km DOUBLE, planned_freight_usd DOUBLE, drop_count INT,
  CONSTRAINT pk_fact_load PRIMARY KEY (load_id, plan_version)
) COMMENT 'E3 load plan, one row per plan version (re-plans add a version)';

CREATE TABLE IF NOT EXISTS core.fact_load_delivery (
  load_id STRING NOT NULL, plan_version INT NOT NULL, delivery_id STRING NOT NULL,
  cases DOUBLE, pallets INT, weight_kg DOUBLE, volume_m3 DOUBLE,
  CONSTRAINT pk_fact_load_delivery PRIMARY KEY (load_id, plan_version, delivery_id)
) COMMENT 'Which deliveries sit on which load version';

CREATE TABLE IF NOT EXISTS core.fact_tender (
  tender_id STRING NOT NULL, load_id STRING, plan_version INT, carrier_id STRING, tender_seq INT,
  tender_ts TIMESTAMP, response_ts TIMESTAMP, response STRING, on_time BOOLEAN, rate_usd DOUBLE, cancellation_fee_usd DOUBLE,
  CONSTRAINT pk_fact_tender PRIMARY KEY (tender_id)
) COMMENT 'E4/E5 tender request and carrier response';

CREATE TABLE IF NOT EXISTS core.fact_track_event (
  event_id STRING NOT NULL, order_id STRING, load_id STRING, event_code STRING, event_ts TIMESTAMP, planned_ts TIMESTAMP,
  source_system STRING, is_late BOOLEAN, note STRING,
  CONSTRAINT pk_fact_track_event PRIMARY KEY (event_id)
) COMMENT 'Observed E1-E16 events (feeds loads clean through E1-E16)';

CREATE TABLE IF NOT EXISTS core.fact_yard_slot (
  slot_id STRING NOT NULL, site_id STRING, yard_zone STRING, dock_door STRING, slot_start_ts TIMESTAMP, slot_end_ts TIMESTAMP,
  status STRING, booked_load_id STRING,
  CONSTRAINT pk_fact_yard_slot PRIMARY KEY (slot_id)
) COMMENT 'Yard/dock slot availability and bookings';

CREATE TABLE IF NOT EXISTS core.fact_stock_transfer (
  sto_id STRING NOT NULL, load_id STRING, from_site_id STRING, to_site_id STRING, sku_id STRING, cases DOUBLE,
  reason STRING, priority STRING, max_delay_days INT, planned_ts TIMESTAMP, status STRING,
  CONSTRAINT pk_fact_stock_transfer PRIMARY KEY (sto_id)
) COMMENT 'Stock transfer orders; low-priority ones can be clubbed or deferred';

CREATE TABLE IF NOT EXISTS core.fact_inventory_position (
  site_id STRING NOT NULL, sku_id STRING NOT NULL, as_of_ts TIMESTAMP NOT NULL, on_hand_cases DOUBLE,
  days_of_cover DOUBLE, shortage_flag BOOLEAN, note STRING,
  CONSTRAINT pk_fact_inventory_position PRIMARY KEY (site_id, sku_id, as_of_ts)
) COMMENT 'Inventory snapshots';

CREATE TABLE IF NOT EXISTS core.fact_driver_availability (
  driver_id STRING NOT NULL, as_of_ts TIMESTAMP NOT NULL, available_from_ts TIMESTAMP, available_until_ts TIMESTAMP,
  hos_remaining_h DOUBLE, status STRING,
  CONSTRAINT pk_fact_driver_availability PRIMARY KEY (driver_id, as_of_ts)
) COMMENT 'Driver availability and hours of service';

CREATE TABLE IF NOT EXISTS core.fact_route_condition (
  route_id STRING NOT NULL, origin_site_id STRING, dest_site_id STRING, as_of_ts TIMESTAMP NOT NULL,
  weather_status STRING, traffic_index DOUBLE, note STRING,
  CONSTRAINT pk_fact_route_condition PRIMARY KEY (route_id, as_of_ts)
) COMMENT 'Weather and traffic on routes';

CREATE TABLE IF NOT EXISTS core.fact_freight_cost (
  cost_id STRING NOT NULL, load_id STRING, plan_version INT, cost_type STRING, amount_usd DOUBLE,
  currency_note STRING, posted_ts TIMESTAMP,
  CONSTRAINT pk_fact_freight_cost PRIMARY KEY (cost_id)
) COMMENT 'Freight and penalty cost lines per load version';

-- Not in the hero seed: filled by the background data generator. Feeds most of the 39 KPIs.
CREATE TABLE IF NOT EXISTS core.fact_shipment_actual (
  load_id STRING NOT NULL, final_plan_version INT, carrier_id STRING, actual_equipment_type STRING,
  actual_pallets INT, actual_cases DOUBLE, actual_weight_kg DOUBLE, actual_volume_m3 DOUBLE,
  loaded_km DOUBLE, empty_km DOUBLE, drop_locations INT,
  actual_pickup_ts TIMESTAMP, actual_depart_ts TIMESTAMP, actual_arrival_ts TIMESTAMP, pod_ts TIMESTAMP,
  load_changes_after_freeze INT, manual_touch_count INT, rework_flag BOOLEAN,
  CONSTRAINT pk_fact_shipment_actual PRIMARY KEY (load_id)
) COMMENT 'Executed shipment actuals (planned vs actual KPIs)';

-- ===================================================================== agentic (history; live state is in Lakebase ops)

CREATE TABLE IF NOT EXISTS agentic.agentic_alert (
  alert_id STRING NOT NULL, load_id STRING, alert_type STRING, severity STRING, region STRING, origin_name STRING,
  destination_name STRING, headline STRING, detail STRING, exposure_usd DOUBLE, otif_fine_usd DOUBLE, lost_sales_usd DOUBLE,
  track_event_code STRING, owner_role STRING, approval_tier INT, guardrail_id STRING,
  detected_ts TIMESTAMP, resolved_ts TIMESTAMP, status STRING,
  CONSTRAINT pk_agentic_alert PRIMARY KEY (alert_id)
);

CREATE TABLE IF NOT EXISTS agentic.agentic_rca_finding (
  alert_id STRING NOT NULL, rank INT NOT NULL, finding_type STRING, title STRING, detail STRING, signal_source STRING,
  CONSTRAINT pk_agentic_rca_finding PRIMARY KEY (alert_id, rank)
);

CREATE TABLE IF NOT EXISTS agentic.agentic_rca_evidence (
  alert_id STRING NOT NULL, system STRING, label STRING, value STRING
);

CREATE TABLE IF NOT EXISTS agentic.agentic_run (
  run_id STRING NOT NULL, alert_id STRING, started_ts TIMESTAMP, ended_ts TIMESTAMP, status STRING,
  model_name STRING, mlflow_trace_id STRING,
  CONSTRAINT pk_agentic_run PRIMARY KEY (run_id)
);

CREATE TABLE IF NOT EXISTS agentic.agentic_message (
  message_id STRING NOT NULL, run_id STRING, seq INT, message_ts TIMESTAMP, from_agent STRING, to_agent STRING,
  label STRING, message_text STRING,
  CONSTRAINT pk_agentic_message PRIMARY KEY (message_id)
);

CREATE TABLE IF NOT EXISTS agentic.agentic_scenario (
  scenario_id STRING NOT NULL, alert_id STRING, scenario_name STRING, is_recommended BOOLEAN, risk_label STRING,
  carrier_id STRING, equipment_id STRING, pallets INT, cases_on_truck DOUBLE, weight_kg DOUBLE, utilization_pct DOUBLE,
  depart_ts TIMESTAMP, arrival_delay_h DOUBLE, cases_delivered_on_time DOUBLE,
  otif_fine_usd DOUBLE, cancel_cost_usd DOUBLE, incremental_cost_usd DOUBLE, lost_sales_usd DOUBLE,
  direct_cost_usd DOUBLE, net_vs_baseline_usd DOUBLE, ui_headline_usd DOUBLE,
  CONSTRAINT pk_agentic_scenario PRIMARY KEY (scenario_id)
);

CREATE TABLE IF NOT EXISTS agentic.agentic_decision (
  decision_id STRING NOT NULL, alert_id STRING, scenario_id STRING, proposed_by_role STRING, proposed_ts TIMESTAMP,
  sim_factory_ready_ts TIMESTAMP, sim_customer_delay_h DOUBLE, approver_role STRING, decision STRING, reason STRING,
  decided_ts TIMESTAMP, guardrail_id STRING,
  CONSTRAINT pk_agentic_decision PRIMARY KEY (decision_id)
);

CREATE TABLE IF NOT EXISTS agentic.agentic_workflow_run (
  workflow_run_id STRING NOT NULL, alert_id STRING, decision_id STRING, status STRING,
  started_ts TIMESTAMP, completed_ts TIMESTAMP,
  CONSTRAINT pk_agentic_workflow_run PRIMARY KEY (workflow_run_id)
);

CREATE TABLE IF NOT EXISTS agentic.agentic_workflow_task (
  task_id STRING NOT NULL, workflow_run_id STRING, seq INT, task_name STRING, channel STRING, target STRING,
  actor_agent STRING, status STRING, started_ts TIMESTAMP, completed_ts TIMESTAMP, result_note STRING,
  CONSTRAINT pk_agentic_workflow_task PRIMARY KEY (task_id)
);

CREATE TABLE IF NOT EXISTS agentic.agentic_notification_outbox (
  message_id STRING NOT NULL, task_id STRING, channel STRING, recipient STRING, subject STRING, body STRING,
  status STRING, sent_ts TIMESTAMP,
  CONSTRAINT pk_agentic_notification_outbox PRIMARY KEY (message_id)
);

CREATE TABLE IF NOT EXISTS agentic.agentic_value_realized (
  alert_id STRING NOT NULL, saving_usd DOUBLE, avoided_lost_sales_usd DOUBLE, calculated_ts TIMESTAMP, basis STRING,
  CONSTRAINT pk_agentic_value_realized PRIMARY KEY (alert_id)
);

-- ===================================================================== gold

CREATE TABLE IF NOT EXISTS gold.kpi_catalog (
  kpi_no INT NOT NULL, kpi_name STRING, definition STRING, formula STRING, source_system STRING, unit STRING,
  direction STRING COMMENT 'higher / lower / neutral is better', demo_tile STRING, computed_from STRING, origin STRING,
  CONSTRAINT pk_kpi_catalog PRIMARY KEY (kpi_no)
) COMMENT '39 MandalaAI KPIs + 3 demo extensions (40-42)';

CREATE TABLE IF NOT EXISTS gold.kpi_target (
  kpi_no INT NOT NULL, region STRING NOT NULL, target_value DOUBLE, warn_value DOUBLE,
  CONSTRAINT pk_kpi_target PRIMARY KEY (kpi_no, region)
) COMMENT 'Targets per KPI and region (e.g. carrier acceptance >= 93)';

CREATE TABLE IF NOT EXISTS gold.kpi_daily (
  kpi_date DATE NOT NULL, kpi_no INT NOT NULL, region STRING NOT NULL, lane_id STRING, carrier_id STRING,
  numerator DOUBLE, denominator DOUBLE, value DOUBLE, computed_ts TIMESTAMP,
  CONSTRAINT pk_kpi_daily PRIMARY KEY (kpi_date, kpi_no, region)
) COMMENT 'Computed by the gold KPI job from core facts; the UI and Genie read this';

CREATE OR REPLACE VIEW gold.v_loads_clean_e1_e16 AS
WITH ev AS (
  SELECT load_id, COUNT(DISTINCT event_code) AS events_seen, MAX(CASE WHEN is_late THEN 1 ELSE 0 END) AS any_late
  FROM core.fact_track_event WHERE load_id IS NOT NULL GROUP BY load_id)
SELECT COUNT(*) AS loads, SUM(CASE WHEN events_seen = 16 AND any_late = 0 THEN 1 ELSE 0 END) AS loads_clean
FROM ev;

CREATE OR REPLACE VIEW gold.v_value_protected_wtd AS
SELECT SUM(saving_usd) AS value_protected_usd, SUM(avoided_lost_sales_usd) AS avoided_lost_sales_usd, COUNT(*) AS alerts_resolved
FROM agentic.agentic_value_realized
WHERE calculated_ts >= date_trunc('week', current_timestamp());

CREATE OR REPLACE VIEW gold.v_act_now AS
SELECT alert_id, severity, region, origin_name, destination_name, headline, exposure_usd, approval_tier, guardrail_id
FROM agentic.agentic_alert
WHERE status IN ('OPEN', 'IN_PROGRESS', 'AWAITING_APPROVAL');
