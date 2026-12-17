"""Windows status signals used by layer bindings and profile rules."""

import ctypes as c
from ctypes import wintypes as w
from datetime import datetime
from pathlib import PureWindowsPath
import sys

from audio import CLSID, ENUM, HRESULT, POINTER, VOLUME, call


def endpoint_state(flow, role):
    """(level 0…1, muted) of a default audio endpoint, or None. Read only: nothing is recorded or changed."""
    ole = c.OleDLL("ole32")
    enumerator,mic,volume = POINTER(),POINTER(),POINTER()
    out=c.POINTER(POINTER)
    try:
        ole.CoInitializeEx(None,0)
    except OSError:
        return None
    try:
        ole.CoCreateInstance(c.byref(CLSID),None,23,c.byref(ENUM),c.byref(enumerator))
        if call(enumerator,4,HRESULT,(c.c_int,c.c_int,out),flow,role,c.byref(mic))<0:
            return None
        if call(mic,3,HRESULT,(POINTER,w.UINT,POINTER,out),c.byref(VOLUME),23,None,c.byref(volume))<0:
            return None
        muted,level=w.BOOL(),c.c_float()
        if (call(volume,15,HRESULT,(c.POINTER(w.BOOL),),c.byref(muted))>=0
                and call(volume,9,HRESULT,(c.POINTER(c.c_float),),c.byref(level))>=0):
            return max(0.,min(1.,level.value)),bool(muted.value)
        return None
    except OSError:
        return None
    finally:
        for item in (volume,mic,enumerator):
            if item:
                call(item,2,w.UINT,())
        ole.CoUninitialize()


def microphone_mute():
    """Mute of the default communications microphone."""
    state = endpoint_state(1,2)
    return None if state is None else state[1]


class WindowsState:
    def __init__(self):
        self.previous_cpu = None
        self.ready = sys.platform == "win32"
        if not self.ready:
            return
        self.user = c.WinDLL("user32")
        self.kernel = c.WinDLL("kernel32")
        self.user.GetForegroundWindow.restype = w.HWND
        self.user.GetWindowThreadProcessId.argtypes = w.HWND,c.POINTER(w.DWORD)
        self.user.GetKeyboardLayout.argtypes = w.DWORD,
        self.user.GetKeyboardLayout.restype = w.HKL
        self.user.OpenInputDesktop.restype = w.HANDLE
        self.user.CloseDesktop.argtypes = w.HANDLE,
        self.kernel.OpenProcess.argtypes = w.DWORD,w.BOOL,w.DWORD
        self.kernel.OpenProcess.restype = w.HANDLE
        self.kernel.GetTickCount.restype = w.DWORD
        self.kernel.QueryFullProcessImageNameW.argtypes = w.HANDLE,w.DWORD,w.LPWSTR,c.POINTER(w.DWORD)
        self.kernel.CloseHandle.argtypes = w.HANDLE,

    def collect(self):
        result = {"time":datetime.now().strftime("%H:%M"),"process":"","idle_sec":0}
        if not self.ready:
            return result
        class LastInput(c.Structure):
            _fields_ = [("size",w.UINT),("time",w.DWORD)]
        class Memory(c.Structure):
            _fields_ = [("size",w.DWORD),("used",w.DWORD),("totals",c.c_uint64*7)]
        class Power(c.Structure):
            _fields_ = [("ac",w.BYTE),("flag",w.BYTE),("percent",w.BYTE),("saving",w.BYTE),("time",w.DWORD),("full",w.DWORD)]
        last = LastInput(c.sizeof(LastInput))
        if self.user.GetLastInputInfo(c.byref(last)):
            result["idle_sec"] = ((self.kernel.GetTickCount()-last.time) & 0xffffffff)/1000
        result["caps_lock"] = bool(self.user.GetKeyState(0x14)&1)
        result["num_lock"] = bool(self.user.GetKeyState(0x90)&1)
        muted=microphone_mute()
        if muted is not None:
            result["mic_muted"]=muted
        speakers=endpoint_state(0,1)
        if speakers is not None:
            result["sys.volume"],result["sys.muted"]=speakers
        desktop = self.user.OpenInputDesktop(0,False,0x100)
        result["locked"] = not desktop
        if desktop:
            self.user.CloseDesktop(desktop)
        window = self.user.GetForegroundWindow()
        pid = w.DWORD()
        foreground = self.user.GetWindowThreadProcessId(window,c.byref(pid)) if window else 0
        if foreground:
            language = int(self.user.GetKeyboardLayout(foreground) or 0)&0x3ff
            result.update(layout_ru=language==0x19,layout_en=language==9)
        if pid.value:
            handle = self.kernel.OpenProcess(0x1000,False,pid)
            if handle:
                try:
                    buf,n = c.create_unicode_buffer(32768),w.DWORD(32768)
                    if self.kernel.QueryFullProcessImageNameW(handle,0,buf,c.byref(n)):
                        result["process"] = PureWindowsPath(buf.value).name
                finally:
                    self.kernel.CloseHandle(handle)
        memory = Memory(c.sizeof(Memory))
        if self.kernel.GlobalMemoryStatusEx(c.byref(memory)):
            result["sys.ram_usage"] = memory.used/100
        power=Power()
        if self.kernel.GetSystemPowerStatus(c.byref(power)) and power.percent<=100:
            result["sys.battery"]=power.percent/100
        times = [c.c_ulonglong() for _ in range(3)]
        if self.kernel.GetSystemTimes(*(c.byref(item) for item in times)):
            idle,total = times[0].value,times[1].value+times[2].value
            if self.previous_cpu and total>self.previous_cpu[1]:
                result["sys.cpu_load"] = 1-(idle-self.previous_cpu[0])/(total-self.previous_cpu[1])
            self.previous_cpu=(idle,total)
        return result


BOMB_SECONDS = 40  # CS2 C4 timer. A player's game does not send the countdown, so Studio keeps its own.


def game_signal(data, clamp):
    """Reduce a GSI packet (CS2, Dota 2 or a custom adapter) to the values a scene uses."""
    def section(source, name):
        value = source.get(name, {})
        return value if isinstance(value, dict) else {}
    player, hero, bomb = section(data,"player"), section(data,"hero"), section(data,"bomb")
    countdown, game_round = section(data,"phase_countdowns"), section(data,"round")
    state = player.get("state", player)
    state = state if isinstance(state,dict) else {}
    def ratio(value, maximum):
        try:
            return clamp(float(value)/max(1.,float(maximum)))
        except (TypeError,ValueError,OverflowError):
            return 0.
    health = ratio(state.get("health",hero.get("health",data.get("health",0))),
                   hero.get("max_health",data.get("maxHealth",100)))
    armor = ratio(state.get("armor",data.get("armor",0)),data.get("maxArmor",100))
    # Clip of the weapon in hand. Knives and grenades have no clip: treat them as full.
    ammo, reloading = 1., False
    for weapon in section(player,"weapons").values():
        if isinstance(weapon,dict) and weapon.get("state") in ("active","reloading") and "ammo_clip_max" in weapon:
            ammo, reloading = ratio(weapon.get("ammo_clip",0),weapon["ammo_clip_max"]), weapon["state"]=="reloading"
    # Observers get the countdown, players only the fact that the bomb is planted.
    planted = (game_round.get("bomb")=="planted" or bomb.get("state") in ("planted","defusing")
               or countdown.get("phase")=="bomb")
    seconds = bomb.get("countdown") if bomb.get("state") in ("planted","defusing") else (
        countdown.get("phase_ends_in") if countdown.get("phase")=="bomb" else None)
    try:
        seconds = min(float(BOMB_SECONDS),max(0.,float(seconds))) if seconds is not None else None
    except (TypeError,ValueError,OverflowError):
        seconds = None
    outcome = game_round.get("bomb") if game_round.get("bomb") in ("defused","exploded") else ""
    def count(name):
        value = state.get(name,0)
        return min(5,max(0,value)) if type(value) is int else 0
    kills = count("round_kills")
    # A dead player's packets carry the player being watched, under that player's id.
    own, shown = section(data,"provider").get("steamid"), player.get("steamid")
    watching = isinstance(own,str) and isinstance(shown,str) and own != shown
    dead = player.get("activity")=="playing" and (watching or health <= 0)
    team, winner = player.get("team"), game_round.get("win_team")
    result = 0 if game_round.get("phase")!="over" or not isinstance(team,str) or not isinstance(winner,str) else (
        1 if team==winner else -1)
    return {"game.health":health,"game.armor":armor,"game.ammo":ammo,
            "game.flashed":ratio(state.get("flashed",0),255),"game.burning":ratio(state.get("burning",0),255),
            "game.planted":planted,"game.countdown":seconds,"game.bomb_result":outcome,"game.result":result,
            "game.t":team=="T","game.ct":team=="CT","game.smoked":ratio(state.get("smoked",0),255),
            "game.kills":kills,"game.headshots":min(kills,count("round_killhs")),"game.dead":dead,
            "game.reloading":reloading,"game.buy":game_round.get("phase")=="freezetime","game.kit":"defusekit" in state}
