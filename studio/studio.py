#!/usr/bin/env python3
"""Run the KD98 Studio editor and its Windows HID service."""

import argparse
from base64 import b64decode, b64encode
from collections import deque
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import secrets
import subprocess
import threading
import time
from urllib.parse import parse_qs, urlsplit
import webbrowser

from engine import KEYS, ROOT, Renderer, Strike, normalize
from audio import Loopback
from catalog import CATALOG
from compositor import active_condition, clamp, linear, srgb
from desktop import DesktopCapture
from effect_schema import BINDINGS, CONDITIONS, LIMITS
from geometry import DEVICE_LAYOUT, LIGHTS, POSITIONS, SMART
from inputs import WindowsState, game_signal
from keys import CODE_TO_KEY
from output import FPS as USB_FPS, MIN_FPS as MIN_USB_FPS, UsbOutput
from rawinput import KeyboardInput
from scene_format import LEGACY_PRESET_IDS, PRESET_VERSION, export_pack, import_pack, library_from_profile, parse_scene, template
from tray import Tray


class Studio:
    def __init__(self, profile):
        self.profile = profile
        self.condition = threading.Condition()
        self.token = secrets.token_urlsafe(32)
        self.closed = False
        self.rules = []
        self.game_token = secrets.token_urlsafe(24)
        self.profile_needs_save = False
        self.projects, self.active, self.manual_usb_fps = self.read_profile()
        self.manual_active = self.active
        self.scene = self.projects[self.active]
        self.renderer = Renderer(self.scene)
        self.position = 0.0
        self.clock_origin = time.monotonic()
        self.playing = True
        self.loop = True
        self.strikes = deque(maxlen=32)
        self.recent = deque(maxlen=600)
        self.heat = {}
        self.held = {}
        self.released = deque(maxlen=16)
        self.toggled = set()
        self.previous_key = None
        self.native = WindowsState()
        self.signals = {}
        self.media = {}
        self.shaders = {}
        self.tray = None
        self.shader_runs = {}
        self.audio = Loopback(lambda data: self.set_signals({**data,"audio.at":time.monotonic()}))
        self.desktop = DesktopCapture(self.set_desktop_frame)
        self.lookback = None
        self.transient = False
        self.rgb = None
        self.dim = False
        self.zone_level = {"keys": 1.}
        self.revision = 0
        self.colors = None
        self.output_state = "idle"
        self.output_detail = ""
        self.raw = KeyboardInput(lambda key: self.press(key, True),self.release)
        self.raw_on = False
        self.output_guard = threading.Lock()
        self.output = UsbOutput(self.frame, self.set_status, fps=self.manual_usb_fps)
        self.worker = threading.Thread(target=self.animate, name="KD98 compositor", daemon=True)
        self.worker.start()

    def read_profile(self):
        if not self.profile.exists():
            self.profile_needs_save = True
            scenes = library_from_profile(None)
            active = next(iter(scenes))
            return scenes, active, scenes[active].get("usbFps", USB_FPS)
        try:
            data = json.loads(self.profile.read_text(encoding="utf-8"))
            self.rules = data.get("rules",[]) if isinstance(data.get("rules"), list) else []
            if isinstance(data.get("gameToken"),str):
                self.game_token = data["gameToken"]
            scenes = library_from_profile(data)
            if not scenes:
                raise ValueError("Empty profile")
            self.profile_needs_save = data.get("presetVersion") != PRESET_VERSION
            if self.profile_needs_save and data.get("presetVersion") not in (5,6):
                self.rules = [
                    rule for rule in self.rules
                    if not isinstance(rule, dict) or rule.get("scene") not in LEGACY_PRESET_IDS
                ]
            saved_active = data.get("active")
            active = saved_active if saved_active in scenes else next(iter(scenes))
            preset_fps = scenes[active].get("usbFps", USB_FPS)
            fps = data.get("usbFps") if active == saved_active else preset_fps
            if type(fps) is not int or not MIN_USB_FPS <= fps <= USB_FPS:
                fps = preset_fps
            return scenes, active, fps
        except (ValueError, KeyError, TypeError) as error:
            raise RuntimeError(f"Повреждён профиль {self.profile.name}: {error}") from error

    def save(self, *, usb_fps=None):
        temporary = self.profile.with_suffix(".tmp")
        with temporary.open("w", encoding="utf-8") as destination:
            json.dump({"presetVersion": PRESET_VERSION, "active": self.manual_active, "scenes": list(self.projects.values()),
                       "usbFps": self.manual_usb_fps if usb_fps is None else usb_fps,
                       "rules":self.rules,"gameToken":self.game_token},
                      destination, ensure_ascii=False)
        os.replace(temporary, self.profile)

    def update(self, raw, *, apply_preset=False):
        scene = normalize(raw)
        with self.condition:
            previous = self.projects.get(scene["id"])
            previous_active = self.manual_active
            preset_fps = scene.get("usbFps") if apply_preset or previous_active != scene["id"] else None
            self.projects[scene["id"]] = scene
            self.manual_active = scene["id"]
            try:
                self.save(usb_fps=preset_fps)
            except OSError:
                if previous is None:
                    self.projects.pop(scene["id"])
                else:
                    self.projects[scene["id"]] = previous
                self.manual_active = previous_active
                raise
            if preset_fps is not None:
                self.manual_usb_fps = preset_fps
            self.activate(scene)
        return scene

    def activate(self, scene, transient=False):
        next_renderer = Renderer(scene)
        if self.active == scene["id"]:
            for key,new in next_renderer.by_id.items():
                old=self.renderer.by_id.get(key)
                if old and old.kind==new.kind and old.data.get("clock")==new.data.get("clock"):
                    new.clock_sample=old.clock_sample
                    new.simulation=old.simulation
        for key in tuple(self.shader_runs):
            old,new = self.renderer.by_id.get(key),next_renderer.by_id.get(key)
            if self.active != scene["id"] or not old or not new or new.kind!="custom_shader" or (
                    new.data.get("shader_language"),new.data.get("shader")) != (
                    old.data.get("shader_language"),old.data.get("shader")):
                self.shader_runs.pop(key,None)
                self.shaders.pop(key,None)
        if self.active != scene["id"]:
            duration = scene["settings"]["crossfade"] / 1000
            self.lookback = (time.monotonic(),duration,self.rgb) if self.rgb and duration and scene["colorMode"]=="smooth" else None
            self.position = 0.
            self.strikes.clear()
        else:
            self.position = min(scene["duration"],self.position*scene["duration"]/self.scene["duration"])
        self.active = scene["id"]
        self.scene = scene
        self.renderer = next_renderer
        self.transient = transient
        if not transient:
            fps = (self.manual_usb_fps if self.active == self.manual_active else
                   scene.get("usbFps", self.manual_usb_fps))
            if fps != self.output.fps:
                self.output.set_fps(fps)

    def set_signals(self,data):
        with self.condition:
            self.signals.update(data)

    def set_desktop_frame(self, frame):
        with self.condition:
            if frame is None:
                self.signals.pop("screen.frame",None)
            else:
                self.signals["screen.frame"] = tuple(tuple(linear(ch/255) for ch in tint) for tint in frame)

    def tray_command(self,command):
        with self.condition:
            if command=="pause":
                self.playing=not self.playing
            elif command=="cinema":
                self.dim=not self.dim
            elif command in ("next","previous"):
                options=list(self.projects)
                index=options.index(self.manual_active)
                self.select(options[(index+(1 if command=="next" else -1))%len(options)])
            elif command in ("brighter", "dimmer"):
                step = .1 if command == "brighter" else -.1
                self.zone_level["keys"] = clamp(self.zone_level["keys"] + step)

    def set_rules(self,rules):
        if not isinstance(rules,list) or len(rules)>30 or any(
                not isinstance(rule,dict) or rule.get("scene") not in self.projects or
                not isinstance(rule.get("when"),list) or not rule["when"] or any(
                    not isinstance(item,dict) or item.get("kind") not in CONDITIONS for item in rule["when"]) for rule in rules):
            raise ValueError("Каждому правилу нужны scene и непустой список условий when.")
        with self.condition:
            before = self.rules
            self.rules = rules
            try:
                self.save()
            except OSError:
                self.rules = before
                raise

    def media_frame(self,data):
        name = data.get("kind")
        if name not in ("media","screen","shader"):
            raise ValueError("Неизвестный источник изображения.")
        with self.condition:
            target = self.media if name=="media" else self.shaders if name=="shader" else self.signals
            field = str(data.get("id","")) if name!="screen" else "screen.frame"
            if name=="shader":
                layer = self.renderer.by_id.get(field)
                if not layer or layer.kind!="custom_shader" or layer.data.get("shader_language")!="js" or data.get("scene",self.active)!=self.active:
                    return
                run = data.get("run")
                if data.get("start") is True:
                    if not isinstance(run,str) or not 1<=len(run)<=64 or data.get("source")!=layer.data.get("shader"):
                        raise ValueError("Шейдер слоя изменился.")
                    self.shader_runs[field] = run
                    return
                if self.shader_runs.get(field)!=run:
                    return
            if data.get("rgb") is None:
                target.pop(field,None)
                if name=="shader":
                    self.shader_runs.pop(field,None)
                return
            rgb = b64decode(data["rgb"],validate=True)
            stride = 4 if name=="shader" else 3
            if len(rgb)!=stride*len(LIGHTS) or len(field)>96 or (len(target)>=64 and field not in target):
                raise ValueError("Неверный медиакаркас.")
            values = tuple(tuple(linear(channel/255) for channel in rgb[i:i+3]) for i in range(0,len(rgb),stride))
            target[field] = ((tuple(zip(values,(alpha/255 for alpha in rgb[3::4]))),time.monotonic())
                             if name=="shader" else values)
            if name=="shader":
                self.shader_runs[field] = run

    def select(self, scene_id):
        with self.condition:
            scene = self.projects.get(scene_id)
            if scene is None:
                raise ValueError("Сцена не найдена.")
            return self.update(scene, apply_preset=True)

    def remove(self, scene_id):
        with self.condition:
            if len(self.projects) < 2 or scene_id not in self.projects:
                raise ValueError("В библиотеке должна остаться хотя бы одна сцена.")
            old = self.projects.copy()
            self.projects.pop(scene_id)
            try:
                active = next(iter(self.projects)) if scene_id == self.manual_active else self.manual_active
                return self.update(self.projects[active])
            except OSError:
                self.projects = old
                raise

    def transport(self, command):
        with self.condition:
            if type(command.get("play")) is bool:
                self.playing = command["play"]
                if self.playing and self.position >= self.scene["duration"]:
                    self.position = 0
            if type(command.get("loop")) is bool:
                self.loop = command["loop"]
            if type(command.get("at")) in (float, int) and math.isfinite(command["at"]):
                self.position = max(0, min(self.scene["duration"], command["at"]))

    def press(self, key, held=False):
        if type(key) is int and 0 <= key < len(KEYS):
            with self.condition:
                now = time.monotonic()
                if self.recent:
                    self.previous_key = self.recent[-1].key
                strike = Strike(key,now)
                self.strikes.append(strike)
                self.recent.append(strike)
                if held:
                    self.held[key] = now
                count,last = self.heat.get(key,(0.,now))
                self.heat[key] = (min(20.,count*2**(-(now-last)/14)+1),now)
                self.toggled.symmetric_difference_update((key,))

    def release(self,key):
        if type(key) is int:
            with self.condition:
                start = self.held.pop(key,None)
                if start is not None:
                    now=time.monotonic()
                    self.released.append((key,now,now-start))

    def usb(self, enabled):
        with self.output_guard:
            if enabled and not self.raw_on:
                self.raw.start()
                self.raw_on = True
            self.output.enable(enabled)
            if not enabled:
                self.stop_raw()

    def stop_raw(self):
        if self.raw_on:
            self.raw.stop()
            self.raw_on = False
            with self.condition:
                self.held.clear()

    def set_status(self, state, detail):
        with self.condition:
            self.output_state = state
            self.output_detail = detail

    def set_usb_fps(self, fps):
        if type(fps) is not int or not MIN_USB_FPS <= fps <= USB_FPS:
            raise ValueError(f"Лимит USB должен быть целым числом от {MIN_USB_FPS} до {USB_FPS} FPS.")
        with self.condition:
            if self.manual_usb_fps != fps or self.output.fps != fps:
                self.save(usb_fps=fps)
                self.manual_usb_fps = fps
                self.output.set_fps(fps)

    def frame(self):
        with self.condition:
            return self.colors

    def metadata(self):
        with self.condition:
            return {"token": self.token, "scene": self.scene, "active": self.active,
                    "library": [{"id": scene["id"], "name": scene["name"], "layers": len(scene["layers"]),
                                 "tags":scene["tags"],"favorite":scene["favorite"],
                                 "palette":list(dict.fromkeys(color for l in scene["layers"] for color in ([stop["color"] for stop in l.get("palette", [])] or ([l["color"]] if l["kind"] == "solid" else [l["color"], l["color2"]]))))[:5]}
                                for scene in self.projects.values()],
                    "keys": KEYS,
                    "lights":LIGHTS,"positions":POSITIONS,"groups":SMART,"catalog":CATALOG,
                    "bindings":BINDINGS,"limits":LIMITS,"conditions":CONDITIONS,"rules":self.rules,
                    "device":DEVICE_LAYOUT["device"], "usbFps":self.output.fps,
                    "tray":bool(self.tray and self.tray.available),
                    "gameToken":self.game_token,"playing": self.playing, "loop": self.loop}

    def animate(self):
        previous = render_at = time.monotonic()
        sample_at = report_at = 0.
        timings = deque(maxlen=60)
        system = {}
        diagnostic = {}
        while not self.closed:
            now = time.monotonic()
            if now-sample_at >= .33:
                system = self.native.collect()
                sample_at = now
            with self.condition:
                state = {**system,**self.signals}
                if now-state.get("game.at",0)>8:
                    state.update({"game.health":0,"game.armor":0,"game.bomb":0})
                if now-state.get("audio.at",0)>.25:
                    state = {k:v for k,v in state.items() if not k.startswith("audio.")}
                if not self.transient:
                    candidate = next((rule["scene"] for rule in self.rules if rule["scene"] in self.projects and
                                      all(active_condition(item,state) for item in rule["when"])),self.manual_active)
                    if candidate != self.active:
                        self.activate(self.projects[candidate])
                if self.playing:
                    self.position += (now - previous) * 1000
                    if self.position >= self.scene["duration"]:
                        self.position = self.position % self.scene["duration"] if self.loop else self.scene["duration"]
                        self.playing = self.loop
                while self.strikes and now - self.strikes[0].at > 3:
                    self.strikes.popleft()
                while self.recent and now-self.recent[0].at>12:
                    self.recent.popleft()
                while self.released and now-self.released[0][1]>3:
                    self.released.popleft()
                state.update({"typing.wpm": min(1,len(self.recent)/120), "toggled": frozenset(self.toggled),
                              "elapsed_ms":max(0,(now-self.clock_origin)*1000),
                              "previous_key":self.previous_key,"held":self.held.copy(),
                              "released":tuple(self.released),
                              "typing.combo":sum(now-s.at<.65 for s in self.strikes),
                              "heat":{index:n*2**(-(now-at)/14) for index,(n,at) in self.heat.items()},
                              "media.frames":self.media.copy(),"brightness":0. if self.dim else 1.,
                              "shader.frames":{key:frame for key,(frame,at) in self.shaders.items()},
                              "zone_level":self.zone_level.copy()})
                position = self.position
                scene_id = self.active
                renderer = self.renderer
                strikes = tuple(self.strikes)
                lookback = self.lookback
            start_cpu = time.thread_time()
            colors = renderer.render(position, strikes, now,state)
            clean = renderer.clean_frame
            if lookback:
                since,duration,old = lookback
                fraction = clamp((now-since)/duration)
                fraction *= fraction*(3-2*fraction)
                if fraction<1:
                    def crossfade(frame):
                        return bytes(round(srgb(linear(a/255)*(1-fraction)+linear(b/255)*fraction)*255)
                                     for a,b in zip(old,frame))
                    colors,clean = crossfade(colors),crossfade(clean)
            timings.append((now,time.thread_time()-start_cpu))
            if now-report_at >= .4:
                sent = list(self.output.sent)
                last = [entry for entry in sent if now-entry[0]<=1.]
                span = max(.001, now-timings[0][0])
                diagnostic = {"fps":round((len(timings)-1)/span,1),"hid":len(last),
                              "cpu":round(sum(item[1] for item in timings)/span*100,1),
                              "reports": [{"sequence":sequence,"bytes":size} for _,sequence,size in sent[-8:]],
                              "audio":self.audio.status,"desktop":self.desktop.status}
                report_at = now
            with self.condition:
                if renderer is self.renderer:
                    self.rgb = colors
                    changed = clean != self.colors
                    self.colors = clean
                    if self.output.requested and changed:
                        self.output.notify_frame()
                    self.snapshot = {"scene": scene_id, "at": round(position), "play": self.playing,
                                     "usb": self.output_state, "detail": self.output_detail, "raw": self.raw_on,
                                     "output": self.output.requested, "usbFps": self.output.fps,
                                     "tray":bool(self.tray and self.tray.available),
                                     "rgb": b64encode(colors).decode("ascii"),"audio":state.get("audio.bands",[]),
                                     "sourceTimes":renderer.source_times,
                                     "signals":{key:state.get(key,0) for key in ("audio.bass","audio.mid","audio.high","audio.volume",
                                                                                 "typing.wpm","game.health","sys.cpu_load","sys.battery")},
                                     "diagnostic":diagnostic}
                    self.revision += 1
                    self.condition.notify_all()
            previous = now
            render_fps = max(60, self.output.fps) if self.output.requested else 60
            render_interval = 1 / render_fps
            render_at += render_interval
            if render_at <= now:
                render_at = now + render_interval
            time.sleep(max(0, render_at - time.monotonic()))

    def close(self):
        self.output.close()
        self.stop_raw()
        self.closed = True
        with self.condition:
            self.condition.notify_all()
        self.worker.join(1)
        self.audio.enable(False)
        self.desktop.enable(False)


ASSETS = {"/": ("index.html", "text/html"), "/style.css": ("style.css", "text/css"),
          "/editor.js": ("editor.js", "application/javascript"), "/pro.js": ("pro.js", "application/javascript"),
          "/shader-worker.js": ("shader-worker.js", "application/javascript"),
          "/logo.svg": ("logo.svg", "image/svg+xml"), "/kd98-studio.ico": ("kd98-studio.ico", "image/x-icon"),
          "/device_layout.json": ("../device_layout.json", "application/json")}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_headers(self, content_type, worker=False):
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        policy = ("default-src 'none'; script-src 'unsafe-eval'; connect-src 'none'; worker-src 'none'"
                  if worker else "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                  "img-src 'self' data: blob:; media-src 'self' blob:; frame-ancestors 'none'")
        self.send_header("Content-Security-Policy", policy)

    def respond(self, status, data, download=None):
        body = json.dumps(data, ensure_ascii=False, indent=2 if download else None).encode()
        self.send_response(status)
        self.send_headers("application/json")
        if download:
            self.send_header("Content-Disposition", f'attachment; filename="{download}"')
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def valid_host(self):
        return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

    def do_GET(self):
        path = urlsplit(self.path)
        app = self.server.studio
        if not self.valid_host():
            return self.respond(403, {"error": "Недопустимый адрес."})
        if path.path == "/api/state":
            return self.respond(200, app.metadata())
        if path.path == "/api/template":
            return self.respond(200, template(), download="KD98-Studio-effect-template.json")
        if path.path == "/api/preview":
            scene_id = parse_qs(path.query).get("id",[""])[0]
            with app.condition:
                scene = app.projects.get(scene_id)
            if scene is None:
                return self.respond(404,{"error":"Сцена не найдена."})
            renderer = Renderer(scene)
            now = time.monotonic()
            example = CODE_TO_KEY["KeyG"]
            frames = [b64encode(renderer.render(scene["duration"]*i/9,
                       (Strike(example,now-(i-3)*.105),) if i>=3 else (),now)).decode("ascii") for i in range(9)]
            return self.respond(200,{"frames":frames})
        if path.path == "/api/pack":
            if parse_qs(path.query).get("token") != [app.token]:
                return self.respond(403, {"error": "Сессия завершена."})
            with app.condition:
                archive = export_pack(app.projects.values())
            self.send_response(200)
            self.send_header("Content-Type","application/zip")
            self.send_header("Content-Disposition",'attachment; filename="KD98-Studio.rgbpack"')
            self.send_header("Content-Length",str(len(archive)))
            self.end_headers()
            self.wfile.write(archive)
            return
        if path.path == "/api/events":
            if parse_qs(path.query).get("token") != [app.token]:
                return self.respond(403, {"error": "Сессия завершена."})
            return self.events(app)
        if path.path not in ASSETS:
            return self.respond(404, {"error": "Файл не найден."})
        filename, content_type = ASSETS[path.path]
        body = (ROOT / "web" / filename).read_bytes()
        self.send_response(200)
        self.send_headers(content_type,worker=path.path=="/shader-worker.js")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def events(self, app):
        self.send_response(200)
        self.send_headers("text/event-stream")
        self.end_headers()
        last = 0
        try:
            while not app.closed:
                with app.condition:
                    app.condition.wait_for(lambda: app.revision > last or app.closed, timeout=10)
                    if app.closed:
                        return
                    last = app.revision
                    snapshot = app.snapshot
                self.wfile.write(b"data:" + json.dumps(snapshot, separators=(",", ":")).encode() + b"\n\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionError, OSError):
            pass

    def do_POST(self):
        app = self.server.studio
        path = urlsplit(self.path)
        is_gsi = path.path == "/gsi"
        header_token = self.headers.get("X-KD98-Token") or self.headers.get("X-Akko-Token")
        if not self.valid_host() or (not is_gsi and header_token != app.token):
            return self.respond(403, {"error": "Сессия завершена."})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 1 <= length <= 8_000_000:
                raise ValueError("Неверный размер запроса.")
            body = self.rfile.read(length)
            if path.path == "/api/import-pack":
                scenes = import_pack(body)
                with app.condition:
                    previous,active = app.projects.copy(),app.manual_active
                    app.projects.update((scene["id"],scene) for scene in scenes)
                    app.manual_active = scenes[0]["id"]
                    preset_fps = scenes[0].get("usbFps")
                    try:
                        app.save(usb_fps=preset_fps)
                    except OSError:
                        app.projects,app.manual_active = previous,active
                        raise
                    if preset_fps is not None:
                        app.manual_usb_fps = preset_fps
                    app.activate(scenes[0])
                return self.respond(200,app.metadata())
            data = json.loads(body)
            if not isinstance(data, dict):
                raise ValueError("Ожидался JSON-объект.")
            if is_gsi:
                auth = data.get("auth",{})
                key = auth.get("token") if isinstance(auth,dict) else None
                key = key or header_token or ""
                if not isinstance(key,str) or not key.isascii() or not secrets.compare_digest(key,app.game_token):
                    return self.respond(403,{"error":"Неверный ключ GSI."})
                now = time.monotonic()
                values = game_signal(data,clamp)
                with app.condition:
                    if now-app.signals.get("game.at",0)<8 and values["game.health"]<app.signals.get("game.health",0):
                        app.signals["game.damage_at"]=now
                    app.signals.update({**values,"game.at":now})
                return self.respond(200,{"ok":True})
            path = path.path
            if path == "/api/scene":
                app.update(data)
            elif path == "/api/import":
                app.update(parse_scene(data))
            elif path == "/api/select":
                app.select(data.get("id"))
            elif path == "/api/delete":
                app.remove(data.get("id"))
            elif path == "/api/transport":
                app.transport(data)
                return self.respond(200, {"ok": True})
            elif path == "/api/press":
                key = data.get("key", CODE_TO_KEY.get(data.get("code")))
                if data.get("release") is True:
                    app.release(key)
                else:
                    app.press(key,data.get("held") is True)
                return self.respond(200, {"ok": True})
            elif path == "/api/audio":
                app.audio.enable(data.get("on") is True)
                return self.respond(200,{"ok":True})
            elif path == "/api/media":
                app.media_frame(data)
                return self.respond(200,{"ok":True})
            elif path == "/api/desktop":
                monitor = data.get("monitor",0)
                if type(monitor) is not int or not 0<=monitor<16:
                    raise ValueError("Номер монитора вне диапазона.")
                app.desktop.enable(data.get("on") is True,monitor)
                app.set_desktop_frame(None)
                return self.respond(200,{"ok":True})
            elif path == "/api/rules":
                app.set_rules(data.get("rules"))
            elif path == "/api/compare":
                with app.condition:
                    scene = app.projects[app.manual_active]
                    if data.get("scene") is not None:
                        scene = normalize(dict(data["scene"],id=scene["id"]))
                    app.activate(scene,transient=data.get("scene") is not None)
                return self.respond(200,{"ok":True})
            elif path == "/api/usb":
                app.usb(data.get("on") is True)
                return self.respond(200, {"ok": True})
            elif path == "/api/usb-fps":
                app.set_usb_fps(data.get("fps"))
                return self.respond(200, {"usbFps": app.output.fps})
            elif path == "/api/tray":
                if not app.tray:
                    raise ValueError("Трей запущен только в режиме приложения.")
                app.tray.hide_editor(data.get("marker"))
                return self.respond(200,{"ok":True})
            elif path == "/api/quit":
                self.respond(200, {"ok": True})
                threading.Thread(target=self.server.shutdown, daemon=True).start()
                return
            else:
                return self.respond(404, {"error": "Операция не найдена."})
        except (ValueError, RuntimeError, TypeError, OSError) as error:
            return self.respond(400, {"error": str(error)})
        self.respond(200, app.metadata())


def browser(url):
    locations = (
        Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "Google/Chrome/Application/chrome.exe",
        Path(os.environ.get("PROGRAMFILES(X86)", "C:/Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe",
    )
    for executable in locations:
        if executable.is_file():
            subprocess.Popen([str(executable), f"--app={url}"], creationflags=subprocess.CREATE_NO_WINDOW)
            return
    webbrowser.open(url)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--tray", action="store_true",help="Start with only the notification icon")
    parser.add_argument("--port", type=int, default=29398)
    parser.add_argument("--profile", type=Path, default=ROOT / "profile-kd98.json")
    args = parser.parse_args()
    if args.tray and args.no_browser:
        parser.error("--tray and --no-browser are mutually exclusive")
    app = Studio(args.profile)
    try:
        with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
            if app.profile_needs_save:
                with app.condition:
                    app.save()
            server.studio = app
            url = f"http://127.0.0.1:{server.server_port}/"
            print(f"KD98 Studio — {url}", flush=True)
            def dispatch(command):
                if command=="open":
                    if not tray.restore_editor():
                        browser(url)
                elif command=="quit":
                    threading.Thread(target=server.shutdown,daemon=True).start()
                else:
                    app.tray_command(command)
            tray = Tray(dispatch)
            app.tray = tray
            if not args.no_browser:
                tray.start()
                if not args.tray:
                    threading.Thread(target=partial(browser, url), daemon=True).start()
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                tray.close()
    finally:
        app.close()


if __name__ == "__main__":
    main()
