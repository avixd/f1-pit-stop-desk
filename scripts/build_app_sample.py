"""Write app/src/sample/sample.json: SIMULATED answers, so the app can run and be tested without Fabric.

It runs the real pipeline code on the tests' made-up races. No real race data goes into Git.
"""
import json, os, shutil, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]
import numpy as np
import pandas as pd


def marts():
    from fake_api import Fake
    from f1 import client
    import test_notebooks as t
    tmp = Path(tempfile.mkdtemp())
    shutil.copytree(ROOT / "src", tmp / "lib"); shutil.copytree(ROOT / "config", tmp / "config")
    os.environ.update(F1_LAKE=str(tmp), MLFLOW_TRACKING_URI=f"sqlite:///{tmp}/m.db"); os.chdir(tmp)
    cfg = json.loads((tmp / "config/settings.json").read_text())
    cfg["wear"]["gain_min_races"], cfg["model"]["lightgbm"] = 3, {"min_child_samples": 300}
    (tmp / "config/settings.json").write_text(json.dumps(cfg))
    fake = Fake(); client.OpenF1Client = lambda *a, **k: fake
    spark = t.Spark(); t.run_pipeline(spark, "sample", reload_model=False)  # there is no Power BI model to reload here
    return {k: v for k, v in spark.t.items() if k.startswith("mart_")}


def rows(df, digits=4):
    d = df.copy()
    for c in d:
        if str(d[c].dtype).startswith("datetime"): d[c] = d[c].dt.strftime("%Y-%m-%dT%H:%M:%S")
        elif d[c].dtype.kind == "f": d[c] = d[c].round(digits)
    return json.loads(d.to_json(orient="records"))


def main():
    m = marts()
    r, lap, even = m["mart_race"], m["mart_lap"].merge(m["mart_entry"], on="entry_key"), m["mart_break_even"]
    lap["Tyre"] = lap.tyre_key.map(m["mart_tyre"].set_index("tyre_key").tyre)
    out, by = {}, lap.groupby("race_key")
    calls = by.stop_chance.count().replace(0, np.nan)
    out["races"] = rows(pd.DataFrame({"Race key": r.race_key, "Race": r.race, "Season": r.season, "Circuit": r.circuit, "Race date": r.race_date, "Race laps": r.race_laps, "Had safety car": r.had_safety_car,
                                      "Wet tyres used": r.wet_tyres_used, "Driver laps": r.race_key.map(by.size()), "Calls made": r.race_key.map(calls)}).sort_values("Race date", ascending=False))
    for k in r[r.season >= 2025].groupby("season").race_key.max():
        d = lap[lap.race_key == k]
        # Every simulated driver finishes. Retire one, so the app's retirement state is seen and tested too.
        out_car = d.car_number.max()
        d = d[(d.car_number != out_car) | (d.lap <= 30)].assign(result=lambda x: x.result.where(x.car_number != out_car, "Did not finish"), finish_position=lambda x: x.finish_position.where(x.car_number != out_car))
        out[f"race_desk:{k}"] = rows(pd.DataFrame({"Lap": d.lap, "Position": d.position, "Code": d.code, "Driver": d.driver, "Team": d.team, "Tyre": d.Tyre, "Tyre age": d.tyre_age, "Safety car": d.is_safety_car,
                                                   "Band key": d.band_key, "Driver laps": 1, "Stop chance": d.stop_chance, "Stopped soon": d.stopped_soon, "Tyre change": d.stop}))
        cars = d.groupby(["code", "driver", "team", "car_number", "finish_position", "result"], dropna=False).agg(n=("lap", "size"), stops=("stop", "sum")).reset_index().sort_values(["finish_position", "code"])
        out[f"driver_cards:{k}"] = rows(pd.DataFrame({"Code": cars.code, "Driver": cars.driver, "Team": cars.team, "Car number": cars.car_number, "Finish position": cars.finish_position, "Result": cars.result,
                                                      "Driver laps": cars.n, "Stops": cars.stops}))
    s = lap.assign(Season=lap.race_key.map(r.set_index("race_key").season)).dropna(subset=["stop_chance"]).groupby(["Season", "band_key"]).agg(
        n=("stop_chance", "size"), p=("stop_chance", "mean"), y=("stopped_soon", "mean")).reset_index()
    out["calibration"] = rows(pd.DataFrame({"Season": s.Season, "Band key": s.band_key, "Chance band": s.band_key.map(m["mart_chance_band"].set_index("band_key").chance_band), "Calls made": s.n,
                                            "Average stop chance": s.p, "Actual stop rate": s.y}))
    out["break_even"] = rows(even.merge(r[["race_key", "race", "circuit", "season", "race_date"]], on="race_key"), 6)
    # Simulated drivers finish in the order they start, so no team could gain or lose. Shuffle the finishes, or the screen would only ever be seen empty.
    rng = np.random.default_rng(7)
    e = m["mart_entry"].assign(car=lambda d: d.car_number.rank(method="dense").astype(int))
    e["team"] = "Team " + ((e.car + 1) // 2).astype(str)
    d = m["mart_race_result"].merge(e[["entry_key", "team", "code", "car", "result"]], on="entry_key").merge(r[["race_key", "season", "circuit", "race_date"]], on="race_key").merge(
        lap.groupby("entry_key").agg(stops=("stop", "sum"), cheap=("is_safety_car", lambda x: int((x & lap.loc[x.index, "stop"].eq(1)).sum()))), left_on="entry_key", right_index=True)
    d["finish_position"] = (d.position_after_lap_1 + rng.normal(0, 2.5, len(d)) - 2.6 * (d.team == "Team 3") + 2.8 * (d.team == "Team 6")).groupby(d.race_key).rank(method="first")
    gone = rng.random(len(d)) < .08
    d.loc[gone, ["finish_position", "result"]] = [np.nan, "Did not finish"]
    d["usual"] = d.groupby("position_after_lap_1").finish_position.transform("mean").where(~gone)
    d["gain"] = d.usual - d.finish_position
    for season, s in d.groupby("season"):
        g = s.groupby("team"); mean, n, half = g.gain.mean(), g.gain.count(), 2 * g.gain.std() / np.sqrt(g.gain.count())
        few = n < 5  # the real model needs ten; simulated seasons have only six starts a team
        out[f"teams:{season}"] = rows(pd.DataFrame({"Team": mean.index, "Starts": g.size(), "Finish rate": g.finish_position.count() / g.size(), "Average finish": g.finish_position.mean(), "Places gained": mean,
            "Places gained low": (mean - half).where(~few), "Places gained high": (mean + half).where(~few), "Call": np.select([few, mean - half > 0, mean + half < 0], ["Too few results", "Gains places", "Loses places"], "No clear difference"),
            "Stops per finish": g.stops.mean(), "Safety car share": g.cheap.sum() / g.stops.sum()}))
        out[f"team_races:{season}"] = rows(pd.DataFrame({"Race key": s.race_key, "Race date": s.race_date, "Circuit": s.circuit, "Team": s.team, "Code": s.code, "Result": s.result, "Starts": 1, "After lap 1": s.position_after_lap_1,
                                                         "Finish": s.finish_position, "Usual finish": s.usual, "Places gained": s.gain}).sort_values(["Race date", "Code"]))
    # Before the race. The simulated races are all dry with a safety car, so a few are changed to show the other states.
    h = even[even.from_stops == 1].merge(r[["race_key", "circuit", "season", "race_date", "had_safety_car", "wet_tyres_used"]], on="race_key").sort_values("race_date")
    h["had_safety_car"] = h.race_key % 3 != 1
    h.loc[h.race_key == h.race_key.max(), ["wet_tyres_used", "measured_wear_s"]] = [True, np.nan]
    low, mid, high = (h[c] / h.age_laps_saved for c in ("pit_loss_low_s", "pit_loss_s", "pit_loss_high_s"))
    dry, two = h.wear_last_visit_s.notna() & h.measured_wear_s.notna(), h.typical_stops >= 2
    out["track_history"] = rows(pd.DataFrame({"Race key": h.race_key, "Circuit": h.circuit, "Season": h.season, "Race date": h.race_date, "Had safety car": h.had_safety_car, "Wet tyres used": h.wet_tyres_used, "Typical stops": h.typical_stops,
        "Expected before": np.where(dry, np.where(h.wear_last_visit_s > mid, "Two or more", "One"), None), "Right": ((h.wear_last_visit_s > mid) == two).astype(float).where(dry), "Measured wear": h.measured_wear_s,
        "Break-even low": low, "Break-even high": high, "Pit loss": h.pit_loss_s, "Call": np.select([h.measured_wear_s.isna(), h.measured_wear_s > high, h.measured_wear_s < low], ["No dry wear measured", "Pays off", "Does not pay off"], "Too close to call")}
        ).sort_values(["Circuit", "Race date"], ascending=[True, False]))
    c = h.groupby("circuit").had_safety_car
    out["tracks"] = rows(pd.DataFrame({"Circuit": c.size().index, "Visits": c.size(), "Safety cars": c.sum()}))
    out["plan_check"] = [{"Dry visits": int(dry.sum()), "By wear": .7, "By stops": .65, "Constant stops": .5, "Return visits": 9, "Safety car by last visit": .55, "Constant safety car": .7}]
    w = m["mart_wear"].merge(m["mart_tyre"], on="tyre_key")
    for k in r.race_key:
        d = w[w.race_key == k]
        out[f"wear:{k}"] = rows(pd.DataFrame({"Tyre key": d.tyre_key, "Tyre": d.tyre, "Tyre age": d.tyre_age, "Expected wear": d.expected_wear_s}))
    t = m["mart_tyre"]
    out["tyres"] = rows(pd.DataFrame({"Tyre key": t.tyre_key, "Tyre": t.tyre, "Fresh pace error": t.fresh_pace_se, "Wear error": t.wear_se, "Fresh pace": t.fresh_pace_s, "Wear": t.wear_s_per_lap}))
    c = m["mart_model_check"]
    out["models"] = rows(pd.DataFrame({"Check key": c.check_key, "Model": c.model, "Seasons": c.seasons, "Use": c.use, "Error measure": c.error_measure, "Best simple rule": c.best_simple_rule, "Target met": c.passed,
                                       "Rule in use": c.rule_in_use, "Best simple rule error": c.simple_rule_error, "Model error": c.model_error, "Improvement": c.improvement}))
    q = m["mart_data_check"]; bad = q[q.failed == 1]
    out["data_status"] = [{"Status": "Usable, with warnings" if len(bad) else "All checks passed", "Checks run": len(q), "Checks failed": len(bad), "Serious": 0, "Races": len(r),
                           "Last race": str(r.race_date.max())[:19], "Days since check": 0, "Wear error": 0.2}]
    out["failed_checks"] = rows(pd.DataFrame({"Check key": bad.check_key, "Layer": bad.layer, "Check": bad.check, "Severity": bad.severity, "Observed": bad.observed, "Expected": bad.expected, "Failed": 1}))
    out["rule_check"] = [{"Dry races": len(r), "Agreement": 0.5, "Constant guess": 1.0}]
    f = ROOT / "app/src/sample/sample.json"
    f.parent.mkdir(exist_ok=True)
    f.write_text(json.dumps(out, separators=(",", ":"), ensure_ascii=False))
    print(f.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
