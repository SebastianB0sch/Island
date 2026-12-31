"""Pure rules for what the renderer is spared: how far things are drawn, which of them cast shadows or light the world,
how far leaves sway, how far lamps reach the eye.

One measure behind all of them: how tall something is on a 4K screen (2160 rows, 90 degrees wide). A thing of S metres is
S * 1920 / distance rows tall there, so it is ROWS rows tall at S * 1920 / ROWS metres.

Standard library only, so the rules are unit-tested without Unreal (Tools/tests/test_draw_rules.py); ``level.py`` and
``materials.py`` apply them, Tools/worldtest/budget.py counts what they save.
"""

from __future__ import annotations

SCREEN = 1920.0                    # rows * metres: what 1 m is tall at 1 m
PROP_ROWS = 6.0                    # a prop is dropped when it is this small: nobody sees it go
LETTER_ROWS = 3.0                  # a letter stops being one long before
ALWAYS_M = 5.0                     # what is larger is a landmark: trees, cliffs, containers, flagpoles
SHADOW_M = 0.4                     # what is smaller casts no shadow
LUMEN_M = 0.6                      # what is smaller does not bounce light either
GROUND_COVER = ("Grass", "Fern", "Flower", "Pebbles")

MOST_SWAY = 40.0                   # cm: no leaf is ever moved further, so the engine need not look further

# One line per kind of plant, by part of the name, of the mesh as well as of its material (SM_GrassClump_A,
# MT_GrassClump_A_0); the first that fits. All cm but the last three.
#   WindReach     how far from the camera it still sways; from there on it is as cheap as a stone
#   PlantHeight   from this height on it moves with the whole of WindAmount
#   WindSpeed     sways a second
#   Variation     how much two of them differ in colour, 0 - 1
#   RootShade     how dark it is at the foot, 1 = as light as at the top
#   Translucency  how much light comes through a leaf
PLANTS = (
    ("Signpost", dict(WindReach=2000.0, PlantHeight=700.0, WindAmount=0.0, WindSpeed=0.3, Variation=0.0, RootShade=1.0, Translucency=0.0)),
    ("Grass",    dict(WindReach=2700.0, PlantHeight=60.0, WindAmount=7.0, WindSpeed=0.55, Variation=0.9, RootShade=0.55, Translucency=0.55)),
    ("Fern",     dict(WindReach=2700.0, PlantHeight=90.0, WindAmount=5.0, WindSpeed=0.45, Variation=0.7, RootShade=0.60, Translucency=0.55)),
    ("Bush",     dict(WindReach=4000.0, PlantHeight=200.0, WindAmount=5.0, WindSpeed=0.40, Variation=0.5, RootShade=0.65, Translucency=0.45)),
    ("Flower",   dict(WindReach=4000.0, PlantHeight=120.0, WindAmount=4.0, WindSpeed=0.45, Variation=0.2, RootShade=0.75, Translucency=0.40)),
    ("Pine",     dict(WindReach=7500.0, PlantHeight=1400.0, WindAmount=16.0, WindSpeed=0.22, Variation=0.7, RootShade=0.70, Translucency=0.30)),
    ("Palm",     dict(WindReach=7500.0, PlantHeight=900.0, WindAmount=22.0, WindSpeed=0.24, Variation=0.6, RootShade=0.80, Translucency=0.50)),
    ("Tree",     dict(WindReach=7500.0, PlantHeight=1000.0, WindAmount=14.0, WindSpeed=0.26, Variation=1.0, RootShade=0.70, Translucency=0.50)),
    ("Leaves",   dict(WindReach=7500.0, PlantHeight=1000.0, WindAmount=10.0, WindSpeed=0.26, Variation=0.6, RootShade=0.80, Translucency=0.45)),
    ("Ivy",      dict(WindReach=3000.0, PlantHeight=700.0, WindAmount=1.0, WindSpeed=0.40, Variation=0.3, RootShade=1.0, Translucency=0.30)),
)
CLOTH = dict(WindReach=5000.0, PlantHeight=700.0, WindAmount=5.0, WindSpeed=0.35, Variation=0.0, RootShade=1.0, Translucency=0.35)
WIND_MARGIN = 1.1                  # the material has stopped the sway before the engine drops it


def drawn_to(size_m, start_cm=0.0, end_cm=0.0):
    """(fade start, end) in cm of an instance size_m across at most, given the layout's wish (0 = without end)."""
    if size_m >= ALWAYS_M:
        return float(start_cm), float(end_cm)
    end = size_m * SCREEN / PROP_ROWS * 100.0
    if 0.0 < end_cm <= end:
        return float(start_cm), float(end_cm)
    return round(0.8 * end), round(end)


SPRAY_M = 2.4                      # the widest card of spray, open


def sheet_drawn_to(name, size_m):
    """cm at which a tile of a sheet is dropped, 0 = never. Distances count to the middle of a mesh, so half of it is added."""
    if name.startswith("SM_SurfSpray"):
        return round((SPRAY_M * SCREEN / PROP_ROWS * 0.65 + size_m / 2) * 100.0)      # (they are wider than tall)
    return 0


def casts_shadow(size_m, wanted=True):
    return bool(wanted) and size_m >= SHADOW_M


def lights_world(name, size_m):
    """Whether it belongs into the distance field Lumen traces. 100,000 tufts and ferns in there lit nothing."""
    return size_m >= LUMEN_M and not any(k in name for k in GROUND_COVER)


def is_plant(name):
    return any(key in name for key, _ in PLANTS)


def plant(name):
    """The numbers of a leaf or cloth material (materials.py _plant), by its name."""
    return next((numbers for key, numbers in PLANTS if key in name), CLOTH)


def wind_off(name):
    """cm at which the engine may stop asking the material: world_position_offset_disable_distance."""
    return int(plant(name)["WindReach"] * WIND_MARGIN)


def sign_drawn_to(letter_cm):
    """cm at which a sign with letters this tall is dropped."""
    return max(2000.0, letter_cm * SCREEN / LETTER_ROWS)


def lamp_drawn_to(radius_cm, night_only=False):
    """(distance, fade range) in cm of a lamp; (0, 0) = always. A street lamp's pool of light is seen across the valley, a
    room's lamp from the room and through its windows. The few large ones belong to landmarks."""
    if radius_cm > 2500.0:
        return 0.0, 0.0
    far = min(60000.0, max(10000.0, 25.0 * radius_cm)) if night_only else min(20000.0, max(5000.0, 12.0 * radius_cm))
    return far, 0.25 * far
