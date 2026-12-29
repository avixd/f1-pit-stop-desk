import json, zipfile
import pandas as pd, pytest
from f1 import freeze

T = {"fact_a": pd.DataFrame({"k": [1, 2, 3], "v": [0.5, None, 2.0]}), "dim_b": pd.DataFrame({"n": ["x", "y"]})}


def test_copy_is_complete_and_listed(tmp_path):
    out = freeze.freeze(T, tmp_path)
    assert out["tables"]["fact_a"]["rows"] == 3 and json.loads((tmp_path / "freeze.json").read_text()) == out
    with zipfile.ZipFile(tmp_path / "f1-results.zip") as z:
        assert sorted(z.namelist()) == ["dim_b.csv", "fact_a.csv"]
        assert len(pd.read_csv(z.open("fact_a.csv"))) == 3


def test_one_changed_value_is_noticed_but_order_is_not(tmp_path):
    out = freeze.freeze(T, tmp_path)
    assert freeze.compare(out, {**T, "fact_a": T["fact_a"].iloc[::-1][["v", "k"]]}) == []
    changed = T["fact_a"].copy(); changed.loc[0, "v"] = 0.51
    assert freeze.compare(out, {**T, "fact_a": changed}) == ["fact_a"]
    assert freeze.compare(out, {"dim_b": T["dim_b"]}) == ["fact_a"]
    assert freeze.fingerprint(pd.concat([T["dim_b"], T["dim_b"]])) != freeze.fingerprint(T["dim_b"])


def test_an_empty_table_stops_the_freeze(tmp_path):
    with pytest.raises(ValueError, match="fact_a"): freeze.freeze({**T, "fact_a": T["fact_a"].head(0)}, tmp_path)
    assert not (tmp_path / "freeze.json").exists()
