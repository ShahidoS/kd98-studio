"""Receive key-down positions from one Akko USB model while output is enabled."""

import ctypes as c
from ctypes import wintypes as w
import sys
import threading
import uuid

from keys import decode_scan


class Header(c.Structure):
    _fields_ = [("kind", w.DWORD), ("size", w.DWORD), ("device", w.HANDLE), ("parameter", w.WPARAM)]


class KeyboardData(c.Structure):
    _fields_ = [("make", w.USHORT), ("flags", w.USHORT), ("reserved", w.USHORT), ("virtual", w.USHORT),
                ("message", w.UINT), ("extra", w.ULONG)]


class RawDevice(c.Structure):
    _fields_ = [("page", w.USHORT), ("usage", w.USHORT), ("flags", w.DWORD), ("window", w.HWND)]


class AkkoInput:
    def __init__(self, press, release=None):
        self.press = press
        self.release = release or (lambda key: None)
        self.window = None
        self.thread = None
        self.ready = threading.Event()
        self.error = None

    def start(self):
        self.error = None
        self.ready.clear()
        self.thread = threading.Thread(target=self._run, name="Akko Raw Input", daemon=True)
        self.thread.start()
        if not self.ready.wait(3):
            raise RuntimeError("Windows не запустила фоновый ввод.")
        if self.error:
            raise RuntimeError(f"Фоновый ввод недоступен: {self.error}") from self.error

    def stop(self):
        if self.window:
            self.post(self.window, 0x0010, 0, 0)
        if self.thread:
            self.thread.join(2)

    def _run(self):
        try:
            self._message_loop()
        except (OSError, RuntimeError) as error:
            self.error = error
        finally:
            self.window = None
            self.ready.set()

    def _message_loop(self):
        if sys.platform != "win32":
            raise RuntimeError("требуется Windows")
        user = c.WinDLL("user32", use_last_error=True)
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
        register = bind(user, "RegisterRawInputDevices", w.BOOL, c.POINTER(RawDevice), w.UINT, w.UINT)
        get_data = bind(user, "GetRawInputData", w.UINT, w.HANDLE, w.UINT, w.LPVOID, c.POINTER(w.UINT), w.UINT)
        get_info = bind(user, "GetRawInputDeviceInfoW", w.UINT, w.HANDLE, w.UINT, w.LPVOID, c.POINTER(w.UINT))
        cache, held = {}, set()
        failed = 0xFFFFFFFF

        def belongs(device):
            if device not in cache:
                length = w.UINT()
                valid = False
                if device and get_info(device, 0x20000007, None, c.byref(length)) != failed and length.value:
                    buffer = c.create_unicode_buffer(length.value)
                    if get_info(device, 0x20000007, buffer, c.byref(length)) != failed:
                        valid = "VID_3151&PID_4010&" in buffer.value.upper()
                cache[device] = valid
            return cache[device]

        @procedure
        def window_proc(window, message, parameter, raw):
            if message == 0x00FE:  # WM_INPUT_DEVICE_CHANGE
                cache.pop(raw, None)
                for token in tuple(held):
                    if token[0] == raw:
                        held.discard(token)
                        self.release(token[1])
            elif message == 0x00FF:  # WM_INPUT
                buffer = c.create_string_buffer(128)
                size = w.UINT(len(buffer))
                count = get_data(raw, 0x10000003, buffer, c.byref(size), c.sizeof(Header))
                if count != failed and count >= c.sizeof(Header) + c.sizeof(KeyboardData):
                    header = Header.from_buffer(buffer)
                    if header.kind == 1 and belongs(header.device):
                        event = KeyboardData.from_buffer(buffer, c.sizeof(Header))
                        key = decode_scan(event.make, event.flags, event.virtual)
                        if key is not None:
                            token = (header.device, key)
                            if event.flags & 1:
                                held.discard(token)
                                self.release(key)
                            elif token not in held:
                                if event.virtual != 0x13:
                                    held.add(token)
                                self.press(key)
            elif message == 0x0010:  # WM_CLOSE
                destroy(window)
                return 0
            elif message == 0x0002:  # WM_DESTROY
                quit_message(0)
                return 0
            return default(window, message, parameter, raw)

        name = "AkkoStudio_" + uuid.uuid4().hex
        if not register_class(c.byref(WindowClass(procedure=window_proc, instance=instance, name=name))):
            raise c.WinError(c.get_last_error())
        try:
            window = create(0, name, "", 0, 0, 0, 0, 0, c.c_void_p(-3), None, instance, None)
            if not window:
                raise c.WinError(c.get_last_error())
            self.window = window
            try:
                target = RawDevice(1, 6, 0x100 | 0x2000, window)  # INPUTSINK | DEVNOTIFY
                if not register(c.byref(target), 1, c.sizeof(target)):
                    raise c.WinError(c.get_last_error())
                self.ready.set()
                message = w.MSG()
                while get_message(c.byref(message), None, 0, 0) > 0:
                    dispatch(c.byref(message))
            finally:
                unregister = RawDevice(1, 6, 1, None)
                register(c.byref(unregister), 1, c.sizeof(unregister))
                destroy(window)
        finally:
            unregister_class(name, instance)
