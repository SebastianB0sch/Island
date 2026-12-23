"""
The painted face of every VRoid-based cast member (bespoke or preset look).

What makes a gacha-game face read as "drawn" is almost all paint and proportion, so all of it is made here, per
character, on the base model's topology (its facial rig stays intact):

  warp()       face proportions as one smooth deformation of space - larger eyes, a rounded jaw with a small
               chin - applied to the mesh *and* to every facial morph target, so a blink still closes the
               enlarged eye exactly
  eye sheets   iris (dark lid shadow, two-tone body, bright lower crescent, fibres, soft pupil, coloured limbal
               ring), catch-lights, eye white with the lid's shadow, an inked upper lash line with a wing, a
               second lash layer standing off the face, the double-eyelid crease and a thin lower line. The
               VRoid bases share one UV layout for these parts, so one set of painters fits all three
  paint_skin() the face skin painted in 3D (every texel knows where it is on the face): nose, lips, blush, lid
               tint, warm turning edges - and the shadow the character's own fringe throws on the forehead,
               ray-cast against the generated hair. Painted in, it is there in every light and every renderer.

Sheets are painted at FACE_SCALE times the base's resolution because the parts are alpha-tested: a hard edge
needs texels.
"""

import os

import numpy as np

from .. import config as C
from .. import palette
from .atelier.paint import shade

FACE_SCALE = 2
SKIN_SIZE = 2048
SKIN = (0.988, 0.868, 0.776)                 # the cast's skin tone (sRGB); body sheets are matched to it
SKIN_SHADE = (0.872, 0.640, 0.545)           # fringe / nose shadow on it
SKIN_BASE = {"vroid_b": (0.800, 0.595, 0.495)}   # bases with a skin tone of their own: its characters keep it


SKIN_TONES = {"Tan": (0.925, 0.755, 0.610)}      # further tones a look can ask for (entry["skin_tone"])


def skin_of(entry):
    """The skin tone (sRGB) of a cast entry, for its face and its body alike. The body sheet is shared by everybody of the
    same base and tone."""
    return SKIN_TONES.get(entry.get("skin_tone")) or SKIN_BASE.get(entry.get("model"), SKIN)


TEX_REL = "Characters"


def _sm(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _mix(img, color, a):
    a = np.clip(a, 0.0, 1.0)[..., None].astype(np.float32)
    img += (np.asarray(color, np.float32) - img) * a
    return img


def resize(tex, k=FACE_SCALE):
    from PIL import Image
    h, w = tex.shape[:2]
    return np.asarray(Image.fromarray(tex, "RGBA").resize((w * k, h * k), Image.LANCZOS)).copy()


# --------------------------------------------------------------------------- proportions
FACE_DEFAULTS = {
    # eye: (width, height) scale round each iris; round: how far the straight jaw is filled out into a curve;
    # tip: how blunt the chin is
    # wedge: how much the cheeks run straight down to it (a duelist's face is a wedge, not an egg)
    True: dict(eye=(1.14, 1.32), round=0.0, chin=0.001, tip=0.09, wedge=0.060),
    False: dict(eye=(1.16, 1.70), round=0.0, chin=-0.001, tip=0.26, wedge=0.055),
}


def mouth_curve(x, smile, smirk):
    """How far the mouth line rises at x (metres from the middle): level in the middle, curved up or down at the corners."""
    c = _sm((np.abs(x) - 0.003) / 0.017)
    return c * (smile + smirk * _sm((x + 0.016) / 0.032))


def warp(face, female, chin=0.0, jaw=0.0, cheeks=0.0, eye=None, round=None, tilt=0.0, spread=0.0, width=0.0, nose=0.0, brow=0.0,
         mouth=0.0, wedge=None, smile=0.0, smirk=0.0, log=None):
    """Reshape the face mesh and its stored morph offsets (models.MORPH_ATTR attributes) with one smooth map.
    eye: (width, height) factors of the eyes on top of the base's own; tilt: slope of the eyes (+ outer corners up,
    sharp; - down, gentle); spread: metres the eyes move apart; width: face width; nose: metres the nose tip comes
    forward; brow: metres the brows rise; mouth: mouth width; smile: metres the corners of the mouth rise (- fall), smirk:
    metres the character's left corner rises above the other one."""
    from scipy.spatial import cKDTree
    from .hairdo import _eyes
    from .models import MORPH_ATTR
    base = FACE_DEFAULTS[bool(female)]
    eye = tuple(a * b for a, b in zip(base["eye"], eye or (1.0, 1.0)))
    fill = base["round"] if round is None else round
    wedge = base["wedge"] if wedge is None else wedge
    chin = chin + base["chin"]
    me = face.data
    n = len(me.vertices)
    co = np.empty(n * 3)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    count = {}
    for p in me.polygons:
        for ek in p.edge_keys:
            count[ek] = count.get(ek, 0) + 1
    rim = co[sorted({i for ek, c in count.items() if c == 1 for i in ek})]
    rim = rim[rim[:, 2] < np.percentile(co[:, 2], 25)]       # the skin's open edge at the neck stays put
    tree = cKDTree(rim) if len(rim) else None
    eyes = [np.array(e) for e in _eyes(face)]
    ez = 0.5 * (eyes[0][2] + eyes[1][2])
    ex = 0.5 * (abs(eyes[0][0]) + abs(eyes[1][0]))
    lo = co[:, 2].min()
    lips = co[sorted({i for ek, c in count.items() if c == 1 for i in ek})]
    lips = lips[(np.abs(lips[:, 0]) < 0.005) & (lips[:, 2] < ez - 0.35 * (ez - lo)) & (lips[:, 2] > lo + 0.15 * (ez - lo))]
    lips = lips[lips[:, 1] < co[:, 1].min() + 0.030] if len(lips) else lips
    mouth_z = float(lips[:, 2].mean()) if len(lips) else ez - 0.60 * (ez - lo)

    def fn(p, seal):
        q = p.copy()
        for e in eyes:
            d = (p - e) / np.array([0.88 * ex, 0.060, 0.62 * ex])
            k = np.exp(-1.6 * np.maximum(0.0, np.hypot(d[:, 0], d[:, 2]) - 0.55) ** 2) \
                * _sm((p[:, 0] * np.sign(e[0]) + 0.004) / 0.012)
            q[:, 0] += (p[:, 0] - e[0]) * (eye[0] - 1.0) * k
            s = np.sign(e[0])
            q[:, 2] += (p[:, 2] - e[2]) * (eye[1] - 1.0) * k + tilt * (p[:, 0] - e[0]) * s * k
            q[:, 0] += spread * s * k
            if brow:                                    # the strip above the eye, below the hair line
                up = (p[:, 2] - e[2]) / (0.62 * ex)
                q[:, 2] += brow * _sm((up - 0.55) / 0.45) * _sm((2.2 - up) / 0.8) * np.exp(-0.8 * d[:, 0] ** 2)
        if nose or mouth:
            mid = np.exp(-(p[:, 0] / 0.011) ** 2)
            front = _sm((co[:, 1].min() + 0.030 - p[:, 1]) / 0.015)
            tip = np.exp(-((p[:, 2] - (ez - 0.42 * (ez - lo))) / 0.011) ** 2)
            q[:, 1] -= nose * mid * tip * front
            m = np.exp(-((p[:, 2] - (ez - 0.57 * (ez - lo))) / 0.012) ** 2) * np.exp(-(p[:, 0] / 0.034) ** 4) * front
            q[:, 0] *= 1.0 + mouth * m
        if smile or smirk:
            away = np.maximum(np.abs(p[:, 2] - mouth_z) - 0.006, 0.0)      # the lips move as one, what is round them eases off
            near = np.exp(-(away / 0.012) ** 2) * _sm((co[:, 1].min() + 0.045 - p[:, 1]) / 0.020)
            q[:, 2] += mouth_curve(p[:, 0], smile, smirk) * near
        t = np.clip((ez - p[:, 2]) / max(ez - lo, 1e-3), 0, 1)              # 0 at the eyes .. 1 at the chin
        q[:, 2] -= chin * t * seal
        # a small rounded chin instead of a point: the lowest part widens, and its very tip comes up
        blunt = base["tip"] * _sm((t - 0.62) / 0.34)
        q[:, 0] *= 1 + blunt * seal
        q[:, 0] *= 1 - wedge * _sm((t - 0.12) / 0.55) * seal
        q[:, 2] += 0.10 * base["tip"] * 0.09 * _sm((t - 0.86) / 0.14) * np.exp(-(p[:, 0] / 0.012) ** 2) * seal
        q[:, 0] *= 1 + (width * _sm((0.16 - np.abs(p[:, 2] - ez)) / 0.10) + jaw * np.sin(np.pi * np.clip(t * 0.72, 0, 1)) ** 1.5 + cheeks * np.sin(np.pi * np.clip(t * 1.3, 0, 1))
                        + fill * np.sin(np.pi * np.clip((t - 0.30) / 0.70, 0, 1)) ** 1.2) * seal
        if cheeks:
            q[:, 1] -= cheeks * 0.25 * np.sin(np.pi * np.clip(t * 1.3, 0, 1)) * seal * np.abs(p[:, 0]) / 0.09
        return q

    # The brows ride on the enlarged eyes as they are: taken through the map point by point they would be squeezed into a
    # thread, since the room above the eye is what gives way. Each column of the strip moves with its own middle.
    names = [s.material.name.lower() if s.material else "" for s in face.material_slots]
    strip = np.zeros(n, bool)
    strip[[v for p in me.polygons if "facebrow" in names[p.material_index] for v in p.vertices]] = True
    if strip.any():
        ax, bz = np.abs(co[strip, 0]), co[strip, 2]
        top, low = (np.polyfit(ax, bz, 2) for _ in range(2))
        for _ in range(12):                                  # the strip's upper and lower edge as curves over |x|
            mid = np.polyval(0.5 * (top + low), ax)
            top, low = np.polyfit(ax[bz >= mid], bz[bz >= mid], 2), np.polyfit(ax[bz <= mid], bz[bz <= mid], 2)
        middle = np.polyval(0.5 * (top + low), np.abs(co[:, 0]))
    whole = fn

    def fn(p, seal, rest=co):
        q = whole(p, seal)
        if strip.any():
            c = p.copy()
            c[:, 2] = middle + (p[:, 2] - rest[:, 2])
            q[strip] = (p + whole(c, seal) - c)[strip]
        return q

    d = tree.query(co)[0] if tree is not None else np.full(n, 1.0)
    seal = _sm(d / 0.035)
    new = fn(co, seal)
    for a in [a.name for a in me.attributes if a.name.startswith(MORPH_ATTR)]:
        dv = np.empty(n * 3, np.float32)
        me.attributes[a].data.foreach_get("vector", dv)
        moved = fn(co + dv.reshape(-1, 3), seal) - new
        me.attributes[a].data.foreach_set("vector", moved.astype(np.float32).ravel())
    me.vertices.foreach_set("co", new.ravel())
    me.update()


# --------------------------------------------------------------------------- eyes
# The bases' shared sheet layout (fractions of the sheet): iris discs at x 0.249 / 0.751, y 0.4935, drawn on a
# mesh disc of radius (0.152, 0.320); lash strips with the outer corner at u = 0.107 and the inner at u = 0.495.
IRIS_C = ((0.249, 0.4925), (0.751, 0.4925))
IRIS_R = {True: (0.116, 0.285), False: (0.106, 0.262)}


def paint_iris(tex, color, female, color2=None, grow=1.0):
    """The iris sheet, from scratch. color: body; color2: the bright lower tone (default: a lighter, warmer body)."""
    h, w = tex.shape[:2]
    Y, X = np.mgrid[0:h, 0:w].astype(np.float32)
    c = np.asarray(color, np.float32)
    lum = float(c @ np.array([0.3, 0.59, 0.11], np.float32))
    if lum < 0.45:                                      # eyes are the most saturated thing on the character
        c = np.asarray(shade(color, v=min(1.7, 0.50 / max(lum, 0.05)), s=1.25), np.float32)
    ct = tuple(float(v) for v in c)
    ink = np.asarray(shade(ct, v=0.20, s=1.15, h=-0.04), np.float32)
    deep = np.asarray(shade(ct, v=0.44, s=1.25, h=-0.03), np.float32)
    lite = np.asarray(color2 if color2 is not None else shade(ct, v=1.42, s=0.78, h=-0.045 if ct[2] > ct[0] else 0.03), np.float32)
    glow = np.minimum(lite * 1.08 + 0.12, 1.0)
    rgb = np.empty((h, w, 3), np.float32)
    rgb[:] = deep
    alpha = np.zeros((h, w), np.float32)
    rx, ry = IRIS_R[bool(female)][0] * grow * w, IRIS_R[bool(female)][1] * grow * h
    for i, (cx, cy) in enumerate(IRIS_C):
        dx, dy = (X + 0.5 - cx * w) / rx, (Y + 0.5 - cy * h) / ry
        r = (np.abs(dx) ** 2.25 + np.abs(dy) ** 2.25) ** (1 / 2.25)          # a touch squarer than an ellipse
        sel = r < 1.12
        col = np.empty((h, w, 3), np.float32)
        col[:] = deep
        ang = np.arctan2(dy, dx)
        _mix(col, c, _sm((dy + 0.50) / 0.62))
        _mix(col, lite, _sm((dy - 0.02) / 0.62) * 0.88)
        # fibres
        fib = (0.5 + 0.5 * np.sin(ang * 46.0 + 2.1 * np.sin(ang * 5.0 + i))) ** 3
        zone = _sm((r - 0.36) / 0.12) * _sm((0.86 - r) / 0.10)
        _mix(col, lite, fib * zone * (0.18 + 0.42 * _sm((dy + 0.2) / 0.7)))
        dark = (0.5 + 0.5 * np.sin(ang * 31.0 + 1.0 + 1.7 * np.sin(ang * 7.0))) ** 5
        _mix(col, deep, dark * zone * 0.45)
        # bright crescent along the bottom, its upper edge crisp
        inner = np.sqrt((dx / 0.80) ** 2 + ((dy + 0.12) / 0.80) ** 2)
        cres = _sm((inner - 0.70) / 0.10) * _sm((0.90 - r) / 0.05) * _sm((dy - 0.16) / 0.20)
        _mix(col, glow, cres * (0.62 + 0.25 * fib))
        # pupil: a tall soft oval with a lit rim below it
        pr = np.sqrt((dx / 0.40) ** 2 + ((dy + 0.03) / 0.50) ** 2)
        _mix(col, glow, np.exp(-((pr - 1.17) / 0.09) ** 2) * _sm((dy + 0.02) / 0.25) * 0.55)
        _mix(col, ink, _sm((1.05 - pr) / 0.16) * 0.96)
        _mix(col, np.minimum(c * 0.55 + 0.05, 1), _sm((0.60 - np.sqrt((dx / 0.2) ** 2 + ((dy - 0.12) / 0.17) ** 2)) / 0.5) * 0.45)
        # the lid's shadow over the top third, with the sky mirrored faintly in it
        lid = _sm((-0.30 - dy + 0.16 * dx * dx) / 0.12)
        _mix(col, ink, lid * 0.55)
        sky = _sm((-0.42 - dy) / 0.12) * _sm((0.80 - r) / 0.10)
        _mix(col, np.array([0.62, 0.70, 0.92], np.float32) * 0.55 + c * 0.35, sky * 0.42)
        # limbal ring, heavier at the top
        # light caught just inside the rim, on the side away from the lamp
        _mix(col, glow, np.exp(-((r - 0.775) / 0.040) ** 2) * _sm((0.55 * dx + dy - 0.05) / 0.5) * 0.75)
        _mix(col, ink * 0.8, _sm((r - (0.835 + 0.040 * np.clip(dy, -1, 1))) / 0.045) * 0.98)
        rgb = np.where(sel[..., None], col, rgb)
        alpha = np.maximum(alpha, _sm((1.0 - r) * rx / 2.0 + 0.5))
    out = np.empty((h, w, 4), np.uint8)
    out[..., :3] = (np.clip(rgb, 0, 1) * 255 + 0.5).astype(np.uint8)
    out[..., 3] = (alpha * 255 + 0.5).astype(np.uint8)
    return out


def paint_highlight(tex, female, sparkle=False):
    """Catch-lights: both eyes are lit from the same side - a tall one high on the lit side, a small round one low
    on the other; sparkle: a third dot and a thin lower arc."""
    h, w = tex.shape[:2]
    Y, X = np.mgrid[0:h, 0:w].astype(np.float32)
    rx, ry = IRIS_R[bool(female)][0] * w, IRIS_R[bool(female)][1] * h
    a = np.zeros((h, w), np.float32)
    for cx, cy in IRIS_C:
        dx, dy = (X + 0.5 - cx * w) / rx, (Y + 0.5 - cy * h) / ry
        lights = [(-0.30, -0.36, 0.330, 0.265, 0.30), (0.36, 0.42, 0.135, 0.110, 0.0)]
        if sparkle:
            lights += [(-0.10, -0.60, 0.075, 0.06, 0.0), (0.50, 0.13, 0.055, 0.05, 0.0)]
        for ox, oy, sx, sy, tilt in lights:
            ux, uy = dx - ox, dy - oy
            ux, uy = ux * np.cos(tilt) + uy * np.sin(tilt), -ux * np.sin(tilt) + uy * np.cos(tilt)
            d = np.sqrt((ux / sx) ** 2 + (uy / sy) ** 2)
            a = np.maximum(a, _sm((1.0 - d) * sx * rx / 2.0 + 0.5))
    out = np.full((h, w, 4), 255, np.uint8)
    out[..., 3] = (np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8)
    return out


def paint_white(tex):
    """Eye white: a cool near-white with the upper lid's shadow across the top and warm corners."""
    h, w = tex.shape[:2]
    Y, X = np.mgrid[0:h, 0:w].astype(np.float32)
    x, y = (X + 0.5) / w, (Y + 0.5) / h
    img = np.empty((h, w, 3), np.float32)
    img[:] = (0.965, 0.955, 0.970)
    s = np.minimum(np.abs(x - 0.245), np.abs(x - 0.755)) / 0.24             # 0 at an eye's middle .. 1 at its corners
    _mix(img, (0.93, 0.80, 0.80), _sm((s - 0.62) / 0.40) * 0.55)
    edge = 0.415 + 0.05 * s ** 2
    _mix(img, (0.700, 0.665, 0.775), _sm((edge - y) / 0.045) * 0.92)
    _mix(img, (0.86, 0.80, 0.84), _sm((y - 0.80) / 0.08) * 0.5)
    out = np.full((h, w, 4), 255, np.uint8)
    out[..., :3] = (np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8)
    return out


def _lid_coords(h, w):
    """(x, y) per texel of a lash sheet: x 0 at the inner corner .. 1 at the outer corner of either eye (beyond
    it: the wing's area), y in 250ths of the sheet, down."""
    X = (np.arange(w, dtype=np.float32) + 0.5) / w
    X = np.where(X > 0.5, 1.0 - X, X)
    x = (0.495 - X) / (0.495 - 0.107)
    y = (np.arange(h, dtype=np.float32) + 0.5) / h * 250.0
    return np.meshgrid(x, y)


def _tuft(x, y, x0, y0, x1, y1, base, bow=0.0):
    """A lash: a curved spike from (x0, y0) to (x1, y1), `base` wide (in 250ths) at its root. Signed distance."""
    sx = 194.0                                           # 250ths of the sheet per unit x along the lid (4:1 sheets)
    px, py = (x - x0) * sx, y - y0
    vx, vy = (x1 - x0) * sx, y1 - y0
    ln = float(np.hypot(vx, vy)) or 1.0
    t = np.clip((px * vx + py * vy) / ln ** 2, 0.0, 1.0)
    off = bow * np.sin(np.pi * t)
    d = np.hypot(px - vx * t - vy / ln * off, py - vy * t + vx / ln * off)
    return base * 0.5 * (1.0 - t) ** 0.85 - d


def paint_eyeline(tex, ink, female, weight=1.0, crease=(0.62, 0.36, 0.33)):
    """Upper lash line (thin at the inner corner, heavy and winged at the outer one), the eyelid crease above it
    and the thin lower line."""
    h, w = tex.shape[:2]
    x, y = _lid_coords(h, w)
    px = 250.0 / h
    ink = np.asarray(ink, np.float32)
    rgb = np.empty((h, w, 3), np.float32)
    rgb[:] = ink
    lid = 109.0
    # upper line: its top edge
    th = (2.5 + 20.0 * _sm(x / 0.55) + 6.0 * _sm((x - 0.60) / 0.40) * (1.0 if female else 0.6)) * (0.80 + 0.22 * weight)
    th = th * (1.16 if female else 1.12)
    d = np.minimum(y - (lid - th), lid - y + 3.0)
    d = np.minimum(d, np.minimum((x + 0.02) * 194.0, (1.02 - x) * 194.0 + 4.0))
    if not female:                                          # cut on the slant towards the corner, not square
        d = np.minimum(d, (1.0 - x) * 150.0 + (lid - y) * 0.9)
    # wing past the outer corner
    if female:
        d = np.maximum(d, _tuft(x, y, 0.93, lid - 9.0, 1.235, lid - 41.0, 20.0, -5.0))
        d = np.maximum(d, _tuft(x, y, 0.97, lid - 3.0, 1.175, lid - 8.0, 13.0, -3.0))
        for x0, x1, up, b in ((0.80, 0.93, 38.0, 10.0), (0.62, 0.71, 33.0, 8.0)):
            d = np.maximum(d, _tuft(x, y, x0, lid - 13.0, x1, lid - up, b, -3.0))
    else:
        # a boy's line ends in one sharp heavy corner, no lashes
        d = np.maximum(d, _tuft(x, y, 0.84, lid - 11.0, 1.215, lid - 33.0, 25.0, -4.0))
    a = d / px + 0.5
    # the line's lower edge and its ends glow a warm brown, as if light came through the lashes
    warm = np.asarray((0.50, 0.24, 0.20), np.float32)
    _mix(rgb, warm, (_sm((0.22 - x) / 0.26) * 0.75 + _sm((x - 1.02) / 0.20) * 0.45) * (y < 116))
    # eyelid crease
    cy = lid - (47.0 if female else 35.0) + 15.0 * (x - 0.52) ** 2 * 2.2
    cw = 1.7 * np.clip(np.sin(np.pi * np.clip((x - 0.10) / 0.86, 0, 1)), 0, 1) ** 0.6
    dc = cw - np.abs(y - cy)
    dc = np.where((x > 0.10) & (x < 0.96), dc, -9.0)
    rgb = np.where((dc > d)[..., None] & (y < 116)[..., None], np.asarray(crease, np.float32), rgb)
    a = np.maximum(a, dc / px + 0.5)
    # lower line (its own strip below y = 120): thin, only over the outer two thirds
    lo_y = 124.0
    lw = (2.6 + (6.6 if female else 5.4) * _sm((x - 0.40) / 0.5)) * _sm((x - 0.06) / 0.16)
    dl = np.where(x > 0.05, np.minimum(lw - np.abs(y - lo_y), (0.955 - x) * 194.0), -9.0)
    if female:
        for x0, x1, dn, b in ((0.90, 0.965, 17.0, 7.0), (0.80, 0.850, 16.0, 6.0), (0.69, 0.725, 13.0, 5.0)):
            dl = np.maximum(dl, _tuft(x, y, x0, lo_y, x1, lo_y + dn, b, 1.0))
    low = y > 118.5
    rgb = np.where(low[..., None], np.asarray(shade(tuple(ink), v=1.2, s=1.1), np.float32) * 0.62 + warm * 0.38, rgb)
    a = np.where(low & (x < 0.965), dl / px + 0.5, np.where(low, a, a))
    out = np.empty((h, w, 4), np.uint8)
    out[..., :3] = (np.clip(rgb, 0, 1) * 255 + 0.5).astype(np.uint8)
    out[..., 3] = (np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8)
    return out


def paint_lashes(tex, ink, female, weight=1.0):
    """The bases' unused lash cards, which stand off the face: a few curved tufts that give the lash line depth
    from the side (girls; boys keep a bare line)."""
    h, w = tex.shape[:2]
    out = np.zeros((h, w, 4), np.uint8)
    out[..., :3] = (np.asarray(ink, np.float32) * 255 + 0.5).astype(np.uint8)
    if not female or weight <= 0:
        return out
    x, y = _lid_coords(h, w)
    root = 113.0
    d = np.full((h, w), -9.0, np.float32)
    for x0, x1, up, b in ((0.50, 0.55, 22.0, 9.0), (0.66, 0.735, 30.0, 11.0), (0.80, 0.90, 37.0, 12.0),
                          (0.92, 1.07, 43.0, 13.0)):
        d = np.maximum(d, _tuft(x, y, x0, root, x1, root - up * (0.7 + 0.3 * weight), b, -4.0))
    d = np.maximum(d, np.where((x > 0.25) & (x < 0.985), np.minimum(y - (root - 6.0 * _sm((x - 0.25) / 0.4)), root + 3 - y), -9.0))
    out[..., 3] = (np.clip(d / (250.0 / h) + 0.5, 0, 1) * 255 + 0.5).astype(np.uint8)
    return out


def paint_brows(tex, color, weight=0.0, female=False, slant=0.0):
    """Drawn brows along the base's own (so the brow morphs still fit): a solid wedge, blunt and heavy at the inner end,
    with a bend two thirds out and a long sharp tail. weight: 0 a fine line .. 8 a heavy bar; slant: how far the inner end
    drops and the bend rises (-1 worried .. 1 fierce)."""
    h, w = tex.shape[:2]
    a0 = tex[..., 3].astype(np.float32) / 255.0
    Y, X = np.mgrid[0:h, 0:w].astype(np.float32)
    out = np.zeros((h, w), np.float32)
    u = h / 512.0                                            # sheet pixels per pixel of a 512 high sheet
    half = w // 2
    cols = np.arange(w)
    mass = a0.sum(0)
    on = mass > 0.8
    split = None
    xs = cols[on]
    if len(xs) < 8:
        return tex
    gaps = np.where(np.diff(xs) > 6)[0]
    split = 0.5 * (xs[gaps[0]] + xs[gaps[0] + 1]) if len(gaps) else half
    for left in (True, False):
        c = xs[(xs < split) == left]
        if len(c) < 8:
            continue
        mid = (a0[:, c] * np.arange(h)[:, None]).sum(0) / mass[c]
        inner, outer = (c.max(), c.min()) if left else (c.min(), c.max())
        fit = np.polyfit(c, mid, 2)
        t = (X - inner) / (outer - inner)                    # 0 at the nose .. 1 at the tail
        line = np.polyval(fit, X) - u * 16.0 * np.clip(1.0 - np.abs(t - 0.64) / 0.36, 0, 1) + u * 5.0 * np.clip((0.12 - t) / 0.12, 0, 1)
        line = line + u * 26.0 * slant * np.clip(1.0 - t / 0.64, -0.2, 1.0) - u * 9.0 * slant * np.clip(1.0 - np.abs(t - 0.64) / 0.36, 0, 1)
        thick = u * (24.0 + 6.0 * weight) * (0.80 if female else 1.0)
        prof = np.where(t < 0.64, 1.0 - 0.18 * t / 0.64, 0.82 * np.clip((1.04 - t) / 0.40, 0, 1) ** 0.9)
        d = thick * prof - np.abs(Y - line)
        ends = np.minimum((t + 0.045 + 0.05 * (Y - line) / max(thick, 1e-3)) * abs(outer - inner), (1.04 - t) * abs(outer - inner))
        out = np.maximum(out, np.clip(np.minimum(d, ends) / 1.4 + 0.5, 0, 1))
    res = tex.copy()
    res[..., :3] = (np.clip(np.asarray(color, np.float32), 0, 1) * 255).astype(np.uint8)
    res[..., 3] = (out * 255).astype(np.uint8)
    return res


MOUTH_INSIDE = (0.33, 0.085, 0.105)
TONGUE = (0.80, 0.36, 0.36)


def paint_mouth(tex):
    """The inside of the mouth as it is drawn: dark, with a clear tongue and white teeth. The bases paint all of it in
    skin-like pinks, so an open mouth reads as a pale patch. tex: RGBA sheet (uint8); the layout stays the base's."""
    out = tex.astype(np.float32) / 255.0
    rgb = out[..., :3]
    teeth = np.clip((rgb.min(-1) - 0.72) / 0.12, 0.0, 1.0)
    inside = float(np.median(rgb[..., 1][teeth < 0.01])) if (teeth < 0.01).any() else 0.4       # the cavity fills most of it
    tongue = np.clip((rgb[..., 1] - inside - 0.02) / 0.16, 0.0, 1.0)
    new = np.array(MOUTH_INSIDE, np.float32) * (1 - tongue[..., None]) + np.array(TONGUE, np.float32) * tongue[..., None]
    out[..., :3] = new * (1 - teeth[..., None]) + rgb * teeth[..., None]
    return (np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8)


def repaint_for(entry):
    """models.merge_face_parts hook: a cast entry's own eye, lash and brow sheets."""
    female = bool(entry.get("body", {}).get("female", entry.get("female")))
    p = dict(entry.get("face_paint") or {})
    hair = entry.get("hair", {}).get("color", (0.3, 0.2, 0.15))
    if "hair" in entry.get("tint", ()):
        hair = (0.34, 0.25, 0.22)                                    # runtime-tinted hair: neutral brown brows
    iris = p.get("iris") or entry.get("face", {}).get("eyes", {}).get("iris", (0.4, 0.3, 0.2))
    lum = 0.3 * hair[0] + 0.59 * hair[1] + 0.11 * hair[2]
    lash = p.get("lash_ink") or shade(hair, v=min(0.9, 0.13 / max(lum, 0.03)), s=0.9)
    low = entry.get("hair", {}).get("color2")               # two-coloured hair: brows and lashes match the darker one
    if low and sum(low) < sum(hair) and "hair" not in entry.get("tint", ()):
        hair = low
        lum = 0.3 * hair[0] + 0.59 * hair[1] + 0.11 * hair[2]
    brow = p.get("brows") or shade(hair, v=0.62 if lum > 0.35 else 0.9, s=1.15)

    def repaint(source, tex, sheets):
        if "facemouth" in source.lower():
            return paint_mouth(tex)
        s = source.lower()
        if "eyeiris" in s:
            return paint_iris(resize(tex), iris, female, p.get("iris_ring"), p.get("grow", 1.08))
        if "eyehighlight" in s:
            return paint_highlight(resize(tex), female, p.get("sparkle", female))
        if "eyewhite" in s:
            return paint_white(resize(tex))
        if "faceeyeline" in s:
            return paint_eyeline(resize(tex), lash, female, p.get("lash", 1.0))
        if "faceeyelash" in s:
            return paint_lashes(resize(tex), lash, female, p.get("lash", 1.0))
        if "facebrow" in s:
            return paint_brows(resize(tex), brow, p.get("brow_weight", 3.0 if not female else 1.0), female, p.get("brow_slant", 0.0))
        return tex
    return repaint


# --------------------------------------------------------------------------- skin
def _texel_points(obj, slots, size):
    """Rasterise the faces of `slots` in UV space: (position, normal, mask) per texel of a size x size sheet."""
    me = obj.data
    uvl = me.uv_layers.active.data
    co = np.array([v.co[:] for v in me.vertices])
    no = np.array([v.normal[:] for v in me.vertices])
    pos = np.zeros((size, size, 3), np.float32)
    nrm = np.zeros((size, size, 3), np.float32)
    mask = np.zeros((size, size), bool)
    me.calc_loop_triangles()
    for tri in me.loop_triangles:
        if tri.material_index not in slots:
            continue
        uv = np.array([uvl[l].uv[:] for l in tri.loops])
        P = np.stack([uv[:, 0] * size - 0.5, (1.0 - uv[:, 1]) * size - 0.5], axis=1)
        x0, y0 = np.maximum(np.floor(P.min(0)).astype(int) - 1, 0)
        x1, y1 = np.minimum(np.ceil(P.max(0)).astype(int) + 2, size)
        if x1 <= x0 or y1 <= y0:
            continue
        e1, e2 = P[1] - P[0], P[2] - P[0]
        det = e1[0] * e2[1] - e1[1] * e2[0]
        if abs(det) < 1e-9:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1) - P[0][0], np.arange(y0, y1) - P[0][1])
        b = (gx * e2[1] - gy * e2[0]) / det
        c = (gy * e1[0] - gx * e1[1]) / det
        a = 1.0 - b - c
        tol = -0.02 - 1.0 / max(np.sqrt(abs(det)), 1.0)
        ins = (a >= tol) & (b >= tol) & (c >= tol)
        if not ins.any():
            continue
        vi = list(tri.vertices)
        wt = np.stack([a[ins], b[ins], c[ins]], axis=1)
        yy, xx = np.nonzero(ins)
        pos[yy + y0, xx + x0] = wt @ co[vi]
        nrm[yy + y0, xx + x0] = wt @ no[vi]
        mask[yy + y0, xx + x0] = True
    nrm /= np.maximum(np.linalg.norm(nrm, axis=-1, keepdims=True), 1e-6)
    return pos, nrm, mask


FRINGE_LIGHT = (-0.12, -0.90, 0.46)          # towards the light the painted fringe shadow falls from


def fringe_shadow(pos, nrm, mask, hair_obj, step=2):
    """0..1 per texel: where the hair stands between the face and a high frontal light."""
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    from scipy import ndimage
    me = hair_obj.data
    ink = {i for i, s in enumerate(hair_obj.material_slots) if s.material and "line" in s.material.name.lower()}
    bvh = BVHTree.FromPolygons([v.co[:] for v in me.vertices],
                               [tuple(p.vertices) for p in me.polygons if p.material_index not in ink])
    d = Vector(FRINGE_LIGHT).normalized()
    P, N, M = pos[::step, ::step], nrm[::step, ::step], mask[::step, ::step]
    hit = np.zeros(M.shape, np.float32)
    sel = M & (N[..., 1] < 0.35)
    for y, x in np.argwhere(sel):
        q = Vector(P[y, x].tolist())
        hit[y, x] = bvh.ray_cast(q + d * 0.0015, d, 0.12)[0] is not None
    # spread into the gutter, soften the ray staircase, then a clean edge at full size
    idx = ndimage.distance_transform_edt(~sel, return_distances=False, return_indices=True)
    hit = hit[idx[0], idx[1]]
    soft = ndimage.gaussian_filter(hit, 2.2)
    soft = ndimage.zoom(soft, step, order=1)[:mask.shape[0], :mask.shape[1]]
    return _sm((soft - 0.36) / 0.28)


def paint_skin(key, face, hair_obj, entry, log=print):
    """The character's own face sheet (see the module docstring); swaps it into the face's skin slot."""
    from PIL import Image
    from scipy import ndimage
    from .. import atomic
    from .build import preview_material
    from .hairdo import _eyes
    slots = {i for i, s in enumerate(face.material_slots)
             if s.material and "face" in s.material.name.lower() and "skin" in s.material.name.lower()}
    if not slots:
        return None
    old = face.material_slots[min(slots)].material.name
    spec = palette.MATERIALS.get(old) or {}
    with Image.open(os.path.join(C.OUT_TEXTURES, spec["base"] + ".png")) as im:
        src = np.asarray(im.convert("RGB").resize((SKIN_SIZE, SKIN_SIZE), Image.LANCZOS)).astype(np.float32) / 255.0
    female = bool(entry.get("body", {}).get("female", entry.get("female")))
    p = dict(entry.get("face_paint") or {})
    hair = entry.get("hair", {}).get("color", (0.3, 0.2, 0.15))
    if "hair" in entry.get("tint", ()):
        hair = (0.45, 0.42, 0.42)
    skin = np.asarray(p.get("skin", skin_of(entry)), np.float32)
    tone = skin / np.asarray(SKIN, np.float32)              # the painter's colours are mixed for SKIN: 1 = as is
    sh = np.asarray(SKIN_SHADE, np.float32) * tone

    pos, nrm, mask = _texel_points(face, slots, SKIN_SIZE)
    X, Yy, Z = pos[..., 0], pos[..., 1], pos[..., 2]
    e = _eyes(face)
    ez, ex = 0.5 * (e[0].z + e[1].z), 0.5 * (abs(e[0].x) + abs(e[1].x))
    co = np.array([v.co[:] for v in face.data.vertices])
    lo = float(co[:, 2].min())
    fh = ez - lo                                            # eye line to chin: the unit of the lower face
    mats = [s.material.name.lower() if s.material else "" for s in face.material_slots]
    mv = [v for q in face.data.polygons if "facemouth" in mats[q.material_index] for v in q.vertices]
    skin_v = sorted({v for q in face.data.polygons if q.material_index in slots for v in q.vertices})
    F = co[skin_v]
    mid = F[(np.abs(F[:, 0]) < 0.006) & (F[:, 2] < ez - 0.18 * fh) & (F[:, 2] > ez - 0.62 * fh)]
    nose = mid[np.argmin(mid[:, 1])] if len(mid) else np.array([0.0, F[:, 1].min(), ez - 0.45 * fh])
    # the mouth line as the base paints it: the darkest texels under the nose
    lum = src @ np.array([0.299, 0.587, 0.114], np.float32)
    zone = mask & (np.abs(X) < 0.022) & (Z < nose[2] - 0.006) & (Z > lo + 0.15 * fh) & (nrm[..., 1] < -0.4)
    if zone.any() and np.ptp(lum[zone]) > 0.1:
        thr = lum[zone].min() + 0.35 * np.ptp(lum[zone])
        m = zone & (lum < thr)
        core = m & (np.abs(X) < 0.005)
        mz, mw = float(np.median(Z[core if core.sum() > 20 else m])), float(np.percentile(np.abs(X[m]), 97))
    else:
        mz, mw = float(co[mv][:, 2].max()) if mv else lo + 0.4 * fh, 0.012

    # the lips' real seam (the skin's open edge in there): the drawn line has to lie on it, or a pale slit shows beside it
    count = {}
    for q in face.data.polygons:
        if q.material_index in slots:
            for ek in q.edge_keys:
                count[ek] = count.get(ek, 0) + 1
    rim = co[sorted({i for ek, c in count.items() if c == 1 for i in ek})]
    loops = _loops(co, [ek for ek, c in count.items() if c == 1])
    rim = rim[(np.abs(rim[:, 0]) < 0.004) & (np.abs(rim[:, 2] - mz) < 0.010)] if len(rim) else rim
    seam = float(rim[:, 2].mean()) if len(rim) else None
    log(f"  anime: {key}: lip seam {seam if seam is None else round(seam, 4)} ({len(rim)}), painted {mz:.4f}")
    mz = mz if seam is None else seam

    img = np.empty((SKIN_SIZE, SKIN_SIZE, 3), np.float32)
    img[:] = skin
    front = _sm((-nrm[..., 1] - 0.05) / 0.5)
    # warm turning edges: cheeks, jaw and temples roll away into a peach tone
    _mix(img, skin * np.array([0.985, 0.86, 0.80], np.float32), (1.0 - _sm((-nrm[..., 1] - 0.10) / 0.60)) * 0.42)
    _mix(img, sh, _sm((-nrm[..., 2] - 0.55) / 0.35) * 0.55)                     # under the chin
    # the ears keep the base's drawing
    ear = mask & (np.abs(X) > 0.80 * np.abs(F[:, 0]).max()) & (Yy > -0.055) & (Z < ez + 0.035)
    er = ndimage.gaussian_filter(ear.astype(np.float32), 2.0)
    ref = np.percentile(lum[ear], 85) if ear.any() else 1.0
    _mix(img, sh * 0.96, np.clip((ref - lum) / max(ref, 0.1) * 3.2, 0, 1) * er * 0.85)
    # blush, with the faint warmth over the nose bridge; lid tint and the shade in the sockets
    blush = p.get("blush", 0.10 if female else 0.02)
    bc = skin * np.array([1.0, 0.72, 0.70], np.float32)
    for sx in (-1.0, 1.0):
        d = np.hypot((X - sx * ex * 1.12) / (0.62 * ex), (Z - (ez - 0.40 * fh)) / (0.18 * fh))
        _mix(img, bc, (1.0 - _sm(d / 1.25)) * front * blush * 1.5)
        lid = np.hypot((X - sx * ex * 1.10) / (0.70 * ex), (Z - (ez + 0.150 * fh)) / (0.135 * fh))
        _mix(img, skin * np.array([0.97, 0.76, 0.71], np.float32), (1.0 - _sm(lid / 1.15)) * front * (0.50 if female else 0.34))
        # eye shadow: strongest along the lash line, carried out past the corner
        tint = np.asarray(p.get("shadow", (0.86, 0.50, 0.50) if female else (0.74, 0.50, 0.46)), np.float32) * tone
        out_ = (X * sx - ex) / (0.55 * ex)                           # -1 inner corner .. 1 outer corner
        rise = (Z - (ez + (0.105 + 0.030 * out_) * fh)) / (0.095 * fh)
        lidc = (1.0 - _sm(np.abs(rise) / (0.95 + 0.25 * np.clip(out_, -1, 1)))) * _sm((out_ + 1.15) / 0.9) * (1.0 - _sm((out_ - 0.95) / 0.65))
        _mix(img, tint, lidc * front * p.get("shadow_amount", 0.62 if female else 0.36))
        # the fold under the eye, and the light on the cheekbone below it
        low = np.hypot((X - sx * ex * 1.06) / (0.50 * ex), (Z - (ez - 0.235 * fh)) / (0.030 * fh))
        _mix(img, tint, (1.0 - _sm(low)) * front * (0.12 if female else 0.08))
        bone = np.hypot((X - sx * ex * 1.30) / (0.34 * ex), (Z - (ez - 0.33 * fh)) / (0.055 * fh))
        _mix(img, np.minimum(skin * 1.035 + 0.02, 1.0), (1.0 - _sm(bone)) * front * 0.55)
        # a hollow below the cheekbone for the lean faces
        if p.get("hollow"):
            hx = (np.abs(X) - (1.62 * ex + 0.55 * (Z - (ez - 0.55 * fh)))) / (0.26 * ex)
            _mix(img, sh, _sm(hx) * _sm((ez - 0.36 * fh - Z) / (0.10 * fh)) * _sm((Z - (ez - 0.86 * fh)) / (0.20 * fh)) * (X * sx > 0) * p["hollow"])
        corner = np.hypot((X - sx * ex * 1.62) / (0.30 * ex), (Z - (ez + 0.01 * fh)) / (0.13 * fh))
        _mix(img, skin * np.array([0.98, 0.68, 0.62], np.float32), (1.0 - _sm(corner)) * front * (0.42 if female else 0.18))
    # the lower lid, drawn along the eye's own edge: a line that swells towards the outer corner, a lit rim below it (the lid's
    # thickness), then the soft shade of the socket
    lash = p.get("lash_ink") or shade(hair, v=min(0.9, 0.13 / max(0.3 * hair[0] + 0.59 * hair[1] + 0.11 * hair[2], 0.03)), s=0.9)
    k_, texel_, tint_low = fh / 0.075, 0.20 / SKIN_SIZE, np.array((0.80, 0.50, 0.46), np.float32) * tone
    for sx in (-1.0, 1.0):
        near = [q for q in loops if len(q) >= 8 and np.hypot(0.5 * (q[:, 0].min() + q[:, 0].max()) * sx - ex, 0.5 * (q[:, 2].min() + q[:, 2].max()) - ez) < 0.35 * ex
                and np.ptp(q[:, 0]) < 2.2 * ex]
        q = max(near, key=lambda a: np.ptp(a[:, 0])) if near else np.empty((0, 3))
        if len(q) < 8:
            continue
        x0, x1 = (q[:, 0] * sx).min(), (q[:, 0] * sx).max()
        zm = 0.5 * (q[:, 2].min() + q[:, 2].max())
        bins = np.linspace(x0, x1, 15)
        at = np.clip(np.digitize(q[:, 0] * sx, bins) - 1, 0, 13)
        lowz = [(0.5 * (bins[b] + bins[b + 1]), q[at == b, 2].min()) for b in range(14) if (at == b).any() and q[at == b, 2].min() < zm + 0.02 * fh]
        if len(lowz) < 4:
            continue
        lx, lz = np.array(lowz).T
        fit = np.polyfit(lx, lz, min(4, len(lx) - 1))
        xs = X * sx
        d = np.polyval(fit, np.clip(xs, x0, x1)) - Z                    # metres below the edge
        u = np.clip((xs - x0) / max(x1 - x0, 1e-6), 0.0, 1.0)          # 0 inner corner .. 1 outer
        inside = mask & (xs > x0) & (xs < x1) & (d > -0.004)
        th = 0.0011 * k_ * (0.40 + 1.10 * _sm((u - 0.35) / 0.55)) * _sm((u - 0.04) / 0.16) * _sm((1.0 - u) / 0.04)
        _mix(img, np.minimum(skin * np.array([1.05, 0.98, 0.97], np.float32) + 0.015, 1.0), np.exp(-((d - th - 0.0013 * k_) / (0.0010 * k_)) ** 2) * inside * 0.8)
        _mix(img, tint_low, np.exp(-((d - th - 0.0036 * k_) / (0.0012 * k_)) ** 2) * inside * _sm((u - 0.15) / 0.3) * _sm((0.95 - u) / 0.2) * (0.30 if female else 0.22))
        _mix(img, np.asarray(lash, np.float32) * 0.75 + np.array((0.30, 0.12, 0.10), np.float32) * 0.25, np.clip((th - d) / texel_ * 0.6 + 0.5, 0, 1) * inside * 0.92)
    # nose: drawn, not modelled - a plane of shade down the side away from the light and an inked wedge at the nostril
    k = fh / 0.075
    texel = 0.20 / SKIN_SIZE
    nx, nz = X / k, (Z - nose[2]) / k
    size = p.get("nose", 1.0) * (0.92 if female else 1.22)
    plane = _poly(nx, nz, [(0.0002, 0.0150 * size), (0.0066 * size, -0.0030), (0.0010, -0.0056)], texel)
    _mix(img, sh * np.array([1.0, 0.97, 0.96], np.float32), plane * front * (0.42 if female else 0.62))
    wedge = _poly(nx, nz, [(0.0006, 0.0052 * size), (0.0034 * size, -0.0040), (0.0002, -0.0054 * size)], texel)
    _mix(img, (0.36, 0.15, 0.14), wedge * front * (0.62 if female else 0.90))
    ridge = np.exp(-(nx / 0.0016) ** 2) * _sm((nz - 0.004) / 0.004) * _sm((0.030 - nz) / 0.012)          # light down the bridge, a spot on the tip
    ridge = np.maximum(ridge, np.exp(-((nx + 0.0010) / 0.0013) ** 2 - ((nz - 0.0012) / 0.0014) ** 2))
    _mix(img, np.minimum(skin * 1.05 + 0.03, 1.0), ridge * front * 0.60)
    # mouth: a tapered line that lifts at the corners, a tinted lower lip and its small light
    mw = mw * p.get("mouth_w", 1.0 if female else 1.22)
    t = np.clip(np.abs(X) / mw, 0, 1.4)
    shape = entry.get("face_shape") or {}
    bend = mouth_curve(X, shape.get("smile", 0.0), shape.get("smirk", 0.0))
    mc = mz + bend                                          # the mouth's own middle line
    line = mc + 0.0007 * k * (t ** 2.2) - 0.0005 * k * np.exp(-(X / (0.22 * mw)) ** 2)
    # pressed firmly in the middle and at the corners, lighter in between
    lw = (0.00088 if female else 0.00112) * k * (0.62 + 0.38 * np.exp(-((t - 0.10) / 0.28) ** 2) + 0.50 * np.exp(-((t - 0.90) / 0.12) ** 2)) * (t < 1.0)
    mouth = zone | (mask & (np.abs(X) < 1.35 * mw) & (np.abs(Z - mc) < 0.012))
    lip = np.asarray(p.get("lips", (0.89, 0.47, 0.47) if female else (0.90, 0.66, 0.62)), np.float32)
    if "lips" not in p:
        lip = lip * tone
    am = p.get("lip", 0.85 if female else 0.42)
    full = p.get("lip_full", 1.0)
    # lower lip: full in the middle; upper lip: two peaks with a dip between them; a small light on the lower one
    low_h = 0.0056 * k * full * np.sqrt(np.clip(1.0 - (X / (0.80 * mw)) ** 2, 0, 1))
    dl = np.clip((mc - Z) / texel, 0, 1) * np.clip((low_h - (mc - Z)) / (0.0016 * k), 0, 1)
    _mix(img, lip, dl * mouth * am)
    up_h = 0.0026 * k * full * np.clip(1.0 - t, 0, 1) ** 0.7 * (1.0 - 0.32 * np.exp(-(X / (0.13 * mw)) ** 2))
    du = np.clip((Z - mc) / texel, 0, 1) * np.clip((up_h - (Z - mc)) / (0.0008 * k), 0, 1)
    _mix(img, lip * np.array([0.93, 0.86, 0.86], np.float32), du * mouth * am)
    dg = np.hypot((X + 0.0010) / (0.26 * mw), (Z - (mc - 0.0026 * k * full)) / (0.0008 * k))
    _mix(img, np.array((1.0, 0.94, 0.92), np.float32) * tone ** 0.6, _sm((1.0 - dg) / 0.8) * mouth * (0.80 if female else 0.30))
    _mix(img, (0.36, 0.11, 0.12), np.clip((lw - np.abs(Z - line)) / texel * 0.6 + 0.5, 0, 1) * mouth * (t < 1.0) * 0.95)
    # the corners sink in, and the lower lip throws its shade on the chin
    for sx in (-1.0, 1.0):
        dc = np.hypot((X - sx * 1.02 * mw) / (0.16 * mw), (Z - mc) / (0.0024 * k))
        _mix(img, sh, (1.0 - _sm(dc)) * mouth * 0.75)
    under = _poly(X / k, (Z - mc) / k, [(-0.0046, -0.0066 * full), (0.0046, -0.0066 * full), (0.0004, -0.0066 * full - 0.0032)], texel)
    _mix(img, sh, under * front * (0.55 if female else 0.80))
    # the fringe's own shadow
    if hair_obj is not None:
        s = fringe_shadow(pos, nrm, mask, hair_obj) * mask
        _mix(img, sh * np.array([0.985, 0.95, 0.99], np.float32), s * 0.80 * _sm((Z - (ez - 0.12 * fh)) / (0.16 * fh)))
    # the scalp under the hair takes the hair's shadow tone: a parting never shows bald skin
    crown = float(co[:, 2].max())
    cheek = mask & (front > 0.9) & (np.abs(X) < 1.3 * ex) & (Z < ez - 0.2 * fh)
    dark = min(0.55, 0.60 * float(np.median(lum[cheek]))) if cheek.any() else 0.55     # relative to the base's skin
    scalp = mask & (lum < dark) & (Z > ez + 0.25 * (crown - ez))
    sm = ndimage.gaussian_filter(scalp.astype(np.float32), 3.0)
    _mix(img, shade(hair, v=0.55, s=1.1), _sm((sm - 0.35) / 0.4))
    # bleed into the gutter
    idx = ndimage.distance_transform_edt(~mask, return_distances=False, return_indices=True)
    img = img[idx[0], idx[1]]
    rel = f"{TEX_REL}/{key}/T_{key}_FaceSkin"
    atomic.save_image(Image.fromarray((np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8), "RGB"),
                      os.path.join(C.OUT_TEXTURES, rel + ".png"), optimize=True)
    name = f"M_Anime_{key}_Face_00_SKIN"
    palette.register({name: dict(kind="toon", color=(1.0, 1.0, 1.0), rough=0.85, fill=0.45, base=rel, cel="face",
                                 source_material="Face_00_SKIN")})
    new = preview_material(name)
    for i in slots:
        face.material_slots[i].material = new
    log(f"  anime: {key}: face skin painted (mouth z {mz:.3f}, half width {1000 * mw:.1f} mm, nose z {nose[2]:.3f})")
    return name


def _loops(co, edges):
    """The connected groups of boundary edges, as point arrays (coincident vertices count as one)."""
    group = {}

    def find(a):
        while group.setdefault(a, a) != a:
            group[a] = group[group[a]]
            a = group[a]
        return a
    spot = {i: tuple(np.round(co[i], 5)) for ek in edges for i in ek}
    for a, b in edges:
        group[find(spot[a])] = find(spot[b])
    out = {}
    for q in set(spot.values()):
        out.setdefault(find(q), []).append(q)
    return [np.array(q) for q in out.values()]


def _poly(x, y, pts, soft):
    """0..1 coverage of a convex polygon, its edges `soft` units wide."""
    pts = np.asarray(pts, np.float64)
    c = pts.mean(0)
    d = np.full(x.shape, 1e9, np.float32)
    for a, b in zip(pts, np.roll(pts, -1, axis=0)):
        n = np.array([b[1] - a[1], a[0] - b[0]])
        n /= max(np.linalg.norm(n), 1e-12)
        if (c - a) @ n < 0:
            n = -n
        d = np.minimum(d, (x - a[0]) * n[0] + (y - a[1]) * n[1])
    return np.clip(d / soft * 0.6 + 0.5, 0.0, 1.0)


def lift_brows(face, off=0.0022):
    """The brow cards hug the skin so closely that a broad drawn brow sinks into it: lay them just in front of it."""
    from mathutils.bvhtree import BVHTree
    from .models import MORPH_ATTR
    me = face.data
    names = [s.material.name.lower() if s.material else "" for s in face.material_slots]
    skin = [tuple(p.vertices) for p in me.polygons if "face_00_skin" in names[p.material_index]]
    brow = {v for p in me.polygons if "facebrow" in names[p.material_index] for v in p.vertices}
    if not skin or not brow:
        return
    tree = BVHTree.FromPolygons([v.co[:] for v in me.vertices], skin)
    for i in brow:
        v = me.vertices[i]
        hit, n, _, _ = tree.find_nearest(v.co)
        if hit is None:
            continue
        if n.y > 0:
            n = -n
        s = (v.co - hit).dot(n)
        if s < off:
            v.co += n * (off - s)
    for at in [a for a in me.attributes if a.name.startswith(MORPH_ATTR)]:        # raised or knitted they stay in front as well
        for i in brow:
            p = me.vertices[i].co
            d = at.data[i].vector.copy()
            if d.length < 1e-5:
                continue
            hit, n, _, _ = tree.find_nearest(p + d)
            n = -n if n.y > 0 else n
            s = (p + d - hit).dot(n)
            if s < off:
                at.data[i].vector = d + n * (off - s)
    me.update()


def settle_tongue(face, flat=0.30, back=0.014, deeper=0.0035):
    """The bases' tongue fills the whole mouth, so an open mouth shows nothing else: lay it flat and further back, and the
    dark of the mouth is seen above it. The morphs are stored as offsets, they carry it along."""
    me = face.data
    names = [s.material.name.lower() if s.material else "" for s in face.material_slots]
    uv = me.uv_layers.active.data
    pick = set()
    for p in me.polygons:
        if "facemouth" in names[p.material_index]:
            q = [uv[i].uv for i in p.loop_indices]
            if min(u.x for u in q) % 1.0 > 0.5 and min(u.y for u in q) % 1.0 > 0.5:           # the sheet's tongue quarter
                pick.update(p.vertices)
    # the teeth touch the lips from behind and show as a pale slit in a closed mouth: the whole inside sits a little deeper
    for i in {v for p in me.polygons if "facemouth" in names[p.material_index] for v in p.vertices}:
        me.vertices[i].co.y += deeper
    if not pick:
        return
    low = min(me.vertices[i].co.z for i in pick)
    for i in pick:
        v = me.vertices[i]
        v.co.z = low + (v.co.z - low) * flat + 0.0035
        v.co.y += back
    me.update()


def smooth_mesh(face):
    """One Catmull-Clark step on the warped face: the base's jaw, cheek and lid outlines are visibly angular at
    portrait distance. Weights, UVs and the stored morph deltas are interpolated with it."""
    import bpy
    for o in bpy.context.scene.objects:
        o.select_set(False)
    face.select_set(True)
    bpy.context.view_layer.objects.active = face
    mod = face.modifiers.new("Smooth", "SUBSURF")
    mod.subdivision_type = "CATMULL_CLARK"
    mod.levels = mod.render_levels = 1
    mod.use_limit_surface = False
    mod.boundary_smooth = "PRESERVE_CORNERS"
    mod.uv_smooth = "PRESERVE_BOUNDARIES"
    while face.modifiers[0].name != mod.name:                 # before the armature
        bpy.ops.object.modifier_move_up(modifier=mod.name)
    bpy.ops.object.modifier_apply(modifier=mod.name)


def match_body(rgb, skin=SKIN):
    """A base's body skin sheet moved to the tone its faces are painted in (skin_of): its skin texels become that
    tone with a little of their own light and shade; what is not skin (the scalp, painted underwear) stays."""
    a = rgb.astype(np.float32) / 255.0
    lum = a @ np.array([0.299, 0.587, 0.114], np.float32)
    warm = (a[..., 0] > a[..., 2] + 0.03) & (a[..., 0] >= a[..., 1]) & (lum > 0.68 * float(np.dot(skin, (0.299, 0.587, 0.114))))
    if warm.sum() < 1000:
        return rgb
    ref = float(np.median(lum[warm]))
    k = 1.0 + (lum / ref - 1.0) * 0.30
    out = np.where(warm[..., None], np.asarray(skin, np.float32) * np.clip(k, 0.80, 1.008)[..., None], a)
    return (np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8)


def seal_lips(face, overlap=0.0003):
    """Close the resting mouth: the bases leave half a millimetre between the lips' edges, and the teeth show through it as a pale
    slit. The edges meet on their middle line; the morphs are offsets, so the mouth opens as before."""
    me = face.data
    names = [s.material.name.lower() if s.material else "" for s in face.material_slots]
    count = {}
    for p in me.polygons:
        if "skin" in names[p.material_index]:
            for ek in p.edge_keys:
                count[ek] = count.get(ek, 0) + 1
    ids = sorted({i for ek, c in count.items() if c == 1 for i in ek})
    co = np.array([me.vertices[i].co[:] for i in ids])
    span = [q for q in _loops(np.array([v.co[:] for v in me.vertices]), [ek for ek, c in count.items() if c == 1])
            if np.abs(q[:, 0]).max() < 0.045 and abs(q[:, 0].mean()) < 0.004 and q[:, 1].mean() < -0.05]
    if not span:
        return
    rim = max(span, key=len)
    fit = np.polyfit(rim[:, 0], rim[:, 2], 6)
    for i, q in zip(ids, co):
        if np.abs(rim - q).sum(1).min() < 1e-4:
            off = q[2] - np.polyval(fit, q[0])
            if abs(off) < 0.0025:
                me.vertices[i].co.z = float(q[2] - off - np.sign(off) * overlap)
    me.update()
