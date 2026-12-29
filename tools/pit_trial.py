"""Read-only design trial for the pit-stop model. Trains on 2023 and scores on 2024 only, so
2025 and 2026 stay a fair test. Run it in a notebook attached to f1_lake; it writes nothing:
    exec(open("/lakehouse/default/Files/lib/tools/pit_trial.py").read())
"""
import sys
import pandas as pd
if "/lakehouse/default/Files/lib" not in sys.path:
    sys.path.insert(0, "/lakehouse/default/Files/lib")
import mlflow
mlflow.autolog(disable=True)  # Fabric logs every model fit by default, which would create an experiment
import lightgbm as lgb
from f1 import pit

pd.set_option("display.width", 220, "display.max_columns", 40)
raw = spark.table("fact_lap").toPandas()  # noqa: F821 (spark comes from the notebook)
d = pit.examples(raw[raw.year.isin([2023, 2024])])
print(d.groupby("year").stopped.agg(["size", "mean"]).round(4))
# Score each season with rules trained on the other one, so a lucky season can't pick the design.
folds = [(d[d.year == 2023], d[d.year == 2024], 2024), (d[d.year == 2024], d[d.year == 2023], 2023)]
# The first round also had track_temperature and race_done. Dropping both raised the mean gain from 6.8% to 8.4%.
drops = {"all": [], "no age_vs_others": ["age_vs_others"], "no pace_drop": ["pace_drop_s"], "no other cars": ["age_vs_others", "recent_stops", "share_more_stops", "teammate_stopped", "rival_stopped"]}
rows = []
for a, b, year in folds:
    for n, c in pit.SIMPLE.items():
        p = c().fit(a).predict(b)
        rows.append((n, year, pit.log_loss(p, b.stopped), pit.precision(p, b.stopped)))
    for name, gone in drops.items():
        for leaves in (7, 15):
            for few in (300, 1000):
                m = pit.PitModel(num_leaves=leaves, min_child_samples=few)
                est = lgb.LGBMClassifier(n_estimators=400, **m.params).fit(m.x(a).drop(columns=gone), a.stopped)
                for trees in (100, 200, 400):
                    p = est.predict_proba(m.x(b).drop(columns=gone), num_iteration=trees)[:, 1]
                    rows.append((f"{name} leaves={leaves} min={few} trees={trees}", year, pit.log_loss(p, b.stopped), pit.precision(p, b.stopped)))
t = pd.DataFrame(rows, columns=["rule", "scored_on", "log_loss", "precision"]).pivot(index="rule", columns="scored_on", values=["log_loss", "precision"])
simple = t.loc[list(pit.SIMPLE), "log_loss"].min()
gain = 1 - t["log_loss"] / simple
t = pd.DataFrame({"loss_2023": t[("log_loss", 2023)], "loss_2024": t[("log_loss", 2024)], "ap_2023": t[("precision", 2023)], "ap_2024": t[("precision", 2024)],
                  "gain_2023": gain[2023], "gain_2024": gain[2024], "mean_gain": gain.mean(axis=1)})
print(t.loc[list(pit.SIMPLE)].round(4).to_string())
for name in drops:  # the best setting of each design
    print(t[t.index.str.startswith(name + " leaves")].nlargest(2, "mean_gain").round(4).to_string(header=False))
