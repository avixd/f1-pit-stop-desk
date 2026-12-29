"""Read-only design trial. Trains on 2023 and scores on 2024, so 2025 and 2026 stay a fair test.

Run it in a notebook attached to f1_lake; it writes nothing:
    exec(open("/lakehouse/default/Files/lib/tools/design_trial.py").read())

It never looks at an
error from 2025 or 2026; tyre and traffic effects are also shown for 2023 and 2024 only.
"""
import sys
import numpy as np
import pandas as pd
if "/lakehouse/default/Files/lib" not in sys.path:
    sys.path.insert(0, "/lakehouse/default/Files/lib")
import mlflow
mlflow.autolog(disable=True)  # Fabric logs every model fit by default, which would create an experiment
from f1 import model, settings, strategy, transform

pd.set_option("display.width", 220, "display.max_columns", 40)
read = lambda t: spark.table(t).toPandas()  # noqa: F821 (spark comes from the notebook)
show = lambda title, d: print(f"\n== {title}\n{d.round(3).to_string(index=False)}")
cfg = settings.load("/lakehouse/default/Files/config")
raw = transform.add_gap_ahead(read("fact_lap"))
raw = raw[raw.year.isin([2023, 2024])].reset_index(drop=True)
g = {"fact_lap": raw, "fact_stint": read("fact_stint")}

for same_lap in (False, True):
    wear = {**cfg["wear"], "same_lap": same_lap}
    laps = transform.add_target(raw, wear)
    d = laps[laps.is_model_row]
    a, b = d[d.year == 2023], d[d.year == 2024]
    rows = [(n, model.error(c().fit(a), b)) for n, c in model.SIMPLE.items()]
    rows += [(f"steady_rate, prior {p}", model.error(model.SteadyRate(p).fit(a), b)) for p in (1, 8, 20)]
    best = min(e for _, e in rows)
    for on_rate in (False, True):
        for leaves in (7, 31):
            for few in (300, 1000):
                m = model.WearModel(on_rate=on_rate, num_leaves=leaves, min_child_samples=few, n_estimators=200)
                m.cats = {c: sorted(a[c].dropna().unique()) for c in model.CAT}
                m.rate = model.SteadyRate().fit(a)
                import lightgbm as lgb
                est = lgb.LGBMRegressor(**m.params).fit(m._x(a), a.wear_loss_s - m._base(a))
                for trees in (20, 60, 200):
                    e = float(np.abs(m._base(b) + est.predict(m._x(b), num_iteration=trees) - b.wear_loss_s).mean())
                    rows.append((f"lightgbm on_rate={on_rate} leaves={leaves} min={few} trees={trees}", e))
    t = pd.DataFrame(rows, columns=["rule", "mae_2024"])
    t["vs_best_simple"] = 1 - t.mae_2024 / best
    show(f"same_lap={same_lap}: rows {len(a)} / {len(b)}, target spread {b.wear_loss_s.std():.3f}", pd.concat([t.head(8), t[8:].nsmallest(6, "mae_2024")]))

show("tyre pace", strategy.tyre_pace(laps))
for y in (2023, 2024):
    print("traffic cost, seconds (under 1 s, 1 to 2 s behind)", y, np.round(transform.pace_effects(laps[laps.year == y])[3][-2:], 3))
name, rule = model.simple_champion(laps, cfg["model"])
scale, tried = strategy.calibrate({**g, "fact_lap": laps}, rule, cfg["strategy"], cfg["wear"])
show(f"stop counts with {name}: chosen wear scale {scale}", tried)
