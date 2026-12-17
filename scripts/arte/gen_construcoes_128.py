#!/usr/bin/env python3
"""Gerador procedural das construções 128x128 (castelo 256x256), 12 quadros, para o Godot.

Uso:  python3 -I scripts/arte/gen_construcoes_128.py [nome ...]
Saída: arte/godot/construcoes/<nome>_<NN>.png (NN=01..12) + _folha_contato.png

Método: cada prédio é um desenho por camadas em um canvas indexado (rampa + nível por
pixel). Primitivas: máscaras (retângulo, polígono, elipse, traço) preenchidas com texturas
procedurais (tijolo/pedra, telha, tábua, reboco) e depois sombreadas/contornadas. Tudo é
re-desenhado a cada quadro; a parte estática é idêntica (hash por pixel com semente fixa) e
o que vive (fumaça, fogo, brasas, bandeiras, bandeirolas, serra, luz de janela, capim,
placas, ganchos) é função periódica de f (harmônicas inteiras, 12 quadros = 1 ciclo), logo o
loop não tem emenda. Alpha só 0/255, sem antialiasing, paleta final < 40 cores por prédio
(há redutor de paleta de segurança). Base do prédio fixa na linha BASE. Determinístico.
"""
import math, os, sys
import numpy as np
from PIL import Image, ImageDraw

NF = 12
BASE = 115  # última linha do corpo do prédio (canvas 128); o castelo usa outra
OUT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'arte', 'godot', 'construcoes'))


def hx(s):
    s = s.lstrip('#')
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


RAMPS = {k: [hx(c) for c in v] for k, v in {
    'stone':  ['#252a36', '#3d4454', '#566074', '#737d92', '#939cb0', '#b6bece'],
    'stonew': ['#2e2a28', '#48423e', '#625b55', '#80786f', '#9f968a', '#c2b8a8'],
    'plast':  ['#5c4a3a', '#8a7358', '#b39a76', '#cdb88f', '#e6d4aa'],
    'wood':   ['#1c1009', '#35200f', '#53331a', '#734a27', '#946636', '#b58849'],
    'roofr':  ['#34100f', '#591a16', '#842619', '#ad3b21', '#cf5a2c', '#ea8143'],
    'roofb':  ['#121a3a', '#1c2c62', '#294394', '#3a5db8', '#5481d4', '#7ea4ec'],
    'roofg':  ['#0e2218', '#17402a', '#235c38', '#33804a', '#4fa561', '#7bcb85'],
    'roofp':  ['#241033', '#3d1c58', '#5a2c80', '#7a44a6', '#9d65c9', '#c18fe8'],
    'roofs':  ['#1b1e2b', '#2c3144', '#424963', '#5e6685', '#7f88a8'],
    'roofw':  ['#180e07', '#2d1b0e', '#472b16', '#64401f', '#845a2c'],
    'grass':  ['#143a1c', '#215628', '#327a33', '#4c9c43', '#78c053'],
    'glow':   ['#6b3410', '#b8611a', '#ee9b27', '#ffd05a', '#fff0a0'],
    'fire':   ['#4d0c0a', '#9e2410', '#dd5213', '#f89520', '#ffd04a', '#fff2b0'],
    'smoke':  ['#4b4c58', '#70717e', '#9c9da8', '#c5c6ce', '#e7e8ec'],
    'dust':   ['#7a6c58', '#8f806a', '#a39580', '#b8ab96', '#cdc2ae'],
    'metal':  ['#17181f', '#313341', '#505467', '#7a8096', '#a9afc4'],
    'clothr': ['#44091a', '#78122a', '#a81c34', '#d03c48'],
    'clothg': ['#7e4e0e', '#c08a1a', '#eebb38', '#ffe27a'],
    'clothb': ['#142052', '#223a8c', '#3358bf', '#5b82e0'],
    'cream':  ['#8a7e66', '#b8ad90', '#dcd2b6', '#f4ecd4'],
    'dirt':   ['#2a1c12', '#47311f', '#654a30', '#866646'],
    'straw':  ['#6a4814', '#9a6c1e', '#c89a34', '#e6c05a', '#f6dc86'],
    'warm':   ['#3a1c14', '#5e3020', '#865036', '#ad6c44', '#d08c52'],
    'shad':   ['#17241a', '#0f1912'],
    'out':    ['#120d12'],
    'flower': ['#d8484e', '#f4d658', '#e8e8f0', '#b868d8'],
}.items()}
NAMES = list(RAMPS.keys())
RID = {n: i for i, n in enumerate(NAMES)}
BAY = (np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]) + 0.5) / 16 - 0.5


# ------------------------------------------------------------------ canvas global
class G:
    pass


def begin(w=128, h=128):
    G.w, G.h = w, h
    G.rid = np.full((h, w), -1, np.int16)
    G.lv = np.zeros((h, w), np.int16)
    G.Y, G.X = np.mgrid[0:h, 0:w].astype(np.int64)
    G.B = BAY[G.Y & 3, G.X & 3]


def hash2(ix, iy, seed):
    h = (np.asarray(ix).astype(np.int64) * 73856093) ^ (np.asarray(iy).astype(np.int64) * 19349663) ^ ((seed * 83492791) & 0x7fffffff)
    h &= 0x7fffffff
    h = ((h ^ (h >> 13)) * 1274126177) & 0x7fffffff
    h ^= h >> 16
    return (h & 0xffff) / 65535.0


def h1(i, seed=0):
    return float(hash2(np.array([i]), np.array([0]), seed)[0])


# ------------------------------------------------------------------ máscaras
def _m(fn):
    im = Image.new('L', (G.w, G.h), 0)
    fn(ImageDraw.Draw(im))
    return np.array(im) > 0


def rect(x0, y0, x1, y1):
    m = np.zeros((G.h, G.w), bool)
    m[max(int(y0), 0):max(int(y1), 0), max(int(x0), 0):max(int(x1), 0)] = True
    return m


def poly(pts):
    return _m(lambda d: d.polygon([(int(round(x)), int(round(y))) for x, y in pts], fill=255))


def ell(cx, cy, rx, ry):
    return (((G.X + 0.5 - cx) / rx) ** 2 + ((G.Y + 0.5 - cy) / ry) ** 2) <= 1.0


def disc(cx, cy, r):
    return ell(cx, cy, r, r)


def line(p, q, w=1):
    return _m(lambda d: d.line([(int(round(p[0])), int(round(p[1]))), (int(round(q[0])), int(round(q[1])))], fill=255, width=w))


def shift(m, dy, dx):
    r = np.zeros_like(m)
    ys, yd = (slice(dy, None), slice(0, G.h - dy)) if dy >= 0 else (slice(0, G.h + dy), slice(-dy, None))
    xs, xd = (slice(dx, None), slice(0, G.w - dx)) if dx >= 0 else (slice(0, G.w + dx), slice(-dx, None))
    r[ys, xs] = m[yd, xd]
    return r


def erode(m):
    return m & shift(m, 1, 0) & shift(m, -1, 0) & shift(m, 0, 1) & shift(m, 0, -1)


def dilate(m):
    return m | shift(m, 1, 0) | shift(m, -1, 0) | shift(m, 0, 1) | shift(m, 0, -1)


def opaque():
    return G.rid >= 0


# ------------------------------------------------------------------ pintura
def P(mask, ramp, idx=2):
    n = len(RAMPS[ramp])
    lv = np.clip(np.floor(np.asarray(idx, dtype=np.float64) + 0.5), 0, n - 1).astype(np.int16)
    lv = np.broadcast_to(lv, (G.h, G.w))
    G.rid[mask] = RID[ramp]
    G.lv[mask] = lv[mask]


def under(mask, ramp, idx=0):
    P(mask & ~opaque(), ramp, idx)


def darken(mask, n=1):
    m = mask & opaque()
    G.lv[m] = np.maximum(G.lv[m] - n, 0)


def lighten(mask, n=1):
    m = mask & opaque()
    for i in np.argwhere(m):
        pass
    mx = np.array([len(RAMPS[NAMES[r]]) - 1 for r in range(len(NAMES))])
    G.lv[m] = np.minimum(G.lv[m] + n, mx[G.rid[m]])


def edge(mask, ramp='out', idx=0, sides='all'):
    inner = mask & ~erode(mask)
    P(inner, ramp, idx)


def edge_under(mask, ramp, idx):
    """contorno interno só nos lados de baixo e da direita (sombra de forma)."""
    inner = mask & ~(shift(mask, -1, 0) & shift(mask, 0, -1))
    P(inner, ramp, idx)


def outline(color='out'):
    op = opaque()
    o = dilate(op) & ~op
    P(o, color, 0)


def dither_mask(m, strength):
    """mantém pixels de m conforme strength 0..1 (ordenado)."""
    return m & ((G.B + 0.5) < strength)


# ------------------------------------------------------------------ texturas (retornam idx float)
def tex_brick(x0, y0, bw, bh, seed, base=2.8, var=0.9, jit=0.5):
    ry = (G.Y - y0) // bh
    sh = (hash2(ry, 0, seed + 11) * bw * jit).astype(np.int64) + (ry % 2) * (bw // 2)
    rx = G.X - x0 + sh
    col = rx // bw
    n = hash2(col, ry, seed)
    idx = base + (n - 0.5) * 2 * var
    my = (G.Y - y0) % bh
    mx = rx % bw
    hi = (my == 1) & (mx != 0) & (my != 0)
    lo = (my == bh - 1) & (mx != 0)
    idx = idx + hi * 0.9 - lo * 0.8
    sp = hash2(G.X, G.Y, seed + 3)
    idx = idx + (sp > 0.94) * 1.0 - (sp < 0.05) * 1.0
    idx = np.maximum(idx, 1.0)
    mort = (mx == 0) | (my == 0)
    return np.where(mort, 0.0, idx)


def tex_tiles(y0, th, tw, seed, base=3.0, var=0.8, x0=0, grad=None, flat=False):
    ry = (G.Y - y0) // th
    sh = (ry % 2) * (tw // 2)
    col = (G.X - x0 + sh) // tw
    u = (G.X - x0 + sh) % tw
    ly = (G.Y - y0) % th
    n = hash2(col, ry, seed)
    idx = base + (n - 0.5) * 2 * var
    idx = idx - 2.0 * (ly == th - 1) + 1.0 * (ly == 0)
    if th >= 5:
        idx = idx - 0.8 * (ly == th - 2)
    if not flat:
        idx = idx - 1.4 * ((u == 0) & (ly >= th // 2))
        idx = idx - 1.0 * ((u == tw - 1) & (ly == th - 1))
    sp = hash2(G.X, G.Y, seed + 5)
    idx = idx + (sp > 0.95) * 0.8
    if grad is not None:
        ya, yb, amt = grad
        idx = idx + amt * (1 - np.clip((G.Y - ya) / max(yb - ya, 1), 0, 1) * 2)
    return idx


def tex_planks(x0, pw, seed, base=3.0, var=0.7, horiz=False):
    A = G.Y if horiz else G.X
    Bc = G.X if horiz else G.Y
    col = (A - x0) // pw
    u = (A - x0) % pw
    n = hash2(col, 0, seed)
    idx = base + (n - 0.5) * 2 * var
    gr = hash2(A, (Bc + col * 5) // 5, seed + 2)
    idx = idx - 1.0 * (gr > 0.82) + 0.7 * (gr < 0.10)
    kn = hash2(col, Bc // 24, seed + 5) > 0.965
    idx = idx - 1.2 * (kn & (hash2(A, Bc, seed + 6) > 0.35) & (Bc % 24 < 3))
    idx = idx + 0.8 * (u == 1)
    return np.where(u == 0, 0.2, idx)


def tex_plaster(seed, base=2.4):
    n = hash2(G.X // 2, G.Y // 2, seed)
    sp = hash2(G.X, G.Y, seed + 1)
    idx = base + 0.5 * (n > 0.75) - 0.6 * (n < 0.12) + 0.4 * (sp > 0.93) - 0.4 * (sp < 0.04)
    return idx


def ao(y0, n, amt=2.0, axis='y', rev=False):
    """gradiente de oclusão (valores <= 0) em n pixels a partir de y0."""
    d = (G.Y - y0) if axis == 'y' else (G.X - y0)
    if rev:
        d = n - 1 - d
    inside = (d >= 0) & (d < n)
    return np.where(inside, -amt * (1 - d / n), 0.0)


# ------------------------------------------------------------------ elementos
def window(x, y, w, h, f, ph=0.0, arch=False, fr='stone', fri=4, shut=False, flick=1.0, lit=True):
    t = 2 * math.pi * f / NF
    ex = 2
    if arch:
        sm = rect(x - ex, y + w // 2, x + w + ex, y + h + ex) | ell(x + w / 2, y + w / 2, w / 2 + ex, w / 2 + ex)
        gm = rect(x, y + w // 2, x + w, y + h) | ell(x + w / 2, y + w / 2, w / 2, w / 2)
    else:
        sm = rect(x - ex, y - ex, x + w + ex, y + h + ex)
        gm = rect(x, y, x + w, y + h)
    if shut:
        sw = max(w // 2 - 1, 3)
        for sx in (x - ex - sw, x + w + ex):
            m = rect(sx, y - 1, sx + sw, y + h + 1)
            P(m, 'wood', tex_planks(sx, 2, int(x) + int(sx), 2.8, 0.6) - 0.4 * (G.Y < y + 2))
            edge(m, 'wood', 0)
    P(sm, fr, fri - 0.8 * (G.X > x + w) - 0.5 * (G.Y > y + h) + 0.4 * (G.Y < y))
    edge(sm, 'out', 0)
    L = 2.0 + flick * (0.9 * math.sin(t + ph) + 0.45 * math.sin(2 * t + 2 * ph + 1.0)) if lit else 0.0
    L = max(1.0, min(3.6, L))
    cxw = x + w / 2
    idx = L + 0.5 - 1.1 * np.abs(G.X + 0.5 - cxw) / (w / 2) + 0.55 * (1 - 2 * np.abs(G.Y - (y + h / 2)) / h) + G.B * 0.9
    if not lit:
        P(gm, 'metal', 1 + G.B * 0.8 + (G.Y < y + h // 2) * 0.6)
    else:
        P(gm, 'glow', idx)
    # vidraça
    if w >= 8:
        P(gm & (G.X == int(x + w // 2)), 'wood', 1)
    if h >= 12:
        P(gm & (G.Y == int(y + h * 0.42)), 'wood', 1)
    P(gm & ((G.Y == int(y)) | (G.X == int(x))) & (rect(x, y, x + w, y + h)), 'wood', 1)
    # peitoril
    sil = rect(x - ex - 1, y + h + ex, x + w + ex + 1, y + h + ex + 2)
    P(sil, fr, fri + 0.6)
    P(rect(x - ex - 1, y + h + ex + 2, x + w + ex + 1, y + h + ex + 3), fr, 1)


def door(x, y, w, h, seed, fr='stone', arch=True, straps=True, open_gap=0, inside=None, fri=4):
    rr = w // 2
    if arch:
        dm = rect(x, y + rr, x + w, y + h) | ell(x + w / 2, y + rr, w / 2, rr)
        fm = rect(x - 2, y + rr, x + w + 2, y + h) | ell(x + w / 2, y + rr, w / 2 + 2, rr + 2)
    else:
        dm = rect(x, y, x + w, y + h)
        fm = rect(x - 2, y - 2, x + w + 2, y + h)
    P(fm, fr, tex_brick(x - 2, y - 2, 4, 3, seed + 3, base=fri - 0.4, var=0.5, jit=0))
    edge(fm, 'out', 0)
    P(dm, 'wood', tex_planks(x, 3, seed, 2.7, 0.6) - 0.5 * (G.Y < y + 4) - 0.3 * (G.X > x + w - 3))
    edge(dm, 'wood', 0)
    if straps:
        for yy in (y + int(h * 0.28), y + int(h * 0.70)):
            m = rect(x, yy, x + w, yy + 2) & dm
            P(m, 'metal', 2 + (G.X % 7 == 1) * 1.5)
            P(m & (G.Y == yy), 'metal', 3)
    P(dm & (G.X == x + w - 4) & (G.Y >= y + h // 2 - 1) & (G.Y <= y + h // 2 + 1), 'metal', 4)
    P(rect(x + w - 4, y + h // 2 + 2, x + w - 3, y + h // 2 + 3), 'metal', 3)


def battlement(x0, x1, y, mw, mh, gap, ramp='stone', seed=0, idx=3.2):
    x = x0
    k = 0
    while x + mw <= x1 + 1:
        m = rect(x, y, x + mw, y + mh)
        P(m, ramp, tex_brick(x0, y, 5, 3, seed + k, base=idx, var=0.6, jit=0.2) + 0.7 * (G.Y == y) - 0.5 * (G.X >= x + mw - 1))
        edge(m, ramp, 1)
        x += mw + gap
        k += 1


# ------------------------------------------------------------------ animados
def smoke(x, y, f, n=6, rise=34, maxr=5.0, drift=4.0, wind=6.0, ramp='smoke', bias=0.0, r0=1.4, dith=0.5, curl=0.0, fade=0.6):
    t = f / NF
    ps = []
    for i in range(n):
        p = (t + i / n) % 1.0
        ps.append((p, i))
    ps.sort(key=lambda q: -q[0])
    for p, i in ps:
        cy = y - p * rise + curl * 0.35 * math.cos(2 * math.pi * (1.5 * p + i * 0.31))
        cx = x + math.sin(2 * math.pi * (p + i * 0.31)) * drift * (0.3 + p) + wind * p * p + curl * math.sin(2 * math.pi * (1.5 * p + i * 0.31)) * (0.2 + p)
        r = r0 + p * maxr
        m = disc(cx, cy, r)
        alive = 1.0 if p < fade else max(0.0, 1.0 - (p - fade) / (1 - fade))
        nx = (G.X + 0.5 - cx) / r
        ny = (G.Y + 0.5 - cy) / r
        idx = 1.0 + 1.6 * p + 0.9 * (-(nx + ny) * 0.5) + bias + G.B * dith
        m2 = dither_mask(m, alive * 1.05)
        P(m2, ramp, idx)
        rim = m2 & ~erode(m2) & ((nx + ny) > 0.2)
        darken(rim, 1)


def sparks(x, y, f, n=8, spread=18.0, rise=26.0, seed=0, grav=10.0, ramp='fire', size=1, cols=(4.4, 2.6)):
    t = f / NF
    for i in range(n):
        p = (t + h1(i, seed + 1)) % 1.0
        vx = (h1(i, seed + 2) - 0.5) * spread
        vy = rise * (0.55 + 0.45 * h1(i, seed + 3))
        px = x + vx * p + math.sin(2 * math.pi * (p * 2 + h1(i, seed + 4))) * 1.4
        py = y - vy * p + grav * p * p
        if p > 0.88 and (i % 2):
            continue
        c = cols[0] - (cols[0] - cols[1]) * p
        m = rect(round(px), round(py), round(px) + size, round(py) + size)
        P(m, ramp, c)


def flame(cx, by, w, h, f, seed=0.0, thin=1.0, amp=1.0):
    t = 2 * math.pi * f / NF
    half = w / 2.0
    layers = [(1.0, 1.3), (0.8, 2.3), (0.56, 3.3), (0.3, 4.4)]
    x0 = int(math.floor(cx - half))
    for xx in range(x0, int(math.ceil(cx + half)) + 1):
        dx = (xx + 0.5 - cx) / half
        if abs(dx) >= 1:
            continue
        prof = (1 - abs(dx) ** 1.7)
        fl = 1 + amp * (0.30 * math.sin(t + xx * 0.85 + seed) + 0.18 * math.sin(2 * t + xx * 1.35 + seed * 2) + 0.10 * math.sin(3 * t + xx * 2.2))
        hh = h * prof * fl
        for frac, ci in layers:
            if abs(dx) > frac * 0.85 + 0.15:
                continue
            hl = hh * frac
            if hl < 0.8:
                continue
            y0 = int(round(by - hl))
            P(rect(xx, y0, xx + 1, int(by) + 1), 'fire', ci + 0.4 * G.B[min(max(y0, 0), G.h - 1):min(max(y0, 0), G.h - 1) + 1, xx % G.w].mean())


def flag(x, y, w, h, f, ph, ramp='clothr', bands=None, swallow=True, amp=3.0, speed=1, rag=False):
    t = 2 * math.pi * f / NF * speed
    n = len(RAMPS[ramp])
    for k in range(w):
        a = amp * (k / max(w - 1, 1)) ** 0.9 + 0.4
        arg = t - k * 0.55 + ph
        dy = int(round(a * math.sin(arg)))
        sl = math.cos(arg)
        hk = h
        top = y + dy
        bot = top + hk
        if swallow and k > w * 0.72:
            cut = int((k - w * 0.72) / (w * 0.28) * h * 0.45)
            mid = (top + bot) // 2
            ranges = [(top, mid - cut), (mid + cut, bot)] if mid - cut > top else [(top, top)]
        else:
            ranges = [(top, bot)]
        for (a0, a1) in ranges:
            for yy in range(a0, a1):
                if not (0 <= yy < G.h and 0 <= x + k < G.w):
                    continue
                if rag and k > w * 0.35 and hash2(k, yy - top, 77) > 0.93 - 0.35 * (k / w):
                    continue
                v = 1.2 + 1.0 * (sl + 1) * 0.5 + 0.6 * ((yy - top) / hk < 0.4)
                rp, vi = ramp, v
                if bands:
                    for (b0, b1, rn) in bands:
                        if b0 <= (yy - top) / hk < b1:
                            rp, vi = rn, v - 0.2
                if yy == a0 or yy == a1 - 1:
                    vi = 0
                G.rid[yy, x + k] = RID[rp]
                G.lv[yy, x + k] = int(max(0, min(len(RAMPS[rp]) - 1, round(vi))))


def hang_banner(x, y, w, h, f, ph, ramp='clothr', bands=None, amp=1.6, tail=True, speed=1):
    t = 2 * math.pi * f / NF * speed
    for j in range(h):
        a = amp * (j / max(h - 1, 1))
        dx = int(round(a * math.sin(t - j * 0.35 + ph)))
        wj = w
        x0 = x + dx
        x1 = x0 + wj
        if tail and j > h - 6:
            c = (j - (h - 6))
            x0 += c
            x1 -= c
        for xx in range(x0, x1):
            if not (0 <= xx < G.w and 0 <= y + j < G.h):
                continue
            sl = math.cos(t - j * 0.35 + ph)
            v = 1.4 + 0.8 * (sl + 1) * 0.5 + 0.5 * (xx == x0 + 1)
            rp, vi = ramp, v
            if bands:
                for (b0, b1, rn) in bands:
                    if b0 <= j / h < b1:
                        rp, vi = rn, v
            if xx == x0 or xx == x1 - 1 or j == 0:
                vi = 0
            G.rid[y + j, xx] = RID[rp]
            G.lv[y + j, xx] = int(max(0, min(len(RAMPS[rp]) - 1, round(vi))))


def bunting(xa, ya, xb, yb, sag, f, n=7, ph=0.0, cols=('clothr', 'cream', 'clothb', 'clothg'), plen=6):
    t = 2 * math.pi * f / NF
    for i in range(n + 1):
        u = i / n
        x = xa + (xb - xa) * u
        y = ya + (yb - ya) * u + sag * 4 * u * (1 - u)
        P(rect(round(x), round(y), round(x) + 1, round(y) + 1), 'dirt', 1)
        if i < n:
            x2 = xa + (xb - xa) * (u + 0.5 / n)
            y2 = ya + (yb - ya) * (u + 0.5 / n) + sag * 4 * (u + 0.5 / n) * (1 - (u + 0.5 / n))
            sw = 1.4 * math.sin(t + ph + i * 0.9)
            cx0 = round(x2) - 3
            for r in range(plen):
                wd = max(0, 3 - (r * 7) // (plen * 2 + 1))
                wd = 3 - int(r * 3 / plen)
                off = int(round(sw * (r / plen)))
                for xx in range(cx0 + (3 - wd) + off, cx0 + 3 + wd + off + 1):
                    yy = int(round(y2)) + r + 1
                    if 0 <= xx < G.w and 0 <= yy < G.h:
                        cn = cols[i % len(cols)]
                        G.rid[yy, xx] = RID[cn]
                        G.lv[yy, xx] = 0 if (r == plen - 1 or xx == cx0 + (3 - wd) + off) else (3 if (r < 2) else 2)


def ground(x0, x1, f, seed=1, base=BASE, wide=6, flowers=True):
    """sombra própria + faixa de capim + lâminas que balançam (após o contorno)."""
    t = 2 * math.pi * f / NF
    cx = (x0 + x1) / 2 + 5
    sh = ell(cx, base + 4, (x1 - x0) / 2 + 9, 5.5)
    inner = ell(cx, base + 4, (x1 - x0) / 2 + 3, 3.5)
    under(sh & dither_mask(sh, 0.7), 'shad', 1)
    under(inner, 'shad', 0)
    # faixa
    for xx in range(x0 - wide, x1 + wide + 1):
        top = base + 1 + int(hash2(xx // 2, 0, seed) * 2.5)
        if xx < x0 - wide + 3 or xx > x1 + wide - 3:
            top += 1
        for yy in range(top, base + 5):
            if 0 <= xx < G.w and 0 <= yy < G.h and G.rid[yy, xx] < 0 or (0 <= xx < G.w and 0 <= yy < G.h and G.rid[yy, xx] == RID['shad']):
                v = 1.0 + hash2(xx, yy, seed + 9) * 2.0 + (yy == top) * 0.8 - (yy >= base + 4) * 0.9
                G.rid[yy, xx] = RID['grass']
                G.lv[yy, xx] = int(max(0, min(4, round(v))))
    # lâminas
    xx = x0 - wide
    k = 0
    while xx <= x1 + wide:
        hgt = 2 + int(hash2(k, 1, seed + 2) * 4.5)
        ph = hash2(k, 2, seed + 3) * 6.283
        tip = int(round(1.4 * math.sin(t + ph + xx * 0.15)))
        by = base + 3
        for j in range(hgt):
            u = j / max(hgt - 1, 1)
            px = xx + int(round(tip * u * u))
            py = by - j
            if 0 <= px < G.w and 0 <= py < G.h:
                G.rid[py, px] = RID['grass']
                G.lv[py, px] = int(min(4, 1 + j * 0.8 + (k % 3 == 0)))
        if flowers and hash2(k, 3, seed + 4) > 0.93:
            py = by - hgt
            px = xx + int(round(tip))
            if 0 <= px < G.w and py >= 0:
                G.rid[py, px] = RID['flower']
                G.lv[py, px] = int(hash2(k, 4, seed) * 4) % 4
        xx += 2 + int(hash2(k, 5, seed + 6) * 2.5)
        k += 1


def warmglow(cx, cy, r, f, amp=0.25, ph=0.0, sel=('stone', 'stonew', 'plast', 'wood')):
    t = 2 * math.pi * f / NF
    fl = 1 + amp * (math.sin(t + ph) * 0.6 + 0.4 * math.sin(2 * t + ph + 1.3))
    d = np.hypot(G.X + 0.5 - cx, G.Y + 0.5 - cy) / (r * fl)
    ok = np.zeros((G.h, G.w), bool)
    for s in sel:
        ok |= (G.rid == RID[s])
    m = ok & (d < 1) & ((G.B + 0.5) < (1 - d) * 1.5)
    lv = np.minimum(G.lv, 4)
    G.rid[m] = RID['warm']
    G.lv[m] = lv[m]


def steps(x0, x1, y, n=2, ramp='stone'):
    for i in range(n):
        m = rect(x0 - i * 2, y + i * 2, x1 + i * 2, y + i * 2 + 2)
        P(m, ramp, tex_brick(x0, y + i * 2, 6, 2, 50 + i, base=3.6, var=0.4, jit=0.3) + 0.8 * (G.Y == y + i * 2))
        edge_under(m, 'stone', 1)


def roof_hip(pts, ytop, ybot, ramp, th, tw, seed, base=3.0, flat=False, ridge_x=None, capc=5):
    m = poly(pts)
    P(m, ramp, tex_tiles(ytop, th, tw, seed, base=base, var=0.7, grad=(ytop, ybot, 0.6), flat=flat))
    edge(m, 'out', 0)
    # realces nas arestas inclinadas
    inner = m & ~erode(m)
    P(inner & (G.X < (min(p[0] for p in pts) + max(p[0] for p in pts)) / 2), ramp, capc - 1.2)
    P(inner & (G.X >= (min(p[0] for p in pts) + max(p[0] for p in pts)) / 2), ramp, 1.0)
    P(inner & (G.Y <= ytop + 1), ramp, capc)
    # beiral escuro
    return m


def put(mask, ramp, idx):
    P(mask, ramp, idx)


# ------------------------------------------------------------------ saída
def finish():
    out = np.zeros((G.h, G.w, 4), np.uint8)
    for ri, nm in enumerate(NAMES):
        m = G.rid == ri
        if not m.any():
            continue
        pal = np.array(RAMPS[nm], np.uint8)
        out[m, :3] = pal[np.minimum(G.lv[m], len(pal) - 1)]
    out[G.rid >= 0, 3] = 255
    return out


def reduce_palette(frames, limit=39):
    allp = np.concatenate([fr.reshape(-1, 4) for fr in frames])
    allp = allp[allp[:, 3] > 0][:, :3]
    cols, cnt = np.unique(allp, axis=0, return_counts=True)
    G.ncol0 = len(cols)
    cols = [tuple(int(v) for v in c) for c in cols]
    cnt = list(cnt)
    mapping = {}
    while len(cols) > limit:
        i = int(np.argmin(cnt))
        c = cols[i]
        best, bd = None, 1e18
        for j, d in enumerate(cols):
            if j == i:
                continue
            dd = sum((a - b) ** 2 for a, b in zip(c, d))
            if dd < bd:
                bd, best = dd, j
        mapping[c] = cols[best]
        cnt[best] += cnt[i]
        del cols[i]
        del cnt[i]
    if not mapping:
        return frames, len(cols)
    def res(c):
        while c in mapping:
            c = mapping[c]
        return c
    out = []
    for fr in frames:
        fr = fr.copy()
        for c, d in mapping.items():
            rc = res(c)
            m = (fr[..., 3] > 0) & np.all(fr[..., :3] == np.array(c, np.uint8), axis=2)
            fr[m, :3] = rc
        out.append(fr)
    return out, len(cols)


SKY_SKIP = ('out', 'smoke', 'fire', 'glow', 'flower', 'shad', 'metal')


def sky(f, amp=1.1, hw=26.0, shear=0.4, glint=0.0, k=2):
    """sombra de nuvem (dither) cruzando o prédio em diagonal; loop sem emenda (fora do canvas em f=0)."""
    span = G.w + shear * G.h + 2 * hw
    ok = np.ones((G.h, G.w), bool)
    for s_ in SKY_SKIP:
        ok &= G.rid != RID[s_]
    ok &= G.rid >= 0
    u = G.X + shear * G.Y
    for j in range(k):
        c = -hw + ((f / NF + j / k) % 1.0) * span
        d = np.clip(1 - np.abs(u - c) / hw, 0, 1)
        s_ = amp * (0.5 - 0.5 * np.cos(np.pi * d))
        n = ((G.B + 0.5) < s_).astype(np.int16) + ((G.B + 0.5) < s_ - 1).astype(np.int16)
        m = ok & (n > 0)
        G.lv[m] = np.maximum(G.lv[m] - n[m], 0)
    if glint > 0:
        c = -hw + ((f / NF + 0.5) % 1.0) * span
        d = np.clip(1 - np.abs(u - c) / (hw * 0.5), 0, 1)
        s_ = glint * (0.5 - 0.5 * np.cos(np.pi * d))
        m = ok & ((G.B + 0.5) < s_)
        mx = np.array([len(RAMPS[NAMES[r]]) - 1 for r in range(len(NAMES))])
        G.lv[m] = np.minimum(G.lv[m] + 1, mx[G.rid[m]])


# ====================================================================== CONSTRUÇÕES
def b_casa(f):
    begin()
    # chaminé atrás? (desenhada depois do telhado)
    # parede
    wall = rect(24, 62, 104, BASE + 1)
    P(wall, 'plast', tex_plaster(7) + ao(62, 7, 2.4))
    base_c = rect(24, 100, 104, BASE + 1)
    P(base_c, 'stone', tex_brick(24, 100, 8, 4, 12, base=3.0, var=0.8) + ao(100, 3, 0.0))
    P(rect(24, 100, 104, 101), 'stone', 4.6)
    P(rect(24, 101, 104, 102), 'stone', 1)
    # madeiramento
    for (x0, x1) in ((24, 28), (100, 104)):
        m = rect(x0, 62, x1, 100)
        P(m, 'wood', tex_planks(x0, 2, x0, 2.8, 0.5) + (G.X == x0) * 0.6 - (G.X == x1 - 1) * 0.6)
    for yy in (62, 96):
        m = rect(24, yy, 104, yy + 4)
        P(m, 'wood', tex_planks(yy, 2, yy + 3, 2.9, 0.5, horiz=True) + 0.6 * (G.Y == yy) - 0.8 * (G.Y == yy + 3))
    P(rect(50, 66, 53, 96), 'wood', tex_planks(50, 3, 4, 2.8, 0.4))
    P(rect(75, 66, 78, 96), 'wood', tex_planks(75, 3, 5, 2.8, 0.4))
    for (a, b) in (((27, 95), (35, 70)), ((101, 95), (93, 70))):
        m = line(a, b, 3) & wall
        P(m, 'wood', 2.6 + 0.9 * (G.X % 3 == 0))
    # janelas
    window(34, 72, 12, 16, f, ph=0.0, fr='wood', fri=3.4, shut=True, flick=0.9)
    window(82, 72, 12, 16, f, ph=2.1, fr='wood', fri=3.4, shut=True, flick=0.9)
    curtain(34, 72, 12, 16, f, ph=0.0)
    curtain(82, 72, 12, 16, f, ph=2.0)
    # floreiras
    for fx in (32, 80):
        bx = rect(fx, 94, fx + 17, 98)
        P(bx, 'wood', 3 - 1.0 * (G.Y > 95))
        edge(bx, 'wood', 0)
        for k in range(8):
            sw = int(round(1.6 * math.sin(2 * math.pi * f / NF + k * 0.8 + fx * 0.3)))
            lift = int(round(1.0 * math.sin(2 * math.pi * f / NF * 2 + k * 1.3)))
            P(rect(fx + 1 + k * 2, 92 - (k % 2), fx + 2 + k * 2, 94), 'grass', 3)
            P(rect(fx + 1 + k * 2 + sw // 2, 91 - (k % 2) - lift, fx + 2 + k * 2 + sw // 2, 93 - (k % 2)), 'grass', 3.4)
            if k % 2 == 0:
                P(rect(fx + 1 + k * 2 + sw, 91 - (k % 2) - 1 - lift, fx + 2 + k * 2 + sw, 93 - (k % 2) - 1 - lift), 'flower', (k // 2 + (fx // 8)) % 4)
    # porta e degraus
    door(56, 84, 16, 31, 33, fr='stone', arch=True, fri=4)
    P(rect(55, 80, 73, 82), 'stone', 4)
    steps(54, 74, 114, 1)
    # lanterna ao lado da porta
    P(rect(78, 86, 80, 88), 'metal', 2)
    P(rect(77, 88, 82, 93), 'glow', 3 + 0.8 * math.sin(2 * math.pi * f / NF + 1.0) + G.B * 0.4)
    edge(rect(77, 88, 82, 93), 'metal', 1)
    # telhado
    roof = [(44, 40), (84, 40), (118, 64), (10, 64)]
    roof_hip(roof, 40, 64, 'roofr', 5, 8, 21, base=3.0)
    P(rect(44, 38, 84, 41), 'roofr', 5)
    edge(rect(44, 38, 84, 41), 'out', 0)
    # sombra do beiral na parede
    darken(rect(24, 65, 104, 69) & (G.rid == RID['plast']), 1)
    darken(rect(24, 65, 104, 67) & (G.rid == RID['plast']), 1)
    # beiral
    P(rect(10, 63, 118, 66), 'roofr', 1.4 + 0.6 * (G.X % 8 < 4))
    edge(rect(10, 63, 118, 66), 'out', 0)
    # dormer
    dm = rect(57, 50, 71, 61)
    P(dm, 'plast', tex_plaster(9) - 0.6)
    edge(dm, 'out', 0)
    window(60, 52, 8, 8, f, ph=1.0, fr='wood', fri=3.2, flick=0.8)
    curtain(60, 52, 8, 8, f, ph=1.0, amp=1.6)
    dr = poly([(54, 51), (64, 43), (74, 51)])
    P(dr, 'roofr', tex_tiles(43, 4, 6, 8, base=3.6, var=0.6))
    edge(dr, 'out', 0)
    # chaminé
    ch = rect(82, 24, 96, 52)
    P(ch, 'stone', tex_brick(82, 24, 6, 3, 61, base=3.0, var=0.8) - 0.9 * (G.X > 92) + 0.4 * (G.X < 85))
    edge(ch, 'out', 0)
    cap = rect(80, 22, 98, 26)
    P(cap, 'stone', 3.8 - 0.8 * (G.Y > 24) - 0.5 * (G.X > 94))
    edge(cap, 'out', 0)
    P(rect(83, 23, 95, 25), 'out', 0)
    darken(rect(82, 46, 96, 52) & ch, 1)
    outline()
    ground(24, 104, f, seed=3)
    smoke(89, 22, f, n=14, rise=13, maxr=6.0, drift=2.4, wind=10.0, r0=2.2, curl=2.6, dith=0.2, fade=0.7)
    leaves(30, 34, f, n=9, w=70, fall=72, seed=3, drift=30.0)
    for (k_, off_, by_) in ((0, 0.0, 36), (1, 0.5, 18)):
        bx = int(round(-12 + ((f / NF + off_) % 1.0) * 152))
        bird(bx, int(round(by_ + 3 * math.sin(2 * math.pi * (f / NF * 2 + off_)))), f, k_)


def b_taverna(f):
    begin()
    wall = rect(20, 64, 108, BASE + 1)
    P(wall, 'plast', tex_plaster(17, base=2.6) + ao(64, 8, 2.2))
    P(rect(20, 104, 108, BASE + 1), 'stonew', tex_brick(20, 104, 9, 4, 22, base=3.0, var=0.8))
    P(rect(20, 104, 108, 105), 'stonew', 4.8)
    for (x0, x1) in ((20, 25), (103, 108)):
        P(rect(x0, 64, x1, 104), 'wood', tex_planks(x0, 2, x0, 2.7, 0.5) + 0.5 * (G.X == x0) - 0.7 * (G.X == x1 - 1))
    for yy in (64, 84, 100):
        P(rect(20, yy, 108, yy + 4), 'wood', tex_planks(yy, 2, yy, 2.9, 0.5, horiz=True) + 0.6 * (G.Y == yy) - 0.8 * (G.Y == yy + 3))
    for xx in (45, 83):
        P(rect(xx, 68, xx + 3, 100), 'wood', tex_planks(xx, 3, xx, 2.8, 0.4))
    for (a, b) in (((25, 83), (43, 69)), ((107, 83), (88, 69)), ((25, 99), (40, 85)), ((106, 99), (90, 85))):
        P(line(a, b, 3) & wall, 'wood', 2.6 + 0.9 * (G.X % 3 == 0))
    # janelas
    window(29, 70, 10, 11, f, ph=0.4, fr='wood', fri=3.4, flick=1.0)
    window(88, 70, 10, 11, f, ph=1.9, fr='wood', fri=3.4, flick=1.0)
    window(30, 88, 10, 12, f, ph=3.0, fr='wood', fri=3.4, shut=False, flick=1.0)
    window(88, 88, 10, 12, f, ph=4.2, fr='wood', fri=3.4, flick=1.0)
    window(60, 70, 10, 11, f, ph=2.6, fr='wood', fri=3.4, flick=1.0)
    # porta dupla central
    door(54, 88, 20, 28, 31, fr='wood', arch=True, fri=3.0)
    P(rect(63, 92, 65, 116), 'wood', 1)
    # barris
    for bx in (10, 112):
        pass
    # placa (desenhada depois do telhado)
    # telhado
    roof = [(42, 40), (86, 40), (120, 66), (8, 66)]
    roof_hip(roof, 40, 66, 'roofr', 5, 8, 41, base=3.0)
    P(rect(42, 38, 86, 41), 'roofr', 5)
    edge(rect(42, 38, 86, 41), 'out', 0)
    P(rect(8, 65, 120, 68), 'roofr', 1.4 + 0.6 * (G.X % 8 < 4))
    edge(rect(8, 65, 120, 68), 'out', 0)
    darken(rect(20, 68, 108, 72) & (G.rid == RID['plast']), 1)
    # chaminés
    for (cx0, w) in ((18, 12), (94, 12)):
        ch = rect(cx0, 24, cx0 + w, 50)
        P(ch, 'stonew', tex_brick(cx0, 24, 6, 3, 71 + cx0, base=3.0, var=0.8) - 0.9 * (G.X > cx0 + w - 4) + 0.4 * (G.X < cx0 + 3))
        edge(ch, 'out', 0)
        cap = rect(cx0 - 2, 22, cx0 + w + 2, 26)
        P(cap, 'stonew', 3.9 - 0.8 * (G.Y > 24))
        edge(cap, 'out', 0)
    # luminária/lanterna
    P(rect(48, 82, 50, 84), 'metal', 2)
    t = 2 * math.pi * f / NF
    for lx in (46, 80):
        ph = 0.0 if lx < 60 else 2.0
        P(rect(lx, 86, lx + 4, 91), 'glow', 3.2 + 0.8 * math.sin(t + ph) + G.B * 0.4)
        edge(rect(lx, 86, lx + 4, 91), 'metal', 1)
        P(rect(lx + 1, 84, lx + 3, 86), 'metal', 2)
    outline()
    ground(20, 108, f, seed=5)
    # barris na frente
    for (bx, by) in ((12, 100), (108, 100)):
        m = ell(bx + 7, by + 8, 8, 10) & rect(bx - 2, by - 2, bx + 16, by + 17)
        P(m, 'wood', 3.2 - 1.2 * (G.X > bx + 9) + 0.6 * (G.X < bx + 4) - 0.8 * (G.Y > by + 13))
        P(m & ((G.Y == by + 3) | (G.Y == by + 12)), 'metal', 2.5)
        edge(m, 'out', 0)
        P(m & (G.Y == by - 1), 'wood', 4)
    # placa balançando: braço fixo no canto direito
    P(rect(104, 52, 124, 55), 'wood', 3)
    edge(rect(104, 52, 124, 55), 'out', 0)
    ang = 0.28 * math.sin(t)
    px, py = 116, 55
    ex = px + math.sin(ang) * 14
    ey = py + math.cos(ang) * 14
    P(line((px, py), (ex, ey), 1), 'metal', 2)
    sx0, sy0 = int(round(ex)) - 8, int(round(ey))
    sg = rect(sx0, sy0, sx0 + 17, sy0 + 13)
    P(sg, 'wood', 3 - 0.8 * (G.X > sx0 + 12) + tex_planks(sx0, 4, 3, 0, 0.3) * 0)
    edge(sg, 'out', 0)
    # caneca
    P(rect(sx0 + 4, sy0 + 3, sx0 + 11, sy0 + 10), 'straw', 3.0 - 0.6 * (G.X > sx0 + 8))
    P(rect(sx0 + 4, sy0 + 2, sx0 + 11, sy0 + 4), 'cream', 3)
    P(rect(sx0 + 11, sy0 + 5, sx0 + 13, sy0 + 8), 'straw', 1.4)
    smoke(24, 21, f, n=6, rise=17, maxr=6.0, drift=3.0, wind=-5.0, r0=2.0)
    smoke(100, 21, f + 6, n=6, rise=17, maxr=6.0, drift=3.0, wind=5.0, r0=2.0)


def wisps(x, y, f, n, vx, vy, spread=6.0, seed=0, ramp='straw', cols=(3.6, 2.0), life=1.0, size=1, wob=2.0):
    """partículas leves levadas pelo vento (feno, serragem, poeira)."""
    t = f / NF
    for i in range(n):
        p = (t + h1(i, seed + 1)) % 1.0
        px = x + vx * p + (h1(i, seed + 2) - 0.5) * spread + math.sin(2 * math.pi * (2 * p + h1(i, seed + 3))) * wob
        py = y + vy * p + math.cos(2 * math.pi * (p + h1(i, seed + 4))) * 1.2
        if p > 0.85 and (i % 2):
            continue
        c = cols[0] - (cols[0] - cols[1]) * p
        P(rect(round(px), round(py), round(px) + size + (1 if i % 3 == 0 else 0), round(py) + size), ramp, c)


def bird(x, y, f, k=0, col=1):
    """pássaro de 2 quadros de asa (bate a cada quadro)."""
    up = (f + k) % 2 == 0
    P(rect(x, y, x + 5, y + 3), 'out', 0)
    P(rect(x + 1, y + 1, x + 4, y + 2), 'metal', col)
    P(rect(x + 5, y - 1, x + 7, y + 2), 'out', 0)
    P(rect(x + 7, y, x + 9, y + 1), 'straw', 3)
    P(rect(x - 3, y + 1, x, y + 2), 'out', 0)
    if up:
        P(poly([(x + 1, y), (x - 3, y - 6), (x + 2, y - 6), (x + 5, y)]), 'out', 0)
        P(line((x + 2, y - 5), (x + 4, y - 1), 1), 'metal', 2)
    else:
        P(poly([(x + 1, y + 2), (x - 4, y + 6), (x + 1, y + 7), (x + 5, y + 2)]), 'out', 0)
        P(line((x + 1, y + 6), (x + 3, y + 3), 1), 'metal', 2)


def leaves(x, y, f, n=6, w=40, fall=30, seed=0, ramps=(('grass', 3.2), ('straw', 3.0), ('roofr', 3.6)), drift=14.0):
    """folhas levadas pelo vento: caem em diagonal girando (2 quadros por giro)."""
    t = f / NF
    for i in range(n):
        p = (t + i / n + h1(i, seed) * 0.2) % 1.0
        px = x + (h1(i, seed + 1) - 0.5) * w + drift * p + math.sin(2 * math.pi * (2 * p + h1(i, seed + 2))) * 5.0
        py = y + fall * p
        rp, c = ramps[i % len(ramps)]
        a = int(round(px)); b = int(round(py))
        if (f + i) % 2:
            P(rect(a, b, a + 4, b + 2), rp, c)
            P(rect(a + 1, b + 2, a + 3, b + 3), rp, c - 1.4)
            P(rect(a + 4, b + 1, a + 5, b + 2), rp, c - 1.4)
        else:
            P(rect(a, b, a + 2, b + 4), rp, c)
            P(rect(a + 2, b + 1, a + 3, b + 3), rp, c - 1.4)
            P(rect(a + 1, b + 4, a + 2, b + 5), rp, c - 1.4)


def curtain(x, y, w, h, f, ph=0.0, ramp='cream', amp=2.2):
    """cortina que o vento balança dentro da janela (cobre só a vidraça)."""
    t = 2 * math.pi * f / NF
    for j in range(h):
        a = 0.35 + 0.65 * (1 - j / h)
        s_ = math.sin(t - j * 0.5 + ph) + 0.5 * math.sin(2 * t - j * 0.9 + ph)
        cw = int(round(2.2 + amp * a * (0.5 + 0.5 * s_ / 1.5) + (1.2 if j < 3 else 0)))
        for (x0, x1) in ((x, x + cw), (x + w - cw, x + w)):
            P(rect(x0, y + j, x1, y + j + 1) & rect(x, y, x + w, y + h), ramp, 2.6 + 0.9 * math.sin(t - j * 0.5 + ph + (x0 > x) * 2) - (1.0 if j > h - 3 else 0))


def guard(x, y, w, h, f, off=0.0, d=1, helm=3):
    """sentinela de perfil que cruza a janela (recortado na vidraça)."""
    u = ((f / NF + off) % 1.0)
    cx = (x - 5 + u * (w + 10)) if d > 0 else (x + w + 5 - u * (w + 10))
    cx = int(round(cx))
    bob = int(round(math.sin(2 * math.pi * f / NF * 6) * 0.9))
    gm = rect(x, y, x + w, y + h)
    body = rect(cx - 2, y + 8 + bob, cx + 3, y + h) & gm
    P(body, 'metal', 1)
    head = (disc(cx + 0.5, y + 6 + bob, 2.4)) & gm
    P(head, 'metal', helm)
    P(rect(cx - 2, y + 4 + bob, cx + 3, y + 5 + bob) & gm, 'metal', 4)
    P(rect(cx + d * 3, y + 1, cx + d * 3 + 1, y + h) & gm, 'wood', 3)
    P(rect(cx + d * 3 - (d < 0), y, cx + d * 3 + 1 + (d > 0), y + 2) & gm, 'metal', 4)


def b_armazem(f):
    begin()
    t = 2 * math.pi * f / NF
    wall = rect(12, 56, 116, BASE + 1)
    P(wall, 'wood', tex_planks(12, 4, 81, 3.3, 0.7) + ao(56, 8, 2.2))
    P(rect(12, 106, 116, BASE + 1), 'stonew', tex_brick(12, 106, 10, 4, 82, base=3.0, var=0.8))
    P(rect(12, 106, 116, 107), 'stonew', 4.8)
    for xx in (12, 112):
        P(rect(xx, 56, xx + 4, 106), 'wood', tex_planks(xx, 2, xx, 3.3, 0.4) + 0.6 * (G.X == xx) - 0.8 * (G.X == xx + 3))
    for yy in (56, 92):
        P(rect(12, yy, 116, yy + 3), 'wood', tex_planks(yy, 3, yy, 3.4, 0.4, horiz=True) + 0.6 * (G.Y == yy) - 0.8 * (G.Y == yy + 2))
    # alçapão do sótão
    hat = rect(54, 62, 74, 74)
    P(hat, 'wood', 0.2 + G.B * 0.4)
    P(rect(55, 66, 73, 74), 'straw', 2.4 + G.B * 0.8 - 0.6 * (G.Y < 69) + (G.X % 5 == 0) * 0.8)
    P(rect(58, 70, 70, 74), 'straw', 3.2 + G.B * 0.7 + (G.X % 4 == 1) * 0.6)
    edge(hat, 'wood', 1)
    P(rect(51, 60, 77, 62), 'wood', 4)
    edge(rect(51, 60, 77, 62), 'out', 0)
    # portão duplo com fresta animada
    g = int(round(3.2 + 3.0 * math.sin(t)))
    D = rect(44, 74, 84, BASE + 1)
    P(D, 'wood', 0.3 + G.B * 0.4)
    P(D & (G.X > 64 - g - 4) & (G.X < 64 + g + 4) & (G.Y > 100), 'glow', 1.2 + G.B * 0.8 + 0.5 * math.sin(2 * t))
    P(D & (G.X >= 64 - g) & (G.X < 64 + g) & (G.Y > 98), 'glow', 2.0 + 0.5 * math.sin(t + 1) + G.B * 0.6)
    for (xa, xb, side) in ((44, 64 - g, 0), (64 + g, 84, 1)):
        if xb - xa < 2:
            continue
        L = rect(xa, 74, xb, BASE + 1)
        P(L, 'wood', tex_planks(xa, 4, 91 + side, 3.0, 0.5) - 0.6 * (G.Y < 78))
        # molduras
        P(L & ((G.Y < 77) | (G.Y > 111)), 'wood', 4.2 - 0.6 * (G.Y > 111))
        # trave em X
        if xb - xa >= 12:
            if side == 0:
                m = line((xa + 1, 78), (xb - 2, 110), 3) & L
            else:
                m = line((xb - 2, 78), (xa + 1, 110), 3) & L
            P(m, 'wood', 4.0 - 0.7 * (G.X % 4 == 0))
        P(L & ((G.X == xa) | (G.X == xb - 1)), 'wood', 1.2)
        edge(L, 'wood', 0)
    P(rect(41, 71, 87, 75), 'wood', 4.4)
    edge(rect(41, 71, 87, 75), 'out', 0)
    for xx in (41, 85):
        P(rect(xx, 71, xx + 3, BASE + 1), 'wood', 3.6 - 0.8 * (G.X == xx + 2))
    # telhado
    roof = [(28, 34), (100, 34), (125, 60), (3, 60)]
    roof_hip(roof, 34, 60, 'roofw', 4, 7, 5, base=3.0)
    P(rect(28, 32, 100, 35), 'roofw', 4.6)
    edge(rect(28, 32, 100, 35), 'out', 0)
    P(rect(3, 59, 125, 62), 'roofw', 1.4 + 0.6 * (G.X % 7 < 4))
    edge(rect(3, 59, 125, 62), 'out', 0)
    darken(rect(12, 62, 116, 66) & wall, 1)
    # guincho (viga + polia)
    P(rect(60, 52, 68, 56), 'wood', 3)
    outline()
    ground(12, 116, f, seed=7)
    # luz quente das lanternas
    for (lx, ph) in ((34, 0.0), (94, 2.2)):
        ang = 0.20 * math.sin(t + ph)
        px, py = lx, 80
        ex, ey = px + math.sin(ang) * 6, py + math.cos(ang) * 6
        warmglow(ex, ey + 4, 16, f, amp=0.35, ph=ph)
    for (lx, ph) in ((34, 0.0), (94, 2.2)):
        ang = 0.20 * math.sin(t + ph)
        px, py = lx, 80
        P(rect(px - 5, py - 1, px + 6, py + 1), 'wood', 3)
        ex, ey = px + math.sin(ang) * 6, py + math.cos(ang) * 6
        P(line((px, py), (ex, ey), 1), 'metal', 2)
        lxm, lym = int(round(ex)) - 2, int(round(ey))
        P(rect(lxm, lym, lxm + 5, lym + 7), 'glow', 3.0 + 0.8 * math.sin(2 * t + ph) + G.B * 0.4)
        edge(rect(lxm, lym, lxm + 5, lym + 7), 'metal', 1)
        P(rect(lxm - 1, lym - 1, lxm + 6, lym), 'metal', 2)
        P(rect(lxm - 1, lym + 7, lxm + 6, lym + 8), 'metal', 1)
    # corda e gancho
    ang = 0.22 * math.sin(t + 1.0)
    px, py = 64, 56
    ex, ey = px + math.sin(ang) * 18, py + math.cos(ang) * 18
    P(line((px, py), (ex, ey), 1), 'straw', 2)
    hx_, hy_ = int(round(ex)), int(round(ey))
    P(rect(hx_ - 1, hy_, hx_ + 2, hy_ + 3), 'metal', 3)
    sk = rect(hx_ - 4, hy_ + 3, hx_ + 5, hy_ + 11)
    P(sk, 'cream', 2.4 - 0.9 * (G.X > hx_ + 1) + 0.4 * (G.Y < hy_ + 6))
    edge(sk, 'out', 0)
    wisps(64, 92, f, 10, 10, -16, spread=22, seed=9, ramp='straw', cols=(4.4, 3.0), wob=2.5)
    # caixotes e sacos
    for (bx, by, bw, bh) in ((16, 96, 16, 19), (34, 102, 13, 13)):
        m = rect(bx, by, bx + bw, by + bh)
        P(m, 'wood', tex_planks(by, 4, bx + 2, 3.2, 0.5, horiz=True) - 0.7 * (G.X > bx + bw - 3))
        P(m & ((G.X < bx + 2) | (G.X >= bx + bw - 2) | (G.Y < by + 2) | (G.Y >= by + bh - 2)), 'wood', 4)
        edge(m, 'out', 0)
    for (bx, by) in ((92, 100), (103, 102), (112, 100)):
        m = ell(bx + 6, by + 8, 7, 8) & rect(bx - 2, by - 1, bx + 15, by + 16)
        P(m, 'straw', 2.4 - 1.0 * (G.X > bx + 8) + 0.7 * (G.Y < by + 4))
        P(m & (G.Y == by + 3), 'dirt', 1.5)
        edge(m, 'out', 0)


def b_celeiro(f):
    begin()
    t = 2 * math.pi * f / NF
    wall = rect(16, 68, 112, BASE + 1)
    P(wall, 'roofr', tex_planks(16, 4, 101, 3.1, 0.6) + ao(68, 7, 2.2))
    P(rect(16, 108, 112, BASE + 1), 'stonew', tex_brick(16, 108, 10, 4, 102, base=3.0, var=0.8))
    P(rect(16, 108, 112, 109), 'stonew', 4.8)
    for xx in (16, 108):
        P(rect(xx, 68, xx + 4, 108), 'cream', 2.4 + 0.5 * (G.X == xx) - 0.8 * (G.X == xx + 3))
    P(rect(16, 68, 112, 71), 'cream', 2.4 - 0.6 * (G.Y == 70))
    # janela do sótão com feno
    hat = rect(54, 60, 74, 80)
    P(hat, 'wood', 0.2 + G.B * 0.4)
    P(rect(55, 70, 73, 80), 'straw', 2.4 + G.B * 0.9 + (G.X % 5 == 0) * 0.9 - 0.5 * (G.Y < 73))
    edge(hat, 'cream', 1)
    P(rect(52, 58, 76, 61), 'cream', 3)
    edge(rect(52, 58, 76, 61), 'out', 0)
    # portão: fresta animada, interior com feno
    g = int(round(3.0 + 2.8 * math.sin(t + 1.5)))
    D = rect(40, 82, 88, BASE + 1)
    P(D, 'wood', 0.3 + G.B * 0.4)
    P(D & (G.X > 64 - g - 6) & (G.X < 64 + g + 6) & (G.Y > 96), 'straw', 1.8 + G.B * 0.9 + (G.X % 5 == 0) * 0.7)
    for (xa, xb, side) in ((40, 64 - g, 0), (64 + g, 88, 1)):
        if xb - xa < 2:
            continue
        L = rect(xa, 82, xb, BASE + 1)
        P(L, 'roofr', tex_planks(xa, 4, 111 + side, 3.0, 0.5) - 0.5 * (G.Y < 86))
        P(L & ((G.X < xa + 2) | (G.X >= xb - 2) | (G.Y < 85) | (G.Y > 111)), 'cream', 2.6 + 0.6 * (G.X < xa + 1) - 0.6 * (G.Y > 111))
        if xb - xa >= 12:
            for (a, b) in (((xa + 2, 85), (xb - 3, 111)), ((xb - 3, 85), (xa + 2, 111))):
                P(line(a, b, 3) & L, 'cream', 2.8 - 0.8 * (G.X % 4 == 0))
        edge(L, 'out', 0)
    P(rect(37, 79, 91, 83), 'cream', 3.3)
    edge(rect(37, 79, 91, 83), 'out', 0)
    for xx in (37, 88):
        P(rect(xx, 79, xx + 3, BASE + 1), 'cream', 2.8 - 0.8 * (G.X == xx + 2))
    # telhado gambrel
    roof = [(6, 70), (20, 48), (42, 28), (86, 28), (108, 48), (122, 70)]
    m = poly(roof)
    P(m, 'roofs', tex_tiles(28, 5, 8, 111, base=2.8, var=0.7, grad=(28, 70, 0.5)))
    edge(m, 'out', 0)
    inner = m & ~erode(m)
    P(inner & (G.X < 64), 'roofs', 4.0)
    P(inner & (G.X >= 64), 'roofs', 1.0)
    P(inner & (G.Y <= 30), 'roofs', 4.4)
    # quebra do gambrel
    P(line((20, 48), (108, 48), 1) & m, 'roofs', 1.0)
    P(line((19, 49), (109, 49), 1) & m, 'roofs', 4.3)
    P(rect(6, 69, 122, 72), 'roofs', 1.2 + 0.6 * (G.X % 8 < 4))
    edge(rect(6, 69, 122, 72), 'out', 0)
    darken(rect(16, 72, 112, 76) & wall, 1)
    # lucarna
    P(rect(58, 36, 70, 46), 'cream', 2.8)
    P(rect(59, 37, 69, 45), 'wood', 0.5 + G.B * 0.5)
    edge(rect(58, 36, 70, 46), 'out', 0)
    # cata-vento
    P(rect(63, 12, 65, 29), 'metal', 2.5)
    P(rect(61, 14, 67, 15), 'metal', 3)
    outline()
    ground(16, 112, f, seed=9)
    # cata-vento (flecha)
    ax = int(round(8 * math.sin(t)))
    P(line((64 - ax, 20), (64 + ax, 20), 2), 'metal', 3)
    hd = 64 + ax
    sgn = 1 if ax >= 0 else -1
    P(poly([(hd, 17), (hd + 3 * sgn, 20), (hd, 23)]), 'metal', 4)
    P(poly([(64 - ax, 17), (64 - ax - 3 * sgn, 17), (64 - ax - 1 * sgn, 20), (64 - ax - 3 * sgn, 23), (64 - ax, 23)]), 'metal', 2)
    P(rect(62, 10, 67, 12), 'glow', 3)
    # fardos
    for (bx, by) in ((10, 100), (101, 101)):
        m = rect(bx, by, bx + 16, by + 15)
        P(m, 'straw', 3.0 - 0.8 * (G.X > bx + 12) + 0.8 * (G.Y < by + 3) + (G.X % 3 == 0) * 0.4 * (G.Y % 2))
        P(m & ((G.Y == by + 5) | (G.Y == by + 10)), 'dirt', 2)
        edge(m, 'out', 0)
    wisps(66, 74, f, 9, 36, -6, spread=10, seed=3, ramp='straw', cols=(4.2, 2.4), wob=3.0)
    wisps(64, 98, f, 6, -26, -10, spread=6, seed=8, ramp='straw', cols=(4.0, 2.2), wob=2.0)


def b_forja(f):
    begin()
    t = 2 * math.pi * f / NF
    wall = rect(14, 60, 114, BASE + 1)
    P(wall, 'stone', tex_brick(14, 60, 10, 5, 121, base=2.7, var=0.8) + ao(60, 8, 1.8))
    # chaminé grande
    ch = rect(78, 18, 100, 62)
    P(ch, 'stonew', tex_brick(78, 18, 8, 4, 131, base=2.9, var=0.8) - 1.0 * (G.X > 94) + 0.5 * (G.X < 82))
    edge(ch, 'out', 0)
    cap = rect(75, 14, 103, 20)
    P(cap, 'stonew', 3.8 - 0.9 * (G.Y > 17) - 0.5 * (G.X > 98))
    edge(cap, 'out', 0)
    P(rect(80, 15, 98, 18), 'out', 0)
    # telhado baixo
    roof = [(30, 42), (96, 42), (122, 62), (6, 62)]
    roof_hip(roof, 42, 62, 'roofs', 5, 8, 141, base=2.6, capc=4)
    P(rect(30, 40, 96, 43), 'roofs', 4.2)
    edge(rect(30, 40, 96, 43), 'out', 0)
    # chaminé corta o telhado (desenhada por cima)
    ch2 = rect(78, 30, 100, 50)
    P(ch2, 'stonew', tex_brick(78, 18, 8, 4, 131, base=2.9, var=0.8) - 1.0 * (G.X > 94) + 0.5 * (G.X < 82))
    edge(ch2, 'out', 0)
    P(rect(6, 61, 122, 64), 'roofs', 1.2 + 0.6 * (G.X % 8 < 4))
    edge(rect(6, 61, 122, 64), 'out', 0)
    darken(rect(14, 64, 114, 68) & wall, 1)
    # boca da forja (arco)
    mouth = rect(28, 88, 76, BASE + 1) | ell(52, 88, 24, 16)
    P(mouth, 'stone', tex_brick(24, 70, 5, 4, 151, base=3.6, var=0.5, jit=0.3))
    inner = rect(33, 90, 71, BASE + 1) | ell(52, 90, 19, 14)
    edge(mouth, 'out', 0)
    P(inner, 'metal', 0.0 + G.B * 0.3)
    P(inner & (G.Y > 96), 'dirt', 0.5 + G.B * 0.3)
    edge(inner, 'out', 0)
    # brasas no leito
    P(rect(36, 108, 68, 112), 'fire', 0.8 + 1.2 * hash2(G.X // 2, G.Y // 2, 7) + 0.5 * math.sin(t) * 0.8)
    P(rect(34, 112, 70, BASE + 1), 'metal', 1.0 + G.B * 0.6)
    # forno/fornalha interna
    P(rect(46, 100, 58, 109), 'stonew', 2.0)
    P(rect(47, 99, 57, 100), 'stonew', 3.6)
    flame(52, 109, 24, 27, f, seed=0.3, amp=1.2)
    flame(44, 109, 10, 18, f, seed=2.1, amp=1.4)
    flame(61, 109, 10, 21, f, seed=4.4, amp=1.4)
    P(rect(38, 108, 66, 110), 'fire', 2.0 + 0.8 * np.sin(2 * t + G.X * 0.7) + G.B * 0.6)
    # ferramentas penduradas
    P(rect(86, 70, 112, 72), 'wood', 3)
    edge(rect(86, 70, 112, 72), 'out', 0)
    P(line((92, 72), (92, 82), 2), 'metal', 3)
    P(rect(88, 78, 97, 83), 'metal', 3.2 - 0.8 * (G.X > 93))
    P(line((100, 72), (100, 84), 2), 'wood', 3)
    P(poly([(98, 84), (102, 84), (103, 89), (97, 89)]), 'metal', 2.5)
    P(line((108, 72), (106, 88), 1), 'metal', 3)
    P(line((108, 72), (111, 88), 1), 'metal', 3)
    outline()
    ground(14, 114, f, seed=11)
    warmglow(52, 100, 26, f, amp=0.30, sel=('stone', 'stonew', 'dirt'))
    # bigorna
    stump = rect(82, 104, 98, BASE + 1)
    P(stump, 'wood', tex_planks(82, 3, 4, 3.0, 0.4) - 0.9 * (G.X > 93))
    edge(stump, 'out', 0)
    P(rect(82, 104, 98, 106), 'wood', 4)
    an = poly([(78, 98), (104, 98), (102, 101), (95, 102), (94, 104), (86, 104), (85, 102), (80, 101)])
    P(an, 'metal', 2.6 + 1.0 * (G.Y < 100) - 0.9 * (G.X > 96))
    edge(an, 'out', 0)
    P(poly([(104, 98), (110, 99), (104, 100)]), 'metal', 3)
    # ferro em brasa na bigorna
    P(rect(84, 95, 96, 98), 'fire', 2.6 + 1.2 * math.sin(t + 0.5) * 0.5 + G.B * 0.4)
    P(rect(84, 95, 96, 96), 'fire', 4.4)
    # barril d'água
    wb = ell(15, 105, 10, 11) & rect(4, 96, 26, 116)
    P(wb, 'wood', 3.1 - 1.2 * (G.X > 18) + 0.6 * (G.X < 10) - 0.8 * (G.Y > 110))
    P(wb & ((G.Y == 100) | (G.Y == 110)), 'metal', 2.5)
    edge(wb, 'out', 0)
    P(rect(7, 97, 23, 100), 'clothb', 1.6 + 0.6 * np.sin(t + G.X * 0.6))
    sparks(90, 94, f, n=9, spread=34, rise=30, seed=2, grav=14.0, cols=(5.0, 2.2))
    sparks(52, 96, f, n=12, spread=26, rise=34, seed=5, grav=6.0, cols=(4.6, 2.0))
    # brasas grandes subindo da fornalha
    sparks(52, 90, f, n=7, spread=26, rise=34, seed=9, grav=-6.0, size=2, cols=(4.6, 1.6))
    # martelo: golpe no quadro 6 (k=0), sobe devagar e desce rápido
    k_ = (f - 6) % NF
    hh = (0.0, 0.35, 0.6, 0.8, 0.92, 1.0, 1.0, 0.92, 0.75, 0.5, 0.25, 0.08)[k_]
    px_, py_ = 119, 80
    ang = math.radians(154.0 + 76.0 * hh)
    ex_, ey_ = px_ + 30 * math.cos(ang), py_ + 30 * math.sin(ang)
    P(line((px_, py_), (ex_, ey_), 3), 'wood', 3)
    P(line((px_ + 2, py_ - 1), (px_ + 10 * math.cos(ang), py_ + 10 * math.sin(ang)), 5), 'clothb', 2.4)
    nx_, ny_ = -math.sin(ang), math.cos(ang)
    hd = line((ex_ - nx_ * 5, ey_ - ny_ * 5), (ex_ + nx_ * 5, ey_ + ny_ * 5), 5)
    P(hd, 'metal', 3)
    edge(hd, 'out', 0)
    # fagulhas do golpe
    if k_ <= 7:
        tau = k_ / 7.0
        for i in range(16):
            a_ = math.radians(-170 + 160 * h1(i, 31))
            v_ = 14 + 26 * h1(i, 32)
            qx = 91 + math.cos(a_) * v_ * tau
            qy = 95 + math.sin(a_) * v_ * tau + 22 * tau * tau
            if qy < 112:
                P(rect(round(qx), round(qy), round(qx) + 2, round(qy) + 2), 'fire', 5.0 - 3.4 * tau)
    smoke(89, 15, f, n=11, rise=6, maxr=4.0, drift=2.4, wind=20.0, r0=2.2, bias=-0.7, curl=1.2, dith=0.3, fade=0.7)
    # vapor do barril d'água
    smoke(15, 96, f, n=7, rise=26, maxr=4.5, drift=2.0, wind=5.0, r0=1.5, curl=2.0, dith=0.4, bias=0.6)


def b_mercado(f):
    begin()
    t = 2 * math.pi * f / NF
    # interior (fundo)
    back = rect(14, 40, 114, 94)
    P(back, 'wood', tex_planks(14, 5, 201, 1.2, 0.4) + ao(40, 24, -0.0))
    P(rect(14, 40, 114, 94), 'wood', tex_planks(14, 5, 201, 1.4, 0.4) - 0.5 * (G.Y < 66))
    for yy in (76, 90):
        P(rect(14, yy, 114, yy + 3), 'wood', 3.2 - 0.9 * (G.Y == yy + 2) + 0.6 * (G.Y == yy))
    # frascos/cestas na prateleira
    for k, xx in enumerate((22, 36, 50, 78, 92, 104)):
        jar = ell(xx + 4, 72, 4, 5) & rect(xx, 66, xx + 9, 76)
        P(jar, ('dirt', 'clothr', 'straw', 'clothb', 'dirt', 'clothg')[k], 2.6 - 1.0 * (G.X > xx + 5) + 0.8 * (G.X < xx + 3))
        edge(jar, 'out', 0)
    # postes
    for xx in (7, 115):
        m = rect(xx, 30, xx + 6, BASE + 1)
        P(m, 'wood', tex_planks(xx, 2, xx, 3.4, 0.5) + 0.7 * (G.X == xx) - 0.9 * (G.X == xx + 5))
        edge(m, 'out', 0)
    # balcão
    P(rect(7, 92, 121, BASE + 1), 'wood', tex_planks(92, 4, 211, 2.9, 0.6, horiz=True) + ao(98, 12, 0.0))
    P(rect(7, 87, 121, 93), 'wood', tex_planks(87, 3, 212, 3.9, 0.4, horiz=True) + 0.8 * (G.Y == 87) - 0.9 * (G.Y == 92))
    edge(rect(7, 87, 121, 116), 'out', 0)
    sg = rect(44, 98, 84, 112)
    P(sg, 'cream', 2.4 + 0.5 * (G.Y < 100) - 0.5 * (G.Y > 109))
    edge(sg, 'wood', 1)
    for k in range(5):
        P(rect(50 + k * 7, 103, 54 + k * 7, 106), 'dirt', 1.2)
    P(rect(50, 108, 78, 109), 'dirt', 1.2)
    # mercadorias
    for r in range(2):
        for k in range(5):
            cx_, cy_ = 22 + k * 5.6 + (r % 2) * 2.5, 84 - r * 4
            a = disc(cx_, cy_, 3.4)
            P(a, 'flower', 0)
            darken(a & (G.X > cx_) & (G.Y > cy_), 0)
            P(rect(round(cx_) - 2, round(cy_) - 2, round(cx_) - 1, round(cy_) - 1), 'cream', 3)
            edge(a, 'clothr', 0)
    P(rect(15, 86, 54, 89), 'wood', 3.0)
    edge(rect(15, 86, 54, 89), 'out', 0)
    for k in range(3):
        cx_, cy_ = 62 + k * 9, 82 - (k % 2) * 3
        a = disc(cx_, cy_, 5.5)
        P(a, 'grass', 3.0 - 1.0 * (G.X > cx_ + 1) + 0.8 * (G.Y < cy_ - 2))
        P(line((cx_ - 3, cy_ + 2), (cx_ + 2, cy_ - 3), 1) & a, 'grass', 4.2)
        edge(a, 'grass', 0)
    for (cx_, cy_) in ((92, 81), (102, 82)):
        a = ell(cx_, cy_, 6.5, 5.0)
        P(a, 'straw', 3.4 - 1.2 * (G.X > cx_ + 2) + 0.6 * (G.Y < cy_ - 1))
        P(rect(cx_ - 6, cy_ - 1, cx_ + 7, cy_ + 1) & a, 'straw', 2.0)
        edge(a, 'dirt', 1)
    jug = ell(112, 80, 4, 6) & rect(106, 72, 119, 88)
    P(jug, 'dirt', 2.8 - 1.1 * (G.X > 112) + 0.7 * (G.X < 110))
    edge(jug, 'out', 0)
    # toldo listrado
    yb0 = 36
    for x in range(4, 125):
        u = (x - 4) % 8
        stripe = ((x - 4) // 8) % 2
        sc = int(round(3.2 * math.sqrt(max(0.0, 1 - ((u - 3.5) / 4.0) ** 2))))
        dy = int(round(1.7 * math.sin(t - x * 0.23)))
        dyt = int(round(0.7 * math.sin(t - x * 0.23 + 0.6)))
        yb = 58 + sc + dy
        for y in range(yb0 + dyt, yb):
            v = 2.3 + 0.9 * (y - yb0) / 24.0 + 0.55 * math.cos(t - x * 0.23) * (y > 46)
            if u == 0:
                v -= 0.9
            rp = 'clothr' if stripe == 0 else 'cream'
            vi = v if rp == 'clothr' else v + 0.4
            if y == yb - 1 or y == yb0 + dyt:
                vi = 0 if rp == 'clothr' else 0.6
            G.rid[y, x] = RID[rp]
            G.lv[y, x] = int(max(0, min(len(RAMPS[rp]) - 1, round(vi))))
    P(rect(2, 31, 126, 35), 'wood', 3.6 + 0.8 * (G.Y == 31) - 0.8 * (G.Y == 34))
    edge(rect(2, 31, 126, 35), 'out', 0)
    # mastro e bandeira
    P(rect(63, 10, 65, 31), 'wood', 3.0)
    P(rect(62, 8, 66, 10), 'clothg', 2.5)
    # lanterna central e pendurados
    outline()
    ground(7, 121, f, seed=13, wide=8)
    for (hx0, ph, kind) in ((22, 0.0, 'clothr'), (34, 1.3, 'cream'), (96, 2.6, 'clothr'), (108, 3.7, 'cream')):
        sw = 1.6 * math.sin(t + ph)
        for j in range(0, 14, 1):
            px = int(round(hx0 + sw * (j / 14.0)))
            G.rid[60 + j, px] = RID['dirt']
            G.lv[60 + j, px] = 1
        px = int(round(hx0 + sw))
        for j in range(3):
            P(rect(px - 1, 70 + j * 4, px + 2, 72 + j * 4 + 1), kind, 2.2 - 0.5 * (j % 2) + 0.4 * (kind == 'cream'))
    ang = 0.2 * math.sin(t + 0.8)
    lx, ly = 64 + math.sin(ang) * 8, 62 + math.cos(ang) * 8
    P(line((64, 61), (lx, ly), 1), 'metal', 2)
    lxm, lym = int(round(lx)) - 3, int(round(ly))
    P(rect(lxm, lym, lxm + 7, lym + 9), 'glow', 3.0 + 0.9 * math.sin(2 * t) + G.B * 0.4)
    edge(rect(lxm, lym, lxm + 7, lym + 9), 'metal', 1)
    bunting(64, 12, 4, 36, 5, f, n=8, ph=0.0)
    bunting(64, 12, 124, 36, 5, f, n=8, ph=1.2)
    flag(65, 8, 24, 13, f, 0.4, ramp='clothg', bands=[(0.4, 0.7, 'clothr')], amp=3.4)


def b_muralha(f):
    begin()
    t = 2 * math.pi * f / NF
    # muro
    wall = rect(4, 66, 88, BASE + 1)
    P(wall, 'stone', tex_brick(4, 66, 12, 5, 301, base=2.9, var=0.9, jit=0.9) + ao(66, 6, 0.0))
    P(rect(4, 66, 88, 69), 'stone', 4.4 - 0.6 * (G.Y > 67) + (G.X % 6 == 0) * 0.3)
    darken(rect(4, 69, 88, 72) & wall, 1)
    # ameias
    battlement(4, 88, 54, 9, 12, 5, seed=310)
    P(rect(4, 62, 88, 66), 'stone', 4.3 - 0.6 * (G.Y > 63) - 0.5 * (G.Y > 64))
    edge(rect(4, 62, 88, 66), 'out', 0)
    # torre
    tw = rect(76, 30, 122, BASE + 1)
    P(tw, 'stone', tex_brick(76, 30, 10, 5, 321, base=2.7, var=0.9, jit=0.8) + ao(30, 5, 0.0) - 0.9 * (G.X > 112) + 0.5 * (G.X < 82))
    battlement(76, 122, 18, 8, 12, 4, seed=330)
    P(rect(74, 28, 124, 34), 'stone', 4.0 - 0.7 * (G.Y > 29) - 0.6 * (G.Y > 31))
    edge(rect(74, 28, 124, 34), 'out', 0)
    P(rect(76, 34, 122, 36), 'stone', 1.0)
    # fendas e janela
    for (sx, sy, sh) in ((94, 44, 14), (104, 68, 14), (86, 74, 12)):
        m = rect(sx, sy, sx + 4, sy + sh)
        P(m, 'metal', 0.2)
        P(rect(sx - 1, sy - 1, sx + 5, sy), 'stone', 4.2)
        P(rect(sx, sy + sh - 4, sx + 4, sy + sh), 'glow', 1.4 + 0.8 * math.sin(t + sx)) if sx == 94 else None
    # portão em arco
    door(24, 86, 22, 30, 341, fr='stone', arch=True, fri=4.2)
    # heras
    for (ix, iy, ln) in ((6, 72, 26), (60, 68, 18), (118, 40, 40)):
        for j in range(ln):
            jj = j + int(hash2(ix, j, 7) * 2)
            P(rect(ix + int(hash2(j, ix, 8) * 4), iy + jj, ix + 2 + int(hash2(j, ix, 8) * 4), iy + jj + 1), 'grass', 1.5 + hash2(j, ix, 9) * 2)
    outline()
    ground(4, 122, f, seed=17, wide=4)
    # tocha
    for (tx_, ty_, ph) in ((58, 86, 0.0), (108, 96, 2.0)):
        pass
    for (tx_, ty_, ph) in ((60, 84, 0.0), (110, 90, 2.0)):
        warmglow(tx_, ty_ - 4, 14, f, amp=0.35, ph=ph, sel=('stone',))
    for (tx_, ty_, ph) in ((60, 84, 0.0), (110, 90, 2.0)):
        P(rect(tx_ - 1, ty_, tx_ + 2, ty_ + 14), 'wood', 3.0)
        P(rect(tx_ - 3, ty_ - 1, tx_ + 4, ty_ + 2), 'metal', 2.6)
        P(rect(tx_ - 4, ty_ - 3, tx_ + 5, ty_ - 1), 'metal', 3.0)
        flame(tx_ + 0.5, ty_ - 2, 9, 14, f, seed=ph)
        sparks(tx_, ty_ - 8, f, n=6, spread=10, rise=18, seed=int(ph * 5) + 3, grav=2.0, cols=(5.0, 2.4))
        smoke(tx_, ty_ - 14, f, n=4, rise=16, maxr=3.5, drift=2.0, wind=3.0, r0=1.4, bias=-0.4)
    # estandarte da torre
    P(rect(100, 2, 102, 20), 'wood', 3.2)
    P(rect(99, 0, 103, 2), 'clothg', 3)
    flag(102, 6, 24, 15, f, 0.0, ramp='clothr', bands=[(0.38, 0.62, 'clothg')], amp=4.4)
    hang_banner(36, 70, 9, 15, f, 1.0, ramp='clothb', bands=[(0.35, 0.6, 'clothg')], amp=1.6)


def cliff_top(x, lo=26, hi=44, seed=401):
    k = x / 7.0
    a = hash2(int(k), 0, seed)
    b = hash2(int(k) + 1, 0, seed)
    fr = k - int(k)
    v = a + (b - a) * (fr * fr * (3 - 2 * fr))
    return lo + (hi - lo) * v


def block3d(x, yb, w, h, d, ramp='stone', seed=0, base=3.2):
    front = rect(x, yb - h, x + w, yb)
    top = poly([(x, yb - h), (x + w, yb - h), (x + w - 4, yb - h - d), (x + 4, yb - h - d)])
    P(front, ramp, base + 0.2 * np.sin(G.X * 0.9 + seed) * 0 + (hash2(G.X // 3, G.Y // 3, seed) - 0.5) * 0.9 - 0.6 * (G.Y > yb - 3) + 0.5 * (G.X < x + 2))
    P(top, ramp, base + 1.3 + (hash2(G.X // 2, G.Y // 2, seed + 1) - 0.5) * 0.7)
    edge(front, 'out', 0)
    edge(top, 'out', 0)
    P(rect(x + 1, yb - h + 1, x + w - 1, yb - h + 2), ramp, base + 1.5)


def b_pedreira(f):
    begin()
    t = 2 * math.pi * f / NF
    pts = [(4, 104)] + [(x, cliff_top(x, 14, 40)) for x in range(4, 125, 3)] + [(124, 104)]
    cl = poly(pts)
    P(cl, 'stonew', tex_brick(4, 10, 16, 8, 401, base=2.3, var=1.0, jit=1.0) + (70 - G.X) / 140.0 * 1.0 - 0.5 * (G.Y > 80))
    for yy in (40, 54, 66):
        P(cl & (np.abs(G.Y - (yy + 3 * np.sin(G.X * 0.13 + yy))) < 0.6), 'stonew', 0.8)
    inner = cl & ~erode(cl)
    P(inner & (G.Y < 60), 'stonew', 4.8)
    for (a_, b_) in (((20, 30), (24, 56)), ((30, 38), (26, 70)), ((112, 32), (108, 64))):
        P(line(a_, b_, 1) & cl, 'stonew', 0.4)
    # banco de extração (terraço)
    topf = poly([(40, 62), (102, 62), (110, 74), (32, 74)])
    darken(rect(28, 50, 114, 62) & cl, 1)
    darken(rect(28, 56, 114, 62) & cl, 1)
    P(topf, 'stonew', 4.3 + (hash2(G.X // 3, G.Y // 2, 12) - 0.5) * 0.8 - 0.5 * (G.X > 90))
    edge(topf, 'out', 0)
    P(rect(42, 63, 100, 64), 'stonew', 5.0)
    # frente do banco em dois degraus de corte, blocos grandes e fendas
    f1 = rect(32, 74, 110, 90)
    P(f1, 'stonew', tex_brick(32, 74, 13, 8, 412, base=2.0, var=0.8, jit=0.6) - 0.7 * (G.X > 96) + 0.3 * (G.Y < 80))
    P(rect(32, 74, 110, 76), 'stonew', 4.6)
    darken(rect(32, 76, 110, 80) & f1, 1)
    f2 = rect(40, 90, 104, 104)
    P(f2, 'stonew', tex_brick(40, 90, 11, 7, 413, base=1.6, var=0.8, jit=0.5) - 0.6 * (G.X > 92))
    P(rect(40, 90, 104, 92), 'stonew', 4.0)
    darken(rect(40, 92, 104, 95) & f2, 1)
    edge_under(f2, 'stonew', 0)
    edge_under(f1 & (G.Y < 90), 'stonew', 0)
    for k in range(9):
        xx = 36 + k * 8 + (k % 2) * 2
        P(rect(xx, 78, xx + 2, 80), 'stonew', 0.0)
        P(rect(xx, 79, xx + 1, 80), 'stonew', 1.0)
    for k in range(7):
        xx = 44 + k * 9 + (k % 3)
        P(rect(xx, 95, xx + 2, 97), 'stonew', 0.0)
    P(line((60, 77), (63, 86), 1), 'stonew', 0.0)
    P(line((86, 92), (84, 102), 1), 'stonew', 0.0)
    P(rect(32, 74, 33, 90), 'stonew', 4.2)
    # chão
    gd = rect(4, 98, 124, BASE + 1)
    P(gd, 'dirt', 2.2 + (hash2(G.X // 2, G.Y // 2, 4) - 0.5) * 1.6 + 0.6 * (G.Y < 102))
    for k in range(16):
        rx_, ry_ = int(8 + hash2(k, 1, 61) * 112), int(104 + hash2(k, 2, 61) * 9)
        P(ell(rx_, ry_, 2.5, 1.8), 'stonew', 3.6 - 0.9 * (hash2(k, 3, 61)))
    block3d(8, 115, 30, 15, 6, ramp='stonew', seed=1)
    block3d(40, 115, 24, 11, 5, ramp='stonew', seed=2)
    block3d(12, 100, 24, 12, 5, ramp='stonew', seed=3)
    block3d(106, 115, 16, 10, 4, ramp='stonew', seed=4)
    P(line((46, 101), (52, 95), 1), 'wood', 3)
    P(line((50, 93), (55, 97), 2), 'metal', 3.5)
    outline()
    ground(4, 124, f, seed=19, wide=2)
    mast = rect(98, 34, 104, BASE + 1)
    P(mast, 'wood', tex_planks(98, 2, 3, 3.3, 0.5) + 0.6 * (G.X == 98) - 0.9 * (G.X == 103))
    edge(mast, 'out', 0)
    P(poly([(104, 112), (112, 112), (104, 100)]), 'wood', 2.6)
    P(poly([(98, 112), (90, 112), (98, 100)]), 'wood', 2.6)
    jib = line((101, 40), (50, 54), 4)
    P(jib, 'wood', 3.6 - 0.9 * (G.Y > 50 + (101 - G.X) * 0.27) + (G.X % 5 == 0) * 0.3)
    edge(jib, 'out', 0)
    br = line((101, 74), (74, 50), 3)
    P(br, 'wood', 3.0 - 0.6 * (G.X % 4 == 0))
    P(disc(50, 56, 3), 'metal', 3)
    edge(disc(50, 56, 3), 'out', 0)
    ang = 0.20 * math.sin(t)
    ex, ey = 50 + math.sin(ang) * 30, 57 + math.cos(ang) * 30
    P(line((50, 58), (ex, ey), 1), 'straw', 2.6)
    bx0, by0 = int(round(ex)), int(round(ey))
    P(rect(bx0 - 6, by0 - 1, bx0 + 7, by0 + 2), 'metal', 2.2)
    bk = rect(bx0 - 9, by0 + 2, bx0 + 10, by0 + 16)
    P(bk, 'stonew', 3.4 - 0.9 * (G.X > bx0 + 4) + 0.6 * (G.Y < by0 + 6) + (hash2(G.X // 2, G.Y // 2, 5) - 0.5) * 0.7)
    edge(bk, 'out', 0)
    P(line((bx0 - 7, by0 + 1), (bx0, by0 - 1), 1), 'straw', 2.2)
    P(line((bx0 + 7, by0 + 1), (bx0, by0 - 1), 1), 'straw', 2.2)
    P(rect(100, 26, 102, 36), 'wood', 3)
    flag(102, 26, 16, 9, f, 0.0, ramp='clothr', amp=3.0)
    smoke(70, 100, f, n=9, rise=30, maxr=8.0, drift=3.0, wind=5.0, ramp='dust', r0=2.5, bias=0.9, dith=0.25, curl=4.0)
    smoke(104, 108, f + 3, n=6, rise=20, maxr=5.5, drift=2.0, wind=-3.0, ramp='dust', r0=2.0, bias=0.9, dith=0.25, curl=3.0)
    smoke(22, 96, f + 5, n=6, rise=18, maxr=5.5, drift=2.0, wind=3.0, ramp='dust', r0=2.0, bias=0.9, dith=0.25, curl=3.0)
    sparks(60, 98, f, n=14, spread=40, rise=26, seed=21, grav=14.0, ramp='dust', cols=(4.4, 2.6))


def b_quartel(f):
    begin()
    t = 2 * math.pi * f / NF
    wall = rect(18, 62, 110, BASE + 1)
    P(wall, 'stone', tex_brick(18, 62, 10, 5, 501, base=2.9, var=0.9, jit=0.7) + ao(62, 7, 1.8) - 0.8 * (G.X > 104))
    P(rect(18, 106, 110, 108), 'stone', 4.5)
    # cantoneiras
    for xx in (18, 104):
        m = rect(xx, 62, xx + 6, BASE + 1)
        P(m, 'stone', tex_brick(xx, 62, 6, 5, 511, base=3.6, var=0.5, jit=0.0) - 0.7 * (G.X >= xx + 5))
        edge(m, 'stone', 1)
    # janelas estreitas em arco
    window(30, 72, 8, 18, f, ph=0.7, arch=True, fr='stone', fri=4.2, flick=0.8)
    window(90, 72, 8, 18, f, ph=2.4, arch=True, fr='stone', fri=4.2, flick=0.8)
    guard(30, 72, 8, 18, f, off=0.0, d=1)
    guard(90, 72, 8, 18, f, off=0.5, d=-1)
    # placa com escudo e espadas cruzadas
    pl = rect(54, 66, 74, 82)
    P(pl, 'stone', 4.0 - 0.6 * (G.X > 70))
    edge(pl, 'out', 0)
    sh = poly([(58, 68), (70, 68), (70, 76), (64, 81), (58, 76)])
    P(sh, 'clothr', 2.2 - 0.6 * (G.X > 65))
    edge(sh, 'clothg', 2)
    P(line((60, 80), (68, 70), 1), 'metal', 4)
    P(line((68, 80), (60, 70), 1), 'metal', 4)
    P(rect(63, 72, 66, 76), 'clothg', 2.8)
    # porta
    door(54, 88, 20, 28, 531, fr='stone', arch=True, fri=4.2)
    steps(52, 76, 114, 1)
    # telhado azul
    roof = [(30, 42), (98, 42), (122, 62), (6, 62)]
    roof_hip(roof, 42, 62, 'roofg', 5, 8, 541, base=3.0, capc=5)
    P(rect(30, 40, 98, 43), 'roofg', 5)
    edge(rect(30, 40, 98, 43), 'out', 0)
    P(rect(6, 61, 122, 64), 'roofg', 1.4 + 0.6 * (G.X % 8 < 4))
    edge(rect(6, 61, 122, 64), 'out', 0)
    darken(rect(18, 64, 110, 68) & wall, 1)
    # mastro do estandarte
    P(rect(63, 14, 65, 42), 'wood', 3)
    P(rect(62, 12, 66, 14), 'clothg', 3)
    outline()
    ground(18, 110, f, seed=23)
    # tochas
    for (tx_, ty_, ph) in ((49, 92, 0.0), (79, 92, 2.0)):
        warmglow(tx_, ty_ - 3, 16, f, amp=0.35, ph=ph, sel=('stone',))
    for (tx_, ty_, ph) in ((49, 92, 0.0), (79, 92, 2.0)):
        P(rect(tx_ - 1, ty_, tx_ + 2, ty_ + 10), 'wood', 3)
        P(rect(tx_ - 3, ty_ - 1, tx_ + 4, ty_ + 1), 'metal', 3)
        flame(tx_ + 0.5, ty_ - 1, 10, 17, f, seed=ph, amp=1.5)
        sparks(tx_, ty_ - 8, f, n=7, spread=10, rise=22, seed=int(ph * 7) + 1, grav=-1.0, cols=(5.0, 2.0))
    # estandartes laterais
    hang_banner(40, 68, 8, 26, f, 0.0, ramp='clothr', bands=[(0.3, 0.45, 'clothg')], amp=2.6, speed=2)
    hang_banner(83, 68, 8, 26, f, 1.8, ramp='clothr', bands=[(0.3, 0.45, 'clothg')], amp=2.6, speed=2)
    flag(65, 14, 26, 14, f, 0.5, ramp='clothr', bands=[(0.4, 0.62, 'clothg')], amp=4.6, speed=2)
    # rack de armas
    rk = rect(4, 96, 8, BASE + 1)
    P(rk, 'wood', 3)
    P(rect(4, 96, 22, 98), 'wood', 3.4)
    P(rect(18, 96, 22, BASE + 1), 'wood', 3)
    for k in range(4):
        P(line((7 + k * 4, 100), (9 + k * 4, 80 - (k % 2) * 3), 1), 'wood', 2.5)
        P(rect(8 + k * 4, 77 - (k % 2) * 3, 11 + k * 4, 81 - (k % 2) * 3), 'metal', 4)
    sd = disc(12, 108, 6)
    P(sd, 'clothb', 2.5 - 1.0 * (G.X > 13) + 0.6 * (G.Y < 106))
    P(rect(11, 102, 14, 115), 'cream', 3)
    edge(sd, 'out', 0)
    # boneco de treino
    P(rect(116, 92, 119, BASE + 1), 'wood', 3.0)
    P(rect(110, 98, 124, 101), 'wood', 3.4)
    sw_ = 1.6 * math.sin(t)
    P(rect(110 + round(sw_), 98, 124 + round(sw_), 101), 'wood', 3.4)
    P(ell(117.5 + sw_, 90, 4.5, 5), 'cream', 2.5 - 0.8 * (G.X > 118 + sw_))
    edge(ell(117.5 + sw_, 90, 4.5, 5), 'out', 0)
    # poeira de treino levantada rente ao chão
    wisps(84, 110, f, 14, 40, -8, spread=14.0, seed=17, ramp='dust', cols=(3.8, 1.8), size=2, wob=1.5)


def vine(x, y, ln, f, ph, amp=1.3):
    t = 2 * math.pi * f / NF
    for j in range(ln):
        px = x + int(round(amp * (j / max(ln - 1, 1)) * math.sin(t - j * 0.3 + ph)))
        py = y + j
        if 0 <= px < G.w - 1 and 0 <= py < G.h:
            for dx in (0, 1 if j % 3 == 0 else 0):
                G.rid[py, px + dx] = RID['grass']
                G.lv[py, px + dx] = int(min(4, 1 + hash2(j, x, 5) * 3))


def b_ruinas(f):
    begin()
    t = 2 * math.pi * f / NF
    # parede alta (direita)
    R = poly([(76, 54), (82, 42), (88, 48), (94, 36), (100, 46), (106, 40), (112, 48), (120, 44), (120, 116), (76, 116)])
    P(R, 'stonew', tex_brick(76, 36, 10, 5, 601, base=2.7, var=0.9, jit=0.9) + ao(36, 80, 0.0) - 0.8 * (G.X > 112))
    # parede esquerda
    Lw = poly([(8, 78), (14, 64), (20, 70), (28, 56), (36, 66), (42, 62), (50, 74), (50, 116), (8, 116)])
    P(Lw, 'stonew', tex_brick(8, 56, 10, 5, 611, base=2.6, var=0.9, jit=0.9) - 0.6 * (G.X > 40))
    # muro baixo central + porta
    Mw = poly([(50, 96), (56, 90), (62, 94), (68, 88), (76, 96), (76, 116), (50, 116)])
    P(Mw, 'stonew', tex_brick(50, 88, 9, 5, 621, base=2.9, var=0.9, jit=0.9))
    for m_ in (R, Lw, Mw):
        edge(m_, 'out', 0)
        inn = m_ & ~erode(m_)
        P(inn & (G.Y < 100) & ((shift(m_, 1, 0) == False)), 'stonew', 4.8)
    # janela quebrada e portal
    win = rect(92, 62, 102, 80) | ell(97, 62, 5, 5)
    P(win & R, 'metal', 0.3 + G.B * 0.3)
    edge(win & R, 'stonew', 4.2)
    dm = rect(54, 98, 73, 116) | ell(63.5, 98, 9.5, 6)
    P(dm & ~(G.Y < 94), 'metal', 0.0 + G.B * 0.3)
    P(rect(56, 108, 72, 116), 'dirt', 0.8)
    edge(dm & ~(G.Y < 94), 'out', 0)
    # brasas no portal
    for k in range(7):
        P(ell(58 + k * 2.2, 112 + (k % 2), 2.2, 1.3), 'fire', 1.0 + 1.5 * hash2(k, 4, 9) + 1.0 * math.sin(t + k * 1.3) * 0.5 + 0.3)
    P(rect(57, 112, 71, 114), 'fire', 1.2 + (np.sin(t + G.X * 0.9) + 1) * 0.7)
    # vigas carbonizadas
    for (qa, qb, sd_) in (((14, 76), (37, 101), 3), ((84, 78), (109, 105), 5)):
        bm = line(qa, qb, 4)
        # extremidades quebradas e rachadas
        cut = (hash2(G.X, G.Y, sd_) > 0.55) & ((np.hypot(G.X - qa[0], G.Y - qa[1]) < 3) | (np.hypot(G.X - qb[0], G.Y - qb[1]) < 3))
        bm = bm & ~cut
        gr = hash2(G.X // 2, G.Y, sd_ + 1)
        P(bm, 'wood', 0.9 + 1.0 * gr - 0.5 * (G.Y > (qa[1] + (G.X - qa[0]) * (qb[1] - qa[1]) / (qb[0] - qa[0])) + 1))
        edge_under(bm, 'out', 0)
        P(bm & (hash2(G.X, G.Y, sd_ + 2) > 0.9), 'metal', 1.0)
        P(bm & (hash2(G.X // 3, G.Y // 2, sd_ + 3) > 0.93), 'fire', 0.5 + 0.8 * np.sin(t + G.X * 0.3) * 0.5)
    # musgo
    for m_ in (R, Lw, Mw):
        for xx in range(0, 128):
            col = m_[:, xx]
            ys = np.where(col)[0]
            if len(ys) and hash2(xx, 1, 33) > 0.45:
                y0 = ys[0]
                for j in range(int(hash2(xx, 2, 33) * 5) + 1):
                    G.rid[y0 + j, xx] = RID['grass']
                    G.lv[y0 + j, xx] = int(1 + hash2(xx, j, 4) * 3)
    outline()
    ground(8, 120, f, seed=29, wide=3)
    # pedras caídas
    for (bx, by, bw, bh) in ((14, 115, 14, 8), (52, 115, 12, 6), (84, 115, 16, 9), (104, 115, 12, 6)):
        block3d(bx, by, bw, bh, 3, ramp='stonew', seed=bx, base=3.0)
    # bandeira rasgada
    P(rect(95, 16, 97, 38), 'wood', 3)
    flag(97, 17, 16, 9, f, 0.3, ramp='clothr', amp=3.6, swallow=False, rag=True)
    # heras
    for (vx, vy, ln, ph) in ((10, 78, 18, 0.0), (22, 70, 14, 1.0), (78, 54, 22, 2.0), (116, 46, 28, 3.0), (46, 74, 12, 4.0)):
        vine(vx, vy, ln, f, ph)
    sparks(63, 108, f, n=12, spread=14, rise=34, seed=31, grav=-2.0, cols=(4.4, 1.6))
    smoke(63, 90, f, n=5, rise=30, maxr=4.0, drift=3.0, wind=6.0, r0=1.5, bias=-0.3)
    smoke(30, 80, f + 4, n=4, rise=22, maxr=3.5, drift=2.0, wind=-4.0, r0=1.4, bias=-0.3)
    wisps(64, 70, f, 10, 18, -10, spread=60, seed=5, ramp='dust', cols=(4.0, 2.6), wob=3.0)


def b_scriptorium(f):
    begin()
    t = 2 * math.pi * f / NF
    wall = rect(20, 62, 108, BASE + 1)
    P(wall, 'stonew', tex_brick(20, 62, 10, 5, 701, base=3.1, var=0.8, jit=0.7) + ao(62, 7, 1.8) - 0.8 * (G.X > 102))
    P(rect(20, 106, 108, 108), 'stonew', 4.8)
    for xx in (20, 102):
        m = rect(xx, 62, xx + 6, BASE + 1)
        P(m, 'stonew', tex_brick(xx, 62, 6, 5, 711, base=3.8, var=0.5, jit=0.0) - 0.7 * (G.X >= xx + 5))
        edge(m, 'stonew', 1)
    window(30, 72, 9, 22, f, ph=0.7, arch=True, fr='stonew', fri=4.3, flick=1.3)
    window(89, 72, 9, 22, f, ph=2.6, arch=True, fr='stonew', fri=4.3, flick=1.3)
    # janela central com vela
    window(58, 66, 12, 26, f, ph=1.5, arch=True, fr='stonew', fri=4.3, flick=1.2)
    P(rect(58, 86, 70, 92), 'wood', 2.2)
    P(rect(58, 86, 70, 87), 'wood', 3.6)
    P(rect(60, 83, 67, 86), 'cream', 3.0 - 0.8 * (G.X > 64))
    P(rect(63, 76, 66, 86), 'cream', 2.8 - 0.7 * (G.X > 64))
    P(rect(61, 85, 69, 86), 'metal', 3)
    # porta
    door(56, 98, 16, 17, 731, fr='stonew', arch=True, fri=4.3)
    # telhado
    roof = [(38, 42), (90, 42), (122, 62), (6, 62)]
    roof_hip(roof, 42, 62, 'roofp', 5, 8, 741, base=3.0, capc=5)
    P(rect(38, 40, 90, 43), 'roofp', 5)
    edge(rect(38, 40, 90, 43), 'out', 0)
    P(rect(6, 61, 122, 64), 'roofp', 1.4 + 0.6 * (G.X % 8 < 4))
    edge(rect(6, 61, 122, 64), 'out', 0)
    darken(rect(20, 64, 108, 68) & wall, 1)
    # campanário
    cp = rect(54, 26, 74, 43)
    P(cp, 'stonew', tex_brick(54, 26, 6, 4, 751, base=3.5, var=0.6, jit=0.3) - 0.8 * (G.X > 70))
    edge(cp, 'out', 0)
    op_ = rect(59, 30, 69, 43) | ell(64, 30, 5, 4)
    P(op_, 'metal', 0.3 + G.B * 0.3)
    edge(op_, 'out', 0)
    cr = poly([(51, 27), (64, 12), (77, 27)])
    P(cr, 'roofp', tex_tiles(12, 4, 6, 761, base=3.2, var=0.6))
    edge(cr, 'out', 0)
    P(rect(63, 7, 65, 13), 'clothg', 3)
    chm = rect(24, 28, 35, 54)
    P(chm, 'stonew', tex_brick(24, 28, 6, 3, 771, base=3.1, var=0.8) - 0.9 * (G.X > 31))
    edge(chm, 'out', 0)
    cpp = rect(22, 26, 37, 30)
    P(cpp, 'stonew', 3.9 - 0.8 * (G.Y > 28))
    edge(cpp, 'out', 0)
    outline()
    ground(20, 108, f, seed=31)
    # sino
    ang = 0.6 * math.sin(t)
    px, py = 64, 31
    ex, ey = px + math.sin(ang) * 4, py + math.cos(ang) * 4
    bell = poly([(ex - 2, ey), (ex + 3, ey), (ex + 4, ey + 6), (ex - 3, ey + 6)])
    P(bell, 'clothg', 2.6 - 0.8 * (G.X > ex + 1) + 0.6 * (G.Y < ey + 3))
    edge(bell, 'out', 0)
    P(rect(round(ex), round(ey) + 6, round(ex) + 1, round(ey) + 8), 'metal', 3)
    # estandartes e lanterna
    hang_banner(43, 70, 10, 24, f, 0.0, ramp='clothr', bands=[(0.28, 0.42, 'clothg')], amp=2.0)
    hang_banner(76, 70, 10, 24, f, 2.0, ramp='clothb', bands=[(0.28, 0.42, 'clothg')], amp=2.0)
    flame(66.0, 77, 5, 10, f, seed=1.0)
    P(rect(63, 76, 66, 77), 'metal', 3)
    # lanterna ao lado da porta
    P(rect(80, 96, 82, 98), 'metal', 2)
    P(rect(79, 98, 84, 104), 'glow', 3.0 + 0.9 * math.sin(2 * t + 0.4) + G.B * 0.4)
    edge(rect(79, 98, 84, 104), 'metal', 1)
    # chaminé fina
    smoke(29, 25, f, n=9, rise=21, maxr=8.0, drift=3.0, wind=16.0, r0=2.2, curl=3.5, dith=0.35)
    sparks(66, 72, f, n=5, spread=6, rise=8, seed=41, grav=0.0, ramp='glow', cols=(3.8, 2.2))


def ring_m(cx, cy, r0, r1):
    d = np.hypot(G.X + 0.5 - cx, G.Y + 0.5 - cy)
    return (d >= r0) & (d < r1)


def b_serraria(f):
    begin()
    t = 2 * math.pi * f / NF
    P(rect(16, 58, 112, 104), 'wood', tex_planks(16, 5, 801, 1.5, 0.5) + ao(58, 10, 1.0) - 0.4)
    # chão de terra/serragem
    P(rect(8, 100, 120, BASE + 1), 'dirt', 2.4 + (hash2(G.X // 2, G.Y // 2, 3) - 0.5) * 1.6)
    P(rect(8, 100, 120, 101), 'dirt', 3.6)
    sd = hash2(G.X, G.Y, 8) > 0.9
    P(rect(24, 102, 100, BASE + 1) & sd, 'straw', 1.6)
    # polia grande e correia
    ph0 = 2 * math.pi * f / NF * (15.0 / 30.0)
    cx_, cy_ = 100, 78
    pul = disc(cx_, cy_, 11)
    P(pul, 'wood', 3.0 - 0.9 * (G.X > cx_ + 3) + 0.5 * (G.Y < cy_ - 4))
    P(disc(cx_, cy_, 8), 'wood', 1.2)
    edge(pul, 'out', 0)
    for k in range(4):
        a = ph0 + k * math.pi / 2
        P(line((cx_, cy_), (cx_ + 8 * math.cos(a), cy_ + 8 * math.sin(a)), 3), 'wood', 3.6 - 0.8 * (k % 2))
    P(disc(cx_, cy_, 2.5), 'metal', 3.5)
    # serra
    sx_, sy_ = 62, 72
    ang0 = -2 * math.pi * f / NF * (240.0 / 360.0)
    R_ = 21
    teeth = 12
    blade = disc(sx_, sy_, R_)
    pit = 2 * math.pi / teeth
    for k in range(teeth):
        a = ang0 + k * pit
        tri = poly([(sx_ + (R_ - 1) * math.cos(a), sy_ + (R_ - 1) * math.sin(a)),
                    (sx_ + (R_ + 4) * math.cos(a + pit * 0.15), sy_ + (R_ + 4) * math.sin(a + pit * 0.15)),
                    (sx_ + (R_ - 1) * math.cos(a + pit), sy_ + (R_ - 1) * math.sin(a + pit))])
        blade = blade | tri
    P(blade, 'metal', 3.0 - 0.9 * (G.X > sx_ + 4) + 0.7 * (G.Y < sy_ - 5) + G.B * 0.3)
    P(disc(sx_, sy_, R_ - 3), 'metal', 2.8 + 0.7 * (G.Y < sy_ - 3) - 0.6 * (G.X > sx_ + 5))
    P(ring_m(sx_, sy_, R_ - 7, R_ - 6), 'metal', 1.6)
    for k in range(6):
        a = ang0 + k * math.pi / 3
        P(disc(sx_ + 12 * math.cos(a), sy_ + 12 * math.sin(a), 3.2), 'wood', 0.5)
    P(disc(sx_, sy_, 3.5), 'metal', 4)
    P(disc(sx_, sy_, 1.5), 'metal', 1)
    edge(blade, 'out', 0)
    # correia (tracejado que corre)
    for (a, b) in (((sx_ + 3, sy_ - 3), (cx_ - 3, cy_ - 9)), ((sx_ + 3, sy_ + 3), (cx_ - 3, cy_ + 9))):
        n = int(max(abs(b[0] - a[0]), abs(b[1] - a[1])))
        for i in range(n + 1):
            u = i / max(n, 1)
            px, py = int(round(a[0] + (b[0] - a[0]) * u)), int(round(a[1] + (b[1] - a[1]) * u))
            G.rid[py, px] = RID['dirt']
            G.lv[py, px] = 2 if ((i + f) // 2) % 2 == 0 else 0
    # mesa de corte
    tb = rect(22, 94, 104, 100)
    P(tb, 'wood', tex_planks(94, 3, 811, 3.7, 0.4, horiz=True) + 0.8 * (G.Y == 94) - 0.8 * (G.Y == 99))
    edge(tb, 'out', 0)
    for xx in (26, 96):
        P(rect(xx, 100, xx + 5, BASE + 1), 'wood', tex_planks(xx, 2, 8, 3.0, 0.4) - 0.8 * (G.X == xx + 4))
        edge(rect(xx, 100, xx + 5, BASE + 1), 'out', 0)
    bz = rect(31, 106, 96, 109)
    P(bz, 'wood', 2.8 + 0.9 * (G.Y == 106) - 0.9 * (G.Y == 108))
    edge(bz, 'out', 0)
    for xx in (26, 96):
        P(rect(xx, 101, xx + 5, 103), 'metal', 2.6)
        P(rect(xx, 110, xx + 5, 112), 'metal', 2.0)
    for xx in range(25, 104, 14):
        P(rect(xx, 94, xx + 1, 100), 'wood', 1.0)
    for xx in (30, 55, 83, 98):
        P(rect(xx, 98, xx + 3, 99), 'metal', 3.2)
    P(rect(48, 93, 80, 94) & (hash2(G.X, G.Y, 3) > 0.45), 'straw', 3.6)
    # tora deslizando
    lx = int(round(24 + 7 * math.sin(t)))
    lg = rect(lx, 86, lx + 46, 95) | ell(lx, 90.5, 3.5, 5)
    P(lg, 'wood', tex_planks(0, 1, 9, 2.8, 0.2, horiz=True) * 0 + 2.5 + (np.sin(G.Y * 1.3 + (G.X // 5)) * 0.5) - 0.9 * (G.Y > 91) + 0.6 * (G.Y < 86))
    P(ell(lx, 90.5, 3.5, 5), 'wood', 4.6 - 1.2 * (np.hypot(G.X - lx, (G.Y - 90.5) / 1.4).astype(int) % 2 == 0))
    for (kx, ky) in ((lx + 14, 89), (lx + 31, 92), (lx + 40, 88)):
        P(ell(kx, ky, 2.2, 1.5), 'wood', 0.7)
        P(ell(kx, ky, 1.0, 0.7), 'wood', 3.8)
    P(rect(lx + 4, 86, lx + 46, 87), 'wood', 4.0)
    P(rect(lx + 4, 94, lx + 46, 95) & ~lg, 'wood', 0.5)
    edge(lg, 'out', 0)
    cutk = rect(lx + 22, 86, lx + 24, 95) & lg
    P(cutk, 'metal', 0.5)
    outline()
    # postes e telhado
    for xx in (10, 112):
        m = rect(xx, 38, xx + 7, BASE + 1)
        P(m, 'wood', tex_planks(xx, 2, xx, 3.4, 0.5) + 0.7 * (G.X == xx) - 0.9 * (G.X == xx + 6))
        edge(m, 'out', 0)
    roof = [(26, 34), (102, 34), (126, 58), (2, 58)]
    roof_hip(roof, 34, 58, 'roofw', 4, 7, 821, base=3.0)
    P(rect(26, 32, 102, 35), 'roofw', 4.6)
    edge(rect(26, 32, 102, 35), 'out', 0)
    P(rect(2, 57, 126, 60), 'roofw', 1.4 + 0.6 * (G.X % 7 < 4))
    edge(rect(2, 57, 126, 60), 'out', 0)
    outline()
    ground(8, 120, f, seed=37, wide=3)
    # pilha de tábuas
    for k in range(6):
        P(rect(100, 103 + k * 2, 124, 105 + k * 2), 'wood', 3.6 - 0.8 * (k % 2) + 0.4 * (G.X % 9 == 0))
    edge(rect(100, 103, 124, 115), 'out', 0)
    # pilha de toras deitadas (casca, nós e topo com anéis)
    for k, (lx0, lx1, ly2, rad) in enumerate(((4, 38, 110, 5), (6, 34, 100, 5), (10, 33, 91, 4), (30, 52, 111, 4))):
        bd = rect(lx0 + 2, ly2 - rad, lx1, ly2 + rad + 1)
        bark = 2.1 + 0.9 * (np.sin((G.X * 0.55 + k * 2) + 2.0 * np.sin(G.Y * 0.9)) > 0.55) - 0.4 * (np.sin(G.X * 1.7 + G.Y * 0.4 + k) > 0.8)
        bark = bark + 0.9 * (G.Y < ly2 - rad + 2) - 1.0 * (G.Y > ly2 + rad - 2) + 0.3 * (G.X < lx0 + 8) - 0.5 * (G.X > lx1 - 4)
        P(bd, 'wood', bark)
        P(rect(lx0 + 2, ly2 - rad, lx1, ly2 - rad + 1), 'wood', 4.2)
        edge(bd, 'out', 0)
        kx = lx0 + 10 + (k * 7) % 13
        P(ell(kx, ly2 + 1, 2.0, 1.4), 'wood', 0.6)
        P(ell(kx, ly2 + 1, 1.0, 0.7), 'wood', 4.0)
        en = ell(lx0 + 2, ly2 + 0.5, 3.0, rad + 0.5)
        rr = np.hypot((G.X + 0.5 - (lx0 + 2)) / 0.65, G.Y + 0.5 - (ly2 + 0.5))
        P(en, 'wood', 1.3)
        P(en & (rr < rad - 0.8), 'wood', 4.6 - 1.2 * ((rr.astype(int)) % 3 == 1) + 0.3 * (G.Y < ly2))
        P(ell(lx0 + 2, ly2 + 0.5, 0.9, 1.0), 'wood', 2.6)
        edge(en, 'out', 0)
    sparks(sx_ + 3, 92, f, n=14, spread=40, rise=18, seed=45, grav=16.0, ramp='straw', cols=(4.6, 3.0))
    wisps(62, 98, f, 10, 24, 6, spread=20, seed=7, ramp='straw', cols=(4.2, 2.6), wob=2.0)


def b_castelo(f):
    begin(256, 256)
    t = 2 * math.pi * f / NF
    BC = 244
    # cortina de muralha ao fundo
    cw = rect(6, 150, 250, BC + 1)
    P(cw, 'stone', tex_brick(6, 150, 14, 7, 901, base=2.7, var=0.9, jit=0.8) + ao(150, 8, 1.6) - 0.5 * (G.X > 200))
    P(rect(6, 146, 250, 152), 'stone', 4.5 - 0.7 * (G.Y > 148) - 0.6 * (G.Y > 150))
    battlement(6, 250, 132, 12, 15, 7, seed=905)
    edge(rect(6, 146, 250, 152), 'out', 0)
    # torre de menagem
    dj = rect(106, 38, 150, 100)
    P(dj, 'stone', tex_brick(106, 38, 12, 7, 911, base=2.9, var=0.9, jit=0.8) + ao(38, 8, 1.4) - 0.8 * (G.X > 140) + 0.4 * (G.X < 112))
    P(rect(103, 34, 153, 42), 'stone', 4.4 - 0.7 * (G.Y > 36) - 0.7 * (G.Y > 39))
    edge(rect(103, 34, 153, 42), 'out', 0)
    battlement(103, 153, 20, 9, 14, 6, seed=915)
    # keep
    kp = rect(84, 96, 172, BC + 1)
    P(kp, 'stone', tex_brick(84, 96, 12, 7, 921, base=3.0, var=0.9, jit=0.8) + ao(96, 10, 1.6) - 0.9 * (G.X > 160) + 0.4 * (G.X < 92))
    P(rect(80, 92, 176, 100), 'stone', 4.5 - 0.7 * (G.Y > 94) - 0.7 * (G.Y > 97))
    edge(rect(80, 92, 176, 100), 'out', 0)
    battlement(80, 176, 76, 11, 16, 6, seed=925)
    # gatehouse
    gh = rect(100, 164, 156, BC + 1)
    P(gh, 'stone', tex_brick(100, 164, 10, 6, 931, base=3.4, var=0.7, jit=0.6) + ao(164, 8, 1.4) - 0.7 * (G.X > 148))
    P(rect(96, 160, 160, 168), 'stone', 4.6 - 0.7 * (G.Y > 162) - 0.7 * (G.Y > 165))
    edge(rect(96, 160, 160, 168), 'out', 0)
    battlement(96, 160, 146, 9, 14, 5, seed=935, idx=3.5)
    # torres laterais
    for (tx0, tx1, sd) in ((12, 78, 0), (178, 244, 1)):
        tw = rect(tx0, 76, tx1, BC + 1)
        P(tw, 'stone', tex_brick(tx0, 76, 12, 7, 941 + sd, base=2.8, var=0.9, jit=0.8) + ao(76, 10, 1.6) - 0.9 * (G.X > tx1 - 12) + 0.5 * (G.X < tx0 + 6))
        P(rect(tx0 - 4, 70, tx1 + 4, 80), 'stone', 4.5 - 0.7 * (G.Y > 72) - 0.7 * (G.Y > 76))
        edge(rect(tx0 - 4, 70, tx1 + 4, 80), 'out', 0)
        # cone
        cx0 = (tx0 + tx1) // 2
        cone = poly([(tx0 - 8, 72), (tx1 + 8, 72), (cx0, 20)])
        P(cone, 'roofb', tex_tiles(20, 7, 10, 951 + sd, base=3.0, var=0.7, grad=(20, 72, 0.6)) - 0.8 * (G.X > cx0 + 14))
        edge(cone, 'out', 0)
        inn = cone & ~erode(cone)
        P(inn & (G.X < cx0), 'roofb', 4.6)
        P(inn & (G.X >= cx0), 'roofb', 1.0)
        P(rect(tx0 - 8, 70, tx1 + 8, 74), 'roofb', 1.4 + 0.6 * (G.X % 8 < 4))
        edge(rect(tx0 - 8, 70, tx1 + 8, 74), 'out', 0)
    # janelas
    for xx, ph in ((96, 0.0), (121, 1.7), (146, 3.1)):
        window(xx, 106, 14, 30, f, ph=ph, arch=True, fr='stone', fri=4.3, flick=1.2)
    window(116, 50, 10, 24, f, ph=0.9, arch=True, fr='stone', fri=4.3, flick=1.2)
    window(132, 50, 10, 24, f, ph=2.5, arch=True, fr='stone', fri=4.3, flick=1.2)
    for (wx, ph) in ((38, 0.5), (200, 2.0)):
        window(wx, 96, 14, 30, f, ph=ph, arch=True, fr='stone', fri=4.3, flick=1.2)
        window(wx + 3, 170, 8, 20, f, ph=ph + 1.0, arch=True, fr='stone', fri=4.3, flick=1.0)
    # portão
    door(112, 184, 32, 61, 961, fr='stone', arch=True, fri=4.5)
    steps(108, 148, 240, 2)
    # estandartes
    outline()
    ground(6, 250, f, seed=47, base=BC, wide=6)
    # tochas
    for (tx_, ty_, ph) in ((104, 196, 0.0), (152, 196, 2.0)):
        warmglow(tx_, ty_ - 4, 22, f, amp=0.35, ph=ph, sel=('stone',))
    for (tx_, ty_, ph) in ((104, 196, 0.0), (152, 196, 2.0)):
        P(rect(tx_ - 1, ty_, tx_ + 2, ty_ + 14), 'wood', 3)
        P(rect(tx_ - 3, ty_ - 1, tx_ + 4, ty_ + 1), 'metal', 3)
        P(rect(tx_ - 4, ty_ - 3, tx_ + 5, ty_ - 1), 'metal', 3)
        flame(tx_ + 0.5, ty_ - 2, 10, 16, f, seed=ph)
        sparks(tx_, ty_ - 10, f, n=6, spread=10, rise=18, seed=int(ph * 5) + 2, grav=1.0, cols=(5.0, 2.4))
        smoke(tx_, ty_ - 16, f, n=4, rise=18, maxr=3.5, drift=2.0, wind=3.0, r0=1.4, bias=-0.4)
    hang_banner(90, 176, 12, 46, f, 0.0, ramp='clothr', bands=[(0.3, 0.42, 'clothg')], amp=2.4)
    hang_banner(158, 176, 12, 46, f, 2.0, ramp='clothr', bands=[(0.3, 0.42, 'clothg')], amp=2.4)
    # bandeiras
    P(rect(126, 3, 128, 22), 'wood', 3)
    flag(128, 8, 44, 20, f, 0.0, ramp='clothr', bands=[(0.38, 0.62, 'clothg')], amp=5.0)
    for (cx0, ph, ramp) in ((45, 1.0, 'clothb'), (211, 2.2, 'clothb')):
        P(rect(cx0 - 1, 3, cx0 + 1, 26), 'wood', 3)
        flag(cx0 + 1, 8, 36, 16, f, ph, ramp='clothr', bands=[(0.38, 0.62, 'clothg')], amp=4.4)


# ====================================================================== SAÍDA
BUILDS = {
    'casa': (b_casa, 128), 'taverna': (b_taverna, 128), 'armazem': (b_armazem, 128), 'celeiro': (b_celeiro, 128), 'forja': (b_forja, 128), 'mercado': (b_mercado, 128), 'muralha': (b_muralha, 128), 'pedreira': (b_pedreira, 128), 'quartel': (b_quartel, 128), 'ruinas_qg': (b_ruinas, 128), 'scriptorium': (b_scriptorium, 128), 'serraria': (b_serraria, 128), 'castelo': (b_castelo, 256),
}


SKYCFG = {"castelo": dict(hw=52.0), "casa": dict(amp=1.4)}


def metrics(frames):
    arr = np.stack(frames).astype(np.int32)
    op = (arr[..., 3] > 0).any(axis=0)
    ds = []
    for i in range(NF):
        a, b = arr[i], arr[(i + 1) % NF]
        d = np.abs(a[..., :3] - b[..., :3]).mean(axis=2)
        d = np.where((a[..., 3] != b[..., 3]), 255.0, d)
        ds.append(d[op].mean())
    return min(ds), float(np.mean(ds))


def main():
    os.makedirs(OUT, exist_ok=True)
    names = sys.argv[1:] or list(BUILDS.keys())
    import hashlib
    sheets = {}
    for nm in names:
        fn, size = BUILDS[nm]
        frames = []
        for f in range(NF):
            begin(size, size)
            fn(f)
            sky(f, **SKYCFG.get(nm, {}))
            frames.append(finish())
        frames, ncol = reduce_palette(frames)
        for i, fr in enumerate(frames):
            Image.fromarray(fr, 'RGBA').save(os.path.join(OUT, f'{nm}_{i + 1:02d}.png'))
        md5 = len({hashlib.md5(fr.tobytes()).hexdigest() for fr in frames})
        mn, av = metrics(frames)
        al = all(set(np.unique(fr[..., 3])) <= {0, 255} for fr in frames)
        print(f'{nm}: {size}px cores={ncol}(orig {G.ncol0}) distintos={md5}/12 mov_min={mn:.2f} mov_med={av:.2f} alpha01={al}')
        sheets[nm] = frames
    contact()


def contact():
    names = [n for n in BUILDS if os.path.exists(os.path.join(OUT, f'{n}_01.png'))]
    cols = 4
    cell = 128 * 2
    rows = (len(names) + cols - 1) // cols
    sheet = Image.new('RGBA', (cols * cell, rows * cell), (92, 112, 92, 255))
    for k, nm in enumerate(names):
        for fi, pick in enumerate((0,)):
            im = Image.open(os.path.join(OUT, f'{nm}_{pick + 1:02d}.png')).convert('RGBA')
            im = im.resize((im.width * 2, im.height * 2), Image.NEAREST)
            if im.width > cell:
                im = im.resize((cell, cell), Image.NEAREST)
            sheet.alpha_composite(im, ((k % cols) * cell, (k // cols) * cell))
    sheet.save(os.path.join(OUT, '_folha_contato.png'))


if __name__ == '__main__':
    main()
