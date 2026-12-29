"""Check the published app from outside and inside. Run in the 00_setup notebook after 01_deploy_app.py.

It only reads. It signs in to nothing, prints no token and changes nothing. Names and addresses of people are not printed.
"""
import json, re
from pathlib import Path
import requests
import sempy.fabric as fabric

APP_DIR = Path("/tmp/pit-stop-desk/app")
rest = fabric.FabricRestClient()
target = next(w["id"] for w in rest.get("v1/workspaces").json()["value"] if w["displayName"] == "F1-App")
live = re.search(r"- (https://\S+fabricapps\.net)", (APP_DIR / "rayfin/rayfin.yml").read_text())[1]
env = dict(re.findall(r'^(VITE_\w+)="?([^"\n]*)', "\n".join(p.read_text() for p in APP_DIR.glob(".env*") if p.is_file()), re.M))
api = env["VITE_RAYFIN_API_URL"].rstrip("/")
results = []


def check(name, passed, seen): results.append(bool(passed)); print("PASS" if passed else "FAIL", "|", name, "|", seen)


def ask(method, url, **kw): return requests.request(method, url, timeout=60, allow_redirects=False, **kw)


# 1. A stranger gets nothing.
page = ask("GET", live + "/")
check("a stranger can't open the app", page.status_code in (301, 302, 401, 403) or "root" not in page.text, f"HTTP {page.status_code}")
built = sorted(p.name for p in (APP_DIR / "dist/assets").glob("index-*.js"))[0]
code = ask("GET", f"{live}/assets/{built}")
check("a stranger can't download the app's code", code.status_code != 200 or "javascript" not in code.headers.get("content-type", ""), f"HTTP {code.status_code}")
query = {"query": "{ decisions { items { id reason } } }"}
key = {"X-Publishable-Key": env.get("VITE_RAYFIN_PUBLISHABLE_KEY", "")}
for label, headers in {"no sign-in": key, "a made-up sign-in": {**key, "Authorization": "Bearer made.up.token"}}.items():
    r = ask("POST", api + "/graphql", json=query, headers=headers)
    check(f"decisions refused with {label}", r.status_code in (400, 401, 403) or '"items"' not in r.text, f"HTTP {r.status_code}")
    r = ask("POST", api + "/connector-invoke/raceModel", json={"operation": "executeQuery", "input": {"query": "EVALUATE ROW(\"x\", 1)"}}, headers=headers)
    check(f"race data refused with {label}", r.status_code not in (200, 201), f"HTTP {r.status_code}")

# 2. The published page carries the browser rule, and it names this app's backend only.
index = (APP_DIR / "dist/index.html").read_text().replace("&#39;", "'")
allowed = re.search(r"connect-src ([^;]+)", index)
check("the browser may contact only the app's backend", allowed and allowed[1].split() == ["'self'", "/".join(api.split("/")[:3])], allowed and allowed[1])
check("plain HTTP isn't served", ask("GET", live.replace("https", "http", 1) + "/").status_code in (301, 302, 307, 308, 403, 404), "")

# 3. The database applies the ownership rule to every action.
rules = [json.loads(p.read_text()) for p in (APP_DIR / "rayfin/.temp").rglob("*dab*config*.json")]
found = [(p["role"], a if isinstance(a, str) else a["action"], None if isinstance(a, str) else a.get("policy", {}).get("database")) for r in rules for e in r.get("entities", {}).values() for p in e["permissions"] for a in p["actions"]]
check("only signed-in people, and only their own rows", found and all(role == "authenticated" and policy for role, _, policy in found), found)

# 4. Who can get in.
people = rest.get(f"v1/workspaces/{target}/roleAssignments").json()["value"]
check("one administrator and nobody else in F1-App", len(people) == 1 and people[0]["role"] == "Admin", [(p["principal"]["type"], p["role"]) for p in people])
model = next(i["id"] for i in rest.get(f"v1/workspaces/{target}/items?type=SemanticModel").json()["value"] if i["displayName"] == "F1 Strategy")
users = fabric.PowerBIRestClient().get(f"v1.0/myorg/groups/{target}/datasets/{model}/users").json()["value"]
check("nobody else can read the model", len(users) == 1, [(u["principalType"], u["datasetUserAccessRight"]) for u in users])

# 5. The pipeline matches safety car messages by exact wording. Any other wording must be reviewed.
messages = set()
for p in Path("/lakehouse/default/Files/bronze/race_control").rglob("*.json"):
    messages |= {str(m.get("message") or "").upper().strip() for m in json.loads(p.read_text())}
known = {"SAFETY CAR DEPLOYED", "VIRTUAL SAFETY CAR DEPLOYED", "VSC DEPLOYED", "SAFETY CAR IN THIS LAP", "VIRTUAL SAFETY CAR ENDING", "VSC ENDING", "MEDICAL CAR DEPLOYED"}
words = {m for m in messages if "DEPLOYED" in m or "IN THIS LAP" in m or "ENDING" in m}
check("every safety car message uses reviewed wording", words <= known, sorted(words - known))
check("no race message holds links or markup", not any(re.search(r"<|HTTPS?://", m) for m in messages), f"{len(messages)} different messages")
print(f"{sum(results)} of {len(results)} checks passed")
