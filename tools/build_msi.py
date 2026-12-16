"""Build the offline x64 MSI using PyInstaller and WiX 5."""
from pathlib import Path
import subprocess
import sys
import argparse

root = Path(__file__).resolve().parents[1]
src = root / "studio"
out = root / "dist"
version = (root / "VERSION").read_text().strip()
parser = argparse.ArgumentParser()
parser.add_argument("--wix", type=Path, help="Path to wix.dll")
parser.add_argument("--ui", default="WixToolset.UI.wixext")
parser.add_argument("--msi-only", action="store_true")
args = parser.parse_args()
out.mkdir(exist_ok=True)
if not args.msi_only:
    subprocess.run([sys.executable,"-m","PyInstaller","--noconfirm","--onefile","--windowed",
        "--name","KD98 Studio","--icon",src/"web/kd98-studio.ico","--noupx",
        "--add-data",f"{src}/web:web","--add-data",f"{src}/device_layout.json:.",
        "--add-data",f"{root}/docs/fn-remap.md:docs",
        "--distpath",out,"--workpath",out/"work","--specpath",out,
        src/"studio.py"],cwd=root,check=True)
license = (root/"LICENSE").read_text(encoding="utf-8")
license += "\n\nPython runtime\n"+(Path(sys.base_prefix)/"LICENSE.txt").read_text(encoding="utf-8")
(out/"LICENSE.txt").write_text(license,encoding="utf-8")
text = (root/"LICENSE").read_text(encoding="utf-8")
rtf = text.replace("\\","\\\\").replace("{","\\{").replace("}","\\}").replace("\n","\\par\n")
(out/"license.rtf").write_text("{\\rtf1\\ansi\\fs19 "+rtf+"}", encoding="ascii",errors="replace")
wix = ["dotnet",args.wix] if args.wix else ["wix"]
subprocess.run([*wix,"build","-arch","x64","-ext",args.ui,"-culture","ru-RU",
    "-d",f"Version={version}","-o",out/f"KD98-Studio-{version}-x64.msi",
    root/"tools/setup.wxs"],cwd=out,check=True)
