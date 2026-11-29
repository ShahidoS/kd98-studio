"""Encode offline fixtures for the v502 RAM-only RGB background layer."""

import struct


ROWS, COLS = 6, 21
BYTES_PER_PAGE = 54
FRAME_SIZE = ROWS * COLS * 3
BEGIN, COMMIT, DISABLE = 0x80, 0x81, 0x82
EDGE, EDGE_DISABLE = 0x83, 0x84
EDGE_COLUMNS = (0, 1, 2, 3, 4, 5, 11, 12, 13, 14, 15, 16)
EDGE_FRAME_SIZE = 3 * len(EDGE_COLUMNS)
EDGE_SIGNATURE = b"EDG1"
EDGE_SIGNATURE_OFFSET = 12


def report(operation, sequence, data=b""):
    if len(data) > BYTES_PER_PAGE:
        raise ValueError("A report carries up to 54 color bytes")
    header = b"\x0fRGB\x01" + bytes((operation, sequence))
    checksum = (0xFF - (sum(header) & 0xFF)).to_bytes(1, "little")
    return header + checksum + struct.pack("<H", sum(data)) + data.ljust(BYTES_PER_PAGE, b"\x00")


def frame_reports(frame, sequence):
    """Yield begin, seven pages and commit for a column-major 6×21 RGB frame."""
    if len(frame) != FRAME_SIZE:
        raise ValueError(f"A complete frame has {FRAME_SIZE} RGB bytes")
    yield report(BEGIN, sequence)
    for page, offset in enumerate(range(0, FRAME_SIZE, BYTES_PER_PAGE)):
        yield report(page, sequence, frame[offset:offset + BYTES_PER_PAGE])
    yield report(COMMIT, sequence)


def edge_report(colors, sequence=0):
    if len(colors) != EDGE_FRAME_SIZE:
        raise ValueError("An edge frame has 12 RGB positions.")
    return report(EDGE, sequence, colors)
