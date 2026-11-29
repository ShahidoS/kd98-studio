"""Canonical layer catalogue. Metadata is also exposed to the editor."""

GROUPS = {
    "Фоновые": {
        "solid": "Фон", "contour": "Бегущий контур", "wave": "Волна", "breath": "Дыхание",
        "wave_linear": "Линейная волна", "wave_radial": "Радиальная волна", "wave_spiral": "Спираль",
        "wave_diamond": "Ромбовидная волна", "wave_interference": "Интерференция", "breathing": "Дыхание по кривой",
        "gradient_shift": "Вращающийся градиент", "scanner": "Сканер KITT", "double_scanner": "Двойной сканер",
        "radar": "Радар", "clock_sweep": "Секторная заливка", "checkerboard": "Шахматка", "stripes": "Полосы",
        "kaleidoscope": "Калейдоскоп", "prism": "Призма",
    },
    "Частицы": {
        "rain": "Дождь", "snow": "Снегопад", "fire": "Пламя", "embers": "Летящие искры", "bubbles": "Пузырьки",
        "starfield": "Звёздное небо", "meteor_shower": "Звездопад", "lightning": "Гроза", "aurora": "Северное сияние",
        "lava_lamp": "Лава-лампа", "water_caustics": "Каустика воды", "wind_gust": "Порывы ветра",
        "plasma": "Плазма", "perlin_clouds": "Облака", "voronoi": "Вороной", "game_of_life": "Жизнь Конвея",
        "snake_ai": "Змейка", "bouncing_ball": "Шарик DVD", "tetris_fall": "Падающие блоки", "pendulum": "Маятники",
    },
    "Контур и ретро": {
        "contour_chase": "Бегущий периметр", "contour_breathe": "Дышащая рамка", "vignette": "Виньетка",
        "glitch": "Глитч", "tv_static": "Белый шум", "cyber_grid": "Неоновая сетка", "heartbeat": "Сердцебиение",
        "strobe": "Стробоскоп", "marquee": "Бегущая строка",
    },
    "По нажатию": {
        "ripple": "Рябь", "bounce": "Горизонтальный отскок", "press": "Вспышка клавиши",
        "reactive_cross": "Крест", "reactive_x_cross": "Диагональный крест", "reactive_row": "Волна по ряду",
        "reactive_col": "Волна по столбцу", "reactive_diamond": "Расходящийся ромб", "reactive_shockwave": "Ударная волна",
        "reactive_implosion": "Схлопывание", "reactive_splash": "Клякса", "reactive_sonar": "Двойной сонар",
        "reactive_water_sim": "Волновая рябь", "reactive_sparks": "Искры", "reactive_laser": "Лазер",
        "reactive_lightning": "Молния", "reactive_chain": "Цепная связь", "reactive_orbit": "Орбита",
        "reactive_gravity_drop": "Падающая капля", "reactive_confetti": "Конфетти", "reactive_fade": "Остывание",
        "reactive_halo": "Ореол", "reactive_hold_charge": "Накопление заряда", "reactive_toggle": "Переключатель",
        "reactive_invert": "Инверсия фона", "reactive_eraser": "Ластик", "reactive_morph": "Сдвиг фазы",
        "reactive_heatmap": "Тепловая карта", "reactive_wpm_meter": "Скорость печати",
        "reactive_combo_burst": "Комбо-вспышка", "reactive_typewriter": "Печатная машинка",
    },
    "Боковины": {
        "audio_vu_stereo": "Стерео VU-метр", "edge_mirror": "Проекция краёв", "edge_impact": "Отбойник",
        "side_gauge": "Вертикальная шкала", "side_scanner": "Вертикальный сканер",
        "side_hud_status": "Периферийный HUD", "side_waterfall": "Боковой водопад",
    },
    "Источники": {
        "audio_spectrum": "Аудиоспектр", "audio_pulse": "Аудиопульс", "audio_ripple": "Аудиорябь",
        "screen_ambilight": "Ambilight", "media_gif": "Медиа", "custom_shader": "Слой-шейдер", "game_state": "Игровые данные",
    },
    "Композиция": {
        "frames": "Покадровый слой", "group": "Группа слоёв", "adj_blur": "Размытие", "adj_hsl": "Цветокоррекция",
        "adj_mirror": "Зеркало", "adj_invert": "Инверсия", "adj_posterize": "Постеризация",
    },
}
ICONS = {
    "Фоновые": "wave", "Частицы": "press", "Контур и ретро": "contour", "По нажатию": "ripple",
    "Боковины": "bounce", "Источники": "breath", "Композиция": "frames",
}
TONES = ("#7FE3CB", "#EACC9B", "#CCA2EF", "#81CAFA", "#EFA2C9", "#7EAFF2", "#C0C5F4")
CATALOG = {
    kind: {"name": name, "group": group, "icon": ICONS[group], "tone": tone, "color": "#00FFFF"}
    for (group, entries), tone in zip(GROUPS.items(), TONES)
    for kind, name in entries.items()
}
EFFECTS = tuple(CATALOG)
REACTIVE = frozenset(GROUPS["По нажатию"])
SIDE_EFFECTS = frozenset(GROUPS["Боковины"])
ADJUSTMENTS = frozenset(kind for kind in CATALOG if kind.startswith("adj_"))

# These samplers complete a natural period at integer phases.
PERIODIC = (set(GROUPS["Фоновые"]) - {"solid"}) | {
    "contour_chase", "contour_breathe", "cyber_grid", "heartbeat", "strobe", "marquee",
    "side_scanner", "plasma", "voronoi", "bouncing_ball", "side_hud_status",
}
FREE_RUNNING = (set(GROUPS["Частицы"]) - PERIODIC) | {
    "glitch", "tv_static", "side_waterfall", "custom_shader",
}
for kind in PERIODIC | FREE_RUNNING | {"media_gif"}:
    CATALOG[kind]["clock"] = "scene" if kind in PERIODIC or kind == "media_gif" else "continuous"
