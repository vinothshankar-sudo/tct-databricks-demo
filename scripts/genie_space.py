#!/usr/bin/env python3
"""Create (or print) the TCT Genie space over tct_demo.gold, or ask it a question.

Auth: Databricks CLI profile (default tct-dev). No secrets are read or stored.
  python3 scripts/genie_space.py create     # prints the space id
  python3 scripts/genie_space.py ask <space_id> "What is carrier acceptance rate?"
"""
import json
import os
import subprocess
import sys
import time

PROFILE = os.environ.get("DATABRICKS_CONFIG_PROFILE", "tct-dev")
WAREHOUSE = os.environ.get("DATABRICKS_WAREHOUSE_ID", "611f911233fa6c9f")
ENV = dict(os.environ, DATABRICKS_AUTH_STORAGE=os.environ.get("DATABRICKS_AUTH_STORAGE", "plaintext"))
C = "tct_demo.gold"

INSTRUCTIONS = """\
You answer questions about the PepsiCo Transportation Control Tower KPIs from tct_demo.gold. Demo data, 91 days (2026-09-21 to 2026-12-20).
gold.kpi_daily is one row per kpi_no, region and day. Region values: All, Western Europe, MENA, India. Use region = 'All' unless the user names a region. lane_id and carrier_id are NULL.
A KPI over any period is SUM(numerator) / SUM(denominator) * 100 for percentage KPIs. Never average the daily value column.
Join gold.kpi_catalog on kpi_no for the name, definition, unit and direction (higher or lower is better).
Targets are in gold.kpi_target (kpi_no, region, target_value). Compare a KPI with its target when asked how it is doing.
Key KPIs: kpi_no 4 Carrier Acceptance Rate, 3 Tender On-Time Performance, 40 On-time delivery (OTD), 41 On-time dispatch.
Do not invent figures, costs or limits. If the tables do not contain the answer, say so.
gold.v_act_now lists open alerts with exposure_usd and approval_tier. gold.v_value_protected_wtd is value protected week to date."""

KPI_PCT = ("SELECT c.kpi_name, ROUND(SUM(d.numerator) / SUM(d.denominator) * 100, 1) AS value_pct "
           f"FROM {C}.kpi_daily d JOIN {C}.kpi_catalog c ON c.kpi_no = d.kpi_no "
           "WHERE d.region = 'All' AND d.kpi_no IN (3, 4, 40, 41) GROUP BY c.kpi_name ORDER BY c.kpi_name")
EXAMPLES = [
    ("What is the carrier acceptance rate?",
     f"SELECT ROUND(SUM(numerator) / SUM(denominator) * 100, 1) AS carrier_acceptance_pct FROM {C}.kpi_daily WHERE kpi_no = 4 AND region = 'All'"),
    ("Show the four headline KPIs for all regions", KPI_PCT),
    ("Compare carrier acceptance by region with its target",
     f"SELECT d.region, ROUND(SUM(d.numerator) / SUM(d.denominator) * 100, 1) AS acceptance_pct, MAX(t.target_value) AS target "
     f"FROM {C}.kpi_daily d LEFT JOIN {C}.kpi_target t ON t.kpi_no = d.kpi_no AND t.region = d.region "
     "WHERE d.kpi_no = 4 AND d.region <> 'All' GROUP BY d.region ORDER BY d.region"),
    ("Show weekly on-time delivery for all regions",
     f"SELECT DATE_TRUNC('week', kpi_date) AS week, ROUND(SUM(numerator) / SUM(denominator) * 100, 1) AS otd_pct FROM {C}.kpi_daily "
     "WHERE kpi_no = 40 AND region = 'All' GROUP BY 1 ORDER BY 1"),
    ("Which open alerts have the largest exposure?",
     f"SELECT alert_id, severity, region, headline, exposure_usd, approval_tier FROM {C}.v_act_now ORDER BY exposure_usd DESC"),
]
SAMPLES = ["What is the carrier acceptance rate?", "Show the four headline KPIs for all regions",
           "Which region has the lowest tender on-time performance?", "Which open alerts have the largest exposure?"]


def _id(n):  # 32 hex chars, ordered
    return f"{n:032x}"


def serialized() -> str:
    tables = sorted([f"{C}.kpi_catalog", f"{C}.kpi_daily", f"{C}.kpi_target", f"{C}.v_act_now", f"{C}.v_value_protected_wtd"])
    return json.dumps({
        "version": 2,
        "config": {"sample_questions": [{"id": _id(i + 1), "question": [q]} for i, q in enumerate(SAMPLES)]},
        "data_sources": {"tables": [{"identifier": t} for t in tables]},
        "instructions": {
            "text_instructions": [{"id": _id(100), "content": [INSTRUCTIONS]}],
            "example_question_sqls": sorted(
                [{"id": _id(200 + i), "question": [q], "sql": [s]} for i, (q, s) in enumerate(EXAMPLES)], key=lambda x: x["id"]),
        },
    })


def cli(*args):
    r = subprocess.run(["databricks", *args, "-p", PROFILE, "-o", "json"], capture_output=True, text=True, env=ENV)
    if r.returncode:
        sys.exit(r.stderr or r.stdout)
    return json.loads(r.stdout)


def create():
    body = {"title": "TCT KPI assistant", "warehouse_id": WAREHOUSE, "serialized_space": serialized(),
            "description": "Ask questions about Transportation Control Tower KPIs in tct_demo.gold (demo data)."}
    print(cli("api", "post", "/api/2.0/genie/spaces", "--json", json.dumps(body))["space_id"])


def ask(space_id, question):
    msg = cli("api", "post", f"/api/2.0/genie/spaces/{space_id}/start-conversation", "--json", json.dumps({"content": question}))
    cid, mid = msg["conversation_id"], msg["message_id"]
    base = f"/api/2.0/genie/spaces/{space_id}/conversations/{cid}/messages/{mid}"
    for _ in range(60):
        m = cli("api", "get", base)
        if m["status"] in ("COMPLETED", "FAILED", "CANCELLED"):
            break
        time.sleep(3)
    out = {"status": m["status"], "text": None, "sql": None, "rows": None}
    for a in m.get("attachments", []):
        if "text" in a:
            out["text"] = a["text"]["content"]
        if "query" in a:
            out["sql"] = a["query"]["query"]
            r = cli("api", "get", f"{base}/attachments/{a['attachment_id']}/query-result")
            out["rows"] = r.get("statement_response", {}).get("result", {}).get("data_array")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    if sys.argv[1] == "create":
        create()
    else:
        ask(sys.argv[2], sys.argv[3])
