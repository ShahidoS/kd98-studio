"""Windows HID transport carried forward from the tested v502 USB tools."""

from contextlib import contextmanager
import ctypes
from ctypes import wintypes
import re
import sys
import time
import uuid

REPORT_SIZE = 64
HID_GUID = "{4d1e55b2-f16f-11cf-88cb-001111000030}"
APP_PID = 0x4010
VID = 0x3151


class RecoveryError(Exception):
    pass


class HidAttributes(ctypes.Structure):
    _fields_ = [("size", wintypes.ULONG), ("vid", wintypes.USHORT),
                ("pid", wintypes.USHORT), ("version", wintypes.USHORT)]


class FeatureTransport:
    def __init__(self):
        if sys.platform != "win32":
            raise RecoveryError("The USB transport requires Windows")
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        hid = ctypes.WinDLL("hid", use_last_error=True)
        self.open = kernel.CreateFileW
        self.open.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                              wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        self.open.restype = wintypes.HANDLE
        self.close = kernel.CloseHandle
        self.close.argtypes = [wintypes.HANDLE]
        self.close.restype = wintypes.BOOL
        self.attributes = hid.HidD_GetAttributes
        self.attributes.argtypes = [wintypes.HANDLE, ctypes.POINTER(HidAttributes)]
        self.attributes.restype = ctypes.c_ubyte
        self.get_preparsed = hid.HidD_GetPreparsedData
        self.get_preparsed.argtypes = [wintypes.HANDLE, ctypes.POINTER(ctypes.c_void_p)]
        self.get_preparsed.restype = ctypes.c_ubyte
        self.free_preparsed = hid.HidD_FreePreparsedData
        self.free_preparsed.argtypes = [ctypes.c_void_p]
        self.free_preparsed.restype = ctypes.c_ubyte
        self.get_caps = hid.HidP_GetCaps
        self.get_caps.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.USHORT)]
        self.get_caps.restype = ctypes.c_long
        self.send = hid.HidD_SetFeature
        self.receive = hid.HidD_GetFeature
        for operation in (self.send, self.receive):
            operation.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.ULONG]
            operation.restype = ctypes.c_ubyte
        self.handle = None

    def write(self, payload):
        framed = b"\0" + payload
        buffer = ctypes.create_string_buffer(framed, len(framed))
        if not self.send(self.handle, buffer, len(buffer)):
            raise ctypes.WinError(ctypes.get_last_error())

    def read(self):
        buffer = ctypes.create_string_buffer(REPORT_SIZE + 1)
        if self.receive(self.handle, buffer, len(buffer)) and buffer.raw[0] == 0:
            return buffer.raw[1:]
        return None


def app_report(command):
    packet = bytearray(REPORT_SIZE)
    packet[:len(command)] = command
    packet[7] = 0xFF - (sum(packet[:7]) & 0xFF)
    return bytes(packet)


def read_feature(transport, opcode, attempts=4):
    """Get the requested report even if the interface initially repeats an old reply."""
    for _ in range(attempts):
        transport.write(app_report(bytes((opcode,))))
        deadline = time.monotonic() + .46
        while time.monotonic() < deadline:
            time.sleep(.05)
            reply = transport.read()
            if reply and reply[0] == opcode:
                return reply
    raise RecoveryError(f"Akko не ответила на запрос 0x{opcode:02X}.")


def query(transport, opcode, field_size):
    transport.write(app_report(bytes((opcode,))))
    deadline = time.monotonic() + 1.5
    while time.monotonic() < deadline:
        reply = transport.read()
        if reply is not None and len(reply) > field_size and reply[0] == opcode:
            value = int.from_bytes(reply[1:1 + field_size], "little")
            if value:
                return value
        time.sleep(0.03)
    raise RecoveryError(f"No application response to query 0x{opcode:02X}.")


def identify(transport):
    device_id = query(transport, 0x8F, 4)
    version = query(transport, 0x80, 2)
    if (device_id, version) != (1495, 0x0502):
        raise RecoveryError(f"Found ID {device_id}, firmware 0x{version:04X}. Expected 1495/v502.")


def matches_path(path, pid):
    prefix = rf"\\?\hid#vid_{VID:04x}&pid_{pid:04x}"
    return bool(re.match(re.escape(prefix) + r"(?:&|#)", path, re.I))


class WindowsUsb(FeatureTransport):
    def __init__(self):
        super().__init__()
        config = ctypes.WinDLL("cfgmgr32")
        self.device_interfaces_size = config.CM_Get_Device_Interface_List_SizeW
        self.device_interfaces_size.argtypes = [ctypes.POINTER(wintypes.ULONG), ctypes.c_void_p,
                                                wintypes.LPCWSTR, wintypes.ULONG]
        self.device_interfaces_size.restype = wintypes.ULONG
        self.device_interfaces = config.CM_Get_Device_Interface_ListW
        self.device_interfaces.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR,
                                           wintypes.LPWSTR, wintypes.ULONG, wintypes.ULONG]
        self.device_interfaces.restype = wintypes.ULONG

    def paths(self, pid):
        guid = ctypes.create_string_buffer(uuid.UUID(HID_GUID).bytes_le)
        for _ in range(3):
            size = wintypes.ULONG()
            result = self.device_interfaces_size(ctypes.byref(size), guid, None, 0)
            if result:
                raise RecoveryError(f"Windows HID interface count failed (0x{result:X}).")
            if size.value <= 1:
                return []
            buffer = ctypes.create_unicode_buffer(size.value)
            result = self.device_interfaces(guid, None, buffer, size, 0)
            if result == 0:
                return [path for path in buffer[:].split("\0") if matches_path(path, pid)]
            if result != 0x1A:  # CR_BUFFER_SMALL: interfaces changed between the two calls.
                raise RecoveryError(f"Windows HID interface list failed (0x{result:X}).")
        raise RecoveryError("Windows HID interface list kept changing. Reconnect the cable and retry.")

    @contextmanager
    def device(self, path, pid):
        if not matches_path(path, pid):
            raise RecoveryError("Unexpected USB identity.")
        handle = self.open(path, 0xC0000000, 3, None, 3, 0, None)
        if handle in (None, ctypes.c_void_p(-1).value):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            attributes = HidAttributes(size=ctypes.sizeof(HidAttributes))
            if not self.attributes(handle, ctypes.byref(attributes)):
                raise ctypes.WinError(ctypes.get_last_error())
            if (attributes.vid, attributes.pid) != (VID, pid):
                raise RecoveryError("Unexpected USB identity.")
            preparsed = ctypes.c_void_p()
            if not self.get_preparsed(handle, ctypes.byref(preparsed)):
                raise ctypes.WinError(ctypes.get_last_error())
            try:
                caps = (wintypes.USHORT * 32)()
                if self.get_caps(preparsed, caps) != 0x00110000:
                    raise RecoveryError("Could not parse HID collection.")
                expected = (0xFFFF, 2)
                if (caps[1], caps[0]) != expected or caps[4] != REPORT_SIZE + 1:
                    raise RecoveryError("HID collection or feature report size differs from v502.")
            finally:
                self.free_preparsed(preparsed)
            self.handle = handle
            yield self
        finally:
            self.handle = None
            self.close(handle)


def application_path(usb):
    candidates = []
    for path in usb.paths(APP_PID):
        try:
            with usb.device(path, APP_PID) as device:
                identify(device)
        except (RecoveryError, OSError):
            continue
        candidates.append(path)
    if len(candidates) != 1:
        raise RecoveryError(f"Expected one wired 5087S V2 ID 1495/v502, found {len(candidates)}.")
    return candidates[0]
