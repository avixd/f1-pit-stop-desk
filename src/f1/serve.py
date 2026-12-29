"""Business layer: small, business-named tables that the semantic model imports as they are.

Why this layer exists
- Rules that are true for every user (which laps count, what a chance band is, which training run
  is current) belong upstream, where they are tested with the pipeline. Only questions that depend
  on what the user picks, such as a different pit loss, are left to DAX.
- The model never reads fact_ tables directly. They can change for engineering reasons without
  breaking a measure, because this file is the only place that maps one to the other.
- Each table has one grain and whole-number keys. Whole numbers compress well, and one-to-many
  relationships on them are the fastest joins an import model has.
"""
import numpy as np
import pandas as pd
from .transform import DRY

# Whole-number tyre keys, in order from softest. They double as the sort order.
TYRES = {**{c: i for i, c in enumerate(DRY, 1)}, "INTERMEDIATE": 4, "WET": 5, "UNKNOWN": 6}
# Upper edges of the chance bands. The app uses the same ones to show how often calls were right.
BANDS = [0, .05, .1, .2, .3, .5, 1.000001]
BAND_NAMES = ["Under 5%", "5 to 10%", "10 to 20%", "20 to 30%", "30 to 50%", "Over 50%"]


def entry_key(d):
    """One whole number for a driver in a race. A driver can change team, so each race is its own entry."""
    return d.session_key.astype("int64") * 1000 + d.driver_number.astype("int64")


def race(g):
    laps = g["fact_lap"].groupby("session_key").agg(race_laps=("total_laps", "first"), had_safety_car=("is_neutral", "max"), track_temp_c=("track_temperature", "median"))
    wet = g["fact_break_even"].groupby("session_key").wet_tyres_used.first()
    d = g["dim_session"].merge(laps, left_on="session_key", right_index=True).merge(wet, left_on="session_key", right_index=True)
    return pd.DataFrame({
        "race_key": d.session_key, "season": d.year, "race": d.year.astype(str) + " " + d.circuit_short_name, "circuit": d.circuit_short_name, "country": d.country_name,
        "race_date": pd.to_datetime(d.date_start, utc=True).dt.normalize(), "race_laps": d.race_laps, "track_temp_c": d.track_temp_c.round(1),
        "had_safety_car": d.had_safety_car.astype(bool), "wet_tyres_used": d.wet_tyres_used.astype(bool),
        "safety_car_last_visit": d.session_key.map(last_visit(g).had_safety_car)}).sort_values("race_date")


def last_visit(g):
    """What the previous race at the same circuit showed, one row per race. Blank on a first visit.

    It answers "what did we know before this race?", so it only ever looks back. Wear and stops are given only when
    this race and the one before were both dry: rain forces stops, so a wet race says nothing about a dry plan.
    """
    e = g["fact_break_even"]
    d = e[e.from_stops == 1].merge(g["dim_session"][["session_key", "circuit_short_name", "date_start"]], on="session_key")
    d["had_safety_car"] = d.session_key.map(g["fact_lap"].groupby("session_key").is_neutral.max()).astype(float)  # 0/1, so that blank stays possible
    d = d.sort_values("date_start").set_index("session_key")
    before = d.groupby("circuit_short_name")[["measured_wear_s", "typical_stops", "had_safety_car"]].shift()
    both_dry = d.measured_wear_s.notna() & before.measured_wear_s.notna()
    before[["measured_wear_s", "typical_stops"]] = before[["measured_wear_s", "typical_stops"]].where(both_dry)
    return before


def entry(g):
    d = g["dim_driver"].merge(g["fact_result"], on=["session_key", "driver_number"], how="left")
    d = d[d.session_key.isin(g["fact_lap"].session_key)]
    truth = lambda c: d[c].map(lambda v: v is True or v == 1)
    status = np.select([truth("dsq"), truth("dns"), truth("dnf"), d.position.isna()], ["Disqualified", "Did not start", "Did not finish", "Unknown"], "Finished")
    return pd.DataFrame({"entry_key": entry_key(d), "driver": d.full_name, "code": d.name_acronym, "team": d.team_name.fillna("Unknown"),
                         "car_number": d.driver_number, "finish_position": pd.to_numeric(d.position), "result": status})


def race_result(g):
    """One row per driver per race, with a fair yardstick for the finish.

    Places gained from the start would flatter slow cars: a driver on pole can only lose. So each finish is compared
    with the average finish of everyone who held the same position after lap 1, over all seasons. Lap 1 is excluded
    because its collisions say little about a team's race. Only classified finishers are compared; a retirement is
    counted by the finish rate instead of being guessed as a last place.
    """
    laps, e = lap(g), entry(g)
    after = laps[laps.lap == 2].set_index("entry_key").position  # position at the start of lap 2
    d = e[["entry_key", "result", "finish_position"]].assign(race_key=e.entry_key // 1000, position_after_lap_1=e.entry_key.map(after))
    done = d.result.eq("Finished")
    d["finish_position"] = d.finish_position.where(done)
    usual = d[done].groupby("position_after_lap_1").finish_position.mean()
    d["usual_finish"] = d.position_after_lap_1.map(usual).where(done).round(4)
    d["places_gained"] = d.usual_finish - d.finish_position
    d["started"], d["finished"] = d.result.ne("Did not start").astype("int64"), done.astype("int64")
    return d.drop(columns="result").sort_values("entry_key", ignore_index=True)


def tyre(g):
    d = pd.DataFrame({"tyre_key": list(TYRES.values()), "compound": list(TYRES)}).merge(g["fact_tyre_pace"], on="compound", how="left")
    return d.assign(tyre=d.compound.str.capitalize())[["tyre_key", "tyre", "fresh_pace_s", "fresh_pace_se", "wear_s_per_lap", "wear_se", "races"]].rename(columns={"races": "races_measured"})


def band():
    return pd.DataFrame({"band_key": range(1, len(BAND_NAMES) + 1), "chance_band": BAND_NAMES})


def lap(g):
    """Driver laps, with the stop chance on the same row.

    Both have the same grain, so one table avoids a second 45,000-row fact and a many-to-many question
    about how they relate. A blank chance means the season was used for training, or no call was possible.
    """
    d = g["fact_lap"].merge(g["fact_pit_probability"][["session_key", "driver_number", "lap_number", "pit_probability", "stopped"]],
                            on=["session_key", "driver_number", "lap_number"], how="left")
    known = d.pit_probability.notna()
    out = pd.DataFrame({
        "race_key": d.session_key, "entry_key": entry_key(d), "tyre_key": d.compound.map(TYRES).fillna(TYRES["UNKNOWN"]).astype("int64"),
        "band_key": pd.cut(d.pit_probability, BANDS, right=False, labels=False) + 1,
        "lap": d.lap_number, "position": d.groupby(["session_key", "lap_number"]).date_start.rank(method="first"),
        "tyre_age": pd.to_numeric(d.tyre_age), "lap_time_s": d.lap_duration.round(3), "is_safety_car": d.is_neutral.astype(bool),
        # 0/1 numbers, not true/false, so a measure can simply SUM them. That is the cheapest scan there is.
        "stop": d.is_pit_in_lap.astype("int64"),
        # Four decimals is more than the model can justify, and fewer distinct values compress better.
        "stop_chance": d.pit_probability.round(4), "stopped_soon": d.stopped.where(known).astype(float)})
    # Sorted by the columns that queries filter on, so the engine can store long runs of equal values.
    return out.sort_values(["race_key", "lap", "position"], ignore_index=True)


def break_even(g):
    d = g["fact_break_even"]
    out = d.rename(columns={"session_key": "race_key"})[["race_key", "from_stops", "to_stops", "pit_loss_low_s", "pit_loss_s", "pit_loss_high_s", "age_laps_saved",
                                                         "measured_wear_s", "laps_measured", "typical_stops"]]
    before = last_visit(g)
    out = out.assign(wear_last_visit_s=out.race_key.map(before.measured_wear_s), stops_last_visit=out.race_key.map(before.typical_stops))
    return out.sort_values(["race_key", "from_stops"], ignore_index=True)


def wear(g, longest):
    """Expected wear for each race at the nearest modelled track temperature, up to the longest plausible stint."""
    r, curve = race(g), g["fact_wear_curve"]
    r = r[r.track_temp_c.notna()]
    temps = np.array(sorted(curve.track_temperature.unique()))
    r = r.assign(track_temperature=temps[np.abs(r.track_temp_c.to_numpy()[:, None] - temps[None, :]).argmin(1)])
    d = r.merge(curve, left_on=["circuit", "track_temperature"], right_on=["circuit_short_name", "track_temperature"])
    d = d[d.tyre_age <= d.compound.map(longest).fillna(0)]
    return pd.DataFrame({"race_key": d.race_key, "tyre_key": d.compound.map(TYRES), "tyre_age": d.tyre_age,
                         "expected_wear_s": d.predicted_wear_s.round(4)}).sort_values(["race_key", "tyre_key", "tyre_age"], ignore_index=True)


def wear_error(g):
    """Error per race, with the laps behind it, so any roll-up can be weighted correctly."""
    r = g["dim_session"][["session_key", "year", "circuit_short_name"]].merge(g["fact_model_drift"], on=["year", "circuit_short_name"])
    r = r.drop_duplicates(["year", "circuit_short_name"], keep=False)  # two races at one circuit in a season can't be told apart
    return pd.DataFrame({"race_key": r.session_key, "error_s": r.mae_s, "laps_scored": r["rows"]})


def model_check(g):
    """Both models against their best simple rule, latest training run only, in one shape."""
    last = lambda t: t[t.run_id == t.sort_values("trained_at").run_id.iloc[-1]]
    out = []
    for name, key, measure, table, rule, used in (
            ("Tyre wear", 1, "Average error, seconds", "ops_model_metrics", "baseline_mae_s", "fact_tyre_pace"),
            ("Stop within three laps", 2, "Log loss", "ops_pit_model_metrics", "baseline_log_loss", "fact_pit_probability")):
        t = last(g[table])
        out.append(pd.DataFrame({"check_key": key * 10 + t.split.map({"train": 0, "valid": 1, "test": 2}), "model": name, "seasons": t.seasons, "use": t.split.map(
            {"train": "Training", "valid": "Target season", "test": "Later season"}), "error_measure": measure, "predictions": t["rows"], "best_simple_rule": t.best_simple_rule,
            "simple_rule_error": t[rule], "model_error": t[rule.replace("baseline", "model")], "improvement": t.improvement, "passed": t.passed.astype(bool),
            "rule_in_use": g[used].model_used.iloc[0]}))
    return pd.concat(out, ignore_index=True)


def data_check(g):
    steps = g["ops_step_log"].sort_values("started_at")
    checks = g["ops_quality_results"]
    # The publish step's own checks run after this table is built, so they can't be in it. A run that only published
    # has no others, and choosing it would leave the app's Trust page empty.
    run = [r for r in steps.run_id if r in set(checks[checks.layer != "publish"].run_id)][-1]
    d = checks[(checks.run_id == run) & (checks.layer != "publish")].drop_duplicates(["layer", "check"], keep="last").reset_index(drop=True)
    return pd.DataFrame({"check_key": d.index + 1, "layer": d.layer, "check": d.check.str.replace("_", " ").str.capitalize(), "dimension": d.dimension, "severity": d.severity,
                         "failed": (~d.passed.astype(bool)).astype("int64"), "observed": d.observed, "expected": d.expected.astype(str)})


def refresh(g, now):
    steps = g["ops_step_log"]
    loads = steps[(steps.step == "01_bronze") & (steps.status == "succeeded")]
    return pd.DataFrame({"refresh_key": [1], "source_checked_at": [loads.finished_at.max()], "published_at": [now], "last_race_date": [race(g).race_date.max()],
                         "races": [g["fact_lap"].session_key.nunique()]})


def build(g, longest, now):
    """Every table of the business layer. longest: longest plausible stint by tyre, from strategy.max_stint."""
    return {"mart_race": race(g), "mart_entry": entry(g), "mart_race_result": race_result(g), "mart_tyre": tyre(g), "mart_chance_band": band(), "mart_lap": lap(g), "mart_break_even": break_even(g),
            "mart_wear": wear(g, longest), "mart_wear_error": wear_error(g), "mart_model_check": model_check(g), "mart_data_check": data_check(g), "mart_refresh": refresh(g, now)}
