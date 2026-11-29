#!/usr/bin/env python3
"""Run stock and patched Thumb code in Unicorn. No device APIs are used."""

import argparse
import hashlib
from pathlib import Path
import random
import struct

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_MCLASS, UC_MODE_THUMB, UC_PROT_ALL
from unicorn import UC_HOOK_MEM_WRITE, UC_PROT_EXEC, UC_PROT_READ
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_PRIMASK
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_SP

import build_patch as patch
from frames import COLS, DISABLE, FRAME_SIZE, ROWS, frame_reports, report


FLASH = 0x01000000
RAM = 0x20000
RAM_TOP = 0x30000
RETURN = 0x0107FF00
RESET_BODY = 0x01010400
AFTER_SCATTER = RESET_BODY + 8
FEATURE_DISPATCH = 0x01019B96
FEATURE_IN = 0x21210
PWM_WORDS = 0x2039C
FRAMEBUFFER = 0x20A48
PACKED_FRAMEBUFFER = 0x20CE8
PACK_STOCK_COLORS = 0x01016A14
CONFIG = 0x20400
INPUT_MODE = CONFIG + 0x1A
SELECT_MODE_8 = 0x01014088
HANDLE_KEY = 0x0101657E
TICK_MODE_8 = 0x01015864
SELECT_MODE_19 = 0x01013F98
TICK_MODE_19 = 0x01015786
PWM_LANES = (0x3C, 0x38, 0x34, 0x30, 0x2C, 0x28, 0x24, 0x20, 0x1C,
             0x18, 0x14, 0x10, 0x0C, 0x08, 0x04, 0x00, 0x06, 0x02)
SCAN_TIMER_HANDLER = 0x01010578
SCAN_COLUMN = 0x2008C
ROM_DELAY = 0x4238
GPIO_DATA, GPIO_CLOCK = 0xF8705, 0xF872B
SHIFT_PWM_CLOCK_HIGH = 0x01013448


class Board:
    def __init__(self, image):
        self.cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        self.cpu.mem_map(FLASH, 0x80000, UC_PROT_ALL)
        self.cpu.mem_map(RAM, RAM_TOP - RAM)
        self.cpu.mem_write(patch.IMAGE_BASE + patch.APP_OFFSET, image[patch.APP_OFFSET:])
        self.cpu.mem_protect(FLASH, 0x80000, UC_PROT_READ | UC_PROT_EXEC)

    def run(self, address, *args, end=RETURN, interrupt_mask=0):
        self.cpu.reg_write(UC_ARM_REG_SP, RAM_TOP)
        self.cpu.reg_write(UC_ARM_REG_LR, RETURN | 1)
        self.cpu.reg_write(UC_ARM_REG_PRIMASK, interrupt_mask)
        for reg, value in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2), args):
            self.cpu.reg_write(reg, value)
        self.cpu.emu_start(address | 1, end, count=150_000)
        assert self.cpu.reg_read(UC_ARM_REG_PC) == end, f"routine {address:#x} did not return"
        assert self.cpu.reg_read(UC_ARM_REG_SP) == RAM_TOP, "stack imbalance"
        assert self.cpu.reg_read(UC_ARM_REG_PRIMASK) == interrupt_mask, "PRIMASK was changed"

    def read(self, address, size):
        return bytes(self.cpu.mem_read(address, size))

    def write(self, address, data):
        self.cpu.mem_write(address, bytes(data))

    def config(self, mode=8, brightness=4, color=(180, 20, 80)):
        self.write(INPUT_MODE, (mode,))
        self.write(CONFIG + 0x40 + mode, (0,))
        self.write(CONFIG + 0x60 + mode, (brightness,))
        self.write(CONFIG + 0x80 + mode, (8,))
        self.write(CONFIG + 0xA0 + mode * 3, color)

    def send(self, data, interrupt_mask=0):
        assert len(data) == 64
        self.write(FEATURE_IN, data)
        self.run(FEATURE_DISPATCH, interrupt_mask=interrupt_mask)

    def pwm(self, column, call_site=0, interrupt_mask=0):
        site = patch.IMAGE_BASE + patch.PWM_CALLS[call_site]
        self.run(site, column, end=site + 4, interrupt_mask=interrupt_mask)
        return self.read(PWM_WORDS, 64)


def rgb(pwm, row):
    return tuple(pwm[slot] for slot in PWM_LANES[row * 3:row * 3 + 3])


def reference_mix(stock_pwm, frame, column, mask, brightness=4):
    result = bytearray(stock_pwm)
    for row in range(ROWS):
        if mask & (1 << row):
            start = (column * ROWS + row) * 3
            for channel in range(3):
                lane = PWM_LANES[row * 3 + channel]
                ceiling = 127 if channel == 0 else 255
                scaling = 8 if channel == 0 else 4
                value = min(ceiling, stock_pwm[lane] + frame[start + channel] * brightness // scaling)
                result[lane:lane + 2] = bytes((value, value))
    return bytes(result)


def test_protocol_and_pwm(stock, modified):
    original, board = Board(stock), Board(modified)
    masks = patch.row_masks(stock)
    assert patch.PATCH_STATE_SIZE == patch.KEY_STATE_SIZE + patch.EDGE_STATE_SIZE
    board.write(patch.PATCH_STATE, b"\xA5" * patch.PATCH_STATE_SIZE)
    board.run(RESET_BODY, end=AFTER_SCATTER)
    assert board.read(patch.PATCH_STATE, patch.PATCH_STATE_SIZE) == bytes(patch.PATCH_STATE_SIZE)
    print("PASS: stock scatter loader initializes the added RAM region")

    rng = random.Random(1495)
    samples = rng.randbytes(7 * COLS * 4)
    for target in (original, board):
        target.config()
        target.write(FRAMEBUFFER, samples)
        target.run(PACK_STOCK_COLORS)

    first = rng.randbytes(FRAME_SIZE)
    second = rng.randbytes(FRAME_SIZE)
    stock_pwm = [original.pwm(col, int(col == 20)) for col in range(COLS)]
    for col, pwm in enumerate(stock_pwm):
        for row in range(ROWS):
            start = (row * COLS + col) * 4 + 1
            red, green, blue = samples[start:start + 3]
            assert rgb(pwm, row) == (red // 2, green, blue), (row, col)
        assert board.pwm(col, int(col == 20)) == pwm
    print("PASS: both replaced PWM call sites match stock before activation")

    first_frame = list(frame_reports(first, 43))
    board.send(first_frame[0], interrupt_mask=1)
    for packet in first_frame[1:7]:
        board.send(packet)
    last_page = bytearray(first_frame[-2])
    last_page[-1] ^= 1
    board.send(last_page)
    board.send(report(6, 44, first[-54:]))
    board.send(first_frame[-1])
    assert board.pwm(0) == stock_pwm[0], "invalid or incomplete frame activated"
    board.send(first_frame[-2])
    board.send(report(0x81, 44))
    assert board.pwm(0) == stock_pwm[0], "wrong frame ID activated"
    board.send(first_frame[-1])
    assert board.pwm(1) == stock_pwm[1], "frame changed mid-scan"
    for column in range(COLS):
        expected = reference_mix(stock_pwm[column], first, column, masks[column])
        assert board.pwm(column, int(column == 20), interrupt_mask=1) == expected
    assert board.read(FRAMEBUFFER, len(samples)) == samples, "stock animation state was changed"
    assert board.read(PACKED_FRAMEBUFFER, len(samples)) == original.read(PACKED_FRAMEBUFFER, len(samples))
    assert board.pwm(20, 1) == stock_pwm[20], "reserved column was altered"
    print("PASS: all RGB lanes, masks, saturation, and midpoint frame protection")

    for packet in frame_reports(second, 44):
        board.send(packet)
    for packet in frame_reports(bytes(FRAME_SIZE), 45):
        board.send(packet)  # Must not overwrite the queued second frame.
    expected = reference_mix(stock_pwm[1], first, 1, masks[1])
    assert board.pwm(1) == expected
    expected = reference_mix(stock_pwm[0], second, 0, masks[0])
    assert board.pwm(0) == expected, "second buffer did not become active"

    board.config(mode=19, brightness=2)
    expected = reference_mix(stock_pwm[0], second, 0, masks[0], brightness=2)
    assert board.pwm(0) == expected
    board.write(CONFIG + 0xA, b"\x10")
    assert board.pwm(0) == stock_pwm[0]
    board.write(CONFIG + 0xA, b"\x00")
    board.write(0x2035F, b"\x01")
    assert board.pwm(0) == stock_pwm[0]
    board.write(0x2035F, b"\x00")
    board.config(mode=19, brightness=0)
    assert board.pwm(0) == stock_pwm[0]
    board.config(mode=10)
    assert board.pwm(0) == stock_pwm[0]

    board.config()
    malformed = bytearray(report(DISABLE, 45))
    malformed[7] ^= 1
    board.send(malformed)
    assert board.pwm(0) == reference_mix(stock_pwm[0], second, 0, masks[0])
    board.send(report(DISABLE, 45))
    assert board.pwm(1) == reference_mix(stock_pwm[1], second, 1, masks[1])
    assert board.pwm(0) == stock_pwm[0]
    assert board.pwm(1) == stock_pwm[1]
    print("PASS: frame IDs, bad checksums, off/brightness/mode gates and scan-aligned disable")

    legacy = bytearray(64)
    legacy[0] = 0x80
    legacy[7] = 0x7F
    for target in (original, board):
        target.send(legacy)
    assert original.read(0x20358, 0x14) == board.read(0x20358, 0x14)
    print("PASS: ordinary stock HID dispatch takes the original path")


def test_real_reactive_code(stock, modified):
    board = Board(modified)
    board.run(RESET_BODY, end=AFTER_SCATTER)
    board.config()
    board.run(SELECT_MODE_8)
    base = (25, 50, 90)
    for packet in frame_reports(bytes(base) * (ROWS * COLS), 1):
        board.send(packet)

    packed_base = (base[0] // 2, base[1], base[2])
    assert rgb(board.pwm(0), 0) == packed_base
    # Both mappings are from stock HANDLE_KEY: scan 0,0 -> logical 0,1 -> LED 0,0.
    assert stock[0x1DCAB:0x1DCAD] == b"\x00\x01"
    assert stock[patch.KEY_MAP_OFFSET + 2:patch.KEY_MAP_OFFSET + 4] == b"\x00\x00"
    board.run(HANDLE_KEY, 0, 0, 1)
    for _ in range(8):
        board.run(TICK_MODE_8)
    board.run(PACK_STOCK_COLORS)
    pressed = rgb(board.pwm(0), 0)
    assert pressed == (102, 70, 170), pressed
    assert rgb(board.pwm(0), 1) == packed_base, "another key was affected"
    board.run(HANDLE_KEY, 0, 0, 0)
    for _ in range(300):
        board.run(TICK_MODE_8)
    board.run(PACK_STOCK_COLORS)
    assert rgb(board.pwm(0), 0) == packed_base, "released key did not return to its background"
    print("PASS: stock keypress and decay on top of the streamed frame, on the same LED")


def test_reactive_off(stock, modified):
    original, board = Board(stock), Board(modified)
    for target in (original, board):
        target.run(RESET_BODY, end=AFTER_SCATTER)
        target.config(mode=19)
        target.run(SELECT_MODE_19)
    base = bytes((25, 50, 90)) * (ROWS * COLS)
    for packet in frame_reports(base, 1):
        board.send(packet)

    values = []
    for pressed in (None, 1, 0):
        for target in (original, board):
            if pressed is not None:
                target.run(HANDLE_KEY, 0, 0, pressed)
            for _ in range(8):
                target.run(TICK_MODE_19)
            target.run(PACK_STOCK_COLORS)
        expected = reference_mix(original.pwm(0), base, 0, patch.row_masks(stock)[0])
        output = board.pwm(0)
        assert output == expected
        values.append(rgb(output, 0))
    assert values[0] == values[2] != values[1]
    assert values[1] == (12, 50, 90), "Reactive Off extinguished the background"
    print("PASS: stock Reactive Off (mode 19) can dim the same LED over the background")


class GpioBoard(Board):
    def __init__(self, image):
        super().__init__(image)
        self.cpu.mem_map(0xF0000, 0x10000)  # Timer and GPIO register window.
        self.cpu.mem_map(0x4000, 0x1000)
        self.write(ROM_DELAY, b"\x70\x47")  # Stub only the ROM delay, not LED output.
        self.run(RESET_BODY, end=AFTER_SCATTER)
        self.config()
        self.run(SELECT_MODE_8)
        self.bits = []
        self.control = []
        self.data_level = 0
        self.cpu.hook_add(UC_HOOK_MEM_WRITE, self.observe_pins, begin=0xF8700, end=0xF872F)

    def observe_pins(self, cpu, _access, address, size, value, _data):
        if address == GPIO_DATA:
            assert size == 1 and value in (0x3E, 0x3F)
            self.data_level = value & 1
            return
        self.control.append((address, size, value))
        if address == GPIO_CLOCK and cpu.reg_read(UC_ARM_REG_PC) == SHIFT_PWM_CLOCK_HIGH:
            assert value == 0x3F
            self.bits.append(self.data_level)

    def scan(self, expected_column):
        assert self.read(SCAN_COLUMN, 1) == bytes((expected_column,))
        self.bits.clear()
        self.control.clear()
        self.run(SCAN_TIMER_HANDLER)
        assert self.read(SCAN_COLUMN, 1) == bytes(((expected_column + 1) % COLS,))
        assert len(self.bits) == 512
        words = []
        for offset in range(0, len(self.bits), 32):
            word = 0
            for bit in self.bits[offset:offset + 32]:
                word = word << 1 | bit
            words.append(word)
        return struct.pack("<16I", *words), tuple(self.control)


def test_gpio_serial_output(stock, modified):
    original, board = GpioBoard(stock), GpioBoard(modified)
    masks = patch.row_masks(stock)
    samples = random.Random(502).randbytes(7 * COLS * 4)
    for target in (original, board):
        target.write(FRAMEBUFFER, samples)
        target.run(PACK_STOCK_COLORS)
    for column in range(COLS):
        assert original.scan(column) == board.scan(column), column

    background = random.Random(1495).randbytes(FRAME_SIZE)
    for packet in frame_reports(background, 51):
        board.send(packet)
    for column in range(COLS):
        stock_words, stock_signals = original.scan(column)
        mixed_words, mixed_signals = board.scan(column)
        assert stock_signals == mixed_signals, column
        expected = reference_mix(stock_words, background, column, masks[column])
        assert mixed_words == expected, column

    base = (25, 50, 90)
    for packet in frame_reports(bytes(base) * (ROWS * COLS), 52):
        board.send(packet)
    board.write(FRAMEBUFFER, bytes(len(samples)))
    board.run(PACK_STOCK_COLORS)
    idle, _ = board.scan(0)
    assert rgb(idle, 0) == (12, 50, 90)
    board.run(HANDLE_KEY, 0, 0, 1)
    for _ in range(8):
        board.run(TICK_MODE_8)
    board.run(PACK_STOCK_COLORS)
    for column in range(1, COLS):
        board.scan(column)
    pressed, _ = board.scan(0)
    assert rgb(pressed, 0) == (102, 70, 170)
    assert rgb(pressed, 1) == rgb(idle, 1)
    print("PASS: stock timer routine shifts 512 PWM bits per scan step to GPIO; only the intended RGB changes")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stock", type=Path, default=patch.DEFAULT_STOCK)
    parser.add_argument("--image", type=Path, default=None)
    args = parser.parse_args()
    stock = patch.stock_image(args.stock)
    modified = patch.build(stock)
    if args.image is not None:
        assert args.image.read_bytes() == modified, "file differs from the reproducible build"
    assert modified[:patch.APP_OFFSET] == stock[:patch.APP_OFFSET]
    assert len(modified) == len(stock)
    test_protocol_and_pwm(stock, modified)
    test_real_reactive_code(stock, modified)
    test_reactive_off(stock, modified)
    test_gpio_serial_output(stock, modified)
    print(f"SHA-256 {hashlib.sha256(modified).hexdigest()} | no USB access")


if __name__ == "__main__":
    main()
