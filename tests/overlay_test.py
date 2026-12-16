"""Dry checks for the status overlay. No audio, USB or Windows calls."""
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"studio"))
from overlay import AMBER, AWAY_LEVEL, CODES, CYAN, DEFAULTS, F_ROW, HINT_SECONDS, NUMPAD, Overlay, RED, WHITE, normalize
from keymap import hint_keys

FRAME = bytes([40,80,120])*len(CODES)


def key(frame, code):
    index = CODES[code] if isinstance(code,str) else code
    return tuple(frame[index*3:index*3+3])


def raises(value):
    try:
        normalize(value)
    except ValueError:
        return True
    return False


# Settings: everything is off by default, unknown names and wrong types are refused.
assert normalize(None) == DEFAULTS and not any(DEFAULTS.values())
assert normalize({"caps":True})["caps"] is True and normalize({"idleMinutes":10})["idleMinutes"] == 10
assert all(raises(bad) for bad in ([], {"caps":1}, {"blink":True}, {"idleMinutes":True}, {"idleMinutes":-1}, {"idleMinutes":2.5}, {"idleMinutes":999}))
# Off: the frame is passed through untouched, whatever Windows reports.
busy = {"caps_lock":True,"layout_ru":True,"mic_muted":True,"sys.volume":.5,"sys.cpu_load":.9,"idle_sec":9999}
off = Overlay()
assert off.plan(busy,1.) is None and Overlay.paint(FRAME,None) is FRAME

on = Overlay({"caps":True,"layout":True,"mic":True,"volume":True,"load":True,"idleMinutes":5})
# Lock, layout and microphone light their own keys and leave the rest of the scene alone.
frame = Overlay.paint(FRAME,on.plan({"caps_lock":True,"layout_ru":True,"mic_muted":True},1.))
assert [key(frame,code) for code in ("CapsLock","Backquote","Insert","KeyA")] == [WHITE,RED,RED,(40,80,120)]
assert on.plan({"caps_lock":False,"layout_ru":False,"layout_en":True,"mic_muted":False},1.1) is None
# Volume: nothing at start, a bar on the F row after a change, gone again after a moment.
assert on.plan({"sys.volume":.5,"sys.muted":False},2.) is None
frame = Overlay.paint(FRAME,on.plan({"sys.volume":.25,"sys.muted":False},2.3))
assert [key(frame,index) for index in (F_ROW[0],F_ROW[2],F_ROW[3],F_ROW[11])] == [WHITE,WHITE,(18,18,18),(18,18,18)]
assert key(frame,"Digit1") == (40,80,120)
assert on.plan({"sys.volume":.25,"sys.muted":False},2.3+2) is None
frame = Overlay.paint(FRAME,on.plan({"sys.volume":.25,"sys.muted":True},5.))
assert key(frame,F_ROW[0]) == RED
# Load: a nine-step meter on the numpad that steps aside for a game.
frame = Overlay.paint(FRAME,on.plan({"sys.cpu_load":1/3},8.))
assert key(frame,NUMPAD[2])[:2] == (170,255) and key(frame,NUMPAD[3]) == (40,80,120)
assert on.plan({"sys.cpu_load":.9,"game.at":7.},9.) is None
# Away: the light fades to a glow in two seconds and returns on the first key.
away = Overlay({"idleMinutes":5})
assert away.plan({"idle_sec":299},10.) is None
assert away.plan({"idle_sec":300},11.)[0] == .5 and away.plan({"idle_sec":302},20.)[0] == AWAY_LEVEL
assert key(Overlay.paint(FRAME,away.plan({"idle_sec":310},21.)),"KeyA") == (2,4,6)
assert away.plan({"idle_sec":0},21.2)[0] > .5 and away.plan({"idle_sec":0},22.) is None
# Fn hint: the scene sinks, bound keys turn amber, the key that calls the hint cyan; a second press puts it away.
bound, callers = hint_keys({"62":{"kind":"media","usage":402}, "47":{"kind":"key","code":70},
                            "61":{"kind":"media","usage":0x2F0}, "60":{"kind":"key","code":0x68,"ctrl":True}, "143":{"kind":"disabled"}})
assert sorted(bound) == sorted([CODES["KeyJ"],CODES["KeyP"],CODES["KeyG"]]) and callers == [CODES["KeyH"]]
assert hint_keys({"61":{"kind":"key","code":0x68}}) == ([],[CODES["KeyH"]])
assert hint_keys({}) == ([],[]) and hint_keys(None) == ([],[])
hint = Overlay()
hint.show_hint(bound, callers, 100.)
frame = Overlay.paint(FRAME,hint.plan({},101.))
assert [key(frame,code) for code in ("KeyJ","KeyP","KeyH","KeyA")] == [AMBER,AMBER,CYAN,(2,5,7)]
assert hint.plan({"idle_sec":9999},102.)[0] == 1.            # the away dimmer waits for the hint
assert hint.plan({},100.+HINT_SECONDS) is None and hint.hint is None
hint.show_hint(bound, callers, 200.); hint.show_hint(bound, callers, 201.)
assert hint.plan({},201.1) is None
print("PASS: Fn hint, indicator settings, lock, layout and microphone keys, volume bar, load meter, away dimmer, untouched frames when off")
