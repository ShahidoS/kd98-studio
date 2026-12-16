"""Windows HID discovery and reports for the wired Dark Project KD98."""

from contextlib import contextmanager
import ctypes as c
from ctypes import wintypes as w
import re
import sys
import uuid

REPORT_SIZE = 64
HID_GUID = uuid.UUID("4d1e55b2-f16f-11cf-88cb-001111000030")
VID, PID = 0x05AC, 0x024F
PRODUCT = "KD98"
RGB_INTERFACE = re.compile(r"^\\\\\?\\hid#vid_05ac&pid_024f&mi_02#", re.I)
KEYBOARD_INTERFACE = re.compile(r"^\\\\\?\\hid#vid_05ac&pid_024f&mi_0[01](?:#|&col03#)", re.I)
INVALID_HANDLE = c.c_void_p(-1).value


class DeviceError(Exception):
    pass


class HidAttributes(c.Structure):
    _fields_ = [("size", w.ULONG), ("vid", w.USHORT),
                ("pid", w.USHORT), ("version", w.USHORT)]


class WindowsUsb:
    def __init__(self):
        if sys.platform != "win32":
            raise DeviceError("USB-вывод KD98 требует Windows.")
        kernel = c.WinDLL("kernel32", use_last_error=True)
        hid = c.WinDLL("hid", use_last_error=True)
        config = c.WinDLL("cfgmgr32")

        def bind(dll, name, result, *types):
            function = getattr(dll, name)
            function.restype, function.argtypes = result, types
            return function

        self.open = bind(kernel, "CreateFileW", w.HANDLE, w.LPCWSTR, w.DWORD, w.DWORD,
                         c.c_void_p, w.DWORD, w.DWORD, w.HANDLE)
        self.close = bind(kernel, "CloseHandle", w.BOOL, w.HANDLE)
        self.attributes = bind(hid, "HidD_GetAttributes", c.c_ubyte, w.HANDLE, c.POINTER(HidAttributes))
        self.product = bind(hid, "HidD_GetProductString", c.c_ubyte, w.HANDLE, c.c_void_p, w.ULONG)
        self.get_preparsed = bind(hid, "HidD_GetPreparsedData", c.c_ubyte, w.HANDLE, c.POINTER(c.c_void_p))
        self.free_preparsed = bind(hid, "HidD_FreePreparsedData", c.c_ubyte, c.c_void_p)
        self.get_caps = bind(hid, "HidP_GetCaps", c.c_long, c.c_void_p, c.POINTER(w.USHORT))
        self.send = bind(hid, "HidD_SetFeature", c.c_ubyte, w.HANDLE, c.c_void_p, w.ULONG)
        self.receive = bind(hid, "HidD_GetFeature", c.c_ubyte, w.HANDLE, c.c_void_p, w.ULONG)
        self.interfaces_size = bind(config, "CM_Get_Device_Interface_List_SizeW", w.ULONG,
                                    c.POINTER(w.ULONG), c.c_void_p, w.LPCWSTR, w.ULONG)
        self.interfaces = bind(config, "CM_Get_Device_Interface_ListW", w.ULONG,
                               c.c_void_p, w.LPCWSTR, w.LPWSTR, w.ULONG, w.ULONG)
        self.handle = None

    @contextmanager
    def opened(self, path, access=0):
        handle = self.open(path, access, 3, None, 3, 0, None)
        if handle in (None, INVALID_HANDLE):
            raise c.WinError(c.get_last_error())
        try:
            yield handle
        finally:
            self.close(handle)

    def is_kd98(self, handle):
        product = c.create_unicode_buffer(128)
        attributes = HidAttributes(size=c.sizeof(HidAttributes))
        return (self.attributes(handle, c.byref(attributes))
                and (attributes.vid, attributes.pid) == (VID, PID)
                and self.product(handle, product, c.sizeof(product))
                and product.value == PRODUCT)

    def is_consumer(self, path):
        if "vid_05ac&pid_024f&mi_01&col01#" not in path.lower():
            return False
        try:
            with self.opened(path) as handle:
                return self.is_kd98(handle)
        except OSError:
            return False

    def is_keyboard(self, path):
        if not KEYBOARD_INTERFACE.match(path):
            return False
        try:
            with self.opened(path) as handle:
                return self.is_kd98(handle)
        except OSError:
            return False

    def is_rgb(self, handle):
        if not self.is_kd98(handle):
            return False
        preparsed = c.c_void_p()
        if not self.get_preparsed(handle, c.byref(preparsed)):
            raise c.WinError(c.get_last_error())
        try:
            caps = (w.USHORT * 32)()
            if self.get_caps(preparsed, caps) != 0x00110000:
                raise DeviceError("Не удалось прочитать HID-дескриптор KD98.")
            return (caps[1], caps[0], caps[4]) == (0xFF13, 1, REPORT_SIZE + 1)
        finally:
            self.free_preparsed(preparsed)

    def paths(self):
        guid = c.create_string_buffer(HID_GUID.bytes_le)
        for _ in range(3):
            size = w.ULONG()
            result = self.interfaces_size(c.byref(size), guid, None, 0)
            if result:
                raise DeviceError(f"Не удалось получить список HID (0x{result:X}).")
            if size.value <= 1:
                return []
            buffer = c.create_unicode_buffer(size.value)
            result = self.interfaces(guid, None, buffer, size, 0)
            if result == 0:
                return [path for path in buffer[:].split("\0") if RGB_INTERFACE.match(path)]
            if result != 0x1A:
                raise DeviceError(f"Не удалось прочитать список HID (0x{result:X}).")
        raise DeviceError("Список USB-устройств меняется. Повторите подключение.")

    @contextmanager
    def connect(self):
        candidates = []
        denied = False
        for path in self.paths():
            try:
                with self.opened(path) as handle:
                    if self.is_rgb(handle):
                        candidates.append(path)
            except OSError as error:
                denied |= getattr(error, "winerror", None) in (5, 32)
        if not candidates:
            if denied:
                raise DeviceError("HID занят. Закрой другие программы подсветки и повтори проверку.")
            raise DeviceError("KD98 не найдена. Подключи клавиатуру по USB и проверь кабель.")
        if len(candidates) != 1:
            raise DeviceError(f"Нужна одна подключённая Dark Project KD98. Найдено {len(candidates)}.")
        with self.opened(candidates[0], access=0xC0000000) as handle:
            if not self.is_rgb(handle):
                raise DeviceError("HID-устройство изменилось при подключении.")
            self.handle = handle
            try:
                yield self
            finally:
                self.handle = None

    def write(self, payload):
        if len(payload) != REPORT_SIZE:
            raise ValueError("KD98 ожидает 64 байта данных HID.")
        buffer = c.create_string_buffer(b"\0" + payload, REPORT_SIZE + 1)
        if not self.send(self.handle, buffer, len(buffer)):
            raise c.WinError(c.get_last_error())

    def read(self):
        buffer = c.create_string_buffer(REPORT_SIZE + 1)
        if not self.receive(self.handle, buffer, len(buffer)):
            raise c.WinError(c.get_last_error())
        if buffer.raw[0] != 0:
            raise DeviceError("Получен неожиданный ID отчёта KD98.")
        return buffer.raw[1:]
