"""KD98 wheel. Raw Input provides identity. Hotkeys only reserve volume during a chord."""
import ctypes as c
from ctypes import wintypes as w
import time

from flingport import TvVolume

# RegisterHotKey modifier. Tab reserves the bare volume keys while it is held.
# "Wheel" is the wheel on its own: the bare keys stay reserved while no modifier is held.
MODS = {"Wheel":0, "Shift":4, "Ctrl":2, "Alt":1, "Tab":0}
MODES = ("off", "light", "music", "timeline", "scenes", "menu", "tabs", "zoom", "hscroll", "seek", "undo", "desktops", "tv", "pick")
# "menu" keeps several functions on one modifier: a turn runs the current one,
# a press of the wheel moves to the next and the on-screen hint names it.
MENU = ("volume", "light", "scenes", "tabs", "music", "zoom", "hscroll", "seek", "undo", "desktops", "tv")
MENU_DEFAULT = MENU[:5]
MENU_NAMES = {"volume":"Громкость", "light":"Яркость RGB", "scenes":"Сцены", "tabs":"Вкладки", "music":"Музыка",
              "zoom":"Масштаб", "hscroll":"Прокрутка вбок", "seek":"Перемотка", "undo":"Отмена и повтор",
              "desktops":"Рабочие столы", "tv":"Громкость ТВ"}
# Modes that send keys or wheel steps to the active window. They run on the message thread.
SENDING = ("music", "tabs", "zoom", "hscroll", "seek", "undo", "desktops")
LABELS = {"Wheel":"Колесо"}
# Tab switching sends keys, so it is offered only where the result is predictable:
# with Ctrl held a Tab makes Ctrl+Tab, with Tab held Studio sends Ctrl+PageDown/PageUp.
# A mode that sends keys is offered only where the held key does not change its meaning:
# with Ctrl a wheel step already zooms and Z or Y completes undo and redo, with Shift a wheel step scrolls sideways.
# "pick" is for a wheel that cannot be pressed: the modifier and a turn choose the function of the wheel on its own.
# "tv" talks to Flingport on this computer and sends nothing to the active window, so any modifier may hold it.
BASIC = (*MODES[:6], "tv", "pick")
ALLOWED = {"Tab":("off", "tabs"), "Wheel":MODES[:-1], "Ctrl":(*BASIC, "tabs", "zoom", "undo"),
           "Shift":(*BASIC, "hscroll"), "Alt":BASIC}
VK_TAB, VK_SHIFT, VK_CONTROL, VK_PRIOR, VK_NEXT = 0x09, 0x10, 0x11, 0x21, 0x22
VK_SPACE, VK_LEFT, VK_RIGHT, VK_0, VK_Y, VK_Z, VK_LWIN = 0x20, 0x25, 0x27, 0x30, 0x59, 0x5A, 0x5B
EXTENDED = (VK_PRIOR, VK_NEXT, VK_LEFT, VK_RIGHT, VK_LWIN)
WHEEL, HWHEEL, NOTCH = 0x0800, 0x1000, 120
VOLUME = {0xEA:-1, 0xE2:0, 0xE9:1}
MOD_VK = {"Shift":0x10, "Ctrl":0x11, "Alt":0x12, "Tab":0x09}
MENU_IDLE = 8  # seconds until the wheel on its own goes back to plain volume
ARM_RETRY = 5  # seconds between attempts to reserve keys that another program holds
PAIR_WINDOW = .10  # Raw Input and WM_HOTKEY for one physical click arrive within this time.
MOD_KEYS = {"ShiftLeft":"Shift", "ShiftRight":"Shift", "ControlLeft":"Ctrl", "ControlRight":"Ctrl", "AltLeft":"Alt", "AltRight":"Alt", "Tab":"Tab"}


class KeyInput(c.Structure):
    _fields_ = [("vk",w.WORD), ("scan",w.WORD), ("flags",w.DWORD), ("time",w.DWORD), ("extra",c.c_size_t)]


class MouseInput(c.Structure):
    _fields_ = [("x",w.LONG), ("y",w.LONG), ("data",c.c_int32), ("flags",w.DWORD), ("time",w.DWORD), ("extra",c.c_size_t)]


class Input(c.Structure):
    class Data(c.Union):
        _fields_ = [("key",KeyInput), ("mouse",MouseInput), ("size",c.c_byte * 32)]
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
        self.user.SetTimer.argtypes = [w.HWND,c.c_size_t,w.UINT,c.c_void_p]
        self.user.KillTimer.argtypes = [w.HWND,c.c_size_t]
        self.window = None       # the message window, known from the first reserved key press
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
        self.enabled = MENU_DEFAULT   # the functions offered by the menu mode
        self.connected = lambda: True  # set by the application: is a KD98 plugged in
        self.tv = TvVolume()

    def menu_items(self, name):
        # Plain volume is a menu entry only for the wheel on its own: with a
        # modifier held, releasing the modifier already gives volume back.
        items = tuple(mode for mode in self.enabled if (name == "Wheel" if mode == "volume" else mode in ALLOWED[name]))
        return items or ("light",)

    def current(self, name):
        """The function a turn of the wheel runs for this modifier."""
        mode = self.settings.get(name)
        if mode != "menu":
            return mode
        items = self.menu_items(name)
        return items[self.menu.get(name, 0) % len(items)]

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
        self.flush()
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

    def export(self):
        """Settings as they are saved: the modes, and the menu list when it is not the default one."""
        return {**self.settings, **({"menu": list(self.enabled)} if self.enabled != MENU_DEFAULT else {})}

    def configure(self, settings):
        if not isinstance(settings, dict):
            raise ValueError("Неизвестный режим колеса.")
        settings = dict(settings)
        enabled = settings.pop("menu", MENU_DEFAULT)
        if (not isinstance(enabled, (list, tuple)) or not enabled or len(set(map(str, enabled))) != len(enabled)
                or any(item not in MENU for item in enabled)):
            raise ValueError("Список функций меню колеса задан неверно.")
        if set(settings) - MODS.keys() or any(
                not isinstance(mode, str) or mode not in MODES for mode in settings.values()):
            raise ValueError("Неизвестный режим колеса.")
        if any(mode not in ALLOWED[name] for name, mode in settings.items()):
            raise ValueError("Этот режим недоступен для выбранной клавиши.")
        self.settings = {k:v for k,v in settings.items() if v != "off"}
        self.enabled = tuple(mode for mode in MENU if mode in enabled)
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
            self.window = window
            self.match(window, "windows", index - 2)

    def foreign(self, direction):
        """Give a volume step back to Windows.

        The reservation takes the volume keys of every device. A press that no
        KD98 report confirms came from a headset, another keyboard or a script,
        and it must still change the volume.
        """
        if self.window is not None:
            self.user.DefWindowProcW(self.window, 0x319, self.window, {-1:9, 0:8, 1:10}[direction] << 16)

    def flush(self):
        """Hand back the reserved presses that waited for a KD98 report in vain."""
        now = time.monotonic()
        waiting = False
        for (source, direction), seen in list(self.pending.items()):
            if source != "windows":
                continue
            if now - seen > PAIR_WINDOW:
                del self.pending[source,direction]
                self.foreign(direction)
            else:
                waiting = True
        if not waiting and self.window is not None:
            self.user.KillTimer(self.window, 2)

    def match(self, window, source, direction):
        name = self.armed
        now = time.monotonic()
        other = "device" if source == "windows" else "windows"
        seen = self.pending.pop((other,direction), None)
        if seen is None or now - seen > PAIR_WINDOW:
            if seen is not None and other == "windows":
                self.foreign(direction)  # too old to be this click: it was another device
            if source == "windows":
                if (source,direction) in self.pending:
                    self.foreign(direction)  # the previous press of a held key got no report either
                # The wheel's timer ticks four times a second: ask for a check right after the pairing window.
                self.user.SetTimer(window, 2, int(PAIR_WINDOW*1000)+20, None)
            self.pending[source,direction] = now
            return
        mode = self.settings.get(name)
        if not mode:
            return
        now = time.monotonic()
        if name == "Wheel":
            self.used = now
        if mode == "pick":
            if not direction or now-self.pressed < .15:
                return
            self.pressed = self.used = now
            if self.settings.get("Wheel") != "menu":
                self.error = "Выбор функции работает, когда для колеса без клавиш включено «Меню функций»."
                return
            items = self.menu_items("Wheel")
            self.menu["Wheel"] = (self.menu.get("Wheel", 0) % len(items) + direction) % len(items)
            text = "Колесо · " + MENU_NAMES[items[self.menu["Wheel"]]]
            self.last, self.error = LABELS.get(name, name) + " · " + text, ""
            self.notify(text, None)
            return
        if mode == "menu":
            items = self.menu_items(name)
            if not direction:
                if now-self.pressed < .30:
                    return
                self.pressed = now
                self.menu[name] = (self.menu.get(name, 0) % len(items) + 1) % len(items)
                text = "Колесо · " + MENU_NAMES[items[self.menu[name]]]
                self.last, self.error = LABELS.get(name, name) + " · " + text, ""
                self.notify(text, None)
                self.arm(name)  # plain volume keeps only the press reserved
                return
            mode = items[self.menu.get(name, 0) % len(items)]
            if mode == "volume":
                return
        limit = (.30 if mode in ("music","scenes","desktops") or direction == 0 else .1 if mode in ("seek","undo","tv")
                 else .06 if mode == "tabs" else .035)
        if now - (self.previous if direction else self.pressed) < limit:
            return
        if direction:
            self.previous = now
        else:
            self.pressed = now
        if mode in SENDING:
            # WM_APPCOMMAND has to be sent from the thread that owns the window.
            self.run(name, mode, direction, window)
        else:
            self.defer(lambda: self.run(name, mode, direction, window))

    def run(self, name, mode, direction, window):
        try:
            text = self.apply(mode, direction, window)
            level = None
            if mode == "tv":
                text, level = text
            self.last = LABELS.get(name, name) + " · " + text
            self.error = ""
            if mode == "light":
                level = 0 if self.studio.dim else self.studio.zone_level["keys"]
            self.notify(text, level)
        except (ValueError,RuntimeError,OSError) as exc:
            self.error = str(exc)

    def send_keys(self, keys, wheel=0, sideways=False):
        """Press the given virtual keys, turn the mouse wheel if asked, release: one uninterrupted batch."""
        def key(vk, flags):
            return Input(1, Input.Data(key=KeyInput(vk, 0, flags | (1 if vk in EXTENDED else 0), 0, 0)))
        events = [key(vk, 0) for vk in keys]
        if wheel:
            events.append(Input(0, Input.Data(mouse=MouseInput(0, 0, wheel*NOTCH, HWHEEL if sideways else WHEEL, 0, 0))))
        events += [key(vk, 2) for vk in reversed(keys)]
        batch = (Input * len(events))(*events)
        if self.user.SendInput(len(batch), batch, c.sizeof(Input)) != len(batch):
            raise OSError("Windows не приняла команду колеса.")

    def send_action(self, mode, direction):
        """The modes that act on the active window. Returns the text of the hint."""
        ctrl = [] if self.armed == "Ctrl" else [VK_CONTROL]  # a held Ctrl is already part of the shortcut
        if mode == "zoom":
            if not direction:
                self.send_keys([*ctrl, VK_0])
                return "Масштаб 100%"
            self.send_keys(ctrl, wheel=direction)
            return "Крупнее" if direction > 0 else "Мельче"
        if mode == "hscroll":
            if direction:
                # With Shift held programs read an ordinary wheel step as a sideways one.
                self.send_keys([], wheel=-direction if self.armed == "Shift" else direction, sideways=self.armed != "Shift")
            return "Вправо" if direction > 0 else "Влево" if direction else "Прокрутка вбок"
        if mode == "seek":
            self.send_keys([VK_RIGHT if direction > 0 else VK_LEFT if direction else VK_SPACE])
            return "Вперёд" if direction > 0 else "Назад" if direction else "Пуск / пауза"
        if mode == "undo":
            if direction:
                self.send_keys([*ctrl, VK_Y if direction > 0 else VK_Z])
            return "Повторить" if direction > 0 else "Отменить" if direction else "Отмена и повтор"
        if direction:
            self.send_keys([VK_CONTROL, VK_LWIN, VK_RIGHT if direction > 0 else VK_LEFT])
            return "Следующий рабочий стол" if direction > 0 else "Предыдущий рабочий стол"
        self.send_keys([VK_LWIN, VK_TAB])
        return "Все окна"

    def apply(self, mode, direction, window):
        app = self.studio
        if mode in ("zoom", "hscroll", "seek", "undo", "desktops"):
            return self.send_action(mode, direction)
        if mode == "tabs":
            if not direction:
                return "Вкладки"
            if self.armed == "Ctrl":
                # Ctrl is already held on the keyboard: Tab or Shift+Tab completes the shortcut.
                self.send_keys([VK_TAB] if direction > 0 else [VK_SHIFT, VK_TAB])
            else:
                self.send_keys([VK_CONTROL, VK_NEXT if direction > 0 else VK_PRIOR])
            return "Следующая вкладка" if direction > 0 else "Предыдущая вкладка"
        if mode == "tv":
            return self.tv.turn(direction)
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
