"""The race replay: every planted fault must be found, and nothing else reported."""
import base64, json, re, sys, types
from datetime import datetime, timedelta, timezone
from pathlib import Path
import pandas as pd, pytest
from f1 import replay
ROOT = Path(__file__).parents[1]
CFG = json.loads((ROOT / "config/settings.json").read_text())["replay"]
T0 = datetime(2026, 12, 6, 13, tzinfo=timezone.utc)
KQL = (ROOT / "realtime/DatabaseSchema.kql").read_text()


def readings(cars=6, seconds=300):
    """Simulated readings at the source's rate of about 3.7 a second."""
    return {c: [dict(session_key=1, driver_number=c, date=(T0 + timedelta(seconds=i / 3.7 + c / 100)).isoformat(), speed=200 + c, rpm=11000, n_gear=7, throttle=100, brake=0, drs=None)
                for i in range(int(seconds * 3.7))] for c in range(1, cars + 1)}


def run(speed=10, tamper=None, slow=0.0):
    events = replay.timeline(readings(), T0, T0 + timedelta(hours=1))
    plan, ledger = replay.inject(events, CFG, speed)
    t, out = [0.0], []
    def send(key, value): out.append((key, json.loads(value))); t[0] += slow
    stats = replay.play(plan, send, "r1", clock=lambda: t[0], sleep=lambda s: t.__setitem__(0, t[0] + max(s, 0.001)), now=lambda: T0 + timedelta(seconds=t[0]))
    rows = [v for _, v in out]
    return replay.health(pd.DataFrame(tamper(rows) if tamper else rows), CFG["late_after_s"], CFG["silent_after_s"]), ledger, out, stats


@pytest.mark.parametrize("speed", CFG["speeds"])
def test_every_planted_fault_is_found(speed):
    found, ledger, out, _ = run(speed)
    result = replay.reconcile(found, ledger)
    assert result.passed.all(), result
    assert min(ledger[k] for k in ("dropped", "silent", "late", "duplicates")) > 0  # each kind was really planted
    assert found.went_silent.sum() == 1 and len(out) == ledger["sent"]


def test_a_reading_lost_on_the_way_is_noticed():
    def lose_one(rows):
        copies = pd.DataFrame(rows).groupby(["driver_number", "seq"]).sent_at.transform("size")
        i = next(i for i in range(len(rows) // 2, len(rows)) if copies[i] == 1)  # really sent, and only once
        return rows[:i] + rows[i + 1:]
    found, ledger, _, _ = run(tamper=lose_one)
    result = replay.reconcile(found, ledger).set_index("check").passed
    assert not result["missing"] and not result["received"]


def test_events_are_labelled_and_keyed_by_car():
    _, _, out, _ = run()
    assert all(v["is_replay"] is True and v["run_id"] == "r1" and key == str(v["driver_number"]) for key, v in out)
    assert out[0][1]["drs"] is None  # an unknown reading stays unknown, not zero


def test_a_slow_sender_reports_itself():
    assert run(speed=50, slow=0.02)[3]["most_behind_s"] > 5 > run(speed=50)[3]["most_behind_s"]


def test_bad_input_is_refused():
    events = replay.timeline(readings(2, 60), T0, T0 + timedelta(hours=1))
    with pytest.raises(ValueError, match="speed"): replay.inject(events, CFG, 0)
    with pytest.raises(ValueError, match="No readings"): replay.timeline(readings(1, 5), T0 + timedelta(days=1), T0 + timedelta(days=2))


def test_same_plan_every_time():
    events = replay.timeline(readings(3, 100), T0, T0 + timedelta(hours=1))
    a, b = replay.inject(events, CFG, 10), replay.inject(events, CFG, 10)
    assert a[0].equals(b[0]) and a[1] == b[1]


def test_database_matches_what_is_sent():
    """A field missing from the table or its mapping would arrive as an empty column, with no error."""
    _, _, out, _ = run()
    columns = dict(re.findall(r"(\w+):(\w+)", re.search(r"table telemetry_raw \((.*?)\)", KQL)[1]))
    mapping = json.loads(re.search(r"'telemetry_json' '(.*?)'\n", KQL)[1])
    assert set(columns) == set(out[0][1]) == {m["column"] for m in mapping}
    assert all(m["Properties"]["path"] == f"$.{m['column']}" for m in mapping)
    made = re.search(r"feed_health.*?project (.*?) \|", KQL, re.S)[1]
    assert {re.split(r"\s*=", c)[0].strip() for c in made.split(",")} == set(run()[0].columns)
    assert f"late_after_s:real = {CFG['late_after_s']}" in KQL and f"silent_after_s:real = {CFG['silent_after_s']}" in KQL


def test_the_log_matches_its_description():
    found, ledger, _, stats = run()
    delay = {c: 1.0 for c in re.findall(r"(\w+) = ", re.search(r"feed_delay.*?summarize (.*?) \}", KQL)[1])}
    row = replay.summary("r1", ledger, stats, delay, 1, 0, replay.reconcile(found, ledger), True, 5)
    assert set(row) == set(json.loads((ROOT / "config/dictionary.json").read_text())["ops_replay_run"]["columns"])


def test_the_key_is_never_shown():
    text = (ROOT / "tools/run_replay.py").read_text()
    assert "print(link" not in text and "del link" in text
    s = replay.kafka_settings({"fullyQualifiedNamespace": "x.example", "accessKeys": {"primaryConnectionString": "made-up"}})
    assert s["security.protocol"] == "SASL_SSL" and s["bootstrap.servers"] == "x.example:9093"


def deploy(state, workspace="F1-Engineering", **given):
    class R:
        def __init__(s, body=None, code=200): s.body, s.status_code, s.headers, s.text = body, code, {}, ""
        def json(s): return s.body
    class Rest:
        def get(s, url): return R({"value": [dict(type=t, displayName=n, id=f"id-{n}") for t, n in state]})
        def post(s, url, json):
            kind = {"eventhouses": "Eventhouse", "kqlDatabases": "KQLDatabase"}.get(url.split("/")[-1]) or json["type"]
            state[(kind, json["displayName"])] = {p["path"]: base64.b64decode(p["payload"]).decode() for p in json.get("definition", {}).get("parts", [])}
            return R(code=201)
    nu = types.ModuleType("notebookutils"); nu.runtime = types.SimpleNamespace(context={"currentWorkspaceName": workspace, "currentWorkspaceId": "ws-id"})
    sf = types.ModuleType("sempy.fabric"); sf.FabricRestClient = Rest
    sp = types.ModuleType("sempy"); sp.fabric = sf
    with pytest.MonkeyPatch.context() as m:
        for k, v in {"notebookutils": nu, "sempy": sp, "sempy.fabric": sf}.items(): m.setitem(sys.modules, k, v)
        exec((ROOT / "tools/deploy_replay.py").read_text(), {"REPLAY_DIR": str(ROOT / "realtime"), **given})


def test_deploy_creates_nothing_until_told():
    state = {}
    deploy(state)
    assert state == {}
    with pytest.raises(RuntimeError, match="Nothing was changed"): deploy(state, "other-dev", CREATE=True)
    assert state == {}


def test_deploy_creates_three_items_and_can_repeat():
    state = {}
    deploy(state, CREATE=True); first = dict(state); deploy(state, CREATE=True)
    assert state == first and set(state) == {("Eventhouse", "f1_realtime"), ("KQLDatabase", "f1_telemetry"), ("Eventstream", "f1_replay")}
    flow = state[("Eventstream", "f1_replay")]["eventstream.json"]
    assert "SET_ON_DEPLOY" not in flow and "id-f1_realtime" in flow
    assert "//" not in state[("KQLDatabase", "f1_telemetry")]["DatabaseSchema.kql"]
