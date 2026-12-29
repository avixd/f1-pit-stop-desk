"""Create or update the F1 Strategy semantic model in F1-App, then load its data.

Run it in a notebook attached to f1_lake, after the pipeline has published the business layer:
    exec(open("/lakehouse/default/Files/lib/tools/deploy_model.py").read())

It changes one item only: the semantic model named below, in the workspace named below.
"""
import base64, time
from pathlib import Path
import requests
import notebookutils
import sempy.fabric as fabric

MODEL, TARGET = "F1 Strategy", "F1-App"
LIMIT = ("Power BI allows eight automatic reloads a day in a Pro workspace, and refused this one. The tables are saved. "
         "Open the F1 Strategy settings in F1-App and select Refresh now, which isn't counted, or try again tomorrow.")
HERE = Path("/lakehouse/default/Files/lib/model")
rest, pbi = fabric.FabricRestClient(), fabric.PowerBIRestClient()
context = notebookutils.runtime.context
if context["currentWorkspaceName"] != "F1-Engineering":
    raise RuntimeError("Run this from F1-Engineering. Nothing was changed.")
source_ws = context["currentWorkspaceId"]


def call(client, verb, url, body=None):
    """Send a request, wait for background work to end, and show the service's own message on failure."""
    r = getattr(client, verb)(url, **({"json": body} if body is not None else {}))
    if r.status_code >= 400:
        raise RuntimeError(f"{verb} {url}: {r.status_code} {r.text[:1500]}")
    if r.status_code == 202 and r.headers.get("x-ms-operation-id"):
        for _ in range(100):
            time.sleep(3)
            s = rest.get(f"v1/operations/{r.headers['x-ms-operation-id']}").json()
            if s.get("status") == "Succeeded":
                return None
            if s.get("status") == "Failed":
                raise RuntimeError(f"{url}: {s.get('error')}")
        raise TimeoutError(url)
    return r.json() if r.content else None


target = [w["id"] for w in call(rest, "get", "v1/workspaces")["value"] if w["displayName"] == TARGET]
if len(target) != 1:
    raise RuntimeError(f"Expected one workspace named {TARGET}, found {len(target)}. Nothing was changed.")
target = target[0]

lake = next(i for i in call(rest, "get", f"v1/workspaces/{source_ws}/lakehouses")["value"] if i["displayName"] == "f1_lake")
sql = lake["properties"]["sqlEndpointProperties"]
# The SQL address picks up new tables with a delay. Ask it to catch up first, or the first load can miss them.
call(rest, "post", f"v1/workspaces/{source_ws}/sqlEndpoints/{sql['id']}/refreshMetadata", {})

files = {p.relative_to(HERE).as_posix(): p.read_text() for p in sorted(HERE.rglob("*")) if p.is_file()}
expr = "definition/expressions.tmdl"
files[expr] = files[expr].replace("SET_ON_DEPLOY", sql["connectionString"])
definition = {"definition": {"format": "TMDL", "parts": [{"path": p, "payload": base64.b64encode(t.encode()).decode(), "payloadType": "InlineBase64"} for p, t in files.items()]}}
find = lambda: next((i["id"] for i in call(rest, "get", f"v1/workspaces/{target}/semanticModels")["value"] if i["displayName"] == MODEL), None)
model_id = find()
if model_id:
    call(rest, "post", f"v1/workspaces/{target}/semanticModels/{model_id}/updateDefinition", definition)
    print("updated", MODEL)
else:
    call(rest, "post", f"v1/workspaces/{target}/semanticModels", {"displayName": MODEL, "description": "Pit-stop decisions from OpenF1 race data", **definition})
    model_id = find()
    print("created", MODEL)
print("model", model_id, "in", TARGET, target)

base = f"v1.0/myorg/groups/{target}/datasets/{model_id}"
try:
    # Sent directly, because Fabric's own client retries a refusal silently for many minutes.
    r = requests.post(f"https://api.powerbi.com/{base}/refreshes", json={"notifyOption": "NoNotification"}, timeout=60,
                      headers={"Authorization": "Bearer " + notebookutils.credentials.getToken("pbi")})
    if r.status_code == 429:
        raise RuntimeError(LIMIT)
    if r.status_code >= 400:
        raise RuntimeError(f"Reload refused: {r.status_code} {r.text[:500]}")
    for _ in range(80):
        time.sleep(5)
        last = call(pbi, "get", f"{base}/refreshes?$top=1")["value"][0]
        if last["status"] != "Unknown":  # the service's word for "still running"
            break
    print("refresh", last["status"], last.get("serviceExceptionJson", ""))
    if "explicit connection credentials" in last.get("serviceExceptionJson", ""):
        # Default single sign-on works only for live queries. An import load runs with nobody present, so it needs a stored sign-in.
        print("Create the f1-lake-sql connection as described in docs/status.md, then run this again.")
except RuntimeError as e:
    print("refresh not started:", e)
    print("If it asks for credentials, open the model's settings in F1-App and sign in under Data source credentials, then run this again.")
