"""
The protagonists: the playable student's bespoke models, written in the bespoke template (bespoke.py).

Both are original designs and a pair - the same academy, colours and kit, each with their own cut and
silhouette. The profile's gender picks one in game (DAStudentCharacter); both keep the runtime "JacketTint" slot
so the dorm switch recolours the coat. The generic students keep student_m1 / f1 / f2.

  hero      blue-black hair with a copper under-layer (sculpts.comet): wind-blown to one side in big angular shards,
            one long point between the eyes, spikes off the back, a nape tail tied with a red cord. Amber eyes, an inked lash line, a
            serious resting expression, gold hoop earrings. A one-sleeved (left) academy coat cut away at the
            front with long tails, a gold card-suit border, a copper lining edge and a crest on the back, over a
            fitted black high-collar top; a leather strap over the left shoulder with a buckle and a card pouch,
            a belt stack, a thigh strap, fingerless gloves and an armoured duel-disk bracer on the bare right
            forearm
  heroine   the same colours grown long (sculpts.nova), swept the other way, half up with a tail at the crown, wings at
            the jaw and long face-framing locks; amber eyes ringed in copper with an extra sparkle and a confident smile. The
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
PANTS = (0.185, 0.20, 0.275)
LEATHER = (0.33, 0.20, 0.13)
GOLD = (0.90, 0.72, 0.30)
SILVER = (0.80, 0.82, 0.86)
BOOTS = (0.27, 0.19, 0.17)
GUARD = (0.30, 0.31, 0.36)            # bracer shell

HAIR_COMMON = dict(color=HAIR, tip=HAIR_TIP, accent=COPPER, accent_tip=COPPER_TIP, tie=CORD, sheen_color=SHEEN,
                   sheen=0.8, ombre=(0.27, 0.02), jag=0.045, res=2)


HERO = dict(
    key="Hero", base="vroid_c", female=False, height=172, stance="ready", tint=("jacket",),
    hair=dict(HAIR_COMMON, seed=11, sculpt="comet"),
    face=dict(iris=(0.90, 0.52, 0.13), lash=1.0, expression=dict(BrowAngry=0.30, Fun=0.04), brow_weight=5.0, brow_slant=0.60, mouth_w=1.25, face_shape=dict(chin=0.003, jaw=0.02, width=0.01, eye=(1.06, 0.98), tilt=0.10, smile=0.0004, smirk=0.0022),
              earrings=(GOLD, CORD)),
    colors=dict(jacket=TINT, pants=PANTS, shoes=BOOTS, sole=(0.10, 0.10, 0.11)),
)

SUIT = dict(kind="diamond", n=30, v=0.040, size=0.32, h=0.014, color=GOLD)     # card-suit diamonds along a hem
CREST = dict(u=0.5, v=0.72, size=0.062, color=GOLD, outline=INK, rim=0.05, alpha=0.95)   # on the back of the coat


def _coat(sleeve, hem, hem_front, waist, flare, open_=18.0, ease=0.020, vent=(0.86, 0.10), clear=0.006):
    return ("top", dict(color=TINT, hem=hem, hem_front=hem_front, ease=ease, open=open_, v=0.14, cuff=0.012,
                        flare=flare, waist=waist, tail="coattail", slot="tint", sleeve_sides=(sleeve,), cells=(2, 4),
                        drape=0.02, vent=vent, clear=clear,
                        style=dict(edge=[(0.014, INK), (0.006, GOLD), (0.010, COPPER)],
                                   hem=[(0.020, INK), (0.006, GOLD)], motif=SUIT, crest=CREST),
                        sleeve_style=dict(hem=[(0.08, INK), (0.012, GOLD), (0.012, INK)],
                                          motif=dict(SUIT, n=9, v=0.13, size=0.26, h=0.035)),
                        detail=dict(lapel=dict(z=1.13, w=0.064, color=INK, trim=GOLD), pockets=("chest_r",),
                                    chest_kind="welt", yoke=True, back_seam=True, panels=True)))


def _strap(side, pouch_col):
    """Leather strap from one shoulder across the chest to the other hip and over the shoulder down the back."""
    s = 1.0 if side == "l" else -1.0
    return ("strap", dict(color=LEATHER, path=[(1.380, 60.0 * s), (1.32, 32.0 * s), (1.18, -22.0 * s), (1.04, -62.0 * s), (1.01, -96.0 * s)],
                          over=[(1.380, 122.0 * s), (1.30, 154.0 * s), (1.15, 205.0 * s), (1.03, 240.0 * s), (1.01, 264.0 * s)],
                          width=0.030, ease=0.034, buckles=(0.34,), buckle=SILVER, pouch=(0.66, pouch_col)))


HERO["wear"] = [
    ("top", dict(color=SHIRT, hem=0.97, ease=0.004, sleeves="long", cells=(1, 2), detail=dict(zip=True, panels=True, yoke=True))),
    ("collar", dict(color=SHIRT, kind="stand", size=1.30)),
    ("pants", dict(color=PANTS, ease=0.013, taper=0.75, hem=0.26)),
    ("boots", dict(color=BOOTS, top=0.385, straps=(0.165, 0.285), trim=GOLD, buckle=SILVER)),
    ("belt", dict(color=LEATHER, z=1.010, width=0.030, buckle=SILVER, tilt=0.0)),
    ("belt", dict(color=shade(LEATHER, v=0.72), z=0.965, width=0.024, buckle=GOLD, ease=0.030, tilt=0.07,
                  pouch=shade(LEATHER, v=0.95))),
    ("legstrap", dict(color=shade(LEATHER, v=0.72), side="r", z=0.72, ease=0.022, buckle=SILVER, pouch=shade(LEATHER, v=0.9), pouch_at=-40.0)),
    _coat("l", hem=0.50, hem_front=0.95, waist=0.022, flare=0.026),
    ("wing_collar", dict(color=TINT, inner=INK, trim=INK, slot="tint", open=34.0, height=0.056, tip=0.030)),
    ("chain", dict(color=SILVER, a0=-26.0, a1=-100.0, z=0.965)),
    _strap("l", shade(LEATHER, v=0.85)),
    ("pauldron", dict(color=GUARD, trim=GOLD, side="l", plates=3, stud=COPPER)),
    ("gloves", dict(color=INK, cuff=0.555, style=dict(hem=[(0.10, shade(INK, v=1.5))]))),
    ("bracer", dict(color=GUARD, side="r", x0=0.445, x1=0.585, trim=GOLD, disk=INK, glow=COPPER)),
    ("band", dict(color=INK, side="l", x=0.250, width=0.032, ease=0.026, style=dict(hem=[(0.16, GOLD)], top=[(0.16, GOLD)]))),
    ("buttons", dict(color=GOLD, z0=1.14, z1=1.26, n=2, x=0.070)),
    ("emblem", dict(color=GOLD, z=1.300, x=0.074, kind="star", size=0.017)),
    ("emblem", dict(color=CORD, z=1.300, x=0.074, kind="disc", size=0.006)),
]


# --------------------------------------------------------------------------- the heroine
HEROINE = dict(
    key="Heroine", base="vroid_a", female=True, height=163, stance="poised", tint=("jacket",),
    hair=dict(HAIR_COMMON, seed=23, sculpt="nova"),
    face=dict(iris=(0.92, 0.62, 0.20), iris_ring=(0.82, 0.32, 0.16), sparkle=True, lash=1.2,
              expression=dict(Fun=0.06, BrowAngry=0.06), brow_weight=2.0, brow_slant=0.15, mouth_w=1.10, lip_full=1.15, face_shape=dict(chin=0.001, cheeks=0.03, eye=(1.07, 1.06), tilt=0.05, smile=0.0018), earrings=(GOLD, CORD)),
    colors=dict(jacket=TINT, skirt=INK, pants=INK, shoes=BOOTS, sole=(0.10, 0.10, 0.11)),
)

HEROINE["wear"] = [
    ("top", dict(color=SHIRT, hem=0.99, ease=0.004, sleeves="long", cells=(1, 2), detail=dict(zip=True, panels=True))),
    ("collar", dict(color=SHIRT, kind="stand", size=1.20)),
    ("skirt", dict(color=INK, length=0.34, pleats=16, flare=0.12, style=dict(hem=[(0.035, shade(INK, v=0.7)), (0.012, GOLD)]))),
    ("pants", dict(color=INK, hem=0.70, waist=1.00, ease=0.012, crease=False, detail=False, folds=0.0)),       # shorts under it
    ("legwear", dict(color=(0.10, 0.10, 0.14), top=0.60, style=dict(top=[(0.030, GOLD), (0.012, INK)]))),
    ("boots", dict(color=BOOTS, top=0.30, straps=(0.155,), trim=GOLD, buckle=SILVER)),
    ("belt", dict(color=LEATHER, z=1.035, width=0.026, buckle=SILVER)),
    ("belt", dict(color=shade(LEATHER, v=0.72), z=0.985, width=0.022, buckle=GOLD, ease=0.034, tilt=-0.07,
                  pouch=shade(LEATHER, v=0.95))),
    ("legstrap", dict(color=shade(LEATHER, v=0.72), side="l", z=0.665, buckle=SILVER, pouch=shade(LEATHER, v=0.9), pouch_at=-80.0)),
    _coat("r", hem=0.58, hem_front=1.00, waist=0.020, flare=0.012, open_=16.0, ease=0.020, vent=(0.90, 0.16)),
    ("wing_collar", dict(color=TINT, inner=INK, trim=INK, slot="tint", open=34.0, height=0.050, tip=0.026)),
    ("chain", dict(color=GOLD, a0=24.0, a1=92.0, z=0.990, drop=0.07)),
    _strap("r", shade(LEATHER, v=0.85)),
    ("pauldron", dict(color=GUARD, trim=GOLD, side="r", plates=2, stud=COPPER)),
    ("gloves", dict(color=INK, cuff=0.560, style=dict(hem=[(0.10, shade(INK, v=1.5))]))),
    ("bracer", dict(color=GUARD, side="l", x0=0.445, x1=0.580, trim=GOLD, disk=INK, glow=COPPER)),
    ("band", dict(color=INK, side="r", x=0.250, width=0.030, ease=0.026, style=dict(hem=[(0.16, GOLD)], top=[(0.16, GOLD)]))),
    ("emblem", dict(color=GOLD, z=1.290, x=0.070, kind="star", size=0.016)),
    ("emblem", dict(color=CORD, z=1.290, x=0.070, kind="disc", size=0.006)),
]

DESIGNS = {"hero": HERO, "heroine": HEROINE}
