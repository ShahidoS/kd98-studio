"""Dry checks for game data: a CS2-style packet stream through the parser, the bomb timer and the HUD layer."""
from pathlib import Path
from types import SimpleNamespace
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"studio"))
from compositor import BOMB_SECONDS, CODES, clamp, from_hex, game_hud
from inputs import game_signal
import inputs
from studio import Studio

RED, WHITE, GREEN = from_hex("#FF2A1F"), from_hex("#FFFFFF"), from_hex("#35D07F")
app = SimpleNamespace(signals={})


def packet(now, health=100, armor=100, clip=30, team="CT", bomb=None, phase="live", win=None, flashed=0, observer=None):
    game_round = {"phase":phase, **({"bomb":bomb} if bomb else {}), **({"win_team":win} if win else {})}
    data = {"player":{"team":team, "state":{"health":health,"armor":armor,"flashed":flashed,"burning":0},
                      "weapons":{"weapon_0":{"type":"Knife","state":"holstered"},
                                 "weapon_1":{"type":"Rifle","state":"active","ammo_clip":clip,"ammo_clip_max":30}}},
            "round":game_round, **({"bomb":observer} if observer else {})}
    Studio.game_update(app, game_signal(data,clamp), now)


def key(code, now):
    return game_hud(CODES[code], app.signals, now, lambda level: ("tint",round(level,2)))


def lit(codes, now):
    return "".join(code[-1] for code in codes if key(code,now)[1] >= .99)


assert inputs.BOMB_SECONDS == BOMB_SECONDS == 40
digits = [f"Digit{n}" for n in (1,2,3,4,5,6,7,8,9,0)]
pad = [f"Numpad{n}" for n in range(1,10)]

# Health in tenths on 1…0 in the layer's colours, armour on the F row, nothing on the numpad without a bomb.
packet(100, health=64, armor=50)
assert lit(digits,100) == "123456" and key("Digit7",100)[0] == ("tint",.64) and round(key("Digit7",100)[1],6) == .4
assert [key(f"F{n}",100)[1] for n in (1,6,7,12)] == [1.,1.,0.,0.]
assert all(key(code,100)[0] is None for code in [*pad,"Numpad0","NumpadEnter","KeyR","KeyW"])
# A hit flashes red everywhere and low health blinks.
packet(101, health=20, armor=50)
assert key("KeyW",101.05)[0] == RED and key("KeyW",101.3)[0] is None
assert key("Digit1",101.4)[1] == 1. and key("Digit1",101.6)[1] == .35 and key("Digit3",101.4)[0] is None
# The clip is a reload reminder: red blinks slowly at half, faster at a quarter and swaps with white when empty.
# A knife in hand is not an empty clip.
packet(102, health=20, clip=14); assert key("KeyR",102.1) == (RED,1.) and key("KeyR",102.3) == (RED,.1)
packet(103, health=20, clip=6); assert key("KeyR",103.1) == (RED,1.) and key("KeyR",103.2) == (RED,.12)
packet(103.5, health=20, clip=0); assert key("KeyR",103.55) == (RED,1.) and key("KeyR",103.6) == (from_hex("#FFFFFF"),1.)
assert game_signal({"player":{"weapons":{"w":{"type":"Knife","state":"active"}}}},clamp)["game.ammo"] == 1.

# The bomb: a player's game only says "planted", so the timer starts at that packet and later packets do not restart it.
packet(200, bomb="planted")
packet(204, bomb="planted")
assert app.signals["game.bomb_at"] == 200
assert key("Numpad0",200.1)[1] == 1. and key("Numpad0",200.8)[1] == .1          # 0 blinks: just planted
assert key("KeyA",200.15)[0] == RED and round(key("KeyA",200.15)[1],6) == .75 and key("KeyA",200.7)[0] is None  # the plant pulse
assert lit(pad,201) == "" and 0 < key("Numpad1",201)[1] < .5 and key("Numpad2",201)[0] is None
assert lit(pad,210.1) == "123" and lit(pad,220.1) == "123456" and lit(pad,229.9) == "12345678"
# The last ten seconds blink on every numpad key, the last five alternate red and white.
assert [key("NumpadEnter",t) for t in (231.0,231.2)] == [(RED,1.),(RED,.12)]
assert [key("Numpad5",t)[0] for t in (236.0,236.07)] == [RED,WHITE]
assert key("Numpad5",240.5)[0] is None                                            # time is up
# Defused: the whole keyboard is blue for two seconds, then the round result takes it for three.
packet(300, bomb="planted"); packet(320, bomb="defused", phase="over", win="CT")
assert "game.bomb_at" not in app.signals and app.signals["game.bomb_result"] == "defused"
assert key("KeyA",320.5)[0] == key("Numpad5",320.5)[0] == from_hex("#4DA3FF") and key("KeyA",322.5)[0] == GREEN and key("KeyA",325.5)[0] is None
packet(321, bomb="defused", phase="over", win="CT")
assert app.signals["game.result_at"] == 320                                       # one pulse per round
packet(330); packet(340, phase="over", win="T")
assert key("KeyA",340.5)[0] == RED
# An observer's packet carries the countdown: the timer follows it.
packet(400, bomb="planted", observer={"state":"planted","countdown":"12.5"})
assert app.signals["game.bomb_at"] == 400-(40-12.5)
# Exploded: the whole keyboard is red and fades in two seconds, even for the side that won; then the result.
packet(450, team="T", bomb="planted"); packet(470, team="T", bomb="exploded", phase="over", win="T")
assert key("KeyA",470) == (RED,1.) and key("Numpad5",471)[0] == key("Digit1",471)[0] == RED
assert 0 < key("KeyA",471.9)[1] < .1 and key("KeyA",472.5)[0] == GREEN and key("KeyA",475.5)[0] is None
# Flashed: white over everything, as strong as the game reports.
packet(500, flashed=255); assert key("Digit1",500) == (WHITE,1.) and key("Numpad0",500) == (WHITE,1.)
# The side picks the base colour of the preset: sand for T, the same blue for CT and for a game without sides.
from engine import Renderer, defaults
hud = Renderer(next(s for s in defaults() if s["id"] == "game-hud"))
def base(team):
    frame = hud.render(0,(),1.,{k:v for k,v in game_signal({"player":{"team":team}},clamp).items() if k in ("game.t","game.ct")})
    return [tuple(frame[CODES[code]*3:CODES[code]*3+3]) for code in ("KeyW","Space","KeyP")]
assert base("CT") == base(None) != base("T") and all(a != b for a,b in zip(base("CT"),base("T")))
assert all(color[0] > color[2] for color in base("T")) and all(color[2] > color[0] for color in base("CT"))
# As other vendors' game lighting does: kills of the round on Z…B with headshots first in gold, smoke greys
# the keys, and a dead player's keyboard is grey with nothing but the bomb, whoever is being watched.
def own(**state):
    return game_signal({"provider":{"steamid":"1"},"player":{"steamid":"1","activity":"playing","team":"T",
                        "state":{"health":100,"armor":0,**state}}},clamp)
def shown(values, code, now=1000.):
    return game_hud(CODES[code], values, now, lambda level: ("tint",round(level,2)))
GOLD, GREY = from_hex("#FFC83D"), from_hex("#3A3F46")
three = own(round_kills=3, round_killhs=1)
assert [shown(three,code)[0] for code in ("KeyZ","KeyX","KeyC","KeyV")] == [GOLD,GREEN,GREEN,None]
assert own(round_kills=9, round_killhs=12)["game.headshots"] == 5 and own(round_kills="x")["game.kills"] == 0
assert shown(own(smoked=255),"KeyW") == (from_hex("#9AA0A6"),.6) and shown(own(smoked=255),"Digit1")[0] == ("tint",1.)
dead = own(health=0)
watching = game_signal({"provider":{"steamid":"1"},"player":{"steamid":"2","activity":"playing",
                        "state":{"health":80,"flashed":255,"round_kills":2}}},clamp)
assert dead["game.dead"] and watching["game.dead"] and not three["game.dead"]
assert all(shown(values,code) == (GREY,.8) for values in (dead,watching) for code in ("KeyW","Digit1","KeyZ","Numpad5"))
planted = {**watching,"game.bomb_at":995.}
assert shown(planted,"Numpad0",1000.1) == (RED,1.) and shown(planted,"KeyW") == (GREY,.8)
assert not game_signal({"player":{"activity":"menu"}},clamp)["game.dead"]
# Small hints of the same kind: R rests while reloading, B is the buy key in freeze time, E reminds of a defuse
# kit next to a planted bomb, and the newest kill flashes white before it takes its colour.
reloading = game_signal({"player":{"state":{"health":100},"weapons":{"w":{"state":"reloading","ammo_clip":2,"ammo_clip_max":30}}}},clamp)
assert reloading["game.reloading"] and shown(reloading,"KeyR") == (from_hex("#E8ECF0"),.45) and not three["game.reloading"]
buy = game_signal({"player":{"state":{"health":100}},"round":{"phase":"freezetime"}},clamp)
assert shown(buy,"KeyB") == (GREEN,.6) and shown(own(),"KeyB")[0] is None
kit = own(defusekit=True)
assert shown({**kit,"game.bomb_at":990.},"KeyE") == (GREEN,.9) and shown(kit,"KeyE")[0] is None
assert shown({**own(),"game.bomb_at":990.},"KeyE")[0] is None
assert shown({**three,"game.kill_at":999.9},"KeyC") == (WHITE,1.) and shown({**three,"game.kill_at":999.9},"KeyX")[0] == GREEN
# Data from a previous session is not taken for a running timer.
app.signals.update({"game.at":0}); packet(900, bomb="planted")
assert app.signals["game.bomb_at"] == 900
Studio.game_update(app, own(), 901); assert "game.kill_at" not in app.signals
Studio.game_update(app, own(round_kills=1), 902); assert app.signals["game.kill_at"] == 902
# Other games and adapters: only what they send.
assert game_signal({"hero":{"health":300,"max_health":600}},clamp)["game.health"] == .5
assert game_signal({"health":16,"maxHealth":20,"armor":10,"maxArmor":20},clamp)["game.armor"] == .5
assert game_signal({"player":"junk","round":[],"bomb":7},clamp)["game.planted"] is False
print("PASS: health, armour and clip meters, hit and flash, bomb timer on the numpad from plant to defuse, observer countdown, round result, side colour, kills, smoke, death, hints, foreign packets")
