"""Silver and gold tables from bronze JSON.

Tables are rebuilt in full each run. There are only about 100,000 race laps, so a
rebuild is simpler and safer than merging changes, and always matches bronze.
"""
import numpy as np
import pandas as pd
from .ingest import read

DRY = ["SOFT", "MEDIUM", "HARD"]


def _frame(root, name, cols):
    df = pd.DataFrame(read(root, name))
    for c in cols:
        if c not in df:
            df[c] = None
    return df[cols].copy()


def _utc(s):
    return pd.to_datetime(s, utc=True, format="ISO8601").astype("datetime64[ns, UTC]")


# Exact wording only. "MEDICAL CAR DEPLOYED" is also in the real data, and free text must not be able to
# mark laps as safety car laps just by containing a word. The live check lists any new wording.
CAR_OUT = {"SAFETY CAR DEPLOYED", "VIRTUAL SAFETY CAR DEPLOYED", "VSC DEPLOYED"}
CAR_IN = {"SAFETY CAR IN THIS LAP", "VIRTUAL SAFETY CAR ENDING", "VSC ENDING"}


def neutral_windows(rc):
    """Safety car, virtual safety car and red flag periods, per session."""
    out = []
    for key, g in rc.sort_values("date").groupby("session_key"):
        start = None
        for r in g.itertuples():
            m, flag = str(r.message or "").upper().strip(), str(r.flag or "").upper()
            if start is None and (m in CAR_OUT or flag == "RED"):
                start = r.date
            elif start is not None and (m in CAR_IN or "GREEN" in flag
                                        or (flag == "CLEAR" and str(r.scope or "").upper() == "TRACK")):
                out.append((key, start, r.date + pd.Timedelta(minutes=2)))
                start = None
        if start is not None:
            out.append((key, start, g.date.max() + pd.Timedelta(hours=3)))
    return pd.DataFrame(out, columns=["session_key", "start", "end"])


def silver(root):
    """Typed, de-duplicated tables, with tyre, weather and safety car context on every lap."""
    ses = _frame(root, "sessions", ["session_key", "meeting_key", "year", "date_start", "circuit_short_name", "country_name", "session_name"])
    ses = ses.drop_duplicates("session_key")
    ses["date_start"] = _utc(ses.date_start)
    drv = _frame(root, "drivers", ["session_key", "driver_number", "full_name", "name_acronym", "team_name"])
    drv = drv.drop_duplicates(["session_key", "driver_number"])
    stints = _frame(root, "stints", ["session_key", "driver_number", "stint_number", "lap_start", "lap_end", "compound", "tyre_age_at_start"])
    stints = stints.dropna(subset=["lap_start", "lap_end"]).drop_duplicates(["session_key", "driver_number", "stint_number"], keep="last")
    # OpenF1 records a tyre set that never completed a lap (a lap 1 retirement, or a change after
    # the last lap) as ending one lap before it starts. It holds no laps, so leave it out.
    stints = stints[stints.lap_end != stints.lap_start - 1]
    stints["compound"] = stints.compound.fillna("UNKNOWN").str.upper()
    stints["tyre_age_at_start"] = pd.to_numeric(stints.tyre_age_at_start).fillna(0)
    # Any other stint that ends before it starts is a source error. Set it aside in its own table
    # instead of guessing a repair. Its laps then have no tyre, so they are not used for training,
    # and that driver's race has a gap, so it is not scored. Quality rules limit how many are allowed.
    impossible = stints.lap_end < stints.lap_start
    rejected, stints = stints[impossible], stints[~impossible]
    laps = _frame(root, "laps", ["session_key", "driver_number", "lap_number", "date_start", "lap_duration", "is_pit_out_lap"])
    laps = laps.drop_duplicates(["session_key", "driver_number", "lap_number"], keep="last")
    laps["date_start"], laps["lap_duration"] = _utc(laps.date_start), pd.to_numeric(laps.lap_duration)
    laps["is_pit_out_lap"] = laps.is_pit_out_lap.fillna(False).astype(bool)
    wx = _frame(root, "weather", ["session_key", "date", "track_temperature", "air_temperature", "rainfall"])
    wx["date"] = _utc(wx.date)
    rc = _frame(root, "race_control", ["session_key", "date", "flag", "scope", "message"])
    rc["date"] = _utc(rc.date)
    res = _frame(root, "session_result", ["session_key", "driver_number", "position", "number_of_laps", "dnf", "dns", "dsq"])
    res = res.drop_duplicates(["session_key", "driver_number"])

    keys = ["session_key", "driver_number"]
    # Match each lap to the stint that covers it.
    m = laps.merge(stints, on=keys, how="left")
    m = m[(m.lap_number >= m.lap_start) & (m.lap_number <= m.lap_end)].drop_duplicates(keys + ["lap_number"], keep="last")
    laps = laps.merge(m[keys + ["lap_number", "stint_number", "compound", "lap_start", "lap_end", "tyre_age_at_start"]], on=keys + ["lap_number"], how="left")
    laps["compound"] = laps.compound.fillna("UNKNOWN")
    laps["tyre_age"] = laps.tyre_age_at_start + laps.lap_number - laps.lap_start
    laps["stint_lap"] = laps.lap_number - laps.lap_start + 1
    laps = laps.merge(ses[["session_key", "year", "circuit_short_name"]], on="session_key").merge(drv[keys + ["team_name"]], on=keys, how="left")
    laps["total_laps"] = laps.groupby("session_key").lap_number.transform("max")
    last = laps.groupby(keys).lap_number.transform("max")
    laps["is_pit_in_lap"] = (laps.lap_number == laps.lap_end) & (laps.lap_number < last)

    dated = laps[laps.date_start.notna()].sort_values("date_start")
    w = pd.merge_asof(dated[keys + ["lap_number", "date_start"]], wx.sort_values("date"), left_on="date_start", right_on="date", by="session_key", direction="nearest")
    laps = laps.merge(w[keys + ["lap_number", "track_temperature", "air_temperature", "rainfall"]], on=keys + ["lap_number"], how="left")
    laps["is_neutral"] = False
    end = laps.date_start + pd.to_timedelta(laps.lap_duration.fillna(120), unit="s")
    # Compare times, not lap numbers: race control quotes the leader's lap, not each driver's.
    for r in neutral_windows(rc).itertuples():
        laps.loc[(laps.session_key == r.session_key) & (laps.date_start <= r.end) & (end >= r.start), "is_neutral"] = True
    laps = add_gap_ahead(laps)
    return {"session": ses, "driver": drv, "stint": stints, "lap": laps, "result": res, "stint_rejected": rejected}


TRAFFIC = [(0, 1), (1, 2)]  # seconds behind the car ahead at the start of the lap


def add_gap_ahead(laps):
    """Add gap_ahead_s: seconds behind the previous car, of any lap count, at the start of the lap.

    Uses lap start times that are already loaded, so no extra source is needed.
    """
    d = laps.sort_values(["session_key", "date_start"])
    gap = d.groupby("session_key").date_start.diff().dt.total_seconds()
    return laps.assign(gap_ahead_s=gap.reindex(laps.index))


def _traffic(r):
    gap = r.gap_ahead_s.to_numpy(float) if "gap_ahead_s" in r else np.full(len(r), np.nan)
    return np.column_stack([((gap >= lo) & (gap < hi)) * 1.0 for lo, hi in TRAFFIC])


def _tyre_terms(r):
    """Tyre type, age (straight and curved) per tyre, and traffic."""
    age = r.tyre_age.to_numpy(float)
    return np.column_stack([(r.compound == c) * 1.0 for c in ("SOFT", "HARD")]
                           + [(r.compound == c) * v for c in DRY for v in (age, age ** 2 / 10)] + [_traffic(r)])


def pace_effects(laps):
    """Separate tyre pace, tyre wear, traffic, and the gain from fuel burn and track grip.

    Compares drivers on the same lap of the same race. Fuel load and track condition are
    then shared, so differences come from the tyre, its age, traffic and the driver. The
    driver's own average pace is removed too. No fuel assumption is needed.

    Needs is_clean laps. Returns (tyre table, (gain in seconds over a race, its error), races
    used, coefficients). Standard errors come from leaving out one race at a time.
    """
    d = laps[laps.is_clean]
    names = ["SOFT", "HARD"] + [f"{c}_{t}" for c in DRY for t in ("age", "age2")] + [f"traffic_{i}" for i in range(len(TRAFFIC))]
    parts = []
    for _, r in d.groupby("session_key"):
        if len(r) < 200 or r.compound.nunique() < 2:
            continue
        x, y = _tyre_terms(r), r.lap_duration.to_numpy(float)
        # Remove each driver's average and each lap's average from everything.
        fixed = np.column_stack([pd.get_dummies(r.driver_number), pd.get_dummies(r.lap_number)]).astype(float)
        clean = lambda v: v - fixed @ np.linalg.lstsq(fixed, v, rcond=None)[0]
        xx, yy = clean(x), clean(y)
        done = ((r.lap_number - 1) / r.total_laps).to_numpy(float)
        by_driver = lambda v: v - pd.DataFrame(v).groupby(r.driver_number.to_numpy()).transform("mean").to_numpy()
        z = by_driver(done[:, None])[:, 0]
        parts.append((xx.T @ xx, xx.T @ yy, z @ z, z @ by_driver(y[:, None])[:, 0], z @ by_driver(x)))
    if len(parts) < 3:
        return None, None, len(parts), None

    def fit(use):
        a, b, zz, zy, zx = (sum(p[i] for p in use) for i in range(5))
        beta = np.linalg.lstsq(a, b, rcond=None)[0]
        return beta, -(zy - zx @ beta) / zz  # what is left and falls through the race is fuel and track gain

    def solve(use):
        beta, gain = fit(use)
        k = dict(zip(names, beta))
        at = lambda c, g: k.get(c, 0.0) + k[f"{c}_age"] * g + k[f"{c}_age2"] * g ** 2 / 10
        fresh = [at(c, 2) - at("MEDIUM", 2) for c in DRY]
        wear = [(at(c, 17) - at(c, 2)) / 15 for c in DRY]
        return np.array(fresh + wear + [gain])

    full = solve(parts)
    left_out = np.array([solve(parts[:i] + parts[i + 1:]) for i in range(len(parts))])
    se = np.sqrt((len(parts) - 1) / len(parts) * ((left_out - left_out.mean(0)) ** 2).sum(0))
    table = pd.DataFrame({"compound": DRY, "fresh_pace_s": full[:3], "fresh_pace_se": se[:3], "wear_s_per_lap": full[3:6], "wear_se": se[3:6], "races": len(parts)})
    return table, (float(full[6]), float(se[6])), len(parts), fit(parts)[0]


def lap_effects(r, beta, gain):
    """Seconds by which each lap of one race was slow for everybody, as {lap: seconds}.

    Catches changes in track temperature, wind and grip that a straight line misses. The
    race also gets its own wear slope here; without it, wear at a harsh circuit would be
    mistaken for a slow track. Ridge penalties pull thin evidence towards zero.
    """
    left = r.lap_duration.to_numpy(float) + gain * ((r.lap_number - 1) / r.total_laps).to_numpy(float) - _tyre_terms(r) @ beta
    drivers, laps = pd.get_dummies(r.driver_number).astype(float), pd.get_dummies(r.lap_number).astype(float)
    age = r.tyre_age.to_numpy(float)
    x = np.column_stack([drivers, laps, age - age.mean()])
    penalty = np.r_[np.full(drivers.shape[1], 1e-6), np.full(laps.shape[1], 3.0), 100.0]
    b = np.linalg.solve(x.T @ x + np.diag(penalty), x.T @ (left - left.mean()))
    return dict(zip(laps.columns, b[drivers.shape[1]:-1]))


def add_target(laps, wear):
    """Add wear_loss_s: seconds lost against the same stint's early laps, with race-long gains added back."""
    # Drop results of an earlier call, so the same laps can be tested with other settings.
    old = ["gain_total_s", "fuel_adj_s", "is_clean", "ref_s", "ref_age", "laps_since_ref", "is_model_row", "wear_loss_s"]
    d, ref_laps = laps.drop(columns=old, errors="ignore"), wear["reference_laps"]
    keys = ["session_key", "driver_number"]
    clean = (d.compound.isin(DRY) & d.lap_duration.notna() & d.track_temperature.notna() & (d.lap_number > 1)
             & ~d.is_pit_out_lap & ~d.is_pit_in_lap & ~d.is_neutral & ~(pd.to_numeric(d.rainfall).fillna(0) > 0))
    med = d[clean].groupby(keys).lap_duration.median().rename("med")
    d = d.merge(med, left_on=keys, right_index=True, how="left")
    d["is_clean"] = clean.values & (d.lap_duration < wear["slow_lap_factor"] * d.med)
    # Cars get faster through a race as fuel burns and grip builds, which hides wear.
    # Measure that gain for each season; fall back to the fuel assumption if there are too few races.
    # Then remove what hit every car on a lap, and the measured cost of close traffic.
    d["gain_total_s"], d["shared_s"] = 0.0, 0.0
    for year in d.year.unique():
        season = d[d.year == year]
        gain = beta = None
        if wear["gain_method"] == "measured":
            _, found, races, coef = pace_effects(season)
            if found and races >= wear["gain_min_races"]:
                gain, beta = found[0], coef
        if gain is None:
            kg = wear["fuel_kg"]
            gain = kg.get(int(year), kg[max(kg)]) * wear["sec_per_kg"]
        elif wear.get("same_lap", True):
            clean_laps = season[season.is_clean]
            shared = pd.Series(_traffic(clean_laps) @ beta[-len(TRAFFIC):], index=clean_laps.index)
            for _, r in clean_laps.groupby("session_key"):
                shared[r.index] += r.lap_number.map(lap_effects(r, beta, gain)).to_numpy(float)
            d.loc[shared.index, "shared_s"] = shared
        d.loc[d.year == year, "gain_total_s"] = gain + wear.get("gain_shift_s", 0.0)
    d["fuel_adj_s"] = d.lap_duration + d.gain_total_s * (d.lap_number - 1) / d.total_laps - d.shared_s
    ref = d[d.is_clean & d.stint_lap.between(*ref_laps)].groupby(keys + ["stint_number"]).agg(ref_s=("fuel_adj_s", "median"), ref_age=("tyre_age", "mean"), ref_n=("fuel_adj_s", "size"))
    d = d.merge(ref[ref.ref_n >= 2], left_on=keys + ["stint_number"], right_index=True, how="left")
    d["laps_since_ref"] = d.tyre_age - d.ref_age
    # Reference laps are near zero by construction, so scoring on them would flatter a model.
    d["is_model_row"] = d.is_clean & d.ref_s.notna() & (d.stint_lap > ref_laps[1])
    d["wear_loss_s"] = np.where(d.is_model_row, d.fuel_adj_s - d.ref_s, np.nan)
    return d.drop(columns=["med", "ref_n", "shared_s"])


def gold(s, wear):
    """Star schema: two dimensions and three facts, all keyed on session and driver."""
    laps = add_target(s["lap"], wear)
    st = s["stint"].copy()
    st["stint_length"] = st.lap_end - st.lap_start + 1
    return {"dim_session": s["session"], "dim_driver": s["driver"], "fact_stint": st, "fact_lap": laps, "fact_result": s["result"]}
