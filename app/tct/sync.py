"""Sync Lakebase ops.* rows to the UC agentic.* history tables (MERGE by primary key through the SQL warehouse).
Columns are matched by name; ops-only columns (version, updated_ts) are skipped."""
import json
from datetime import date, datetime
from decimal import Decimal

PAIRS = [  # (ops table, UC table, key columns)
    ("alert_live", "agentic_alert", ["alert_id"]),
    ("rca_finding_live", "agentic_rca_finding", ["alert_id", "rank"]),
    ("agent_run_live", "agentic_run", ["run_id"]),
    ("agent_message_live", "agentic_message", ["message_id"]),
    ("scenario_live", "agentic_scenario", ["scenario_id"]),
    ("decision_live", "agentic_decision", ["decision_id"]),
    ("workflow_run_live", "agentic_workflow_run", ["workflow_run_id"]),
    ("workflow_task_live", "agentic_workflow_task", ["task_id"]),
    ("notification_outbox", "agentic_notification_outbox", ["message_id"]),
    ("value_realized_live", "agentic_value_realized", ["alert_id"]),
]


def literal(v) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, (int, float, Decimal)):
        return str(v)
    if isinstance(v, datetime):
        return f"TIMESTAMP'{v.isoformat()}'"
    if isinstance(v, date):
        return f"DATE'{v.isoformat()}'"
    if isinstance(v, (dict, list)):
        v = json.dumps(v)
    return "'" + str(v).replace("\\", "\\\\").replace("'", "\\'") + "'"


def merge_sql(uc_table: str, columns: list[str], keys: list[str], rows: list[dict]) -> str:
    vals = ",\n".join("(" + ", ".join(literal(r[c]) for c in columns) + ")" for r in rows)
    on = " AND ".join(f"t.{k} = s.{k}" for k in keys)
    sets = ", ".join(f"t.{c} = s.{c}" for c in columns if c not in keys)
    return (f"MERGE INTO agentic.{uc_table} t USING (SELECT * FROM VALUES\n{vals}\nAS s({', '.join(columns)})) s ON {on}\n"
            f"WHEN MATCHED THEN UPDATE SET {sets}\nWHEN NOT MATCHED THEN INSERT *")


def sync_all(query_ops, query_uc, tables=PAIRS) -> dict:
    """Copy every ops table to its UC twin; returns rows synced per table."""
    counts = {}
    for ops_t, uc_t, keys in tables:
        rows = query_ops(f"SELECT * FROM ops.{ops_t}")
        if not rows:
            counts[uc_t] = 0
            continue
        uc_cols = [r["col_name"] for r in query_uc(f"DESCRIBE TABLE agentic.{uc_t}") if r["col_name"] and not r["col_name"].startswith("#")]
        cols = [c for c in uc_cols if c in rows[0]]
        for i in range(0, len(rows), 200):
            query_uc(merge_sql(uc_t, cols, keys, rows[i:i + 200]))
        counts[uc_t] = len(rows)
    return counts
