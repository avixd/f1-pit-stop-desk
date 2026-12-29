import json, sys
from datetime import datetime, timezone
from pathlib import Path
import numpy as np, pandas as pd, pytest
ROOT = Path(__file__).parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]
from f1 import client, ingest, transform, quality, model, pit, strategy, settings
from fake_api import Fake, LOSS, OFF, GRIP, TRAFFIC

ALL = settings.load(ROOT / "config")
ALL["wear"]["gain_min_races"] = 3  # the simulated seasons are short
ALL["model"]["lightgbm"] = {"min_child_samples": 300}
CFG, WEAR, MODEL, PLAN, Q, WORDS = (ALL[k] for k in ("source", "wear", "model", "strategy", "quality", "dictionary"))
NOW = datetime(2026, 12, 28, tzinfo=timezone.utc)
quiet = lambda *_: None


@pytest.fixture(scope="module")
def data(tmp_path_factory):
    root, api = tmp_path_factory.mktemp("bronze"), Fake()
    log = ingest.run(api, CFG, root, now=NOW, log=quiet)
    s = transform.silver(root)
    return dict(root=root, api=api, log=log, s=s, g=transform.gold(s, WEAR))


@pytest.fixture(scope="module")
def fitted(data):
    return model.train_and_compare(data["g"]["fact_lap"], MODEL)


def test_limiter_honours_both_caps():
    t, stamps = [0.0], []
    lim = client.RateLimiter(3, 30, lambda: t[0], lambda s: t.__setitem__(0, t[0] + s))
    for _ in range(100):
        lim.wait(); stamps.append(t[0])
    a = np.array(stamps)
    for span, cap in ((1, 3), (60, 30)):
        assert max(((a >= x) & (a < x + span)).sum() for x in a) <= cap


class Http:
    def __init__(self, codes): self.codes = list(codes)
    def get(self, *a, **k):
        c = self.codes.pop(0)
        if c == "drop": raise ConnectionError("dropped")
        return type("R", (), dict(status_code=c, json=lambda self: [{"ok": 1}]))()


def _client(codes):
    return client.OpenF1Client("http://x", client.RateLimiter(999, 999), Http(codes), sleep=quiet)


def test_client_retries_then_succeeds():
    assert _client([429, "drop", 503, 200]).get("laps") == [{"ok": 1}]
    assert _client([404]).get("laps") == []
    with pytest.raises(client.ApiError): _client([400]).get("laps")
    with pytest.raises(client.ApiError): _client([500] * 5).get("laps")


def test_second_run_loads_nothing(data):
    assert {r["status"] for r in data["log"]} == {"loaded"}
    before = len(data["s"]["lap"])
    again = ingest.run(data["api"], CFG, data["root"], now=NOW, log=quiet)
    assert {r["status"] for r in again} == {"skipped"}
    assert len(transform.silver(data["root"])["lap"]) == before


def test_failed_endpoint_is_retried_next_run(tmp_path):
    api = Fake(seasons=(2023,)); cfg = {**CFG, "seasons": [2023]}
    saved = api.db.pop(("laps", 9001))
    assert [r for r in ingest.run(api, cfg, tmp_path, now=NOW, log=quiet) if r["status"] == "failed"][0]["endpoint"] == "laps"
    api.db[("laps", 9001)] = saved
    assert sum(r["status"] == "loaded" for r in ingest.run(api, cfg, tmp_path, now=NOW, log=quiet)) == 1


def test_unfinished_session_is_not_loaded(tmp_path):
    api = Fake(seasons=(2026,))
    assert ingest.run(api, {**CFG, "seasons": [2026]}, tmp_path, now=datetime(2026, 4, 5, 15, tzinfo=timezone.utc), log=quiet) == []


def test_quality_passes_then_stops_on_bad_record(data):
    quality.enforce(quality.silver(data["s"], Q, now=NOW))
    bad = {**data["s"], "lap": data["s"]["lap"].copy()}
    bad["lap"].loc[0, "lap_duration"] = -5
    with pytest.raises(ValueError, match="lap_time_plausible_low"): quality.enforce(quality.silver(bad, Q, now=NOW))


def test_model_rows_exclude_pit_and_safety_car(data):
    d = data["g"]["fact_lap"]; m = d[d.is_model_row]
    assert d.is_neutral.any() and not (m.is_neutral | m.is_pit_in_lap | m.is_pit_out_lap).any()


def test_model_beats_baseline_on_known_pattern(fitted):
    _, _, met, passed = fitted
    assert passed, met.to_string()


def test_training_uses_only_2023_and_2024(data, fitted):
    d = data["g"]["fact_lap"]
    changed = d.copy()
    changed.loc[changed.year >= 2025, "wear_loss_s"] += 100
    m2 = model.train_and_compare(changed, MODEL)[1]
    q = d[d.is_model_row].head(200)
    assert np.allclose(fitted[1].predict(q), m2.predict(q))


def test_pit_loss_recovered(data):
    loss, _ = strategy.pit_loss(data["g"]["fact_lap"])
    assert all(lo <= mid <= hi and abs(mid - LOSS) < 3 for lo, mid, hi in loss.values()), loss


@pytest.fixture(scope="module")
def plans(data, fitted):
    return strategy.score_races(data["g"], fitted[1], PLAN, WEAR, [2025], 1.0)


def test_strategy_is_legal_and_range_is_ordered(plans):
    r, _ = plans
    assert len(r) > 20
    assert (r.gain_low_s <= r.estimated_gain_s).all() and (r.estimated_gain_s <= r.gain_high_s).all()
    for p in r.recommended_plan:
        assert len({x.split()[0] for x in p.split(" > ")}) >= 2


def test_scenarios_agree_with_recommended_plan(plans, data):
    r, sc = plans
    assert not sc.duplicated(WORDS["fact_scenario"]["key"]).any()
    one = r[r.recommended_stops == 1].merge(data["g"]["dim_driver"], on=["session_key", "driver_number"])
    assert len(one)
    for x in one.itertuples():
        a, b = x.recommended_plan.split(" > ")
        row = sc[(sc.session_key == x.session_key) & (sc.team_name == x.team_name) & (sc.first_tyre == a.split()[0])
                 & (sc.second_tyre == b.split()[0]) & (sc.pit_lap == int(a.split("-")[1]))]
        assert row.seconds_vs_recommended.iloc[0] == pytest.approx(0, abs=1e-6)


def test_gain_shortcut_matches_retargeting(data):
    """The claim that a different race-long gain only adds a straight line to wear."""
    laps = data["g"]["fact_lap"]
    other = transform.add_target(laps, {**WEAR, "gain_shift_s": .5})
    m = laps.is_model_row
    assert np.abs(other.wear_loss_s - laps.wear_loss_s - .5 / laps.total_laps * laps.laps_since_ref)[m].max() < .02


def test_tyre_pace_and_gain_recovered_without_being_told(data):
    """Track grip is hidden in the simulation; the old fuel-only method would miss it."""
    laps = data["g"]["fact_lap"]
    pace = strategy.tyre_pace(laps).set_index("compound")
    assert abs(pace.fresh_pace_s["SOFT"] - OFF["SOFT"]) < .15 and abs(pace.fresh_pace_s["HARD"] - OFF["HARD"]) < .15
    assert pace.wear_s_per_lap["SOFT"] > pace.wear_s_per_lap["MEDIUM"] > pace.wear_s_per_lap["HARD"]
    gain = laps.groupby("year").gain_total_s.first()
    for year, truth in {2023: 3.3 + GRIP, 2024: 3.3 + GRIP, 2025: 3.3 + GRIP, 2026: 2.25 + GRIP}.items():
        assert abs(gain[year] - truth) < .5, gain.to_dict()


def test_traffic_and_shared_lap_shocks_are_removed(data):
    laps = data["g"]["fact_lap"]
    coef = transform.pace_effects(laps[laps.year == 2024])[3]
    assert abs(coef[-2] - TRAFFIC) < .12 and abs(coef[-1]) < .12
    plain = transform.add_target(laps, {**WEAR, "same_lap": False})
    rough = lambda d: model.error(model.Baseline().fit(d[d.is_model_row]), d[d.is_model_row])
    assert rough(laps) < .85 * rough(plain)


def test_race_rules_are_respected(data, fitted):
    cfg = {**PLAN, "race_rules": {"2025 Alpha": {"max_stint": 20}, "2025 Bravo": {"min_stops": 2}}}
    r, _ = strategy.score_races(data["g"], fitted[1], cfg, WEAR, [2025], 1.0)
    r = r.merge(data["g"]["dim_session"], on="session_key")
    assert (r[r.circuit_short_name.isin(["Alpha", "Bravo"])].recommended_stops == 2).all()
    for p in r[r.circuit_short_name == "Alpha"].recommended_plan:
        assert all(int(b) - int(a) < 20 for a, b in (x.split()[1].split("-") for x in p.split(" > ")))


def test_calibration_finds_understated_wear(data, fitted):
    """Teams that act on twice the predicted wear should be recognised as doing so."""
    g, c = data["g"], PLAN["calibration_seasons"]
    laps = g["fact_lap"].assign(is_neutral=False)
    x, st = strategy._context({**g, "fact_lap": laps}, PLAN, WEAR), g["fact_stint"].copy()
    plans = []
    for sk, r in laps[laps.year.isin(c)].groupby("session_key").first().iterrows():
        q = strategy.Planner(fitted[1], r.circuit_short_name, None, float(x["temps"][sk]), int(r.total_laps), x["loss"].get(r.circuit_short_name, x["loss_all"])[1],
                             x["offsets"], x["caps"], x["ref_age"], PLAN["min_stint"], wear_scale=2.0).best(2)[1]
        plans += [dict(session_key=sk, driver_number=d, stint_number=i, lap_start=a, lap_end=b, compound=t, tyre_age_at_start=0, stint_length=b - a + 1)
                  for d in range(1, 17) for i, (t, a, b) in enumerate(q, 1)]
    seen = pd.concat([pd.DataFrame(plans), st[~st.session_key.isin(laps[laps.year.isin(c)].session_key)]])
    scale, table = strategy.calibrate({**g, "fact_lap": laps, "fact_stint": seen}, fitted[1], {**PLAN, "max_stint_quantile": 1.0}, WEAR)
    row = table[table.wear_scale == scale].iloc[0]
    assert abs(row.best_stops - row.actual_stops) < .2, table.to_string()


def test_model_survives_being_saved(data, fitted):
    w, q = fitted[1], data["g"]["fact_lap"].query("is_model_row").head(50)
    again = model.restore(w.est, json.loads(json.dumps(w.state())))
    assert np.allclose(again.predict(q), w.predict(q))


def test_wet_stops_do_not_count_towards_pit_loss(data):
    laps = data["g"]["fact_lap"].copy()
    wet = laps.is_pit_out_lap & (laps.circuit_short_name == "Alpha") & (laps.driver_number <= 6)
    laps.loc[wet, "compound"], laps.loc[wet, "lap_duration"] = "INTERMEDIATE", 125.0
    assert abs(strategy.pit_loss(laps)[0]["Alpha"][1] - LOSS) < 3


def test_sensitivity_covers_every_setting(data):
    t = strategy.sensitivity(data["g"], ALL, log=quiet)
    assert len(t) == len(ALL["sensitivity"]) and t.notna().all().all()


def test_recent_race_is_refetched_and_kept_if_refresh_fails(tmp_path):
    api, cfg, now = Fake(seasons=(2026,)), {**CFG, "seasons": [2026]}, datetime(2026, 6, 8, tzinfo=timezone.utc)
    ingest.run(api, cfg, tmp_path, now=now, log=quiet)
    r = ingest.run(api, cfg, tmp_path, now=now, log=quiet, refresh_recent_days=14)
    assert {x["session_key"] for x in r if x["status"] == "refreshed"} == {9003}  # only the last race is recent
    del api.db[("laps", 9003)]
    assert any(x["status"] == "failed" for x in ingest.run(api, cfg, tmp_path, now=now, log=quiet, refresh_recent_days=14))
    assert len(ingest.read(tmp_path, "laps")) == len(data_laps(api)) + 16 * 60


def data_laps(api):
    return [r for (e, _), rows in api.db.items() if e == "laps" for r in rows]


def test_season_parameter():
    assert settings.seasons("", [2023]) == [2023] and settings.seasons("2024, 2023", []) == [2023, 2024]
    for bad in ("1999", "abc", ","):
        with pytest.raises(ValueError): settings.seasons(bad, [2023])


def test_renamed_source_field_is_caught(tmp_path):
    (tmp_path / "laps").mkdir()
    (tmp_path / "laps/x.json").write_text(json.dumps([{"session_key": 1, "lap_time": 90}]))
    r = quality.bronze(tmp_path).set_index("check")
    assert not r.loc["laps_fields"].passed and "lap_duration" in r.loc["laps_fields"].expected


def _failed(df): return set(df[~df.passed].check)


def test_each_new_rule_can_fail(data):
    s = data["s"]
    assert "laps_not_lost_since_last_run" in _failed(quality.silver(s, Q, previous_laps=len(s["lap"]) * 2, now=NOW))
    bad = {**s, "result": s["result"].assign(number_of_laps=5), "stint": pd.concat([s["stint"], s["stint"].head(1).assign(stint_number=9)])}
    assert {"laps_agree_with_result", "stints_do_not_overlap"} <= _failed(quality.silver(bad, Q, now=NOW))
    old = datetime(2027, 12, 1, tzinfo=timezone.utc)
    late = quality.silver(s, Q, now=old).set_index("check").loc["latest_race_is_recent"]
    assert not late.passed and late.severity == "warn"
    g = data["g"]
    assert not _failed(quality.gold(g, Q, WORDS))
    assert "fact_lap_key_unique" in _failed(quality.gold({**g, "fact_lap": pd.concat([g["fact_lap"], g["fact_lap"].head(1)])}, Q, WORDS))
    assert "fact_stint_columns_match" in _failed(quality.gold({**g, "fact_stint": g["fact_stint"].drop(columns="compound")}, Q, WORDS))
    assert "fact_stint_session_exists" in _failed(quality.gold({**g, "dim_session": g["dim_session"].iloc[1:]}, Q, WORDS))


def test_fast_search_matches_brute_force(data, fitted):
    import itertools
    n, m = 40, 6
    caps, off = {"SOFT": 20, "MEDIUM": 28, "HARD": 35}, {"SOFT": -.5, "MEDIUM": 0, "HARD": .4}
    p = strategy.Planner(fitted[1], "Bravo", "Team 1", 35.0, n, 21.0, off, caps, 2.0, m)
    top = np.inf
    for k in (1, 2):
        for cs in itertools.product(transform.DRY, repeat=k + 1):
            for cuts in itertools.combinations(range(1, n), k):
                e = (0, *cuts, n)
                if len(set(cs)) > 1 and all(m <= e[i + 1] - e[i] <= caps[cs[i]] for i in range(k + 1)):
                    top = min(top, p.cost([(cs[i], e[i] + 1, e[i + 1]) for i in range(k + 1)]))
    value, plan = p.best()
    assert value == pytest.approx(top) and p.cost(plan) == pytest.approx(top)


def test_data_dictionary_doc_is_current():
    sys.path.insert(0, str(ROOT / "scripts"))
    import build_docs
    assert (ROOT / "docs/data-dictionary.md").read_text() == build_docs.render()


def test_driver_with_a_missing_stint_is_not_scored(data, fitted, plans):
    row = plans[0].iloc[0]
    st = data["g"]["fact_stint"]
    gone = st[(st.session_key == row.session_key) & (st.driver_number == row.driver_number)].index[0]
    again, _ = strategy.score_races({**data["g"], "fact_stint": st.drop(gone)}, fitted[1], PLAN, WEAR, [2025], 1.0)
    assert not ((again.session_key == row.session_key) & (again.driver_number == row.driver_number)).any()


def test_zero_lap_stint_is_dropped_and_impossible_one_is_set_aside(tmp_path):
    api, cfg = Fake(seasons=(2023,)), {**CFG, "seasons": [2023]}
    st = api.db[("stints", 9001)]
    st.append({**st[0], "stint_number": 8, "lap_start": 51, "lap_end": 50})
    st[0].update(lap_start=20, lap_end=5)
    ingest.run(api, cfg, tmp_path, now=NOW, log=quiet)
    s = transform.silver(tmp_path)
    assert 8 not in set(s["stint"].stint_number)
    r = s["stint_rejected"]
    assert len(r) == 1 and (r.lap_start.iloc[0], r.lap_end.iloc[0]) == (20, 5)
    # One bad stint warns; the run stops only when the share passes the limit.
    lax, strict = {**Q, "max_stint_reject": 0.5}, {**Q, "max_stint_reject": 0.0}
    assert "no_stints_rejected" in _failed(quality.silver(s, lax, now=NOW))
    assert "stints_rejected_share" not in _failed(quality.silver(s, lax, now=NOW))
    assert "stints_rejected_share" in _failed(quality.silver(s, strict, now=NOW))
    bad = {**s, "stint": pd.concat([s["stint"], s["stint"].head(1).assign(stint_number=9, lap_start=20, lap_end=5)])}
    assert "stint_order_valid" in _failed(quality.silver(bad, Q, now=NOW))


def test_break_even_matches_adding_up_every_lap(data):
    for n, k in ((50, 2), (55, 3), (61, 4)):  # total tyre age of a plan, counted lap by lap
        q, r = divmod(n, k)
        assert strategy.age_laps(n, k) == sum(sum(range(q + (i < r))) for i in range(k))
    t = strategy.break_even(data["g"], PLAN)
    assert len(t) == 2 * data["g"]["fact_lap"].session_key.nunique()
    assert (t.break_even_low_s <= t.break_even_s).all() and (t.break_even_s <= t.break_even_high_s).all()
    assert np.allclose(t.break_even_s * t.age_laps_saved, t.pit_loss_s)
    assert set(t.typical_stops) == {1} and t.measured_wear_s.gt(0).all()  # every simulated driver stops once
    laps = data["g"]["fact_lap"].copy()
    first = laps.session_key.min()
    laps.loc[laps.index[laps.session_key == first][:3], "compound"] = "WET"
    w = strategy.break_even({"fact_lap": laps}, PLAN)
    assert w[w.session_key == first].measured_wear_s.isna().all() and w[w.session_key != first].measured_wear_s.notna().all()
    # A second stop costs the same as a third but saves more, so it pays off at lower wear.
    w = t.pivot(index="session_key", columns="from_stops", values="break_even_s")
    assert (w[1] < w[2]).all()


def test_pit_inputs_never_use_the_future(data):
    """Delete everything that starts after a moment. Rows already finished by then must not change."""
    r = data["g"]["fact_lap"]
    r = r[r.session_key == r.session_key.min()]
    for minutes in (25, 34, 50):
        now = r.date_start.min() + pd.Timedelta(minutes=minutes)
        end = r.date_start + pd.to_timedelta(r.lap_duration, unit="s")
        full, cut = pit.examples(r).set_index(["driver_number", "lap_number"]), pit.examples(r[r.date_start <= now]).set_index(["driver_number", "lap_number"])
        ended = r[end <= now].set_index(["driver_number", "lap_number"]).index
        both = full.index.intersection(cut.index).intersection(ended)
        assert len(both) > 100
        for c in pit.NUM:
            assert np.allclose(full.loc[both, c], cut.loc[both, c], atol=.01, equal_nan=True), c


def test_pit_label_and_exclusions(data):
    laps = data["g"]["fact_lap"]
    d = pit.examples(laps)
    stops = laps[laps.is_pit_in_lap].groupby(["session_key", "driver_number"]).lap_number.apply(set)
    for x in d.sample(300, random_state=1).itertuples():
        mine = stops.get((x.session_key, x.driver_number), set())
        assert x.stopped == bool(mine & {x.lap_number + 1, x.lap_number + 2, x.lap_number + 3})
        assert x.lap_number not in mine and x.laps_left >= 3 and x.stops_made == sum(s < x.lap_number for s in mine)
    gone = laps.copy()
    one = (gone.session_key == gone.session_key.min()) & (gone.driver_number == 1)
    gone.loc[one & (gone.lap_number > 30), "lap_end"] = np.nan  # a rejected stint
    e = pit.examples(gone)
    assert not ((e.session_key == gone.session_key.min()) & (e.driver_number == 1)).any()


def test_pit_model_must_beat_the_best_simple_rule(data):
    d = pit.examples(data["g"]["fact_lap"])
    _, met, passed = pit.train_and_compare(d, ALL["model"])
    v = met[met.split == "valid"].iloc[0]
    assert set(met.split) == {"train", "valid", "test"} and passed == (v.improvement >= ALL["model"]["pit"]["pass_mark"])
    # Simulated stop laps are random, so no honest model can win by the pass mark here.
    assert not passed
    with pytest.raises(ValueError, match="Leakage"):
        pit.train_and_compare(d, {**ALL["model"], "train_seasons": [2023, 2025]})
    out = pd.DataFrame({"session_key": d.session_key, "driver_number": d.driver_number, "lap_number": d.lap_number, "pit_probability": 1.2, "stopped": d.stopped,
                        "model_used": "x", "model_version": "1"})
    assert {"pit_probability_valid", "pit_probability_unbiased"} <= _failed(quality.pit_scored(out, d.year, Q, WORDS))
