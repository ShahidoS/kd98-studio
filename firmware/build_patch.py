#!/usr/bin/env python3
"""Build an EDG1 image from the original Akko device-1495 v502 package."""

import argparse
from pathlib import Path
import struct
import zlib

from transfer import EDGE_DIGEST, PAYLOAD_OFFSET, RecoveryError, decode_stock, sha256

HERE = Path(__file__).resolve().parent
DEFAULT_STOCK = Path("1495_v502.vendor")
DEFAULT_OUTPUT = Path("1495_v502_edge.bin")
IMAGE_BASE = 0x01000200
APP_OFFSET = PAYLOAD_OFFSET
PATCH_OFFSET = 0x20000
PATCH_ADDRESS = IMAGE_BASE + PATCH_OFFSET
PATCH_SPACE = 0x400
VERIFY_ADDRESS = 0x01019B56
PWM_ADDRESS = 0x0101345A
VERIFY_CALL = 0x199A0
PWM_CALLS = (0x13342, 0x13390)
REVISION_GETTER = 0x01019604
REVISION_CALL = 0x19ACC
SCATTER_OFFSET = 0x1F928
STOCK_SCATTER = (0x0101FD38, 0x20358, 0x1B38, 0x0101D622)
PATCH_STATE = STOCK_SCATTER[1] + STOCK_SCATTER[2]
KEY_STATE_SIZE = 16 + 2 * 380
EDGE_STATE = PATCH_STATE + KEY_STATE_SIZE
EDGE_STATE_SIZE = 12 + 2 * 36
PATCH_STATE_SIZE = KEY_STATE_SIZE + EDGE_STATE_SIZE
KEY_MAP_OFFSET = 0x1DB97
STOCK_EDGE_MAP_OFFSET = 0x1E705
ROWS, COLS = 6, 21


def stock_image(path):
    return decode_stock(path.read_bytes())


def row_masks(image):
    """Invert the scan-to-LED table used by the stock key reaction handler."""
    pairs = image[KEY_MAP_OFFSET:KEY_MAP_OFFSET + ROWS * 23 * 2]
    masks = [0] * COLS
    for row, column in zip(pairs[::2], pairs[1::2]):
        if (row, column) == (255, 255):
            continue
        if row >= ROWS or column >= COLS:
            raise ValueError("Malformed stock LED mapping")
        masks[column] |= 1 << row
    if sum(mask.bit_count() for mask in masks) != 88 or any(masks[17:]):
        raise ValueError("Unexpected stock LED matrix geometry")
    return masks


def edge_indices(image):
    stock = image[STOCK_EDGE_MAP_OFFSET:STOCK_EDGE_MAP_OFFSET + 12]
    if list(zip(stock[::2], stock[1::2])) != [(6, col) for col in range(6)]:
        raise ValueError("Unexpected stock edge LED table")
    columns = tuple(range(6)) + tuple(range(11,17))
    return tuple(columns.index(col) if col in columns else 255 for col in range(COLS))


def build(image):
    from keystone import KS_ARCH_ARM, KS_MODE_THUMB, Ks

    assembler = Ks(KS_ARCH_ARM, KS_MODE_THUMB)
    replacements = {
        "STOCK_ROW_MASKS": ", ".join(map(str, row_masks(image))),
        "STOCK_CHECK_THUMB": hex(VERIFY_ADDRESS | 1),
        "STOCK_CHECK": hex(VERIFY_ADDRESS),
        "STOCK_PWM": hex(PWM_ADDRESS),
        "STOCK_REVISION": hex(REVISION_GETTER),
        "EDGE_STATE": hex(EDGE_STATE),
        "EDGE_INDICES": ", ".join(map(str,edge_indices(image))),
        "PATCH_STATE": hex(PATCH_STATE),
    }
    source = HERE.joinpath("thumb.s").read_text(encoding="utf-8")
    for name, value in replacements.items():
        source = source.replace(name, value)
    payload, _ = assembler.asm(source, PATCH_ADDRESS, as_bytes=True)
    if len(payload) > PATCH_SPACE or image[PATCH_OFFSET:PATCH_OFFSET + PATCH_SPACE] != bytes(PATCH_SPACE):
        raise ValueError("Patch does not fit the stock image's empty region")
    if any(word & 0xF800 != 0xE000 for word in struct.unpack_from("<HHH", payload)):
        raise ValueError("Expected three narrow Thumb jump veneers")
    if struct.unpack_from("<4I", image, SCATTER_OFFSET) != STOCK_SCATTER:
        raise ValueError("Unexpected stock RAM zero-initialization record")

    patched = bytearray(image)
    patched[PATCH_OFFSET:PATCH_OFFSET + len(payload)] = payload
    struct.pack_into("<I", patched, SCATTER_OFFSET + 8, STOCK_SCATTER[2] + PATCH_STATE_SIZE)

    def patch_bl(offset, previous, destination):
        address = IMAGE_BASE + offset
        expected, _ = assembler.asm(f"bl #{previous:#x}", address, as_bytes=True)
        branch, _ = assembler.asm(f"bl #{destination:#x}", address, as_bytes=True)
        if len(branch) != 4 or image[offset:offset + 4] != expected:
            raise ValueError(f"Unexpected stock Thumb instruction at file offset {offset:#x}")
        patched[offset:offset + 4] = branch

    patch_bl(VERIFY_CALL, VERIFY_ADDRESS, PATCH_ADDRESS)
    for offset in PWM_CALLS:
        patch_bl(offset, PWM_ADDRESS, PATCH_ADDRESS + 2)
    patch_bl(REVISION_CALL, REVISION_GETTER, PATCH_ADDRESS + 4)
    return bytes(patched)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stock", type=Path, default=DEFAULT_STOCK)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    try:
        patched = build(stock_image(args.stock))
        digest = sha256(patched)
        if digest != EDGE_DIGEST:
            raise RecoveryError(f"Build differs from the verified EDG1 image: {digest}")
        with args.output.open("xb") as output:
            output.write(patched)
    except (OSError, ValueError, RecoveryError, zlib.error, ImportError) as error:
        parser.exit(1,f"Error: {error}\n")
    print(f"EDG1 image written to {args.output}\nSHA-256 {digest}")


if __name__ == "__main__":
    main()
