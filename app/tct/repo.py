"""Lakebase (ops schema) persistence. service.py depends only on this method set, so tests use an in-memory twin."""
from contextlib import contextmanager

from psycopg.types.json import Jsonb


class PgRepo:
    def __init__(self, connect):
        self._connect = connect
        self._conn = None

    @contextmanager
    def transaction(self):
        """All writes inside the block commit together or not at all."""
        if self._conn is not None:
            yield
            return
        conn = self._connect()
        conn.autocommit = False
        self._conn = conn
        try:
            yield
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            self._conn = None
            conn.close()

    def _run(self, sql, params=()):
        if self._conn is not None:
            cur = self._conn.execute(sql, params)
            return cur.fetchall() if cur.description else cur.rowcount
        with self._connect() as conn:
            cur = conn.execute(sql, params)
            return cur.fetchall() if cur.description else cur.rowcount

    def _insert(self, table, row, conflict=None):
        cols = list(row)
        vals = [Jsonb(v) if isinstance(v, (dict, list)) else v for v in row.values()]
        sql = f"INSERT INTO ops.{table} ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})"
        if conflict:
            sets = ", ".join(f"{c} = EXCLUDED.{c}" for c in cols if c != conflict)
            sql += f" ON CONFLICT ({conflict}) DO UPDATE SET {sets}"
        self._run(sql, vals)

    def _update(self, table, key, key_val, fields):
        sets = ", ".join(f"{c} = %s" for c in fields)
        self._run(f"UPDATE ops.{table} SET {sets} WHERE {key} = %s", [*fields.values(), key_val])

    # alerts
    def get_alert(self, alert_id):
        rows = self._run("SELECT * FROM ops.alert_live WHERE alert_id = %s", (alert_id,))
        return rows[0] if rows else None

    def transition_alert(self, alert_id, expected, new, resolved_ts=None) -> bool:
        """Compare-and-set on status; returns False if another writer moved the alert first."""
        n = self._run("UPDATE ops.alert_live SET status = %s, resolved_ts = COALESCE(%s, resolved_ts) "
                      "WHERE alert_id = %s AND status = %s", (new, resolved_ts, alert_id, expected))
        return n == 1

    # scenarios, guardrails
    def get_scenario(self, scenario_id):
        rows = self._run("SELECT * FROM ops.scenario_live WHERE scenario_id = %s", (scenario_id,))
        return rows[0] if rows else None

    def upsert_scenario(self, row):
        self._insert("scenario_live", row, conflict="scenario_id")

    def get_guardrail(self, guardrail_id):
        rows = self._run("SELECT * FROM ops.guardrail_policy WHERE guardrail_id = %s", (guardrail_id,))
        return rows[0] if rows else None

    # decisions (append-only), workflow, outbox, value
    def insert_decision(self, row):
        self._insert("decision_live", row)

    def decisions(self, alert_id):
        return self._run("SELECT * FROM ops.decision_live WHERE alert_id = %s ORDER BY decision_id", (alert_id,))

    def insert_workflow_run(self, row):
        self._insert("workflow_run_live", row)

    def update_workflow_run(self, run_id, **fields):
        self._update("workflow_run_live", "workflow_run_id", run_id, fields)

    def insert_task(self, row):
        self._insert("workflow_task_live", row)

    def update_task(self, task_id, **fields):
        self._update("workflow_task_live", "task_id", task_id, fields)

    def insert_outbox(self, row):
        self._insert("notification_outbox", row)

    def upsert_value(self, row):
        self._insert("value_realized_live", row, conflict="alert_id")

    def audit(self, entity, entity_id, action, actor, before=None, after=None):
        self._insert("audit_event", {"entity": entity, "entity_id": entity_id, "action": action, "actor": actor,
                                     "before_json": before, "after_json": after})

    # agent runs, messages, RCA
    def insert_run(self, row):
        self._insert("agent_run_live", row)

    def update_run(self, run_id, **fields):
        self._update("agent_run_live", "run_id", run_id, fields)

    def insert_message(self, row):
        self._insert("agent_message_live", row)

    def messages(self, run_id, after_seq=0):
        return self._run("SELECT * FROM ops.agent_message_live WHERE run_id = %s AND seq > %s ORDER BY seq", (run_id, after_seq))

    def run(self, run_id):
        rows = self._run("SELECT * FROM ops.agent_run_live WHERE run_id = %s", (run_id,))
        return rows[0] if rows else None

    def latest_run(self, alert_id):
        rows = self._run("SELECT * FROM ops.agent_run_live WHERE alert_id = %s ORDER BY started_ts DESC LIMIT 1", (alert_id,))
        return rows[0] if rows else None

    def insert_finding(self, row):
        self._insert("rca_finding_live", row)

    def insert_evidence(self, row):
        self._insert("rca_evidence_live", row)

    def clear_analysis(self, alert_id):
        """Drop a previous analysis for the alert (runs cascade to messages)."""
        for t in ("rca_finding_live", "rca_evidence_live", "scenario_live", "agent_run_live"):
            self._run(f"DELETE FROM ops.{t} WHERE alert_id = %s", (alert_id,))

    def list_alerts(self):
        return self._run("SELECT * FROM ops.alert_live ORDER BY severity, detected_ts DESC")

    def alert_detail(self, alert_id):
        q = lambda sql: self._run(sql, (alert_id,))  # noqa: E731
        return {"findings": q("SELECT * FROM ops.rca_finding_live WHERE alert_id = %s ORDER BY rank"),
                "evidence": q("SELECT * FROM ops.rca_evidence_live WHERE alert_id = %s"),
                "scenarios": q("SELECT * FROM ops.scenario_live WHERE alert_id = %s ORDER BY scenario_id"),
                "decisions": q("SELECT * FROM ops.decision_live WHERE alert_id = %s ORDER BY decision_id"),
                "workflow_runs": q("SELECT * FROM ops.workflow_run_live WHERE alert_id = %s"),
                "tasks": q("SELECT t.* FROM ops.workflow_task_live t JOIN ops.workflow_run_live w USING (workflow_run_id) "
                           "WHERE w.alert_id = %s ORDER BY t.workflow_run_id, t.seq"),
                "value": q("SELECT * FROM ops.value_realized_live WHERE alert_id = %s")}

    def demo_control(self):
        return self._run("SELECT * FROM ops.demo_control WHERE id = 1")[0]

    def set_demo_control(self, mode=None, approval_path=None):
        self._run("UPDATE ops.demo_control SET mode = COALESCE(%s, mode), approval_path = COALESCE(%s, approval_path), "
                  "last_action = 'set_control', last_action_ts = now() WHERE id = 1", (mode, approval_path))
