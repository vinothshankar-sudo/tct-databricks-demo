#!/usr/bin/env python3
"""Run SQL files and load seed CSVs into Databricks through the SQL Statement Execution API.

Auth: the Databricks CLI profile (default tct-dev, `databricks auth login`); no tokens are read or stored here.
Env overrides: DATABRICKS_CONFIG_PROFILE, DATABRICKS_WAREHOUSE_ID, TCT_CATALOG.

  python3 scripts/databricks_sql.py run ddl/03_gold_kpi_daily.sql
  python3 scripts/databricks_sql.py load-background      # seed/background/*.csv (idempotent)
  python3 scripts/databricks_sql.py query "select count(*) from core.fact_load"
"""
import csv
import json
import os
import re
import subprocess
import sys
import tempfile
import time

PROFILE = os.environ.get("DATABRICKS_CONFIG_PROFILE", "tct-dev")
WAREHOUSE = os.environ.get("DATABRICKS_WAREHOUSE_ID", "611f911233fa6c9f")
CATALOG = os.environ.get("TCT_CATALOG", "tct_demo")
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ENV = dict(os.environ, DATABRICKS_AUTH_STORAGE=os.environ.get("DATABRICKS_AUTH_STORAGE", "plaintext"))


def cli(*args):
    r = subprocess.run(["databricks", *args, "-p", PROFILE], capture_output=True, text=True, env=ENV)
    return json.loads(r.stdout)


def sql(stmt):
    body = {"warehouse_id": WAREHOUSE, "statement": stmt, "catalog": CATALOG, "wait_timeout": "50s",
            "on_wait_timeout": "CONTINUE"}
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(body, f)
    try:
        r = cli("api", "post", "/api/2.0/sql/statements", "--json", "@" + f.name)
    finally:
        os.unlink(f.name)
    while r["status"]["state"] in ("PENDING", "RUNNING"):
        time.sleep(3)
        r = cli("api", "get", "/api/2.0/sql/statements/" + r["statement_id"])
    if r["status"]["state"] != "SUCCEEDED":
        raise RuntimeError(stmt[:100] + " -> " + json.dumps(r["status"]))
    return r.get("result", {}).get("data_array", [])


def split_statements(text):
    text = re.sub(r"--[^\n]*", "", text)
    out, cur, quoted = [], "", False
    for ch in text:
        if ch == "'":
            quoted = not quoted
        if ch == ";" and not quoted:
            out.append(cur.strip())
            cur = ""
        else:
            cur += ch
    return [s for s in out + [cur.strip()] if s]


def run_file(path):
    for stmt in split_statements(open(path, encoding="utf-8").read()):
        sql(stmt)
        print("ok:", " ".join(stmt.split())[:90])


def literal(value, dtype):
    if value == "":
        return "NULL"
    if dtype == "STRING":
        return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"
    return f"CAST('{value}' AS {dtype})"


# csv name -> (schema, table, delete predicate that makes the load idempotent)
BACKGROUND = [
    ("dim_lane", "ref", "dim_lane", "lane_id IN ({ids})"),
    ("dim_carrier", "ref", "dim_carrier", "carrier_id IN ({ids})"),
    ("dim_equipment", "ref", "dim_equipment", "equipment_id IN ({ids})"),
    ("fact_load", "core", "fact_load", "load_id LIKE 'LOAD-BG-%'"),
    ("fact_tender", "core", "fact_tender", "load_id LIKE 'LOAD-BG-%'"),
    ("fact_shipment_actual", "core", "fact_shipment_actual", "load_id LIKE 'LOAD-BG-%'"),
    ("fact_freight_cost", "core", "fact_freight_cost", "load_id LIKE 'LOAD-BG-%'"),
    ("gold_kpi_target", "gold", "kpi_target", "true"),
]


def load_csv(path, schema, table, delete_predicate, batch=400):
    rows = list(csv.DictReader(open(path, encoding="utf-8")))
    cols = list(rows[0])
    types = dict(sql(f"select column_name, data_type from {CATALOG}.information_schema.columns "
                     f"where table_schema='{schema}' and table_name='{table}'"))
    ids = ",".join("'" + r[cols[0]] + "'" for r in rows)
    sql(f"DELETE FROM {CATALOG}.{schema}.{table} WHERE " + delete_predicate.format(ids=ids))
    for i in range(0, len(rows), batch):
        values = ",".join("(" + ",".join(literal(r[c], types[c]) for c in cols) + ")" for r in rows[i:i + batch])
        sql(f"INSERT INTO {CATALOG}.{schema}.{table} ({','.join(cols)}) VALUES {values}")
    return len(rows)


def load_background():
    for name, schema, table, pred in BACKGROUND:
        n = load_csv(os.path.join(ROOT, "seed", "background", name + ".csv"), schema, table, pred)
        pattern = {"fact_load": "WHERE load_id LIKE 'LOAD-BG-%'", "fact_tender": "WHERE load_id LIKE 'LOAD-BG-%'",
                   "fact_shipment_actual": "WHERE load_id LIKE 'LOAD-BG-%'",
                   "fact_freight_cost": "WHERE load_id LIKE 'LOAD-BG-%'"}.get(table, "")
        cnt = int(sql(f"select count(*) from {CATALOG}.{schema}.{table} {pattern}")[0][0])
        print(f"{schema}.{table}: csv={n} table={cnt}", "OK" if (cnt == n or not pattern) else "MISMATCH")


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "run":
        run_file(sys.argv[2])
    elif cmd == "load-background":
        load_background()
    elif cmd == "query":
        for row in sql(sys.argv[2]):
            print(row)
    else:
        sys.exit(__doc__)
