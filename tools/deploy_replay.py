"""Create the race replay's three items in F1-Engineering: an Eventhouse, its database and an Eventstream.

Run it in a notebook attached to f1_lake. It only lists what it would create, unless CREATE = True is set first:
    CREATE = True
    exec(open("/lakehouse/default/Files/lib/tools/deploy_replay.py").read())

It never changes or deletes an item that already exists. It costs trial capacity only while events flow or queries run.
"""
import base64, json, time
from pathlib import Path
import notebookutils
import sempy.fabric as fabric

HERE = Path(globals().get("REPLAY_DIR", "/lakehouse/default/Files/lib/realtime"))
HOUSE, DATABASE, STREAM = "f1_realtime", "f1_telemetry", "f1_replay"
context, rest = notebookutils.runtime.context, fabric.FabricRestClient()
if context["currentWorkspaceName"] != "F1-Engineering":
    raise RuntimeError("Run this from F1-Engineering. Nothing was changed.")
space = context["currentWorkspaceId"]
b64 = lambda text: base64.b64encode(text.encode()).decode()
part = lambda path, text: {"path": path, "payload": b64(text), "payloadType": "InlineBase64"}


def existing():
    out, url = {}, f"v1/workspaces/{space}/items"
    while url:
        body = rest.get(url).json()
        out.update({(i["type"], i["displayName"]): i["id"] for i in body["value"]})
        token = body.get("continuationToken")
        url = f"v1/workspaces/{space}/items?continuationToken={token}" if token else None
    return out


def create(kind, name, url, body):
    """Create one item and wait until it is listed. An item that is already there is left exactly as it is."""
    found = existing().get((kind, name))
    if found:
        print("already there", kind, name)
        return found
    r = rest.post(url, json=body)
    if r.status_code >= 400:
        raise RuntimeError(f"{kind} {name}: {r.status_code} {r.text[:800]}")
    operation = r.headers.get("x-ms-operation-id")
    for _ in range(60):
        if r.status_code == 202 and operation:
            state = rest.get(f"v1/operations/{operation}").json()
            if state.get("status") == "Failed":
                raise RuntimeError(f"{kind} {name}: {state.get('error')}")
        found = existing().get((kind, name))
        if found:
            print("created", kind, name)
            return found
        time.sleep(3)
    raise TimeoutError(name)


plan = [("Eventhouse", HOUSE), ("KQLDatabase", DATABASE), ("Eventstream", STREAM)]
if not globals().get("CREATE"):
    there = existing()
    for item in plan:
        print("already there" if item in there else "would create", *item)
    print("Nothing was changed. Set CREATE = True to create them.")
else:
    house = create("Eventhouse", HOUSE, f"v1/workspaces/{space}/eventhouses", {"displayName": HOUSE, "description": "Replay of one past race. Not live data."})
    # Comments are for readers of the repository; the service gets commands only.
    schema = "\n".join(line for line in (HERE / "DatabaseSchema.kql").read_text().splitlines() if not line.startswith("//"))
    bind = json.dumps({"databaseType": "ReadWrite", "parentEventhouseItemId": house, "oneLakeCachingPeriod": "P30D", "oneLakeStandardStoragePeriod": "P30D"})
    create("KQLDatabase", DATABASE, f"v1/workspaces/{space}/kqlDatabases", {"displayName": DATABASE, "description": "Car readings from the race replay",
           "definition": {"parts": [part("DatabaseProperties.json", bind), part("DatabaseSchema.kql", schema)]}})
    flow = json.loads((HERE / "eventstream.json").read_text())
    flow["destinations"][0]["properties"].update(workspaceId=space, itemId=house)
    create("Eventstream", STREAM, f"v1/workspaces/{space}/items", {"displayName": STREAM, "type": "Eventstream", "description": "Replay of one past race. Not live data.",
           "definition": {"parts": [part("eventstream.json", json.dumps(flow))]}})
