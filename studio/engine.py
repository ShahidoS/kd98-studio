"""Scene model and shared renderer for the Windows preview and USB output."""

from dataclasses import dataclass
import math
import re
import uuid

from catalog import CATALOG, EFFECTS
from effect_schema import BLENDS, TARGETS, TRIGGERS, compatible_layer, normalized_extras, scenes_settings
from geometry import DEVICE_LAYOUT, KEYS, LIGHTS, NAMES, ROOT, select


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
        raw = compatible_layer(raw)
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
            "scope": one_of(raw.get("scope"), TARGETS, "all"),
            "targets": list(select(raw.get("targets"))),
            "trigger": one_of(raw.get("trigger"), TRIGGERS, "all"),
            "sources": list(select(raw.get("sources"))),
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
    result = {
        "id": identifier(scene.get("id")), "name": text(scene.get("name"), "Без названия", 65),
        "duration": duration, "colorMode": one_of(scene.get("colorMode"), {"exact", "smooth"}, "exact"),
        "favorite": scene.get("favorite") is True,
        "tags": list(dict.fromkeys(text(tag, "", 24) for tag in scene["tags"][:12] if isinstance(tag, str) and tag.strip()))
        if isinstance(scene.get("tags"), list) else [],
        "settings": scenes_settings(scene.get("settings"), number, color), "layers": layers,
    }

    fps = scene.get("usbFps")
    device = DEVICE_LAYOUT["device"]
    if type(fps) is int and device["usb_min_fps"] <= fps <= device["usb_fps"]:
        result["usbFps"] = fps
    return result


def defaults():
    def layer(key, kind, name, **params):
        return {"id": key, "kind": kind, "name": name, "color_space": "rgb", **params}

    def preset(key, name, fps, duration, *layers, brightness=.8):
        return normalize({
            "id": key, "name": name, "duration": duration, "usbFps": fps,
            "colorMode": "smooth", "tags": [f"{fps} FPS"],
            "settings": {"brightness": brightness}, "layers": list(layers),
        })

    return [
        preset("spectral-turbine", "Спектральная турбина", 90, 2600,
            layer("rotor", "wave_spiral", "Ротор", cycles=2, color="#4818D9", color2="#FF387A",
                  palette=[{"pos": 0, "color": "#210C61"}, {"pos": .25, "color": "#4818D9"},
                           {"pos": .49, "color": "#21DAFF"}, {"pos": .7, "color": "#F5FFAB"},
                           {"pos": 1, "color": "#FF387A"}]),
            layer("glint", "scanner", "Диагональный блик", cycles=1, angle=-24, width=.46,
                  opacity=69, color="#DDFBFF", color2="#FFF6DD")),
        preset("beam-duel", "Дуэль лучей", 90, 2100,
            layer("sky", "solid", "Тёмный индиго", color="#180D31"),
            layer("beams", "double_scanner", "Бирюзовый и малиновый лучи", cycles=2, angle=10, width=.72,
                  color="#2FFFF0", color2="#FF187E"),
            layer("perimeter", "contour_chase", "Янтарный след", cycles=2, reverse=True, width=1.6,
                  color="#FFE9A0", color2="#A739FF")),
        preset("binary-orbit", "Двойная орбита", 90, 3200,
            layer("waves", "wave_interference", "Пересечение волн", cycles=3,
                  color="#0F0640", color2="#FF6044",
                  palette=[{"pos": 0, "color": "#0F0640"}, {"pos": .36, "color": "#2E31C9"},
                           {"pos": .68, "color": "#E82B85"}, {"pos": 1, "color": "#FFBA62"}]),
            layer("ring", "wave_radial", "Холодное кольцо", cycles=4, blend="screen", opacity=39,
                  color="#05071C", color2="#41CDFF")),
        preset("vector-radar", "Векторный радар", 90, 3400,
            layer("radar-ground", "gradient_shift", "Экран радара", cycles=1,
                  color="#030D20", color2="#143A33"),
            layer("sweep", "radar", "Изумрудный луч", cycles=3,
                  color="#E2FFE9", color2="#21F39E"),
            layer("rim", "contour_chase", "Метка на границе", cycles=3, width=.8,
                  color="#A2FFB4", color2="#086C66")),
        preset("plasma-vortex", "Вихрь плазмы", 90, 3000,
            layer("plasma", "plasma", "Горячее ядро", cycles=3, color="#210044", color2="#FFAF43",
                  palette=[{"pos": 0, "color": "#210044"}, {"pos": .42, "color": "#8430E7"},
                           {"pos": .7, "color": "#FF3175"}, {"pos": 1, "color": "#FFAF43"}]),
            layer("facets", "kaleidoscope", "Вращающиеся грани", cycles=4, blend="screen", opacity=43,
                  color="#090014", color2="#47DBFF")),
        preset("boreal-light", "Северное сияние", 60, 8500,
            layer("sky", "solid", "Полярное небо", color="#110B38"),
            layer("curtain", "aurora", "Зелёная лента", clock="scene",
                  color="#6F38E3", color2="#3BFFC3"),
            layer("reflection", "wave_linear", "Отражение", blend="screen", opacity=26, angle=90,
                  color="#010211", color2="#268DCD")),
        preset("reef-glow", "Подводный свет", 60, 7200,
            layer("depth", "gradient_shift", "Переход в глубину", color="#061147", color2="#075C73"),
            layer("caustics", "water_caustics", "Водяные блики", clock="scene", cycles=2,
                  color="#1AB3D4", color2="#CBFFF4")),
        preset("desert-sunset", "Закат в пустыне", 60, 9000,
            layer("sky", "gradient_shift", "Час перед сумерками", color="#421175", color2="#FF924A",
                  palette=[{"pos": 0, "color": "#421175"}, {"pos": .44, "color": "#DD4381"},
                           {"pos": 1, "color": "#FF924A"}]),
            layer("dust", "wind_gust", "Песчаная дымка", clock="scene", width=2.1, angle=15, opacity=45,
                  color="#C75E5A", color2="#FFD58C")),
        preset("midnight-rain", "Ночной дождь", 60, 6400,
            layer("street", "wave_linear", "Мокрый асфальт", angle=90, color="#080C20", color2="#292C62"),
            layer("drops", "rain", "Косой дождь", clock="scene", cycles=2, angle=72, width=.62,
                  color="#426FFF", color2="#9FFFEA"),
            layer("puddles", "ripple", "Круги от клавиш", blend="screen",
                  color="#A1E9FF", color2="#5D6DEC", width=1.0, life=950)),
        preset("ember-hearth", "Тёплый камин", 60, 7400,
            layer("coals", "breath", "Тлеющие угли", color="#250811", color2="#532016"),
            layer("warmth", "wave_linear", "Жар у основания", angle=90, color="#27100B", color2="#F95B0F",
                  opacity=55),
            layer("sparks", "embers", "Золотистые искры", clock="scene", cycles=2, width=.78,
                  color="#F45B16", color2="#FFE382")),
        preset("glacial-rings", "Ледяные кольца", 60, 4500,
            layer("ice", "wave_radial", "Кольца на льду", cycles=2, color="#0D3F9F", color2="#CBF9FF",
                  palette=[{"pos": 0, "color": "#0D3F9F"}, {"pos": .6, "color": "#5EE1F3"},
                           {"pos": 1, "color": "#CBF9FF"}]),
            layer("fracture", "reactive_sonar", "Кольцо от нажатия", blend="screen",
                  color="#D1FBFF", color2="#4F86FF", life=1300)),
        preset("sakura-drift", "Лепестки сакуры", 60, 10000,
            layer("garden", "gradient_shift", "Лиловый сад", color="#2D154E", color2="#A44175"),
            layer("petals", "snow", "Летящие лепестки", clock="scene", angle=62, width=.82,
                  color="#FFF1F2", color2="#FF92BD")),
        preset("copper-circuit", "Медная схема", 60, 5600,
            layer("board", "wave_diamond", "Свет на дорожках", color="#27101F", color2="#AC5A29"),
            layer("trace", "contour_chase", "Импульс по краям", cycles=2, width=1.4,
                  color="#FFF4B0", color2="#DE4A1E"),
            layer("contact", "reactive_fade", "Подсветка контакта", color="#FFCE79", color2="#8C3852", life=720)),
        preset("neon-crosswind", "Неоновый ветер", 60, 5200,
            layer("backlight", "gradient_shift", "Ультрафиолетовый фон", color="#120C49", color2="#6C1982"),
            layer("gust", "wind_gust", "Бирюзовые полосы", clock="scene", cycles=3, angle=-24,
                  color="#4A60FF", color2="#68FFE0")),
        preset("typing-echo", "Эхо клавиш", 60, 6300,
            layer("ambient", "wave_linear", "Приглушённый фон", color="#160F2D", color2="#2C3B6C",
                  angle=18),
            layer("flash", "press", "Золотой свет под пальцами", color="#FFD997", color2="#FF7C59", life=450),
            layer("echo", "bounce", "Эхо вдоль ряда", color="#9B58F8", color2="#83CBFC", width=.9, life=1200)),
    ]


@dataclass(frozen=True)
class Strike:
    key: int
    at: float


from compositor import Renderer
