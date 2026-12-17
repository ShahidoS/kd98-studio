"""Dry checks for the KD98 wheel. No OS hotkeys, media commands, audio or USB I/O."""
from pathlib import Path
import sys
import threading
import time
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"studio"))
import studio_dial
from studio_dial import PAIR_WINDOW, StudioDial

UP, DOWN, MUTE, RELEASED = bytes([1,0xE9,0]), bytes([1,0xEA,0]), bytes([1,0xE2,0]), bytes(3)
HOTKEY = {-1:1, 0:2, 1:3}  # WM_HOTKEY ids for volume down, mute, volume up


def dial_for(settings, studio=None):
    dial = StudioDial(studio or Mock())
    dial.key_down = Mock(return_value=True)
    dial.configure(settings)
    return dial


def click(dial, report, direction, order="device"):
    """One physical click: the HID report and WM_HOTKEY in either order, then release."""
    if order == "device":
        dial.report(1,report)
        dial.hotkey(1,HOTKEY[direction])
    else:
        dial.hotkey(1,HOTKEY[direction])
        dial.report(1,report)
    dial.report(1,RELEASED)
    dial.previous = dial.pressed = 0  # skip the rate limit between test clicks


with patch("studio_dial.c.WinDLL", create=True):
    dial = dial_for({"Ctrl":"music"})
    user = dial.user
    dial.apply = Mock(return_value="OK")

    # No modifier: the wheel is plain volume and Studio stays out of it.
    click(dial,UP,1)
    assert not dial.apply.called and not user.RegisterHotKey.called and not dial.reserved

    # A modifier on the KD98 reserves the three volume keys for that modifier only.
    dial.modifier("ControlLeft",True)
    assert [call.args[1:] for call in user.RegisterHotKey.call_args_list] == [(1,2,0xAE),(2,2,0xAD),(3,2,0xAF)]
    # Ctrl + volume from another keyboard, a headset or a script: WM_HOTKEY without a KD98 report.
    dial.hotkey(1,3)
    dial.hotkey(1,3)
    assert not dial.apply.called
    # Studio took those presses from Windows, so it hands them back as plain volume: the second press
    # gives back the first, the timer gives back the second once the pairing window has passed.
    assert [call.args for call in user.DefWindowProcW.call_args_list] == [(1,0x319,1,10 << 16)]
    assert user.SetTimer.call_args.args[:2] == (1,2)
    dial.tick()
    assert user.DefWindowProcW.call_count == 1 and not user.KillTimer.called   # still inside the window
    dial.pending["windows",1] -= PAIR_WINDOW + .01
    dial.tick()
    assert user.DefWindowProcW.call_count == 2 and not dial.pending and user.KillTimer.call_args.args == (1,2)
    # A KD98 report long after a stray hotkey is not paired with it, and the hotkey is handed back too.
    dial.pending["windows",1] = time.monotonic() - PAIR_WINDOW - .01
    dial.report(1,UP)
    dial.report(1,RELEASED)
    assert not dial.apply.called and user.DefWindowProcW.call_count == 3
    # A KD98 report that Windows did not turn into the reserved hotkey.
    dial.pending.clear()
    dial.report(1,UP)
    dial.report(1,RELEASED)
    dial.pending["device",1] = time.monotonic() - PAIR_WINDOW - .01
    dial.hotkey(1,3)
    assert not dial.apply.called
    dial.pending.clear()

    # Both arrival orders give exactly one action.
    click(dial,UP,1,"device")
    dial.apply.assert_called_once_with("music",1,1)
    click(dial,DOWN,-1,"windows")
    click(dial,MUTE,0,"device")
    assert [call.args[:2] for call in dial.apply.call_args_list] == [("music",1),("music",-1),("music",0)]
    assert dial.last.startswith("Ctrl") and not dial.error

    # Auto-repeat without a release report is one click, in both orders.
    count = dial.apply.call_count
    dial.report(1,UP); dial.hotkey(1,3)
    for _ in range(5):
        dial.previous = dial.pressed = 0
        dial.report(1,UP); dial.hotkey(1,3)
    assert dial.apply.call_count == count + 1
    dial.report(1,RELEASED)
    # Two quick clicks of a track command are limited to one.
    dial.pending.clear()
    dial.previous = dial.pressed = 0
    dial.report(1,UP); dial.hotkey(1,3); dial.report(1,RELEASED)
    dial.report(1,UP); dial.hotkey(1,3); dial.report(1,RELEASED)
    assert dial.apply.call_count == count + 2

    # Releasing the modifier frees every reservation and forgets half-seen events.
    dial.pending["windows",1] = time.monotonic()
    dial.modifier("ControlLeft",False)
    assert not dial.reserved and not dial.pending and dial.armed is None
    assert [call.args[1] for call in user.UnregisterHotKey.call_args_list[-3:]] == [1,2,3]
    count = dial.apply.call_count
    click(dial,UP,1)
    assert dial.apply.call_count == count

    # A click that began before the modifier went down does not fire when it is pressed.
    dial.report(1,UP)
    dial.modifier("ControlLeft",True)
    dial.report(1,UP); dial.hotkey(1,3)
    assert dial.apply.call_count == count
    dial.report(1,RELEASED)
    dial.modifier("ControlLeft",False)

    # Two modifiers held together arm nothing. A modifier without a mode arms nothing.
    dial.modifier("ControlLeft",True); dial.modifier("ShiftLeft",True)
    assert not dial.reserved and dial.armed is None
    click(dial,UP,1)
    dial.modifier("ControlLeft",False)
    assert not dial.reserved and dial.armed is None  # Shift has no mode
    click(dial,UP,1)
    dial.modifier("ShiftLeft",False)
    dial.modifier("AltLeft",True)
    assert not dial.reserved
    dial.modifier("AltLeft",False)
    # Left and right keys of one modifier count as one hold until both are up.
    dial.modifier("ControlLeft",True); dial.modifier("ControlRight",True)
    assert not dial.reserved
    dial.modifier("ControlRight",False)
    assert dial.armed == "Ctrl"
    dial.modifier("ControlLeft",False)
    assert dial.apply.call_count == count and not dial.reserved

    # Missed key release (lock screen, sleep): the timer frees the reservation.
    dial.modifier("ControlLeft",True)
    dial.tick()
    assert dial.armed == "Ctrl" and len(dial.reserved) == 3
    dial.key_down.return_value = False
    dial.tick()
    assert not dial.reserved and dial.armed is None and not dial.held
    dial.key_down.return_value = True

    # USB unplugged or the tray exits with the modifier held.
    dial.modifier("ControlLeft",True)
    dial.report(1,UP)
    dial.unplugged()
    assert not dial.reserved and not dial.held and not dial.pending and dial.down is None

    # Another program owns the hotkey: nothing stays half-registered and the UI is told.
    user.RegisterHotKey.side_effect = [1,0]
    user.UnregisterHotKey.reset_mock()
    dial.modifier("ControlLeft",True)
    assert not dial.reserved and dial.armed is None and "занято" in dial.error
    assert user.UnregisterHotKey.call_count == 1
    user.RegisterHotKey.side_effect = None
    dial.modifier("ControlLeft",False)
    assert dial.describe() == {"modes":{"Ctrl":"music"}, "menu":{}, "armed":None, "last":dial.last, "error":dial.error}

    # Settings: unknown names are refused, "off" means absent, nothing is on by default.
    for bad in (None, [], {"Win":"light"}, {"Shift":"volume"}, {"Shift":None}):
        try:
            dial.configure(bad)
            raise AssertionError(bad)
        except ValueError:
            pass
    assert dial.settings == {"Ctrl":"music"}
    dial.configure({"Shift":"off","Ctrl":"off","Alt":"off"})
    assert dial.settings == {} and StudioDial(Mock()).settings == {}
    dial.modifier("ControlLeft",True)
    assert not dial.reserved and not dial.held
    click(dial,UP,1)
    assert dial.apply.call_count == count

    # Only the music mode issues an app command, exactly one per click, and only when chosen.
    assert all(call.args[3] >> 16 in (8,9,10) for call in user.DefWindowProcW.call_args_list)  # volume handed back, no media command
    user.DefWindowProcW.reset_mock()
    music = dial_for({"Ctrl":"music"})
    music.modifier("ControlRight",True)
    click(music,UP,1); click(music,DOWN,-1,"windows"); click(music,MUTE,0)
    assert [call.args for call in music.user.DefWindowProcW.call_args_list] == [
        (1,0x319,1,11 << 16),(1,0x319,1,12 << 16),(1,0x319,1,14 << 16)]

    # Brightness, scenes and timeline never issue a media command.
    class App:
        def __init__(self):
            self.condition = threading.RLock()
            self.projects = {name:{"favorite":name in "bd","name":name.upper()} for name in "abcd"}
            self.manual_active, self.dim, self.playing = "a", False, True
            self.zone_level = {"keys":.9}
            self.scene, self.position = {"duration":1000}, 900
            self.fail = None
        def select(self, key):
            if self.fail:
                raise self.fail
            self.manual_active = key
            return self.projects[key]
        def tray_command(self, command):
            if command == "cinema": self.dim = not self.dim
            elif command == "pause": self.playing = not self.playing
            else: self.zone_level["keys"] = min(1,max(0,self.zone_level["keys"] + (.1 if command == "brighter" else -.1)))

    app = App()
    jobs = []
    dial = StudioDial(app, jobs.append)
    dial.user.DefWindowProcW.reset_mock()  # one mocked user32 is shared by every instance
    dial.key_down = Mock(return_value=True)
    dial.configure({"Shift":"light","Alt":"scenes","Ctrl":"timeline"})
    hints = []
    dial.notify = lambda text, level=None: hints.append((text, level))
    # Saving work is handed over, not run inside the Windows message handler.
    dial.modifier("AltLeft",True)
    click(dial,UP,1)
    assert app.manual_active == "a" and len(jobs) == 1
    jobs.pop()()
    assert app.manual_active == "b" and dial.last == "Alt · B"   # favourites only, from two up
    dial.defer = lambda action: action()
    click(dial,UP,1); assert app.manual_active == "d"
    click(dial,UP,1); assert app.manual_active == "b"
    click(dial,DOWN,-1,"windows"); assert app.manual_active == "d"
    app.projects["d"]["favorite"] = False                   # one favourite: the whole library
    click(dial,UP,1); assert app.manual_active == "a"
    click(dial,DOWN,-1); assert app.manual_active == "d"
    click(dial,MUTE,0); assert not app.playing and dial.last == "Alt · Пауза"
    click(dial,MUTE,0); assert app.playing
    app.fail = OSError("диск переполнен")                   # the profile could not be saved
    click(dial,UP,1)
    assert app.manual_active == "d" and "диск" in dial.error
    app.fail = None
    click(dial,UP,1); assert app.manual_active == "a" and not dial.error
    dial.modifier("AltLeft",False)

    dial.modifier("ShiftRight",True)
    for _ in range(4):
        click(dial,UP,1)
    assert app.zone_level["keys"] == 1 and dial.last == "Shift · Яркость 100%"
    for _ in range(14):
        click(dial,DOWN,-1,"windows")
    assert app.zone_level["keys"] == 0
    assert hints[-1] == ("Яркость 0%", 0) and ("Яркость 100%", 1) in hints and ("B", None) in hints
    click(dial,MUTE,0); assert app.dim and dial.last == "Shift · RGB выключен" and hints[-1] == ("RGB выключен", 0)
    click(dial,UP,1); assert dial.last == "Shift · RGB выключен"   # turning while off says so
    click(dial,MUTE,0); assert not app.dim
    dial.modifier("ShiftRight",False)

    dial.modifier("ControlLeft",True)
    click(dial,UP,1); assert app.position == 1000
    click(dial,UP,1); assert app.position == 1000
    app.position = 100
    click(dial,DOWN,-1); click(dial,DOWN,-1); assert app.position == 0
    app.playing = False
    click(dial,UP,1); assert app.position == 250 and not app.playing
    click(dial,MUTE,0); assert app.playing
    dial.stop()
    assert not dial.user.DefWindowProcW.called and not dial.reserved

    # Tabs: only for Ctrl and Tab, one key batch per click, nothing on a wheel press.
    for bad in ({"Shift":"tabs"}, {"Alt":"tabs"}, {"Tab":"light"}, {"Tab":"music"}):
        try:
            dial.configure(bad)
            raise AssertionError(bad)
        except ValueError:
            pass
    dial.configure({"Tab":"tabs","Ctrl":"tabs"})
    dial.send_keys = Mock()
    dial.user.RegisterHotKey.reset_mock()
    click(dial,UP,1)
    assert not dial.send_keys.called                        # no key held: plain volume
    dial.modifier("Tab",True)
    assert [call.args[1:] for call in dial.user.RegisterHotKey.call_args_list] == [(1,0,0xAE),(2,0,0xAD),(3,0,0xAF)]
    click(dial,UP,1); click(dial,DOWN,-1,"windows"); click(dial,MUTE,0)
    assert [call.args[0] for call in dial.send_keys.call_args_list] == [[0x11,0x22],[0x11,0x21]]
    assert dial.last == "Tab · Вкладки"
    dial.hotkey(1,3); dial.hotkey(1,3)                      # volume key of another keyboard while Tab is held
    assert dial.send_keys.call_count == 2
    dial.modifier("ShiftLeft",True)                          # Shift+Tab is ordinary typing, not a wheel mode
    assert not dial.reserved
    dial.modifier("ShiftLeft",False); dial.modifier("Tab",False)
    assert not dial.reserved and not dial.pending
    dial.modifier("ControlLeft",True)
    click(dial,UP,1); click(dial,DOWN,-1)
    assert [call.args[0] for call in dial.send_keys.call_args_list[2:]] == [[0x09],[0x10,0x09]]
    dial.send_keys.side_effect = OSError("Windows не приняла переключение вкладки.")
    click(dial,UP,1)
    assert "не приняла" in dial.error
    dial.stop()
    del dial.send_keys                                       # the real batch: press in order, release in reverse
    dial.user.SendInput.return_value = 4
    dial.armed = "Tab"
    assert dial.apply("tabs",1,1) == "Следующая вкладка"
    count, batch, size = dial.user.SendInput.call_args.args
    assert (count, size) == (4, 40) and [(e.key.vk, e.key.flags) for e in batch] == [(0x11,0),(0x22,1),(0x22,3),(0x11,2)]
    dial.armed = None
# Menu: one modifier, the wheel press picks the function and the hint names it.
with patch("studio_dial.c.WinDLL", create=True):
    dial = dial_for({"Ctrl":"menu", "Alt":"menu"})
    dial.apply = Mock(return_value="OK")
    shown = []
    dial.notify = lambda text, level=None: shown.append(text)
    assert dial.menu_items("Ctrl") == ("light","scenes","tabs","music") and dial.menu_items("Alt") == ("light","scenes","music")
    dial.modifier("ControlLeft",True)
    click(dial,UP,1)
    assert dial.apply.call_args.args[:2] == ("light",1)
    click(dial,MUTE,0)
    assert shown[-1] == "Колесо · Сцены" and dial.describe()["menu"] == {"Ctrl":"scenes","Alt":"light"}
    assert dial.apply.call_count == 1  # the press only switches, nothing is toggled
    click(dial,DOWN,-1)
    assert dial.apply.call_args.args[:2] == ("scenes",-1)
    click(dial,MUTE,0); click(dial,UP,1)
    assert dial.apply.call_args.args[:2] == ("tabs",1)
    click(dial,MUTE,0); click(dial,MUTE,0)
    assert shown[-1] == "Колесо · Яркость RGB"  # wraps round
    # A second press inside the rate limit does not skip a function.
    dial.report(1,MUTE); dial.hotkey(1,HOTKEY[0]); dial.report(1,RELEASED)
    dial.report(1,MUTE); dial.hotkey(1,HOTKEY[0]); dial.report(1,RELEASED)
    assert dial.describe()["menu"]["Ctrl"] == "scenes"
    dial.modifier("ControlLeft",False)
    # The choice survives a settings save but not a change of mode.
    dial.configure({"Ctrl":"menu"})
    assert dial.describe()["menu"] == {"Ctrl":"scenes"}
    dial.configure({"Ctrl":"light"})
    assert dial.describe()["menu"] == {} and dial.menu == {}
    try:
        dial.configure({"Tab":"menu"})
        raise AssertionError("Tab must not take the menu")
    except ValueError:
        pass

# The wheel on its own: reserved by the timer while no modifier is held, released when the keyboard is gone.
with patch("studio_dial.c.WinDLL", create=True):
    dial = dial_for({"Wheel":"menu", "Shift":"light"})
    user = dial.user
    dial.apply = Mock(return_value="OK")
    shown = []
    dial.notify = lambda text, level=None: shown.append(text)
    assert dial.menu_items("Wheel") == ("volume","light","scenes","tabs","music")
    assert dial.armed is None and not user.RegisterHotKey.called  # nothing happens off the message thread
    dial.tick()
    # Plain volume first: only the press is taken, a turn still reaches Windows.
    assert dial.armed == "Wheel" and dial.reserved == [2]
    assert [call.args[2:] for call in user.RegisterHotKey.call_args_list] == [(0,0xAD)]
    click(dial,UP,1)
    assert not dial.apply.called
    click(dial,MUTE,0)
    assert shown[-1] == "Колесо · Яркость RGB" and dial.reserved == [1,2,3] and dial.last.startswith("Колесо · ")
    click(dial,UP,1)
    assert dial.apply.call_args.args[:2] == ("light",1)
    # Another modifier takes over while it is held, and an unassigned one leaves volume alone.
    dial.modifier("ShiftLeft",True)
    assert dial.armed == "Shift"
    dial.modifier("ShiftLeft",False)
    assert dial.armed == "Wheel" and dial.reserved == [1,2,3]
    dial.modifier("AltLeft",True)
    assert dial.armed is None and not dial.reserved
    dial.tick()
    assert dial.armed is None
    dial.modifier("AltLeft",False)
    # Unplugged: the volume keys of other devices work again until the KD98 is back.
    dial.connected = lambda: False
    dial.tick()
    assert dial.armed is None and not dial.reserved
    dial.connected = lambda: True
    dial.unplugged(); dial.tick()
    assert dial.armed == "Wheel"
    # Back to plain volume at the end of the list.
    for _ in range(4):
        click(dial,MUTE,0)
    assert shown[-1] == "Колесо · Громкость" and dial.reserved == [2]
    # A busy key is reported once, not retried four times a second.
    dial.stop(); user.RegisterHotKey.reset_mock(); user.RegisterHotKey.return_value = 0
    dial.tick(); dial.tick()
    assert user.RegisterHotKey.call_count == 1 and "Колесо занято" in dial.error
    user.RegisterHotKey.return_value = 1
    # A single function without the menu.
    dial = dial_for({"Wheel":"tabs"})
    dial.send_keys = Mock()
    dial.tick(); click(dial,UP,1)
    assert dial.send_keys.call_args.args[0] == [studio_dial.VK_CONTROL, studio_dial.VK_NEXT]

# Review fixes: a lost key release, a press right after a turn, and the idle return to volume.
with patch("studio_dial.c.WinDLL", create=True):
    dial = dial_for({"Wheel":"menu"})
    dial.apply = Mock(return_value="OK")
    shown = []
    dial.notify = lambda text, level=None: shown.append(text)
    # Ctrl + Alt + Del: the releases never arrive. The timer notices and the wheel works again.
    dial.modifier("ControlLeft",True); dial.modifier("AltLeft",True)
    dial.tick()
    assert dial.armed is None and len(dial.held) == 2
    dial.key_down = Mock(return_value=False)
    dial.tick()
    assert not dial.held and dial.armed == "Wheel"
    # A press straight after a turn is not swallowed by the turn's rate limit.
    click(dial,MUTE,0)
    dial.report(1,UP); dial.hotkey(1,HOTKEY[1]); dial.report(1,RELEASED)
    dial.report(1,MUTE); dial.hotkey(1,HOTKEY[0]); dial.report(1,RELEASED)
    assert dial.apply.call_args.args[:2] == ("light",1) and shown[-1] == "Колесо · Сцены"
    # Left on another function, the wheel on its own returns to plain volume.
    dial.tick()
    assert dial.describe()["menu"] == {"Wheel":"scenes"}
    dial.used -= studio_dial.MENU_IDLE + 1
    dial.tick()
    assert dial.describe()["menu"] == {"Wheel":"volume"} and dial.reserved == [2] and shown[-1] == "Колесо · Громкость"
    # A menu on a modifier keeps its place: the modifier itself says what is going on.
    dial = dial_for({"Ctrl":"menu"})
    dial.modifier("ControlLeft",True); click(dial,MUTE,0); dial.tick()
    assert dial.describe()["menu"] == {"Ctrl":"scenes"}

# Functions for the active window: zoom, sideways scroll, seek, undo and redo, virtual desktops.
with patch("studio_dial.c.WinDLL", create=True):
    C, W, L, R = studio_dial.VK_CONTROL, studio_dial.VK_LWIN, studio_dial.VK_LEFT, studio_dial.VK_RIGHT
    def sent(dial):
        calls = [(call.args[0], call.kwargs) for call in dial.send_keys.call_args_list]
        dial.send_keys.reset_mock()
        return calls
    def fresh(settings):
        dial = dial_for(settings)
        dial.send_keys = Mock()
        dial.tick()
        return dial
    def turn(dial, *steps):
        for key, direction in steps:
            dial.previous = dial.pressed = 0
            click(dial, key, direction)
    dial = fresh({"Wheel":"zoom"})
    turn(dial, (UP,1), (DOWN,-1), (MUTE,0))
    assert sent(dial) == [([C],{"wheel":1}), ([C],{"wheel":-1}), ([C,0x30],{})] and dial.last == "Колесо · Масштаб 100%"
    dial = fresh({"Wheel":"hscroll"})
    turn(dial, (UP,1), (DOWN,-1), (MUTE,0))
    assert sent(dial) == [([],{"wheel":1,"sideways":True}), ([],{"wheel":-1,"sideways":True})]
    dial = fresh({"Wheel":"seek"})
    turn(dial, (UP,1), (DOWN,-1), (MUTE,0))
    assert sent(dial) == [([R],{}), ([L],{}), ([0x20],{})]
    dial = fresh({"Wheel":"undo"})
    turn(dial, (UP,1), (DOWN,-1), (MUTE,0))
    assert sent(dial) == [([C,0x59],{}), ([C,0x5A],{})] and dial.last == "Колесо · Отмена и повтор"
    dial = fresh({"Wheel":"desktops"})
    turn(dial, (UP,1), (DOWN,-1), (MUTE,0))
    assert sent(dial) == [([C,W,R],{}), ([C,W,L],{}), ([W,0x09],{})]
    dial.report(1,UP); dial.hotkey(1,HOTKEY[1]); dial.report(1,RELEASED)
    dial.report(1,UP); dial.hotkey(1,HOTKEY[1]); dial.report(1,RELEASED)
    assert len(sent(dial)) == 1                              # a fast spin moves one desktop, not several
    # A held modifier is already part of the shortcut and is never pressed a second time.
    dial = fresh({"Ctrl":"zoom", "Shift":"hscroll"})
    dial.modifier("ControlLeft",True); turn(dial, (UP,1), (MUTE,0))
    assert sent(dial) == [([],{"wheel":1}), ([0x30],{})]
    dial.modifier("ControlLeft",False); dial.modifier("ShiftLeft",True); turn(dial, (UP,1))
    assert sent(dial) == [([],{"wheel":-1,"sideways":False})]   # Shift + wheel down is a step to the right
    dial.modifier("ShiftLeft",False); dial.configure({"Ctrl":"undo"})
    dial.send_keys = Mock(); dial.modifier("ControlLeft",True); turn(dial, (DOWN,-1))
    assert sent(dial) == [([0x5A],{})]
    dial.stop()
    # Each mode is offered only where the held key does not change what it sends.
    for bad in ({"Alt":"zoom"}, {"Shift":"undo"}, {"Shift":"tabs"}, {"Ctrl":"hscroll"}, {"Ctrl":"seek"}, {"Alt":"desktops"}, {"Tab":"zoom"}):
        try:
            dial_for(bad)
            raise AssertionError(f"{bad} must be refused")
        except ValueError:
            pass
    # The menu cycles through the chosen functions only; the list is validated and saved when it is not the default.
    dial = fresh({"Wheel":"menu"})
    assert dial.export() == {"Wheel":"menu"} and dial.menu_items("Wheel") == ("volume","light","scenes","tabs","music")
    dial.configure({"Wheel":"menu", "Ctrl":"menu", "menu":["zoom","volume","undo","seek"]})
    assert dial.export() == {"Wheel":"menu", "Ctrl":"menu", "menu":["volume","zoom","seek","undo"]}
    assert dial.menu_items("Wheel") == ("volume","zoom","seek","undo") and dial.menu_items("Ctrl") == ("zoom","undo")
    dial.configure({"Alt":"menu", "menu":["zoom"]})
    assert dial.menu_items("Alt") == ("light",)               # nothing chosen fits Alt: brightness is the fallback
    dial.menu = {"Wheel":4}; dial.configure({"Wheel":"menu", "menu":["volume","zoom"]})
    assert dial.current("Wheel") in ("volume","zoom")         # a shorter list never leaves the position out of range
    for bad in ([], ["light","light"], ["off"], ["menu"], "light", [1]):
        try:
            dial.configure({"Wheel":"menu", "menu":bad})
            raise AssertionError(f"menu {bad!r} must be refused")
        except ValueError:
            pass
    dial.stop()
    # The real batch: keys down, one wheel step, keys up in reverse order.
    dial = dial_for({"Wheel":"zoom"})
    dial.user.SendInput.return_value = 3
    dial.send_keys([C], wheel=-1)
    count, batch, size = dial.user.SendInput.call_args.args
    assert count == 3 and [item.kind for item in batch] == [1,0,1]
    assert (batch[0].key.vk, batch[0].key.flags, batch[2].key.vk, batch[2].key.flags) == (C,0,C,2)
    assert (batch[1].mouse.data, batch[1].mouse.flags) == (-120, 0x0800)
    dial.user.SendInput.return_value = 1
    dial.send_keys([], wheel=1, sideways=True)
    assert dial.user.SendInput.call_args.args[1][0].mouse.flags == 0x1000
    dial.stop()

# A wheel that cannot be pressed: Ctrl and a turn choose what the wheel on its own does.
with patch("studio_dial.c.WinDLL", create=True):
    shown = []
    dial = dial_for({"Wheel":"menu", "Ctrl":"pick", "menu":["volume","light","zoom"]})
    dial.notify = lambda text, level=None: shown.append(text)
    dial.send_keys = Mock(); dial.tick()
    assert dial.current("Wheel") == "volume"
    dial.modifier("ControlLeft",True)
    click(dial,UP,1)
    assert dial.current("Wheel") == "light" and shown[-1] == "Колесо · Яркость RGB" and not dial.send_keys.called
    click(dial,MUTE,0)                                       # a press does nothing here
    assert dial.current("Wheel") == "light"
    click(dial,UP,1); assert dial.current("Wheel") == "zoom"
    click(dial,UP,1); assert dial.current("Wheel") == "volume"
    click(dial,DOWN,-1); assert dial.current("Wheel") == "zoom" and shown[-1] == "Колесо · Масштаб"
    dial.modifier("ControlLeft",False)
    assert dial.armed == "Wheel" and len(dial.reserved) == 3   # the wheel alone now owns all three keys
    click(dial,UP,1)
    assert dial.send_keys.call_args.kwargs == {"wheel":1}      # and zooms
    dial.used -= studio_dial.MENU_IDLE + 1; dial.tick()
    assert dial.current("Wheel") == "volume"                   # left alone, it is volume again
    dial.stop()
    dial = dial_for({"Ctrl":"pick"})                           # nothing to choose from: say so, change nothing
    dial.modifier("ControlLeft",True); click(dial,UP,1)
    assert "Меню функций" in dial.error and dial.menu == {}
    dial.stop()
    for bad in ({"Wheel":"pick"}, {"Tab":"pick"}):
        try:
            dial_for(bad)
            raise AssertionError(f"{bad} must be refused")
        except ValueError:
            pass

# TV volume through Flingport: a local request per click, never a key press and never the PC volume.
import flingport
class Bridge:
    def __init__(self, state, port=47615):
        self.state, self.port, self.calls = state, port, []
    def __call__(self, port, path, body=None, timeout=.8):
        if port != self.port:
            raise OSError("closed")
        self.calls.append((path, body))
        return dict(self.state) if path == "/v1/status" else {"ok":True}
with patch("studio_dial.c.WinDLL", create=True):
    bridge = Bridge({"app":"fling", "device":{"name":"TV"}, "volume":50, "cast_volume":True})
    dial = fresh({"Wheel":"tv"})
    dial.tv = flingport.TvVolume(bridge)
    shown = []
    dial.notify = lambda text, level=None: shown.append((text, level))
    turn(dial, (UP,1), (UP,1), (DOWN,-1), (MUTE,0))
    assert bridge.calls == [("/v1/status",None), ("/v1/action",{"action":"volume","level":54}), ("/v1/action",{"action":"volume","level":58}),
                            ("/v1/action",{"action":"volume","level":54}), ("/v1/action",{"action":"play_pause"})], bridge.calls
    assert shown[:3] == [("ТВ · громкость 54%",.54), ("ТВ · громкость 58%",.58), ("ТВ · громкость 54%",.54)] and not sent(dial)
    assert dial.last == "Колесо · ТВ · пуск / пауза" and dial.tv.port == 47615
    tv = flingport.TvVolume(Bridge({"app":"fling", "device":{"name":"TV"}, "volume":98, "cast_volume":True}))
    assert [tv.turn(1)[0] for _ in range(2)] == ["ТВ · громкость 100%"]*2                 # stays inside 0…100
    paired = Bridge({"app":"fling", "device":{"name":"TV"}, "volume":None, "cast_volume":False})
    tv = flingport.TvVolume(paired)
    assert tv.turn(-1) == ("ТВ · тише", None) and paired.calls[-1] == ("/v1/action",{"action":"key","key":"vol_down"})
    for state, message in (({"app":"other"}, "не отвечает"), ({"app":"fling", "device":None}, "не выбран")):
        dial = fresh({"Wheel":"tv"})
        dial.tv = flingport.TvVolume(Bridge(state))
        turn(dial, (UP,1))
        assert message in dial.error and all(path == "/v1/status" for path, _ in dial.tv.request.calls), dial.error
    dial = fresh({"Alt":"tv", "Wheel":"menu", "menu":["volume","tv"]})
    assert dial.export()["menu"] == ["volume","tv"]

print("PASS: zoom, sideways scroll, seek, undo, desktops, menu list; wheel pairing in both orders, stray and late events, repeats, modifiers, stuck reservation, "
      "hotkey conflict, scene/brightness/timeline limits, no media command outside the music mode")
