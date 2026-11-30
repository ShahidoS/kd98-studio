import json
import os
import re
import subprocess
import sys
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

repository=Path(__file__).resolve().parents[1]
doc=repository/"docs"/"rgbpack-sdk.md"
text=doc.read_text(encoding="utf-8")
scratch=TemporaryDirectory(prefix="kd98-rgbpack-sdk-")
temp=Path(scratch.name).resolve()
studio=repository/"studio"
sys.path.insert(0,str(studio))
from catalog import CATALOG
from geometry import NAMES
from engine import Renderer, Strike
from scene_format import FORMAT, LEGACY_FORMAT, LEGACY_PACK_FORMAT, PACK_FORMAT, export_pack, import_pack

def blocks(lang):
    return re.findall("^"+"\x60"*3+lang+"\n(.*?)^"+"\x60"*3+"$",text,flags=re.M|re.S)

json_examples=[json.loads(item) for item in blocks("json")]
root=json_examples[0]
source=temp/"scenes.json"
source.write_text(json.dumps(root,ensure_ascii=False),encoding="utf-8")
builder=temp/"build_rgbpack.py"
builder.write_text(blocks("python")[0],encoding="utf-8")
output=temp/"neon-demo.rgbpack"
subprocess.run([sys.executable,str(builder),str(source),str(output),"--studio-dir",str(studio)],
               env={**os.environ,"PYTHONIOENCODING":"cp1252"},check=True)
with ZipFile(output) as packaged:
    assert packaged.namelist()==["scenes.json"]
scenes=import_pack(output.read_bytes())
assert len(scenes)==3
assert len({scene["id"] for scene in scenes})==3
assert not {scene["id"] for scene in scenes}&{scene["id"] for scene in root["scenes"]}
exported = export_pack(scenes)
with ZipFile(BytesIO(exported)) as archive:
    package = json.loads(archive.read("scenes.json"))
assert package["format"] == PACK_FORMAT
assert all(scene["format"] == FORMAT for scene in package["scenes"])
round_trip=import_pack(exported)
assert [s["name"] for s in round_trip]==[s["name"] for s in scenes]
legacy = BytesIO()
with ZipFile(legacy, "w") as archive:
    old_pack = {**package, "format": LEGACY_PACK_FORMAT,
                "scenes": [{**scene, "format": LEGACY_FORMAT} for scene in package["scenes"]]}
    archive.writestr("scenes.json", json.dumps(old_pack))
assert [s["name"] for s in import_pack(legacy.getvalue())] == [s["name"] for s in scenes]
first=Renderer(scenes[0])
mask=Renderer(scenes[1])
shader=Renderer(scenes[2])
g = NAMES["G"]
def frame(renderer,position=250,strikes=()):
    return renderer.render(position,strikes,now=1.)
def regions(f):
    return {tuple(f[i:i+3]) for i in range(0, len(f), 3)}
lit=frame(first,strikes=[Strike(g,.72)])
assert {(255,0,255),(0,255,255),(255,255,255)} <= regions(lit)
assert not any(frame(mask))
assert any(frame(mask,strikes=[Strike(g,.91)]))
assert frame(shader,150)!=frame(shader,900)
documented=re.findall(r"^\| `([a-z0-9_]+)` \|",text[text.index("## Каталог 93 типов слоёв"):],flags=re.M)
documented=[kind for kind in documented if kind!="kind"]
assert len(documented)==93 and set(documented)==set(CATALOG), (len(documented),set(CATALOG)-set(documented),set(documented)-set(CATALOG))
js=temp/"sample.js"
js.write_text(blocks("javascript")[0]+"""
for (let i=0;i<=100;i++) {
  const result=render(i/100,1-i/100,0,i*0.013,{"audio.bass":0.5});
  if(result.length!==4||result.some(x=>!Number.isFinite(x)||x<0||x>1)) process.exit(1);
}
""",encoding="utf-8")
subprocess.run(["node",str(js)],check=True)
malformed=BytesIO()
with ZipFile(malformed,"w") as zip:
    zip.writestr("scenes.json",source.read_bytes())
    zip.writestr("notes.txt","extra entry")
try:
    import_pack(malformed.getvalue())
except ValueError:
    pass
else:
    raise AssertionError("An extra archive member was accepted")
print("PASS: RGBPack build, current and legacy imports, exact reaction, masks, shaders and all 93 catalog entries.")
scratch.cleanup()
