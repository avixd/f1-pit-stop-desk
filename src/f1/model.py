"""Tyre wear model, compared with the best of several simple rules."""
import numpy as np
import pandas as pd

CAT = ["compound", "circuit_short_name", "team_name"]
NUM = ["laps_since_ref", "tyre_age", "track_temperature", "lap_number"]
FEATURES = CAT + NUM


class Baseline:
    """One wear rate per tyre and circuit, falling back to tyre, then overall."""

    @staticmethod
    def _slope(g):
        x = g.laps_since_ref
        return float((x * g.wear_loss_s).sum() / (x * x).sum())

    def fit(self, d):
        self.all = self._slope(d)
        self.tyre = {k: self._slope(g) for k, g in d.groupby("compound")}
        self.both = {k: self._slope(g) for k, g in d.groupby(["compound", "circuit_short_name"]) if len(g) >= 50}
        return self

    def predict(self, d):
        rate = [self.both.get((c, k), self.tyre.get(c, self.all)) for c, k in zip(d.compound, d.circuit_short_name)]
        return np.array(rate) * d.laps_since_ref.to_numpy(float)


class Constant:
    def fit(self, d):
        self.value = float(d.wear_loss_s.median())
        return self

    def predict(self, d):
        return np.full(len(d), self.value)


class Line:
    def fit(self, d):
        self.line = np.polyfit(d.laps_since_ref, d.wear_loss_s, 1)
        return self

    def predict(self, d):
        return np.polyval(self.line, d.laps_since_ref.to_numpy(float))


class TyreRate(Baseline):
    """One wear rate per tyre."""

    def fit(self, d):
        super().fit(d)
        self.both = {}
        return self


class SteadyRate(Baseline):
    """Tyre rate, moved towards each circuit's own rate only as far as the evidence allows.

    One race says little about the next year's, so a circuit's rate counts as `races` out of
    `races + prior`. Rates are kept above zero, because tyres don't get faster with use.
    """

    def __init__(self, prior=3.0):
        self.prior = prior

    def fit(self, d):
        super().fit(d)
        ratio = {}
        for k, g in d.groupby("circuit_short_name"):
            x = g.laps_since_ref.to_numpy(float)
            expected = np.array([self.tyre[c] for c in g.compound]) * x
            w = g.session_key.nunique() / (g.session_key.nunique() + self.prior)
            ratio[k] = 1 + w * ((expected @ g.wear_loss_s) / (expected @ expected) - 1)
        self.both = {(c, k): max(.005, r * v) for k, r in ratio.items() for c, v in self.tyre.items()}
        return self


SIMPLE = {"constant": Constant, "one_line": Line, "tyre_rate": TyreRate, "tyre_circuit_rate": Baseline, "steady_rate": SteadyRate}


class WearModel:
    """LightGBM on what the steady circuit rate leaves over."""

    def __init__(self, on_rate=True, **params):
        self.on_rate = on_rate
        self.params = {**dict(objective="huber", alpha=1.0, learning_rate=.05, num_leaves=15, min_child_samples=300, subsample=.8, subsample_freq=1,
                              colsample_bytree=.8, reg_lambda=10.0, random_state=7, verbose=-1, n_jobs=2, monotone_constraints=[0, 0, 0, 1, 0, 0, 0]), **params}

    def _x(self, d):
        x = d[FEATURES].copy()
        for c in CAT:  # unseen circuits or teams become missing
            x[c] = pd.Categorical(x[c], categories=self.cats[c])
        return x.astype({c: float for c in NUM})

    def _base(self, d):
        return self.rate.predict(d) if self.on_rate else 0.0

    def fit(self, d):
        import lightgbm as lgb
        self.cats = {c: sorted(d[c].dropna().unique()) for c in CAT}
        years = sorted(d.year.unique())
        self.trees = 100
        if len(years) > 1:
            # Pick tree count on the last training season, so later seasons stay untouched.
            a, b = d[d.year < years[-1]], d[d.year == years[-1]]
            self.rate = SteadyRate().fit(a)
            probe = lgb.LGBMRegressor(n_estimators=2000, **self.params)
            probe.fit(self._x(a), a.wear_loss_s - self._base(a), eval_set=[(self._x(b), b.wear_loss_s - self._base(b))], eval_metric="l1",
                      callbacks=[lgb.early_stopping(50, verbose=False)])
            self.trees = max(1, probe.best_iteration_ or 100)
        self.rate = SteadyRate().fit(d)
        self.est = lgb.LGBMRegressor(n_estimators=self.trees, **self.params).fit(self._x(d), d.wear_loss_s - self._base(d))
        return self

    def predict(self, d):
        return self._base(d) + self.est.predict(self._x(d))

    def state(self):
        """Everything besides the trees that is needed to rebuild the model, ready for JSON."""
        r = self.rate
        return {"cats": self.cats, "on_rate": self.on_rate, "all": r.all, "tyre": r.tyre, "both": [[c, k, v] for (c, k), v in r.both.items()]}


def restore(est, state):
    """Rebuild a WearModel from a registered LightGBM model and its saved state."""
    m = WearModel(on_rate=state["on_rate"])
    m.est, m.cats, m.rate = est, state["cats"], SteadyRate()
    m.rate.all, m.rate.tyre, m.rate.both = state["all"], state["tyre"], {(c, k): v for c, k, v in state["both"]}
    return m


def error(rule, d):
    return float(np.abs(rule.predict(d) - d.wear_loss_s).mean())


def simple_champion(laps, cfg):
    """The simple rule to fall back on: best on the last training season, then refitted on all of them."""
    d = laps[laps.is_model_row & laps.year.isin(cfg["train_seasons"])]
    last = max(cfg["train_seasons"])
    a, b = d[d.year < last], d[d.year == last]
    name = min(SIMPLE, key=lambda n: error(SIMPLE[n]().fit(a), b)) if len(a) and len(b) else "tyre_rate"
    return name, SIMPLE[name]().fit(d)


def train_and_compare(laps, cfg):
    """Fit on the training seasons only, then score every split.

    The opponent on each split is whichever simple rule did best there, chosen with
    hindsight. That is deliberately hard: a weak opponent makes any model look good.
    """
    tr_y, va_y, te_y = cfg["train_seasons"], cfg["valid_seasons"], cfg["test_seasons"]
    if set(tr_y) & set(va_y + te_y):
        raise ValueError("Leakage: a season is in both training and evaluation")
    d = laps[laps.is_model_row]
    tr = d[d.year.isin(tr_y)]
    rules, wear, out = {n: c().fit(tr) for n, c in SIMPLE.items()}, WearModel(**cfg.get("lightgbm", {})).fit(tr), []
    for name, years in (("train", tr_y), ("valid", va_y), ("test", te_y)):
        e = d[d.year.isin(years)]
        if len(e):
            errors = {n: error(r, e) for n, r in rules.items()}
            best = min(errors, key=errors.get)
            m = error(wear, e)
            out.append((name, ",".join(map(str, years)), len(e), best, errors[best], m, 1 - m / errors[best]))
    met = pd.DataFrame(out, columns=["split", "seasons", "rows", "best_simple_rule", "baseline_mae_s", "model_mae_s", "improvement"])
    v = met[met.split == "valid"]
    # No validation data means no evidence, so the model doesn't pass.
    passed = bool(len(v) and v.improvement.iloc[0] >= cfg["pass_mark"])
    return simple_champion(laps, cfg)[1], wear, met, passed


def drift(laps, model):
    """Mean error by season and circuit, for the model health screen."""
    d = laps[laps.is_model_row].copy()
    d["err"] = np.abs(model.predict(d) - d.wear_loss_s)
    return d.groupby(["year", "circuit_short_name"]).err.agg(mae_s="mean", rows="size").reset_index()
