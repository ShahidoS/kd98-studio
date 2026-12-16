"""Sonix key-remap protocol for Dark Project KD98 (Fn / Base layers).

Based on the reverse-engineered SONiX DeviceDriver protocol used by AJAZZ/AULA
(and the same family as KD98): https://github.com/donglover69/sonix-keyboard-studio

Transaction (64-byte HID feature payloads, report ID 0 prepended by WindowsUsb):
  04 18                         begin
  04 OP 00 00 00 00 00 00 09 00  OP=0x11 Base, OP=0x27 Fn; COUNT=9
  <nine 64-byte data pages>     576-byte table, ends with AA 55
  04 02                         commit; the reply holds the byte sum of the table as received
  04 F0                         apply (acked)

Table: 144 slots × 4 bytes. Slot index matches layout hw_index (1-based).
Entry 00 00 00 00 = firmware default.

Delivery of a HID report, an acknowledged command and a working key are three
different things. A failed or doubtful transaction is never retried here.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

from device import DeviceError, REPORT_SIZE, WindowsUsb
from geometry import DEVICE_LAYOUT, LIGHT_INDICES

TABLE_BYTES = 576
PACKETS = 9
CMD_GAP = 0.070  # KD98 returned FF at commit with the stock 35 ms delay.

OP_BEGIN = 0x18
OP_COMMIT = 0x02
OP_APPLY = 0xF0
OP_BASE = 0x11
OP_FN = 0x27

LAYER_OPS = {"base": OP_BASE, "fn": OP_FN}

# HID usage page 0x07 — common labels for the picker
HID_KEYS = [
    ("A", 0x04), ("B", 0x05), ("C", 0x06), ("D", 0x07), ("E", 0x08), ("F", 0x09),
    ("G", 0x0A), ("H", 0x0B), ("I", 0x0C), ("J", 0x0D), ("K", 0x0E), ("L", 0x0F),
    ("M", 0x10), ("N", 0x11), ("O", 0x12), ("P", 0x13), ("Q", 0x14), ("R", 0x15),
    ("S", 0x16), ("T", 0x17), ("U", 0x18), ("V", 0x19), ("W", 0x1A), ("X", 0x1B),
    ("Y", 0x1C), ("Z", 0x1D),
    ("1", 0x1E), ("2", 0x1F), ("3", 0x20), ("4", 0x21), ("5", 0x22),
    ("6", 0x23), ("7", 0x24), ("8", 0x25), ("9", 0x26), ("0", 0x27),
    ("Enter", 0x28), ("Esc", 0x29), ("Backspace", 0x2A), ("Tab", 0x2B), ("Space", 0x2C),
    ("-", 0x2D), ("=", 0x2E), ("[", 0x2F), ("]", 0x30), ("\\", 0x31),
    (";", 0x33), ("'", 0x34), ("`", 0x35), (",", 0x36), (".", 0x37), ("/", 0x38),
    ("CapsLock", 0x39),
    ("F1", 0x3A), ("F2", 0x3B), ("F3", 0x3C), ("F4", 0x3D), ("F5", 0x3E), ("F6", 0x3F),
    ("F7", 0x40), ("F8", 0x41), ("F9", 0x42), ("F10", 0x43), ("F11", 0x44), ("F12", 0x45),
    ("PrintScreen", 0x46), ("ScrollLock", 0x47), ("Pause", 0x48),
    ("Insert", 0x49), ("Home", 0x4A), ("PageUp", 0x4B), ("Delete", 0x4C),
    ("End", 0x4D), ("PageDown", 0x4E),
    ("Right", 0x4F), ("Left", 0x50), ("Down", 0x51), ("Up", 0x52),
    ("NumLock", 0x53), ("Num/", 0x54), ("Num*", 0x55), ("Num-", 0x56), ("Num+", 0x57),
    ("NumEnter", 0x58),
    ("Num1", 0x59), ("Num2", 0x5A), ("Num3", 0x5B), ("Num4", 0x5C), ("Num5", 0x5D),
    ("Num6", 0x5E), ("Num7", 0x5F), ("Num8", 0x60), ("Num9", 0x61), ("Num0", 0x62),
    ("Num.", 0x63), ("Menu", 0x65),
    ("LeftCtrl", 0xE0), ("LeftShift", 0xE1), ("LeftAlt", 0xE2), ("LeftWin", 0xE3),
    ("RightCtrl", 0xE4), ("RightShift", 0xE5), ("RightAlt", 0xE6), ("RightWin", 0xE7),
]

MEDIA = [
    ("Play/Pause", 0xCD), ("Stop", 0xB7), ("Prev", 0xB6), ("Next", 0xB5),
    ("Vol+", 0xE9), ("Vol-", 0xEA), ("Mute", 0xE2),
    ("Calc", 0x192), ("Mail", 0x18A), ("Media", 0x183), ("My Computer", 0x194),
    ("Browser home", 0x223), ("Browser back", 0x224), ("Browser forward", 0x225), ("Browser stop", 0x226),
    ("Browser refresh", 0x227), ("Browser favorites", 0x22A), ("Browser search", 0x221),
]

MOD_CTRL, MOD_SHIFT, MOD_ALT, MOD_WIN = 0x01, 0x02, 0x04, 0x08


def layout_keys():
    return [
        {
            "index": key["index"],
            "hw_index": key["hw_index"],
            "label": key["label"],
            "code": key["code"],
            "x": key["x"],
            "y": key["y"],
            "w": key["w"],
            "h": key["h"],
        }
        for key in DEVICE_LAYOUT["keys"]
    ]


def catalog():
    return {
        "layers": [
            {"id": "fn", "name": "Fn (удержание Fn)", "op": OP_FN},
            {"id": "base", "name": "Base (без Fn)", "op": OP_BASE},
        ],
        "hidKeys": [{"name": name, "code": code} for name, code in HID_KEYS],
        "media": [{"name": name, "usage": usage} for name, usage in MEDIA],
        "keys": layout_keys(),
        "notes": (
            "Протокол Sonix: слой пишется целиком (576 байт). "
            "Пустые слоты = заводское поведение. "
            "На время записи Studio приостановит RGB. Список показывает локальный черновик."
        ),
    }


MOUSE = {
    "left": (0x01, 0x01), "right": (0x01, 0x02), "middle": (0x01, 0x04),
    "double": (0x01, 0x03), "btn4": (0x01, 0x10), "btn5": (0x01, 0x08),
    "wheelup": (0x03, 0x01), "wheeldown": (0x03, 0xFF),
}
KEY_CODES = frozenset(code for _, code in HID_KEYS)
MEDIA_USAGES = frozenset(usage for _, usage in MEDIA)


def normalize_action(action) -> dict:
    """Validate an action from the UI or a draft file and drop unknown fields."""
    if action is None:
        return {"kind": "default"}
    if not isinstance(action, dict):
        raise ValueError("Действие должно быть объектом.")
    kind = action.get("kind", "default")
    if kind in (None, "", "default"):
        return {"kind": "default"}
    if kind == "disabled":
        return {"kind": "disabled"}
    if kind == "key":
        code = action.get("code")
        if type(code) is not int or code not in KEY_CODES:
            raise ValueError("Недопустимый код клавиши.")
        result = {"kind": "key", "code": code}
        for name in ("ctrl", "shift", "alt", "win"):
            value = action.get(name, False)
            if type(value) is not bool:
                raise ValueError("Модификатор должен быть true или false.")
            if value:
                result[name] = True
        if len(result) > 2 and 0xE0 <= code <= 0xE7:
            # A lone modifier key is sent as a bit; with a flag next to it the entry would mix both forms.
            raise ValueError("Клавиша-модификатор не сочетается с Ctrl, Shift, Alt или Win.")
        return result
    if kind == "media":
        usage = action.get("usage")
        if type(usage) is not int or usage not in MEDIA_USAGES:
            raise ValueError("Недопустимая медиакоманда.")
        return {"kind": "media", "usage": usage}
    if kind == "mouse":
        mouse = action.get("mouse", "left")
        if not isinstance(mouse, str) or mouse.lower() not in MOUSE:
            raise ValueError("Неизвестная команда мыши.")
        return {"kind": "mouse", "mouse": mouse.lower()}
    raise ValueError("Неизвестный тип действия.")


def slot(hw_index) -> int:
    """Return a validated KD98 slot number. Accepts the JSON string form."""
    if type(hw_index) is str and hw_index.isascii() and hw_index.isdigit():
        hw_index = int(hw_index)
    if type(hw_index) is not int or hw_index not in LIGHT_INDICES:
        raise ValueError("Нет такой клавиши KD98.")
    return hw_index


def normalize_layer(bindings) -> dict:
    if bindings is None:
        return {}
    if not isinstance(bindings, dict):
        raise ValueError("Слой должен быть объектом.")
    result = {}
    for raw_index, action in bindings.items():
        action = normalize_action(action)
        if action["kind"] != "default":
            result[str(slot(raw_index))] = action
    return result


def encode_action(action: dict) -> bytes:
    """Encode one UI action dict into a 4-byte Sonix key entry."""
    action = normalize_action(action)
    kind = action["kind"]
    if kind in (None, "default", ""):
        return bytes(4)
    if kind == "disabled":
        return bytes((0x05, 0x03, 0, 0))
    if kind == "key":
        code = action["code"]
        mods = 0
        if action.get("ctrl"):
            mods |= MOD_CTRL
        if action.get("shift"):
            mods |= MOD_SHIFT
        if action.get("alt"):
            mods |= MOD_ALT
        if action.get("win"):
            mods |= MOD_WIN
        entry = bytearray(4)
        entry[0] = 0x02
        if mods == 0 and 0xE0 <= code <= 0xE7:
            entry[1] = 1 << (code - 0xE0)
        else:
            entry[1] = mods
            entry[2] = code
        return bytes(entry)
    if kind == "media":
        usage = action["usage"]
        return bytes((0x03, usage & 0xFF, usage >> 8, 0))
    if kind == "mouse":
        b1, b2 = MOUSE[action["mouse"]]
        return bytes((0x01, b1, b2, 0))
    raise ValueError(f"Неизвестный тип действия: {kind}")


def decode_action(entry: bytes) -> dict:
    if entry == bytes(4):
        return {"kind": "default"}
    if entry[0] == 0x05 and entry[1] == 0x03:
        return {"kind": "disabled"}
    if entry[0] == 0x02:
        mods, code = entry[1], entry[2]
        if code == 0 and mods and (mods & (mods - 1)) == 0:
            bit = mods.bit_length() - 1
            return {"kind": "key", "code": 0xE0 + bit, "ctrl": False, "shift": False, "alt": False, "win": False}
        return {
            "kind": "key",
            "code": code,
            "ctrl": bool(mods & MOD_CTRL),
            "shift": bool(mods & MOD_SHIFT),
            "alt": bool(mods & MOD_ALT),
            "win": bool(mods & MOD_WIN),
        }
    if entry[0] == 0x03:
        return {"kind": "media", "usage": entry[1] | (entry[2] << 8)}
    if entry[0] == 0x01:
        return {"kind": "mouse", "raw": list(entry)}
    return {"kind": "raw", "bytes": list(entry)}


def encode_layer(bindings: dict) -> bytes:
    """bindings: {hw_index(str|int): action_dict}"""
    table = bytearray(TABLE_BYTES)
    if bindings is not None and not isinstance(bindings, dict):
        raise ValueError("Слой должен быть объектом.")
    seen = set()
    for raw_index, action in (bindings or {}).items():
        index = slot(raw_index)
        if index in seen:
            raise ValueError("Клавиша указана в слое дважды.")
        seen.add(index)
        if index * 4 + 4 > TABLE_BYTES - 2:
            raise ValueError("Слот выходит за пределы таблицы.")
        table[index * 4:index * 4 + 4] = encode_action(action)
    table[574] = 0xAA
    table[575] = 0x55
    return bytes(table)


def describe_packets(layer: str, bindings: dict) -> list[str]:
    op = LAYER_OPS[layer]
    table = encode_layer(bindings)
    lines = [
        f"begin: 04 {OP_BEGIN:02X}",
        f"cmd:   04 {op:02X} … COUNT={PACKETS}",
    ]
    for i in range(PACKETS):
        chunk = table[i * 64:(i + 1) * 64]
        lines.append(f"page{i}: {chunk.hex(' ')}")
    lines += [f"commit: 04 {OP_COMMIT:02X}", f"apply:  04 {OP_APPLY:02X}"]
    return lines


class KeymapStore:
    """Local draft of remaps (keyboard does not expose a documented keymap read)."""

    KNOWN = ("version", "base", "fn", "dial", "dialVersion", "wizardDone")

    def __init__(self, path: Path):
        self.path = Path(path)
        self.extra = {}
        self.recovered = ""
        self.data = {"version": 1, "base": {}, "fn": {}, "dial": {}, "dialVersion": None, "wizardDone": False}
        self.load()

    def load(self):
        if not self.path.is_file():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("Черновик должен быть объектом JSON.")
            data = {
                "version": 1,
                "base": normalize_layer(raw.get("base")),
                "fn": normalize_layer(raw.get("fn")),
                "dialVersion": raw.get("dialVersion"),
                "wizardDone": raw.get("wizardDone") is True,
            }
            # Wheel modes saved before dialVersion 2 are dropped, so an old
            # file can never switch the music mode on by itself.
            dial = raw.get("dial") if data["dialVersion"] == 2 else {}
            data["dial"] = dial if isinstance(dial, dict) else {}
        except (OSError, ValueError, UnicodeError) as error:
            self.quarantine(error)
            return
        self.extra = {key: value for key, value in raw.items() if key not in self.KNOWN}
        self.data = data

    def quarantine(self, error):
        """Keep an unreadable draft under another name and start with an empty one."""
        stamp = time.strftime("%Y%m%d-%H%M%S")
        target = self.path.with_name(f"{self.path.stem}.damaged-{stamp}{self.path.suffix}")
        try:
            os.replace(self.path, target)
            kept = f"Прежний файл сохранён как {target.name}."
        except OSError:
            kept = "Прежний файл оставлен на месте и будет заменён при первом изменении."
        self.recovered = f"Черновик назначений повреждён ({error}). Начат пустой черновик. {kept}"

    def update(self, **changes):
        data = {**self.data, **changes}
        temp = self.path.with_name(self.path.name + ".tmp")
        try:
            with temp.open("w", encoding="utf-8") as output:
                json.dump({**self.extra, **data}, output, ensure_ascii=False, indent=2)
                output.flush()
                os.fsync(output.fileno())
            os.replace(temp, self.path)
        except OSError as error:
            try:
                temp.unlink()
            except OSError:
                pass
            raise ValueError(f"Не удалось сохранить черновик: {error.strerror or error}") from error
        self.data = data

    def snapshot(self):
        return {
            "catalog": catalog(),
            "bindings": self.data,
            "path": str(self.path),
            "recovered": self.recovered,
        }

    def set_binding(self, layer: str, hw_index: int, action: dict | None):
        if layer not in LAYER_OPS:
            raise ValueError("Слой должен быть base или fn.")
        bindings = self.data[layer].copy()
        key = str(slot(hw_index))
        action = normalize_action(action)
        if action["kind"] == "default":
            bindings.pop(key, None)
        else:
            bindings[key] = action
        encode_layer(bindings)
        self.update(**{layer: bindings})

    def clear_layer(self, layer: str):
        if layer not in LAYER_OPS:
            raise ValueError("Слой должен быть base или fn.")
        self.update(**{layer: {}})


def revision(layer, bindings):
    return hashlib.sha256(layer.encode() + encode_layer(bindings)).hexdigest()


def _packet(op: int, arg: int = 0, count: int = 0) -> bytes:
    payload = bytearray(REPORT_SIZE)
    payload[0] = 0x04
    payload[1] = op & 0xFF
    payload[2] = arg & 0xFF
    payload[8] = count & 0xFF
    payload[9] = (count >> 8) & 0xFF
    return bytes(payload)


STAGES = {OP_BEGIN: "begin", OP_BASE: "layer", OP_FN: "layer", OP_COMMIT: "commit", OP_APPLY: "apply"}


class WriteError(DeviceError):
    """A layer transaction stopped. `stage` names the last step that was attempted."""

    def __init__(self, stage, message):
        super().__init__(message)
        self.stage = stage


def _exchange(usb, payload: bytes, *, ack: bool = True) -> bytes | None:
    time.sleep(CMD_GAP)
    usb.write(payload)
    if not ack:
        return None
    time.sleep(CMD_GAP)
    reply = usb.read()
    # Begin and Fn can echo the original request with status zero.
    statuses = (1,) if payload[1] == OP_APPLY else (0, 1)
    if (len(reply) < 10 or reply[:3] != payload[:3] or reply[3] not in statuses
            or reply[8:10] != payload[8:10]):
        raise DeviceError(f"KD98 не подтвердила 04 {payload[1]:02X}. Ответ: {bytes(reply[:10]).hex(' ')}")
    return reply


def write_layer(layer: str, bindings: dict, *, dry_run: bool = False, transport=None) -> dict:
    """Write one full layer to the keyboard.

    The first failure ends the transaction: nothing is retried and apply is
    sent only after an accepted commit reply.
    """
    if layer not in LAYER_OPS:
        raise ValueError("Слой должен быть base или fn.")
    op = LAYER_OPS[layer]
    bindings = normalize_layer(bindings)
    table = encode_layer(bindings)
    preview = describe_packets(layer, bindings)
    if dry_run:
        return {"ok": True, "dryRun": True, "layer": layer, "packets": preview, "bytes": len(table),
                "revision": revision(layer, bindings), "bindings": bindings, "empty": not bindings}

    stage = "connect"
    try:
        with (transport or WindowsUsb)().connect() as usb:
            stage = "begin"
            _exchange(usb, _packet(OP_BEGIN))
            stage = "layer"
            _exchange(usb, _packet(op, count=PACKETS))
            for i in range(PACKETS):
                stage = f"page {i + 1}/{PACKETS}"
                _exchange(usb, table[i * 64:(i + 1) * 64], ack=False)
            stage = "commit"
            reply = _exchange(usb, _packet(OP_COMMIT))
            # The commit reply carries the sum of the table the keyboard received. A table that
            # arrived damaged is acknowledged all the same and then switches the whole layer off.
            received, sent = int.from_bytes(reply[4:8], "little"), sum(table)
            if received not in (sent, sent & 0xFFFF):
                raise DeviceError(f"Таблица дошла до KD98 с ошибкой: сумма {received:04X} вместо {sent:04X}.")
            stage = "apply"
            _exchange(usb, _packet(OP_APPLY), ack=True)
    except (DeviceError, OSError) as error:
        if stage == "connect":
            if isinstance(error, DeviceError):
                raise WriteError(stage, f"{error} На клавиатуру ничего не отправлено.") from error
            raise WriteError(stage, "HID занят или недоступен. На клавиатуру ничего не отправлено.") from error
        detail = str(error) if isinstance(error, DeviceError) else "Связь с KD98 прервалась."
        raise WriteError(stage, f"Запись остановлена на шаге «{stage}». {detail} "
                                "Состояние слоя на клавиатуре неизвестно: проверь сочетания и при "
                                "необходимости запиши слой заново. Автоматического повтора нет.") from error
    return {"ok": True, "dryRun": False, "layer": layer, "packets": preview, "written": True}


OP_LIGHT, OP_COLORS = 0x13, 0x23
LIGHT_CUSTOM = 0x80        # the keyboard's own per-key mode ("Custom Light" in the stock program)
LIGHT_LEVELS = 5           # brightness_max in the stock layouts/KD98-keyboard.xml


def onboard_table(frame: bytes) -> bytes:
    """The stored-lighting table from a stream frame: [index R G B] at 4 × index, AA 55 at the end."""
    table = bytearray(TABLE_BYTES)
    for offset in range(0, len(LIGHT_INDICES) * 4, 4):
        index = frame[offset]
        if index * 4 + 4 > TABLE_BYTES - 2:
            raise ValueError("Индекс светодиода выходит за пределы таблицы.")
        table[index * 4:index * 4 + 4] = frame[offset:offset + 4]
    table[574], table[575] = 0xAA, 0x55
    return bytes(table)


def write_onboard(frame: bytes, *, brightness: int = LIGHT_LEVELS, transport=None) -> dict:
    """Store one frame in the keyboard as its own lighting, shown without Studio and before Windows starts.

    Stock sequence: 04 13 with the per-key mode, then 04 23 with nine pages of colours. Each commit
    reply is compared with the sum of what was sent; nothing is retried.
    """
    if type(brightness) is not int or not 0 <= brightness <= LIGHT_LEVELS:
        raise ValueError("Яркость подсветки в памяти клавиатуры задаётся от 0 до 5.")
    mode = bytearray(REPORT_SIZE)
    mode[0], mode[9], mode[14], mode[15] = LIGHT_CUSTOM, brightness, 0xAA, 0x55
    table = onboard_table(frame)
    stage = "connect"
    try:
        with (transport or WindowsUsb)().connect() as usb:
            for name, op, pages in (("mode", OP_LIGHT, [bytes(mode)]),
                                    ("colours", OP_COLORS, [table[i:i + 64] for i in range(0, TABLE_BYTES, 64)])):
                stage = name
                _exchange(usb, _packet(OP_BEGIN))
                _exchange(usb, _packet(op, count=len(pages)))
                for page in pages:
                    _exchange(usb, page, ack=False)
                reply = _exchange(usb, _packet(OP_COMMIT))
                received, sent = int.from_bytes(reply[4:8], "little"), sum(map(sum, pages))
                if received not in (sent, sent & 0xFFFF):
                    raise DeviceError(f"Данные дошли до KD98 с ошибкой: сумма {received:04X} вместо {sent:04X}.")
                _exchange(usb, _packet(OP_APPLY), ack=False)   # the stock program does not read this one back
    except (DeviceError, OSError) as error:
        if stage == "connect":
            raise WriteError(stage, "HID занят или недоступен. На клавиатуру ничего не отправлено.") from error
        detail = str(error) if isinstance(error, DeviceError) else "Связь с KD98 прервалась."
        raise WriteError(stage, f"Сохранение остановлено на шаге «{stage}». {detail} "
                                "Подсветка в памяти клавиатуры могла измениться частично. Автоматического повтора нет.") from error
    return {"ok": True, "saved": True, "keys": len(LIGHT_INDICES), "brightness": brightness}


def probe_device() -> dict:
    """Open KD98 command interface and report identity (no writes)."""
    usb = WindowsUsb()
    with usb.connect():
        return {
            "ok": True,
            "vid": f"{0x05AC:04X}",
            "pid": f"{0x024F:04X}",
            "product": "KD98",
            "reportSize": REPORT_SIZE,
            "message": "Интерфейс FF13 найден. Можно пробовать запись Fn-слоя.",
        }
