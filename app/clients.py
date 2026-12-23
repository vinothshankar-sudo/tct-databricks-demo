"""Databricks access. Locally the SDK uses the CLI profile (DATABRICKS_CONFIG_PROFILE=tct-dev);
in Databricks Apps it uses the app service principal injected by the platform. No tokens are stored."""
import uuid
from functools import lru_cache

import psycopg
from databricks.sdk import WorkspaceClient
from databricks.sdk.service.sql import StatementParameterListItem, StatementState

import config


@lru_cache
def workspace() -> WorkspaceClient:
    return WorkspaceClient()


def query_uc(statement: str, params: dict | None = None) -> list[dict]:
    """Run a read-only statement on the SQL warehouse and return rows as dicts."""
    w = workspace()
    resp = w.statement_execution.execute_statement(
        warehouse_id=config.WAREHOUSE_ID, catalog=config.CATALOG, statement=statement, wait_timeout="50s",
        parameters=[StatementParameterListItem(name=k, value=str(v)) for k, v in (params or {}).items()] or None)
    if resp.status.state != StatementState.SUCCEEDED:
        raise RuntimeError(resp.status.error.message if resp.status.error else str(resp.status.state))
    cols = [c.name for c in resp.manifest.schema.columns]
    return [dict(zip(cols, row)) for row in (resp.result.data_array or [])]


def lakebase_connection() -> psycopg.Connection:
    """Open a Lakebase connection with a short-lived OAuth database credential."""
    w = workspace()
    inst = w.database.get_database_instance(config.LAKEBASE_INSTANCE)
    cred = w.database.generate_database_credential(request_id=str(uuid.uuid4()), instance_names=[config.LAKEBASE_INSTANCE])
    user = w.config.client_id or w.current_user.me().user_name
    return psycopg.connect(host=inst.read_write_dns, dbname=config.LAKEBASE_DATABASE, user=user,
                           password=cred.token, sslmode="require", connect_timeout=15, autocommit=True,
                           row_factory=psycopg.rows.dict_row)


def query_ops(statement: str, params: tuple = ()) -> list[dict]:
    with lakebase_connection() as conn:
        return conn.execute(statement, params).fetchall()


def llm_chat(messages: list[dict]) -> str:
    """One chat completion from the configured Databricks Foundation Model endpoint (temperature 0)."""
    from databricks.sdk.service.serving import ChatMessage, ChatMessageRole
    resp = workspace().serving_endpoints.query(
        name=config.LLM_ENDPOINT, max_tokens=200, temperature=0,
        messages=[ChatMessage(role=ChatMessageRole(m["role"]), content=m["content"]) for m in messages])
    return resp.choices[0].message.content or ""


def genie_ask(question: str, conversation_id: str | None = None) -> dict:
    """Ask the TCT Genie space. Returns text, generated SQL and result rows (Genie runs the SQL; figures come from gold)."""
    w = workspace()
    if conversation_id:
        msg = w.genie.create_message_and_wait(config.GENIE_SPACE_ID, conversation_id, question)
    else:
        msg = w.genie.start_conversation_and_wait(config.GENIE_SPACE_ID, question)
    out = {"conversation_id": msg.conversation_id, "message_id": msg.message_id, "status": str(msg.status.value),
           "text": None, "sql": None, "columns": None, "rows": None}
    for a in msg.attachments or []:
        if a.text:
            out["text"] = a.text.content
        if a.query:
            out["sql"] = a.query.query
            res = w.genie.get_message_attachment_query_result(config.GENIE_SPACE_ID, msg.conversation_id, msg.message_id, a.attachment_id)
            sr = res.statement_response
            if sr and sr.result:
                out["columns"] = [c.name for c in sr.manifest.schema.columns]
                out["rows"] = sr.result.data_array
    return out
