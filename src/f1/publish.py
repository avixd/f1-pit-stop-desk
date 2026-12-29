"""Reload the Power BI model after the business layer is saved. Only runs inside Fabric."""
import time
import requests

LIMIT = ("Power BI allows eight automatic reloads a day in a Pro workspace, and refused this one. The tables are saved. "
         "Open the F1 Strategy settings in F1-App and select Refresh now, which isn't counted, or try again tomorrow.")


def reload_model(target="F1-App", model="F1 Strategy", tries=80, wait_s=5, sleep=time.sleep):
    """Start a reload and wait for its result. Raises if it fails, so the run isn't logged as a success.

    A failed reload leaves the model's last good data in place, so the app keeps working on the earlier figures.
    """
    import sempy.fabric as fabric
    import notebookutils
    rest, pbi = fabric.FabricRestClient(), fabric.PowerBIRestClient()
    here = notebookutils.runtime.context["currentWorkspaceId"]

    def ask(client, verb, url, body=None):
        r = getattr(client, verb)(url, **({"json": body} if body is not None else {}))
        if r.status_code >= 400:
            raise RuntimeError(f"{verb} {url}: {r.status_code} {r.text[:500]}")
        return r

    def one(url, name):
        found = [i["id"] for i in ask(rest, "get", url).json()["value"] if i["displayName"] == name]
        if len(found) != 1:
            raise RuntimeError(f"Expected one {name}, found {len(found)}. Nothing was reloaded.")
        return found[0]

    # The SQL address picks up new rows with a delay. Ask it to catch up first, or the model could load the old ones.
    lakes = ask(rest, "get", f"v1/workspaces/{here}/lakehouses").json()["value"]
    sql = next(i for i in lakes if i["displayName"] == "f1_lake")["properties"]["sqlEndpointProperties"]["id"]
    r = ask(rest, "post", f"v1/workspaces/{here}/sqlEndpoints/{sql}/refreshMetadata", {})
    if r.status_code == 202:
        for _ in range(tries):
            state = ask(rest, "get", f"v1/operations/{r.headers['x-ms-operation-id']}").json().get("status")
            if state == "Succeeded":
                break
            if state == "Failed":
                raise RuntimeError("The SQL address could not catch up. Nothing was reloaded.")
            sleep(wait_s)
        else:
            raise TimeoutError("The SQL address was still catching up. Nothing was reloaded.")

    space = one("v1/workspaces", target)
    url = f"v1.0/myorg/groups/{space}/datasets/{one(f'v1/workspaces/{space}/semanticModels', model)}/refreshes"
    # Sent directly, because Fabric's own client retries a refusal silently for many minutes.
    r = requests.post(f"https://api.powerbi.com/{url}", json={"notifyOption": "NoNotification"}, timeout=60,
                      headers={"Authorization": "Bearer " + notebookutils.credentials.getToken("pbi")})
    if r.status_code == 429:
        raise RuntimeError(LIMIT)
    if r.status_code >= 400:
        raise RuntimeError(f"Reload refused: {r.status_code} {r.text[:500]}")
    for _ in range(tries):
        sleep(wait_s)
        last = ask(pbi, "get", f"{url}?$top=1").json()["value"][0]
        if last["status"] == "Completed":
            return last
        if last["status"] != "Unknown":  # the service's word for "still running"
            raise RuntimeError(f"Model reload {last['status']}: {last.get('serviceExceptionJson', '')[:500]}")
    raise TimeoutError("The model reload is still running")
