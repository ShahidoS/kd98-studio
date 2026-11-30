"""Keyboard geometry and the KD98 light-index map."""

import json
import math
from pathlib import Path

from frames import FRAME_SIZE, QUAD_SIZE, RGB_MAX_INDEX, ROWS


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
NAMES = {key["code"]: key["index"] for key in KEYS}
# Main-row digits and punctuation take priority over the same labels on the keypad.
for key in sorted(KEYS, key=lambda key: key["code"].startswith("Numpad")):
    NAMES.setdefault(key["label"], key["index"])
for alias, code in {"LCtrl":"ControlLeft", "LShift":"ShiftLeft", "LAlt":"AltLeft", "LWin":"MetaLeft",
                    "RCtrl":"ControlRight", "RShift":"ShiftRight", "RAlt":"AltRight",
                    "Left":"ArrowLeft", "Right":"ArrowRight", "Up":"ArrowUp", "Down":"ArrowDown",
                    "BackSpace":"Backspace", "CapsLock":"CapsLock"}.items():
    NAMES[alias] = NAMES[code]
SCOPES = {
    "all": tuple(range(len(LIGHTS))), "keys": ZONES["keys"], "edge": PERIMETER, "side_left": ZONES["side_left"],
    "side_right": ZONES["side_right"], "sides": ZONES["side_left"] + ZONES["side_right"],
}
SMART = {name: tuple(values) for name,values in DEVICE_LAYOUT["smart_groups"].items()}
LIGHT_INDICES = bytes(key["hw_index"] for key in KEYS)
if len(set(LIGHT_INDICES)) != len(KEYS) or not all(0 < index <= RGB_MAX_INDEX for index in LIGHT_INDICES):
    raise ValueError("Карта KD98 содержит повторяющиеся или недопустимые адреса подсветки.")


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
    for index, light_index in enumerate(LIGHT_INDICES):
        offset = index * QUAD_SIZE
        output[offset] = light_index
        output[offset+1:offset+QUAD_SIZE] = colors[3*index:3*index+3]
    return bytes(output)
