"""Release archives: complete, allowlisted and free of personal or generated files."""
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import package

version = (ROOT / "VERSION").read_text(encoding="ascii").strip()
with tempfile.TemporaryDirectory() as folder:
    subprocess.run([sys.executable, str(ROOT / "tools/package.py"), "--out", folder], check=True, capture_output=True)
    first = {path.name: path.read_bytes() for path in Path(folder).iterdir()}
    subprocess.run([sys.executable, str(ROOT / "tools/package.py"), "--out", folder], check=True, capture_output=True)
    assert first == {path.name: path.read_bytes() for path in Path(folder).iterdir()}, "archives are not reproducible"
    with ZipFile(Path(folder) / f"KD98-Studio-{version}-Windows.zip") as archive:
        windows = {name: archive.read(name) for name in archive.namelist()}
    with ZipFile(Path(folder) / f"KD98-Studio-{version}-source.zip") as archive:
        source = set(archive.namelist())

# Every module and web asset of Studio ships. A new file cannot be forgotten.
shipped = {path.relative_to(ROOT / "studio").as_posix() for pattern in ("*.py", "*.json", "*.cmd", "*.md", "web/*")
           for path in (ROOT / "studio").glob(pattern)}
personal = {"profile-kd98.json", "profile.json", "keymap-kd98.json"}
assert shipped - personal == set(package.STUDIO), (shipped - personal) ^ set(package.STUDIO)
assert {path.name for path in (ROOT / "tests").iterdir() if path.is_file()} == set(package.TESTS)
assert all((ROOT / "docs" / name).is_file() for name in package.DOCS)

folder = "KD98 Studio/"
assert all(name.startswith(folder) for name in windows)
names = {name[len(folder):] for name in windows}
assert names == {*package.STUDIO, "docs/fn-remap.md", "LICENSE", "VERSION", "RGBPack-SDK.md", "KD98-USB.md"}
assert source == {f"kd98-studio-{version}/{name}" for name in package.source_entries()}
for name in [*names, *source]:
    low = name.lower()
    assert not low.endswith((".pyc", ".tmp", ".log", ".exe", ".msi", ".zip", ".rgbpack")), name
    assert "__pycache__" not in low and "/dist/" not in low and ".damaged-" not in low, name
    assert Path(low).name not in personal, name
# The launcher keeps Windows line endings. Text files have no NUL bytes.
assert b"\r\n" in windows[folder + "Start KD98 Studio.cmd"]
for name, data in windows.items():
    if not name.endswith(".ico"):
        assert b"\0" not in data, name
        data.decode("utf-8")
        assert name.endswith(".cmd") or b"\r\n" not in data, name
print(f"PASS: {len(windows)} files in the Windows ZIP and {len(source)} in the source ZIP, reproducible, no personal data.")
