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
reload_model = True  # reload the Power BI model once the tables are saved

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

# Build the business layer that the semantic model imports. Runs last, so it never publishes a half-finished run.
NEEDS = ("dim_session", "dim_driver", "fact_lap", "fact_stint", "fact_result", "fact_pit_probability", "fact_break_even", "fact_tyre_pace", "fact_wear_curve",
         "fact_model_drift", "ops_model_metrics", "ops_pit_model_metrics", "ops_quality_results", "ops_step_log")
with step(spark, run_id, "07_publish") as info:
    g = {n: load(spark, n) for n in NEEDS}
    marts = serve.build(g, strategy.max_stint(g["fact_stint"], cfg["strategy"]["max_stint_quantile"]), datetime.now(timezone.utc))
    check(quality.published(marts, words))
    for name, df in marts.items():
        save(spark, df, name, spec=words[name])
        print(name, len(df))
    info["rows"] = sum(len(df) for df in marts.values())

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

# Load the new figures into Power BI. Its own step, so a failed reload can't be mistaken for a failed publish.
if reload_model:
    from f1 import publish
    with step(spark, run_id, "07_reload_model"):
        print("model reload", publish.reload_model()["status"])

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
