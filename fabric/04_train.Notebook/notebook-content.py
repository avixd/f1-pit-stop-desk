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
pass_mark = -1.0  # improvement needed over the baseline; -1: use settings.json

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

# Train the wear model, compare it with the baseline and register it with its evidence.
import mlflow

m = {**cfg["model"], **({"pass_mark": pass_mark} if pass_mark >= 0 else {})}
with step(spark, run_id, "04_train") as info:
    laps = load(spark, "fact_lap")
    mlflow.set_experiment(m["name"])
    mlflow.autolog(disable=True)  # log only what we choose
    with mlflow.start_run() as run:
        _, wear, met, passed = model.train_and_compare(laps, m)
        mlflow.log_params({"trees": wear.trees, "pass_mark": m["pass_mark"], "gain_total_s": json.dumps(laps.groupby("year").gain_total_s.first().round(3).to_dict())})
        for r in met.itertuples():
            mlflow.log_metrics({f"{r.split}_model_mae": r.model_mae_s, f"{r.split}_baseline_mae": r.baseline_mae_s})
        mlflow.log_dict(wear.state(), "state.json")  # needed to rebuild the model's inputs when scoring
        x = wear._x(laps[laps.is_model_row].head(5))
        signature = mlflow.models.infer_signature(x.astype({c: str for c in model.CAT}), wear.est.predict(x))
        mlflow.lightgbm.log_model(wear.est, "model", signature=signature)
    version = mlflow.register_model(f"runs:/{run.info.run_id}/model", m["name"]).version
    met["passed"], met["model_version"], met["mlflow_run_id"] = passed, str(version), run.info.run_id
    met["trained_at"], met["run_id"] = datetime.now(timezone.utc), run_id
    save(spark, met, "ops_model_metrics", "append", spec=words["ops_model_metrics"])
    info["rows"] = int(met["rows"].sum())
    print(met.to_string(index=False), "\nPASSED" if passed else "\nBELOW PASS MARK: scoring will use the best simple rule")

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

# Train the pit-stop model: will this driver change tyres within the next three laps?
m = {**cfg["model"], "pit": {**cfg["model"]["pit"], **({"pass_mark": pass_mark} if pass_mark >= 0 else {})}}
with step(spark, run_id, "04_train_pit") as info:
    rows = pit.examples(laps, m["pit"]["horizon"])
    mlflow.set_experiment(m["pit"]["name"])
    with mlflow.start_run() as run:
        stops, met, passed = pit.train_and_compare(rows, m)
        mlflow.log_params({"trees": stops.trees, "pass_mark": m["pit"]["pass_mark"], "horizon": m["pit"]["horizon"]})
        for r in met.itertuples():
            mlflow.log_metrics({f"{r.split}_model_log_loss": r.model_log_loss, f"{r.split}_baseline_log_loss": r.baseline_log_loss, f"{r.split}_model_precision": r.model_precision})
        x = stops.x(rows.head(5))
        signature = mlflow.models.infer_signature(x.astype({"compound": str}), stops.est.predict(x))
        mlflow.lightgbm.log_model(stops.est, "model", signature=signature)
    version = mlflow.register_model(f"runs:/{run.info.run_id}/model", m["pit"]["name"]).version
    met["passed"], met["model_version"], met["mlflow_run_id"] = passed, str(version), run.info.run_id
    met["trained_at"], met["run_id"] = datetime.now(timezone.utc), run_id
    save(spark, met, "ops_pit_model_metrics", "append", spec=words["ops_pit_model_metrics"])
    info["rows"] = int(met["rows"].sum())
    print(met.to_string(index=False), "\nPASSED" if passed else "\nBELOW PASS MARK: scoring will use the best simple rule")

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
