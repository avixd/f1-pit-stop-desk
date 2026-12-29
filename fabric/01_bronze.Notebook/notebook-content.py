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
seasons = ""  # for example "2023" or "2023,2024"; blank: every season in sources.json
force_reload = False  # True: fetch files again even if already saved
refresh_recent_days = -1  # refetch races this recent; -1: use settings.json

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

# Land raw JSON from OpenF1. Files already saved are skipped, so a re-run resumes.
src, ing = cfg["source"], cfg["ingest"]
years = settings.seasons(seasons, src["seasons"])
recent = ing["refresh_recent_days"] if refresh_recent_days < 0 else refresh_recent_days
api = client.OpenF1Client(src["base_url"], client.RateLimiter(src["max_per_second"], src["max_per_minute"]))

with step(spark, run_id, "01_bronze") as info:
    log = pd.DataFrame(ingest.run(api, src, f"{LAKE}/bronze", years, settle_hours=ing["settle_hours"], refresh_recent_days=recent, force=force_reload))
    if len(log):
        info["rows"] = int(log["rows"].sum())
        log["run_id"] = run_id
        save(spark, log, "ops_ingestion_log", "append")
        print(log.groupby(["endpoint", "status"]).size())
        failed = log[log.status == "failed"]
        if len(failed):
            raise RuntimeError(f"{len(failed)} loads failed. Re-run to retry only those. First: {failed.iloc[0].to_dict()}")

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
