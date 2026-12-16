"""The wheel as a TV volume knob through Flingport (https://github.com/orfixe/flingport), a TV remote for the desktop.

Flingport listens on 127.0.0.1 only (ports 47613…47622) for its browser extension and local tools:
GET /v1/status, POST /v1/action with the header X-Fling: 1. Nothing leaves this computer from here.
"""
import json
import time
import urllib.error
import urllib.request

PORTS = range(47613, 47623)
STEP = 4            # per click of the wheel, in percent
FRESH = 3           # seconds a remembered level stays trusted without asking Flingport again
ABSENT = "Flingport не отвечает. Запусти Flingport: колесо управляет громкостью ТВ через него."


def request(port, path, body=None, timeout=.8):
    data = None if body is None else json.dumps(body).encode()
    call = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data,
                                  headers={"Content-Type": "application/json", "X-Fling": "1"})
    # No proxy: a system proxy must never see or answer a request meant for this computer.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(call, timeout=timeout) as reply:
        return json.loads(reply.read(65536))


class TvVolume:
    def __init__(self, request=request, clock=time.monotonic):
        self.request, self.clock = request, clock
        self.port = self.level = None
        self.keys = False       # the TV is paired as a remote: Flingport wants volume keys, not a level
        self.at = 0

    def status(self):
        for port in ([self.port] if self.port else []) + [port for port in PORTS if port != self.port]:
            try:
                state = self.request(port, "/v1/status")
            except (OSError, ValueError):
                continue
            if isinstance(state, dict) and state.get("app") == "fling":
                self.port = port
                return state
        self.port = None
        raise ValueError(ABSENT)

    def act(self, body):
        try:
            reply = self.request(self.port, "/v1/action", body)
        except (OSError, ValueError) as error:
            self.port = self.level = None
            raise ValueError(ABSENT) from error
        if isinstance(reply, dict) and reply.get("ok") is False:
            raise ValueError("Flingport: " + str(reply.get("error") or "команда не принята")[:120])

    def turn(self, direction):
        """One click of the wheel. Returns the hint text and the level from 0 to 1, or None when it is unknown."""
        now = self.clock()
        if self.port is None or self.level is None and not self.keys or now - self.at > FRESH:
            state = self.status()
            if not state.get("device"):
                raise ValueError("В Flingport не выбран телевизор.")
            self.keys = state.get("cast_volume") is False
            level = state.get("volume")
            self.level = max(0, min(100, level)) if type(level) is int else None
        self.at = now
        if not direction:
            self.act({"action": "play_pause"})
            return "ТВ · пуск / пауза", None
        if self.keys or self.level is None:
            self.act({"action": "key", "key": "vol_up" if direction > 0 else "vol_down"})
            return "ТВ · громче" if direction > 0 else "ТВ · тише", None
        self.level = max(0, min(100, self.level + STEP * direction))
        self.act({"action": "volume", "level": self.level})
        return f"ТВ · громкость {self.level}%", self.level / 100
