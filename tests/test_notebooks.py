"""Run the real notebook files in pipeline order. Spark is replaced by a small stand-in."""
import json, shutil, sys
from pathlib import Path
import numpy as np
import pandas as pd, pytest
pytest.importorskip("mlflow")
from fake_api import Fake
from f1 import client, publish
ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "semantic-model"))
from tables import TABLES


class Spark:
    def __init__(self): self.t, self.comments = {}, []
    def table(self, n): return type("T", (), {"toPandas": lambda _: self.t[n].copy(), "count": lambda _: len(self.t[n])})()
    def sql(self, q): self.comments.append(q)
    def createDataFrame(self, df, schema=None):
        sp, st = self, {}
        class W:
            def format(self, _): return self
            def option(self, *_): return self
            def mode(self, m): st["m"] = m; return self
            def saveAsTable(self, n):
                sp.t[n] = pd.concat([sp.t[n], df], ignore_index=True) if st["m"] == "append" and n in sp.t else df
        return type("D", (), {"write": W(), "coalesce": lambda d, n: d})()


PIPE = json.loads((ROOT / "fabric/f1_refresh.DataPipeline/pipeline-content.json").read_text())["properties"]


def run_notebook(act, spark, values, run_id):
    """Run one notebook the way Fabric does: pipeline values replace the parameters cell's defaults."""
    text = (ROOT / "fabric" / f"{act['name']}.Notebook" / "notebook-content.py").read_text()
    head, rest = text.split("# PARAMETERS CELL ********************", 1)
    cell, rest = rest.split("# METADATA ********************", 1)
    defaults = {}
    exec(cell, defaults)
    given = act["typeProperties"]["parameters"]
    assert set(given) == {k for k in defaults if not k.startswith("__")}  # pipeline and notebook agree
    env = {"spark": spark, **{k: run_id if k == "run_id" else values[k] for k in given}}
    exec(compile("# METADATA\n" + rest, act["name"], "exec"), env)


def run_pipeline(spark, run_id, **override):
    values = {k: v["defaultValue"] for k, v in PIPE["parameters"].items()} | override
    for a in PIPE["activities"]:
        if a["type"] == "IfCondition":
            for b in a["typeProperties"]["ifTrueActivities"] if values["run_training"] else []:
                run_notebook(b, spark, values, run_id)
        else:
            run_notebook(a, spark, values, run_id)


@pytest.fixture
def lake(tmp_path, monkeypatch):
    shutil.copytree(ROOT / "src", tmp_path / "lib"); shutil.copytree(ROOT / "config", tmp_path / "config")
    monkeypatch.setenv("F1_LAKE", str(tmp_path)); monkeypatch.setenv("MLFLOW_TRACKING_URI", f"sqlite:///{tmp_path}/m.db"); monkeypatch.chdir(tmp_path)
    short = json.loads((tmp_path / "config/settings.json").read_text()); short["wear"]["gain_min_races"] = 3
    short["model"]["lightgbm"] = {"min_child_samples": 300}
    (tmp_path / "config/settings.json").write_text(json.dumps(short))  # the simulated seasons are short
    fake = Fake(); monkeypatch.setattr(client, "OpenF1Client", lambda *a, **k: fake)
    monkeypatch.setattr(publish, "reload_model", lambda: {"status": "Completed"})  # tested on its own in test_publish.py
    return Spark(), fake


def check_marts(t):
    """The business layer must keep every row and total of the tables it summarises."""
    lap, fact, chance = t["mart_lap"], t["fact_lap"], t["fact_pit_probability"]
    assert len(lap) == len(fact) and lap.stop.sum() == fact.is_pit_in_lap.sum()
    assert lap.stop_chance.notna().sum() == len(chance) and lap.stopped_soon.sum() == chance.stopped.sum()
    assert lap.band_key.notna().sum() == len(chance)
    assert (lap.groupby(["race_key", "lap"]).position.max() == lap.groupby(["race_key", "lap"]).size()).all()
    assert len(t["mart_break_even"]) == len(t["fact_break_even"]) and len(t["mart_model_check"]) == 6 and len(t["mart_refresh"]) == 1
    assert len(t["mart_wear_error"]) == len(t["mart_race"]) and t["mart_data_check"].failed.isin([0, 1]).all()
    assert set(t["mart_entry"].result) == {"Finished"}
    # Last visit: only ever an earlier race at the same circuit, and blank on a first visit.
    b = t["mart_break_even"].query("from_stops == 1").merge(t["mart_race"], on="race_key").sort_values("race_date")
    for _, c in b.groupby("circuit"):
        assert np.isnan(c.stops_last_visit.iloc[0]) and np.isnan(c.safety_car_last_visit.iloc[0])
        assert c.stops_last_visit.tolist()[1:] == c.typical_stops.tolist()[:-1] and np.allclose(c.wear_last_visit_s.iloc[1:], c.measured_wear_s.iloc[:-1])
        assert c.safety_car_last_visit.tolist()[1:] == c.had_safety_car.astype(float).tolist()[:-1]
    # A column sorted by another needs one sort value per label. Otherwise Power BI loads the model with a warning few would see.
    for source, _, cols in TABLES.values():
        real = {c[1]: c[0] for c in cols}
        for name, label, _, options in cols:
            if "sort" in options:
                assert (t[source].groupby(name)[real[options["sort"]]].nunique() <= 1).all(), (source, label)
    r = t["mart_race_result"]
    assert len(r) == len(t["mart_entry"]) and r.finished.sum() == len(r) and r.position_after_lap_1.notna().all()
    # The yardstick is the average of the same results, so gains and losses must cancel out, overall and at every position.
    assert abs(r.places_gained.mean()) < 1e-3 and r.groupby("position_after_lap_1").places_gained.mean().abs().max() < 1e-3


def test_pipeline_end_to_end(lake):
    spark, fake = lake
    run_pipeline(spark, "run-1")
    sizes = lambda: {k: len(v) for k, v in spark.t.items() if not k.startswith("ops_")}
    check_marts(spark.t)
    first, trained = sizes(), len(spark.t["ops_model_metrics"])
    run_pipeline(spark, "run-2", run_training=False)
    assert sizes() == first  # a second run adds no rows
    assert len(spark.t["ops_model_metrics"]) == trained  # and doesn't retrain
    run_notebook({"name": "06_sensitivity", "typeProperties": {"parameters": {"run_id": None}}}, spark, {}, "run-3")
    words = json.loads((ROOT / "config/dictionary.json").read_text())
    words.pop("ops_replay_run")  # written by the replay, not the pipeline; checked in test_replay.py
    assert set(words) <= set(spark.t)
    for name, spec in words.items():
        assert set(spark.t[name].columns) == set(spec["columns"]), name
        assert not spark.t[name].duplicated(spec["key"]).any(), name
    # Publishing twice on its own must not empty the Trust page.
    shown = len(spark.t["mart_data_check"])
    alone = next(a for a in PIPE["activities"] if a["name"] == "07_publish")
    for run in ("run-4", "run-5"):
        run_notebook(alone, spark, {"reload_model": False}, run)
    assert len(spark.t["mart_data_check"]) == shown > 0
    assert set(spark.t["fact_strategy"].model_used) == {"lightgbm"}
    years = spark.t["dim_session"].set_index("session_key").year
    assert set(spark.t["fact_strategy"].session_key.map(years)) == {2025, 2026}
    assert set(spark.t["ops_step_log"].status) == {"succeeded"}


def test_missed_pass_mark_uses_a_simple_rule(lake):
    spark, _ = lake
    run_pipeline(spark, "run-1", pass_mark=0.99)
    from f1 import model
    assert set(spark.t["fact_strategy"].model_used) <= set(model.SIMPLE)


def test_passing_pit_model_is_loaded_from_the_registry(lake, tmp_path):
    spark, _ = lake
    cfg = json.loads((tmp_path / "config/settings.json").read_text()); cfg["model"]["pit"]["pass_mark"] = -99
    (tmp_path / "config/settings.json").write_text(json.dumps(cfg))
    run_pipeline(spark, "run-1")
    out = spark.t["fact_pit_probability"]
    assert set(out.model_used) == {"lightgbm"} and out.pit_probability.nunique() > 50


def test_bad_data_stops_run_and_leaves_evidence(lake):
    spark, fake = lake
    fake.db[("laps", 9001)][0]["lap_duration"] = -5
    with pytest.raises(ValueError, match="lap_time_plausible_low"):
        run_pipeline(spark, "run-1", seasons="2023")
    assert not any(t.startswith(("silver_", "fact_")) for t in spark.t)
    assert spark.t["ops_step_log"].iloc[-1].status == "failed"
    assert not spark.t["ops_quality_results"].passed.all()


def test_fabric_items_match_their_generator(tmp_path, monkeypatch):
    """Catches a notebook edited by hand without updating the generator."""
    import runpy, sys
    files = {f.relative_to(ROOT / "fabric"): f.read_text() for f in (ROOT / "fabric").rglob("*") if f.is_file()}
    copy = tmp_path / "scripts"; copy.mkdir()
    shutil.copy(ROOT / "scripts/build_fabric_items.py", copy)
    runpy.run_path(str(copy / "build_fabric_items.py"))
    assert files == {f.relative_to(tmp_path / "fabric"): f.read_text() for f in (tmp_path / "fabric").rglob("*") if f.is_file()}
