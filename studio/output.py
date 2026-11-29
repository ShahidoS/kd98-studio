"""Paced USB playback and restoration of the active factory effect."""

import threading
import time

from device import APP_PID, RecoveryError, WindowsUsb, application_path, identify, read_feature
from edge import HEARTBEAT, edge_supported
from engine import device_frame
from geometry import KEYS
from frames import DISABLE, EDGE_DISABLE, edge_report, frame_reports, report
from collections import deque


FPS = 15
REPORT_INTERVAL = 0.005
MODE_SETTLE = 1.5
OUTPUT_MODE = bytes((8, 2, 4, 8, 0, 0, 0))


def read_lighting(bus):
    return read_feature(bus,0x87)[1:8]


def set_lighting(bus, state):
    packet = bytearray(64)
    packet[:8] = b"\x07" + state
    packet[8] = 0xFF - (sum(packet[:8]) & 0xFF)
    bus.write(bytes(packet))
    time.sleep(MODE_SETTLE)
    identify(bus)
    if read_lighting(bus) != state:
        raise RecoveryError("Akko вернула другой режим подсветки.")


class UsbOutput:
    def __init__(self, frame, status, transport=WindowsUsb, edge_frame=None):
        self.frame = frame
        self.status = status
        self.transport = transport
        self.edge_frame = edge_frame
        self.edge_capable = None
        self.event = threading.Event()
        self.requested = False
        self.finished = False
        self.sent = deque(maxlen=100)
        self.thread = threading.Thread(target=self.run, name="Akko USB output", daemon=True)
        self.thread.start()

    def enable(self, value):
        self.requested = value
        self.event.set()

    def close(self):
        self.finished = True
        self.enable(False)
        self.thread.join(6)

    def run(self):
        original = None
        while not self.finished or original is not None:
            if not self.requested and original is None:
                self.status("idle", "")
                self.event.wait()
                self.event.clear()
                continue
            self.status("connecting" if self.requested else "restoring", "")
            try:
                usb = self.transport()
                path = application_path(usb)
                if self.requested and self.edge_frame:
                    try:
                        with usb.device(path, APP_PID) as bus:
                            self.edge_capable = edge_supported(bus)
                    except RecoveryError:
                        self.edge_capable = None
                with usb.device(path, APP_PID) as bus:
                    current = read_lighting(bus)
                    if self.requested:
                        if original is None:
                            original = current
                        if current != OUTPUT_MODE:
                            set_lighting(bus, OUTPUT_MODE)
                        self.status("live", "")
                        self.stream(bus)
                    bus.write(report(DISABLE, 0))
                    time.sleep(0.12)
                    if original is not None and read_lighting(bus) != original:
                        set_lighting(bus, original)
                original = None
                self.status("idle", "")
            except (OSError, RecoveryError) as error:
                self.status("retry" if self.requested else "error", str(error))
                if self.finished:
                    return
                self.event.wait(1.6)
                self.event.clear()

    def stream(self, bus):
        sequence, previous = 0, None
        edge_time, edge_previous = 0., None
        while self.requested and not self.finished:
            started = time.perf_counter()
            colors = self.frame()
            keys = colors[:len(KEYS)*3] if colors is not None else None
            if keys is not None and keys != previous:
                for packet in frame_reports(device_frame(keys), sequence):
                    bus.write(packet)
                    time.sleep(REPORT_INTERVAL)
                sequence = (sequence + 1) & 0xFF
                previous = keys
                self.sent.append((time.monotonic(), sequence, len(keys)))
            if self.edge_capable and colors is not None:
                edge = self.edge_frame(colors)
                if edge is None and edge_previous is not None:
                    bus.write(report(EDGE_DISABLE,sequence))
                    edge_previous = None
                elif edge is not None and (edge != edge_previous or started-edge_time >= HEARTBEAT):
                    bus.write(edge_report(edge,sequence))
                    edge_previous,edge_time = edge,started
            delay = 1 / FPS - (time.perf_counter() - started)
            if delay > 0:
                self.event.wait(delay)
                self.event.clear()
