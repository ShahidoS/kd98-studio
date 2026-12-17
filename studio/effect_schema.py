"""Shared vocabulary for scene imports and the layer inspector."""

from geometry import DEVICE_LAYOUT, SCOPES

BLENDS = ("normal", "replace", "add", "screen", "max", "min", "multiply", "subtract", "hue", "color")
TARGETS = (*SCOPES, "custom", "pick")
TRIGGERS = ("all", "keys", "custom", "pick", "audio", "system", "none")
EASINGS = ("linear", "smooth", "ease_in", "ease_out", "elastic", "step")
SPACES = ("oklch", "hsv", "rgb")
MASKS = ("alpha", "alpha_invert", "luma", "luma_invert")
LIMITS = {"opacity": (0, 100), "speed": (.15, 3), "width": (.35, 4), "life": (150, 3000),
          "angle": (0, 360), "hue_shift": (-360, 360), "saturation": (0, 2), "lightness": (.1, 2),
          "levels": (2, 32), "threshold": (0, 1), "frequency": (.25, 5)}
BINDINGS = ("audio.bass", "audio.mid", "audio.high", "audio.volume", "audio.left", "audio.right",
            "sys.cpu_load", "sys.ram_usage", "sys.battery", "typing.wpm", "lfo.sine", "lfo.triangle", "lfo.perlin",
            "game.health", "game.armor", "game.bomb")
CONDITIONS = ("caps_lock", "num_lock", "mic_muted", "layout_ru", "layout_en", "time_range",
              "idle_sec", "process", "locked", "game.t", "game.ct")

RETIRED_KINDS = {"audio_vu_stereo", "edge_mirror", "edge_impact", "side_gauge",
                 "side_scanner", "side_hud_status", "side_waterfall"}
RETIRED_SCOPES = {"sides", "side_left", "side_right"}


def compatible_layer(layer):
    # Keep old non-rendering layers inert, including when another layer uses them as a mask.
    if not isinstance(layer, dict):
        return layer
    if isinstance(kind := layer.get("kind"), str) and kind in RETIRED_KINDS:
        return {"id": layer.get("id"), "kind": "solid", "name": "Отключённый слой",
                "on": False, "scope": "pick", "targets": []}
    if isinstance(scope := layer.get("scope"), str) and scope in RETIRED_SCOPES:
        return {**layer, "scope": "pick", "targets": []}
    return layer


def normalized_extras(raw, number, color, one_of, text):
    extras = {field: number(raw[field], low, low, high) for field, (low, high) in LIMITS.items()
              if field in raw and field not in ("opacity", "speed", "width", "life")}
    for field in ("reverse", "mask_only", "locked", "solo", "loop"):
        if field in raw:
            extras[field] = raw[field] is True
    for field, vocabulary in (("color_space", SPACES), ("easing", EASINGS), ("mirror", ("x", "y", "both")),
                              ("shader_language", ("expression","js"))):
        if field in raw:
            extras[field] = one_of(raw[field], vocabulary, vocabulary[0])
    if isinstance(palette := raw.get("palette"), list):
        stops = {number(stop.get("pos"), 0, 0, 1): color(stop.get("color"), "#00FFFF")
                 for stop in palette[:8] if isinstance(stop, dict)}
        if len(stops) >= 2:
            extras["palette"] = [{"pos": position, "color": stops[position]} for position in sorted(stops)]
    if isinstance(transform := raw.get("transform"), dict):
        extras["transform"] = {name: number(transform.get(name), default, lo, hi)
                               for name, default, lo, hi in (("cx", 0, -16, 16), ("cy", 0, -8, 8),
                                                            ("scale", 1, .1, 10), ("rotation", 0, -360, 360))}
    if isinstance(mask := raw.get("mask"), dict) and isinstance(mask.get("layer_id"), str):
        extras["mask"] = {"mode": one_of(mask.get("mode"), MASKS, "alpha"), "layer_id": mask["layer_id"][:48]}
    if isinstance(bindings := raw.get("bindings"), list):
        extras["bindings"] = []
        for binding in bindings[:12]:
            if not isinstance(binding, dict) or binding.get("param") not in LIMITS or binding.get("source") not in BINDINGS:
                continue
            param = binding["param"]
            low, high = LIMITS[param]
            extras["bindings"].append({"param": param, "source": binding["source"],
                                       "min": number(binding.get("min"), low, low, high),
                                       "max": number(binding.get("max"), high, low, high)})
    if isinstance(rules := raw.get("conditions"), list):
        extras["conditions"] = [
            {k: v for k, v in rule.items() if k in ("kind", "value", "start", "end") and type(v) in (str, bool, int, float)}
            for rule in rules[:12] if isinstance(rule, dict) and rule.get("kind") in CONDITIONS
        ]
    for field in ("metric", "message", "media", "shader"):
        if isinstance(raw.get(field), str):
            extras[field] = text(raw[field], "", {"shader": 8192, "media": 96}.get(field, 65))
    return extras


def scenes_settings(raw, number, color):
    options = raw if isinstance(raw, dict) else {}
    raw_zones = options.get("zones")
    raw_zones = raw_zones if isinstance(raw_zones, dict) else {}
    zones = {}
    for zone, defaults in DEVICE_LAYOUT["device"]["zones"].items():
        values = raw_zones.get(zone)
        values = values if isinstance(values, dict) else {}
        calibration = values.get("rgb_calibration")
        initial = defaults["rgb_calibration"]
        calibration = calibration if isinstance(calibration, list) and len(calibration) == 3 else initial
        zones[zone] = {"brightness": number(values.get("brightness"), defaults["brightness"], 0, 1),
                       "rgb_calibration": [number(value, base, 0, 2) for value,base in zip(calibration,initial)]}
    return {"zones": zones, "gamma": number(options.get("gamma"), 1, 1, 2.6),
            "brightness": number(options.get("brightness"), 1, 0, 1),
            "crossfade": number(options.get("crossfade"), 500, 0, 800),
            "dither": options.get("dither") is True,
            "calibration": color(options.get("calibration"), None)}
