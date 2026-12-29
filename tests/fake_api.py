"""Simulated OpenF1 responses with a KNOWN wear pattern. Not real race data."""
from datetime import datetime, timedelta, timezone
import numpy as np

RATE = {"SOFT": .11, "MEDIUM": .06, "HARD": .03}
OFF = {"SOFT": -.6, "MEDIUM": 0, "HARD": .5}
CIRC = {"Alpha": (1.0, 50), "Bravo": (1.6, 55), "Charlie": (.6, 60)}
LOSS = 21.0
TRAFFIC = .5  # seconds lost on a lap started within a second of the car ahead
GRIP = 1.0  # seconds gained over a race as the track improves; the code is never told this


class Fake:
    def __init__(self, seasons=(2023, 2024, 2025, 2026), drivers=16):
        self.db, self.calls, r = {}, [], np.random.default_rng(1)
        key = 9000
        for y in seasons:
            for ci, (circ, (sev, n)) in enumerate(CIRC.items()):
                key += 1
                t0 = datetime(y, 4 + ci, 5, 14, tzinfo=timezone.utc)
                temp = 25 + 10 * ci
                ses = dict(session_key=key, meeting_key=key, year=y, session_name="Race", circuit_short_name=circ, country_name="X",
                           date_start=t0.isoformat(), date_end=(t0 + timedelta(hours=2)).isoformat())
                self.db.setdefault(("sessions", y), []).append(ses)
                T = {e: [] for e in ("drivers", "laps", "stints", "pit", "weather", "race_control", "session_result")}
                for i in range(0, 130, 1):
                    T["weather"].append(dict(session_key=key, date=(t0 + timedelta(minutes=i)).isoformat(), track_temperature=temp + r.normal(0, .5), air_temperature=20, rainfall=0))
                sc = t0 + timedelta(minutes=30)
                T["race_control"] += [dict(session_key=key, date=sc.isoformat(), flag=None, scope=None, message="SAFETY CAR DEPLOYED"),
                                      dict(session_key=key, date=(sc + timedelta(minutes=6)).isoformat(), flag=None, scope=None, message="SAFETY CAR IN THIS LAP")]
                shock = r.normal(0, .3, n + 1)  # hits every car on that lap
                for d in range(1, drivers + 1):
                    T["drivers"].append(dict(session_key=key, driver_number=d, full_name=f"Driver {d}", name_acronym=f"D{d}", team_name=f"Team {d % 8}"))
                    T["session_result"].append(dict(session_key=key, driver_number=d, position=d, number_of_laps=n, dnf=False, dns=False, dsq=False))
                    T["pit"].append(dict(session_key=key, driver_number=d, lap_number=0, pit_duration=LOSS))
                    cut = int(r.integers(n // 3, 2 * n // 3))
                    a, b = r.choice(["SOFT", "MEDIUM", "HARD"], 2, replace=False)
                    plan, t = [(a, 1, cut), (b, cut + 1, n)], t0 + timedelta(seconds=.8 * d)
                    for si, (c, lo, hi) in enumerate(plan, 1):
                        T["stints"].append(dict(session_key=key, driver_number=d, stint_number=si, lap_start=lo, lap_end=hi, compound=c, tyre_age_at_start=0))
                        for lap in range(lo, hi + 1):
                            age = lap - lo
                            fuel = ((75 if y == 2026 else 110) * .03 + GRIP) * (lap - 1) / n
                            wear = RATE[c] * sev * (1 + (temp - 35) * .02) * (age + .03 * age ** 2)
                            s = 90 + .1 * d + OFF[c] - fuel + wear + shock[lap] + r.normal(0, .15)
                            out = si > 1 and lap == lo
                            s += LOSS * .3 if (lap == hi and hi < n) else 0
                            s += LOSS * .7 if out else 0
                            if sc <= t <= sc + timedelta(minutes=6):
                                s += 35
                            T["laps"].append(dict(session_key=key, driver_number=d, lap_number=lap, date_start=t.isoformat(), lap_duration=round(s, 3), is_pit_out_lap=out))
                            t += timedelta(seconds=s)
                last = None
                for x in sorted(T["laps"], key=lambda q: q["date_start"]):
                    now = datetime.fromisoformat(x["date_start"])
                    if last and (now - last).total_seconds() < 1:
                        x["lap_duration"] = round(x["lap_duration"] + TRAFFIC, 3)
                    last = now
                for e, rows in T.items():
                    self.db[(e, key)] = rows

    def get(self, endpoint, **p):
        self.calls.append((endpoint, p))
        return self.db.get((endpoint, p.get("session_key", p.get("year"))), [])
