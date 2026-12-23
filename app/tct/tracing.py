"""MLflow tracing for agent runs and tool calls. Everything here is optional: if mlflow is missing or tracing is
not configured, spans are no-ops and the demo is unaffected."""
import contextlib
import os

_ready = False


def setup() -> bool:
    """Point MLflow at the Databricks workspace and the experiment named in MLFLOW_EXPERIMENT_NAME."""
    global _ready
    name = os.environ.get("MLFLOW_EXPERIMENT_NAME")
    if not name:
        return False
    try:
        import mlflow
        mlflow.set_tracking_uri("databricks")
        uc_schema = os.environ.get("MLFLOW_TRACE_UC_SCHEMA")  # catalog.schema; spans go to UC tables instead of workspace storage
        if uc_schema:
            from mlflow.entities import UnityCatalog
            catalog, schema = uc_schema.split(".")
            mlflow.set_experiment(name, trace_location=UnityCatalog(catalog, schema))
        else:
            mlflow.set_experiment(name)
        _ready = True
    except Exception:
        _ready = False
    return _ready


@contextlib.contextmanager
def span(name: str, span_type: str = "TOOL", inputs=None, attrs=None):
    """Yield a mutable holder; set holder['outputs'] and read holder['trace_id'] (root spans)."""
    holder = {"outputs": None, "trace_id": None}
    if not _ready:
        yield holder
        return
    import mlflow
    try:
        cm = mlflow.start_span(name=name, span_type=span_type, attributes=attrs or {})
        s = cm.__enter__()
        if inputs is not None:
            s.set_inputs(inputs)
        holder["trace_id"] = getattr(s, "trace_id", None)
    except Exception:  # tracing must never break a run
        yield holder
        return
    try:
        yield holder
    except BaseException as exc:
        try:
            cm.__exit__(type(exc), exc, exc.__traceback__)
        except Exception:
            pass
        raise
    try:
        if holder["outputs"] is not None:
            s.set_outputs(holder["outputs"])
        cm.__exit__(None, None, None)
    except Exception:
        pass
