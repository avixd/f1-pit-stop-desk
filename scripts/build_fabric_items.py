"""Generate Fabric Git-format items in fabric/ from the cells below. Re-running keeps logical IDs."""
import json, uuid
from pathlib import Path

OUT = Path(__file__).parents[1] / "fabric"
NS = uuid.UUID("5d3f3d1e-6a0b-4a53-9f0e-0f1f1f1f1f1f")
lid = lambda name: str(uuid.uuid5(NS, name))
# Defaults for a manual run. The pipeline overrides them, so every tag here is also a pipeline parameter.
PARAMS = {
"run_id": 'run_id = ""  # blank: use the current time',
"seasons": 'seasons = ""  # for example "2023" or "2023,2024"; blank: every season in sources.json',
"force_reload": "force_reload = False  # True: fetch files again even if already saved",
"refresh_recent_days": "refresh_recent_days = -1  # refetch races this recent; -1: use settings.json",
"pass_mark": "pass_mark = -1.0  # improvement needed over the baseline; -1: use settings.json",
"reload_model": "reload_model = True  # reload the Power BI model once the tables are saved",
}
USES = {"01_bronze": ["run_id", "seasons", "force_reload", "refresh_recent_days"], "02_silver": ["run_id"], "03_gold": ["run_id"],
        "04_train": ["run_id", "pass_mark"], "05_score": ["run_id"], "06_sensitivity": ["run_id"], "07_publish": ["run_id", "reload_model"]}
HEAD = '''# Shared setup: load the project library and settings from the lakehouse.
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
    '''+'''\"\"\"Save quality results first, so a failed run still leaves evidence, then enforce them.\"\"\"
    result["run_id"] = run_id
    save(spark, result, "ops_quality_results", "append")
    print(result[["check", "severity", "passed", "observed", "expected"]].to_string(index=False))
    quality.enforce(result)
'''
NB = {
"00_check": ["# Checks that Fabric can reach both data sources, and records library versions.\n" + '''import requests, lightgbm, mlflow, pandas

print("pandas", pandas.__version__, "| lightgbm", lightgbm.__version__, "| mlflow", mlflow.__version__)
for url in ("https://api.openf1.org/v1/sessions?year=2025&session_name=Race", "https://api.jolpi.ca/ergast/f1/2025/results.json?limit=1"):
    r = requests.get(url, timeout=60)
    print(r.status_code, len(r.content), url)
    r.raise_for_status()'''],
"01_bronze": [HEAD, '''# Land raw JSON from OpenF1. Files already saved are skipped, so a re-run resumes.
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
            raise RuntimeError(f"{len(failed)} loads failed. Re-run to retry only those. First: {failed.iloc[0].to_dict()}")'''],
"02_silver": [HEAD, '''# Check the raw fields, build typed tables, then check them before anything is saved.
with step(spark, run_id, "02_silver") as info:
    check(quality.bronze(f"{LAKE}/bronze"))
    s = transform.silver(f"{LAKE}/bronze")
    check(quality.silver(s, cfg["quality"], previous_laps=count(spark, "silver_lap")))
    for name, df in s.items():
        save(spark, df, f"silver_{name}")
    info["rows"] = len(s["lap"])'''],
"03_gold": [HEAD, '''# Build the star schema and check it against the data dictionary before saving.
with step(spark, run_id, "03_gold") as info:
    s = {n: load(spark, f"silver_{n}") for n in ("session", "driver", "stint", "lap", "result")}
    frames = transform.gold(s, cfg["wear"])
    check(quality.gold(frames, cfg["quality"], words))
    for name, df in frames.items():
        save(spark, df, name, spec=words[name])
        print(name, len(df))
    info["rows"] = len(frames["fact_lap"])'''],
"04_train": [HEAD, '''# Train the wear model, compare it with the baseline and register it with its evidence.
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
    print(met.to_string(index=False), "\\nPASSED" if passed else "\\nBELOW PASS MARK: scoring will use the best simple rule")''',
'''# Train the pit-stop model: will this driver change tyres within the next three laps?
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
    print(met.to_string(index=False), "\\nPASSED" if passed else "\\nBELOW PASS MARK: scoring will use the best simple rule")'''],
"05_score": [HEAD, '''# Score strategies with the latest model, or with a simple rule if it missed the pass mark.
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
    info["rows"] = sum(len(df) for df in frames.values())''',
'''# Chance of a stop within three laps, for every driver and lap in seasons the model wasn't trained on.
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
    info["rows"] = len(out)'''],
"06_sensitivity": [HEAD, '''# Run by hand after a model change: retrains once per assumption, so it isn't in the pipeline.
import mlflow

mlflow.autolog(disable=True)  # results go to ops_sensitivity, not to an experiment
with step(spark, run_id, "06_sensitivity") as info:
    g = {n: load(spark, n) for n in ("fact_lap", "fact_stint")}
    table = strategy.sensitivity(g, cfg)
    table["run_id"] = run_id
    save(spark, table, "ops_sensitivity", "append", spec=words["ops_sensitivity"])
    info["rows"] = len(table)
    print(table.round(3).to_string(index=False))'''],
"07_publish": [HEAD, '''# Build the business layer that the semantic model imports. Runs last, so it never publishes a half-finished run.
NEEDS = ("dim_session", "dim_driver", "fact_lap", "fact_stint", "fact_result", "fact_pit_probability", "fact_break_even", "fact_tyre_pace", "fact_wear_curve",
         "fact_model_drift", "ops_model_metrics", "ops_pit_model_metrics", "ops_quality_results", "ops_step_log")
with step(spark, run_id, "07_publish") as info:
    g = {n: load(spark, n) for n in NEEDS}
    marts = serve.build(g, strategy.max_stint(g["fact_stint"], cfg["strategy"]["max_stint_quantile"]), datetime.now(timezone.utc))
    check(quality.published(marts, words))
    for name, df in marts.items():
        save(spark, df, name, spec=words[name])
        print(name, len(df))
    info["rows"] = sum(len(df) for df in marts.values())''',
'''# Load the new figures into Power BI. Its own step, so a failed reload can't be mistaken for a failed publish.
if reload_model:
    from f1 import publish
    with step(spark, run_id, "07_reload_model"):
        print("model reload", publish.reload_model()["status"])'''],
}
M = lambda o: "\n".join("# META " + l for l in json.dumps(o, indent=2).splitlines())
KERNEL = {"kernel_info": {"name": "synapse_pyspark"}, "dependencies": {}}
CELL = M({"language": "python", "language_group": "synapse_pyspark"})


def item(folder, kind, name, files):
    d = OUT / folder
    d.mkdir(parents=True, exist_ok=True)
    plat = {"$schema": "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json",
            "metadata": {"type": kind, "displayName": name}, "config": {"version": "2.0", "logicalId": lid(folder)}}
    for f, text in {".platform": json.dumps(plat, indent=2), **files}.items():
        (d / f).write_text(text, newline="\n")


item("f1_lake.Lakehouse", "Lakehouse", "f1_lake", {"lakehouse.metadata.json": "{}"})
for name, cells in NB.items():
    magic = '# MAGIC %%configure -f\n# MAGIC {"defaultLakehouse": {"name": "f1_lake"}}'
    body = f"# Fabric notebook source\n\n# METADATA ********************\n\n{M(KERNEL)}\n"
    if name in USES:  # Fabric overrides the values in this tagged cell
        text = "\n".join(["# Parameters. The pipeline sets these; the values below apply to a manual run."] + [PARAMS[p] for p in USES[name]])
        cells = [("PARAMETERS CELL", text)] + cells
    for c in [magic] + cells:
        tag, c = c if isinstance(c, tuple) else ("CELL", c)
        body += f"\n# {tag} ********************\n\n{c.rstrip()}\n\n# METADATA ********************\n\n{CELL}\n"
    item(f"{name}.Notebook", "Notebook", name, {"notebook-content.py": body})

# Pipeline parameters, with the defaults used by a scheduled run.
PIPE = {"seasons": ("string", ""), "force_reload": ("bool", False), "refresh_recent_days": ("int", -1), "pass_mark": ("float", -1.0), "run_training": ("bool", True), "reload_model": ("bool", True)}
expr = lambda v: {"value": v, "type": "Expression"}


def notebook(name, after):
    """One notebook activity. Every step retries, because a small capacity refuses a new Spark session while another is running or closing."""
    given = {p: {"value": expr("@pipeline().RunId" if p == "run_id" else f"@pipeline().parameters.{p}"), "type": "string" if p == "run_id" else PIPE[p][0]} for p in USES[name]}
    return {"name": name, "type": "TridentNotebook", "dependsOn": [{"activity": after, "dependencyConditions": ["Succeeded"]}] if after else [],
            "policy": {"timeout": "0.03:00:00" if name == "01_bronze" else "0.01:00:00", "retry": 2, "retryIntervalInSeconds": 120, "secureOutput": False, "secureInput": False},
            "typeProperties": {"notebookId": lid(f"{name}.Notebook"), "workspaceId": "00000000-0000-0000-0000-000000000000", "parameters": given,
                               "sessionTag": "f1_refresh"}}  # one shared Spark session; needs high concurrency for pipelines in workspace settings


train = {"name": "if_training", "type": "IfCondition", "dependsOn": [{"activity": "03_gold", "dependencyConditions": ["Succeeded"]}],
         "typeProperties": {"expression": expr("@pipeline().parameters.run_training"), "ifTrueActivities": [notebook("04_train", None)]}}
acts = [notebook("01_bronze", None), notebook("02_silver", "01_bronze"), notebook("03_gold", "02_silver"), train, notebook("05_score", "if_training"), notebook("07_publish", "05_score")]
item("f1_refresh.DataPipeline", "DataPipeline", "f1_refresh", {"pipeline-content.json": json.dumps({"properties": {
    "description": "Loads OpenF1 race data, checks it, trains if asked, scores pit-stop chances and break-even wear, and publishes the business layer.", "activities": acts,
    "parameters": {k: {"type": t, "defaultValue": v} for k, (t, v) in PIPE.items()}}}, indent=2)})
