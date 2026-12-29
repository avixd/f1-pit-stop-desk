"""Replay part of a past race through f1_replay, then prove what arrived. Run after tools/deploy_replay.py.

Set SPEED and RACE_MINUTES first. SPEED = 50 sends 50 minutes of racing in one minute.
The sending key is fetched for this run, kept in memory and never printed or saved.
"""
import json, subprocess, sys, time
from datetime import datetime, timedelta, timezone
from pathlib import Path
import pandas as pd
import requests
import notebookutils
import sempy.fabric as fabric

LAKE = "/lakehouse/default/Files"
sys.path.insert(0, f"{LAKE}/lib")
from f1 import client, replay, settings
from f1.lake import save, load

SPEED, RACE_MINUTES = globals().get("SPEED", 1), globals().get("RACE_MINUTES", 5)
full = settings.load(f"{LAKE}/config")
cfg, src = full["replay"], full["source"]
space, rest = notebookutils.runtime.context["currentWorkspaceId"], fabric.FabricRestClient()

# 1. One race from the lakehouse, and its readings. Saved after the first download, so later runs make no calls.
races = load(spark, "dim_session")
race = races[(races.year == cfg["year"]) & (races.circuit == cfg["circuit"])].iloc[0]
laps = load(spark, "fact_lap").query("session_key == @race.session_key")
store = Path(f"{LAKE}/replay/{int(race.session_key)}")
store.mkdir(parents=True, exist_ok=True)
api = client.OpenF1Client(src["base_url"], client.RateLimiter(src["max_per_second"], src["max_per_minute"]))
readings = {}
for d in sorted(int(x) for x in laps.driver_number.unique()):
    f = store / f"{d}.json"
    if not f.exists():
        f.write_text(json.dumps(replay.fetch(api, race.session_key, [d])[d]))
    readings[d] = json.loads(f.read_text())
start = pd.Timestamp(race.date_start)
start = start.tz_localize("UTC") if start.tzinfo is None else start
events = replay.timeline(readings, start + pd.Timedelta(minutes=10), start + pd.Timedelta(minutes=10 + RACE_MINUTES))
plan, ledger = replay.inject(events, cfg, SPEED)
print("planned", ledger)

# 2. Send over the Kafka protocol, as an existing trackside producer would.
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "confluent-kafka"], check=True)
from confluent_kafka import Producer
stream = next(i["id"] for i in rest.get(f"v1/workspaces/{space}/eventstreams").json()["value"] if i["displayName"] == "f1_replay")
source = next(s["id"] for s in rest.get(f"v1/workspaces/{space}/eventstreams/{stream}/topology").json()["sources"] if s["name"] == "race-replay")
link = rest.get(f"v1/workspaces/{space}/eventstreams/{stream}/sources/{source}/connection").json()
producer, topic, refused = Producer(replay.kafka_settings(link)), link["eventHubName"], []
del link


def send(key, value):
    # The car number is the key, so one car's readings stay in order.
    while True:
        try:
            producer.produce(topic, key=key, value=value, on_delivery=lambda err, _: refused.append(str(err)) if err else None)
            break
        except BufferError:  # the local queue is full: wait for the service instead of losing the event
            producer.poll(0.5)
    producer.poll(0)


run = "replay-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
sent = replay.play(plan, send, run)
left = producer.flush(60)
print("sent", sent, "| refused", len(refused), "| still queued", left)

# 3. Ask the database what arrived.
db = next(i for i in rest.get(f"v1/workspaces/{space}/kqlDatabases").json()["value"] if i["displayName"] == "f1_telemetry")
address = db["properties"]["queryServiceUri"]


def ask(query):
    r = requests.post(f"{address}/v1/rest/query", json={"db": "f1_telemetry", "csl": query}, timeout=120,
                      headers={"Authorization": f"Bearer {notebookutils.credentials.getToken(address)}"})
    if r.status_code != 200:
        raise RuntimeError(f"{r.status_code} {r.text[:500]}")
    t = r.json()["Tables"][0]
    return pd.DataFrame(t["Rows"], columns=[c["ColumnName"] for c in t["Columns"]])


for _ in range(60):
    arrived = int(ask(f"telemetry_raw | where run_id == '{run}' | count").iloc[0, 0])
    if arrived >= ledger["sent"]:
        break
    time.sleep(5)
found = ask(f"feed_health('{run}', {cfg['late_after_s']}, {cfg['silent_after_s']})")
delay = ask(f"feed_delay('{run}')").iloc[0].to_dict()
result = replay.reconcile(found, ledger)
print(result.to_string(index=False), "\n", delay)

# 4. Work the same figures out again in Python from the raw rows. The two must agree for every car.
again = replay.health(ask(f"set notruncation; telemetry_raw | where run_id == '{run}'"), cfg["late_after_s"], cfg["silent_after_s"])
cols = ["driver_number", "received", "unique", "late", "duplicates", "missing"]
same = found[cols].astype(int).reset_index(drop=True).equals(again[cols].astype(int).reset_index(drop=True))
print("database and Python agree for every car:", same)
summary = replay.summary(run, ledger, sent, delay, arrived, len(refused), result, same, RACE_MINUTES)
save(spark, pd.DataFrame([summary]), "ops_replay_run", "append", spec=full["dictionary"]["ops_replay_run"])
