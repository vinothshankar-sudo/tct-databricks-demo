import os

CATALOG = os.environ.get("TCT_CATALOG", "tct_demo")
WAREHOUSE_ID = os.environ.get("DATABRICKS_WAREHOUSE_ID", "611f911233fa6c9f")
LAKEBASE_INSTANCE = os.environ.get("LAKEBASE_INSTANCE", "tct-demo-db")
LAKEBASE_DATABASE = os.environ.get("LAKEBASE_DATABASE", "databricks_postgres")
LLM_ENDPOINT = os.environ.get("LLM_ENDPOINT", "databricks-meta-llama-3-3-70b-instruct")
GENIE_SPACE_ID = os.environ.get("GENIE_SPACE_ID", "")
