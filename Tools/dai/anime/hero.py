"""
The protagonists: the playable student's bespoke models, written in the bespoke template (bespoke.py).

Both are original designs and a pair - the same academy, colours and kit, each with their own cut and
silhouette. The profile's gender picks one in game (DAStudentCharacter); both keep the runtime "JacketTint" slot
so the dorm switch recolours the coat. The generic students keep student_m1 / f1 / f2.

  hero      blue-black hair with a copper under-layer: side-parted, one long lock between the eyes, lifted
            piecey crown, flicked sides, a nape tail tied with a red cord. Amber eyes, an inked lash line, a
            serious resting expression, gold hoop earrings. A one-sleeved (left) academy coat cut away at the
            front with long tails, a gold card-suit border, a copper lining edge and a crest on the back, over a
            fitted black high-collar top; a leather strap over the left shoulder with a buckle and a card pouch,
            a belt stack, a thigh strap, fingerless gloves and an armoured duel-disk bracer on the bare right
            forearm
  heroine   the same colours in sculpted hair (sculpthair.py): a long layered cut, half up under a ribbon, long
            face-framing locks, a gold clip; amber eyes ringed in copper with an extra sparkle and a confident smile. The
            coat mirrored (right sleeve) and cropped higher with a cinched waist, a pleated skirt, thigh-highs,
            a thigh strap on the bare thigh, the strap over the right shoulder, the bracer on the left forearm

DESIGNS maps a cast id to its design; add a new bespoke character by adding a design here (bespoke.check()
lists what breaks the template's learnings).
"""

from .atelier.paint import shade

HAIR = (0.115, 0.125, 0.190)          # blue-black
HAIR_TIP = (0.215, 0.255, 0.420)      # the ends fade to ink blue
COPPER = (0.86, 0.44, 0.20)           # the dyed under-layer
COPPER_TIP = (0.97, 0.67, 0.36)
CORD = (0.80, 0.16, 0.18)             # tail tie
IRIS = (0.88, 0.58, 0.16)             # amber
SHEEN = (0.36, 0.44, 0.70)            # the cool highlight ring on the blue-black hair

TINT = (0.93, 0.93, 0.93)             # neutral coat under the runtime dorm tint
INK = (0.13, 0.14, 0.19)
SHIRT = (0.20, 0.21, 0.26)
PANTS = (0.15, 0.16, 0.21)
LEATHER = (0.33, 0.20, 0.13)
GOLD = (0.90, 0.72, 0.30)
SILVER = (0.80, 0.82, 0.86)
BOOTS = (0.18, 0.15, 0.14)
GUARD = (0.30, 0.31, 0.36)            # bracer shell

HAIR_COMMON = dict(color=HAIR, tip=HAIR_TIP, accent=COPPER, accent_tip=COPPER_TIP, tie=CORD, sheen_color=SHEEN,
                   sheen=0.55, ombre=(0.17, 0.12), res=2, min_chain=0.045, cap=(0.27, 0.52, 0.72))


def _fringe(az, s1, sweep, free, width, bump=0.0, **kw):
    return dict(az=az, s0=0.04, s1=s1, free=free, sweep=sweep, loft=(0.015, 0.022 + bump), width=width, thick=0.25,
                gravity=0.55, **dict(dict(forward=0.25, kind="fringe"), **kw))


def _strand(az, s1, sweep, free, **kw):
    return dict(az=az, s0=0.06, s1=s1, free=free, sweep=sweep, loft=(0.017, 0.027), width=0.030, thick=0.30,
                gravity=0.50, forward=0.28, curl=0.4, kind="fringe", strand=True, **kw)


# parted over the left brow; the long middle lock falls between the eyes
HERO_FRINGE = [
    _fringe(26.0, 0.375, 0.10, 0.014, 0.060),
    _fringe(14.0, 0.400, -0.12, 0.020, 0.066, 0.002),
    _fringe(3.0, 0.425, -0.18, 0.026, 0.066),
    # the long lock between the eyes: rooted left of centre, since the fringe's weight carries a lock rooted on
    # the centre line over the inner corner of the right eye
    _fringe(6.0, 0.465, 0.03, 0.030, 0.048, 0.003, forward=0.08),
    # over the right eye the fringe parts into two short points with the eye between them (seen from the
    # side as well: everything there ends above the lid or outside the outer corner)
    _fringe(-10.0, 0.385, -0.06, 0.010, 0.060, 0.001),
    _fringe(-36.0, 0.390, -0.04, 0.012, 0.060, 0.003),
    _fringe(-46.0, 0.440, -0.03, 0.014, 0.056, 0.002, over_eye=True),   # frames the outer corner
    _fringe(38.0, 0.420, 0.16, 0.020, 0.060, 0.003),
    _fringe(50.0, 0.490, 0.10, 0.032, 0.054, 0.001, over_eye=True),
    _strand(10.0, 0.430, -0.10, 0.024),
    _strand(-6.0, 0.440, -0.05, 0.026),
    _strand(-41.0, 0.450, -0.06, 0.016),
    _strand(44.0, 0.460, 0.14, 0.028),
]

HERO = dict(
    key="Hero", base="vroid_c", female=False, height=172, tint=("jacket",),
    hair=dict(HAIR_COMMON, seed=11, sections=dict(
        spikes=dict(n=13, lift=0.50, free=0.064, rings=(0.20, 0.34, 0.47), start=56.0, flare=0.80, gravity=0.22, symmetric=True,
                    droop=0.07, up=0.30, width=0.058, curl=0.35, side_tame=0.60, lift_decay=0.30),
        back=dict(to=0.67, free=0.070, n=10, start=108.0, curl=1.15, flare=0.13, layers=2, width=1.55, accent=[0]),
        tails=[dict(at=(180.0, 0.63), n=5, free=0.24, direction=(0.0, 0.40, -0.92), spread=0.014, width=0.040,
                    gravity=0.40, accent=[1, 3])],
        ahoge=dict(free=0.065, az=-0.22)),
        locks=HERO_FRINGE + [
            # face-framing locks in front of the ears, the right one longer, both turning in at the tip
            # (they hang beside the cheeks, not in front of them: with more forward push the right one closes
            # the face off like a curtain seen from that side)
            dict(az=-74.0, s0=0.08, s1=0.60, free=0.080, loft=(0.015, 0.020), width=0.056, thick=0.26,
                 gravity=0.48, forward=0.03, curl=-0.7, flare=0.06),
            dict(az=74.0, s0=0.08, s1=0.58, free=0.058, loft=(0.015, 0.020), width=0.056, thick=0.26,
                 gravity=0.48, forward=0.03, curl=-0.6, flare=0.06),
            # sides over the ears: flicked out; the inner one copper and tucked under
            dict(az=84.0, s0=0.06, s1=0.62, free=0.050, loft=(0.012, 0.020), width=0.064, thick=0.26, gravity=0.45,
                 flare=0.08, curl=1.0, forward=0.04, mirror=True, asym=1.08),
            dict(az=92.0, s0=0.06, s1=0.62, free=0.068, loft=(0.012, 0.012), width=0.064, thick=0.26, gravity=0.45,
                 flare=0.02, curl=0.6, forward=0.04, mirror=True, asym=1.08, accent=True),
        ]),
    face=dict(iris=IRIS, lash=1.0, expression=dict(BrowAngry=0.30, Fun=0.04), face_shape=dict(chin=0.008, jaw=-0.05),
              earrings=(GOLD, CORD)),
    colors=dict(jacket=TINT, pants=PANTS, shoes=BOOTS, sole=(0.10, 0.10, 0.11)),
)

SUIT = dict(kind="diamond", n=30, v=0.040, size=0.32, h=0.014, color=GOLD)     # card-suit diamonds along a hem
CREST = dict(u=0.5, v=0.74, size=0.075, color=GOLD, outline=INK, rim=0.05, alpha=0.95)   # on the back of the coat


def _coat(sleeve, hem, hem_front, waist, flare, open_=18.0, ease=0.020, vent=(0.86, 0.10), clear=0.006):
    return ("top", dict(color=TINT, hem=hem, hem_front=hem_front, ease=ease, open=open_, v=0.14, cuff=0.012,
                        flare=flare, waist=waist, tail="coattail", slot="tint", sleeve_sides=(sleeve,), cells=(2, 4),
                        drape=0.02, vent=vent, clear=clear,
                        style=dict(edge=[(0.014, INK), (0.006, GOLD), (0.010, COPPER)],
                                   hem=[(0.020, INK), (0.006, GOLD)], motif=SUIT, crest=CREST),
                        sleeve_style=dict(hem=[(0.08, INK), (0.012, GOLD), (0.012, INK)],
                                          motif=dict(SUIT, n=9, v=0.13, size=0.26, h=0.035)),
                        detail=dict(lapel=dict(z=1.13, w=0.064, color=shade(TINT, v=0.82)), pockets=("chest_r",),
                                    chest_kind="welt", yoke=True, back_seam=True, panels=True)))


def _strap(side, pouch_col):
    """Leather strap from one shoulder across the chest to the other hip and over the shoulder down the back."""
    s = 1.0 if side == "l" else -1.0
    return ("strap", dict(color=LEATHER, path=[(1.425, 26.0 * s), (1.33, 12.0 * s), (1.18, -22.0 * s), (1.04, -62.0 * s)],
                          over=[(1.425, 154.0 * s), (1.30, 172.0 * s), (1.15, 205.0 * s), (1.04, 240.0 * s)],
                          width=0.030, ease=0.030, buckles=(0.38,), buckle=SILVER, pouch=(0.80, pouch_col)))


HERO["wear"] = [
    ("top", dict(color=SHIRT, hem=0.97, ease=0.004, sleeves="long", cells=(1, 2), detail=dict(zip=True, panels=True, yoke=True))),
    ("collar", dict(color=SHIRT, kind="stand", size=1.30)),
    ("pants", dict(color=PANTS, ease=0.015, taper=0.45, leg_style=dict(hem=[(0.03, shade(PANTS, v=0.75))]))),
    ("belt", dict(color=LEATHER, z=1.010, width=0.030, buckle=SILVER, tilt=0.0)),
    ("belt", dict(color=shade(LEATHER, v=0.72), z=0.965, width=0.024, buckle=GOLD, ease=0.030, tilt=0.07,
                  pouch=shade(LEATHER, v=0.95))),
    ("legstrap", dict(color=shade(LEATHER, v=0.72), side="r", z=0.74, buckle=SILVER, pouch=shade(LEATHER, v=0.9), pouch_at=-40.0)),
    _coat("l", hem=0.50, hem_front=0.95, waist=0.022, flare=0.040),
    _strap("l", shade(LEATHER, v=0.85)),
    ("gloves", dict(color=INK, cuff=0.555, style=dict(hem=[(0.10, shade(INK, v=1.5))]))),
    ("bracer", dict(color=GUARD, side="r", x0=0.445, x1=0.585, trim=GOLD, disk=INK, glow=COPPER)),
    ("band", dict(color=INK, side="l", x=0.250, width=0.032, ease=0.026, style=dict(hem=[(0.16, GOLD)], top=[(0.16, GOLD)]))),
    ("buttons", dict(color=GOLD, z0=1.14, z1=1.26, n=2, x=0.070)),
    ("emblem", dict(color=GOLD, z=1.300, x=0.074, kind="star", size=0.017)),
    ("emblem", dict(color=CORD, z=1.300, x=0.074, kind="disc", size=0.006)),
]


# --------------------------------------------------------------------------- the heroine
def _c(az, s, pts, w, **kw):
    return dict(az=az, s=s, pts=pts, w=w, **kw)


# Sculpted hair (sculpthair.py): a long, layered "starfall" cut. Points are (azimuth deg, metres from the head's
# axis, height m on the girls' base: crown 1.56, brows 1.44, eyes 1.41, chin 1.31, waist 1.0).
FRINGE_R = dict(root=0.02, loft=(0.010, 0.022), kind="fringe", collide=False)
HEROINE_SCULPT = [
    # -- fringe, parted a little right of centre; every point ends above the lids except between the eyes
    _c(-16, 0.30, [(6, 0.140, 1.490), (15, 0.140, 1.452), (20, 0.136, 1.428)], 0.064,
       tips=[(0.55, -0.014, -0.002, 0.45)], **FRINGE_R),
    _c(-12, 0.30, [(-2, 0.142, 1.487), (2, 0.141, 1.440), (-1, 0.136, 1.392)], 0.040,
       tips=[(0.55, 0.010, -0.010, 0.45)], t=0.008, **FRINGE_R),
    _c(-22, 0.30, [(-18, 0.139, 1.488), (-13, 0.139, 1.455), (-8, 0.135, 1.430)], 0.056,
       tips=[(0.55, 0.012, 0.0, 0.42)], **FRINGE_R),
    _c(8, 0.28, [(22, 0.138, 1.494), (32, 0.134, 1.460), (37, 0.128, 1.432)], 0.064,
       tips=[(0.50, -0.013, -0.004, 0.45)], **FRINGE_R),
    _c(-30, 0.30, [(-32, 0.136, 1.488), (-36, 0.133, 1.452), (-38, 0.127, 1.428)], 0.062,
       tips=[(0.50, 0.013, -0.002, 0.45)], **FRINGE_R),
    # the two long points that frame the outer corners of the eyes
    _c(24, 0.30, [(42, 0.136, 1.480), (52, 0.130, 1.420), (52, 0.122, 1.355)], 0.056,
       tips=[(0.55, -0.012, -0.004, 0.45)], **FRINGE_R),
    _c(-40, 0.30, [(-48, 0.134, 1.478), (-54, 0.128, 1.420), (-54, 0.120, 1.360)], 0.056,
       tips=[(0.55, 0.012, -0.004, 0.45)], **FRINGE_R),
    # -- face-framing locks: long S curves past the collar, turning in and out again
    _c(56, 0.34, [(64, 0.122, 1.420), (58, 0.112, 1.315), (50, 0.108, 1.240), (50, 0.125, 1.160),
                  (55, 0.140, 1.105)], 0.052, t=0.012, tips=[(0.60, 0.022, 0.0, 0.42), (0.72, -0.014, 0.010, 0.30)]),
    _c(-58, 0.34, [(-66, 0.122, 1.420), (-60, 0.112, 1.315), (-52, 0.108, 1.245), (-52, 0.124, 1.170),
                   (-58, 0.138, 1.120)], 0.050, t=0.012, tips=[(0.60, -0.022, 0.0, 0.42), (0.72, 0.014, 0.010, 0.30)]),
    # -- sides: over the ears, then swept back behind the shoulders (the arms stay clear)
    _c(72, 0.34, [(80, 0.122, 1.420), (86, 0.122, 1.330), (100, 0.124, 1.255), (122, 0.150, 1.205),
                  (132, 0.182, 1.195)], 0.072, tips=[(0.68, -0.012, 0.012, 0.36)], mirror=True, twist=0.4),
    _c(88, 0.32, [(98, 0.128, 1.420), (110, 0.126, 1.310), (130, 0.140, 1.200), (142, 0.168, 1.100),
                  (140, 0.196, 1.060)], 0.082, tips=[(0.66, 0.016, 0.004, 0.36)], mirror=True, twist=0.3),
    # -- crown: broad clumps from the parting that close the dome
    _c(40, 0.40, [(50, 0.116, 1.450), (60, 0.114, 1.390)], 0.078, root=0.0, mirror=True, taper=0.55),
    _c(100, 0.42, [(112, 0.122, 1.440), (122, 0.120, 1.375)], 0.084, root=0.0, mirror=True, taper=0.55),
    _c(150, 0.44, [(156, 0.142, 1.435), (160, 0.136, 1.350)], 0.090, root=0.0, mirror=True, taper=0.55),
    _c(180, 0.44, [(180, 0.146, 1.435), (180, 0.140, 1.340)], 0.092, root=0.0, taper=0.55),
]
# -- the long back: an inner copper layer under an outer layer, past the waist. Every clump runs an S (in at the
# nape, out over the shoulder blades, in at the waist, flicked out at the end) and the ends stream a little to
# her left, so the mass reads as one movement instead of a curtain
for _az, _z, _end in ((128, 0.990, 118), (152, 0.905, 140), (180, 0.875, 166), (-152, 0.930, -168),
                      (-128, 1.005, -146)):
    HEROINE_SCULPT.append(_c(_az, 0.52, [(_az, 0.116, 1.330), (_az, 0.134, 1.205), (_az, 0.150, 1.085),
                                         ((_az + _end) / 2, 0.146, _z + 0.075), (_end, 0.188, _z)], 0.100,
                             t=0.012, inner=True, taper=0.46, tips=[(0.66, 0.034, -0.004, 0.40)], line=0.8))
for _az, _z, _end, _r, _w, _flip in ((142, 0.985, 128, 0.215, 0.092, 1), (165, 0.900, 148, 0.222, 0.104, -1),
                                     (-166, 0.880, 172, 0.205, 0.112, 1), (-142, 0.945, -162, 0.218, 0.096, -1),
                                     (-124, 1.070, -142, 0.205, 0.078, 1), (122, 1.060, 104, 0.212, 0.074, -1)):
    HEROINE_SCULPT.append(_c(_az, 0.46, [(_az, 0.134, 1.350), (_az - 4 * _flip, 0.146, 1.235),
                                         (_az + 3 * _flip, 0.168, 1.125), (_az, 0.160, _z + 0.085),
                                         ((_az + _end) / 2 + (180 if abs(_az - _end) > 180 else 0), 0.180, _z + 0.012),
                                         (_end, _r, _z + 0.030)], _w, t=0.014, root=0.10,
                             tips=[(0.62, -0.022 * _flip, 0.006, 0.40), (0.76, 0.013 * _flip, -0.004, 0.26)],
                             twist=0.22 * _flip))
# -- half up: a tail tied at the back of the crown, falling over the long hair
for _az, _d, _z, _w, _flip in ((168, 0.190, 1.130, 0.092, 1), (180, 0.198, 1.040, 0.104, -1),
                               (-168, 0.188, 1.095, 0.092, -1)):
    HEROINE_SCULPT.append(_c(180, 0.28, [(180, 0.162, 1.505), (_az, 0.168, 1.420), (_az, 0.152, 1.310),
                                         (_az + 4 * _flip, 0.166, 1.215), (_az + 12 * _flip, _d, _z)], _w,
                             t=0.014, root=0.14, loft=(0.012, 0.024), sector=_az,
                             tips=[(0.60, 0.030 * _flip, 0.0, 0.40)], twist=0.5 * _flip))
# -- loose strands and the antenna lock that break the silhouette
HEROINE_SCULPT += [
    _c(62, 0.34, [(74, 0.130, 1.420), (70, 0.126, 1.300), (66, 0.132, 1.210), (68, 0.142, 1.140)], 0.014, t=0.005,
       mirror=True, taper=0.6, line=0.6),
    _c(14, 0.045, [(12, 0.022, 1.590), (28, 0.050, 1.603), (40, 0.070, 1.586)], 0.015, t=0.003, root=0.035,
       loft=(0.002, 0.004), collide=False, taper=0.8, kind="short", line=0.6, face=(0.0, -1.0, 0.25)),
]

HEROINE_PAINT = dict(
    root=(0.105, 0.115, 0.215), mid=(0.160, 0.190, 0.360), tip=(0.250, 0.420, 0.660), glow=(0.520, 0.780, 0.900),
    inner=(0.820, 0.420, 0.240), shadow=(0.050, 0.045, 0.130), strand_light=(0.420, 0.520, 0.800),
    ring=(0.420, 0.580, 0.920), ring_core=(0.800, 0.900, 1.000), ring_z=1.515, z_mid=1.340, z_tip=1.150,
    z_inner=1.330)

HEROINE = dict(
    key="Heroine", base="vroid_a", female=True, height=163, tint=("jacket",),
    hair=dict(HAIR_COMMON, seed=23, sections={},
              sculpt=dict(clumps=HEROINE_SCULPT, paint=HEROINE_PAINT, tie=CORD, outline=0.0017,
                          ties=((180.0, 0.28, (0.0, 0.55, -0.75), 0.026),),
                          # a ribbon bow over the half-up tie, a gold card-suit clip holding the fringe
                          bow=dict(at=(180.0, 0.27), lift=0.034, size=0.050),
                          clips=((50.0, 0.34, 0.040, 0.019), (60.0, 0.39, 0.040, 0.013)), gold=GOLD)),
    face=dict(iris=(0.92, 0.62, 0.20), iris_ring=(0.82, 0.32, 0.16), sparkle=True, lash=1.2,
              expression=dict(Fun=0.06, BrowAngry=0.06), face_shape=dict(chin=0.004), earrings=(GOLD, CORD)),
    colors=dict(jacket=TINT, skirt=INK, pants=INK, shoes=BOOTS, sole=(0.10, 0.10, 0.11)),
)

HEROINE["wear"] = [
    ("top", dict(color=SHIRT, hem=0.99, ease=0.004, sleeves="long", cells=(1, 2), detail=dict(zip=True, panels=True))),
    ("collar", dict(color=SHIRT, kind="stand", size=1.20)),
    ("skirt", dict(color=INK, length=0.29, pleats=16, flare=0.12, style=dict(hem=[(0.035, shade(INK, v=0.7)), (0.012, GOLD)]))),
    ("legwear", dict(color=(0.08, 0.08, 0.10), top=0.60, style=dict(top=[(0.030, GOLD), (0.012, INK)]))),
    ("belt", dict(color=LEATHER, z=1.035, width=0.026, buckle=SILVER)),
    ("belt", dict(color=shade(LEATHER, v=0.72), z=0.985, width=0.022, buckle=GOLD, ease=0.034, tilt=-0.07,
                  pouch=shade(LEATHER, v=0.95))),
    ("legstrap", dict(color=shade(LEATHER, v=0.72), side="l", z=0.665, buckle=SILVER, pouch=shade(LEATHER, v=0.9), pouch_at=-80.0)),
    _coat("r", hem=0.58, hem_front=1.00, waist=0.020, flare=0.020, open_=16.0, ease=0.024, vent=(0.90, 0.16)),
    _strap("r", shade(LEATHER, v=0.85)),
    ("gloves", dict(color=INK, cuff=0.560, style=dict(hem=[(0.10, shade(INK, v=1.5))]))),
    ("bracer", dict(color=GUARD, side="l", x0=0.445, x1=0.580, trim=GOLD, disk=INK, glow=COPPER)),
    ("band", dict(color=INK, side="r", x=0.250, width=0.030, ease=0.026, style=dict(hem=[(0.16, GOLD)], top=[(0.16, GOLD)]))),
    ("emblem", dict(color=GOLD, z=1.290, x=0.070, kind="star", size=0.016)),
    ("emblem", dict(color=CORD, z=1.290, x=0.070, kind="disc", size=0.006)),
]

DESIGNS = {"hero": HERO, "heroine": HEROINE}
