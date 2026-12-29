"""Bronze: land raw JSON once per session and endpoint. Safe to re-run.

Files are the checkpoint: one that exists is skipped, so a failed run resumes
where it stopped. Recent races are fetched again to pick up source corrections.
"""
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path


def _write(path, rows):
    """Write to a temporary file, then rename, so a crash never leaves a half-written file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(rows))
    os.replace(tmp, path)


def _end(session):
    end = datetime.fromisoformat(session["date_end"].replace("Z", "+00:00"))
    return end if end.tzinfo else end.replace(tzinfo=timezone.utc)


def run(client, source, root, seasons=None, now=None, log=print, settle_hours=1, refresh_recent_days=0, force=False):
    """Load every finished session. Returns one log record per session and endpoint.

    status: loaded, refreshed (replaced a saved file), skipped, empty or failed.
    A failed refresh keeps the file already saved.
    """
    root, now, out = Path(root), now or datetime.now(timezone.utc), []
    for season in seasons or source["seasons"]:
        sessions = []
        for name in source["session_names"]:
            sessions += client.get("sessions", year=season, session_name=name)
        # OpenF1 data becomes free 30 minutes after a session; settle_hours adds a margin.
        sessions = [s for s in sessions if not s.get("is_cancelled") and now > _end(s) + timedelta(hours=settle_hours)]
        if not sessions:
            log(f"{season}: no completed sessions")
            continue  # keeps an earlier session file if the source briefly returns nothing
        _write(root / "sessions" / f"season={season}.json", sessions)
        log(f"{season}: {len(sessions)} completed sessions")
        for s in sessions:
            key = s["session_key"]
            recent = now - _end(s) <= timedelta(days=refresh_recent_days)
            for ep in source["endpoints"]:
                path = root / ep["name"] / f"season={season}" / f"session={key}.json"
                rec = {"season": season, "session_key": key, "endpoint": ep["name"], "rows": 0, "error": None}
                had = path.exists()
                if had and not (force or recent):
                    rec["status"] = "skipped"
                else:
                    try:
                        rows = client.get(ep["name"], session_key=key)
                        rec["rows"] = len(rows)
                        if rows:
                            _write(path, rows)
                            rec["status"] = "refreshed" if had else "loaded"
                        else:  # nothing saved, so the next run asks again
                            rec["status"] = "failed" if ep["required"] else "empty"
                            rec["error"] = "no rows" if ep["required"] else None
                    except Exception as e:  # log it and carry on; the notebook fails at the end
                        rec.update(status="failed", error=str(e)[:500])
                out.append(rec)
    return out


def read(root, name):
    """All rows of one endpoint, across seasons and sessions."""
    rows = []
    for p in sorted((Path(root) / name).rglob("*.json")):
        rows += json.loads(p.read_text())
    return rows
