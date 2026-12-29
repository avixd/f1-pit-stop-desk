"""Pit strategy search. All gains are model estimates, never observed outcomes."""
import itertools
import numpy as np
import pandas as pd
from .transform import DRY, add_target, pace_effects


def pit_loss(laps, default=22.0, quantiles=(.25, .75)):
    """Seconds lost per stop as ({circuit: (low, median, high)}, the same for all circuits).

    Uses green-flag in and out laps against the driver's median clean lap.
    """
    keys = ["session_key", "driver_number"]
    med = laps[laps.is_clean].groupby(keys).lap_duration.median().rename("med")
    # Dry tyres on both sides of the stop: rain changes lap times far more than a stop does.
    dry = ~laps.is_neutral & laps.compound.isin(DRY) & ~(pd.to_numeric(laps.rainfall).fillna(0) > 0)
    i = laps[laps.is_pit_in_lap & dry][keys + ["lap_number", "circuit_short_name", "lap_duration"]]
    o = laps[laps.is_pit_out_lap & dry][keys + ["lap_number", "lap_duration"]].copy()
    o["lap_number"] -= 1
    m = i.merge(o, on=keys + ["lap_number"], suffixes=("", "_out")).merge(med, left_on=keys, right_index=True)
    m["loss"] = m.lap_duration + m.lap_duration_out - 2 * m.med
    m = m[m.loss.between(10, 60)]  # outside this it was a penalty, damage or a bad record
    band = lambda x: tuple(float(x.quantile(q)) for q in (quantiles[0], .5, quantiles[1]))
    by = {k: band(x) for k, x in m.groupby("circuit_short_name").loss if len(x) >= 5}
    return by, band(m.loss) if len(m) else (default - 2, default, default + 2)


def tyre_pace(laps):
    """Fresh-tyre pace and wear by tyre, with standard errors. See transform.pace_effects."""
    table = pace_effects(laps)[0]
    if table is None:
        table = pd.DataFrame({"compound": DRY, "fresh_pace_s": 0.0, "fresh_pace_se": np.nan, "wear_s_per_lap": np.nan, "wear_se": np.nan, "races": 0})
    return table


def max_stint(stints, q=.95):
    """Longest plausible stint per tyre, so the search never extrapolates far."""
    return stints[stints.compound.isin(DRY)].groupby("compound").stint_length.quantile(q).astype(int).to_dict()


class Planner:
    """Finds the fastest dry-race plan for one team at one race.

    run[c][i, j] is the time tyre c loses if fitted after lap i and used to lap j,
    so any plan is a sum of table lookups. All two-stop plans are compared at once
    with array arithmetic instead of a loop over every pair of pit laps.
    """

    def __init__(self, model, circuit, team, temp, total_laps, loss, offsets, caps, ref_age, min_stint=6, fuel_shift=0.0, wear_scale=1.0):
        """fuel_shift: extra seconds per lap of tyre age if the race-long gain were different.
        wear_scale: multiplies predicted wear; see calibrate()."""
        n, self.n, self.loss, self.run, self.legal = total_laps, total_laps, loss, {}, {}
        start, lap = np.triu_indices(n)  # every (stint start, lap) pair, counted from zero
        g = pd.DataFrame({"tyre_age": lap - start, "lap_number": lap + 1})
        g["laps_since_ref"], g["circuit_short_name"], g["team_name"], g["track_temperature"] = g.tyre_age - ref_age, circuit, team, temp
        length = np.arange(n + 1)[None, :] - np.arange(n + 1)[:, None]
        for c in DRY:
            # Wear can't be negative on fresh tyres; the offset is the tyre's basic pace.
            s = np.where(g.laps_since_ref > 0, wear_scale * model.predict(g.assign(compound=c)) + fuel_shift * g.laps_since_ref, 0) + offsets.get(c, 0)
            t = np.zeros((n + 1, n + 1))
            t[start, lap + 1] = s
            self.run[c] = t.cumsum(axis=1)
            self.legal[c] = np.where((length >= min_stint) & (length <= min(n, caps.get(c, 0))), self.run[c], np.inf)

    def cost(self, plan):
        """Seconds lost by a plan: [(tyre, first lap, last lap), ...]."""
        return float(sum(self.run[c][a - 1, b] for c, a, b in plan) + self.loss * (len(plan) - 1))

    def best(self, max_stops=2, min_stops=1):
        """(seconds, plan) for the fastest legal plan, or (inf, None)."""
        n, top = self.n, (np.inf, None)
        for stops in range(min_stops, max_stops + 1):
            for cs in itertools.product(DRY, repeat=stops + 1):
                if len(set(cs)) < 2:  # a dry race needs two different compounds
                    continue
                first, last = self.legal[cs[0]][0, :], self.legal[cs[-1]][:, n]
                if stops == 1:
                    total = first + last
                    cuts = (int(total.argmin()),)
                    value = total[cuts]
                elif stops == 2:
                    total = first[:, None] + self.legal[cs[1]] + last[None, :]
                    cuts = tuple(int(x) for x in np.unravel_index(total.argmin(), total.shape))
                    value = total[cuts]
                else:
                    raise ValueError("Only one- and two-stop plans are supported")
                value += self.loss * stops
                if value < top[0]:
                    e = (0, *cuts, n)
                    top = (float(value), [(cs[i], e[i] + 1, e[i + 1]) for i in range(stops + 1)])
        return top


class _Cached:
    """Reuse one set of predictions while only the fuel, pit-loss or pace settings change."""

    def __init__(self, model):
        self.model, self.seen = model, {}

    def predict(self, g):
        c = g.compound.iloc[0]
        if c not in self.seen:
            self.seen[c] = self.model.predict(g)
        return self.seen[c]


def race_rules(cfg, year, circuit, caps):
    """Tyre limits and required stops for one race, from strategy.race_rules in settings."""
    rule = cfg.get("race_rules", {}).get(f"{int(year)} {circuit}", {})
    return {c: min(v, rule.get("max_stint", v)) for c, v in caps.items()}, rule.get("min_stops", 1)


def _drives(g, years):
    """Complete, gap-free, all-dry drives as (session, driver, its laps, plan, race length)."""
    laps, st = g["fact_lap"], g["fact_stint"]
    stints = {k: v.sort_values("lap_start") for k, v in st.groupby(["session_key", "driver_number"])}
    for (sk, dn), h in laps[laps.year.isin(years)].groupby(["session_key", "driver_number"]):
        s = stints.get((sk, dn))
        if s is None:
            continue
        plan, n = [(c, int(a), int(b)) for c, a, b in zip(s.compound, s.lap_start, s.lap_end)], int(h.total_laps.iloc[0])
        whole = plan[0][1] == 1 and plan[-1][2] == n and all(x[2] + 1 == y[1] for x, y in zip(plan, plan[1:]))
        if whole and all(c in DRY for c, _, _ in plan):
            yield sk, dn, h, plan, n


def _context(g, cfg, wear):
    laps = g["fact_lap"]
    loss, loss_all = pit_loss(laps, cfg["default_pit_loss_s"], cfg["pit_loss_quantiles"])
    return dict(loss=loss, loss_all=loss_all, caps=max_stint(g["fact_stint"], cfg["max_stint_quantile"]), ref_age=sum(wear["reference_laps"]) / 2 - 1,
                offsets=tyre_pace(laps).set_index("compound").fresh_pace_s.to_dict(), temps=laps.groupby("session_key").track_temperature.median())


def calibrate(g, model, cfg, wear):
    """How much stronger wear must be than measured for teams' usual stop counts to make sense.

    Teams change tyres before they fail, so lap times rarely show heavy wear and measured
    wear is too low for long stints. This finds the multiplier at which the fastest plan has,
    on average, as many stops as teams really made. Only training seasons are used, and only
    races with no safety car, because a safety car makes a stop cheap.

    It assumes teams are right on average. So the tool can show that one drive was unusual,
    but it can't show that the whole field was wrong. Returns (multiplier, table).
    """
    x, races = _context(g, cfg, wear), {}
    for sk, _, h, plan, n in _drives(g, cfg["calibration_seasons"]):
        races.setdefault(sk, [h.iloc[0], n, [], False])
        races[sk][2].append(len(plan) - 1)
        races[sk][3] |= bool(h.is_neutral.any())
    rows = []
    for sk, (r, n, stops, neutral) in races.items():
        caps, least = race_rules(cfg, r.year, r.circuit_short_name, x["caps"])
        if neutral or len(stops) < 5 or pd.isna(x["temps"][sk]):
            continue
        shared, loss = _Cached(model), x["loss"].get(r.circuit_short_name, x["loss_all"])[1]
        for k in cfg["wear_scales"]:
            _, best = Planner(shared, r.circuit_short_name, None, float(x["temps"][sk]), n, loss, x["offsets"], caps, x["ref_age"],
                              cfg["min_stint"], wear_scale=k).best(cfg["max_stops"], least)
            if best:
                rows.append((k, len(best) - 1, np.minimum(stops, cfg["max_stops"]).mean()))
    t = pd.DataFrame(rows, columns=["wear_scale", "best_stops", "actual_stops"])
    if t.empty:
        return 1.0, t
    t = t.groupby("wear_scale").agg(races=("best_stops", "size"), best_stops=("best_stops", "mean"), actual_stops=("actual_stops", "mean")).reset_index()
    miss = (t.best_stops - t.actual_stops).abs().round(6)
    return float(t[miss == miss.min()].wear_scale.min()), t


def score_races(g, model, cfg, wear, years=None, scale=None):
    """Compare each full-distance, all-dry strategy with the plan the search likes best.

    This is evidence for the model card, not advice: the search failed its stop-count check
    on seasons it wasn't fitted to, so there is no verdict column.

    Returns (strategy table, scenario table). The gain is worked out under 27 combinations
    of race-long gain, pit loss and wear strength; the lowest and highest give its range.
    The model isn't retrained for each gain setting, because that setting adds an exact
    straight-line amount to the wear target.
    """
    laps, x = g["fact_lap"], _context(g, cfg, wear)
    scale = calibrate(g, model, cfg, wear)[0] if scale is None else scale
    margin, spread = cfg["gain_margin_s"], cfg["wear_margin"]
    show = lambda q: " > ".join(f"{c} {a}-{b}" for c, a, b in q)
    rows, grid, cache = [], [], {}
    for sk, dn, h, plan, n in _drives(g, years or sorted(laps.year.unique())):
        r = h.iloc[0]
        if pd.isna(x["temps"][sk]):
            continue
        k = (sk, r.team_name)
        if k not in cache:  # team-mates share a plan, so work it out once
            low, mid, high = x["loss"].get(r.circuit_short_name, x["loss_all"])
            caps, least = race_rules(cfg, r.year, r.circuit_short_name, x["caps"])
            shared = _Cached(model)
            cases = {(f, p, w): Planner(shared, r.circuit_short_name, r.team_name, float(x["temps"][sk]), n, p, x["offsets"], caps, x["ref_age"],
                                        cfg["min_stint"], f / n, scale * w)
                     for f in (-margin, 0.0, margin) for p in (low, mid, high) for w in (1 - spread, 1.0, 1 + spread)}
            main = cases[(0.0, mid, 1.0)]
            value, best = main.best(cfg["max_stops"], least)
            cache[k] = (main, cases, best)
            if best and least == 1:  # every legal one-stop choice, for the app's what-if page
                for a in DRY:
                    for b in DRY:
                        t = main.legal[a][0, :] + main.legal[b][:, n] + mid
                        if a != b:
                            grid += [(sk, r.team_name, a, b, int(i), float(t[i] - value)) for i in np.flatnonzero(np.isfinite(t))]
        main, cases, best = cache[k]
        if best is None:
            continue
        gains = [p.cost(plan) - p.cost(best) for p in cases.values()]
        lo, gain, hi = min(gains), main.cost(plan) - main.cost(best), max(gains)
        rows.append((sk, dn, show(plan), show(best), len(plan) - 1, len(best) - 1, lo, gain, hi, bool(h.is_neutral.any()), scale))
    return (pd.DataFrame(rows, columns=["session_key", "driver_number", "actual_plan", "recommended_plan", "actual_stops", "recommended_stops",
                                        "gain_low_s", "estimated_gain_s", "gain_high_s", "race_had_neutral_laps", "wear_scale"]),
            pd.DataFrame(grid, columns=["session_key", "team_name", "first_tyre", "second_tyre", "pit_lap", "seconds_vs_recommended"]))


def age_laps(n, stints):
    """Total tyre age over a race of n laps split into equal stints: the laps of wear a plan pays for."""
    q, r = divmod(n, stints)
    return r * (q + 1) * q // 2 + (stints - r) * q * (q - 1) // 2


def break_even(g, cfg):
    """How much tyre wear makes one more stop pay for itself, next to the wear measured in that race.

    An extra stop costs the pit loss and removes some laps on old tyres. Break-even wear is the
    first divided by the second. It assumes equal stints and steady wear, on one kind of tyre,
    so it needs no model. Measured wear is likely too low, because teams stop before a tyre fails.
    """
    laps, out = g["fact_lap"], []
    loss, loss_all = pit_loss(laps, cfg["default_pit_loss_s"], cfg["pit_loss_quantiles"])
    for sk, r in laps.groupby("session_key"):
        n, m = int(r.total_laps.iloc[0]), r[r.is_model_row]
        low, mid, high = loss.get(r.circuit_short_name.iloc[0], loss_all)
        # A drying track makes every car faster, which would show up as negative wear. So leave wet races blank.
        wet = r.compound.isin(["INTERMEDIATE", "WET"]).any()
        wear = float((m.laps_since_ref * m.wear_loss_s).sum() / (m.laps_since_ref ** 2).sum()) if len(m) >= 50 and not wet else np.nan
        by = r.groupby("driver_number")
        typical = by.is_pit_in_lap.sum()[by.lap_number.max() >= n - 1].median()  # finishers, including those a lap down
        for stops in (1, 2):
            saved = age_laps(n, stops + 1) - age_laps(n, stops + 2)
            out.append((sk, stops, stops + 1, n, low, mid, high, saved, low / saved, mid / saved, high / saved, wear, len(m), bool(wet), float(typical)))
    return pd.DataFrame(out, columns=["session_key", "from_stops", "to_stops", "race_laps", "pit_loss_low_s", "pit_loss_s", "pit_loss_high_s", "age_laps_saved",
                                      "break_even_low_s", "break_even_s", "break_even_high_s", "measured_wear_s", "laps_measured", "wet_tyres_used", "typical_stops"])


def wear_curves(g, model, ref_laps, temps=(25, 35, 45), max_age=35):
    """Predicted wear by circuit, tyre, temperature and age, for an average team at lap 25."""
    idx = pd.MultiIndex.from_product([sorted(g["fact_lap"].circuit_short_name.unique()), DRY, range(max_age + 1), temps],
                                     names=["circuit_short_name", "compound", "tyre_age", "track_temperature"])
    d = idx.to_frame(index=False)
    d["laps_since_ref"], d["lap_number"], d["team_name"] = d.tyre_age - (sum(ref_laps) / 2 - 1), 25, None
    d["predicted_wear_s"] = np.where(d.laps_since_ref > 0, model.predict(d), 0)
    return d.drop(columns=["team_name", "laps_since_ref", "lap_number"])


def sensitivity(g, cfg, log=print):
    """Change one assumption at a time, retrain, and see whether the conclusions hold."""
    from .model import train_and_compare
    out = []
    for name, change in [("as_configured", {})] + [(k, v) for k, v in cfg["sensitivity"].items() if k != "_note"]:
        wear = {**cfg["wear"], **change}
        laps = add_target(g["fact_lap"], wear)
        _, wearer, met, _ = train_and_compare(laps, cfg["model"])
        plans, _ = score_races({**g, "fact_lap": laps}, wearer, cfg["strategy"], wear, cfg["model"]["valid_seasons"])
        v = met[met.split == "valid"].iloc[0]
        out.append((name, v.model_mae_s, v.improvement, plans.estimated_gain_s.median(),
                    plans.actual_stops.mean(), plans.recommended_stops.mean()))
        log(name, "done")
    return pd.DataFrame(out, columns=["setting", "model_mae_s", "improvement", "median_gain_s", "mean_actual_stops", "mean_recommended_stops"])
