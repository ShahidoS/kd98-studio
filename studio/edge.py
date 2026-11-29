"""Driver for the optional RAM-only edge controller and its physical map."""

import threading
import time

from device import APP_PID, RecoveryError, WindowsUsb, application_path, read_feature
from frames import EDGE_COLUMNS, EDGE_DISABLE, EDGE_FRAME_SIZE, EDGE_SIGNATURE, EDGE_SIGNATURE_OFFSET, edge_report, report
from geometry import KEYS, LIGHTS, SIDES


HEARTBEAT = .30
PROBE_SECONDS = 10.


def revision_report(bus):
    reply=read_feature(bus,0x80)
    if reply[:3]!=b"\x80\x02\x05":
        raise RecoveryError("Akko вернула другую ревизию USB.")
    return reply


def edge_supported(bus):
    revision = revision_report(bus)
    return revision[EDGE_SIGNATURE_OFFSET:EDGE_SIGNATURE_OFFSET+len(EDGE_SIGNATURE)] == EDGE_SIGNATURE


def normalize_map(raw):
    if not isinstance(raw, dict) or any(key not in {str(col) for col in EDGE_COLUMNS} for key in raw):
        raise ValueError("Карта должна содержать PWM-позиции боковин.")
    used=set()
    result={}
    for column,pixels in raw.items():
        if not isinstance(pixels,list):
            raise ValueError("PWM-позиция должна содержать список индексов.")
        for index in pixels:
            if type(index) is not int or not len(KEYS)<=index<len(LIGHTS) or index in used:
                raise ValueError("Диод должен принадлежать ровно одной позиции PWM.")
            used.add(index)
        result[column]=sorted(pixels)
    return result


def map_ready(mapping):
    return len(mapping)==len(EDGE_COLUMNS) and any(mapping.values())


def default_map():
    groups={}
    for led in SIDES:
        if led["hw_channel"]=="edge":
            groups.setdefault(str(led["hw_index"]),[]).append(led["index"])
    return normalize_map(groups)


def map_colors(mapping,colors):
    """Keep one exact RGB triplet when multiple packages share a PWM position."""
    if len(colors) != len(LIGHTS)*3:
        return None
    result=bytearray()
    for col in EDGE_COLUMNS:
        samples=(colors[i*3:i*3+3] for i in mapping[str(col)])
        result.extend(max(samples,key=sum,default=b"\0\0\0"))
    return bytes(result)


def probe_frame(position,color=(0,220,0)):
    if type(position) is not int or position not in EDGE_COLUMNS:
        raise ValueError("Неизвестная боковая PWM-позиция.")
    frame=bytearray(EDGE_FRAME_SIZE)
    at=3*EDGE_COLUMNS.index(position)
    frame[at:at+3]=bytes(color)
    return bytes(frame)


class EdgeProbe:
    def __init__(self, transport=WindowsUsb):
        self.transport=transport
        self.status="idle"
        self.detail=""
        self.supported=None
        self.position=None
        self.deadline=0.
        self.stop_event=threading.Event()
        self.worker=None

    def start(self, position):
        frame=probe_frame(position)
        self.stop()
        self.stop_event.clear()
        self.status="connecting"
        self.detail=""
        self.position=position
        self.deadline=0.
        self.worker=threading.Thread(target=self.run,args=(frame,),daemon=True,name="Akko edge probe")
        self.worker.start()

    def stop(self):
        self.stop_event.set()
        if self.worker:
            self.worker.join(2.5)
            if self.worker.is_alive():
                raise RecoveryError("Предыдущая проверка ещё завершает соединение.")

    def run(self, frame):
        try:
            usb=self.transport()
            with usb.device(application_path(usb),APP_PID) as bus:
                self.supported=edge_supported(bus)
                if not self.supported:
                    raise RecoveryError("USB-версия не поддерживает отдельные позиции боковин.")
                if self.stop_event.is_set():
                    self.status="idle"
                    return
                self.deadline=time.monotonic()+PROBE_SECONDS
                self.status="live"
                sequence=0
                try:
                    while not self.stop_event.is_set() and time.monotonic()<self.deadline:
                        bus.write(edge_report(frame,sequence))
                        sequence=(sequence+1)&255
                        self.stop_event.wait(HEARTBEAT)
                finally:
                    bus.write(report(EDGE_DISABLE,sequence))
            self.status="idle"
        except (OSError,RecoveryError) as error:
            self.status="error"
            self.detail=str(error)
        finally:
            self.deadline=0.

    def snapshot(self):
        return {"supported":self.supported,"status":self.status,"detail":self.detail,"position":self.position,
                "remaining":max(0,round(self.deadline-time.monotonic(),1))}
