"""Load settings and parse the text parameters that a pipeline passes to notebooks."""
import json
from pathlib import Path


def load(folder):
    """Read settings.json, sources.json and dictionary.json from one folder."""
    folder = Path(folder)
    cfg = json.loads((folder / "settings.json").read_text())
    cfg["source"] = json.loads((folder / "sources.json").read_text())["openf1"]
    cfg["dictionary"] = json.loads((folder / "dictionary.json").read_text())
    cfg["wear"]["fuel_kg"] = {int(k): v for k, v in cfg["wear"]["fuel_kg"].items()}
    return cfg


def seasons(text, default):
    """'2023, 2024' -> [2023, 2024]. Blank keeps the default. Bad input fails before any call is made."""
    if not str(text or "").strip():
        return list(default)
    out = sorted({int(x) for x in str(text).split(",") if x.strip()})
    if not out or min(out) < 2023 or max(out) > 2100:
        raise ValueError(f"seasons must be 2023 or later, got {text!r}")
    return out
