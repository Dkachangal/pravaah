#!/usr/bin/env python3
"""
video_creator.py - "bouncing bead shapes" video generator (9:16, 1080p, 60 fps, with sound)

    pip install numpy opencv-python imageio-ffmpeg

    python video_creator.py                       # tulips, like the reference
    python video_creator.py --shape heart --palette neon --sound bell -o heart.mp4
    python video_creator.py --list                # all presets
    python video_creator.py -h                    # all options

Physics: every ring is dropped from the same height and lands together. After that
ring i bounces with period T_i (shortest in the centre, longest outside), with apex
height H * (T_i / T_outer)^2, so the stack opens up a little more on every bounce.
"""
import argparse, ast, json, math, os, random, shutil, subprocess, sys, tempfile, time, wave
import multiprocessing as mp
import numpy as np
import cv2

SR = 44100

PALETTES = {
    "rainbow": "#f2386f,#f4684f,#f5993f,#efc63e,#9dcc5a,#3fc39a,#1fb6c8,#1e9fe0",
    "neon":    "#ff00c8,#8a2bff,#2b6bff,#00f0ff,#39ff14,#faff00",
    "pastel":  "#ffadad,#ffd6a5,#fdffb6,#caffbf,#9bf6ff,#bdb2ff,#ffc6ff",
    "fire":    "#8b0000,#e63900,#ff7b00,#ffb700,#ffee88",
    "ocean":   "#03045e,#0077b6,#00b4d8,#90e0ef,#e0fbfc",
    "gold":    "#8a5a00,#d4a017,#ffd700,#fff1a8",
    "candy":   "#ff4d8d,#ffffff,#4dd2ff",
    "mono":    "#ffffff,#8d99ae",
}
SCALES = {
    "tulip": [0, 2, 5, 7, 9],            # the reference melody (with --root F3)
    "major": [0, 2, 4, 5, 7, 9, 11],
    "minor": [0, 2, 3, 5, 7, 8, 10],
    "major_pentatonic": [0, 2, 4, 7, 9],
    "minor_pentatonic": [0, 3, 5, 7, 10],
    "blues": [0, 3, 5, 6, 7, 10],
    "japanese": [0, 1, 5, 7, 8],
    "arabic": [0, 1, 4, 5, 7, 8, 11],
    "wholetone": [0, 2, 4, 6, 8, 10],
}
# partials: (frequency ratio, amplitude, decay multiplier); decay = seconds
SOUNDS = {
    "kalimba": dict(p=[(1, 1, 1), (2, .38, .7), (3, .22, .5)], decay=.45, attack=.004),
    "marimba": dict(p=[(1, 1, 1), (3.93, .35, .25), (9.2, .1, .1)], decay=.35, attack=.002),
    "bell":    dict(p=[(1, 1, 1), (2.76, .5, .6), (5.4, .3, .35), (8.93, .15, .2)], decay=1.3, attack=.002),
    "glass":   dict(p=[(2, 1, 1), (4.02, .5, .7), (6.1, .3, .5)], decay=.9, attack=.001),
    "sharp":   dict(p=[(k, 1 / k, 1 / k ** .3) for k in range(1, 12)], decay=.14, attack=.0008, click=.5),
    "click":   dict(p=[(4, 1, 1), (6.7, .6, .6)], decay=.04, attack=.0003, click=.9),
    "soft":    dict(p=[(1, 1, 1), (2, .1, .6)], decay=.7, attack=.03),
    "body":    dict(p=[(.5, .6, 1.2), (1, 1, 1), (1.5, .2, .8), (2, .3, .6)], decay=.8, attack=.01),
    "deep":    dict(p=[(.25, 1, 1.3), (.5, .9, 1), (1, .35, .6)], decay=.9, attack=.012),
    "drum":    dict(p=[(.5, 1, 1), (.8, .5, .5), (1.17, .3, .3)], decay=.22, attack=.001, bend=.8, click=.25),
    "8bit":    dict(p=[(k, 1 / k, 1) for k in (1, 3, 5, 7, 9)], decay=.2, attack=.001),
    "piano":   dict(p=[(k * (1 + .0004 * k * k), .8 ** k, 1 / k ** .5) for k in range(1, 9)], decay=.9, attack=.003),
    "pluck":   dict(karplus=True, decay=1.2),
}
SHAPES = ["tulip", "circle", "heart", "star", "flower", "butterfly", "infinity",
          "leaf", "drop", "cloud", "polygon:N", "star:N", "flower:N", "random",
          "text:ABC", "image:file.png", "points:file.txt|.json", "svg:file.svg",
          "polar:r(t)", "param:x(t);y(t)"]
TEXTURES = ["none", "grain", "stars", "grid", "dots", "paper", "waves", "bokeh"]


# ---------------------------------------------------------------- helpers
def hex_bgr(h):
    h = h.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6:
        raise SystemExit(f"Bad colour: #{h} (use #RRGGBB)")
    return np.array([int(h[4:6], 16), int(h[2:4], 16), int(h[0:2], 16)], float)


def gradient(stops, u):
    u = min(max(u, 0.0), 1.0) * (len(stops) - 1)
    i = min(int(u), len(stops) - 2) if len(stops) > 1 else 0
    if len(stops) == 1:
        return stops[0]
    return stops[i] + (stops[i + 1] - stops[i]) * (u - i)


def ffmpeg_exe():
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        raise SystemExit("ffmpeg not found. Run: pip install imageio-ffmpeg")


FUNCS = {n: getattr(np, n) for n in
         "sin cos tan exp log sqrt abs sign floor tanh arctan minimum maximum".split()}
FUNCS.update(pi=np.pi, e=np.e)
ALLOWED = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Call, ast.Name, ast.Constant,
           ast.Load, ast.operator, ast.unaryop)


def math_expr(src, t):
    """Evaluate a maths expression in t (no attribute access, no other names)."""
    tree = ast.parse(src.replace("^", "**"), mode="eval")
    for node in ast.walk(tree):
        if not isinstance(node, ALLOWED) or (isinstance(node, ast.Name) and node.id not in {*FUNCS, "t"}):
            raise SystemExit(f"Not allowed in shape expression: {src}")
    v = eval(compile(tree, "shape", "eval"), {"__builtins__": {}}, {**FUNCS, "t": t})
    return np.broadcast_to(np.asarray(v, float), t.shape)


# ---------------------------------------------------------------- shapes
def smooth_closed(pts, n=12):
    """Catmull-Rom spline through control points."""
    P = np.asarray(pts, float)
    out = []
    u = np.linspace(0, 1, n, endpoint=False)[:, None]
    for i in range(len(P)):
        a, b, c, d = (P[(i + k - 1) % len(P)] for k in range(4))
        out.append(.5 * (2 * b + (c - a) * u + (2 * a - 5 * b + 4 * c - d) * u ** 2
                         + (3 * b - a - 3 * c + d) * u ** 3))
    return np.vstack(out)


def mask_contours(mask):
    cs, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    cs = [c[:, 0, :].astype(float) * [1, -1] for c in cs if cv2.contourArea(c) > 40]
    if not cs:
        raise SystemExit("No outline found in that image")
    return cs


def load_shape(spec, rng):
    """Return a list of closed outlines (x right, y up)."""
    name, _, arg = spec.partition(":")
    name = name.lower()
    t = np.linspace(0, 2 * np.pi, 900, endpoint=False)
    xy = lambda x, y: [np.c_[x, y]]
    polar = lambda r: xy(r * np.sin(t), r * np.cos(t))

    if name == "tulip":
        right = [(.22, .73), (.43, .46), (.64, .62), (.86, .85), (.98, .70), (1, .42),
                 (1, 0), (.99, -.38), (.89, -.63), (.64, -.81), (.34, -.90)]
        pts = [(0, .96)] + right + [(0, -.93)] + [(-x, y) for x, y in right[::-1]]
        return [smooth_closed(pts)]
    if name == "circle":
        return polar(np.ones_like(t))
    if name == "heart":
        return xy(16 * np.sin(t) ** 3,
                  13 * np.cos(t) - 5 * np.cos(2 * t) - 2 * np.cos(3 * t) - np.cos(4 * t))
    if name in ("star", "polygon"):
        n = int(arg or (5 if name == "star" else 6))
        step = 2 if name == "star" else 1
        a = np.arange(n * step) * 2 * np.pi / (n * step)
        r = np.where(np.arange(n * step) % 2 == 0, 1.0, .48) if step == 2 else np.ones(n)
        return xy(r * np.sin(a), r * np.cos(a))
    if name == "flower":
        return polar(.72 + .28 * np.abs(np.cos(int(arg or 6) * t / 2)))
    if name == "butterfly":
        r = np.exp(np.cos(t)) - 2 * np.cos(4 * t) + np.sin(t / 12) ** 5
        return polar(np.abs(r))
    if name == "infinity":
        d = 1 + np.sin(t) ** 2
        return xy(np.cos(t) / d, 1.3 * np.sin(t) * np.cos(t) / d)
    if name == "leaf":
        return xy(.65 * np.sin(t) * np.abs(np.sin(t)) ** .2 * (1 - .15 * np.cos(t)), np.cos(t))
    if name == "drop":
        return xy(np.sin(t) * np.sin(t / 2) ** 1.5, np.cos(t))
    if name == "cloud":
        return xy((1 + .12 * np.abs(np.sin(5 * t))) * np.cos(t),
                  .62 * (1 + .2 * np.abs(np.sin(5 * t))) * np.sin(t))
    if name == "random":           # mirror-symmetric, different for every --seed
        r = np.ones_like(t)
        for k in rng.sample(range(2, 10), 3):
            r += rng.uniform(-.22, .22) * np.cos(k * t)
        return polar(np.abs(r))
    if name == "polar":
        return polar(math_expr(arg, t))
    if name == "param":
        fx, _, fy = arg.partition(";")
        return xy(math_expr(fx, t), math_expr(fy, t))
    if name == "points":           # "x y" or "x,y" per line, or JSON [[x,y],...]; y points up
        with open(arg, encoding="utf-8") as f:
            raw = f.read()
        if raw.lstrip().startswith("["):
            pts = json.loads(raw)
        else:
            pts = [ln.replace(",", " ").split()[:2] for ln in raw.splitlines()
                   if ln.strip() and not ln.startswith("#")]
        P = np.array(pts, float)
        return [P]
    if name == "svg":
        try:
            from svgpathtools import svg2paths
        except ImportError:
            raise SystemExit("For svg shapes: pip install svgpathtools")
        out = []
        for path in svg2paths(arg)[0]:
            for sub in path.continuous_subpaths():
                z = np.array([sub.point(u) for u in np.linspace(0, 1, 700)])
                out.append(np.c_[z.real, -z.imag])
        return out
    if name == "text":
        font = cv2.FONT_HERSHEY_DUPLEX
        (w, h), base = cv2.getTextSize(arg, font, 8, 34)
        img = np.zeros((h + base + 80, w + 80), np.uint8)
        cv2.putText(img, arg, (40, h + 40), font, 8, 255, 34, cv2.LINE_AA)
        return mask_contours((img > 127).astype(np.uint8) * 255)
    if name == "image":            # silhouette: PNG with transparency, or dark on light
        img = cv2.imread(arg, cv2.IMREAD_UNCHANGED)
        if img is None:
            raise SystemExit(f"Cannot read image: {arg}")
        if img.ndim == 3 and img.shape[2] == 4 and img[..., 3].min() < 250:
            m = (img[..., 3] > 127).astype(np.uint8) * 255
        else:
            g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
            _, m = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
            if np.mean(np.r_[m[0], m[-1], m[:, 0], m[:, -1]]) > 127:
                m = 255 - m
        return mask_contours(cv2.copyMakeBorder(m, 4, 4, 4, 4, cv2.BORDER_CONSTANT))
    raise SystemExit(f"Unknown shape '{spec}'. Try --list")


def normalise(contours):
    allp = np.vstack(contours)
    lo, hi = allp.min(0), allp.max(0)
    mid, half = (lo + hi) / 2, (hi - lo) / 2
    k = 1 / max(half[0], half[1] / 1.1, 1e-9)
    return [(c - mid) * k for c in contours]


def resample(contours, scale, spacing):
    out, frac = [], []
    lengths, closed = [], []
    for c in contours:
        c = np.vstack([c, c[:1]]) * scale
        d = np.r_[0, np.cumsum(np.hypot(*np.diff(c, axis=0).T))]
        closed.append((c, d))
        lengths.append(d[-1])
    total, done = sum(lengths) or 1, 0
    for c, d in closed:
        n = max(6, int(round(d[-1] / spacing)))
        s = np.arange(n) * d[-1] / n
        out.append(np.c_[np.interp(s, d, c[:, 0]), np.interp(s, d, c[:, 1])])
        frac.append((done + s) / total)
        done += d[-1]
    return out, np.concatenate(frac)


# ---------------------------------------------------------------- scene / renderer
class Scene:
    # geometry in 1080x1920 pixels, measured from the reference video
    ELEV = math.radians(33.5)
    CAM = 4650.0
    CX, CY = 540.0, 1355.0
    DROP = 1010.0
    DISC_R = 505.0
    HALF_W = 285.0

    def __init__(self, a):
        self.a = a
        self.k = a.res / 1080.0
        self.W, self.H = a.res, a.res * 16 // 9 // 2 * 2
        self.se, self.ce = math.sin(self.ELEV), math.cos(self.ELEV)
        rng = random.Random(a.seed)
        specs = a.shape.split("|")     # "heart|star" alternates between rings
        shapes = [normalise(load_shape(s.strip(), rng)) for s in specs]
        stops = [hex_bgr(c) for c in (a.colors or PALETTES[a.palette]).split(",")]
        self.stops = stops
        N = a.rings
        self.rings = []
        for i in range(N):             # i = 0 is the centre
            s = (i + 1) / N
            radius = a.bead * (.7 + .3 * s)
            parts, frac = resample(shapes[i % len(shapes)], s * a.size * self.HALF_W,
                                   radius * a.gap)
            T = a.period - a.spread * (N - 1 - i) / max(N - 1, 1)
            self.rings.append(dict(parts=parts, pts=np.vstack(parts), frac=frac, T=T,
                                   apex=self.DROP * a.height * (T / a.period) ** 2,
                                   r=radius, outer=i / max(N - 1, 1), i=i))
        self.t_hit = a.period / 2 - a.skip     # common first impact
        self.cache = {}
        self.base, self.floor_mask = self.make_base()

    def height(self, ring, t):
        if t < self.t_hit:
            u = (t + self.a.skip) / (self.a.period / 2)
            return self.DROP * self.a.height * max(0.0, 1 - u * u)
        p = ((t - self.t_hit) % ring["T"]) / ring["T"]
        return ring["apex"] * 4 * p * (1 - p)

    def project(self, x, y, z, near=0.0):
        """near (0..1): rings show more of their depth as they approach the floor,
        which is how the reference camera looks."""
        fz = self.CAM / (self.CAM - z * self.se)         # higher = closer to camera
        f = fz * self.CAM / (self.CAM + y * self.ce)     # far side slightly smaller
        depth = self.CAM + y * self.ce - z * self.se
        sx = (self.CX + x * f) * self.k
        sy = (self.CY - (z * self.ce + 40 * near) * fz - y * self.se * (1 + .35 * near) * f) * self.k
        return sx, sy, depth, f

    # ---- background
    def make_base(self):
        a, W, H = self.a, self.W, self.H
        kind, _, arg = a.bg.partition(":")
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        if kind == "image":
            img = cv2.imread(arg)
            if img is None:
                raise SystemExit(f"Cannot read background: {arg}")
            s = max(W / img.shape[1], H / img.shape[0])
            img = cv2.resize(img, (math.ceil(img.shape[1] * s), math.ceil(img.shape[0] * s)),
                             interpolation=cv2.INTER_AREA)
            y0, x0 = (img.shape[0] - H) // 2, (img.shape[1] - W) // 2
            bg = img[y0:y0 + H, x0:x0 + W].astype(np.float32) * (1 - a.bg_dim)
        else:
            cols = [hex_bgr(c) for c in arg.split(",")] if arg else []
            if kind == "solid":
                bg = np.ones((H, W, 3), np.float32) * cols[0]
            elif kind in ("gradient", "radial"):
                if kind == "gradient":
                    u = yy / H
                else:
                    u = np.clip(np.hypot(xx - W / 2, yy - H * .42) / (H * .6), 0, 1)
                pos = np.linspace(0, 1, len(cols))
                bg = np.dstack([np.interp(u, pos, [c[j] for c in cols]) for j in range(3)])
            else:                      # reference navy
                pos, c = [0, .3, .65, 1], ["#012338", "#022034", "#001322", "#000f1c"]
                c = [hex_bgr(v) for v in c]
                bg = np.dstack([np.interp(yy / H, pos, [v[j] for v in c]) for j in range(3)])
        bg = self.texture(bg.astype(np.float32), xx, yy)
        bg = np.clip(bg, 0, 255).astype(np.uint8)
        mask = np.zeros((H, W), np.uint8)
        if a.floor != "none":
            col = hex_bgr(a.floor)
            S = 2
            big = cv2.resize(bg, (W * S, H * S))
            ang = np.linspace(0, 2 * np.pi, 360, endpoint=False)
            if a.floor_shape == "square":
                q = self.DISC_R * .82
                X = np.array([-q, q, q, -q])
                Y = np.array([-q, -q, q, q])
            else:
                X, Y = self.DISC_R * np.cos(ang), self.DISC_R * np.sin(ang)

            def poly(z):
                sx, sy, _, _ = self.project(X, Y, z)
                return np.round(np.c_[sx, sy] * S).astype(np.int32)

            for z in range(-36, 0, 2):
                cv2.fillPoly(big, [poly(z)], (col * (.66 + .1 * (z + 36) / 36)).tolist(), cv2.LINE_AA)
            top = np.zeros((H * S, W * S), np.uint8)
            cv2.fillPoly(top, [poly(0)], 255, cv2.LINE_AA)
            shade = np.clip(1.03 - .11 * (xx / W - .25) - .06 * (yy / H - .6), .85, 1.04)
            face = np.clip(col[None, None] * shade[..., None], 0, 255).astype(np.uint8)
            face = cv2.resize(face, (W * S, H * S))
            al = (top.astype(np.float32) / 255)[..., None]
            big = (big * (1 - al) + face * al).astype(np.uint8)
            bg = cv2.resize(big, (W, H), interpolation=cv2.INTER_AREA)
            mask = cv2.resize(top, (W // 4, H // 4), interpolation=cv2.INTER_AREA)
        return bg, mask.astype(np.float32) / 255

    def texture(self, bg, xx, yy):
        a, W, H, k = self.a, self.W, self.H, self.k
        name, s = a.texture, a.texture_strength
        rs = np.random.RandomState(a.seed or 1)
        layer = np.zeros((H, W), np.float32)
        if name == "grain":
            return bg + (rs.randn(H, W).astype(np.float32) * 9 * s)[..., None]
        if name == "paper":
            n = sum(cv2.resize(rs.randn(H // d, W // d).astype(np.float32), (W, H)) * w
                    for d, w in ((2, 4), (8, 5), (40, 7)))
            return bg + (n * s)[..., None]
        if name == "stars":
            for _ in range(420):
                cv2.circle(layer, (rs.randint(W), rs.randint(H)), int(rs.choice([1, 1, 2, 3]) * k),
                           float(rs.uniform(.2, 1)), -1, cv2.LINE_AA)
        elif name == "grid":
            g = max(int(90 * k), 8)
            layer[::g] = layer[:, ::g] = .18
            layer[1::g] = layer[:, 1::g] = .18
        elif name == "dots":
            g = max(int(60 * k), 8)
            for y in range(g // 2, H, g):
                for x in range(g // 2, W, g):
                    cv2.circle(layer, (x, y), max(int(3 * k), 1), .25, -1, cv2.LINE_AA)
        elif name == "waves":
            layer = (np.sin((yy + 60 * k * np.sin(xx / (150 * k))) / (22 * k)) * .5 + .5) ** 6 * .14
        elif name == "bokeh":
            for _ in range(45):
                cv2.circle(layer, (rs.randint(W), rs.randint(H)), int(rs.randint(20, 90) * k),
                           float(rs.uniform(.05, .2)), -1, cv2.LINE_AA)
            layer = cv2.GaussianBlur(layer, (0, 0), 7 * k)
        al = np.clip(layer * s, 0, 1)[..., None]
        return bg * (1 - al) + 255 * al

    # ---- beads
    def sprite(self, color, r, fx, fy):
        key = (color, r, fx, fy)
        sp = self.cache.get(key)
        if sp is None:
            rad = r / 4
            n = int(math.ceil(rad)) * 2 + 3
            yy, xx = np.mgrid[0:n, 0:n].astype(np.float32)
            dx = (xx - n // 2 - fx / 4) / rad
            dy = (yy - n // 2 - fy / 4) / rad
            d = np.hypot(dx, dy)
            alpha = np.clip((1 - d) * rad + .5, 0, 1)
            nz = np.sqrt(np.clip(1 - d * d, 0, 1))
            lx, ly, lz = -.45, -.6, .66
            diff = np.clip(dx * lx + dy * ly + nz * lz, 0, 1)
            spec = diff ** 18 * (0 if self.a.flat else .65)
            light = np.ones_like(diff) if self.a.flat else .55 + .6 * diff
            rgb = np.clip(np.array(color, np.float32) * light[..., None]
                          + 255 * spec[..., None], 0, 255)
            sp = ((rgb * alpha[..., None] * 255).astype(np.uint16),
                  (255 - alpha * 255).astype(np.uint16)[..., None], n // 2)
            self.cache[key] = sp
        return sp

    def colors(self, ring, t):
        mode, n = self.a.color_mode, len(ring["pts"])
        st = self.stops
        if mode == "ring":
            cols = np.tile(gradient(st, 1 - ring["outer"]), (n, 1))
        elif mode == "alternate":
            cols = np.tile(st[ring["i"] % len(st)], (n, 1))
        elif mode == "beads":
            cols = np.array([st[(j // 3) % len(st)] for j in range(n)])
        else:                          # "around" / "spin": multicolour along each outline
            shift = ring["outer"] * .35 + (t * .15 if mode == "spin" else 0)
            loop = st + [st[0]]
            cols = np.array([gradient(loop, (f + shift) % 1) for f in ring["frac"]])
        return [tuple(int(v) for v in c) for c in (cols // 6 * 6 + 3).clip(0, 255)]

    def draw_shadows(self, img, hs):
        a = self.a
        if a.floor == "none" or a.shadow <= 0:
            return
        h4, w4 = self.floor_mask.shape
        keep = np.ones((h4, w4), np.float32)
        for ring, h in zip(self.rings, hs):
            m = np.zeros((h4, w4), np.uint8)
            thick = max(1, int(round(ring["r"] * 2 * self.k / 4)))
            polys = []
            for p in ring["parts"]:
                sx, sy, _, _ = self.project(p[:, 0] + .54 * h, p[:, 1] + .46 * h, 0)
                polys.append(np.round(np.c_[sx, sy] * 4).astype(np.int32))   # /4 res, 4 bits
            cv2.polylines(m, polys, True, 255, thick, cv2.LINE_AA, 4)
            m = cv2.GaussianBlur(m, (0, 0), (.6 + h / 500) * max(self.k, .5))
            keep *= 1 - m.astype(np.float32) / 255 * a.shadow
        dark = (1 - keep) * self.floor_mask
        ys, xs = np.nonzero(dark > .004)
        if not len(ys):
            return
        y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
        d = cv2.resize(dark[y0:y1, x0:x1], ((x1 - x0) * 4, (y1 - y0) * 4))
        roi = img[y0 * 4:y1 * 4, x0 * 4:x1 * 4]
        roi[:] = (roi * (1 - d[..., None])).astype(np.uint8)

    def frame(self, t):
        img = self.base.copy()
        hs = [self.height(r, t) for r in self.rings]
        self.draw_shadows(img, hs)
        beads = []
        for ring, h in zip(self.rings, hs):
            p = ring["pts"]
            near = max(0.0, 1 - h / (self.DROP * self.a.height))
            sx, sy, depth, f = self.project(p[:, 0], p[:, 1], h + ring["r"], near)
            rq = np.round(ring["r"] * f * self.k * 4).astype(int)
            qx, qy = np.round(sx * 4).astype(int), np.round(sy * 4).astype(int)
            beads += zip(depth.tolist(), qx.tolist(), qy.tolist(), rq.tolist(), self.colors(ring, t))
        beads.sort(key=lambda b: -b[0])         # far ones first
        H, W = img.shape[:2]
        for _, qx, qy, rq, color in beads:
            src, inv, half = self.sprite(color, max(rq, 2), qx % 4, qy % 4)
            x0, y0 = qx // 4 - half, qy // 4 - half
            n = inv.shape[0]
            if x0 < 0 or y0 < 0 or x0 + n > W or y0 + n > H:
                continue
            roi = img[y0:y0 + n, x0:x0 + n]
            roi[:] = (roi * inv + src) // 255
        return img

    def render(self, idx):
        a = self.a
        t = idx / a.fps
        if a.motion_blur <= 1:
            return self.frame(t)
        acc = sum(self.frame(t + j / a.motion_blur * .7 / a.fps).astype(np.uint16)
                  for j in range(a.motion_blur))
        return (acc // a.motion_blur).astype(np.uint8)


# ---------------------------------------------------------------- audio
NOTE = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def midi(name):
    name = name.strip()
    try:
        v, rest = NOTE[name[0].upper()], name[1:]
        while rest[0] in "#b":
            v += 1 if rest[0] == "#" else -1
            rest = rest[1:]
        return 12 * (int(rest) + 1) + v
    except (KeyError, IndexError, ValueError):
        raise SystemExit(f"Bad note '{name}' (examples: C4, F#3, Bb5)")


def note_list(a):
    """One frequency per ring, centre first (centre = highest, like the reference)."""
    if a.melody:                                    # written outer -> centre
        m = [midi(n) for n in a.melody.split(",")]
        outer_first = [m[i % len(m)] for i in range(a.rings)]
    else:
        sc = SCALES[a.scale]
        root = midi(a.root)
        outer_first = [root + 12 * (i // len(sc)) + sc[i % len(sc)] for i in range(a.rings)]
    return [440 * 2 ** ((n + 12 * a.octave - 69) / 12) for n in outer_first[::-1]]


def load_sample(path):
    raw = subprocess.run([ffmpeg_exe(), "-v", "error", "-i", path, "-ac", "1", "-ar", str(SR),
                          "-f", "f32le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).astype(float)


def synth(a, freq, sample=None):
    if sample is not None:                          # pitch-shift: file is treated as C4
        step = freq / 261.63
        pos = np.arange(0, len(sample) - 1, step)
        return np.interp(pos, np.arange(len(sample)), sample)
    name, _, arg = a.sound.partition(":")
    if name == "harmonics":                         # harmonics:1=1,2.5=0.4,4=0.2
        p = [(float(k), float(v), 1) for k, v in (x.split("=") for x in arg.split(","))]
        d = dict(p=p, decay=.5, attack=.004)
    else:
        d = SOUNDS[name]
    decay = d["decay"] * a.decay
    n = int(SR * min(decay * 5, 6))
    t = np.arange(n) / SR
    rs = np.random.RandomState(int(freq * 10) % 100000)
    if d.get("karplus"):
        N = max(2, int(SR / freq))
        buf = rs.uniform(-1, 1, N)
        out = np.zeros(n)
        loss = 10 ** (-3 / (freq * decay * 2))
        mix = min(.5, .5 / max(a.brightness, .05))
        for i in range(n):
            j = i % N
            out[i] = buf[j]
            buf[j] = loss * ((1 - mix) * buf[j] + mix * buf[(j + 1) % N])
        return out
    out = np.zeros(n)
    f_t = 1 + d.get("bend", 0) * np.exp(-t / .025)
    phase = 2 * np.pi * freq * np.cumsum(f_t) / SR
    for ratio, amp, dm in d["p"]:
        if freq * ratio > SR / 2.2:
            continue
        if ratio > 1.01:
            amp *= a.brightness
        out += amp * np.sin(phase * ratio) * np.exp(-t / (decay * dm))
    if d.get("click"):
        m = int(SR * .006)
        out[:m] += rs.uniform(-1, 1, m) * np.linspace(1, 0, m) * d["click"]
    out *= np.minimum(1, t / d["attack"])
    out[-500:] *= np.linspace(1, 0, min(500, n))
    return out


def make_audio(a, scene, path):
    total = int(a.duration * SR)
    mix = np.zeros((total + SR * 7, 2))
    sample = load_sample(a.sound.split(":", 1)[1]) if a.sound.startswith("sample:") else None
    freqs = note_list(a)
    N = len(scene.rings)
    for ring, f in zip(scene.rings, freqs):
        wav = synth(a, f, sample)
        wav = wav / (np.abs(wav).max() or 1) * (1 - .25 * (1 - ring["outer"]))
        pan = (ring["i"] / max(N - 1, 1) - .5) * .35 * (-1 if ring["i"] % 2 else 1)
        k = 0
        while True:
            # first landing is strummed (centre -> outside), as in the reference audio
            t = scene.t_hit + k * ring["T"] + (a.strum * ring["i"] / max(N - 1, 1) if k == 0 else 0)
            if t >= a.duration:
                break
            s = int(max(t, 0) * SR)
            e = min(s + len(wav), len(mix))
            mix[s:e, 0] += wav[:e - s] * (1 - pan)
            mix[s:e, 1] += wav[:e - s] * (1 + pan)
            k += 1
    mix = mix[:total]
    if a.reverb > 0:
        rs = np.random.RandomState(7)
        m = int(SR * 1.4)
        size = 1 << int(math.ceil(math.log2(total + m)))
        env = np.exp(-np.arange(m) / (SR * .32))
        for ch in range(2):
            ir = rs.randn(m) * env
            ir /= np.sqrt((ir ** 2).sum())
            wet = np.fft.irfft(np.fft.rfft(mix[:, ch], size) * np.fft.rfft(ir, size), size)[:total]
            mix[:, ch] += wet * a.reverb
    mix = np.tanh(mix / (np.percentile(np.abs(mix), 99.7) * 1.4 + 1e-9))
    mix *= .9 * a.volume / (np.abs(mix).max() + 1e-9)
    fade = min(int(SR * .5), total)
    mix[-fade:] *= np.linspace(1, 0, fade)[:, None]
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(mix, -1, 1) * 32767).astype("<i2").tobytes())


# ---------------------------------------------------------------- main
_scene = None


def _init(a):
    global _scene
    cv2.setNumThreads(1)
    _scene = Scene(a)


def _work(i):
    return _scene.render(i).tobytes()


def parse():
    p = argparse.ArgumentParser(description="Bouncing bead-shape video generator",
                                formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    g = p.add_argument_group("output")
    g.add_argument("-o", "--output", default="video.mp4")
    g.add_argument("--duration", type=float, default=30, help="seconds")
    g.add_argument("--fps", type=int, default=60)
    g.add_argument("--res", type=int, default=1080, help="width; height is 16:9 of it")
    g.add_argument("--preview", action="store_true", help="fast 540x960 30fps draft")
    g.add_argument("--still", type=float, help="save one PNG at this time instead of a video")
    g.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    g.add_argument("--motion-blur", type=int, default=1, help="1=off, 3=smooth (3x slower)")
    g.add_argument("--seed", type=int, default=0, help="for shape 'random' and textures")
    g.add_argument("--list", action="store_true", help="show all presets and exit")
    g = p.add_argument_group("shape")
    g.add_argument("--shape", default="tulip", help="see --list; 'a|b' alternates rings")
    g.add_argument("--rings", type=int, default=13)
    g.add_argument("--size", type=float, default=1.0, help="outer ring size")
    g.add_argument("--bead", type=float, default=8.0, help="bead radius (px at 1080)")
    g.add_argument("--gap", type=float, default=1.6, help="bead spacing in radii")
    g = p.add_argument_group("colour and background")
    g.add_argument("--palette", choices=PALETTES, default="rainbow")
    g.add_argument("--colors", help='own colours, outer to centre: "#ff0000,#00ff00"')
    g.add_argument("--color-mode", default="ring",
                   choices=["ring", "around", "spin", "alternate", "beads"])
    g.add_argument("--flat", action="store_true", help="flat dots instead of glossy beads")
    g.add_argument("--bg", default="default",
                   help="default | solid:#hex | gradient:#a,#b | radial:#in,#out | image:path")
    g.add_argument("--bg-dim", type=float, default=0.0, help="darken image background 0-1")
    g.add_argument("--texture", choices=TEXTURES, default="none")
    g.add_argument("--texture-strength", type=float, default=1.0)
    g.add_argument("--floor", default="#f6efe0", help="platform colour, or 'none'")
    g.add_argument("--floor-shape", choices=["disc", "square"], default="disc")
    g.add_argument("--shadow", type=float, default=.17, help="0 disables")
    g = p.add_argument_group("physics")
    g.add_argument("--period", type=float, default=2.99, help="outer ring bounce period (s)")
    g.add_argument("--spread", type=float, default=.333, help="outer minus centre period (s)")
    g.add_argument("--height", type=float, default=1.0, help="drop height multiplier")
    g.add_argument("--skip", type=float, default=.34, help="start this far into the first fall")
    g = p.add_argument_group("sound")
    g.add_argument("--sound", default="kalimba",
                   help=f"{' | '.join(SOUNDS)} | harmonics:1=1,3=.4 | sample:hit.wav")
    g.add_argument("--scale", choices=SCALES, default="tulip")
    g.add_argument("--root", default="F3", help="lowest note (outer ring)")
    g.add_argument("--melody", help="own notes, outer to centre: C3,E3,G3,C4")
    g.add_argument("--octave", type=int, default=0, help="shift, e.g. -1 or 1")
    g.add_argument("--decay", type=float, default=1.0, help="<1 short/tight, >1 long")
    g.add_argument("--brightness", type=float, default=1.0, help="overtone level")
    g.add_argument("--strum", type=float, default=.32, help="first-hit roll (s), 0 = chord")
    g.add_argument("--reverb", type=float, default=.18)
    g.add_argument("--volume", type=float, default=1.0)
    a = p.parse_args()
    if a.list:
        print("shapes  :", ", ".join(SHAPES))
        print("palettes:", ", ".join(PALETTES))
        print("sounds  :", ", ".join(SOUNDS), ", harmonics:..., sample:file")
        print("scales  :", ", ".join(SCALES))
        print("textures:", ", ".join(TEXTURES))
        sys.exit()
    if a.preview:
        a.res, a.fps = 540, 30
    name = a.sound.split(":")[0]
    if name not in SOUNDS and name not in ("harmonics", "sample"):
        p.error(f"unknown sound '{a.sound}'")
    if a.rings < 1 or a.duration <= 0 or a.spread >= a.period or a.res < 180 or a.res % 2:
        p.error("check --rings / --duration / --spread / --res")
    return a


def main():
    a = parse()
    scene = Scene(a)
    if a.still is not None:
        out = os.path.splitext(a.output)[0] + ".png"
        cv2.imwrite(out, scene.render(int(a.still * a.fps)))
        print("saved", out)
        return
    frames = int(round(a.duration * a.fps))
    start = time.time()
    with tempfile.TemporaryDirectory() as tmp:
        wav = os.path.join(tmp, "audio.wav")
        print("Making sound...")
        make_audio(a, scene, wav)
        cmd = [ffmpeg_exe(), "-y", "-v", "error",
               "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{scene.W}x{scene.H}",
               "-r", str(a.fps), "-i", "-", "-i", wav,
               "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
               "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
               "-c:v", "libx264", "-preset", "medium", "-crf", "17",
               "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", a.output]
        enc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        pool = mp.Pool(a.workers, _init, (a,)) if a.workers > 1 else None
        try:
            batch = a.workers * 4          # batches keep memory use bounded
            for b in range(0, frames, batch):
                ids = range(b, min(b + batch, frames))
                data = pool.map(_work, ids) if pool else (scene.render(i).tobytes() for i in ids)
                for d in data:
                    enc.stdin.write(d)
                done = ids[-1] + 1
                print(f"\rRendering {done}/{frames} ({done * 100 // frames}%)", end="", flush=True)
        finally:
            if pool:
                pool.close()
                pool.join()
            enc.stdin.close()
            enc.wait()
    if enc.returncode:
        raise SystemExit("\nffmpeg failed")
    print(f"\nSaved {a.output} in {time.time() - start:.0f}s")


if __name__ == "__main__":
    mp.freeze_support()
    main()
