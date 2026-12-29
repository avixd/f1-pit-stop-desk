"""Read-only results report. Run it in a notebook attached to f1_lake; it writes nothing:
    exec(open("/lakehouse/default/Files/lib/tools/results_check.py").read())

It scores every simple rule as well as the model, so a weak opponent can't flatter the model.
"""
import sys
import pandas as pd
sys.path.insert(0, "/lakehouse/default/Files/lib")
import mlflow
mlflow.autolog(disable=True)  # Fabric logs every model fit by default, which would create an experiment
from f1 import model, pit, settings

pd.set_option("display.width", 220, "display.max_columns", 40, "display.max_colwidth", 60)
read = lambda t: spark.table(t).toPandas()  # noqa: F821 (spark comes from the notebook)
show = lambda title, d: print(f"\n== {title}\n{d.to_string(index=False)}")

# 1. Model against simpler rules, all fitted on 2023 and 2024 only.
laps = read("fact_lap")
rows = laps[laps.is_model_row]
train = rows[rows.year <= 2024]
rules = {**{n: c().fit(train) for n, c in model.SIMPLE.items()}, "model": model.WearModel(**settings.load("/lakehouse/default/Files/config")["model"]["lightgbm"]).fit(train)}
show("mean absolute error, seconds", pd.DataFrame(
    [{"year": y, "rows": len(d), **{n: round(model.error(r, d), 3) for n, r in rules.items()}} for y, d in rows.groupby("year")]))
print("trees", rules["model"].trees)
show("largest wear rates in the baseline", pd.DataFrame([(*k, v) for k, v in rules["tyre_circuit_rate"].both.items()], columns=["tyre", "circuit", "s_per_lap"]).sort_values("s_per_lap").iloc[[0, 1, 2, -3, -2, -1]].round(3))

# 2. Data loaded, tyre pace and strategy results.
show("laps", laps.groupby("year").agg(races=("session_key", "nunique"), laps=("lap_number", "size"), model_share=("is_model_row", "mean"),
                                      race_gain_s=("gain_total_s", "first")).round(3).reset_index())
show("tyre pace", read("fact_tyre_pace").round(3))
session, plans = read("dim_session"), read("fact_strategy")
plans = plans.merge(session[["session_key", "year"]], on="session_key")
plans["same_stops"] = plans.actual_stops == plans.recommended_stops
show("strategy", plans.groupby(["year", "race_had_neutral_laps"]).agg(
    scored=("driver_number", "size"), gain_low=("gain_low_s", "median"),
    gain=("estimated_gain_s", "median"), gain_high=("gain_high_s", "median"), stops=("actual_stops", "mean"), best_stops=("recommended_stops", "mean"),
    same_stops=("same_stops", "mean"), wear_scale=("wear_scale", "first")).round(3).reset_index())

# 2b. Pit-stop prediction and break-even wear.
show("pit-stop model", read("ops_pit_model_metrics").sort_values("trained_at").tail(3).drop(columns=["mlflow_run_id", "trained_at", "run_id"]).round(4))
pits = read("fact_pit_probability").merge(session[["session_key", "year"]], on="session_key")
print("rule used", pits.model_used.unique())
for y, p in pits.groupby("year"):
    show(f"pit-stop chance against what happened, {y}", pit.calibration(p.pit_probability, p.stopped).round(3))
even = read("fact_break_even").merge(session[["session_key", "year", "circuit_short_name"]], on="session_key")
show("break-even wear for a second stop, 2025", even[(even.year == 2025) & (even.from_stops == 1)][["circuit_short_name", "race_laps", "pit_loss_s", "break_even_low_s", "break_even_s", "break_even_high_s", "measured_wear_s", "typical_stops"]].round(3))
# Does the rule agree with what teams did? Dry races only, every season.
dry = even[(even.from_stops == 1) & even.measured_wear_s.notna()].assign(pays=lambda d: d.measured_wear_s > d.break_even_s)
show("typical stops where a second stop pays off on measured wear, or not", dry.groupby("pays").typical_stops.agg(["size", "mean", "median", lambda s: (s >= 2).mean()]).round(3).reset_index())

# 3. Data quality and run log for the latest run.
show("rejected stints", read("silver_stint_rejected"))
steps = read("ops_step_log").sort_values("started_at")
last, checks = steps.run_id.iloc[-1], read("ops_quality_results")
show("checks not passed", checks[(checks.run_id == last) & ~checks.passed][["layer", "check", "severity", "observed", "expected"]])
show("steps", steps[steps.run_id == last][["step", "status", "rows", "seconds"]])

# 4. Podiums to compare with the official classification.
podium = read("fact_result").merge(read("dim_driver"), on=["session_key", "driver_number"]).merge(session, on="session_key")
podium = podium[(podium.year == 2025) & (pd.to_numeric(podium.position) <= 3) & podium.circuit_short_name.isin(["Monza", "Silverstone", "Suzuka"])]
show("2025 podiums", podium.sort_values(["session_key", "position"])[["circuit_short_name", "position", "full_name", "number_of_laps"]])
