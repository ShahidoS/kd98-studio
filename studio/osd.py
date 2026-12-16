"""A small hint over other windows for wheel actions.

The window never takes focus, ignores the mouse and hides itself after a moment.
"""
import ctypes as c
from ctypes import wintypes as w
import sys
import threading

SHOW, HIDE_AFTER_MS = 0x8001, 1300  # WM_APP + 1
BACKGROUND, TRACK, ACCENT, TEXT = 0x292217, 0x473D31, 0xCEFF54, 0xF7F6E7  # 0x00BBGGRR


class Paint(c.Structure):
    _fields_ = [("dc", w.HDC), ("erase", w.BOOL), ("area", w.RECT), ("restore", w.BOOL),
                ("update", w.BOOL), ("reserved", c.c_byte * 32)]


class Monitor(c.Structure):
    _fields_ = [("size", w.DWORD), ("screen", w.RECT), ("work", w.RECT), ("flags", w.DWORD)]


class Osd:
    def __init__(self):
        self.text, self.level = "", None
        self.window = None
        self.post = None
        self.ready = threading.Event()
        self.thread = threading.Thread(target=self.run, name="KD98 hint", daemon=True)
        self.thread.start()
        self.ready.wait(3)

    def show(self, text, level=None):
        """Show `text`, with a bar when `level` is between 0 and 1. Safe from any thread."""
        self.text, self.level = str(text), level
        if self.window:
            self.post(self.window, SHOW, 0, 0)

    def close(self):
        if self.window:
            self.post(self.window, 0x0010, 0, 0)
        self.thread.join(2)

    def run(self):
        try:
            if sys.platform == "win32":
                self.loop()
        except OSError:
            pass  # No hint is better than a broken wheel.
        finally:
            self.window = None
            self.ready.set()

    def loop(self):
        user = c.WinDLL("user32", use_last_error=True)
        gdi = c.WinDLL("gdi32", use_last_error=True)
        kernel = c.WinDLL("kernel32", use_last_error=True)
        procedure = c.WINFUNCTYPE(c.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM)

        class WindowClass(c.Structure):
            _fields_ = [("style", w.UINT), ("procedure", procedure), ("extraClass", c.c_int),
                        ("extraWindow", c.c_int), ("instance", w.HINSTANCE), ("icon", w.HICON),
                        ("cursor", w.HANDLE), ("background", w.HBRUSH), ("menu", w.LPCWSTR), ("name", w.LPCWSTR)]

        def bind(dll, name, result, *types):
            function = getattr(dll, name)
            function.restype, function.argtypes = result, types
            return function

        instance = bind(kernel, "GetModuleHandleW", w.HMODULE, w.LPCWSTR)(None)
        register_class = bind(user, "RegisterClassW", w.ATOM, c.POINTER(WindowClass))
        unregister_class = bind(user, "UnregisterClassW", w.BOOL, w.LPCWSTR, w.HINSTANCE)
        create = bind(user, "CreateWindowExW", w.HWND, w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD,
                      c.c_int, c.c_int, c.c_int, c.c_int, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID)
        default = bind(user, "DefWindowProcW", c.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
        destroy = bind(user, "DestroyWindow", w.BOOL, w.HWND)
        quit_message = bind(user, "PostQuitMessage", None, c.c_int)
        self.post = bind(user, "PostMessageW", w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
        get_message = bind(user, "GetMessageW", w.BOOL, c.POINTER(w.MSG), w.HWND, w.UINT, w.UINT)
        dispatch = bind(user, "DispatchMessageW", c.c_ssize_t, c.POINTER(w.MSG))
        set_timer = bind(user, "SetTimer", c.c_size_t, w.HWND, c.c_size_t, w.UINT, w.LPVOID)
        kill_timer = bind(user, "KillTimer", w.BOOL, w.HWND, c.c_size_t)
        show_window = bind(user, "ShowWindow", w.BOOL, w.HWND, c.c_int)
        place = bind(user, "SetWindowPos", w.BOOL, w.HWND, w.HWND, c.c_int, c.c_int, c.c_int, c.c_int, w.UINT)
        opacity = bind(user, "SetLayeredWindowAttributes", w.BOOL, w.HWND, w.DWORD, c.c_byte, w.DWORD)
        set_region = bind(user, "SetWindowRgn", c.c_int, w.HWND, w.HANDLE, w.BOOL)
        invalidate = bind(user, "InvalidateRect", w.BOOL, w.HWND, c.c_void_p, w.BOOL)
        begin = bind(user, "BeginPaint", w.HDC, w.HWND, c.POINTER(Paint))
        end = bind(user, "EndPaint", w.BOOL, w.HWND, c.POINTER(Paint))
        client = bind(user, "GetClientRect", w.BOOL, w.HWND, c.POINTER(w.RECT))
        fill = bind(user, "FillRect", c.c_int, w.HDC, c.POINTER(w.RECT), w.HBRUSH)
        draw = bind(user, "DrawTextW", c.c_int, w.HDC, w.LPCWSTR, c.c_int, c.POINTER(w.RECT), w.UINT)
        foreground = bind(user, "GetForegroundWindow", w.HWND)
        monitor_of = bind(user, "MonitorFromWindow", w.HANDLE, w.HWND, w.DWORD)
        monitor_info = bind(user, "GetMonitorInfoW", w.BOOL, w.HANDLE, c.POINTER(Monitor))
        brush = bind(gdi, "CreateSolidBrush", w.HBRUSH, w.DWORD)
        font_of = bind(gdi, "CreateFontW", w.HANDLE, c.c_int, c.c_int, c.c_int, c.c_int, c.c_int, w.DWORD, w.DWORD,
                       w.DWORD, w.DWORD, w.DWORD, w.DWORD, w.DWORD, w.DWORD, w.LPCWSTR)
        select = bind(gdi, "SelectObject", w.HANDLE, w.HDC, w.HANDLE)
        delete = bind(gdi, "DeleteObject", w.BOOL, w.HANDLE)
        text_color = bind(gdi, "SetTextColor", w.DWORD, w.HDC, w.DWORD)
        mode = bind(gdi, "SetBkMode", c.c_int, w.HDC, c.c_int)
        rounded = bind(gdi, "CreateRoundRectRgn", w.HANDLE, c.c_int, c.c_int, c.c_int, c.c_int, c.c_int, c.c_int)

        try:
            scale = bind(user, "GetDpiForSystem", w.UINT)() / 96
        except AttributeError:
            scale = 1
        px = lambda value: round(value * scale)
        brushes = {color: brush(color) for color in (BACKGROUND, TRACK, ACCENT)}
        font = font_of(-px(17), 0, 0, 0, 600, 0, 0, 0, 1, 0, 0, 5, 0, "Segoe UI")

        def paint(window):
            state = Paint()
            dc = begin(window, c.byref(state))
            area = w.RECT()
            client(window, c.byref(area))
            fill(dc, c.byref(area), brushes[BACKGROUND])
            level = self.level
            label = w.RECT(px(18), 0, area.right - px(18), area.bottom - (px(16) if level is not None else 0))
            previous = select(dc, font)
            mode(dc, 1)
            text_color(dc, TEXT)
            draw(dc, self.text, -1, c.byref(label), 0x8825)  # centred, one line, ellipsis, no prefix
            select(dc, previous)
            if level is not None:
                track = w.RECT(px(18), area.bottom - px(18), area.right - px(18), area.bottom - px(12))
                fill(dc, c.byref(track), brushes[TRACK])
                track.right = track.left + round((track.right - track.left) * max(0, min(1, level)))
                fill(dc, c.byref(track), brushes[ACCENT])
            end(window, c.byref(state))

        def reveal(window):
            width, height = px(300), px(62 if self.level is not None else 48)
            info = Monitor(size=c.sizeof(Monitor))
            if not monitor_info(monitor_of(foreground(), 1), c.byref(info)):
                return
            left = (info.work.left + info.work.right - width) // 2
            top = info.work.bottom - height - px(72)
            set_region(window, rounded(0, 0, width + 1, height + 1, px(16), px(16)), True)
            place(window, w.HWND(-1), left, top, width, height, 0x0050)  # topmost, shown, not activated
            invalidate(window, None, True)
            set_timer(window, 1, HIDE_AFTER_MS, None)

        @procedure
        def window_proc(window, message, parameter, extra):
            if message == SHOW:
                reveal(window)
                return 0
            if message == 0x0113:  # WM_TIMER
                kill_timer(window, 1)
                show_window(window, 0)
                return 0
            if message == 0x000F:  # WM_PAINT
                paint(window)
                return 0
            if message == 0x0010:  # WM_CLOSE
                destroy(window)
                return 0
            if message == 0x0002:  # WM_DESTROY
                quit_message(0)
                return 0
            return default(window, message, parameter, extra)

        name = f"KD98StudioHint{id(self)}"
        if not register_class(c.byref(WindowClass(procedure=window_proc, instance=instance, name=name))):
            raise c.WinError(c.get_last_error())
        try:
            # Layered, topmost, click-through, never activated, absent from the taskbar and Alt+Tab.
            window = create(0x080800A8, name, "KD98 Studio", 0x80000000, 0, 0, 0, 0, None, None, instance, None)
            if not window:
                raise c.WinError(c.get_last_error())
            opacity(window, 0, 236, 2)
            self.window = window
            self.ready.set()
            message = w.MSG()
            while get_message(c.byref(message), None, 0, 0) > 0:
                dispatch(c.byref(message))
        finally:
            self.window = None
            for handle in (*brushes.values(), font):
                delete(handle)
            unregister_class(name, instance)
