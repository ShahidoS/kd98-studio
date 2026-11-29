"""Firmware image validation and transport for the v502 USB updater."""

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import hashlib
import struct
import sys
import time
import zlib


STOCK_DIGEST = "538d25563ddff85582ffe027f06fc2dbc9f33860a4cab5900c0d981bd0ac0aae"
EDGE_DIGEST = "1b8530ace377f663fd0cb037210994dc3ba75963435264363e8dd3c44e86260d"
LOGICAL_SIZE = 184_608
PAYLOAD_OFFSET = 0x10000
FLASH_ADDRESS = 0x01010200
REPORT_SIZE = 64
HID_GUID = "{4d1e55b2-f16f-11cf-88cb-001111000030}"
INIT, VERIFY = 0xC0, 0xC2


class RecoveryError(Exception):
    pass


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def decode_stock(package):
    if sha256(package) != STOCK_DIGEST:
        raise RecoveryError("SHA-256 mismatch. Supply the original device-1495 v502 package.")
    decoded = zlib.decompress(package, wbits=-15)
    if len(decoded) != LOGICAL_SIZE:
        raise RecoveryError("Unexpected decompressed size.")
    if struct.unpack_from("<I", decoded, PAYLOAD_OFFSET + 0x128)[0] != ((FLASH_ADDRESS + 0x200) | 1):
        raise RecoveryError("Application reset vector does not match the bootloader write address.")
    return decoded


def uint24(value):
    return value.to_bytes(3, "little")


def report(data):
    if len(data) > REPORT_SIZE:
        raise RecoveryError("Bootloader report exceeds 64 bytes")
    return data.ljust(REPORT_SIZE, b"\0")


@dataclass(frozen=True)
class Firmware:
    payload: bytes

    @property
    def count(self):
        return (len(self.payload) + REPORT_SIZE - 1) // REPORT_SIZE

    @property
    def checksum(self):
        return sum(self.payload) & 0xFFFFFF

    def blocks(self):
        for offset in range(0, len(self.payload), REPORT_SIZE):
            yield report(self.payload[offset:offset + REPORT_SIZE])

    def command(self, operation):
        header = bytes((0xBA, operation)) + struct.pack("<H", self.count)
        if operation == VERIFY:
            header += uint24(self.checksum)
        return report(header + uint24(len(self.payload)))


def await_ack(transport, operation, count, timeout):
    deadline = time.monotonic() + timeout
    while True:
        reply = transport.read()
        if reply is not None and reply[:2] == bytes((0xAB, operation)):
            if len(reply) < 5 or struct.unpack_from("<H", reply, 2)[0] != count:
                raise RecoveryError(f"Invalid acknowledgement for command 0x{operation:02X}")
            return reply
        if time.monotonic() >= deadline:
            raise RecoveryError(f"No matching acknowledgement for command 0x{operation:02X}")
        time.sleep(0.03)


def upload(transport, firmware, progress=None, interval=0.02, timeout=5):
    transport.write(firmware.command(INIT))
    await_ack(transport, INIT, firmware.count, timeout)
    for index, block in enumerate(firmware.blocks(), start=1):
        transport.write(block)
        if interval:
            time.sleep(interval)
        if progress is not None and (index % 128 == 0 or index == firmware.count):
            progress(index, firmware.count)
    transport.write(firmware.command(VERIFY))
    reply = await_ack(transport, VERIFY, firmware.count, timeout)
    if reply[4] != 0x55:
        raise RecoveryError(f"Bootloader rejected verification: status 0x{reply[4]:02X}")


class BootloaderSimulation:
    """Exercise the wire framing and verify-after-write sequence without USB."""

    def __init__(self, expected_payload):
        self.expected_payload = expected_payload
        self.blocks = []
        self.reply = None
        self.count = None
        self.complete = False

    def write(self, block):
        if len(block) != 64 or self.complete:
            raise RecoveryError("Simulator: unexpected report")
        if self.count is None:
            if block[:2] != b"\xBA\xC0" or any(block[7:]):
                raise RecoveryError("Simulator: invalid start header")
            self.count = int.from_bytes(block[2:4], "little")
            length = int.from_bytes(block[4:7], "little")
            if length != len(self.expected_payload) or self.count != (length + 63) // 64:
                raise RecoveryError("Simulator: start size or block count differs from the image")
            self.reply = b"\xAB\xC0" + block[2:4] + b"\0"
        elif len(self.blocks) < self.count:
            self.blocks.append(block)
        else:
            if block[:2] != b"\xBA\xC2" or any(block[10:]):
                raise RecoveryError("Simulator: invalid verification header")
            staged = b"".join(self.blocks)
            length = int.from_bytes(block[7:10], "little")
            count = int.from_bytes(block[2:4], "little")
            checksum = int.from_bytes(block[4:7], "little")
            valid = (
                length == len(self.expected_payload)
                and count == self.count
                and staged[:length] == self.expected_payload
                and not any(staged[length:])
                and checksum == (sum(staged) & 0xFFFFFF)
            )
            self.complete = valid
            self.reply = b"\xAB\xC2" + block[2:4] + bytes((0x55 if valid else 0xAA,))

    def read(self):
        reply, self.reply = self.reply, None
        return reply


class HidAttributes(ctypes.Structure):
    _fields_ = [("size", wintypes.ULONG), ("vid", wintypes.USHORT),
                ("pid", wintypes.USHORT), ("version", wintypes.USHORT)]


class WindowsBootloader:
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


def require(condition, message):
    if not condition:
        raise RecoveryError(f"Self-test failed: {message}")


def self_test(firmware, package):
    require(firmware.count == 1861 and firmware.checksum == 0x5748E5, "stock count or checksum")
    require(firmware.command(INIT)[:7].hex() == "bac0450720d101", "start header")
    require(firmware.command(VERIFY)[:10].hex() == "bac24507e5485720d101", "verify header")
    simulation = BootloaderSimulation(firmware.payload)
    upload(simulation, firmware, interval=0, timeout=0)
    require(simulation.complete, "round trip")
    require(simulation.blocks[-1] == b"\xff" * 32 + b"\0" * 32, "last-block padding")
    try:
        decode_stock(package[:-1])
    except RecoveryError:
        pass
    else:
        raise RecoveryError("Self-test failed: truncated package accepted")
    corrupted = Firmware(bytes((firmware.payload[0] ^ 1,)) + firmware.payload[1:])
    simulation = BootloaderSimulation(firmware.payload)
    try:
        upload(simulation, corrupted, interval=0, timeout=0)
    except RecoveryError as error:
        require(str(error) == "Bootloader rejected verification: status 0xAA", "rejection status")
    else:
        raise RecoveryError("Self-test failed: altered payload accepted")
    simulation = BootloaderSimulation(firmware.payload)
    try:
        await_ack(simulation, INIT, firmware.count, timeout=0)
    except RecoveryError as error:
        require(str(error) == "No matching acknowledgement for command 0xC0", "acknowledgement timeout")
    else:
        raise RecoveryError("Self-test failed: missing acknowledgement accepted")
    print("PASS: stock transfer, padding, integrity, verify rejection and timeout. No USB access.")
