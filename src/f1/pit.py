"""Will this driver change tyres within the next three laps?

One row is one driver at the end of one lap. Every input was known at that moment: stops by
other cars are matched by clock time, because a car behind finishes the same lap later.
Unlike a recommended plan, each prediction can be checked against what happened.
"""
import numpy as np
import pandas as pd
from .transform import DRY

# Track temperature and share of race done were tried and left out: they nearly identify each race,
# so the model memorised races instead of learning when teams stop. See tools/pit_trial.py.
KEYS = ["session_key", "driver_number"]
CAT = ["compound"]
NUM = ["tyre_age", "stint_lap", "laps_left", "stops_made", "one_tyre_so_far", "is_neutral", "is_wet",
       "position", "gap_ahead_s", "gap_behind_s", "pace_drop_s", "recent_stops", "share_more_stops", "teammate_stopped", "rival_stopped", "age_vs_others"]
FEATURES = CAT + NUM
RECENT, RIVAL = 270, 120  # seconds: about three laps, and just over one lap


def _race(r):
    """Inputs that compare one car with the others in the same race."""
    r = r.sort_values(["driver_number", "lap_number"]).reset_index(drop=True)
    by = r.groupby("driver_number")
    # A lap ends when the driver's next one starts. The last lap has only its own duration.
    end = by.date_start.shift(-1).fillna(r.date_start + pd.to_timedelta(r.lap_duration, unit="s"))
    now = (end - r.date_start.min()).dt.total_seconds().to_numpy(float)
    names, me = np.unique(r.driver_number, return_inverse=True)
    team = r.groupby("driver_number").team_name.first().reindex(names).to_numpy()
    stops = np.flatnonzero(r.is_pit_in_lap & np.isfinite(now))
    ago, who = now[:, None] - now[stops][None, :], me[stops]
    done = np.column_stack([((ago >= 0) & (who == i)[None, :]).sum(1) for i in range(len(names))])
    fresh = lambda secs: np.column_stack([((ago >= 0) & (ago < secs) & (who == i)[None, :]).any(1) for i in range(len(names))])
    recent, just = fresh(RECENT), fresh(RIVAL)
    row = np.arange(len(r))
    other = np.arange(len(names))[None, :] != me[:, None]
    r["recent_stops"] = (recent & other).sum(1)
    r["share_more_stops"] = ((done > done[row, me][:, None]) & other).sum(1) / max(1, len(names) - 1)
    r["teammate_stopped"] = (recent & other & (team[None, :] == team[me][:, None])).any(1)
    r["position"] = r.groupby("lap_number").date_start.rank(method="first")
    # The cars directly ahead and behind at the start of this lap.
    at = {(l, p): i for l, p, i in zip(r.lap_number, r.position, me)}
    near = [[at.get((l, p + s)) for s in (-1, 1)] for l, p in zip(r.lap_number, r.position)]
    r["rival_stopped"] = [any(just[i, j] for j in js if j is not None) for i, js in enumerate(near)]
    r["gap_behind_s"] = -r.sort_values("date_start").date_start.diff(-1).dt.total_seconds()
    # This tyre's age against the age at which rivals on the same tyre have already stopped in this race.
    age, tyre = r.tyre_age.to_numpy(float), r.compound.to_numpy()
    seen = np.where((ago >= 0) & (who[None, :] != me[:, None]) & (tyre[stops][None, :] == tyre[:, None]), age[stops][None, :], np.nan)
    r["age_vs_others"] = age - pd.DataFrame(seen).median(axis=1).to_numpy()
    unknown = ~np.isfinite(now)
    r[["recent_stops", "share_more_stops", "teammate_stopped", "rival_stopped"]] = r[["recent_stops", "share_more_stops", "teammate_stopped", "rival_stopped"]].astype(float)
    r.loc[unknown, ["recent_stops", "share_more_stops", "teammate_stopped", "rival_stopped"]] = np.nan
    return r


def examples(laps, horizon=3):
    """One row per driver and lap, with the inputs and `stopped`: a tyre change at the end of any of the next `horizon` laps."""
    # Without every stint, a stop could be missed and labelled as "no stop". Leave those drivers out.
    whole = laps.lap_end.notna().groupby([laps.session_key, laps.driver_number]).transform("all")
    d = pd.concat([_race(r) for _, r in laps[whole].groupby("session_key")], ignore_index=True)
    by = d.groupby(KEYS)
    d["stopped"] = False
    stop_lap = d.lap_number.where(d.is_pit_in_lap)
    following = stop_lap.groupby([d.session_key, d.driver_number]).transform(lambda x: x.shift(-1).bfill())
    d["stopped"] = (following - d.lap_number) <= horizon
    d["laps_left"] = d.total_laps - d.lap_number
    d["stops_made"] = by.is_pit_in_lap.cumsum() - d.is_pit_in_lap
    # The rules need two different dry tyres, unless the race is wet.
    codes = d.compound.map({c: 1 << i for i, c in enumerate(DRY)}).fillna(8).astype(int)
    first = codes.groupby([d.session_key, d.driver_number]).transform("first")
    d["one_tyre_so_far"] = (codes == first).groupby([d.session_key, d.driver_number]).cummin()
    d["is_wet"] = pd.to_numeric(d.rainfall).fillna(0) > 0
    # Pace now against this stint's early laps: the driver's own laps only, none from the future.
    stint = d.groupby(KEYS + ["stint_number"])
    early = d.lap_duration.where(d.stint_lap.between(2, 4)).groupby([d.session_key, d.driver_number, d.stint_number]).transform("median")
    late = stint.lap_duration.rolling(3, min_periods=1).median().reset_index(level=[0, 1, 2], drop=True)
    d["pace_drop_s"] = (late - early).where(d.stint_lap > 4).clip(-10, 10)
    # A car already coming in, or a race with too few laps left to look ahead, has no question to answer.
    d = d[~d.is_pit_in_lap & (d.laps_left >= horizon)]
    return d[KEYS + ["year", "lap_number", "circuit_short_name"] + FEATURES + ["stopped"]].astype({c: float for c in NUM}).reset_index(drop=True)


class Rate:
    """How often drivers stopped in the same situation, pulled towards the overall rate when examples are few."""

    def __init__(self, *by, prior=50):
        self.by, self.prior = list(by), prior

    def _bands(self, d):
        b = pd.DataFrame({"compound": d.compound, "is_neutral": d.is_neutral, "one_tyre_so_far": d.one_tyre_so_far,
                          "age": (d.tyre_age // 3).clip(0, 15), "left": (d.laps_left // 6).clip(0, 8)})
        return b[self.by]

    def fit(self, d):
        self.all = float(d.stopped.mean())
        if self.by:
            t = d.stopped.groupby([v for _, v in self._bands(d).items()]).agg(["sum", "size"])
            self.table = ((t["sum"] + self.prior * self.all) / (t["size"] + self.prior)).rename("p").rename_axis(self.by).reset_index()
        return self

    def predict(self, d):
        if not self.by:
            return np.full(len(d), self.all)
        return self._bands(d).merge(self.table, on=self.by, how="left").p.fillna(self.all).to_numpy()


class Logistic:
    """Logistic regression on tyre, tyre age, laps left, safety car and the two-tyre rule."""

    def _x(self, d):
        a, left = d.tyre_age / 20, d.laps_left / 30
        return np.column_stack([a, a ** 2, left, left ** 2, a * left, d.is_neutral, d.one_tyre_so_far, d.one_tyre_so_far * left]
                               + [(d.compound == c) * v for c in ("SOFT", "HARD") for v in (1.0, a)])

    def fit(self, d):
        from sklearn.linear_model import LogisticRegression
        self.est = LogisticRegression(max_iter=2000).fit(self._x(d), d.stopped)
        return self

    def predict(self, d):
        return self.est.predict_proba(self._x(d))[:, 1]


SIMPLE = {"constant": Rate, "tyre_age": lambda: Rate("compound", "age"), "tyre_age_safety_car": lambda: Rate("compound", "age", "is_neutral"),
          "age_and_laps_left": lambda: Rate("age", "left", "is_neutral", "one_tyre_so_far"), "logistic": Logistic}


class PitModel:
    """LightGBM classifier on every input."""

    def __init__(self, **params):
        self.params = {**dict(objective="binary", learning_rate=.03, num_leaves=15, min_child_samples=200, subsample=.8, subsample_freq=1,
                              colsample_bytree=.8, reg_lambda=10.0, random_state=7, verbose=-1, n_jobs=2), **params}

    @staticmethod
    def x(d):
        x = d[FEATURES].copy()
        x["compound"] = pd.Categorical(x.compound, categories=DRY + ["INTERMEDIATE", "WET"])
        return x

    def fit(self, d):
        import lightgbm as lgb
        years, self.trees = sorted(d.year.unique()), 150
        if len(years) > 1:  # pick the tree count on the last training season, so later seasons stay untouched
            a, b = d[d.year < years[-1]], d[d.year == years[-1]]
            probe = lgb.LGBMClassifier(n_estimators=2000, **self.params)
            probe.fit(self.x(a), a.stopped, eval_set=[(self.x(b), b.stopped)], callbacks=[lgb.early_stopping(50, verbose=False)])
            self.trees = max(1, probe.best_iteration_ or 150)
        self.est = lgb.LGBMClassifier(n_estimators=self.trees, **self.params).fit(self.x(d), d.stopped)
        return self

    def predict(self, d):
        return self.est.predict_proba(self.x(d))[:, 1]


def log_loss(p, y):
    """Average penalty for a probability; confident mistakes cost most. Lower is better."""
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return float(-np.where(y, np.log(p), np.log(1 - p)).mean())


def precision(p, y):
    """Average precision: 1 is perfect ranking; guessing scores the share of rows with a stop."""
    from sklearn.metrics import average_precision_score
    return float(average_precision_score(y, p))


def simple_champion(d, cfg):
    """The simple rule to fall back on: best on the last training season, then refitted on all of them."""
    d, last = d[d.year.isin(cfg["train_seasons"])], max(cfg["train_seasons"])
    a, b = d[d.year < last], d[d.year == last]
    name = min(SIMPLE, key=lambda n: log_loss(SIMPLE[n]().fit(a).predict(b), b.stopped)) if len(a) and len(b) else "tyre_age"
    return name, SIMPLE[name]().fit(d)


def train_and_compare(d, cfg):
    """Fit on the training seasons only. The opponent on each split is the best simple rule there, chosen with hindsight."""
    seasons = {"train": cfg["train_seasons"], "valid": cfg["valid_seasons"], "test": cfg["test_seasons"]}
    if set(seasons["train"]) & set(seasons["valid"] + seasons["test"]):
        raise ValueError("Leakage: a season is in both training and evaluation")
    tr = d[d.year.isin(seasons["train"])]
    rules, pit, out = {n: c().fit(tr) for n, c in SIMPLE.items()}, PitModel(**cfg["pit"]["lightgbm"]).fit(tr), []
    for split, years in seasons.items():
        e = d[d.year.isin(years)]
        if len(e):
            loss = {n: log_loss(r.predict(e), e.stopped) for n, r in rules.items()}
            best, p = min(loss, key=loss.get), pit.predict(e)
            mine = log_loss(p, e.stopped)
            out.append((split, ",".join(map(str, years)), len(e), float(e.stopped.mean()), best, loss[best], mine, 1 - mine / loss[best],
                        precision(rules[best].predict(e), e.stopped), precision(p, e.stopped)))
    met = pd.DataFrame(out, columns=["split", "seasons", "rows", "stop_share", "best_simple_rule", "baseline_log_loss", "model_log_loss", "improvement",
                                     "baseline_precision", "model_precision"])
    v = met[met.split == "valid"]
    return pit, met, bool(len(v) and v.improvement.iloc[0] >= cfg["pit"]["pass_mark"])


def calibration(p, y, bands=(0, .05, .1, .2, .3, .5, 1.01)):
    """Predicted against actual stop rate, by band of predicted probability."""
    t = pd.DataFrame({"band": pd.cut(p, bands, right=False).astype(str), "p": p, "y": np.asarray(y, float)})
    return t.groupby("band").agg(rows=("y", "size"), predicted=("p", "mean"), actual=("y", "mean")).reset_index().sort_values("predicted")
