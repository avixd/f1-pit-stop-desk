# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   },
# META   "dependencies": {}
# META }

# CELL ********************

# MAGIC %%configure -f
# MAGIC {"defaultLakehouse": {"name": "f1_lake"}}

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# PARAMETERS CELL ********************

# Parameters. The pipeline sets these; the values below apply to a manual run.
run_id = ""  # blank: use the current time

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

# Shared setup: load the project library and settings from the lakehouse.
import os, sys, json
from datetime import datetime, timezone
import pandas as pd

LAKE = os.environ.get("F1_LAKE", "/lakehouse/default/Files")
sys.path.insert(0, f"{LAKE}/lib")
from f1 import client, ingest, transform, quality, model, pit, strategy, serve, settings
from f1.lake import save, load, count, step

cfg = settings.load(f"{LAKE}/config")
words = cfg["dictionary"]  # table and column descriptions
run_id = run_id or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def check(result):
    """Save quality results first, so a failed run still leaves evidence, then enforce them."""
    result["run_id"] = run_id
    save(spark, result, "ops_quality_results", "append")
    print(result[["check", "severity", "passed", "observed", "expected"]].to_string(index=False))
    quality.enforce(result)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

# Run by hand after a model change: retrains once per assumption, so it isn't in the pipeline.
import mlflow

mlflow.autolog(disable=True)  # results go to ops_sensitivity, not to an experiment
with step(spark, run_id, "06_sensitivity") as info:
    g = {n: load(spark, n) for n in ("fact_lap", "fact_stint")}
    table = strategy.sensitivity(g, cfg)
    table["run_id"] = run_id
    save(spark, table, "ops_sensitivity", "append", spec=words["ops_sensitivity"])
    info["rows"] = len(table)
    print(table.round(3).to_string(index=False))

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
