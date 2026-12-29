"""Replay one past race's car readings as if they were live. Every event is labelled as a replay.

The order of work is: timeline -> inject -> play -> health. Nothing here needs Fabric, so it is all tested outside it.
Faults are added on purpose and recorded, because a feed check that has never seen a fault proves nothing.
"""
import json, time
from datetime import datetime, timedelta, timezone
import numpy as np
import pandas as pd

SENSORS = ["speed", "rpm", "n_gear", "throttle", "brake", "drs"]


def fetch(api, session_key, drivers):
    """One request per car: a whole race for every car in one call would be too large."""
    return {int(d): api.get("car_data", session_key=int(session_key), driver_number=int(d)) for d in drivers}


def timeline(readings, start, end):
    """All cars' readings in time order, each car numbered 1, 2, 3... so a missing reading can be noticed later."""
    df = pd.DataFrame([r for rows in readings.values() for r in rows])
    df["event_time"] = pd.to_datetime(df.date, format="ISO8601", utc=True)
    df = df[df.event_time.between(pd.Timestamp(start), pd.Timestamp(end))]
    df = df.drop_duplicates(["driver_number", "event_time"]).sort_values(["event_time", "driver_number"], kind="stable")
    if df.empty:
        raise ValueError("No readings between the start and end given")
    df["seq"] = df.groupby("driver_number").cumcount() + 1
    return df[["session_key", "driver_number", "seq", "event_time", *SENSORS]].reset_index(drop=True)


def inject(events, cfg, speed, seed=1):
    """Plan when to send each event, with faults. Returns the plan and a ledger of exactly what was done.

    Shares are of all events. The silent car stops sending for a while, as a failed radio would.
    """
    if speed <= 0:
        raise ValueError("speed must be above 0")
    rng, n = np.random.default_rng(seed), len(events)
    start = events.event_time.iloc[0]
    plan = events.assign(due_s=(events.event_time - start).dt.total_seconds() / speed, fault="")
    ends = events.groupby("driver_number").seq.agg(["min", "max"])
    # A car's first and last readings are never dropped: with nothing on one side, no check could see the gap.
    edge = plan.seq.eq(plan.driver_number.map(ends["min"])) | plan.seq.eq(plan.driver_number.map(ends["max"]))

    silent_car = int(rng.choice(sorted(events.driver_number.unique())))
    begin = start + (events.event_time.iloc[-1] - start) * 0.4
    until = begin + timedelta(seconds=cfg["silent_s"])
    silent = plan.driver_number.eq(silent_car) & plan.event_time.between(begin, until) & ~edge
    free = np.flatnonzero((~silent & ~edge).to_numpy())
    size = {k: int(round(n * cfg[k])) for k in ("drop_share", "late_share", "duplicate_share")}
    picked = rng.choice(free, sum(size.values()), replace=False)
    drop, late, twice = np.split(picked, np.cumsum(list(size.values()))[:-1])
    plan.loc[late, "fault"] = "late"
    plan["send_s"] = plan.due_s
    plan.loc[late, "send_s"] += cfg["late_s"]
    copies = plan.loc[twice].assign(fault="duplicate", send_s=lambda d: d.send_s + cfg["duplicate_after_s"])
    keep = ~silent.to_numpy()
    keep[drop] = False
    out = pd.concat([plan[keep], copies]).sort_values("send_s", kind="stable").reset_index(drop=True)
    ledger = dict(events=n, sent=len(out), unique=int(keep.sum()), dropped=len(drop), silent=int(silent.sum()), missing=len(drop) + int(silent.sum()),
                  late=len(late), duplicates=len(twice), silent_car=silent_car, speed=speed)
    return out, ledger


def play(plan, send, run, tick_s=0.2, clock=time.monotonic, sleep=time.sleep, now=lambda: datetime.now(timezone.utc)):
    """Send each event when it is due. Reports how far behind the sender fell, so its own delay isn't blamed on Fabric."""
    began, wall, behind = clock(), now(), 0.0
    rows, i = plan.to_dict("records"), 0
    while i < len(rows):
        elapsed = clock() - began
        while i < len(rows) and rows[i]["send_s"] <= elapsed:
            r = rows[i]
            behind = max(behind, elapsed - r["send_s"])
            send(str(r["driver_number"]), json.dumps({
                "run_id": run, "is_replay": True, "session_key": int(r["session_key"]), "driver_number": int(r["driver_number"]), "seq": int(r["seq"]),
                "event_time": r["event_time"].isoformat(), "due_at": (wall + timedelta(seconds=r["due_s"])).isoformat(), "sent_at": now().isoformat(),
                **{s: None if pd.isna(r[s]) else int(r[s]) for s in SENSORS}}))
            i += 1
        if i < len(rows):
            sleep(min(tick_s, max(0.0, rows[i]["send_s"] - (clock() - began))))
    took = clock() - began
    return dict(sent=len(rows), seconds=round(took, 1), per_second=round(len(rows) / took, 1) if took else None, most_behind_s=round(behind, 2))


def health(raw, late_after_s, silent_after_s):
    """What the feed check should find. The KQL function feed_health() must agree with this, car by car."""
    d = raw.copy()
    for c in ("event_time", "due_at", "sent_at"):
        d[c] = pd.to_datetime(d[c], format="ISO8601", utc=True)
    d["delay_s"] = (d.sent_at - d.due_at).dt.total_seconds()
    # The earliest copy is the real reading; anything after it is a repeat.
    first = d.sort_values("sent_at", kind="stable").drop_duplicates(["run_id", "driver_number", "seq"])
    gap = first.sort_values("event_time").groupby("driver_number").event_time.diff().dt.total_seconds()
    g = first.assign(gap_s=gap, late=first.delay_s > late_after_s).groupby("driver_number")
    out = pd.DataFrame({"received": d.groupby("driver_number").size(), "unique": g.size(), "late": g.late.sum(), "longest_gap_s": g.gap_s.max().round(3)})
    out["duplicates"] = out.received - out.unique
    out["missing"] = g.seq.max() - g.seq.min() + 1 - out.unique
    out["went_silent"] = out.longest_gap_s > silent_after_s
    return out.reset_index()


def reconcile(found, ledger):
    """Compare what the feed check found with the faults that were planted. True means every one was counted."""
    pairs = {"received": "sent", "unique": "unique", "late": "late", "duplicates": "duplicates", "missing": "missing"}
    rows = [dict(check=k, planted=ledger[v], found=int(found[k].sum())) for k, v in pairs.items()]
    rows.append(dict(check="silent car", planted=ledger["silent_car"], found=int(found.loc[found.longest_gap_s.idxmax(), "driver_number"])))
    return pd.DataFrame(rows).assign(passed=lambda d: d.planted == d.found)


def summary(run, ledger, sent, delay, arrived, refused, result, agrees, race_minutes):
    """One row for ops_replay_run."""
    return {"run_id": run, **ledger, **{f"send_{k}": v for k, v in sent.items()}, **{f"delay_{k}": v for k, v in delay.items()}, "arrived": arrived, "refused": refused,
            "checks_passed": int(result.passed.sum()), "checks": len(result), "agrees": bool(agrees), "race_minutes": race_minutes, "finished_at": datetime.now(timezone.utc)}


def kafka_settings(connection):
    """Producer settings for the Eventstream address. The key stays in memory: never print or save what this returns."""
    return {"bootstrap.servers": f"{connection['fullyQualifiedNamespace']}:9093", "security.protocol": "SASL_SSL", "sasl.mechanism": "PLAIN",
            "sasl.username": "$ConnectionString", "sasl.password": connection["accessKeys"]["primaryConnectionString"],
            "acks": "all", "linger.ms": 50, "client.id": "f1-replay"}
