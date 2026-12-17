"""Build reproducible, allowlisted GitHub and release ZIPs."""

import argparse
import hashlib
from pathlib import Path
import re
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]
STUDIO = (
    "README.md", "Правила эффектов.md", "Start KD98 Studio.cmd",
    "audio.py", "catalog.py", "compositor.py", "desktop.py", "device.py", "device_layout.json",
    "effect_schema.py", "effects.py", "engine.py", "frames.py", "geometry.py",
    "flingport.py", "inputs.py", "keymap.py", "keys.py", "osd.py", "overlay.py", "output.py", "rawinput.py", "scene_format.py", "studio.py",
    "studio_dial.py", "tray.py",
    "web/kd98-studio.ico", "web/editor.js", "web/fn.js", "web/index.html", "web/logo.svg",
    "web/pro.js", "web/shader-worker.js", "web/style.css",
)
DOCS = ("fn-remap.md", "kd98-usb.md", "rgbpack-sdk.md", "publish.md", "release-v0.1.0.md")
TESTS = ("browser.cjs", "dial_test.py", "effects_smoke.py", "fake_usb.py", "game_test.py", "kd98_protocol.py", "keymap_test.py",
         "osd_test.py", "overlay_test.py", "package_test.py", "rgbpack_sdk.py", "timing.py")
BINARY = {".ico", ".png"}


def source_entries():
    files = ["README.md", "README.en.md", "LICENSE", "VERSION", ".gitignore", ".gitattributes",
             ".github/workflows/ci.yml", "tools/package.py", "tools/build_msi.py", "tools/setup.wxs"]
    for directory, names in (("studio", STUDIO), ("docs", DOCS), ("tests", TESTS)):
        files.extend(f"{directory}/{name}" for name in names)
    return files


def create_zip(output, folder, files):
    with ZipFile(output, "w", compression=ZIP_DEFLATED, compresslevel=9) as archive:
        for name, source in sorted(files.items()):
            path = ROOT / source
            contents = path.read_bytes()
            if path.suffix.lower() not in BINARY:
                contents = contents.replace(b"\r\n", b"\n")
                if path.suffix.lower() == ".cmd":
                    contents = contents.replace(b"\n", b"\r\n")
            entry = ZipInfo(f"{folder}/{name}", date_time=(2000, 1, 1, 0, 0, 0))
            entry.external_attr = 0o100644 << 16
            entry.compress_type = ZIP_DEFLATED
            archive.writestr(entry, contents, compresslevel=9)
    with ZipFile(output) as archive:
        if archive.testzip() is not None:
            raise RuntimeError(f"Invalid ZIP: {output}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    version = (ROOT / "VERSION").read_text(encoding="ascii").strip()
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        parser.error("VERSION must be numeric major.minor.patch")
    args.out.mkdir(parents=True, exist_ok=True)
    win = {name: f"studio/{name}" for name in STUDIO}
    win.update({"docs/fn-remap.md":"docs/fn-remap.md", "LICENSE": "LICENSE", "VERSION": "VERSION", "RGBPack-SDK.md": "docs/rgbpack-sdk.md",
                "KD98-USB.md": "docs/kd98-usb.md"})
    files = [
        (f"KD98-Studio-{version}-Windows.zip", "KD98 Studio", win),
        (f"KD98-Studio-{version}-source.zip", f"kd98-studio-{version}",
         {name: name for name in source_entries()}),
    ]
    hashes = []
    for filename, folder, entries in files:
        output = args.out / filename
        create_zip(output, folder, entries)
        hashes.append(f"{hashlib.sha256(output.read_bytes()).hexdigest()}  {filename}")
    (args.out / "SHA256SUMS.txt").write_bytes(("\n".join(hashes) + "\n").encode("ascii"))
    print("\n".join(hashes))


if __name__ == "__main__":
    main()
