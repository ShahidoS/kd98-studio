#!/usr/bin/env python3
"""USB updater for Akko 5087S V2, device 1495. Hardware transport is experimental."""

import argparse
from contextlib import contextmanager
import ctypes
from ctypes import wintypes
from pathlib import Path
import re
import sys
import time
import uuid
import zlib

from transfer import (
    BootloaderSimulation, FLASH_ADDRESS, Firmware, HID_GUID, HidAttributes, LOGICAL_SIZE,
    PAYLOAD_OFFSET, REPORT_SIZE, RecoveryError, WindowsBootloader,
    EDGE_DIGEST, decode_stock, self_test, sha256, upload,
)
from frames import EDGE_SIGNATURE, EDGE_SIGNATURE_OFFSET


APP_PID = 0x4010
BOOT_PID = 0x4001
VID = 0x3151


def load_firmware(name, stock_file, image_file):
    decoded = decode_stock(stock_file.read_bytes())
    if name == "stock":
        return Firmware(decoded[PAYLOAD_OFFSET:])
    image = image_file.read_bytes()
    if len(image) != LOGICAL_SIZE or sha256(image) != EDGE_DIGEST:
        raise RecoveryError("EDG1 image size or SHA-256 differs from the verified build.")
    if image[:PAYLOAD_OFFSET] != decoded[:PAYLOAD_OFFSET]:
        raise RecoveryError("The RGB patch unexpectedly modifies the bootloader prefix.")
    return Firmware(image[PAYLOAD_OFFSET:])


def app_report(command):
    packet = bytearray(REPORT_SIZE)
    packet[:len(command)] = command
    packet[7] = 0xFF - (sum(packet[:7]) & 0xFF)
    return bytes(packet)


def query(transport, opcode, field_size):
    transport.write(app_report(bytes((opcode,))))
    deadline = time.monotonic() + 1.5
    while time.monotonic() < deadline:
        reply = transport.read()
        if reply is not None and len(reply) > field_size and reply[0] == opcode:
            value = int.from_bytes(reply[1:1 + field_size], "little")
            if value:
                return reply
        time.sleep(0.03)
    raise RecoveryError(f"No application response to query 0x{opcode:02X}.")


def identify(transport):
    device_id = int.from_bytes(query(transport, 0x8F, 4)[1:5],"little")
    revision = query(transport, 0x80, 2)
    version = int.from_bytes(revision[1:3],"little")
    if (device_id, version) != (1495, 0x0502):
        raise RecoveryError(f"Found ID {device_id}, firmware 0x{version:04X}. Expected 1495/v502.")
    return revision[EDGE_SIGNATURE_OFFSET:EDGE_SIGNATURE_OFFSET+len(EDGE_SIGNATURE)] == EDGE_SIGNATURE


def matches_path(path, pid):
    prefix = rf"\\?\hid#vid_{VID:04x}&pid_{pid:04x}"
    return bool(re.match(re.escape(prefix) + r"(?:&|#)", path, re.I))


class WindowsUsb(WindowsBootloader):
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
                expected = (0xFFFF, 2) if pid == APP_PID else (0xFF01, 1)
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


def wait_for_boot(usb, app_path):
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        candidates = usb.paths(BOOT_PID)
        if len(candidates) > 1:
            raise RecoveryError("More than one matching boot interface appeared.")
        attached = usb.paths(APP_PID)
        if candidates and app_path.casefold() not in {path.casefold() for path in attached}:
            return candidates[0]
        time.sleep(0.15)
    raise RecoveryError("The application rebooted or stopped responding, but 3151:4001 was not matched.")


def write_image(usb, firmware, boot_path, expect_edge):
    print(f"Writing application via {boot_path}", flush=True)
    with usb.device(boot_path, BOOT_PID) as device:
        upload(device, firmware, lambda done, total: print(f"{done}/{total} blocks", flush=True))
    print("The bootloader accepted the upload (0x55). Waiting for the application.", flush=True)
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        try:
            app_path = application_path(usb)
            with usb.device(app_path,APP_PID) as device:
                edge = identify(device)
        except (OSError, RecoveryError):
            time.sleep(0.2)
        else:
            if edge != expect_edge:
                raise RecoveryError("USB restarted, but the EDG1 marker differs from the requested image.")
            print(f"Windows sees 3151:4010, ID 1495, v502. EDG1 {'present' if edge else 'absent'}.")
            return
    raise RecoveryError("Upload was accepted, but normal-mode USB startup was not confirmed.")


def flash_application(usb, firmware, expect_edge):
    if usb.paths(BOOT_PID):
        raise RecoveryError("A 3151:4001 interface is already present. Use probe to see the paths.")
    app_path = application_path(usb)
    with usb.device(app_path, APP_PID) as device:
        identify(device)
        print("Requesting the update bootloader. The application area may now be erased.", flush=True)
        try:
            device.write(app_report(bytes.fromhex("7f 55 aa 55 aa")))
        except OSError as error:
            print(f"The HID handle reported {error}. Checking for the bootloader without resending.", flush=True)
    boot_path = wait_for_boot(usb, app_path)
    write_image(usb, firmware, boot_path, expect_edge)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stock", type=Path, default=Path("1495_v502.vendor"),
                        help="Path to the original device-1495 v502 vendor package")
    parser.add_argument("--image", type=Path, default=Path("1495_v502_edge.bin"),
                        help="Path to the locally built and verified EDG1 image")
    commands = parser.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("inspect", help="Check the exact image and simulate transfer without USB.")
    inspect.add_argument("target", choices=("stock", "edge"))
    commands.add_parser("self-test", help="Check the stock recovery transfer and invalid replies without USB.")
    commands.add_parser("probe", help="Read model/version in application mode or list visible boot paths.")
    flash = commands.add_parser("flash", help="Switch the exact device to its bootloader and write an image.")
    flash.add_argument("target", choices=("stock", "edge"))
    flash.add_argument("--commit", action="store_true")
    recover = commands.add_parser("recover", help="Write stock v502 to a selected, already visible bootloader.")
    recover.add_argument("--boot-path", required=True)
    recover.add_argument("--commit", action="store_true")
    args = parser.parse_args()

    try:
        if args.command == "inspect":
            firmware = load_firmware(args.target,args.stock,args.image)
            simulated = BootloaderSimulation(firmware.payload)
            upload(simulated, firmware, interval=0, timeout=0)
            if not simulated.complete:
                raise RecoveryError("The offline transfer did not complete.")
            print(f"{args.target}: {len(firmware.payload)} bytes at 0x{FLASH_ADDRESS:08X}, "
                  f"{firmware.count} blocks, checksum 0x{firmware.checksum:06X}. No USB access.")
            return 0
        if args.command == "self-test":
            package = args.stock.read_bytes()
            self_test(Firmware(decode_stock(package)[PAYLOAD_OFFSET:]), package)
            return 0
        if args.command == "probe":
            usb = WindowsUsb()
            boot_paths = usb.paths(BOOT_PID)
            if boot_paths:
                print("Present boot interfaces:")
                print("\n".join(boot_paths))
            else:
                path = application_path(usb)
                with usb.device(path,APP_PID) as device:
                    edge = identify(device)
                print(f"ID 1495 / v502 / EDG1 {'present' if edge else 'absent'}: {path}")
            return 0
        if not args.commit:
            raise RecoveryError("Writing requires --commit. Use inspect or probe for a check.")
        target = args.target if args.command == "flash" else "stock"
        firmware = load_firmware(target,args.stock,args.image)
        usb = WindowsUsb()
        if args.command == "flash":
            flash_application(usb, firmware, target=="edge")
        else:
            if args.boot_path.casefold() not in {path.casefold() for path in usb.paths(BOOT_PID)}:
                raise RecoveryError("The selected boot interface is not present.")
            write_image(usb, firmware, args.boot_path, False)
    except (OSError, RecoveryError, zlib.error) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Interrupted. If boot entry already began, application state is unverified.", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
