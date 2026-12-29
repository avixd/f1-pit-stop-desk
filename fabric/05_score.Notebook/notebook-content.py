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

# Score strategies with the latest model, or with a simple rule if it missed the pass mark.
import mlflow

mlflow.autolog(disable=True)  # fitting a simple rule here would otherwise create an experiment
m, wear_cfg = cfg["model"], cfg["wear"]
with step(spark, run_id, "05_score") as info:
    if not count(spark, "ops_model_metrics"):
        raise RuntimeError("No trained model yet. Run the pipeline with run_training = true.")
    g = {n: load(spark, n) for n in ("dim_session", "fact_lap", "fact_stint")}
    met = load(spark, "ops_model_metrics")
    last = met.sort_values("trained_at").iloc[-1]
    if last.passed:
        est = mlflow.lightgbm.load_model(f"models:/{m['name']}/{last.model_version}")
        champion, used = model.restore(est, mlflow.artifacts.load_dict(f"runs:/{last.mlflow_run_id}/state.json")), "lightgbm"
    else:
        used, champion = model.simple_champion(g["fact_lap"], m)
    scale, tried = strategy.calibrate(g, champion, cfg["strategy"], wear_cfg)
    print("wear scale", scale)
    print(tried.round(3).to_string(index=False))
    # Only seasons the model wasn't trained on, so the comparison is a fair test.
    plans, scenarios = strategy.score_races(g, champion, cfg["strategy"], wear_cfg, m["valid_seasons"] + m["test_seasons"], scale)
    frames = {
        "fact_strategy": plans,
        "fact_scenario": scenarios,
        "fact_tyre_pace": strategy.tyre_pace(g["fact_lap"]),
        "fact_wear_curve": strategy.wear_curves(g, champion, wear_cfg["reference_laps"]),
        "fact_model_drift": model.drift(g["fact_lap"], champion),
        "fact_break_even": strategy.break_even(g, cfg["strategy"]),
    }
    for name, df in frames.items():
        if name == "fact_break_even":
            continue  # arithmetic on measured values; no model involved
        df["model_used"], df["model_version"] = used, last.model_version
    check(quality.scored(frames, cfg["quality"], words))
    for name, df in frames.items():
        save(spark, df, name, spec=words[name])
        print(name, len(df), used)
    info["rows"] = sum(len(df) for df in frames.values())

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

# Chance of a stop within three laps, for every driver and lap in seasons the model wasn't trained on.
with step(spark, run_id, "05_score_pit") as info:
    if not count(spark, "ops_pit_model_metrics"):
        raise RuntimeError("No trained pit-stop model yet. Run the pipeline with run_training = true.")
    rows = pit.examples(g["fact_lap"], m["pit"]["horizon"])
    last = load(spark, "ops_pit_model_metrics").sort_values("trained_at").iloc[-1]
    if last.passed:
        rule, used = pit.PitModel(), "lightgbm"
        rule.est = mlflow.lightgbm.load_model(f"models:/{m['pit']['name']}/{last.model_version}")
    else:
        used, rule = pit.simple_champion(rows, m)
    rows = rows[rows.year.isin(m["valid_seasons"] + m["test_seasons"])].reset_index(drop=True)
    out = rows[["session_key", "driver_number", "lap_number"]].assign(pit_probability=rule.predict(rows), stopped=rows.stopped, model_used=used, model_version=last.model_version)
    check(quality.pit_scored(out, rows.year, cfg["quality"], words))
    print(pit.calibration(out.pit_probability, out.stopped).round(3).to_string(index=False))
    save(spark, out, "fact_pit_probability", spec=words["fact_pit_probability"])
    info["rows"] = len(out)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
