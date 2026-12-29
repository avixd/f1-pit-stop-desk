"""Check the semantic model's numbers against the lakehouse, then time slow and fast ways to ask for them.

    exec(open("/lakehouse/default/Files/lib/tools/dax_check.py").read())

VALIDATION recalculates each figure with pandas from the gold (fact_) tables. It deliberately skips the
mart_ tables: comparing the model with the tables it was loaded from would hide a mistake in both.
It runs the app's own query files, so what is tested is what users see. It writes nothing.
"""
import json, re, statistics, time
from pathlib import Path
import numpy as np
import pandas as pd
import sempy.fabric as fabric

MODEL, TARGET = "F1 Strategy", "F1-App"
QUERIES = Path("/lakehouse/default/Files/lib/queries")
pbi, rest = fabric.PowerBIRestClient(), fabric.FabricRestClient()
ws = next(w["id"] for w in rest.get("v1/workspaces").json()["value"] if w["displayName"] == TARGET)
model_id = next(i["id"] for i in rest.get(f"v1/workspaces/{ws}/semanticModels").json()["value"] if i["displayName"] == MODEL)
read = lambda t: spark.table(t).toPandas()  # noqa: F821 (spark comes from the notebook)


def dax(query):
    """Run one query. Names come back as Table[Column] or [Measure]; keep only the last part."""
    r = pbi.post(f"v1.0/myorg/groups/{ws}/datasets/{model_id}/executeQueries", json={"queries": [{"query": query}], "serializerSettings": {"includeNulls": True}})
    if r.status_code != 200:
        raise RuntimeError(f"{r.status_code} {r.text[:800]}\n{query}")
    result = r.json()["results"][0]
    if "error" in result:  # a broken measure comes back as a success with no rows
        raise RuntimeError(f"{result['error']}\n{query}")
    rows = pd.DataFrame(result["tables"][0]["rows"])
    return rows.rename(columns=lambda c: re.search(r"\[(.+)\]$", c).group(1))


def app(name, **values):
    text = (QUERIES / f"{name}.dax").read_text()
    for k, v in {"WHAT_IF": "", **values}.items():
        text = text.replace("{{" + k + "}}", str(v))
    return dax(text)


results = []


def same(name, got, want, tol=1e-6):
    """Record one comparison. Blank must equal blank: a zero in place of a blank is a failure."""
    a, b = pd.Series(np.ravel(got)), pd.Series(np.ravel(want))
    if len(a) != len(b):
        ok = False
    elif pd.api.types.is_numeric_dtype(b) and not pd.api.types.is_bool_dtype(b):
        ok = bool(np.allclose(pd.to_numeric(a).astype(float), b.astype(float), atol=tol, rtol=0, equal_nan=True))
    else:
        ok = bool(((a == b) | (a.isna() & b.isna())).all())  # pandas says blank does not equal blank
    results.append((name, len(b), "pass" if ok else "FAIL", *(("", "") if ok else (a.head(3).tolist(), b.head(3).tolist()))))


laps, stops, even, session = read("fact_lap"), read("fact_pit_probability"), read("fact_break_even"), read("dim_session")
drift, pits, wears = read("fact_model_drift"), read("ops_pit_model_metrics"), read("ops_model_metrics")
session = session[session.session_key.isin(laps.session_key)]
year = session.set_index("session_key").year
stops["season"], even["season"] = stops.session_key.map(year), even.session_key.map(year)

# 1. Totals and one row per race
races = app("races").sort_values("Race key")
want = laps.groupby("session_key").agg(n=("lap_number", "size"), length=("total_laps", "first"))
same("races loaded", races["Race key"], want.index)
same("driver laps by race", races["Driver laps"], want.n)
same("race length", races["Race laps"], want.length)
same("stop chances by race (blank for training seasons)", races["Calls made"], stops.groupby("session_key").size().reindex(want.index))
same("tyre changes, all races", dax('EVALUATE ROW ( "x", [Tyre changes] )').x, [laps.is_pit_in_lap.sum()])

# 2. Race desk: every row of three races, including a wet one
wet = even[even.wet_tyres_used & (even.season >= 2025)].session_key.min()
sample = [int(session[(session.year == 2025) & (session.circuit_short_name == "Monza")].session_key.iloc[0]), int(wet), int(session[session.year == 2026].session_key.max())]
for sk in sample:
    got = app("race_desk", RACE=sk)
    exp = laps[laps.session_key == sk].merge(stops, on=["session_key", "driver_number", "lap_number"], how="left").merge(
        read("dim_driver")[["session_key", "driver_number", "name_acronym"]], on=["session_key", "driver_number"]).sort_values(["lap_number", "name_acronym"])
    got = got.sort_values(["Lap", "Code"])
    same(f"race desk {sk}: tyre age", got["Tyre age"], exp.tyre_age)
    same(f"race desk {sk}: stop chance", got["Stop chance"], exp.pit_probability, 5.1e-5)  # stored to four decimals
    same(f"race desk {sk}: stopped soon", got["Stopped soon"], exp.stopped.map({True: 1.0, False: 0.0}))
    same(f"race desk {sk}: tyre changes", got["Tyre change"], exp.is_pit_in_lap.astype(int))

    # Driver cards: one row per driver who completed a lap, with the official result.
    got = app("driver_cards", RACE=sk).sort_values("Code")
    exp = laps[laps.session_key == sk].groupby("driver_number").agg(n=("lap_number", "size"), stops=("is_pit_in_lap", "sum")).reset_index().merge(
        read("dim_driver").query("session_key == @sk")[["driver_number", "name_acronym"]], on="driver_number").merge(
        read("fact_result").query("session_key == @sk")[["driver_number", "position"]], on="driver_number", how="left").sort_values("name_acronym")
    same(f"driver cards {sk}: laps", got["Driver laps"], exp.n)
    same(f"driver cards {sk}: stops", got["Stops"], exp.stops)
    same(f"driver cards {sk}: finishing position", got["Finish position"], pd.to_numeric(exp.position))

# 3. Chance bands
edges = [0, .05, .1, .2, .3, .5, 1.000001]
stops["band"] = pd.cut(stops.pit_probability, edges, right=False, labels=False) + 1
got, exp = app("calibration"), stops.groupby(["season", "band"]).agg(n=("stopped", "size"), p=("pit_probability", "mean"), y=("stopped", "mean"))
same("calls by season and band", got["Calls made"], exp.n)
same("average chance by season and band", got["Average stop chance"], exp.p, 5.1e-5)
same("actual stop rate by season and band", got["Actual stop rate"], exp.y)
band4 = stops[stops.band == 4]
one = band4.iloc[0]
same("track record ignores the race on screen", dax(f"EVALUATE CALCULATETABLE ( ROW ( \"x\", [Track record of this band] ), Lap[Band key] = 4, Race[Race key] = {one.session_key} )").x, [band4.stopped.mean()])

# 4. One more stop
second = even[even.from_stops == 1].set_index("session_key").sort_index()


def verdict(d, wear, pit):
    low, high = (pit - (d.pit_loss_s - d.pit_loss_low_s)) / d.age_laps_saved, (pit + (d.pit_loss_high_s - d.pit_loss_s)) / d.age_laps_saved
    return np.select([wear.isna(), wear > high, wear < low], ["No dry wear measured", "Pays off", "Does not pay off"], "Too close to call"), low, high


for season in sorted(second.season.unique()):
    got, exp = app("extra_stop_season", SEASON=season).sort_values("Race key"), second[second.season == season]
    words, low, high = verdict(exp, exp.measured_wear_s, exp.pit_loss_s)
    same(f"{season}: break-even wear", got["Break-even wear"], exp.break_even_s)
    same(f"{season}: break-even range", got[["Break-even low", "Break-even high"]].to_numpy(), exp[["break_even_low_s", "break_even_high_s"]].to_numpy())
    same(f"{season}: call", got["Call"], words)
for sk in sample:
    for pit, wear in ((None, None), (12.3, None), (None, .085), (30.0, .12)):
        extra = (f",\n    TREATAS ( {{ {round(pit * 10)} }}, 'What-if pit loss'[Tenths] )" if pit else "") + (f",\n    TREATAS ( {{ {round(wear * 1000)} }}, 'What-if wear'[Thousandths] )" if wear else "")
        got, d = app("extra_stop", RACE=sk, FROM_STOPS=1, WHAT_IF=extra), second.loc[[sk]]
        w, p = pd.Series([wear if wear else d.measured_wear_s.iloc[0]], index=d.index, dtype=float), pit or d.pit_loss_s.iloc[0]
        words, low, high = verdict(d, w, p)
        same(f"what-if {sk} pit={pit} wear={wear}: net gain", got["Net gain"], w * d.age_laps_saved - p)
        same(f"what-if {sk} pit={pit} wear={wear}: call", got["Call"], words)
third = even[(even.from_stops == 2) & (even.session_key == sample[0])]
same("third stop uses its own saving", app("extra_stop", RACE=sample[0], FROM_STOPS=2)["Break-even wear"], third.break_even_s)
same("no single race gives blank, not a number", dax('EVALUATE ROW ( "a", [Break-even wear], "b", [One more stop: call], "c", [Net gain of one more stop (s)] )').to_numpy(dtype=object).ravel(), [None] * 3)
dry = second[second.measured_wear_s.notna()]
agree, two = ((dry.measured_wear_s > dry.break_even_s) == (dry.typical_stops >= 2)).mean(), (dry.typical_stops >= 2).mean()
got = app("rule_check")
same("rule check", got.to_numpy(float), [len(dry), agree, max(two, 1 - two)])

got = app("decision_review").sort_values("Race key")
same("typical stops beside saved decisions", got["Typical stops"], second.typical_stops)

# Race day. Worked out again from the gold tables, starting from lap times instead of the published positions.
second_lap = laps[laps.lap_number == 2].assign(after=lambda d: d.groupby("session_key").date_start.rank(method="first"))[["session_key", "driver_number", "after"]]
res = read("fact_result").merge(read("dim_driver")[["session_key", "driver_number", "team_name", "name_acronym"]], on=["session_key", "driver_number"], how="right").merge(second_lap, how="left")
res = res[res.session_key.isin(laps.session_key)]
flag = lambda c: res[c].map(lambda v: v is True or v == 1)
res["finish"] = pd.to_numeric(res.position).where(~(flag("dsq") | flag("dns") | flag("dnf")))
res["started"] = ~(flag("dns") & ~flag("dsq"))
res["gain"] = res.groupby("after").finish.transform("mean") - res.finish
res["season"], res["team_name"] = res.session_key.map(year), res.team_name.fillna("Unknown")
made = laps.drop(columns=["team_name", "season"], errors="ignore").merge(res[["session_key", "driver_number", "team_name", "season", "finish"]], on=["session_key", "driver_number"])
made = made[made.is_pit_in_lap.astype(bool)]
for season in sorted(res.season.unique()):
    got, exp = app("teams", SEASON=season).set_index("Team").sort_index(), res[res.season == season].groupby("team_name")
    m, n, half = exp.gain.mean(), exp.gain.count(), 2 * exp.gain.std() / np.sqrt(exp.gain.count())
    s = made[made.season == season].groupby("team_name")
    same(f"{season} teams: places gained", got["Places gained"], m, 1e-3)
    same(f"{season} teams: range", got[["Places gained low", "Places gained high"]], np.column_stack([(m - half).where(n >= 10), (m + half).where(n >= 10)]), 1e-3)
    same(f"{season} teams: call", got["Call"], np.select([n < 10, m - half > 0, m + half < 0], ["Too few results", "Gains places", "Loses places"], "No clear difference"))
    same(f"{season} teams: finish rate", got["Finish rate"], exp.finish.count() / exp.started.sum())
    same(f"{season} teams: average finish", got["Average finish"], exp.finish.mean())
    same(f"{season} teams: stops per finish", got["Stops per finish"], s.finish.count().reindex(m.index) / exp.finish.count())
    same(f"{season} teams: safety car share", got["Safety car share"], s.is_neutral.mean().reindex(m.index))
got = app("team_races", SEASON=2026).sort_values(["Race key", "Code"])
exp = res[res.season == 2026].sort_values(["session_key", "name_acronym"])
same("team races: finish", got["Finish"], exp.finish)
same("team races: after lap 1", got["After lap 1"], exp.after)

# Before the race. Pairs each race with the one before it at the same circuit, starting again from the gold tables.
v = second.join(session.set_index("session_key")[["circuit_short_name", "date_start"]]).sort_values("date_start")
v["car"] = laps.groupby("session_key").is_neutral.max().reindex(v.index).astype(float)
past = v.groupby("circuit_short_name")
for col, new in (("measured_wear_s", "wear0"), ("typical_stops", "stops0"), ("car", "car0")):
    v[new] = past[col].shift()
pair = v.dropna(subset=["measured_wear_s", "wear0"])
again, two = v.dropna(subset=["car0"]), pair.typical_stops >= 2
got = app("track_history").sort_values("Race key")
right = ((pair.wear0 > pair.break_even_s) == two).astype(float)
same("before the race: expected stops", got["Expected before"], pd.Series(np.where(pair.wear0 > pair.break_even_s, "Two or more", "One"), index=pair.index).reindex(second.index).astype(object).where(lambda s: s.notna(), None))
same("before the race: right or wrong", got["Right"], right.reindex(second.index))
same("before the race: pit loss and stops", got[["Pit loss", "Typical stops"]].to_numpy(float), second[["pit_loss_s", "typical_stops"]].to_numpy(float))
same("before the race: call for the next visit", got["Call"], verdict(second, second.measured_wear_s, second.pit_loss_s)[0])
base = lambda s: max(s.mean(), 1 - s.mean())
same("before the race: how good a guide", app("plan_check").to_numpy(float), [len(pair), right.mean(), ((pair.stops0 >= 2) == two).mean(), base(two), len(again), (again.car == again.car0).mean(), base(again.car)])
got = app("tracks").sort_values("Circuit")
same("safety cars by circuit", got[["Visits", "Safety cars"]].to_numpy(float), v.groupby("circuit_short_name").car.agg(["size", "sum"]).to_numpy(float))

# 5. Trust
d = drift.merge(session, on=["year", "circuit_short_name"]).drop_duplicates(["year", "circuit_short_name"], keep=False)
status = app("data_status")
same("wear error is weighted by laps", status["Wear error"], [np.average(d.mae_s, weights=d["rows"])])
same("no serious check failed", status["Serious"], [0])
last = lambda t: t[t.run_id == t.sort_values("trained_at").run_id.iloc[-1]]
same("model improvement", app("models")["Improvement"], pd.concat([last(wears), last(pits)]).improvement.to_numpy())
same("tyre wear", app("tyres")["Wear"].dropna(), read("fact_tyre_pace").wear_s_per_lap)
same("failed checks listed", [len(app("failed_checks"))], status["Checks failed"])
same("expected wear stays within the longest stint", [app("wear", RACE=sample[0])["Expected wear"].isna().sum()], [0])

table = pd.DataFrame(results, columns=["check", "values", "result", "got", "want"])
print(table[["check", "values", "result"]].to_string(index=False))
print(f"\n{(table.result == 'pass').sum()} of {len(table)} checks passed, {table['values'].sum():,} values compared")
if (table.result == "FAIL").any():
    print(table[table.result == "FAIL"].to_string(index=False))

# 6. Speed. Each pair returns the same answer in two ways. Every repeat asks about a different race, so the
# service can't answer from its cache, and the order alternates so neither side benefits from going second.
PAIRS = {
"Race desk: group in the engine or loop over rows": (
    "EVALUATE SUMMARIZECOLUMNS ( Lap[Lap], Driver[Code], Tyre[Tyre], TREATAS ( { %d }, Race[Race key] ), \"p\", [Average stop chance] )",
    "EVALUATE FILTER ( ADDCOLUMNS ( CROSSJOIN ( VALUES ( Lap[Lap] ), VALUES ( Driver[Code] ), VALUES ( Tyre[Tyre] ) ), \"p\", CALCULATE ( [Average stop chance], Race[Race key] = %d ) ), NOT ISBLANK ( [p] ) )"),
"Track record: read once or on every row": (
    "EVALUATE SUMMARIZECOLUMNS ( Lap[Band key], TREATAS ( { %d }, Race[Race key] ), \"r\", [Track record of this band] )",
    "EVALUATE SUMMARIZECOLUMNS ( Lap[Lap], Driver[Code], Lap[Band key], TREATAS ( { %d }, Race[Race key] ), \"r\", [Track record of this band] )"),
"Rule check: one scan or one filter per race": (
    "EVALUATE CALCULATETABLE ( ROW ( \"x\", [Races where the rule agreed] ), Race[Race key] <> %d )",
    "EVALUATE CALCULATETABLE ( ROW ( \"x\", SUMX ( FILTER ( VALUES ( Race[Race key] ), NOT ISBLANK ( [Measured wear] ) ), IF ( ( [Measured wear] > [Break-even wear] ) = ( [Typical stops] >= 2 ), 1, 0 ) ) ), Race[Race key] <> %d )"),
"Tyre changes: sum a 0/1 column or filter the table": (
    "EVALUATE CALCULATETABLE ( ROW ( \"x\", [Tyre changes] ), Race[Race key] <> %d )",
    "EVALUATE CALCULATETABLE ( ROW ( \"x\", COUNTROWS ( FILTER ( Lap, Lap[Stop] = 1 ) ) ), Race[Race key] <> %d )"),
}
keys, runs, speed = sorted(stops.session_key.unique())[:20], 20, []


def timed(query):
    # The service allows 120 queries a minute per user. Beyond that it makes callers wait, which would
    # be timed as if the query were slow. The pause is outside the clock.
    time.sleep(0.6)
    t = time.perf_counter(); out = dax(query); return (time.perf_counter() - t) * 1000, out


empty = [timed(f'EVALUATE ROW ( "x", {i} )')[0] for i in range(runs)]
floor = statistics.median(empty)
for name, (fast, slow) in PAIRS.items():
    a, b, agree = [], [], "yes" if "Track record" not in name else "not compared"  # that pair differs in shape by design
    for i, k in enumerate(keys[:runs]):
        pair = [(a, fast), (b, slow)][:: 1 if i % 2 else -1]
        outs = {}
        for bucket, q in pair:
            ms, outs[q] = timed(q % k); bucket.append(ms)
        if agree == "yes":
            x, y = outs[fast], outs[slow]
            if len(x) != len(y) or not np.allclose(np.sort(x.iloc[:, -1].astype(float)), np.sort(y.iloc[:, -1].astype(float)), equal_nan=True):
                agree = "NO"
    speed.append((name, statistics.median(a), statistics.median(b), sorted(a)[int(.9 * len(a))], sorted(b)[int(.9 * len(b))], agree))
print(f"\nSpeed in milliseconds, {runs} runs each. An empty query takes {floor:.0f}, which is travel time.")
print(pd.DataFrame(speed, columns=["pair", "chosen", "alternative", "chosen p90", "alternative p90", "same answer"]).round(0).to_string(index=False))

print("\nApp queries, median of 10 runs")
rows = []
for f in sorted(QUERIES.glob("*.dax")):
    ms = [timed(re.sub(r"\{\{WHAT_IF\}\}", "", f.read_text()).replace("{{RACE}}", str(k)).replace("{{SEASON}}", str(2023 + i % 4)).replace("{{FROM_STOPS}}", "1")) for i, k in enumerate(keys[:10])]
    rows.append((f.stem, statistics.median(m for m, _ in ms), max(m for m, _ in ms), max(len(o) for _, o in ms)))
print(pd.DataFrame(rows, columns=["query", "median ms", "slowest ms", "rows"]).round(0).to_string(index=False))
