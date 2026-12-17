"""Linear RGB compositor and its discrete, exact-color rendering mode."""

import ast
from bisect import bisect_right
import colorsys
from functools import lru_cache
from math import atan2, cos, degrees, hypot, radians, sin, tau

from catalog import ADJUSTMENTS, FREE_RUNNING, REACTIVE
from effects import GridSimulation, background, clamp, noise, reactive, triangle, wave
from geometry import HEIGHT, KEYS, LIGHTS, NEIGHBORS, POSITIONS, RIGHT, LEFT, TOP, WIDTH, SCOPES, DISTANCE, SMART

BLACK = (0.,0.,0.)
TRANSPARENT = (BLACK, 0.)
SPECTRUM = ("#FF0000", "#FF8000", "#FFFF00", "#00FF00", "#00FFFF", "#0000FF", "#FF00FF")
LUMA = (.2126,.7152,.0722)
F_ROW = {key: index for index,key in enumerate(sorted(SMART["f_row"]))}
CODES = {key["code"]: key["index"] for key in KEYS}
DIGITS = {CODES[f"Digit{(n+1)%10}"]: n for n in range(10)}       # 1 2 … 9 0: health in tenths
NUM_DIGITS = {CODES[f"Numpad{n}"]: n for n in range(1,10)}        # three keys per ten seconds of the bomb
NUM_ZERO, RELOAD, USE, BUY = CODES["Numpad0"], CODES["KeyR"], CODES["KeyE"], CODES["KeyB"]
NUMPAD = {index for code,index in CODES.items() if code.startswith("Num")}
KILLS = {CODES[code]: n for n,code in enumerate(("KeyZ","KeyX","KeyC","KeyV","KeyB"))}  # kills of the round
BOMB_SECONDS = 40


def game_hud(key, state, now, tint):
    """One key of the game layer: (colour or None, strength).

    Health fills 1…0 in the layer's gradient and blinks when low, armour fills
    F1…F12, R blinks red as a reload reminder. A planted bomb is counted on the numpad:
    0 blinks, 1…9 light up one by one (a row is ten seconds), the last ten
    seconds blink and the last five alternate with white. Z X C V B count the
    kills of the round, headshots first in gold; B is green in freeze time and
    E while a bomb is planted and the player carries a defuse kit. Being
    flashed, a hit, the plant, the explosion or the defuse and the end of a
    round take the whole keyboard for a moment, smoke greys it. A dead
    player's keyboard is grey and keeps only the bomb.
    """
    get = state.get
    red, green = from_hex("#FF2A1F"), from_hex("#35D07F")
    dead = bool(get("game.dead"))
    flashed = get("game.flashed",0)
    if flashed > .05 and not dead:
        return from_hex("#FFFFFF"), flashed
    # The end of the bomb takes the whole keyboard for two seconds: red for the explosion, blue for
    # the defuse. The round result waits for it.
    ended = now-get("game.bomb_end_at",-100.)
    if get("game.bomb_result") and 0 <= ended < 2:
        return (red if get("game.bomb_result") == "exploded" else from_hex("#4DA3FF")), 1-(ended/2)**2
    result_age = now-max(get("game.result_at",-100.),get("game.bomb_end_at",-100.)+2)
    if get("game.result") and 0 <= result_age < 3:
        return (green if get("game.result") > 0 else red), .25+.45*(.5+.5*cos(result_age*tau*1.5))
    # The plant itself is a short red pulse over everything: the numpad alone is easy to miss.
    planted = get("game.bomb_at")
    pulse = 1-(now-planted)/.6 if planted is not None and 0 <= now-planted < .6 else 0.
    color, strength = None, 0.
    # After death the packets describe whoever is being watched: none of it is shown.
    health = 0 if dead else get("game.health",0)
    if dead and key not in NUMPAD:
        return (red, pulse) if pulse > .8 else (from_hex("#3A3F46"), .8)
    if dead:
        pass
    elif key in KILLS:
        kills = get("game.kills",0)
        if KILLS[key] < kills:
            # The newest kill flashes white before it takes its colour.
            new = KILLS[key] == kills-1 and 0 <= now-get("game.kill_at",-100.) < .25
            color = from_hex("#FFFFFF") if new else from_hex("#FFC83D") if KILLS[key] < get("game.headshots",0) else green
            strength = 1. if new else .9
        elif key == BUY and get("game.buy"):
            color, strength = green, .6  # freeze time: the buy menu key
    elif key == USE:
        if get("game.kit") and planted is not None:
            color, strength = green, .9  # a planted bomb and a defuse kit in the pocket
    elif key in DIGITS:
        level = clamp(health*10-DIGITS[key])
        if level:
            color, strength = tint(health), level*(1. if health > .25 or now*3%1 < .5 else .35)
    elif key in F_ROW:
        level = clamp(get("game.armor",0)*12-F_ROW[key])
        if level:
            color, strength = from_hex("#4DA3FF"), level
    elif key == RELOAD and health:
        ammo = get("game.ammo",1)
        # A reload reminder that escalates the way the bomb countdown does. It rests while reloading.
        if get("game.reloading"):
            color, strength = from_hex("#E8ECF0"), .45
        elif ammo <= 0:
            color, strength = (red if now*8%1 < .5 else from_hex("#FFFFFF")), 1.
        elif ammo <= .25:
            color, strength = red, 1. if now*4%1 < .5 else .12
        elif ammo <= .5:
            color, strength = red, 1. if now*2%1 < .5 else .1
    if key in NUMPAD:
        left = BOMB_SECONDS-(now-planted) if planted is not None else 0
        if left > 0:
            passed = BOMB_SECONDS-left
            if left <= 5:
                color, strength = (red if now*8%1 < .5 else from_hex("#FFFFFF")), 1.
            elif left <= 10:
                color, strength = red, 1. if now*4%1 < .5 else .12
            elif key == NUM_ZERO:
                color, strength = red, 1. if now*2%1 < .5 else .1
            elif key in NUM_DIGITS:
                fill = clamp(passed/(10/3)-(NUM_DIGITS[key]-1))
                if fill:
                    color, strength = red, 1. if fill >= 1 else .12+.3*fill
    if pulse > strength:
        color, strength = red, pulse
    if dead:
        return (color, strength) if color is not None else (from_hex("#3A3F46"), .8)
    if color is None and get("game.burning",0) > .05:
        color, strength = from_hex("#FF7A1A"), .3 if now*6%1 < .5 else .55
    smoke = get("game.smoked",0)*.6
    if smoke > .05 and smoke > strength:
        color, strength = from_hex("#9AA0A6"), smoke
    hit = now-get("game.damage_at",-100.)
    if 0 <= hit < .22 and 1-hit/.22 > strength:
        color, strength = red, 1-hit/.22
    return color, strength


def srgb(value):
    return 12.92*value if value <= .0031308 else 1.055*value**(1/2.4)-.055


def linear(value):
    return value/12.92 if value <= .04045 else ((value+.055)/1.055)**2.4


@lru_cache(maxsize=4096)
def from_hex(value):
    return tuple(linear(ch/255) for ch in bytes.fromhex(value[1:]))


@lru_cache(maxsize=512)
def oklch(rgb):
    red, green, blue = rgb
    a = (.4122214708*red+.5363325363*green+.0514459929*blue)**(1/3)
    b = (.2119034982*red+.6806995451*green+.1073969566*blue)**(1/3)
    c = (.0883024619*red+.2817188376*green+.6299787005*blue)**(1/3)
    light = .2104542553*a+.793617785*b-.0040720468*c
    x, y = 1.9779984951*a-2.428592205*b+.4505937099*c, .0259040371*a+.7827717662*b-.808675766*c
    return light,hypot(x,y),atan2(y,x)/tau


def from_oklch(light,chroma,hue):
    a,b = chroma*cos(hue*tau),chroma*sin(hue*tau)
    l, m, s = ((light+.3963377774*a+.2158037573*b)**3, (light-.1055613458*a-.0638541728*b)**3,
               (light-.0894841775*a-1.291485548*b)**3)
    return (4.0767416621*l-3.3077115913*m+.2309699292*s, -1.2684380046*l+2.6097574011*m-.3413193965*s,
            -.0041960863*l-.7034186147*m+1.707614701*s)


def lerp(a,b,t):
    return tuple(x+(y-x)*t for x,y in zip(a,b))


def interpolate(first, second, t, space):
    if first == second or t <= 0:
        return first
    if t >= 1:
        return second
    if space == "rgb":
        return lerp(first,second,t)
    if space == "hsv":
        h1,s1,v1 = colorsys.rgb_to_hsv(*map(srgb,first))
        h2,s2,v2 = colorsys.rgb_to_hsv(*map(srgb,second))
        left,right = (v1,s1,h1),(v2,s2,h2)
    else:
        left,right = oklch(first),oklch(second)
    l1,c1,h1 = left
    l2,c2,h2 = right
    if c1 < .0001:
        h1 = h2
    if c2 < .0001:
        h2 = h1
    light,chroma = lerp((l1,c1),(l2,c2),t)
    hue = (h1+((h2-h1+.5)%1-.5)*t)%1
    if space=="hsv":
        return tuple(map(linear,colorsys.hsv_to_rgb(hue,chroma,light)))
    candidate = from_oklch(light,chroma,hue)
    if any(channel < 0 or channel > 1 for channel in candidate):
        for _ in range(8):
            chroma *= .88
            candidate = from_oklch(light,chroma,hue)
            if all(0 <= channel <= 1 for channel in candidate):
                break
    return tuple(map(clamp,candidate))


def ease(t, curve):
    t = clamp(t)
    if curve == "smooth":
        return t*t*(3-2*t)
    if curve == "ease_in":
        return t*t
    if curve == "ease_out":
        return 1-(1-t)**2
    if curve == "elastic":
        return clamp(1-(1-t)**3*cos(tau*2.5*t))
    if curve == "step":
        return float(t>=.5)
    return t


def blend(base, tint, mode):
    if mode in ("hue","color"):
        _,l,s = colorsys.rgb_to_hls(*base)
        h,_,upper = colorsys.rgb_to_hls(*tint)
        return colorsys.hls_to_rgb(h,l,upper if mode=="color" else s)
    if mode=="normal":
        return tint
    operations = {"add": lambda a,b: min(1,a+b), "screen": lambda a,b: a+b-a*b,
                  "min": min, "max": max, "multiply": lambda a,b:a*b, "subtract":lambda a,b:max(0,a-b)}
    return tuple(operations[mode](a,b) for a,b in zip(base,tint))


def merge(top, bottom, mode, weight, exact, palette):
    color, coverage = top
    base, alpha = bottom
    weight = clamp(weight*coverage)
    if exact:
        if weight < .12:
            return bottom
        if mode == "normal" or alpha==0:
            return color, 1.
        value = blend(base,color,mode)
        candidates = (base,color,BLACK,*palette)
        return min(candidates,key=lambda item: sum((a-b)**2 for a,b in zip(value,item))), 1.
    if weight <= 0:
        return bottom
    opacity = alpha*(1-weight)+weight
    value = lerp(color,blend(base,color,mode),alpha)
    return lerp(base,value,weight/opacity), opacity


def active_condition(rule,state):
    kind = rule["kind"]
    value = rule.get("value",True)
    if kind=="idle_sec":
        return state.get(kind,0) >= value if type(value) in (int,float) and not isinstance(value,bool) else False
    if kind=="process":
        return isinstance(value,str) and state.get("process","").casefold()==value.casefold()
    if kind=="time_range":
        start,end,now = rule.get("start",""),rule.get("end",""),state.get("time","")
        if not all(isinstance(item,str) and len(item)==5 and item[2]==":" for item in (start,end,now)):
            return False
        return start<=now<end if start<=end else now>=start or now<end
    return bool(state.get(kind)) == bool(value)


def source_value(source,state,phase,cyclic=True):
    if source=="lfo.sine":
        return wave(phase)
    if source=="lfo.triangle":
        return triangle(phase)
    if source=="lfo.perlin":
        return noise(cos(tau*phase),sin(tau*phase),.4) if cyclic else noise(.4,.4,phase*4)
    return clamp(state.get(source,0))


FUNCTIONS = {"sin":sin, "cos":cos, "abs":abs, "min":min, "max":max, "clamp":clamp,
             "wave":wave, "triangle":triangle, "noise":noise, "hypot":hypot}
# Saved expressions can still use strip_pos, which was always zero on KD98.
SHADER_VARS = {"x", "y", "strip_pos", "t", "bass", "mid", "high", "volume", "wpm", "health", "tau"}


def compile_shader(text):
    try:
        tree = ast.parse(text,mode="eval")
        nodes = list(ast.walk(tree))
        allowed = (ast.Expression,ast.Tuple,ast.Load,ast.BinOp,ast.UnaryOp,ast.Name,ast.Constant,ast.Call,
                   ast.Add,ast.Sub,ast.Mult,ast.Div,ast.Mod,ast.USub,ast.UAdd)
        if not isinstance(tree.body,ast.Tuple) or len(tree.body.elts)!=4 or len(nodes)>80:
            return None
        for node in nodes:
            if not isinstance(node,allowed):
                return None
            if isinstance(node,ast.Constant) and (type(node.value) not in (int,float) or abs(node.value)>10000):
                return None
            if isinstance(node,ast.Name) and node.id not in SHADER_VARS | FUNCTIONS.keys():
                return None
            if isinstance(node,ast.Call) and (not isinstance(node.func,ast.Name) or node.func.id not in FUNCTIONS):
                return None
        return compile(tree,"<rgb shader>","eval")
    except (ValueError, SyntaxError, RecursionError, OverflowError):
        return None


class Layer:
    def __init__(self, data, duration):
        self.data = data
        self.children = [Layer(child,duration) for child in data.get("children",[])]
        self.kind = data["kind"]
        self.simulation = GridSimulation(self.kind) if self.kind in ("game_of_life","snake_ai") else None
        self.clock_sample = None
        self.targets = SCOPES.get(data["scope"], data["targets"])
        self.sources = frozenset(data["sources"])
        rainbow = data["rainbow"] and not data.get("palette")
        default_stops = ([{"pos":i/len(SPECTRUM),"color":color} for i,color in enumerate(SPECTRUM)]
                         + [{"pos":1,"color":SPECTRUM[0]}] if rainbow
                         else [{"pos":0,"color":data["color"]},{"pos":1,"color":data["color2"]}])
        self.palette = tuple((stop["pos"],from_hex(stop["color"])) for stop in data.get("palette",default_stops))
        self.stops = tuple(stop[0] for stop in self.palette)
        self.swatches = tuple(color for _,color in self.palette)
        self.rainbow = rainbow
        self.frames = [{int(key):from_hex(value) for key,value in frame["colors"].items()} for frame in data["frames"]]
        self.times = tuple(frame["at"] for frame in data["frames"])
        self.shader = compile_shader(data["shader"]) if data.get("shader") and data.get("shader_language")!="js" else None
        self.duration = duration

    def color(self,t,exact):
        i = max(0,min(len(self.palette)-2,bisect_right(self.stops,t)-1))
        left,right = self.palette[i:i+2]
        fraction = clamp((t-left[0])/(right[0]-left[0]))
        if exact:
            return left[1] if self.rainbow and t<1 or fraction<.5 else right[1]
        return interpolate(left[1],right[1],fraction,self.data.get("color_space","oklch"))


class Renderer:
    def __init__(self, scene):
        from engine import normalize
        scene = normalize(scene)
        self.duration = scene["duration"]
        self.settings = scene["settings"]
        self.exact = scene["colorMode"] == "exact"
        self.layers = [Layer(item,self.duration) for item in scene["layers"]]
        self.by_id = {}
        def register(items):
            for layer in items:
                self.by_id[layer.data["id"]] = layer
                register(layer.children)
        register(self.layers)
        self.blank = [TRANSPARENT]*len(LIGHTS)
        self.exact_palette = tuple(dict.fromkeys(
            tint for layer in self.by_id.values() if layer.kind not in ADJUSTMENTS
            for tint in (*layer.swatches, *(color for frame in layer.frames for color in frame.values()))))[:256]
        self.quantum = 0
        self.clean_frame = bytes(len(LIGHTS)*3)
        self.source_times = {}

    def render(self, position, strikes, now, state=None):
        state = state or {}
        elapsed = state.get("elapsed_ms",position)
        self.source_times = {}
        mask_cache = {}
        events = tuple(s for s in strikes if type(s.key) is int and 0<=s.key<len(KEYS) and now>=s.at)
        exact = self.exact
        blank = self.blank

        def render_stack(layers, visiting):
            output = blank.copy()
            solo = any(layer.data.get("solo") and layer.data["on"] for layer in layers)
            for compiled in layers:
                layer = compiled.data
                if layer.get("mask_only") or (solo and not layer.get("solo")):
                    continue
                values, opacity = layer_pass(compiled,output,visiting)
                mode = layer["blend"]
                for key in compiled.targets:
                    color,coverage = values[key]
                    if not coverage:
                        continue
                    if mode=="replace":
                        if coverage*opacity >= .12:
                            output[key] = (color if exact else lerp(BLACK,color,opacity)),1.
                    elif compiled.kind in ADJUSTMENTS or compiled.kind in ("reactive_invert","reactive_eraser"):
                        value,old_alpha = output[key]
                        if exact:
                            if coverage*opacity >= .12:
                                discrete = color if compiled.kind in ("adj_mirror","reactive_eraser") else min(
                                    (value,BLACK,*self.exact_palette),key=lambda item:sum((a-b)**2 for a,b in zip(color,item)))
                                output[key] = discrete, float(bool(old_alpha or coverage))
                        else:
                            if compiled.kind in ("adj_blur","adj_mirror"):
                                next_alpha=old_alpha*(1-opacity)+coverage*opacity
                                output[key]=lerp(value,color,opacity),next_alpha
                            else:
                                output[key] = lerp(value,color,coverage*opacity),max(old_alpha,coverage*opacity)
                    else:
                        output[key] = merge((color,coverage),output[key],mode,opacity,exact,compiled.swatches)
            return output

        def layer_pass(compiled,under,visiting):
            layer = compiled.data.copy()
            key = layer["id"]
            if key in visiting or not layer["on"] or not all(active_condition(rule,state) for rule in layer.get("conditions",[])):
                return blank,0.
            cyclic = layer.get("clock","scene") == "scene"
            phase = position/self.duration if cyclic else elapsed/layer["period_ms"]
            for binding in layer.get("bindings",[]):
                t = source_value(binding["source"],state,phase,cyclic)
                layer[binding["param"]] = binding["min"]+(binding["max"]-binding["min"])*t
            trigger = layer["trigger"]
            active = events if trigger in ("all","keys") else tuple(s for s in events if s.key in compiled.sources)
            if trigger in ("audio","system"):
                signal = state.get("audio.bass",0) if trigger=="audio" else state.get(layer.get("metric","caps_lock"),0)
                if isinstance(signal,(int,float)) and signal > layer.get("threshold",.45):
                    from engine import Strike
                    center = min(range(len(KEYS)),key=lambda i: abs(POSITIONS[i][0]-(RIGHT+LEFT)/2)+abs(POSITIONS[i][1]-(TOP+HEIGHT/2)))
                    active = (Strike(center,now-(elapsed%layer["life"])/1000),)
                else:
                    active = ()
            if trigger=="none":
                active = ()
            kind = compiled.kind
            scope = compiled.targets
            if kind == "group":
                values = render_stack(compiled.children, visiting | {key})
                if trigger != "all" and not any(now-s.at < layer["life"]/1000 for s in active):
                    return blank,0.
            elif kind in ADJUSTMENTS:
                values = adjust(kind,under,scope,layer)
            else:
                # Closed trajectories make one or more whole trips; arbitrary generators
                # can retrace a path to close the loop without inventing intermediate RGBs.
                cycles = layer.get("cycles",1)
                if cyclic and any(b["param"]=="speed" for b in layer.get("bindings",())):
                    cycles = max(1,int(layer["speed"]+.5))
                rate = layer["speed"]/layer.get("period_ms",self.duration)
                p = phase*cycles
                if compiled.kind == "strobe":
                    hz = min(5,layer.get("frequency",2.5)*layer["speed"])
                    trips = max(1,min(int(self.duration*.005),int(hz*self.duration/1000+.5)))
                    p,rate = phase*trips,hz/1000
                if not cyclic:
                    previous = compiled.clock_sample
                    if previous is None or elapsed<previous[0]:
                        p = elapsed*rate
                    else:
                        p = previous[1]+(elapsed-previous[0])*rate
                    compiled.clock_sample=(elapsed,p)
                if cyclic:
                    p %= 1.
                    if compiled.kind in FREE_RUNNING:
                        p = triangle(p)
                if layer.get("reverse") and compiled.kind not in ("contour","contour_chase","contour_breathe"):
                    p = -p
                if compiled.kind in ("custom_shader","media_gif"):
                    self.source_times[key] = p
                values = self.sample(compiled,layer,scope,position,p,now,state,active,under)
            opacity = layer["opacity"]/100
            if mask := layer.get("mask"):
                mask_id = mask["layer_id"]
                mask_key = (mask_id,tuple(sorted(visiting | {key})))
                if mask_key not in mask_cache:
                    donor = self.by_id.get(mask_id)
                    mask_cache[mask_key] = layer_pass(donor,blank,visiting | {key}) if donor else (blank,0.)
                source,source_opacity = mask_cache[mask_key]
                values = values.copy()
                for index in scope:
                    color, coverage = values[index]
                    mask_color, mask_alpha = source[index]
                    strength = mask_alpha*source_opacity
                    if mask["mode"].startswith("luma"):
                        strength *= sum(channel*weight for channel,weight in zip(mask_color,LUMA))
                    if mask["mode"].endswith("invert"):
                        strength = 1-strength
                    values[index] = color,coverage*strength
            if kind=="group":
                result = blank.copy()
                for index in scope:
                    result[index] = values[index]
                values = result
            return values,opacity

        composed = render_stack(self.layers,set())
        settings = self.settings
        if settings["calibration"]:
            composed = [(from_hex(settings["calibration"]),1.)]*len(LIGHTS)
        clean, preview = bytearray(),bytearray()
        for index,(color,coverage) in enumerate(composed):
            name = LIGHTS[index]["zone"]
            zone = settings["zones"][name]
            intensity = coverage*zone["brightness"]*settings["brightness"]*state.get("brightness",1)*state.get("zone_level",{}).get(name,1)
            for channel,gain in zip(color,zone["rgb_calibration"]):
                value = clamp(srgb(clamp(channel*intensity*gain)**settings["gamma"]))*255
                rounded = round(value)
                clean.append(rounded)
                if settings["dither"] and not exact and 0 < value < 38.25:
                    floor = int(value)
                    threshold = ((self.quantum*5+index*3+len(preview)%3)%16+.5)/16
                    preview.append(floor+(value-floor>threshold))
                else:
                    preview.append(rounded)
        self.quantum += 1
        self.clean_frame = bytes(clean)
        return bytes(preview)

    def sample(self,compiled,layer,scope,position,p,now,state,events,under):
        kind,exact = compiled.kind,self.exact
        values = self.blank.copy()
        transform = layer.get("transform",{})
        shift_x,shift_y,scale = transform.get("cx",0)/WIDTH,transform.get("cy",0)/HEIGHT,transform.get("scale",1)
        rotation,angle = radians(transform.get("rotation",0)),radians(layer.get("angle",90 if kind in ("rain","snow") else 0))
        dr,di,ar,ai = cos(rotation),sin(rotation),cos(angle),sin(angle)
        curve = layer.get("easing","linear")
        if kind=="frames":
            if not compiled.times:
                return values
            i = bisect_right(compiled.times,position)-1
            j = (i+1)%len(compiled.times)
            start = compiled.times[i]-(self.duration if i==-1 else 0)
            end = compiled.times[j]+(self.duration if compiled.times[j]<=start else 0)
            fraction = ease((position-start)/(end-start),curve) if not exact and layer["interpolation"]!="hold" and len(compiled.times)>1 else 0
            before,after = compiled.frames[i],compiled.frames[j]
            for key in scope:
                first,second = before.get(key),after.get(key)
                if first is not None or second is not None:
                    color = first if second is None else second if first is None else interpolate(first,second,fraction,layer.get("color_space","oklch"))
                    values[key] = color, fraction if first is None else 1-fraction if second is None else 1
            return values

        if compiled.simulation:
            ticks = 45 if kind=="game_of_life" else 90
            sim_phase = (1-abs(p) if layer.get("reverse") and layer["clock"]=="scene" else abs(p))
            compiled.simulation.advance(int(sim_phase*ticks),layer["clock"]=="scene")
            layer["_simulation"] = compiled.simulation

        active = [(event,(now-event.at)*1000/layer["life"]) for event in events[-32:]]
        if kind in REACTIVE and kind not in ("reactive_toggle","reactive_heatmap","reactive_hold_charge","reactive_wpm_meter") and not any(age<1 for _,age in active):
            return values
        for key in scope:
            lx,ly = POSITIONS[key]
            u,v = (lx-LEFT)/WIDTH-.5-shift_x,(ly-TOP)/HEIGHT-.5-shift_y
            x,y = .5+(u*dr+v*di)/scale,.5+(-u*di+v*dr)/scale
            q = .5+(x-.5)*ar+(y-.5)*ai
            color,t,strength = None,0.,0.
            if kind in REACTIVE:
                if kind=="reactive_toggle":
                    strength = float(layer["trigger"]!="none" and key in state.get("toggled",()) and
                                     (layer["trigger"] not in ("pick","custom") or key in compiled.sources))
                elif kind=="reactive_heatmap":
                    count = (state.get("heat",{}).get(key,0.) if layer["trigger"] not in ("pick","custom")
                             or key in compiled.sources else 0.)
                    t = strength = clamp(count/7) if layer["trigger"]!="none" else 0.
                elif kind=="reactive_wpm_meter":
                    t = clamp(x)
                    strength = float(t<=state.get("typing.wpm",0)) if state.get("typing.wpm") and layer["trigger"]!="none" else 0.
                else:
                    held_keys = state.get("held",{})
                    candidates = active
                    crest = 0.
                    if kind=="reactive_hold_charge" and layer["trigger"] in ("all","keys","pick","custom"):
                        from engine import Strike
                        allowed = held_keys.items() if layer["trigger"] in ("all","keys") else ((k,v) for k,v in held_keys.items() if k in compiled.sources)
                        candidates = active + [(Strike(k,start), min(1.5,(now-start)*1000/layer["life"])) for k,start in allowed]
                    for strike,age in candidates:
                        held = strike.key in held_keys
                        if age >= 1 and not (kind=="reactive_hold_charge" and held):
                            continue
                        tint,coverage = reactive(kind,key,strike.key,age,layer,state,held)
                        if not exact and kind!="reactive_hold_charge":
                            coverage *= 1-ease(age,curve)
                        if kind=="reactive_water_sim":
                            crest += coverage
                        if coverage>=strength:
                            t,strength=tint,coverage
                    if kind=="reactive_water_sim":
                        t,strength=clamp(.5+.5*crest),clamp(abs(crest))
                    if kind=="reactive_hold_charge":
                        for origin,released,hold in state.get("released",()):
                            trigger=layer["trigger"]
                            if trigger not in ("all","keys","custom","pick") or (trigger in ("custom","pick") and origin not in compiled.sources):
                                continue
                            fade=min(1.5,hold+.2)
                            age=(now-released)/fade
                            if 0<=age<1:
                                burst=(1-age)*clamp(1-abs(DISTANCE[key][origin]-age*fade*13)/layer["width"])
                                if burst>strength:
                                    t,strength=clamp(hold),burst
                    if kind=="reactive_invert":
                        color = tuple(1-ch for ch in under[key][0])
                    elif kind=="reactive_eraser":
                        color = BLACK
            elif kind.startswith("audio_"):
                bass = state.get("audio.bass",0)
                if kind=="audio_spectrum":
                    bands = state.get("audio.bands",())
                    if bands:
                        t = clamp(x)
                        level = bands[min(len(bands)-1,int(t*len(bands)))]
                        strength = clamp((level-(1-y))*6) if level else 0.
                elif kind=="audio_pulse":
                    t = bass
                    strength = bass
                else:
                    age = now-state.get("audio.peak_at",-100.)
                    strength = clamp(1-abs(hypot(x-.5,y-.5)*2-age*layer["speed"]*2)/(.13*layer["width"])) if 0<=age<1 else 0.
                    t = clamp(age)
            elif kind=="game_state":
                color,strength = game_hud(key,state,now,lambda level: compiled.color(ease(level,curve),exact))
            elif kind in ("screen_ambilight","media_gif"):
                frame = (state.get("screen.frame",()) if kind=="screen_ambilight"
                         else state.get("media.frames",{}).get(layer.get("media",compiled.data["id"]),()))
                if len(frame)==len(LIGHTS):
                    color,strength = frame[key],1.
            elif kind=="custom_shader" and layer.get("shader_language")=="js":
                frame=state.get("shader.frames",{}).get(compiled.data["id"],())
                if len(frame)==len(LIGHTS):
                    color,strength=frame[key]
            elif kind=="custom_shader" and compiled.shader:
                inputs = {"x":x,"y":y,"strip_pos":0,"t":p,"tau":tau,
                          "bass":state.get("audio.bass",0),"mid":state.get("audio.mid",0),"high":state.get("audio.high",0),
                          "volume":state.get("audio.volume",0),"wpm":state.get("typing.wpm",0),"health":state.get("game.health",0)}
                try:
                    red,green,blue,strength = (clamp(value) for value in eval(compiled.shader,{"__builtins__":{},**FUNCTIONS},inputs))
                    color = tuple(map(linear,(red,green,blue)))
                except (ArithmeticError, ValueError, TypeError):
                    strength = 0.
            else:
                px,py = (q,.5-(x-.5)*ai+(y-.5)*ar) if kind not in ("rain","snow") or "angle" in layer else (x,y)
                t,strength = background(kind,px,py,p,q,layer["width"],key,layer)
                if kind=="contour" and exact:
                    strength = 1. if strength>.015 else 0.
            if strength:
                color = color if color is not None else compiled.color(ease(t,curve),exact)
                if "hue_shift" in layer:
                    h,s,v = colorsys.rgb_to_hsv(*color)
                    color = colorsys.hsv_to_rgb((h+layer["hue_shift"]/360)%1,s,v)
                values[key] = color,strength
        return values


def adjust(kind,under,targets,layer):
    output = [TRANSPARENT]*len(LIGHTS)
    for index in targets:
        color,alpha = under[index]
        if not alpha and kind not in ("adj_mirror","adj_blur"):
            continue
        if kind=="adj_invert":
            color = tuple(1-component for component in color)
        elif kind=="adj_posterize":
            levels = int(layer.get("levels",4))-1
            color = tuple(linear(round(srgb(channel)*levels)/levels) for channel in color)
        elif kind=="adj_hsl":
            h,l,s = colorsys.rgb_to_hls(*map(srgb,color))
            h += layer.get("hue_shift",60)/360
            rgb = colorsys.hls_to_rgb(h%1,clamp(l*layer.get("lightness",1)),clamp(s*layer.get("saturation",1)))
            color = tuple(map(linear,rgb))
        elif kind=="adj_mirror":
            x,y = POSITIONS[index]
            direction = layer.get("mirror","x")
            mirror = (LEFT+RIGHT-x if direction in ("x","both") else x,2*TOP+HEIGHT-y if direction in ("y","both") else y)
            neighbor = min(range(len(LIGHTS)),key=lambda j:hypot(POSITIONS[j][0]-mirror[0],POSITIONS[j][1]-mirror[1]))
            color,alpha = under[neighbor]
        elif kind=="adj_blur":
            from math import exp
            radius = layer["width"]
            weights = [(j,exp(-DISTANCE[index][j]**2/(2*radius**2))) for j in NEIGHBORS[index]]
            total = sum(weight for _,weight in weights)
            weighted = [(j,weight*under[j][1]) for j,weight in weights]
            populated = sum(weight for _,weight in weighted)
            if not populated:
                continue
            alpha = populated/total
            color = tuple(sum(under[j][0][channel]*weight for j,weight in weighted)/populated for channel in range(3))
        output[index] = color,alpha
    return output
