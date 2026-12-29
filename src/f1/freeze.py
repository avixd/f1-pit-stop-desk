"""Take a final, checkable copy of the results before the Fabric trial ends."""
import hashlib, json, zipfile
from datetime import datetime, timezone
from pathlib import Path
import pandas as pd
from .lake import tidy


def fingerprint(df):
    """A short code that changes if any value changes, but not if rows or columns are only in a different order."""
    d = tidy(df)
    d = d[sorted(d.columns)]
    rows = pd.util.hash_pandas_object(d, index=False).sort_values()
    return hashlib.sha256(",".join(d.columns).encode() + rows.to_numpy().tobytes()).hexdigest()[:16]


def freeze(tables, folder, now=None):
    """Write every table to one zip, and a list of row counts and fingerprints beside it.

    The list may go in Git. The zip holds race data under a non-commercial licence, so it must not.
    """
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    if not tables or any(len(t) == 0 for t in tables.values()):
        raise ValueError(f"Nothing to freeze in: {[n for n, t in tables.items() if len(t) == 0] or 'every table'}")
    listing = {n: {"rows": len(t), "columns": t.shape[1], "fingerprint": fingerprint(t)} for n, t in sorted(tables.items())}
    with zipfile.ZipFile(folder / "f1-results.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for n, t in sorted(tables.items()):
            z.writestr(f"{n}.csv", tidy(t).to_csv(index=False))
    out = {"frozen_at": (now or datetime.now(timezone.utc)).isoformat(timespec="seconds"), "tables": listing}
    (folder / "freeze.json").write_text(json.dumps(out, indent=2))
    return out


def compare(frozen, tables):
    """Tables whose content differs from the frozen copy. An empty list means nothing has changed since."""
    return [n for n, was in frozen["tables"].items() if n not in tables or fingerprint(tables[n]) != was["fingerprint"]]
