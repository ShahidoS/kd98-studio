"""Translate physical scan codes and browser key positions into the layout index."""

from engine import KEYS, ROW_KEYS


CODES = (
    ("Escape", *(f"F{i}" for i in range(1, 13)), "LaunchApp2", "PrintScreen", "ScrollLock", "Pause"),
    ("Backquote", *(f"Digit{i}" for i in (1, 2, 3, 4, 5, 6, 7, 8, 9, 0)), "Minus", "Equal",
     "Backspace", "Insert", "Home", "PageUp"),
    ("Tab", *(f"Key{i}" for i in "QWERTYUIOP"), "BracketLeft", "BracketRight", "Backslash",
     "Delete", "End", "PageDown"),
    ("CapsLock", *(f"Key{i}" for i in "ASDFGHJKL"), "Semicolon", "Quote", "Enter"),
    ("ShiftLeft", *(f"Key{i}" for i in "ZXCVBNM"), "Comma", "Period", "Slash", "ShiftRight", "ArrowUp"),
    ("ControlLeft", "MetaLeft", "AltLeft", "Space", "AltRight", "MetaRight", "Fn", "ControlRight",
     "ArrowLeft", "ArrowDown", "ArrowRight"),
)
SCAN_ROWS = (
    (0x01, *range(0x3B, 0x45), 0x57, 0x58, 0xE021, 0xE037, 0x46, 0xE145),
    (0x29, *range(0x02, 0x0C), 0x0C, 0x0D, 0x0E, 0xE052, 0xE047, 0xE049),
    (*range(0x0F, 0x1C), 0x2B, 0xE053, 0xE04F, 0xE051),
    (0x3A, *range(0x1E, 0x29), 0x1C),
    (0x2A, *range(0x2C, 0x36), 0x36, 0xE048),
    (0x1D, 0xE05B, 0x38, 0x39, 0xE038, 0xE05C, None, 0xE01D, 0xE04B, 0xE050, 0xE04D),
)

assert len(KEYS) == 88
assert all(len(indices) == len(codes) == len(scans) for indices, codes, scans in zip(ROW_KEYS, CODES, SCAN_ROWS))
CODE_TO_KEY = {code: index for row, codes in zip(ROW_KEYS, CODES) for index, code in zip(row, codes)}
SCAN_TO_KEY = {scan: index for row, scans in zip(ROW_KEYS, SCAN_ROWS) for index, scan in zip(row, scans)
               if scan is not None}
KEY_TO_CODE = {index: code for code, index in CODE_TO_KEY.items()}


def decode_scan(make, flags, virtual):
    if make == 0xFF or virtual == 0xFF:
        return None
    special = {0x13: "Pause", 0x2C: "PrintScreen", 0xB7: "LaunchApp2"}
    if virtual in special:
        return CODE_TO_KEY[special[virtual]]
    return SCAN_TO_KEY.get(make | (0xE100 if flags & 4 else 0xE000 if flags & 2 else 0))
