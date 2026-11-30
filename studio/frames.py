"""Build and exchange Dark Project KD98 live RGB reports."""

import time

from device import DeviceError, REPORT_SIZE

ROWS = 6
PAGES = 8
QUAD_SIZE = 4
FRAME_SIZE = REPORT_SIZE * PAGES
RGB_MAX_INDEX = FRAME_SIZE // QUAD_SIZE - 1
START, FINISH, READ_LEDS = 0x20, 0x02, 0xF5
PAGE_INTERVAL = .00015
ACK_INTERVAL = .0005
RECOVERY_PAGE_INTERVAL = .002
RECOVERY_ACK_INTERVAL = .005


def command(opcode, pages=0):
    return bytes((4, opcode, 0, 0, 0, 0, 0, 0, pages)).ljust(REPORT_SIZE, b"\0")


def acknowledge(bus, opcode, pages=0, delay=ACK_INTERVAL):
    request = command(opcode, pages)
    bus.write(request)
    deadline = time.monotonic() + .08
    while True:
        time.sleep(delay)
        reply = bus.read()
        if reply[:3] == request[:3] and reply[3] == 1 and reply[8] == pages:
            return
        if time.monotonic() >= deadline:
            raise DeviceError(f"KD98 не подтвердила команду 04 {opcode:02X}.")


def write_frame(bus, frame, *, conservative=False):
    if len(frame) != FRAME_SIZE:
        raise ValueError(f"KD98 ожидает кадр из {FRAME_SIZE} байт.")
    page_interval = RECOVERY_PAGE_INTERVAL if conservative else PAGE_INTERVAL
    ack_interval = RECOVERY_ACK_INTERVAL if conservative else ACK_INTERVAL
    acknowledge(bus, START, PAGES, delay=ack_interval)
    for offset in range(0, FRAME_SIZE, REPORT_SIZE):
        bus.write(frame[offset:offset + REPORT_SIZE])
        time.sleep(page_interval)
    acknowledge(bus, FINISH, delay=ack_interval)


def read_leds(bus):
    """Read the current Sonix palette for diagnostics."""
    pages = 9
    acknowledge(bus, READ_LEDS, pages, delay=.012)
    try:
        colors = {}
        for page in range(pages):
            time.sleep(.004)
            reply = bus.read()
            for offset in range(0, REPORT_SIZE, QUAD_SIZE):
                index, *rgb = reply[offset:offset + QUAD_SIZE]
                if index != page * (REPORT_SIZE // QUAD_SIZE) + offset // QUAD_SIZE:
                    raise DeviceError("Нарушен порядок страниц палитры KD98.")
                colors[index] = tuple(rgb)
        return colors
    finally:
        acknowledge(bus, FINISH, delay=.012)
