"""Fn/Base remap: table bytes, transaction order, draft file and the write API.

Everything runs against fake transports. No HID device is opened.
"""
from contextlib import contextmanager
import json
from pathlib import Path
import sys
import tempfile
import threading
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "studio"))
import keymap
from keymap import (HID_KEYS, MEDIA, PACKETS, TABLE_BYTES, KeymapStore, WriteError, catalog,
                    decode_action, encode_action, encode_layer, normalize_action, revision, write_layer)
from device import DeviceError
from geometry import LIGHT_INDICES

CALC = {"kind": "media", "usage": 0x192}
PRINT = {"kind": "key", "code": 0x46}
FN = {"62": CALC, "47": PRINT}  # Fn + J, Fn + P as verified on a KD98


def raises(error, action, *args, **kwargs):
    try:
        action(*args, **kwargs)
    except error as caught:
        return caught
    raise AssertionError(f"{action.__name__}{args} did not raise {error.__name__}")


# --- table bytes
keys = catalog()["keys"]
assert len(keys) == 98 and {key["hw_index"] for key in keys} == set(LIGHT_INDICES)
assert {key["code"]: key["hw_index"] for key in keys}["KeyJ"] == 62
assert {key["code"]: key["hw_index"] for key in keys}["KeyP"] == 47
assert all(0 < index and index * 4 + 4 <= TABLE_BYTES - 2 for index in LIGHT_INDICES)
table = encode_layer(FN)
assert len(table) == TABLE_BYTES == PACKETS * 64
assert table[62 * 4:62 * 4 + 4] == bytes.fromhex("03920100")
assert table[47 * 4:47 * 4 + 4] == bytes.fromhex("02004600")
assert table[-2:] == b"\xAA\x55"
assert sum(table) == sum(bytes.fromhex("03920100 02004600 AA55"))  # every other slot keeps the factory value
assert encode_layer({}) == bytes(574) + b"\xAA\x55" == encode_layer(None)
assert encode_layer({62: CALC}) == encode_layer({"62": CALC})
# "My Computer" is how the stock driver opens Explorer: a launcher usage, not Win + E.
assert encode_layer({63: {"kind": "media", "usage": 0x194}})[252:256] == bytes.fromhex("03940100")
assert encode_action({"kind": "key", "code": 0x16, "shift": True, "win": True}) == bytes((2, 0x0A, 0x16, 0))
assert encode_action({"kind": "key", "code": 0xE1}) == bytes((2, 0x02, 0, 0))
for _, code in HID_KEYS:
    assert decode_action(encode_action({"kind": "key", "code": code}))["code"] == code
for _, usage in MEDIA:
    assert decode_action(encode_action({"kind": "media", "usage": usage})) == {"kind": "media", "usage": usage}
assert normalize_action({"kind": "key", "code": 4, "ctrl": False, "junk": 1}) == {"kind": "key", "code": 4}

for index in (0, -1, 124, 143, 144, 1000, "abc", "", "6２", None, True, 62.0, [62]):
    raises(ValueError, encode_layer, {index: CALC} if not isinstance(index, list) else {"x": CALC})
for action in ("key", 5, [], {"kind": "raw"}, {"kind": "key"}, {"kind": "key", "code": True},
               {"kind": "key", "code": 0x03}, {"kind": "key", "code": "4"}, {"kind": "key", "code": 4, "ctrl": 1},
               {"kind": "media", "usage": 0x1}, {"kind": "media"}, {"kind": "mouse", "mouse": "x"}):
    raises(ValueError, encode_layer, {"62": action})
raises(ValueError, encode_layer, [])
raises(ValueError, encode_layer, {"62": CALC, 62: PRINT})


# --- transaction
class FakeUsb:
    """Records every report and answers like a KD98, or as `faults` says for one opcode."""

    def __init__(self, faults=None, connect_error=None):
        self.faults, self.connect_error = faults or {}, connect_error
        self.writes, self.opened, self.closed = [], 0, 0
        self.damage = 0   # what a page lost on the way does to the sum the keyboard reports

    def __call__(self):
        return self

    @contextmanager
    def connect(self):
        if self.connect_error:
            raise self.connect_error
        self.opened += 1
        try:
            yield self
        finally:
            self.closed += 1

    def write(self, payload):
        assert len(payload) == 64
        self.writes.append(bytes(payload))
        fault = self.faults.get(("write", len(self.writes)))
        if fault:
            raise fault

    def read(self):
        request = self.writes[-1]
        fault = self.faults.get(request[1])
        if isinstance(fault, Exception):
            raise fault
        if fault is not None:
            return fault(request)
        reply = bytearray(request)
        reply[3] = 1 if request[1] in (0x02, 0xF0) else 0
        if request[:2] == b"\x04\x02":   # commit: the sum of the pages announced by the command before them
            pages = next((w[8] for w in reversed(self.writes[:-1]) if w[0] == 4 and w[1] in (0x11, 0x27, 0x13, 0x23) and w[8]), 9)
            reply[4:8] = (sum(map(sum, self.writes[-1-pages:-1])) + self.damage).to_bytes(4, "little")
        return bytes(reply)


def status(value):
    return lambda request: bytes(request[:3]) + bytes([value]) + bytes(request[4:])


with patch("keymap.time.sleep") as sleep:
    usb = FakeUsb()
    result = write_layer("fn", FN, transport=usb)
    assert result["written"] and not result["dryRun"]
    assert [w[:2].hex() for w in usb.writes[:2]] == ["0418", "0427"] and usb.writes[1][8:10] == b"\x09\x00"
    assert b"".join(usb.writes[2:11]) == table
    assert [w[:2].hex() for w in usb.writes[11:]] == ["0402", "04f0"] and len(usb.writes) == 13
    assert (usb.opened, usb.closed) == (1, 1)
    assert all(call.args == (keymap.CMD_GAP,) for call in sleep.call_args_list) and keymap.CMD_GAP >= .070

    usb = FakeUsb()
    write_layer("base", {"62": PRINT}, transport=usb)
    assert usb.writes[1][:2] == b"\x04\x11"

    # A dry run builds the same table and never constructs a transport.
    never = Mock(side_effect=AssertionError("dry-run opened the HID"))
    with patch("keymap.WindowsUsb", never):
        dry = write_layer("fn", FN, dry_run=True, transport=never)
    assert dry["dryRun"] and dry["revision"] == revision("fn", FN) and dry["bytes"] == 576
    assert not never.called and len(dry["packets"]) == 13 and not dry["empty"]
    assert write_layer("fn", {}, dry_run=True)["empty"]
    assert revision("fn", FN) != revision("base", FN) != revision("fn", {"62": CALC})

    # A rejected or doubtful step ends the transaction. Nothing is sent after it.
    for opcode, sent, stage in ((0x18, 1, "begin"), (0x27, 2, "layer"), (0x02, 12, "commit"), (0xF0, 13, "apply")):
        for fault in (status(0xFF), lambda request: bytes(64), lambda request: b"\x04",
                      lambda request: bytes(request[:8]) + b"\x07\x00" + bytes(54), OSError(31, "gone")):
            usb = FakeUsb({opcode: fault})
            error = raises(WriteError, write_layer, "fn", FN, transport=usb)
            assert error.stage == stage and len(usb.writes) == sent, (stage, len(usb.writes))
            assert usb.closed == 1 and "повтор" in str(error)
    # Apply needs status 1. An echo with status 0 is not an acknowledgement.
    usb = FakeUsb({0xF0: status(0)})
    assert raises(WriteError, write_layer, "fn", FN, transport=usb).stage == "apply"
    # USB pulled out while a data page is on its way.
    usb = FakeUsb({("write", 6): OSError(1167, "device not connected")})
    error = raises(WriteError, write_layer, "fn", FN, transport=usb)
    assert error.stage == "page 4/9" and len(usb.writes) == 6
    # No keyboard, two keyboards or a busy HID: nothing is written.
    for failure in (DeviceError("Нужна одна подключённая Dark Project KD98. Найдено 2."), PermissionError(13, "busy")):
        usb = FakeUsb(connect_error=failure)
        error = raises(WriteError, write_layer, "fn", FN, transport=usb)
        assert error.stage == "connect" and not usb.writes and "ничего не отправлено" in str(error)
    raises(ValueError, write_layer, "fn2", FN, transport=FakeUsb())
    raises(ValueError, write_layer, "fn", {"62": {"kind": "raw"}}, transport=FakeUsb())


# --- draft file
with tempfile.TemporaryDirectory() as folder:
    path = Path(folder) / "keymap-kd98.json"
    store = KeymapStore(path)
    assert store.data["fn"] == {} and not store.recovered and not path.exists()
    store.set_binding("fn", 62, CALC)
    store.set_binding("fn", "47", {**PRINT, "ctrl": False})
    assert json.loads(path.read_text(encoding="utf-8"))["fn"] == FN and not list(Path(folder).glob("*.tmp"))
    store.set_binding("fn", 47, {"kind": "default"})
    assert store.data["fn"] == {"62": CALC}
    for bad in ((None, CALC), ("x", CALC), (0, CALC), (62, "calc"), (62, {"kind": "key", "code": 1})):
        raises(ValueError, store.set_binding, "fn", *bad)
    raises(ValueError, store.set_binding, "media", 62, CALC)
    assert store.data["fn"] == {"62": CALC}

    # A failed save keeps the previous draft in memory and on disk.
    before = path.read_bytes()
    with patch("keymap.os.replace", side_effect=PermissionError(13, "denied")):
        raises(ValueError, store.set_binding, "fn", 47, PRINT)
    assert store.data["fn"] == {"62": CALC} and path.read_bytes() == before and not list(Path(folder).glob("*.tmp"))

    # Unknown fields survive. Wheel modes from before dialVersion 2 are not trusted.
    path.write_text(json.dumps({"fn": FN, "base": {}, "note": "mine", "dial": {"Ctrl": "music"}}), encoding="utf-8")
    store = KeymapStore(path)
    assert store.data["dial"] == {} and store.data["fn"] == FN and not store.data["wizardDone"]
    store.update(wizardDone=True)
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["note"] == "mine" and saved["wizardDone"] is True and saved["dial"] == {}
    path.write_text(json.dumps({"fn": {}, "dialVersion": 2, "dial": {"Shift": "light"}}), encoding="utf-8")
    assert KeymapStore(path).data["dial"] == {"Shift": "light"}

    # A damaged draft is set aside untouched and Studio still starts.
    for damaged in ("{ not json", "[]", json.dumps({"fn": {"999": CALC}}), json.dumps({"fn": {"62": {"kind": "raw"}}}),
                    json.dumps({"base": []})):
        for old in Path(folder).glob("*.damaged-*"):
            old.unlink()
        path.write_text(damaged, encoding="utf-8")
        store = KeymapStore(path)
        kept = list(Path(folder).glob("keymap-kd98.damaged-*.json"))
        assert store.recovered and store.data["fn"] == {} and not path.exists(), damaged
        assert len(kept) == 1 and kept[0].read_text(encoding="utf-8") == damaged
        assert store.snapshot()["recovered"] == store.recovered
        store.set_binding("fn", 62, CALC)
        assert KeymapStore(path).data["fn"] == {"62": CALC}


# --- write API
import studio


def application(folder):
    with patch.object(studio.threading.Thread, "start"), patch.object(studio, "WindowsState"), patch.object(
            studio.Studio, "read_profile", return_value=({"scene": {"id": "scene", "layers": []}}, "scene", studio.USB_FPS)):
        app = studio.Studio(Path(folder) / "profile.json")
    app.raw = Mock()
    return app


def writer(log, error=None):
    def fake(layer, bindings, *, dry_run=False, transport=None):
        if dry_run:
            return write_layer(layer, bindings, dry_run=True)
        log.append((layer, dict(bindings)))
        if error:
            raise error
        return {"ok": True, "written": True, "layer": layer}
    return fake


def request(app, **data):
    return app.keymap_request("/api/keymap-write", data)


def confirmed(app, layer="fn", **extra):
    preview = request(app, layer=layer, dryRun=True)
    return dict(layer=layer, dryRun=False, revision=preview["revision"], confirm=preview["confirm"], **extra)


with tempfile.TemporaryDirectory() as folder:
    app, log = application(folder), []
    with patch("studio.write_layer", writer(log)):
        app.keymap_request("/api/keymap-bind", {"layer": "fn", "hw_index": 62, "action": CALC})
        # No write without a fresh dry run for exactly this table.
        raises(ValueError, request, app, layer="fn", dryRun=False, revision=revision("fn", {"62": CALC}))
        raises(ValueError, request, app, layer="fn", dryRun=False, revision=revision("fn", {"62": CALC}), confirm="x")
        raises(ValueError, request, app, layer="fn")
        raises(ValueError, request, app, layer="media", dryRun=True)
        raises(ValueError, app.keymap_request, "/api/keymap-write", [])
        raises(ValueError, app.keymap_request, "/api/keymap-format", {"layer": "fn"})
        assert not log

        ticket = confirmed(app)
        assert request(app, **ticket)["written"] and log == [("fn", {"62": CALC})]
        # Double click: the same confirmation cannot start a second transaction.
        raises(ValueError, request, app, **ticket)
        assert len(log) == 1

        # The draft changed in another window after the summary was shown.
        ticket = confirmed(app)
        app.keymap_request("/api/keymap-bind", {"layer": "fn", "hw_index": 47, "action": PRINT})
        raises(ValueError, request, app, **ticket)
        # A confirmation for one layer is useless for the other.
        ticket = confirmed(app)
        raises(ValueError, request, app, **{**ticket, "layer": "base"})
        assert len(log) == 1

        # Base and an empty layer need their own explicit consent.
        raises(ValueError, request, app, **confirmed(app, "base", confirmEmpty=True))
        raises(ValueError, request, app, **confirmed(app, "base", confirmBase=True))
        app.keymap_request("/api/keymap-bind", {"layer": "base", "hw_index": 62, "action": PRINT})
        raises(ValueError, request, app, **confirmed(app, "base"))
        raises(ValueError, request, app, **confirmed(app, "base", confirmBase="yes"))
        assert len(log) == 1
        assert request(app, **confirmed(app, "base", confirmBase=True))["written"]
        app.keymap_request("/api/keymap-clear", {"layer": "fn"})
        raises(ValueError, request, app, **confirmed(app))
        assert request(app, **confirmed(app, confirmEmpty=True))["written"] and log[-1] == ("fn", {})
        app.keymap_request("/api/keymap-bind", {"layer": "fn", "hw_index": 62, "action": CALC})

        # RGB is paused for the write and comes back only if it was running.
        assert "rgbResumed" not in request(app, **confirmed(app)) and not app.output.requested
        app.output.requested = True
        seen = []
        ticket = confirmed(app)
        with patch("studio.write_layer", lambda *a, **k: seen.append(app.output.requested) or {"ok": True}):
            assert request(app, **ticket)["rgbResumed"] is True
        assert seen == [False] and app.output.requested and not app.output.bus_guard.locked()

    # A failed transaction reports its own error and RGB still returns.
    with patch("studio.write_layer", writer(log, WriteError("commit", "KD98 не подтвердила 04 02."))):
        assert raises(WriteError, request, app, **confirmed(app)).stage == "commit"
        assert app.output.requested and not app.output.bus_guard.locked()
        # RGB cannot restart: the result of the write is still what the caller gets.
        app.raw_on = False
        app.raw.start.side_effect = RuntimeError("Windows не запустила фоновый ввод.")
        assert raises(WriteError, request, app, **confirmed(app)).stage == "commit"
    with patch("studio.write_layer", writer(log)):
        app.output.requested, app.raw_on = True, False
        result = request(app, **confirmed(app))
        assert result["written"] and result["rgbResumed"] is False and "фоновый ввод" in result["rgbError"]
        app.raw.start.side_effect = None

        # A table sent right after an RGB frame arrives damaged: the write waits out the rest of the pause.
        import time as _time
        app.output.sent.append((_time.monotonic() - 1.5, 1, 512))
        with patch("studio.time.sleep") as nap:
            assert request(app, **confirmed(app))["written"]
        assert any(3 < call.args[0] <= 3.5 for call in nap.call_args_list), nap.call_args_list
        app.output.sent.clear()

        # The stream still owns the HID: refuse instead of writing over it.
        count = len(log)
        app.output.bus_guard.acquire()
        try:
            with patch("studio.HID_RELEASE_TIMEOUT", .05):
                assert raises(WriteError, request, app, **confirmed(app)).stage == "connect"
        finally:
            app.output.bus_guard.release()
        assert len(log) == count

        # A second request during a transaction is refused at once, not queued.
        started, finish, outcome = threading.Event(), threading.Event(), []
        def slow(*args, **kwargs):
            started.set()
            assert finish.wait(5)
            return {"ok": True, "written": True}
        ticket = confirmed(app)
        with patch("studio.write_layer", slow):
            worker = threading.Thread(target=lambda: outcome.append(request(app, **ticket)))
            worker.start()
            assert started.wait(5)
            error = raises(ValueError, request, app, layer="fn", dryRun=True)
            assert "уже идёт" in str(error)
            raises(ValueError, app.keymap_request, "/api/keymap-bind", {"layer": "fn", "hw_index": 47, "action": PRINT})
            finish.set()
            worker.join(5)
        assert outcome and outcome[0]["written"] and app.keymap.data["fn"] == {"62": CALC}
        assert not app.keymap_writing.locked()

# The keyboard reports the sum of the table it received. A mismatch stops the write before apply.
with patch("keymap.time.sleep"):
    usb = FakeUsb()
    assert write_layer("fn", {"62":{"kind":"media","usage":402}, "47":{"kind":"key","code":70}}, transport=usb)["written"]

    usb = FakeUsb(); usb.damage = -0x46
    try:
        write_layer("fn", {"62":{"kind":"media","usage":402}, "47":{"kind":"key","code":70}}, transport=usb)
        raise AssertionError("a damaged table must not be reported as written")
    except WriteError as error:
        assert error.stage == "commit" and "0197 вместо 01DD" in str(error), str(error)
    assert usb.writes[-1][:2] == b"\x04\x02"                 # apply was never sent

# Lighting stored in the keyboard: the per-key mode, then nine pages of [index R G B], each commit checked.
from keymap import onboard_table, write_onboard
from geometry import KEYS as _KEYS, device_frame as _device_frame
_frame = _device_frame(bytes((10, 20, 30)) * len(_KEYS))
_stored = onboard_table(_frame)
_j = next(key["hw_index"] for key in _KEYS if key["code"] == "KeyJ")
assert len(_stored) == 576 and _stored[574:] == b"\xAA\x55" and _stored[_j*4:_j*4+4] == bytes((_j, 10, 20, 30))
assert sum(1 for i in range(0, 572, 4) if any(_stored[i+1:i+4])) == len(_KEYS)
with patch("keymap.time.sleep"):
    usb = FakeUsb()
    assert write_onboard(_frame, transport=usb) == {"ok":True, "saved":True, "keys":len(_KEYS), "brightness":5}
    ops = [w[:2].hex() for w in usb.writes if w[0] == 4 and w[1] in (0x18, 0x13, 0x23, 0x02, 0xF0)]
    assert ops == ["0418","0413","0402","04f0","0418","0423","0402","04f0"], ops
    mode = usb.writes[2]
    assert (mode[0], mode[9], mode[14], mode[15]) == (0x80, 5, 0xAA, 0x55) and usb.writes[1][8] == 1 and usb.writes[6][8] == 9
    assert b"".join(usb.writes[7:16]) == _stored
    usb = FakeUsb(); usb.damage = 1
    try:
        write_onboard(_frame, transport=usb)
        raise AssertionError("damaged lighting data must not be reported as saved")
    except WriteError as error:
        assert error.stage == "mode" and len(usb.writes) == 4      # stopped before apply and before the colours
    for bad in (-1, 6, 2.5, True):
        try:
            write_onboard(_frame, brightness=bad, transport=FakeUsb())
            raise AssertionError(f"brightness {bad!r} must be refused")
        except ValueError:
            pass

print("PASS: Fn+J and Fn+P bytes, slot bounds, transaction order, rejected ACKs, dry run, draft recovery, "
      "stale and repeated confirmations, Base and empty-layer consent, RGB resume.")
