#!/usr/bin/env python3
"""Gerador procedural de árvores 128x128, 12 quadros de vento, para o Godot.

Uso:  python3 -I scripts/arte/gen_arvores_128.py [especie ...]
Saída: arte/godot/arvores/<especie>_<NN>.png (NN=01..12) + _folha_contato.png

Método: cada árvore é feita de primitivas (blobs de folhagem, traços de tronco/galho).
Cada primitiva é avaliada por pixel com distância contínua, então um deslocamento
fracionário (subpixel) muda a borda. Cada camada/cacho balança com fase própria
(onda que atravessa a copa, atraso por camada, flutter por cacho). A raiz fica fixa.
Alpha só 0/255, paleta por rampas de tons, sem antialiasing. Determinístico.
"""
import math, random, sys, hashlib, os
import numpy as np
from PIL import Image

W = H = 128
NF = 12
BASEY = 121
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'arte', 'godot', 'arvores')
OUT = os.path.normpath(OUT)


def hx(s):
    s = s.lstrip('#')
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


RAMPS = {k: [hx(c) for c in v] for k, v in {
    'carv':   ['#0e2a1b', '#15402a', '#1f5a33', '#2c7539', '#40923f', '#62ad48', '#8fcb5a', '#c2e684'],
    'outo':   ['#3a1408', '#5c200e', '#872f12', '#b04a18', '#d56f20', '#ec9a2d', '#f6c042', '#fce17a'],
    'bleaf':  ['#1b4422', '#2a6429', '#3f8337', '#5fa344', '#84c056', '#aadb70', '#cff08f'],
    'bwhite': ['#34364a', '#62667c', '#979cae', '#c6cad7', '#e8ebf1', '#ffffff'],
    'bmark':  ['#16161e', '#2a2a36', '#3c3c4a'],
    'bark':   ['#26130a', '#3a2010', '#53301a', '#6f4322', '#8e5c30', '#b07b43'],
    'pine':   ['#0a281e', '#0e3a28', '#145034', '#1d6a40', '#2b8648', '#43a352', '#6bc064'],
    'snow':   ['#5a7694', '#8aa6c3', '#b9cfe4', '#e0ecf7', '#ffffff'],
    'cyp':    ['#09271f', '#0e3a2c', '#154f3a', '#1e6a46', '#2b8654', '#42a266', '#6dc07c'],
    'wil':    ['#2a5420', '#3f7529', '#5a9533', '#7cb441', '#a1cf57', '#c5e67a', '#e1f6a6'],
    'dead':   ['#1c1310', '#30211a', '#4a3326', '#68493a', '#8a6648', '#ab8564'],
    'leafo':  ['#5c200e', '#b04a18', '#ec9a2d'],
}.items()}

OUTLINE = {'carv': '#091b11', 'outo': '#2a0e06', 'bleaf': '#1a1a24', 'pine': '#06190f',
           'pinen': '#06190f', 'cyp': '#06190f', 'wil': '#16300f', 'dead': '#120c09'}

LX, LY, LZ = -0.55, -0.62, 0.56
_n = math.sqrt(LX * LX + LY * LY + LZ * LZ)
LX, LY, LZ = LX / _n, LY / _n, LZ / _n

YY, XX = np.mgrid[0:H, 0:W].astype(np.float64)
XX += 0.5
YY += 0.5
BAYER = (np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]) + 0.5) / 16 - 0.5


def hash01(ix, iy, seed):
    h = (ix.astype(np.int64) * 73856093) ^ (iy.astype(np.int64) * 19349663) ^ ((seed * 83492791) & 0x7fffffff)
    h &= 0x7fffffff
    h = ((h ^ (h >> 13)) * 1274126177) & 0x7fffffff
    h ^= h >> 16
    return (h & 0xffff) / 65535.0


def h1(i, seed):
    return float(hash01(np.array([i]), np.array([0]), seed)[0])


def bayer(lx, ly):
    return BAYER[(ly.astype(np.int64)) & 3, (lx.astype(np.int64)) & 3]


class Canvas:
    def __init__(self):
        self.ramp = np.full((H, W), -1, np.int16)
        self.lvl = np.zeros((H, W), np.int16)
        self.id = np.full((H, W), -1, np.int32)
        self.names = list(RAMPS.keys())
        self.cur = 0

    def newid(self):
        self.cur += 1
        return self.cur

    def paint(self, mask, ramp, v, dith, ident):
        n = len(RAMPS[ramp])
        lv = np.floor(v * n + dith).astype(np.int64)
        lv = np.clip(lv, 0, n - 1)
        self.ramp[mask] = self.names.index(ramp)
        self.lvl[mask] = lv[mask]
        self.id[mask] = ident

    def finish(self, outline, sep=1.0):
        op = self.ramp >= 0
        idm = self.id
        # sombra de separação: pixel atrás de um elemento à frente (cima/esquerda)
        def sh(a, dy, dx, fill=-1):
            r = np.full_like(a, fill)
            ys = slice(max(dy, 0), H + min(dy, 0))
            yd = slice(max(-dy, 0), H + min(-dy, 0))
            xs = slice(max(dx, 0), W + min(dx, 0))
            xd = slice(max(-dx, 0), W + min(-dx, 0))
            r[ys, xs] = a[yd, xd]
            return r
        # sh(a,dy,dx)[y,x] = a[y-dy, x-dx]
        d1 = ((sh(idm, 1, 0) > idm) | (sh(idm, 0, 1) > idm)) & op
        d2 = ((sh(idm, 2, 0) > idm) | (sh(idm, 0, 2) > idm) | (sh(idm, 2, 2) > idm)) & op
        lvl = self.lvl.astype(np.int64)
        if sep > 0:
            lvl = lvl - d1.astype(np.int64) - (d2 & ~d1).astype(np.int64) * (1 if sep < 1.5 else 1)
        lvl = np.maximum(lvl, 0)
        img = np.zeros((H, W, 4), np.uint8)
        for ri, nm in enumerate(self.names):
            m = self.ramp == ri
            if not m.any():
                continue
            pal = np.array(RAMPS[nm], np.uint8)
            img[m, :3] = pal[np.minimum(lvl[m], len(pal) - 1)]
        img[op, 3] = 255
        # contorno externo 4-conectado
        o = np.zeros_like(op)
        o[1:, :] |= op[:-1, :]
        o[:-1, :] |= op[1:, :]
        o[:, 1:] |= op[:, :-1]
        o[:, :-1] |= op[:, 1:]
        o &= ~op
        img[o, :3] = hx(outline)
        img[o, 3] = 255
        return img


def blob(cv, cx, cy, rx, ry, ox, oy, ramp, seed, bias=0.0, edge=0.16, tex=(3, 3), texamp=0.34,
         grad=None, snow=None, dithamp=0.55, ident=None):
    cxo, cyo = cx + ox, cy + oy
    nx = (XX - cxo) / rx
    ny = (YY - cyo) / ry
    rr = np.hypot(nx, ny)
    ang = np.arctan2(ny, nx)
    s1, s2, s3 = (seed * 1.713) % 6.283, (seed * 2.377) % 6.283, (seed * 3.911) % 6.283
    e = 1 + edge * (0.5 * np.sin(3 * ang + s1) + 0.3 * np.sin(5 * ang + s2) + 0.2 * np.sin(8 * ang + s3))
    mask = rr < e
    if not mask.any():
        return
    nn = np.clip(rr / e, 0, 1)
    nz = np.sqrt(1 - nn * nn)
    nxn, nyn = nx / e, ny / e
    lit = nxn * LX + nyn * LY + nz * LZ
    lx = np.floor(XX - round(cxo))
    ly = np.floor(YY - round(cyo))
    nz_ = hash01(np.floor(lx / tex[0]), np.floor(ly / tex[1]), seed)
    v = 0.36 + 0.56 * lit + bias + (nz_ - 0.5) * texamp
    v = v + np.where((nz_ > 0.86) & (lit > -0.1), 0.16, 0.0)
    if grad is not None:
        gy, gr, ga = grad
        v = v + np.clip((gy - YY) / gr, -1, 1) * ga
    ident = ident if ident is not None else cv.newid()
    d = bayer(lx, ly) * dithamp
    if snow is not None:
        up = (-nyn) > snow[0]
        sm = mask & up & (hash01(np.floor(lx / 2), np.floor(ly / 2), seed + 7) > 0.18)
        cv.paint(mask & ~sm, ramp, v, d, ident)
        cv.paint(sm, 'snow', v + 0.12, d, ident)
    else:
        cv.paint(mask, ramp, v, d, ident)


def stroke(cv, pts, hws, ramp, seed, bias=0.0, serr=0.0, texamp=0.3, grad=None, snow=None,
           marks=None, dithamp=0.4, ident=None, light=True, tubiness=1.0):
    ident = ident if ident is not None else cv.newid()
    cum = 0.0
    for i in range(len(pts) - 1):
        ax, ay = pts[i]
        bx, by = pts[i + 1]
        abx, aby = bx - ax, by - ay
        sl = math.hypot(abx, aby)
        if sl < 1e-6:
            continue
        ux, uy = abx / sl, aby / sl
        px, py = XX - ax, YY - ay
        t = np.clip((px * ux + py * uy) / sl, 0, 1)
        qx, qy = px - t * abx, py - t * aby
        dist = np.hypot(qx, qy)
        a = cum + t * sl
        hw = hws[i] + (hws[i + 1] - hws[i]) * t
        if serr > 0:
            nz_ = hash01(np.floor(a / 2.0), np.floor(t * 0 + i), seed)
            hw = hw * (1 + serr * (nz_ - 0.5) * 2)
        mask = dist < hw
        if mask.any():
            cr = -uy * px + ux * py  # distância assinada perpendicular
            s = np.clip(cr / np.maximum(hw, 1e-3), -1, 1)
            pnx, pny = -uy, ux
            nxn, nyn = pnx * s * tubiness, pny * s * tubiness
            nz = np.sqrt(np.clip(1 - nxn * nxn - nyn * nyn, 0, 1))
            lit = nxn * LX + nyn * LY + nz * LZ
            ci = np.floor(cr / 1.6)
            cj = np.floor(a / 4.0)
            n1 = hash01(ci, cj, seed)
            v = 0.42 + 0.5 * lit + bias + (n1 - 0.5) * texamp
            v = v - np.where(n1 > 0.88, 0.22, 0.0)
            if grad is not None:
                gy, gr, ga = grad
                v = v + np.clip((gy - YY) / gr, -1, 1) * ga
            lx = np.floor(XX)
            ly = np.floor(YY)
            d = bayer(lx, ly) * dithamp
            mk = None
            if marks is not None:
                row = np.floor(a / 3.0)
                rv = hash01(row, row * 0 + 3, seed + 5)
                r2 = hash01(row, row * 0 + 9, seed + 6)
                r3 = hash01(row, row * 0 + 11, seed + 8)
                lo = -1 + r2 * 1.4
                mk = mask & (rv < marks) & (s > lo) & (s < lo + 0.5 + r3 * 0.9)
            if snow is not None:
                sm = mask & ((-nyn) > snow) & (hash01(np.floor(XX / 2), np.floor(YY / 2), seed + 9) > 0.15)
                cv.paint(mask & ~sm, ramp, v, d, ident)
                cv.paint(sm, 'snow', v + 0.15, d, ident)
            else:
                cv.paint(mask, ramp, v, d, ident)
            if mk is not None:
                cv.paint(mk, 'bmark', v * 0.7 + 0.3, d * 0, ident)
        cum += sl


def wind(t, ph=0.0):
    return math.sin(t - ph) + 0.35 * math.sin(2 * t - 1.7 * ph + 0.8)


def flut(t, phi, a=0.7):
    return a * math.sin(t + phi), a * 0.55 * math.sin(2 * t + 1.3 * phi)


def bez(p0, p1, p2, n):
    out = []
    for i in range(n + 1):
        u = i / n
        out.append(((1 - u) ** 2 * p0[0] + 2 * (1 - u) * u * p1[0] + u * u * p2[0],
                    (1 - u) ** 2 * p0[1] + 2 * (1 - u) * u * p1[1] + u * u * p2[1]))
    return out


# ---------------------------------------------------------------- copas redondas
def make_canopy(rng, cx, cy, RX, RY, ring_n, ring_r, mid_n, mid_r, front_n, front_r):
    L = []
    for i in range(ring_n):
        a = 2 * math.pi * (i + rng.uniform(-0.25, 0.25)) / ring_n
        r = rng.uniform(*ring_r)
        k = 0.8
        x = cx + math.cos(a) * (RX - r * 0.5) * k
        y = cy + math.sin(a) * (RY - r * 0.5) * k
        L.append((0, x, y, r))
    for _ in range(mid_n):
        r = rng.uniform(*mid_r)
        a = rng.uniform(0, 2 * math.pi)
        d = math.sqrt(rng.uniform(0, 1)) * 0.85
        L.append((1, cx + math.cos(a) * (RX - r) * d, cy + math.sin(a) * (RY - r) * d, r))
    for _ in range(front_n):
        r = rng.uniform(*front_r)
        a = rng.uniform(0, 2 * math.pi)
        d = math.sqrt(rng.uniform(0, 1)) * 0.9
        y = cy + math.sin(a) * (RY - r) * d
        y -= 0.15 * RY * rng.random()
        L.append((2, cx + math.cos(a) * (RX - r) * d, y, r))
    L.sort(key=lambda b: (b[0], b[2]))
    return L


def draw_round_tree(cv, f, spec):
    t = 2 * math.pi * f / NF
    rng = random.Random(spec['seed'])
    ramp = spec['ramp']
    A = spec['A']
    topy = spec['topy']
    # tronco
    tr = spec['trunk']
    pts, hws = [], []
    for (x, y, hw) in tr:
        h = max(0, (BASEY - y) / (BASEY - topy))
        pts.append((x + 0.35 * sway(t, h, 0.0, A, 2.2), y))
        hws.append(hw)
    stroke(cv, pts, hws, 'bark', spec['seed'] + 1, bias=0.0, texamp=0.4, dithamp=0.3)
    for (x0, y0, x1, y1, hw0, hw1) in spec['roots']:
        stroke(cv, [(x0, y0), (x1, y1)], [hw0, hw1], 'bark', spec['seed'] + 2, texamp=0.3)
    for (x0, y0, x1, y1, hw0, hw1) in spec['limbs']:
        h = max(0, (BASEY - y1) / (BASEY - topy))
        stroke(cv, [(x0, y0), ((x0 + x1) / 2 + 0.2 * sway(t, h, 0.1, A, 1.5), (y0 + y1) / 2),
                    (x1 + 0.5 * sway(t, h, 0.2, A, 1.5), y1)], [hw0, (hw0 + hw1) / 2, hw1], 'bark',
               spec['seed'] + 3, texamp=0.35, dithamp=0.3)
    canopy = make_canopy(rng, **spec['canopy'])
    for (lay, ex, ey, er) in spec.get('extra', []):
        canopy.append((lay, ex, ey, er))
    canopy.sort(key=lambda b: (b[0], b[2]))
    cyc = spec['canopy']['cy']
    ryc = spec['canopy']['RY']
    bias_l = [-0.24, -0.06, 0.06]
    for i, (layer, x, y, r) in enumerate(canopy):
        h = max(0, (BASEY - y) / (BASEY - topy))
        ph = layer * 0.55 + (x - 64) * 0.028
        ox = sway(t, h, ph, A, 1.2)
        fx, fy = flut(t, spec['seed'] * 0.3 + i * 1.7, 0.8)
        ox += fx
        oy = fy + 0.25 * sway(t, h, ph + 1.0, A, 1.2)
        blob(cv, x, y, r, r * rng.uniform(0.85, 1.0), ox, oy, ramp, spec['seed'] * 50 + i,
             bias=bias_l[layer], edge=0.17, grad=(cyc, ryc, 0.32))
    for k, (lx0, ly0, ln0) in enumerate(spec.get('fall', [])):
        u = (f / NF + k * 0.173) % 1.0
        fy_ = ly0 + u * ln0
        fx_ = lx0 + 7 * math.sin(2 * math.pi * u + k * 1.9) + 4 * u * (1 if k % 2 else -1)
        blob(cv, fx_, fy_, 2.6, 1.7 + 0.5 * math.sin(2 * math.pi * u * 2 + k), 0, 0, 'leafo', 950 + k, bias=0.05,
             edge=0.25, tex=(1, 1), texamp=0.5, dithamp=0)
    for (x, y, r, k) in spec.get('ground', []):
        blob(cv, x, y, r, r * 0.6, 0, 0, 'leafo', 900 + k, bias=0, edge=0.3, tex=(1, 1), texamp=0.4, dithamp=0)


def sway(t, h, ph, A, p=1.4):
    return A * (h ** p) * wind(t, ph)


CARV_TRUNK = [(64, 121, 10), (64, 112, 8.5), (63.5, 100, 7.2), (64, 88, 6.4), (64, 78, 5.8)]
CARV_ROOTS = [(63, 111, 47, 124, 4.6, 1.6), (65, 111, 81, 124, 4.6, 1.6), (62, 115, 56, 125, 3.2, 1.2),
              (66, 115, 73, 125, 3.2, 1.2)]
CARV_LIMBS = [(64, 90, 44, 66, 4.2, 2.2), (64, 88, 86, 63, 4.2, 2.2), (64, 80, 63, 56, 4.2, 2.4)]
CARV_CAN = dict(cx=64, cy=58, RX=60, RY=28, ring_n=14, ring_r=(13, 17), mid_n=16, mid_r=(10, 14),
                front_n=24, front_r=(8, 11))


def draw_carvalho(cv, f):
    draw_round_tree(cv, f, dict(seed=11, ramp='carv', A=6.4, topy=14, trunk=CARV_TRUNK, roots=CARV_ROOTS,
                                limbs=[(64, 90, 38, 72, 4.4, 2.2), (64, 88, 92, 70, 4.4, 2.2), (64, 80, 63, 62, 4.2, 2.4)], canopy=CARV_CAN))


def draw_outonal(cv, f):
    g = [(30, 124, 2.4, 1), (96, 125, 2.6, 2), (44, 126, 2.0, 3), (84, 126, 2.2, 4), (22, 122, 2.0, 5),
         (104, 123, 2.2, 6), (58, 127, 1.8, 7), (72, 127, 1.8, 8)]
    can = dict(cx=60, cy=42, RX=40, RY=44, ring_n=12, ring_r=(12, 16), mid_n=14, mid_r=(10, 13), front_n=20,
               front_r=(7, 10))
    extra = [(0, 92, 34, 14), (1, 96, 40, 11), (0, 30, 58, 11), (2, 88, 30, 8)]
    fall = [(30, 70, 50), (50, 76, 44), (70, 72, 48), (88, 68, 52), (100, 74, 46), (40, 80, 40), (78, 78, 42)]
    limbs = [(64, 90, 40, 62, 4.2, 2.2), (64, 88, 92, 56, 4.2, 2.2), (64, 80, 60, 50, 4.2, 2.4)]
    draw_round_tree(cv, f, dict(seed=27, ramp='outo', A=3.6, topy=14, trunk=CARV_TRUNK, roots=CARV_ROOTS,
                                limbs=limbs, canopy=can, extra=extra, fall=fall, ground=g))


# ---------------------------------------------------------------- bétula
def draw_betula(cv, f):
    t = 2 * math.pi * f / NF
    rng = random.Random(31)
    A = 4.4
    topy = 8
    xs = [(64, 121, 5.0), (63.5, 108, 4.3), (62, 95, 3.7), (62.5, 82, 3.2), (62, 70, 2.8)]
    pts = []
    hws = []
    for x, y, hw in xs:
        h = max(0, (BASEY - y) / (BASEY - topy))
        pts.append((x + 0.5 * sway(t, h, 0.0, A, 2.0), y))
        hws.append(hw)
    for tx, ty, w0 in [(46, 118, 3.4), (78, 119, 3.4)]:
        stroke(cv, [(64 + (tx - 64) * 0.2, 114), (tx, ty + 6)], [w0 * 0.6, 1.0], 'bark', 33, texamp=0.2)
    stroke(cv, pts, hws, 'bwhite', 32, texamp=0.25, marks=0.45, dithamp=0.3)
    limbs = [(62, 82, 46, 60, 2.4, 1.2), (62, 78, 80, 54, 2.4, 1.2), (62, 70, 60, 38, 2.2, 1.0),
             (62, 90, 80, 74, 1.8, 0.9), (62, 88, 46, 72, 1.8, 0.9)]
    for (x0, y0, x1, y1, h0, h1_) in limbs:
        h = max(0, (BASEY - y1) / (BASEY - topy))
        stroke(cv, [(x0, y0), ((x0 + x1) / 2, (y0 + y1) / 2), (x1 + 0.6 * sway(t, h, 0.2, A, 1.4), y1)],
               [h0, (h0 + h1_) / 2, h1_], 'bwhite', 34, texamp=0.2, marks=0.35, dithamp=0.2)
    can = make_canopy(rng, cx=64, cy=50, RX=30, RY=42, ring_n=12, ring_r=(6, 9), mid_n=8, mid_r=(5, 7),
                      front_n=8, front_r=(4, 6))
    for i, (layer, x, y, r) in enumerate(can):
        h = max(0, (BASEY - y) / (BASEY - topy))
        ph = layer * 0.5 + (x - 64) * 0.03
        ox = sway(t, h, ph, A, 1.1)
        fx, fy = flut(t, i * 1.9, 1.0)
        blob(cv, x, y, r, r * rng.uniform(0.85, 1.0), ox + fx, fy + 0.3 * ox, 'bleaf', 3100 + i,
             bias=[-0.18, -0.03, 0.1][layer], edge=0.2, tex=(2, 2), grad=(44, 40, 0.18))


# ---------------------------------------------------------------- pinho
def draw_pine(cv, f, snowy):
    t = 2 * math.pi * f / NF
    rng = random.Random(41 if not snowy else 42)
    A = 4.6
    topy = 8
    sn = (0.45,) if snowy else None
    stroke(cv, [(64, 121), (64, 100), (64, 70)], [6.2, 5.0, 3.6], 'bark', 43, texamp=0.4, dithamp=0.3)
    for (x1, y1) in [(50, 125), (78, 125)]:
        stroke(cv, [(64, 113), (x1, y1)], [4.0, 1.3], 'bark', 44, texamp=0.3)
    tiers = 6
    bi = 0
    for k in range(tiers):  # de baixo para cima: o de cima fica na frente
        yt = 87 - k * 14.0
        L = 44 - k * 6.4 + rng.uniform(-2, 2)
        wl, wr = 1 + rng.uniform(-0.16, 0.12), 1 + rng.uniform(-0.12, 0.18)
        lean = rng.uniform(-1.5, 1.5)
        h = (BASEY - yt) / (BASEY - topy)
        cx0 = 0.55 * A * h * wind(t, 0.45 * k) * 0.5
        stroke(cv, [(64 + cx0, yt + 2), (64 + cx0, yt + 17)], [L * 0.26, L * 0.36], 'pine', 4100 + k,
               bias=-0.45, texamp=0.2, dithamp=0.2, tubiness=0.2)
        rows = 3
        for r in range(rows):
            fr = (r + 1) / rows
            width = L * (0.22 + 0.78 * fr)
            yrow = yt + 6 + r * 7.5
            rxb = 8.0 + 2.0 * fr
            n = max(2, int(math.ceil(2 * width / (rxb * 1.25))) + 1)
            order = sorted(range(n), key=lambda i: -abs(i - (n - 1) / 2) + rng.uniform(-0.3, 0.3))
            for i in order:
                u = (i / (n - 1)) * 2 - 1
                x = 64 + lean + u * width * (wl if u < 0 else wr)
                edge = abs(u)
                y = yrow + 5.0 * edge ** 1.6 + rng.uniform(-0.8, 0.8) + rng.uniform(-2.6, 2.6) * edge
                ph = 0.45 * k + 0.35 * edge
                ox = cx0 + A * (h ** 1.1) * (0.5 + 0.5 * edge) * wind(t, ph) * 0.9
                oy = 1.2 * edge * math.sin(2 * t - ph * 1.2 + k + u)
                fx, fy = flut(t, bi * 1.9, 0.35)
                bi += 1
                blob(cv, x, y, rxb * (1.0 + 0.2 * edge) * rng.uniform(0.75, 1.15), (5.6 + 1.6 * fr) * rng.uniform(0.8, 1.15), ox + fx, oy + fy, 'pine', 4200 + bi,
                     bias=-0.1 + 0.13 * (1 - fr) + 0.06 * h, edge=0.3, tex=(2, 2), texamp=0.5, snow=sn,
                     grad=(yt + 4, 26, 0.18), dithamp=0.5)
    tip_x = 0.9 * A * wind(t, 0.45 * tiers + 0.3) * 0.9
    stroke(cv, [(64, 27), (65 + tip_x * 0.4, 17), (62 + tip_x, 5)], [4.5, 2.6, 0.8], 'pine', 4900, serr=0.5,
           snow=0.3 if snowy else None, texamp=0.3)
    for (bx, by, ex, ey) in [(65, 20, 72 + tip_x * 0.5, 15), (63, 14, 57 + tip_x * 0.6, 10), (64, 24, 56, 22)]:
        stroke(cv, [(bx, by), (ex, ey)], [1.8, 0.7], 'pine', 4950, serr=0.3, snow=0.3 if snowy else None)


# ---------------------------------------------------------------- cipreste
def draw_cipreste(cv, f):
    t = 2 * math.pi * f / NF
    rng = random.Random(51)
    A = 8.0
    topy = 8
    stroke(cv, [(64, 121), (64, 106), (64, 96)], [4.2, 3.4, 3.0], 'bark', 52, texamp=0.4, dithamp=0.3)
    stroke(cv, [(64, 114), (55, 124)], [3, 1.2], 'bark', 53)
    stroke(cv, [(64, 114), (73, 124)], [3, 1.2], 'bark', 54)
    rows = []
    for row in range(17):
        y = 108 - row * 6.0
        u = (y - 8) / 100.0
        wmax = 21 * math.sin(math.pi * min(1, max(0.03, u)) ** 0.82) + 3
        n = 1 + int(wmax / 8)
        for j in range(n):
            xo = (j - (n - 1) / 2) * (wmax * 2 / max(n, 1)) * 0.78 + rng.uniform(-3, 3) + 2.5 * math.sin(row * 0.9)
            rows.append((y + rng.uniform(-2, 2), 64 + xo, wmax, row))
    rows.sort(key=lambda r: (abs(r[1] - 64) < 8, r[0]))
    for i, (y, x, wmax, row) in enumerate(rows):
        h = max(0, (BASEY - y) / (BASEY - topy))
        ph = (BASEY - y) * 0.02 + (x - 64) * 0.015
        ox = sway(t, h, ph, A, 1.5)
        fx, fy = flut(t, i * 2.1, 1.1)
        rx = max(6.0, wmax * 0.55 + rng.uniform(-2.5, 2.5)) * (1 + 0.07 * math.sin(t + i))
        blob(cv, x, y, rx, 9.5 + rng.uniform(-1.5, 2.5), ox + fx, fy, 'cyp', 5100 + i,
             bias=-0.12 + 0.0, edge=0.16, tex=(2, 4), texamp=0.3, grad=(64, 60, 0.2))


# ---------------------------------------------------------------- salgueiro
def draw_salgueiro(cv, f):
    t = 2 * math.pi * f / NF
    rng = random.Random(61)
    A = 2.6
    topy = 14
    tr = [(63, 121, 11), (62, 110, 9.5), (60, 98, 8.0), (60, 86, 7.0), (61, 74, 6.0)]
    pts = [(x + 0.3 * sway(t, max(0, (BASEY - y) / 107), 0, A, 2), y) for x, y, _ in tr]
    stroke(cv, pts, [w for *_, w in tr], 'bark', 62, texamp=0.4, dithamp=0.3)
    for (x0, y0, x1, y1, a, b) in [(62, 112, 44, 125, 5, 1.6), (64, 112, 82, 125, 5, 1.6)]:
        stroke(cv, [(x0, y0), (x1, y1)], [a, b], 'bark', 63, texamp=0.3)
    for (x0, y0, x1, y1) in [(61, 80, 36, 52), (61, 76, 90, 50), (61, 74, 64, 44)]:
        h = max(0, (BASEY - y1) / 107)
        stroke(cv, [(x0, y0), ((x0 + x1) / 2, (y0 + y1) / 2 + 3), (x1 + 0.5 * sway(t, h, 0.2, A, 1.3), y1)],
               [4.2, 3.2, 2.2], 'bark', 64, texamp=0.35, dithamp=0.3)
    strands = []
    for i in range(60):
        a = (math.pi) * (i + rng.uniform(-0.3, 0.3)) / 59
        x0 = 64 - math.cos(a) * 40
        edgef = abs(x0 - 64) / 40
        y0 = 40 + math.sin(a) * 18 * (1 - 0.5 * edgef ** 2) + 4
        ln = rng.choice([rng.uniform(14, 30), rng.uniform(28, 46), rng.uniform(44, 66)]) * (0.6 + 0.5 * edgef)
        ln = min(ln, 118 - y0)
        strands.append((rng.random(), x0, y0, ln, i))
    strands.sort()
    can = make_canopy(rng, cx=64, cy=38, RX=48, RY=30, ring_n=14, ring_r=(12, 16), mid_n=12, mid_r=(10, 14),
                      front_n=12, front_r=(8, 11))
    back = [c for c in can if c[0] < 2]
    front = [c for c in can if c[0] == 2]

    def lay(L, base):
        for i, (layer, x, y, r) in enumerate(L):
            h = max(0, (BASEY - y) / 107)
            ox = sway(t, h, layer * 0.4 + (x - 64) * 0.025, A, 1.1)
            fx, fy = flut(t, i * 1.3, 0.6)
            blob(cv, x, y, r, r * 0.9, ox + fx, fy, 'wil', base + i, bias=[-0.2, -0.05, 0.05][layer], edge=0.18,
                 grad=(36, 30, 0.18))
    lay(back, 6100)
    for (dep, x0, y0, ln, i) in strands:
        N = 9
        pts, hws = [], []
        for k in range(N + 1):
            fr = k / N
            y = y0 + ln * fr
            ph = (x0 - 64) * 0.035 + fr * 1.2 + (i % 3) * 0.1
            dx = 4.8 * (fr ** 1.4) * wind(t, ph) + 0.8 * fr * math.sin(2 * t + i)
            pts.append((x0 + dx, y))
            hws.append(max(0.6, 2.0 + 1.0 * math.sin(fr * 9 + i) * 0.5 - fr * 0.9))
        stroke(cv, pts, hws, 'wil', 6500 + i, bias=-0.22 + 0.4 * dep, serr=0.45, texamp=0.45, dithamp=0.4,
               grad=(60, 70, 0.1), tubiness=0.8)
    lay(front, 6300)


# ---------------------------------------------------------------- árvore morta
def draw_morta(cv, f):
    t = 2 * math.pi * f / NF
    rng = random.Random(71)
    A = 8.0
    topy = 10
    tr = [(64, 121, 10), (65, 110, 8.6), (63.5, 98, 7.6), (62, 86, 6.8), (62, 74, 6.0), (63, 62, 5.0)]
    pts = []
    for x, y, _ in tr:
        h = max(0, (BASEY - y) / 111)
        pts.append((x + 0.5 * sway(t, h, 0, A, 2.0), y))
    for (x0, y0, x1, y1, a, b) in [(62, 112, 45, 125, 5.2, 1.5), (66, 112, 84, 125, 5.4, 1.6),
                                    (62, 116, 55, 126, 3.0, 1.0), (66, 116, 74, 126, 3.0, 1.0)]:
        stroke(cv, [(x0, y0), (x1, y1)], [a, b], 'dead', 72, texamp=0.4)
    stroke(cv, pts, [w for *_, w in tr], 'dead', 73, texamp=0.5, dithamp=0.3)
    blob(cv, 63, 98, 3.2, 5, 0, 0, 'dead', 74, bias=-0.55, edge=0.2, tex=(1, 1), texamp=0.1, dithamp=0)
    # rachaduras no tronco
    for (cx_, cy_, ln) in [(60, 112, 14), (67, 90, 16), (61, 76, 12), (65, 66, 8)]:
        cp = [(cx_ + 1.4 * math.sin(k * 1.7 + cy_), cy_ - ln * k / 4) for k in range(5)]
        stroke(cv, cp, [0.8, 0.6, 0.7, 0.5, 0.4], 'dead', 75, bias=-0.75, texamp=0.0, dithamp=0, tubiness=0.2)
    brs = []

    def branch(x, y, ang, ln, hw, depth, seed, broken=False):
        segs = max(2, int(ln / 10))
        pp = [(x, y)]
        ws = [hw]
        a = ang
        for s_ in range(segs):
            a += rng.uniform(-0.6, 0.6) * (1 + 0.2 * depth)
            x += math.sin(a) * ln / segs
            y -= math.cos(a) * ln / segs
            pp.append((x, y))
            ws.append(max(1.0, hw * (1 - 0.55 * (s_ + 1) / segs)))
        if broken:
            ws[-1] = max(ws[-1], 1.8)
        brs.append((pp, ws, depth, seed))
        if depth < 3 and hw > 1.4 and not broken:
            for c in range(2):
                k = rng.randint(1, len(pp) - 1)
                if c == 0:
                    k = len(pp) - 1
                sgn = rng.choice([-1, 1])
                branch(pp[k][0], pp[k][1], a + sgn * rng.uniform(0.5, 1.0), ln * rng.uniform(0.5, 0.7),
                       ws[k] * 0.7, depth + 1, seed + c + 1, broken=(depth >= 2 and rng.random() < 0.6))
    branch(63, 64, -0.35, 36, 5.2, 1, 700)
    branch(63, 80, 1.15, 38, 5.0, 1, 710)
    branch(62, 88, -1.25, 30, 4.8, 1, 720, broken=True)
    branch(62, 72, 0.5, 24, 4.0, 1, 730, broken=True)
    branch(65, 104, 1.45, 16, 3.6, 1, 740, broken=True)
    branch(61, 100, -1.4, 12, 3.4, 1, 750, broken=True)
    brs.sort(key=lambda b: b[2])
    hang = []
    for (pp, ws, depth, seed) in brs:
        if depth <= 2 and len(pp) > 2 and abs(pp[-1][0] - 64) > 15:
            hang.append(pp[-1])
    for (pp, ws, depth, seed) in brs:
        out = []
        for i, (x, y) in enumerate(pp):
            h = max(0, (BASEY - y) / 111)
            fr = i / max(1, len(pp) - 1)
            ph = depth * 0.3 + x * 0.01
            dx = sway(t, h, ph, A, 1.3) * (0.4 + 0.6 * fr) + 0.9 * fr * math.sin(t + seed)
            dy = 0.6 * fr * math.sin(2 * t + seed)
            out.append((x + dx, y + dy))
        stroke(cv, out, ws, 'dead', seed, texamp=0.45, dithamp=0.3, bias=0.03 * depth, serr=0.18)
    # trapos secos pendurados nas pontas (balançam mais)
    for hi, (hx_, hy_) in enumerate(hang[:7]):
        L_ = 16 + 6 * (hi % 3)
        pts_, hw_ = [], []
        for k in range(6):
            fr = k / 5
            ph = hx_ * 0.04 + fr * 0.9 + hi
            pts_.append((hx_ + sway(t, max(0, (BASEY - hy_) / 111), hi * 0.3, A, 1.3) * 0.7 + 4.5 * fr ** 1.3 * wind(t, ph),
                         hy_ + 2 + L_ * fr))
            hw_.append(max(0.5, 1.5 - fr))
        stroke(cv, pts_, hw_, 'dead', 800 + hi, bias=0.12, texamp=0.3, dithamp=0.2, serr=0.3)


# ---------------------------------------------------------------- orquestração
SPECIES = [
    ('arvore_morta', draw_morta, 'dead'),
    ('betula', draw_betula, 'bleaf'),
    ('carvalho', draw_carvalho, 'carv'),
    ('carvalho_outonal', draw_outonal, 'outo'),
    ('cipreste', draw_cipreste, 'cyp'),
    ('pinho', lambda cv, f: draw_pine(cv, f, False), 'pine'),
    ('pinho_nevado', lambda cv, f: draw_pine(cv, f, True), 'pine'),
    ('salgueiro', draw_salgueiro, 'wil'),
]


def render(fn, f, outline):
    cv = Canvas()
    fn(cv, f)
    return Image.fromarray(cv.finish(outline), 'RGBA')


def main():
    only = set(sys.argv[1:])
    os.makedirs(OUT, exist_ok=True)
    frames = {}
    for name, fn, ol in SPECIES:
        if only and name not in only:
            continue
        hs = set()
        fl = []
        for f in range(NF):
            im = render(fn, f, OUTLINE[ol])
            fl.append(im)
            hs.add(hashlib.md5(im.tobytes()).hexdigest())
            im.save(os.path.join(OUT, '%s_%02d.png' % (name, f + 1)))
        frames[name] = fl
        a = [np.asarray(x).astype(int) for x in fl]
        dif = [int((a[i][..., 3] != a[(i + 1) % NF][..., 3]).sum() + (np.abs(a[i][..., :3] - a[(i + 1) % NF][..., :3]).sum(-1) > 0).sum()) for i in range(NF)]
        print(name, 'distintos:', len(hs), 'diff consecutivo (12->1 incl):', dif)
    # folha de contato
    names = [s[0] for s in SPECIES]
    sheet = Image.new('RGBA', (NF * 256, len(names) * 256), (92, 128, 78, 255))
    for r, name in enumerate(names):
        for f in range(NF):
            p = os.path.join(OUT, '%s_%02d.png' % (name, f + 1))
            if not os.path.exists(p):
                continue
            im = Image.open(p).convert('RGBA').resize((256, 256), Image.NEAREST)
            sheet.alpha_composite(im, (f * 256, r * 256))
    sheet.save(os.path.join(OUT, '_folha_contato.png'))


if __name__ == '__main__':
    main()
