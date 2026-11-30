"""Scene model and shared renderer for the Windows preview and USB output."""

from dataclasses import dataclass
import math
import re
import uuid

from catalog import CATALOG, EFFECTS, SIDE_EFFECTS
from effect_schema import BLENDS, TARGETS, TRIGGERS, normalized_extras, scenes_settings
from geometry import KEYS, LIGHTS, NAMES, ROOT, ROW_KEYS, device_frame, select
from frames import ROWS


HEX = re.compile(r"#[0-9a-fA-F]{6}\Z")
IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{1,48}\Z")


def identifier(value):
    return value if isinstance(value, str) and IDENTIFIER.fullmatch(value) else uuid.uuid4().hex


def number(value, default, low, high):
    if type(value) not in (int, float) or not math.isfinite(value):
        return default
    return min(high, max(low, value))


def color(value, default):
    return value.upper() if isinstance(value, str) and HEX.fullmatch(value) else default


def one_of(value, choices, default):
    return value if isinstance(value, str) and value in choices else default


def text(value, default, length):
    return (value.strip()[:length] or default) if isinstance(value, str) else default


def normalize(scene):
    if not isinstance(scene, dict) or not isinstance(scene.get("layers"), list):
        raise ValueError("В файле сцены отсутствует список слоёв.")
    duration = int(number(scene.get("duration"), 4000, 500, 60000))
    seen = set()
    def normalize_layer(raw, depth):
        if not isinstance(raw, dict) or raw.get("kind") not in EFFECTS:
            raise ValueError("В сцене найден неизвестный тип эффекта.")
        if len(seen) >= 32 or depth > 5:
            raise ValueError("В сцене допускается до 32 слоёв и 5 уровней вложенности.")
        key = identifier(raw.get("id"))
        if key in seen:
            key = uuid.uuid4().hex
        seen.add(key)
        kind = raw["kind"]
        frames = {}
        if kind == "frames" and isinstance(raw.get("frames"), list):
            for frame in raw["frames"][:120]:
                if not isinstance(frame, dict) or not isinstance(frame.get("colors"), dict):
                    continue
                at = int(number(frame.get("at"), 0, 0, duration - 1))
                colors = {}
                for label, value in frame["colors"].items():
                    index = int(label) if isinstance(label, str) and re.fullmatch(r"[0-9]{1,3}", label) else NAMES.get(label)
                    if type(index) is int and 0 <= index < len(LIGHTS) and color(value, None):
                        colors[str(index)] = value.upper()
                frames[at] = {"at": at, "colors": colors}
        layer = {
            "id": key, "kind": kind, "name": text(raw.get("name"), kind, 65),
            "on": raw.get("on", True) is not False,
            "opacity": int(number(raw.get("opacity"), 100, 0, 100)),
            "blend": one_of(raw.get("blend"), BLENDS, "normal"),
            "scope": one_of(raw.get("scope"), TARGETS, "sides" if kind in SIDE_EFFECTS else "all"),
            "targets": list(select(raw.get("targets"))),
            "trigger": one_of(raw.get("trigger"), TRIGGERS, "all"),
            "sources": list(select(raw.get("sources"), keys_only=True)),
            "color": color(raw.get("color"), "#00FFFF"),
            "color2": color(raw.get("color2"), "#0000FF"),
            "rainbow": raw.get("rainbow") is True,
            "speed": number(raw.get("speed"), 1, 0.15, 3),
            "width": number(raw.get("width"), 1.2, 0.35, 4),
            "life": int(number(raw.get("life"), 850, 150, 3000)),
            "interpolation": one_of(raw.get("interpolation"), {"smooth", "hold"}, "smooth"),
            "frames": [frames[at] for at in sorted(frames)],
            **normalized_extras(raw, number, color, one_of, text),
        }
        if kind == "group":
            children = raw.get("children", [])
            if not isinstance(children, list):
                raise ValueError("children должен быть списком слоёв.")
            layer["children"] = [normalize_layer(child, depth+1) for child in children]
        if "clock" in CATALOG[kind]:
            layer["clock"] = one_of(raw.get("clock"), {"scene", "continuous"}, CATALOG[kind]["clock"])
            layer["cycles"] = int(number(raw.get("cycles"), max(1, int(layer["speed"]+.5)), 1, 32))
            layer["period_ms"] = int(number(raw.get("period_ms"), duration, 250, 600000))
        return layer

    layers = [normalize_layer(raw, 0) for raw in scene["layers"]]
    return {"id": identifier(scene.get("id")), "name": text(scene.get("name"), "Без названия", 65),
            "duration": duration, "colorMode": one_of(scene.get("colorMode"), {"exact", "smooth"}, "exact"),
            "favorite": scene.get("favorite") is True,
            "tags": list(dict.fromkeys(text(tag, "", 24) for tag in scene["tags"][:12] if isinstance(tag, str) and tag.strip()))
            if isinstance(scene.get("tags"), list) else [],
            "settings": scenes_settings(scene.get("settings"), number, color), "layers": layers}


def defaults():
    def layer(key, kind, name, **params):
        return {"id": key, "kind": kind, "name": name, **params}

    indices = {key["label"]: index for index, key in enumerate(KEYS)}
    arrows = [indices[label] for label in ("←", "↑", "→", "↓")]
    wasd = [indices[label] for label in ("W", "A", "S", "D")]
    arrow_frames = [
        {"at": step * 420, "colors": {str(key): value}}
        for step, (key, value) in enumerate(zip(arrows, ("#FF0000", "#FFFF00", "#00FF00", "#00FFFF")))
    ]
    rgb_frames = [
        {"at": step * 400, "colors": {str(i): tint for i in ROW_KEYS[row]}}
        for step, (row, tint) in enumerate(zip(range(ROWS),
            ("#FF0000", "#FFFF00", "#00FF00", "#00FFFF", "#0000FF", "#FF00FF")))
    ]
    return [normalize(scene) for scene in (
        {"id": "contour", "name": "Световой контур", "duration": 4000, "tags":["Неон","Реактивные"], "layers": [
            layer("base", "solid", "Белый фон", color="#FFFFFF"),
            layer("edge", "contour", "RGB по контуру", rainbow=True, color="#00FF00", color2="#0000FF", width=2.7),
            layer("water", "ripple", "Рябь", color="#00FFFF", life=950, width=1.1),
            layer("rebound", "bounce", "Горизонтальный отскок", color="#FF00FF", life=1150, width=0.8),
        ]},
        {"id": "tide", "name": "Лунный прилив", "duration": 5200, "layers": [
            layer("tidewave", "wave", "Прилив", color="#0000FF", color2="#00FFFF"),
            layer("spark", "press", "Белая искра", color="#FFFFFF", life=360),
        ]},
        {"id": "copper", "name": "Медный импульс", "duration": 3400, "layers": [
            layer("copperglow", "breath", "Оранжевый импульс", color="#FF8000", color2="#000000"),
            layer("copperwave", "bounce", "Отскок", color="#FFFF00", life=990),
            layer("copperripple", "ripple", "Красное кольцо", color="#FF0000", life=620),
        ]},
        {"id": "signal", "name": "Сигнальные огни", "duration": 2100, "layers": [
            layer("signalwave", "wave", "Красный и синий", color="#FF0000", color2="#0000FF"),
            layer("signalwhite", "press", "Белая вспышка", color="#FFFFFF", life=280),
        ]},
        {"id": "laser", "name": "Лазерная линия", "duration": 3200, "layers": [
            layer("laserring", "contour", "Зелёный контур", color="#00FF00", color2="#00FF00", width=2),
            layer("laserbar", "bounce", "Пурпурный отскок", color="#FF00FF", width=0.55, speed=1.6, life=800),
        ]},
        {"id": "redline", "name": "Красный рубеж", "duration": 2600, "layers": [
            layer("redring", "contour", "Красный след", color="#FF0000", color2="#FF0000", width=1.5),
            layer("redpress", "press", "Белая клавиша", color="#FFFFFF", life=250),
        ]},
        {"id": "arctic", "name": "Арктика", "duration": 4300, "layers": [
            layer("snow", "solid", "Белый фон", color="#FFFFFF"),
            layer("ice", "bounce", "Синий отскок", color="#0000FF", life=1300),
            layer("icewave", "ripple", "Бирюзовая рябь", color="#00FFFF", life=1100, width=1.25),
        ]},
        {"id": "duet", "name": "Неоновый дуэт", "duration": 3700, "layers": [
            layer("duetwave", "wave", "Пурпур и бирюза", color="#FF00FF", color2="#00FFFF"),
            layer("duetedge", "contour", "Зелёный контур", color="#00FF00", color2="#00FF00", width=1.2),
            layer("duetpress", "press", "Жёлтая вспышка", color="#FFFF00", life=400),
        ]},
        {"id": "metronome", "name": "Янтарный метроном", "duration": 1900, "layers": [
            layer("goldpulse", "breath", "Жёлтый пульс", color="#FFFF00", color2="#000000", scope="edge"),
            layer("goldbounce", "bounce", "Красная линия", color="#FF0000", life=800),
        ]},
        {"id": "wasd", "name": "Сигнал WASD", "duration": 3600, "layers": [
            layer("wasdzone", "solid", "WASD", color="#00FF00", scope="pick", targets=wasd),
            layer("wasdripple", "ripple", "Рябь от WASD", color="#0000FF", trigger="pick", sources=wasd, life=970),
            layer("wasdbounce", "bounce", "Отскок от WASD", color="#FF00FF", trigger="pick", sources=wasd, life=800),
        ]},
        {"id": "arrows", "name": "Бегущие стрелки", "duration": 1680, "layers": [
            layer("arrowplane", "solid", "Белые стрелки", color="#FFFFFF", scope="pick", targets=arrows),
            layer("arrowframes", "frames", "Цвет по кругу", frames=arrow_frames, interpolation="hold"),
            layer("arrowpress", "press", "Вспышка", color="#FF00FF", life=360),
        ]},
        {"id": "rgbrows", "name": "Шесть RGB-рядов", "duration": 2400, "layers": [
            layer("rowframes", "frames", "Ряды по очереди", frames=rgb_frames, interpolation="hold"),
            layer("rowbounce", "bounce", "Белые лучи", color="#FFFFFF", life=750, width=0.75),
        ]},
        {"id":"polar-radar","name":"Полярный радар","duration":5100,"tags":["Неон","Игры"],"layers":[
            layer("radar","radar","Сканирующий луч",scope="keys",color="#00FF00",color2="#00FFFF"),
            layer("edge-hud","contour_chase","Сканер контура",color="#00FF00",color2="#00FFFF",width=.8),
            layer("arc","reactive_sonar","Двойной импульс",color="#FFFFFF",speed=1.5),
        ]},
        {"id":"plasma-window","name":"Окно плазмы","duration":4700,"tags":["Неон","Реактивные"],"layers":[
            layer("spark-window","ripple","Маска от нажатия",mask_only=True,width=1.12,life=1250),
            layer("plasma","plasma","Скрытая плазма",scope="keys",mask={"mode":"alpha","layer_id":"spark-window"},
                  palette=[{"pos":0,"color":"#FF0000"},{"pos":.5,"color":"#FF00FF"},{"pos":1,"color":"#00FFFF"}]),
            layer("trail","contour_chase","Граница",color="#0000FF",color2="#00FFFF",speed=.6,width=.6),
        ]},
        {"id":"desk-scene","name":"Рабочий свет","duration":8200,"tags":["Работа","Тихие"],"layers":[
            layer("desk-group","group","Рабочий фон",scope="keys",children=[
                layer("desk-board","solid","Белые клавиши",color="#FFFFFF"),
                layer("f-row","solid","F-ряд",color="#00FFFF",scope="custom",targets=["f_row"]),
                layer("arrows-light","solid","Стрелки",color="#00FF00",scope="custom",targets=["arrows"]),
            ]),
            layer("desk-flash","reactive_fade","Вспышка",color="#FF00FF",color2="#0000FF",life=540),
        ]},
        {"id":"bass-spectrum","name":"Бас и спектр","duration":4800,"tags":["Аудио","Неон"],"layers":[
            layer("analyzer","audio_spectrum","Анализатор",scope="keys",palette=[
                {"pos":0,"color":"#FF0000"},{"pos":.33,"color":"#FFFF00"},{"pos":.66,"color":"#00FF00"},{"pos":1,"color":"#00FFFF"}]),
            layer("stereo","audio_pulse","Уровень сигнала",scope="edge",color="#00FF00",color2="#FF0000"),
            layer("audio-pulse","audio_ripple","Басовая рябь",scope="keys",color="#FF00FF",color2="#0000FF"),
        ]},
    )]



@dataclass(frozen=True)
class Strike:
    key: int
    at: float


from compositor import Renderer
