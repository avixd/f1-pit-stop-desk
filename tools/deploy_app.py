"""Deploy the Pit Stop Desk app to F1-App from a Fabric notebook, as the person running it.

Paste setup/01_deploy_app.py into a notebook cell and run it. That file is this script with the app's source
packed inside, built by scripts/build_app_package.py. It builds and tests only, unless DEPLOY = True is set first.

Why a notebook: the deployment tool normally opens a browser to sign in. It also accepts a token, and the
notebook already holds one for the person running it. The token is passed to that one command, is never
printed or saved, and expires within about an hour.

Create the app item once in the Power BI portal first: F1-App > New item > App, named Pit Stop Desk.
F1-App is a Pro workspace on purpose, so the app outlives the Fabric trial. The tool's --yes option can move a
workspace onto the trial capacity, so this script never uses it. It uses --type pro instead: the tool then
refuses any workspace that isn't Pro, updates only the item recorded below and never creates another.
"""
import base64, hashlib, io, json, os, shutil, subprocess, tarfile
from pathlib import Path
import notebookutils
import requests
import sempy.fabric as fabric

NODE, TARGET, APP = "v22.24.0", "F1-App", "Pit Stop Desk"
work, package = Path("/tmp/pit-stop-desk"), base64.b64decode(PACKAGE)  # noqa: F821 (set at the top of the built file)
node = work / f"node-{NODE}-linux-x64"
if notebookutils.runtime.context["currentWorkspaceName"] != "F1-Engineering":
    raise RuntimeError("Run this from F1-Engineering. Nothing was changed.")

rest = fabric.FabricRestClient()
target = next(w["id"] for w in rest.get("v1/workspaces").json()["value"] if w["displayName"] == TARGET)


def require_pro():
    w = rest.get(f"v1/workspaces/{target}").json()
    if w.get("capacityId") or w["licensingInfo"]["licensingMode"] != "Pro":
        raise RuntimeError(f"{TARGET} is not a Pro workspace: {w}")


require_pro()
items = [i for i in rest.get(f"v1/workspaces/{target}/items").json()["value"] if i["displayName"] == APP and i["type"] == "AppBackend"]
if len(items) != 1:
    raise RuntimeError(f"Expected one app named {APP} in {TARGET}, found {len(items)}. Nothing was changed.")
work.mkdir(exist_ok=True)
if not node.exists():
    base, name = f"https://nodejs.org/dist/{NODE}/", f"{node.name}.tar.gz"
    sums = dict(reversed(line.split()) for line in requests.get(base + "SHASUMS256.txt", timeout=60).text.splitlines())
    data = requests.get(base + name, timeout=300).content
    if hashlib.sha256(data).hexdigest() != sums[name]:
        raise RuntimeError("The Node.js download doesn't match its published checksum. Nothing was changed.")
    (work / name).write_bytes(data)
    with tarfile.open(work / name) as t: t.extractall(work, filter="data")

app = work / "app"
shutil.rmtree(app, ignore_errors=True)
with tarfile.open(fileobj=io.BytesIO(package)) as t: t.extractall(app, filter="data")
# The tool's own record of where an app lives. With it, the tool updates this item and nothing else.
record = {"fabricItemId": items[0]["id"], "itemName": APP, "fabricWorkspaceId": target}
(app / "rayfin/.deployments.json").write_text(json.dumps({"active": TARGET, "deployments": {TARGET: record}}))
print("package", hashlib.sha256(package).hexdigest()[:12])


def run(*command, secret=None, keep=40):
    """Run one command and show the end of its output, with the token removed wherever it appears."""
    env = {**os.environ, "PATH": f"{node}/bin:{os.environ['PATH']}", "HOME": str(work), "CI": "1", "RAYFIN_TELEMETRY_OPTOUT": "1"}
    if secret: env["RAYFIN_TOKEN"] = secret
    r = subprocess.run(command, cwd=app, env=env, capture_output=True, text=True, timeout=900)
    text = r.stdout + r.stderr
    if secret: text = text.replace(secret, "[token removed]")
    print(f"$ {' '.join(command)} -> {r.returncode}\n" + "\n".join(text.splitlines()[-keep:]))
    if r.returncode: raise RuntimeError(f"{command[0]} {command[1]} failed. See the output above.")


run("npm", "ci", "--no-audit", "--no-fund", keep=5)  # exactly the versions in package-lock.json
run("npm", "test", keep=8)
run("npm", "run", "build:fabric", keep=3)  # also compiles the decision table, which the tool needs before it can create it
# The tool can't preview an app that has a database, so there is no dry run. Its own checks run before any change.
if globals().get("DEPLOY"):
    token = notebookutils.credentials.getToken("pbi")
    claims = token.split(".")[1]
    tenant = json.loads(base64.urlsafe_b64decode(claims + "=" * (-len(claims) % 4)))["tid"]  # the tool asks which tenant
    run("npx", "rayfin", "up", "--workspace-id", target, "--type", "pro", "--tenant", tenant, secret=token, keep=60)
    del token
    require_pro()
    print("deployed.", TARGET, "is still a Pro workspace")
else:
    print("Built and tested. Nothing was published. Add DEPLOY = True as the first line to publish.")
