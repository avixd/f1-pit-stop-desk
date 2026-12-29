"""Build setup/01_deploy_app.py: tools/deploy_app.py with the app's source packed inside, ready to paste into Fabric."""
import base64, io, lzma, subprocess, tarfile
from pathlib import Path
ROOT = Path(__file__).parents[1]
OUT = ROOT / "setup/01_deploy_app.py"
SAMPLE = "app/src/sample/sample.json"  # simulated races never go to Fabric; an empty file keeps the type check happy


def build():
    # A new file that Git doesn't track yet would be left out without a word, and the app would fail in Fabric.
    new = subprocess.run(["git", "ls-files", "--others", "--exclude-standard", "app"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    if new: raise RuntimeError(f"Run git add first. These app files are not tracked: {new}")
    files = subprocess.run(["git", "ls-files", "app"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\n")
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w") as t:
        for f in sorted(filter(None, files)):  # tracked files only, so no .env or local state
            data = b"{}" if f == SAMPLE else (ROOT / f).read_bytes()
            info = tarfile.TarInfo(f.removeprefix("app/"))
            info.size = len(data)  # no dates or owners, so the same source always gives the same package
            t.addfile(info, io.BytesIO(data))
    text = base64.b64encode(lzma.compress(raw.getvalue(), preset=9 | lzma.PRESET_EXTREME)).decode()
    lines = "\n".join(text[i:i + 160] for i in range(0, len(text), 160))
    return f'# Built by scripts/build_app_package.py. Edit tools/deploy_app.py or app/, then rebuild.\nPACKAGE = """\n{lines}\n"""\n' + (ROOT / "tools/deploy_app.py").read_text()


if __name__ == "__main__":
    OUT.write_text(build())
    print(OUT.relative_to(ROOT), OUT.stat().st_size)
