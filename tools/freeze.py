"""Freeze the results before the trial ends. Run in a notebook attached to f1_lake, after the last pipeline run.

    exec(open("/lakehouse/default/Files/lib/tools/freeze.py").read())

It reads tables and writes two files to Files/export. Download both. Only freeze.json may go in Git.
"""
import sys
LAKE = "/lakehouse/default/Files"
sys.path.insert(0, f"{LAKE}/lib")
from f1 import freeze

names = [t.name for t in spark.catalog.listTables() if t.name.startswith(("dim_", "fact_", "mart_", "ops_"))]  # noqa: F821 (spark comes from the notebook)
result = freeze.freeze({n: spark.table(n).toPandas() for n in names}, f"{LAKE}/export")  # noqa: F821
print("frozen", len(result["tables"]), "tables,", f"{sum(t['rows'] for t in result['tables'].values()):,}", "rows")
