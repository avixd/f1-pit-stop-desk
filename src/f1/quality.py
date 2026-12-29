"""Data quality rules. An 'error' failure stops the pipeline; a 'warn' is logged.

Each rule has a dimension (completeness, uniqueness, validity, consistency, accuracy or
timeliness). Limits come from config/settings.json, keys and columns from dictionary.json.
"""
from datetime import datetime, timezone
import pandas as pd
from .ingest import read

COLS = ["layer", "check", "dimension", "severity", "passed", "observed", "expected"]
KEYS = {"session": ["session_key"], "driver": ["session_key", "driver_number"], "stint": ["session_key", "driver_number", "stint_number"],
        "lap": ["session_key", "driver_number", "lap_number"]}
# Fields the code depends on. A renamed source field stops the run here, not later as odd nulls.
SOURCE_FIELDS = {
    "sessions": ["session_key", "year", "date_start", "date_end", "circuit_short_name"],
    "drivers": ["session_key", "driver_number", "team_name"],
    "laps": ["session_key", "driver_number", "lap_number", "date_start", "lap_duration", "is_pit_out_lap"],
    "stints": ["session_key", "driver_number", "stint_number", "lap_start", "lap_end", "compound", "tyre_age_at_start"],
    "weather": ["session_key", "date", "track_temperature", "rainfall"],
    "race_control": ["session_key", "date", "flag", "message"],
}


def _frame(layer, rows):
    return pd.DataFrame([(layer, n, d, sev, bool(ok), float(obs), str(exp)) for n, d, sev, ok, obs, exp in rows], columns=COLS)


def bronze(root):
    """Source contract: every expected field is present."""
    out = []
    for name, need in SOURCE_FIELDS.items():
        seen = set().union(*(r.keys() for r in read(root, name)))
        missing = [f for f in need if f not in seen]
        out.append((f"{name}_fields", "validity", "error", not missing, len(missing), "missing: " + ", ".join(missing) if missing else "all present"))
    return _frame("bronze", out)


def silver(s, q, previous_laps=0, now=None):
    laps, st, ses, drv, res = s["lap"], s["stint"], s["session"], s["driver"], s["result"]
    pair, rows = ["session_key", "driver_number"], []
    share = lambda x: round(float(x.mean()), 4) if len(x) else 0.0
    for t, key in KEYS.items():
        rows.append((f"{t}_key_unique", "uniqueness", "error", not s[t].duplicated(key).any(), s[t].duplicated(key).sum(), 0))
        rows.append((f"{t}_key_not_null", "completeness", "error", not s[t][key].isna().any().any(), s[t][key].isna().sum().sum(), 0))
    no_laps = set(ses.session_key) - set(laps.session_key)
    timed = laps.lap_duration.dropna()
    driver, stint, known, temp = share(laps.team_name.notna()), share(laps.stint_number.notna()), share(laps.compound != "UNKNOWN"), laps.track_temperature
    weather, field = share(temp[laps.lap_duration.notna()].notna()), laps.groupby("session_key").driver_number.nunique()
    order = st.sort_values(pair + ["lap_start"])
    bad = len(s["stint_rejected"])
    bad_share = round(bad / max(bad + len(st), 1), 4)
    overlap = int((order.lap_start <= order.groupby(pair).lap_end.shift()).sum())
    drop = 1 - len(laps) / previous_laps if previous_laps else 0.0
    rows += [
        ("sessions_present", "completeness", "error", len(ses) > 0, len(ses), "> 0"),
        ("every_session_has_laps", "completeness", "error", not no_laps, len(no_laps), 0),
        ("laps_not_lost_since_last_run", "completeness", "error", drop <= q["max_row_drop"], round(drop, 4), f"<= {q['max_row_drop']}"),
        ("weather_matched", "completeness", "error", weather >= q["min_weather_match"], weather, f">= {q['min_weather_match']}"),
        ("driver_known", "consistency", "error", driver >= q["min_driver_match"], driver, f">= {q['min_driver_match']}"),
        ("stint_matched", "consistency", "error", stint >= q["min_stint_match"], stint, f">= {q['min_stint_match']}"),
        ("stint_session_known", "consistency", "error", st.session_key.isin(ses.session_key).all(), (~st.session_key.isin(ses.session_key)).sum(), 0),
        ("stint_order_valid", "validity", "error", (st.lap_end >= st.lap_start).all(), (st.lap_end < st.lap_start).sum(), 0),
        ("stints_rejected_share", "validity", "error", bad_share <= q["max_stint_reject"], bad_share, f"<= {q['max_stint_reject']}"),
        ("no_stints_rejected", "validity", "warn", bad == 0, bad, 0),
        ("lap_time_plausible_low", "validity", "error", (timed > q["min_lap_s"]).all(), (timed <= q["min_lap_s"]).sum(), f"> {q['min_lap_s']} s"),
        ("lap_time_plausible_high", "validity", "warn", (timed < q["max_lap_s"]).all(), (timed >= q["max_lap_s"]).sum(), f"< {q['max_lap_s']} s"),
        ("track_temp_plausible", "validity", "warn", temp.dropna().between(*q["track_temp_c"]).all(), (~temp.dropna().between(*q["track_temp_c"])).sum(), q["track_temp_c"]),
        ("stints_do_not_overlap", "consistency", "warn", overlap == 0, overlap, 0),
        ("field_size_plausible", "validity", "warn", field.between(*q["field_size"]).all(), (~field.between(*q["field_size"])).sum(), q["field_size"]),
        ("compound_known", "completeness", "warn", known >= q["min_known_compound"], known, f">= {q['min_known_compound']}"),
    ]
    # Reconcile against a second source table: lap counts in the official result.
    if len(res) and "number_of_laps" in res:
        m = laps.groupby(pair).lap_number.max().rename("n").reset_index().merge(res, on=pair)
        off = share((pd.to_numeric(m.number_of_laps) - m.n).abs() > 1)
        rows.append(("laps_agree_with_result", "accuracy", "warn", off <= q["max_lap_count_mismatch"], off, f"<= {q['max_lap_count_mismatch']}"))
    # Expected to warn between seasons, so it never stops a run.
    if len(ses):
        age = ((now or datetime.now(timezone.utc)) - ses.date_start.max().to_pydatetime()).days
        rows.append(("latest_race_is_recent", "timeliness", "warn", age <= q["max_age_days"], age, f"<= {q['max_age_days']} days"))
    return _frame("silver", rows)


def tables(layer, frames, dictionary):
    """Check each table against its data dictionary entry: columns, key and parent rows."""
    out = []
    for name, df in frames.items():
        spec = dictionary[name]
        missing, extra = set(spec["columns"]) - set(df.columns), set(df.columns) - set(spec["columns"])
        out.append((f"{name}_columns_match", "validity", "error", not (missing or extra), len(missing | extra), ", ".join(sorted(missing | extra)) or "match"))
        if missing:
            continue
        dup = df.duplicated(spec["key"]).sum()
        out.append((f"{name}_key_unique", "uniqueness", "error", dup == 0, dup, 0))
        if "dim_session" in frames and "session_key" in df:
            orphan = (~df.session_key.isin(frames["dim_session"].session_key)).sum()
            out.append((f"{name}_session_exists", "consistency", "error", orphan == 0, orphan, 0))
    return _frame(layer, out)


def gold(frames, q, dictionary):
    laps = frames["fact_lap"]
    share, wild = round(float(laps.is_model_row.mean()), 4), (laps.wear_loss_s.abs() > q["max_abs_wear_s"]).sum()
    lo, hi = q["model_row_share"]
    return pd.concat([tables("gold", frames, dictionary), _frame("gold", [
        ("model_row_share", "completeness", "warn", lo <= share <= hi, share, f"{lo} to {hi}"),
        ("wear_loss_plausible", "validity", "warn", wild == 0, wild, f"within {q['max_abs_wear_s']} s"),
    ])], ignore_index=True)


def scored(frames, q, dictionary):
    plans = frames["fact_strategy"]
    gain, calm = plans.estimated_gain_s, plans[~plans.race_had_neutral_laps]
    bias = round(float((calm.recommended_stops - calm.actual_stops).mean()), 3) if len(calm) else 0.0
    pace = frames["fact_tyre_pace"].set_index("compound").fresh_pace_s
    order = pace["SOFT"] < pace["MEDIUM"] < pace["HARD"]
    ordered = (plans.gain_low_s <= gain + 1e-9) & (gain <= plans.gain_high_s + 1e-9)
    return pd.concat([tables("score", frames, dictionary), _frame("score", [
        ("gain_not_null", "completeness", "error", gain.notna().all(), gain.isna().sum(), 0),
        ("gain_range_ordered", "consistency", "error", ordered.all(), (~ordered).sum(), "low <= base <= high"),
        # Softer tyres are made to be faster when new. If not, tyre advice shouldn't be trusted.
        ("softer_tyres_are_faster", "accuracy", "warn", order, pace["HARD"] - pace["SOFT"], "soft < medium < hard"),
        # Races without a safety car only, because a safety car makes extra stops cheap.
        ("stop_count_bias", "accuracy", "warn", abs(bias) <= q["max_stop_bias"], bias, f"within {q['max_stop_bias']} stops of actual"),
        ("gain_plausible", "validity", "warn", gain.abs().le(q["max_gain_s"]).all(), gain.abs().gt(q["max_gain_s"]).sum(), f"within {q['max_gain_s']} s"),
    ])], ignore_index=True)


def pit_scored(out, year, q, dictionary):
    p = out.pit_probability
    gap = (p.groupby(year).mean() - out.stopped.groupby(year).mean()).abs().max() if len(out) else 1.0
    return pd.concat([tables("score", {"fact_pit_probability": out}, dictionary), _frame("score", [
        ("pit_probability_valid", "validity", "error", p.between(0, 1).all(), (~p.between(0, 1)).sum(), "0 to 1"),
        # Overall honesty: the average chance should be close to how often drivers really stopped.
        ("pit_probability_unbiased", "accuracy", "warn", gap <= q["max_pit_bias"], round(float(gap), 4), f"within {q['max_pit_bias']} each season"),
    ])], ignore_index=True)


def published(marts, dictionary):
    """Checks that protect the star schema: a key that fails to join would silently drop rows from the app."""
    out, lap, ids = [], marts["mart_lap"], {"race_key": "mart_race", "entry_key": "mart_entry", "tyre_key": "mart_tyre", "band_key": "mart_chance_band"}
    for name, df in marts.items():
        for key, dim in ids.items():
            if key in df and name != dim:
                lost = (~df[key].dropna().isin(marts[dim][key])).sum()
                out.append((f"{name}_{key}_joins", "consistency", "error", lost == 0, lost, 0))
    half = (lap.stop_chance.isna() != lap.stopped_soon.isna()).sum()
    dup = marts["mart_race"].race.duplicated().sum()
    return pd.concat([tables("publish", marts, dictionary), _frame("publish", out + [
        ("race_names_unique", "uniqueness", "error", dup == 0, dup, 0),
        ("chance_has_outcome", "completeness", "error", half == 0, half, 0),
    ])], ignore_index=True)


def enforce(df):
    """Raise if any error-level rule failed. Call it after the results are saved."""
    bad = df[(df.severity == "error") & ~df.passed]
    if len(bad):
        raise ValueError("Quality checks failed: " + "; ".join(f"{r.check} (found {r.observed:g}, expected {r.expected})" for r in bad.itertuples()))
