from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"studio"))
from engine import normalize,Renderer,Strike,defaults
from geometry import KEYS,LIGHTS,device_frame,NAMES,ZONES
from catalog import CATALOG, SIDE_EFFECTS, ADJUSTMENTS
from scene_format import parse_scene,template,export_pack,import_pack
from audio import spectrum,FFT_SIZE
import math
import time

assert len(LIGHTS) == len(KEYS) == 98
rgb_size = len(LIGHTS) * 3
assert len(defaults())==16 and len(import_pack(export_pack(defaults())))==16
assert len(CATALOG)==100
assert len(parse_scene(template())["layers"])==6
try:
    parse_scene({"layers":[{"id":"a","kind":"solid","mask":{"layer_id":"b"}},{"id":"b","kind":"solid","mask":{"layer_id":"a"}}]})
    raise AssertionError("cycle accepted")
except ValueError as exc:
    assert "цикл" in str(exc)

now=12
g=NAMES["G"]
actual=(1.,0.,0.)
state={"held":{g:11.8},"released":((g,11.9,.27),), "previous_key":NAMES["T"], "toggled":{g},
       "typing.combo":6,"heat":{g:6},"typing.wpm":.75,"caps_lock":True,"audio.bass":.8,"audio.left":.7,
       "audio.right":.3,"audio.right.peak":.5,"audio.bands":[.8]*16,"audio.peak_at":now-.2,
       "screen.frame":[actual]*len(LIGHTS),"media.frames":{"layer":[actual]*len(LIGHTS)},"game.health":.62,"game.armor":.72,"game.bomb":.55}
events=(Strike(NAMES["Esc"],now-.03),Strike(NAMES["F"],now-.6),Strike(g,now-.21),Strike(NAMES["Enter"],now-.11))
black = bytes(rgb_size)
background={"kind":"solid","id":"base","color":"#FFFF00","scope":"custom","targets":["G","Esc"]}
test_start=time.perf_counter()
tested=[]
for kind in CATALOG:
    layer={"kind":kind,"id":"layer","color":"#FF0000","color2":"#0000FF"}
    layers=[layer]
    if kind in ADJUSTMENTS or kind in ("reactive_invert","reactive_eraser"):
        layers=[background,layer]
    if kind=="group": layer["children"]=[background]
    if kind=="frames": layer["frames"]=[{"at":0,"colors":{"G":"#FFFF00"}}]
    if kind=="custom_shader": layer["shader"]="(wave(x-t), 0, wave(y+t), 1)"
    renderer=Renderer(normalize({"layers":layers,"duration":4000,"colorMode":"smooth"}))
    series=[renderer.render(position,events,now,state) for position in (0,275,750,1000,1800,2140,2600,3400,3990)]
    assert all(len(frame) == rgb_size for frame in series),kind
    assert any(frame != black for frame in series) == (kind not in SIDE_EFFECTS), kind
    tested.append(kind)
assert device_frame(bytes([123]) * rgb_size + bytes(3)) == device_frame(bytes([123]) * rgb_size)
wave=[math.sin(math.tau*94*i/48000)*.7 for i in range(FFT_SIZE)]
_, bass, mid, high = spectrum(wave,48000)
assert bass>.8 and mid<bass and high <= mid
raw={"colorMode":"exact","layers":[{"kind":"solid","id":"back","color":"#FFFFFF","scope":"keys"},
                              {"kind":"ripple","id":"ripple","mask_only":True},
                              {"kind":"solid","id":"masked","color":"#00FFFF","mask":{"layer_id":"ripple","mode":"alpha"}}]}
renderer=Renderer(raw)
idle=renderer.render(0,(),now)
pressed=renderer.render(0,events,now,state)
assert idle == bytes([255]) * rgb_size
assert {pressed[i:i+3] for i in range(0, rgb_size, 3)}=={b"\xff\xff\xff",b"\x00\xff\xff"}
print(f"PASS: {len(tested)} effect nodes, exact colors, alpha mask, archived presets, physical mapping and FFT. {time.perf_counter()-test_start:.2f}s.")
