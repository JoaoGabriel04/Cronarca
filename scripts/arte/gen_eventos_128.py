#!/usr/bin/env python3
"""Gerador procedural de eventos, expedições e era futura em 128x128, 12 quadros, para o Godot.

Uso:  python3 -I scripts/arte/gen_eventos_128.py [grupo_nome ...]   (ex.: evento_incendio)
Saída: arte/godot/eventos/<grupo>_<nome>_<NN>.png (NN=01..12) + _folha_contato.png

Método: cada cena é montada por primitivas inteiras (PIL ImageDraw sem antialiasing, máscaras numpy,
dither de Bayer), com elementos desenhados em camadas e contornados. Toda animação é função periódica
da fase t=2*pi*f/12 (ou deslocamento inteiro com wrap exato), então o loop não tem emenda.
Alpha só 0/255; paleta limitada por sprite (<40, com reduzidor de segurança). Determinístico.
"""
import math, os, sys, random, hashlib
import numpy as np
from PIL import Image, ImageDraw, ImageFont

W = H = 128
NF = 12
OUT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'arte', 'godot', 'eventos'))
MAXCOL = 39


def hx(s):
    s = s.lstrip('#')
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


BAY = (np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]) + 0.5) / 16 - 0.5
YY, XX = np.mgrid[0:H, 0:W]


def sn(t, ph=0.0, k=1):
    return math.sin(k * t + ph)


class Canvas:
    def __init__(self, bg=None):
        self.im = Image.new('RGBA', (W, H), (0, 0, 0, 0) if bg is None else hx(bg) + (255,))
        self.d = ImageDraw.Draw(self.im)

    def col(self, c):
        return hx(c) + (255,) if isinstance(c, str) else tuple(c) + (255,)

    def rect(self, x0, y0, x1, y1, c):
        self.d.rectangle([x0, y0, x1, y1], fill=self.col(c))

    def ell(self, cx, cy, rx, ry, c):
        self.d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=self.col(c))

    def poly(self, pts, c):
        self.d.polygon([(int(round(x)), int(round(y))) for x, y in pts], fill=self.col(c))

    def line(self, p, q, c, w=1):
        self.d.line([(int(round(p[0])), int(round(p[1]))), (int(round(q[0])), int(round(q[1])))], fill=self.col(c), width=w)

    def px(self, x, y, c):
        x, y = int(round(x)), int(round(y))
        if 0 <= x < W and 0 <= y < H:
            self.im.putpixel((x, y), self.col(c))

    def arr(self):
        return np.array(self.im)

    def setarr(self, a):
        self.im.paste(Image.fromarray(a, 'RGBA'))

    def fill(self, mask, c):
        a = self.arr()
        a[mask] = self.col(c)
        self.setarr(a)

    def dither(self, mask, c, pat='chk', ph=0):
        """pinta c numa fração da máscara: chk 50%, q 25%, q3 75%."""
        if pat == 'chk':
            p = ((XX + YY + ph) % 2) == 0
        elif pat == 'q':
            p = (((XX + ph) % 2) == 0) & ((YY % 2) == 0)
        else:
            p = ~((((XX + ph) % 2) == 0) & ((YY % 2) == 0))
        self.fill(mask & p, c)

    def sky(self, y0, y1, cols):
        a = self.arr()
        n = len(cols)
        ys = np.arange(y0, y1)[:, None]
        xs = np.arange(W)[None, :]
        t = (ys - y0) / max(1, (y1 - y0)) * n
        idx = np.clip(np.floor(t + BAY[ys % 4, xs % 4] * 0.9), 0, n - 1).astype(int)
        pal = np.array([hx(c) + (255,) for c in cols], np.uint8)
        a[y0:y1] = pal[idx]
        self.setarr(a)

    def ridge(self, base, amp, freqs, c, seed=0, bottom=H):
        pts = [(0, bottom)]
        for x in range(0, W + 1, 2):
            y = base
            for i, (fr, ph, w) in enumerate(freqs):
                y += amp * w * math.sin(x * fr + ph + seed)
            pts.append((x, y))
        pts.append((W, bottom))
        self.poly(pts, c)

    def put(self, lay, x, y, outline='#10101a', flip=False):
        """cola camada RGBA em (x,y) com contorno de 1px (4-conectado)."""
        if isinstance(lay, Canvas):
            lay = lay.im
        if flip:
            lay = lay.transpose(Image.FLIP_LEFT_RIGHT)
        la = np.array(lay)
        op = la[..., 3] > 0
        if outline:
            o = np.zeros_like(op)
            o[1:] |= op[:-1]; o[:-1] |= op[1:]; o[:, 1:] |= op[:, :-1]; o[:, :-1] |= op[:, 1:]
            o &= ~op
            la[o] = hx(outline) + (255,)
        im = Image.fromarray(la, 'RGBA')
        self.im.alpha_composite(im, (0, 0)) if False else self.im.paste(im, (int(x) - 1, int(y) - 1), im)
        self.d = ImageDraw.Draw(self.im)

    def vignette(self, border='#150f1f', hi='#4d4262'):
        r = 9
        m = Image.new('L', (W, H), 0)
        ImageDraw.Draw(m).rounded_rectangle([0, 0, W - 1, H - 1], r, fill=255)
        mi = Image.new('L', (W, H), 0)
        ImageDraw.Draw(mi).rounded_rectangle([2, 2, W - 3, H - 3], r - 2, fill=255)
        mh = Image.new('L', (W, H), 0)
        ImageDraw.Draw(mh).rounded_rectangle([1, 1, W - 2, H - 2], r - 1, fill=255)
        a = self.arr()
        mm, mhh, mii = np.array(m) > 0, np.array(mh) > 0, np.array(mi) > 0
        a[mm & ~mhh] = hx(border) + (255,)
        a[mhh & ~mii] = hx(hi) + (255,)
        a[~mm] = (0, 0, 0, 0)
        self.setarr(a)


def Lay(w, h):
    im = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    c = Canvas.__new__(Canvas)
    c.im = im
    c.d = ImageDraw.Draw(im)
    return c


def disc(cx, cy, r):
    return (XX - cx) ** 2 + (YY - cy) ** 2 <= r * r


def ellm(cx, cy, rx, ry):
    return ((XX - cx) / rx) ** 2 + ((YY - cy) / ry) ** 2 <= 1


def hsh(i, k=0):
    h = (int(i) * 374761393 + int(k) * 668265263 + 1013904223) & 0xffffffff
    h = ((h ^ (h >> 13)) * 1274126177) & 0xffffffff
    h = ((h ^ (h >> 16)) * 2246822519) & 0xffffffff
    h ^= h >> 15
    return (h & 0xffffff) / 16777215.0


# ---------------------------------------------------------------- elementos comuns
FIRE = ['#8e1d12', '#d8461a', '#f58a22', '#ffc83c', '#fff0a0']


def flame(c, cx, by, w, h, f, ph=0.0, cols=FIRE, tongues=3):
    t = 2 * math.pi * f / NF
    for k in range(tongues):
        kk = k - (tongues - 1) / 2
        px_ = cx + kk * w * 0.32
        hh = h * (0.62 + 0.38 * (1 - abs(kk) * 0.35)) * (0.88 + 0.12 * sn(t, ph + k * 2.1, 2) + 0.06 * sn(t, ph * 1.7 + k, 3))
        off = w * 0.22 * sn(t, ph + k * 1.3) * (1 + abs(kk))
        ww = w * (0.34 + 0.12 * (1 - abs(kk) * 0.4))
        for i, (col, sc) in enumerate(zip(cols[:4], (1.0, 0.74, 0.5, 0.26))):
            if i == 3 and tongues > 2 and k != (tongues - 1) // 2:
                continue
            a = ww * sc
            hhh = hh * (sc ** 0.8)
            y0 = by + (0 if i < 3 else -1)
            c.poly([(px_ - a, y0), (px_ - a * 1.05, y0 - hhh * 0.35), (px_ - a * 0.5 + off * 0.4, y0 - hhh * 0.72),
                    (px_ + off, y0 - hhh), (px_ + a * 0.5 + off * 0.4, y0 - hhh * 0.7), (px_ + a * 1.05, y0 - hhh * 0.35),
                    (px_ + a, y0)], col)


def smoke(c, x0, y0, f, n, rise, c1, c2, rmax=7, drift=8, seedk=0):
    parts = []
    for i in range(n):
        u = (f / NF + i / n) % 1.0
        parts.append((u, i))
    parts.sort(key=lambda p: -p[0])
    for u, i in parts:
        y = y0 - u * rise
        x = x0 + math.sin(2 * math.pi * (u * 1.3 + hsh(i, seedk))) * (3 + u * 4) + u * drift
        r = 2 + u * rmax
        col = c1 if u < 0.5 else c2
        m = ellm(x, y, r, r * 0.85)
        if u > 0.72:
            c.dither(m, col, 'q', ph=i)
        elif u > 0.5:
            c.dither(m, col, 'chk', ph=i)
        else:
            c.fill(m, col)


def person(cloth, cloth2, pants, skin='#e0a878', hair='#3a2418', hat=None, bob=0, arms=(0, 0), belt='#2a1a10', hood=None):
    """figura 16x32, pés em y=31. arms: deslocamento vertical dos braços."""
    p = Lay(16, 32)
    p.rect(5, 23, 7, 31, pants); p.rect(9, 23, 11, 31, pants)
    p.rect(5, 29, 7, 31, '#2a1a12'); p.rect(9, 29, 11, 31, '#2a1a12')
    p.rect(8, 24, 8, 30, '#00000000') if False else None
    b = bob
    p.rect(4, 12 + b, 11, 23, cloth)
    p.rect(9, 13 + b, 11, 23, cloth2)
    p.rect(4, 21 + b, 11, 22 + b, belt)
    p.rect(2, 13 + b + arms[0], 3, 21 + b + arms[0], cloth); p.rect(12, 13 + b + arms[1], 13, 21 + b + arms[1], cloth2)
    p.rect(2, 21 + b + arms[0], 3, 22 + b + arms[0], skin); p.rect(12, 21 + b + arms[1], 13, 22 + b + arms[1], skin)
    if hood:
        p.ell(8, 8 + b, 5, 5, hood); p.ell(8, 9 + b, 3, 3, '#1a1220')
        p.poly([(4, 10 + b), (8, 2 + b), (12, 10 + b)], hood)
        p.rect(6, 9 + b, 6, 9 + b, '#ffd24a'); p.rect(10, 9 + b, 10, 9 + b, '#ffd24a')
    else:
        p.ell(8, 8 + b, 3, 4, skin)
        p.rect(5, 4 + b, 11, 6 + b, hair)
        p.rect(6, 8 + b, 6, 8 + b, '#1a1010'); p.rect(10, 8 + b, 10, 8 + b, '#1a1010')
        if hat:
            p.rect(3, 4 + b, 13, 5 + b, hat); p.rect(5, 0 + b, 11, 4 + b, hat)
    return p.im


def pine(w, h, sway=0.0, c1='#0d2a22', c2='#154233', c3='#1f5a40'):
    p = Lay(w, h)
    cx = w // 2
    p.rect(cx - 1, h - 6, cx + 1, h - 1, '#2a1a12')
    tiers = 5
    for i in range(tiers):
        yb = h - 5 - i * (h - 8) / tiers * 0.85
        yt = yb - (h - 8) / tiers * 1.7
        ww = (w / 2 - 1) * (1 - i * 0.17)
        off = sway * (i / tiers) ** 1.3
        p.poly([(cx - ww, yb), (cx + off, yt), (cx + ww, yb)], c1)
        p.poly([(cx - ww, yb), (cx + off, yt), (cx - 1 + off * 0.5, yb - 1)], c2)
        p.poly([(cx - ww * 0.6, yb - 1), (cx - 1 + off, yt + 3), (cx - ww * 0.15, yb - 2)], c3)
    return p.im


def stars(c, f, n, ymax, cols=('#ffffff', '#cfe0ff', '#8fa8e0'), seed=3):
    t = 2 * math.pi * f / NF
    for i in range(n):
        x, y = int(hsh(i, seed) * 126) + 1, int(hsh(i, seed + 1) * ymax)
        v = sn(t, hsh(i, seed + 2) * 6.28)
        k = 0 if v > 0.55 else (1 if v > -0.2 else 2)
        c.px(x, y, cols[k])
        if k == 0 and i % 4 == 0:
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                c.px(x + dx, y + dy, cols[2])


def glow(c, cx, cy, r, col, pat='chk'):
    c.dither(disc(cx, cy, r) & (c.arr()[..., 3] > 0), col, pat)


def moon(c, cx, cy, r, c1='#f4efc8', c2='#cfc89a', c3='#a8a27a', halo=None):
    if halo:
        c.dither(disc(cx, cy, r + 7), halo, 'q')
        c.dither(disc(cx, cy, r + 4), halo, 'chk')
    c.ell(cx, cy, r, r, c1)
    c.fill(disc(cx - 1, cy - 1, r) & ~disc(cx + 3, cy + 3, r - 1) & disc(cx, cy, r), c1)
    c.dither(disc(cx, cy, r) & ~disc(cx - 2, cy - 2, r - 1), c2, 'chk')
    for (dx, dy, rr) in ((-3, -2, 2), (2, 2, 3), (3, -4, 1)):
        c.ell(cx + dx, cy + dy, rr, rr, c3)


def vgrad_dark(c, y0, y1, col, strength=3):
    """escurece embaixo com dither (vinheta)"""
    ys = np.clip((YY - y0) / max(1, (y1 - y0)), 0, 1)
    c.fill((ys > 0.55) & (((XX + YY) % 2) == 0) & (YY >= y0), col) if False else None


# ================================================================= EVENTOS
def drift(c, y0, y1, col, col2, f, thr=0.2, speed=4, period=48, by=0.34, seed=0, mask=None):
    """camada de nuvem/névoa que desliza speed px/quadro; periodicidade exata (k inteiro, period/speed=12)."""
    u = XX - speed * f
    fld = np.zeros((H, W))
    tot = 0.0
    for j, (k, a) in enumerate(((1, 1.0), (2, 0.65), (3, 0.4), (4, 0.22))):
        ph = hsh(j, 300 + seed) * 6.283
        fld += a * np.sin(2 * math.pi * k * u / period + ph + by * (j + 1) * YY * (1 if j % 2 else -1))
        tot += a
    fld /= tot
    inb = (YY >= y0) & (YY < y1)
    if mask is not None:
        inb &= mask
    c.dither(inb & (fld > thr) & (fld <= thr + 0.18), col2, 'chk', ph=0)
    c.fill(inb & (fld > thr + 0.18), col)


def evento_bandidos(f):
    t = 2 * math.pi * f / NF
    c = Canvas('#000000')
    c.sky(0, 74, ['#2a1d4a', '#4c2a62', '#8a3f66', '#d0675a', '#f09a62', '#f6c27a'])
    c.ell(88, 62, 15, 15, '#f8d98a'); c.dither(disc(88, 62, 18), '#f6c27a', 'chk'); c.ell(88, 62, 11, 11, '#fff0b8')
    for i, (x, y) in enumerate(((20, 22), (46, 14), (110, 18), (70, 30))):
        c.px(x, y, '#e8d8f0') if (f + i) % 5 else None
    drift(c, 8, 40, '#7a3a68', '#5e3068', f, thr=0.15)
    drift(c, 34, 62, '#e0785a', '#c0585e', f, thr=0.25, speed=-4, seed=1)
    c.ridge(66, 9, [(0.045, 1.0, 1.0), (0.11, 0.3, 0.4)], '#3c2a58', bottom=84)
    c.ridge(74, 6, [(0.07, 2.0, 1.0), (0.17, 1.0, 0.5)], '#26233f', bottom=90)
    # ave cruzando
    bx = 20 + f * 9
    c.px(bx % 128, 40 + (f % 2), '#140c1c'); c.px((bx + 1) % 128, 39 + (f % 2) * 2, '#140c1c'); c.px((bx - 1) % 128, 39 + (f % 2) * 2, '#140c1c')
    # chão
    c.rect(0, 82, 127, 127, '#2c3a33')
    c.dither(YY >= 82, '#223028', 'chk')
    for i in range(26):
        gx, gy = int(hsh(i, 5) * 126), 84 + int(hsh(i, 6) * 42)
        c.px(gx, gy, '#3d5240'); c.px(gx + 1, gy - 1, '#3d5240')
    # estrada
    c.poly([(54, 127), (76, 127), (69, 82), (62, 82)], '#6b5642')
    c.poly([(54, 127), (60, 127), (63, 82), (62, 82)], '#8a7258')
    c.poly([(70, 127), (76, 127), (69, 82), (66, 82)], '#4b3b2e')
    for i in range(10):
        c.px(60 + int(hsh(i, 9) * 14) - int(i * 0.3), 90 + i * 4, '#9c8466')
    # pinheiros de fundo (balançam levemente)
    for i, (x, h) in enumerate(((8, 52), (22, 44), (38, 40), (100, 46), (116, 54), (84, 38), (4, 40), (124, 42))):
        c.put(pine(22, h, sway=1.6 * sn(t, i * 0.9), c1='#0f2230', c2='#173244', c3='#21465a'), x - 11, 88 - h + 4, outline='#080f18')
    # vulto à direita entre as árvores
    vx = 104
    vult = Lay(18, 40)
    vult.poly([(2, 39), (4, 14), (9, 4), (14, 14), (16, 39)], '#0a0610')
    vult.poly([(5, 39), (5, 16), (9, 8)], '#140c1c')
    c.put(vult, vx - 9, 58 + int(round(0.6 * sn(t, 1.0))), outline=None)
    if (f % 12) not in (4, 5):
        c.px(vx - 2, 66, '#ff5230'); c.px(vx + 1, 66, '#ff5230'); c.px(vx - 3, 66, '#7a1a1a'); c.px(vx + 2, 66, '#7a1a1a')
    drift(c, 98, 127, '#7a8a80', '#566660', f, thr=0.05, speed=-4, seed=2)
    # fogueira
    fx, fy = 62, 118
    c.dither(ellm(fx, fy + 2, 24, 7), '#5a4a30', 'q'); c.dither(ellm(fx, fy + 2, 15, 5), '#8a6a3c', 'chk')
    c.line((fx - 9, fy + 2), (fx + 8, fy - 2), '#4a2c18', 3); c.line((fx - 8, fy - 2), (fx + 9, fy + 2), '#6a3c1e', 3)
    c.ell(fx - 12, fy + 3, 2, 2, '#6a665c'); c.ell(fx + 12, fy + 3, 2, 2, '#6a665c'); c.ell(fx - 8, fy + 5, 2, 1, '#8a867a'); c.ell(fx + 8, fy + 5, 2, 1, '#8a867a')
    flame(c, fx, fy, 16, 18, f, 0.5)
    for i in range(7):
        u = (f / NF + i / 7) % 1
        c.px(fx - 6 + hsh(i, 2) * 12 + 3 * sn(t, i), fy - 8 - u * 30, '#ffd24a' if u < 0.6 else '#f58a22')
    smoke(c, fx + 1, fy - 20, f, 3, 20, '#5a4a60', '#3a2e46', rmax=3, drift=-8, seedk=2)
    # bandido da tocha (esquerda) e adaga (direita)
    b1 = person('#5a6a3a', '#46542c', '#3a2c20', hat='#3a2a1a', bob=int(round(0.7 * sn(t, 0))), arms=(0, -5))
    c.put(b1, 28, 84 + 0, outline='#10101a')
    tx, ty = 24, 94 + int(round(0.7 * sn(t, 0)))
    c.line((tx + 12, ty + 6), (tx + 8, ty - 12), '#5a3a1c', 2)
    flame(c, tx + 8, ty - 11, 8, 12, f, 1.2, tongues=2)
    glow(c, tx + 8, ty - 8, 15 + int(round(2 * sn(t, 0.4))), '#d8803a', 'q')
    glow(c, tx + 8, ty - 8, 8, '#f6c27a', 'q')
    b2 = person('#4a2c5c', '#38204a', '#241a2c', hood='#32204a', bob=int(round(0.7 * sn(t, 2.2))), arms=(-3, 0))
    c.put(b2, 86, 80, outline='#0a0810')
    c.line((90 + 12, 100), (90 + 18, 94 + int(round(sn(t, 1))) ), '#d8dce8', 1)
    c.px(90 + 19, 93, '#ffffff')
    # luzes de vagalumes
    for i in range(5):
        x = 14 + hsh(i, 12) * 96 + 6 * sn(t, i * 1.7); y = 100 + hsh(i, 13) * 20 + 4 * sn(t, i * 2.3, 2)
        if sn(t, i * 1.1) > 0.1:
            c.px(x, y, '#e8f08a')
    c.vignette()
    return c.im


def evento_cometa(f):
    t = 2 * math.pi * f / NF
    c = Canvas('#000000')
    c.sky(0, 90, ['#050818', '#0a1233', '#142455', '#223a7a', '#35559a'])
    stars(c, f, 46, 70)
    # via láctea pontilhada
    for i in range(60):
        x = 10 + hsh(i, 20) * 100; y = 70 - x * 0.45 + hsh(i, 21) * 14 - 7
        if 0 < y < 80:
            c.px(x, y, '#8fa8e0' if i % 2 else '#5a76b8')
    drift(c, 16, 90, '#2c4a88', '#223a7a', f, thr=0.18, seed=3)
    # cometa: cabeça percorre de fora a fora; cauda cresce/encurta nas bordas
    p = f / NF
    hx_, hy_ = -14 + 174 * p, 8 + 56 * p
    ang = math.atan2(56, 174)
    ux, uy = -math.cos(ang), -math.sin(ang)
    Lt = 60 * min(1.0, (1 - p) * 4.0) * min(1.0, p * 8 + 0.3)
    if Lt > 3:
        for (wd, col, ln, pat) in ((13, '#27508f', 1.0, 'q'), (10, '#3b78c8', 0.9, 'chk'), (7, '#7fc4f0', 0.75, None), (4.5, '#d6f2ff', 0.5, None), (2, '#ffffff', 0.3, None)):
            L = Lt * ln
            nx, ny = -uy, ux
            pts = [(hx_ + nx * wd * .6, hy_ + ny * wd * .6), (hx_ + ux * L + nx * 1, hy_ + uy * L + ny * 1),
                   (hx_ + ux * L - nx * 1, hy_ + uy * L - ny * 1), (hx_ - nx * wd * .6, hy_ - ny * wd * .6)]
            m = Image.new('L', (W, H), 0)
            ImageDraw.Draw(m).polygon([(int(round(a)), int(round(b))) for a, b in pts], fill=255)
            mm = np.array(m) > 0
            if pat:
                c.dither(mm, col, pat)
            else:
                c.fill(mm, col)
        for i in range(9):
            u = hsh(i, 33 + f) * 0.9
            sx = hx_ + ux * Lt * u + (hsh(i, 34 + f) - 0.5) * 8
            sy = hy_ + uy * Lt * u + (hsh(i, 35 + f) - 0.5) * 8
            c.px(sx, sy, '#ffffff' if i % 2 else '#9fe0ff')
    if -8 < hx_ < 136:
        c.dither(disc(hx_, hy_, 9), '#3b78c8', 'q'); c.dither(disc(hx_, hy_, 6), '#7fc4f0', 'chk')
        c.ell(hx_, hy_, 4, 4, '#d6f2ff'); c.ell(hx_ - 1, hy_ - 1, 2, 2, '#ffffff')
        for dx, dy in ((0, -8), (0, 8), (8, 0), (-8, 0)):
            c.px(hx_ + dx * (1 + 0.2 * sn(t, 0)), hy_ + dy * (1 + 0.2 * sn(t, 0)), '#ffffff')
    # montanhas e lago
    c.ridge(92, 12, [(0.04, 0.5, 1.0), (0.1, 2.0, 0.4)], '#101a3a', bottom=104)
    c.ridge(98, 6, [(0.08, 1.0, 1.0), (0.2, 0.0, 0.4)], '#0a1128', bottom=104)
    c.rect(0, 100, 127, 127, '#0b1a3a')
    for y in range(100, 127, 2):
        k = (y - 100) // 2
        c.dither(np.logical_and(YY == y, XX >= 0), '#14306a', 'q', ph=k * 3 + (f if k % 2 else -f))
    # reflexo do cometa
    if Lt > 3 and 0 < hx_ < 128:
        rx = hx_
        for i in range(8):
            y = 102 + i * 3
            c.line((rx - 3 + i % 3 + 2 * sn(t, i), y), (rx + 3 + 2 * sn(t, i + 1), y), '#7fc4f0' if i < 3 else '#3b78c8')
    # pinheiros e figura com luneta
    for i, (x, h) in enumerate(((10, 34), (24, 28), (112, 36), (120, 28), (98, 24))):
        c.put(pine(16, h, sway=1.2 * sn(t, i), c1='#070d1c', c2='#0c1730', c3='#122042'), x - 8, 106 - h + 3, outline='#04070f')
    c.ridge(110, 3, [(0.1, 0.0, 1.0)], '#08101f', bottom=128)
    c.rect(0, 112, 127, 127, '#08101f')
    c.vignette()
    # astrônomo na colina
    ast = Lay(16, 28)
    ast.rect(5, 18, 7, 27, '#1a1428'); ast.rect(9, 18, 11, 27, '#1a1428'); ast.rect(4, 8, 11, 19, '#2a2450')
    ast.ell(8, 5, 3, 3, '#d8a070'); ast.rect(5, 1, 11, 3, '#2a2450')
    ast.line((11, 10), (15, 4), '#8090b0', 2)
    c.put(ast, 52, 96, outline='#04070f')
    # fogueirinha ao lado
    flame(c, 78, 122, 7, 8, f, 0.9, tongues=2)
    glow(c, 78, 118, 13, '#f6a850', 'q')
    c.vignette()
    return c.im


def evento_festival(f):
    t = 2 * math.pi * f / NF
    c = Canvas('#000000')
    c.sky(0, 70, ['#5fb4ea', '#7ec8f0', '#a4daf4', '#cdeaf4', '#f2f0d0'])
    # nuvens
    for (x, y, s) in ((18, 14, 1.0), (88, 10, 0.8), (60, 26, 0.6)):
        for dx, dy, r in ((0, 0, 7), (8, 2, 6), (-8, 2, 5), (3, -3, 6)):
            c.ell(x + dx * s, y + dy * s, r * s, r * s * 0.7, '#ffffff')
        c.dither(ellm(x, y + 4 * s, 14 * s, 3 * s), '#cfe6f4', 'chk')
    drift(c, 2, 52, '#ffffff', '#d8eef8', f, thr=0.28)
    c.ridge(70, 6, [(0.05, 0.4, 1.0), (0.13, 1.0, 0.4)], '#7aae6a', bottom=90)
    c.ridge(78, 4, [(0.09, 2.0, 1.0), (0.2, 0.0, 0.4)], '#5d9a52', bottom=92)
    c.rect(0, 84, 127, 127, '#68a24e')
    c.dither(YY >= 84, '#5a9044', 'chk')
    for i in range(40):
        gx, gy = int(hsh(i, 15) * 126), 88 + int(hsh(i, 16) * 38)
        sw = int(round(1.2 * sn(t, i * 0.7)))
        c.px(gx + sw, gy - 2, '#8cc468'); c.px(gx, gy - 1, '#8cc468'); c.px(gx, gy, '#468036')
    # casas ao fundo
    for (x, w) in ((6, 22), (100, 24)):
        c.rect(x, 62, x + w, 84, '#e0c89a'); c.rect(x, 62, x + 3, 84, '#c8a878')
        c.poly([(x - 3, 63), (x + w / 2, 48), (x + w + 3, 63)], '#b04a30'); c.poly([(x - 3, 63), (x + w / 2, 48), (x + w / 2, 63)], '#8e3824')
        c.rect(x + w // 2 - 3, 70, x + w // 2 + 3, 84, '#5a3a20'); c.rect(x + 3, 68, x + 7, 72, '#6ab0d0')
    # tenda central
    tx0, tx1, ty0, ty1 = 34, 90, 54, 96
    c.rect(tx0 + 4, ty0 + 14, tx1 - 4, ty1, '#f2e6cc')
    for i in range(7):
        xa = tx0 + 4 + i * 8
        c.rect(xa, ty0 + 14, xa + 3, ty1, '#d03a3a') if i % 2 == 0 else None
    c.rect(tx0 + 4, ty1 - 3, tx1 - 4, ty1, '#a82c2c') if False else None
    c.dither(YY > 0, '#00000000', 'chk') if False else None
    # telhado listrado
    for i in range(7):
        xa = tx0 + i * 8
        col = '#e04040' if i % 2 == 0 else '#f6f0e0'
        c.poly([(xa, ty0 + 14), (xa + 8, ty0 + 14), (xa + 8 - 2 + 0, ty0 + 2 + abs(3 - i) * 1), (xa + 4 - 0, ty0 - 4 + abs(3 - i) * 2)], col) if False else None
    cxm = (tx0 + tx1) / 2
    for i in range(8):
        xa = tx0 + i * 7.0
        col = '#e04040' if i % 2 == 0 else '#f6f0e0'
        c.poly([(xa, ty0 + 16), (xa + 7, ty0 + 16), (cxm, ty0 - 8)], col)
    c.poly([(tx0, ty0 + 16), (tx0 + 8, ty0 + 16), (cxm, ty0 - 8)], '#b82c2c')
    c.ell(cxm, ty0 - 8, 2, 2, '#ffd24a')
    c.line((cxm, ty0 - 8), (cxm, ty0 - 14), '#5a3a20')
    wv = [(cxm, ty0 - 14), (cxm + 8, ty0 - 13 + int(round(1.5 * sn(t, 0)))), (cxm + 6, ty0 - 10 + int(round(1.5 * sn(t, 1)))), (cxm, ty0 - 9)]
    c.poly(wv, '#ffd24a')
    for i in range(8):
        xa = tx0 + i * 7
        c.ell(xa + 3, ty0 + 17, 4, 2, '#e04040' if i % 2 == 0 else '#f6f0e0')
    # barraca: balcão com abóboras e frutas
    c.rect(tx0 + 6, ty1 - 14, tx1 - 6, ty1 - 4, '#8a5a30'); c.rect(tx0 + 6, ty1 - 14, tx1 - 6, ty1 - 13, '#b07a44'); c.rect(tx0 + 6, ty1 - 6, tx1 - 6, ty1 - 4, '#5a3a1e')
    for i, (x, col) in enumerate(((40, '#e88a2c'), (50, '#d86a1c'), (60, '#e88a2c'), (80, '#c83a3a'), (72, '#e04040'), (86, '#e8c43c'))):
        c.ell(x, ty1 - 18, 4, 4, col); c.px(x - 1, ty1 - 20, '#ffe6a0'); c.px(x, ty1 - 23, '#3a8a30')
    # vendedor
    v = person('#c83a3a', '#a62c2c', '#3a2c20', hat='#f0e0b0', bob=int(round(0.8 * sn(t, 0.5))), arms=(-2, -4))
    c.put(v, 56, 70, outline='#2a1410')
    # bandeirolas entre postes
    for (xa, xb, ya, yb) in ((2, 38, 40, 40), (90, 126, 40, 40)):
        c.line((xa, ya - 8), (xa, 86), '#5a3a20', 2); c.line((xb, yb - 8), (xb, 86), '#5a3a20', 2)
    def bunting(xa, xb, ya, sag, phs):
        n = 12
        pts = []
        for i in range(n + 1):
            u = i / n
            pts.append((xa + (xb - xa) * u, ya + sag * 4 * u * (1 - u)))
        for i in range(n):
            pass
        for i in range(n):
            (x0, y0), (x1, y1) = pts[i], pts[i + 1]
            c.line((x0, y0), (x1, y1), '#3a2a20')
            fl = int(round(1.4 * sn(t, i * 0.7 + phs)))
            mx, my = (x0 + x1) / 2, (y0 + y1) / 2
            col = ('#e04040', '#f2c83a', '#3a90d8', '#4ab050', '#d860b8')[i % 5]
            c.poly([(x0, y0), (x1, y1), (mx + fl, my + 7 + fl)], col)
    bunting(2, 38, 32, 8, 0); bunting(90, 126, 32, 8, 2)
    bunting(34, 90, 44, 6, 1)
    # fogueira à direita e músicos dançando
    fx, fy = 106, 112
    c.line((fx - 8, fy + 2), (fx + 8, fy - 1), '#4a2c18', 3); c.line((fx - 8, fy - 1), (fx + 8, fy + 2), '#6a3c1e', 3)
    c.ell(fx - 11, fy + 4, 2, 2, '#7a766c'); c.ell(fx + 11, fy + 4, 2, 2, '#7a766c')
    flame(c, fx, fy, 15, 17, f, 0.2)
    for i in range(6):
        u = (f / NF + i / 6) % 1
        c.px(fx - 5 + hsh(i, 3) * 10 + 3 * sn(t, i), fy - 8 - u * 28, '#ffd24a' if u < 0.6 else '#f58a22')
    smoke(c, fx, fy - 18, f, 3, 18, '#b0b0b8', '#8a8a96', rmax=4, drift=6)
    d1 = person('#3a90d8', '#2c74b0', '#3a3050', hat='#f2c83a', bob=int(round(1.4 * sn(t, 0, 2))), arms=(-int(abs(3 * sn(t, 0))), -int(abs(3 * sn(t, 1.57)))))
    c.put(d1, 14, 90 + 0, outline='#10101a')
    d2 = person('#d860b8', '#b0488f', '#3a3050', hair='#6a3418', bob=int(round(1.4 * sn(t, 3, 2))), arms=(-int(abs(3 * sn(t, 2))), -int(abs(3 * sn(t, 3.6)))))
    c.put(d2, 34, 94, outline='#10101a')
    # confete: queda periódica (8px/quadro, wrap 96)
    cols = ('#e04040', '#f2c83a', '#3a90d8', '#4ab050', '#d860b8', '#ffffff')
    for i in range(60):
        x = 4 + hsh(i, 40) * 120 + 3 * sn(t, hsh(i, 41) * 6.28)
        y = (hsh(i, 42) * 96 + f * 8) % 96 + 2
        col = cols[i % 6]
        c.px(x, y, col); c.px(x + 1, y + (i % 2), col)
    c.vignette()
    return c.im


def evento_incendio(f):
    t = 2 * math.pi * f / NF
    c = Canvas('#000000')
    c.sky(0, 90, ['#1a0c1c', '#3a1228', '#6a1c26', '#a8321e', '#e0701e', '#f6a838'])
    # brilho pulsante no céu
    c.dither(ellm(64, 70, 60 + 3 * sn(t, 0), 36), '#e0701e', 'q'); c.dither(ellm(64, 74, 40, 24), '#f6a838', 'q')
    stars(c, f, 12, 24, cols=('#ffe0b0', '#c89a8a', '#8a5a5a'), seed=9)
    drift(c, 4, 70, '#3a1626', '#5a1c28', f, thr=0.05)
    c.ridge(78, 7, [(0.05, 0.2, 1.0), (0.13, 1.0, 0.5)], '#2a0e1c', bottom=100)
    for i, (x, h) in enumerate(((6, 44), (20, 36), (110, 46), (122, 38), (96, 30))):
        c.put(pine(18, h, sway=1.0 * sn(t, i), c1='#1a0c16', c2='#2a1218', c3='#44201c'), x - 9, 96 - h + 3, outline='#0a0408')
    c.rect(0, 94, 127, 127, '#3a2a22'); c.dither(YY >= 94, '#2a1e1a', 'chk')
    c.dither(YY >= 94, '#c0501c', 'q', ph=1) if False else None
    # reflexo do fogo no chão
    c.dither(ellm(64, 112, 46, 12 + int(1.5 * sn(t, 1))), '#8a3a1c', 'chk'); c.dither(ellm(64, 112, 28, 7), '#e0701e', 'q')
    # casa
    hx0, hx1, hy0, hy1 = 38, 90, 56, 112
    c.rect(hx0, hy0 + 10, hx1, hy1, '#5a3a24')
    for y in range(hy0 + 12, hy1, 5):
        c.line((hx0, y), (hx1, y), '#3a2416')
    c.rect(hx0, hy0 + 10, hx0 + 5, hy1, '#3a2416'); c.rect(hx1 - 5, hy0 + 10, hx1, hy1, '#3a2416')
    c.rect(hx0, hy1 - 6, hx1, hy1, '#2a2824')
    # telhado queimado
    c.poly([(hx0 - 8, hy0 + 14), ((hx0 + hx1) / 2, hy0 - 12), (hx1 + 8, hy0 + 14)], '#3a1c18')
    c.poly([(hx0 - 8, hy0 + 14), ((hx0 + hx1) / 2, hy0 - 12), ((hx0 + hx1) / 2 - 4, hy0 + 14)], '#52281e')
    for i in range(8):
        c.rect(hx0 - 4 + i * 8, hy0 + 8 + (i % 2) * 2, hx0 + 0 + i * 8, hy0 + 13, '#1a0a0c')
    # janelas incandescentes
    for (wx, wy) in ((46, 74), (74, 74)):
        c.rect(wx, wy, wx + 10, wy + 12, '#1a0a0c')
        c.rect(wx + 1, wy + 1, wx + 9, wy + 11, '#f6a838' if f % 4 else '#ffd868')
        c.rect(wx + 1, wy + 1, wx + 9, wy + 5, '#ffd868')
        c.line((wx + 5, wy), (wx + 5, wy + 12), '#1a0a0c'); c.line((wx, wy + 6), (wx + 10, wy + 6), '#1a0a0c')
        flame(c, wx + 5, wy + 12, 9, 10, f, wx * 0.1, tongues=2)
    c.rect(60, 92, 68, hy1, '#1a0a0c'); c.rect(61, 93, 67, hy1, '#7a4a28')
    flame(c, 64, hy1, 10, 14, f, 4.4, tongues=2)
    # chamas no telhado (grandes)
    for i, (fx, fh, fw) in enumerate(((44, 30, 16), (60, 44, 22), (76, 34, 18), (86, 22, 12), (52, 24, 12))):
        flame(c, fx, hy0 + 12 - (6 if i in (1,) else 0), fw, fh, f, i * 1.3, tongues=3)
    # chamas à frente nas paredes
    flame(c, 42, 110, 10, 18, f, 2.0, tongues=2); flame(c, 88, 110, 10, 16, f, 3.1, tongues=2)
    # fumaça
    smoke(c, 62, 34, f, 6, 40, '#4a3844', '#2c2030', rmax=9, drift=10, seedk=1)
    smoke(c, 82, 40, f, 4, 34, '#3a2c38', '#241a28', rmax=7, drift=12, seedk=3)
    # brasas subindo
    for i in range(14):
        u = (f / NF + i / 14) % 1
        x = 40 + hsh(i, 50) * 50 + 6 * sn(t, i * 0.9) + u * 10
        y = 66 - u * 56
        c.px(x, y, '#ffd868' if u < 0.4 else '#f58a22' if u < 0.75 else '#d8461a')
    # aldeões com baldes
    for (px_, py_, fl, ph) in ((12, 86, False, 0.0), (108, 88, True, 2.0)):
        pr = person('#4a6a3a', '#3a542c', '#3a2c20', hat='#8a6a3a', bob=int(round(1.0 * sn(t, ph))), arms=(int(-4 + 3 * sn(t, ph)), int(-4 + 3 * sn(t, ph + 3))))
        c.put(pr, px_, py_, outline='#10080a', flip=fl)
        bx = px_ - 2 if not fl else px_ + 16
        c.rect(bx, py_ + 22 + int(round(sn(t, ph))), bx + 4, py_ + 26 + int(round(sn(t, ph))), '#6a6a78')
    # arco de água
    for k in range(10):
        u = (f / NF * 1 + k / 10)
        px_ = 28 + k * 2.8
        py_ = 98 - 14 * math.sin(math.pi * k / 9) * 1.0
        if (k + f) % 3 != 0:
            c.px(px_, py_, '#8fd0f0'); c.px(px_ + 1, py_ + 1, '#5aa8d8')
    # poço
    c.rect(100, 106, 118, 118, '#7a7a86'); c.rect(100, 106, 118, 108, '#a0a0ae')
    for y in range(110, 118, 4):
        c.line((100, y), (118, y), '#52525e')
    c.vignette()
    return c.im


def evento_mercador(f):
    t = 2 * math.pi * f / NF
    c = Canvas('#000000')
    c.sky(0, 66, ['#68b8ec', '#86caf0', '#a8dcf4', '#c8ecf4', '#eaf4dc'])
    for (x, y, s) in ((22, 14, 1.0), (84, 22, 0.9), (60, 8, 0.6)):
        for dx, dy, r in ((0, 0, 7), (9, 2, 6), (-9, 2, 5), (3, -3, 6)):
            c.ell(x + dx * s, y + dy * s, r * s, r * s * 0.7, '#ffffff')
        c.dither(ellm(x, y + 4 * s, 15 * s, 3 * s), '#cfe6f4', 'chk')
    drift(c, 2, 46, '#ffffff', '#d8eef8', f, thr=0.3)
    c.ridge(62, 7, [(0.05, 0.9, 1.0), (0.12, 2.0, 0.4)], '#6a9ec0', bottom=80)
    c.ridge(72, 5, [(0.07, 0.0, 1.0), (0.17, 1.0, 0.4)], '#4f8f56', bottom=86)
    c.rect(0, 78, 127, 127, '#6aa850'); c.dither(YY >= 78, '#5a9644', 'chk')
    # árvores ao fundo
    for i, (x, y, r) in enumerate(((14, 64, 9), (30, 68, 7), (108, 62, 10), (122, 70, 7))):
        c.rect(x - 1, y, x + 1, y + 14, '#4a2c18')
        for dx, dy, rr in ((0, 0, r), (-r * .6, r * .3, r * .7), (r * .6, r * .3, r * .7)):
            ox = 1.2 * sn(t, i + dx)
            c.ell(x + dx + ox, y + dy, rr, rr * .85, '#2f7a3a')
        c.dither(ellm(x - r * .3 + 1.2 * sn(t, i), y - r * .3, r * .6, r * .5), '#58a84a', 'chk')
    # estrada
    c.poly([(0, 104), (127, 96), (127, 127), (0, 127)], '#b08a56')
    c.poly([(0, 104), (127, 96), (127, 100), (0, 108)], '#c8a468')
    c.dither(YY >= 112, '#94703e', 'chk')
    for i in range(30):
        c.px(hsh(i, 60) * 126, 106 + hsh(i, 61) * 20, '#8a6a3a')
    # grama balançando na beira
    for i in range(22):
        gx = int(hsh(i, 62) * 126)
        gy = 100 + int(hsh(i, 63) * 5) - (gx // 20)
        sw = int(round(1.3 * sn(t, i * 0.8)))
        c.px(gx + sw, gy - 3, '#8cc468'); c.px(gx, gy - 2, '#8cc468'); c.px(gx, gy - 1, '#3e7a30')
    # carroça (camada)
    bounce = int(round(0.9 * abs(sn(t, 0, 1))))
    cart = Lay(72, 64)
    cart.rect(4, 36, 60, 48, '#8a5a30'); cart.rect(4, 36, 60, 38, '#b07a44'); cart.rect(4, 46, 60, 48, '#5a3a1e')
    for xx in range(8, 60, 8):
        cart.line((xx, 38), (xx, 46), '#5a3a1e')
    # toldo arredondado
    cart.ell(32, 30, 28, 22, '#e8dcc0'); cart.rect(4, 30, 60, 38, '#e8dcc0')
    cart.ell(32, 30, 28, 22, '#e8dcc0')
    cart.fill((np.array(cart.im)[..., 3] > 0) & (XX[:64, :72][:64, :72] if False else True), '#e8dcc0') if False else None
    for xx in range(6, 60, 9):
        cart.line((xx, 38), (32 + (xx - 32) * 0.5, 10), '#c9bb9a')
    cart.ell(32, 30, 28, 22, '#e8dcc0')
    # faixas do toldo
    a = np.array(cart.im)
    msk = np.zeros((64, 72), bool)
    yy2, xx2 = np.mgrid[0:64, 0:72]
    m = (((xx2 - 32) / 28.0) ** 2 + ((yy2 - 30) / 22.0) ** 2 <= 1) & (yy2 <= 38) | ((xx2 >= 4) & (xx2 <= 60) & (yy2 >= 30) & (yy2 <= 38))
    a[m] = hx('#e8dcc0') + (255,)
    stripe = m & (((xx2 + yy2 // 2) // 6) % 2 == 0) & (yy2 < 36)
    a[stripe] = hx('#c9503c') + (255,)
    shade = m & (xx2 > 44) & (yy2 < 38)
    a[shade & ((xx2 + yy2) % 2 == 0)] = hx('#a89c80') + (255,)
    hl = m & (xx2 < 20) & (xx2 > 12) & (yy2 < 24) & ((xx2 + yy2) % 2 == 0)
    a[hl] = hx('#ffffff') + (255,)
    cart.im.paste(Image.fromarray(a, 'RGBA'))
    cart.d = ImageDraw.Draw(cart.im)
    cart.rect(2, 36, 5, 48, '#6a4222'); cart.rect(58, 36, 61, 48, '#6a4222')
    # sacos e barris na traseira
    cart.ell(10, 34, 5, 4, '#c8a878'); cart.px(10, 30, '#a08858')
    # timão
    cart.line((60, 44), (72, 52), '#5a3a1e', 2)
    c.put(cart.im, 16, 52 + bounce, outline='#1a1008')
    # rodas
    for wx_, wr in ((26, 11), (66, 11)):
        cx_, cy_ = wx_, 104 - 4 + bounce
        c.ell(cx_, cy_, wr, wr, '#4a2c18'); c.ell(cx_, cy_, wr - 2, wr - 2, '#9a6a38'); c.ell(cx_, cy_, wr - 4, wr - 4, '#6a4222') if False else None
        c.ell(cx_, cy_, wr - 3, wr - 3, '#b88444')
        for k in range(8):
            ang = math.radians(k * 45 + 7.5 * f)
            c.line((cx_, cy_), (cx_ + (wr - 3) * math.cos(ang), cy_ + (wr - 3) * math.sin(ang)), '#5a3a1e', 1)
        c.ell(cx_, cy_, 3, 3, '#2a1a0e'); c.ell(cx_, cy_, 1, 1, '#c8c8d0')
        c.ell(cx_, cy_, wr, wr, None) if False else None
        c.d.ellipse([cx_ - wr, cy_ - wr, cx_ + wr, cy_ + wr], outline=c.col('#2a1a0e'))
        # aro de ferro com marcador girando
        ang = math.radians(7.5 * f)
        c.px(cx_ + (wr - 1) * math.cos(ang * 1), cy_ + (wr - 1) * math.sin(ang), '#c8c8d0')
    # poeira
    for i in range(5):
        u = (f / NF + i / 5) % 1
        x = 14 - u * 14 + hsh(i, 70) * 3; y = 112 - u * 10
        c.dither(disc(x, y, 1 + u * 3), '#d8c08a', 'chk' if u < 0.6 else 'q', ph=i)
    # cavalo (puxando à direita)
    hb = int(round(1.0 * sn(t, 0, 1)))
    hor = Lay(44, 48)
    sw_ = 4 * sn(t, 0)
    def leg(x, ph, far):
        fx = x + sw_ * (1 if ph else -1) * 1.0
        col = '#5a3620' if far else '#7a4a2a'
        hor.line((x, 25), (x + (fx - x) * 0.5, 34), col, 3)
        hor.line((x + (fx - x) * 0.5, 34), (fx, 44 - (1 if (sw_ * (1 if ph else -1)) > 1.5 else 0)), col, 2)
        hor.rect(fx - 1, 44, fx + 1, 46, '#1a1008')
    leg(10, 0, True); leg(26, 1, True)
    hor.poly([(24, 8), (30, 4), (36, 14), (32, 22), (25, 22)], '#7a4a2a')
    hor.ell(17, 20, 12, 7, '#7a4a2a'); hor.dither(ellm(17, 22, 9, 3), '#5a3620', 'chk') if False else None
    hor.ell(15, 18, 9, 4, '#9a6238')
    hor.poly([(30, 5), (38, 6), (42, 14), (38, 17), (33, 13)], '#8a5630'); hor.rect(40, 12, 42, 15, '#4a2c18'); hor.px(37, 8, '#10080a')
    hor.poly([(28, 2), (33, 1), (31, 5)], '#2a1a10'); hor.poly([(24, 6), (29, 4), (30, 16), (26, 18)], '#2a1a10')
    hor.poly([(6, 16), (0, 20 + hb), (1, 30), (6, 24)], '#2a1a10')
    leg(8, 1, False); leg(24, 0, False)
    hor.rect(14, 12, 22, 16, '#6a2c1c'); hor.rect(14, 12, 22, 13, '#9a3c28')
    c.put(hor.im, 82, 62 + hb // 2, outline='#1a1008')
    c.line((84, 84), (76, 96), '#5a3a1e', 2)
    # mercador à frente, balançando lanterna
    mer = person('#8a3a8a', '#6c2c6c', '#3a2c20', hat='#c8a050', bob=int(round(0.8 * sn(t, 0.7))), arms=(-int(2 + 2 * sn(t, 0)), 0))
    c.put(mer, 98, 90, outline='#10101a')
    ang = 0.35 * sn(t, 0.0)
    lx0, ly0 = 22, 66 + bounce
    lx1, ly1 = lx0 + 12 * math.sin(ang), ly0 + 12 * math.cos(ang)
    c.line((lx0, ly0), (lx1, ly1), '#2a1a0e')
    c.rect(lx1 - 3, ly1, lx1 + 3, ly1 + 7, '#2a1a0e'); c.rect(lx1 - 2, ly1 + 1, lx1 + 2, ly1 + 6, '#ffd868' if f % 4 else '#f6c842')
    glow(c, lx1, ly1 + 3, 11 + int(round(sn(t, 1))), '#ffe8a0', 'q')
    c.vignette()
    return c.im


def evento_tempestade(f):
    t = 2 * math.pi * f / NF
    flash = f in (3, 4, 9)
    c = Canvas('#000000')
    if flash:
        c.sky(0, 80, ['#6a6a98', '#8a8ab8', '#aaaad0', '#c8c8e0'])
    else:
        c.sky(0, 80, ['#1c1c30', '#2a2a46', '#3a3a5a', '#4c4c6e', '#5e5e80'])
    # nuvens pesadas (balançando suavemente)
    for i, (x, y, s) in enumerate(((16, 14, 1.2), (52, 8, 1.4), (92, 16, 1.3), (118, 8, 1.0), (30, 30, 1.0), (76, 32, 1.1))):
        ox = 2.5 * sn(t, i * 1.2)
        for dx, dy, r in ((0, 0, 11), (12, 3, 9), (-12, 3, 8), (5, -4, 9)):
            c.ell(x + ox + dx * s, y + dy * s, r * s, r * s * 0.65, '#34344e' if not flash else '#9090b8')
        c.dither(ellm(x + ox, y + 6 * s, 20 * s, 4 * s), '#24243a' if not flash else '#7a7aa0', 'chk')
        c.dither(ellm(x + ox - 4 * s, y - 4 * s, 9 * s, 4 * s), '#4a4a68' if not flash else '#c0c0dc', 'chk')
    # raio
    if f in (3, 4, 9):
        bx = (86, 86, 30)[(3, 4, 9).index(f)]
        pts = [(bx, 26)]
        rr = random.Random(f * 7 + 1)
        y = 26; x = bx
        while y < 88:
            y += rr.randint(6, 10); x += rr.randint(-8, 8)
            pts.append((x, y))
        for w_, col in ((5, '#9aa0ff'), (3, '#e8ecff'), (1, '#ffffff')):
            for a, b in zip(pts[:-1], pts[1:]):
                c.line(a, b, col, w_)
        # ramificação
        mx, my = pts[3]
        c.line((mx, my), (mx + 12, my + 12), '#e8ecff', 1); c.line((mx + 12, my + 12), (mx + 14, my + 22), '#ffffff', 1)
        c.dither(disc(pts[-1][0], pts[-1][1], 9), '#e8ecff', 'q')
    elif f in (2, 10):
        c.px(86, 30, '#7a7ab8'); c.px(30, 34, '#7a7ab8')
    c.ridge(80, 5, [(0.06, 0.5, 1.0), (0.15, 1.0, 0.4)], '#1c2438' if not flash else '#4a5470', bottom=96)
    c.rect(0, 92, 127, 127, '#243428' if not flash else '#506a56')
    c.dither(YY >= 92, '#1a281e' if not flash else '#3a5240', 'chk')
    # poças com ondas (anéis crescentes)
    for (px_, py_, ph) in ((24, 114, 0), (98, 118, 4), (64, 122, 8)):
        c.ell(px_, py_, 18, 4, '#3a4a68' if not flash else '#8a9ac0')
        c.dither(ellm(px_ - 4, py_ - 1, 10, 2), '#6a7aa0', 'chk')
        for k in range(2):
            u = ((f + ph + k * 6) % 12) / 12
            rx = 2 + u * 14
            c.d.ellipse([px_ - rx + 4 * (k - .5), py_ - rx * 0.22, px_ + rx + 4 * (k - .5), py_ + rx * 0.22], outline=c.col('#a8b8d8'))
    # casinha
    c.rect(40, 74, 84, 108, '#7a5a3a'); c.rect(40, 74, 46, 108, '#5a3e26')
    for y in range(78, 108, 6):
        c.line((40, y), (84, y), '#5a3e26')
    c.poly([(34, 78), (62, 54), (90, 78)], '#a83a2c'); c.poly([(34, 78), (62, 54), (60, 78)], '#c8503c')
    c.poly([(34, 78), (62, 54), (90, 78)], '#a83a2c') if False else None
    for xx in range(38, 88, 6):
        c.line((xx, 76), (xx + 1, 78), '#7a2a20')
    c.rect(50, 90, 58, 108, '#3a2616'); c.px(56, 100, '#ffd868')
    c.rect(66, 84, 78, 96, '#1a1208'); c.rect(67, 85, 77, 95, '#e8c060' if not flash else '#fff0b0')
    c.line((72, 84), (72, 96), '#3a2616'); c.line((66, 90), (78, 90), '#3a2616')
    c.rect(78, 56, 82, 66, '#6a6a78')
    smoke(c, 80, 56, f, 3, 16, '#6a6a80', '#4a4a60', rmax=4, drift=-10)
    # árvore dobrada pelo vento
    tr = Lay(36, 60)
    bend = 5 + 3 * sn(t, 0.0)
    tr.line((14, 59), (14 + bend * 0.4, 40), '#4a2c18', 4)
    tr.line((14 + bend * 0.4, 40), (14 + bend, 24), '#4a2c18', 3)
    for dx, dy, r in ((bend + 2, 12, 11), (bend - 8, 20, 8), (bend + 12, 20, 8), (bend + 4, 22, 9)):
        tr.ell(14 + dx, dy, r, r * .8, '#2a5a34')
    for dx, dy, r in ((bend - 1, 10, 6), (bend + 8, 16, 4)):
        tr.ell(14 + dx, dy, r, r * .7, '#3f7c46')
    # folhas voando
    c.put(tr.im, 96, 64, outline='#0c1410')
    for i in range(5):
        u = (f / NF + i / 5) % 1
        c.px(110 - u * 100 + hsh(i, 80) * 10, 60 + hsh(i, 81) * 30 + 5 * sn(t, i * 2, 2), '#5a9a50')
    # chuva (duas camadas, loop exato)
    for layer, (n, spd, ln, col) in enumerate(((46, 32, 7, '#8aa0d0'), (30, 40, 10, '#c0d0f0'))):
        for i in range(n):
            x0 = hsh(i, 90 + layer) * 150 - 10
            s = (hsh(i, 91 + layer) * 128 + f * spd) % 128 if spd == 32 else (hsh(i, 91 + layer) * 128 + f * 128 * 4 / 12 * 1.0) % 128
            x = x0 - s * 0.28
            c.line((x, s), (x - ln * 0.28, s - ln), col, 1)
    c.vignette()
    return c.im


# ================================================================= EXPEDIÇÕES
def expedicao_cripta(f):
    t = 2 * math.pi * f / NF
    c = Canvas('#000000')
    c.sky(0, 80, ['#0a0e22', '#141a38', '#202a50', '#2e3c66'])
    stars(c, f, 18, 40, seed=21)
    moon(c, 100, 22, 8, halo='#2e3c66')
    c.ridge(66, 8, [(0.05, 0.4, 1.0), (0.12, 2.0, 0.4)], '#161c36', bottom=96)
    # árvores mortas
    for (x, h, s) in ((10, 50, 1), (118, 56, -1)):
        d = Lay(30, 64)
        d.line((15, 63), (15, 24), '#1a1420', 5)
        d.line((15, 40), (4 + 2 * sn(t, x), 22), '#1a1420', 2); d.line((15, 34), (26 + 2 * sn(t, x + 1), 16), '#1a1420', 2)
        d.line((15, 28), (12, 10), '#1a1420', 2); d.line((4, 22), (1, 14), '#1a1420', 1)
        c.put(d.im, x - 15, 102 - 62, outline='#080a16', flip=s < 0)
    c.rect(0, 94, 127, 127, '#2a3a38'); c.dither(YY >= 94, '#1e2a2c', 'chk')
    drift(c, 4, 60, '#2e3c66', '#243258', f, thr=0.2, seed=5)
    # mausoléu
    c.rect(22, 50, 106, 104, '#7a8294'); c.rect(22, 50, 30, 104, '#5a6274'); c.rect(98, 50, 106, 104, '#5a6274')
    for y in range(56, 104, 8):
        c.line((22, y), (106, y), '#646c80')
        for xx in range(30 + (y // 8 % 2) * 6, 98, 12):
            c.line((xx, y), (xx, y + 8), '#646c80')
    c.dither(ellm(64, 80, 40, 22) & (YY > 70), '#9aa2b4', 'q')
    # frontão
    c.poly([(16, 52), (64, 22), (112, 52)], '#9098aa'); c.poly([(16, 52), (64, 22), (64, 52)], '#a8b0c0')
    c.poly([(26, 50), (64, 28), (102, 50)], '#6a7286')
    c.rect(14, 50, 114, 55, '#a8b0c0'); c.rect(14, 53, 114, 55, '#6a7286')
    # coroa/caveira
    c.ell(64, 40, 6, 6, '#d8dce8'); c.rect(60, 44, 68, 48, '#d8dce8'); c.rect(60, 38, 62, 41, '#1a1220'); c.rect(66, 38, 68, 41, '#1a1220'); c.px(64, 43, '#1a1220')
    c.rect(61, 46, 61, 48, '#1a1220'); c.rect(64, 46, 64, 48, '#1a1220'); c.rect(67, 46, 67, 48, '#1a1220')
    # colunas
    for cx_ in (38, 90):
        c.rect(cx_ - 4, 55, cx_ + 4, 104, '#aab2c4'); c.rect(cx_ - 4, 55, cx_ - 2, 104, '#c8d0e0'); c.rect(cx_ + 2, 55, cx_ + 4, 104, '#7a8296')
        c.rect(cx_ - 6, 55, cx_ + 6, 58, '#c8d0e0'); c.rect(cx_ - 6, 101, cx_ + 6, 104, '#c8d0e0')
    # porta escura com olhos
    c.rect(50, 66, 78, 104, '#0a0610'); c.ell(64, 66, 14, 10, '#0a0610'); c.rect(50, 66, 78, 70, '#0a0610')
    c.d.arc([50, 56, 78, 76], 180, 360, fill=c.col('#aab2c4'), width=2)
    c.dither(YY > 0, '#00000000', 'chk') if False else None
    for (ex, ey, ph, col) in ((57, 84, 0, '#ff4a3a'), (71, 84, 0, '#ff4a3a'), (60, 94, 5, '#7aff7a'), (68, 94, 5, '#7aff7a')):
        on = ((f + ph) % 12) not in (0, 1, 2, 3) if ph == 0 else ((f + ph) % 12) not in (7, 8, 9)
        if on:
            c.rect(ex - 1, ey, ex + 1, ey + 1, col); c.px(ex, ey - 1, '#ffd0c0') if col == '#ff4a3a' else None
            c.dither(disc(ex, ey, 4), '#6a1a22' if col == '#ff4a3a' else '#1a5a2a', 'q')
    # degraus
    for i in range(3):
        c.rect(44 - i * 4, 104 + i * 4, 84 + i * 4, 107 + i * 4, '#8a92a6'); c.rect(44 - i * 4, 106 + i * 4, 84 + i * 4, 107 + i * 4, '#5a6274')
    # tochas verdes
    for tx in (46, 82):
        c.rect(tx - 1, 76, tx + 1, 88, '#4a3a2a')
        c.rect(tx - 3, 74, tx + 3, 76, '#2a2230')
        flame(c, tx, 75, 7, 11, f, tx * 0.3, cols=['#0a5a4a', '#18a878', '#5af0a0', '#d8ffe0', '#ffffff'], tongues=2)
        glow(c, tx, 72, 14 + int(round(sn(t, tx))), '#2a8a7a', 'q')
    # lápides
    for (gx, gy, s) in ((14, 108, 1), (114, 110, 1), (100, 118, 1), (30, 120, 1)):
        c.rect(gx - 5, gy - 8, gx + 5, gy + 6, '#8a92a6'); c.ell(gx, gy - 8, 5, 4, '#8a92a6'); c.rect(gx - 5, gy - 8, gx - 3, gy + 6, '#aab2c4')
        c.line((gx, gy - 6), (gx, gy), '#5a6274'); c.line((gx - 2, gy - 4), (gx + 2, gy - 4), '#5a6274')
    # névoa em camadas
    for k, (yy_, rx, col, pat) in enumerate(((112, 56, '#6a7a9a', 'chk'), (120, 70, '#8a9ab8', 'q'), (104, 46, '#4a5a7a', 'q'))):
        for j in range(4):
            x = 20 + j * 30 + 8 * sn(t, k * 1.3 + j * 1.9)
            c.dither(ellm(x, yy_ + 3 * sn(t, j + k), 22, 5), col, pat, ph=k)
    drift(c, 106, 127, '#9aaac4', '#6a7a9a', f, thr=0.3, speed=-4, seed=4)
    # morcego
    bx = 20 + 80 * (0.5 + 0.5 * sn(t, 0)); by = 26 + 10 * sn(t, 1, 2)
    fl = int(round(3 * sn(t, 0, 4)))
    c.poly([(bx, by), (bx - 6, by - 3 + fl), (bx - 9, by + 1), (bx - 4, by + 1)], '#0a0610'); c.poly([(bx, by), (bx + 6, by - 3 + fl), (bx + 9, by + 1), (bx + 4, by + 1)], '#0a0610'); c.rect(bx - 1, by - 1, bx + 1, by + 2, '#0a0610')
    c.vignette()
    return c.im


def expedicao_floresta(f):
    t = 2 * math.pi * f / NF
    c = Canvas('#000000')
    c.sky(0, 70, ['#08142a', '#102440', '#1a3a50', '#2a5058'])
    stars(c, f, 20, 36, seed=31)
    moon(c, 64, 24, 11, halo='#2a5058')
    drift(c, 4, 56, '#2a5058', '#1e3e50', f, thr=0.2, seed=7)
    c.ridge(60, 8, [(0.05, 0.0, 1.0), (0.13, 1.0, 0.4)], '#0e2638', bottom=96)
    # fileira de pinheiros do fundo
    for i in range(9):
        x = 6 + i * 15; h = 40 + (i * 7 % 13)
        c.put(pine(20, h, sway=1.4 * sn(t, i * 0.8), c1='#0a2420', c2='#103430', c3='#18483c'), x - 10, 88 - h + 3, outline='#05100e')
    c.rect(0, 86, 127, 127, '#1e3e30'); c.dither(YY >= 86, '#16301f', 'chk')
    # caminho
    c.poly([(46, 127), (84, 127), (72, 86), (58, 86)], '#5e5a48'); c.poly([(46, 127), (56, 127), (60, 86), (58, 86)], '#7a7660')
    c.dither(ellm(64, 110, 20, 10), '#9a9a80', 'q')  # luz da lua
    for i in range(14):
        c.px(52 + hsh(i, 5) * 22 - (i % 5), 90 + i * 2.6, '#8a8670')
    # árvores grandes frontais (copas balançando)
    for (bx, th, s) in ((14, 96, 1), (114, 100, -1)):
        tr = Lay(56, 128)
        tr.poly([(18, 127), (22, 40), (34, 40), (40, 127)], '#3a2418'); tr.poly([(18, 127), (22, 40), (26, 40), (26, 127)], '#523420')
        tr.poly([(14, 127), (20, 112), (24, 127)], '#3a2418'); tr.poly([(36, 127), (40, 112), (44, 127)], '#3a2418')
        for k in range(6):
            tr.line((22 + k % 2 * 4, 50 + k * 12), (24 + k % 2 * 4, 56 + k * 12), '#241408')
        c.put(tr.im, bx - 28, 2 + 0, outline='#0a0806', flip=s < 0)
        for i, (dx, dy, r) in enumerate(((0, 28, 22), (-14, 40, 16), (14, 38, 17), (-6, 20, 14), (10, 18, 13))):
            ox = (2.2 if s > 0 else -2.2) * sn(t, i * 0.9 + 0.5)
            xx_ = bx + dx * (1 if s > 0 else -1) + ox
            c.ell(xx_, dy, r, r * 0.82, '#16482c')
        for i, (dx, dy, r) in enumerate(((-4, 22, 12), (8, 30, 10), (-12, 38, 8))):
            ox = (2.2 if s > 0 else -2.2) * sn(t, i * 0.9 + 0.5 + 1)
            c.ell(bx + dx * (1 if s > 0 else -1) + ox, dy, r, r * 0.75, '#25683c')
            c.dither(ellm(bx + (dx - 3) * (1 if s > 0 else -1) + ox, dy - 3, r * 0.5, r * 0.4), '#5aa850', 'q')
    drift(c, 92, 127, '#6a8a84', '#486a64', f, thr=0.0, speed=-4, seed=6)
    # pedra musgosa e cervo
    c.ell(92, 108, 12, 7, '#6a7280'); c.dither(ellm(92, 104, 10, 4), '#8a92a0', 'chk'); c.dither(ellm(96, 108, 8, 4), '#3a6a40', 'chk')
    deer = Lay(30, 34)
    ear = int(round(2 * max(0, sn(t, 0, 1) - 0.6) * 2))
    deer.ell(14, 17, 8, 5, '#9a6a3a'); deer.rect(8, 20, 10, 32, '#7a4e2a'); deer.rect(18, 20, 20, 32, '#7a4e2a'); deer.rect(8, 30, 10, 32, '#2a1a10'); deer.rect(18, 30, 20, 32, '#2a1a10')
    deer.rect(12, 20, 13, 30, '#8a5a30') if False else None
    deer.poly([(20, 14), (24, 5), (27, 6), (26, 14)], '#9a6a3a'); deer.rect(24, 3, 28, 8, '#b07a44'); deer.px(27, 5, '#10100a')
    deer.line((25, 3), (25 - ear, -0), '#7a4e2a') if False else None
    deer.rect(23 - ear, 0, 24 - ear, 3, '#7a4e2a'); deer.rect(26, 0, 27 + ear, 2, '#7a4e2a')
    deer.line((25, 3), (22, -0), '#d8c8a0'); deer.line((27, 3), (29, 0), '#d8c8a0')
    deer.px(10, 14, '#e8d8b0'); deer.px(14, 13, '#e8d8b0'); deer.px(12, 16, '#e8d8b0')
    c.put(deer.im, 66, 80, outline='#0a0806')
    # cogumelos brilhantes
    for (mx, my) in ((40, 112), (46, 118), (104, 120), (22, 116)):
        c.rect(mx, my - 2, mx, my + 1, '#d8e8d0'); c.ell(mx, my - 3, 3, 2, '#3ad8c8' if (mx % 2) else '#78e8a0')
        c.dither(disc(mx, my - 3, 6), '#1a6a60', 'q')
    # folhas caindo (wrap 96)
    for i in range(12):
        x = 12 + hsh(i, 100) * 104 + 6 * sn(t, hsh(i, 101) * 6.28 + 0, 1)
        y = (hsh(i, 102) * 96 + f * 8) % 96 + 6
        c.px(x, y, '#8acc58'); c.px(x + 1, y + 1, '#5a9a40')
    # vaga-lumes (curvas fechadas)
    for i in range(14):
        a = hsh(i, 110) * 6.28
        x = 14 + hsh(i, 111) * 100 + 8 * math.sin(t + a) + 4 * math.sin(2 * t + a * 2)
        y = 70 + hsh(i, 112) * 44 + 5 * math.cos(t + a * 1.3)
        b = sn(t, a * 3)
        if b > -0.3:
            c.px(x, y, '#f4f48a' if b > 0.4 else '#b8c850')
            if b > 0.75:
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    c.px(x + dx, y + dy, '#8a9a38')
    c.vignette()
    return c.im


def expedicao_mina(f):
    t = 2 * math.pi * f / NF
    c = Canvas('#000000')
    c.rect(0, 0, 127, 127, '#3a2e28')
    # rocha texturizada
    for i in range(160):
        x, y = hsh(i, 120) * 126, hsh(i, 121) * 126
        c.rect(x, y, x + 3 + (i % 3), y + 1 + (i % 2), '#4a3e36' if i % 2 else '#2a201c')
    for i in range(50):
        x, y = hsh(i, 122) * 126, hsh(i, 123) * 126
        c.px(x, y, '#5a4c42'); c.px(x + 1, y, '#5a4c42')
    # túnel
    c.poly([(30, 100), (30, 40), (44, 24), (84, 24), (98, 40), (98, 100)], '#0a0608')
    # profundidade: brilho distante
    pulse = 0.5 + 0.5 * sn(t, 0)
    c.dither(ellm(64, 62, 14 + int(3 * pulse), 18 + int(3 * pulse)), '#4a3a1c', 'chk')
    c.dither(ellm(64, 62, 8 + int(2 * pulse), 12 + int(2 * pulse)), '#8a6a2a', 'chk')
    c.fill(ellm(64, 62, 4, 7), '#f6d070')
    # trilhos em perspectiva
    c.poly([(54, 62), (74, 62), (96, 104), (32, 104)], '#1e1410') if False else None
    for yy_ in range(66, 104, 6):
        k = (yy_ - 62) / 42.0
        c.line((64 - 10 - k * 24, yy_), (64 + 10 + k * 24, yy_), '#4a3018', 2)
    c.line((58, 62), (30, 104), '#a0a0b0', 1); c.line((70, 62), (98, 104), '#a0a0b0', 1)
    c.line((59, 62), (31, 104), '#6a6a78', 1); c.line((71, 62), (99, 104), '#6a6a78', 1)
    # chão da frente
    c.rect(0, 104, 127, 127, '#4a3a2e'); c.dither(YY >= 104, '#382a22', 'chk')
    c.line((32, 104), (14, 127), '#a0a0b0', 1); c.line((96, 104), (114, 127), '#a0a0b0', 1)
    for yy_ in range(108, 127, 6):
        k = (yy_ - 104) / 24.0
        c.line((32 - k * 18 - 6, yy_), (96 + k * 18 + 6, yy_), '#5a3a1c', 2)
    # estrutura de madeira
    for (x0, x1) in ((20, 30), (98, 108)):
        c.rect(x0, 30, x1, 106, '#7a5028'); c.rect(x0, 30, x0 + 2, 106, '#a07038'); c.rect(x1 - 2, 30, x1, 106, '#4a2e18')
        for y in range(36, 106, 9):
            c.line((x0 + 3, y), (x1 - 3, y + 1), '#5a3a1c')
    c.rect(16, 20, 112, 32, '#7a5028'); c.rect(16, 20, 112, 22, '#a07038'); c.rect(16, 30, 112, 32, '#4a2e18')
    for x in range(22, 110, 14):
        c.line((x, 22), (x, 30), '#5a3a1c')
    c.poly([(30, 32), (44, 32), (30, 46)], '#6a4422'); c.poly([(98, 32), (84, 32), (98, 46)], '#6a4422')
    # placa
    c.rect(52, 8, 76, 18, '#a07038'); c.rect(52, 8, 76, 9, '#c89048'); c.line((64, 18), (64, 20), '#4a2e18')
    c.px(58, 13, '#2a1a0e'); c.rect(60, 11, 62, 15, '#2a1a0e'); c.px(66, 12, '#2a1a0e'); c.rect(68, 13, 70, 14, '#2a1a0e')
    # lanterna balançando
    ang = 0.28 * sn(t, 0)
    lx0, ly0 = 36, 32
    lx1, ly1 = lx0 + 14 * math.sin(ang), ly0 + 14 * math.cos(ang)
    c.line((lx0, ly0), (lx1, ly1), '#2a1a0e')
    c.rect(lx1 - 4, ly1, lx1 + 4, ly1 + 9, '#2a1a0e'); c.rect(lx1 - 3, ly1 + 1, lx1 + 3, ly1 + 8, '#f6d070' if f % 3 else '#ffe898')
    c.rect(lx1 - 1, ly1 + 3, lx1 + 1, ly1 + 6, '#ffffff')
    glow(c, lx1, ly1 + 4, 16 + int(round(1.5 * sn(t, 1, 2))), '#c89048', 'q'); glow(c, lx1, ly1 + 4, 9, '#f6d070', 'chk')
    # cristais azuis na rocha
    for (cx_, cy_, h, ph) in ((8, 56, 12, 0), (6, 80, 9, 3), (121, 70, 12, 6), (118, 94, 8, 9)):
        d = Lay(14, 18)
        d.poly([(2, 17), (5, 17 - h), (8, 17)], '#2a64c8'); d.poly([(6, 17), (9, 17 - h * 0.7), (12, 17)], '#4a94f0'); d.poly([(2, 17), (5, 17 - h), (5, 17)], '#7ac4ff')
        c.put(d.im, cx_ - 7, cy_ - 14, outline='#0a1030')
        if ((f + ph) % 12) in (0, 1):
            c.px(cx_ - 1, cy_ - 12, '#ffffff'); c.px(cx_ - 2, cy_ - 12, '#cfe8ff'); c.px(cx_, cy_ - 12, '#cfe8ff'); c.px(cx_ - 1, cy_ - 13, '#cfe8ff'); c.px(cx_ - 1, cy_ - 11, '#cfe8ff')
    drift(c, 28, 104, '#6a5030', '#3a2a1c', f, thr=0.1, seed=8, mask=(XX >= 32) & (XX <= 96))
    # vagoneta com minério
    sh = int(round(0.9 * sn(t, 0, 2)))
    cart = Lay(40, 28)
    cart.poly([(2, 4), (38, 4), (34, 22), (6, 22)], '#6a5a68'); cart.rect(2, 4, 38, 7, '#8a7a88'); cart.poly([(6, 22), (34, 22), (36, 24), (4, 24)], '#3a2e38')
    cart.line((10, 9), (10, 20), '#4a3e48'); cart.line((20, 9), (20, 20), '#4a3e48'); cart.line((30, 9), (30, 20), '#4a3e48')
    for (ox_, oy_, col) in ((8, 0, '#f6d070'), (14, -1, '#7ac4ff'), (21, 0, '#f6d070'), (27, -1, '#e04a6a'), (33, 1, '#7ac4ff')):
        cart.ell(ox_ + 1, oy_ + 4, 4, 3, '#4a3e48'); cart.ell(ox_, oy_ + 3, 3, 2, col)
    c.put(cart.im, 22, 90 + sh, outline='#10080a')
    for wx_ in (30, 54):
        wcx, wcy = wx_, 117 + sh
        c.ell(wcx, wcy, 5, 5, '#2a2430'); c.ell(wcx, wcy, 3, 3, '#7a7a88'); c.px(wcx + 2 * math.cos(t * 2), wcy + 2 * math.sin(t * 2), '#d0d0e0')
        c.px(wcx, wcy, '#2a2430')
    # faíscas dos trilhos/picareta
    for i in range(8):
        u = (f / NF * 1 + i / 8) % 1
        x = 34 + (i % 3) * 3 + u * (18 + i * 2) * (1 if i % 2 else -0.4) + 8; y = 119 - 18 * math.sin(math.pi * u) * 1.0
        c.px(x, y, '#ffe898' if u < 0.5 else '#f58a22')
    # mineiro com picareta (direita)
    swing = sn(t, 0)
    mn = person('#5a7ac0', '#46609c', '#3a2c20', hat='#c8a028', bob=0, arms=(-3, -3))
    c.put(mn, 82, 86 + 0, outline='#0a0608', flip=True)
    ang = -1.1 + 1.9 * (0.5 + 0.5 * math.sin(t - 1.2))
    px_, py_ = 84 - 2, 100
    ex, ey = px_ - 15 * math.cos(ang) * -1 * -1, py_ - 15 * math.sin(ang)
    ex, ey = px_ - 14 * math.cos(ang), py_ - 14 * math.sin(ang)
    c.line((px_, py_), (ex, ey), '#7a5028', 2)
    c.poly([(ex, ey - 3), (ex - 5, ey + 1), (ex, ey + 3)], '#a8a8b8') if False else None
    c.line((ex - 2, ey - 3), (ex + 2, ey + 3), '#c0c0d0', 2)
    if abs(sn(t, -1.2 + 1.57)) < 0.25 and sn(t, -1.2) > 0:
        pass
    # poeira caindo
    for i in range(8):
        y = (hsh(i, 130) * 96 + f * 8) % 96 + 10
        c.px(24 + hsh(i, 131) * 80, y, '#6a5a50')
    c.vignette()
    return c.im


def expedicao_pantano(f):
    t = 2 * math.pi * f / NF
    c = Canvas('#000000')
    c.sky(0, 60, ['#0a1e1c', '#12302a', '#1e463a', '#2e6048'])
    moon(c, 96, 26, 10, c1='#e8f0c0', c2='#c0d098', c3='#9ab078', halo='#2e6048')
    stars(c, f, 10, 30, seed=41, cols=('#e8f8d0', '#a8c8a0', '#6a9a80'))
    c.ridge(58, 4, [(0.08, 0.2, 1.0), (0.2, 1.0, 0.4)], '#0e2a24', bottom=70)
    # água
    c.rect(0, 62, 127, 127, '#1a4034')
    for y in range(62, 127, 2):
        k = (y - 62) // 2
        c.dither((YY == y) & (XX >= 0), '#24584a', 'q', ph=k * 3 + (f if k % 2 else -f))
    c.dither(YY >= 90, '#12302a', 'chk')
    # reflexo lunar
    for i in range(7):
        y = 64 + i * 5
        c.line((96 - 6 + i % 3 - 2 * sn(t, i), y), (96 + 6 + 2 * sn(t, i + 1), y), '#9ab078' if i < 3 else '#4a7a60')
    # margens/lamas
    c.ell(20, 126, 40, 10, '#2a4a28'); c.ell(110, 128, 34, 10, '#2a4a28')
    c.dither(ellm(20, 122, 30, 4), '#486a34', 'chk'); c.dither(ellm(110, 124, 26, 4), '#486a34', 'chk')
    # vitórias-régias
    for (lx, ly, r) in ((52, 98, 8), (78, 108, 9), (36, 112, 7), (96, 94, 6)):
        c.ell(lx, ly, r, r * 0.38, '#3a8a40'); c.dither(ellm(lx - 1, ly - 1, r * 0.6, r * 0.2), '#68b858', 'chk')
        c.line((lx, ly), (lx + r, ly + 1), '#1a4034')
        if lx in (78, 36):
            c.px(lx - 2, ly - 3, '#f8a8d8'); c.px(lx - 1, ly - 4, '#ffd8f0'); c.px(lx - 3, ly - 4, '#d878b0')
    # árvores mortas com musgo
    for (x, s, hh) in ((16, 1, 84), (108, -1, 90), (62, 1, 60)):
        d = Lay(50, 100)
        d.poly([(20, 99), (22, 30), (30, 30), (32, 99)], '#2a2018'); d.poly([(20, 99), (22, 30), (25, 30), (25, 99)], '#403020')
        d.line((24, 50), (6 + 1.5 * sn(t, x), 30), '#2a2018', 3); d.line((6 + 1.5 * sn(t, x), 30), (2, 18), '#2a2018', 2)
        d.line((28, 44), (44 + 1.5 * sn(t, x + 1), 24), '#2a2018', 3); d.line((26, 34), (30, 10), '#2a2018', 2)
        # musgo pendurado
        for k, (mx, my) in enumerate(((8, 31), (14, 40), (38, 30), (44, 26), (28, 20))):
            ln = 12 + (k * 5) % 9
            for j in range(ln):
                ox = int(round(1.6 * sn(t, k * 1.7 - j * 0.35)))
                d.px(mx + ox, my + j, '#4a7a48' if j % 3 else '#6a9a58')
        sc = 1
        if hh > 70:
            c.put(d.im, x - 25, 118 - 100 + 8, outline='#060e0c', flip=s < 0)
        else:
            c.put(d.im, x - 25, 74 - 100 + 38, outline='#060e0c', flip=s < 0)
    # juncos balançando
    for i in range(16):
        x = 4 + i * 8 + (i * 3 % 5); y = 120 - (i * 7 % 10)
        for j in range(10):
            c.px(x + int(round(1.3 * sn(t, i * 0.9) * (j / 10) ** 1.5)), y - j, '#3a6a38' if j % 3 else '#5a9a50')
        c.rect(x - 1 + int(round(1.3 * sn(t, i * 0.9))), y - 12, x + int(round(1.3 * sn(t, i * 0.9))), y - 9, '#5a3a20')
    # olhos de sapo/crocodilo na água
    for (ex, ey, ph) in ((70, 84, 0), (74, 84, 0)):
        if f not in (5, 6):
            c.rect(ex, ey, ex + 1, ey + 1, '#e8e84a'); c.px(ex, ey, '#10100a')
    c.ell(72, 86, 6, 1, '#12302a') if False else None
    for r_ in range(3):
        u = ((f + r_ * 4) % 12) / 12
        c.d.ellipse([72 - 3 - u * 10, 87 - 1 - u * 2, 72 + 4 + u * 10, 87 + 1 + u * 2], outline=c.col('#4a7a60'))
    # bolhas (periódicas)
    for i in range(7):
        u = (f / NF + i / 7) % 1
        bx = 30 + hsh(i, 140) * 70 + 2 * sn(t, i)
        by = 120 - u * 30
        r = 1 + u * 1.2
        if u < 0.9:
            c.d.ellipse([bx - r, by - r, bx + r, by + r], outline=c.col('#8ad8b8'))
            c.px(bx - r * .4, by - r * .4, '#ffffff')
    # fogo-fátuo
    wx = 64 + 30 * math.cos(t) * 0.8 + 6 * sn(t, 0, 3); wy = 52 + 6 * math.sin(2 * t) + 4 * sn(t, 1, 3)
    c.dither(disc(wx, wy, 12 + int(round(sn(t, 0, 2))), ), '#2a8a8a', 'q'); c.dither(disc(wx, wy, 7), '#5ae0d0', 'chk')
    c.ell(wx, wy, 3, 3, '#b8fff0'); c.px(wx, wy, '#ffffff')
    for i in range(1, 6):
        tt = t - i * 0.18
        c.px(64 + 30 * math.cos(tt) * 0.8 + 6 * math.sin(3 * tt), 52 + 6 * math.sin(2 * tt) + 4 * math.sin(3 * tt + 1), '#5ae0d0' if i < 3 else '#2a8a8a')
    # névoa
    for k, (yy_, col, pat) in enumerate(((70, '#4a7a6a', 'q'), (88, '#6a9a88', 'q'), (112, '#4a7a6a', 'chk'))):
        for j in range(4):
            x = 14 + j * 36 + 10 * sn(t, k * 1.7 + j * 2.2)
            c.dither(ellm(x, yy_ + 2 * sn(t, j * 1.3 + k), 24, 4), col, pat, ph=k + j)
    c.vignette()
    return c.im


def expedicao_ruinas(f):
    t = 2 * math.pi * f / NF
    c = Canvas('#000000')
    c.sky(0, 80, ['#3a2a58', '#6a3e70', '#b0586a', '#e8845a', '#f6b872', '#fbe0a0'])
    c.ell(40, 66, 14, 14, '#fff0c0'); c.dither(disc(40, 66, 20), '#fbe0a0', 'chk'); c.dither(disc(40, 66, 28), '#f6b872', 'q')
    # raios de luz oscilando
    for k in range(4):
        a0 = -0.15 + k * 0.28 + 0.03 * sn(t, k * 1.5)
        pts = [(40, 66), (40 + 130 * math.cos(a0 - 0.05) * 1, 66 + 130 * math.sin(a0 - 0.05)), (40 + 130 * math.cos(a0 + 0.05), 66 + 130 * math.sin(a0 + 0.05))]
        m = Image.new('L', (W, H), 0); ImageDraw.Draw(m).polygon([(int(a), int(b)) for a, b in pts], fill=255)
        c.dither((np.array(m) > 0) & (YY < 100), '#fbe0a0', 'q', ph=f + k)
    drift(c, 4, 64, '#b0587a', '#8a4672', f, thr=0.1)
    drift(c, 40, 76, '#f6b872', '#e8845a', f, thr=0.3, speed=-4, seed=1)
    c.ridge(70, 8, [(0.05, 1.0, 1.0), (0.14, 0.5, 0.4)], '#4a3060', bottom=100)
    c.ridge(80, 5, [(0.08, 2.0, 1.0), (0.2, 1.0, 0.4)], '#3a2850', bottom=100)
    c.rect(0, 92, 127, 127, '#5a5a48'); c.dither(YY >= 92, '#484838', 'chk')
    # lajes
    for i in range(7):
        c.line((0, 98 + i * 5), (127, 98 + i * 5 + (i % 2)), '#3a3a30')
    for i in range(18):
        c.px(hsh(i, 150) * 126, 94 + hsh(i, 151) * 32, '#8a8a70')
    # grama
    for i in range(36):
        gx = int(hsh(i, 152) * 126); gy = 96 + int(hsh(i, 153) * 28)
        sw = int(round(1.4 * sn(t, i * 0.7)))
        c.px(gx + sw, gy - 3, '#7aa850'); c.px(gx, gy - 2, '#7aa850'); c.px(gx, gy - 1, '#3a6a30')
    # arco quebrado ao fundo
    def column(x, top, bot, w, broken=False):
        c.rect(x - w, top, x + w, bot, '#c8c0a8'); c.rect(x - w, top, x - w + 2, bot, '#e8e0c8'); c.rect(x + w - 3, top, x + w, bot, '#8a8470')
        for y in range(top + 4, bot, 8):
            c.line((x - w, y), (x + w, y), '#9a9480')
        c.rect(x - w - 3, bot - 4, x + w + 3, bot, '#b0a890'); c.rect(x - w - 3, bot - 4, x - w + 1, bot, '#d0c8b0')
        if broken:
            c.poly([(x - w, top), (x - 2, top - 5), (x + 1, top + 2), (x + w, top - 3), (x + w, top)], '#c8c0a8')
        else:
            c.rect(x - w - 3, top - 4, x + w + 3, top, '#d0c8b0'); c.rect(x - w - 3, top - 4, x + w + 3, top - 3, '#f0e8d0')
    column(24, 46, 100, 6); column(74, 40, 100, 6); column(100, 62, 100, 6, broken=True)
    # arco entre colunas 24 e 74
    c.d.arc([24 - 6, 26, 74 + 6, 66], 180, 360, fill=c.col('#c8c0a8'), width=6) if False else None
    c.rect(18, 30, 80, 42, '#c8c0a8'); c.rect(18, 30, 80, 32, '#f0e8d0'); c.rect(18, 40, 80, 42, '#8a8470')
    c.rect(28, 42, 38, 46, '#00000000') if False else None
    c.poly([(48, 42), (54, 42), (50, 48)], '#00000000') if False else None
    # vão quebrado: remove parte do friso (mostra céu) 
    a = c.arr(); sky_pix = hx('#fbe0a0')
    for xx_, yy_ in ((46, 30), (47, 30), (48, 30), (48, 31), (49, 32), (50, 33), (49, 36), (50, 36), (51, 37)):
        pass
    c.poly([(42, 30), (56, 30), (52, 36), (56, 42), (44, 42), (48, 36)], '#e8845a')
    c.dither(disc(0, 0, 0) | (XX >= 42) & (XX <= 56) & (YY >= 30) & (YY <= 36), '#f6b872', 'chk')
    # blocos caídos
    for (bx, by, w, h_) in ((50, 106, 14, 8), (8, 112, 12, 7), (108, 110, 14, 8), (84, 118, 10, 6)):
        c.rect(bx, by, bx + w, by + h_, '#b8b098'); c.rect(bx, by, bx + w, by + 1, '#e0d8c0'); c.rect(bx, by + h_ - 2, bx + w, by + h_, '#7a7460'); c.rect(bx + w - 2, by, bx + w, by + h_, '#8a8470')
    c.ell(60, 118, 10, 3, '#6a6a56') if False else None
    # estandarte rasgado
    wv = [int(round(2 * sn(t, i * 0.6 - 0.0))) for i in range(10)]
    for i in range(10):
        c.line((74 + 2 * 0, 44 + i * 2), (74 + 0, 44 + i * 2), '#a82c3a') if False else None
    for i in range(14):
        yy_ = 46 + i
        ln = 8 - (i // 3) * 1 + (0 if i % 4 else -1)
        for j in range(ln):
            fl = int(round(1.8 * sn(t, j * 0.7 - 0.0 + i * 0.1)))
            c.px(80 + j, yy_ + fl, '#b8323a' if (i + j) % 5 else '#8a2430')
    c.line((80, 44), (80, 64), '#5a3a20', 1)
    # pássaros em círculo
    for i in range(3):
        a = t + i * 2.09
        bx = 70 + 40 * math.cos(a); by = 24 + 10 * math.sin(a) + i * 6
        w = int(round(2 * sn(t, i, 4)))
        c.px(bx - 1, by + w, '#2a1a34'); c.px(bx, by, '#2a1a34'); c.px(bx + 1, by + w, '#2a1a34')
    # poeira
    for i in range(22):
        u = (f / NF + hsh(i, 160)) % 1
        x = 8 + hsh(i, 161) * 112 + 10 * sn(t, hsh(i, 162) * 6.28) + 6 * u
        y = 108 - u * 70 * (0.4 + 0.6 * hsh(i, 163))
        c.px(x, y, '#e8d8a8' if u < 0.7 else '#a89878')
    c.vignette()
    return c.im


def expedicao_ruinas_qg(f):
    t = 2 * math.pi * f / NF
    c = Canvas()
    # chão: monte de escombros com base fixa em y=121
    c.ell(64, 116, 56, 9, '#4a4a42'); c.dither(ellm(64, 114, 50, 6), '#6a6a5c', 'chk')
    for i in range(20):
        c.px(14 + hsh(i, 170) * 100, 112 + hsh(i, 171) * 8, '#8a8a76')
    # muro quebrado esquerda
    def stone(x0, y0, x1, y1, a='#9a9a8c', b='#c4c4b4', s='#5e5e54'):
        c.rect(x0, y0, x1, y1, a); c.rect(x0, y0, x1, y0 + 1, b); c.rect(x1 - 1, y0, x1, y1, s); c.rect(x0, y1 - 1, x1, y1, s)
    # torre torre central quebrada
    for row in range(7):
        y0 = 62 + row * 8
        for k in range(4):
            xo = 46 + k * 9 + (row % 2) * 4
            if xo + 9 <= 84 + 2:
                stone(xo, y0, min(xo + 9, 84), y0 + 8)
    stone(46, 62, 84, 62)
    # topo irregular (ameias quebradas)
    c.poly([(44, 62), (44, 56), (50, 56), (50, 52), (56, 52), (56, 58), (62, 58), (62, 54), (70, 54), (70, 60), (76, 60), (76, 56), (86, 56), (86, 62)], '#9a9a8c')
    for x0, y0, x1, y1 in ((44, 56, 50, 62), (50, 52, 56, 58), (62, 54, 70, 60), (76, 56, 86, 62)):
        c.rect(x0, y0, x1, y0 + 1, '#c4c4b4')
    # porta escura e arco
    c.rect(58, 92, 72, 118, '#0a0810'); c.ell(65, 92, 7, 6, '#0a0810')
    c.d.arc([57, 85, 73, 99], 180, 360, fill=c.col('#c4c4b4'), width=2)
    # brilho da fogueira interior
    c.dither(ellm(65, 112, 5, 4), '#d8461a', 'chk')
    flame(c, 65, 118, 6, 8, f, 0.3, tongues=2)
    # muro lateral
    for row in range(3):
        for k in range(4):
            stone(14 + k * 9 + (row % 2) * 4, 96 + row * 8, 14 + k * 9 + (row % 2) * 4 + 9, 104 + row * 8)
    for row in range(2):
        for k in range(3):
            stone(88 + k * 9 + (row % 2) * 3, 104 + row * 8, 88 + k * 9 + (row % 2) * 3 + 9, 112 + row * 8)
    # blocos soltos
    for (bx, by, w, h_) in ((8, 112, 10, 7), (102, 114, 11, 6), (36, 114, 9, 6), (84, 116, 8, 5)):
        stone(bx, by, bx + w, by + h_, '#8a8a7c', '#b4b4a4', '#52524a')
    # musgo
    for (mx, my, mw) in ((46, 63, 10), (14, 97, 8), (88, 105, 8), (62, 70, 4)):
        c.dither(ellm(mx + mw / 2, my + 2, mw / 2, 3), '#4a7a3a', 'chk')
    # mastro e bandeira rasgada
    c.rect(64, 20, 65, 54, '#5a3a20')
    for i in range(16):
        ln = 22 - i // 2 - (i % 3)
        for j in range(ln):
            fl = int(round((1.0 + j * 0.12) * sn(t, j * 0.5 - 0.0)))
            c.px(66 + j, 22 + i + fl, '#a82c3a' if (i + j) % 6 else '#7a1e2a')
    c.rect(63, 17, 66, 20, '#e8c442')
    # marcador "!" losango dourado flutuando
    by_ = 7 + int(round(3 * sn(t, 0)))
    for k in range(3):
        u = ((f + k * 4) % 12) / 12
        rr = 6 + u * 24
        ring = disc(110, by_ + 10, rr) & ~disc(110, by_ + 10, rr - 3)
        c.dither(ring, '#ffd24a' if u < 0.5 else '#e8a820', 'chk' if u < 0.6 else 'q', ph=k)
    c.dither(disc(110, by_ + 10, 12 + int(round(2 * sn(t, 0)))), '#ffd24a', 'q', ph=f % 2)
    m = Lay(20, 22)
    m.poly([(10, 0), (19, 10), (10, 20), (1, 10)], '#e8a820'); m.poly([(10, 2), (17, 10), (10, 18), (3, 10)], '#ffd24a'); m.poly([(10, 2), (3, 10), (10, 10)], '#fff0a0')
    m.rect(9, 5, 10, 11, '#6a3a10'); m.rect(9, 13, 10, 14, '#6a3a10')
    c.put(m.im, 100, by_, outline='#5a3410')
    if f % 6 in (0, 1):
        c.px(120, by_ + 2, '#ffffff'); c.px(121, by_ + 2, '#fff0a0'); c.px(119, by_ + 2, '#fff0a0'); c.px(120, by_ + 1, '#fff0a0'); c.px(120, by_ + 3, '#fff0a0')
    # fumaça fina
    smoke(c, 65, 94, f, 6, 44, '#9a96a0', '#6a666e', rmax=8, drift=10)
    # poeira
    for i in range(26):
        u = (f / NF + hsh(i, 180)) % 1
        xx_, yy_ = 10 + hsh(i, 181) * 108 + 8 * sn(t, i), 118 - u * 60
        c.rect(xx_, yy_, xx_ + 1, yy_ + 1, '#c8c4a8' if u < .6 else '#8a8670')
    # corvo
    cb = int(round(sn(t, 0, 3)))
    c.rect(26, 80 + (1 if f % 6 == 0 else 0), 31, 85, '#14101c'); c.rect(30, 78, 33, 81, '#14101c'); c.px(34, 79, '#e8a820'); c.px(32, 79, '#ffffff')
    return c.im


# ================================================================= ERA FUTURA
def futuro_castelo(f):
    t = 2 * math.pi * f / NF
    c = Canvas()
    pu = 0.5 + 0.5 * sn(t, 0)
    c.dither(ellm(64, 70, 50 + int(3 * pu), 40 + int(3 * pu)), '#3a70c8', 'q', ph=f % 2)
    # base
    c.ell(64, 119, 58, 7, '#3a4a50'); c.dither(ellm(64, 117, 52, 5), '#5a6a70', 'chk')
    ST1, ST2, ST3 = '#a4acb8', '#c8d0dc', '#6a7284'
    def wall(x0, y0, x1, y1):
        c.rect(x0, y0, x1, y1, ST1); c.rect(x0, y0, x0 + 3, y1, ST2); c.rect(x1 - 3, y0, x1, y1, ST3)
        for y in range(y0 + 5, y1, 7):
            c.line((x0, y), (x1, y), '#8a92a2')
            for xx in range(x0 + 4 + ((y // 7) % 2) * 5, x1, 10):
                c.line((xx, y), (xx, y + 6), '#8a92a2')
    # cortina central
    wall(28, 74, 100, 118)
    # ameias
    for xx in range(28, 100, 9):
        c.rect(xx, 68, xx + 5, 74, ST1); c.rect(xx, 68, xx + 1, 74, ST2); c.rect(xx + 4, 68, xx + 5, 74, ST3)
    # torres laterais
    for (x0, x1, top, hat) in ((10, 32, 40, 24), (96, 118, 40, 24)):
        wall(x0, top, x1, 118)
        for xx in range(x0, x1 - 2, 6):
            c.rect(xx, top - 6, xx + 3, top, ST1); c.rect(xx, top - 6, xx, top, ST2)
        cx_ = (x0 + x1) / 2
        c.poly([(x0 - 3, top - 4), (cx_, top - hat), (x1 + 3, top - 4)], '#2e6ad0'); c.poly([(x0 - 3, top - 4), (cx_, top - hat), (cx_ - 2, top - 4)], '#5a9af0')
        c.poly([(cx_, top - hat), (x1 + 3, top - 4), (cx_ + 3, top - 4)], '#1e48a0')
        c.line((cx_, top - hat), (cx_, top - hat - 10), '#4a3a28')
        for i in range(8):
            fl = int(round(1.6 * sn(t, i * 0.6 - (0.0 if x0 < 50 else 1.0))))
            c.rect(cx_ + 1 + i, top - hat - 10 + i // 4 * 0 + fl * (i // 3), cx_ + 1 + i, top - hat - 5 + fl * (i // 3), '#d8322c' if i % 2 else '#b02420')
        # janelas
        for wy in (54, 78):
            c.rect(cx_ - 2, wy, cx_ + 2, wy + 8, '#1a1428'); lit = '#ffd868' if (f + int(x0)) % 5 else '#f6a838'
            c.rect(cx_ - 1, wy + 1, cx_ + 1, wy + 7, lit)
    # torre central/portaria
    wall(46, 52, 82, 118)
    for xx in range(46, 82, 8):
        c.rect(xx, 46, xx + 4, 52, ST1); c.rect(xx, 46, xx, 52, ST2)
    c.poly([(42, 48), (64, 22), (86, 48)], '#2e6ad0'); c.poly([(42, 48), (64, 22), (62, 48)], '#5a9af0'); c.poly([(64, 22), (86, 48), (68, 48)], '#1e48a0')
    c.line((64, 22), (64, 8), '#4a3a28')
    for i in range(12):
        fl = int(round(2.0 * sn(t, i * 0.55)))
        c.rect(65 + i, 8 + fl * (i // 4) // 2, 65 + i, 15 + fl * (i // 4) // 2 - (i // 4), '#d8322c' if i % 2 else '#b02420')
    c.ell(64, 20, 2, 2, '#ffd24a')
    # janela central e brasão
    c.rect(60, 58, 68, 70, '#1a1428'); c.rect(61, 59, 67, 69, '#ffd868' if f % 3 else '#f6a838'); c.line((64, 58), (64, 70), '#1a1428')
    # portão
    c.rect(54, 88, 74, 118, '#2a1a10'); c.ell(64, 88, 10, 9, '#2a1a10')
    c.rect(55, 89, 73, 118, '#7a4e28'); c.ell(64, 89, 9, 8, '#7a4e28')
    for xx in range(55, 74, 4):
        c.line((xx, 84 if abs(xx - 64) < 7 else 92), (xx, 118), '#5a3a1e')
    c.line((55, 98), (73, 98), '#3a2616'); c.line((55, 108), (73, 108), '#3a2616')
    c.px(70, 104, '#e8c442')
    # arcano: orbes azuis flutuando
    for i in range(6):
        a = t + i * 1.047
        ox = 64 + 52 * math.cos(a); oy = 62 + 18 * math.sin(a) * 1.0
        if math.sin(a) > -0.2 or True:
            r = 2 if math.sin(a) < 0 else 3
            c.dither(disc(ox, oy, r + 2), '#3a8af0', 'q'); c.ell(ox, oy, r - 1, r - 1, '#9ad0ff'); c.px(ox, oy, '#ffffff')
    # tochas na entrada
    for tx in (49, 79):
        c.rect(tx - 1, 96, tx + 1, 104, '#4a3a2a'); flame(c, tx, 96, 5, 8, f, tx * .2, tongues=1)
    c.put(c.im.copy(), 0, 0, outline='#0a0e1a') if False else None
    return outline_all(c.im, '#0a0e1a')


def outline_all(im, col):
    la = np.array(im)
    op = la[..., 3] > 0
    o = np.zeros_like(op)
    o[1:] |= op[:-1]; o[:-1] |= op[1:]; o[:, 1:] |= op[:, :-1]; o[:, :-1] |= op[:, 1:]
    o &= ~op
    la[o] = hx(col) + (255,)
    return Image.fromarray(la, 'RGBA')


def futuro_torre(f):
    t = 2 * math.pi * f / NF
    c = Canvas()
    pu0 = 0.5 + 0.5 * sn(t, 0)
    c.dither(ellm(64, 60, 38 + int(3 * pu0), 50), '#5a38a0', 'q', ph=f % 2)
    for k in range(3):
        u = ((f + k * 4) % 12) / 12
        rr = 4 + u * 11
        c.dither(disc(64, 2, rr) & ~disc(64, 2, rr - 3), '#d8c0ff' if u < 0.5 else '#8a5ad0', 'chk' if u < 0.6 else 'q', ph=k)
    c.ell(64, 119, 40, 6, '#2a2438'); c.dither(ellm(64, 117, 34, 4), '#4a4060', 'chk')
    # penhasco pequeno
    c.poly([(26, 120), (36, 104), (92, 104), (102, 120)], '#4a4458'); c.poly([(26, 120), (36, 104), (50, 104), (46, 120)], '#6a6480')
    c.dither(ellm(64, 108, 30, 3), '#7a8a60', 'chk')
    P1, P2, P3, P4 = '#6a40b0', '#8a5ad0', '#4a2a88', '#b08af0'
    # corpo cônico em fatias
    for y in range(40, 106):
        u = (y - 40) / 66.0
        hw = 12 + 8 * u + (2 if (y // 22) % 2 else 0) * 0
        c.rect(64 - hw, y, 64 + hw, y, P1)
        c.rect(64 - hw, y, 64 - hw + 4 + int(u * 3), y, P2)
        c.rect(64 + hw - 4 - int(u * 2), y, 64 + hw, y, P3)
    for yb in (60, 82):
        hw = 12 + 8 * (yb - 40) / 66.0 + 3
        c.rect(64 - hw, yb, 64 + hw, yb + 3, '#4a3a70'); c.rect(64 - hw, yb, 64 + hw, yb, '#8a7ab8')
    # cúpula/telhado
    c.poly([(40, 44), (64, 4), (88, 44)], '#3a2a78'); c.poly([(40, 44), (64, 4), (60, 44)], '#5a3ab0'); c.poly([(64, 4), (88, 44), (70, 44)], '#2a1a58')
    c.rect(38, 40, 90, 46, '#4a3a70'); c.rect(38, 40, 90, 41, '#8a7ab8'); c.rect(38, 45, 90, 46, '#2a1e48')
    # estrela no topo, pulsando
    pu = 0.5 + 0.5 * sn(t, 0)
    c.dither(disc(64, 2, 5 + int(2 * pu)), '#b08af0', 'q')
    c.poly([(64, -3), (66, 1), (70, 2), (66, 4), (64, 8), (62, 4), (58, 2), (62, 1)], '#ffd24a')
    c.rect(64, 1, 64, 3, '#ffffff')
    # janela com luz
    c.rect(58, 54, 70, 72, '#1a1030'); c.ell(64, 54, 6, 5, '#1a1030')
    c.rect(59, 55, 69, 72, '#ffd868' if f % 4 else '#f6c842'); c.ell(64, 55, 5, 4, '#ffd868' if f % 4 else '#f6c842')
    c.line((64, 50), (64, 72), '#1a1030'); c.line((59, 62), (69, 62), '#1a1030')
    # silhueta do mago na janela
    sw = int(round(1.5 * sn(t, 0)))
    c.rect(62 + sw, 64, 66 + sw, 72, '#3a2860'); c.ell(64 + sw, 62, 2, 2, '#3a2860'); c.poly([(62 + sw, 60), (64 + sw, 55), (66 + sw, 60)], '#3a2860')
    # porta
    c.rect(58, 90, 70, 105, '#2a1a10'); c.ell(64, 90, 6, 5, '#2a1a10'); c.rect(59, 91, 69, 105, '#6a4222'); c.ell(64, 91, 5, 4, '#6a4222'); c.px(67, 98, '#e8c442')
    # runas pulsando em espiral
    glyph_pos = [(52, 60), (74, 60), (52, 76), (62, 76), (72, 76), (55, 85), (69, 85), (50, 96), (74, 96)]
    shapes = [[(0, 0), (1, 0), (2, 0), (1, 1), (1, 2)], [(0, 0), (0, 1), (0, 2), (1, 1), (2, 0), (2, 2)], [(1, 0), (0, 1), (1, 1), (2, 1), (1, 2)], [(0, 0), (2, 0), (1, 1), (0, 2), (2, 2)]]
    for i, (gx, gy) in enumerate(glyph_pos):
        k = (f - i * 1.5) % 12
        lv = max(0.0, 1 - min(k, 12 - k) / 3.5) if True else 0
        col = '#7a5ac0' if lv < 0.15 else ('#b08af0' if lv < 0.5 else ('#d8c0ff' if lv < 0.85 else '#ffffff'))
        for (dx, dy) in shapes[i % 4]:
            c.px(gx + dx, gy + dy, col)
        if lv > 0.5:
            c.dither(disc(gx + 1, gy + 1, 4), '#6a40b0', 'q')
    # partículas mágicas orbitando
    for i in range(9):
        a = t + i * 0.698
        ox = 64 + (30 + 4 * math.sin(3 * a)) * math.cos(a * 1.0 + 0.5)
        oy = 36 + 12 * math.sin(a * 1.0 + 0.5) * 1.0 + (i % 3) * 4
        c.px(ox, oy, '#ffffff' if i % 3 == 0 else '#b08af0'); c.px(ox + 1, oy, '#8a5ad0')
    # lanterna na porta
    c.rect(52, 94, 54, 100, '#2a1a10'); c.rect(52, 94, 54, 96, '#f6c842' if f % 3 else '#ffd868')
    return outline_all(c.im, '#0e0a1c')


def futuro_cristal(f):
    t = 2 * math.pi * f / NF
    c = Canvas()
    c.ell(64, 118, 46, 7, '#2a3a4a'); c.dither(ellm(64, 116, 40, 5), '#4a5a6a', 'chk')
    # pedras base
    for (x, y, r) in ((30, 114, 9), (98, 114, 10), (48, 118, 7), (84, 118, 7)):
        c.ell(x, y, r, r * 0.6, '#5a6270'); c.dither(ellm(x - 2, y - 2, r * .6, r * .3), '#8a92a2', 'chk')
    # brilho interno pulsante
    pu = 0.5 + 0.5 * sn(t, 0)
    c.dither(ellm(64, 70, 46 + int(4 * pu), 46 + int(4 * pu)), '#1a5a8a', 'q', ph=f % 2)
    c.dither(ellm(64, 70, 30 + int(3 * pu), 34 + int(3 * pu)), '#2a86c0', 'q', ph=(f + 1) % 2)
    CL = [('#0e3a78', '#1e66b8', '#3a9ae0', '#8ad4ff', '#e0f6ff')]
    def crystal(cx, by, w, h, lean, ph, big=False):
        # prisma hexagonal simplificado: face esquerda, direita, ponta
        tip = (cx + lean, by - h)
        L = [(cx - w, by), (cx - w, by - h * 0.62), tip]
        R = [(cx + w, by), (cx + w, by - h * 0.62), tip]
        c.poly([(cx - w, by), (cx - w, by - h * 0.62), tip, (cx + w, by - h * 0.62), (cx + w, by)], '#1e66b8')
        c.poly([(cx - w, by), (cx - w, by - h * 0.62), tip, (cx - w * 0.1 + lean * 0.3, by - h * 0.5), (cx - w * 0.1, by)], '#3a9ae0')
        c.poly([(cx + w * 0.35, by), (cx + w * 0.35, by - h * 0.55), tip, (cx + w, by - h * 0.62), (cx + w, by)], '#0e3a78')
        c.poly([(cx - w, by - h * 0.62), tip, (cx - w * 0.1 + lean * 0.3, by - h * 0.5)], '#8ad4ff')
        c.line((cx - w * 0.1, by), (cx - w * 0.1 + lean * 0.3, by - h * 0.5), '#1e66b8')
        c.line((cx + w * 0.35, by - h * 0.55), tip, '#1e66b8')
        # faixa de brilho varrendo
        sweep = ((f + ph) % 12) / 12.0
        k = sweep * (w * 3.0 + h) - w
        m = Image.new('L', (W, H), 0)
        ImageDraw.Draw(m).polygon([(int(cx - w), int(by)), (int(cx - w), int(by - h * 0.62)), (int(tip[0]), int(tip[1])), (int(cx + w), int(by - h * 0.62)), (int(cx + w), int(by))], fill=255)
        msk = np.array(m) > 0
        diag = (XX - cx) + (by - YY) * 0.45
        band = msk & (diag > -w + k * 0.9 - 4) & (diag < -w + k * 0.9)
        c.fill(band, '#e0f6ff')
        band2 = msk & (diag > -w + k * 0.9 - 8) & (diag <= -w + k * 0.9 - 4)
        c.dither(band2, '#8ad4ff', 'chk')
    # cristais: atrás -> frente
    crystal(40, 114, 10, 50, -6, 3)
    crystal(90, 114, 11, 56, 6, 8)
    crystal(64, 116, 15, 96, -2, 0)
    crystal(46, 118, 9, 40, 4, 6)
    crystal(82, 118, 9, 36, -4, 10)
    c.im.paste(outline_all(c.im, '#06193a').crop((0, 0, W, H)))
    # estrelinhas cintilantes (4 pontas) e fragmentos flutuando
    for i, (sx, sy, ph) in enumerate(((22, 40, 0), (106, 34, 4), (32, 82, 8), (100, 78, 2), (64, 14, 6), (14, 64, 10))):
        k = (f + ph) % 12
        if k < 4:
            r = (0, 1, 2, 1)[k]
            col = '#ffffff'
            c.px(sx, sy, col)
            for d in range(1, r + 2):
                c.px(sx + d, sy, '#b8e8ff'); c.px(sx - d, sy, '#b8e8ff'); c.px(sx, sy + d, '#b8e8ff'); c.px(sx, sy - d, '#b8e8ff')
    for i in range(5):
        a = t + i * 1.25
        sx = 64 + (44 + 6 * i % 7) * math.cos(a) * 0.9; sy = 58 + 20 * math.sin(a) + 4 * math.sin(2 * a)
        bobb = int(round(1.5 * sn(t, i, 2)))
        c.poly([(sx, sy - 3 + bobb), (sx + 2, sy + bobb), (sx, sy + 3 + bobb), (sx - 2, sy + bobb)], '#8ad4ff'); c.px(sx - 1, sy + bobb - 1, '#ffffff')
    return outline_all(c.im, '#06193a') if False else c.im


def futuro_portal(f):
    t = 2 * math.pi * f / NF
    c = Canvas()
    c.ell(64, 119, 38, 6, '#2a2838'); c.dither(ellm(64, 117, 32, 4), '#4a4860', 'chk')
    c.rect(38, 112, 90, 119, '#5a5a72'); c.rect(38, 112, 90, 113, '#8a8aa8'); c.rect(38, 118, 90, 119, '#2e2e44')
    cx, cy = 64, 62
    # fundo do portal
    c.ell(cx, cy, 36, 44, '#1a0e3a')
    # espiral: 3 braços, rotação 120° em 12 quadros (10°/quadro) -> loop exato
    yy, xx = YY - cy, XX - cx
    rx, ry = 34.0, 42.0
    r = np.hypot(xx / rx, yy / ry)
    th = np.arctan2(yy / ry, xx / rx)
    inside = r <= 1.0
    rot = 2 * math.pi / 3 * f / 12
    ph = 3 * (th + rot) + r * 6.0 * 1.0
    v = (np.sin(ph) * 0.5 + 0.5) + (1 - r) * 0.35 + BAY[YY % 4, XX % 4] * 0.35
    lv = np.clip(np.floor(v * 4.3), 0, 4).astype(int)
    pal = ['#14083a', '#2a1478', '#4a2ab8', '#6a8af0', '#c8f0ff']
    a = c.arr()
    for k in range(5):
        a[inside & (lv == k)] = hx(pal[k]) + (255,)
    # centro brilhante
    core = r < 0.14 + 0.02 * sn(t, 0)
    a[core] = hx('#ffffff') + (255,)
    core2 = (r < 0.26) & ~core
    a[core2 & (((XX + YY) % 2) == 0)] = hx('#c8f0ff') + (255,)
    c.setarr(a)
    # aro de pedra
    c.d.ellipse([cx - 40, cy - 48, cx + 40, cy + 48], outline=c.col('#1a1a2a'), width=1)
    ring = (((XX - cx) / 40.0) ** 2 + ((YY - cy) / 48.0) ** 2 <= 1) & (((XX - cx) / 34.0) ** 2 + ((YY - cy) / 42.0) ** 2 > 1)
    ang = np.arctan2((YY - cy) / 48.0, (XX - cx) / 40.0)
    lit = 0.5 + 0.5 * np.cos(ang + 2.4)
    stone = np.where(lit > 0.72, 3, np.where(lit > 0.4, 2, 1))
    sp = ['#2e2e44', '#4a4a64', '#6c6c8a', '#9a9ab8']
    a = c.arr()
    for k in range(1, 4):
        a[ring & (stone == k)] = hx(sp[k]) + (255,)
    a[ring & ((np.floor(ang * 40 / math.pi) % 2 == 0) & (lit < 0.4))] = hx('#2e2e44') + (255,)
    c.setarr(a)
    # runas no aro: pulso que corre ao redor
    n = 16
    for i in range(n):
        aa = 2 * math.pi * i / n
        gx = cx + 37 * math.cos(aa); gy = cy + 45 * math.sin(aa)
        k = (f * (n / 12.0) - i) % n
        lv_ = max(0.0, 1 - k / 5.0)
        col = '#3a4a78' if lv_ < 0.2 else ('#6a8af0' if lv_ < 0.55 else ('#c8f0ff' if lv_ < 0.85 else '#ffffff'))
        c.rect(gx - 1, gy - 1, gx + 1, gy + 1, col)
        c.px(gx, gy, '#10102a' if lv_ < 0.2 else col)
    # brilho externo pulsando
    pu = 0.5 + 0.5 * sn(t, 0)
    c.dither(ellm(cx, cy, 44 + int(3 * pu), 52 + int(3 * pu)) & ~ellm(cx, cy, 41, 49) & (c.arr()[..., 3] == 0), '#4a2ab8', 'q')
    # fagulhas orbitando / saindo
    for i in range(14):
        u = (f / NF + i / 14) % 1
        aa = hsh(i, 190) * 6.28 + t
        rr = 8 + u * 50
        sx = cx + rr * math.cos(aa) * 0.85; sy = cy + rr * math.sin(aa) * 1.0
        c.px(sx, sy, '#ffffff' if u < 0.3 else ('#c8f0ff' if u < 0.6 else '#6a8af0'))
    return outline_all(c.im, '#0a0a18')


# ================================================================= pipeline
SPRITES = [
    ('evento', 'bandidos', evento_bandidos), ('evento', 'cometa', evento_cometa), ('evento', 'festival', evento_festival),
    ('evento', 'incendio', evento_incendio), ('evento', 'mercador', evento_mercador), ('evento', 'tempestade', evento_tempestade),
    ('expedicao', 'cripta', expedicao_cripta), ('expedicao', 'floresta', expedicao_floresta), ('expedicao', 'mina', expedicao_mina),
    ('expedicao', 'pantano', expedicao_pantano), ('expedicao', 'ruinas', expedicao_ruinas), ('expedicao', 'ruinas_qg', expedicao_ruinas_qg),
    ('futuro', 'castelo_futuro', futuro_castelo), ('futuro', 'torre', futuro_torre), ('futuro', 'cristal', futuro_cristal), ('futuro', 'portal', futuro_portal),
]


def clean(im):
    """alpha binário, sem cores fora da imagem."""
    a = np.array(im.convert('RGBA'))
    op = a[..., 3] >= 128
    a[~op] = 0
    a[op, 3] = 255
    return a


def reduce_palette(frames, maxc=MAXCOL):
    allp = np.concatenate([f[f[..., 3] > 0][:, :3] for f in frames])
    cols, cnt = np.unique(allp.reshape(-1, 3), axis=0, return_counts=True)
    if len(cols) <= maxc:
        return frames, len(cols)
    order = np.argsort(-cnt)
    keep = cols[order[:maxc]].astype(np.int32)
    mp = {}
    for cc in cols:
        d = ((keep - cc.astype(np.int32)) ** 2).sum(1)
        mp[tuple(cc)] = keep[int(d.argmin())]
    out = []
    for fr in frames:
        fr = fr.copy()
        ys, xs = np.nonzero(fr[..., 3] > 0)
        for y, x in zip(ys, xs):
            fr[y, x, :3] = mp[tuple(fr[y, x, :3])]
        out.append(fr)
    return out, maxc


def main():
    os.makedirs(OUT, exist_ok=True)
    want = set(sys.argv[1:])
    sheet_rows = []
    for g, n, fn in SPRITES:
        key = f'{g}_{n}'
        if want and key not in want:
            continue
        frames = [clean(fn(f)) for f in range(NF)]
        frames, ncol = reduce_palette(frames)
        for i, fr in enumerate(frames):
            Image.fromarray(fr, 'RGBA').save(os.path.join(OUT, f'{key}_{i + 1:02d}.png'))
        print(key, 'cores', ncol)
    # folha de contato (2x; quadros 1,3,5,7,9,11)
    sel = [0, 2, 4, 6, 8, 10]
    rows = []
    font = ImageFont.load_default()
    SC = 2
    sheet = Image.new('RGBA', (len(sel) * W * SC + 90, len(SPRITES) * (H * SC + 4)), (70, 80, 70, 255))
    d = ImageDraw.Draw(sheet)
    for r, (g, n, fn) in enumerate(SPRITES):
        key = f'{g}_{n}'
        d.text((4, r * (H * SC + 4) + 4), f'{g}\n{n}', fill=(255, 255, 255, 255), font=font)
        for k, fi in enumerate(sel):
            p = os.path.join(OUT, f'{key}_{fi + 1:02d}.png')
            if os.path.exists(p):
                im = Image.open(p).convert('RGBA').resize((W * SC, H * SC), Image.NEAREST)
                sheet.paste(im, (90 + k * W * SC, r * (H * SC + 4)), im)
    sheet.save(os.path.join(OUT, '_folha_contato.png'))


if __name__ == '__main__':
    main()
