-- TCT live demo: Lakebase (Postgres) DDL, schema ops
-- Live operational state for the UI and agents. Low-latency reads/writes, transactional approvals.
-- Synced to UC agentic.* history tables (Lakehouse Sync / CDC) so every decision and task is also in Delta.
-- Column names mirror the UC agentic.* tables where the entity is the same.

CREATE SCHEMA IF NOT EXISTS ops;

-- Alert state machine: DETECTED -> ANALYSING -> SOLUTION_READY -> SIMULATING -> AWAITING_APPROVAL
--                      -> APPROVED | OVERRIDDEN -> EXECUTING -> RESOLVED   (OVERRIDDEN keeps the plan unchanged)
CREATE TABLE IF NOT EXISTS ops.alert_live (
  alert_id         text PRIMARY KEY,
  load_id          text,
  alert_type       text NOT NULL,
  severity         text NOT NULL CHECK (severity IN ('critical', 'warn')),
  region           text,
  origin_name      text,
  destination_name text,
  headline         text,
  detail           text,
  exposure_usd     numeric(12, 2),
  otif_fine_usd    numeric(12, 2),
  lost_sales_usd   numeric(12, 2),
  track_event_code text,
  owner_role       text,
  approval_tier    smallint,
  guardrail_id     text,
  detected_ts      timestamptz NOT NULL,
  resolved_ts      timestamptz,
  status           text NOT NULL CHECK (status IN ('OPEN', 'ANALYSING', 'SOLUTION_READY', 'SIMULATING',
                                                    'AWAITING_APPROVAL', 'APPROVED', 'OVERRIDDEN', 'EXECUTING', 'RESOLVED')),
  version          integer NOT NULL DEFAULT 1,
  updated_ts       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_alert_live_status ON ops.alert_live (status, severity);

CREATE TABLE IF NOT EXISTS ops.rca_finding_live (
  alert_id      text NOT NULL REFERENCES ops.alert_live (alert_id) ON DELETE CASCADE,
  rank          smallint NOT NULL,
  finding_type  text,
  title         text,
  detail        text,
  signal_source text,
  PRIMARY KEY (alert_id, rank)
);

CREATE TABLE IF NOT EXISTS ops.rca_evidence_live (
  alert_id text NOT NULL REFERENCES ops.alert_live (alert_id) ON DELETE CASCADE,
  system   text,
  label    text,
  value    text
);

CREATE TABLE IF NOT EXISTS ops.agent_run_live (
  run_id          text PRIMARY KEY,
  alert_id        text NOT NULL REFERENCES ops.alert_live (alert_id) ON DELETE CASCADE,
  started_ts      timestamptz NOT NULL,
  ended_ts        timestamptz,
  status          text NOT NULL CHECK (status IN ('RUNNING', 'COMPLETED', 'FAILED', 'FALLBACK')),
  model_name      text,
  mlflow_trace_id text
);

-- Agent-to-agent conversation shown in the UI (streamed over SSE)
CREATE TABLE IF NOT EXISTS ops.agent_message_live (
  message_id   text PRIMARY KEY,
  run_id       text NOT NULL REFERENCES ops.agent_run_live (run_id) ON DELETE CASCADE,
  seq          integer NOT NULL,
  message_ts   timestamptz NOT NULL,
  from_agent   text NOT NULL,
  to_agent     text,
  label        text,
  message_text text NOT NULL,
  UNIQUE (run_id, seq)
);

-- Resumable agent state (LangGraph-style checkpoints) so a run survives an app restart
CREATE TABLE IF NOT EXISTS ops.run_checkpoint (
  run_id     text NOT NULL REFERENCES ops.agent_run_live (run_id) ON DELETE CASCADE,
  step       integer NOT NULL,
  node_name  text NOT NULL,
  state_json jsonb NOT NULL,
  created_ts timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (run_id, step)
);

CREATE TABLE IF NOT EXISTS ops.scenario_live (
  scenario_id          text PRIMARY KEY,
  alert_id             text NOT NULL REFERENCES ops.alert_live (alert_id) ON DELETE CASCADE,
  scenario_name        text,
  is_recommended       boolean NOT NULL DEFAULT false,
  risk_label           text,
  carrier_id           text,
  equipment_id         text,
  pallets              integer,
  cases_on_truck       numeric(10, 1),
  weight_kg            numeric(10, 1),
  utilization_pct      numeric(5, 1),
  depart_ts            timestamptz,
  arrival_delay_h      numeric(6, 1),
  cases_delivered_on_time numeric(10, 1),
  otif_fine_usd        numeric(12, 2),
  cancel_cost_usd      numeric(12, 2),
  incremental_cost_usd numeric(12, 2),
  lost_sales_usd       numeric(12, 2),
  direct_cost_usd      numeric(12, 2),
  net_vs_baseline_usd  numeric(12, 2),
  ui_headline_usd      numeric(12, 2),
  computed_by_run_id   text,
  params_json          jsonb
);

-- What-if simulations (slider values) kept for audit
CREATE TABLE IF NOT EXISTS ops.simulation_live (
  simulation_id        text PRIMARY KEY,
  alert_id             text NOT NULL REFERENCES ops.alert_live (alert_id) ON DELETE CASCADE,
  scenario_id          text REFERENCES ops.scenario_live (scenario_id),
  factory_ready_ts     timestamptz,
  customer_delay_h     numeric(4, 1),
  result_json          jsonb,
  created_by_role      text,
  created_ts           timestamptz NOT NULL DEFAULT now()
);

-- Approval or override. Decision rows are append-only; the latest row per alert is authoritative.
CREATE TABLE IF NOT EXISTS ops.decision_live (
  decision_id          text PRIMARY KEY,
  alert_id             text NOT NULL REFERENCES ops.alert_live (alert_id) ON DELETE CASCADE,
  scenario_id          text REFERENCES ops.scenario_live (scenario_id),
  proposed_by_role     text,
  proposed_ts          timestamptz,
  sim_factory_ready_ts timestamptz,
  sim_customer_delay_h numeric(4, 1),
  approver_role        text,
  decision             text NOT NULL CHECK (decision IN ('APPROVED', 'OVERRIDDEN', 'PENDING')),
  reason               text,
  decided_ts           timestamptz,
  guardrail_id         text
);
CREATE INDEX IF NOT EXISTS ix_decision_alert ON ops.decision_live (alert_id, decided_ts DESC);

CREATE TABLE IF NOT EXISTS ops.workflow_run_live (
  workflow_run_id text PRIMARY KEY,
  alert_id        text NOT NULL REFERENCES ops.alert_live (alert_id) ON DELETE CASCADE,
  decision_id     text REFERENCES ops.decision_live (decision_id),
  status          text NOT NULL CHECK (status IN ('RUNNING', 'COMPLETED', 'COMPLETED_OVERRIDE', 'FAILED', 'CANCELLED')),
  started_ts      timestamptz,
  completed_ts    timestamptz
);

CREATE TABLE IF NOT EXISTS ops.workflow_task_live (
  task_id         text PRIMARY KEY,
  workflow_run_id text NOT NULL REFERENCES ops.workflow_run_live (workflow_run_id) ON DELETE CASCADE,
  seq             smallint NOT NULL,
  task_name       text NOT NULL,
  channel         text CHECK (channel IN ('API', 'EMAIL', 'TEAMS', 'SLACK', 'DRIVER_APP', 'DB')),
  target          text,
  actor_agent     text,
  status          text NOT NULL CHECK (status IN ('PENDING', 'RUNNING', 'DONE', 'FAILED', 'SKIPPED')),
  started_ts      timestamptz,
  completed_ts    timestamptz,
  result_note     text,
  UNIQUE (workflow_run_id, seq)
);

-- Outbound notifications are written here, never sent from the demo (a sender can be added later)
CREATE TABLE IF NOT EXISTS ops.notification_outbox (
  message_id text PRIMARY KEY,
  task_id    text REFERENCES ops.workflow_task_live (task_id) ON DELETE CASCADE,
  channel    text,
  recipient  text,
  subject    text,
  body       text,
  status     text NOT NULL DEFAULT 'QUEUED',
  sent_ts    timestamptz
);

CREATE TABLE IF NOT EXISTS ops.guardrail_policy (
  guardrail_id   text PRIMARY KEY,
  guardrail_name text,
  alert_type     text,
  approval_tier  smallint,
  cost_limit_usd numeric(12, 2),
  condition_text text,
  is_active      boolean NOT NULL DEFAULT true
);

CREATE TABLE IF NOT EXISTS ops.value_realized_live (
  alert_id               text PRIMARY KEY REFERENCES ops.alert_live (alert_id) ON DELETE CASCADE,
  saving_usd             numeric(12, 2),
  avoided_lost_sales_usd numeric(12, 2),
  calculated_ts          timestamptz,
  basis                  text
);

-- Chatbot (landing page and RCA view)
CREATE TABLE IF NOT EXISTS ops.chat_session (
  session_id text PRIMARY KEY,
  user_role  text,
  page       text CHECK (page IN ('landing', 'rca', 'other')),
  alert_id   text,
  created_ts timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS ops.chat_message (
  message_id    bigserial PRIMARY KEY,
  session_id    text NOT NULL REFERENCES ops.chat_session (session_id) ON DELETE CASCADE,
  role          text NOT NULL CHECK (role IN ('user', 'assistant', 'tool')),
  content       text,
  sql_text      text,
  mlflow_trace_id text,
  created_ts    timestamptz NOT NULL DEFAULT now()
);

-- Append-only audit of every state change
CREATE TABLE IF NOT EXISTS ops.audit_event (
  audit_id   bigserial PRIMARY KEY,
  entity     text NOT NULL,
  entity_id  text NOT NULL,
  action     text NOT NULL,
  actor      text,
  before_json jsonb,
  after_json  jsonb,
  created_ts timestamptz NOT NULL DEFAULT now()
);

CREATE OR REPLACE FUNCTION ops.fn_alert_audit() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'UPDATE' AND OLD.status IS DISTINCT FROM NEW.status THEN
    INSERT INTO ops.audit_event (entity, entity_id, action, before_json, after_json)
    VALUES ('alert', NEW.alert_id, 'STATUS_CHANGE', jsonb_build_object('status', OLD.status), jsonb_build_object('status', NEW.status));
    NEW.version := OLD.version + 1;
    NEW.updated_ts := now();
  END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_alert_audit ON ops.alert_live;
CREATE TRIGGER trg_alert_audit BEFORE UPDATE ON ops.alert_live
  FOR EACH ROW EXECUTE FUNCTION ops.fn_alert_audit();

-- Demo control: one row; the app polls it. inject = create the late factory message, reset = reload pre_state
CREATE TABLE IF NOT EXISTS ops.demo_control (
  id           smallint PRIMARY KEY DEFAULT 1 CHECK (id = 1),
  demo_date    date NOT NULL,
  mode         text NOT NULL DEFAULT 'LIVE' CHECK (mode IN ('LIVE', 'GOLDEN_FALLBACK')),
  approval_path text NOT NULL DEFAULT 'APPROVE' CHECK (approval_path IN ('APPROVE', 'OVERRIDE')),
  last_action  text,
  last_action_ts timestamptz
);
INSERT INTO ops.demo_control (id, demo_date) VALUES (1, DATE '2026-12-21') ON CONFLICT (id) DO NOTHING;
