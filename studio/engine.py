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


# Presets of earlier sets that looked and worked like their neighbours. They are
# left out of the current set and an unedited copy is removed on migration.
RETIRED = ("desk-linen", "arena-mint", "violet-mist", "deep-current", "after-hours",
           "browser-tabs", "spreadsheet", "focus-breath", "quiet-night")


def defaults(version=12):
    def layer(key, kind, name, **params):
        return {"id": key, "kind": kind, "name": name, "color_space": "rgb", **params}

    def preset(key, name, fps, duration, *layers, brightness=.8):
        return normalize({
            "id": key, "name": name, "duration": duration, "usbFps": fps,
            "colorMode": "smooth", "tags": [f"{fps} FPS"],
            "settings": {"brightness": brightness}, "layers": list(layers),
        })

    scenes = [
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
    if version == 5:
        return scenes

    # Keep the original definitions available to identify unedited v5 scenes.
    groups = ["Динамика"] * 5 + ["Атмосфера"] * 3 + ["Нажатия", "Атмосфера",
              "Нажатия", "Атмосфера", "Нажатия", "Динамика", "Нажатия"]
    for scene, group in zip(scenes, groups):
        scene["tags"].insert(0, group)
        # Leave headroom for overlapping highlights, especially on the fast presets.
        for item in scene["layers"]:
            if item["kind"] in ("scanner", "double_scanner", "radar", "water_caustics",
                                "snow", "embers", "rain", "contour_chase", "wind_gust"):
                item["opacity"] = round(item["opacity"] * .78)
            if item["kind"] in ("kaleidoscope", "plasma", "wave_interference", "radar"):
                item["cycles"] = max(1, item["cycles"] - 1)
            if item["kind"] in ("press", "bounce", "reactive_fade", "reactive_sonar", "ripple"):
                item["life"] = round(item["life"] * .8)
            if item["kind"] == "wave_linear" and item["id"] in ("ambient", "street"):
                item["color2"] = "#394077" if item["id"] == "ambient" else "#233974"
    scenes[0]["duration"] = 3600
    scenes[1]["duration"] = 3000
    scenes[5]["layers"][1]["opacity"] = 86
    scenes[7]["layers"][0]["palette"][1]["color"] = "#DA5071"

    fresh = [
        preset("desk-linen", "Тёплый стол", 60, 12000,
            layer("paper", "gradient_shift", "Слоновая кость", color="#C98552", color2="#FFE3B5"),
            layer("nav", "solid", "Навигация", scope="pick", targets=["arrows","modifiers"],color="#9BE4D0"),
            layer("tap", "reactive_fade", "Отклик", color="#FFFFFF", color2="#FFA761", life=650),brightness=.48),
        preset("night-coding", "Ночная смена", 60, 9500,
            layer("ink", "wave_linear", "Чернила", angle=25, color="#101931", color2="#28577B"),
            layer("tools", "solid", "Модификаторы", scope="pick", targets=["modifiers","arrows"], color="#B57640"),
            layer("trace", "press", "Печать", color="#82F7D8", color2="#468FE1",life=580),brightness=.55),
        preset("arena-mint", "Тактика · WASD", 60, 4400,
            layer("base", "wave_diamond", "Графит",color="#0C1024",color2="#383561"),
            layer("move", "solid", "Движение",scope="pick",targets=["wasd","arrows"],color="#54FFCE"),
            layer("slots", "solid", "Быстрый доступ",scope="pick",targets=["numbers"],color="#FFA45B"),
            layer("tap", "reactive_fade", "Отклик",color="#FFFFFF",color2="#28E4D1",life=390)),
        preset("accounting", "Цифровой блок", 60, 7500,
            layer("slate", "gradient_shift", "Сланец",color="#16243D",color2="#41537A"),
            layer("pad", "wave_linear", "Цифры",scope="pick",targets=["numpad"],angle=90,
                  color="#37AFB4",color2="#C1FFEC"),
            layer("tap", "press", "Ввод",color="#FFAB44",color2="#FFF2BF",life=560)),
        preset("violet-mist", "Сиреневый туман", 60, 10400,
            layer("haze", "plasma", "Туман",color="#310E54",color2="#EA83BC",cycles=1),
            layer("moon", "aurora", "Лунный свет",color="#666CF2",color2="#A7E6FF",blend="screen",opacity=48),
            layer("rings", "ripple", "Круги",color="#FFF4FC",color2="#A079FD",life=1100)),
        preset("deep-current", "Морской маяк", 60, 6200,
            layer("sea", "wave_linear", "Прибой",angle=-12,color="#001431",color2="#096E82"),
            layer("beam", "scanner", "Луч",angle=19,width=1.25,color="#FFF1AA",color2="#FF9354",opacity=84),
            layer("shore", "contour_chase", "Пена",width=2.2,reverse=True,color="#B6FFF7",color2="#24A7CD")),
    ]
    for scene, tag in zip(fresh, ["Работа","Работа","Игры","Работа","Атмосфера","Динамика"]):
        scene["tags"] = [tag, "Новое", "60 FPS"]
    if version == 6:
        return [normalize(s) for s in scenes + fresh]
    for scene in fresh:
        scene["tags"].remove("Новое")

    def accent(name, color, *keys):
        return layer("accent-"+str(keys[0]), "solid", name, color=color, scope="pick", targets=list(keys))

    extra = [
        ("Работа",preset("edit-suite", "Монтажная", 60, 8100,
            layer("desk","gradient_shift","Графит",color="#132539",color2="#3E506B"),
            accent("Прокрутка","#65DFC8","KeyJ","KeyK","KeyL","Space"),
            accent("Вход и выход","#FFBF68","KeyI","KeyO"),
            accent("Монтаж","#F48CA5","KeyC","KeyV","KeyZ","KeyX"),
            layer("echo","reactive_halo","Мягкий свет",color="#FCE9CF",color2="#ACF7FF",life=600))),
        ("Работа",preset("code-brackets","Скобки",60,10900,
            layer("syntax","wave_linear","Синий сланец",angle=20,color="#132637",color2="#446585"),
            accent("Скобки","#FFA869","BracketLeft","BracketRight","Digit9","Digit0"),
            accent("Знаки","#78EBD9","Slash","Backslash","Semicolon","Quote","Backquote","Minus","Equal"),
            accent("Отступы","#CD97FF","Tab","Enter","Backspace"),
            layer("focus","press","Курсор",color="#FFFFEB",color2="#8BCBD7",life=340),brightness=.66)),
        ("Работа",preset("fn-guide","Памятка Fn",60,7200,
            layer("ground","gradient_shift","Лунный свет",color="#10172B",color2="#49416D"),
            accent("Калькулятор и снимок","#FFCB79","KeyJ","KeyP"),
            accent("Навигация","#67D9EC","ArrowLeft","ArrowRight"),
            layer("fn","breath","Fn",scope="pick",targets=["Fn"],color="#5FA589",color2="#95FFD9"),
            layer("pulse","reactive_fade","Под пальцами",color="#F6FAFF",color2="#A59BE2",life=550))),
        ("Игры",preset("party-cooldown","Группа · QWER",60,5300,
            layer("fog","wave_interference","Туман",color="#0F0D26",color2="#382856"),
            accent("Умения","#64F2EB","KeyQ","KeyW","KeyE","KeyR"),
            accent("Заклинания","#FFBD4F","KeyD","KeyF"),
            accent("Предметы","#A793FF","Digit1","Digit2","Digit3","Digit4","Digit5","Digit6"),
            layer("spark","reactive_sparks","Искры",color="#FFCF74",color2="#FFF4E1",life=470))),
        ("Игры",preset("rally-dash","Ночная трасса",60,4600,
            layer("asphalt","wave_linear","Асфальт",angle=90,color="#071324",color2="#264363"),
            layer("rail","contour_chase","Огни трассы",color="#FF4821",color2="#FFD584",cycles=2,width=2.3),
            accent("Управление","#83E0FF","wasd","arrows"),
            accent("Тормоз и переключение","#FF8845","Space","ShiftLeft","KeyQ","KeyE"))),
        ("Атмосфера",preset("after-hours","Красный бархат",60,12000,
            layer("wine","gradient_shift","Бордо",color="#37060B",color2="#B62310"),
            layer("halo","aurora","Медная лента",color="#8F190F",color2="#F77526",opacity=48),
            layer("key","reactive_fade","Янтарь",color="#FFA03B",color2="#9B230C",life=880),brightness=.38)),
        ("Атмосфера",preset("orbital-dust","Млечный Путь",60,11700,
            layer("nebula","wave_spiral","Туманность",color="#080C27",color2="#4D2B85"),
            layer("stars","starfield","Созвездия",clock="scene",color="#88BCFF",color2="#FFFAD9",width=1.15),
            layer("comet","meteor_shower","Кометы",clock="scene",color="#795CFF",color2="#8DFDFF",opacity=63,width=.7))),
        ("Атмосфера",preset("tea-house","Матча",60,9700,
            layer("leaves","wave_linear","Листья",angle=-36,color="#173A34",color2="#8DBB75"),
            layer("foam","lava_lamp","Молочная пенка",clock="scene",color="#709965",color2="#FFEDBB",opacity=80),
            layer("drop","ripple","Капля",color="#F7FFE3",color2="#59B98C",life=1100),brightness=.62)),
        ("Нажатия",preset("porcelain-ink","Чернила на фарфоре",60,8800,
            layer("paper","gradient_shift","Фарфор",color="#819AB6",color2="#E3ECE2"),
            layer("ink","reactive_splash","Кобальтовые капли",color="#102B8F",color2="#2946BE",life=1050),
            layer("tip","press","Перо",color="#100C39",color2="#172471",life=550),brightness=.55)),
        ("Нажатия",preset("laser-loom","Лазерные нити",60,6000,
            layer("silk","wave_diamond","Тёмный шёлк",color="#0A0925",color2="#43214C"),
            layer("weft","reactive_row","Горизонталь",color="#1EF7D7",color2="#326FFF",life=780),
            layer("warp","reactive_col","Вертикаль",blend="screen",color="#FF4995",color2="#C04DFF",life=640),
            layer("pin","press","Точка касания",color="#FFF4E1",color2="#DDC9FF",life=270))),
    ]
    for tag, scene in extra:
        scene["tags"] = [tag, "Новое", "60 FPS"]
    extra = [item for _, item in extra]
    if version == 7:
        return [normalize(s) for s in scenes + fresh + extra]
    for scene in extra:
        scene["tags"].remove("Новое")

    latest = [
        ("Работа",preset("browser-tabs","Вкладки",60,9000,
            layer("page","gradient_shift","Ночная страница",color="#0E1830",color2="#2F4670"),
            accent("Переключение","#5CF0D2","ControlLeft","Tab"),
            accent("Открыть и закрыть","#FFB75E","KeyT","KeyW","KeyN"),
            accent("Адрес и обновление","#F58AB4","KeyL","KeyR","F5"),
            accent("Вкладки по номеру","#8FA8FF","Digit1","Digit2","Digit3","Digit4","Digit5","Digit6","Digit7","Digit8","Digit9"),
            layer("tap","reactive_fade","Отклик",color="#FFFFFF",color2="#7FD8FF",life=420),brightness=.6)),
        ("Работа",preset("spreadsheet","Таблицы",60,8400,
            layer("sheet","gradient_shift","Зелёная сетка",color="#0F2A22",color2="#2F6650"),
            layer("pad","wave_linear","Цифровой блок",scope="pick",targets=["numpad"],angle=90,
                  color="#4FC79A",color2="#D8FFE9"),
            accent("Переход по ячейкам","#FFD27A","Tab","Enter","arrows"),
            accent("Правка","#FF8F6B","F2","Delete","Backspace"),
            layer("tap","press","Ввод",color="#FFFFFF",color2="#9DF0C4",life=480),brightness=.58)),
        ("Работа",preset("focus-breath","Фокус",60,7000,
            layer("calm","gradient_shift","Спокойная вода",color="#123A4A",color2="#3FA7A0"),
            layer("pulse","breath","Ровное дыхание",color="#1D5560",color2="#7FE0D2",opacity=40),
            layer("tap","reactive_fade","Мягкий отклик",color="#E9FFFA",color2="#5CC9C0",life=700),brightness=.42)),
        ("Игры",preset("shooter-loadout","Шутер · WASD",60,4200,
            layer("steel","wave_diamond","Сталь",color="#150C12",color2="#3D2230"),
            layer("move","solid","Движение",scope="pick",targets=["wasd"],color="#FF5A4F"),
            accent("Действия","#FFC857","KeyR","KeyE","KeyF","KeyG","KeyQ"),
            accent("Бег, присед, прыжок","#62D6FF","ShiftLeft","ControlLeft","Space"),
            accent("Оружие","#C9A3FF","Digit1","Digit2","Digit3","Digit4","Digit5"),
            layer("hit","reactive_fade","Отклик",color="#FFFFFF",color2="#FF7A5C",life=320))),
        ("Игры",preset("survival-hotbar","Выживание · хотбар",60,6800,
            layer("forest","wave_linear","Лес",angle=35,color="#0D1F14",color2="#2F5233"),
            accent("Хотбар","#FF9F45","Digit1","Digit2","Digit3","Digit4","Digit5","Digit6"),
            accent("Инвентарь, карта, действие","#7FE3C4","Tab","KeyG","KeyE"),
            layer("move","solid","Движение",scope="pick",targets=["wasd"],color="#E8F3D6"),
            accent("Бег, присед, прыжок","#D7B26A","ShiftLeft","ControlLeft","Space"),
            layer("spark","reactive_sparks","Искры костра",color="#FFB347",color2="#FFF0C9",life=520))),
        ("Атмосфера",preset("quiet-night","Тихая ночь",60,12000,
            layer("ember","gradient_shift","Угли",color="#2A1206",color2="#7A3A12"),
            layer("tap","reactive_fade","Тёплый след",color="#FFC98A",color2="#8A3F14",life=900),brightness=.22)),
    ]
    for tag, scene in latest:
        scene["tags"] = [tag, "Новое", "60 FPS"]
    latest = [item for _, item in latest]
    if version == 8:
        return [normalize(s) for s in scenes + fresh + extra + latest]
    for scene in latest:
        scene["tags"].remove("Новое")
    current = [s for s in scenes + fresh + extra + latest if s["id"] not in RETIRED]
    if version == 9:
        return [normalize(s) for s in current]
    # Live game data: health on 1…0, armour on the F row, the clip on R, the bomb timer on the numpad.
    hud = preset("game-hud", "Игровой HUD · CS2, Dota 2", 60, 9000,
        layer("floor", "gradient_shift", "Тёмный фон", color="#070B14", color2="#141C2E"),
        layer("move", "solid", "Движение", scope="pick", targets=["wasd"], color="#2B4FA8"),
        accent("Бег, присед, прыжок", "#1F6F8C", "ShiftLeft", "ControlLeft", "Space"),
        layer("hud", "game_state", "Здоровье, броня, патроны, бомба", color="#FF2A1F", color2="#35D07F"),
        layer("tap", "reactive_fade", "След нажатия", color="#FFFFFF", color2="#5B7CFF", life=420), brightness=.7)
    hud["tags"] = ["Игры", "60 FPS"]
    if version == 10:
        return [normalize(s) for s in current + [hud]]
    # Still light that carries information: nothing moves, nothing reacts, colours are muted.
    def still(key, name, *layers, brightness=.45):
        scene = preset(key, name, 60, 4000, *layers, brightness=brightness)
        scene["tags"] = ["Спокойные", "60 FPS"]
        return scene
    calm = [
        still("calm-zones", "Зоны клавиатуры",
            layer("base", "solid", "Буквы", color="#1E242C"),
            layer("frow", "solid", "Ряд F", scope="pick", targets=["f_row"], color="#2B6A86"),
            layer("digits", "solid", "Цифры", scope="pick", targets=["numbers"], color="#5C6B7A"),
            layer("pad", "solid", "Цифровой блок", scope="pick", targets=["numpad"], color="#4A4E8C"),
            layer("mods", "solid", "Модификаторы", scope="pick", targets=["modifiers"], color="#7A4A26"),
            accent("Стрелки и навигация", "#3C7D5C", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight",
                   "Delete", "Insert", "PageUp", "PageDown"),
            accent("Ввод и отмена", "#B38A3A", "Enter", "NumpadEnter", "Backspace", "Escape", "Space")),
        still("calm-touch-typing", "Слепая печать · зоны пальцев",
            layer("base", "solid", "Остальные клавиши", color="#12161B"),
            accent("Левый мизинец", "#8A4A6A", "Backquote", "Digit1", "Tab", "KeyQ", "CapsLock", "KeyA", "ShiftLeft", "KeyZ"),
            accent("Левый безымянный", "#8A6A32", "Digit2", "KeyW", "KeyS", "KeyX"),
            accent("Левый средний", "#4F7F3A", "Digit3", "KeyE", "KeyD", "KeyC"),
            accent("Левый указательный", "#2F7A7A", "Digit4", "Digit5", "KeyR", "KeyT", "KeyG", "KeyV", "KeyB"),
            accent("Правый указательный", "#2F5F9A", "Digit6", "Digit7", "KeyY", "KeyU", "KeyH", "KeyN", "KeyM"),
            accent("Правый средний", "#4F7F3A", "Digit8", "KeyI", "KeyK", "Comma"),
            accent("Правый безымянный", "#8A6A32", "Digit9", "KeyO", "KeyL", "Period"),
            accent("Правый мизинец", "#8A4A6A", "Digit0", "Minus", "Equal", "Backspace", "KeyP", "BracketLeft",
                   "BracketRight", "Backslash", "Semicolon", "Quote", "Enter", "Slash", "ShiftRight"),
            accent("Опорные клавиши", "#E8ECF0", "KeyF", "KeyJ"),
            accent("Большие пальцы", "#5C6B7A", "Space")),
        still("calm-shortcuts", "Горячие клавиши · Ctrl",
            layer("base", "solid", "Фон", color="#12161B"),
            accent("Ctrl", "#C98A2B", "ControlLeft", "ControlRight"),
            accent("Копировать, вырезать, вставить", "#3FA36B", "KeyC", "KeyX", "KeyV"),
            accent("Отменить, повторить", "#B5483F", "KeyZ", "KeyY"),
            accent("Сохранить", "#3F7FD0", "KeyS"),
            accent("Найти", "#8E6BC9", "KeyF"),
            accent("Всё, новая вкладка, закрыть", "#5E6A75", "KeyA", "KeyT", "KeyW")),
        still("calm-night", "Ночной минимум",
            layer("base", "solid", "Едва заметный янтарь", color="#1F0F04"),
            accent("Ориентиры", "#9A5A1E", "KeyF", "KeyJ", "Enter", "Escape", "Backspace", "Space", "Numpad5"),
            brightness=.2),
        still("calm-paper", "Ровный тёплый свет",
            layer("base", "solid", "Тёплый белый", color="#FFD2A0"), brightness=.3),
    ]
    if version == 11:
        return [normalize(s) for s in current + [hud] + calm]
    # The side in CS2 picks the base colour: sand for T, the blue above for CT and for games without sides.
    t_side = [{"kind": "game.t"}]
    floor, move, run, state, tap = hud["layers"]
    sided = preset("game-hud", hud["name"], 60, 9000,
        floor, layer("floor-t", "gradient_shift", "Тёмный фон · T", color="#140D05", color2="#2E2110", conditions=t_side),
        move, layer("move-t", "solid", "Движение · T", scope="pick", targets=["wasd"], color="#B8922E", conditions=t_side),
        run, layer("run-t", "solid", "Бег, присед, прыжок · T", scope="pick",
                   targets=["ShiftLeft", "ControlLeft", "Space"], color="#8C6A1F", conditions=t_side),
        state, tap, brightness=.7)
    sided["tags"] = list(hud["tags"])
    return [normalize(s) for s in current + [sided] + calm]


@dataclass(frozen=True)
class Strike:
    key: int
    at: float


from compositor import Renderer
