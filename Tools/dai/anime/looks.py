"""
Original looks on the VRoid sample base models.

The cast's faces, bodies and facial rigs are the official VRoid sample avatars (AvatarSample_A / B / C; their
embedded terms allow modification and redistribution, see Tools/thirdparty/vroid/*/SOURCE.txt). Each cast
slot gets its own look on top of a base: generated clump hair (clumphair.py), hair and eye colours, face
shape, resting expression, outfit and height. The looks are the project's own designs.

look() builds a cast entry in the vocabulary of models.build_model:

  model      vroid_a / vroid_b (girls), vroid_c (boys)
  wear       generated garments cut from the base body's own cross-sections (wardrobe.py): a list of
             (garment kind, params) in wearing order, in the atelier's vocabulary (atelier/outfit.GARMENTS) -
             the presets below (bomber, sweater, vest, blazer, tunic, coat, suit; sailor, blazer_f, cardigan,
             pinafore, dress). What every look uses; plus shoes (footwear.py, colors["shoes"])
  outfit     the older alternatives when a look has no "wear": None - the base model's own outfit,
             recoloured ("colors") - or a set tailored from the skin (outfit.py): short(), blazer(), coat(), girl()
  hair_style generated clump hair replacing the base hair: {style: recipe sections, ombre, accent, tie, ...}
             (clumphair.py; recipes in atelier/styles.py) - what every look below uses
  hairdo     the older alternative: restyle of the base model's own hair (shape(), top_layer, ...)
  accessories {glasses: colour, earrings: (metal, stone), nose: colour, ruff: colour}
  face_shape {chin, jaw, cheeks}; expression: resting mix of the facial morphs
"""

from .atelier import designs as D
from .atelier.paint import shade
from .atelier.styles import styled

WHITE = (0.96, 0.96, 0.95)
BLACK = (0.09, 0.09, 0.11)
NAVY = (0.12, 0.15, 0.29)
CHARCOAL = (0.19, 0.20, 0.25)
CREAM = (0.96, 0.92, 0.84)
BROWN = (0.36, 0.22, 0.15)
GOLD = (0.90, 0.72, 0.30)
RED = (0.78, 0.20, 0.21)
YELLOW = (0.95, 0.79, 0.32)
BLUE = (0.14, 0.28, 0.68)
PLUM = (0.42, 0.20, 0.44)
TINT_BASE = (0.92, 0.92, 0.92)
BASE_HEIGHT = {"vroid_a": 1.635, "vroid_b": 1.572, "vroid_c": 1.801}     # crown height of each base after physique.py (m)

_EYES_BOY = dict(w=0.31, h=0.38, spacing=0.40, z=-0.16, shape="round", lash=0.15)
_EYES_GIRL = dict(w=0.33, h=0.44, spacing=0.40, z=-0.16, shape="round", lash=0.17, female=True, iris_h=1.0)


def _face(eyes=None, brows=None, mouth=None, **kw):
    out = dict(eyes=dict(_EYES_BOY, **(eyes or {})), brows=dict(brows or {}), mouth=dict(mouth or {}))
    out.update(kw)
    return out




def _shape(flow=None, volume=None, envelope=None, clump=None, widen=1.5, **kw):
    """Coherent anime volume for a base model's own cut: big soft masses, a rounded outline, no gaps."""
    out = dict(coherence=0.018, widen=widen if isinstance(widen, dict) else dict(k=widen, tip=0.5),
               clump=dict(dict(size=5, pull=0.65, power=1.6), **(clump or {})),
               volume=dict(dict(top=2.4, back=2.0, side=1.4, front=1.15, loft=0.018), **(volume or {})),
               envelope=dict(dict(side=1.5, jaw=1.3), **(envelope or {})))
    if flow:
        out["flow"] = flow
    out.update(kw)
    return out


def short(color, trim, shirt=WHITE, pants=CHARCOAL, open_=0.0, **kw):
    """Waist-length jacket with a stand collar over a shirt, trousers."""
    j = dict(color=color, trim=trim, trims=("front", "hem", "cuff", "collar"), open=open_, length="waist", drop=0.06,
             collar=0.05, collar_flare=0.03, lining=WHITE, cuff_color=color, cuff_w=0.05, trim_w=0.008)
    j.update(kw)
    return dict(jacket=j, shirt=dict(color=shirt, sleeves="short", length="waist"), pants=dict(color=pants, width=0.053))


def blazer(color, trim, shirt=WHITE, pants=CHARCOAL, open_=0.3, **kw):
    j = dict(color=color, trim=trim, trims=("front", "cuff", "collar"), open=open_, length="hip", collar=0.05)
    j.update(kw)
    return dict(jacket=j, shirt=dict(color=shirt, sleeves="short"), pants=dict(color=pants, width=0.053))


def coat(color, trim, shirt=CHARCOAL, pants=BLACK, open_=0.6, **kw):
    j = dict(color=color, trim=trim, trims=("front", "hem", "cuff", "collar"), open=open_, length="knee", collar=0.06,
             collar_flare=0.045, lining=WHITE, cuff_color=trim, trim_w=0.014)
    j.update(kw)
    return dict(jacket=j, shirt=dict(color=shirt, sleeves="short"), pants=dict(color=pants, width=0.053))


def girl(color, trim, skirt, boots=None, shirt=BLACK, **kw):
    """Sleeveless fitted jacket over a high-neck top, pleated skirt, boots."""
    j = dict(color=color, trim=trim, trims=("front", "hem", "cuff", "collar"), open=0.0, length="waist", sleeves="none",
             collar=0.045, collar_flare=0.04, lining=WHITE, trim_w=0.014)
    j.update(kw)
    return dict(jacket=j, shirt=dict(color=shirt, sleeves="none", length="waist", turtleneck=True),
                skirt=dict(color=skirt, length=0.15, pleats=18, belt=trim), boots=dict(color=boots or skirt, top=0.86))


# --------------------------------------------------------------------------- wardrobe (wardrobe.py)
# Original outfits in the atelier's garment vocabulary; `accent` is the wearer's dorm colour. The cuts come
# from atelier/designs.py where one fits; _fit() adapts a preset to the VRoid bodies.
TINT = D.TINT


# opaque gym shorts under every skirt: a stride or a chair opens the pleats
UNDER_SHORTS = dict(color=(0.13, 0.13, 0.17), hem=0.70, waist=1.00, ease=0.012, crease=False, detail=False, folds=0.0)


def _fit(wear):
    """Layer a garment list for the VRoid bodies: straight trousers instead of leg-hugging ones, the belt
    under the jacket, every outer top clear of the layer below it."""
    out, tops = [], 0
    skirted = any(kind == "skirt" for kind, _ in wear)
    for kind, p in wear:
        p = dict(p)
        if kind == "pants":
            if p.get("hem", 0.10) < 0.5:
                p["ease"] = max(p.get("ease", 0.012), 0.016)
                p.setdefault("flare", 0.004)
                p.setdefault("taper", 0.55)
        elif kind == "belt":
            if tops < 2:                             # worn under the jacket
                p["ease"] = min(p.get("ease", 0.016), 0.013)
        elif kind == "buttons" and skirted:
            p["z0"] = max(p.get("z0", 1.08), 1.075)      # none below the cropped hem, on the skirt
        elif kind == "top":
            tops += 1
            if tops == 2 and p.get("ease", 0.010) >= 0.011:
                p["ease"] = max(p["ease"], 0.024 if p.get("tail") else 0.019)
            elif tops > 2:
                p["ease"] = max(p.get("ease", 0.010), 0.026)
            if skirted and tops > 1 and not p.get("tail"):
                p["hem"] = max(p.get("hem", 0.98), 1.02)       # cropped at the waistband: clear of the pleats
        out.append((kind, p))
        if kind == "skirt":
            out.append(("pants", dict(UNDER_SHORTS)))
    return out


LEATHER = (0.33, 0.20, 0.13)
INK = (0.13, 0.14, 0.19)
GUNMETAL = (0.30, 0.31, 0.36)


def _suit_marks(color, n=30, v=0.075, h=0.016, size=0.32):
    """A row of card-suit diamonds along a hem."""
    return dict(kind="diamond", n=n, v=v, size=size, h=h, color=color)


def geared(wear, leather=LEATHER, metal=GOLD, buckle=D.SILVER, boots=None, boot_top=0.33, lace=True, belts=1, tilt=0.07, pouch=None, legstrap=None, strap=None,
           bracer=None, glow=None, gloves=None, armband=None, stripe=None, knees=None, marks=None, crest=None, boot=None, tails=None,
           guard=None, cape=None, chain=None, wing=None):
    """The duelist's kit over a uniform, built from the same pieces as the protagonists' (hero.py), so that nobody on the
    island is dressed more simply than they are. boots: leather colour of tall boots the trousers are tucked into; belts: how
    many cross the hips (under an open jacket the first holds the trousers; the last hangs aslant over everything with the deck box); legstrap: (side, z) a thigh strap; strap: side a shoulder
    strap starts at; bracer: side of the duel-disk guard; gloves: colour of fingerless gloves; armband: (side, colour);
    stripe / knees: colour of a side stripe and of knee panels; marks: colour of the suit marks round the hem; crest: colour of
    the crest on the back; boot: further boots() settings; tails: loose strap ends hanging from the belt [(azimuth, length)];
    guard: pauldron() settings, or a list of them; cape: waistcape() settings; chain: chain() settings; wing: size of the winged
    collar (1 = the uniform's)."""
    out = []
    pouch = pouch or shade(leather, v=0.90)
    skirted = any(k == "skirt" for k, _ in wear)
    outer = max(i for i, (k, _) in enumerate(wear) if k == "top")
    long_ = wear[outer][1].get("hem", 1.0) < 0.9
    for i, (kind, p) in enumerate(wear):
        p = dict(p)
        if kind == "pants" and p.get("hem", 0.10) < 0.5:
            blocks, seams, patches = [], [], []
            if stripe:
                blocks.append((-0.030, 0.030, 0.0, 1.0, stripe))
                seams += [("u", -0.045, 0.0, 1.0), ("u", 0.045, 0.0, 1.0)]
            if knees:
                lo = boot_top - 0.10 if boots else p.get("hem", 0.10)
                patches.append((0.06, 0.44, (0.43 - lo) / (0.885 - lo), (0.60 - lo) / (0.885 - lo), knees))      # over the knee, whatever the length
            p["leg_style"] = dict(blocks=blocks, seams=seams, patches=patches)
            if boots:
                p.update(hem=boot_top - 0.10, taper=0.75)
        if kind in ("belt", "legstrap"):
            continue
        if kind == "wing_collar" and wing:
            p.update(height=p.get("height", 0.052) * wing, flare=p.get("flare", 0.034) * (0.5 + 0.5 * wing), tip=p.get("tip", 0.026) * wing ** 1.6)
        if i == outer:
            if crest:
                p["style"] = dict(p.get("style") or {}, crest=dict(u=0.5, v=0.74 if long_ else 0.62, size=0.062 if long_ else 0.11, color=crest, outline=shade(p["color"], v=0.45), rim=0.05, alpha=0.95))
            if marks:
                p["style"] = dict(p.get("style") or {}, motif=_suit_marks(marks, v=0.066 if long_ else 0.17, h=0.013 if long_ else 0.024))
        out.append((kind, p))
        if (kind == "pants" and not skirted) or kind == "skirt":
            z = 1.010
            if boots:
                out.append(("boots", dict(color=boots, top=boot_top, straps=(0.155,) if boot_top < 0.36 else (0.165, 0.285), trim=metal, buckle=buckle, lace=lace)))
                out[-1][1].update(boot or {})
            if belts and long_:
                out.append(("belt", dict(color=leather, z=z, width=0.028, buckle=buckle, tilt=0.0)))
            if legstrap:
                side, zl = legstrap
                out.append(("legstrap", dict(color=shade(leather, v=0.8), side=side, z=zl, ease=0.006 if skirted else 0.022, buckle=buckle, pouch=pouch,
                                             pouch_at=-80.0 if skirted else -40.0)))
    if cape:
        out.append(("waistcape", dict(dict(trim=metal), **cape)))
    if belts > 1 or (belts and not long_):                   # slung over coat, skirt or jacket hem
        out.append(("belt", dict(color=shade(leather, v=0.72), z=0.985, width=0.024, buckle=metal, ease=0.030, tilt=tilt, pouch=pouch, over=True)))
    if chain is not None:
        out.append(("chain", dict(dict(color=buckle), **chain)))
    for g in ([guard] if isinstance(guard, dict) else guard or ()):
        out.append(("pauldron", dict(dict(color=GUNMETAL, trim=metal, stud=metal), **g)))
    if tails:
        out.append(("tails", dict(color=shade(leather, v=0.85), at=tails, tip=buckle)))
    if strap:
        s = 1.0 if strap == "l" else -1.0
        out.append(("strap", dict(color=leather, path=[(1.380, 60.0 * s), (1.32, 32.0 * s), (1.18, -22.0 * s), (1.04, -62.0 * s), (1.01, -96.0 * s)],
                                  over=[(1.380, 122.0 * s), (1.30, 154.0 * s), (1.15, 205.0 * s), (1.03, 240.0 * s), (1.01, 264.0 * s)],
                                  width=0.028, ease=0.034, buckles=(0.34,), buckle=buckle, pouch=(0.66, pouch))))
    if bracer:
        out.append(("bracer", dict(color=GUNMETAL, side=bracer, x0=0.430, x1=0.545, trim=metal, disk=INK, glow=glow or metal, ease=0.018 if skirted else 0.026)))
    if gloves:
        out.append(("gloves", dict(color=gloves, cuff=0.625, fingerless=True, style=dict(hem=[(0.14, shade(gloves, v=1.5))]))))
    if armband:
        side, col = armband
        out.append(("band", dict(color=col, side=side, x=0.255, width=0.034, ease=0.030, style=dict(hem=[(0.16, metal)], top=[(0.16, metal)]))))
    return out


def uniform(accent, jacket=None, plate=WHITE, trim=None, shirt=(0.20, 0.20, 0.25), pants=CHARCOAL, cut="open", mark="diamond", slot="cloth", collar=None,
            lining=None, stud=GOLD, pouch=None, cuff=None, buttons=0):
    """The academy uniform: a jacket with a winged stand collar, stiff studded plates down its opening and broad turned-back
    cuffs over a dark high-necked shirt. cut: "open" (worn open, long, flaring over the hips) | "short" (closed, banded at
    the waist) | "long" (an open coat to the knee)."""
    jacket = jacket or accent
    trim = trim or shade(jacket, v=0.62)
    op, v, hem = dict(open=(15.0, 0.13, 0.80), short=(0.0, 0.115, 0.955), long=(14.0, 0.15, 0.52))[cut]
    top = dict(color=jacket, hem=hem, ease=0.024, open=op, v=v, slot=slot, cuff=0.0, sleeve_to=0.640,
               style=dict(edge=[(0.012, trim)], hem=[(0.035 if cut == "long" else 0.045, trim)]),
               sleeve_style=dict(blocks=[(0.455, 0.545, 0.0, 1.0, shade(jacket, v=0.80, s=1.05))], seams=[("u", 0.45, 0.0, 1.0), ("u", 0.55, 0.0, 1.0)]),
               detail=dict(yoke=True, back_seam=cut != "short", pockets=() if cut == "short" else ("welt",), pocket_z=0.94))
    if cut == "short":
        top.update(flare=-0.006, style=dict(hem=[(0.115, shade(jacket, v=0.82, h=-0.02, s=1.1)), (0.012, trim)]), detail=dict(yoke=True, zip=False))
    else:
        top.update(flare=0.034 if cut == "open" else 0.040, tail="coattail")
    out = [("top", dict(color=shirt, hem=0.97, ease=0.005, sleeves="none", cells=(1, 1), folds=0.6, bib=0.085)),
           ("collar", dict(color=shirt, kind="stand", size=0.85)),
           ("pants", dict(color=pants)),
           ("belt", dict(color=BLACK, pouch=pouch or shade(accent, v=0.7))) if cut != "short" else
           ("legstrap", dict(color=BLACK, side="r", z=0.70, pouch=pouch or shade(jacket, v=0.6))),
           ("top", top),
           ("wing_collar", dict(color=collar or jacket, inner=lining or shade(jacket, v=0.55), trim=trim, slot=slot if collar is None else "cloth")),
           ("panels", dict(color=plate, trim=trim, open=op, v=v, stud=stud, width=0.050 if cut != "short" else 0.060, bottom=1.19 if cut != "short" else 1.215)),
           ("cuffs", dict(color=cuff or jacket, trim=trim if cuff is None else jacket, slot=slot if cuff is None else "cloth"))]
    if buttons or cut == "short":
        out.append(("buttons", dict(color=GOLD, z0=1.02, z1=1.18, n=buttons or 3, x=0.0, r=0.0075)))
    return _fit(out) + D._pin(accent if jacket != accent else GOLD, z=1.215, x=0.082, kind=mark)


def uniform_f(accent, body=WHITE, sleeves="none", skirt=None, legs=WHITE, thigh=0.36, guards=None, mark="star", slot="cloth", length=0.35, plate=None, stud=GOLD,
              trim=None):
    """The girls' uniform: a fitted top with the winged collar and plates in the dorm colour, a pointed hem over the pleated
    skirt; guards: long arm guards in this colour."""
    skirt = skirt or accent
    plate = plate or accent
    trim = trim or shade(accent, v=0.72)
    out = [("top", dict(color=shade(accent, v=0.45), hem=0.985, ease=0.004, sleeves="none", cells=(1, 1), folds=0.4)),
           ("collar", dict(color=shade(accent, v=0.45), kind="stand", size=0.70)),
           ("skirt", dict(color=skirt, length=length, pleats=12, style=dict(hem=[(0.05, shade(skirt, v=0.70))]))),
           ("top", dict(color=body, hem=0.955, ease=0.013, v=0.115, waist=0.007, flare=0.016, slot=slot, sleeves=sleeves, folds=0.8,
                        style=dict(hem=[(0.055, accent), (0.014, trim)]), sleeve_style=dict(hem=[(0.10, accent)]), detail=dict(panels=True))),
           ("wing_collar", dict(color=accent, inner=shade(accent, v=0.6), trim=body, height=0.044, flare=0.028)),
           ("panels", dict(color=plate, trim=body if plate == accent else accent, v=0.115, width=0.046, bottom=1.225, cut=1.275, stud=stud, ease=0.022)),
           ("buttons", dict(color=GOLD, z0=1.06, z1=1.19, n=3, x=0.0, r=0.0065)),
           ("legwear", dict(color=legs, top=thigh, style=dict(top=[(0.06, accent)])))]
    if sleeves == "long":
        out.append(("cuffs", dict(color=accent, trim=trim, x0=0.580, ease=0.016)))
    if guards is not None:
        out.append(("cuffs", dict(color=guards, trim=shade(guards, v=0.7), x0=0.435, x1=0.655, ease=0.006, flare=0.012)))
    return _fit(out) + D._pin(accent, x=0.070, z=1.215, kind=mark)


def bomber(accent, **kw):
    """Short zipped jacket with contrast sleeves and a stand collar."""
    return _fit(D.bomber_m(accent, **kw))


def blazer_m(accent, **kw):
    """Shirt and tie under an open piped blazer, deck box on the belt."""
    return _fit(D.blazer_m(accent, **kw))


def vest(accent, **kw):
    """Rolled shirt sleeves, tie and a fitted vest."""
    return _fit(D.vest_m(accent, **kw))


def long_coat(accent, **kw):
    """Long open coat with a lined edge over a high-collar shirt."""
    return _fit(D.coat_m(accent, **kw))


def suit(accent, **kw):
    """Staff suit; coat=<colour>: an open long coat over it."""
    return _fit(D.suit_m(accent, **kw))


def sweater(accent, knit=NAVY, pants=CHARCOAL, shirt=WHITE, mark="diamond"):
    """V-neck pullover with striped ribbing over a shirt and tie."""
    rib = shade(knit, v=0.78)
    return _fit([("top", dict(color=shirt, hem=0.97, ease=0.006, sleeve_to=0.66, cells=(1, 1), detail=dict(placket=dict(w=0.028, buttons=5)))),
                 ("collar", dict(color=shirt, kind="shirt")),
                 ("tie", dict(color=accent, length=0.12)),
                 ("pants", dict(color=pants, ease=0.016)),
                 ("top", dict(color=knit, hem=0.93, ease=0.019, v=0.10, cuff=-0.003, flare=-0.004, sleeve_to=0.645,
                              style=dict(hem=[(0.035, rib), (0.02, accent), (0.03, rib)]),
                              sleeve_style=dict(hem=[(0.05, rib), (0.025, accent), (0.03, rib)],
                                                ribs=dict(n=18, v1=0.105, depth=0.30)),
                              detail=dict(ribs=0.060))),
                 ("band", dict(color=shirt, side="both", x=0.655, width=0.022, ease=0.010))] + D._pin(accent, kind=mark))


def tunic(accent, cloth=WHITE, pants=NAVY, slot="cloth", mark="diamond", piping=None):
    """Closed hip-length tunic with a stand collar, piped front and a row of buttons."""
    piping = piping or accent
    return _fit([("top", dict(color=BLACK, hem=0.97, ease=0.005, sleeves="short", cells=(1, 1))),
                 ("pants", dict(color=pants, ease=0.016)),
                 ("top", dict(color=cloth, hem=0.87, ease=0.019, slot=slot, cuff=0.003, flare=0.004,
                              style=dict(hem=[(0.03, piping)], edge=[(0.012, piping)]),
                              sleeve_style=dict(hem=[(0.06, piping), (0.015, cloth), (0.012, piping)]),
                              detail=dict(panels=True, pockets=("flap",), pocket_z=0.935, yoke=True))),
                 ("collar", dict(color=piping, kind="stand", slot=slot)),
                 ("belt", dict(color=shade(pants, v=0.7), z=1.0, ease=0.025, pouch=shade(accent, v=0.85))),
                 ("buttons", dict(color=GOLD, z0=1.08, z1=1.32, n=4, x=0.0, r=0.007))] + D._pin(GOLD, kind=mark))


def sailor(accent, **kw):
    """Sailor blouse with a striped collar and a pleated skirt."""
    return _fit(D.sailor_f(accent, **kw))


def blazer_f(accent, **kw):
    """Shirt and ribbon under a cropped piped blazer, pleated skirt, socks."""
    return _fit(D.blazer_f(accent, **kw))


def cardigan(accent, **kw):
    """Loose knit over a shirt, long ribbon, tights."""
    return _fit(D.cardigan_f(accent, **kw))


def dress(accent, **kw):
    """Long-sleeved dress with a flared hem; apron=<colour> adds one."""
    return _fit(D.dress_f(accent, **kw))


def pinafore(accent, cloth=None, blouse=WHITE, legs=WHITE, thigh=0.36, length=0.33):
    """Puff-sleeved blouse under a sleeveless V-neck bodice and a pleated skirt in one colour."""
    cloth = cloth or shade(accent, v=0.8)
    return _fit([("top", dict(color=blouse, hem=0.985, ease=0.006, sleeves="short", puff=0.012, cells=(1, 1),
                              sleeve_style=dict(hem=[(0.14, accent)]), detail=dict(placket=dict(w=0.028, buttons=5)))),
                 ("collar", dict(color=blouse, kind="shirt")),
                 ("bow", dict(color=accent, size=0.8, z=1.345, knot=GOLD)),
                 ("skirt", dict(color=cloth, length=length, pleats=16, style=dict(hem=[(0.03, WHITE), (0.03, cloth),
                                                                                    (0.02, WHITE)]))),
                 ("top", dict(color=cloth, hem=1.0, ease=0.019, sleeves="none", v=0.15,
                              style=dict(edge=[(0.014, WHITE)]), detail=dict(panels=True))),
                 ("buttons", dict(color=GOLD, z0=1.06, z1=1.14, n=2, x=0.028, r=0.007, double=True)),
                 ("legwear", dict(color=legs, top=thigh, style=dict(top=[(0.05, accent)])))])


def look(model, hair, iris, outfit=None, colors=None, hairdo=None, female=None, tint=(), **kw):
    """One cast look (the fields models.build_model reads). hair: (colour, second colour or None);
    hair_style: clump hair (see _hair below); accessories: {glasses: colour, ...} (hairdo.accessories)."""
    female = model != "vroid_c" if female is None else female
    col = dict(jacket=NAVY, trim=WHITE, inner=WHITE, pants=CHARCOAL, skirt=NAVY, shoes=BROWN, sole=WHITE)
    col.update(colors or {})
    h = dict(style="base", color=hair[0])
    if hair[1]:
        h["color2"] = hair[1]
    out = dict(model=model, base_height=BASE_HEIGHT[model], female=female, body=dict(female=female), colors=col, hair=h,
               face=_face(eyes=dict(_EYES_GIRL if female else _EYES_BOY, iris=iris)), tint=list(tint))
    if outfit:
        out["outfit"] = outfit
    if hairdo:
        out["hairdo"] = hairdo
    out.update(kw)
    return out


# --------------------------------------------------------------------------- hair
# Every slot wears generated clump hair (clumphair.py) in one of the atelier recipes (atelier/styles.HAIR),
# varied per look: _hair(recipe, <section edits>, <options>). Options (not hair.py sections): ombre
# (start, length in metres from the crown of the fade into the second hair colour), accent / accent2 (colour
# of the locks a section marks accent=...), tie (hair-tie colour), highlight, seed, cap, outline.
_OPTIONS = ("ombre", "accent", "accent2", "tie", "highlight", "seed", "cap", "outline", "sheen", "res", "min_chain",
            "author", "band", "jag")


def _hair(recipe, **kw):
    opt = {k: kw.pop(k) for k in _OPTIONS if k in kw}
    return dict(style=styled(recipe, **kw), **opt)


def _sculpt(name, args=None, **opt):
    """Sculpted shard hair (atelier/sculpts.py): the big angular masses, for everybody with a silhouette of their own."""
    return dict(style=dict(sculpt=name, sculpt_args=dict(args or {})), **opt)


def _glasses(color=(0.30, 0.30, 0.32)):
    return dict(glasses=color)


# The older way - restyling the base model's own cut (hairdo.py / hairshape.py, look key "hairdo") - still
# works for a look without "hair_style"; _shape() above builds its parameters.
def _dorm(jacket, pants=CHARCOAL, shoes=BROWN, skirt=None):
    return dict(jacket=jacket, pants=pants, skirt=skirt or pants, shoes=shoes)


# --------------------------------------------------------------------------- the looks, by cast slot
LOOKS = {
    "jaden": look("vroid_c", ((0.90, 0.50, 0.19), (0.40, 0.26, 0.20)), (0.46, 0.25, 0.15),
                  hair_style=_sculpt("kuri", ombre=(0.150, 0.02), jag=0.060),
                  colors=_dorm(RED, CHARCOAL, WHITE), footwear=dict(accent=RED), expression=dict(Fun=0.5)),
    "syrus": look("vroid_c", ((0.60, 0.87, 0.91), None), (0.36, 0.52, 0.51),
                  hair_style=_sculpt("jelly"), accessories=_glasses(),
                  colors=_dorm(RED, CREAM, shade(RED, v=0.45)), expression=dict(BrowSorrow=0.45)),
    "chumley": look("vroid_c", ((0.24, 0.17, 0.14), None), (0.40, 0.28, 0.16), hair_style=_sculpt("koala"),
                    colors=_dorm(CREAM, (0.30, 0.30, 0.34), BROWN), expression=dict(Fun=0.3)),
    "bastion": look("vroid_c", ((0.30, 0.32, 0.35), None), (0.34, 0.42, 0.46), hair_style=_sculpt("raptor", sheen=0.30),
                    colors=_dorm(YELLOW, (0.22, 0.24, 0.30), BROWN), skin_tone="Tan"),
    "chazz": look("vroid_c", ((0.23, 0.215, 0.265), None), (0.42, 0.42, 0.50), hair_style=_sculpt("crow", highlight=(0.36, 0.35, 0.48)),
                  colors=_dorm(BLACK, BLACK, BLACK),
                  expression=dict(BrowAngry=0.5)),
    "zane": look("vroid_c", ((0.17, 0.42, 0.49), None), (0.32, 0.50, 0.58),
                 hair_style=_sculpt("kaiser"),
                 colors=_dorm((0.115, 0.145, 0.165), NAVY, NAVY)),
    "alexis": look("vroid_a", ((0.86, 0.73, 0.42), None), (0.50, 0.34, 0.19),
                   hair_style=_sculpt("queen"),
                   colors=_dorm(WHITE, BLUE, BROWN, BLUE), expression=dict(Fun=0.2)),
    "jasmine": look("vroid_a", ((0.60, 0.26, 0.16), None), (0.45, 0.30, 0.20), hair_style=_sculpt("starlet", tie=BLUE),
                    colors=_dorm(CREAM, BLUE, BROWN, BLUE), expression=dict(Fun=0.45)),
    "mindy": look("vroid_b", ((0.11, 0.10, 0.14), None), (0.36, 0.30, 0.52), hair_style=_sculpt("lotus", highlight=(0.40, 0.38, 0.55)),
                  colors=_dorm(WHITE, BLUE, BLACK, BLUE)),
    "crowler": look("vroid_c", ((0.92, 0.85, 0.52), None), (0.48, 0.36, 0.60), hair_style=_sculpt("professor", tie=PLUM),
                    female=False,
                    colors=_dorm(BLUE, BLUE, BLACK, None),
                    expression=dict(Fun=0.35, BrowAngry=0.3)),
    "student_m1": look("vroid_c", (TINT_BASE, None), (0.35, 0.25, 0.18), hair_style=_sculpt("tousled"),
                       tint=("jacket", "hair"), colors=_dorm(WHITE, CHARCOAL, BROWN), expression=dict(Fun=0.3)),
    "student_f1": look("vroid_a", (TINT_BASE, None), (0.35, 0.25, 0.18), hair_style=_sculpt("bob"), tint=("hair",),
                       colors=_dorm(WHITE, BLUE, BROWN, BLUE)),
    "student_f2": look("vroid_b", (TINT_BASE, None), (0.30, 0.34, 0.22),
                       hair_style=_sculpt("twin", tie=(0.75, 0.20, 0.25)), tint=("hair",),
                       colors=_dorm(WHITE, BLUE, BROWN, BLUE), expression=dict(Fun=0.3)),
    # portrait-only speakers
    "banner": look("vroid_c", ((0.16, 0.14, 0.15), None), (0.40, 0.34, 0.24), hair_style=_sculpt("bound", tie=WHITE),
                   accessories=_glasses((0.80, 0.82, 0.86)),
                   colors=_dorm(WHITE, (0.30, 0.30, 0.34)), expression=dict(Fun=0.4, EyeJoy=0.5)),
    "sheppard": look("vroid_c", ((0.55, 0.52, 0.50), None), (0.36, 0.28, 0.20), hair_style=_sculpt("crop"),
                     colors=_dorm((0.52, 0.16, 0.20), (0.30, 0.20, 0.20)), expression=dict(Fun=0.4)),
    "mimicry": look("vroid_c", ((0.90, 0.88, 0.84), None), (0.30, 0.60, 0.56), hair_style=_sculpt("sharp"),
                    colors=_dorm(YELLOW, CHARCOAL, BROWN)),
    "dorothy": look("vroid_a", ((0.50, 0.34, 0.24), None), (0.34, 0.26, 0.18), hair_style=_sculpt("matron", tie=CREAM),
                    colors=_dorm((0.80, 0.42, 0.40), CREAM, BROWN, CREAM), expression=dict(Fun=0.5)),
    "fontaine": look("vroid_a", ((0.55, 0.20, 0.24), None), (0.40, 0.28, 0.24), hair_style=_sculpt("river"),
                     colors=_dorm(WHITE, (0.22, 0.20, 0.24), BLACK)),
    "sartyr": look("vroid_c", ((0.14, 0.12, 0.12), None), (0.42, 0.30, 0.18), hair_style=_sculpt("slick"),
                   colors=_dorm((0.50, 0.42, 0.18), CHARCOAL)),
    "beauregard": look("vroid_c", ((0.30, 0.22, 0.16), None), (0.34, 0.24, 0.14),
                       hair_style=_sculpt("tousled", dict(side=-1.0)),
                       colors=_dorm(YELLOW), expression=dict(Fun=0.4)),
    "brier": look("vroid_c", ((0.20, 0.26, 0.18), None), (0.36, 0.46, 0.26), hair_style=_sculpt("spiker"),
                  colors=_dorm(YELLOW), expression=dict(BrowAngry=0.3, Fun=0.2)),
    "dimitri": look("vroid_c", ((0.11, 0.11, 0.13), None), (0.30, 0.24, 0.18),
                    hair_style=_sculpt("swept"), colors=_dorm(YELLOW),
                    expression=dict(BrowAngry=0.2)),
    "gerard": look("vroid_c", ((0.40, 0.28, 0.18), None), (0.38, 0.28, 0.18), hair_style=_sculpt("tousled"),
                   colors=_dorm(RED), expression=dict(Fun=0.3)),
    "topher": look("vroid_c", ((0.82, 0.66, 0.36), None), (0.42, 0.34, 0.22), hair_style=_sculpt("slick"),
                   colors=_dorm(BLUE), expression=dict(BrowAngry=0.2, Fun=0.25)),
    "torrey": look("vroid_c", ((0.15, 0.13, 0.18), None), (0.34, 0.28, 0.44), hair_style=_sculpt("cascade"),
                   colors=_dorm(BLUE), expression=dict(BrowAngry=0.25)),
    "conklin": look("vroid_c", ((0.36, 0.22, 0.14), None), (0.36, 0.26, 0.18),
                    hair_style=_sculpt("crop"), colors=_dorm(BLUE),
                    expression=dict(BrowAngry=0.2)),
    "damon": look("vroid_c", ((0.18, 0.18, 0.22), None), (0.30, 0.28, 0.26), hair_style=_sculpt("sharp", dict(side=1.0)),
                  colors=_dorm(BLUE), expression=dict(BrowAngry=0.35)),
    "blair": look("vroid_b", ((0.20, 0.22, 0.42), None), (0.55, 0.40, 0.22), hair_style=_sculpt("imp", tie=YELLOW),
                  colors=_dorm(RED, CHARCOAL, BLACK, CHARCOAL), expression=dict(Fun=0.5)),
    "shadow_duelist": look("vroid_c", ((0.10, 0.09, 0.13), (0.30, 0.12, 0.34)), (0.70, 0.22, 0.30),
                           hair_style=_sculpt("cascade", accent=(0.52, 0.20, 0.56), ombre=(0.26, 0.03)),
                           colors=_dorm(BLACK, BLACK, BLACK),
                           expression=dict(BrowAngry=0.6), outline=0.0030),
    "unknown_student": look("vroid_c", ((0.20, 0.20, 0.24), None), (0.35, 0.25, 0.18),
                            hair_style=_sculpt("swept", dict(side=-1.0)), colors=_dorm(RED)),
}

# --------------------------------------------------------------------------- who wears what
# Dorm accents: slifer red, ra yellow, obelisk blue. (colors["shoes"] above is the colour of the shoes.)
_PINK = (0.95, 0.62, 0.74)
_LILAC = (0.86, 0.84, 0.94)
WEAR = {
    "jaden": uniform(RED, trim=shade(RED, v=0.55)),
    "syrus": uniform(RED, cut="short", trim=shade(RED, v=0.55), cuff=WHITE),
    "chumley": uniform(RED, trim=CREAM, shirt=CREAM, pants=shade(BROWN, v=0.8)),
    "bastion": uniform(YELLOW, cut="short", trim=shade(YELLOW, v=0.60), shirt=(0.16, 0.34, 0.26), mark="disc"),
    "chazz": uniform(PLUM, jacket=(0.115, 0.115, 0.135), plate=(0.20, 0.20, 0.24), trim=(0.52, 0.54, 0.62), cut="long", shirt=(0.30, 0.17, 0.33), pants=(0.13, 0.13, 0.17), mark="star", stud=D.SILVER,
                     lining=(0.30, 0.17, 0.33), pouch=(0.30, 0.17, 0.33)),
    "zane": uniform(BLUE, jacket=(0.115, 0.145, 0.165), plate=(0.17, 0.215, 0.245), trim=(0.72, 0.76, 0.82), cut="long", shirt=(0.105, 0.10, 0.15), pants=(0.12, 0.115, 0.17), mark="star", stud=D.SILVER,
                    lining=(0.24, 0.29, 0.33)),
    "alexis": uniform_f(BLUE, guards=BLUE, legs=BLUE, thigh=0.42),
    "jasmine": uniform_f(BLUE, sleeves="short", thigh=0.40),
    "mindy": uniform_f(BLUE, sleeves="long", legs=BLACK, thigh=0.57),
    "crowler": long_coat(GOLD, coat=BLUE, pants=shade(BLUE, v=0.62, s=0.9), shirt=_PINK, mark="star", hem=0.50),
    "student_m1": uniform(TINT, slot="tint", cut="short", trim=shade(TINT, v=0.62)),
    "student_f1": uniform_f(BLUE, sleeves="short", thigh=0.34),
    "student_f2": uniform_f(BLUE, sleeves="long", skirt=NAVY, legs=BLACK, thigh=0.57),
    # portrait-only speakers
    "banner": suit(RED, suit=(0.30, 0.30, 0.34), coat=WHITE),
    "sheppard": suit(GOLD, suit=(0.52, 0.16, 0.20)),
    "mimicry": uniform(YELLOW, jacket=CHARCOAL, plate=YELLOW, trim=YELLOW, mark="disc"),
    "dorothy": dress(RED, dress=(0.80, 0.42, 0.40)),
    "fontaine": dress(BLUE, dress=WHITE, legs=(0.22, 0.20, 0.24)),
    "sartyr": suit(YELLOW, suit=shade(YELLOW, v=0.55, s=0.8)),
    "beauregard": uniform(YELLOW, trim=shade(YELLOW, v=0.55), shirt=WHITE, mark="disc"),
    "brier": uniform(YELLOW, trim=shade(YELLOW, v=0.55), pants=(0.26, 0.27, 0.22), mark="disc"),
    "dimitri": uniform(YELLOW, cut="short", trim=shade(YELLOW, v=0.55), cuff=WHITE, mark="disc"),
    "gerard": uniform(RED, cut="short", trim=shade(RED, v=0.55), shirt=CREAM),
    "topher": uniform(BLUE, trim=WHITE, pants=WHITE, mark="star"),
    "torrey": uniform(BLUE, cut="long", trim=D.SILVER, mark="star", stud=D.SILVER),
    "conklin": uniform(BLUE, cut="short", trim=shade(BLUE, v=0.55), mark="star"),
    "damon": uniform(BLUE, jacket=NAVY, plate=BLUE, trim=BLUE, mark="star"),
    "blair": uniform_f(RED, body=RED, plate=WHITE, trim=shade(RED, v=0.55), sleeves="long", skirt=CHARCOAL, legs=BLACK, thigh=0.57, mark="diamond"),
    "shadow_duelist": uniform(PLUM, jacket=(0.07, 0.07, 0.10), plate=PLUM, trim=PLUM, cut="long", shirt=(0.16, 0.10, 0.18), pants=BLACK, mark="diamond", stud=D.SILVER),
    "unknown_student": uniform(RED, trim=shade(RED, v=0.55)),
}
# Everybody's own kit (geared): who carries what says who they are - the slacker's low-slung belt, the brain's strapped-up
# notes, the elite's silver.
_STEEL = D.SILVER
KIT = {
    "jaden": dict(guard=dict(side="l", plates=2, color=GUNMETAL), chain=dict(a0=28.0, a1=100.0), wing=1.30, tails=((-52.0, 0.17),), belts=2, legstrap=("r", 0.70), bracer="r", glow=(0.95, 0.55, 0.20), gloves=INK, knees=(0.26, 0.27, 0.33), stripe=RED, crest=GOLD, marks=GOLD),
    "syrus": dict(guard=dict(side="r", plates=2, color=(0.46, 0.22, 0.17), finish_=None), wing=1.25, boot=dict(straps=(), cuff=(0.93, 0.90, 0.84), flare=0.018), boots=(0.42, 0.16, 0.15), boot_top=0.27, belts=2, strap="l", stripe=(0.90, 0.90, 0.92), crest=GOLD, marks=GOLD),
    "chumley": dict(wing=1.15, boot=dict(straps=(0.150,), cuff=(0.93, 0.88, 0.78), peak=0.0), belts=1, strap="r", boots=(0.30, 0.20, 0.14), boot_top=0.26, crest=GOLD, marks=GOLD),
    "bastion": dict(guard=dict(side="l", plates=3, color=(0.42, 0.29, 0.18), finish_=None), wing=1.30, boot=dict(straps=(0.150, 0.215), cuff=(0.52, 0.38, 0.24), peak=0.010), boots=(0.32, 0.21, 0.14), boot_top=0.34, belts=2, strap="r", bracer="r", glow=(0.35, 0.85, 0.60), gloves=(0.22, 0.16, 0.13), knees=(0.27, 0.28, 0.34), crest=shade(YELLOW, v=0.42), marks=shade(YELLOW, v=0.45)),
    "chazz": dict(guard=[dict(side="l", plates=2, color=(0.22, 0.22, 0.28)), dict(side="r", plates=2, color=(0.22, 0.22, 0.28))], chain=dict(a0=-24.0, a1=-100.0, drop=0.10), wing=1.45, boot=dict(straps=(0.135, 0.205, 0.275), cuff=(0.24, 0.17, 0.29), lace=False), tails=((58.0, 0.24), (-48.0, 0.30)), leather=(0.16, 0.15, 0.19), metal=_STEEL, boots=(0.15, 0.14, 0.18), boot_top=0.40, belts=2, legstrap=("r", 0.70), gloves=(0.10, 0.10, 0.13), armband=("l", (0.30, 0.17, 0.33)), knees=(0.20, 0.19, 0.25),
                  crest=(0.52, 0.54, 0.62), marks=(0.56, 0.58, 0.68), pouch=(0.30, 0.17, 0.33)),
    "zane": dict(guard=dict(side="l", plates=3, color=(0.40, 0.44, 0.50)), chain=dict(a0=24.0, a1=104.0, drop=0.095), wing=1.60, boot=dict(straps=(), cuff=(0.20, 0.23, 0.27), peak=0.060, lace=False), tails=((40.0, 0.34), (72.0, 0.25), (-62.0, 0.32)), leather=(0.17, 0.19, 0.22), metal=_STEEL, boots=(0.125, 0.14, 0.17), boot_top=0.42, belts=2, strap="r", bracer="r", glow=(0.40, 0.80, 0.98), gloves=(0.10, 0.11, 0.14), stripe=(0.80, 0.27, 0.27), crest=(0.72, 0.76, 0.82), marks=(0.72, 0.76, 0.82)),
    "alexis": dict(cape=dict(color=BLUE, lining=WHITE, at=(78.0, 282.0), length=0.50, front=0.45, trim=(0.92, 0.93, 0.96)), wing=1.40, boot=dict(straps=(), cuff=(0.92, 0.93, 0.96), peak=0.055), leather=(0.20, 0.23, 0.36), boots=shade(BLUE, v=0.68, s=0.88), boot_top=0.43, lace=False, belts=2, legstrap=("l", 0.665), crest=BLUE),
    "jasmine": dict(cape=dict(color=shade(BLUE, v=0.75), lining=(0.93, 0.80, 0.84), at=(20.0, 150.0), length=0.36, front=0.60), wing=1.15, leather=LEATHER, boots=(0.36, 0.23, 0.16), boot_top=0.27, belts=2, armband=("l", BLUE), crest=BLUE),
    "mindy": dict(cape=dict(color=(0.14, 0.13, 0.19), lining=(0.62, 0.42, 0.70), at=(100.0, 260.0), length=0.52, front=0.62), guard=dict(side="r", plates=2, color=(0.20, 0.20, 0.26)), wing=1.25, boot=dict(straps=(0.200,), peak=0.045), leather=(0.16, 0.15, 0.19), boots=(0.15, 0.14, 0.18), boot_top=0.36, belts=2, legstrap=("r", 0.665), crest=BLUE),
    "crowler": dict(guard=[dict(side="l", plates=2, color=(0.93, 0.76, 0.34)), dict(side="r", plates=2, color=(0.93, 0.76, 0.34))], boot=dict(straps=(), cuff=(0.95, 0.62, 0.74), peak=0.050), tails=((55.0, 0.28),), leather=(0.20, 0.23, 0.42), boots=(0.13, 0.17, 0.36), boot_top=0.42, belts=2, crest=GOLD),
    "student_m1": dict(belts=1, legstrap=("r", 0.70), boots=(0.27, 0.19, 0.17), boot_top=0.28, knees=(0.26, 0.27, 0.33)),
    "student_f1": dict(belts=2, boots=(0.36, 0.23, 0.16), boot_top=0.26),
    "student_f2": dict(belts=1, legstrap=("l", 0.665), boots=(0.15, 0.14, 0.18), boot_top=0.30),
}
for _cid, _kit in KIT.items():
    WEAR[_cid] = geared(WEAR[_cid], **_kit)
    if _kit.get("boots"):
        LOOKS[_cid].setdefault("colors", {})["shoes"] = _kit["boots"]
for _cid, _wear in WEAR.items():
    LOOKS[_cid]["wear"] = _wear

# --------------------------------------------------------------------------- faces
# The cast shares three base heads: what tells one face from the next is set here (facepaint.warp's terms):
# round and sloping down for the gentle ones, narrow and rising for the sharp ones.
# eye: (width, height) factor; tilt: slope of the eyes; brow_w: brow thickness; lash: lash weight; iris: iris size.
def _f(eye=(1.0, 1.0), brow_w=None, lash=None, iris=None, hollow=None, shadow=None, slant=None, mouth_w=None, lips=None, full=None, nose_s=None, **shape):
    paint = {k: v for k, v in (("brow_weight", brow_w), ("lash", lash), ("grow", iris), ("hollow", hollow), ("shadow", shadow), ("brow_slant", slant),
                               ("mouth_w", mouth_w), ("lips", lips), ("lip_full", full), ("nose", nose_s)) if v is not None}
    return dict(eye=eye, **shape), paint


FACES = {
    "jaden": _f((1.14, 1.24), tilt=0.06, brow=0.0030, cheeks=0.05, round=0.02, chin=-0.003, brow_w=8.5, slant=0.35, lash=1.25, mouth_w=1.60, smile=0.0030, smirk=0.0018, iris=1.14),
    "syrus": _f((1.16, 1.25), tilt=-0.19, spread=0.0014, cheeks=0.07, round=0.12, wedge=0.0, chin=-0.008, nose=-0.0030, brow=0.0010, brow_w=5.0, slant=-1.0, mouth_w=1.05, smile=-0.0016, iris=1.14, nose_s=0.75),
    "chumley": _f((0.94, 0.84), tilt=-0.12, width=0.05, cheeks=0.12, jaw=0.10, wedge=0.0, nose=-0.001, brow_w=7.0, slant=-0.30, mouth_w=1.45, smile=0.0022),
    "bastion": _f((0.92, 0.60), tilt=0.16, chin=0.009, jaw=0.13, width=0.02, round=0.10, brow=-0.0035, wedge=0.0, nose=0.0045, brow_w=13.0, slant=0.75, lash=1.15, mouth_w=1.75, smile=0.0004, smirk=0.0012, hollow=0.45, iris=0.98, nose_s=1.25),
    "chazz": _f((1.04, 0.70), tilt=0.30, chin=0.009, jaw=-0.10, nose=0.0035, brow=-0.0025, brow_w=7.5, slant=1.15, lash=1.3, mouth_w=1.60, smile=-0.0016, smirk=0.0040, hollow=0.60, shadow=(0.62, 0.44, 0.52), iris=1.0),
    "zane": _f((0.95, 0.52), tilt=0.22, chin=0.011, wedge=0.035, jaw=0.03, width=-0.04, nose=0.0055, brow=-0.0022, brow_w=6.0, slant=0.75, lash=1.2, mouth_w=1.45, smile=-0.0024, hollow=0.80, shadow=(0.58, 0.46, 0.50), iris=0.95, nose_s=1.20),
    "alexis": _f((1.05, 0.98), tilt=0.15, chin=0.005, lash=1.55, brow_w=4.0, slant=0.40, mouth_w=1.32, smile=0.0012, full=1.30, lips=(0.86, 0.40, 0.42), shadow=(0.86, 0.46, 0.44)),
    "jasmine": _f((1.08, 1.12), tilt=-0.11, cheeks=0.06, chin=-0.005, brow_w=1.5, slant=-0.35, smile=0.0016, full=0.95, iris=1.14),
    "mindy": _f((1.02, 0.86), tilt=0.17, chin=0.004, lash=1.45, brow_w=2.0, slant=0.35, mouth_w=1.15, smile=0.0008, smirk=0.0024, full=1.30, lips=(0.78, 0.30, 0.42), shadow=(0.80, 0.42, 0.62)),
    "crowler": _f((0.98, 0.62), tilt=0.22, width=-0.03, chin=0.014, jaw=-0.10, nose=0.007, mouth=0.20, brow=0.004, brow_w=1.5, slant=0.70, smile=-0.0020, smirk=0.0030, lips=(0.62, 0.24, 0.42), full=1.10, hollow=0.65, shadow=(0.72, 0.40, 0.62)),
    "student_m1": _f((1.00, 0.95), tilt=0.02),
    "student_f1": _f((1.02, 1.03), tilt=-0.05),
    "student_f2": _f((1.05, 1.07), tilt=-0.12, cheeks=0.04),
    "banner": _f((0.98, 1.02), tilt=-0.10, nose=0.002, brow_w=2.0),
    "sheppard": _f((0.90, 0.74), tilt=-0.14, width=0.04, cheeks=0.12, jaw=0.08, wedge=0.0, nose=0.002, brow_w=5.0),
    "mimicry": _f((1.00, 0.88), tilt=0.10, jaw=-0.03, brow_w=1.0),
    "dorothy": _f((0.95, 0.88), tilt=-0.14, width=0.03, cheeks=0.10),
    "fontaine": _f((1.00, 0.85), tilt=0.07, chin=0.005, lash=1.2),
    "sartyr": _f((0.94, 0.74), tilt=0.05, chin=0.005, nose=0.003, brow_w=4.0),
    "beauregard": _f((0.94, 0.90), tilt=-0.10, width=0.04, cheeks=0.12, jaw=0.06),
    "brier": _f((1.00, 0.80), tilt=0.16, jaw=-0.02, brow_w=5.0),
    "dimitri": _f((1.00, 0.84), tilt=0.04, nose=0.002, chin=0.002, brow_w=3.0),
    "gerard": _f((1.02, 1.00), tilt=-0.06, brow=0.002, brow_w=4.0),
    "topher": _f((1.02, 0.80), tilt=0.18, chin=0.004, jaw=-0.04, brow_w=2.0),
    "torrey": _f((1.00, 0.76), tilt=0.13, chin=0.006, jaw=-0.05, brow_w=2.0),
    "conklin": _f((0.98, 0.84), tilt=0.10, jaw=0.03, nose=0.002, brow_w=5.0),
    "damon": _f((1.00, 0.74), tilt=0.20, chin=0.002, nose=0.002, brow=-0.002, brow_w=4.0),
    "blair": _f((1.06, 1.08), tilt=0.02, cheeks=0.04, chin=-0.003),
    "shadow_duelist": _f((1.04, 0.70), tilt=0.24, chin=0.011, jaw=-0.09, nose=0.003, brow=-0.002, brow_w=2.0),
}
# How they stand (gait.STANCES); everybody else keeps the shared idle.
STANCE = dict(chumley="easy", student_m1="pocket", jaden="bold", syrus="shy", bastion="behind", chazz="crossed", zane="pocket", crowler="akimbo", alexis="hip",
              jasmine="clasp", mindy="hip", student_f1="clasp", student_f2="behind", blair="akimbo",
              shadow_duelist="crossed", torrey="pocket", damon="crossed", fontaine="clasp")
for _cid, _stance in STANCE.items():
    LOOKS[_cid]["stance"] = _stance
for _cid, (_shape_of, _paint) in FACES.items():
    LOOKS[_cid]["face_shape"] = _shape_of
    LOOKS[_cid]["face_paint"] = dict(LOOKS[_cid].get("face_paint") or {}, **_paint)


# the protagonists: bespoke designs (hero.py, written in the bespoke.py template) rather than the presets above
from . import bespoke as _bespoke, hero as _hero  # noqa: E402
for _cid, _design in _hero.DESIGNS.items():
    LOOKS[_cid] = _bespoke.look(_design, _cid)
    if _design.get("stance"):
        LOOKS[_cid]["stance"] = _design["stance"]


def apply(cid, entry):
    """Merge a slot's VRoid look into its cast entry when the base model is installed; otherwise the entry
    keeps its atelier design (the fully generated fallback)."""
    spec = LOOKS.get(cid)
    if not spec:
        return entry
    from .. import thirdparty
    import os
    reg = (thirdparty.registry().get("anime_models") or {}).get(spec["model"])
    if not reg or not os.path.exists(thirdparty.tp_path(reg["file"])):
        return entry
    out = dict(entry)
    out.update({k: (dict(v) if isinstance(v, dict) else v) for k, v in spec.items()})
    return out
