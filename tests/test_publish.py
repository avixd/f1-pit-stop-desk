"""The model reload must wait for the real result, and never report a failure as a success."""
import sys, types
import pytest
from f1 import publish


def reload(monkeypatch, statuses, workspaces=("F1-App", "other-dev"), code=202):
    calls = []
    class R:
        def __init__(s, body, code=200): s.body, s.status_code, s.headers, s.text = body, code, {}, ""
        def json(s): return s.body
    class Rest:
        def get(s, url):
            if url == "v1/workspaces": return R({"value": [dict(displayName=n, id=n) for n in workspaces]})
            if url.endswith("lakehouses"): return R({"value": [dict(displayName="f1_lake", properties={"sqlEndpointProperties": {"id": "sql"}})]})
            return R({"value": [dict(displayName="F1 Strategy", id="m1")]})
        def post(s, url, json): calls.append(url); return R({})
    left = list(statuses)
    class Pbi:
        def get(s, url): return R({"value": [{"status": left.pop(0) if len(left) > 1 else left[0], "serviceExceptionJson": "why"}]})
    sf = types.ModuleType("sempy.fabric"); sf.FabricRestClient, sf.PowerBIRestClient = Rest, Pbi
    sp = types.ModuleType("sempy"); sp.fabric = sf
    nu = types.ModuleType("notebookutils"); nu.runtime = types.SimpleNamespace(context={"currentWorkspaceId": "eng"})
    nu.credentials = types.SimpleNamespace(getToken=lambda _: "t")
    monkeypatch.setattr(publish.requests, "post", lambda url, **k: calls.append(url.removeprefix("https://api.powerbi.com/")) or R({}, code))
    for k, v in {"sempy": sp, "sempy.fabric": sf, "notebookutils": nu}.items(): monkeypatch.setitem(sys.modules, k, v)
    return publish.reload_model(tries=5, sleep=lambda s: None)["status"], calls


def test_waits_for_success_and_touches_only_this_model(monkeypatch):
    status, calls = reload(monkeypatch, ["Unknown", "Unknown", "Completed"])
    assert status == "Completed" and calls == ["v1/workspaces/eng/sqlEndpoints/sql/refreshMetadata", "v1.0/myorg/groups/F1-App/datasets/m1/refreshes"]


@pytest.mark.parametrize("statuses,error", [(["Unknown", "Failed"], RuntimeError), (["Unknown"], TimeoutError)])
def test_failure_or_no_answer_is_an_error(monkeypatch, statuses, error):
    with pytest.raises(error): reload(monkeypatch, statuses)


def test_missing_workspace_reloads_nothing(monkeypatch):
    with pytest.raises(RuntimeError, match="Nothing was reloaded"): reload(monkeypatch, ["Completed"], ("other-dev",))


def test_daily_limit_is_explained_at_once(monkeypatch):
    """The service once refused a reload and the client retried for ten minutes without a word."""
    with pytest.raises(RuntimeError, match="Refresh now"): reload(monkeypatch, ["Completed"], code=429)
