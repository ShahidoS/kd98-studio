"""Status lights drawn over any scene: lock and layout keys, the microphone, a volume bar, system load and the away dimmer."""

from geometry import KEYS

CODES = {key["code"]: key["index"] for key in KEYS}
F_ROW = [CODES[f"F{n}"] for n in range(1, 13)]
NUMPAD = [CODES[f"Numpad{n}"] for n in range(1, 10)]
DEFAULTS = {"caps": False, "layout": False, "mic": False, "volume": False, "load": False, "idleMinutes": 0}
VOLUME_SECONDS = 1.6   # how long the bar stays after the volume changed
AWAY_LEVEL = .05       # brightness while nobody is at the keyboard
HINT_SECONDS = 5.     # how long the Fn hint stays
HINT_UNDER = .06       # brightness of the scene under the hint
WHITE, RED = (255, 255, 255), (255, 40, 30)
AMBER, CYAN = (255, 176, 40), (40, 200, 255)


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
        self.hint = None          # (started, bound keys, keys that call the hint)

    def show_hint(self, bound, callers, now):
        """Start the Fn hint, or put it away when it is already on."""
        self.hint = None if self.hint and now-self.hint[0] < HINT_SECONDS-.5 else (now, tuple(bound), tuple(callers))

    def plan(self, state, now):
        """What to draw this frame: (brightness, [(key, rgb, alpha), …], hint). Empty work returns None.

        hint is None or (strength, bound keys, calling keys): the scene sinks under it and only those keys stay lit.
        """
        hint = None
        if self.hint:
            age = now-self.hint[0]
            if 0 <= age < HINT_SECONDS:
                hint = (min(1., age/.15, (HINT_SECONDS-age)/.5), self.hint[1], self.hint[2])
            else:
                self.hint = None
        settings = self.settings
        step, self.at = (now-self.at if self.at is not None else 0.), now
        away = settings["idleMinutes"] and state.get("idle_sec", 0) >= settings["idleMinutes"]*60 and not hint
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
        return (self.level, marks, hint) if marks or hint or self.level < 1 else None

    @staticmethod
    def paint(frame, plan):
        """Apply a plan to one sRGB frame (three bytes per key)."""
        if plan is None:
            return frame
        level, marks, hint = plan
        data = bytearray(frame)
        if hint:
            strength, bound, callers = hint
            under = 1-(1-HINT_UNDER)*strength
            data = bytearray(round(value*under) for value in data)
            marks = [*((key, AMBER, strength) for key in bound), *((key, CYAN, strength) for key in callers)]
        for key, color, alpha in marks:
            if alpha > 0:
                for channel in range(3):
                    data[key*3+channel] = round(data[key*3+channel]*(1-alpha)+color[channel]*alpha)
        if level < 1:
            data = bytearray(round(value*level) for value in data)
        return bytes(data)
