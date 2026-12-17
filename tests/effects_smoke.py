from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"studio"))
from engine import normalize,Renderer,Strike,defaults
from geometry import KEYS,LIGHTS,device_frame,NAMES
from catalog import CATALOG, ADJUSTMENTS
from scene_format import LEGACY_FORMAT,LEGACY_PRESET_IDS,PRESET_VERSION,parse_scene,template,export_pack,import_pack,library_from_profile
from audio import spectrum,FFT_SIZE
import math
import time

assert len(LIGHTS) == len(KEYS) == 98
rgb_size = len(LIGHTS) * 3
presets = {scene["id"]: scene for scene in defaults()}
assert sorted(scene["usbFps"] for scene in presets.values()) == [60] * 29 + [90] * 5
assert [scene["usbFps"] for scene in import_pack(export_pack(presets.values()))] == [
    scene["usbFps"] for scene in presets.values()
]
existing = normalize({"id": "personal", "name": "Личная сцена", "layers": [{"kind": "solid", "id": "light"}]})
legacy = [{"id": key, "layers": []} for key in LEGACY_PRESET_IDS]
migrated = library_from_profile({"presetVersion": 4, "scenes": [*legacy, existing]})
assert set(migrated) == {*presets, "personal"}
assert migrated["personal"] == existing
assert library_from_profile({"presetVersion": PRESET_VERSION, "scenes": [existing]}) == {"personal": existing}
old_library = defaults(5)
old_library[0]["name"] = "Personal"
old_library[1]["favorite"] = True
updated = library_from_profile({"presetVersion":5, "scenes":old_library[:-1]})
assert updated[old_library[0]["id"]]["name"] == "Personal"
assert updated[old_library[1]["id"]]["favorite"]
assert old_library[-1]["id"] not in updated
assert len(updated) == 33
v6 = defaults(6)
v6[4]["settings"]["brightness"] = .34
v7 = library_from_profile({"presetVersion":6, "scenes":v6})
assert len(v7) == 34 and v7[v6[4]["id"]]["settings"]["brightness"] == .34
assert not any("Новое" in s["tags"] for s in v7.values())
# v7 to the current set. Edited, renamed and deleted presets stay as the user left them.
old = defaults(7)
assert len(old) == 31 and sum("Новое" in s["tags"] for s in old) == 10
old[2]["layers"] = old[2]["layers"][:1]
old[3]["favorite"] = True
removed = old.pop()["id"]
v9 = library_from_profile({"presetVersion":7, "scenes":old})
assert removed not in v9 and v9[old[2]["id"]]["layers"] == old[2]["layers"]
assert v9[old[3]["id"]]["favorite"] and "Новое" not in v9[old[5]["id"]]["tags"]
assert {"shooter-loadout", "survival-hotbar"} <= set(v9) and not set(v9) & {"browser-tabs", "quiet-night"}
assert list(library_from_profile({"presetVersion":PRESET_VERSION, "scenes":list(v9.values())})) == list(v9)
# v8 to v9: nine look-alike presets are retired. An untouched copy goes; an edited, favourite or active one stays.
from engine import RETIRED
v8 = defaults(8)
assert len(v8) == 37 and len(defaults()) == 34 and not {s["id"] for s in defaults()} & set(RETIRED)
by_id = {s["id"]: s for s in v8}
by_id["desk-linen"]["name"] = "Mine"
by_id["arena-mint"]["favorite"] = True
kept = library_from_profile({"presetVersion":8, "active":"quiet-night", "scenes":[*v8, existing]})
assert set(RETIRED) & set(kept) == {"desk-linen", "arena-mint", "quiet-night"} and "personal" in kept
assert len(kept) == 34 + 3 + 1 and kept["desk-linen"]["name"] == "Mine"
assert "Новое" not in kept["quiet-night"]["tags"]
# A retired preset that an automation rule points at stays, or the rule list could no longer be saved.
ruled = library_from_profile({"presetVersion":8, "rules":[{"scene":"spreadsheet"}, "junk"], "scenes":defaults(8)})
assert set(RETIRED) & set(ruled) == {"spreadsheet"}
# v9 to v10: the game HUD is added and nothing else moves.
v10 = library_from_profile({"presetVersion":9, "scenes":defaults(9)[1:]})
assert len(defaults(9)) == 28 and "game-hud" in v10 and len(v10) == 33 and len(defaults(10)) == 29
# v10 to v11: five still scenes are added, nothing else changes. They have no motion and no reaction at all.
v11 = library_from_profile({"presetVersion":10, "active":"game-hud", "scenes":defaults(10)})
calm = [s for s in v11.values() if "Спокойные" in s["tags"]]
assert list(v11)[:29] == [s["id"] for s in defaults(10)] and len(calm) == 5
assert all(layer["kind"] == "solid" for s in calm for layer in s["layers"]) and all(s["settings"]["brightness"] <= .45 for s in calm)
assert [l["kind"] for l in defaults(10)[-1]["layers"]] == ["gradient_shift","solid","solid","game_state","reactive_fade"]
# v11 to v12: the game HUD takes the player's side in CS2 for its base colour; an edited copy is left alone.
v12 = library_from_profile({"presetVersion":11, "scenes":defaults(11)})
assert list(v12) == [s["id"] for s in defaults()] and v12["game-hud"] == presets["game-hud"] == v10["game-hud"]
assert [l["id"] for l in v12["game-hud"]["layers"] if l.get("conditions") == [{"kind":"game.t"}]] == ["floor-t","move-t","run-t"]
edited = [{**s, "name":"Мой HUD"} if s["id"] == "game-hud" else s for s in defaults(11)]
assert len(library_from_profile({"presetVersion":11, "scenes":edited})["game-hud"]["layers"]) == 5
# A profile written by a newer Studio is taken as it is.
assert library_from_profile({"presetVersion":PRESET_VERSION + 1, "scenes":[existing]}) == {"personal": existing}
for preset_id, scene in presets.items():
    fps = scene["usbFps"]
    renderer = Renderer(scene)
    frames = [
        device_frame(renderer.render(index * 1000 / fps, (), index / fps)) for index in range(fps)
    ]
    # A still scene sends one and the same frame; every other preset moves on each of them.
    assert len(set(frames)) == (1 if "Спокойные" in scene["tags"] else fps), preset_id
assert len(CATALOG)==93
assert len(parse_scene(template())["layers"])==6
old_scene = {"format": LEGACY_FORMAT, "version": 3, "layers": [
    {"id": "mask", "kind": "side_scanner", "scope": "sides"},
    {"kind": "solid", "scope": "side_left", "color": "#FFFFFF"},
    {"kind": "solid", "color": "#FFFFFF", "mask": {"layer_id": "mask"}},
]}
assert not any(Renderer(parse_scene(old_scene)).render(0, (), 0.))
assert not any(Renderer(normalize(old_scene)).render(0, (), 0.))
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
    assert any(frame != black for frame in series), kind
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
