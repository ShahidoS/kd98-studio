"""KD98 wheel. Raw Input provides identity. Hotkeys only reserve volume during a chord."""
import ctypes as c
from ctypes import wintypes as w
import time

# RegisterHotKey modifier. Tab reserves the bare volume keys while it is held.
# "Wheel" is the wheel on its own: the bare keys stay reserved while no modifier is held.
MODS = {"Wheel":0, "Shift":4, "Ctrl":2, "Alt":1, "Tab":0}
MODES = ("off", "light", "music", "timeline", "scenes", "menu", "tabs")
# "menu" keeps several functions on one modifier: a turn runs the current one,
# a press of the wheel moves to the next and the on-screen hint names it.
MENU = ("volume", "light", "scenes", "tabs", "music")
MENU_NAMES = {"volume":"Громкость", "light":"Яркость RGB", "scenes":"Сцены", "tabs":"Вкладки", "music":"Музыка"}
LABELS = {"Wheel":"Колесо"}
# Tab switching sends keys, so it is offered only where the result is predictable:
# with Ctrl held a Tab makes Ctrl+Tab, with Tab held Studio sends Ctrl+PageDown/PageUp.
ALLOWED = {"Tab":("off", "tabs"), "Wheel":MODES, "Ctrl":MODES, "Shift":MODES[:-1], "Alt":MODES[:-1]}
VK_TAB, VK_SHIFT, VK_CONTROL, VK_PRIOR, VK_NEXT = 0x09, 0x10, 0x11, 0x21, 0x22
VOLUME = {0xEA:-1, 0xE2:0, 0xE9:1}
MOD_VK = {"Shift":0x10, "Ctrl":0x11, "Alt":0x12, "Tab":0x09}
MENU_IDLE = 8  # seconds until the wheel on its own goes back to plain volume
ARM_RETRY = 5  # seconds between attempts to reserve keys that another program holds
PAIR_WINDOW = .10  # Raw Input and WM_HOTKEY for one physical click arrive within this time.
MOD_KEYS = {"ShiftLeft":"Shift", "ShiftRight":"Shift", "ControlLeft":"Ctrl", "ControlRight":"Ctrl", "AltLeft":"Alt", "AltRight":"Alt", "Tab":"Tab"}


class KeyInput(c.Structure):
    _fields_ = [("vk",w.WORD), ("scan",w.WORD), ("flags",w.DWORD), ("time",w.DWORD), ("extra",c.c_size_t)]


class Input(c.Structure):
    class Data(c.Union):
        _fields_ = [("key",KeyInput), ("size",c.c_byte * 32)]
    _anonymous_ = ("data",)
    _fields_ = [("kind",w.DWORD), ("data",Data)]


class StudioDial:
    def __init__(self, studio, defer=None):
        self.studio = studio
        # Scene and brightness changes write the profile. `defer` moves them off
        # the Windows message thread. Without it they run in place (tests).
        self.defer = defer or (lambda action: action())
        self.notify = lambda text, level=None: None  # on-screen hint, set by the application
        self.error = self.last = ""
        self.settings = {}
        self.user = c.WinDLL("user32", use_last_error=True)
        self.user.DefWindowProcW.argtypes = [w.HWND,w.UINT,w.WPARAM,w.LPARAM]
        self.user.DefWindowProcW.restype = c.c_ssize_t
        self.user.GetAsyncKeyState.argtypes = [c.c_int]
        self.user.GetAsyncKeyState.restype = c.c_short
        self.held = set()
        self.armed = None
        self.reserved = []
        self.down = None
        self.previous = 0        # last turn
        self.pressed = 0         # last press: a turn must not swallow the press that follows it
        self.used = 0            # last action of the wheel on its own
        self.arm_failed = 0      # when reserving the bare keys last failed
        self.pending = {}
        self.menu = {}
        self.connected = lambda: True  # set by the application: is a KD98 plugged in

    def menu_items(self, name):
        # Plain volume is a menu entry only for the wheel on its own: with a
        # modifier held, releasing the modifier already gives volume back.
        return tuple(mode for mode in MENU if (name == "Wheel" if mode == "volume" else mode in ALLOWED[name]))

    def current(self, name):
        """The function a turn of the wheel runs for this modifier."""
        mode = self.settings.get(name)
        return self.menu_items(name)[self.menu.get(name, 0)] if mode == "menu" else mode

    def release(self):
        # Must run on the Windows message thread that reserved the keys.
        for index in self.reserved:
            self.user.UnregisterHotKey(None, index)
        self.reserved.clear()
        self.pending.clear()
        self.armed = None

    def stop(self):
        self.release()
        self.held.clear()

    def wanted(self):
        if len(self.held) == 1:
            name = next(iter(self.held))[0]
            return name if name in self.settings else None
        if not self.held and "Wheel" in self.settings and self.connected():
            return "Wheel"
        return None

    def arm(self, name):
        """Reserve the volume keys for `name`. With the menu on plain volume only the press is taken."""
        self.release()
        if not name:
            return
        keys = ((2, 0xAD),) if self.current(name) == "volume" else ((1, 0xAE), (2, 0xAD), (3, 0xAF))
        for index, vk in keys:
            if not self.user.RegisterHotKey(None, index, MODS[name], vk):
                self.release()
                self.error = f"Сочетание {LABELS.get(name, name)} занято другой программой."
                self.arm_failed = time.monotonic()
                return
            self.reserved.append(index)
        self.error = ""
        self.arm_failed = 0
        self.armed = name

    def unplugged(self):
        self.stop()
        self.down = None  # no release report will follow

    def key_down(self, name):
        return bool(self.user.GetAsyncKeyState(MOD_VK[name]) & 0x8000)

    def tick(self):
        """Release the reservation if Windows no longer sees the modifier held.

        Raw Input can miss a key release (lock screen, secure desktop, sleep).
        Without this check Shift/Ctrl/Alt + volume would stay reserved.
        """
        stale = {token for token in self.held if not self.key_down(token[0])}
        if stale:
            self.held -= stale
            self.arm(self.wanted())
        now = time.monotonic()
        # Left on another function, the wheel on its own returns to volume: a
        # turn made later without looking must not switch a scene or a tab.
        if (self.settings.get("Wheel") == "menu" and self.menu.get("Wheel") and now - self.used > MENU_IDLE):
            self.menu["Wheel"] = 0
            if self.armed == "Wheel":
                self.arm("Wheel")
            self.notify("Колесо · " + MENU_NAMES["volume"], None)
        # The wheel on its own has no key press to arm it, and it must let go
        # of the volume keys when the keyboard is unplugged.
        wanted = self.wanted()
        if self.armed == "Wheel" and wanted != "Wheel":
            self.release()
        elif self.armed is None and wanted == "Wheel" and now - self.arm_failed > ARM_RETRY:
            self.arm("Wheel")

    def describe(self):
        menu = {name: self.current(name) for name, mode in self.settings.items() if mode == "menu"}
        return {"modes": dict(self.settings), "menu": menu, "armed": self.armed, "last": self.last, "error": self.error}

    def configure(self, settings):
        if not isinstance(settings, dict) or set(settings) - MODS.keys() or any(
                not isinstance(mode, str) or mode not in MODES for mode in settings.values()):
            raise ValueError("Неизвестный режим колеса.")
        if any(mode not in ALLOWED[name] for name, mode in settings.items()):
            raise ValueError("Этот режим недоступен для выбранной клавиши.")
        self.settings = {k:v for k,v in settings.items() if v != "off"}
        self.down = None
        self.error = self.last = ""
        self.menu = {name: index for name, index in self.menu.items() if self.settings.get(name) == "menu"}

    def modifier(self, code, pressed):
        name = MOD_KEYS.get(code)
        if not name or not self.settings:
            return
        token = (name, code)
        held = self.held.copy()
        if not pressed:
            held.discard(token)
        else:
            held.add(token)
        if held == self.held:
            return
        self.held = held
        self.error = ""
        self.arm(self.wanted())

    def report(self, window, report):
        if len(report) != 3:
            return
        usage = int.from_bytes(report[1:], "little")
        if not usage:
            self.down = None
            return
        # One event per physical click: ignore repeats until the release report,
        # including a click that started before the modifier was held.
        repeated, self.down = self.down == usage, usage
        if repeated or not self.armed or usage not in VOLUME:
            return
        self.match(window, "device", VOLUME[usage])

    def hotkey(self, window, index):
        if index in self.reserved:
            self.match(window, "windows", index - 2)

    def match(self, window, source, direction):
        name = self.armed
        now = time.monotonic()
        other = "device" if source == "windows" else "windows"
        seen = self.pending.pop((other,direction), None)
        if seen is None or now - seen > PAIR_WINDOW:
            self.pending[source,direction] = now
            return
        mode = self.settings.get(name)
        if not mode:
            return
        now = time.monotonic()
        if name == "Wheel":
            self.used = now
        if mode == "menu":
            items = self.menu_items(name)
            if not direction:
                if now-self.pressed < .30:
                    return
                self.pressed = now
                self.menu[name] = (self.menu.get(name, 0) + 1) % len(items)
                text = "Колесо · " + MENU_NAMES[items[self.menu[name]]]
                self.last, self.error = LABELS.get(name, name) + " · " + text, ""
                self.notify(text, None)
                self.arm(name)  # plain volume keeps only the press reserved
                return
            mode = items[self.menu.get(name, 0)]
            if mode == "volume":
                return
        limit = .30 if mode in ("music","scenes") or direction == 0 else .06 if mode == "tabs" else .035
        if now - (self.previous if direction else self.pressed) < limit:
            return
        if direction:
            self.previous = now
        else:
            self.pressed = now
        if mode in ("music", "tabs"):
            # WM_APPCOMMAND has to be sent from the thread that owns the window.
            self.run(name, mode, direction, window)
        else:
            self.defer(lambda: self.run(name, mode, direction, window))

    def run(self, name, mode, direction, window):
        try:
            text = self.apply(mode, direction, window)
            self.last = LABELS.get(name, name) + " · " + text
            self.error = ""
            level = None
            if mode == "light":
                level = 0 if self.studio.dim else self.studio.zone_level["keys"]
            self.notify(text, level)
        except (ValueError,RuntimeError,OSError) as exc:
            self.error = str(exc)

    def send_keys(self, keys):
        """Press and release the given virtual keys as one uninterrupted batch."""
        events = [(vk, 0) for vk in keys] + [(vk, 2) for vk in reversed(keys)]
        batch = (Input * len(events))(*(
            Input(1, Input.Data(key=KeyInput(vk, 0, flags | (1 if vk in (VK_PRIOR, VK_NEXT) else 0), 0, 0)))
            for vk, flags in events))
        if self.user.SendInput(len(batch), batch, c.sizeof(Input)) != len(batch):
            raise OSError("Windows не приняла переключение вкладки.")

    def apply(self, mode, direction, window):
        app = self.studio
        if mode == "tabs":
            if not direction:
                return "Вкладки"
            if self.armed == "Ctrl":
                # Ctrl is already held on the keyboard: Tab or Shift+Tab completes the shortcut.
                self.send_keys([VK_TAB] if direction > 0 else [VK_SHIFT, VK_TAB])
            else:
                self.send_keys([VK_CONTROL, VK_NEXT if direction > 0 else VK_PRIOR])
            return "Следующая вкладка" if direction > 0 else "Предыдущая вкладка"
        if mode == "music":
            # Use WM_APPCOMMAND once per physical click, never simulate key presses.
            command = {-1:12, 0:14, 1:11}[direction]
            self.user.DefWindowProcW(window, 0x319, window, command << 16)
            return {-1:"Предыдущий трек", 0:"Пуск / пауза", 1:"Следующий трек"}[direction]
        with app.condition:
            if mode == "scenes" and direction:
                options = [k for k,s in app.projects.items() if s["favorite"]]
                if len(options) < 2:
                    options = list(app.projects)
                if app.manual_active in options:
                    index = (options.index(app.manual_active) + direction) % len(options)
                else:
                    index = 0 if direction > 0 else -1
                return app.select(options[index])["name"]
            if mode == "light":
                app.tray_command({-1:"dimmer", 0:"cinema", 1:"brighter"}[direction])
                return "RGB выключен" if app.dim else f'Яркость {app.zone_level["keys"]:.0%}'
            if direction:
                app.position = max(0, min(app.scene["duration"], app.position + 250 * direction))
                return f"Сцена · {app.position / 1000:.2f} с"
            app.tray_command("pause")
            return "Воспроизведение" if app.playing else "Пауза"
