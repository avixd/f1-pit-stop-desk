"""Build setup/00_setup.ipynb: one notebook that installs the project in a Fabric workspace without Git."""
import base64, io, json, zipfile
from pathlib import Path

ROOT = Path(__file__).parents[1]
CODE = r'''# Creates or updates the lakehouse, library, notebooks and pipeline. Safe to run again.
import base64, io, json, time, zipfile
import notebookutils
import sempy.fabric as fabric

context = notebookutils.runtime.context
workspace, workspace_id = context["currentWorkspaceName"], context["currentWorkspaceId"]
# Stop before touching anything if this was opened in the wrong workspace.
if workspace != TARGET:
    raise RuntimeError(f"This is {workspace!r}, not {TARGET!r}. Nothing was changed.")

files = {}
with zipfile.ZipFile(io.BytesIO(base64.b64decode(PACKAGE))) as z:
    for name in z.namelist():
        files[name] = z.read(name).decode("utf-8")

rest = fabric.FabricRestClient()
base = f"v1/workspaces/{workspace_id}/items"


def items():
    """Existing items as {(type, name): id}, following every page."""
    out, url = {}, base
    while url:
        r = rest.get(url); r.raise_for_status()
        body = r.json()
        out.update({(i["type"], i["displayName"]): i["id"] for i in body["value"]})
        token = body.get("continuationToken")
        url = f"{base}?continuationToken={token}" if token else None
    return out


def send(url, body):
    """POST, then wait if Fabric finishes the work in the background."""
    r = rest.post(url, json=body)
    if r.status_code >= 400:
        raise RuntimeError(f"{url}: {r.status_code} {r.text[:800]}")
    if r.status_code == 202 and r.headers.get("x-ms-operation-id"):
        for _ in range(60):
            time.sleep(3)
            state = rest.get(f"v1/operations/{r.headers['x-ms-operation-id']}").json()
            if state.get("status") == "Succeeded":
                return
            if state.get("status") == "Failed":
                raise RuntimeError(f"{url}: {state.get('error')}")
        raise TimeoutError(url)


def upsert(kind, name, parts):
    """Create the item, or replace its definition if it already exists. Returns its ID."""
    b64 = lambda t: base64.b64encode(t.encode("utf-8")).decode()
    definition = {"parts": [{"path": p, "payload": b64(t), "payloadType": "InlineBase64"} for p, t in parts.items()]}
    found = items().get((kind, name))
    if found:
        send(f"{base}/{found}/updateDefinition", {"definition": definition})
        print("updated", kind, name)
        return found
    send(base, {"displayName": name, "type": kind, "definition": definition})
    for _ in range(20):  # a new item can take a moment to appear in the list
        found = items().get((kind, name))
        if found:
            print("created", kind, name)
            return found
        time.sleep(3)
    raise TimeoutError(name)


lake = items().get(("Lakehouse", "f1_lake"))
if not lake:
    lake = notebookutils.lakehouse.create("f1_lake", "F1 race data: bronze files, silver and gold tables").id
    print("created Lakehouse f1_lake")

store = f"abfss://{workspace_id}@onelake.dfs.fabric.microsoft.com/{lake}/Files"
for name, text in files.items():
    if name.startswith(("lib/", "config/")):
        notebookutils.fs.put(f"{store}/{name}", text, True)
print("library and settings copied")

# Bind each notebook to the lakehouse by ID, and point the pipeline at the new notebooks.
bind = {"lakehouse": {"default_lakehouse": lake, "default_lakehouse_name": "f1_lake", "default_lakehouse_workspace_id": workspace_id}}
meta = "\n".join("# META " + x for x in json.dumps({"kernel_info": {"name": "synapse_pyspark"}, "dependencies": bind}, indent=2).splitlines())
ids = {}
for name in sorted(n for n in files if n.endswith("notebook-content.py")):
    title = name.split("/")[1].removesuffix(".Notebook")
    head, rest_of_file = files[name].split("# META {", 1)
    text = head + meta + rest_of_file.split("# META }", 1)[1]
    logical = json.loads(files[name.replace("notebook-content.py", ".platform")])["config"]["logicalId"]
    ids[logical] = upsert("Notebook", title, {"notebook-content.py": text})
flow = files["fabric/f1_refresh.DataPipeline/pipeline-content.json"].replace("00000000-0000-0000-0000-000000000000", workspace_id)
for logical, real in ids.items():
    flow = flow.replace(logical, real)
upsert("DataPipeline", "f1_refresh", {"pipeline-content.json": flow})
print("SETUP COMPLETE")'''


def build():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        def add(name, path):  # a fixed date keeps the output identical between builds
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)); info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, path.read_text())
        for f in sorted((ROOT / "src/f1").glob("*.py")): add(f"lib/f1/{f.name}", f)
        # Read-only reports, run from a notebook with one short exec line.
        for f in sorted((ROOT / "tools").glob("*.py")): add(f"lib/tools/{f.name}", f)
        # The semantic model and the app's queries, used by tools/deploy_model.py and tools/dax_check.py.
        model = ROOT / "semantic-model/F1 Strategy.SemanticModel"
        for f in sorted(x for x in model.rglob("*") if x.is_file()): add(f"lib/model/{f.relative_to(model).as_posix()}", f)
        for f in sorted((ROOT / "app/queries").glob("*.dax")): add(f"lib/queries/{f.name}", f)
        for f in sorted((ROOT / "realtime").glob("*")): add(f"lib/realtime/{f.name}", f)  # used by tools/deploy_replay.py
        for f in sorted((ROOT / "config").glob("*.json")): add(f"config/{f.name}", f)
        for f in sorted((ROOT / "fabric").rglob("*")):
            if f.is_file() and "Lakehouse" not in str(f): add(f"fabric/{f.relative_to(ROOT / 'fabric').as_posix()}", f)
    pack = base64.b64encode(buf.getvalue()).decode()
    cell = lambda src: {"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [], "source": src.splitlines(keepends=True)}
    wrapped = "\n".join(pack[i:i + 160] for i in range(0, len(pack), 160))
    first = f'# The workspace this may change, and the packaged project files (built by scripts/build_setup_notebook.py).\nTARGET = "F1-Engineering"\nPACKAGE = """\n{wrapped}\n"""'
    return {"nbformat": 4, "nbformat_minor": 5, "cells": [cell(first), cell(CODE)],
            "metadata": {"kernel_info": {"name": "synapse_pyspark"}, "kernelspec": {"name": "synapse_pyspark", "display_name": "Synapse PySpark"}, "language_info": {"name": "python"}}}


if __name__ == "__main__":
    book = build()
    (ROOT / "setup/00_setup.ipynb").write_text(json.dumps(book, indent=1))
    # The same code as plain text, to paste into a single notebook cell.
    (ROOT / "setup/00_setup.py").write_text("\n\n".join("".join(c["source"]) for c in book["cells"]) + "\n")
