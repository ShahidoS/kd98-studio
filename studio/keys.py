"""Translate physical Windows scan codes and browser codes into KD98 positions."""

from geometry import KEYS

CODE_TO_KEY = {key["code"]: key["index"] for key in KEYS}
SCAN_TO_KEY = {key["scan"]: key["index"] for key in KEYS if key["scan"] is not None}


def decode_scan(make, flags, virtual):
    if make == 0xFF or virtual in (0x13, 0x2C, 0xFF):
        return None
    # Windows may mark Num Lock with E0. The E1 variant of this scan code is Pause.
    if virtual == 0x90 and make == 0x45 and not flags & 4:
        return CODE_TO_KEY["NumLock"]
    extended = 0xE100 if flags & 4 else 0xE000 if flags & 2 else 0
    return SCAN_TO_KEY.get(make | extended)
