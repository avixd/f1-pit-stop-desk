"""Delta table helpers for Fabric notebooks: typed writes, comments and run logging."""
from contextlib import contextmanager
from datetime import datetime, timezone
import pandas as pd

SPARK_TYPE = {"b": "boolean", "i": "bigint", "u": "bigint", "f": "double", "M": "timestamp"}


def tidy(df):
    """Give every column one clear type, because Spark rejects mixed pandas columns."""
    d = df.copy()
    for c in d.columns:
        s = d[c]
        if isinstance(s.dtype, pd.DatetimeTZDtype):
            d[c] = s.dt.tz_convert("UTC").dt.tz_localize(None)
        elif s.dtype == object or isinstance(s.dtype, (pd.CategoricalDtype, pd.StringDtype)):
            v = s.dropna()
            if len(v) and v.map(lambda x: isinstance(x, bool)).all():
                d[c] = s.map(lambda x: x is True).astype(bool)
            elif len(v) and v.map(lambda x: isinstance(x, (int, float))).all():
                d[c] = pd.to_numeric(s).astype(float)
            else:
                text = pd.Series([None if pd.isna(x) else str(x) for x in s], index=d.index, dtype=object)
                d[c] = text.where(text.notna(), None)
    return d


def _sql(text):
    """Escape text for use inside a single-quoted SQL string."""
    return text.replace("\\", "").replace("'", "\\'")


def save(spark, df, table, mode="overwrite", spec=None):
    """Write one Delta table with an explicit schema.

    spec is the table's data dictionary entry. Its descriptions travel with the write,
    so the lakehouse shows them without a slow ALTER statement per column.
    """
    if len(df) == 0:
        # An empty rebuild must clear the old rows, or yesterday's rejects would look current.
        if mode == "overwrite" and count(spark, table):
            spark.sql(f"DELETE FROM {table}")
        return
    d, text = tidy(df), (spec or {}).get("columns", {})
    note = lambda c: f" COMMENT '{_sql(text[c])}'" if c in text else ""
    schema = ", ".join(f"`{c}` {SPARK_TYPE.get(d[c].dtype.kind, 'string')}{note(c)}" for c in d.columns)
    # These tables are small, so one file each is quicker to read than many tiny ones.
    frame = spark.createDataFrame(d, schema=schema)
    floats = [c for c in d.columns if d[c].dtype.kind == "f"]
    if floats and hasattr(frame, "replace"):
        # pandas marks a missing number as NaN. SQL and Power BI would read that as a value, not as empty.
        frame = frame.replace(float("nan"), None, subset=floats)
    w = frame.coalesce(1).write.format("delta").mode(mode)
    w.option("overwriteSchema" if mode == "overwrite" else "mergeSchema", "true").saveAsTable(table)
    if spec:
        spark.sql(f"COMMENT ON TABLE {table} IS '{_sql(spec['description'])}'")


def load(spark, table):
    return spark.table(table).toPandas()


def count(spark, table):
    """Row count, or 0 if the table doesn't exist yet."""
    try:
        return spark.table(table).count()
    except Exception:
        return 0


@contextmanager
def step(spark, run_id, name):
    """Log start, end, row count and any error of a pipeline step to ops_step_log."""
    info, start = {"rows": 0}, datetime.now(timezone.utc)
    status, error = "succeeded", None
    try:
        yield info
    except Exception as e:
        status, error = "failed", f"{type(e).__name__}: {e}"[:1000]
        raise
    finally:
        end = datetime.now(timezone.utc)
        save(spark, pd.DataFrame([dict(run_id=run_id, step=name, status=status, rows=info["rows"], started_at=start, finished_at=end,
                                       seconds=(end - start).total_seconds(), error=error)]), "ops_step_log", "append")
