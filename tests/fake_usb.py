"""Start Studio for browser tests with a simulated KD98.

The fake lives only in this file. Studio itself has no switch that turns its
checks off. Raw Input is replaced as well, so a test run registers no hotkeys
and reads no keyboard.
"""
from contextlib import contextmanager
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "studio"))
import device
import keymap
import output
import rawinput
import studio

LOG = Path(os.environ["KD98_FAKE_USB_LOG"])


class FakeUsb:
    def is_keyboard(self, path):
        return False

    is_consumer = is_keyboard

    @contextmanager
    def connect(self):
        if LOG.with_suffix(".busy").exists():
            raise device.DeviceError("HID занят. Закрой другие программы подсветки и повтори проверку.")
        self.last = None
        yield self

    def write(self, payload):
        self.last = bytes(payload)
        with LOG.open("a", encoding="ascii") as log:
            log.write(self.last.hex() + "\n")

    def read(self):
        reply = bytearray(self.last)
        reply[3] = 0xFF if LOG.with_suffix(".nak").exists() and reply[1] == 0x02 else 1
        return bytes(reply)


class FakeInput:
    def __init__(self, *args, **kwargs):
        pass

    def start(self):
        pass

    stop = start


for module in (device, keymap, output, rawinput):
    module.WindowsUsb = FakeUsb
studio.KeyboardInput = FakeInput
output.UsbOutput.__init__.__defaults__ = (FakeUsb,)  # the default was bound to the real class

if __name__ == "__main__":
    studio.main()
