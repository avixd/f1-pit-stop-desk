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

# Build the star schema and check it against the data dictionary before saving.
with step(spark, run_id, "03_gold") as info:
    s = {n: load(spark, f"silver_{n}") for n in ("session", "driver", "stint", "lap", "result")}
    frames = transform.gold(s, cfg["wear"])
    check(quality.gold(frames, cfg["quality"], words))
    for name, df in frames.items():
        save(spark, df, name, spec=words[name])
        print(name, len(df))
    info["rows"] = len(frames["fact_lap"])

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
