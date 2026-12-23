"""
Textures painted in UV space (numpy only - no source images, no Blender).

face()    the face: skin, painted anime eyes (white, layered iris, lashes, crease), blush, nose and lip
          accents, plus the colour swatches the eyelid / brow / mouth decal meshes sample
hair()    hair sheet: strand streaks, root shadow, a zig-zag highlight band and an optional second tone
cloth()   garment atlas regions: flat colour with hem bands, piping, gradients and repeat motifs

The face texture is a front projection of the head: u = 0.5 + x / FACE_W, v = (z + FACE_Z0) / FACE_W with
x, z in metres relative to the head centre (see head.py, which places the decals in the same frame).
"""

import colorsys

import numpy as np

FACE_W = 0.20            # metres covered by the face texture (square)
FACE_Z0 = 0.125          # the texture's bottom edge is this far below the head centre
SWATCH_U = 0.035         # decal swatches sit in the unused left column (u < 0.07)
SWATCH_V = dict(skin=0.95, lash=0.85, brow=0.75, line=0.65, teeth=0.56, inside=0.48, tongue=0.40)


def _smooth(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _aa(d, px):
    """Coverage of a signed distance (positive inside), one pixel wide edge."""
    return np.clip(d / px + 0.5, 0.0, 1.0)


def _over(img, color, alpha):
    img += (np.asarray(color, np.float32) - img) * alpha[..., None].astype(np.float32)


def _mul(img, color, alpha):
    img *= 1.0 + (np.asarray(color, np.float32) - 1.0) * alpha[..., None].astype(np.float32)


def shade(c, v=1.0, s=1.0, h=0.0):
    """Colour with scaled value / saturation and shifted hue."""
    hh, ss, vv = colorsys.rgb_to_hsv(*[min(1.0, max(0.0, x)) for x in c])
    return colorsys.hsv_to_rgb((hh + h) % 1.0, min(1.0, ss * s), min(1.0, vv * v))


# --------------------------------------------------------------------------- eye shape (shared with head.py)
EYE = dict(cx=0.0385, cz=-0.012, hw=0.0240, h=0.0345, upper=0.62, tilt=0.0, inner_drop=0.0, skew=0.12,
           pu=2.3, qu=0.72, pl=2.0, ql=0.85, lash=0.0040, wing=0.26, wing_up=0.55,
           iris_w=0.60, iris_h=0.98, look=0.0)


def eye_spec(spec=None):
    return dict(EYE, **(spec or {}))


def lids(e, t):
    """(upper, lower) lid height (m, relative to the eye centre) at t in [-1 inner .. 1 outer]."""
    t = np.clip(t, -1.0, 1.0)
    base = e["tilt"] * e["hw"] * t - e["inner_drop"] * e["hw"] * (t < 0) * t * t
    ts = np.clip(t - e["skew"] * (1.0 - t * t), -1.0, 1.0)
    up = e["h"] * e["upper"] * (1.0 - np.abs(ts) ** e["pu"]) ** e["qu"]
    lo = e["h"] * (1.0 - e["upper"]) * (1.0 - np.abs(t) ** e["pl"]) ** e["ql"]
    return base + up, base - lo


def lash_width(e, t):
    """Thickness of the painted upper lash over t in [-1 .. 1 + wing]."""
    grow = 0.50 + 0.50 * _smooth((t + 1.0) / 1.7)
    inner = _smooth((t + 1.0) / 0.35)
    wing = 1.0 - _smooth((t - 1.0) / max(e["wing"], 1e-3))
    return e["lash"] * grow * (0.25 + 0.75 * inner) * np.where(t > 1.0, wing, 1.0)


def lash_top(e, t):
    """Upper edge of the painted lash (the wing carries on past the outer corner)."""
    up, _ = lids(e, t)
    over = np.maximum(t - 1.0, 0.0)
    return up + lash_width(e, t) + over * e["hw"] * e["wing_up"]


# --------------------------------------------------------------------------- face
def face(path, skin, eyes=None, iris=(0.30, 0.55, 0.85), iris2=None, lash=(0.12, 0.09, 0.10),
         brow=(0.25, 0.18, 0.16), blush=0.28, lips=None, bang_shadow=0.0, mole=None, size=2048,
         mouth_z=-0.0635, female=True):
    """Paint the face texture and save it to `path`. Colours are sRGB 0..1. Returns the eye spec used."""
    from PIL import Image
    e = eye_spec(eyes)
    px = FACE_W / size
    xs = (np.arange(size, dtype=np.float32) + 0.5) / size * FACE_W - FACE_W / 2
    zs = (size - (np.arange(size, dtype=np.float32) + 0.5)) / size * FACE_W - FACE_Z0
    X, Z = np.meshgrid(xs, zs)
    img = np.empty((size, size, 3), np.float32)
    img[:] = np.asarray(skin, np.float32)
    skin_sh = shade(skin, v=0.86, s=1.55, h=-0.012)       # warm, saturated skin shadow
    if bang_shadow > 0:                                    # soft cast shadow of the fringe on the forehead
        edge = 0.040 + 0.004 * np.sin(X * 210.0) + 0.002 * np.sin(X * 530.0 + 1.3)
        _over(img, skin_sh, _smooth((Z - edge) / 0.004) * bang_shadow)
    # blush, eyelid warmth
    for sx in (-1.0, 1.0):
        d = ((X - sx * 0.054) / 0.020) ** 2 + ((Z + 0.042) / 0.010) ** 2
        _over(img, (1.0, 0.52, 0.50), np.exp(-d * 1.6) * blush)
        d = ((X - sx * e["cx"]) / 0.022) ** 2 + ((Z - e["cz"] - e["h"] * 0.55) / 0.008) ** 2
        _over(img, skin_sh, np.exp(-d * 1.5) * 0.30)
    # nose: a small shadow tick on one side and a highlight dot
    d = np.hypot((X - 0.0020) / 0.0011, (Z + 0.0468) / 0.0019)
    _over(img, shade(skin, v=0.80, s=1.8, h=-0.02), _smooth((1.0 - d) / 0.5) * 0.55)
    # lower lip: soft tint under the mouth line
    lip = lips or shade(skin, v=0.93, s=1.9, h=-0.02)
    d = ((X) / 0.0085) ** 2 + ((Z - mouth_z + 0.0042) / 0.0016) ** 2
    _over(img, lip, np.exp(-d * 1.4) * (0.55 if female else 0.30))
    if lips:                                               # lipstick: upper lip too
        d = ((X) / 0.0100) ** 2 + ((Z - mouth_z - 0.0012) / 0.0013) ** 2
        _over(img, lip, np.exp(-d * 1.4) * 0.6)
    if mole:
        d = np.hypot(X - mole[0], Z - mole[1])
        _over(img, (0.28, 0.17, 0.15), _aa(0.0008 - d, px))
    iris2 = iris2 or shade(iris, v=1.25, s=0.75, h=0.06)
    for sx in (-1.0, 1.0):
        _eye(img, X, Z, px, e, sx, iris, iris2, lash, skin, skin_sh)
    # decal swatches (left column)
    sw = dict(skin=skin, lash=lash, brow=brow, line=shade(skin, v=0.42, s=1.9, h=-0.02), teeth=(0.98, 0.97, 0.95),
              inside=(0.52, 0.16, 0.18), tongue=(0.93, 0.50, 0.50))
    w = int(size * 0.07)
    for name, v in SWATCH_V.items():
        r0, r1 = int(size * (1 - v - 0.04)), int(size * (1 - v + 0.04))
        img[r0:r1, :w] = np.asarray(sw[name], np.float32)
    out = (np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8)
    _save(Image.fromarray(out, "RGB"), path)
    return e


def _eye(img, X, Z, px, e, sx, iris, iris2, lash, skin, skin_sh):
    hw, H = e["hw"], e["h"]
    t = (np.abs(X) - e["cx"]) / hw                       # -1 inner .. 1 outer
    side = (X * sx) > 0
    z = Z - e["cz"]
    up, lo = lids(e, t)
    near = side & (t > -1.25) & (t < 1.0 + e["wing"] + 0.3) & (np.abs(z) < H * 1.4)
    if not near.any():
        return
    inside_t = _aa((1.0 - np.abs(t)) * hw, px)
    eye = np.minimum(_aa(up - z, px), _aa(z - lo, px)) * inside_t * near
    # eye white with a cool shadow under the upper lid
    _over(img, (0.985, 0.975, 0.965), eye)
    sh = _smooth((z - (up - 0.42 * (up - lo))) / np.maximum(0.42 * (up - lo), 1e-6))
    _over(img, (0.74, 0.76, 0.90), eye * sh * 0.85)
    # iris
    ix = e["look"] * hw
    rx, rz = e["iris_w"] * hw, e["iris_h"] * H * 0.5
    icz = (lids(e, np.array(0.0))[0] + lids(e, np.array(0.0))[1]) * 0.5 + 0.03 * H
    dx, dz = (np.abs(X) - e["cx"] - ix), (z - icz)
    d = np.hypot(dx / rx, dz / rz)
    ir = _aa((1.0 - d) * min(rx, rz), px) * eye
    g = _smooth((dz / rz + 1.0) * 0.5 * 1.05)
    dark = np.asarray(shade(iris, v=0.42, s=1.15), np.float32)
    mid = np.asarray(iris, np.float32)
    lite = np.asarray(iris2, np.float32)
    col = np.where(g[..., None] < 0.5, lite + (mid - lite) * (g[..., None] * 2.0),
                   mid + (dark - mid) * ((g[..., None] - 0.5) * 2.0))
    ang = np.arctan2(dz, dx + 1e-9)
    col = col * (1.0 + 0.05 * np.sin(ang * 23.0)[..., None] * _smooth((d - 0.35) / 0.3)[..., None])
    img += (col - img) * ir[..., None]
    _over(img, shade(iris, v=0.20, s=1.1), ir * _smooth((d - 0.80) / 0.10))                 # limbal ring
    dp = np.hypot(dx / (0.37 * rx), (dz - 0.04 * rz) / (0.43 * rz))
    _over(img, shade(iris, v=0.12, s=1.0), ir * _smooth((1.0 - dp) / 0.18))                  # pupil
    glow = _smooth((-dz / rz - 0.18) / 0.5) * _smooth((d - 0.30) / 0.2) * (1.0 - _smooth((d - 0.72) / 0.12))
    _over(img, shade(iris2, v=1.25, s=0.55), ir * glow * 0.80)                                # lower glow
    lsh = 1.0 - _smooth((up - z) / (0.30 * H))
    _over(img, shade(iris, v=0.10, s=1.0), ir * lsh * 0.70)                                   # lash shadow
    # highlights (the key light sits to the same side for both eyes)
    for hx, hz, hr, ha in ((-0.36, 0.40, 0.27, 1.0), (0.42, -0.46, 0.12, 0.92)):
        dh = np.hypot((dx * sx - hx * rx) / (hr * rx), (dz - hz * rz) / (hr * 0.8 * rz))
        _over(img, (1.0, 1.0, 1.0), _aa((1.0 - dh) * hr * rx, px) * eye * ha)
    # upper lash (with wing), crease, lower lash
    tw = (np.abs(X) - e["cx"]) / hw
    upw = lids(e, tw)[0] + np.maximum(tw - 1.0, 0.0) * hw * e["wing_up"]
    top = lash_top(e, tw)
    in_t = _aa((tw + 1.04) * hw, px) * _aa((1.0 + e["wing"] - tw) * hw, px)
    band = np.minimum(_aa(top - z, px), _aa(z - (upw - 0.0004), px)) * in_t * near
    _over(img, lash, band)
    _over(img, shade(lash, v=2.6, s=1.4), band * _smooth((tw - 0.2) / 0.9) * _aa((upw + 0.0007) - z, px) * 0.35)
    cz_ = top + 0.0017 + 0.0010 * (1.0 - tw * tw)
    crease = np.minimum(_aa(cz_ + 0.00045 - z, px), _aa(z - cz_, px)) * _smooth((tw + 0.75) / 0.3) * \
        (1.0 - _smooth((tw - 0.55) / 0.35)) * near
    _over(img, skin_sh if False else shade(skin, v=0.62, s=1.9, h=-0.02), crease * 0.85)
    lw = 0.00035 + 0.00055 * _smooth((tw - 0.0) / 1.0)
    low = np.minimum(_aa(lo + 0.0002 - z, px), _aa(z - (lo - lw), px)) * _smooth((tw + 0.25) / 0.5) * \
        _aa((1.0 - tw) * hw, px) * near
    _over(img, lash, low * 0.85)


# --------------------------------------------------------------------------- hair
def hair(path, color, color2=None, highlight=None, band=(0.100, 0.150), ombre=(0.45, 0.30), size=(1024, 2048),
         length=1.0, seed=3, accent=None, accent2=None, contrast=1.0, sheen=0.44):
    """Hair sheet: u across a lock, v = distance from the crown / `length` metres (hair.py UVs).
    color2: second tone the hair fades into below ombre[0] (metres) over ombre[1].
    accent: colour of a second sheet painted to the right of the first (hair.Hair.split: streaks, inner
    layers; accent2: its ombre tone). contrast scales the painted shading (runtime-tinted hair is painted
    near white and wants a little more of it); sheen: opacity of the highlight band."""
    from PIL import Image
    rng = np.random.default_rng(seed)
    img = _hair_sheet(color, color2, highlight, band, ombre, size, length, rng, contrast, sheen)
    if accent is not None:
        acc = _hair_sheet(accent, accent2, None, band, ombre, size, length, rng, contrast)
        # dyed from the ears down: near the crown an accent lock is painted like the hair it lies in, so its root
        # never shows as a coloured line in the parting
        D = (np.arange(size[1], dtype=np.float32) + 0.5) / size[1] * length
        jag = 0.014 * np.sin(np.arange(size[0], dtype=np.float32) * 0.19) * np.sin(np.arange(size[0], dtype=np.float32) * 0.047)
        k = _smooth((D[:, None] + jag[None] - 0.150) / 0.030)[..., None]
        img = np.concatenate([img, img + (acc - img) * k], axis=1)
    out = (np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8)
    _save(Image.fromarray(out, "RGB"), path)


HAIR_TOP_U = 0.80        # hair.TOP_U: u below it is a lock's lit face, above it the underside strip
HAIR_LANES = 4           # hair.LANES: strand patterns side by side in the lit part


def _strands(T, D, rng, n, drift=0.02):
    """Fine strands along a lock: 1-D noise across it (n cells) that wanders slowly down its length. -1..1"""
    m = n + 8
    knots = rng.uniform(-1.0, 1.0, m).astype(np.float32)
    ph = rng.uniform(0, 6.28, 3)
    x = T * n + 4.0 + drift * n * (np.sin(D * 9.0 + ph[0]) + 0.5 * np.sin(D * 23.0 + ph[1]))
    i = np.clip(np.floor(x).astype(np.int32), 0, m - 2)
    f = _smooth(x - i)
    return knots[i] * (1.0 - f) + knots[i + 1] * f


def _hair_sheet(color, color2, highlight, band, ombre, size, length, rng, contrast=1.0, sheen=0.44):
    """One hair sheet. u: across a lock - HAIR_LANES differently painted lit faces in u < HAIR_TOP_U, the
    lock's underside (the darker inner tone that gives the mass its depth) beyond them; v: metres from the crown.

    A lane is painted the way character artists paint anime hair: a two- to three-tone clump shape (broad light
    and shade across the lock), fine strand lines following it, a darker root and edges, and a highlight band
    with pointed borders."""
    w, h = size
    d = (np.arange(h, dtype=np.float32) + 0.5) / h * length          # row 0 = crown
    lw = int(round(w * HAIR_TOP_U / HAIR_LANES))
    base_c = np.asarray(color, np.float32)
    dark = np.asarray(shade(color, v=0.66, s=1.14, h=-0.012), np.float32)
    lite = np.asarray(shade(color, v=1.22, s=0.88, h=0.010), np.float32)
    hl = np.asarray(highlight or shade(color, v=1.55, s=0.50, h=0.03), np.float32)
    if highlight is None and float(np.mean(base_c)) < 0.30:
        hl = np.asarray(shade(color, v=2.4, s=0.75, h=0.02), np.float32) + 0.06
    lo, hi = band
    mid = 0.5 * (lo + hi)
    img = np.empty((h, w, 3), np.float32)

    def tint(D):                                                     # colour towards the tips
        return _smooth((D - ombre[0]) / max(ombre[1], 1e-3))[..., None] if color2 is not None else None

    for lane in range(HAIR_LANES):
        t = (np.arange(lw, dtype=np.float32) + 0.5) / lw
        T, D = np.meshgrid(t, d)
        broad = _strands(T, D, rng, 4, 0.010)
        medium = _strands(T, D, rng, 13, 0.006)
        fine = _strands(T, D, rng, 44, 0.004)
        c1, d1, l1 = base_c, dark, lite
        col = np.empty(T.shape + (3,), np.float32)
        col[:] = c1
        k = tint(D)
        if k is not None:
            c2 = np.asarray(color2, np.float32)
            col += (c2 - c1) * k
            d1 = dark + (np.asarray(shade(color2, v=0.66, s=1.14, h=-0.012), np.float32) - dark) * k
            l1 = lite + (np.asarray(shade(color2, v=1.22, s=0.88, h=0.010), np.float32) - lite) * k
        # light and shade of the clump: a lit ridge off centre, a shaded flank, with strand-broken borders
        x = T + 0.045 * medium + 0.02 * fine
        ridge = np.exp(-((x - 0.40) / 0.17) ** 2)
        flank = _smooth((x - 0.66) / 0.05) * 0.85
        col += (l1 - col) * (ridge * 0.34 * contrast)[..., None]
        col += (d1 - col) * (flank * 0.42 * contrast)[..., None]
        # strand lines: the troughs of the medium / fine noise, thin and dark; crests a touch lighter
        line = _smooth((-medium - 0.30) / 0.35) * 0.42 + _smooth((-fine - 0.45) / 0.30) * 0.30
        col += (d1 - col) * (np.clip(line, 0, 1) * 0.62 * contrast)[..., None]
        crest = _smooth((fine - 0.45) / 0.35) * 0.5 + _smooth((broad - 0.35) / 0.4) * 0.35
        col += (l1 - col) * (np.clip(crest, 0, 1) * 0.30 * contrast)[..., None]
        # edges and root
        edge = _smooth((np.abs(T - 0.5) * 2.0 - 0.80) / 0.20)
        col += (d1 - col) * (edge * 0.60 * contrast)[..., None]
        root = 1.0 - _smooth((D - 0.012 - 0.020 * (0.5 + 0.5 * medium)) / 0.045)
        col += (d1 - col) * (root * 0.70)[..., None]
        # just under the band the hair is a little deeper: the highlight sits on it
        col += (d1 - col) * (np.exp(-((D - hi - 0.030) / 0.022) ** 2) * 0.22 * contrast)[..., None]
        # highlight: a clean band whose borders run out into tapered points, a few long and most short, the way it is
        # drawn - not a streak per strand, which breaks up into specks on dark hair
        bow = np.clip(1.0 - np.abs(T - 0.45) * 1.7, 0.0, 1.0)
        reach = []
        for cells in (9, 11):
            x = T * cells + 0.10 * np.sin(D * 40.0 + lane) + 0.5 * (len(reach) % 2)
            c = np.clip(np.floor(x).astype(np.int32), 0, cells + 1)
            tall = (rng.uniform(0.0, 1.0, cells + 2) ** 1.6).astype(np.float32)
            tooth = 1.0 - np.abs(2.0 * (x - np.floor(x)) - 1.0)
            reach.append((0.16 + (0.30 + 0.85 * tall[c]) * tooth) * (0.30 + 0.70 * bow))
        up = mid - (hi - lo) * 0.80 * reach[0]
        dn = mid + (hi - lo) * 0.95 * reach[1]
        a = _smooth((D - up) / 0.007) * (1.0 - _smooth((D - dn) / 0.009))
        a *= 1.0 - 0.22 * _smooth((-fine - 0.25) / 0.4)                # the strand lines run on through it
        a *= 1.0 - _smooth((np.abs(T - 0.5) * 2.0 - 0.72) / 0.22)
        col += (hl - col) * (np.clip(a, 0, 1) * min(1.0, sheen * 1.35))[..., None]
        core = _smooth((D - (up + 0.35 * (dn - up)) + 0.004) / 0.008) * (1.0 - _smooth((D - (up + 0.65 * (dn - up))) / 0.008))
        col += (np.minimum(hl * 1.18 + 0.05, 1.0) - col) * (np.clip(a * core, 0, 1) * min(1.0, sheen * 1.1) * 0.65)[..., None]
        x0 = lane * lw
        img[:, x0:x0 + lw] = col
    # the underside strip: the hair's shadow tone, flat
    und = np.empty((h, w - HAIR_LANES * lw, 3), np.float32)
    und[:] = base_c
    if color2 is not None:
        und += (np.asarray(color2, np.float32) - base_c) * tint(d[:, None])
    img[:, HAIR_LANES * lw:] = und * np.array([0.62, 0.60, 0.72], np.float32)
    return img


# --------------------------------------------------------------------------- shard hair (shards.py)
def shard_hair(path, color, color2=None, highlight=None, band=(0.105, 0.150), ombre=(0.12, 0.02), size=(1024, 2048), length=1.0,
               seed=3, accent=None, accent2=None, contrast=1.0, sheen=0.8, jag=0.030):
    """Sheet of the sculpted locks, in hair()'s layout: flat drawn tones instead of combed strands. Each lane has a lit rim
    along one edge and a shade tone along the other, a few tapered ink strokes that start at the root or run out before
    the tip, and a glossy wedge with a toothed lower border; the last lane is the same lock in the shade tone, for the
    inner layers. color2: the lower colour, beyond a drawn zigzag border (jag: height of its teeth in metres)."""
    from PIL import Image
    rng = np.random.default_rng(seed)
    img = _shard_sheet(color, color2, highlight, band, ombre, size, length, rng, contrast, sheen, jag)
    if accent is not None:
        img = np.concatenate([img, _shard_sheet(accent, accent2, None, band, ombre, size, length, rng, contrast, sheen, jag)], axis=1)
    _save(Image.fromarray((np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8), "RGB"), path)


def _shard_sheet(color, color2, highlight, band, ombre, size, length, rng, contrast, sheen, jag):
    w, h = size
    d = (np.arange(h, dtype=np.float32) + 0.5) / h * length
    lw = int(round(w * HAIR_TOP_U / HAIR_LANES))
    lum = float(np.dot(color, (0.299, 0.587, 0.114)))

    def tones(c):
        """(base, shade, rim, ink, gloss) of a hair colour. Shades turn towards blue-violet, never to grey."""
        l = float(np.dot(c, (0.299, 0.587, 0.114)))
        lift = 1.0 if l > 0.25 else 1.7
        gloss = np.asarray(highlight, np.float32) if highlight is not None else np.minimum(
            np.asarray(shade(c, v=1.45 * lift, s=0.55), np.float32) + (0.10 if l > 0.25 else 0.13), 1.0)
        return (np.asarray(c, np.float32), np.asarray(shade(c, v=0.76, s=1.16, h=0.012 if c[2] > c[0] else -0.018), np.float32),
                np.minimum(np.asarray(shade(c, v=1.20 * lift, s=0.74), np.float32) + 0.03, 1.0),
                np.asarray(shade(c, v=0.46 if l > 0.25 else 0.40, s=1.2, h=-0.01), np.float32), gloss)
    A = tones(color)
    B = tones(color2) if color2 is not None else None
    img = np.empty((h, w, 3), np.float32)
    px = 1.0 / lw
    for lane in range(HAIR_LANES):
        T, D = np.meshgrid((np.arange(lw, dtype=np.float32) + 0.5) / lw, d)
        k = None
        if B is not None:
            teeth = 3.0
            x = T * teeth + 0.35 * lane
            c = np.floor(x).astype(np.int32)
            tall = rng.uniform(0.35, 1.0, int(teeth) + 4).astype(np.float32)
            f = x - np.floor(x)
            saw = 1.0 - np.abs(f - 0.45) / np.where(f < 0.45, 0.45, 0.55)
            k = _smooth((D - ombre[0] - (saw * tall[c] - 0.3) * jag) / max(ombre[1] * 0.08, 0.0012) + 0.5)
        ton = [a[None, None] + (0.0 if k is None else (b - a)[None, None] * k[..., None]) for a, b in zip(A, B or A)]
        tone = (1.0, 0.925, 1.045, 1.0)[lane % 4]                    # neighbours differ a little: the locks separate
        ton[0], ton[1] = np.minimum(ton[0] * tone, 1.0), ton[1] * tone
        base, dark, rim, ink, gloss = [np.broadcast_to(t, T.shape + (3,)) for t in ton]
        broad, fine = _strands(T, D, rng, 5, 0.012), _strands(T, D, rng, 52, 0.003)
        silk = _strands(T, D, rng, 23, 0.006)
        col = base.copy()
        # a long soft gradient under the drawn tones: deep at the roots, clear and light towards the ends
        col += (dark - col) * (0.42 * contrast * (1.0 - _smooth(D / 0.10)))[..., None]
        col += (rim - col) * (0.30 * contrast * _smooth((D - 0.16) / 0.22))[..., None]
        # the soft glow round the highlight, combed into streaks
        mid, wide = 0.5 * (band[0] + band[1]), 0.075
        if lane < HAIR_LANES - 1:
            glow = np.exp(-((D - mid - 0.012 * silk) / wide) ** 2) * (0.55 + 0.45 * silk) * np.sin(np.pi * np.clip(T, 0, 1)) ** 0.6
            col += (gloss - col) * (0.34 * sheen * np.clip(glow, 0.0, 1.0))[..., None]
        # the body of the lock: a slow gradient and the faintest hair, so big flats do not look like plastic
        col += (rim - col) * (0.10 * contrast * _smooth((broad - 0.1) / 0.6))[..., None]
        col += (dark - col) * (contrast * (0.16 * _smooth((-broad - 0.1) / 0.6) + 0.17 * _smooth((-fine - 0.35) / 0.4)))[..., None]
        # shade along one edge, with a hard border that wanders
        edge = 0.74 + 0.040 * np.sin(D * 31.0 + 2.0 * lane) + 0.02 * broad
        col += (dark - col) * (_smooth((T - edge) / (1.6 * px)) * 0.85 * contrast)[..., None]
        # lit bevel along the other one
        bev = _smooth((T - 0.035) / (1.5 * px)) * _smooth((0.105 + 0.012 * np.sin(D * 40.0 + lane) - T) / (1.5 * px))
        col += (rim - col) * (bev * 0.85)[..., None]
        # ink strokes, thin at both ends
        for j in range(5):
            x0 = 0.18 + 0.60 * (j + rng.uniform(0.15, 0.85)) / 5.0
            a = rng.choice([0.0, 0.05, 0.11, 0.17, 0.25])
            b = a + rng.uniform(0.05, 0.13)
            s = np.clip((D - a) / (b - a), 0.0, 1.0)
            wd = (2.4 * px + 0.004) * np.sin(np.pi * np.clip(s, 0, 1)) ** 0.7
            xx = x0 + 0.03 * np.sin(D * 14.0 + j * 1.7)
            on = _smooth((wd - np.abs(T - xx)) / (1.2 * px) + 0.5) * (s > 0) * (s < 1)
            col += (ink - col) * (on * 0.62)[..., None]
        # gloss: a crisp wedge, smooth on top, toothed below; none on the under layer
        if lane < HAIR_LANES - 1:
            lo, hi = band
            x = T * 4.0 + 0.5 * lane
            c = np.floor(x).astype(np.int32)
            f = x - np.floor(x)
            tall = rng.uniform(0.0, 1.0, 9).astype(np.float32) ** 1.4
            saw = 1.0 - np.abs(f - 0.5) * 2.0
            up = lo + 0.010 * (2.0 * T - 1.0) ** 2
            dn = lo + (hi - lo) * (0.30 + saw * (0.35 + 0.95 * tall[c]))
            on = _smooth((D - up) / 0.0016) * _smooth((dn - D) / 0.0016) * _smooth((T - 0.13) / 0.02) * _smooth((edge - 0.01 - T) / 0.02)
            col += (gloss - col) * (on * sheen)[..., None]
        else:
            col = col * 0.30 + dark * 0.70 * np.array([0.90, 0.90, 0.96], np.float32)
        root = 1.0 - _smooth((D - 0.004) / 0.030)
        col += (dark - col) * (root * 0.45)[..., None]
        img[:, lane * lw:(lane + 1) * lw] = col
    und = np.broadcast_to(A[1][None, None], (h, w - HAIR_LANES * lw, 3)).copy()
    if B is not None:
        und += (B[1] - A[1]) * _smooth((d[:, None, None] - ombre[0]) / 0.004)
    img[:, HAIR_LANES * lw:] = und * np.array([0.80, 0.80, 0.90], np.float32)
    return img


# --------------------------------------------------------------------------- cloth detail
# Tailoring painted over a garment rectangle (Atlas.paint): what a texture artist adds on top of the flat
# colours - seams, pockets, plackets, lapels, pleat and fold shading, soft ambient darkening. Positions are
# in the part's UVs (u round the part, v along it); sizes are in metres, converted with style["dims"] =
# (metres round the part, metres along it). wrap: u is periodic (closed shells).
_DETAIL_KEYS = ("blocks", "patches", "lapel", "pleats", "shade", "creases", "seams", "lines", "stitch", "pockets", "dots", "ribs")
SHADOW_TINT = (0.70, 0.72, 0.86)          # painted cloth shadow: darker and a touch cooler


def _tone(img, alpha, amount=1.0, tint=SHADOW_TINT):
    """Darken towards the shadow tint; cloth that is already near black is lifted instead (a crease or a seam
    on a black coat reads as a lighter line)."""
    a = np.clip(alpha, 0.0, 1.0).astype(np.float32) * amount
    lum = img @ np.array([0.299, 0.587, 0.114], np.float32)
    dark = _smooth((0.20 - lum) / 0.10)
    t = np.asarray(tint, np.float32)
    img *= 1.0 + (t - 1.0) * (a * (1.0 - dark))[..., None]
    img += (np.array([0.115, 0.115, 0.15], np.float32) * (a * dark)[..., None])


def _lift(img, alpha, amount=0.5):
    a = (np.clip(alpha, 0.0, 1.0) * amount).astype(np.float32)[..., None]
    img += (np.minimum(img * 1.25 + 0.10, 1.0) - img) * a


def _detail(img, U, V, style):
    h, w = img.shape[:2]
    W, H = style.get("dims", (1.0, 1.0))
    wrap = bool(style.get("wrap", False))
    mu, mv = W / w, H / h                                 # metres per pixel
    px = max(mu, mv)
    line_w = max(0.0016, 1.3 * px)                        # seam width (m)

    def du(u0):
        d = U - u0
        return ((d + 0.5) % 1.0 - 0.5) if wrap else d

    def seg(u0, v0, u1, v1):
        """Distance (m) to a segment."""
        ax, ay = du(u0) * W, (V - v0) * H
        bx, by = (((u1 - u0 + 0.5) % 1.0 - 0.5) if wrap else (u1 - u0)) * W, (v1 - v0) * H
        t = np.clip((ax * bx + ay * by) / max(bx * bx + by * by, 1e-12), 0.0, 1.0)
        return np.hypot(ax - t * bx, ay - t * by)

    for u0, u1, v0, v1, col in style.get("blocks", ()):
        uc, uh = 0.5 * (u0 + u1), 0.5 * abs(u1 - u0)
        a = _aa((uh - np.abs(du(uc))) * W, px) * _aa((V - v0) * H, px) * _aa((v1 - V) * H, px)
        _over(img, col, a)
    for u0, u1, v0, v1, col in style.get("patches", ()):      # a quilted pad: a hexagon, a raised rim, stitched channels
        uc, vc, hw, hh = 0.5 * (u0 + u1), 0.5 * (v0 + v1), 0.5 * abs(u1 - u0) * W, 0.5 * (v1 - v0) * H
        x_, y_ = np.abs(du(uc)) * W, (V - vc) * H
        d = np.minimum(hh - np.abs(y_), hw - x_ - np.maximum(np.abs(y_) - 0.45 * hh, 0.0) * 0.62)
        on = _aa(d, px)
        _over(img, col, on)
        _over(img, shade(col, v=0.62), on * _aa(0.006 - d, px))
        inner = on * _aa(d - 0.007, px)
        ch = np.abs(((y_ + 0.35 * x_) / 0.022) % 1.0 - 0.5) * 2.0
        _tone(img, _smooth((ch - 0.70) / 0.25) * inner, 0.55)
        _lift(img, _smooth((0.50 - np.abs(ch - 0.30)) / 0.3) * inner, 0.38)
        _tone(img, np.exp(-np.maximum(-d, 0.0) / 0.006) * (d < 0), 0.35)
    lp = style.get("lapel")
    if lp:
        # open fronts: a turned-back lapel along both front edges above the button point, with a notch
        e = np.minimum(U, 1.0 - U) * W
        v0 = lp.get("v0", 0.55)
        t = np.clip((V - v0) / max(1.0 - v0, 1e-3), 0.0, 1.0)
        wd = lp.get("w", 0.05) * np.sin(np.clip(t * 1.25, 0.0, 1.0) * np.pi * 0.5) ** 0.8
        cut = np.clip(1.0 - np.abs(V - lp.get("notch", 0.80)) * H / 0.012, 0.0, 1.0) * 0.45
        wd = wd * (1.0 - cut)                               # the notch bites into the lapel
        on = (t > 0.02) * (wd > 0.004)
        _over(img, lp.get("color", shade(style["_color"], v=1.12)), _aa(wd - e, px) * on)
        if lp.get("trim") is not None:                         # metal piping along its edge
            rim = (np.abs(e - wd + 0.0035) < 0.0022) & (on > 0)
            _over(img, lp["trim"], rim.astype(np.float32))
            _gild(img, rim, U, V, (W, H))
        _tone(img, _aa(line_w * 0.5 - np.abs(e - wd), px) * on, 0.75)
        _tone(img, np.exp(-np.maximum(e - wd, 0.0) / 0.012) * (e > wd) * on, 0.30)
    pl = style.get("pleats")
    if pl:
        f = (U * pl["n"] + pl.get("phase", 0.0)) % 1.0
        fall = 0.30 + 0.70 * (1.0 - V) ** 0.8             # the pleats open towards the hem
        dep = pl.get("depth", 0.5)
        _tone(img, _smooth((f - 0.42) / 0.50) * fall, dep)
        _tone(img, _aa(line_w * 0.6 - (1.0 - f) * W / pl["n"], px) * (0.5 + 0.5 * fall), 0.9)
        _lift(img, _smooth((0.10 - f) / 0.08) * (f < 0.12) * fall, 0.44 * dep)
    rb = style.get("ribs")
    if rb:
        f = np.abs(((U * rb["n"]) % 1.0) - 0.5) * 2.0
        band = ((V <= rb.get("v1", 2.0)) & (V >= rb.get("v0", -1.0))).astype(np.float32)
        _tone(img, _smooth((f - 0.45) / 0.4) * band, rb.get("depth", 0.35))
    sh = style.get("shade")
    if sh:
        if sh.get("top"):
            d, s = sh["top"]
            _tone(img, (1.0 - _smooth((1.0 - V) * H / d)) ** 1.5, s)
        if sh.get("bottom"):
            d, s = sh["bottom"]
            _tone(img, (1.0 - _smooth(V * H / d)) ** 1.3, s)
        for u0, v0, ru, rv, s in sh.get("spots", ()):
            q = (du(u0) * W / ru) ** 2 + ((V - v0) * H / rv) ** 2
            _tone(img, np.exp(-q * 1.2), s)
        for v0, d, s in sh.get("under", ()):              # cast shade below a line (belts, collars, flaps)
            y = (v0 - V) * H
            _tone(img, (y > 0) * np.exp(-np.maximum(y, 0.0) / d), s)
    for fd in style.get("creases", ()):
        n = fd.get("n", 3)
        L = fd.get("len", 0.06)
        t0 = fd.get("thick", 0.0032)
        x = du(fd["u"]) * W
        s = fd.get("s", 0.8)
        for k in range(n):
            o = k - (n - 1) / 2.0
            Lk = L * (1.0 - 0.28 * ((k * 5 + 1) % 3) / 2.0)
            xs = x - fd.get("shift", 0.0) * o
            y = (V - fd["v"]) * H - o * fd.get("gap", 0.014) - fd.get("tilt", 0.0) * xs \
                - (fd.get("curve", 0.0) + fd.get("fan", 0.0) * o) * xs * xs / max(L, 1e-3)
            lens = t0 * np.clip(1.0 - (2.0 * xs / Lk) ** 2, 0.0, 1.0) ** 0.8
            _tone(img, _aa(lens - np.abs(y), px) * (lens > 0), s)
            _tone(img, np.exp(-np.maximum(-y, 0.0) / (t0 * 2.5)) * (y < 0) * (lens > t0 * 0.15), s * 0.28)
    for axis, pos, a0, a1 in style.get("seams", ()):
        if axis == "u":
            d = np.abs(du(pos)) * W
            m = _aa((V - a0) * H, px) * _aa((a1 - V) * H, px)
        else:
            d = np.abs(V - pos) * H
            m = 1.0 if a0 is None else _aa((U - a0) * W, px) * _aa((a1 - U) * W, px)
        _tone(img, _aa(line_w * 0.5 - d, px) * m, 0.62)
    for u0, v0, u1, v1 in style.get("lines", ()):
        _tone(img, _aa(line_w * 0.5 - seg(u0, v0, u1, v1), px), 0.70)
    for axis, pos, a0, a1 in style.get("stitch", ()):
        if axis == "u":
            d, along = np.abs(du(pos)) * W, V * H
            m = _aa((V - a0) * H, px) * _aa((a1 - V) * H, px)
        else:
            d, along = np.abs(V - pos) * H, U * W
            m = 1.0 if a0 is None else _aa((U - a0) * W, px) * _aa((a1 - U) * W, px)
        _lift(img, _aa(line_w * 0.4 - d, px) * m * (((along / 0.009) % 1.0) < 0.62), 0.55)
    for pk in style.get("pockets", ()):
        x = du(pk["u"]) * W                                 # from the pocket centre
        y = (V - pk["v"]) * H - pk.get("tilt", 0.0) * x
        hw, hh = pk.get("w", 0.09) / 2, pk.get("h", 0.10) / 2
        kind = pk.get("kind", "patch")
        if kind == "welt":
            inx = _aa(hw - np.abs(x), px)
            _tone(img, _aa(0.0030 - np.abs(y), px) * inx, 0.95)
            _lift(img, _aa(0.0016 - np.abs(y + 0.0050), px) * inx, 0.35)
            _tone(img, (y < 0) * np.exp(-np.maximum(-y, 0.0) / 0.012) * inx, 0.22)
            continue
        r = min(hw, hh) * 0.35                              # rounded lower corners
        qx, qy = np.abs(x) - (hw - r), np.maximum(-y, 0.0) - (hh - r)
        sd = np.where(y < 0, np.hypot(np.maximum(qx, 0.0), np.maximum(qy, 0.0)) + np.minimum(np.maximum(qx, qy), 0.0) - r,
                      np.maximum(np.abs(x) - hw, y - hh))
        _tone(img, _aa(line_w * 0.5 - np.abs(sd), px), 0.70)
        _lift(img, _aa(line_w * 0.35 - np.abs(sd + 0.0045), px) * (((x + y) / 0.009) % 1.0 < 0.6), 0.40)
        _tone(img, (sd > 0) * (y < hh * 0.6) * np.exp(-np.maximum(sd, 0.0) / 0.006), 0.22)
        if kind == "flap":
            fy = hh - pk.get("flap", 0.36) * 2 * hh * (1.0 - 0.22 * (np.abs(x) / hw) ** 2)
            _tone(img, _aa(y - fy, px) * (sd < 0), 0.16)
            _tone(img, _aa(line_w * 0.5 - np.abs(y - fy), px) * (sd < 0), 0.75)
            _tone(img, (y < fy) * np.exp(-np.maximum(fy - y, 0.0) / 0.008) * (sd < 0), 0.30)
            if pk.get("button") is not None:
                d = np.hypot(x, y - (fy + 0.011))
                _over(img, shade(pk["button"], v=0.55), _aa(0.0062 - d, px))
                _over(img, pk["button"], _aa(0.0046 - d, px))
    for u0, v0, r, col in style.get("dots", ()):
        x, y = du(u0) * W, (V - v0) * H
        d = np.hypot(x, y)
        _tone(img, np.exp(-np.hypot(x - 0.002, y + 0.003) / (r * 0.9)) * (d > r), 0.35)
        _over(img, shade(col, v=0.5, s=1.1), _aa(r * 1.28 - d, px))
        _over(img, col, _aa(r - d, px))
        _over(img, shade(col, v=1.35, s=0.6), _aa(r * 0.36 - np.hypot(x + r * 0.3, y - r * 0.3), px) * 0.8)


# --------------------------------------------------------------------------- relief, metal and leather
def _relief(img, field, U, V, dims):
    """Shade a garment's fold field (folds.Folds): hard-edged cool shadows, darker cores, soft lit slopes."""
    h, w = img.shape[:2]
    # evaluated at half resolution when the rectangle is large: folds are centimetres wide
    step = 2 if max(h, w) > 700 else 1
    sh, core, light = field.shading(U[::step, ::step], V[::step, ::step], max(dims[0] / w, dims[1] / h) * step)
    if step > 1:
        from scipy.ndimage import zoom
        sh, core, light = [np.clip(zoom(a, step, order=1, grid_mode=True, mode="nearest"), 0, 1)[:h, :w]
                           for a in (sh, core, light)]
    lum = (img @ np.array([0.299, 0.587, 0.114], np.float32))[..., None]
    dark = _smooth((0.34 - lum) / 0.22)                    # near-black cloth: its folds read by their lit side
    img += (np.minimum(img * 1.12 + 0.045, 1.0) - img) * (light * 0.55)[..., None] * (1.0 - dark)
    img += np.array([0.120, 0.128, 0.165], np.float32) * light[..., None] * dark
    img *= 1.0 + (np.array([0.735, 0.725, 0.850], np.float32) - 1.0) * (sh * 0.92)[..., None]
    img *= 1.0 + (np.array([0.70, 0.68, 0.80], np.float32) - 1.0) * (core * 0.80)[..., None]


def is_metal(c):
    """Colours of the trims that are drawn as metal: gold / brass, and bright neutral silver."""
    r, g, b = [float(x) for x in c]
    return (0.80 <= r and 0.62 <= g / max(r, 1e-6) <= 0.86 and b / max(r, 1e-6) < 0.46)


_GOLD_RAMP = ((0.00, (0.50, 0.44, 0.52)), (0.26, (0.86, 0.76, 0.62)), (0.42, (1.00, 1.00, 1.00)), (0.52, (1.10, 1.24, 1.70)),
              (0.60, (1.02, 1.04, 1.06)), (0.80, (0.88, 0.80, 0.66)), (1.00, (0.62, 0.54, 0.54)))


def _ramp(t, keys):
    t = np.clip(t, 0.0, 1.0)
    xs = [k[0] for k in keys]
    return np.stack([np.interp(t, xs, [k[1][i] for k in keys]) for i in range(3)], axis=-1).astype(np.float32)


def _gild(img, mask, U, V, dims):
    """Metal trim: slanted light / dark reflections and a dark bevel round every painted metal shape."""
    from scipy.ndimage import binary_erosion
    if not mask.any():
        return
    f = ((U * dims[0] + V * dims[1] * 0.55) / 0.085) % 1.0
    f = np.where(f < 0.5, f * 2.0, 2.0 - 2.0 * f)
    img[mask] = np.clip(img * _ramp(f, _GOLD_RAMP), 0.0, 1.0)[mask]
    px = max(dims[0] / img.shape[1], dims[1] / img.shape[0])
    rim = mask & ~binary_erosion(mask, iterations=max(1, int(round(0.0011 / px))), border_value=1)
    img[rim] *= np.array([0.56, 0.47, 0.50], np.float32)


def finish(color, kind, px):
    """A px x px look-up tile for small hard parts, addressed by the surface direction (Kit.add finish=...): u from
    the left to the right, v from the underside to the top. metal: banded reflections; leather: a soft sheen."""
    x = (np.arange(px, dtype=np.float32) + 0.5) / px
    U, V = np.meshgrid(x, 1.0 - x)
    c = np.asarray(color, np.float32)
    t = np.clip(V + 0.10 * (U - 0.5), 0.0, 1.0)
    if kind == "metal":
        keys = ((0.00, (0.46, 0.42, 0.54)), (0.22, (0.80, 0.74, 0.74)), (0.40, (0.98, 0.95, 0.90)), (0.475, (0.60, 0.53, 0.60)),
                (0.53, (0.72, 0.65, 0.68)), (0.60, (1.18, 1.26, 1.48)), (0.70, (1.05, 1.06, 1.08)), (0.86, (0.93, 0.90, 0.86)),
                (1.00, (1.20, 1.28, 1.46)))
    else:
        keys = ((0.00, (0.52, 0.48, 0.62)), (0.34, (0.82, 0.79, 0.84)), (0.60, (1.00, 1.00, 1.00)), (0.74, (1.30, 1.30, 1.30)),
                (0.82, (1.46, 1.50, 1.58)), (0.90, (1.12, 1.12, 1.12)), (1.00, (1.02, 1.02, 1.02)))
    return np.clip(c * _ramp(t, keys), 0.0, 1.0)


# --------------------------------------------------------------------------- cloth atlas
GLOSS_CODE = 0.85               # = cel.GLOSS_CODE: alpha = 1 - GLOSS_CODE * gloss


class Atlas:
    """Garment texture atlas: every garment part gets a rectangle; part UVs (0..1) are remapped into it and
    the rectangle is painted with that part's pattern."""

    def __init__(self, size=2048, cell=256):
        self.size, self.cell = size, cell
        self.img = np.full((size, size, 3), 0.5, np.float32)
        self.gloss = np.zeros((size, size), np.float32)          # what each texel is made of (cel.GLOSS)
        self.sky = None
        self.swatches = {}
        self.swatch_cell = None
        self.swatch_n = 0

    def alloc(self, w=1, h=1):
        """A free w x h block of cells (skyline packing: garments mix 1-, 2- and 4-cell tall parts)."""
        n = self.size // self.cell
        if self.sky is None:
            self.sky = [0] * n
        best = None
        for x in range(n - w + 1):
            y = max(self.sky[x:x + w])
            if best is None or y < best[1]:
                best = (x, y)
        if best is None or best[1] + h > n:
            raise ValueError("garment atlas is full")
        x, y = best
        self.sky[x:x + w] = [y + h] * w
        return (x * self.cell, y * self.cell, w * self.cell, h * self.cell)

    def _tile(self, px=64):
        """The next free px x px tile of the shared swatch cells."""
        per = self.cell // px
        if self.swatch_cell is None or self.swatch_n >= per * per:
            self.swatch_cell = self.alloc(1, 1)
            self.swatch_n = 0
        x0, y0, _, _ = self.swatch_cell
        x, y = x0 + (self.swatch_n % per) * px, y0 + (self.swatch_n // per) * px
        self.swatch_n += 1
        return x, y, px, px

    def swatch(self, color):
        """Small flat-colour block (shared per colour) for parts without a pattern."""
        key = tuple(round(float(c), 3) for c in color)
        if key not in self.swatches:
            x, y, px, _ = self.swatches[key] = self._tile()
            self.img[y:y + px, x:x + px] = np.asarray(color, np.float32)
        return self.swatches[key]

    def finish(self, color, kind):
        """A shared finish() tile (metal / leather) for small hard parts."""
        key = (kind,) + tuple(round(float(c), 3) for c in color)
        if key not in self.swatches:
            x, y, px, _ = self.swatches[key] = self._tile()
            self.img[y:y + px, x:x + px] = finish(color, kind, px)
            self.gloss[y:y + px, x:x + px] = 1.0 if kind == "metal" else 0.5
        return self.swatches[key]

    def paint(self, rect, color, **style):
        """Fill a rectangle. style: hem / top (v-bands at the bottom / top: [(width, colour)]), edge (u-bands
        at both u ends: [(width, colour)]), stripes dict(n, width, color, axis), gradient (colour, start,
        end) towards v = 0, motif dict(kind, n, v, size, color, h), crest dict(u, v, size, color, outline, rim), fold (0..1 soft vertical fold shading);
        plus the tailoring keys of _detail() above (seams, pockets, lapel, pleats, shade, folds, ...)."""
        x, y, w, h = rect
        u = (np.arange(w, dtype=np.float32) + 0.5) / w
        v = 1.0 - (np.arange(h, dtype=np.float32) + 0.5) / h
        U, V = np.meshgrid(u, v)
        img = np.empty((h, w, 3), np.float32)
        img[:] = np.asarray(color, np.float32)
        dims = style.get("dims", (0.6, 0.6))
        gold = np.zeros((h, w), bool)                       # texels painted in metal (trims, motifs, crests)
        g = style.get("gradient")
        if g:
            _over(img, g[0], 1.0 - _smooth((V - g[1]) / max(g[2] - g[1], 1e-3)))
        gr = style.get("grade")
        if gr:                                                # the cloth deepens (and cools) towards its hem
            _mul(img, (1.0 - 0.30 * gr, 1.0 - 0.32 * gr, 1.0 - 0.16 * gr), 1.0 - _smooth(V / 0.85))
        fold = style.get("fold", 0.0)
        if fold:
            n = style.get("folds", 9)
            f = 0.5 + 0.5 * np.cos(U * n * 2 * np.pi)
            _mul(img, shade(color, v=0.80, s=1.15), (f ** 3) * fold * (1.0 - V) ** 0.7)
        st = style.get("stripes")
        if st:
            c = (U if st.get("axis", "u") == "u" else V) * st["n"]
            a = (np.abs((c % 1.0) - 0.5) * 2.0 < st["width"]).astype(np.float32)
            _over(img, st["color"], a * st.get("alpha", 1.0))
        m = style.get("motif")
        if m:
            cu = (U * m["n"]) % 1.0 - 0.5
            cv = (V - m["v"]) / m.get("h", m["size"] * w / h * m["n"])     # h: explicit half height in v
            if m["kind"] == "diamond":
                a = (np.abs(cu) / m["size"] + np.abs(cv) < 1.0)
            elif m["kind"] == "dot":
                a = (np.hypot(cu / m["size"], cv) < 1.0)
            else:                                     # chevron
                a = (np.abs(np.abs(cu) / m["size"] + cv) < 0.35) & (np.abs(cu) < m["size"])
            _over(img, m["color"], a.astype(np.float32))
            gold = np.where(a, is_metal(m["color"]), gold)
        cr = style.get("crest")
        if cr:
            # a large emblem painted on the garment (e.g. the back of a coat): diamond outline, inner diamond,
            # side wings; u, v: centre, size: half height in v
            # side wings; u, v: centre, size: half height in v; outline: an ink rim round every shape (a
            # metallic crest on a cloth of similar value - gold on a yellow dorm's coat - reads only with it)
            du, dv = np.abs((U - cr["u"]) * w), np.abs((V - cr["v"]) * h)
            sz = cr["size"] * h

            def crest(g):
                m = (du + dv) / sz
                a = ((m > 0.80 - g) & (m < 1.0 + g)) | (m < 0.40 + g)
                a |= (dv < (0.09 + g) * sz) & (du > (1.15 - g) * sz) & (du < (2.1 + g) * sz - dv * 3)
                a |= (du < (0.09 + g) * sz) & (dv > (1.15 - g) * sz) & (dv < (1.6 + g) * sz - du * 2)
                return a.astype(np.float32)
            if cr.get("outline") is not None:
                _over(img, cr["outline"], crest(cr.get("rim", 0.06)) * cr.get("alpha", 1.0))
            _over(img, cr["color"], crest(0.0) * cr.get("alpha", 1.0))
            gold = np.where(crest(0.0) > 0, is_metal(cr["color"]), gold)
        pos = 0.0
        for width, col in style.get("hem", ()):
            a = (V >= pos) & (V < pos + width)
            _over(img, col, a.astype(np.float32))
            gold = np.where(a, is_metal(col), gold)
            pos += width
        pos = 0.0
        for width, col in style.get("top", ()):
            a = (V <= 1.0 - pos) & (V > 1.0 - pos - width)
            _over(img, col, a.astype(np.float32))
            gold = np.where(a, is_metal(col), gold)
            pos += width
        pos = 0.0
        for width, col in style.get("edge", ()):
            a = ((U >= pos) & (U < pos + width)) | ((U <= 1.0 - pos) & (U > 1.0 - pos - width))
            _over(img, col, a.astype(np.float32))
            gold = np.where(a, is_metal(col), gold)
            pos += width
        _gild(img, gold, U, V, dims)
        if any(k in style for k in _DETAIL_KEYS):
            _detail(img, U, V, dict(style, _color=color))
        for axis, pos, wd, s in style.get("gloss", ()):      # soft sheen along the part (leather, stockings)
            d = (U - pos) if axis == "u" else (V - pos)
            if axis == "u" and style.get("wrap"):
                d = (d + 0.5) % 1.0 - 0.5
            g_ = np.exp(-(d / wd) ** 2)
            _lift(img, g_, s)
            if float(np.dot(color, (0.299, 0.587, 0.114))) < 0.30:      # dark leather: the light on it is what shows it is leather
                core = _smooth((g_ - 0.62) / 0.10)                      # a crisp streak inside the soft one
                img += (np.asarray(color, np.float32) * 0.9 + np.array([0.085, 0.090, 0.115], np.float32)) * ((0.35 * g_ + 0.75 * core) * s)[..., None]
        if style.get("relief") is not None:
            _relief(img, style["relief"], U, V, dims)
        self.img[y:y + h, x:x + w] = img
        # made of: what the garment says (made=), else leather where it is painted with a sheen, and metal where it is gilded
        made = style.get("made", 0.5 if style.get("gloss") else 0.0)
        self.gloss[y:y + h, x:x + w] = np.where(gold, 1.0, made)
        # bleed the border texels outwards one pixel so bilinear filtering never picks up the neighbour
        return rect

    def uv(self, rect, uv, inset=3.0):
        """Map part UVs (0..1) into the rectangle (inset by a few texels)."""
        x, y, w, h = rect
        uv = np.clip(np.asarray(uv, np.float64), 0.0, 1.0)
        u = (x + inset + uv[:, 0] * (w - 2 * inset)) / self.size
        v = 1.0 - (y + inset + (1.0 - uv[:, 1]) * (h - 2 * inset)) / self.size
        return np.stack([u, v], axis=1)

    def save(self, path):
        from PIL import Image
        rgba = np.concatenate([np.clip(self.img, 0, 1), 1.0 - GLOSS_CODE * self.gloss[..., None]], axis=2)
        _save(Image.fromarray((rgba * 255 + 0.5).astype(np.uint8), "RGBA"), path)


def _save(image, path):
    import os
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        from ... import atomic
        atomic.save_image(image, path, optimize=True)
    except ImportError:
        image.save(path, optimize=True)
