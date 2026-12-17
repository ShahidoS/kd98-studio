"""Versioned effect interchange and one-time migration of the original presets."""

from io import BytesIO
import json
import math
import uuid
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile

from engine import BLENDS, EFFECTS, HEX, defaults, normalize
from catalog import CATALOG
from effect_schema import BINDINGS, CONDITIONS, EASINGS, LIMITS, MASKS, SPACES, TARGETS, TRIGGERS, compatible_layer
from geometry import NAMES, LIGHTS, select
from keys import CODE_TO_KEY


FORMAT = "kd98-studio.scene"
PACK_FORMAT = "kd98-studio.pack"
LEGACY_FORMAT = "akko-studio.scene"
LEGACY_PACK_FORMAT = "akko-studio.pack"
VERSION = 3
PRESET_VERSION = 12
LEGACY_PRESET_IDS = {
    "contour", "tide", "copper", "signal", "laser", "redline", "arctic", "duet", "metronome",
    "wasd", "arrows", "rgbrows", "polar-radar", "plasma-window", "desk-scene", "bass-spectrum",
    "fps-prism", "fps-comets",
}


def library_from_profile(profile):
    if profile is None:
        return {scene["id"]: scene for scene in defaults()}
    scenes = {scene["id"]: scene for item in profile["scenes"] if (scene := normalize(item))}
    version = profile.get("presetVersion")
    if version == PRESET_VERSION or type(version) is int and version > PRESET_VERSION:
        return scenes
    if profile.get("presetVersion") in (5,6,7,8,9,10,11):
        previous = {s["id"]: s for s in defaults(profile["presetVersion"])}
        current = library_from_profile(None)
        rules = profile.get("rules") if isinstance(profile.get("rules"), list) else []
        in_use = {profile.get("active"), *(rule.get("scene") for rule in rules if isinstance(rule, dict))}
        for key, scene in list(scenes.items()):
            if key in previous and {**scene, "favorite":False} == previous[key]:
                if key in current:
                    scenes[key] = {**current[key], "favorite":scene["favorite"]}
                elif not scene["favorite"] and key not in in_use:
                    del scenes[key]  # a retired preset the user never touched
                else:
                    scenes[key] = {**scene, "tags":[tag for tag in scene["tags"] if tag != "Новое"]}
        for key, scene in current.items():
            if key not in previous:
                scenes.setdefault(key, scene)
        return scenes
    return {**library_from_profile(None),
            **{key: scene for key, scene in scenes.items() if key not in LEGACY_PRESET_IDS}}


def parse_scene(raw):
    if not isinstance(raw, dict) or not isinstance(raw.get("layers"), list):
        raise ValueError("В JSON должен быть объект сцены со списком layers.")
    version = raw.get("version", VERSION)
    if raw.get("format", FORMAT) not in (FORMAT, LEGACY_FORMAT) or type(version) is not int or version not in (1, 2, VERSION):
        raise ValueError("Формат JSON не поддерживается. Используй шаблон KD98 Studio.")
    duration = raw.get("duration", 4000)
    if type(duration) is not int or not 500 <= duration <= 60000:
        raise ValueError("duration должен быть целым числом от 500 до 60000 мс.")
    if len(raw["layers"]) > 32:
        raise ValueError("В сцене допускается до 32 слоёв.")
    if raw.get("colorMode", "exact") not in ("exact", "smooth"):
        raise ValueError('colorMode должен быть "exact" или "smooth".')

    def is_color(value):
        return isinstance(value, str) and bool(HEX.fullmatch(value))

    ids = set()
    masks = {}
    def check(layer, label, depth=0):
        nonlocal count
        count += 1
        layer = compatible_layer(layer)
        prefix = f"Слой {label}. "
        if count > 32 or depth > 5:
            raise ValueError("В сцене допускается до 32 слоёв и 5 уровней вложенности.")
        if not isinstance(layer, dict) or layer.get("kind") not in EFFECTS:
            raise ValueError(prefix + "неизвестный kind.")
        for field in ("color", "color2"):
            if field in layer and not is_color(layer[field]):
                raise ValueError(prefix + f"{field} должен быть цветом #RRGGBB.")
        for field, choices in (("scope", TARGETS), ("trigger", TRIGGERS), ("blend", BLENDS), ("clock", ("scene","continuous")),
                               ("interpolation", ("hold", "smooth")), ("color_space", SPACES), ("easing", EASINGS)):
            if field in layer and layer[field] not in choices:
                raise ValueError(prefix + f"неподдерживаемое значение {field}.")
        for field,low,high in (("cycles",1,32),("period_ms",250,600000)):
            if field in layer and (type(layer[field]) is not int or not low <= layer[field] <= high):
                raise ValueError(prefix + f"{field} должен быть целым числом от {low} до {high}.")
        for field in ("targets", "sources"):
            if field in layer and (not isinstance(layer[field], list) or any(
                    not select([key]) for key in layer[field])):
                raise ValueError(prefix + f"{field} содержит неизвестный индекс, клавишу или группу.")
        if "palette" in layer:
            palette = layer["palette"]
            if not isinstance(palette, list) or not 2 <= len(palette) <= 8 or any(
                not isinstance(stop, dict) or type(stop.get("pos")) not in (int,float)
                or not 0 <= stop["pos"] <= 1 or not is_color(stop.get("color")) for stop in palette
            ) or len({stop["pos"] for stop in palette}) != len(palette):
                raise ValueError(prefix + "palette должен содержать от 2 до 8 уникальных стопов с цветом #RRGGBB.")
        if isinstance(layer.get("id"),str):
            if layer["id"] in ids:
                raise ValueError(prefix + "повторяющийся ID.")
            ids.add(layer["id"])
        if "mask" in layer:
            mask = layer["mask"]
            if not isinstance(mask,dict) or mask.get("mode","alpha") not in MASKS or not isinstance(mask.get("layer_id"), str):
                raise ValueError(prefix + "неверный формат маски.")
            if mask["layer_id"] == layer.get("id"):
                raise ValueError(prefix + "слой не может маскировать сам себя.")
            if isinstance(layer.get("id"), str):
                masks[layer["id"]] = mask["layer_id"]
        if "bindings" in layer and (not isinstance(layer["bindings"], list) or len(layer["bindings"])>12 or any(
                not isinstance(binding,dict) or not isinstance(binding.get("param"),str)
                or binding["param"] not in LIMITS or binding.get("source") not in BINDINGS for binding in layer["bindings"])):
            raise ValueError(prefix + "bindings должен содержать известные параметры и источники.")
        if "conditions" in layer and (not isinstance(layer["conditions"],list) or len(layer["conditions"])>12 or any(
                not isinstance(rule,dict) or rule.get("kind") not in CONDITIONS for rule in layer["conditions"])):
            raise ValueError(prefix + "conditions должен содержать известные правила.")
        if layer["kind"] == "group":
            children = layer.get("children", [])
            if not isinstance(children, list):
                raise ValueError(prefix + "children должен быть списком.")
            for index, child in enumerate(children, 1):
                check(child,f"{label}.{index}",depth+1)
        for field, low, high in (("opacity", 0, 100), ("speed", 0.15, 3), ("width", 0.35, 4),
                                 ("life", 150, 3000)):
            if field in layer:
                value = layer[field]
                if type(value) not in (float, int) or not low <= value <= high or not math.isfinite(value):
                    raise ValueError(prefix + f"{field} должен быть числом от {low} до {high}.")
        if layer["kind"] != "frames":
            return
        frames = layer.get("frames", [])
        if not isinstance(frames, list) or len(frames) > 120:
            raise ValueError(prefix + "frames должен быть списком длиной до 120 кадров.")
        used_times = set()
        for index, frame in enumerate(frames, 1):
            frame_prefix = prefix + f"кадр {index}, "
            at = frame.get("at") if isinstance(frame, dict) else None
            if type(at) is not int or not 0 <= at < duration or at in used_times:
                raise ValueError(frame_prefix + "at должен быть уникальным временем в пределах сцены.")
            used_times.add(at)
            colors = frame.get("colors")
            if not isinstance(colors, dict):
                raise ValueError(frame_prefix + "colors должен быть объектом с цветами клавиш.")
            for key, value in colors.items():
                index = int(key) if isinstance(key,str) and key.isascii() and key.isdecimal() and len(key)<=3 else NAMES.get(key)
                if (type(index) is not int or not 0 <= index < len(LIGHTS) or not is_color(value)):
                    raise ValueError(frame_prefix + f"неверная запись colors для позиции {key}.")
    count = 0
    for row, layer in enumerate(raw["layers"],1):
        check(layer,str(row))
    for label in masks:
        seen = set()
        while label in masks:
            if label in seen or masks[label] not in ids:
                raise ValueError("Не найдена маска или маски образуют цикл.")
            seen.add(label)
            label = masks[label]
    return normalize(dict(raw, id=uuid.uuid4().hex))


def template():
    g = CODE_TO_KEY["KeyG"]
    f, h = (str(CODE_TO_KEY[code]) for code in ("KeyF", "KeyH"))
    return {
        "format": FORMAT,
        "version": VERSION,
        "name": "Шаблон эффектов",
        "duration": 4000,
        "colorMode": "exact",
        "layers": [
            {"kind": "solid", "name": "Чёрный фон", "color": "#000000", "scope":"keys"},
            {"kind": "contour", "name": "Два цвета по контуру", "color": "#00FF00", "color2": "#0000FF",
             "rainbow": False, "speed": 1, "width": 1.6},
            {"kind": "ripple", "name": "Рябь от G", "trigger": "pick", "sources": [g],
             "color": "#00FFFF", "life": 950, "width": 1.1},
            {"kind": "bounce", "name": "Отскок от G", "trigger": "pick", "sources": [g],
             "color": "#FF00FF", "life": 1100, "width": 0.8},
            {"kind": "contour_chase", "name": "Пример для цифрового блока", "scope":"custom", "targets":["numpad"],
             "palette":[{"pos":0,"color":"#FF00FF"},{"pos":.5,"color":"#00FFFF"},{"pos":1,"color":"#FFFFFF"}]},
            {"kind": "frames", "name": "Пример ключевых кадров", "on": False, "interpolation": "hold",
             "frames": [{"at": 0, "colors": {f: "#FF0000"}}, {"at": 500, "colors": {h: "#FFFF00"}}]},
        ],
        "_guide": {
            "order": "Слои перечислены от нижнего к верхнему. В exact верхний активный слой задаёт цвет клавиши.",
            "colorMode": {"exact": "Заданный #RRGGBB или ближайшая ступень палитры. Без ослабления и интерполяции.",
                          "smooth": "Плавное смешивание, только если выбрано явно."},
            "units": {"duration": "мс", "life": "мс", "at": "мс", "speed": "множитель от 0.15 до 3"},
            "clock": {"scene":"cycles задаёт 1–32 целых прохода за длину сцены. Строб подбирает число вспышек по частоте.",
                      "continuous":"period_ms задаёт шаг времени 250–600000 мс, speed меняет темп. Время идёт во время паузы и перемотки."},
            "kind": {kind: item["name"] for kind,item in CATALOG.items()},
            "scope": list(TARGETS), "trigger":list(TRIGGERS), "color_space":list(SPACES),
            "example_binding": {"param":"speed","source":"lfo.sine","min":.5,"max":2},
            "example_condition": {"kind":"time_range","start":"23:00","end":"07:00"},
            "example_mask": {"mode":"luma","layer_id":"id-слоя-маски"},
            "frames": "at задаёт время. В colors ключ — индекс клавиши строкой. Пропуск означает прозрачную позицию.",
            "keyIndices": CODE_TO_KEY,
        },
    }


def export_pack(scenes):
    target = BytesIO()
    with ZipFile(target, "w", ZIP_DEFLATED) as archive:
        payload = {"format":PACK_FORMAT,"version":1,
                   "scenes":[{**scene,"format":FORMAT,"version":VERSION} for scene in scenes]}
        archive.writestr("scenes.json",json.dumps(payload,ensure_ascii=False,indent=2))
    return target.getvalue()


def import_pack(body):
    try:
        with ZipFile(BytesIO(body)) as archive:
            if len(archive.infolist()) != 1:
                raise ValueError("В наборе ожидается один файл scenes.json.")
            file = archive.getinfo("scenes.json")
            if file.file_size > 8_000_000:
                raise ValueError("Набор сцен слишком велик.")
            payload = json.loads(archive.read(file))
        if (not isinstance(payload,dict) or payload.get("format") not in (PACK_FORMAT, LEGACY_PACK_FORMAT) or payload.get("version")!=1
                or not isinstance(payload.get("scenes"),list) or not 1<=len(payload["scenes"])<=100):
            raise ValueError("Некорректный формат набора сцен.")
        return [parse_scene(scene) for scene in payload["scenes"]]
    except (BadZipFile,KeyError,UnicodeError,RuntimeError) as error:
        raise ValueError("Не удалось прочитать набор .rgbpack.") from error
