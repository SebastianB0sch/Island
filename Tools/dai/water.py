"""
Water model shared by the whole pipeline: the Gerstner wave sets, the island-wide water maps and the
tileable water textures. Pure numpy / scipy / Pillow (no bpy), so the tests and the terrain stage can use it.

  OCEAN_WAVES / LAKE_WAVES    the wave sets (metres, Blender axes); `ue_waves` converts them for water.json
  offset / height_at / normal the reference implementation of the wave formula (Docs/WATER.md); the Unreal
                              material (M_DA_Water) and the C++ sampler (DAWaterWaves.h) implement the same one
  wave_mask                   T_WaveMask   - wave amplitude scale (shallows, sheltered water, domain edge)
  shore_map                   T_WaterShore - depth / distance from the shore / submerged / wet band
  ripple_normal               T_WaterRipple<L|M|S>_N: the waves between the meshes and the roughness, one tile per band
  build_textures              the ripple tiles, T_WaterDetailN, T_WaterFoam, T_WaterPatches, T_Caustics, T_Ripples
  water_json                  Data/water.json (wave sets, the wave mask bytes, the rivers) for the engine

Wave i: unit direction D, wavelength L, amplitude A, choppiness s, phase speed c, phase phi.

    k = 2 pi / L,  omega = k c,  theta = k D.p - omega t + phi
    offset.xy = sum D (s A m) cos(theta)        offset.z = sum A m sin(theta)        (m = wave mask)

Only waves the water meshes can carry are in the sets (wavelength >= 4 grid cells: 5 m cells at sea, 1.5 m on
the lake). Shorter ones, down to 15 cm, are in the ripple tiles (RIPPLE_BANDS); what is shorter still, and whatever
is too far away to see, is the roughness of the surface.
"""

import base64
import math
import os

import numpy as np

from . import config as C

try:                                    # the maps and textures need scipy; the wave model and water.json do not
    from scipy import ndimage
except ImportError:                     # pragma: no cover - CI runs the wave tests with numpy only
    ndimage = None

G = 9.81
MAX_WAVES = 12         # wave slots of M_DA_Water = DAWater::MaxWaves (DAWaterWaves.h) = level.py pack_waves
TRAIL_WAVES = 6        # M_DA_Water looks back in time at the first (steepest) slots for the foam a crest leaves behind
OCEAN_CELL = 5.0       # m, inner ocean grid (terrain_mesh.build_water)
SURF_SPLIT = 6         # ... each cell cut this many times where breakers run up an open beach: their face is 1.6 m wide
SURF_REACH_M = 26.0    # how far out they stand up (M_Ocean shore_reach x 40 m)
SURF_DEPTH_M = (2.0, 4.0)       # full breakers / none in water this deep: they do not stand up under a cliff
SURF_OPENNESS = (0.12, 0.6)     # none / full breakers at this much openness (swash_map)
LAKE_CELL = 1.5        # m, lake grid


def _wave(direction_deg, wavelength, amplitude, steepness, phase):
    """direction: where the wave travels to, degrees counter-clockwise from +X (east), Blender axes."""
    a = math.radians(direction_deg)
    return dict(dir=(math.cos(a), math.sin(a)), wavelength=float(wavelength), amplitude=float(amplitude),
                steepness=float(steepness), speed=math.sqrt(G * wavelength / (2.0 * math.pi)), phase=float(phase))


# A trade-wind sea running up from the south-south-east onto the harbour and the beach, significant wave height ~1.3 m
# in open water (the wave mask calms it towards the shore and inside the breakwater):
#   * wind sea: JONSWAP, Hs 1.05 m, peak period 5 s (39 m), eight waves log-spaced over 66 - 21 m that fan out from the
#     wind the shorter they are;
#   * swell: Hs 0.8 m, peak period 8.5 s, four long waves within 12 degrees of the wind. They are what gives the sea
#     its sets: near-equal wavelengths beat, so a few big ones follow a few small ones.
# Steepest first: the material looks for whitecaps of the last seconds in the first TRAIL_WAVES slots only.
OCEAN_WAVES = [
    _wave(107.0, 33.4, 0.166, 1.00, 0.6),
    _wave(84.0, 39.3, 0.179, 1.00, 3.9),
    _wave(126.0, 28.4, 0.133, 1.00, 5.1),
    _wave(70.0, 24.2, 0.105, 1.00, 2.4),
    _wave(141.0, 21.0, 0.084, 1.00, 4.6),
    _wave(113.0, 46.2, 0.147, 0.95, 1.7),
    _wave(92.0, 54.8, 0.097, 0.90, 5.8),
    _wave(105.0, 79.0, 0.095, 0.90, 2.9),
    _wave(96.0, 100.0, 0.171, 0.90, 0.9),
    _wave(110.0, 119.0, 0.183, 0.90, 4.2),
    _wave(77.0, 66.0, 0.052, 0.90, 3.3),
    _wave(89.0, 148.0, 0.086, 0.90, 0.0),
]
# The lake: a light breeze off the volcano, wavelets a hand high.
LAKE_WAVES = [
    _wave(205.0, 11.0, 0.040, 0.60, 0.0),
    _wave(232.0, 7.6, 0.028, 0.65, 2.2),
    _wave(178.0, 6.2, 0.020, 0.65, 4.4),
]

assert len(OCEAN_WAVES) <= MAX_WAVES and len(LAKE_WAVES) <= MAX_WAVES
assert min(w["wavelength"] for w in OCEAN_WAVES) >= 4.0 * OCEAN_CELL
assert min(w["wavelength"] for w in LAKE_WAVES) >= 4.0 * LAKE_CELL


# --------------------------------------------------------------------------- reference implementation
def _terms(waves, x, y, t):
    x = np.asarray(x, np.float64)
    y = np.asarray(y, np.float64)
    for w in waves:
        k = 2.0 * math.pi / w["wavelength"]
        theta = k * (w["dir"][0] * x + w["dir"][1] * y) - k * w["speed"] * t + w["phase"]
        yield w, k, theta


def offset(waves, x, y, t, m=1.0):
    """Displacement (dx, dy, dz) of the surface point that rests at (x, y)."""
    dx = dy = dz = 0.0
    for w, k, th in _terms(waves, x, y, t):
        b = w["steepness"] * w["amplitude"] * m
        dx = dx + w["dir"][0] * b * np.cos(th)
        dy = dy + w["dir"][1] * b * np.cos(th)
        dz = dz + w["amplitude"] * m * np.sin(th)
    return dx, dy, dz


def height_at(waves, x, y, t, m=1.0, iterations=3):
    """Surface height above the rest level at the fixed position (x, y): the displaced surface inverted by
    fixed-point iteration (q = p - offset.xy(q))."""
    qx, qy = np.asarray(x, np.float64), np.asarray(y, np.float64)
    for _ in range(iterations):
        dx, dy, _dz = offset(waves, qx, qy, t, m)
        qx, qy = x - dx, y - dy
    return offset(waves, qx, qy, t, m)[2]


def normal(waves, x, y, t, m=1.0):
    nx = ny = 0.0
    nz = 1.0
    for w, k, th in _terms(waves, x, y, t):
        a = k * w["amplitude"] * m
        nx = nx - w["dir"][0] * a * np.cos(th)
        ny = ny - w["dir"][1] * a * np.cos(th)
        nz = nz - w["steepness"] * a * np.sin(th)
    n = np.sqrt(nx * nx + ny * ny + nz * nz)
    return nx / n, ny / n, nz / n


def max_fold(waves):
    """Upper bound of the fold term sum(k s A sin(theta)): crests overlap (loops) above 1."""
    return sum(2.0 * math.pi / w["wavelength"] * w["steepness"] * w["amplitude"] for w in waves)


def fold(waves, x, y, t):
    """sum(k s A sin(theta)), how far the surface is squeezed together: high on the crests."""
    return sum(k * w["steepness"] * w["amplitude"] * np.sin(th) for w, k, th in _terms(waves, x, y, t))


def fold_reference(waves, quantile=0.98, n=200000, seed=5):
    """The fold that only 1 - quantile of open water exceeds at any moment: whitecaps start here. The bound max_fold
    is no use as a yardstick - the more waves a set has, the more rarely they all crest at one spot."""
    rng = np.random.default_rng(seed)
    x, y, t = rng.uniform(-5e4, 5e4, n), rng.uniform(-5e4, 5e4, n), rng.uniform(0.0, 5e3, n)
    return float(np.quantile(fold(waves, x, y, t), quantile))


def ue_waves(waves):
    """Wave set in Unreal units and axes (cm, y mirrored) for water.json."""
    return [dict(dir=[round(w["dir"][0], 6), round(-w["dir"][1], 6)], wavelength=round(w["wavelength"] * 100.0, 2),
                 amplitude=round(w["amplitude"] * 100.0, 3), steepness=round(w["steepness"], 4),
                 speed=round(w["speed"] * 100.0, 2), phase=round(w["phase"], 4)) for w in waves]


# --------------------------------------------------------------------------- island-wide maps
WAVE_MASK_SIZE = 256
SHORE_SIZE = 2048
SHORE_DEPTH_M = 8.0        # T_WaterShore.R = 1 at this depth
SHORE_DIST_M = 40.0        # T_WaterShore.G = 1 this far out from the waterline
WET_BAND_M = 4.0           # T_WaterShore.A falls to 0 this far up the bank / beach
WET_DEPTH_M = 1.2          # ... and at this depth under the water
GROUND_M = 1.25            # T_WaterShore.B: 0 = this far above the water, 0.5 = the waterline, 1 = this far below
EDGE_FADE_M = 220.0        # waves die away towards the edge of the fine ocean grid (flat, coarse sea beyond)
JOIN_CALM_M = (18.0, 60.0)              # no waves / full waves this far from where a river joins the lake or the sea
LAKE_MASK_MARGIN_M = 30.0               # two texels of the wave mask: the lake's own shore reads 1
SWASH_OPENNESS = (0.16, 0.42)           # share of sea within ~130 m: no wash on the beach / the full run-up


def _smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _resize(a, size, order=1):
    z = size / a.shape[0]
    out = ndimage.zoom(a, z, order=order)
    if out.shape[0] != size:           # zoom rounds; make the shape exact
        out = np.pad(out, ((0, max(0, size - out.shape[0])), (0, max(0, size - out.shape[1]))), mode="edge")
    return out[:size, :size]


def river_joins(rivers):
    """[(x, y)] of the stretches where river records run into the lake (their first metres) or the sea."""
    out = []
    for r in rivers:
        p = np.asarray(r["points"], np.float64)
        if abs(p[0, 2] - C.LAKE_LEVEL) < 0.1:
            out += [tuple(q) for q in p[:7, :2]]
        out += [tuple(q) for q in p[p[:, 2] < 0.3][:, :2]]
    return out


def wave_mask(h, sp, level=None, joins=()):
    """Wave amplitude scale 0..1 on the heightfield grid: deep open water 1, shallows and sheltered water
    (the harbour basin behind the breakwater, coves, between the sea stacks) calm, 0 at the edge of the domain
    so the coarse far sea stays flat and the mesh rings do not crack. With `level` (the water raster) the lake
    and its banks are 1. Within JOIN_CALM_M of a river's join (`joins`) the waves die out: the river's own
    surface does not move with them."""
    sea = (h < 0.0).astype(np.float32)
    depth = np.clip(-h, 0.0, None)
    shoal = _smoothstep(0.4, 9.0, depth)                       # waves feel the bottom
    # openness: how much of the neighbourhood (~130 m) is sea - a straight coast sees half, a basin far less
    openness = ndimage.gaussian_filter(sea, 65.0 / sp, mode="nearest")
    shelter = _smoothstep(0.42, 0.92, openness)
    m = 0.06 + 0.94 * shoal * shelter
    m = ndimage.gaussian_filter(m.astype(np.float32), 9.0 / sp, mode="nearest")
    res = h.shape[0]
    half = sp * (res - 1) / 2.0
    xs = -half + np.arange(res) * sp
    edge = half - np.maximum(np.abs(xs)[None, :], np.abs(xs)[:, None])
    m = m * _smoothstep(12.0, 12.0 + EDGE_FADE_M, edge) * sea
    m = ndimage.gaussian_filter(m.astype(np.float32), 4.0 / sp, mode="nearest")
    if level is not None:
        lake = np.isfinite(level) & (np.abs(level - C.LAKE_LEVEL) < 1e-3)
        if lake.any():
            m = np.where((ndimage.distance_transform_edt(~lake) * sp < LAKE_MASK_MARGIN_M) & (h > 0.0), 1.0, m)
    for x, y in joins:
        d = np.hypot(xs[None, :] - x, -xs[:, None] - y)
        m = m * _smoothstep(JOIN_CALM_M[0], JOIN_CALM_M[1], d)
    return m.astype(np.float32)


def swash_map(h, sp):
    """How far the waves run up the shore, 0..1 on the heightfield grid: full on an open coast (half of what lies
    around it is sea), nothing at the back of a cove or in the harbour basin."""
    openness = ndimage.gaussian_filter((h < 0.0).astype(np.float32), 65.0 / sp, mode="nearest")
    return _smoothstep(SWASH_OPENNESS[0], SWASH_OPENNESS[1], openness).astype(np.float32)


def surf_map(h, sp, joins=()):
    """How high the breakers stand, 0..1 on the heightfield grid: on open coasts (swash_map) over a shallow bottom, and
    not where a river joins (`joins`), as its own surface would stay flat beside them. It is 0 wherever SM_Ocean is
    too coarse to show one (surf_zone)."""
    sea = (h < 0.0).astype(np.float32)
    m = sea * swash_map(h, sp) * (1.0 - _smoothstep(SURF_DEPTH_M[0], SURF_DEPTH_M[1], -h))
    blur = [ndimage.gaussian_filter(a.astype(np.float32), 4.0 / sp, mode="nearest") for a in (m, sea)]
    m = blur[0] / np.maximum(blur[1], 1e-3)                    # of the water only: the land beside a cliff is not shallow
    xs = (np.arange(h.shape[0]) - (h.shape[0] - 1) / 2.0) * sp
    for x, y in joins:
        m = m * _smoothstep(JOIN_CALM_M[0], JOIN_CALM_M[1], np.hypot(xs[None, :] - x, -xs[:, None] - y))
    return _smoothstep(SURF_OPENNESS[0], SURF_OPENNESS[1], m).astype(np.float32)


def surf_zone(h, sp, joins=()):
    """Where breakers stand up, as a bool grid like the heightfield: open water within SURF_REACH_M of the shore
    where surf_map lets them."""
    off_shore = ndimage.distance_transform_edt(h < 0.0) * sp
    return (off_shore > 0.0) & (off_shore < SURF_REACH_M + sp) & (surf_map(h, sp, joins) > 0.004)


def shore_map(h, level, sp):
    """T_WaterShore channels on the heightfield grid. `level`: water surface height per cell, NaN where dry."""
    wet = np.isfinite(level)
    lv = np.where(wet, level, 0.0)
    depth = np.clip((lv - h) / SHORE_DEPTH_M, 0.0, 1.0) * wet
    d_in = ndimage.distance_transform_edt(wet).astype(np.float32) * sp          # into the water
    d_out, idx = ndimage.distance_transform_edt(~wet, return_indices=True)
    d_out = d_out.astype(np.float32) * sp
    near_level = lv[idx[0], idx[1]]                                              # level of the nearest water
    # signed distance from the waterline (> 0 in the water), measured from between the last wet and the first
    # dry cell and eased over a cell or two: the raster's staircase would show in the foam rim and the wet band
    sd = np.where(wet, d_in - 0.5 * sp, 0.5 * sp - d_out).astype(np.float32)
    sd = ndimage.gaussian_filter(sd, 1.2, mode="nearest")
    r = depth.astype(np.float32)
    g = np.clip(sd / SHORE_DIST_M, 0.0, 1.0) * wet
    # How high the ground lies to the water beside it. Heights, not a band: between two cells they run on in a line as
    # the ground itself does, so the material finds the waterline where the water is, to a few centimetres; a band
    # drawn on cells of 1.5 m was a smear, most of it under the water. (Ground of the same height farther away is dry.)
    b = np.clip(0.5 + 0.5 * (np.where(wet, lv, near_level) - h) / GROUND_M, 0.0, 1.0)
    b = b * np.where(wet, 1.0, 1.0 - _smoothstep(6.0, 10.0, d_out))
    # the wet band fades up the bank, and on into the water with depth: it has no edge at the waterline
    bank = (1.0 - _smoothstep(0.0, WET_BAND_M, -sd)) * (1.0 - _smoothstep(0.25, 1.1, h - near_level))
    bed = 1.0 - _smoothstep(0.0, WET_DEPTH_M, lv - h)
    a = ndimage.gaussian_filter(np.where(wet, bed, bank).astype(np.float32), 1.1, mode="nearest")
    return r, g, b, a


def save_wave_mask(mask_u8, swash, surf, out_textures):
    """T_WaveMask.png: R = wave amplitude (the bytes of water.json), G = run-up on the beach, B = height of the breakers."""
    from PIL import Image
    from . import atomic
    gb = [(np.clip(_resize(c, mask_u8.shape[0]), 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8) for c in (swash, surf)]
    atomic.save_image(Image.fromarray(np.stack([mask_u8] + gb, -1), "RGB"),
                      os.path.join(out_textures, "T_WaveMask.png"), optimize=True)


def save_maps(h, level, sp, out_textures, rivers=()):
    """Writes T_WaveMask.png / T_WaterShore.png and returns the wave mask bytes (row 0 = north)."""
    from PIL import Image
    from . import atomic

    def u8(x):
        return (np.clip(x, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)

    m = u8(_resize(wave_mask(h, sp, level, river_joins(rivers)), WAVE_MASK_SIZE))
    save_wave_mask(m, swash_map(h, sp), surf_map(h, sp, river_joins(rivers)), out_textures)
    chans = [u8(_resize(c, SHORE_SIZE)) for c in shore_map(h, level, sp)]
    atomic.save_image(Image.fromarray(np.stack(chans, -1), "RGBA"), os.path.join(out_textures, "T_WaterShore.png"),
                      optimize=True)
    return m


def sample_mask(mask_u8, x, y):
    """Wave mask at world (x, y) metres (Blender axes): bilinear with clamping, exactly like the GPU."""
    n = mask_u8.shape[0]
    u = (np.asarray(x, np.float64) + C.HALF) / C.WORLD_SIZE * n - 0.5
    v = (C.HALF - np.asarray(y, np.float64)) / C.WORLD_SIZE * n - 0.5
    u0 = np.floor(u)
    v0 = np.floor(v)
    fu, fv = u - u0, v - v0
    c0 = np.clip(u0, 0, n - 1).astype(int)
    c1 = np.clip(u0 + 1, 0, n - 1).astype(int)
    r0 = np.clip(v0, 0, n - 1).astype(int)
    r1 = np.clip(v0 + 1, 0, n - 1).astype(int)
    a = mask_u8.astype(np.float64) / 255.0
    return (a[r0, c0] * (1 - fu) * (1 - fv) + a[r0, c1] * fu * (1 - fv)
            + a[r1, c0] * (1 - fu) * fv + a[r1, c1] * fu * fv)


def body_json(waves):
    """What water.json says about a wave set. fold_ref / fold_ref_trail: fold_reference of the whole set and of the
    slots the foam trails look back at."""
    return dict(waves=ue_waves(waves), max_fold=round(max_fold(waves), 5), fold_ref=round(fold_reference(waves), 5),
                fold_ref_trail=round(fold_reference(waves[:TRAIL_WAVES]), 5))


def water_json(mask_u8, rivers, inlets=()):
    """Data/water.json. rivers: [(id, name, [(x, y, z, half_width)] in metres, Blender axes)]. inlets: the lake's
    arms in the same form (level = the lake's): still water outside the lake's ellipse, which the engine's
    lake test does not cover, so it finds them like the rivers (flat sheets at the lake's level)."""
    hx = C.HALF * 100.0
    return dict(
        version=1, sea_level=C.SEA_LEVEL * 100.0,
        ocean=body_json(OCEAN_WAVES), lake=dict(level=C.LAKE_LEVEL * 100.0, **body_json(LAKE_WAVES)),
        wave_mask=dict(texture="T_WaveMask", size=int(mask_u8.shape[0]), min=[-hx, -hx], max=[hx, hx],
                       data=base64.b64encode(np.ascontiguousarray(mask_u8).tobytes()).decode("ascii")),
        rivers=[dict(id=rid, name=name,
                     points=[[round(x * 100.0, 1), round(-y * 100.0, 1), round(z * 100.0, 1), round(hw * 100.0, 1)]
                             for (x, y, z, hw, *_rest) in pts]) for rid, name, pts in rivers],
        inlets=[dict(id=rid, name=name,
                     points=[[round(x * 100.0, 1), round(-y * 100.0, 1), round(z * 100.0, 1), round(hw * 100.0, 1)]
                             for (x, y, z, hw, *_rest) in pts]) for rid, name, pts in inlets])


# --------------------------------------------------------------------------- tileable textures
def _save(arr, path, mode):
    from PIL import Image
    from . import atomic
    atomic.save_image(Image.fromarray((np.clip(arr, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8), mode), path,
                      optimize=True)


def spectrum_height(n=1024, tile_m=24.0, wind=(1.0, 0.35), wind_speed=5.5, seed=7, k_cut=None):
    """Tileable wind-sea height field from a Phillips spectrum (Tessendorf), unit variance."""
    rng = np.random.default_rng(seed)
    k1 = np.fft.fftfreq(n, d=tile_m / n) * 2.0 * math.pi
    kx, ky = np.meshgrid(k1, k1)
    k = np.hypot(kx, ky)
    k[0, 0] = 1.0
    wl = math.hypot(*wind)
    wx, wy = wind[0] / wl, wind[1] / wl
    big = wind_speed * wind_speed / G                     # largest wave the wind raises
    small = tile_m / n * 2.5                              # damp what the texel grid cannot hold
    align = (kx / k * wx + ky / k * wy)
    ph = np.exp(-1.0 / (k * big) ** 2) / k ** 4 * (0.12 + 0.88 * align * align) * np.exp(-(k * small) ** 2)
    ph[0, 0] = 0.0
    if k_cut is not None:                                 # keep only waves shorter than k_cut metres
        ph = ph * (1.0 - np.exp(-(k * k_cut / (2.0 * math.pi)) ** 4))
    spec = (rng.standard_normal((n, n)) + 1j * rng.standard_normal((n, n))) * np.sqrt(ph)
    hgt = np.real(np.fft.ifft2(spec))
    return (hgt / (hgt.std() + 1e-12)).astype(np.float32), (kx, ky, spec)


def detail_normal(n=1024):
    """T_WaterDetailN: wind ripples and capillary waves (two crossing wave trains), DirectX normal map."""
    def slopes(tile_m, wind, speed, seed, k_cut):
        _h, (kx, ky, spec) = spectrum_height(n, tile_m, wind, speed, seed, k_cut)
        sx = np.real(np.fft.ifft2(1j * kx * spec))
        sy = np.real(np.fft.ifft2(1j * ky * spec))
        s = math.sqrt(float((sx * sx + sy * sy).mean())) + 1e-12
        return sx / s, sy / s

    ax, ay = slopes(16.0, (1.0, 0.3), 4.5, 7, 5.0)
    bx, by = slopes(6.0, (0.55, 1.0), 3.0, 8, 1.6)
    sx = (ax * 0.75 + bx * 0.55) * 0.34
    sy = (ay * 0.75 + by * 0.55) * 0.34
    nz = 1.0 / np.sqrt(sx * sx + sy * sy + 1.0)
    # the field's second axis is the image row, which runs down: DirectX green = -slope along it
    return np.stack([-sx * nz * 0.5 + 0.5, -sy * nz * 0.5 + 0.5, nz * 0.5 + 0.5], -1).astype(np.float32)


# The waves too short for the meshes, in three tiles: (texture, tile in m, shortest and longest wave in m). A tile
# holds a narrow band because it is scrolled as one piece, at the phase speed of the wavelength in its middle - the
# 40 m tile must overtake the 3.5 m one for the surface to move like water and not like a sheet.
RIPPLE_BANDS = (("T_WaterRippleL_N", 40.0, 3.0, 9.0), ("T_WaterRippleM_N", 13.0, 0.9, 3.0),
                ("T_WaterRippleS_N", 3.5, 0.15, 0.9))
RIPPLE_LONG = (9.0, 27.0)    # the first tile laid three times as large: chop the 5 m grid of the sea cannot carry
RIPPLE_SLOPE = 0.25          # rms slope stored in every tile; the material scales it to the band's (ripple_slopes)
RIPPLE_CHOP = 0.32           # how much the crests are sharpened (rms of the horizontal squeeze)
MICRO_BAND = (0.01, 0.15)    # shorter than any tile: roughness only


def band_wavelength(shortest, longest):
    """The wavelength that carries a band: the middle of it on a log scale, where half the slope lies either side."""
    return math.sqrt(shortest * longest)


def slope_variance(wind_speed):
    """Mean-square slope of a wind-blown sea (Cox and Munk 1954, clean surface), wind in m/s at 12 m height."""
    return 0.003 + 0.00512 * wind_speed


def ripple_slopes(wind_speed, waves=(), long=False):
    """rms slope of each ripple band and, last, of what is shorter than any of them, for a wind speed. The slope a
    sea has beyond its Gerstner waves is spread evenly over log wavelength (the k^-4 tail of a wind sea), from the
    longest tile wave down to a centimetre. long: also a value for RIPPLE_LONG, at the end (a wind sea has such waves,
    a lake in a light breeze has not)."""
    carried = sum(0.5 * (2.0 * math.pi / w["wavelength"] * w["amplitude"]) ** 2 for w in waves)
    rest = max(slope_variance(wind_speed) - carried, 0.0)
    octaves = [math.log(b / a) for _n, _t, a, b in RIPPLE_BANDS] + [math.log(MICRO_BAND[1] / MICRO_BAND[0])] \
        + ([math.log(RIPPLE_LONG[1] / RIPPLE_LONG[0])] if long else [])
    return [math.sqrt(rest * o / sum(octaves)) for o in octaves]


def ripple_slope_field(tile_m, shortest, longest, n=1024, seed=0, wind=True):
    """(d height / d column, d height / d row) of a tileable band of waves: wind waves that all travel towards +u, or
    (wind=False) waves from every side."""
    rng = np.random.default_rng(seed)
    k1 = np.fft.fftfreq(n, d=tile_m / n) * 2.0 * math.pi
    kx, ky = np.meshgrid(k1, k1)
    k = np.hypot(kx, ky)
    k[0, 0] = 1.0
    # k^-4 tail inside the band with soft ends; cos^4 spread about the wind, nothing against it
    lk = np.log(k)
    lo, hi = math.log(2.0 * math.pi / longest), math.log(2.0 * math.pi / shortest)
    soft = 0.12 * (hi - lo)
    window = _smoothstep(lo - soft, lo + soft, lk) * (1.0 - _smoothstep(hi - soft, hi + soft, lk))
    psi = window * (np.clip(kx / k, 0.0, 1.0) ** 4 if wind else 1.0) / k ** 4
    psi[0, 0] = 0.0
    spec = (rng.standard_normal((n, n)) + 1j * rng.standard_normal((n, n))) * np.sqrt(psi)
    # Real waves have narrow crests and wide troughs: move the points of the sheet towards the crests (Tessendorf's
    # horizontal displacement), read the height at fixed places again and differentiate that, so the result is the
    # slope of one real surface.
    h = np.real(np.fft.ifft2(spec))
    squeeze = np.real(np.fft.ifft2(spec * k))
    f = RIPPLE_CHOP / (squeeze.std() + 1e-12)
    to_px = n / tile_m
    dx = np.real(np.fft.ifft2(-1j * kx / k * spec)) * f * to_px
    dy = np.real(np.fft.ifft2(-1j * ky / k * spec)) * f * to_px
    row, col = np.mgrid[0:n, 0:n].astype(np.float64)
    qx, qy = col, row
    for _ in range(12):
        qx, qy = (col + ndimage.map_coordinates(dx, [qy, qx], order=1, mode="grid-wrap"),
                  row + ndimage.map_coordinates(dy, [qy, qx], order=1, mode="grid-wrap"))
    h = ndimage.map_coordinates(h, [qy, qx], order=3, mode="grid-wrap")
    H = np.fft.fft2(h) * np.exp(-(k * tile_m / n * 0.8) ** 2)
    sx, sy = np.real(np.fft.ifft2(1j * kx * H)), np.real(np.fft.ifft2(1j * ky * H))
    s = RIPPLE_SLOPE / math.sqrt(float((sx * sx + sy * sy).mean()))
    return sx * s, sy * s


def ripple_normal(tile_m, shortest, longest, n=1024, seed=0):
    """Normal map (DirectX) of ripple_slope_field: -rg / b is the slope along the columns and the rows."""
    sx, sy = ripple_slope_field(tile_m, shortest, longest, n, seed)
    nz = 1.0 / np.sqrt(sx * sx + sy * sy + 1.0)
    return np.stack([-sx * nz * 0.5 + 0.5, -sy * nz * 0.5 + 0.5, nz * 0.5 + 0.5], -1).astype(np.float32)


def _worley(n, cells, seed, k=2):
    """Distances to the k nearest of `cells`^2 jittered feature points, periodic, in cell units."""
    from scipy.spatial import cKDTree
    rng = np.random.default_rng(seed)
    gx, gy = np.meshgrid(np.arange(cells), np.arange(cells))
    pts = np.stack([(gx.ravel() + rng.random(gx.size)) / cells, (gy.ravel() + rng.random(gy.size)) / cells], -1) % 1.0
    tree = cKDTree(pts, boxsize=1.0)
    v, u = np.mgrid[0:n, 0:n].astype(np.float64) / n
    d, i = tree.query(np.stack([u.ravel(), v.ravel()], -1), k=k)
    return d.reshape(n, n, k) * cells, i.reshape(n, n, k), pts


def _warp(n, a, amount, seed):
    """Periodic domain warp of a tileable image by smooth noise (keeps it tileable)."""
    from .textures import spectral
    du = spectral(n, 3.0, seed) * amount * n
    dv = spectral(n, 3.0, seed + 1) * amount * n
    v, u = np.mgrid[0:n, 0:n].astype(np.float64)
    return ndimage.map_coordinates(a, [(v + dv) % n, (u + du) % n], order=1, mode="wrap")


def _even(a):
    """`a` with its values spread evenly over 0..1 (rank transform): a threshold at 1 - c then covers a share c."""
    order = np.argsort(a, axis=None, kind="stable")
    out = np.empty(a.size, np.float32)
    out[order] = np.linspace(0.0, 1.0, a.size, dtype=np.float32)
    return out.reshape(a.shape)


def _bubble_walls(n, cells, seed, spread, thin, thick):
    """0..1: the water-filled walls between bubbles of very different sizes, periodic. A big bubble pushes its round
    side into the small ones (distances less the radius: the walls are arcs, where plain Worley cells have straight
    ones and look like a cobweb); the walls are `thin` .. `thick` cells wide from place to place."""
    from scipy.spatial import cKDTree
    from .textures import band
    rng = np.random.default_rng(seed)
    pts = rng.random((cells * cells, 2))
    size = np.minimum(np.exp(rng.standard_normal(len(pts)) * spread) * 0.30, 1.3)
    v, u = np.mgrid[0:n, 0:n].astype(np.float64) / n
    # (bent at two scales, so no wall is a clean arc either)
    for low, high, amount in ((2.0, 5.0, 0.22), (8.0, 20.0, 0.13)):
        du, dv = band(n, low, high, seed + 1), band(n, low, high, seed + 2)
        u, v = u + du / du.std() * amount / cells, v + dv / dv.std() * amount / cells
    d, i = cKDTree(pts, boxsize=1.0).query(np.stack([u.ravel() % 1.0, v.ravel() % 1.0], -1), k=24)
    near = np.partition(d * cells - size[i], 1, axis=1)
    wall = (near[:, 1] - near[:, 0]).reshape(n, n)
    width = thin + (thick - thin) * _even(band(n, 1.5, 7.0, seed + 3)) ** 2.0
    return np.exp(-(wall / width) ** 1.5)


def foam(n=1024):
    """T_WaterFoam: R foam as a relief to be flooded (a threshold at 1 - c leaves foam on a share c of the surface:
    islands with holes in them that break up into threads), G lacy foam network (the walls between round holes of all
    sizes, wide in some places and torn in others), B froth: the walls of fine bubbles."""
    from .textures import band, spectral
    small = _even(band(n, 2.0, 6.0, 27))
    lace = np.maximum(_bubble_walls(n, 17, 21, 0.70, 0.06, 0.30),
                      _bubble_walls(n, 44, 31, 0.60, 0.08, 0.36) * np.clip(small * 2.2 - 0.5, 0.0, 0.9))
    torn = _even(band(n, 5.0, 16.0, 28))
    lace = np.clip(lace * (0.35 + 0.85 * torn), 0.0, 1.0)
    # (froth: big bubbles with small ones crowded between them, bright where their walls meet; more in some places.
    # Even dots, as they were, are printed cloth)
    froth = np.maximum(_bubble_walls(n, 52, 25, 0.75, 0.10, 0.26), 0.8 * _bubble_walls(n, 115, 26, 0.55, 0.14, 0.34))
    bubbles = np.clip(froth * (0.35 + 0.35 * _even(band(n, 6.0, 20.0, 29))), 0.0, 1.0)
    # patches a third of the tile wide, carved by the network and pitted by the bubbles
    cloud = ndimage.gaussian_filter(spectral(n, 2.6, 24), n / 512.0, mode="wrap")
    thick = _even(_even(cloud) * 1.0 + lace * 0.55 + bubbles * 0.22)
    return np.stack([thick, lace, bubbles], -1).astype(np.float32)


def patches(n=512):
    """T_WaterPatches: three independent smooth fields (R, G, B), each with some 3 - 4 patches along the tile and its
    values spread evenly over 0..1. What has to vary slowly reads it: which breaker breaks, where the whitecaps gather,
    when a wash arrives. (T_Noise is grain: three quarters of it is finer than a sixteenth of its tile.)"""
    from .textures import band
    fields = []
    for seed in (71, 72, 73):
        a = band(n, 1.5, 4.5, seed)
        # (a finer octave of a fifth, so that no patch is a plain oval)
        fields.append(_even(a / a.std() + 0.2 * (lambda b: b / b.std())(band(n, 6, 11, seed + 10))))
    return np.stack(fields, -1).astype(np.float32)


CAUSTIC_TILE_M = 3.5         # what CausticScale of M_DA_Terrain maps one T_Caustics tile to
CAUSTIC_DEPTH_M = 0.9


def caustics(n=512, rays=2560):
    """T_Caustics: the net sunlight draws on a shallow bed. Sunlight is sent down through a small rippled surface onto
    a bed CAUSTIC_DEPTH_M below and counted where it lands. The ripples come from all sides here: in the shallows
    they are reflected and turned about, and the net has no direction."""
    sx, sy = ripple_slope_field(CAUSTIC_TILE_M, 0.22, 1.1, n, seed=31, wind=False)
    # refraction bends a ray by a quarter of the slope it meets, towards the crests; the slope of a light breeze
    shift = CAUSTIC_DEPTH_M * 0.25 * (0.115 / RIPPLE_SLOPE) * n / CAUSTIC_TILE_M
    step = n / rays
    p = (np.arange(rays) + 0.5) * step - 0.5
    row, col = np.meshgrid(p, p, indexing="ij")
    x = (col + shift * ndimage.map_coordinates(sx, [row, col], order=1, mode="grid-wrap")) % n
    y = (row + shift * ndimage.map_coordinates(sy, [row, col], order=1, mode="grid-wrap")) % n
    x0, y0 = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
    fx, fy = x - x0, y - y0
    light = np.zeros(n * n)
    for ox, oy, w in ((0, 0, (1 - fx) * (1 - fy)), (1, 0, fx * (1 - fy)), (0, 1, (1 - fx) * fy), (1, 1, fx * fy)):
        light += np.bincount((((y0 + oy) % n) * n + (x0 + ox) % n).ravel(), w.ravel(), n * n)
    light = ndimage.gaussian_filter(light.reshape(n, n) / (rays / n) ** 2, 0.7, mode="wrap")     # mean 1
    # The material adds this to the light that is there anyway and takes the smaller of two nets drifting across
    # each other, so the lines are drawn wider than they are: hair-thin ones would hardly ever meet.
    c = np.clip((light - 0.6) / (np.percentile(light, 99.0) - 0.6), 0, 1) ** 0.6
    return np.repeat(c[..., None], 3, -1).astype(np.float32)


def ripples(n=512, cells=6, seed=41):
    """T_Ripples (rain-ring data, see Docs/WATER.md): R = 1 at a drop's centre falling to 0 at the ring's
    outer edge, GB = direction away from the centre, A = that drop's time offset."""
    d, i, pts = _worley(n, cells, seed, k=1)
    rng = np.random.default_rng(seed + 1)
    # ring radius in cells: at most half the way to the nearest other drop, so no ring is cut off by its
    # neighbour's (the texture is a Voronoi diagram of the drops)
    from scipy.spatial import cKDTree
    nn = cKDTree(pts, boxsize=1.0).query(pts, k=2)[0][:, 1] * cells
    radius = np.minimum(0.47, nn * 0.5)[i[..., 0]]
    dist = d[..., 0]
    r = np.clip(1.0 - dist / radius, 0.0, 1.0)
    v, u = np.mgrid[0:n, 0:n].astype(np.float64) / n
    c = pts[i[..., 0]]
    dx = (u - c[..., 0] + 0.5) % 1.0 - 0.5
    dy = (v - c[..., 1] + 0.5) % 1.0 - 0.5
    ln = np.hypot(dx, dy) + 1e-9
    live = r > 0.0
    gdir = np.where(live, dx / ln, 0.0) * 0.5 + 0.5
    bdir = np.where(live, dy / ln, 0.0) * 0.5 + 0.5
    offs = rng.random(len(pts))[i[..., 0]]
    return np.stack([r, gdir, bdir, offs], -1).astype(np.float32)


def build_textures(out_textures=None, log=print):
    out = out_textures or C.OUT_TEXTURES
    os.makedirs(out, exist_ok=True)
    for i, (name, tile_m, shortest, longest) in enumerate(RIPPLE_BANDS):
        _save(ripple_normal(tile_m, shortest, longest, seed=11 + i), os.path.join(out, name + ".png"), "RGB")
    _save(detail_normal(), os.path.join(out, "T_WaterDetailN.png"), "RGB")
    _save(foam(), os.path.join(out, "T_WaterFoam.png"), "RGB")
    _save(patches(), os.path.join(out, "T_WaterPatches.png"), "RGB")
    _save(caustics(), os.path.join(out, "T_Caustics.png"), "RGB")
    _save(ripples(), os.path.join(out, "T_Ripples.png"), "RGBA")
    log("  water textures: T_WaterRippleL_N / M_N / S_N, T_WaterDetailN, T_WaterFoam, T_WaterPatches, T_Caustics, T_Ripples")
