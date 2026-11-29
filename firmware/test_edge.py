"""Prove 12 distinct edge positions in the stock scan and exercise rollback paths."""

import argparse
from pathlib import Path
import random

import build_patch as patch
from frames import (DISABLE, EDGE, EDGE_COLUMNS, EDGE_DISABLE, EDGE_FRAME_SIZE, EDGE_SIGNATURE,
                    EDGE_SIGNATURE_OFFSET, FRAME_SIZE, edge_report, frame_reports, report)
from test_emulator import Board, COLS, FEATURE_IN, FRAMEBUFFER, GpioBoard, PACK_STOCK_COLORS


EDGE_LANES = (10,14,18)


def stock_edge(board):
    for col in range(COLS):
        board.write(FRAMEBUFFER+4*(6*COLS+col)+1,(60+col,70+col,80+col))
    board.run(PACK_STOCK_COLORS)


def scan(board):
    return [board.scan(col) for col in range(COLS)]


def features(board,opcode):
    request = bytes((opcode,0,0,0,0,0,0,255-opcode)) + bytes(56)
    board.send(request)
    return board.read(FEATURE_IN,64)


def override(baseline,colors):
    result = []
    for col,(pwm,control) in enumerate(baseline):
        data = bytearray(pwm)
        if col in EDGE_COLUMNS:
            i = EDGE_COLUMNS.index(col)*3
            red,green,blue=colors[i:i+3]
            for lane,value in zip(EDGE_LANES,(red//2,green,blue)):
                data[lane:lane+2] = (value,value)
        result.append((bytes(data),control))
    return result


def verify(stock,modified,old=None):
    images = [(stock,b"\0"*4),(modified,EDGE_SIGNATURE)]
    if old is not None:
        images.append((old,b"\0"*4))
    for image,expected in images:
        board=Board(image)
        version=features(board,0x80)
        assert version[:3]==b"\x80\x02\x05" and version[EDGE_SIGNATURE_OFFSET:EDGE_SIGNATURE_OFFSET+4]==expected
        identity=features(board,0x8f)
        assert identity[:5]==b"\x8f\xd7\x05\x00\x00"
    print("PASS: safe EDG1 feature discovery, unchanged stock ID and revision")

    board=GpioBoard(modified)
    stock_edge(board)
    baseline=scan(board)
    original_config=board.read(0x20400,0x120)
    rng=random.Random(5087)
    for i,col in enumerate(EDGE_COLUMNS):
        colors=bytearray(EDGE_FRAME_SIZE)
        colors[i*3:i*3+3]=(224,157,93)
        board.send(edge_report(colors,i), interrupt_mask=i%2)
        assert scan(board)==override(baseline,colors), col
        assert board.read(0x20400,0x120)==original_config
    print("PASS: 12 forward USB tests, each selected column only, exact PWM and untouched key lanes/config")

    partial=[board.scan(i) for i in range(7)]
    a=rng.randbytes(EDGE_FRAME_SIZE)
    b=rng.randbytes(EDGE_FRAME_SIZE)
    board.send(edge_report(a,33))
    board.send(edge_report(b,34))
    partial.extend(board.scan(i) for i in range(7,COLS))
    expected=bytearray(EDGE_FRAME_SIZE)
    expected[-3:]=(224,157,93)
    assert partial==override(baseline,expected)
    assert scan(board)==override(baseline,b)
    for malformed in (report(EDGE,35,a+b"\x01"),):
        board.send(malformed)
        assert scan(board)==override(baseline,b)
    bad_sum=bytearray(edge_report(a,35))
    bad_sum[12]^=1
    board.send(bad_sum)
    assert scan(board)==override(baseline,b)
    bad_header=bytearray(edge_report(a,35))
    bad_header[7]^=1
    board.send(bad_header)
    assert scan(board)==override(baseline,b)
    print("PASS: scan-boundary swap, latest queued frame, bad header/payload and reserved bytes rejected")

    before_keys = scan(board)
    for packet in frame_reports(bytes((0,80,125))*(FRAME_SIZE//3),52):
        board.send(packet)
    combined=scan(board)
    assert combined!=before_keys
    edge=lambda frames:[[pwm[lane] for lane in EDGE_LANES] for pwm,_ in frames]
    assert edge(combined)==edge(before_keys)
    board.send(report(EDGE_DISABLE,53))
    only_keys=scan(board)
    assert edge(only_keys)==edge(baseline) and only_keys!=baseline
    board.send(edge_report(b,54))
    assert scan(board)==combined
    board.send(report(DISABLE,55))
    assert scan(board)==baseline
    board.send(edge_report(b,56))
    assert scan(board)==override(baseline,b)
    board.write(patch.EDGE_STATE+8,b"\x02\0\0\0")
    assert scan(board)==override(baseline,b)
    assert scan(board)==baseline
    print("PASS: side-only reset, all-output reset and watchdog restore stock without a settings write")

    if old is not None:
        legacy=GpioBoard(old)
        stock_edge(legacy)
        original=scan(legacy)
        legacy.send(edge_report(b,99))
        legacy.send(report(EDGE_DISABLE,100))
        assert scan(legacy)==original
        print("PASS: expanded reports leave the already-installed RGB v1 image unchanged")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stock",type=Path,default=patch.DEFAULT_STOCK)
    parser.add_argument("--legacy",type=Path,help="Optional previously built RGB v1 image")
    parser.add_argument("--image",type=Path,default=patch.DEFAULT_OUTPUT)
    args=parser.parse_args()
    stock=patch.stock_image(args.stock)
    modified=args.image.read_bytes()
    assert modified==patch.build(stock)
    verify(stock,modified,args.legacy.read_bytes() if args.legacy else None)


if __name__=="__main__":
    main()
