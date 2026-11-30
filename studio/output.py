"""Send KD98 RGB frames at a bounded rate using the stock streaming commands."""

from collections import deque
import threading
import time

from device import DeviceError, WindowsUsb
from frames import write_frame
from geometry import DEVICE_LAYOUT, device_frame

FPS = DEVICE_LAYOUT["device"]["usb_fps"]
STOP_DETAIL = "На KD98 остаётся последний кадр. Чтобы вернуть штатный эффект, переподключите кабель."


class UsbOutput:
    def __init__(self, frame, status, transport=WindowsUsb):
        self.frame = frame
        self.status = status
        self.transport = transport
        self.event = threading.Event()
        self.requested = False
        self.finished = False
        self.sent = deque(maxlen=100)
        self.thread = threading.Thread(target=self.run, name="KD98 USB output", daemon=True)
        self.thread.start()

    def enable(self, value):
        self.requested = value
        self.event.set()

    def close(self):
        self.finished = True
        self.enable(False)
        self.thread.join(6)

    def run(self):
        while not self.finished:
            self.event.clear()
            if not self.requested:
                self.event.wait()
                continue
            self.status("connecting", "")
            try:
                with self.transport().connect() as bus:
                    wrote = self.stream(bus)
                if not self.finished:
                    self.status("idle", STOP_DETAIL if wrote else "")
            except (OSError, DeviceError) as error:
                self.requested = False
                self.status("error", str(error))

    def stream(self, bus):
        sequence, previous = 0, None
        while self.requested and not self.finished:
            started = time.monotonic()
            colors = self.frame()
            if colors is not None and colors != previous:
                packet = device_frame(colors)
                write_frame(bus, packet)
                previous = colors
                sequence += 1
                self.sent.append((time.monotonic(), sequence, len(packet)))
                if sequence == 1:
                    self.status("live", "")
            self.event.wait(max(0, 1 / FPS - (time.monotonic() - started)))
            self.event.clear()
        return sequence > 0
