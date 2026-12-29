"""Run the setup notebook against a small stand-in for Fabric's API."""
import ast, base64, io, json, sys, types, zipfile
from pathlib import Path
import pytest
ROOT = Path(__file__).parents[1]


def run(workspace, state):
    class R:
        def __init__(s, body=None, code=200): s.body, s.status_code, s.headers, s.text = body, code, {}, ""
        def json(s): return s.body
        def raise_for_status(s): pass
    class Rest:
        def get(s, url): return R({"value": [dict(type=t, displayName=n, id=i) for (t, n), (i, _) in state["items"].items()]})
        def post(s, url, json):
            parts = {p["path"]: base64.b64decode(p["payload"]).decode() for p in json["definition"]["parts"]}
            if url.endswith("updateDefinition"):
                k = next(k for k, v in state["items"].items() if v[0] == url.split("/")[-2])
            else:
                k = (json["type"], json["displayName"])
            state["items"][k] = (state["items"].get(k, (f"id-{k[1]}",))[0], parts)
            return R()
    def create(name, text):
        state["items"][("Lakehouse", name)] = ("lake-id", None); return types.SimpleNamespace(id="lake-id")
    nu = types.ModuleType("notebookutils")
    nu.runtime = types.SimpleNamespace(context={"currentWorkspaceName": workspace, "currentWorkspaceId": "ws-id"})
    nu.lakehouse = types.SimpleNamespace(create=create)
    nu.fs = types.SimpleNamespace(put=lambda p, t, o: state["files"].__setitem__(p.split("/Files/")[1], t))
    sf = types.ModuleType("sempy.fabric"); sf.FabricRestClient = Rest
    sempy = types.ModuleType("sempy"); sempy.fabric = sf
    old = {k: sys.modules.get(k) for k in ("notebookutils", "sempy", "sempy.fabric")}
    sys.modules.update({"notebookutils": nu, "sempy": sempy, "sempy.fabric": sf})
    try:
        env = {}
        for c in json.loads((ROOT / "setup/00_setup.ipynb").read_text())["cells"]: exec("".join(c["source"]), env)
    finally:
        for k, v in old.items(): sys.modules.pop(k) if v is None else sys.modules.__setitem__(k, v)


def test_setup_installs_everything_and_can_repeat():
    state = {"items": {}, "files": {}}
    run("F1-Engineering", state); first = dict(state["items"]); run("F1-Engineering", state)
    assert state["items"] == first and len(first) == 10
    assert state["files"]["lib/f1/model.py"] == (ROOT / "src/f1/model.py").read_text()
    flow = first[("DataPipeline", "f1_refresh")][1]["pipeline-content.json"]
    assert flow.count('"notebookId": "id-0') == 6 and flow.count('"workspaceId": "ws-id"') == 6
    text = first[("Notebook", "01_bronze")][1]["notebook-content.py"]
    ast.parse(text); assert '"default_lakehouse": "lake-id"' in text


def test_setup_refuses_other_workspaces():
    state = {"items": {}, "files": {}}
    with pytest.raises(RuntimeError, match="Nothing was changed"): run("other-dev", state)
    assert state == {"items": {}, "files": {}}


def _parts(nb):
    """Split the notebook into its packed files and its code.

    Compressed bytes differ between zlib versions, so compare what is inside the package.
    """
    code = ["".join(c["source"]) for c in nb["cells"]]
    pack = next(c for c in code if "PACKAGE" in c).split('"""')
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(pack[1]))) as z:
        return {n: z.read(n) for n in z.namelist()}, [c for c in code if 'PACKAGE = """' not in c]


def test_setup_notebook_is_current():
    sys.path.insert(0, str(ROOT / "scripts")); import build_setup_notebook
    assert _parts(json.loads((ROOT / "setup/00_setup.ipynb").read_text())) == _parts(build_setup_notebook.build())


def test_app_deployment_file_is_current_and_complete():
    sys.path.insert(0, str(ROOT / "scripts"))
    import build_app_package as b, lzma, tarfile
    text = b.OUT.read_text()
    assert text == b.build(), "run scripts/build_app_package.py"
    names = tarfile.open(fileobj=io.BytesIO(lzma.decompress(base64.b64decode(text.split('"""')[1])))).getnames()
    # An ignore rule once hid the decision table from Git, so the app could not be built from a clone.
    assert {"rayfin/rayfin.yml", "rayfin/data/schema.ts", "rayfin/data/Decision.ts", "rayfin/tsconfig.json", "package-lock.json"} <= set(names)
    assert not any(".env" in n for n in names)
    # Packed before git add, the Drivers screen was once left out while App.tsx still imported it.
    source = {str(f.relative_to(ROOT / "app")) for d in ("src", "queries") for f in (ROOT / "app" / d).rglob("*") if f.is_file()}
    assert source <= set(names)
