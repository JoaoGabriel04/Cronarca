#!/usr/bin/env python3
"""Gerador procedural de recursos e props 128x128, 12 quadros, para o Godot.

Uso:  python3 -I scripts/arte/gen_props_128.py [nome ...]
Saída: arte/godot/props/<nome>_<NN>.png (NN=01..12) + _folha_contato.png (2x)

Método (mesmo do gen_arvores_128.py): cada objeto é feito de primitivas avaliadas por pixel
(blobs sombreados, traços, polígonos facetados, discos de anéis), com luz fixa no canto
superior esquerdo, rampas de tons com dither ordenado e contorno de 1 px. Alpha só 0/255.
Animação por fases periódicas (harmônicos inteiros de t = 2*pi*f/12): loop sem emenda.
Brilhos de minério/metal = faixa diagonal que varre o objeto (levanta 1-2 níveis da rampa)
+ cintilações em cruz + poeira/insetos em órbitas periódicas. A base fica na linha y=121.
"""
import math, random, sys, hashlib, os
import numpy as np
from PIL import Image, ImageDraw

W = H = 128
NF = 12
BASEY = 121
OUT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'arte', 'godot', 'props'))


def hx(s):
    s = s.lstrip('#')
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


RAMPS = {k: [hx(c) for c in v] for k, v in {
    'bush':   ['#0f2f1c', '#17472a', '#1f6034', '#2b7c3d', '#3f9a47', '#5bb552', '#86d065', '#b6e68a'],
    'olive':  ['#2b3414', '#434f1c', '#5e6e24', '#7d9030', '#9fb040', '#c0cd5c', '#dde886'],
    'pinkf':  ['#6b1f45', '#9c2e5c', '#cc4678', '#e86d97', '#f59ab5', '#ffc9d6', '#fff0f3'],
    'berry':  ['#4a0a14', '#7e1022', '#b81a2e', '#e83a40', '#ff7a6a'],
    'lav':    ['#2e1a5a', '#4a2a8a', '#6a44b2', '#8c66d0', '#b08ae8', '#d4b4f8'],
    'bark':   ['#26130a', '#3a2010', '#53301a', '#6f4322', '#8e5c30', '#b07b43'],
    'wcut':   ['#7a4a22', '#a56d36', '#c9944f', '#e6bc77', '#f6dfa6'],
    'rock':   ['#1c2030', '#2e3547', '#454e63', '#626c82', '#8591a6', '#aab5c6', '#d2dae6'],
    'wstone': ['#2a2622', '#403a34', '#5a524a', '#7b7167', '#9c9084', '#bfb2a2', '#ddd0bd'],
    'moss':   ['#1b3a1c', '#2c5a27', '#437d33', '#64a043', '#8cc45a'],
    'iron':   ['#171b27', '#262e41', '#3b475f', '#566683', '#7a8ca8', '#a3b4cc', '#d0deee', '#f4f9ff'],
    'rust':   ['#3a1810', '#6b2c18', '#9b4524', '#c46b36'],
    'gold':   ['#3d1f08', '#6b3a0d', '#a2620f', '#d38f18', '#f2b92b', '#ffd95a', '#fff0a0', '#ffffff'],
    'parch':  ['#5a3b1e', '#8a6234', '#b98d52', '#dcb87a', '#f0d9a0', '#fff1c9'],
    'wax':    ['#3a0610', '#6e0f1c', '#a31d2b', '#d23a3f', '#f06a5e'],
    'ink':    ['#2a1a10', '#4a3020'],
    'arc':    ['#1a2a6a', '#2f4fb0', '#4f86e8', '#7fc0ff', '#c2eeff', '#ffffff'],
    'wicker': ['#4a2a10', '#74451c', '#a0672c', '#c98d40', '#e8b560', '#f8d684'],
    'wheat':  ['#6a4a10', '#9c7418', '#cfa326', '#eac640', '#fadf6e', '#fff0a6'],
    'apple':  ['#4a0a12', '#861020', '#c01c2c', '#e8403c', '#ff8a70'],
    'fire':   ['#5a0f0a', '#a3200f', '#d83a12', '#f26a1b', '#fb9a2a', '#fdc84a', '#fff08a', '#ffffff'],
    'ash':    ['#17120f', '#261d17', '#3b2c20', '#5a3f2a'],
    'water':  ['#0f2a4a', '#194675', '#2a6aa5', '#4590cc', '#6fb6e6', '#a6dcf6', '#e0f7ff'],
    'shad':   ['#1b2a1b', '#2a3c28'],
    'redroof': ['#3a0f10', '#6a1a16', '#9c2a1e', '#c8442a', '#e8683a', '#f59a5c'],
    'white':  ['#8a90a8', '#b8bed2', '#dfe3ef', '#ffffff'],
    'yel':    ['#a86a08', '#d89a12', '#f8c82a', '#ffe96a'],
    'blue':   ['#1a2c6a', '#2a48a8', '#4a72d8', '#7aa4f4', '#b6d0ff'],
    'blade':  ['#1c4a22', '#2c6a2c', '#46893a', '#6aab4a', '#96cc66', '#c4e68a'],
    'rope':   ['#3a2a14', '#6a5030', '#9c7c4c', '#c9a870'],
    'bmark':  ['#16161e', '#2a2a36', '#3c3c4a'],
}.items()}

LX, LY, LZ = -0.55, -0.62, 0.56
_n = math.sqrt(LX * LX + LY * LY + LZ * LZ)
LX, LY, LZ = LX / _n, LY / _n, LZ / _n

YY, XX = np.mgrid[0:H, 0:W].astype(np.float64)
XX += 0.5
YY += 0.5
BAYER = (np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]) + 0.5) / 16 - 0.5
BAY01 = BAYER + 0.5


def hash01(ix, iy, seed):
    h = (np.asarray(ix).astype(np.int64) * 73856093) ^ (np.asarray(iy).astype(np.int64) * 19349663) ^ ((seed * 83492791) & 0x7fffffff)
    h &= 0x7fffffff
    h = ((h ^ (h >> 13)) * 1274126177) & 0x7fffffff
    h ^= h >> 16
    return (h & 0xffff) / 65535.0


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

    def finish(self, outline, sep=1.0, lift=None, lift_ramps=None):
        op = self.ramp >= 0
        idm = self.id

        def sh(a, dy, dx, fill=-1):
            r = np.full_like(a, fill)
            ys = slice(max(dy, 0), H + min(dy, 0))
            yd = slice(max(-dy, 0), H + min(-dy, 0))
            xs = slice(max(dx, 0), W + min(dx, 0))
            xd = slice(max(-dx, 0), W + min(-dx, 0))
            r[ys, xs] = a[yd, xd]
            return r
        d1 = ((sh(idm, 1, 0) > idm) | (sh(idm, 0, 1) > idm)) & op
        d2 = ((sh(idm, 2, 0) > idm) | (sh(idm, 0, 2) > idm) | (sh(idm, 2, 2) > idm)) & op
        lvl = self.lvl.astype(np.int64)
        if sep > 0:
            lvl = lvl - d1.astype(np.int64) - (d2 & ~d1).astype(np.int64)
        if lift is not None:
            lm = np.zeros((H, W), bool)
            for nm in (lift_ramps or self.names):
                lm |= self.ramp == self.names.index(nm)
            lvl = lvl + np.where(lm, lift, 0)
        lvl = np.maximum(lvl, 0)
        img = np.zeros((H, W, 4), np.uint8)
        for ri, nm in enumerate(self.names):
            m = self.ramp == ri
            if not m.any():
                continue
            pal = np.array(RAMPS[nm], np.uint8)
            img[m, :3] = pal[np.minimum(lvl[m], len(pal) - 1)]
        img[op, 3] = 255
        o = np.zeros_like(op)
        o[1:, :] |= op[:-1, :]
        o[:-1, :] |= op[1:, :]
        o[:, 1:] |= op[:, :-1]
        o[:, :-1] |= op[:, 1:]
        o &= ~op
        img[o, :3] = hx(outline)
        img[o, 3] = 255
        return img


# ------------------------------------------------------------------ primitivas
def blob(cv, cx, cy, rx, ry, ox, oy, ramp, seed, bias=0.0, edge=0.16, tex=(3, 3), texamp=0.34,
         grad=None, dithamp=0.55, ident=None, clip=None, base=0.36, k=0.56):
    cxo, cyo = cx + ox, cy + oy
    nx = (XX - cxo) / rx
    ny = (YY - cyo) / ry
    rr = np.hypot(nx, ny)
    ang = np.arctan2(ny, nx)
    s1, s2, s3 = (seed * 1.713) % 6.283, (seed * 2.377) % 6.283, (seed * 3.911) % 6.283
    e = 1 + edge * (0.5 * np.sin(3 * ang + s1) + 0.3 * np.sin(5 * ang + s2) + 0.2 * np.sin(8 * ang + s3))
    mask = rr < e
    if clip is not None:
        mask &= clip
    if not mask.any():
        return
    nn = np.clip(rr / e, 0, 1)
    nz = np.sqrt(1 - nn * nn)
    nxn, nyn = nx / e, ny / e
    lit = nxn * LX + nyn * LY + nz * LZ
    lx = np.floor(XX - round(cxo))
    ly = np.floor(YY - round(cyo))
    nz_ = hash01(np.floor(lx / tex[0]), np.floor(ly / tex[1]), seed)
    v = base + k * lit + bias + (nz_ - 0.5) * texamp
    v = v + np.where((nz_ > 0.86) & (lit > -0.1), 0.16, 0.0)
    if grad is not None:
        gy, gr, ga = grad
        v = v + np.clip((gy - YY) / gr, -1, 1) * ga
    ident = ident if ident is not None else cv.newid()
    cv.paint(mask, ramp, v, bayer(lx, ly) * dithamp, ident)


def stroke(cv, pts, hws, ramp, seed, bias=0.0, serr=0.0, texamp=0.3, grad=None, dithamp=0.4,
           ident=None, tubiness=1.0, clip=None, base=0.42):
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
        if clip is not None:
            mask &= clip
        if mask.any():
            cr = -uy * px + ux * py
            s = np.clip(cr / np.maximum(hw, 1e-3), -1, 1)
            pnx, pny = -uy, ux
            nxn, nyn = pnx * s * tubiness, pny * s * tubiness
            nz = np.sqrt(np.clip(1 - nxn * nxn - nyn * nyn, 0, 1))
            lit = nxn * LX + nyn * LY + nz * LZ
            ci = np.floor(cr / 1.6)
            cj = np.floor(a / 4.0)
            n1 = hash01(ci, cj, seed)
            v = base + 0.5 * lit + bias + (n1 - 0.5) * texamp
            v = v - np.where(n1 > 0.88, 0.22, 0.0)
            if grad is not None:
                gy, gr, ga = grad
                v = v + np.clip((gy - YY) / gr, -1, 1) * ga
            d = bayer(np.floor(XX), np.floor(YY)) * dithamp
            cv.paint(mask, ramp, v, d, ident)
        cum += sl


def ellm(cx, cy, rx, ry):
    return ((XX - cx) / rx) ** 2 + ((YY - cy) / ry) ** 2 < 1


def polymask(pts):
    im = Image.new('L', (W, H), 0)
    ImageDraw.Draw(im).polygon([(x - 0.5, y - 0.5) for x, y in pts], fill=255)
    return np.array(im) > 0


def wind(t, ph=0.0):
    return math.sin(t - ph) + 0.35 * math.sin(2 * t - 1.7 * ph + 0.8)


def flut(t, phi, a=0.7):
    return a * math.sin(t + phi), a * 0.55 * math.sin(2 * t + 1.3 * phi)


def bez(p0, p1, p2, n):
    return [((1 - i / n) ** 2 * p0[0] + 2 * (1 - i / n) * (i / n) * p1[0] + (i / n) ** 2 * p2[0],
             (1 - i / n) ** 2 * p0[1] + 2 * (1 - i / n) * (i / n) * p1[1] + (i / n) ** 2 * p2[1]) for i in range(n + 1)]


def shadow(cv, cx, cy, rx, ry):
    rr = np.hypot((XX - cx) / rx, (YY - cy) / ry)
    thr = BAY01[(YY.astype(np.int64)) & 3, (XX.astype(np.int64)) & 3]
    m = ((1 - rr) / 0.45 > thr) & (rr < 1)
    cv.paint(m, 'shad', np.where(rr < 0.7, 0.2, 0.9), np.zeros((H, W)), 0)


def tuft(cv, x, y0, h, hw, t, ph, ramp, seed, lean=0.0, A=2.0, bias=0.0):
    tip = (x + lean + A * wind(t, ph), y0 - h)
    mid = (x + lean * 0.5 + A * 0.35 * wind(t, ph + 0.3), y0 - h * 0.55)
    stroke(cv, bez((x, y0), mid, tip, 5), [hw, hw * 0.6, 0.35, 0.3, 0.25, 0.2][:6][:6], ramp, seed,
           texamp=0.2, bias=bias, dithamp=0.3, tubiness=0.8)


# ------------------------------------------------------------------ rochas (facetadas)
def rock(cv, cx, base, hw, h, seed, ramp='rock', n=9, bias=0.0, ox=0.0, tilt=0.0):
    """Pedra facetada: anel de facetas + face superior. Retorna máscara."""
    rng = random.Random(seed)
    cyc = base - 0.38 * h
    outer, inner = [], []
    for i in range(n):
        a = 2 * math.pi * (i + rng.uniform(-0.22, 0.22)) / n + tilt
        r = rng.uniform(0.86, 1.06)
        s = math.sin(a)
        ry = 0.62 * h if s < 0 else 0.38 * h
        outer.append((cx + math.cos(a) * hw * r, cyc + s * ry * r))
        r2 = rng.uniform(0.46, 0.62)
        inner.append((cx - 0.10 * hw + math.cos(a) * hw * r2, cyc - 0.16 * h + s * ry * r2 * 0.85))
    total = np.zeros((H, W), bool)
    # corpo (preenche tudo com tom escuro) para não deixar buracos
    full = polymask(outer)
    full |= polymask(inner)
    for i in range(n):
        j = (i + 1) % n
        quad = [outer[i], outer[j], inner[j], inner[i]]
        m = polymask(quad) & full
        am = math.atan2((outer[i][1] + outer[j][1]) / 2 - cyc, (outer[i][0] + outer[j][0]) / 2 - cx)
        sa = math.sin(am)
        nz = 0.72 * (1 - 0.30 * max(0.0, sa))
        nx_, ny_ = math.cos(am) * 0.8, sa * 0.8
        nn = math.sqrt(nx_ * nx_ + ny_ * ny_ + nz * nz)
        lit = (nx_ * LX + ny_ * LY + nz * LZ) / nn
        v = 0.38 + 0.72 * lit + bias + rng.uniform(-0.07, 0.07)
        ident = cv.newid()
        nzv = hash01(np.floor(XX / 2), np.floor(YY / 2), seed + i)
        vv = v + (nzv - 0.5) * 0.26
        cv.paint(m, ramp, np.full((H, W), 0.0) + vv, bayer(np.floor(XX), np.floor(YY)) * 0.5, ident)
        total |= m
    mt = polymask(inner)
    ident = cv.newid()
    nzv = hash01(np.floor(XX / 2), np.floor(YY / 2), seed + 99)
    gx = (XX - (cx - 0.1 * hw)) / (hw * 0.6)
    gy = (YY - (cyc - 0.16 * h)) / (h * 0.4)
    vt = 0.78 + bias + (nzv - 0.5) * 0.28 + 0.1 * (-gx * 0.5 - gy * 0.6)
    cv.paint(mt, ramp, vt, bayer(np.floor(XX), np.floor(YY)) * 0.5, ident)
    total |= mt
    # lasquinhas/rachaduras: linhas escuras curtas
    for k in range(3):
        a0 = rng.uniform(0, 2 * math.pi)
        x0 = cx + math.cos(a0) * hw * 0.3
        y0 = cyc + math.sin(a0) * h * 0.2
        pts = [(x0, y0)]
        for s in range(3):
            pts.append((pts[-1][0] + rng.uniform(-6, 6), pts[-1][1] + rng.uniform(2, 7)))
        stroke(cv, pts, [0.55, 0.5, 0.45, 0.3], ramp, seed + 200 + k, bias=-0.45, texamp=0.0, dithamp=0.0,
               clip=total, tubiness=0.0, base=0.0)
    return total


def sweep_lift(f, lo, hi, bw=14, shape=None, ang=1.0, strong=2, lam=40.0, k=3):
    """Brilho ondulante: faixas diagonais que correm pelo objeto (k ondas por ciclo, periódico).
    +1 nível da rampa onde a onda passa o limiar, +2 no pico (se strong>1)."""
    p = (XX + ang * YY) / (1 + ang)
    wave = np.sin(2 * np.pi * (p / lam - k * f / NF))
    out = (wave > 0.2).astype(np.int64)
    if strong > 1:
        out += (wave > 0.78).astype(np.int64)
    return out


def twinkle(shape_seed, f, density=0.07, dur=3):
    """Cintilação por pixel: cada pixel tem fase própria."""
    ph = hash01(XX.astype(np.int64), YY.astype(np.int64), shape_seed) * NF
    on = ((f - ph) % NF) < dur
    sel = hash01(XX.astype(np.int64) + 5, YY.astype(np.int64) + 9, shape_seed + 3) < density
    return (on & sel).astype(np.int64)


def put(img, x, y, col):
    x, y = int(round(x)), int(round(y))
    if 0 <= x < W and 0 <= y < H:
        img[y, x, :3] = col
        img[y, x, 3] = 255


GLINT = [hx('#fff6c8'), hx('#ffffff')]


def glint(img, x, y, size, c1=None, c2=None):
    """Cruz de brilho: size 1 = 1 px; 2 = + de 5 px; 3 = + com braços de 2 px."""
    c1 = c1 or GLINT[0]
    c2 = c2 or GLINT[1]
    if size <= 0:
        return
    put(img, x, y, c2)
    if size >= 2:
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            put(img, x + dx, y + dy, c1)
    if size >= 3:
        for dx, dy in ((2, 0), (-2, 0), (0, 2), (0, -2)):
            put(img, x + dx, y + dy, c1)


def glint_cycle(f, phase, peak=3):
    """Tamanho da cruz ao longo de 12 quadros (0..peak..0), com 'phase' em quadros."""
    k = (f - phase) % NF
    prof = [0, 1, 2, peak, 2, 1, 0, 0, 0, 0, 0, 0]
    return prof[int(k)]


def motes(img, f, items, cols, rise=26):
    """Poeira/faíscas: itens (x0, y0, fase 0..1, ciclos, amp, dir). Posição periódica."""
    for (x0, y0, ph, cyc, amp, sgn) in items:
        u = (f / NF + ph) % 1.0
        x = x0 + amp * math.sin(2 * math.pi * (u * cyc) + ph * 9)
        y = y0 + sgn * rise * u
        c = cols[min(len(cols) - 1, int(u * len(cols)))]
        if 0.04 < u < 0.96:
            put(img, x, y, c)


def butterfly(img, x, y, f, cA, cB, flap=3, scale=1.0):
    t = 2 * math.pi * f / NF
    wv = 0.2 + 0.8 * abs(math.cos(flap * t / 2))
    xi, yi = int(round(x)), int(round(y))
    for sgn in (-1, 1):
        for dy in range(-6, 6):
            for dx in range(1, 9):
                ww = 8.0 * wv
                up = dy < 0
                rr = (dx / ww) ** 2 + (dy / (5.5 if up else 4.0)) ** 2
                if rr < 1:
                    put(img, xi + sgn * dx, yi + dy, cB if rr > 0.6 else cA)
    for dy in range(-3, 5):
        put(img, xi, yi + dy, (30, 24, 36))
    put(img, xi - 1, yi - 4, (30, 24, 36))
    put(img, xi + 1, yi - 4, (30, 24, 36))


def render(cv, outline, f, lift=None, lift_ramps=None, sep=1.0):
    return cv.finish(outline, sep=sep, lift=lift, lift_ramps=lift_ramps)


# ================================================================== RECURSOS
def logend(cv, cx, cy, r, seed, t):
    """Tora vista de topo: casca + anéis."""
    ident = cv.newid()
    rr = np.hypot((XX - cx) / r, (YY - cy) / r)
    m = rr < 1
    lx = np.floor(XX - cx)
    ly = np.floor(YY - cy)
    nzv = hash01(np.floor(lx / 2), np.floor(ly / 2), seed)
    lit = (-(XX - cx) * LX * -1 - (YY - cy) * LY * -1) / r  # luz topo-esq
    lit = -((XX - cx) * 0.55 + (YY - cy) * 0.62) / (r * 0.83)
    # casca
    bark = m & (rr > 0.80)
    v = 0.48 + 0.26 * lit + (nzv - 0.5) * 0.45
    cv.paint(bark, 'bark', v, bayer(lx, ly) * 0.4, ident)
    core = m & (rr <= 0.80)
    ring = 0.5 + 0.5 * np.sin(rr * 21 + seed)
    ph = (seed % 5) * 0.6
    wob = np.sin(np.arctan2(YY - cy, XX - cx) * 3 + ph) * 0.4
    ring = 0.5 + 0.5 * np.sin((rr * 1.0 + wob * 0.04) * 22 + seed)
    vc = 0.42 + 0.16 * ring + 0.16 * lit - 0.12 * (rr > 0.7) + (nzv - 0.5) * 0.1
    cv.paint(core, 'wcut', vc, bayer(lx, ly) * 0.35, cv.newid())
    # miolo escuro + rachadura
    cv.paint(m & (rr < 0.1 + 0.02 * (seed % 3)), 'wcut', np.zeros((H, W)) + 0.0, np.zeros((H, W)), cv.newid())
    ca = (seed * 0.9) % 6.28
    ux, uy = math.cos(ca), math.sin(ca)
    crack = core & (np.abs((XX - cx) * uy - (YY - cy) * ux) < 0.55) & (((XX - cx) * ux + (YY - cy) * uy) > 0) & (rr > 0.1)
    cv.paint(crack, 'wcut', np.zeros((H, W)) + 0.05, np.zeros((H, W)), cv.newid())


def draw_madeira(f):
    t = 2 * math.pi * f / NF
    cv = Canvas()
    shadow(cv, 64, 119, 56, 6)
    r = 16.0
    rows = [([32, 64, 96], 105), ([48, 80], 78), ([64], 51)]
    # toras de trás: corpo comprido saindo para cima-esquerda (profundidade)
    seed = 3
    for xs, y in rows:
        for x in xs:
            stroke(cv, [(x - 2, y - 1), (x - 6, y - 9)], [r * 0.93, r * 0.9], 'bark', seed + 40, texamp=0.4,
                   tubiness=0.6, bias=-0.12)
    for xs, y in rows:
        for x in xs:
            seed += 1
            logend(cv, x, y, r, seed, t)
    # gravetos no chão
    stroke(cv, [(12, 121), (34, 118)], [2.2, 1.8], 'bark', 70, texamp=0.3)
    stroke(cv, [(100, 120), (122, 117)], [2.0, 1.6], 'bark', 71, texamp=0.3)
    lift = sweep_lift(f, 30, 215, bw=26, ang=0.9, strong=1) + twinkle(5, f, 0.05, 3)
    img = render(cv, '#1a0c06', f, lift=lift, lift_ramps=['wcut'])
    # seiva e serragem
    for i, (gx, gy) in enumerate([(32, 100), (80, 75), (64, 47), (96, 102)]):
        glint(img, gx - 4, gy - 4, glint_cycle(f, i * 3, 2), hx('#ffe9a8'), hx('#ffffff'))
    items = [(20, 112, 0.0, 1, 4, -1), (110, 110, 0.3, 1, 4, -1), (64, 84, 0.6, 2, 6, -1), (45, 90, 0.8, 1, 5, -1),
             (88, 60, 0.15, 1, 5, -1), (70, 30, 0.45, 1, 4, -1)]
    motes(img, f, items, [hx('#f2e6c2'), hx('#d8c498'), hx('#b69a6e')], rise=20)
    return img


def draw_recurso_pedra(f):
    cv = Canvas()
    shadow(cv, 64, 119, 56, 6)
    rock(cv, 34, 121, 28, 30, 11, n=8, bias=-0.04)
    rock(cv, 94, 121, 30, 36, 12, n=8, bias=-0.08)
    m = rock(cv, 62, 112, 30, 50, 13, n=9)
    rock(cv, 80, 121, 16, 17, 14, n=7, bias=0.04)
    rock(cv, 14, 121, 11, 11, 15, n=7, bias=-0.1)
    # musgo e lascas
    blob(cv, 56, 76, 9, 4, 0, 0, 'moss', 21, edge=0.3, tex=(1, 1), texamp=0.4, clip=m)
    blob(cv, 100, 96, 7, 3, 0, 0, 'moss', 22, edge=0.3, tex=(1, 1), texamp=0.4, clip=m | polymask([(70, 90), (125, 90), (125, 121), (70, 121)]))
    for i, (x, y, rr) in enumerate([(48, 119, 2.2), (72, 120, 2.0), (6, 121, 1.8), (122, 120, 2.0)]):
        blob(cv, x, y, rr, rr * 0.7, 0, 0, 'rock', 30 + i, edge=0.2, tex=(1, 1), texamp=0.3)
    lift = sweep_lift(f, 20, 220, bw=24, ang=0.9, strong=1) + twinkle(8, f, 0.04, 2)
    img = render(cv, '#0e1019', f, lift=lift, lift_ramps=['rock'])
    for i, (gx, gy) in enumerate([(52, 62), (96, 82), (30, 100), (70, 92)]):
        glint(img, gx, gy, glint_cycle(f, i * 3, 2), hx('#dce8ff'), hx('#ffffff'))
    items = [(18, 100, 0.0, 1, 5, -1), (108, 70, 0.5, 1, 5, -1), (60, 50, 0.25, 1, 4, -1), (80, 40, 0.75, 1, 4, -1)]
    motes(img, f, items, [hx('#d2dae6'), hx('#aab5c6'), hx('#8591a6')], rise=18)
    return img


def sheaf_stalk(cv, x0, y0, x1, y1, t, ph, seed, A):
    tip = (x1 + A * wind(t, ph), y1)
    mid = ((x0 + x1) / 2 + A * 0.3 * wind(t, ph + 0.4), (y0 + y1) / 2)
    stroke(cv, bez((x0, y0), mid, tip, 6), [2.0, 1.9, 1.8, 1.7, 1.7, 1.6, 1.5], 'wheat', seed, texamp=0.1, bias=-0.15, dithamp=0.2)
    return tip


def ear(cv, tip, ang, ln, seed):
    ex, ey = tip[0] + math.sin(ang) * ln, tip[1] - math.cos(ang) * ln
    stroke(cv, [tip, ((tip[0] + ex) / 2, (tip[1] + ey) / 2), (ex, ey)], [3.4, 4.2, 1.0], 'wheat', seed, texamp=0.5,
           bias=0.12, dithamp=0.3, tubiness=0.9)
    # grãos: pequenas marcas escuras
    for k in range(5):
        u = (k + 1) / 6
        gx, gy = tip[0] + (ex - tip[0]) * u, tip[1] + (ey - tip[1]) * u
        blob(cv, gx - 1.2, gy, 1.0, 1.3, 0, 0, 'wheat', seed + k, bias=0.1, edge=0.05, tex=(1, 1), texamp=0.0, dithamp=0.0)
        blob(cv, gx + 1.2, gy + 1, 1.0, 1.3, 0, 0, 'wheat', seed + k + 9, bias=-0.1, edge=0.05, tex=(1, 1), texamp=0.0, dithamp=0.0)
    # barbas
    stroke(cv, [(ex, ey), (ex + math.sin(ang) * 6, ey - math.cos(ang) * 6)], [0.7, 0.3], 'wheat', seed, bias=0.2, texamp=0, dithamp=0)


def draw_comida(f):
    t = 2 * math.pi * f / NF
    cv = Canvas()
    shadow(cv, 64, 119, 52, 6)
    # monte de grãos dentro do cesto (por trás do aro)
    for i, (gx, gy, gr) in enumerate([(30, 86, 16), (50, 80, 18), (72, 80, 18), (94, 86, 16), (64, 86, 20), (44, 92, 12), (84, 92, 12)]):
        blob(cv, gx, gy, gr, gr * 0.7, 0, 0, 'wheat', 600 + i, edge=0.12, tex=(2, 2), texamp=0.4, bias=-0.1)
    stalks = [(-34, 0.5), (-24, 0.36), (-14, 0.2), (-4, 0.05), (6, -0.08), (16, -0.22), (26, -0.38), (36, -0.52)]
    tips = []
    for k, (dx, a) in enumerate(stalks):
        x1 = 64 + dx * 1.0
        y1 = 36 + abs(dx) * 0.55 + (k % 2) * 7
        tip = sheaf_stalk(cv, 64 + dx * 0.5, 92, x1, y1, t, 0.15 * k, 100 + k, 3.2)
        tips.append((tip, a, k))
    for tip, a, k in tips:
        ear(cv, tip, a * 0.5 + 0.12 * math.sin(t + k), 24, 120 + k * 7)
    # cesto
    ident = cv.newid()
    bx, by = 64, 97
    mb = ((XX - bx) / 46) ** 2 + ((YY - (by - 4)) / 34) ** 2 < 1
    mb &= YY > by - 2
    mb |= (np.abs(XX - bx) < 46 - (YY - by) * 0.0) & (YY > by - 2) & (YY < by + 3)
    mb &= (np.abs(XX - bx) < 46 - np.maximum(0, (YY - (by + 6))) * 0.5)
    mb &= YY < 122
    lx = np.floor(XX)
    ly = np.floor(YY)
    row = np.floor((YY - by) / 5)
    cell = (np.floor((XX + 3 * (row % 2)) / 6) + row) % 2
    wob = np.sin((XX - bx) * 0.06) * 3
    nzv = hash01(np.floor(XX / 3), np.floor(YY / 2), 5)
    cur = -((XX - bx) / 46) * 0.0
    vv = 0.50 + 0.12 * cell - 0.5 * ((XX - bx) / 46) * 0.45 * -1 * -1 + (nzv - 0.5) * 0.18
    vv = 0.50 + 0.14 * cell - 0.22 * np.clip((XX - bx) / 46, -1, 1) - 0.18 * np.clip((YY - by) / 26, 0, 1) + (nzv - 0.5) * 0.16
    # linhas de trama
    seam = (np.floor(YY - by) % 5 == 0)
    vv = vv - 0.16 * seam
    cv.paint(mb, 'wicker', vv, bayer(lx, ly) * 0.35, ident)
    # aro superior
    stroke(cv, [(bx - 47, by - 1), (bx - 20, by + 3), (bx + 20, by + 3), (bx + 47, by - 1)], [4.2, 4.5, 4.5, 4.2], 'wicker', 61,
           texamp=0.25, bias=0.06)
    # maçãs na frente e pão
    blob(cv, 38, 100, 9, 9, 0, 0, 'apple', 71, edge=0.06, tex=(2, 2), texamp=0.15, base=0.5)
    blob(cv, 92, 101, 9, 8.5, 0, 0, 'apple', 72, edge=0.06, tex=(2, 2), texamp=0.15, base=0.5)
    stroke(cv, [(38, 92), (39, 88)], [0.9, 0.7], 'bark', 73, texamp=0)
    stroke(cv, [(92, 93), (93, 89)], [0.9, 0.7], 'bark', 74, texamp=0)
    lift = sweep_lift(f, 10, 230, bw=26, ang=0.7, strong=1) + twinkle(4, f, 0.04, 2)
    img = render(cv, '#2a1408', f, lift=lift, lift_ramps=['wheat', 'apple'])
    glint(img, 36, 96, glint_cycle(f, 1, 2), hx('#fff2e0'), hx('#ffffff'))
    glint(img, 90, 98, glint_cycle(f, 7, 2), hx('#fff2e0'), hx('#ffffff'))
    items = [(30, 70, 0.0, 1, 6, -1), (100, 66, 0.4, 1, 6, -1), (64, 50, 0.7, 2, 8, -1), (80, 30, 0.2, 1, 5, -1),
             (48, 40, 0.55, 1, 5, -1), (112, 90, 0.85, 1, 4, -1)]
    motes(img, f, items, [hx('#fff0a6'), hx('#fadf6e'), hx('#eac640')], rise=22)
    return img


def ingot(cv, x, y, w, h, seed, bias=0.0):
    """Barra de metal: frente trapezoidal + topo chanfrado. (x,y) = canto inferior esquerdo da frente."""
    b = 6
    d = 10
    front = polymask([(x, y), (x + w, y), (x + w - b, y - h), (x + b, y - h)])
    top = polymask([(x + b, y - h), (x + w - b, y - h), (x + w - b - 5, y - h - d), (x + b + 5, y - h - d)])
    gy = np.clip((YY - (y - h)) / h, 0, 1)
    gx = np.clip((XX - x) / w, 0, 1)
    ident = cv.newid()
    nzv = hash01(np.floor(XX / 2), np.floor(YY / 2), seed)
    lx = np.floor(XX)
    ly = np.floor(YY)
    vf = 0.40 + 0.20 * (1 - gx) + 0.1 * np.sin(gx * 9 + seed) + bias - 0.10 * gy + (nzv - 0.5) * 0.1
    # reflexo vertical diagonal
    vf = vf + 0.28 * (np.abs((XX - x) - (y - YY) * 0.5 - w * 0.28) < 2.2)
    cv.paint(front, 'iron', vf, bayer(lx, ly) * 0.4, ident)
    # bisel lateral escuro e inferior
    side = front & (XX < x + b + (y - YY) * 0 + 0) & False
    ident = cv.newid()
    vt = 0.78 + bias + 0.1 * (1 - np.clip((XX - x) / w, 0, 1)) + (nzv - 0.5) * 0.12
    cv.paint(top, 'iron', vt, bayer(lx, ly) * 0.4, ident)
    # carimbo
    mk = polymask([(x + w * 0.5 - 6, y - h * 0.5 - 2), (x + w * 0.5 + 6, y - h * 0.5 - 2),
                   (x + w * 0.5 + 6, y - h * 0.5 + 2), (x + w * 0.5 - 6, y - h * 0.5 + 2)]) & front
    cv.paint(mk, 'iron', np.zeros((H, W)) + 0.3, np.zeros((H, W)), cv.newid())


def draw_ferro(f):
    cv = Canvas()
    shadow(cv, 64, 119, 56, 6)
    # minério bruto ao lado
    rock(cv, 112, 121, 14, 22, 31, ramp='rock', n=7, bias=-0.12)
    rock(cv, 17, 121, 14, 14, 32, ramp='rock', n=7, bias=-0.12)
    for (x, y, r) in [(94, 108, 2.2), (104, 112, 2.0), (98, 117, 1.8), (14, 114, 1.7)]:
        blob(cv, x, y, r, r * 0.8, 0, 0, 'rust', 40, edge=0.2, tex=(1, 1), texamp=0.3, base=0.6)
    # pilha de lingotes 3+2+1
    wI, hI = 34, 17
    for k in range(3):
        ingot(cv, 11 + k * 36, 121, wI, hI, 50 + k, bias=0.0)
    for k in range(2):
        ingot(cv, 29 + k * 36, 121 - 18, wI, hI, 60 + k, bias=0.02)
    ingot(cv, 47, 121 - 36, wI, hI, 70, bias=0.05)
    lift = sweep_lift(f, 10, 240, bw=22, ang=0.8, strong=2) + twinkle(6, f, 0.05, 2)
    img = render(cv, '#0a0c14', f, lift=lift, lift_ramps=['iron'])
    for i, (gx, gy) in enumerate([(40, 108), (70, 96), (66, 82), (97, 104), (55, 111)]):
        glint(img, gx, gy, glint_cycle(f, i * 2 + 1, 3), hx('#d0deee'), hx('#ffffff'))
    items = [(24, 70, 0.0, 1, 5, -1), (104, 80, 0.4, 1, 5, -1), (76, 40, 0.7, 1, 4, -1)]
    motes(img, f, items, [hx('#f4f9ff'), hx('#a3b4cc'), hx('#566683')], rise=16)
    return img


def coin(cv, cx, cy, rx, ry, th, seed, lift_bias=0.0):
    """Moeda vista em 3/4: lateral serrilhada + face elíptica."""
    side = ((np.abs(XX - cx) < rx) & (YY >= cy) & (YY < cy + th)) | ellm(cx, cy + th, rx, ry)
    ident = cv.newid()
    lx = np.floor(XX)
    ly = np.floor(YY)
    groove = (np.floor(XX - cx + 100) % 3 == 0)
    vs = 0.42 + 0.36 * (1 - np.clip((XX - cx + rx) / (2 * rx), 0, 1)) - 0.14 * groove - 0.14 * np.clip((YY - cy) / th, 0, 1) + lift_bias
    cv.paint(side, 'gold', vs, bayer(lx, ly) * 0.35, ident)
    face = ellm(cx, cy, rx, ry)
    ident = cv.newid()
    rr = np.hypot((XX - cx) / rx, (YY - cy) / ry)
    nzv = hash01(np.floor(XX / 2), np.floor(YY / 2), seed)
    vf = 0.60 + 0.10 * (1 - np.clip((XX - cx) / rx * 0.5 + (YY - cy) / ry * 0.5, -1, 1)) + lift_bias
    vf = vf - 0.14 * ((rr > 0.84) & (rr < 0.98)) + 0.0 * nzv
    vf = vf - 0.12 * ((rr > 0.42) & (rr < 0.58))
    cv.paint(face, 'gold', vf, bayer(lx, ly) * 0.3, ident)


def draw_ouro(f):
    cv = Canvas()
    shadow(cv, 64, 119, 56, 6)
    rng = random.Random(5)
    # pilhas (x, topo da base, nº moedas)
    stacks = [(22, 121, 4), (106, 121, 5), (46, 121, 7), (82, 121, 9), (64, 121, 12)]
    order = [0, 1, 2, 3, 4]
    rx, ry, th = 17, 6, 5
    # ordem de trás para frente: maior primeiro (central), laterais depois
    for (x, yb, n) in [(64, 108, 10), (40, 114, 7), (88, 114, 8), (18, 118, 4), (110, 118, 5)]:
        for i in range(n):
            jx = rng.uniform(-1.2, 1.2)
            coin(cv, x + jx, yb - 5 * (i + 1) - 3, rx - (1 if x in (18, 110) else 0), ry, th, i + int(x), lift_bias=0.0 + 0.02 * (i % 3))
    # moedas soltas na frente
    coin(cv, 64, 111, rx, ry, 4, 91)
    coin(cv, 12, 112, 12, 5, 4, 92)
    # pepita
    blob(cv, 96, 114, 9, 6.5, 0, 0, 'gold', 93, edge=0.28, tex=(2, 2), texamp=0.35, base=0.5)
    lift = sweep_lift(f, 10, 240, bw=22, ang=0.8, strong=1) + twinkle(9, f, 0.04, 2)
    img = render(cv, '#2c1204', f, lift=lift, lift_ramps=['gold'])
    pts = [(54, 25), (30, 54), (82, 48), (58, 70), (100, 94), (18, 96), (70, 92), (108, 106)]
    for i, (gx, gy) in enumerate(pts):
        glint(img, gx, gy, glint_cycle(f, (i * 5) % 12, 3))
    items = [(30, 60, 0.0, 1, 5, -1), (98, 70, 0.4, 1, 5, -1), (64, 20, 0.7, 1, 4, -1), (12, 90, 0.2, 1, 3, -1)]
    motes(img, f, items, [hx('#ffffff'), hx('#ffd95a'), hx('#d38f18')], rise=18)
    return img


def draw_saber(f):
    t = 2 * math.pi * f / NF
    cv = Canvas()
    shadow(cv, 64, 119, 54, 6)
    # pergaminho aberto: folha central
    ident = cv.newid()
    sheet = (np.abs(XX - 64) < 44) & (YY > 40) & (YY < 106)
    # bordas onduladas levemente
    sheet &= np.abs(XX - 64) < 44 - 1.6 * np.sin(YY * 0.45)
    nzv = hash01(np.floor(XX / 2), np.floor(YY / 2), 3)
    lx = np.floor(XX)
    ly = np.floor(YY)
    vs = 0.72 - 0.10 * np.clip((XX - 64) / 44, -1, 1) - 0.08 * np.clip((YY - 40) / 66, 0, 1) + (nzv - 0.5) * 0.12
    # bordas queimadas/envelhecidas
    edge = np.minimum(44 - np.abs(XX - 64), np.minimum(YY - 40, 106 - YY))
    vs = vs - 0.22 * (edge < 4) - 0.1 * (edge < 8)
    cv.paint(sheet, 'parch', vs, bayer(lx, ly) * 0.4, ident)
    # rolos superior e inferior
    stroke(cv, [(14, 40), (64, 41), (114, 40)], [8.5, 8.5, 8.5], 'parch', 7, texamp=0.15, bias=-0.02, tubiness=1.0)
    stroke(cv, [(14, 106), (64, 107), (114, 106)], [9, 9, 9], 'parch', 8, texamp=0.15, bias=-0.02, tubiness=1.0)
    # pontas dos rolos (espiral)
    for (cx_, cy_) in [(12, 40), (116, 40)]:
        blob(cv, cx_, cy_, 7.5, 8.5, 0, 0, 'parch', 9, edge=0.0, tex=(1, 1), texamp=0.0, base=0.55, k=0.5)
        blob(cv, cx_ + 0.5, cy_, 3.5, 4.5, 0, 0, 'parch', 10, edge=0.0, tex=(1, 1), texamp=0.0, base=0.2, k=0.3)
    for (cx_, cy_) in [(12, 106), (116, 106)]:
        blob(cv, cx_, cy_, 8, 9, 0, 0, 'parch', 11, edge=0.0, tex=(1, 1), texamp=0.0, base=0.55, k=0.5)
        blob(cv, cx_ + 0.5, cy_, 3.8, 4.8, 0, 0, 'parch', 12, edge=0.0, tex=(1, 1), texamp=0.0, base=0.2, k=0.3)
    # texto: linhas de tinta
    rng = random.Random(21)
    ident = cv.newid()
    ink = np.zeros((H, W), bool)
    for r in range(7):
        y = 53 + r * 6.2
        x = 28 if r > 0 else 40
        xe = 100 - (14 if r in (3, 6) else 0)
        while x < xe:
            ln = rng.randint(3, 8)
            ink |= (np.abs(YY - y) < 1.0) & (XX >= x) & (XX < min(x + ln, xe))
            x += ln + 2
    ink &= sheet
    cv.paint(ink, 'ink', np.zeros((H, W)) + 0.2, np.zeros((H, W)), ident)
    # capitular iluminada
    cap = (np.abs(XX - 33) < 5.5) & (np.abs(YY - 58) < 5.5) & sheet
    cv.paint(cap, 'arc', np.where(((XX - 33) ** 2 + (YY - 58) ** 2) < 14, 0.45, 0.25), np.zeros((H, W)), cv.newid())
    # runas pulsando (brilho azul mágico) sobre o texto
    # selo de cera + fitas
    stroke(cv, [(84, 96), (92, 114)], [3.5, 3.5], 'arc', 15, texamp=0.1, base=0.35, dithamp=0.2)
    stroke(cv, [(90, 96), (104, 112)], [3.5, 3.5], 'arc', 16, texamp=0.1, base=0.3, dithamp=0.2)
    blob(cv, 88, 92, 11, 10.5, 0, 0, 'wax', 17, edge=0.14, tex=(2, 2), texamp=0.2, base=0.45, k=0.6)
    blob(cv, 88, 92, 6.5, 6.2, 0, 0, 'wax', 18, edge=0.04, tex=(1, 1), texamp=0.0, base=0.62, k=0.4)
    stroke(cv, [(88, 87), (88, 97)], [0.9, 0.9], 'wax', 19, bias=-0.35, texamp=0, dithamp=0, tubiness=0)
    stroke(cv, [(84, 92), (92, 92)], [0.9, 0.9], 'wax', 19, bias=-0.35, texamp=0, dithamp=0, tubiness=0)
    lift = sweep_lift(f, 10, 240, bw=26, ang=0.6, strong=1) + twinkle(3, f, 0.03, 2)
    img = render(cv, '#2a1408', f, lift=lift, lift_ramps=['parch'])
    # pulso arcano: runas em cruz brilhantes (azul) e motes flutuantes
    runes = [(44, 60), (64, 66), (74, 78), (50, 84), (30, 78)]
    for i, (gx, gy) in enumerate(runes):
        glint(img, gx, gy, glint_cycle(f, i * 2 + 1, 3), hx('#7fc0ff'), hx('#ffffff'))
    arc = [hx('#ffffff'), hx('#c2eeff'), hx('#7fc0ff'), hx('#4f86e8'), hx('#2f4fb0')]
    items = [(26, 40, 0.0, 1, 5, -1), (50, 40, 0.25, 1, 6, -1), (78, 40, 0.5, 1, 5, -1), (100, 40, 0.75, 1, 6, -1),
             (64, 40, 0.12, 2, 7, -1), (38, 40, 0.62, 2, 6, -1), (92, 40, 0.88, 1, 5, -1)]
    motes(img, f, items, arc, rise=30)
    return img


# ================================================================== PEDRAS DO MAPA
def draw_pedra(f):
    cv = Canvas()
    shadow(cv, 64, 119, 52, 6)
    m = rock(cv, 62, 121, 42, 70, 41, n=10)
    rock(cv, 108, 121, 14, 16, 42, n=7, bias=-0.06)
    blob(cv, 46, 64, 12, 5, 0, 0, 'moss', 43, edge=0.3, tex=(1, 1), texamp=0.4, clip=m)
    blob(cv, 82, 80, 8, 4, 0, 0, 'moss', 44, edge=0.3, tex=(1, 1), texamp=0.4, clip=m)
    for i, (x, y, hh) in enumerate([(24, 121, 6), (34, 121, 9), (92, 121, 7), (97, 121, 10)]):
        tuft(cv, x, y, hh + 6, 1.5, 2 * math.pi * f / NF, 0.4 * i, 'blade', 50 + i, lean=(-2 if i % 2 else 2), A=1.4)
    lift = sweep_lift(f, 20, 220, bw=26, ang=0.9, strong=1) + twinkle(11, f, 0.05, 2)
    img = render(cv, '#0e1019', f, lift=lift, lift_ramps=['rock'])
    for i, (gx, gy) in enumerate([(46, 60), (78, 66), (60, 92), (30, 96)]):
        glint(img, gx, gy, glint_cycle(f, i * 3, 2), hx('#dce8ff'), hx('#ffffff'))
    return img


def draw_pedra_minerio(f):
    cv = Canvas()
    shadow(cv, 64, 119, 54, 6)
    m = rock(cv, 62, 121, 44, 76, 61, n=10, bias=-0.1)
    rock(cv, 14, 121, 11, 13, 62, n=7, bias=-0.14)
    # veios e cristais de minério (ouro) embutidos
    rng = random.Random(8)
    veins = [(40, 62, 8, 5), (72, 54, 10, 6), (56, 84, 9, 5), (88, 90, 7, 4), (30, 94, 6, 4), (66, 72, 5, 3)]
    for i, (x, y, rx, ry) in enumerate(veins):
        blob(cv, x, y, rx, ry, 0, 0, 'gold', 70 + i, edge=0.35, tex=(2, 2), texamp=0.4, base=0.42, k=0.7, clip=m)
    # cristais azuis saindo da rocha
    for i, (x, y, hgt, w_) in enumerate([(78, 44, 22, 4.5), (86, 50, 16, 3.5), (94, 58, 12, 3)]):
        stroke(cv, [(x, y + hgt * 0.6), (x + 1.5, y - hgt * 0.4)], [w_, 0.8], 'arc', 80 + i, texamp=0.1, base=0.45, dithamp=0.2, tubiness=1.2)
    lift = sweep_lift(f, 20, 230, bw=22, ang=0.9, strong=2) + twinkle(12, f, 0.05, 2)
    img = render(cv, '#0c0e18', f, lift=lift, lift_ramps=['gold', 'arc', 'rock'])
    gl = [(40, 62), (72, 54), (56, 84), (88, 90), (30, 94), (79, 38)]
    for i, (gx, gy) in enumerate(gl):
        glint(img, gx, gy, glint_cycle(f, (i * 5 + 1) % 12, 3))
    items = [(24, 90, 0.0, 1, 5, -1), (104, 70, 0.4, 1, 5, -1), (60, 40, 0.7, 1, 4, -1)]
    motes(img, f, items, [hx('#ffffff'), hx('#ffd95a'), hx('#d38f18')], rise=18)
    return img


def draw_pedregulhos(f):
    cv = Canvas()
    shadow(cv, 64, 119, 56, 6)
    specs = [(40, 112, 22, 30, 71, 8), (78, 108, 24, 36, 72, 8), (104, 121, 16, 22, 73, 7), (62, 121, 18, 20, 74, 7),
             (18, 121, 15, 18, 75, 7), (88, 121, 11, 12, 76, 6), (36, 121, 9, 9, 77, 6), (118, 121, 7, 7, 78, 6)]
    for i, (x, b, hw, h, s, n) in enumerate(specs):
        mm = rock(cv, x, b, hw, h, s, n=n, bias=((-0.08, 0.0, -0.04, 0.04)[i % 4]), tilt=0.3 * i)
        if i in (0, 3):
            blob(cv, x - 4, b - h * 0.8, 6, 2.6, 0, 0, 'moss', 90 + i, edge=0.3, tex=(1, 1), texamp=0.4, clip=mm)
    lift = sweep_lift(f, 10, 240, bw=24, ang=0.9, strong=2) + twinkle(13, f, 0.05, 2)
    img = render(cv, '#0e1019', f, lift=lift, lift_ramps=['rock'])
    for i, (gx, gy) in enumerate([(38, 90), (78, 82), (60, 106), (102, 104), (18, 108)]):
        glint(img, gx, gy, glint_cycle(f, i * 2, 2), hx('#dce8ff'), hx('#ffffff'))
    items = [(10, 100, 0.0, 1, 4, -1), (118, 96, 0.5, 1, 4, -1), (64, 60, 0.25, 1, 5, -1)]
    motes(img, f, items, [hx('#d2dae6'), hx('#aab5c6'), hx('#8591a6')], rise=16)
    return img


def draw_rocha_grande(f):
    cv = Canvas()
    shadow(cv, 64, 119, 58, 6)
    m = rock(cv, 64, 121, 58, 108, 91, n=12, bias=-0.04)
    # lascas do topo e musgo
    blob(cv, 44, 48, 16, 6, 0, 0, 'moss', 92, edge=0.3, tex=(1, 1), texamp=0.4, clip=m)
    blob(cv, 90, 70, 12, 5, 0, 0, 'moss', 93, edge=0.3, tex=(1, 1), texamp=0.4, clip=m)
    blob(cv, 30, 90, 10, 4, 0, 0, 'moss', 94, edge=0.3, tex=(1, 1), texamp=0.4, clip=m)
    # fendas profundas
    for k, pts in enumerate([[(60, 40), (56, 56), (62, 70), (55, 88)], [(90, 56), (86, 72), (92, 88)],
                             [(34, 62), (40, 78), (34, 96)]]):
        stroke(cv, pts, [0.9, 1.1, 0.9, 0.7][:len(pts)], 'rock', 95 + k, bias=-0.5, texamp=0, dithamp=0,
               clip=m, tubiness=0, base=0.0)
    for i, (x, y, hh) in enumerate([(10, 121, 9), (20, 121, 6), (110, 121, 8), (118, 121, 6)]):
        tuft(cv, x, y, hh + 6, 1.5, 2 * math.pi * f / NF, 0.5 * i, 'blade', 100 + i, lean=(-2 if i % 2 else 2), A=1.4)
    lift = sweep_lift(f, 20, 250, bw=30, ang=0.9, strong=1) + twinkle(14, f, 0.05, 2)
    img = render(cv, '#0e1019', f, lift=lift, lift_ramps=['rock'])
    for i, (gx, gy) in enumerate([(50, 36), (76, 44), (96, 70), (40, 82), (64, 96), (84, 100)]):
        glint(img, gx, gy, glint_cycle(f, i * 2, 3), hx('#dce8ff'), hx('#ffffff'))
    items = [(14, 90, 0.0, 1, 5, -1), (116, 80, 0.5, 1, 5, -1), (64, 14, 0.3, 1, 4, -1)]
    motes(img, f, items, [hx('#d2dae6'), hx('#aab5c6'), hx('#8591a6')], rise=18)
    return img


# ================================================================== PROPS
def flame(cv, bx, by, Hh, w0, t, ph, vb, seed, A=5.0, sharp=1.0):
    u = (by - YY) / Hh
    uc = np.clip(u, 0, 1)
    bend = A * (uc ** 1.4) * (math.sin(t + ph) + 0.5 * math.sin(2 * t + 1.3 * ph) + 0.3 * math.sin(3 * t + 2.1 * ph))
    xc = bx + bend
    hh = 1.0
    wob = 1 + 0.22 * np.sin(uc * 9 - 2 * t + ph) + 0.1 * np.sin(uc * 15 - 3 * t + 2 * ph)
    w = w0 * (1 - uc) ** (0.85 * sharp) * wob
    dx = np.abs(XX - xc)
    m = (u >= 0) & (u < 1) & (dx < w)
    heat = 1 - dx / np.maximum(w, 1e-3)
    nz = hash01(np.floor(XX / 2), np.floor(YY / 2), seed + int(f_tick(t)))
    v = vb + 0.5 * heat * (1 - 0.35 * uc) + 0.22 * (1 - uc) - 0.18 + (nz - 0.5) * 0.14
    lx = np.floor(XX)
    ly = np.floor(YY)
    cv.paint(m, 'fire', v, bayer(lx, ly) * 0.4, cv.newid())


def f_tick(t):
    return int(round(t / (2 * math.pi) * NF)) % NF


def draw_fogueira(f):
    t = 2 * math.pi * f / NF
    cv = Canvas()
    # cinzas e brasa no chão
    rr = np.hypot((XX - 64) / 50, (YY - 108) / 17)
    thr = BAY01[(YY.astype(np.int64)) & 3, (XX.astype(np.int64)) & 3]
    ashm = rr < 1
    pulse = 0.5 + 0.5 * math.sin(t) * 0.6 + 0.2 * math.sin(2 * t + 1.0)
    va = 0.25 + 0.55 * (1 - rr) * (0.7 + 0.3 * pulse)
    nzv = hash01(np.floor(XX / 2), np.floor(YY / 2), 4)
    cv.paint(ashm, 'ash', va + (nzv - 0.5) * 0.3, bayer(np.floor(XX), np.floor(YY)) * 0.4, 0)
    # pedras do círculo
    stones = []
    N = 11
    for i in range(N):
        a = 2 * math.pi * i / N + 0.2
        stones.append((64 + math.cos(a) * 41, 108 + math.sin(a) * 13.5, math.sin(a), i))
    back = [s for s in stones if s[2] < 0.1]
    front = [s for s in stones if s[2] >= 0.1]
    for (x, y, s, i) in sorted(back, key=lambda z: z[1]):
        rock(cv, x, y + 5, 9, 12, 300 + i, ramp='wstone', n=7, bias=-0.1)
    # toras cruzadas
    stroke(cv, [(34, 114), (64, 104), (94, 112)], [5.2, 5.6, 5.2], 'bark', 311, texamp=0.4, bias=-0.05)
    stroke(cv, [(40, 106), (66, 108), (92, 104)], [4.8, 5.2, 4.6], 'bark', 312, texamp=0.4, bias=0.0)
    stroke(cv, [(52, 112), (70, 104), (82, 112)], [4.6, 5.0, 4.4], 'bark', 313, texamp=0.4, bias=-0.1)
    # brasas nas toras (pontos quentes)
    em = np.zeros((H, W), bool)
    for (ex, ey) in [(50, 108), (64, 106), (78, 108), (60, 112), (72, 110)]:
        em |= ellm(ex, ey, 3.4, 1.8)
    cv.paint(em, 'fire', 0.18 + 0.12 * np.sin(t + XX * 0.2) + 0.1 * math.sin(2 * t), np.zeros((H, W)), cv.newid())
    # chamas (cada uma com fase própria)
    flame(cv, 50, 108, 50, 12, t, 0.9, 0.05, 41, A=6)
    flame(cv, 78, 108, 54, 13, t, 2.4, 0.05, 42, A=6)
    flame(cv, 64, 108, 82, 20, t, 0.0, 0.10, 43, A=6)
    flame(cv, 58, 108, 44, 10, t, 4.1, 0.20, 44, A=5)
    flame(cv, 70, 108, 48, 11, t, 5.3, 0.20, 45, A=5)
    flame(cv, 64, 108, 52, 11, t, 1.6, 0.36, 46, A=4)
    for (x, y, s, i) in sorted(front, key=lambda z: z[1]):
        rock(cv, x, y + 5, 10, 13, 320 + i, ramp='wstone', n=7, bias=-0.04)
    img = render(cv, '#1a0a06', f, sep=0.0)
    # faíscas
    spk = [(56, 0.00, 1, 7), (72, 0.14, 1, 6), (64, 0.30, 2, 8), (48, 0.46, 1, 6), (80, 0.60, 1, 7), (60, 0.75, 2, 5), (70, 0.90, 1, 6),
           (52, 0.22, 2, 5), (76, 0.52, 2, 6)]
    cols = [hx('#ffffff'), hx('#fff08a'), hx('#fdc84a'), hx('#fb9a2a'), hx('#f26a1b'), hx('#d83a12'), hx('#a3200f')]
    for k, (x0, ph, cyc, amp) in enumerate(spk):
        u = (f / NF + ph) % 1.0
        x = x0 + amp * math.sin(2 * math.pi * u * cyc + k * 1.7) * (0.3 + u)
        y = 86 - 70 * u
        c = cols[min(len(cols) - 1, int(u * len(cols)))]
        put(img, x, y, c)
        if u < 0.35:
            put(img, x, y + 1, cols[min(len(cols) - 1, int(u * len(cols)) + 1)])
    # fumaça fina (cinza) subindo
    for k in range(5):
        u = (f / NF + k / 5.0) % 1.0
        x = 64 + 10 * math.sin(2 * math.pi * u + k * 2.1) + (k - 2) * 3
        y = 40 - 36 * u
        if 0.1 < u < 0.9:
            put(img, x, y, hx('#6a5a50') if u < 0.5 else hx('#4a3e38'))
    return img


def draw_poco(f):
    t = 2 * math.pi * f / NF
    cv = Canvas()
    shadow(cv, 64, 119, 56, 6)
    cx = 64
    # corpo de pedra do poço
    top_y, bot_y = 88, 112
    rx, ry = 38, 12
    body = ((np.abs(XX - cx) < rx) & (YY >= top_y) & (YY <= bot_y)) | ellm(cx, bot_y, rx, ry) | ellm(cx, top_y, rx, ry)
    body &= YY < 124
    row = np.floor((YY - top_y + 2) / 7)
    colw = 13.0
    col = np.floor((XX - cx + 60 + (row % 2) * colw * 0.5) / colw)
    nzb = hash01(col, row, 17)
    mortar = ((YY - top_y + 2) % 7 < 1) | (((XX - cx + 60 + (row % 2) * colw * 0.5) % colw) < 1.0)
    nx_ = np.clip((XX - cx) / rx, -1, 1)
    vb = 0.52 - 0.38 * nx_ + (nzb - 0.5) * 0.30 - 0.32 * mortar - 0.10 * np.clip((YY - top_y) / 24, 0, 1)
    cv.paint(body, 'wstone', vb, bayer(np.floor(XX), np.floor(YY)) * 0.45, cv.newid())
    # aro superior de pedra (elipse) + água
    rim = ellm(cx, top_y, rx, ry)
    rr = np.hypot((XX - cx) / rx, (YY - top_y) / ry)
    segs = np.floor((np.arctan2(YY - top_y, XX - cx) + math.pi) * 12 / math.pi)
    vr = 0.74 + (hash01(segs, segs * 0 + 3, 5) - 0.5) * 0.30 - 0.3 * ((np.arctan2(YY - top_y, XX - cx) * 24 / math.pi) % 1 < 0.08)
    vr = vr - 0.1 * (rr > 0.95)
    cv.paint(rim, 'wstone', vr, bayer(np.floor(XX), np.floor(YY)) * 0.35, cv.newid())
    wm = ellm(cx, top_y + 1, rx - 8, ry - 3.5)
    wr = np.hypot((XX - cx) / (rx - 8), (YY - top_y - 1) / (ry - 3.5))
    ripple = np.sin(wr * 16 - t * 2 + 0.7 * np.sin(np.arctan2(YY - top_y, XX - cx) * 2)) * 0.5 + 0.5
    vw = 0.30 + 0.18 * ripple + 0.12 * (1 - wr) + (hash01(np.floor(XX / 2), np.floor(YY / 1), 9) - 0.5) * 0.08
    vw = vw + 0.25 * (((XX - cx + YY * 0.6 - t * 3.0 * 4) % 14) < 2) * (wr < 0.9)
    cv.paint(wm, 'water', vw, bayer(np.floor(XX), np.floor(YY)) * 0.3, cv.newid())
    # postes de madeira
    for px_ in (cx - 33, cx + 33):
        stroke(cv, [(px_, 93), (px_, 20)], [4.6, 4.4], 'bark', 120 + int(px_), texamp=0.35, bias=0.0, tubiness=0.9)
    # viga do guincho + corda enrolada
    stroke(cv, [(cx - 36, 52), (cx + 36, 52)], [4.6, 4.6], 'bark', 125, texamp=0.3, bias=0.05, tubiness=0.9)
    cm = (np.abs(XX - cx) < 14) & (np.abs(YY - 52) < 6.2)
    cv.paint(cm, 'bark', 0.7 + 0.25 * np.sin((XX - cx) * 1.2) * np.sign(0.5) - 0.2 * np.clip((YY - 52) / 6, -1, 1) * 0, bayer(np.floor(XX), np.floor(YY)) * 0.4, cv.newid())
    # manivela
    stroke(cv, [(cx + 36, 52), (cx + 50, 52 + 4 * math.sin(t)), (cx + 52, 62 + 4 * math.sin(t))], [2.2, 2.2, 2.4], 'bark', 126, texamp=0.2)
    # corda e balde (pendulo leve)
    sw = 2.6 * math.sin(t) + 0.7 * math.sin(2 * t + 0.6)
    bob = 1.2 * math.sin(2 * t)
    stroke(cv, [(cx, 56), (cx + sw * 0.5, 66), (cx + sw, 70 + bob)], [1.5, 1.4, 1.4], 'bark', 127, texamp=0.2, dithamp=0.2)
    # balde
    bx_, by_ = cx + sw, 70 + bob
    bm = (np.abs(XX - bx_) < 8 - (YY - by_) * 0.0) & (YY > by_) & (YY < by_ + 14)
    bm &= np.abs(XX - bx_) < 8 - np.clip((YY - by_ - 8) * 0.18, 0, 2)
    vbk = 0.5 - 0.35 * np.clip((XX - bx_) / 8, -1, 1) + 0.1 * np.sin((XX - bx_) * 1.7)
    cv.paint(bm, 'bark', vbk, bayer(np.floor(XX), np.floor(YY)) * 0.4, cv.newid())
    band = bm & ((np.abs(YY - (by_ + 3)) < 1.2) | (np.abs(YY - (by_ + 10)) < 1.2))
    cv.paint(band, 'wstone', 0.4 - 0.2 * np.clip((XX - bx_) / 8, -1, 1), np.zeros((H, W)), cv.newid())
    # telhado: duas águas vistas de frente + beiral
    roof = polymask([(14, 38), (64, 6), (114, 38)])
    # telhas: fileiras
    rr_ = (YY - 6) / 32
    rowr = np.floor((YY - 6) / 5.0)
    tilep = ((XX - (rowr % 2) * 5) % 10)
    vt = 0.56 + 0.20 * np.clip(-(XX - 64) / 50, -1, 1) - 0.22 * (((YY - 6) % 5) < 1.2) - 0.16 * (tilep < 1.2) + (hash01(np.floor((XX - (rowr % 2) * 5) / 10), rowr, 3) - 0.5) * 0.18
    cv.paint(roof, 'redroof', vt, bayer(np.floor(XX), np.floor(YY)) * 0.3, cv.newid())
    eave = (YY >= 36) & (YY < 41) & (np.abs(XX - 64) < 52)
    cv.paint(eave, 'bark', 0.58 - 0.3 * np.clip((XX - 64) / 52, -1, 1) - 0.18 * (YY > 39), bayer(np.floor(XX), np.floor(YY)) * 0.3, cv.newid())
    # topo de cumeeira
    stroke(cv, [(14, 38), (64, 6), (114, 38)], [1.4, 1.4, 1.4], 'redroof', 128, bias=0.2, texamp=0, dithamp=0.0, clip=roof | eave)
    # hera pendurada no beiral (balança ao vento)
    for i, (x0, ln_) in enumerate([(20, 26), (30, 18), (44, 22), (84, 20), (98, 28), (108, 18)]):
        y0 = 39
        tx = x0 + 7.0 * (wind(t, 0.5 * i) * 0.8)
        mid = (x0 + 0.5 * (tx - x0), y0 + ln_ * 0.5)
        stroke(cv, bez((x0, y0), mid, (tx, y0 + ln_), 5), [1.4, 1.3, 1.2, 1.1, 1.0, 0.8], 'blade', 480 + i, texamp=0.1, dithamp=0.2)
        for j in range(3):
            lyy = y0 + ln_ * (0.35 + 0.28 * j)
            lxx = x0 + (tx - x0) * (0.35 + 0.28 * j) + (3 if j % 2 else -3)
            blob(cv, lxx, lyy, 2.6, 1.8, 0, 0, 'blade', 490 + i * 3 + j, edge=0.1, tex=(1, 1), texamp=0.1, dithamp=0.2, base=0.55)
    img = render(cv, '#14100e', f)
    # brilhos na água
    for i, (gx, gy) in enumerate([(54, 90), (72, 88), (82, 91), (62, 93), (46, 89)]):
        glint(img, gx, gy, min(2, glint_cycle(f, i * 3, 2)), hx('#a6dcf6'), hx('#e0f7ff'))
    # gotas do balde caindo na água
    for k, ph in enumerate((0.0, 0.5)):
        u = (f / NF + ph) % 1.0
        gx = cx + sw * 0.8 + (-3 if k == 0 else 3)
        gy = by_ + 15 + u * 5 + u * u * 8
        if 0.05 < u < 0.9:
            put(img, gx, gy, hx('#6fb6e6'))
            put(img, gx, gy + 1, hx('#a6dcf6'))
    return img


def draw_placa(f):
    t = 2 * math.pi * f / NF
    cv = Canvas()
    shadow(cv, 52, 119, 34, 5)
    # poste
    stroke(cv, [(40, 114), (40, 22)], [7.2, 6.2], 'bark', 131, texamp=0.4, bias=0.02, tubiness=0.95)
    stroke(cv, [(40, 22), (40, 14)], [6.2, 5.6], 'bark', 132, texamp=0.3, bias=0.1)
    # braço
    stroke(cv, [(40, 32), (108, 32)], [3.6, 3.4], 'bark', 133, texamp=0.35, bias=0.05, tubiness=0.9)
    stroke(cv, [(40, 52), (62, 33)], [3.0, 2.2], 'bark', 134, texamp=0.3, bias=-0.1)
    # placa pendurada, pivô no braço (88, 34)
    px_, py_ = 88.0, 34.0
    th = math.radians(8.0) * math.sin(t) + math.radians(2.0) * math.sin(2 * t + 0.7)
    c, s = math.cos(th), math.sin(th)
    U = c * (XX - px_) + s * (YY - py_)
    V = -s * (XX - px_) + c * (YY - py_)
    bw, bt, bb = 34, 14, 52
    board = (np.abs(U) < bw) & (V > bt) & (V < bb)
    # cantos chanfrados
    board &= (np.abs(U) + (V - bt) * 0.0 < bw - 0) & ~((np.abs(U) > bw - 3) & ((V < bt + 2.5) | (V > bb - 2.5)))
    plank = np.floor((V - bt) / 12.0)
    pl_line = ((V - bt) % 12.0) < 1.0
    grain = np.sin(U * 0.5 + plank * 2.3) * 0.5 + 0.5
    nzv = hash01(np.floor(U / 3), np.floor(V / 2), 31)
    vv = 0.58 + 0.09 * np.cos(plank * 2.0) - 0.30 * pl_line + (grain - 0.5) * 0.14 + (nzv - 0.5) * 0.14 - 0.2 * ((np.abs(U) > bw - 3) | (V > bb - 3) | (V < bt + 3)) * 0.0
    vv = vv + 0.12 * (V < bt + 2) - 0.16 * (V > bb - 3) - 0.06 * (U > bw - 3) + 0.06 * (U < -bw + 3)
    cv.paint(board, 'wcut', vv, bayer(np.floor(XX), np.floor(YY)) * 0.35, cv.newid())
    # texto entalhado
    rng = random.Random(77)
    ink = np.zeros((H, W), bool)
    for r, ln in enumerate([28, 30, 20]):
        y = bt + 10 + r * 10
        x = -ln
        while x < ln:
            L = rng.randint(6, 11)
            ink |= (np.abs(V - y) < 1.4) & (U >= x) & (U < min(x + L, ln))
            x += L + 4
    ink &= board
    cv.paint(ink, 'bark', np.zeros((H, W)) + 0.1, np.zeros((H, W)), cv.newid())
    # setas
    arr = (((np.abs(V - (bb - 9)) < 1.4) & (U > -20) & (U < 18)) | ((np.abs(V - (bb - 9)) < (22 - U) * 0.35) & (U >= 18) & (U < 22))) & board & (V > bb - 14)
    # cordas
    for ux_ in (-bw + 6, bw - 6):
        ax = px_ + ux_ * 0.0 + (ux_) * c - bt * s * 0
        # ponto de fixação no braço (fixo) e no topo da placa (móvel)
        top_x = px_ + ux_ * c - bt * s
        top_y = py_ + ux_ * s + bt * c
        stroke(cv, [(px_ + ux_, 34), (top_x, top_y)], [0.9, 0.9], 'rope', 135 + int(ux_), texamp=0, dithamp=0, base=0.6, tubiness=0.0)
    # mato na base
    for i, (x, hh, ln) in enumerate([(20, 18, -4), (25, 24, -2), (30, 16, 2), (47, 22, 3), (52, 16, 5), (57, 20, 6), (15, 14, -6), (62, 14, 7), (68, 12, 8), (11, 11, -8)]):
        tuft(cv, x, 121, hh, 1.8, t, 0.5 * i, 'blade', 140 + i, lean=ln, A=4.0)
    img = render(cv, '#1a0e08', f)
    return img


def draw_cerca(f):
    t = 2 * math.pi * f / NF
    cv = Canvas()
    shadow(cv, 64, 120, 60, 4)
    # trilhos (atrás dos postes)
    for k, (ya, yb) in enumerate([(78, 90), (100, 112)]):
        ident = cv.newid()
        m = (XX > 6) & (XX < 122) & (YY > ya) & (YY < yb)
        nzv = hash01(np.floor(XX / 5), np.floor(YY / 2), 12 + k)
        gr = np.sin(XX * 0.35 + YY * 1.4) * 0.5 + 0.5
        vv = 0.55 + 0.35 * (1 - np.clip((YY - ya) / (yb - ya), 0, 1)) * 0.6 - 0.28 * np.clip((YY - ya) / (yb - ya), 0, 1) ** 2 + (gr - 0.5) * 0.12 + (nzv - 0.5) * 0.12
        vv = vv - 0.3 * (np.floor(XX) % 38 == 5)
        cv.paint(m, 'bark', vv + 0.15, bayer(np.floor(XX), np.floor(YY)) * 0.35, ident)
    # postes
    for i, px_ in enumerate((17, 64, 111)):
        ident = cv.newid()
        m = (np.abs(XX - px_) < 7) & (YY > 58) & (YY < 123)
        m |= polymask([(px_ - 7, 58), (px_, 50), (px_ + 7, 58)])
        nzv = hash01(np.floor(XX / 2), np.floor(YY / 4), 20 + i)
        nx_ = np.clip((XX - px_) / 7, -1, 1)
        vv = 0.56 - 0.30 * nx_ + (nzv - 0.5) * 0.22 - 0.2 * (np.sin(YY * 0.4 + i) > 0.94)
        vv = vv + 0.10 * (YY < 58)
        cv.paint(m, 'bark', vv, bayer(np.floor(XX), np.floor(YY)) * 0.35, ident)
        # fenda e prego
        cv.paint(m & (np.abs(XX - (px_ - 2)) < 0.7) & (YY > 70) & (YY < 86), 'bark', np.zeros((H, W)) + 0.02, np.zeros((H, W)), cv.newid())
        cv.paint(m & (np.abs(XX - px_) < 1.2) & (np.abs(YY - 84) < 1.2), 'iron', np.zeros((H, W)) + 0.5, np.zeros((H, W)), cv.newid())
        cv.paint(m & (np.abs(XX - px_) < 1.2) & (np.abs(YY - 106) < 1.2), 'iron', np.zeros((H, W)) + 0.5, np.zeros((H, W)), cv.newid())
    # capim ao vento (na frente e atrás)
    rng = random.Random(55)
    for i in range(26):
        x = 4 + i * 4.8 + rng.uniform(-1.5, 1.5)
        hh = rng.uniform(12, 30)
        tuft(cv, x, 123 - (i % 3), hh, rng.uniform(1.4, 2.2), t, x * 0.07 + i * 0.3, 'blade', 160 + i,
             lean=rng.uniform(-5, 5), A=3.2 + rng.uniform(0, 1.5), bias=-0.05 * (i % 3))
    img = render(cv, '#1a0e08', f)
    # borboleta em órbita
    bx_ = 64 + 44 * math.cos(t) + 6 * math.cos(3 * t)
    by_ = 30 + 10 * math.sin(2 * t) + 4 * math.sin(t)
    butterfly(img, bx_, by_, f, hx('#7aa4f4'), hx('#e8683a'), flap=4, scale=1.7)
    return img


def petal_flower(cv, x, y, r, ramp, ctr, n, rot, seed, ox=0.0, oy=0.0):
    for k in range(n):
        a = rot + 2 * math.pi * k / n
        px_, py_ = x + ox + math.cos(a) * r * 0.62, y + oy + math.sin(a) * r * 0.62
        blob(cv, px_, py_, r * 0.52, r * 0.52, 0, 0, ramp, seed + k, edge=0.08, tex=(1, 1), texamp=0.1, dithamp=0.2,
             base=0.5, k=0.5)
    blob(cv, x + ox, y + oy, r * 0.38, r * 0.38, 0, 0, ctr, seed + 50, edge=0.0, tex=(1, 1), texamp=0.1, dithamp=0.2, base=0.5, k=0.5)


def draw_flores(f):
    t = 2 * math.pi * f / NF
    cv = Canvas()
    shadow(cv, 64, 120, 52, 5)
    rng = random.Random(9)
    for i in range(30):
        x = 14 + i * 3.4 + rng.uniform(-2, 2)
        hh = rng.uniform(14, 34)
        tuft(cv, x, 123 - (i % 3), hh, rng.uniform(1.4, 2.0), t, x * 0.06 + i * 0.3, 'blade', 200 + i,
             lean=rng.uniform(-6, 6), A=3.0 + rng.uniform(0, 1.2), bias=-0.12 + 0.07 * (i % 3))
    fl = [(26, 62, 11, 'apple', 'yel', 5, 0), (52, 40, 12, 'white', 'yel', 8, 1), (80, 54, 10, 'blue', 'white', 6, 2),
          (102, 72, 9, 'apple', 'yel', 5, 3), (40, 82, 9, 'white', 'yel', 8, 4), (68, 78, 10, 'pinkf', 'yel', 6, 5),
          (14, 92, 8, 'blue', 'white', 6, 6), (116, 96, 8, 'white', 'yel', 8, 7)]
    for (x, y, r, rp, ctr, n, k) in fl:
        ph = 0.9 * k
        A = 3.6 * (1 - y / 130) + 1.2
        ox = A * wind(t, ph)
        oy = 0.5 * math.sin(2 * t + ph)
        stem = bez((x - 2 + (k % 3), 123), (x + ox * 0.35 + 1, (y + 123) / 2), (x + ox, y + 2), 6)
        stroke(cv, stem, [1.5, 1.4, 1.3, 1.3, 1.2, 1.2, 1.2], 'blade', 220 + k, texamp=0.1, bias=-0.05, dithamp=0.2)
        # folha
        ly_ = (y + 123) / 2 + 4
        stroke(cv, [(x + ox * 0.3, ly_), (x + 9 + ox * 0.5, ly_ - 5 + oy), (x + 12 + ox * 0.6, ly_ - 4)], [1.6, 2.1, 0.5],
               'blade', 230 + k, texamp=0.1, bias=0.05, dithamp=0.2)
        petal_flower(cv, x, y, r, rp, ctr, n, 0.35 * math.sin(t + ph) + k, 240 + k * 10, ox, oy)
    img = render(cv, '#14260f', f)
    # abelha em oito
    bx_ = 64 + 34 * math.sin(t)
    by_ = 56 + 14 * math.sin(2 * t)
    for dx, dy, c in ((-1, 0, hx('#f8c82a')), (0, 0, hx('#241a10')), (1, 0, hx('#f8c82a')), (2, 0, hx('#241a10')),
                      (-1, 1, hx('#ffe96a')), (0, 1, hx('#f8c82a')), (1, 1, hx('#241a10')), (2, 1, hx('#f8c82a'))):
        put(img, bx_ + dx, by_ + dy, c)
    wf = f % 2
    for dx, dy in (((0, -2), (1, -3)) if wf else ((0, -3), (1, -2), (-1, -2))):
        put(img, bx_ + dx, by_ + dy, hx('#dfe3ef'))
    return img


def draw_bush(f, kind):
    t = 2 * math.pi * f / NF
    cv = Canvas()
    shadow(cv, 64, 119, 56, 6)
    spec = {
        1: dict(ramp='bush', seed=401, A=1.8, cy=84, RX=56, RY=34, deco='berry', out='#0a1f12'),
        2: dict(ramp='bush', seed=402, A=1.8, cy=82, RX=54, RY=36, deco='pinkf', out='#0a1f12'),
        3: dict(ramp='olive', seed=403, A=2.0, cy=86, RX=56, RY=32, deco='lav', out='#1c230c'),
    }[kind]
    rng = random.Random(spec['seed'])
    cx, cy, RX, RY = 64, spec['cy'], spec['RX'], spec['RY']
    topy = cy - RY
    L = []
    for i in range(12):
        a = 2 * math.pi * (i + rng.uniform(-0.25, 0.25)) / 12
        r = rng.uniform(14, 18)
        L.append((0, cx + math.cos(a) * (RX - r * 0.6) * 0.82, cy + 4 + math.sin(a) * (RY - r * 0.5) * 0.75, r))
    for _ in range(14):
        r = rng.uniform(10, 14)
        a = rng.uniform(0, 2 * math.pi)
        d = math.sqrt(rng.uniform(0, 1)) * 0.85
        L.append((1, cx + math.cos(a) * (RX - r) * d, cy + 2 + math.sin(a) * (RY - r) * d, r))
    for _ in range(18):
        r = rng.uniform(7, 11)
        a = rng.uniform(0, 2 * math.pi)
        d = math.sqrt(rng.uniform(0, 1)) * 0.9
        L.append((2, cx + math.cos(a) * (RX - r) * d, cy + 4 + math.sin(a) * (RY - r) * d * 0.9 - 0.1 * RY * rng.random(), r))
    L.sort(key=lambda b: (b[0], b[2]))
    # galhos finos para a variação 3 / tronquinhos na base
    for (x0, x1, hh) in [(52, 48, 14), (64, 64, 16), (76, 80, 14)]:
        stroke(cv, [(x0, 121), (x1, 121 - hh)], [3.2, 2.0], 'bark', 410, texamp=0.3)
    bias_l = [-0.24, -0.06, 0.06]
    sprigs = []
    for i, (layer, x, y, r) in enumerate(L):
        h = max(0, (121 - y) / (121 - topy))
        ph = layer * 0.55 + (x - 64) * 0.03
        ox = spec['A'] * (h ** 1.2) * wind(t, ph)
        fx, fy = flut(t, spec['seed'] * 0.3 + i * 1.7, 0.7)
        ox += fx
        oy = fy
        blob(cv, x, y, r, r * rng.uniform(0.82, 0.98), ox, oy, spec['ramp'], spec['seed'] * 50 + i, bias=bias_l[layer],
             edge=0.18, grad=(cy, RY, 0.28))
        if layer >= 1 and i % 2 == 0:
            for j in range(3 if layer == 2 else 2):
                dd = rng.uniform(0, 2 * math.pi)
                dr = rng.uniform(0.1, 0.6) * r
                sprigs.append((layer, x + math.cos(dd) * dr, y + math.sin(dd) * dr * 0.8, ox, oy, i * 7 + j))
        # decoração presa a esse cacho
        if layer >= 1:
            pass
    for (layer, x, y, ox, oy, k) in sprigs:
        dox, doy = flut(t, k * 2.1, 0.5)
        if spec['deco'] == 'berry':
            blob(cv, x, y, 2.6, 2.6, ox + dox * 0.6, oy + doy * 0.6, 'berry', 430 + k, edge=0.0, tex=(1, 1), texamp=0.08, dithamp=0.1, base=0.5, k=0.55)
        elif spec['deco'] == 'pinkf':
            petal_flower(cv, x, y, 5.2, 'pinkf', 'yel', 5, 0.4 * math.sin(t + k) + k, 440 + k * 6, ox + dox * 0.6, oy + doy * 0.6)
        else:
            stroke(cv, [(x + ox, y + 3 + oy), (x + ox + dox, y - 7 + oy + doy)], [1.5, 1.0], 'lav', 450 + k, texamp=0.2, base=0.55, dithamp=0.2)
            stroke(cv, [(x + ox + dox, y - 7 + oy + doy), (x + ox + dox * 1.4, y - 13 + oy + doy)], [1.0, 0.4], 'lav', 460 + k, texamp=0.2, base=0.7, dithamp=0.2)
    # mato na base
    for i, (x, hh, ln) in enumerate([(8, 12, -4), (16, 9, -3), (112, 12, 4), (120, 9, 5), (30, 8, -2), (98, 8, 3)]):
        tuft(cv, x, 122, hh, 1.5, t, 0.6 * i, 'blade', 470 + i, lean=ln, A=1.6)
    img = render(cv, spec['out'], f)
    if kind == 1:
        for i, (gx, gy) in enumerate([(40, 70), (74, 62), (92, 84), (56, 96)]):
            glint(img, gx, gy, min(2, glint_cycle(f, i * 3, 2)), hx('#ffd0c8'), hx('#ffffff'))
    return img


# ================================================================== registro e verificação
SPRITES = [
    ('madeira', draw_madeira), ('recurso_pedra', draw_recurso_pedra), ('comida', draw_comida), ('ferro', draw_ferro),
    ('ouro', draw_ouro), ('saber', draw_saber),
    ('pedra', draw_pedra), ('pedra_minerio', draw_pedra_minerio), ('pedregulhos', draw_pedregulhos),
    ('rocha_grande', draw_rocha_grande),
    ('fogueira', draw_fogueira), ('poco', draw_poco), ('placa', draw_placa), ('cerca', draw_cerca),
    ('flores', draw_flores),
    ('arbusto1', lambda f: draw_bush(f, 1)), ('arbusto2', lambda f: draw_bush(f, 2)), ('arbusto3', lambda f: draw_bush(f, 3)),
]


def main():
    only = set(sys.argv[1:])
    os.makedirs(OUT, exist_ok=True)
    for name, fn in SPRITES:
        if only and name not in only:
            continue
        fl = [fn(f) for f in range(NF)]
        for f, a in enumerate(fl):
            Image.fromarray(a, 'RGBA').save(os.path.join(OUT, '%s_%02d.png' % (name, f + 1)))
        a = [x.astype(int) for x in fl]
        hs = len({hashlib.md5(x.tobytes()).hexdigest() for x in fl})
        dif = [np.abs(a[i] - a[(i + 1) % NF]).mean() for i in range(NF)]
        # diferença só dentro da caixa do sprite (união dos quadros)
        occ = np.any([x[..., 3] > 0 for x in fl], axis=0)
        ys, xs = np.where(occ)
        box = (ys.max() - ys.min() + 1) * (xs.max() - xs.min() + 1)
        dbox = [np.abs(a[i] - a[(i + 1) % NF]).sum() / (box * 4) for i in range(NF)]
        cols = set()
        for x in fl:
            m = x[..., 3] > 0
            cols |= {tuple(c) for c in x[m][:, :3]}
        alphas = set(np.unique(np.concatenate([x[..., 3].ravel() for x in fl])).tolist())
        base = [int(np.where((x[..., 3] > 0).any(1))[0].max()) for x in fl]
        print('%-14s distintos=%2d cores=%2d alpha=%s base=%s diff(canvas) min/med=%.2f/%.2f diff(caixa) min=%.2f bbox=%dx%d' % (
            name, hs, len(cols), sorted(alphas), sorted(set(base)), min(dif), float(np.median(dif)), min(dbox),
            xs.max() - xs.min() + 1, ys.max() - ys.min() + 1))
    names = [n for n, _ in SPRITES]
    sheet = Image.new('RGBA', (NF * 256, len(names) * 256), (92, 128, 78, 255))
    for r, name in enumerate(names):
        for f in range(NF):
            p = os.path.join(OUT, '%s_%02d.png' % (name, f + 1))
            if os.path.exists(p):
                sheet.alpha_composite(Image.open(p).convert('RGBA').resize((256, 256), Image.NEAREST), (f * 256, r * 256))
    sheet.save(os.path.join(OUT, '_folha_contato.png'))


if __name__ == '__main__':
    main()
