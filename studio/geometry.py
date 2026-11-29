"""Keyboard geometry and the verified hardware map of the side strips."""

import json
import math
from pathlib import Path

from frames import FRAME_SIZE, ROWS


ROOT = Path(__file__).resolve().parent
DEVICE_LAYOUT = json.loads((ROOT / "device_layout.json").read_text(encoding="utf-8"))
KEYS = DEVICE_LAYOUT["keys"]
SIDES = tuple(DEVICE_LAYOUT["side_leds"])
LIGHTS = tuple(KEYS) + SIDES
ROW_KEYS = [tuple(i for i, key in enumerate(KEYS) if key["row"] == row) for row in range(ROWS)]
PERIMETER = (ROW_KEYS[0] + tuple(row[-1] for row in ROW_KEYS[1:-1]) + ROW_KEYS[-1][::-1]
             + tuple(row[0] for row in ROW_KEYS[1:-1][::-1]))
EDGE_POSITION = {key: index for index, key in enumerate(PERIMETER)}
KEY_POSITIONS = tuple((key["canvas_x"],key["canvas_y"]) for key in KEYS)
LEFT = min(p[0] for p in KEY_POSITIONS)
RIGHT = max(p[0] for p in KEY_POSITIONS)
TOP = min(p[1] for p in KEY_POSITIONS)
BOTTOM = max(p[1] for p in KEY_POSITIONS)
HEIGHT = BOTTOM - TOP
WIDTH = RIGHT - LEFT

POSITIONS = tuple((light["canvas_x"],light["canvas_y"]) for light in LIGHTS)
DISTANCE = tuple(tuple(math.dist(a,b) for b in POSITIONS) for a in POSITIONS)
NEIGHBORS = tuple(tuple(sorted(range(len(LIGHTS)), key=lambda j: DISTANCE[i][j])[:10]) for i in range(len(LIGHTS)))
ZONES = {zone: tuple(index for index, light in enumerate(LIGHTS) if light["zone"] == zone)
         for zone in ("keys", "side_left", "side_right")}
KEY_BY_LABEL = {k["label"]: i for i,k in enumerate(KEYS) if k["label"] != "Shift"}
NAMES = {**KEY_BY_LABEL, **{light["id"]: i+len(KEYS) for i,light in enumerate(SIDES)}}
NAMES.update({"LCtrl": ROW_KEYS[5][0], "LShift": ROW_KEYS[4][0], "LAlt": ROW_KEYS[5][2], "LWin": ROW_KEYS[5][1],
              "RCtrl": ROW_KEYS[5][7], "RShift": ROW_KEYS[4][-2], "RAlt": ROW_KEYS[5][4], "Fn": ROW_KEYS[5][6],
              "Left":KEY_BY_LABEL["←"],"Right":KEY_BY_LABEL["→"],"Up":KEY_BY_LABEL["↑"],"Down":KEY_BY_LABEL["↓"]})
SCOPES = {
    "all": tuple(range(len(LIGHTS))), "keys": ZONES["keys"], "edge": PERIMETER, "side_left": ZONES["side_left"],
    "side_right": ZONES["side_right"], "sides": ZONES["side_left"] + ZONES["side_right"],
}
SMART = {name: tuple(values) for name,values in DEVICE_LAYOUT["smart_groups"].items()}
OFFSETS = tuple(key["hw_index"]*3 for key in KEYS)


def select(values, keys_only=False):
    if not isinstance(values, list):
        return ()
    result = set()
    bound = len(KEYS) if keys_only else len(LIGHTS)
    for value in values:
        choices = SMART.get(value, (NAMES.get(value),)) if isinstance(value,str) else (value,)
        result.update(index for index in choices if type(index) is int and 0 <= index < bound)
    return tuple(sorted(result))


def device_frame(colors):
    if len(colors) < len(KEYS)*3:
        raise ValueError("Неполный кадр клавиш.")
    output = bytearray(FRAME_SIZE)
    for index, offset in enumerate(OFFSETS):
        output[offset:offset+3] = colors[3*index:3*index+3]
    return bytes(output)
