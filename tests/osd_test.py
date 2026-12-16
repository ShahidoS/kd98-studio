"""The wheel hint appears without taking focus and hides itself."""
import ctypes
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "studio"))
import osd

if sys.platform != "win32":
    print("SKIP: Windows only")
    raise SystemExit
user = ctypes.windll.user32
user.GetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int]
user.IsWindowVisible.argtypes = user.IsWindow.argtypes = [ctypes.c_void_p]
osd.HIDE_AFTER_MS = 250
hint = osd.Osd()
window = hint.window
assert window and not user.IsWindowVisible(window)
style = user.GetWindowLongW(window, -20)
assert style & 0x08000000 and style & 0x20 and style & 0x8 and style & 0x80  # no activate, click-through, topmost, tool
focus = user.GetForegroundWindow()
hint.show("Яркость 60%", .6)
hint.show("Следующая вкладка")
time.sleep(.12)
assert user.IsWindowVisible(window) and user.GetForegroundWindow() == focus != window
time.sleep(.5)
assert not user.IsWindowVisible(window)
hint.close()
assert not hint.thread.is_alive() and not user.IsWindow(window) and hint.window is None
hint.show("after close")  # ignored
print("PASS: wheel hint is topmost, click-through, keeps focus where it was, hides and closes.")
