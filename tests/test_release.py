"""What must be true before this repository could be made public. Runs on every push, so nothing slips in late.

It does not make anything public. That is the owner's decision; see docs/release.md.
"""
import base64, io, lzma, re, subprocess, zipfile
from pathlib import Path
ROOT = Path(__file__).parents[1]
files = [ROOT / f for f in subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\n") if f]
files = [p for p in files if p.is_file()]
TEXT = {".py", ".ts", ".tsx", ".json", ".yml", ".md", ".ipynb", ".html", ".tmdl", ".dax", ".kql", ".css", ".txt"}
rel = lambda p: p.relative_to(ROOT).as_posix()


def unpacked():
    """The setup files carry packed copies of the project, which an ordinary text search can't see into."""
    for p in (ROOT / "setup").glob("*.py"):
        raw = base64.b64decode(re.search(r'PACKAGE = """\n(.*?)\n"""', p.read_text(), re.S)[1])
        if zipfile.is_zipfile(io.BytesIO(raw)):
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                yield rel(p), "\n".join(z.read(n).decode("utf-8", "ignore") for n in z.namelist())
        else:
            yield rel(p), lzma.decompress(raw).decode("utf-8", "ignore")


def everything():
    yield from ((rel(p), p.read_text(errors="ignore")) for p in files if p.suffix in TEXT and p != Path(__file__))
    yield from unpacked()


def test_no_account_names():
    private = re.compile(r"[\w.+-]+@[\w-]+\.onmicrosoft\.com|onmicrosoft\.com", re.I)
    assert private.search("someone@example.onmicrosoft.com")
    assert [n for n, t in everything() if private.search(t)] == []


def test_tenant_details_stay_in_one_file():
    """IDs and the live address aren't passwords: a sign-in is still needed. Keeping them together makes them easy to remove."""
    ids = re.compile(r"(workspaceId|itemId): [0-9a-f]{8}-|https://(?!your-app)[\w-]+\.webapp\.fabricapps\.net")
    assert {n for n, t in everything() if ids.search(t)} <= {"app/rayfin/rayfin.yml", "setup/01_deploy_app.py"}



def test_no_race_data_is_committed():
    assert not [rel(p) for p in files if p.suffix in {".parquet", ".csv", ".db", ".pbix", ".zip"}]
    assert not [rel(p) for p in files if p.stat().st_size > 2_000_000]
    # The app's sample file must come from the simulator, whose drivers and circuits are made up.
    sample = (ROOT / "app/src/sample/sample.json").read_text()
    assert set(re.findall(r'"Circuit":"([^"]+)"', sample)) == {"Alpha", "Bravo", "Charlie"}
    assert all(re.fullmatch(r"Driver \d+", d) for d in re.findall(r'"Driver":"([^"]+)"', sample))


def test_sources_are_credited_where_people_look():
    for f in ("README.md", "docs/data-and-licence.md", "app/src/pages/Trust.tsx"):
        t = (ROOT / f).read_text()
        assert "OpenF1" in t and "CC BY-NC-SA" in t, f
    assert (ROOT / "app/LICENSE-template.txt").exists()  # Microsoft's template, MIT


def test_links_between_documents_work():
    broken = [(rel(p), l) for p in files if p.suffix == ".md" for l in re.findall(r"\]\((?!https?:|#)([^)#]+)", p.read_text()) if not (p.parent / l).exists()]
    assert broken == []
