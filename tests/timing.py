"""Exercise repeat boundaries, free-running clocks, and shader ownership without USB."""

from pathlib import Path
import sys
import base64
import tempfile
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"studio"))
from catalog import FREE_RUNNING, PERIODIC
from engine import Renderer, Strike, normalize
from geometry import KEYS, LIGHTS, NAMES
from scene_format import export_pack, import_pack, parse_scene
import studio


def scene(kind,clock,**fields):
    layer={"id":"test","kind":kind,"clock":clock,"speed":.65,"cycles":3,"period_ms":11000,
           "rainbow":True,"width":1.35,**fields}
    return normalize({"id":"scene","duration":1350,"colorMode":"smooth","layers":[layer]})


def render_at(renderer,position,elapsed):
    return renderer.render(position,(),elapsed/1000,{"elapsed_ms":elapsed,"mic_muted":True})


for kind in sorted(PERIODIC | FREE_RUNNING):
    r=Renderer(scene(kind,"scene",shader="(wave(t),wave(t/3),0,1)"))
    start=render_at(r,0,0)
    render_at(r,887,887)
    end=render_at(r,1350,1350)
    assert max(abs(a-b) for a,b in zip(start,end))<=1,(kind,"scene boundary")
    # Identical position within two different loop iterations.
    assert render_at(r,250,1600)==render_at(r,250,2950),(kind,"loop drift")
    a,b=Renderer(scene(kind,"continuous")),Renderer(scene(kind,"continuous"))
    for elapsed in (0,1240,1349,1351,2670,2800):
        assert render_at(a,elapsed%1350,elapsed)==render_at(b,199,elapsed),(kind,"free clock follows seek")

for duration in (500,1350,60000):
    raw=scene("wave","scene")
    raw["duration"]=duration
    r=Renderer(raw)
    assert render_at(r,duration/12,1)==render_at(r,duration*5/12,4),"three complete trips"
    assert import_pack(export_pack([raw]))[0]["layers"][0]["cycles"]==3

js=scene("custom_shader","continuous",shader_language="js",shader="function render(){ return [1,0,0,1]; }")
with patch.object(studio.threading.Thread,"start"),patch.object(studio,"WindowsState"),patch.object(
        studio.Studio,"read_profile",return_value=({"scene":js},"scene",studio.USB_FPS)):
    with tempfile.TemporaryDirectory() as test_dir:
        app=studio.Studio(Path(test_dir)/"profile.json")
spec=js["layers"][0]
packet={"id":"test","kind":"shader","scene":"scene","run":"A"}
frame=base64.b64encode(bytes([255,0,0,255])*len(LIGHTS)).decode()
app.media_frame({**packet,"start":True,"source":spec["shader"]})
app.media_frame({**packet,"rgb":frame})
app.media_frame({**packet,"run":"B","start":True,"source":spec["shader"]})
app.media_frame({**packet,"rgb":None})
assert "test" in app.shaders
app.position=675
render_at(app.renderer,675,3500)
before=app.renderer.source_times["test"]
app.activate({**js,"duration":2700})
assert app.position==1350
app.transport({"at":0,"play":False})
render_at(app.renderer,0,4500)
after=app.renderer.source_times["test"]
assert abs(after-before-1000*.65/11000)<1.e-9
app.media_frame({**packet,"run":"B","rgb":None})
assert "test" not in app.shaders
app.media_frame({**packet,"run":"B","rgb":frame})
assert "test" not in app.shaders

react=Renderer(scene("press","scene",life=900,scope="keys"))
assert any(react.render(1,(Strike(0,1.30),),1.36,{"elapsed_ms":1360}))

for color_mode in ("exact","smooth"):
    layers=[{"kind":"solid","color":"#0000FF"},
            {"kind":"solid","id":"hole-mask","scope":"custom","targets":[0,1],"mask_only":True,"color":"#FFFFFF"},
            {"kind":"frames","scope":"custom","targets":[0,1,2],"blend":"replace","mask":{"layer_id":"hole-mask"},
             "frames":[{"at":0,"colors":{"0":"#FF0000","2":"#FF0000"}}]},
            {"kind":"solid","color":"#00FF00","scope":"custom","targets":[3]}]
    raw={"colorMode":color_mode,"layers":layers}
    merged=Renderer(parse_scene(raw)).render(0,(),0.)
    assert merged[:12]==bytes.fromhex("ff0000 0000ff 0000ff 00ff00")
    assert import_pack(export_pack([normalize(raw)]))[0]["layers"][2]["blend"]=="replace"

    layers=[{"kind":"group","children":[{"kind":"solid","color":"#FFFFFF"}]},
            {"kind":"ripple","scope":"keys","blend":"replace","color":"#FF0000","color2":"#FF0000","width":1.5},
            {"kind":"bounce","scope":"keys","blend":"replace","color":"#0000FF","color2":"#0000FF","width":1.5}]
    renderer=Renderer({"colorMode":color_mode,"layers":layers})
    white=bytes.fromhex("ffffff")*len(LIGHTS)
    assert renderer.render(150,(),1.)==white
    hit=renderer.render(150,(Strike(NAMES["G"],1.),),1.17)
    key_colors={hit[i:i+3] for i in range(0, len(KEYS) * 3, 3)}
    assert key_colors=={bytes.fromhex(color) for color in ("ffffff","ff0000","0000ff")}
    assert renderer.render(150,(Strike(NAMES["G"],1.),),2.)==white
    layers[1]["color"]=layers[1]["color2"]="#000000"
    renderer=Renderer({"colorMode":color_mode,"layers":layers})
    hit=renderer.render(150,(Strike(NAMES["G"],1.),),1.17)
    assert any(hit[i:i+3]==bytes(3) for i in range(0, len(KEYS) * 3, 3))

for field,value in (("cycles",1.5),("period_ms",0),("clock","bad")):
    raw=scene("wave","scene")
    raw["layers"][0][field]=value
    try:
        parse_scene(raw)
    except ValueError:
        continue
    raise AssertionError(field)
print("PASS: built-in scene seams and independent clocks, 3 duration ranges, seek/pause, live shaders, late packets, pack round trip and reactive tails")
