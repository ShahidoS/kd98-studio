"""Check KD98 frame encoding, transfer order and keypad input without USB."""

from contextlib import contextmanager
from pathlib import Path
from queue import Queue
import sys
from threading import Event
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "studio"))

from device import DeviceError, KEYBOARD_INTERFACE, RGB_INTERFACE
from frames import FINISH, FRAME_SIZE, PAGES, READ_LEDS, START, command, read_leds, write_frame
from geometry import KEYS, LIGHT_INDICES, NAMES, device_frame
from keys import CODE_TO_KEY, decode_scan
from output import FPS, UsbOutput


assert len(LIGHT_INDICES) == len(set(LIGHT_INDICES)) == 98
assert min(LIGHT_INDICES) == 1 and max(LIGHT_INDICES) == 123
esc, num_enter = (CODE_TO_KEY[key] for key in ("Escape", "NumpadEnter"))
colors = bytearray(len(KEYS) * 3)
colors[esc * 3:esc * 3 + 3] = bytes((150, 0, 0))
colors[num_enter * 3:num_enter * 3 + 3] = bytes((0, 0, 150))
frame = device_frame(colors)
assert frame[esc * 4:esc * 4 + 4] == bytes((1, 150, 0, 0))
assert frame[num_enter * 4:num_enter * 4 + 4] == bytes((106, 0, 0, 150))
assert frame[:len(KEYS)*4:4] == LIGHT_INDICES and frame[len(KEYS)*4:] == bytes(FRAME_SIZE - len(KEYS)*4)
assert decode_scan(0x1C, 2, 0x0D) == num_enter
assert decode_scan(0x1C, 0, 0x0D) == CODE_TO_KEY["Enter"]
assert decode_scan(0x4F, 0, 0x23) == CODE_TO_KEY["Numpad1"]
assert decode_scan(0x45, 2, 0x90) == CODE_TO_KEY["NumLock"]
assert NAMES["1"] == CODE_TO_KEY["Digit1"]
assert NAMES["Numpad1"] == CODE_TO_KEY["Numpad1"]
assert RGB_INTERFACE.match(r"\\?\HID#VID_05AC&PID_024F&MI_02#example")
assert not RGB_INTERFACE.match(r"\\?\HID#VID_05AC&PID_024F&MI_01&Col05#example")
assert KEYBOARD_INTERFACE.match(r"\\?\HID#VID_05AC&PID_024F&MI_01&Col03#example")


def ack(opcode, pages=0):
    reply = bytearray(command(opcode, pages))
    reply[3] = 1
    return bytes(reply)


class TestBus:
    def __init__(self, replies):
        self.replies = iter(replies)
        self.writes = []

    def write(self, data):
        self.writes.append(data)

    def read(self):
        return next(self.replies)


assert command(START, PAGES) == b"\x04\x20" + bytes(6) + b"\x08" + bytes(55)
with patch("frames.time.sleep"):
    bus = TestBus([ack(FINISH), ack(START, PAGES), ack(FINISH)])
    write_frame(bus, frame)
    assert len(bus.writes) == 10 and all(len(packet) == 64 for packet in bus.writes)
    assert bus.writes[0] == command(START, PAGES) and bus.writes[-1] == command(FINISH)
    assert b"".join(bus.writes[1:-1]) == frame

    pages = [b"".join(bytes((i, 10, 20, 30)) for i in range(offset, offset + 16))
             for offset in range(0, 144, 16)]
    bus = TestBus([ack(READ_LEDS, 9), *pages, ack(FINISH)])
    palette = read_leds(bus)
    assert len(palette) == 144 and palette[106] == (10, 20, 30)
    assert bus.writes == [command(READ_LEDS, 9), command(FINISH)]

    bus = TestBus([ack(START, 7)])
    with patch("frames.time.monotonic", side_effect=[0, 1]):
        try:
            write_frame(bus, frame)
        except DeviceError:
            assert bus.writes == [command(START, PAGES)]
        else:
            raise AssertionError("Sent data without the expected start acknowledgement.")

class TestTransport:
    @contextmanager
    def connect(self):
        yield self


assert FPS == 90
states = Queue()
refreshed = Event()
attempts = []


def write_with_transient_error(bus, payload, *, conservative):
    attempts.append((payload, conservative))
    if len(attempts) == 1:
        raise DeviceError("simulated transfer failure")
    if len(attempts) == 3:
        refreshed.set()


with patch("output.write_frame", write_with_transient_error), patch("output.RETRY_INTERVAL", .01):
    # Simulate a temporary lack of new render results after the first successful frame.
    output = UsbOutput(lambda: bytes(colors) if len(attempts) < 2 else None,
                       lambda state, detail: states.put(state), TestTransport)
    try:
        output.enable(True)
        assert [states.get(timeout=2) for _ in range(3)] == ["connecting", "retry", "live"]
        assert output.requested
        assert refreshed.wait(2)
        assert attempts[:3] == [(frame, False), (frame, True), (frame, True)]
        output.enable(False)
        assert states.get(timeout=2) == "idle"
    finally:
        output.close()

print("PASS: KD98 layout, USB protocol, static refresh and recovery after a transfer failure.")
