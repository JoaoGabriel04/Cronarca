#!/usr/bin/env python3
"""Gerador procedural dos ALDEÕES 128x128 (6 ofícios x 2 animações x 12 quadros) para o Godot.

Uso:  python3 -I scripts/arte/gen_aldeoes_128.py [oficio ...]
Saída: arte/godot/aldeoes/<oficio>_<anim>_<NN>.png (NN=01..12) + _folha_contato.png (2x)

Método: esqueleto 2D (quadril, tronco, cabeça, braços e pernas em 2 ossos com IK) virado
para a direita. Cada parte é uma primitiva (cápsula, elipse, polígono) avaliada por pixel
com sombreamento por rampas de tons (luz de cima à esquerda), dither ordenado, separação
escura entre partes e contorno externo de 1px. Alpha só 0/255. Os pés são ancorados: o ponto
mais baixo de cada quadro cai sempre na mesma linha (BASEY). Determinístico.
Direção única (direita); o Godot espelha com flip_h. 4 direções ficam para depois.
"""
import math, os, sys, hashlib
import numpy as np
from PIL import Image, ImageDraw

W = H = 128
NF = 12
GROUND = 121.0
OUT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'arte', 'godot', 'aldeoes'))


def hx(s):
    s = s.lstrip('#')
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


RAMPS = {k: [hx(c) for c in v] for k, v in {
    'skin':  ['#7a4030', '#b06a45', '#dc9a6a', '#f3bf90', '#ffdcb4'],
    'hairb': ['#2a160c', '#4a2a14', '#6e421f', '#93612f'],
    'hairy': ['#8a5a1c', '#bf8a2e', '#e3b64a', '#f7dc7a'],
    'hairk': ['#0c0a10', '#1c1822', '#2e2838', '#453d52'],
    'white': ['#7d8195', '#aab0c4', '#d3d8e6', '#eef1f8'],
    'blue':  ['#142a5c', '#1e4290', '#2f62c4', '#4d85e0', '#7db0f4'],
    'red':   ['#4a0f14', '#7e1c1e', '#b32a28', '#d94a3a'],
    'brown': ['#2a1810', '#45291a', '#643c24', '#865434'],
    'boots': ['#1c120e', '#33211a', '#4f3426', '#6e4a35'],
    'wood':  ['#3b2010', '#5e3819', '#85532a', '#aa7640'],
    'steel': ['#2a3040', '#505a70', '#7e8aa2', '#b3bfd2', '#eaf1fa'],
    'straw': ['#7a5a1c', '#b08a2e', '#d9b24a', '#f1d36e'],
    'grey':  ['#262c38', '#3c4656', '#566478', '#7488a0'],
    'gold':  ['#6e4a10', '#a8761c', '#d9a52e', '#f6d055'],
    'fire':  ['#c8501a', '#f59a2e', '#ffe27a', '#ffffff'],
    'beige': ['#6a5638', '#94795a', '#bfa57e', '#dcc79f'],
    'cream': ['#a08c6a', '#d2c3a0', '#f0e6c8'],
}.items()}
OUTLINE = hx('#17111a')
WHITE = hx('#ffffff')

LX, LY, LZ = -0.55, -0.62, 0.56
_n = math.sqrt(LX * LX + LY * LY + LZ * LZ)
LX, LY, LZ = LX / _n, LY / _n, LZ / _n

YY, XX = np.mgrid[0:H, 0:W].astype(np.float64)
XX += 0.5
YY += 0.5
BAYER = (np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]) + 0.5) / 16 - 0.5
NAMES = list(RAMPS.keys())


def hash01(ix, iy, seed):
    h = (np.asarray(ix).astype(np.int64) * 73856093) ^ (np.asarray(iy).astype(np.int64) * 19349663) ^ ((seed * 83492791) & 0x7fffffff)
    h &= 0x7fffffff
    h = ((h ^ (h >> 13)) * 1274126177) & 0x7fffffff
    h ^= h >> 16
    return (h & 0xffff) / 65535.0


def bay(lx, ly):
    return BAYER[np.floor(ly).astype(np.int64) & 3, np.floor(lx).astype(np.int64) & 3]


class Cv:
    def __init__(self):
        self.ramp = np.full((H, W), -1, np.int16)
        self.lvl = np.zeros((H, W), np.int16)
        self.id = np.full((H, W), -1, np.int32)
        self.cur = 0
        self.extra = []   # (mask, color) pixels sem rampa (brilhos, faíscas)

    def newid(self):
        self.cur += 1
        return self.cur

    def paint(self, mask, ramp, v, d, ident):
        n = len(RAMPS[ramp])
        lv = np.clip(np.floor(v * n + d), 0, n - 1).astype(np.int64)
        self.ramp[mask] = NAMES.index(ramp)
        self.lvl[mask] = lv[mask] if np.ndim(lv) else lv
        self.id[mask] = ident

    def flat(self, mask, ramp, level, ident=None):
        n = len(RAMPS[ramp])
        self.ramp[mask] = NAMES.index(ramp)
        self.lvl[mask] = min(level, n - 1)
        if ident is not None:
            self.id[mask] = ident

    def adj(self, mask, delta):
        m = mask & (self.ramp >= 0)
        self.lvl[m] = np.maximum(self.lvl[m] + delta, 0)
        for ri in np.unique(self.ramp[m]):
            mm = m & (self.ramp == ri)
            self.lvl[mm] = np.minimum(self.lvl[mm], len(RAMPS[NAMES[ri]]) - 1)

    def finish(self):
        op = self.ramp >= 0
        idm = self.id

        def sh(a, dy, dx, fill=-1):
            r = np.full_like(a, fill)
            ys = slice(max(dy, 0), H + min(dy, 0)); yd = slice(max(-dy, 0), H + min(-dy, 0))
            xs = slice(max(dx, 0), W + min(dx, 0)); xd = slice(max(-dx, 0), W + min(-dx, 0))
            r[ys, xs] = a[yd, xd]
            return r
        # pixel cuja vizinhança (4) tem parte mais à frente => linha escura de separação
        front = np.zeros((H, W), bool)
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nb = sh(idm, dy, dx)
            front |= (nb > idm) & (nb >= 0)
        front &= op
        lvl = self.lvl.astype(np.int64)
        for rn, mx in getattr(self, 'maxlvl', {}).items():
            lvl = np.where(self.ramp == NAMES.index(rn), np.minimum(lvl, mx), lvl)
        lvl = np.where(front, np.maximum(lvl - 2, 0), lvl)
        img = np.zeros((H, W, 4), np.uint8)
        for ri, nm in enumerate(NAMES):
            m = self.ramp == ri
            if not m.any():
                continue
            pal = np.array(RAMPS[nm], np.uint8)
            img[m, :3] = pal[np.minimum(lvl[m], len(pal) - 1)]
        img[op, 3] = 255
        for mk, col in self.extra:
            img[mk, :3] = col
            img[mk, 3] = 255
            op = op | mk
        o = np.zeros_like(op)
        o[1:, :] |= op[:-1, :]; o[:-1, :] |= op[1:, :]; o[:, 1:] |= op[:, :-1]; o[:, :-1] |= op[:, 1:]
        o &= ~op
        img[o, :3] = OUTLINE
        img[o, 3] = 255
        return img


# ------------------------------------------------------------------ primitivas
def seg_mask(p0, p1, r0, r1, want_shade=True):
    ax, ay = p0; bx, by = p1
    abx, aby = bx - ax, by - ay
    sl = math.hypot(abx, aby)
    if sl < 1e-6:
        sl = 1e-6; abx = 1e-6
    ux, uy = abx / sl, aby / sl
    px, py = XX - ax, YY - ay
    t = np.clip((px * ux + py * uy) / sl, 0, 1)
    qx, qy = px - t * abx, py - t * aby
    dist = np.hypot(qx, qy)
    hw = r0 + (r1 - r0) * t
    mask = dist < hw
    cr = -uy * px + ux * py
    a = t * sl
    return mask, cr, a, hw, (ux, uy)


def cap(cv, pts, hws, ramp, ident, base=0.45, tex=0.2, seed=1, dith=0.5, lamp=0.5, tube=1.0):
    """cadeia de cápsulas com sombreamento tubular. Retorna a máscara união."""
    total = np.zeros((H, W), bool)
    for i in range(len(pts) - 1):
        mask, cr, a, hw, (ux, uy) = seg_mask(pts[i], pts[i + 1], hws[i], hws[i + 1])
        if not mask.any():
            continue
        s = np.clip(cr / np.maximum(hw, 1e-3), -1, 1)
        nxn, nyn = -uy * s * tube, ux * s * tube
        nz = np.sqrt(np.clip(1 - nxn * nxn - nyn * nyn, 0, 1))
        lit = nxn * LX + nyn * LY + nz * LZ
        n1 = hash01(np.floor(cr / 1.7), np.floor(a / 3.0), seed + i)
        v = base + lamp * lit + (n1 - 0.5) * tex
        d = bay(cr + 64, a + 64) * dith
        cv.paint(mask, ramp, v, d, ident)
        total |= mask
    return total


def ell(cv, cx, cy, rx, ry, ramp, ident, base=0.42, rot=0.0, tex=0.2, seed=1, dith=0.5, lamp=0.55, clip=None, edge=0.0):
    c, s = math.cos(rot), math.sin(rot)
    dx, dy = XX - cx, YY - cy
    u = (dx * c + dy * s) / rx
    v = (-dx * s + dy * c) / ry
    rr = np.hypot(u, v)
    if edge:
        ang = np.arctan2(v, u)
        rr = rr / (1 + edge * (0.6 * np.sin(5 * ang + seed) + 0.4 * np.sin(9 * ang + 2 * seed)))
    mask = rr < 1
    if clip is not None:
        mask &= clip
    if not mask.any():
        return mask
    nz = np.sqrt(np.clip(1 - rr * rr, 0, 1))
    nxs = (u * c - v * s) / np.maximum(rr, 1e-6) * rr
    nys = (u * s + v * c) / np.maximum(rr, 1e-6) * rr
    lit = nxs * LX + nys * LY + nz * LZ
    n1 = hash01(np.floor((XX - cx) / 2.5), np.floor((YY - cy) / 2.5), seed)
    val = base + lamp * lit + (n1 - 0.5) * tex
    cv.paint(mask, ramp, val, bay(XX - cx + 64, YY - cy + 64) * dith, ident)
    return mask


def pmask(pts):
    im = Image.new('L', (W, H), 0)
    ImageDraw.Draw(im).polygon([(x - 0.5, y - 0.5) for x, y in pts], fill=255)
    return np.array(im) > 0


def poly(cv, pts, ramp, ident, base=0.45, gx=0.25, gy=0.2, tex=0.18, seed=1, dith=0.5, extra_mask=None):
    mask = pmask(pts)
    if extra_mask is not None:
        mask &= extra_mask
    if not mask.any():
        return mask
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    w, h = max((max(xs) - min(xs)) / 2, 1), max((max(ys) - min(ys)) / 2, 1)
    n1 = hash01(np.floor((XX - cx) / 2.5), np.floor((YY - cy) / 3.0), seed)
    v = base + gx * (cx - XX) / w + gy * (cy - YY) / h + (n1 - 0.5) * tex
    cv.paint(mask, ramp, v, bay(XX - cx + 64, YY - cy + 64) * dith, ident)
    return mask


def rotp(p, ang, o=(0, 0)):
    c, s = math.cos(ang), math.sin(ang)
    x, y = p[0] - o[0], p[1] - o[1]
    return (o[0] + x * c - y * s, o[1] + x * s + y * c)


def lerp(a, b, t):
    return a + (b - a) * t


def solve2(root, target, l1, l2, pref):
    """IK de 2 ossos. pref(c1,c2)-> índice 0/1 da junta preferida. Retorna (junta, ponta)."""
    dx, dy = target[0] - root[0], target[1] - root[1]
    d0 = math.hypot(dx, dy)
    d = min(max(d0, abs(l1 - l2) + 0.05), l1 + l2 - 0.05)
    if d0 < 1e-6:
        dx, dy, d0 = 0, 1, 1
    ux, uy = dx / d0, dy / d0
    a = (l1 * l1 - l2 * l2 + d * d) / (2 * d)
    h = math.sqrt(max(l1 * l1 - a * a, 0))
    mx, my = root[0] + ux * a, root[1] + uy * a
    c1 = (mx - uy * h, my + ux * h)
    c2 = (mx + uy * h, my - ux * h)
    j = c1 if pref(c1, c2) == 0 else c2
    return j, (root[0] + ux * d, root[1] + uy * d)


def knee_pref(c1, c2):
    return 0 if c1[0] > c2[0] else 1


def elbow_pref(c1, c2):
    # cotovelo para baixo e um pouco para trás
    s1 = c1[1] - 0.35 * c1[0]
    s2 = c2[1] - 0.35 * c2[0]
    return 0 if s1 > s2 else 1


def fk(root, a1, a2, l1, l2):
    j = (root[0] + l1 * math.sin(a1), root[1] + l1 * math.cos(a1))
    e = (j[0] + l2 * math.sin(a2), j[1] + l2 * math.cos(a2))
    return j, e


# ------------------------------------------------------------------ especificações
SPEC = {
    'fazendeiro': dict(shirt='white', pants='blue', boots='boots', hair='hairy', fore='skin', tool='hoe', hat='straw', beard=None, sleeve='white'),
    'ferreiro':   dict(shirt='grey', pants='brown', boots='boots', hair='hairk', fore='skin', tool='hammer', hat=None, beard='hairk', sleeve='grey'),
    'lenhador':   dict(shirt='red', pants='brown', boots='boots', hair='hairb', fore='skin', tool='axe', hat=None, beard=None, sleeve='red'),
    'mineiro':    dict(shirt='grey', pants='blue', boots='boots', hair='hairb', fore='skin', tool='pick', hat='helmet', beard=None, sleeve='grey'),
    'ocioso':     dict(shirt='beige', pants='brown', boots='boots', hair='hairb', fore='beige', tool=None, hat=None, beard=None, sleeve='beige'),
    'sabio':      dict(shirt='blue', pants='blue', boots='boots', hair='white', fore='blue', tool='book', hat='wizard', beard='white', sleeve='blue'),
}

L1, L2 = 16.0, 15.0     # braço
T1, T2 = 20.5, 20.5     # perna
ANK_G = 4.9             # altura do tornozelo acima da sola (pé plano)


def poses_walk(name, i):
    p = i / NF
    P = {}
    px = 64 + 0.9 * math.sin(2 * math.pi * p)
    py = 79.5 - 2.0 * math.cos(4 * math.pi * (p - 0.25)) + (2 if name == 'sabio' else 0)
    lean = 0.07 + 0.025 * math.cos(4 * math.pi * p)
    P['P'] = (px, py)
    P['lean'] = lean
    R = 10.0 if name != 'sabio' else 8.0
    for key, q0 in (('near', p), ('far', (p + 0.5) % 1.0)):
        q = q0
        if q < 0.5:
            fx = R * (1 - 4 * q)
            lift = 0.0
        else:
            s = (q - 0.5) / 0.5
            fx = -R + 2 * R * (0.5 - 0.5 * math.cos(math.pi * s))
            lift = math.sin(math.pi * s) ** 0.9
        fa = float(np.interp(q, [0, 0.12, 0.35, 0.5, 0.58, 0.7, 0.9, 1.0], [-0.2, 0, 0, 0.45, 0.35, 0.05, -0.18, -0.2]))
        P[key + '_leg'] = (px + fx + (3 if key == 'near' else -2), 121 - ANK_G - 8.5 * lift - 3.0 * max(0, fa) / 0.45, fa)
    A = 0.50
    ac = math.cos(2 * math.pi * p)
    P['near_arm'] = ('fk', -A * ac, -A * ac + 0.15 + 0.35 * min(1, max(0, (-ac + 1) / 2)))
    P['far_arm'] = ('fk', A * ac, A * ac + 0.15 + 0.35 * min(1, max(0, (ac + 1) / 2)))
    P['head'] = (0.6 * math.sin(4 * math.pi * p), 0.0)
    P['eye'] = 'open'
    P['tool'] = SPEC[name]['tool']
    P['blink'] = False
    P['extras'] = []
    P['shoulder_bob'] = 0.0
    P['walk'] = True
    return P


def standing_legs(P, nx=9, fx=-8, nfa=0.0, ffa=0.0):
    px = P['P'][0]
    P['near_leg'] = (px + nx, 121 - ANK_G, nfa)
    P['far_leg'] = (px + fx, 121 - ANK_G, ffa)


# tabelas de trabalho: (lean_graus, gx, gy, angulo_graus, agachar)
TAB = {
    'lenhador': [(3, 12, 14, -58, 0), (-2, 8, 8, -80, -1), (-8, 3, -2, -112, -2), (-12, -1, -8, -135, -2),
                 (-9, 2, -6, -128, -1), (-2, 9, 2, -92, 0), (7, 17, 14, -35, 3), (14, 16, 22, 36, 8),
                 (11, 17, 22, 30, 7), (6, 16, 19, 0, 4), (3, 14, 16, -25, 2), (2, 12, 15, -45, 0)],
    'mineiro':  [(2, 12, 14, -60, 0), (-3, 8, 6, -85, -1), (-8, 3, -4, -112, -2), (-12, 0, -10, -140, -2),
                 (-9, 3, -8, -130, -1), (-2, 10, 0, -95, 0), (6, 16, 12, -40, 3), (14, 15, 22, 34, 8),
                 (10, 16, 21, 24, 6), (5, 15, 18, -5, 3), (3, 14, 16, -30, 1), (2, 12, 15, -48, 0)],
    'fazendeiro': [(2, 12, 12, -65, 0), (-2, 9, 6, -85, 0), (-6, 5, -2, -105, -1), (-9, 3, -8, -120, -2),
                   (-6, 5, -4, -112, -1), (0, 10, 4, -85, 1), (7, 16, 14, -40, 3), (14, 15, 22, 40, 8),
                   (11, 14, 19, 26, 7), (7, 12, 16, 0, 4), (4, 12, 14, -30, 2), (2, 12, 12, -55, 0)],
    'ferreiro': [(0, 14, 8, -35, 0), (-2, 12, 0, -60, 0), (-4, 10, -8, -80, 0), (-6, 9, -14, -95, 0),
                 (-5, 10, -10, -85, 0), (0, 14, 0, -50, 1), (4, 17, 12, -5, 3), (8, 18, 20, 28, 6),
                 (6, 17, 16, 10, 4), (3, 15, 10, -15, 2), (1, 14, 8, -30, 1), (0, 14, 8, -34, 0)],
}
TOOL_L = {'axe': 38, 'pick': 36, 'hoe': 40, 'hammer': 26}
ANVIL_X = 96


def pose_work(name, i):
    P = {}
    P['walk'] = False
    P['i'] = i
    P['tool'] = None
    P['extras'] = []
    P['blink'] = False
    P['eye'] = 'open'
    breathe = 0.7 * math.sin(2 * math.pi * i / NF)
    cx = 64
    if name in TAB:
        lean_d, gx, gy, al, crouch = TAB[name][i]
        if name == 'ferreiro':
            cx = 52
        lean = math.radians(lean_d)
        P['lean'] = lean
        px = cx + lean_d * 0.45
        py = 80 + crouch * 0.8
        P['P'] = (px, py)
        standing_legs(P, nx=11 + crouch * 0.4, fx=-9 - crouch * 0.4)
        P['near_leg'] = (P['near_leg'][0], P['near_leg'][1], 0)
        P['shoulder_bob'] = breathe
        P['grip'] = (gx, gy)
        P['al'] = math.radians(al)
        P['tool'] = SPEC[name]['tool']
        P['head'] = (1.2 * (lean_d / 14), 0.8 * (lean_d / 14))
        P['hold'] = 'two' if name != 'ferreiro' else 'one'
        P['impact'] = i in (7, 8) if name != 'ferreiro' else i in (7,)
        P['i'] = i
        P['blink'] = i in (10,)
        if name == 'ferreiro':
            P['bar'] = True
    elif name == 'sabio':
        P['lean'] = math.radians(3 + 3.5 * math.sin(2 * math.pi * i / NF))
        P['P'] = (62 + 0.5 * math.sin(2 * math.pi * i / NF), 81 + 2)
        standing_legs(P, 8, -7)
        P['shoulder_bob'] = breathe
        P['tool'] = 'book'
        P['i'] = i
        # cabeça: lê (baixa) ... olha para cima ... lê
        look = [0.0, 2.0, 3.5, 3.5, 2.5, 0.6, -0.5, -2.0, -2.5, -1.5, 0.0, 0.4][i]
        P['head'] = (0.3 * look, look)
        P['blink'] = i in (4, 5)
        P['eye'] = 'down' if i in (0, 1, 2, 3, 10, 11) else 'open'
    else:  # ocioso
        t = 2 * math.pi * i / NF
        P['lean'] = math.radians(2.2 * math.sin(t) + 1.5)
        P['P'] = (64 + 2.4 * math.sin(t), 80 + 1.0 * math.cos(2 * t))
        standing_legs(P, 9 + int(round(1.5 * math.sin(t))), -8 - int(round(1.5 * math.sin(t))))
        P['shoulder_bob'] = 1.4 * math.sin(t + 1.0)
        P['head'] = ([0, 1, 2, 3, 2, 0, -1, -2, -3, -1, 0, 0][i] * 1.1, 0.9 * math.sin(t))
        P['eye'] = 'look' if i in (2, 3, 4, 7, 8) else 'open'
        P['look'] = 1 if i in (2, 3, 4) else -1
        P['blink'] = i in (5, 6)
    return P


# ------------------------------------------------------------------ desenho
def skeleton(name, P):
    sp = SPEC[name]
    G = {}
    px, py = P['P']
    lean = P['lean']
    bob = P.get('shoulder_bob', 0.0)
    S = (px + 27 * math.sin(lean), py - 27 * math.cos(lean) + bob)
    G['S'] = S
    hx_, hy_ = P['head']
    G['H'] = (S[0] + 3.0 + 9 * math.sin(lean) * 0.5 + hx_, S[1] - 17 + hy_)
    # pernas
    for key in ('near', 'far'):
        ax, ay, fa = P[key + '_leg']
        hip = (px + (1.5 if key == 'near' else -1.5), py + 1)
        knee, ank = solve2(hip, (ax, ay), T1, T2, knee_pref)
        G[key + '_hip'] = hip
        G[key + '_knee'] = knee
        G[key + '_ank'] = ank
        G[key + '_fa'] = fa
        c, s = math.cos(fa), math.sin(fa)
        G[key + '_heel'] = (ank[0] - 3.8 * c - 1.2 * s, ank[1] - 3.8 * s + 1.2 * c)
        G[key + '_toe'] = (ank[0] + 7.6 * c - 1.2 * s, ank[1] + 7.6 * s + 1.2 * c)
    low = 0
    for key in ('near', 'far'):
        low = max(low, G[key + '_heel'][1] + 3.6, G[key + '_toe'][1] + 3.6)
    G['dy'] = GROUND - low
    # braços (ancoragem nos ombros)
    G['near_sh'] = (S[0] + 2.0, S[1] + 2)
    G['far_sh'] = (S[0] - 2.5, S[1] + 2)
    return G


def draw_head(cv, name, P, G, seed):
    sp = SPEC[name]
    cx, cy = G['H']
    hr = sp['hair']
    # pescoço
    sx, sy = G['S']
    i = cv.newid()
    cap(cv, [(sx + 1, sy + 3), (cx - 1, cy + 8)], [5, 4.5], 'skin', i, base=0.38, seed=seed)
    # cabeça
    i = cv.newid()
    head = ell(cv, cx, cy, 11.6, 12.6, 'skin', i, base=0.48, tex=0.1, seed=seed + 1, dith=0.3, lamp=0.5)
    # orelha
    i = cv.newid()
    ell(cv, cx - 3.2, cy + 2.2, 2.6, 3.4, 'skin', i, base=0.25, tex=0.05, seed=seed + 2, dith=0.2)
    # nariz
    i = cv.newid()
    ell(cv, cx + 11.4, cy + 2.4, 2.4, 2.4, 'skin', i, base=0.5, tex=0.05, seed=seed + 3, dith=0.2)
    # rosto
    eye = P['eye']
    ex, ey = cx + 5.6, cy - 0.5
    lk = 0
    if eye == 'look':
        lk = P.get('look', 1) * 1.2
    ey += 1.0 if eye == 'down' else 0
    ex_i, ey_i = int(round(ex + lk)), int(round(ey))
    eyes = (XX > ex_i) & (XX < ex_i + 2.9) & (YY > ey_i - 1.6) & (YY < ey_i + 2.1)
    if P['blink']:
        eyes = (XX > ex_i) & (XX < ex_i + 3.9) & (YY > ey_i + 0.1) & (YY < ey_i + 1.1)
        cv.flat(eyes & head, 'skin', 0)
        cv.extra.append((eyes & head, OUTLINE))
    else:
        cv.extra.append((eyes & head, OUTLINE))
        sp_ = (XX > ex_i) & (XX < ex_i + 1.0) & (YY > ey_i - 1.6) & (YY < ey_i - 0.6)
        cv.extra.append((sp_ & head, WHITE))
    brow = (XX > ex_i - 1) & (XX < ex_i + 4) & (YY > ey_i - 3.6) & (YY < ey_i - 2.5)
    brow &= head
    cv.flat(brow, hr if hr != 'white' else 'white', 0)
    mouth = (XX > cx + 6.5) & (XX < cx + 9.6) & (YY > cy + 6.6) & (YY < cy + 7.6) & head
    cv.flat(mouth, 'skin', 0)
    cheek = (XX > cx + 3.5) & (XX < cx + 6.5) & (YY > cy + 3.5) & (YY < cy + 5.5) & head
    cv.flat(cheek, 'skin', 3)
    # cabelo
    if sp['hat'] != 'helmet':
        i = cv.newid()
        face = ((XX - (cx + 8.5)) / 9.2) ** 2 + ((YY - (cy + 4.2)) / 9.2) ** 2 < 1
        fringe = ((XX - (cx + 6.0)) / 9.0) ** 2 + ((YY - (cy - 1.0)) / 5.8) ** 2 < 1
        clipm = ~face & ~(fringe & (YY > cy - (4.0 if name == 'ocioso' else 5.5)))
        ell(cv, cx - 1.2, cy - 3.4, 12.9, 11.6, hr, i, base=0.55, tex=0.5, seed=seed + 5, dith=0.6, edge=0.05, clip=clipm & head)
        ell(cv, cx - 8.2, cy + 3.5, 5.2, 8.5, hr, i, base=0.4, tex=0.5, seed=seed + 6, dith=0.6, clip=head & (XX < cx - 4))
    # chapéus
    if sp['hat'] == 'straw':
        i = cv.newid()
        ell(cv, cx - 0.5, cy - 10.5, 10.5, 7.2, 'straw', i, base=0.52, tex=0.4, seed=seed + 7, dith=0.6)
        i = cv.newid()
        m = ell(cv, cx + 1.5, cy - 6.0, 19.5, 4.6, 'straw', i, base=0.5, tex=0.45, seed=seed + 8, dith=0.6, lamp=0.4)
        band = (YY > cy - 9.4) & (YY < cy - 7.0) & (np.abs(XX - cx) < 10.4) & ((YY < cy - 6.0))
        cv.flat(band & ell_mask(cx - 0.5, cy - 10.5, 10.5, 7.2), 'red', 2)
        weave = ((np.floor(XX / 2) + np.floor(YY / 2)) % 2 == 0)
        cv.adj(m & weave & (XX < cx + 12), -1)
    elif sp['hat'] == 'helmet':
        i = cv.newid()
        dome = ell(cv, cx - 0.5, cy - 4.5, 13.4, 11.6, 'grey', i, base=0.6, tex=0.3, seed=seed + 7, dith=0.5, clip=(YY < cy - 2.0), lamp=0.6)
        i = cv.newid()
        ell(cv, cx + 1.5, cy - 2.2, 15.0, 2.8, 'steel', i, base=0.5, tex=0.25, seed=seed + 8, dith=0.4)
        i = cv.newid()
        ell(cv, cx + 9.5, cy - 8.5, 3.6, 3.6, 'gold', i, base=0.6, tex=0.1, seed=seed + 9, dith=0.2, lamp=0.5)
        ridge = (np.abs(XX - (cx - 0.5)) < 1.2) & (YY < cy - 5) & dome
        cv.flat(ridge, 'steel', 3)
        # mechas de cabelo saindo do capacete
        i = cv.newid()
        ell(cv, cx - 9.5, cy + 0.5, 3.5, 4.5, 'hairb', i, base=0.5, tex=0.4, seed=seed + 11, dith=0.5)
    elif sp['hat'] == 'wizard':
        sway = P.get('hat_sway', 0.0)
        i = cv.newid()
        cap(cv, [(cx + 0.5, cy - 8), (cx - 3, cy - 21), (cx - 8 - sway, cy - 31), (cx - 15 - sway * 2, cy - 34 + sway * 0.5)],
            [10.5, 7.5, 4.2, 1.2], 'blue', i, base=0.5, tex=0.3, seed=seed + 7, dith=0.5, tube=0.8)
        i = cv.newid()
        ell(cv, cx + 1.0, cy - 7.0, 17.0, 4.4, 'blue', i, base=0.5, tex=0.3, seed=seed + 8, dith=0.5, lamp=0.45)
        bandm = (YY > cy - 9.2) & (YY < cy - 7.4) & (XX > cx - 9) & (XX < cx + 10)
        cv.flat(bandm & ell_mask(cx + 1.0, cy - 7.0, 17.0, 4.4), 'gold', 2)
        # estrela
        sx_, sy_ = int(round(cx - 1)), int(round(cy - 19))
        star = ((np.abs(XX - sx_ - 0.5) < 0.9) & (np.abs(YY - sy_ - 0.5) < 2.6)) | ((np.abs(YY - sy_ - 0.5) < 0.9) & (np.abs(XX - sx_ - 0.5) < 2.6))
        cv.flat(star & (cv.ramp >= 0), 'gold', 3)
    # barba
    if sp['beard']:
        bc = sp['beard']
        i = cv.newid()
        if name == 'sabio':
            drift = P.get('beard_sway', 0.0)
            m = cap(cv, [(cx + 6.0, cy + 9), (cx + 6.0, cy + 18), (cx + 7 + drift, cy + 29)], [7.2, 6.4, 1.6], bc, i, base=0.68, tex=0.35, seed=seed + 12, dith=0.5, tube=0.7)
            m2 = cap(cv, [(cx + 1.5, cy + 5), (cx + 2.5, cy + 15)], [4, 2.5], bc, i, base=0.6, tex=0.3, seed=seed + 13, dith=0.5)
            streak = ((np.floor((XX - cx) * 0.9) % 3) == 0) & ((YY - cy) > 12)
            cv.adj((m | m2) & streak, -1)
            # bigode
            i = cv.newid()
            cap(cv, [(cx + 7, cy + 5.2), (cx + 12.5, cy + 6.0)], [2.0, 1.4], bc, i, base=0.75, tex=0.2, seed=seed + 14)
        else:
            m = cap(cv, [(cx + 5.0, cy + 8.5), (cx + 6.5, cy + 13), (cx + 7.0, cy + 17)], [6.8, 5.4, 2.6], bc, i, base=0.6, tex=0.5, seed=seed + 12, dith=0.5, tube=0.7)
            i = cv.newid()
            cap(cv, [(cx + 7, cy + 5.0), (cx + 12, cy + 5.8)], [1.8, 1.3], bc, i, base=0.7, tex=0.2, seed=seed + 14)


def ell_mask(cx, cy, rx, ry):
    return ((XX - cx) / rx) ** 2 + ((YY - cy) / ry) ** 2 < 1


def draw_boot(cv, G, key, name, ident, seed):
    sp = SPEC[name]
    h, t = G[key + '_heel'], G[key + '_toe']
    cap(cv, [h, t], [3.6, 3.4], sp['boots'], ident, base=0.5, tex=0.22, seed=seed, dith=0.4, tube=0.9)
    # cano da bota
    ak = G[key + '_ank']
    cap(cv, [(ak[0] - 0.5, ak[1] - 4), (ak[0] - 0.5, ak[1] + 0.5)], [4.1, 4.0], sp['boots'], ident, base=0.6, tex=0.2, seed=seed + 1, dith=0.4)


def draw_leg(cv, G, key, name, seed):
    sp = SPEC[name]
    i = cv.newid()
    hip, kn, ak = G[key + '_hip'], G[key + '_knee'], G[key + '_ank']
    cap(cv, [hip, kn, (ak[0], ak[1] - 3)], [6.0, 5.0, 3.9], sp['pants'], i, base=0.5, tex=0.22, seed=seed, dith=0.5)
    i = cv.newid()
    draw_boot(cv, G, key, name, i, seed + 3)


def draw_arm(cv, name, P, G, key, spec_arm, seed, sleeve_long=False):
    sp = SPEC[name]
    sh = G[key + '_sh']
    if spec_arm[0] == 'fk':
        el, hand = fk(sh, spec_arm[1], spec_arm[2], L1, L2)
    else:
        el, hand = solve2(sh, spec_arm[1], L1, L2, elbow_pref)
    G[key + '_hand'] = hand
    G[key + '_elbow'] = el
    i = cv.newid()
    long_ = (name == 'sabio')
    cap(cv, [sh, el], [5.0, 4.3], sp['sleeve'], i, base=0.5, tex=0.22, seed=seed, dith=0.5)
    fr = sp['fore']
    rampf = fr
    i = cv.newid()
    if long_:
        cap(cv, [el, hand], [5.0, 5.6], 'blue', i, base=0.55, tex=0.22, seed=seed + 1, dith=0.5)
        i = cv.newid()
        cap(cv, [(hand[0] - (hand[0] - el[0]) * 0.08, hand[1] - (hand[1] - el[1]) * 0.08), hand], [4.6, 4.4], 'gold', i, base=0.4, tex=0.1, seed=seed + 4, dith=0.3)
    else:
        cap(cv, [el, hand], [4.0, 3.5], rampf, i, base=0.5, tex=0.2, seed=seed + 1, dith=0.5)
    i = cv.newid()
    ell(cv, hand[0] + (0.6 if not long_ else 0), hand[1] + 0.8, 3.5, 3.5, 'skin', i, base=0.5, tex=0.15, seed=seed + 2, dith=0.3)
    return hand


def draw_torso(cv, name, P, G, seed):
    sp = SPEC[name]
    px, py = P['P']
    S = G['S']
    i = cv.newid()
    top = (S[0] + 0.5, S[1] + 4.5)
    m = cap(cv, [top, (px, py + 2)], [10.8, 9.6], sp['shirt'], i, base=0.52, tex=0.22, seed=seed, dith=0.5, tube=0.85)
    cn = G['S']
    lean = P['lean']
    if name == 'lenhador':
        c, s = math.cos(lean), math.sin(lean)
        lx = (XX - px) * c - (YY - py) * s
        ly = (XX - px) * s + (YY - py) * c
        pat = ((np.floor((lx + 40) / 5) % 2) == 0) ^ ((np.floor((ly + 60) / 5) % 2) == 0)
        cv.adj(m & pat, -1)
        cv.adj(m & ((np.floor((lx + 40) / 5) % 2 == 0) & (np.floor((ly + 60) / 5) % 2 == 0)), -1)
        # cinto
        belt = m & (np.abs(ly + 1) < 2.2)
        cv.flat(belt, 'boots', 1)
        buckle = m & (np.abs(ly + 1) < 2.2) & (np.abs(lx - 5) < 2.0)
        cv.flat(buckle, 'gold', 2)
    elif name == 'fazendeiro':
        c, s = math.cos(lean), math.sin(lean)
        lx = (XX - px) * c - (YY - py) * s
        ly = (XX - px) * s + (YY - py) * c
        i2 = cv.newid()
        # peitilho do macacão
        bib = (ly < 6) & (ly > -17) & (lx > -1) & (lx < 11)
        m2 = m & bib
        cv.paint(m2, 'blue', 0.5 + 0.25 * (-lx + 5) / 8 + 0.2 * (-ly - 5) / 14, bay(lx + 40, ly + 40) * 0.4, i2)
        pocket = m & (lx > 3) & (lx < 9) & (ly > -9) & (ly < -3)
        cv.adj(pocket, -1)
        cv.flat(m & (np.abs(lx - 6) < 1.0) & (ly > -8.5) & (ly < -7.5), 'gold', 2)
        # alças
        strap = m & (lx > 0.5) & (lx < 3.6) & (ly < -17)
        cv.flat(strap & (ly > -27), 'blue', 2)
        cv.flat(m & (lx > -4) & (lx < -1) & (ly < -14) & (ly > -27), 'blue', 1)
        cv.flat(m & (np.abs(lx - 2) < 1.5) & (ly > -26) & (ly < -24), 'gold', 2)
    elif name == 'ferreiro':
        c, s = math.cos(lean), math.sin(lean)
        lx = (XX - px) * c - (YY - py) * s
        ly = (XX - px) * s + (YY - py) * c
        i2 = cv.newid()
        apron = m & (lx > -4.5) & (ly > -20)
        ap = poly(cv, [(px - 3 + (S[0] - px) * 0.4 + 0, S[1] + 4), (px + 10.5, S[1] + 6), (px + 11 + 0.2 * lean * 20, py + 18), (px - 5, py + 18)],
                  'brown', i2, base=0.55, gx=0.2, gy=0.15, tex=0.25, seed=seed + 9)
        cv.flat(m & (np.abs(lx + 1) < 6) & False, 'brown', 1)
        # alça no pescoço
        cap(cv, [(S[0] + 4.5, S[1] + 3), (px + 8, S[1] + 9)], [1.6, 1.6], 'brown', i2, base=0.35, seed=seed + 10)
        cv.flat(ap & (np.abs(XX - (px + 3)) < 1.0) & (YY > py - 7) & (YY < py - 3), 'brown', 3)
    elif name == 'mineiro':
        c, s = math.cos(lean), math.sin(lean)
        lx = (XX - px) * c - (YY - py) * s
        ly = (XX - px) * s + (YY - py) * c
        cv.flat(m & (np.abs(ly + 1) < 2.2), 'boots', 1)
        cv.flat(m & (np.abs(ly + 1) < 2.2) & (np.abs(lx - 5) < 2.0), 'gold', 2)
        cv.flat(m & (np.abs(lx - 1) < 1.1) & (ly < -3) & (ly > -22), 'gold', 2)
        cv.flat(m & (np.abs(lx + 6) < 1.1) & (ly < -3) & (ly > -22), 'gold', 1)
    elif name == 'ocioso':
        c, s = math.cos(lean), math.sin(lean)
        lx = (XX - px) * c - (YY - py) * s
        ly = (XX - px) * s + (YY - py) * c
        belt = m & (np.abs(ly + 2) < 2.0)
        cv.flat(belt, 'brown', 1)
        cv.flat(m & (np.abs(ly + 2) < 2.0) & (np.abs(lx - 5) < 1.6), 'gold', 2)
        # decote
        cv.flat(m & (lx > 3) & (ly < -20) & (ly > -26) & (lx < 9), 'beige', 0)
        cv.adj(m & (np.abs(lx - 1) < 0.7) & (ly < -6) & (ly > -20), -1)
    elif name == 'sabio':
        c, s = math.cos(lean), math.sin(lean)
        lx = (XX - px) * c - (YY - py) * s
        ly = (XX - px) * s + (YY - py) * c
        sash = m & (np.abs(ly + 3) < 2.6)
        cv.flat(sash, 'gold', 2)
        cv.adj(sash & (np.abs(lx + 2) < 1.0), -1)
        cv.adj(m & (np.abs(lx - 3) < 0.7) & (ly < -6) & (ly > -22), -1)
    return m


def draw_skirt(cv, name, P, G, seed):
    px, py = P['P']
    lean = P['lean']
    if name == 'sabio':
        i = cv.newid()
        nl = G['near_leg'] if 'near_leg' in G else None
        hl = 112 - max(0, (121 - G['near_ank'][1] - ANK_G)) * 0.5
        hr_ = 112 - max(0, (121 - G['far_ank'][1] - ANK_G)) * 0.5
        mid = 112.5
        pts = [(px - 10.5, py - 2), (px + 11.5, py - 2),
               (px + 17 + G['near_ank'][0] * 0 + (G['near_ank'][0] - px) * 0.35, hl + 1),
               (px + 8, mid + 1.5), (px, 113.2), (px - 8, mid + 1.0),
               (px - 16 + (G['far_ank'][0] - px) * 0.35, hr_ + 0.5)]
        poly(cv, pts, 'blue', i, base=0.5, gx=0.3, gy=0.05, tex=0.3, seed=seed + 20)
        m = pmask(pts)
        folds = ((np.floor((XX - px + 2 * math.sin(lean)) / 5.0) % 2) == 0)
        cv.adj(m & folds & (YY > py + 6), -1)
        hem = m & (YY > mid - 1.5)
        cv.flat(hem, 'gold', 1)
        cv.adj(hem & (np.floor(XX / 2) % 2 == 0), 1)
    elif name == 'ocioso':
        i = cv.newid()
        hl = py + 14 + (G['near_ank'][1] < 115) * -1
        pts = [(px - 10, py - 3), (px + 11, py - 3), (px + 13, hl + 1.5), (px + 4, hl + 3), (px - 4, hl + 1.0), (px - 12, hl + 2)]
        poly(cv, pts, 'beige', i, base=0.5, gx=0.3, gy=0.1, tex=0.3, seed=seed + 20)
        m = pmask(pts)
        cv.flat(m & (YY > hl - 1.2), 'beige', 0)
        cv.adj(m & (np.abs(XX - (px + 2)) < 0.7) & (YY > py + 6), -1)
    elif name == 'lenhador' or name == 'mineiro':
        pass


def draw_tool(cv, name, P, G, g, al, seed):
    kind = SPEC[name]['tool']
    d = (math.cos(al), math.sin(al))
    v = (-d[1], d[0])
    L = TOOL_L.get(kind, 36)

    def tp(u, w):
        return (g[0] + d[0] * u + v[0] * w, g[1] + d[1] * u + v[1] * w)
    tip = g
    i = cv.newid()
    if kind in ('axe', 'pick', 'hoe', 'hammer'):
        cap(cv, [tp(-7, 0), tp(L, 0)], [2.3, 2.1], 'wood', i, base=0.5, tex=0.25, seed=seed, dith=0.4)
        i = cv.newid()
        if kind == 'axe':
            poly(cv, [tp(L - 8, -3.6), tp(L + 1.5, -3.6), tp(L + 1.5, 3), tp(L - 8, 3)], 'steel', i, base=0.45, gx=0.3, gy=0.3, seed=seed + 1, tex=0.1)
            i = cv.newid()
            poly(cv, [tp(L - 8, 3), tp(L + 1.5, 3), tp(L + 5, 12.5), tp(L - 12, 12.5)], 'steel', i, base=0.55, gx=0.35, gy=0.1, seed=seed + 2, tex=0.1)
            edge = pmask([tp(L - 12, 11.6), tp(L + 5, 11.6), tp(L + 5, 12.8), tp(L - 12, 12.8)])
            cv.flat(edge, 'steel', 4)
            tip = tp(L - 3, 12)
        elif kind == 'pick':
            pts_, hws = [], []
            for k in range(9):
                w = -16 + 4 * k
                pts_.append(tp(L + 3.0 - 0.022 * w * w, w))
                hws.append(max(0.9, 3.0 - abs(w) * 0.13))
            cap(cv, pts_, hws, 'steel', i, base=0.55, tex=0.15, seed=seed + 1, dith=0.4)
            tip = pts_[-1]
            cap(cv, [tp(L - 1, -2.5), tp(L - 1, 2.5)], [3.2, 3.2], 'steel', cv.newid(), base=0.4, tex=0.1, seed=seed + 2)
        elif kind == 'hoe':
            cap(cv, [tp(L - 2, 0), tp(L + 2, 3.5)], [1.6, 1.6], 'steel', i, base=0.5, tex=0.1, seed=seed + 1)
            i = cv.newid()
            poly(cv, [tp(L - 2, 3), tp(L + 5, 3), tp(L + 6, 14), tp(L - 3, 14)], 'steel', i, base=0.55, gx=0.3, gy=0.1, seed=seed + 2, tex=0.1)
            cv.flat(pmask([tp(L - 3, 13), tp(L + 6, 13), tp(L + 6, 14.5), tp(L - 3, 14.5)]), 'steel', 4)
            tip = tp(L + 2, 14)
        elif kind == 'hammer':
            poly(cv, [tp(L - 4, -7.2), tp(L + 5, -7.2), tp(L + 5, 7.2), tp(L - 4, 7.2)], 'steel', i, base=0.5, gx=0.3, gy=0.3, seed=seed + 1, tex=0.1)
            cv.flat(pmask([tp(L + 3.5, -7.2), tp(L + 5, -7.2), tp(L + 5, 7.2), tp(L + 3.5, 7.2)]), 'steel', 4)
            tip = tp(L + 5, 0)
    return tip, d, v


def draw_book(cv, name, P, G, seed, hand_n, i_):
    """livro do sábio, apoiado no braço próximo, aberto à frente do peito."""
    hx_, hy_ = hand_n
    ang = math.radians(-16)
    c, s = math.cos(ang), math.sin(ang)

    def bp(u, w):
        return (hx_ + 6 + u * c - w * s, hy_ - 5 + u * s + w * c)
    i = cv.newid()
    poly(cv, [bp(-10, -7.5), bp(10, -7.5), bp(10, 7.5), bp(-10, 7.5)], 'red', i, base=0.5, gx=0.25, gy=0.2, seed=seed, tex=0.15)
    i = cv.newid()
    poly(cv, [bp(-9, -6.6), bp(9, -6.6), bp(9, 6.2), bp(-9, 6.2)], 'cream', i, base=0.7, gx=0.15, gy=0.1, seed=seed + 1, tex=0.1)
    # linhas de texto
    for k in range(4):
        y0 = -4.4 + 3.0 * k
        ln = pmask([bp(-7.5, y0), bp(-1.5, y0), bp(-1.5, y0 + 0.9), bp(-7.5, y0 + 0.9)])
        cv.flat(ln, 'brown', 1)
        ln = pmask([bp(1.5, y0), bp(7.5, y0), bp(7.5, y0 + 0.9), bp(1.5, y0 + 0.9)])
        cv.flat(ln, 'brown', 1)
    cv.flat(pmask([bp(-0.6, -6.6), bp(0.6, -6.6), bp(0.6, 6.2), bp(-0.6, 6.2)]), 'cream', 0)
    cv.flat(pmask([bp(-10, 6.6), bp(10, 6.6), bp(10, 7.8), bp(-10, 7.8)]), 'gold', 1)
    return bp


def draw_quill(cv, g, ang, seed):
    d = (math.cos(ang), math.sin(ang))
    i = cv.newid()
    tipp = (g[0] + d[0] * 13, g[1] + d[1] * 13)
    cap(cv, [(g[0] - d[0] * 2, g[1] - d[1] * 2), tipp], [0.9, 0.7], 'cream', i, base=0.6, tex=0.05, seed=seed)
    cap(cv, [(g[0] - d[0] * 3, g[1] - d[1] * 3), (g[0] - d[0] * 12, g[1] - d[1] * 12 - 6), (g[0] - d[0] * 15, g[1] - d[1] * 15 - 11)], [1.2, 3.0, 0.6], 'white', i, base=0.7, tex=0.2, seed=seed + 1)
    return tipp


def draw_anvil(cv, ax, ident):
    # base, cintura, mesa e bico
    poly(cv, [(ax - 12, 121), (ax + 12, 121), (ax + 10, 113), (ax - 10, 113)], 'steel', ident, base=0.3, gx=0.3, gy=0.2, tex=0.12, seed=91)
    poly(cv, [(ax - 8, 113), (ax + 8, 113), (ax + 6, 105), (ax - 6, 105)], 'steel', ident, base=0.32, gx=0.3, gy=0.2, tex=0.12, seed=92)
    poly(cv, [(ax - 16, 105), (ax + 12, 105), (ax + 20, 99), (ax + 12, 96), (ax - 15, 96)], 'steel', ident, base=0.5, gx=0.35, gy=0.35, tex=0.12, seed=93)
    cv.flat(pmask([(ax - 15, 96), (ax + 12, 96), (ax + 13, 97.4), (ax - 15, 97.4)]), 'steel', 4)


def draw_char(name, P, seed=7):
    sp = SPEC[name]
    cv = Cv()
    cv.maxlvl = {'blue': 3, 'steel': 3, 'white': 2, 'straw': 2} if name == 'fazendeiro' else {}
    G = skeleton(name, P)
    dy = G['dy']

    # desloca tudo para os pés caírem em GROUND: ajusta P e alvos
    def shifted(pose):
        q = dict(pose)
        px, py = q['P']
        q['P'] = (px, py + dy)
        for k in ('near_leg', 'far_leg'):
            a, b, c = q[k]
            q[k] = (a, b + dy, c)
        return q
    P = shifted(P)
    G = skeleton(name, P)
    i_ = P.get('i', 0)
    # pose do braço ----------------------------------------------------------
    near_arm, far_arm = P.get('near_arm'), P.get('far_arm')
    tool = P.get('tool')
    S = G['S']
    tool_draw = None
    anvil = name == 'ferreiro' and not P['walk']
    if anvil:
        draw_anvil(cv, ANVIL_X, cv.newid())
        # barra aquecida sobre a bigorna (esquerda presa pela mão distante)
        bar_y = 94.0
    if not P['walk'] and tool in ('axe', 'pick', 'hoe', 'hammer'):
        gx_, gy_ = P['grip']
        g = (S[0] + gx_, S[1] + gy_)
        al = P['al']
        d = (math.cos(al), math.sin(al))
        if P['hold'] == 'two':
            near_arm = ('ik', (g[0] + d[0] * 8, g[1] + d[1] * 8))
            far_arm = ('ik', g)
        else:
            near_arm = ('ik', g)
            far_arm = ('ik', (ANVIL_X - 20, bar_y + 1.5))
        P['_g'] = g
    elif P['walk'] and tool in ('axe', 'pick', 'hoe'):
        bobv = math.sin(4 * math.pi * i_ / NF) if False else 0
        gx_, gy_ = {'axe': (10, 13), 'pick': (9, 14), 'hoe': (8, 12)}[tool]
        gy_ += 0.8 * math.sin(2 * math.pi * 2 * (P.get('ph', 0)))
        P['_g'] = (S[0] + gx_, S[1] + gy_)
        P['al'] = math.radians({'axe': -62, 'pick': -68, 'hoe': -72}[tool])
        near_arm = ('ik', P['_g'])
    elif P['walk'] and tool == 'hammer':
        pass
    elif tool == 'book':
        # livro no peito
        if P['walk']:
            P['_bh'] = (S[0] + 9, S[1] + 15)
            near_arm = ('ik', P['_bh'])
        else:
            P['_bh'] = (S[0] + 9, S[1] + 15 + P['head'][1] * 0.3)
            near_arm = ('ik', P['_bh'])
            i = P['i']
            # mão livre: escreve com a pena / vira a página
            wx = 14 + 5 * math.sin(2 * math.pi * i * 2 / NF)
            wy = 10 + 3.5 * math.cos(2 * math.pi * i * 2 / NF)
            if i in (4, 5, 6):
                wx, wy = 12, 3 - (i - 4)
            far_arm = ('ik', (S[0] + wx, S[1] + wy))
    elif name == 'ocioso' and not P['walk']:
        i = P['i']
        t = 2 * math.pi * i / NF
        near_arm = ('fk', 0.12 + 0.1 * math.sin(t), 0.35 + 0.1 * math.sin(t))
        if i in (6, 7, 8, 9):
            k = {6: 0.4, 7: 1.0, 8: 1.0, 9: 0.4}[i]
            hx_, hy_ = G['H']
            tgt = (lerp(S[0] - 4, hx_ - 2, k), lerp(S[1] + 24, hy_ - 6 + (1.5 * math.sin(i * 3.1) if i in (7, 8) else 0), k))
            far_arm = ('ik', tgt)
        else:
            far_arm = ('fk', -0.15 - 0.1 * math.sin(t), -0.05 - 0.1 * math.sin(t))
    if P['walk'] and name == 'ferreiro':
        pass
    # ---------------------------------------------------------------- ordem de desenho
    # braço distante
    far_hand = draw_arm(cv, name, P, G, 'far', far_arm, seed + 1)
    draw_leg(cv, G, 'far', name, seed + 10)
    draw_torso(cv, name, P, G, seed + 20)
    draw_leg(cv, G, 'near', name, seed + 30)
    draw_skirt(cv, name, P, G, seed + 40)
    if anvil:
        # barra incandescente + tenaz sobre a bigorna
        hand = G['far_hand']
        i = cv.newid()
        cap(cv, [(hand[0] - 2, bar_y + 1), (ANVIL_X + 10, bar_y + 1)], [1.7, 1.5], 'fire', i, base=0.55, tex=0.25, seed=seed + 55, dith=0.5, lamp=0.3)
        cap(cv, [(ANVIL_X + 6, bar_y + 1), (ANVIL_X + 10, bar_y + 1)], [1.7, 1.5], 'fire', i, base=0.8, tex=0.05, seed=seed + 56, dith=0.2, lamp=0.2)
    draw_head(cv, name, P, G, seed + 50)
    tip = None
    if '_g' in P:
        tip, d, v = draw_tool(cv, name, P, G, P['_g'], P['al'], seed + 60)
    elif P['walk'] and tool == 'hammer':
        pass
    if tool == 'book':
        # mão de apoio sob o livro
        bh = P['_bh']
        bp = draw_book(cv, name, P, G, seed + 70, bh, i_)
        # pena na mão livre (escrita)
        if not P['walk'] and far_arm[0] == 'ik':
            pass
    near_hand = draw_arm(cv, name, P, G, 'near', near_arm, seed + 80)
    if name == 'ferreiro' and P['walk']:
        # martelo pendurado na mão próxima
        fa = math.atan2(near_hand[1] - G['near_elbow'][1], near_hand[0] - G['near_elbow'][0])
        al = fa - math.radians(80)
        draw_tool(cv, name, P, G, near_hand, al, seed + 60)
        # redesenha mão sobre o cabo
        i = cv.newid()
        ell(cv, near_hand[0] + 0.6, near_hand[1] + 0.8, 3.5, 3.5, 'skin', i, base=0.5, tex=0.15, seed=seed + 2, dith=0.3)
    if tool == 'book' and not P['walk']:
        # pena na mão livre
        fh = G['far_hand']
        wr = 0.3 + 0.35 * math.sin(2 * math.pi * i_ * 2 / NF)
        draw_quill(cv, fh, math.radians(-20) + wr, seed + 90)
        i = cv.newid()
        ell(cv, fh[0] + 0.6, fh[1] + 0.8, 3.5, 3.5, 'skin', i, base=0.5, tex=0.15, seed=seed + 2, dith=0.3)
        # faíscas mágicas
        for k, (ox, oy) in enumerate([(24, -30), (30, -12), (18, -4)]):
            ph = (i_ + 4 * k) % 12
            if ph in (0, 1, 2, 3):
                cx_ = int(round(G['S'][0] + ox - ph * 0.8)); cy_ = int(round(G['S'][1] + oy - ph * 1.4))
                a = (np.abs(XX - cx_ - 0.5) < 0.6) & (np.abs(YY - cy_ - 0.5) < (2.6 if ph in (1, 2) else 1.6))
                b = (np.abs(YY - cy_ - 0.5) < 0.6) & (np.abs(XX - cx_ - 0.5) < (2.6 if ph in (1, 2) else 1.6))
                cv.extra.append((a | b, hx('#ffe27a')))
    # partículas de impacto
    if not P['walk'] and P.get('impact') and tip is not None and name != 'ferreiro':
        i = P['i']
        k = 0 if i == 7 else 1
        cols = {'lenhador': 'wood', 'mineiro': 'fire', 'fazendeiro': 'brown'}[name]
        offs = [(-5, -9), (7, -12), (11, -4), (-9, -3), (3, -16), (14, -10)] if k == 0 else [(-8, -14), (10, -18), (16, -8), (-13, -6), (4, -22)]
        for j, (ox, oy) in enumerate(offs):
            x0, y0 = int(round(tip[0] + ox)), int(round(tip[1] + oy))
            sz = 2 if (j + k) % 2 == 0 else 1
            mk = (XX > x0) & (XX < x0 + sz) & (YY > y0) & (YY < y0 + sz)
            lvl = 3 if cols != 'brown' else 2
            col = RAMPS[cols][min(lvl, len(RAMPS[cols]) - 1)] if j % 2 == 0 else RAMPS[cols][min(2, len(RAMPS[cols]) - 1)]
            if cols == 'fire':
                col = RAMPS['fire'][2 if j % 2 else 3]
            cv.extra.append((mk, col))
    if anvil and P.get('impact'):
        offs = [(-8, -4), (6, -8), (12, -2), (-2, -13), (15, -9), (-12, -9), (9, -15)]
        for j, (ox, oy) in enumerate(offs):
            x0, y0 = int(round(ANVIL_X - 4 + ox)), int(round(bar_y - 2 + oy))
            mk = (XX > x0) & (XX < x0 + (2 if j % 2 == 0 else 1)) & (YY > y0) & (YY < y0 + (2 if j % 2 == 0 else 1))
            cv.extra.append((mk, RAMPS['fire'][[1, 2, 3, 2, 1, 3, 2][j]]))
    if anvil and i_ == 8:
        for j, (ox, oy) in enumerate([(-6, -8), (10, -12), (14, -5)]):
            x0, y0 = int(round(ANVIL_X + ox)), int(round(bar_y + oy))
            mk = (XX > x0) & (XX < x0 + 1) & (YY > y0) & (YY < y0 + 1)
            cv.extra.append((mk, RAMPS['fire'][1 + j % 2]))
    img = cv.finish()
    return img


def pose(name, anim, i):
    if anim == 'andar':
        P = poses_walk(name, i)
        P['ph'] = i / NF
        P['i'] = i
        return P
    P = pose_work(name, i)
    return P


def bottom_row(img):
    a = img[:, :, 3] > 0
    ys = np.where(a.any(axis=1))[0]
    return int(ys.max())


def render_all(names):
    os.makedirs(OUT, exist_ok=True)
    frames = {}
    for name in names:
        for anim in ('andar', 'trabalhar'):
            fr = []
            for i in range(NF):
                img = draw_char(name, pose(name, anim, i))
                fr.append(img)
            frames[(name, anim)] = fr
    # alinha a linha base: o último pixel opaco (contorno) fica em GROUND
    for k, fr in frames.items():
        for i, img in enumerate(fr):
            b = bottom_row(img)
            tgt = int(GROUND)
            if b != tgt:
                img = np.roll(img, tgt - b, axis=0)
                fr[i] = img
            Image.fromarray(fr[i], 'RGBA').save(os.path.join(OUT, f'{k[0]}_{k[1]}_{i + 1:02d}.png'))
    return frames


def sheet(frames, names):
    sc = 1
    cw = 128
    cols = NF
    rows = len(names) * 2
    s = Image.new('RGBA', (cols * cw, rows * cw), (70, 98, 74, 255))
    r = 0
    for name in names:
        for anim in ('andar', 'trabalhar'):
            for i, img in enumerate(frames[(name, anim)]):
                s.alpha_composite(Image.fromarray(img, 'RGBA'), (i * cw, r * cw))
            r += 1
    s = s.resize((s.width * 2, s.height * 2), Image.NEAREST)
    s.save(os.path.join(OUT, '_folha_contato.png'))


if __name__ == '__main__':
    allnames = ['fazendeiro', 'ferreiro', 'lenhador', 'mineiro', 'ocioso', 'sabio']
    names = [a for a in sys.argv[1:] if a in allnames] or allnames
    fr = render_all(names)
    sheet(fr, names)
    for k, v in fr.items():
        cols = set()
        for img in v:
            m = img[:, :, 3] > 0
            cols |= set(map(tuple, img[m][:, :3]))
        md = np.mean([np.abs(v[i].astype(int) - v[(i + 1) % NF].astype(int)).mean() for i in range(NF)])
        print(k, 'cores', len(cols), 'mov', round(float(md), 2))
