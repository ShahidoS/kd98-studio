"""KD98 wheel. Raw Input provides identity. Hotkeys only reserve volume during a chord."""
import ctypes as c
from ctypes import wintypes as w
import time

MODS = {"Shift":4, "Ctrl":2, "Alt":1, "Tab":0}  # RegisterHotKey modifier. Tab reserves the bare volume keys.
MODES = ("off", "light", "music", "timeline", "scenes", "tabs")
# Tab switching sends keys, so it is offered only where the result is predictable:
# with Ctrl held a Tab makes Ctrl+Tab, with Tab held Studio sends Ctrl+PageDown/PageUp.
ALLOWED = {"Tab":("off", "tabs"), "Ctrl":MODES, "Shift":MODES[:-1], "Alt":MODES[:-1]}
VK_TAB, VK_SHIFT, VK_CONTROL, VK_PRIOR, VK_NEXT = 0x09, 0x10, 0x11, 0x21, 0x22
VOLUME = {0xEA:-1, 0xE2:0, 0xE9:1}
MOD_VK = {"Shift":0x10, "Ctrl":0x11, "Alt":0x12, "Tab":0x09}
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
        self.previous = 0
        self.pending = {}

    def stop(self):
        # Must run on the Windows message thread that reserved the keys.
        for index in self.reserved:
            self.user.UnregisterHotKey(None, index)
        self.reserved.clear()
        self.pending.clear()
        self.held.clear()
        self.armed = None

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
        if self.reserved and self.armed and not self.key_down(self.armed):
            self.stop()

    def describe(self):
        return {"modes": dict(self.settings), "armed": self.armed, "last": self.last, "error": self.error}

    def configure(self, settings):
        if not isinstance(settings, dict) or set(settings) - MODS.keys() or any(
                not isinstance(mode, str) or mode not in MODES for mode in settings.values()):
            raise ValueError("Неизвестный режим колеса.")
        if any(mode not in ALLOWED[name] for name, mode in settings.items()):
            raise ValueError("Этот режим недоступен для выбранной клавиши.")
        self.settings = {k:v for k,v in settings.items() if v != "off"}
        self.down = None
        self.error = self.last = ""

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
        self.stop()
        self.held = held
        if len(held) != 1:
            return
        name = next(iter(held))[0]
        if name not in self.settings:
            return
        for index, vk in enumerate((0xAE, 0xAD, 0xAF), 1):
            if not self.user.RegisterHotKey(None, index, MODS[name], vk):
                self.stop()
                self.error = f"Сочетание {name} занято другой программой."
                return
            self.reserved.append(index)
        self.error = ""
        self.armed = name

    def report(self, window, report):
        if len(report) != 3:
            return
        usage = int.from_bytes(report[1:], "little")
        if not usage:
            self.down = None
            return
        # One event per physical click: ignore repeats until the release report,
        # including a click that started before the modifier was held.
        repeated, self.down = self.down is not None, usage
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
        limit = .30 if mode in ("music","scenes") or direction == 0 else .06 if mode == "tabs" else .035
        if now-self.previous < limit:
            return
        self.previous = now
        if mode in ("music", "tabs"):
            # WM_APPCOMMAND has to be sent from the thread that owns the window.
            self.run(name, mode, direction, window)
        else:
            self.defer(lambda: self.run(name, mode, direction, window))

    def run(self, name, mode, direction, window):
        try:
            text = self.apply(mode, direction, window)
            self.last = name + " · " + text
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
