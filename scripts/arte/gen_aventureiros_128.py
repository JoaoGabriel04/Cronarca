#!/usr/bin/env python3
"""Gerador procedural dos AVENTUREIROS 128x128 (4 classes + Ecos), para o Godot.

Uso:  python3 -I scripts/arte/gen_aventureiros_128.py [classe ...]
Saída: arte/godot/aventureiros/<classe>_<anim>_<NN>.png e <classe>_eco_<anim>_<NN>.png
       (anim = andar | atacar, NN = 01..12) + _folha_contato.png (2x, só conferência).

Método: esqueleto 2D (quadril, ombros, joelhos por IK de 2 ossos), cada parte do corpo
é uma primitiva (cápsula, elipse, polígono) avaliada por pixel com sombreamento de
"esfera varrida" (luz de cima à esquerda) e quantizada em rampas de tons. Contorno
escuro de 1 px, sombra de separação entre peças. Alpha só 0/255, sem antialiasing.
Andar = ciclo de caminhada real (contato, apoio, impulso, balanço). Atacar = quadros-chave
(antecipação, golpe, recuperação) interpolados. Ecos = mesma silhueta, tons remapeados
por luminância para uma rampa azul fantasma + olhos acesos + fiapos de névoa.
Direção única (direita); o Godot espelha com flip_h. 4 direções ficam para depois.
Determinístico (sem aleatório sem semente).
"""
import math, os, sys, hashlib
import numpy as np
from PIL import Image, ImageDraw

W = H = 128
NF = 12
X0 = 62            # eixo dos pés (centro do corpo)
SOLE = 120         # última linha de preenchimento das solas (contorno vai a 121)
HIP_Y = 76
OUT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'arte', 'godot', 'aventureiros'))


def hx(s):
    s = s.lstrip('#')
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


RAMPS = {k: [hx(c) for c in v] for k, v in {
    'pele':     ['#8a5436', '#b87a4e', '#dca070', '#f6c998'],
    'cabelo':   ['#2e1a10', '#4e2f1a', '#7a4a28'],
    'verde':    ['#173a22', '#245a2e', '#34793a', '#4e9a46', '#7cbd5a'],
    'couro':    ['#2a170d', '#43261a', '#6a4128', '#946238'],
    'bota':     ['#1e110a', '#33200f', '#4d3018'],
    'aco':      ['#1f2638', '#3a4660', '#65748f', '#97a6c0', '#dfe8f5'],
    'madeira':  ['#3a2212', '#5e3a1e', '#8a5c30'],
    'laranja':  ['#6b2a10', '#a8461a', '#d8742a', '#f0a444'],
    'verm':     ['#4a0f1c', '#7e1a2a', '#b02e36', '#d8554a'],
    'ouro':     ['#6b4a10', '#a87a1c', '#dcaa2e', '#f8dc6a'],
    'azul':     ['#141f4a', '#1f3478', '#2f50a8', '#4a76d0', '#7aa4ee'],
    'cristal':  ['#0e5a78', '#1a8aa8', '#38c0d8', '#8aeaf4', '#e4fcff'],
    'cinza':    ['#6a6e80', '#9a9eae', '#c8ccd8', '#eceef4'],
    'olho':     ['#17121a'],
    'branco':   ['#f2eee6'],
}.items()}
RAMPS['azul'] = [hx(c) for c in ['#141f4a', '#1f3478', '#2f50a8', '#4a76d0', '#7aa4ee']]
OUTLINE = hx('#120d12')
GHOST = [hx(c) for c in ['#0f1d44', '#1b3370', '#2e56a8', '#4d82d6', '#80b4ee', '#b6defa', '#e8f9ff']]
GHOST_OUT = hx('#081535')
GHOST_EYE = hx('#f4ffff')
GHOST_WISP = [hx('#4d82d6'), hx('#80b4ee'), hx('#b6defa')]

LX, LY, LZ = -0.55, -0.62, 0.56
_n = math.sqrt(LX * LX + LY * LY + LZ * LZ)
LX, LY, LZ = LX / _n, LY / _n, LZ / _n

YY, XX = np.mgrid[0:H, 0:W].astype(np.float64)
XX += 0.5
YY += 0.5
BAYER = (np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]) + 0.5) / 16 - 0.5
NAMES = list(RAMPS.keys())


# ------------------------------------------------------------------ tela
class Canvas:
    def __init__(self):
        self.ramp = np.full((H, W), -1, np.int16)
        self.lvl = np.zeros((H, W), np.int16)
        self.id = np.full((H, W), -1, np.int32)
        self.cur = 0

    def newid(self):
        self.cur += 1
        return self.cur

    def paint(self, mask, ramp, v, ident=None, dith=0.0, dark=0.0):
        ident = self.newid() if ident is None else ident
        n = len(RAMPS[ramp])
        d = BAYER[(YY.astype(np.int64)) & 3, (XX.astype(np.int64)) & 3] * dith
        lv = np.floor((v - dark) * n + d).astype(np.int64)
        lv = np.clip(lv, 0, n - 1)
        lv = np.broadcast_to(lv, (H, W))
        self.ramp[mask] = NAMES.index(ramp)
        self.lvl[mask] = lv[mask]
        self.id[mask] = ident
        return ident

    def finish(self):
        op = self.ramp >= 0
        idm = self.id

        def sh(a, dy, dx):
            r = np.full_like(a, -1)
            ys = slice(max(dy, 0), H + min(dy, 0)); yd = slice(max(-dy, 0), H + min(-dy, 0))
            xs = slice(max(dx, 0), W + min(dx, 0)); xd = slice(max(-dx, 0), W + min(-dx, 0))
            r[ys, xs] = a[yd, xd]
            return r
        up, lf = sh(idm, 1, 0), sh(idm, 0, 1)
        d1 = ((up > idm) | (lf > idm)) & op
        lvl = np.maximum(self.lvl.astype(np.int64) - d1.astype(np.int64), 0)
        img = np.zeros((H, W, 4), np.uint8)
        for ri, nm in enumerate(NAMES):
            m = self.ramp == ri
            if m.any():
                pal = np.array(RAMPS[nm], np.uint8)
                img[m, :3] = pal[np.minimum(lvl[m], len(pal) - 1)]
        img[op, 3] = 255
        o = np.zeros_like(op)
        o[1:, :] |= op[:-1, :]; o[:-1, :] |= op[1:, :]; o[:, 1:] |= op[:, :-1]; o[:, :-1] |= op[:, 1:]
        o &= ~op
        img[o, :3] = OUTLINE
        img[o, 3] = 255
        eye = self.ramp == NAMES.index('olho')
        return img, o, eye


def pil_mask(fn):
    im = Image.new('L', (W, H), 0)
    fn(ImageDraw.Draw(im))
    return np.array(im) > 0


def capsule(c, p0, p1, r0, r1, ramp, ident=None, dark=0.0, amp=0.55, dith=0.2, clip=None, base=0.4):
    ax, ay = p0; bx, by = p1
    dx, dy = bx - ax, by - ay
    L2 = max(dx * dx + dy * dy, 1e-6)
    t = np.clip(((XX - ax) * dx + (YY - ay) * dy) / L2, 0, 1)
    qx, qy = XX - (ax + t * dx), YY - (ay + t * dy)
    r = r0 + (r1 - r0) * t
    dist = np.hypot(qx, qy)
    mask = dist < r
    if clip is not None:
        mask &= clip
    if not mask.any():
        return mask
    nx, ny = qx / r, qy / r
    nz = np.sqrt(np.clip(1 - nx * nx - ny * ny, 0, 1))
    lit = nx * LX + ny * LY + nz * LZ
    c.paint(mask, ramp, base + amp * lit, ident, dith, dark)
    return mask


def ellipse(c, cx, cy, rx, ry, ramp, rot=0.0, ident=None, dark=0.0, amp=0.55, dith=0.2, clip=None, base=0.4):
    a = math.radians(rot)
    ca, sa = math.cos(a), math.sin(a)
    px, py = XX - cx, YY - cy
    lx = (px * ca + py * sa) / rx
    ly = (-px * sa + py * ca) / ry
    rr = lx * lx + ly * ly
    mask = rr < 1
    if clip is not None:
        mask &= clip
    if not mask.any():
        return mask
    nz = np.sqrt(np.clip(1 - rr, 0, 1))
    nx = lx * ca - ly * sa
    ny = lx * sa + ly * ca
    lit = nx * LX + ny * LY + nz * LZ
    c.paint(mask, ramp, base + amp * lit, ident, dith, dark)
    return mask


def shift(m, dy, dx):
    r = np.zeros_like(m)
    ys = slice(max(dy, 0), H + min(dy, 0)); yd = slice(max(-dy, 0), H + min(-dy, 0))
    xs = slice(max(dx, 0), W + min(dx, 0)); xd = slice(max(-dx, 0), W + min(-dx, 0))
    r[ys, xs] = m[yd, xd]
    return r


def poly(c, pts, ramp, ident=None, base=0.42, dark=0.0, grad=0.35, bevel=0.2, dith=0.0, clip=None):
    mask = pil_mask(lambda d: d.polygon([(float(x), float(y)) for x, y in pts], fill=255))
    if clip is not None:
        mask &= clip
    if not mask.any():
        return mask
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    ext = max(max(xs) - min(xs), max(ys) - min(ys), 4) / 2
    v = base + grad * ((XX - cx) * LX + (YY - cy) * LY) / ext
    topl = mask & (~shift(mask, 1, 0) | ~shift(mask, 0, 1))
    botr = mask & (~shift(mask, -1, 0) | ~shift(mask, 0, -1))
    v = v + bevel * topl - bevel * botr * (~topl)
    c.paint(mask, ramp, v, ident, dith, dark)
    return mask


def flat(c, mask, ramp, lvl, ident):
    n = len(RAMPS[ramp])
    c.paint(mask, ramp, (min(lvl, n - 1) + 0.5) / n, ident)


def pline(pts, w=1):
    return pil_mask(lambda d: d.line([(float(x), float(y)) for x, y in pts], fill=255, width=w))


def ring(cx, cy, rx, ry, th):
    nx, ny = (XX - cx) / rx, (YY - cy) / ry
    rr = np.sqrt(nx * nx + ny * ny)
    return (rr < 1) & (rr > 1 - th / min(rx, ry))


def dotmask(pts):
    m = np.zeros((H, W), bool)
    for x, y in pts:
        xi, yi = int(math.floor(x)), int(math.floor(y))
        if 0 <= xi < W and 0 <= yi < H:
            m[yi, xi] = True
    return m


def xform(org, ang):
    a = math.radians(ang)
    ca, sa = math.cos(a), math.sin(a)
    return lambda p: (org[0] + p[0] * ca - p[1] * sa, org[1] + p[0] * sa + p[1] * ca)


def ik2(a, t, l1, l2, bend):
    dx, dy = t[0] - a[0], t[1] - a[1]
    d = math.hypot(dx, dy)
    d = min(max(d, abs(l1 - l2) + 0.05), l1 + l2 - 0.05)
    base = math.atan2(dy, dx)
    A = math.acos(max(-1, min(1, (l1 * l1 + d * d - l2 * l2) / (2 * l1 * d))))
    ang = base + bend * A
    j = (a[0] + l1 * math.cos(ang), a[1] + l1 * math.sin(ang))
    e = (a[0] + d * math.cos(base), a[1] + d * math.sin(base))
    return j, e


def lerp(a, b, t):
    return a + (b - a) * t


def smooth(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def track(keys, i):
    """keys: [(frame, valor|tupla)], frames crescentes; interpolação suave."""
    if i <= keys[0][0]:
        return keys[0][1]
    for (f0, v0), (f1, v1) in zip(keys, keys[1:]):
        if f0 <= i <= f1:
            s = smooth((i - f0) / (f1 - f0))
            if isinstance(v0, tuple):
                return tuple(lerp(a, b, s) for a, b in zip(v0, v1))
            return lerp(v0, v1, s)
    return keys[-1][1]


# ------------------------------------------------------------------ pose
FOOT = [(-5, -3), (2, -3), (8, 1), (11, 4), (11, 6), (-6, 6), (-6, 0)]


def foot_pts(ankle, ang):
    f = xform(ankle, ang)
    return [f(p) for p in FOOT]


def foot_low(ang):
    f = xform((0, 0), ang)
    return max(f(p)[1] for p in FOOT)


def gait_foot(u, S=10.5, lift=9.0):
    if u < 0.5:
        s = u / 0.5
        x = S * (1 - 2 * s)
        ang = lerp(-9, 0, smooth(s / 0.2)) if s < 0.5 else lerp(0, 24, smooth((s - 0.7) / 0.3))
        return x, 0.0, ang
    s = (u - 0.5) / 0.5
    e = (1 - math.cos(math.pi * s)) / 2
    x = -S + 2 * S * e
    ang = lerp(24, 14, smooth(s / 0.4)) if s < 0.5 else lerp(14, -9, smooth((s - 0.5) / 0.5))
    return x, lift * math.sin(math.pi * s) ** 0.85, ang


class Pose:
    pass


def build_pose(hip, lean, head_off, nf, ff, nh, fh, hip_far=0.0, shy=0.0):
    """hip=(x,y); lean = deslocamento x dos ombros; nf/ff=(x_rel,lift,ang) dos pés;
    nh/fh = alvos de mão (mundo). Retorna Pose com todas as juntas."""
    P = Pose()
    hxx, hyy = hip
    P.hip = (hxx, hyy)
    P.sh = (hxx + lean, hyy - 25 + shy)
    P.neck = (P.sh[0] + 1.5, P.sh[1] - 4)
    P.head = (P.sh[0] + 2.5 + head_off[0], P.sh[1] - 13 + head_off[1])
    P.nsh = (P.sh[0] + 0.5, P.sh[1] + 2)
    P.fsh = (P.sh[0] - 1.5, P.sh[1] + 1)
    P.nel, P.nha = ik2(P.nsh, nh, 14.5, 14, 1)
    P.fel, P.fha = ik2(P.fsh, fh, 14.5, 14, 1)
    for tag, f, hipx in (('n', nf, hxx + 1), ('f', ff, hxx - 1)):
        x, lift, ang = f
        ay = SOLE - foot_low(ang) - lift
        ank = (X0 + x, ay)
        kn, an = ik2((hipx, hyy + 3), ank, 19.2, 19.2, -1)
        setattr(P, tag + 'hip', (hipx, hyy + 3)); setattr(P, tag + 'kn', kn)
        setattr(P, tag + 'an', an); setattr(P, tag + 'ang', ang)
    return P


def walk_pose(i, hands):
    t = i / NF
    bob = 2.3 * math.cos(4 * math.pi * t)
    hip = (X0 + 1.5 + 0.0, HIP_Y + bob + 1.0)
    nf = gait_foot(t)
    ff = gait_foot((t + 0.5) % 1)
    lean = 2.0 + 0.8 * math.cos(4 * math.pi * t - 0.5)
    ho = (0.8 * math.sin(4 * math.pi * t), 0)
    sw = math.cos(2 * math.pi * t)
    nh, fh = hands(t, sw, bob, hip)
    return build_pose(hip, lean, ho, nf, ff, nh, fh)


def swing_hand(sh, sw, R=26.0, amp=0.5, side=1):
    th = -sw * amp * side
    r = R - 4 * max(0, math.sin(th))
    return (sh[0] + r * math.sin(th), sh[1] + r * math.cos(th) * 0.98)


# ------------------------------------------------------------------ partes comuns
def draw_leg(c, P, tag, ramp, boot, dark=0.0, cuff=None, thigh_r=(6.6, 5.6), shin_r=(5.4, 4.2)):
    hp, kn, an, ang = getattr(P, tag + 'hip'), getattr(P, tag + 'kn'), getattr(P, tag + 'an'), getattr(P, tag + 'ang')
    capsule(c, hp, kn, thigh_r[0], thigh_r[1], ramp, dark=dark)
    capsule(c, kn, an, shin_r[0], shin_r[1], ramp, dark=dark)
    # cano da bota
    ux, uy = an[0] - kn[0], an[1] - kn[1]
    L = math.hypot(ux, uy); ux, uy = ux / L, uy / L
    top = (an[0] - ux * 11, an[1] - uy * 11)
    capsule(c, top, (an[0] + ux * 1, an[1] + uy * 1), 5.3, 4.6, boot, dark=dark)
    if cuff:
        capsule(c, (top[0] - ux * 1, top[1] - uy * 1), (top[0] + ux * 1.5, top[1] + uy * 1.5), 5.9, 5.8, cuff, dark=dark)
    pts = foot_pts(an, ang)
    poly(c, pts, boot, dark=dark, grad=0.3)
    # sola
    f = xform(an, ang)
    sole = pline([f((-6, 5)), f((11, 5))], 1)
    flat(c, sole, boot, 0, c.cur)


def draw_head(c, P, skin='pele', eye=True, face_dark=0.0):
    hc = P.head
    ident = c.newid()
    ellipse(c, hc[0], hc[1], 9.2, 10.2, skin, ident=ident, dith=0.0)
    ellipse(c, hc[0] + 8.8, hc[1] + 2.5, 2.2, 2.5, skin, ident=ident)       # nariz
    ellipse(c, hc[0] - 1, hc[1] + 2, 2.4, 3.2, skin, ident=ident, dark=0.28)  # orelha
    # pescoço sob a cabeça
    return ident


def draw_face(c, P, brow=None, ident=None):
    hc = P.head
    ident = c.cur if ident is None else ident
    e1 = dotmask([(hc[0] + 4, hc[1] - 1), (hc[0] + 5, hc[1] - 1), (hc[0] + 4, hc[1]), (hc[0] + 5, hc[1])])
    flat(c, e1, 'olho', 0, ident)
    w = dotmask([(hc[0] + 3, hc[1] - 1)])
    flat(c, w, 'branco', 0, ident)
    if brow:
        b = pline([(hc[0] + 2, hc[1] - 3.5), (hc[0] + 7, hc[1] - 3)], 1)
        flat(c, b, brow, 0, ident)
    m = pline([(hc[0] + 5, hc[1] + 5.5), (hc[0] + 8, hc[1] + 5.5)], 1)
    flat(c, m, 'pele', 0, ident)


def arm_parts(c, P, tag, sleeve, glove, dark=0.0, sleeve_r=(5.0, 4.3), fore_r=(4.2, 3.6), hand_skin=None, cuff=None):
    sh, el, ha = getattr(P, tag + 'sh'), getattr(P, tag + 'el'), getattr(P, tag + 'ha')
    capsule(c, sh, el, sleeve_r[0], sleeve_r[1], sleeve, dark=dark)
    capsule(c, el, ha, fore_r[0], fore_r[1], glove, dark=dark)
    if cuff:
        ux, uy = ha[0] - el[0], ha[1] - el[1]
        L = math.hypot(ux, uy) or 1
        ux, uy = ux / L, uy / L
        q = (ha[0] - ux * 5.5, ha[1] - uy * 5.5)
        capsule(c, q, (q[0] + ux * 1.5, q[1] + uy * 1.5), 4.1, 4.1, cuff, dark=dark)
    ellipse(c, ha[0], ha[1], 3.6, 3.6, hand_skin or 'pele', dark=dark)


def torso_cap(c, P, ramp, r0=9.2, r1=10.0, dark=0.0):
    return capsule(c, (P.hip[0], P.hip[1] - 2), (P.sh[0], P.sh[1] + 1), r0, r1, ramp, dark=dark)


def belt(c, P, ramp='couro', buckle='ouro'):
    a = (P.hip[0] + 0.5, P.hip[1] - 4)
    ident = c.newid()
    capsule(c, (a[0] - 0.5, a[1]), (a[0] + 0.5, a[1] + 0.5), 9.4, 9.4, ramp, ident=ident, dith=0.0)
    m = dotmask([(a[0] + 5, a[1] - 1), (a[0] + 6, a[1] - 1), (a[0] + 5, a[1]), (a[0] + 6, a[1]),
                 (a[0] + 5, a[1] + 1), (a[0] + 6, a[1] + 1)])
    flat(c, m, buckle, 2, ident)


def sway(t, k, ph=0.0):
    return math.sin(2 * math.pi * (t * k) - ph)


# ------------------------------------------------------------------ tabelas de animação (ataque)
# chave: (quadril dx, quadril dy, inclinação, pé-perto x, pé-perto elev, pé-longe x, pé-longe elev,
#         mão-perto x, y, mão-longe x, y, w1, w2)
ATK = {
    'lanceiro': [
        (0, (0, 0, 2, 8, 0, -9, 0, 19, 75, 5, 70, -74, 0)),
        (3, (-3, 3, -3, 4, 0, -13, 0, -2, 71, 15, 64, -14, 0)),
        (4, (-3, 3.5, -3.5, 5, 2, -13, 0, -3, 70.5, 16, 63, -10, 0)),
        (5, (3, 2, 4, 15, 3, -12, 0, 14, 68, 17, 63, -5, 0)),
        (6, (7, 2.5, 7, 20, 0, -11, 0, 24, 66, 15, 64, -2, 1)),
        (7, (7.5, 2.5, 7.5, 20.5, 0, -11, 0, 20.5, 67, 13.5, 65, -3, 1)),
        (8, (5, 2, 5, 19, 0, -11, 0, 19, 68, 14, 66, -8, 0)),
        (10, (2, 1, 3, 11, 0, -10, 0, 18, 73, 7, 69, -50, 0)),
        (12, (0, 0, 2, 8, 0, -9, 0, 19, 75, 5, 70, -74, 0)),
    ],
    'cavaleiro': [
        (0, (0, 0, 2, 8, 0, -9, 0, 14, 71, 12, 68, -60, 0)),
        (2, (-2, 2, -3, 5, 0, -12, 0, 6, 62, 16, 66, -100, 0)),
        (3, (-3, 3, -5, 4, 0, -13, 0, 2, 58, 17, 66, -122, 0)),
        (4, (0, 2, 2, 10, 2, -12, 0, 13, 59, 17, 66, -80, 0)),
        (5, (5, 2.5, 6, 17, 2, -11, 0, 23, 64, 17, 66, -20, 1)),
        (6, (7, 3, 8, 19, 0, -11, 0, 24, 76, 17, 67, 28, 1)),
        (7, (7, 3, 8, 19, 0, -11, 0, 24, 77, 17, 67, 34, 0)),
        (8, (6, 3, 6, 18, 0, -11, 0, 22, 78, 16, 67, 38, 0)),
        (10, (2, 1, 3, 11, 0, -10, 0, 16, 74, 13, 68, -10, 0)),
        (12, (0, 0, 2, 8, 0, -9, 0, 14, 71, 12, 68, -60, 0)),
    ],
    'mago_do_tempo': [
        (0, (0, 0, 2, 8, 0, -9, 0, 12, 80, 6, 76, -80, 0)),
        (2, (-1, 1, -1, 7, 0, -10, 0, 10, 74, 5, 68, -66, 0)),
        (3, (-2, 2, -3, 6, 0, -11, 0, 9, 70, 3, 56, -54, 0)),
        (4, (-2, 2.5, -4, 5, 0, -12, 0, 8, 68, 1, 50, -46, 0.1)),
        (5, (2, 1, 3, 10, 0, -11, 0, 21, 62, 21, 52, -28, 0.35)),
        (6, (3, 1.5, 5, 12, 0, -11, 0, 25, 62, 27, 53, -20, 0.6)),
        (7, (3.5, 1.5, 5.5, 12, 0, -11, 0, 26, 63, 29, 55, -17, 0.8)),
        (8, (2.5, 1, 4, 11, 0, -10, 0, 22, 66, 25, 58, -30, 1.0)),
        (10, (1, 0.5, 3, 9, 0, -9, 0, 15, 74, 12, 68, -62, 1.3)),
        (12, (0, 0, 2, 8, 0, -9, 0, 12, 80, 6, 76, -80, 0)),
    ],
    'arqueiro': [
        (0, (0, 0, 2, 8, 0, -9, 0, 9, 72, 12, 74, 0, 38)),
        (1, (-1, 1, 0, 7, 0, -10, 0, -6, 58, 16, 68, 0, 22)),
        (2, (-1, 1.5, 0, 7, 0, -11, 0, 2, 56, 22, 60, 0, 4)),
        (3, (-1.5, 2, -1, 6, 0, -11, 0, 2, 54, 22, 55, 0.3, 0)),
        (4, (-2, 2, -2, 6, 0, -12, 0, 2, 54, 22, 53, 0.62, 0)),
        (5, (-2.5, 2.5, -2.5, 6, 0, -12, 0, 2, 54, 22, 52.5, 0.92, 0)),
        (6, (-3, 3, -3, 5.5, 0, -12.5, 0, 2, 54, 22.5, 52, 1.05, 0)),
        (7, (-1, 2, 0, 7, 0, -11, 0, 2, 54, 22, 53, -0.18, 0)),
        (8, (0.5, 1.5, 1, 7, 0, -10, 0, 4, 56, 21, 56, 0.0, 0)),
        (9, (1.5, 0.5, 3, 8, 0, -9, 0, 7, 60, 19, 60, 0, 10)),
        (10, (-0.5, 1.4, 1, 7.5, 0, -10, 0, 6, 68, 14, 68, 0, 28)),
        (11, (0.8, 0.5, 3, 8, 0, -9, 0, 8, 69, 14, 69, 0, 31)),
        (12, (0, 0, 2, 8, 0, -9, 0, 9, 72, 12, 74, 0, 38)),
    ],
}


class Ex:
    pass


def attack_pose(cls, i):
    k = track(ATK[cls], i)
    hdx, hdy, lean, nfx, nfl, ffx, ffl, nhx, nhy, fhx, fhy, w1, w2 = k
    hip = (X0 + 1.5 + hdx, HIP_Y + 1 + hdy)
    nh = (X0 + nhx, nhy - 7)
    fh = (X0 + fhx, fhy - 7)
    ex = Ex()
    ex.i, ex.t, ex.w1, ex.w2, ex.atk = i, i / NF, w1, w2, True
    if cls == 'arqueiro':
        grip = fh[0] + 2
        nh = (grip - 4 - 13 * w1 if i >= 2 and i <= 8 else nh[0], nh[1])
        if 2 <= i <= 8:
            nh = (grip - 4 - 13 * w1, fhy - 5)
        ex.draw = w1
        ex.tilt = w2
    P = build_pose(hip, lean, (0.5 * lean * 0.2, 0), (nfx, nfl, 0), (ffx, ffl, 0), nh, fh)
    return P, ex


def walk_hands(cls):
    def f(t, sw, bob, hip):
        sh = (hip[0] + 2, hip[1] - 26)
        if cls == 'lanceiro':
            return (X0 + 19 + 1.2 * sw, 68 + bob * 0.6), (X0 + 5 - 1.0 * sw, 63 + bob * 0.7)
        if cls == 'cavaleiro':
            return (X0 + 15 + 1.5 * sw, 65 + bob * 0.6), (X0 + 8 - 1.0 * sw, 62 + bob * 0.7)
        if cls == 'mago_do_tempo':
            return (X0 + 12 + 1.0 * sw, 73 + bob * 0.6), swing_hand(sh, sw, 26, 0.55, -1)
        if cls == 'arqueiro':
            return swing_hand(sh, sw, 26, 0.55, 1), (X0 + 14 - 1.2 * sw, 69 + bob * 0.6)
    return f


def pose_for(cls, anim, i):
    if anim == 'andar':
        P = walk_pose(i, walk_hands(cls))
        ex = Ex()
        ex.i, ex.t, ex.atk = i, i / NF, False
        ex.w1 = ex.w2 = 0
        ex.draw = 0
        ex.tilt = 34 + 4 * math.sin(2 * math.pi * i / NF * 2)
        return P, ex
    return attack_pose(cls, i)


# ------------------------------------------------------------------ armas
def spear(c, org, ang, t, tassel=True):
    f = xform(org, ang)
    capsule(c, f((-26, 0)), f((29, 0)), 1.5, 1.5, 'madeira', dith=0.0)
    capsule(c, f((-27, 0)), f((-25, 0)), 2.1, 2.1, 'aco')
    capsule(c, f((27, 0)), f((31, 0)), 2.6, 2.3, 'aco', dith=0.0)
    ident = c.newid()
    poly(c, [f(p) for p in [(30, -1.6), (33, -4.2), (37, -3.6), (43, 0), (37, 3.6), (33, 4.2), (30, 1.6)]], 'aco', ident=ident, grad=0.4, bevel=0.15)
    flat(c, pline([f((32, 0)), f((41, 0))], 1), 'aco', 4, ident)
    if tassel:
        sx = 3 * math.sin(2 * math.pi * t * 2)
        p0 = f((27, 0)); p1 = f((24, 3.5)); p2 = f((20, 6 + sx * 0.3))
        capsule(c, p0, p1, 2.4, 2.0, 'verm', dith=0.0)
        capsule(c, p1, p2, 2.0, 1.2, 'verm', dith=0.0)


def sword(c, org, ang):
    f = xform(org, ang)
    capsule(c, f((-8, 0)), f((0, 0)), 1.9, 1.9, 'couro', dith=0.0)
    ellipse(c, f((-9.5, 0))[0], f((-9.5, 0))[1], 2.8, 2.8, 'ouro')
    ident = c.newid()
    poly(c, [f(p) for p in [(1, -7), (3.5, -7.5), (3.5, 7.5), (1, 7)]], 'ouro', ident=ident, grad=0.3)
    ident = c.newid()
    poly(c, [f(p) for p in [(3.5, -3.2), (35, -3.2), (42, 0), (3.5, 0)]], 'aco', ident=ident, base=0.82, grad=0.2, bevel=0.1)
    poly(c, [f(p) for p in [(3.5, 0), (42, 0), (35, 3.2), (3.5, 3.2)]], 'aco', ident=ident, base=0.42, grad=0.2, bevel=0.1)
    flat(c, pline([f((6, 0)), f((38, 0))], 1), 'aco', 4, ident)
    return f


def staff(c, org, ang, t, glow):
    f = xform(org, ang)
    capsule(c, f((-40, 0)), f((40, 0)), 1.9, 1.9, 'madeira', dith=0.0)
    capsule(c, f((-41, 0)), f((-39, 0)), 2.5, 2.5, 'ouro', dith=0.0)
    # relógio
    cc = f((46, 0))
    ident = c.newid()
    ellipse(c, cc[0], cc[1], 7.6, 7.6, 'ouro', ident=ident, dith=0.0, amp=0.5)
    inner = ellipse(c, cc[0], cc[1], 5.2, 5.2, 'azul', ident=ident, dith=0.0, amp=0.25, base=0.28)
    for k in range(12):
        a = k * math.pi / 6
        r = 4.2
        m = dotmask([(cc[0] + r * math.cos(a), cc[1] + r * math.sin(a))])
        flat(c, m, 'ouro', 3 if k % 3 == 0 else 2, ident)
    ah = 2 * math.pi * t * 2 - math.pi / 2
    am = 2 * math.pi * t * 24 - math.pi / 2
    flat(c, pline([(cc[0], cc[1]), (cc[0] + 3.2 * math.cos(ah), cc[1] + 3.2 * math.sin(ah))], 1), 'cristal', 3, ident)
    flat(c, pline([(cc[0], cc[1]), (cc[0] + 4.6 * math.cos(am), cc[1] + 4.6 * math.sin(am))], 1), 'cristal', 4, ident)
    flat(c, dotmask([cc]), 'ouro', 3, ident)
    # garras e cristal flutuante
    cr = f((58, 0))
    ident = c.newid()
    big = 1.0 + 0.0 * glow
    pts = [f((52.5, 0)), f((58, -4.6)), f((65, 0)), f((58, 4.6))]
    poly(c, pts, 'cristal', ident=ident, base=0.45 + 0.35 * glow, grad=0.6, bevel=0.18)
    flat(c, pline([f((54, 0)), f((63, 0))], 1), 'cristal', 4, ident)
    flat(c, dotmask([f((57, -1)), f((58, -1.5))]), 'cristal', 4, ident)
    return f, cr


# ------------------------------------------------------------------ classes
def hat_tip_pts(hc, b):
    return [(hc[0] - 11, hc[1] - 6), (hc[0] - 9 + b * 0.2, hc[1] - 14), (hc[0] - 9 + b * 0.5, hc[1] - 22),
            (hc[0] - 12 + b, hc[1] - 29 + abs(b) * 0.2), (hc[0] - 3 + b * 0.5, hc[1] - 23), (hc[0] + 1, hc[1] - 15), (hc[0] + 11, hc[1] - 7)]


def draw_lanceiro(c, P, ex):
    t = ex.t
    # braço de trás (escudo)
    arm_parts(c, P, 'f', 'verde', 'couro', dark=0.18, hand_skin='pele', cuff=None)
    draw_leg(c, P, 'f', 'couro', 'bota', dark=0.18)
    # fita vermelha do capacete
    hc = P.head
    sx = 3.0 * math.sin(2 * math.pi * t * (1 if not ex.atk else 1) + 0.6)
    a0 = (hc[0] - 9, hc[1] - 7)
    a1 = (a0[0] - 6 - sx * 0.5, a0[1] + 3 + sx * 0.3)
    a2 = (a1[0] - 6 - sx * 0.8, a1[1] + 5 + sx * 0.4)
    capsule(c, a0, a1, 2.6, 2.2, 'verm', dith=0.0)
    capsule(c, a1, a2, 2.2, 1.2, 'verm', dith=0.0)
    torso_cap(c, P, 'verde')
    # cinto e tira
    ident = c.newid()
    flat(c, pline([(P.sh[0] - 4, P.sh[1] + 1), (P.hip[0] + 4, P.hip[1] - 4)], 2), 'couro', 3, ident)
    belt(c, P)
    draw_leg(c, P, 'n', 'couro', 'bota')
    # saia da túnica
    hp = P.hip
    s1 = 3 * math.sin(2 * math.pi * t * 2 + 0.4) if not ex.atk else 3 * math.sin(2 * math.pi * t * 2)
    pts = [(hp[0] - 9.5, hp[1] - 5), (hp[0] + 10.5, hp[1] - 5), (hp[0] + 12 + s1, hp[1] + 8), (hp[0] + 5, hp[1] + 12),
           (hp[0] - 3, hp[1] + 11), (hp[0] - 12 + s1 * 0.6, hp[1] + 8)]
    ident = c.newid()
    poly(c, pts, 'verde', ident=ident, base=0.55, grad=0.3, bevel=0.15)
    flat(c, pline([pts[5], pts[4], pts[3], pts[2]], 1), 'laranja', 2, ident)
    flat(c, pline([(hp[0] - 4, hp[1] - 1), (hp[0] - 3, hp[1] + 8)], 1), 'verde', 1, ident)
    # escudo redondo
    cs = (P.fha[0] + 5, P.fha[1] + 6)
    ident = c.newid()
    ellipse(c, cs[0], cs[1], 11, 15, 'aco', ident=ident, dith=0.0, amp=0.5)
    ellipse(c, cs[0], cs[1], 9.3, 13.3, 'laranja', ident=ident, dith=0.0, amp=0.5)
    for dx in (-5.5, -2.7, 2.7, 5.5):
        flat(c, pline([(cs[0] + dx, cs[1] - 10), (cs[0] + dx, cs[1] + 10)], 1) & ellipse_mask(cs[0], cs[1], 9, 13), 'laranja', 1, ident)
    ellipse(c, cs[0] + 0.5, cs[1], 4.8, 5.4, 'aco', ident=ident, dith=0.0)
    ellipse(c, cs[0] + 0.5, cs[1], 1.6, 1.8, 'aco', ident=ident, base=1.0, amp=0.0)
    # cabeça
    capsule(c, P.neck, (P.head[0], P.head[1] + 6), 4.5, 4.5, 'pele', dark=0.2)
    draw_head(c, P)
    draw_face(c, P, brow='cabelo')
    # cabelo atrás + capacete
    ident = c.newid()
    ellipse(c, hc[0] - 6, hc[1] + 1, 6, 9, 'cabelo', ident=ident, clip=(XX < hc[0] - 3.5))
    dome = ellipse(c, hc[0] - 0.5, hc[1] - 3, 11.8, 10.5, 'aco', ident=c.newid(), dith=0.0, clip=(YY < hc[1] - 3))
    flat(c, pline([(hc[0] - 11, hc[1] - 3), (hc[0] + 11, hc[1] - 3)], 1) & (XX < hc[0] + 11.5), 'aco', 1, c.cur)
    flat(c, pline([(hc[0] - 9, hc[1] - 4), (hc[0] + 9, hc[1] - 4)], 1) & dome, 'aco', 3, c.cur)
    ident = c.newid()
    poly(c, [(hc[0] - 12, hc[1] - 3), (hc[0] - 5, hc[1] - 3), (hc[0] - 5, hc[1] + 5), (hc[0] - 12, hc[1] + 3)], 'aco', ident=ident, dark=0.1)
    capsule(c, (hc[0] + 8.5, hc[1] - 4), (hc[0] + 8.5, hc[1] + 3), 1.4, 1.4, 'aco', dith=0.0)
    flat(c, pline([(hc[0] - 6, hc[1] - 12), (hc[0] + 4, hc[1] - 13.5)], 2) & dome, 'aco', 4, c.cur)
    # lança
    spear(c, P.nha, ex.w1 if ex.atk else -76 + 2.5 * math.sin(2 * math.pi * t * 2), t)
    # braço da frente
    arm_parts(c, P, 'n', 'verde', 'couro', cuff='couro')
    # ombreira
    ident = c.newid()
    ellipse(c, P.nsh[0] - 0.5, P.nsh[1] - 0.5, 5.8, 4.8, 'aco', ident=ident, dith=0.0, rot=-20, amp=0.4)
    flat(c, pline([(P.nsh[0] - 4, P.nsh[1] + 1.5), (P.nsh[0] + 3.5, P.nsh[1] + 3.5)], 1), 'aco', 1, ident)
    flat(c, dotmask([(P.nsh[0] - 1, P.nsh[1] - 3), (P.nsh[0], P.nsh[1] - 3)]), 'aco', 4, ident)
    if ex.atk and ex.w2 > 0:
        streak(c, P, 'aco')


def ellipse_mask(cx, cy, rx, ry):
    return ((XX - cx) / rx) ** 2 + ((YY - cy) / ry) ** 2 < 1


def streak(c, P, ramp):
    h = P.nha
    ident = c.newid()
    for k, (dx, w) in enumerate(((34, 18), (46, 12), (58, 7))):
        y = h[1] - 4 + k * 4
        m = pline([(h[0] + dx - w, y), (h[0] + dx, y)], 1)
        m &= (XX > 4)
        flat(c, m, ramp, 4 if k == 1 else 3, ident)


def draw_cavaleiro(c, P, ex):
    t = ex.t
    hc = P.head
    # capa traseira
    s1 = 3.5 * math.sin(2 * math.pi * t * 2 + 0.9)
    ident = c.newid()
    cap = [(P.sh[0] - 7, P.sh[1] - 1), (P.sh[0] + 1, P.sh[1] + 2), (P.hip[0] - 3, P.hip[1] + 10), (P.hip[0] - 10 - s1, P.hip[1] + 20),
           (P.hip[0] - 18 - s1 * 1.4, P.hip[1] + 18), (P.hip[0] - 15 - s1, P.hip[1] + 6)]
    poly(c, cap, 'verm', ident=ident, dark=0.15, grad=0.3)
    arm_parts(c, P, 'f', 'aco', 'aco', dark=0.18, hand_skin='aco', sleeve_r=(5.2, 4.6), fore_r=(4.5, 4.0))
    draw_leg(c, P, 'f', 'aco', 'aco', dark=0.2, thigh_r=(7.0, 6.0), shin_r=(5.8, 4.8))
    torso_cap(c, P, 'aco', 10.0, 10.8)
    # peitoral: faixa de luz e friso de ouro
    ident = c.cur
    flat(c, pline([(P.sh[0] + 1, P.sh[1] + 4), (P.hip[0] + 3, P.hip[1] - 8)], 1) & ellipse_mask(P.hip[0] + 1, P.hip[1] - 14, 11, 20), 'aco', 4, ident)
    belt(c, P, 'couro', 'ouro')
    draw_leg(c, P, 'n', 'aco', 'aco', thigh_r=(7.0, 6.0), shin_r=(5.8, 4.8))
    # joelheiras
    for tag in ('f', 'n'):
        kn = getattr(P, tag + 'kn')
        ident = c.newid()
        ellipse(c, kn[0] + 3, kn[1], 4.4, 5.2, 'ouro', ident=ident, dith=0.0, dark=0.18 if tag == 'f' else 0.0)
    # tabardo
    hp = P.hip
    s2 = 2.5 * math.sin(2 * math.pi * t * 2 + 0.2)
    pts = [(hp[0] - 7, hp[1] - 6), (hp[0] + 9, hp[1] - 6), (hp[0] + 11 + s2, hp[1] + 11), (hp[0] + 3, hp[1] + 14), (hp[0] - 5, hp[1] + 13), (hp[0] - 9 + s2 * 0.4, hp[1] + 10)]
    ident = c.newid()
    poly(c, pts, 'verm', ident=ident, base=0.55, grad=0.3, bevel=0.15)
    flat(c, pline([pts[5], pts[4], pts[3], pts[2]], 1), 'ouro', 2, ident)
    flat(c, pline([(hp[0] + 1, hp[1] - 3), (hp[0] + 1, hp[1] + 10)], 1), 'ouro', 2, ident)
    flat(c, pline([(hp[0] - 3, hp[1] + 4), (hp[0] + 5, hp[1] + 4)], 1), 'ouro', 2, ident)
    # escudo (braço de trás) - gota
    cs = (P.fha[0] + 5, P.fha[1] - 1)
    ident = c.newid()
    shp = [(cs[0], cs[1] - 17), (cs[0] + 10, cs[1] - 13), (cs[0] + 10.5, cs[1] + 2), (cs[0], cs[1] + 20), (cs[0] - 10.5, cs[1] + 2), (cs[0] - 10, cs[1] - 13)]
    poly(c, shp, 'ouro', ident=ident, base=0.55, grad=0.3, bevel=0.2)
    inn = [(cs[0], cs[1] - 14.5), (cs[0] + 8, cs[1] - 11), (cs[0] + 8.3, cs[1] + 1.5), (cs[0], cs[1] + 16.5), (cs[0] - 8.3, cs[1] + 1.5), (cs[0] - 8, cs[1] - 11)]
    poly(c, inn, 'verm', ident=ident, base=0.55, grad=0.3, bevel=0.1)
    flat(c, pline([(cs[0], cs[1] - 12), (cs[0], cs[1] + 13)], 2), 'ouro', 2, ident)
    flat(c, pline([(cs[0] - 6, cs[1] - 4), (cs[0] + 6, cs[1] - 4)], 2), 'ouro', 2, ident)
    flat(c, dotmask([(cs[0] - 1, cs[1] - 12), (cs[0] - 1, cs[1] - 11)]), 'ouro', 3, ident)
    # elmo
    capsule(c, P.neck, (hc[0], hc[1] + 6), 5, 5, 'aco', dark=0.2)
    pl = 3.5 * math.sin(2 * math.pi * t * 2 + 1.2)
    ident = c.newid()
    p0 = (hc[0] - 3, hc[1] - 12)
    capsule(c, p0, (p0[0] - 7 - pl * 0.5, p0[1] - 2 - pl * 0.2), 3.6, 3.2, 'verm', ident=ident, dith=0.0)
    capsule(c, (p0[0] - 7 - pl * 0.5, p0[1] - 2 - pl * 0.2), (p0[0] - 14 - pl, p0[1] + 4 + pl * 0.3), 3.2, 2.6, 'verm', ident=ident, dith=0.0)
    capsule(c, (p0[0] - 14 - pl, p0[1] + 4 + pl * 0.3), (p0[0] - 18 - pl * 1.3, p0[1] + 12), 2.6, 1.4, 'verm', ident=ident, dith=0.0)
    ident = c.newid()
    ellipse(c, hc[0], hc[1] - 0.5, 11.2, 11.8, 'aco', ident=ident, dith=0.0)
    ellipse(c, hc[0] + 4, hc[1] + 5, 7.6, 6.8, 'aco', ident=ident, dith=0.0, clip=(XX > hc[0] + 4))
    flat(c, pline([(hc[0] + 1, hc[1] - 1.5), (hc[0] + 12, hc[1] - 1.5)], 2), 'olho', 0, ident)
    flat(c, pline([(hc[0] + 3, hc[1] - 2.5), (hc[0] + 11, hc[1] - 2.5)], 1), 'aco', 0, ident)
    flat(c, pline([(hc[0] + 10, hc[1] - 11), (hc[0] + 10.5, hc[1] + 12)], 1), 'ouro', 2, ident)
    flat(c, dotmask([(hc[0] + 7, hc[1] + 3), (hc[0] + 7, hc[1] + 5), (hc[0] + 7, hc[1] + 7), (hc[0] + 9, hc[1] + 4), (hc[0] + 9, hc[1] + 6)]), 'aco', 0, ident)
    flat(c, pline([(hc[0] - 4, hc[1] - 8), (hc[0] + 4, hc[1] - 10)], 1), 'aco', 4, ident)
    # espada e braço da frente
    sword(c, P.nha, ex.w1 if ex.atk else -38 + 3 * math.sin(2 * math.pi * t * 2))
    arm_parts(c, P, 'n', 'aco', 'aco', hand_skin='aco', sleeve_r=(5.2, 4.6), fore_r=(4.6, 4.0))
    ident = c.newid()
    ellipse(c, P.nsh[0] - 0.5, P.nsh[1] - 1, 8.2, 7.0, 'aco', ident=ident, dith=0.0, rot=-15)
    flat(c, pline([(P.nsh[0] - 6, P.nsh[1] + 1.5), (P.nsh[0] + 6, P.nsh[1] + 3.5)], 1), 'ouro', 2, ident)
    flat(c, pline([(P.nsh[0] - 3, P.nsh[1] - 5), (P.nsh[0] + 4, P.nsh[1] - 4)], 1), 'aco', 4, ident)
    if ex.atk and ex.w2 > 0:
        slash(c, P, ex)


def slash(c, P, ex):
    h = P.nha
    a_now = ex.w1
    a_prev = track(ATK['cavaleiro'], ex.i - 1)[11]
    a0, a1 = min(a_prev, a_now), max(a_prev, a_now)
    pts = []
    n = 8
    for k in range(n + 1):
        a = math.radians(lerp(a0 - 2, a1 + 2, k / n))
        pts.append((h[0] + 45 * math.cos(a), h[1] + 45 * math.sin(a)))
    lead_hi = a_now >= a_prev
    for k in range(n, -1, -1):
        a = math.radians(lerp(a0 - 2, a1 + 2, k / n))
        u = k / n if lead_hi else 1 - k / n          # 1 = ponta da frente
        rin = 45 - 3 - 15 * u
        pts.append((h[0] + rin * math.cos(a), h[1] + rin * math.sin(a)))
    m = pil_mask(lambda d: d.polygon(pts, fill=255)) & (XX < 127)
    chk = ((XX.astype(int) + YY.astype(int)) % 2 == 0)
    ident = c.newid()
    flat(c, m & ~chk, 'aco', 4, ident)
    flat(c, m & chk, 'aco', 3, ident)


def draw_mago(c, P, ex):
    t = ex.t
    hc = P.head
    sw1 = 4 * math.sin(2 * math.pi * t * 2 + 0.3)
    # braço de trás
    arm_parts(c, P, 'f', 'azul', 'azul', dark=0.2, hand_skin='pele', sleeve_r=(5.4, 5.2), fore_r=(5.4, 4.8), cuff='ouro')
    draw_leg(c, P, 'f', 'azul', 'couro', dark=0.2)
    # cabelo e barba de trás
    ident = c.newid()
    ellipse(c, hc[0] - 6, hc[1] + 2, 6, 9, 'cinza', ident=ident, clip=(XX < hc[0] - 3), dark=0.0)
    torso_cap(c, P, 'azul', 9.6, 10.2)
    draw_leg(c, P, 'n', 'azul', 'couro')
    # manto
    hp = P.hip
    fk = max(P.nkn[0], P.fkn[0])
    pts = [(hp[0] - 9.5, hp[1] - 8), (hp[0] + 10.5, hp[1] - 8), (fk + 6 + sw1 * 0.4, 110 - ex.atk * 0), (hp[0] + 6, 113.5),
           (hp[0] - 3, 112), (hp[0] - 12 - abs(sw1), 109.5 - sw1 * 0.3), (hp[0] - 12, hp[1] + 6)]
    ident = c.newid()
    poly(c, pts, 'azul', ident=ident, base=0.55, grad=0.35, bevel=0.15)
    flat(c, pline([pts[6], pts[5], pts[4], pts[3], pts[2]], 2), 'ouro', 2, ident)
    flat(c, pline([(hp[0] - 5, hp[1] + 2), (hp[0] - 6, hp[1] + 24)], 1), 'azul', 1, ident)
    flat(c, pline([(hp[0] + 3, hp[1] + 4), (hp[0] + 4, hp[1] + 26)], 1), 'azul', 3, ident)
    # faixa de ouro e bolsa
    ident = c.newid()
    flat(c, pline([(hp[0] - 9, hp[1] - 5), (hp[0] + 10, hp[1] - 4)], 3), 'couro', 2, ident)
    flat(c, dotmask([(hp[0] + 4, hp[1] - 5), (hp[0] + 5, hp[1] - 5), (hp[0] + 4, hp[1] - 4), (hp[0] + 5, hp[1] - 4)]), 'ouro', 3, ident)
    ident = c.newid()
    flat(c, pline([(P.sh[0] - 5, P.sh[1] + 1), (P.sh[0] + 6, P.sh[1] + 4)], 2), 'ouro', 2, ident)
    # cabeça
    capsule(c, P.neck, (hc[0], hc[1] + 6), 4.5, 4.5, 'pele', dark=0.2)
    draw_head(c, P)
    draw_face(c, P, brow='cinza')
    # barba
    ident = c.newid()
    bs = 1.2 * math.sin(2 * math.pi * t * 2 + 2)
    poly(c, [(hc[0] + 2, hc[1] + 3), (hc[0] + 10, hc[1] + 3.5), (hc[0] + 8, hc[1] + 12), (hc[0] + 3 + bs, hc[1] + 20), (hc[0] - 1, hc[1] + 12)], 'cinza', ident=ident, base=0.6, grad=0.4)
    flat(c, pline([(hc[0] + 4, hc[1] + 8), (hc[0] + 4 + bs * 0.5, hc[1] + 16)], 1), 'cinza', 1, ident)
    flat(c, pline([(hc[0] + 6, hc[1] + 4), (hc[0] + 9, hc[1] + 4)], 1), 'cinza', 3, ident)
    # chapéu
    b = 3.5 * math.sin(2 * math.pi * t * 2 + 0.6) - (3 if ex.atk and ex.i in (6, 7, 8) else 0)
    ident = c.newid()
    ellipse(c, hc[0] - 1, hc[1] - 6, 16, 4.2, 'azul', ident=ident, dith=0.0, dark=0.1)
    ident = c.newid()
    poly(c, hat_tip_pts(hc, b), 'azul', ident=ident, base=0.55, grad=0.4, bevel=0.15)
    flat(c, pline([(hc[0] - 10.5, hc[1] - 8), (hc[0] + 10.5, hc[1] - 8.5)], 2), 'ouro', 2, ident)
    flat(c, dotmask([(hc[0] + 3, hc[1] - 10), (hc[0] + 4, hc[1] - 10), (hc[0] + 2, hc[1] - 11), (hc[0] + 5, hc[1] - 11), (hc[0] + 3, hc[1] - 12), (hc[0] + 4, hc[1] - 12)]), 'cristal', 3, ident)
    # cajado
    glow = 1.0 if (ex.atk and 4 <= ex.i <= 8) else 0.0
    ang = ex.w1 if ex.atk else -78 + 2 * math.sin(2 * math.pi * t * 2)
    f, cr = staff(c, P.nha, ang, t, glow)
    arm_parts(c, P, 'n', 'azul', 'azul', hand_skin='pele', sleeve_r=(5.4, 5.2), fore_r=(5.6, 4.9), cuff='ouro')
    if ex.atk:
        time_fx(c, P, ex, cr)
    else:
        sparkle(c, cr, t, 3)


def sparkle(c, cr, t, n):
    ident = c.newid()
    for k in range(n):
        ph = (t * 1 + k / n) % 1.0
        a = 2 * math.pi * (k / n) + 2 * math.pi * t
        r = 6 + 4 * ph
        x, y = cr[0] + r * math.cos(a), cr[1] + r * math.sin(a) * 0.9
        m = dotmask([(x, y)])
        flat(c, m, 'cristal', 4 if ph < 0.5 else 2, ident)


def time_fx(c, P, ex, cr):
    i = ex.i
    ident = c.newid()
    # carga: pontos convergem ao cristal
    if 3 <= i <= 4:
        for k in range(8):
            a = 2 * math.pi * k / 8 + i * 0.7
            r = 14 if i == 3 else 8
            m = dotmask([(cr[0] + r * math.cos(a), cr[1] + r * math.sin(a))])
            flat(c, m, 'cristal', 4 if k % 2 else 3, ident)
    if 4 <= i <= 5:
        gl = ellipse_mask(cr[0], cr[1], 7 + (i - 4) * 2, 7 + (i - 4) * 2)
        flat(c, gl & ring(cr[0], cr[1], 7 + (i - 4) * 2, 7 + (i - 4) * 2, 1.4), 'cristal', 3, ident)
    # onda de tempo: anel relógio que se expande
    if i >= 5:
        k = i - 5
        cx, cy = X0 + 34, 62
        r = 6 + k * 5.4
        th = 2.0 if k < 4 else 1.4
        rm = ring(cx, cy, r, r, th)
        dens = max(0.25, 1 - k * 0.14)
        keep = (BAYER[(YY.astype(int)) & 3, (XX.astype(int)) & 3] + 0.5) < dens
        rm &= (keep | (k < 2)) & (XX < 127) & (XX > 2)
        flat(c, rm, 'cristal', 4 if k < 3 else 3, ident)
        r2 = r * 0.62
        if r2 > 4:
            rm2 = ring(cx, cy, r2, r2, 1.2) & (XX < 127) & keep
            flat(c, rm2, 'ouro', 3, ident)
        # ponteiros girando
        for ln, sp, col, lv in ((r * 0.8, 1.0, 'ouro', 3), (r * 0.55, 6.0, 'cristal', 4)):
            a = -math.pi / 2 + 2 * math.pi * sp * (k / 6.0)
            pm = pline([(cx, cy), (cx + ln * math.cos(a), cy + ln * math.sin(a))], 1) & (XX < 127)
            flat(c, pm, col, lv, ident)
        # marcas de hora
        if k >= 1:
            pts = []
            for h in range(12):
                a = 2 * math.pi * h / 12
                pts.append((cx + (r + 2.6) * math.cos(a), cy + (r + 2.6) * math.sin(a)))
            tm = dotmask(pts) & (XX < 127)
            flat(c, tm, 'ouro', 3, ident)
        # partículas
        n = 14
        for q in range(n):
            a = 2 * math.pi * q / n + 0.4 * q
            rr = r * (0.3 + 0.7 * ((q * 37) % 10) / 10) + (k % 2)
            px, py = cx + rr * math.cos(a), cy + rr * math.sin(a)
            if 2 < px < 127:
                flat(c, dotmask([(px, py), (px + 1, py)]), 'cristal', 4 if q % 3 == 0 else 3, ident)


def draw_arqueiro(c, P, ex):
    t = ex.t
    hc = P.head
    i = ex.i
    sw1 = 3 * math.sin(2 * math.pi * t * 2 + 0.5)
    atk = ex.atk
    # capa de trás
    ident = c.newid()
    cap = [(P.sh[0] - 6, P.sh[1] - 1), (P.sh[0] + 1, P.sh[1] + 2), (P.hip[0] - 3, P.hip[1] + 6), (P.hip[0] - 8 - sw1, P.hip[1] + 17),
           (P.hip[0] - 15 - sw1 * 1.4, P.hip[1] + 14), (P.hip[0] - 13 - sw1, P.hip[1] + 2)]
    poly(c, cap, 'verde', ident=ident, dark=0.18, grad=0.3)
    # aljava
    q0 = (P.sh[0] - 10, P.hip[1] - 6)
    q1 = (P.sh[0] - 2, P.sh[1] - 9)
    for k, (dx, ly) in enumerate(((-2, 3), (0, 1), (2, 2))):
        ident = c.newid()
        capsule(c, (q1[0] + dx - 1, q1[1] - 3 + ly), (q1[0] + dx - 3, q1[1] - 9 + ly), 1.2, 1.2, 'madeira', ident=ident, dith=0.0)
        flat(c, dotmask([(q1[0] + dx - 3, q1[1] - 10 + ly), (q1[0] + dx - 4, q1[1] - 11 + ly), (q1[0] + dx - 2, q1[1] - 11 + ly)]), 'verm' if k != 1 else 'branco', 2, ident)
    capsule(c, q0, q1, 4.8, 4.2, 'couro', dith=0.0)
    flat(c, pline([(q1[0] - 4, q1[1] + 2), (q1[0] + 4, q1[1] + 3)], 1), 'ouro', 2, c.cur)
    flat(c, pline([(q0[0] - 4, q0[1] - 3), (q0[0] + 4, q0[1] - 2)], 1), 'couro', 0, c.cur)
    arm_parts(c, P, 'f', 'verde', 'couro', dark=0.18, hand_skin='pele', cuff='couro')
    draw_leg(c, P, 'f', 'verde', 'bota', dark=0.18)
    torso_cap(c, P, 'couro', 9.2, 10.0)
    # camisa verde nos ombros
    capsule(c, (P.sh[0], P.sh[1] + 1), (P.sh[0] + 0.5, P.sh[1] + 5), 9.8, 9.6, 'verde', dith=0.0)
    ident = c.newid()
    flat(c, pline([(P.sh[0] - 4, P.sh[1] + 1), (P.hip[0] + 4, P.hip[1] - 4)], 2), 'couro', 1, ident)
    belt(c, P)
    draw_leg(c, P, 'n', 'verde', 'bota')
    hp = P.hip
    ident = c.newid()
    s1 = 2.5 * math.sin(2 * math.pi * t * 2)
    pts = [(hp[0] - 9.5, hp[1] - 5), (hp[0] + 10, hp[1] - 5), (hp[0] + 11 + s1, hp[1] + 10), (hp[0] + 3, hp[1] + 13), (hp[0] - 4, hp[1] + 12), (hp[0] - 11 + s1 * 0.6, hp[1] + 10)]
    poly(c, pts, 'couro', ident=ident, base=0.55, grad=0.3, bevel=0.15)
    flat(c, pline([pts[5], pts[4], pts[3], pts[2]], 1), 'couro', 0, ident)
    # cabeça
    capsule(c, P.neck, (hc[0], hc[1] + 6), 4.5, 4.5, 'pele', dark=0.2)
    draw_head(c, P)
    draw_face(c, P, brow='cabelo')
    # capuz
    face = ellipse_mask(hc[0] + 4.5, hc[1] + 1.5, 8.3, 9.0)
    ident = c.newid()
    ellipse(c, hc[0] - 1.5, hc[1] - 2, 12.8, 13.8, 'verde', ident=ident, dith=0.0, clip=~face)
    ident = c.newid()
    tl = 3 * math.sin(2 * math.pi * t * 2 + 1.0)
    poly(c, [(hc[0] - 7, hc[1] - 11), (hc[0] - 20 - tl, hc[1] - 8 + tl * 0.3), (hc[0] - 12, hc[1] + 1), (hc[0] - 6, hc[1] + 4)], 'verde', ident=ident, dark=0.1, grad=0.3)
    flat(c, pline([(hc[0] + 3, hc[1] - 11.5), (hc[0] + 12, hc[1] - 2)], 1) & ~face, 'verde', 4, ident)
    # mechas de cabelo
    flat(c, dotmask([(hc[0] + 9, hc[1] - 4), (hc[0] + 9, hc[1] - 3), (hc[0] + 10, hc[1] - 2)]), 'cabelo', 1, c.cur)
    # arco
    grip = (P.fha[0] + 2, P.fha[1])
    draw = ex.draw if atk else 0.0
    if atk and 0 <= i <= 1:
        bow_dir = 12
    bow(c, grip, draw, t, atk, i, ex.tilt)
    # braço da frente
    arm_parts(c, P, 'n', 'verde', 'couro', hand_skin='pele', cuff='couro')
    ident = c.newid()
    ellipse(c, P.nsh[0] - 0.5, P.nsh[1] - 0.5, 5.4, 4.6, 'couro', ident=ident, dith=0.0, rot=-20)
    if atk:
        arrow_fx(c, P, ex, grip)
        if 2 <= i <= 8:
            string(c, P, ex, grip)


def bow_pts(grip, draw, tilt=0.0, n=18):
    pts = []
    flex = max(draw, 0) * 3.5 + min(draw, 0) * 3
    for k in range(n + 1):
        s = -1 + 2 * k / n
        x = grip[0] + 3.5 - 12.5 * s * s - flex * (s * s) * 0.9
        y = grip[1] + 31 * s
        pts.append((x, y))
    f = xform(grip, tilt)
    return [f((x - grip[0], y - grip[1])) for x, y in pts]


def bow(c, grip, draw, t, atk, i, tilt=0.0):
    pts = bow_pts(grip, draw, tilt)
    ident = c.newid()
    for k in range(len(pts) - 1):
        r0 = 1.9 + 0.5 * (1 - abs(-1 + 2 * k / (len(pts) - 1)))
        capsule(c, pts[k], pts[k + 1], r0, r0, 'madeira', ident=ident, dith=0.0)
    gf = xform(grip, tilt)
    capsule(c, gf((3.5, -5)), gf((3.5, 5)), 2.6, 2.6, 'couro', dith=0.0)
    flat(c, dotmask([pts[0], pts[-1]]), 'ouro', 2, ident)
    return pts


def string(c, P, ex, grip):
    pts = bow_pts(grip, ex.draw, ex.tilt)
    top, bot = pts[0], pts[-1]
    nk = (P.nha[0], P.nha[1])
    if 2 <= ex.i <= 6:
        nock = nk
    else:
        # corda após soltar: vibra
        vib = {7: -4.0, 8: 2.0}.get(ex.i, 0)
        nock = (top[0] + vib, grip[1])
    ident = c.newid()
    m = pline([top, nock, bot], 1)
    flat(c, m, 'cinza', 3, ident)


def arrow_fx(c, P, ex, grip):
    i = ex.i
    ident = c.newid()
    L = 30
    if 2 <= i <= 6:
        nx = P.nha[0] - 1
        ny = P.nha[1]
    elif i == 7:
        nx, ny = grip[0] + 6, grip[1] - 4.5
    elif i == 8:
        nx, ny = grip[0] + 36, grip[1] - 4.5
    else:
        return
    tip = (nx + L, ny)
    m = pline([(nx, ny), (tip[0] - 3, ny)], 1) & (XX < 128)
    flat(c, m, 'madeira', 2, ident)
    hd = pil_mask(lambda d: d.polygon([(tip[0] - 5, ny - 2.4), (tip[0] + 2, ny), (tip[0] - 5, ny + 2.4)], fill=255)) & (XX < 128)
    flat(c, hd, 'aco', 3, ident)
    for dx, dy in ((0, -2), (0, 2), (2, -1), (2, 1), (1, 0)):
        fl = pline([(nx + dx, ny), (nx + dx + 3, ny + dy)], 1)
    fl = pil_mask(lambda d: d.polygon([(nx - 1, ny), (nx + 5, ny - 3), (nx + 6, ny - 3), (nx + 3, ny), (nx + 6, ny + 3), (nx + 5, ny + 3)], fill=255))
    flat(c, fl & (XX < 128), 'verm', 2, ident)
    flat(c, pline([(nx + 1, ny), (nx + 4, ny)], 1) & (XX < 128), 'branco', 0, ident)
    if i in (7, 8):
        # rastro de vento
        for k, (dx, dy, w) in enumerate(((-6, -4, 10), (-12, 3, 8), (-4, 6, 6))):
            y = ny + dy
            mm = pline([(nx + dx - w, y), (nx + dx, y)], 1) & (XX < 128) & (XX > 2)
            flat(c, mm, 'cinza', 3, ident)
    if i == 7:
        # estalo da corda
        flat(c, dotmask([(grip[0] - 6, grip[1] - 22), (grip[0] - 8, grip[1] - 20), (grip[0] - 6, grip[1] + 22), (grip[0] - 8, grip[1] + 20)]), 'branco', 0, ident)


DRAW = {'lanceiro': draw_lanceiro, 'cavaleiro': draw_cavaleiro, 'mago_do_tempo': draw_mago, 'arqueiro': draw_arqueiro}
CLASSES = ['lanceiro', 'cavaleiro', 'mago_do_tempo', 'arqueiro']


# ------------------------------------------------------------------ render
def render(cls, anim, i):
    c = Canvas()
    P, ex = pose_for(cls, anim, i)
    DRAW[cls](c, P, ex)
    img, outl, eye = c.finish()
    return img, outl, eye


def lum(img):
    return 0.299 * img[..., 0] + 0.587 * img[..., 1] + 0.114 * img[..., 2]


def to_eco(img, outl, eye, cls, anim, i):
    op = img[..., 3] > 0
    out = np.zeros_like(img)
    L = lum(img.astype(np.float64))
    idx = np.clip(np.floor((L - 30) / (240 - 30) * len(GHOST)), 0, len(GHOST) - 1).astype(int)
    pal = np.array(GHOST, np.uint8)
    out[op, :3] = pal[idx[op]]
    out[op, 3] = 255
    # luz de borda (cima/esquerda) e brilho interno
    body = op & ~outl
    rim = body & (~shift(op, 1, 0) | ~shift(op, 0, 1) | shift(outl, 1, 0) & ~shift(outl, 1, 0) )
    up_out = shift(outl | ~op, 1, 0) | shift(outl | ~op, 0, 1)
    rim = body & up_out
    out[rim, :3] = pal[np.minimum(idx[rim] + 1, len(GHOST) - 1)]
    out[outl, :3] = GHOST_OUT
    out[outl, 3] = 255
    out[eye & op] = (*GHOST_EYE, 255)
    # dissolução: névoa nas pontas inferiores (poros por ordenação), sem tocar a linha dos pés
    ys = YY.astype(int); xs = XX.astype(int)
    thr = (BAYER[ys & 3, xs & 3] + 0.5)
    hole = body & (YY > 100) & (YY < 116) & (thr < (YY - 100) / 16.0 * 0.35) & ((xs + ys + i) % 3 == 0)
    out[hole] = 0
    # fiapos de névoa subindo (laço de 12 quadros)
    t = i / NF
    ids = np.nonzero(op)
    if len(ids[0]):
        x0, x1 = ids[1].min(), ids[1].max()
        ytop = ids[0].min()
    else:
        x0, x1, ytop = 40, 90, 20
    seedb = int(hashlib.md5(cls.encode()).hexdigest()[:6], 16)
    for k in range(7):
        r1 = ((seedb >> (k * 2)) + k * 977) % 1000 / 1000.0
        r2 = ((seedb >> (k + 3)) + k * 631) % 1000 / 1000.0
        ph = (t * (1 + (k % 2)) + r1) % 1.0
        wx = x0 + 2 + r2 * max(x1 - x0 - 4, 1) + 3 * math.sin(2 * math.pi * (t * (1 + (k % 2)) + r2))
        wy = 112 - ph * (112 - ytop + 4)
        px, py = int(round(wx)), int(round(wy))
        if 0 <= px < W - 1 and 2 <= py < 119 and not op[py, px]:
            col = GHOST_WISP[min(2, int((1 - ph) * 3))]
            out[py, px] = (*col, 255)
            if k % 2 == 0 and not op[py, px + 1] and ph < 0.6:
                out[py, px + 1] = (*GHOST_WISP[0], 255)
    return out


def anim_name(cls, eco):
    return f'{cls}_eco' if eco else cls


def build_all(classes):
    os.makedirs(OUT, exist_ok=True)
    result = {}
    for cls in classes:
        for anim in ('andar', 'atacar'):
            base_frames, eco_frames = [], []
            for i in range(NF):
                img, outl, eye = render(cls, anim, i)
                base_frames.append(img)
                eco_frames.append(to_eco(img, outl, eye, cls, anim, i))
            for eco, frames in ((False, base_frames), (True, eco_frames)):
                key = (cls, eco, anim)
                result[key] = frames
                for i, fr in enumerate(frames):
                    Image.fromarray(fr, 'RGBA').save(os.path.join(OUT, f'{anim_name(cls, eco)}_{anim}_{i + 1:02d}.png'))
    return result


def contact_sheet(result):
    keys = [(cls, eco, anim) for cls in CLASSES for eco in (False, True) for anim in ('andar', 'atacar') if (cls, eco, anim) in result]
    S = 2
    sheet = Image.new('RGBA', (NF * W * S, len(keys) * H * S), (58, 62, 74, 255))
    for r, k in enumerate(keys):
        for i, fr in enumerate(result[k]):
            im = Image.fromarray(fr, 'RGBA').resize((W * S, H * S), Image.NEAREST)
            tile = Image.new('RGBA', im.size, (70, 76, 90, 255) if (i % 2 == 0) else (64, 70, 84, 255))
            tile.alpha_composite(im)
            sheet.paste(tile, (i * W * S, r * H * S))
    sheet.convert('RGB').save(os.path.join(OUT, '_folha_contato.png'))


def checks(result):
    allok = True
    for (cls, eco, anim), frames in sorted(result.items()):
        cols = set()
        a = np.stack(frames)
        al = a[..., 3]
        okalpha = set(np.unique(al).tolist()) <= {0, 255}
        for fr in frames:
            m = fr[..., 3] > 0
            for px in fr[m][:, :3]:
                cols.add(tuple(px))
        low = [int(np.nonzero((fr[..., 3] > 0).any(axis=1))[0].max()) for fr in frames]
        top = [int(np.nonzero((fr[..., 3] > 0).any(axis=1))[0].min()) for fr in frames]
        md5s = {hashlib.md5(fr.tobytes()).hexdigest() for fr in frames}
        diffs = [np.abs(frames[k].astype(int) - frames[(k + 1) % NF].astype(int)).mean() for k in range(NF)]
        # caixa fixa do personagem
        ys, xs = np.nonzero(al.max(axis=0) > 0)
        bb = (xs.min(), xs.max(), ys.min(), ys.max())
        bdiffs = [np.abs(frames[k][bb[2]:bb[3] + 1, bb[0]:bb[1] + 1].astype(int) - frames[(k + 1) % NF][bb[2]:bb[3] + 1, bb[0]:bb[1] + 1].astype(int)).mean() for k in range(NF)]
        ok = okalpha and len(cols) < 40 and len(set(low)) == 1 and len(md5s) == NF and min(diffs) >= 4
        allok &= ok
        print(f'{cls:14s} {"eco" if eco else "   "} {anim:6s} cores={len(cols):2d} alphaOK={okalpha} pe={sorted(set(low))} topo={min(top)} '
              f'md5={len(md5s)}/{NF} diff(min/med full)={min(diffs):.2f}/{np.mean(diffs):.2f} diff(caixa)={np.mean(bdiffs):.1f} {"OK" if ok else "<<<"}')
    return allok


if __name__ == '__main__':
    sel = [a for a in sys.argv[1:] if a in CLASSES] or CLASSES
    res = build_all(sel)
    contact_sheet(res)
    checks(res)
