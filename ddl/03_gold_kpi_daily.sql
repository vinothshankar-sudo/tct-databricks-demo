-- TCT live demo: gold KPI job (Databricks SQL)
-- Full refresh of gold.kpi_daily from core facts. Each row stores numerator, denominator and value so the UI can drill down.
--   value = numerator / denominator, times 100 when gold.kpi_catalog.unit is '%'; count KPIs have a NULL denominator and value = numerator.
-- Grain: kpi_date x kpi_no x region, plus an 'All' region. lane_id and carrier_id stay NULL at this grain.
-- kpi_date = date (UTC) of the load's planned departure (planned_slot_ts, plan version 1).
-- Window: the 91 days up to as_of (default 2026-12-20, the day before the demo day), so the hero loads are excluded.
-- Grace for OTD (#40) and on-time dispatch (#41) is 0 min (dim_customer.otif_grace_minutes for the hero customer).
-- Not computed here: #15, #21 (carrier or type grain), #24-26, #29, #30, #38 (need fact_order cutoffs and the order background data),
--   #42 dwell (needs E7/E9 events for background loads). #34 is the same formula as #19.
-- Run: python3 scripts/databricks_sql.py run ddl/03_gold_kpi_daily.sql

INSERT OVERWRITE tct_demo.gold.kpi_daily
WITH p AS (SELECT DATE'2026-12-20' AS as_of, 91 AS window_days, 0 AS grace_min),
tender AS (
  SELECT load_id,
         COUNT(*) AS n_tenders,
         SUM(CASE WHEN response = 'ACCEPTED' THEN 1 ELSE 0 END) AS n_accepted,
         MAX(CASE WHEN tender_seq = 1 AND on_time THEN 1D ELSE 0D END) AS first_on_time,
         MAX(CASE WHEN tender_seq = 1 AND response = 'ACCEPTED' THEN 1D ELSE 0D END) AS first_accepted,
         SUM(CASE WHEN response = 'ACCEPTED' THEN (unix_timestamp(response_ts) - unix_timestamp(tender_ts)) / 60.0 END) AS accept_lead_min
  FROM tct_demo.core.fact_tender GROUP BY load_id),
cost AS (
  SELECT load_id, plan_version, SUM(amount_usd) AS freight_usd FROM tct_demo.core.fact_freight_cost GROUP BY load_id, plan_version),
b AS (
  SELECT DATE(l1.planned_slot_ts) AS d, s.region,
         sa.actual_weight_kg AS w, sa.actual_volume_m3 AS v, sa.actual_pallets AS pal, sa.actual_cases AS ac,
         l.planned_weight_kg AS pw, l.planned_volume_m3 AS pv, l.planned_cases AS pc,
         GREATEST(sa.actual_weight_kg / e.capacity_weight_kg, sa.actual_volume_m3 / e.capacity_volume_m3) AS util,
         e.capacity_weight_kg AS capw, e.capacity_volume_m3 AS capv,
         fc.freight_usd, l.distance_km, sa.loaded_km, sa.empty_km, sa.drop_locations,
         sa.load_changes_after_freeze AS changes, sa.manual_touch_count AS manual, sa.rework_flag AS rework,
         sa.actual_equipment_type, l.planned_equipment_type,
         sa.actual_depart_ts, sa.actual_arrival_ts, l.planned_slot_ts, l.planned_arrival_ts,
         l1.load_created_ts, l1.planned_load_creation_ts, dc.is_contracted,
         t.n_tenders, t.n_accepted, t.first_on_time, t.first_accepted, t.accept_lead_min, p.grace_min
  FROM tct_demo.core.fact_shipment_actual sa
  JOIN tct_demo.core.fact_load l ON l.load_id = sa.load_id AND l.plan_version = sa.final_plan_version
  JOIN tct_demo.core.fact_load l1 ON l1.load_id = sa.load_id AND l1.plan_version = 1
  JOIN tct_demo.ref.dim_site s ON s.site_id = l.origin_site_id
  JOIN tct_demo.ref.dim_equipment e ON e.equipment_id = l.equipment_id
  JOIN tct_demo.ref.dim_carrier dc ON dc.carrier_id = sa.carrier_id
  JOIN tender t ON t.load_id = sa.load_id
  JOIN cost fc ON fc.load_id = sa.load_id AND fc.plan_version = sa.final_plan_version
  CROSS JOIN p
  WHERE DATE(l1.planned_slot_ts) BETWEEN date_sub(p.as_of, p.window_days - 1) AND p.as_of),
long AS (
  SELECT b.d, b.region, k.kpi_no, k.num, k.den
  FROM b LATERAL VIEW stack(33,
    1, CAST(util AS DOUBLE), CAST(1D AS DOUBLE),
    2, CAST(freight_usd AS DOUBLE), CAST((loaded_km + empty_km) * 0.621371 AS DOUBLE),
    3, CAST(first_on_time AS DOUBLE), CAST(1D AS DOUBLE),
    4, CAST(CAST(n_accepted AS DOUBLE) AS DOUBLE), CAST(CAST(n_tenders AS DOUBLE) AS DOUBLE),
    5, CAST(v AS DOUBLE), CAST(1D AS DOUBLE),
    6, CAST(w AS DOUBLE), CAST(1D AS DOUBLE),
    7, CAST(CAST(pal AS DOUBLE) AS DOUBLE), CAST(1D AS DOUBLE),
    8, CAST(first_accepted AS DOUBLE), CAST(1D AS DOUBLE),
    9, CAST(freight_usd AS DOUBLE), CAST(w * distance_km AS DOUBLE),
    10, CAST(freight_usd AS DOUBLE), CAST(v * distance_km AS DOUBLE),
    11, CAST(freight_usd AS DOUBLE), CAST(pal * distance_km AS DOUBLE),
    12, CAST(CASE WHEN util < 0.8 THEN 1D ELSE 0D END AS DOUBLE), CAST(1D AS DOUBLE),
    13, CAST(CASE WHEN util < 0.8 THEN 1D ELSE 0D END AS DOUBLE), CAST(NULL AS DOUBLE),
    14, CAST(CAST(drop_locations AS DOUBLE) AS DOUBLE), CAST(1D AS DOUBLE),
    16, CAST(CAST(changes AS DOUBLE) AS DOUBLE), CAST(1D AS DOUBLE),
    17, CAST(CASE WHEN manual > 0 THEN 1D ELSE 0D END AS DOUBLE), CAST(1D AS DOUBLE),
    18, CAST(CASE WHEN load_created_ts <= planned_load_creation_ts THEN 1D ELSE 0D END AS DOUBLE), CAST(1D AS DOUBLE),
    19, CAST(CASE WHEN pc = ac THEN 1D ELSE 0D END AS DOUBLE), CAST(1D AS DOUBLE),
    20, CAST(CASE WHEN is_contracted THEN 1D ELSE 0D END AS DOUBLE), CAST(1D AS DOUBLE),
    22, CAST(CASE WHEN rework THEN 1D ELSE 0D END AS DOUBLE), CAST(1D AS DOUBLE),
    23, CAST(v AS DOUBLE), CAST(pv AS DOUBLE),
    27, CAST(accept_lead_min AS DOUBLE), CAST(CAST(n_accepted AS DOUBLE) AS DOUBLE),
    28, CAST(CASE WHEN w > capw OR v > capv THEN 1D ELSE 0D END AS DOUBLE), CAST(NULL AS DOUBLE),
    31, CAST(w - pw AS DOUBLE), CAST(pw AS DOUBLE),
    32, CAST(CASE WHEN round(w, 1) = round(pw, 1) THEN 1D ELSE 0D END AS DOUBLE), CAST(1D AS DOUBLE),
    33, CAST(CASE WHEN round(v, 3) = round(pv, 3) THEN 1D ELSE 0D END AS DOUBLE), CAST(1D AS DOUBLE),
    34, CAST(CASE WHEN pc = ac THEN 1D ELSE 0D END AS DOUBLE), CAST(1D AS DOUBLE),
    35, CAST((w - pw) / pw AS DOUBLE), CAST(1D AS DOUBLE),
    36, CAST((v - pv) / pv AS DOUBLE), CAST(1D AS DOUBLE),
    37, CAST((ac - pc) / pc AS DOUBLE), CAST(1D AS DOUBLE),
    39, CAST(CASE WHEN actual_equipment_type = planned_equipment_type THEN 1D ELSE 0D END AS DOUBLE), CAST(1D AS DOUBLE),
    40, CAST(CASE WHEN actual_arrival_ts <= planned_arrival_ts + make_interval(0, 0, 0, 0, 0, grace_min, 0) THEN 1D ELSE 0D END AS DOUBLE), CAST(1D AS DOUBLE),
    41, CAST(CASE WHEN actual_depart_ts <= planned_slot_ts + make_interval(0, 0, 0, 0, 0, grace_min, 0) THEN 1D ELSE 0D END AS DOUBLE), CAST(1D AS DOUBLE)
  ) k AS kpi_no, num, den)
SELECT g.d AS kpi_date, g.kpi_no, COALESCE(g.region, 'All') AS region,
       CAST(NULL AS STRING) AS lane_id, CAST(NULL AS STRING) AS carrier_id,
       g.num AS numerator, g.den AS denominator,
       CASE WHEN g.den IS NULL THEN g.num
            ELSE g.num / NULLIF(g.den, 0) * CASE WHEN kc.unit = '%' THEN 100 ELSE 1 END END AS value,
       current_timestamp() AS computed_ts
FROM (SELECT d, kpi_no, region, SUM(num) AS num, SUM(den) AS den
      FROM long GROUP BY GROUPING SETS ((d, kpi_no, region), (d, kpi_no))) g
JOIN tct_demo.gold.kpi_catalog kc ON kc.kpi_no = g.kpi_no;
