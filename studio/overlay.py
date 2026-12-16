"""Status lights drawn over any scene: lock and layout keys, the microphone, a volume bar, system load and the away dimmer."""

from geometry import KEYS

CODES = {key["code"]: key["index"] for key in KEYS}
F_ROW = [CODES[f"F{n}"] for n in range(1, 13)]
NUMPAD = [CODES[f"Numpad{n}"] for n in range(1, 10)]
DEFAULTS = {"caps": False, "layout": False, "mic": False, "volume": False, "load": False, "idleMinutes": 0}
VOLUME_SECONDS = 1.6   # how long the bar stays after the volume changed
AWAY_LEVEL = .05       # brightness while nobody is at the keyboard
WHITE, RED = (255, 255, 255), (255, 40, 30)


def normalize(raw):
    """Validated settings. Missing fields are off, unknown ones are refused."""
    if raw is None:
        return dict(DEFAULTS)
    if not isinstance(raw, dict) or set(raw) - DEFAULTS.keys():
        raise ValueError("Неизвестная настройка индикаторов.")
    settings = dict(DEFAULTS)
    for name, value in raw.items():
        if name == "idleMinutes":
            if type(value) is not int or not 0 <= value <= 240:
                raise ValueError("Время простоя задаётся целым числом минут от 0 до 240.")
        elif type(value) is not bool:
            raise ValueError("Индикатор включается значением true или false.")
        settings[name] = value
    return settings


class Overlay:
    def __init__(self, settings=None):
        self.settings = normalize(settings)
        self.volume = None        # last (level, muted) seen, to notice a change
        self.volume_at = -100.
        self.level = 1.           # current brightness of the away dimmer
        self.at = None

    def plan(self, state, now):
        """What to draw this frame: (brightness, [(key, rgb, alpha), …]). Empty work returns None."""
        settings = self.settings
        step, self.at = (now-self.at if self.at is not None else 0.), now
        away = settings["idleMinutes"] and state.get("idle_sec", 0) >= settings["idleMinutes"]*60
        # Two seconds to fade out, a third of a second to come back.
        self.level = max(AWAY_LEVEL, self.level-step/2) if away else min(1., self.level+step*3)
        marks = []
        if settings["load"] and now-state.get("game.at", -100.) > 8:
            load = max(0., min(1., state.get("sys.cpu_load", 0)))
            color = (round(255*min(1., load*2)), round(255*min(1., 2-load*2)), 30)
            marks += [(key, color, min(1., load*9-index)) for index, key in enumerate(NUMPAD) if load*9 > index]
        if settings["volume"] and "sys.volume" in state:
            seen = (round(state["sys.volume"], 3), bool(state.get("sys.muted")))
            if self.volume is not None and seen != self.volume:
                self.volume_at = now
            self.volume = seen
            age = now-self.volume_at
            if 0 <= age < VOLUME_SECONDS:
                fade = min(1., (VOLUME_SECONDS-age)/.4)
                for index, key in enumerate(F_ROW):
                    fill = max(0., min(1., seen[0]*12-index))
                    tone = RED if seen[1] else WHITE
                    marks.append((key, tuple(round(18+(part-18)*fill) for part in tone), fade))
        if settings["caps"] and state.get("caps_lock"):
            marks.append((CODES["CapsLock"], WHITE, 1.))
        if settings["layout"] and state.get("layout_ru"):
            marks.append((CODES["Backquote"], RED, 1.))
        if settings["mic"] and state.get("mic_muted"):
            marks.append((CODES["Insert"], RED, 1.))
        return (self.level, marks) if marks or self.level < 1 else None

    @staticmethod
    def paint(frame, plan):
        """Apply a plan to one sRGB frame (three bytes per key)."""
        if plan is None:
            return frame
        level, marks = plan
        data = bytearray(frame)
        for key, color, alpha in marks:
            if alpha > 0:
                for channel in range(3):
                    data[key*3+channel] = round(data[key*3+channel]*(1-alpha)+color[channel]*alpha)
        if level < 1:
            data = bytearray(round(value*level) for value in data)
        return bytes(data)
