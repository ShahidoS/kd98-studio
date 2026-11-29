"""Spatial samplers. Each procedural effect returns a palette position and coverage."""

from functools import lru_cache
from math import atan2, cos, floor, hypot, sin, tau
from random import Random

from geometry import BOTTOM, DISTANCE, EDGE_POSITION, HEIGHT, KEYS, LEFT, LIGHTS, PERIMETER, POSITIONS, RIGHT, ROW_KEYS, TOP, WIDTH, ZONES


def clamp(value):
    return min(1., max(0., value))


def wave(value):
    return .5 + .5*cos(tau*value)


def triangle(value):
    return 1 - abs(2*(value % 1) - 1)


def window(value, center, width):
    return clamp(1 - abs(value-center)/max(.001, width))


def random_at(*coords):
    result = 11400714819323198485
    for value in coords:
        result ^= int(value)
        result = (result ^ (result >> 30)) * 0xbf58476d1ce4e5b9 & 0xffffffffffffffff
    return ((result ^ (result >> 27)) & 65535) / 65535


SIMPLEX_GRADIENTS = ((1,1,0),(-1,1,0),(1,-1,0),(-1,-1,0),(1,0,1),(-1,0,1),(1,0,-1),(-1,0,-1),
                     (0,1,1),(0,-1,1),(0,1,-1),(0,-1,-1))


def simplex(x,y,z):
    skew = (x+y+z)/3
    base = tuple(floor(value+skew) for value in (x,y,z))
    unskew = sum(base)/6
    offset = tuple(value-origin+unskew for value,origin in zip((x,y,z),base))
    rank = sorted(range(3),key=offset.__getitem__,reverse=True)
    total = 0.
    for i in range(4):
        corner = tuple(int(axis in rank[:i]) for axis in range(3))
        delta = tuple(value-step+i/6 for value,step in zip(offset,corner))
        power = .6-sum(value*value for value in delta)
        if power>0:
            gradient = SIMPLEX_GRADIENTS[min(11,int(random_at(*(a+b for a,b in zip(base,corner)))*12))]
            total += power**4*sum(a*b for a,b in zip(delta,gradient))
    return clamp(.5+16*total)


@lru_cache(maxsize=32)
def particle_seeds(kind):
    rng = Random(kind)
    return tuple((rng.random(), rng.random(), rng.random(), rng.random()) for _ in range(36))


def next_life(board,step):
    counts = {}
    for x,y in board:
        for dx,dy in ((0,1),(0,-1),(1,0),(-1,0),(1,1),(1,-1),(-1,1),(-1,-1)):
            point = ((x+dx)%22, (y+dy)%9)
            counts[point] = counts.get(point,0)+1
    board = {spot for spot,count in counts.items() if count == 3 or count == 2 and spot in board}
    if len(board)<12:
        board.update((x,y) for x in range(22) for y in range(9) if random_at(x,y,step)>.91)
    return board


@lru_cache(maxsize=64)
def fire_grid(tick):
    grid = [[0.]*19 for _ in range(7)]
    for turn in range(tick%32 + 8):
        source = tick-(tick%32 + 7)+turn
        grid = [[max(0., (.22*grid[row+1][col-1] + .56*grid[row+1][col]
                          + .22*grid[row+1][(col+1)%19]) - .12*random_at(source,row,col))
                 for col in range(19)] for row in range(6)] + [[random_at(source,col)*.8+.2 for col in range(19)]]
    return grid


class GridSimulation:
    def __init__(self,kind):
        self.kind=kind
        self.tick=None
        self.reset()

    def reset(self):
        self.cells={(x,y) for x in range(22) for y in range(9) if random_at(x,y)>.69}
        self.previous=set()
        self.snake=[(7,3)]

    def advance(self,target,cyclic):
        if self.tick is None or target<self.tick:
            self.reset()
            self.tick=0 if cyclic else target
        # On resume or after a long suspension, advance the current state with a
        # bounded catch-up. The LED thread must not simulate hours in one frame.
        for step in range(max(self.tick,target-96),target):
            if self.kind=="game_of_life":
                self.previous,self.cells=self.cells,next_life(self.cells,step)
            else:
                x,y=self.snake[0]
                neighbors=[(x+dx,y+dy) for dx,dy in ((0,1),(0,-1),(1,0),(-1,0))
                           if 0<=x+dx<15 and 0<=y+dy<6]
                free=[cell for cell in neighbors if cell not in self.snake]
                choices=free or [cell for cell in neighbors if cell not in self.snake[:2]] or neighbors
                head=min(choices,key=lambda cell:random_at(3,step,*cell))
                self.snake=[head,*self.snake[:7]]
        self.tick=target


PARTICLES = {
    "rain": (23, .13, 1, .07, .23), "snow": (28, .20, .32, .065, .14),
    "embers": (20, .23, -.38, .07, .11), "bubbles": (16, .18, -.48, .10, .16),
    "starfield": (32, .02, .07, .052, .095), "meteor_shower": (13, .8, .90, .10, .27),
}
GLYPHS = {
    "A":("010","101","111","101","101"), "K":("101","110","100","110","101"),
    "O":("111","101","101","101","111"), "R":("110","101","110","101","101"),
    "G":("111","100","101","101","111"), "B":("110","101","110","101","110"),
    "H":("101","101","111","101","101"), "E":("111","100","110","100","111"),
    "L":("100","100","100","100","111"), "S":("111","100","111","001","111"),
    "T":("111","010","010","010","010"), "I":("111","010","010","010","111"),
    "U":("101","101","101","101","111"), "D":("110","101","101","101","110"),
    "N":("101","111","111","111","101"), "P":("110","101","110","100","100"),
    "M":("101","111","111","101","101"), "C":("111","100","100","100","111"),
}


def background(kind, x, y, p, q, width, index, layer):
    u, v = x-.5, y-.5
    radius, angle = hypot(u,v), atan2(v,u)/tau
    if kind == "solid":
        return 0., 1.
    if kind in ("contour", "contour_chase", "contour_breathe"):
        path = (ROW_KEYS[0] + ZONES["side_right"] + ROW_KEYS[-1][::-1] + ZONES["side_left"][::-1]
                if layer.get("include_sides") else PERIMETER)
        edge = path.index(index) if layer.get("include_sides") and index in path else (
            EDGE_POSITION.get(index) if not layer.get("include_sides") else None)
        if edge is None:
            return 0., 0.
        lag = ((p*len(path)-edge) if not layer.get("reverse") else (p*len(path)+edge))%len(path)
        tail = 3+width*4
        if kind == "contour_breathe":
            return wave(p+edge/len(path)), wave(p)
        hue = (p-lag/(2.75*7)) % 1 if layer["rainbow"] else clamp(lag/tail)
        return hue, clamp(1-lag/tail)**1.35
    if kind in ("wave", "wave_linear", "wave_radial", "wave_spiral", "wave_diamond", "wave_interference"):
        phase = {"wave":q*1.3, "wave_linear":q*1.3, "wave_radial":radius*1.8,
                 "wave_spiral":2*radius+angle, "wave_diamond":abs(u)+abs(v),
                 "wave_interference":hypot(u+.32,v)*2.2}[kind]
        value = wave(phase-p)
        if kind == "wave_interference":
            value = (value + wave(hypot(u-.32,v)*2.2-p))/2
        return value, 1.
    if kind in ("breath", "breathing"):
        return wave(p), 1.
    if kind in ("gradient_shift", "prism"):
        value = abs(2*q-1) if kind=="prism" else .5+u*cos(p*tau)+v*sin(p*tau)
        if layer.get("clock")=="scene":
            return (triangle(value*.5+p) if kind=="prism" else clamp(value+.08*sin(tau*p))),1.
        return (value+.08*p)%1,1.
    if kind in ("scanner", "double_scanner"):
        dot = triangle(p)
        first, second = window(q,dot,width*.12), window(q,1-dot,width*.12)
        return (1. if second>first else 0., max(first,second)) if kind == "double_scanner" else (q,first)
    if kind in ("radar", "clock_sweep", "kaleidoscope"):
        sweep = (p-angle)%1
        if kind == "radar":
            return radius, clamp(1-sweep/.24)
        return (float(sweep<.5),1) if kind == "clock_sweep" else (wave(6*angle+2*radius-p),1)
    if kind in ("checkerboard", "stripes"):
        scale = 8/max(.75,width)
        cell = floor(q*scale + p*(2*max(1,round(scale/2)) if layer.get("clock")=="scene" else scale))
        if kind=="checkerboard":
            return (wave(p) if (floor(q*14)+floor(y*6))%2 else 1-wave(p)),1
        return cell%2,1
    if kind in PARTICLES:
        count, drift, fall, stretch_x, stretch_y = PARTICLES[kind]
        coverage = 0.
        for offset_x, offset_y, jitter, brightness in particle_seeds(kind)[:count]:
            px = (offset_x+p*drift+sin(p*tau+jitter*9)*.025)%1
            py = (offset_y+p*fall*(.7+.6*jitter))%1
            if kind=="bubbles":
                circle=hypot((x-px)*1.8,y-py)
                glow=window(circle,.039+.09*jitter,.034*width)*wave(p*3+jitter)
                if py<.09:
                    glow=max(glow,window(circle,.1,.12)*wave(p*9+jitter))
            elif kind=="starfield":
                glow=window(x,px,stretch_x*width)*window(y,py,stretch_y*width)*wave(p*(1+brightness)+jitter)
            else:
                glow = window(x,px,stretch_x*width)*window(y,py,stretch_y*width)*(.6+.4*brightness)
            coverage = max(coverage, glow)
        return (1-coverage if kind=="snow" else coverage), coverage
    if kind == "fire":
        heat = fire_grid(int(p*32))[min(6,max(0,int(y*7)))][min(18,max(0,int(x*19)))]
        return heat, clamp(heat*1.4)
    if kind == "lightning":
        tick = int(p*19)
        pivot = random_at(tick,9)
        return .8+random_at(tick,index)*.2, window(x,pivot+sin(y*14+tick)*.11,.25)*clamp((pivot-.67)*4)
    if kind == "aurora":
        ribbon = .49+.26*sin(tau*(x*.92+p))+.25*(simplex(x*3,p,0)-.5)
        return wave(x*.9-p+.25*y), window(y,ribbon,.46)
    if kind == "lava_lamp":
        density = sum(max(0,1-hypot(x-.5-.36*sin(p*tau+a), y-.5-.36*cos(p*tau*.8+b))*3)
                      for a,b in ((0,1),(2,5),(4,3)))
        return clamp(density), clamp(density*1.6)
    if kind == "water_caustics":
        value = abs(sin(x*23+y*12+p*8)+sin(y*17-x*11-p*7))*.5
        return value, value**2
    if kind == "wind_gust":
        value = wave(3*q-p+sin(y*7+p*5)*.45)
        return value, value**4
    if kind in ("plasma", "perlin_clouds"):
        value = simplex(x*3,y*2,p) if kind=="perlin_clouds" else (wave(x*2+p)+wave(y*2-p)+wave(4*radius-p))/3
        return value, 1
    if kind == "voronoi":
        distances = sorted((hypot(x-a-.06*sin(p*tau+c*9),y-b-.08*cos(p*tau+d*7)),c)
                           for a,b,c,d in particle_seeds(kind)[:9])
        return distances[0][1], clamp((distances[1][0]-distances[0][0])*10+.13)
    if kind == "game_of_life":
        cell = (min(21,max(0,int(x*22))),min(8,max(0,int(y*9))))
        sim = layer["_simulation"]
        return (0.,1.) if cell in sim.cells else (1.,.35 if cell in sim.previous else 0.)
    if kind == "snake_ai":
        cell = (min(14,max(0,int(x*15))),min(5,max(0,int(y*6))))
        body=layer["_simulation"].snake
        return (body.index(cell)/7,1.) if cell in body else (0.,0.)
    if kind == "bouncing_ball":
        return triangle(p), clamp(1-hypot(x-triangle(p*2),y-triangle(p*3)) / (.16*width))
    if kind == "tetris_fall":
        tick = int(p*4)
        bx,by = int(x*16)-int(random_at(tick,3)*13),int(y*6)-int((p*4%1)*8)+2
        cells = (((0,0),(1,0),(1,1),(2,1)),((0,0),(1,0),(0,1),(1,1)),((0,0),(1,0),(2,0),(1,1)),
                 ((0,0),(0,1),(0,2),(1,2)))[tick%4]
        if (bx,by) in cells:
            return (tick%4)/3,1.
        near_floor=int(y*6)>=5 and random_at(tick//7,int(x*16)) < (tick%7)/7
        return random_at(int(x*16),tick),.75 if near_floor else 0.
    if kind == "pendulum":
        column=round(x*14)
        position=.5+.43*sin(tau*(p*(.7+column*.07)+column*.08))
        return column/14,window(y,position,.155*width)
    if kind == "vignette":
        return clamp(radius*1.5), clamp(radius*1.5)
    if kind in ("glitch","tv_static"):
        tick = int(p*25)
        value = random_at(tick, index if kind=="tv_static" else int(y*6), int(x*3))
        return value, value if kind=="tv_static" else float(value>.72)
    if kind == "cyber_grid":
        return wave(p-y), max(window((q*12)%1,.5,.12),window((y*6-p)%1,.5,.14))
    if kind == "heartbeat":
        return 0., max(window(p%1,.22,.12),window(p%1,.4,.08)*.73)
    if kind == "strobe":
        return 0., float(p%1 < .24)
    if kind == "marquee":
        message = layer.get("message","AKKO RGB").upper() or "AKKO"
        tick = (int(x*17)+int(p*len(message)*4))%(len(message)*4)
        col, row = tick%4, min(4,max(0,int(y*5)))
        glyph = GLYPHS.get(message[tick//4], ("000",)*5)
        return tick/(len(message)*4), float(col<3 and glyph[row][col]=="1")
    return 0., 0.


def noise(x,y,t):
    from math import floor
    ix,iy,it = floor(x),floor(y),floor(t)
    u,v,w = (a*a*(3-2*a) for a in (x%1,y%1,t%1))
    return sum(random_at(ix+dx,iy+dy,it+dt)*wx*wy*wt
               for dx,wx in enumerate((1-u,u)) for dy,wy in enumerate((1-v,v)) for dt,wt in enumerate((1-w,w)))


def reactive(kind, key, origin, age, layer, state, held=False):
    dx,dy = (value-start for value,start in zip(POSITIONS[key],POSITIONS[origin]))
    distance = DISTANCE[key][origin]
    travel = age*8.6*layer["speed"]
    width = layer["width"]
    ring = window(distance,travel,width)
    same_row, same_col = abs(dy)<.44, abs(dx)<.47
    tint, coverage = 0., 0.
    if kind in ("press","reactive_fade","reactive_toggle","reactive_invert"):
        coverage = float(key==origin)
        tint = clamp(age) if kind=="reactive_fade" else 0.
    elif kind=="reactive_eraser":
        coverage = clamp(1-distance/(width*1.4))
    elif kind=="reactive_morph":
        return clamp(age+dx/12)%1,clamp(1-age*1.15)
    elif kind == "ripple":
        coverage = ring**2
    elif kind == "bounce":
        if same_row:
            x, center = POSITIONS[key][0], POSITIONS[origin][0]
            row = ROW_KEYS[KEYS[origin]["row"]]
            left, right = POSITIONS[row[0]][0], POSITIONS[row[-1]][0]
            travel = age*13*layer["speed"]
            coverage = max(window(abs(dx),travel,width)**2,
                           .65*window(x+center-2*left,travel,width)**2,
                           .65*window(2*right-x-center,travel,width)**2)
    elif kind in ("reactive_cross","reactive_row","reactive_col","reactive_x_cross","reactive_laser"):
        on_ray = {"reactive_cross": same_row or same_col, "reactive_row": same_row, "reactive_col": same_col,
                  "reactive_x_cross": abs(abs(dx)-abs(dy))<.42, "reactive_laser": abs(dy-.33*dx)<.52}[kind]
        coverage = ring if on_ray else 0.
    elif kind == "reactive_diamond":
        coverage = window(abs(dx)+abs(dy),travel,width)
    elif kind == "reactive_shockwave":
        return age, max(ring, .34*window(distance,travel-width,width*2))
    elif kind == "reactive_implosion":
        coverage = window(distance,(1-age)*8.6*layer["speed"],width)
    elif kind in ("reactive_splash","reactive_halo","reactive_hold_charge"):
        reach = width*(.35 + (min(age,1.5) if kind=="reactive_hold_charge" else .5))
        coverage = clamp(1-distance/reach)
        tint = clamp(age) if kind!="reactive_splash" else (random_at(key,origin)+age)%1
        if kind=="reactive_hold_charge" and not held:
            coverage *= .65
    elif kind == "reactive_sonar":
        coverage = max(ring,.76*window(distance,travel-2*width,width*.8))
    elif kind == "reactive_water_sim":
        x,y = POSITIONS[key]
        a,b = POSITIONS[origin]
        distances = (distance,hypot(x+a-2*LEFT,y-b),hypot(x+a-2*RIGHT,y-b),
                     hypot(x-a,y+b-2*TOP),hypot(x-a,y+b-2*BOTTOM))
        crest = sum(sin((length-travel)/width*4)*window(length,travel,width*2)
                    for length in distances)
        return .5+.5*max(-1,min(1,crest)),crest
    elif kind == "reactive_sparks":
        for a,b,c,d in particle_seeds("sparks")[:9]:
            angle=(a+origin*.3)*tau
            delta=hypot(dx-cos(angle)*travel*(.4+b),dy-sin(angle)*travel*(.4+b)-age**2*2.4)
            power=clamp(1-delta/(width*.65))*(1-.7*age)
            if power>coverage:
                tint,coverage=d,power
    elif kind in ("reactive_confetti","reactive_lightning"):
        seed=random_at(origin,key,int(age*5))
        coverage = (clamp(1-distance/(width*2.5)) if kind!="reactive_lightning" else
                    window(dx,dy*.5+sin(dy*3+origin)*.72,width*.65)) * float(seed>.36)
        tint=seed if kind!="reactive_lightning" else 0.
    elif kind == "reactive_chain":
        previous = state.get("previous_key", origin)
        if type(previous) is not int or not 0 <= previous < len(KEYS):
            previous = origin
        coverage = clamp(1-(DISTANCE[key][origin]+DISTANCE[key][previous]-DISTANCE[origin][previous])/width)
        tint=clamp(distance/max(1,DISTANCE[origin][previous]))
    elif kind == "reactive_orbit":
        tint = age
        coverage = max(clamp(1-hypot(dx-sign*cos(age*tau)*width,dy-sign*sin(age*tau)*width)/.92) for sign in (1,-1))
    elif kind == "reactive_gravity_drop":
        coverage = clamp(1-hypot(dx,dy-age**2*6)/width)
    elif kind == "reactive_combo_burst":
        coverage = 1-age if state.get("typing.combo",0)>=4 else 0.
        tint = min(1,state.get("typing.combo",0)/12)
    elif kind == "reactive_typewriter":
        wide = KEYS[origin]["label"] in ("Enter","(space)")
        coverage = (window(dx,-travel,width) if same_row else 0.) if wide else clamp(1-distance/width)
        tint = clamp(abs(dx)/10)
    return tint, coverage


def sidebar(kind, index, p, scene_state, layer, under, events, now):
    position = LIGHTS[index].get("strip_pos", 0)
    right = LIGHTS[index]["zone"] == "side_right"
    width = layer["width"]*.12
    if kind == "side_scanner":
        return position, window(position,triangle(p+.5*right),width)
    if kind == "side_waterfall":
        return wave(position+p), max(window(position,(y-p*(.6+x))%1,width)*z
                                     for x,y,z,_ in particle_seeds("waterfall")[12*right:12*right+12])
    if kind == "side_gauge":
        level = scene_state.get(layer.get("metric","typing.wpm"),0)
        return position, clamp((level-position)*12) if level else 0.
    if kind == "audio_vu_stereo":
        channel = "audio.right" if right else "audio.left"
        level, peak = scene_state.get(channel,0),scene_state.get(channel+".peak",0)
        return position, max(clamp((level-position)*12) if level else 0,window(position,peak,.065)*bool(peak))
    if kind == "side_hud_status":
        if scene_state.get("mic_muted"):
            return 0., wave(2*p)
        if scene_state.get("caps_lock"):
            return .5, float(position>.65)
        return float(bool(scene_state.get("layout_ru"))), .42
    if kind == "edge_impact":
        hit = 0.
        for strike in events:
            x,y = POSITIONS[strike.key]
            travel = (now-strike.at)*13*layer["speed"]/(layer["life"]/1000)
            hit = max(hit,window(abs(x-(RIGHT if right else LEFT)),travel,1.8)*window(TOP+(1-position)*HEIGHT,y,2.5))
        return position, hit
    if kind == "edge_mirror":
        height = TOP+(1-position)*HEIGHT
        best = min(range(len(ROW_KEYS)),key=lambda row: abs(POSITIONS[ROW_KEYS[row][0]][1]-height))
        key = ROW_KEYS[best][-1 if right else 0]
        return under[key], 1.
    return 0., 0.
