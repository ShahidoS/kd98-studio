"""Send KD98 RGB frames at a bounded rate using the stock streaming commands."""

from collections import deque
import threading
import time

from device import DeviceError, WindowsUsb
from frames import write_frame
from geometry import DEVICE_LAYOUT, device_frame

FPS = DEVICE_LAYOUT["device"]["usb_fps"]
MIN_FPS = DEVICE_LAYOUT["device"]["usb_min_fps"]
REFRESH_INTERVAL = .25
RETRY_INTERVAL = 2.5


class UsbOutput:
    def __init__(self, frame, status, transport=WindowsUsb, *, fps=FPS):
        self.frame = frame
        self.status = status
        self.transport = transport
        self.fps = fps
        self.bus_guard = threading.Lock()
        self.event = threading.Event()
        self.frame_event = threading.Event()
        self.requested = False
        self.finished = False
        self.sent = deque(maxlen=100)
        self.thread = threading.Thread(target=self.run, name="KD98 USB output", daemon=True)
        self.thread.start()

    def enable(self, value):
        self.requested = value
        self.event.set()
        self.frame_event.set()

    def notify_frame(self):
        self.frame_event.set()

    def set_fps(self, fps):
        self.fps = fps
        self.frame_event.set()

    def close(self):
        self.finished = True
        self.enable(False)
        self.thread.join(6)

    def run(self):
        while True:
            self.event.clear()
            if self.finished:
                return
            if not self.requested:
                self.event.wait()
                continue
            self.status("connecting", "")
            conservative = False
            while self.requested and not self.finished:
                connected = False
                try:
                    with self.bus_guard:
                        if not self.requested or self.finished:
                            break
                        with self.transport().connect() as bus:
                            connected = True
                            self.stream(bus, conservative=conservative)
                except (OSError, DeviceError) as error:
                    conservative |= connected
                    self.event.clear()
                    if self.requested and not self.finished:
                        self.status("retry", str(error))
                        # Allow an interrupted transfer to time out on the keyboard.
                        self.event.wait(RETRY_INTERVAL)
            if not self.finished:
                self.status("idle", "")

    def stream(self, bus, *, conservative=False):
        previous = None
        last_sent = None
        sequence = self.sent[-1][1] if self.sent else 0
        frame_at = float("-inf")
        while True:
            self.frame_event.clear()
            if self.finished or not self.requested:
                return
            started = time.monotonic()
            interval = 1 / self.fps
            next_frame_at = frame_at + interval
            if started < next_frame_at:
                self.frame_event.wait(next_frame_at - started)
                continue
            colors = self.frame()
            if colors is None:
                colors = previous
            if colors is None:
                self.frame_event.wait()
                continue
            if last_sent is not None and colors == previous and started < last_sent + REFRESH_INTERVAL:
                self.frame_event.wait(last_sent + REFRESH_INTERVAL - started)
                continue
            packet = device_frame(colors)
            write_frame(bus, packet, conservative=conservative)
            previous = colors
            sequence += 1
            first = last_sent is None
            last_sent = time.monotonic()
            self.sent.append((last_sent, sequence, len(packet)))
            if first:
                detail = "После сбоя USB используются увеличенные паузы." if conservative else ""
                self.status("live", detail)
            frame_at = next_frame_at if started < next_frame_at + interval else started
