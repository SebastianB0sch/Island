"""
Biomechanical walk / run / sprint / idle cycles for the anime cast skeleton (skeleton.py).

The walk, run and sprint takes are not taken from a source clip: every frame is solved from a
gait model, so the foot plants exactly on the ground while the body travels at the authored
speed, and the joints follow the curves measured on people in gait laboratories (NORM below):

  * stance feet follow a contact path that moves backwards at the locomotion speed
    (heel strike -> foot flat -> heel off -> toe off), with the shoe rolling about the heel,
    then the ball and finally the tip of the toes;
  * the pelvis rides on the stance leg: its height is the one that gives that leg the measured
    knee flexion (the small yield after heel strike, the vault over a nearly straight leg), smoothed
    to its first harmonics. Running adds the ballistic arc of the flight phase, from g;
  * the swing leg follows the measured thigh and knee curves, corrected at both ends so that it leaves and
    meets the ground at the stance foot's position *and* velocity; the foot follows the shin through the
    measured ankle curve (so a runner's trailing foot points up behind them instead of staying flat);
  * two-bone leg IK, so the feet land exactly where the path says and never slide;
  * pelvis yaw / list / tilt / sway and the small forward surge of every step, counter-rotating shoulders,
    the head holding the eyes on the horizon, and arms swung as pendulums from the shoulder: elbows that open
    behind and close in front, thumbs leading, relaxed fingers (hands.py).

All cycles are periodic (frame 0 and frame N are identical) and measured with the same contact
test the runtime uses. `validate` reports the measured ground speed, foot penetration, contact
quality, joint ranges, the distance from the measured human curves and the loop error; build.py bakes the
takes and logs the result.
"""

import math
from dataclasses import dataclass, replace

import numpy as np
from mathutils import Euler, Matrix, Quaternion, Vector

from . import hands as H
from . import skeleton as S

FPS = 30


def _smooth(t):
    t = min(1.0, max(0.0, t))
    return t * t * (3.0 - 2.0 * t)


def _lerp(a, b, t):
    return a + (b - a) * t


def _hermite(a, b, m0, m1, t):
    """Cubic Hermite interpolation with endpoint derivatives per unit ``t``."""
    t2, t3 = t * t, t * t * t
    return ((2.0 * t3 - 3.0 * t2 + 1.0) * a + (t3 - 2.0 * t2 + t) * m0
            + (-2.0 * t3 + 3.0 * t2) * b + (t3 - t2) * m1)


def _ends(e0, d0, e1, d1, t, w0=0.32, w1=0.45):
    """Correction over 0..1 with value / slope (e0, d0) at the start and (e1, d1) at the end. Each fades out over its
    own window, so matching a fast toe-off does not throw the middle of the swing about."""
    return ((e0 + d0 * t) * (1.0 - _smooth(t / w0))
            + (e1 + d1 * (t - 1.0)) * _smooth((t - 1.0 + w1) / w1))


def _rx(deg, v):
    """Rotate v about the character's lateral axis (+X): positive = toe down."""
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return Vector((v.x, v.y * c - v.z * s, v.y * s + v.z * c))


@dataclass
class Gait:
    """Parameters of one locomotion cycle. Speeds in metres, cycle time in seconds, angles deg."""

    name: str
    speed: float               # ground speed (m/s)
    cycle: float               # duration of one full cycle (two steps)
    duty: float                # stance fraction of the cycle (< 0.5: flight phases)
    heel_angle: float          # toe-up angle at foot strike
    heel_flat: float           # phase fraction where the foot becomes flat
    heel_off: float            # phase fraction where the heel starts to rise
    push_angle: float          # toe-down angle at toe-off
    push_power: float          # how late in the push the heel comes up (exponent)
    toe_roll: float            # how far the toes themselves tip over at toe-off
    clearance: float           # lowest sole height in the middle of the swing (m)
    base: float                # step width relative to the standing width
    lean: float                # forward lean (deg)
    pelvis_yaw: float
    pelvis_roll: float
    shoulder_yaw: float
    trunk_roll: float
    sway: float                # lateral pelvis shift
    surge: float               # fore-aft pelvis oscillation (m)
    toe_out: float
    beat: float                # phase at which the left arm is furthest forward
    arm: tuple                 # shoulder: (mean, amplitude) forward swing, abduction
    elbow: tuple               # flexion: (mean, amplitude)
    hand: str                  # finger pose (hands.POSES)
    contact_y: float = -0.25   # heel position Y at foot strike (m; the character faces -Y), solved by Cycle

    @property
    def stride(self):
        return self.speed * self.cycle

    @property
    def step(self):
        return self.stride * 0.5

    @property
    def running(self):
        """Less than half the cycle on each foot: there are moments with neither on the ground."""
        return self.duty < 0.5

    @property
    def fps(self):
        return LOCO_FPS

    @property
    def frames(self):
        return int(round(self.cycle * self.fps))

    @property
    def cadence(self):
        """Steps per minute."""
        return 120.0 / self.cycle if self.cycle > 0 else 0.0


# The gaits are sampled at 60 keys per second: a running foot is on the ground for only 0.2 s, and the arc a
# planted ankle describes between two keys is what the eye reads as skating.
LOCO_FPS = 60

# Authored at human scale (0.85 m hip-to-ankle leg) from gait-lab norms, so the legs never cycle faster than the
# body travels (shorter legs take shorter, quicker steps at the same speed, see fit):
#   * walk 1.50 m/s: 120 steps/min (1.00 s cycle), 0.75 m steps, 60 % stance, ~4 cm pelvis bob,
#     heel rise at 30 % of the cycle, ~60 deg peak knee flexion in swing;
#   * run 4.20 m/s: ~171 steps/min (0.70 s cycle), 1.47 m steps, ~0.20 s ground contact (28 %
#     duty) and a real flight phase, foot strike a little ahead of the hips;
#   * sprint 6.50 m/s: ~203 steps/min (0.59 s cycle), 1.92 m steps, ~0.13 s ground contact (22 % duty):
#     the extra speed comes from longer steps first and quicker ones second.
# The runtime (DAAvatarAnimInstance) lowers step rate and step length together below the walk
# speed and raises the cadence smoothly from one gait to the next, so these are the anchors of a
# human cadence curve rather than speeds the clips get time-stretched to.
WALK = Gait(
    name="Walk", speed=1.50, cycle=1.0, duty=0.60,
    heel_angle=20.0, heel_flat=0.085, heel_off=0.31, push_angle=62.0, push_power=2.1, toe_roll=16.0, clearance=0.018, base=0.92,
    lean=2.4, pelvis_yaw=5.0, pelvis_roll=3.6, shoulder_yaw=5.0, trunk_roll=1.3,
    sway=0.021, surge=0.009, toe_out=6.5,
    beat=0.54, arm=(-2.0, 20.0, 7.0), elbow=(23.0, 10.0), hand="relaxed",
)

RUN = Gait(
    name="Run", speed=4.20, cycle=0.70, duty=0.28,
    heel_angle=11.0, heel_flat=0.050, heel_off=0.125, push_angle=62.0, push_power=1.5, toe_roll=16.0, clearance=0.055, base=0.62,
    lean=8.0, pelvis_yaw=7.0, pelvis_roll=4.5, shoulder_yaw=11.0, trunk_roll=2.0,
    sway=0.008, surge=0.006, toe_out=4.0,
    beat=0.27, arm=(-20.0, 34.0, 11.0), elbow=(92.0, 9.0), hand="loose_fist",
)

# The sprint lands nearly flat under a body that leans into it, leaves the ground early, folds the leg tight (the heel
# comes up towards the seat) and drives the knee high; the arms work from the shoulder, bent at right angles.
SPRINT = Gait(
    name="Sprint", speed=6.50, cycle=0.59, duty=0.22,
    heel_angle=3.0, heel_flat=0.025, heel_off=0.090, push_angle=66.0, push_power=1.35, toe_roll=18.0, clearance=0.075, base=0.46,
    lean=19.0, pelvis_yaw=9.0, pelvis_roll=4.0, shoulder_yaw=15.0, trunk_roll=2.0,
    sway=0.005, surge=0.005, toe_out=3.0,
    beat=0.23, arm=(-19.0, 50.0, 10.0), elbow=(92.0, 15.0), hand="loose_fist",
)

REFERENCE_LEG = 0.85


def fit(gait, rig):
    """The gait at this body's own size: the same ground speed, with the step length growing with the leg (and the
    cadence falling), a whole number of frames per cycle."""
    k = (rig.leg / REFERENCE_LEG) ** (0.5 if gait.running else 0.7)
    cycle = round(gait.cycle * k * gait.fps) / gait.fps
    return replace(gait, cycle=cycle)


# Sagittal joint curves of healthy adults over one cycle of the same leg (foot strike at 0), degrees. thigh: the
# segment against the vertical, forward +; knee: flexion; ankle: dorsiflexion +. Walk: free cadence around 1.4-1.5 m/s
# (Winter; Perry & Burnfield); run: ~4 m/s, rear / midfoot strike (Novacheck; Schache et al.); sprint: between the
# ~5 and ~7 m/s stages of the running laboratories (Novacheck; Schache et al.; Dorn et al.): the thigh swings through
# some 80 degrees, the knee folds to about 120 and the foot meets the ground nearly flat. Rounded.
NORM = {
    "Walk": dict(
        thigh=((0.00, 24), (0.06, 23), (0.12, 19), (0.20, 11), (0.30, 1), (0.40, -8), (0.50, -15), (0.56, -14),
               (0.62, -5), (0.70, 10), (0.78, 21), (0.86, 27), (0.94, 26)),
        knee=((0.00, 5), (0.05, 11), (0.13, 19), (0.20, 16), (0.30, 9), (0.40, 6), (0.48, 11), (0.55, 25),
              (0.60, 38), (0.66, 54), (0.72, 61), (0.78, 55), (0.86, 30), (0.93, 9), (0.97, 3)),
        ankle=((0.00, 0), (0.06, -6), (0.12, -3), (0.20, 3), (0.30, 7), (0.42, 10), (0.50, 5), (0.56, -8),
               (0.62, -18), (0.70, -9), (0.78, 0), (0.86, 2), (0.94, 1))),
    "Run": dict(
        thigh=((0.00, 27), (0.06, 24), (0.14, 10), (0.22, -8), (0.28, -20), (0.33, -23), (0.40, -15), (0.50, 6),
               (0.60, 27), (0.70, 40), (0.78, 43), (0.88, 37), (0.95, 30)),
        knee=((0.00, 17), (0.06, 32), (0.12, 41), (0.20, 32), (0.28, 19), (0.33, 25), (0.42, 62), (0.52, 98),
              (0.60, 107), (0.68, 95), (0.78, 58), (0.88, 23), (0.95, 13)),
        ankle=((0.00, 6), (0.05, 8), (0.13, 21), (0.20, 10), (0.28, -20), (0.33, -22), (0.45, -10), (0.60, -2),
               (0.75, 3), (0.90, 6))),
    "Sprint": dict(
        thigh=((0.00, 30), (0.05, 24), (0.11, 8), (0.17, -11), (0.22, -24), (0.27, -28), (0.34, -20), (0.45, 7),
               (0.55, 34), (0.65, 52), (0.73, 56), (0.83, 50), (0.93, 38)),
        knee=((0.00, 21), (0.05, 34), (0.10, 40), (0.16, 33), (0.22, 21), (0.27, 28), (0.36, 73), (0.46, 112),
              (0.53, 120), (0.63, 107), (0.74, 70), (0.86, 30), (0.94, 16)),
        ankle=((0.00, 2), (0.05, 10), (0.10, 19), (0.16, 8), (0.22, -23), (0.27, -25), (0.38, -12), (0.54, 0),
               (0.72, 5), (0.90, 4))),
}
# Largest root-mean-square distance (deg) a baked take may keep from those curves.
NORM_LIMIT = {"Walk": dict(thigh=6.0, knee=9.0), "Run": dict(thigh=9.0, knee=14.0), "Sprint": dict(thigh=9.0, knee=14.0)}

# Human gait-lab ranges the validator enforces on every baked locomotion take (steps/min and
# step length relative to the leg). A cycle outside them reads as shuffling or as legs
# spinning faster than the body moves, even when the planted foot does not slide.
CADENCE_RANGE = {"Walk": (105.0, 138.0), "Run": (150.0, 190.0), "Sprint": (180.0, 215.0)}
STEP_RANGE = {"Walk": (0.80, 1.05), "Run": (1.60, 2.10), "Sprint": (2.05, 2.60)}
GRAVITY = 9.81

# Relaxed standing: a 12 s loop with three breaths (~15 a minute, the last one deeper), one unhurried
# shift of the weight to the other leg and back, a slow look to one side and a shorter glance to the other.
# The loop is long so that standing never reads as a 1-2 s cycle; the runtime takes the length from the
# imported sequence (DAAvatarAnimInstance wraps IdleTime at GetPlayLength()).
IDLE_PERIOD = 12.0
IDLE_BREATHS = 3


# --------------------------------------------------------------------------- rig helpers
class Rig:
    def __init__(self, arm):
        self.arm = arm
        self.rest = {b.name: b.matrix_local.copy() for b in arm.data.bones}
        self.rest_q = {n: m.to_3x3().normalized().to_quaternion() for n, m in self.rest.items()}
        self.length = {b.name: float(b.length) for b in arm.data.bones}
        self.joint = {n: m.translation.copy() for n, m in self.rest.items()}
        # Limb segments are measured between joint heads, not along the (arbitrary) bone tails:
        # imported cast skeletons may keep display tails pointing up even though the limb hangs down.
        self.seg = {}
        for parent, child in (
            ("thigh_l", "calf_l"), ("thigh_r", "calf_r"),
            ("calf_l", "foot_l"), ("calf_r", "foot_r"),
            ("upperarm_l", "lowerarm_l"), ("upperarm_r", "lowerarm_r"),
            ("lowerarm_l", "hand_l"), ("lowerarm_r", "hand_r"),
        ):
            d = self.joint[child] - self.joint[parent]
            self.seg[parent] = d.normalized()
            self.length[parent] = d.length
        self.thigh = self.length["thigh_l"]
        self.calf = self.length["calf_l"]
        self.upperarm = self.length["upperarm_l"]
        self.lowerarm = self.length["lowerarm_l"]
        self.leg = self.thigh + self.calf
        # Shoe geometry, read from the rest skeleton and scaled by the foot length.
        self.foot_x = {"l": self.joint["foot_l"].x, "r": self.joint["foot_r"].x}
        self.ankle_z = self.joint["foot_l"].z
        self.ball_z = self.joint["ball_l"].z
        self.ball_offset = self.joint["ball_l"] - self.joint["foot_l"]
        canon_foot = 0.1185
        s = max(0.5, min(2.0, self.ball_offset.length / canon_foot))
        self.heel_back = 0.075 * s
        self.toe_len = 0.085 * s
        # Locomotion poses are authored around the canonical 1.70 m skeleton; scale vertical
        # targets by the target rig's pelvis height so proportionally taller bases do not crouch.
        self.height_scale = self.joint["pelvis"].z / S.PELVIS
        self.arm_len = self.upperarm + self.lowerarm
        # The narrow-shouldered bodies wear flared skirts: their hanging arms open up to pass beside the cloth.
        self.flare = _smooth((0.112 - abs(self.joint["upperarm_l"].x) / self.height_scale) / 0.02)
        self._cycles = {}

    def cycle(self, gait):
        """The gait solved for this rig (cached)."""
        if gait.name not in self._cycles:
            self._cycles[gait.name] = Cycle(self, fit(gait, self))
        return self._cycles[gait.name]

    def pelvis(self, offset, rot):
        pos = self.rest["pelvis"].translation + Vector(offset)
        q = Euler(tuple(math.radians(v) for v in rot), "XYZ").to_quaternion() @ self.rest_q["pelvis"]
        return Matrix.Translation(pos) @ q.to_matrix().to_4x4()

    def hip(self, pelvis_world, side):
        return (pelvis_world @ self.rest["pelvis"].inverted()
                @ self.rest[f"thigh_{side}"]).translation

    def upper_world(self, pelvis_world, upper):
        """World matrices of the spine chain and clavicles for the given absolute Euler offsets."""
        world = {"pelvis": pelvis_world}
        for bname in ("spine_01", "spine_02", "spine_03", "neck_01", "head"):
            b = self.arm.data.bones[bname]
            p = b.parent.name
            pos = (world[p] @ self.rest[p].inverted() @ self.rest[bname]).translation
            q = Euler(tuple(math.radians(v) for v in upper[bname]), "XYZ").to_quaternion() @ self.rest_q[bname]
            world[bname] = Matrix.Translation(pos) @ q.to_matrix().to_4x4()
        for side in ("l", "r"):
            clav = f"clavicle_{side}"
            p = self.arm.data.bones[clav].parent.name
            pos = (world[p] @ self.rest[p].inverted() @ self.rest[clav]).translation
            q = (world[p].to_quaternion() @ self.rest_q[p].inverted() @ self.rest_q[clav])
            if clav in upper:
                # optional shrug / breathing offset on top of the chest's rotation (same Euler convention)
                q = Euler(tuple(math.radians(v) for v in upper[clav]), "XYZ").to_quaternion() @ q
            world[clav] = Matrix.Translation(pos) @ q.to_matrix().to_4x4()
        return world

    def shoulder(self, upper_world, side):
        clav = f"clavicle_{side}"
        return (upper_world[clav] @ self.rest[clav].inverted()
                @ self.rest[f"upperarm_{side}"]).translation

    def pose_arm(self, side, shoulder, wrist, bend_dir):
        """Two-bone arm IK -> (upperarm target direction, forearm target direction)."""
        l1, l2 = self.upperarm, self.lowerarm
        d = wrist - shoulder
        dist = max(d.length, 1e-6)
        max_len = l1 + l2 - 1e-5
        if dist > max_len:
            wrist = shoulder + d * (max_len / dist)
            d = wrist - shoulder
            dist = max_len
        n = d.normalized()
        bend = Vector(bend_dir) - n * Vector(bend_dir).dot(n)
        if bend.length < 1e-4:
            bend = Vector((1.0 if side == "l" else -1.0, 0.0, 0.0))
        bend.normalize()
        cos_a = (l1 * l1 + dist * dist - l2 * l2) / (2.0 * l1 * dist)
        cos_a = max(-1.0, min(1.0, cos_a))
        sin_a = math.sqrt(max(0.0, 1.0 - cos_a * cos_a))
        elbow = shoulder + n * (l1 * cos_a) + bend * (l1 * sin_a)
        return (elbow - shoulder).normalized(), (wrist - elbow).normalized()

    def pose_leg(self, side, hip, ankle):
        """Two-bone IK -> (thigh target direction, calf target direction)."""
        s = 1.0 if side == "l" else -1.0
        d = ankle - hip
        dist = max(d.length, 1e-6)
        max_len = self.leg - 1e-5
        clamped = dist > max_len
        if clamped:
            ankle = hip + d * (max_len / dist)
            d = ankle - hip
            dist = max_len
        n = d.normalized()
        forward = Vector((0.0, -1.0, 0.0))
        bend = forward - n * forward.dot(n)
        if bend.length < 1e-4:
            bend = Vector((0.0, -1.0, 0.0))
        bend = (bend.normalized() + Vector((s * 0.055, 0.0, 0.0))).normalized()
        cos_a = (self.thigh * self.thigh + dist * dist - self.calf * self.calf) / (2.0 * self.thigh * dist)
        cos_a = max(-1.0, min(1.0, cos_a))
        sin_a = math.sqrt(max(0.0, 1.0 - cos_a * cos_a))
        knee = hip + n * (self.thigh * cos_a) + bend * (self.thigh * sin_a)
        return (knee - hip).normalized(), (ankle - knee).normalized(), clamped


# --------------------------------------------------------------------------- gait model
def _curve(points, x):
    """Periodic cubic through [(phase, value)] (phases ascending in [0, 1)) with finite-difference tangents."""
    x %= 1.0
    n = len(points)
    ext = [(points[-2][0] - 1.0, points[-2][1]), (points[-1][0] - 1.0, points[-1][1])] + list(points) \
        + [(points[0][0] + 1.0, points[0][1]), (points[1][0] + 1.0, points[1][1])]
    for i in range(1, n + 2):
        t0, v0 = ext[i]
        t1, v1 = ext[i + 1]
        if t0 <= x <= t1:
            h = t1 - t0
            m0 = (v1 - ext[i - 1][1]) / (t1 - ext[i - 1][0]) * h
            m1 = (ext[i + 2][1] - v0) / (ext[i + 2][0] - t0) * h
            return _hermite(v0, v1, m0, m1, (x - t0) / h)
    return points[0][1]


def _stance_foot(rig, gait, p, side):
    """(ankle, foot pitch, toe pitch) for a foot at stance phase ``p``.

    The contact point travels backwards (+Y) at the ground speed: the heel while the foot rolls down, then the
    sole, then the ball under the rising heel, and in the last moments the tip of the toes."""
    out = Quaternion(Vector((0.0, 0.0, 1.0)), math.radians(gait.toe_out if side == "l" else -gait.toe_out))
    # the ankle over the flat foot
    flat = Vector((rig.foot_x[side] * gait.base,
                   gait.contact_y + gait.stride * p - rig.heel_back, rig.ankle_z))
    if p < gait.heel_flat:
        # the shin muscles let the sole down: quick at first, no slap
        th = -gait.heel_angle * (1.0 - p / gait.heel_flat) ** 1.6
        heel = Vector((0.0, rig.heel_back, -rig.ankle_z))
        return flat + out @ (heel - _rx(th, heel)), th, th
    if p <= gait.heel_off:
        return flat, 0.0, 0.0
    t = (p - gait.heel_off) / max(gait.duty - gait.heel_off, 1e-6)
    th = gait.push_angle * t ** gait.push_power
    toe = gait.toe_roll * max(0.0, (t - 0.70) / 0.30) ** 2
    ball = rig.ball_offset
    back = Vector((0.0, rig.toe_len, rig.ball_z))                 # from the tip of the toes to the ball joint
    return flat + out @ (ball - back + _rx(toe, back) - _rx(th, ball)), th, toe


# Share of the leg's length over which the swing leg eases into its longest reach as the foot comes down.
SWING_END_SOFT = {"Walk": 0.0005, "Run": 0.007, "Sprint": 0.007}


class Cycle:
    """One gait solved for one rig: the pelvis height over the cycle and the swing path that joins the stances."""

    SAMPLES = 240

    def __init__(self, rig, gait):
        self.rig, self.gait = rig, gait
        self.norm = NORM[gait.name]
        # Where under the body the foot works: the reach at foot strike and at toe-off both as close as they get
        # to the measured leg angles, whatever the length of leg and foot.
        e = [self._raw_ankle(p, "l", 0.0).y - _stance_foot(rig, gait, p, "l")[0].y for p in (0.0, gait.duty)]
        self.gait = replace(gait, contact_y=gait.contact_y + 0.5 * (e[0] + e[1]))
        self._solve_height()
        self._solve_swing()

    # ---- pelvis
    def rotation(self, phase):
        return _upper_body(self.gait, phase)["pelvis"]

    def shift(self, phase):
        """Pelvis (x, y) offset: over the standing foot, and a touch ahead of the mean while both feet push."""
        g = self.gait
        x = g.sway * math.sin(2.0 * math.pi * (phase + (_over_stance(g) if g.running else 0.0)))
        lead = g.duty if g.running else 0.05
        return x * self.rig.height_scale, -g.surge * math.sin(4.0 * math.pi * (phase - lead))

    def _hip0(self, phase, side):
        """Hip joint for a pelvis bone at its rest height."""
        x, y = self.shift(phase)
        return self.rig.hip(self.rig.pelvis((x, y, 0.0), self.rotation(phase)), side)

    def _leg_height(self, phase, side, lp, knee):
        """Pelvis height offset at which the stance leg has this knee flexion (deg)."""
        r = self.rig
        ankle = _stance_foot(r, self.gait, lp, side)[0]
        hip = self._hip0(phase, side)
        d2 = r.thigh ** 2 + r.calf ** 2 + 2.0 * r.thigh * r.calf * math.cos(math.radians(max(knee, 1.0)))
        flat = (hip.x - ankle.x) ** 2 + (hip.y - ankle.y) ** 2
        return ankle.z + math.sqrt(max(0.0, d2 - flat)) - hip.z

    def _solve_height(self):
        """Least-squares harmonics through the heights the legs ask for, kept inside what a stance leg can reach."""
        g = self.gait
        n = self.SAMPLES
        run = g.running
        knee = self.norm["knee"]
        want, limit = [], []
        for i in range(n):                                    # half a cycle: the left leg's stance
            lp = 0.5 * i / n
            top = 1e9
            if lp <= g.duty:
                h = self._leg_height(lp, "l", lp, _curve(knee, lp))
                top = self._leg_height(lp, "l", lp, 4.0)
                if not run and lp < g.duty - 0.5:             # double support: the other leg hands the weight over
                    t = _smooth(lp / (g.duty - 0.5))
                    h += (self._leg_height(lp, "r", lp + 0.5, _curve(knee, lp + 0.5)) - h) * (1.0 - t) * 0.5
            else:                                             # flight: a ballistic arc between the two contacts
                t = (lp - g.duty) / (0.5 - g.duty)
                tf = (0.5 - g.duty) * g.cycle
                z0 = self._leg_height(g.duty, "l", g.duty, _curve(knee, g.duty))
                z1 = self._leg_height(0.5, "r", 0.0, _curve(knee, 0.0))
                h = z0 + (z1 - z0) * t + 0.5 * GRAVITY * tf * tf * t * (1.0 - t)
            want.append(h)
            limit.append(top)
        harmonics = 3 if run else 2
        x = 2.0 * np.pi * np.arange(n) / n
        basis = np.stack([np.ones(n)] + [f(k * x) for k in range(1, harmonics + 1) for f in (np.cos, np.sin)], 1)
        want, limit = np.array(want), np.array(limit)
        target, weight = np.minimum(want, limit), np.ones(n)
        for _ in range(60):
            c = np.linalg.lstsq(basis * weight[:, None], target * weight, rcond=None)[0]
            over = basis @ c - limit
            if over.max() < 1e-4:
                break
            weight[over > 0.0] *= 1.5
        self.dc = float(c[0] - max(0.0, over.max()))
        self.ab = [(float(c[1 + 2 * k]), float(c[2 + 2 * k])) for k in range(harmonics)]

    def height(self, phase):
        """Pelvis height offset from the rest pose."""
        a = 4.0 * math.pi * phase
        return self.dc + sum(c * math.cos(k * a) + s * math.sin(k * a) for k, (c, s) in enumerate(self.ab, 1))

    def hip(self, phase, side):
        return self._hip0(phase, side) + Vector((0.0, 0.0, self.height(phase)))

    # ---- swing leg
    def _phase(self, lp, side):
        return lp if side == "l" else (lp + 0.5) % 1.0

    def _raw_ankle(self, lp, side, height=None):
        """Ankle where the measured thigh and knee angles put it."""
        r = self.rig
        phase = self._phase(lp, side)
        hip = self._hip0(phase, side) + Vector((0.0, 0.0, self.height(phase) if height is None else height))
        th = math.radians(_curve(self.norm["thigh"], lp))
        sh = th - math.radians(_curve(self.norm["knee"], lp))
        return Vector((r.foot_x[side] * self.gait.base,
                       hip.y - r.thigh * math.sin(th) - r.calf * math.sin(sh),
                       hip.z - r.thigh * math.cos(th) - r.calf * math.cos(sh)))

    def _solve_swing(self):
        g = self.gait
        w = 1.0 - g.duty
        e = 1e-3
        self.fix = {}
        for side in ("l", "r"):
            def stance(p):
                return _stance_foot(self.rig, g, p, side)
            a0, a1 = stance(g.duty)[0], stance(0.0)[0]
            v0 = (a0 - stance(g.duty - e)[0]) / e * w
            v1 = (stance(e)[0] - a1) / e * w
            r0, r1 = self._raw_ankle(g.duty, side), self._raw_ankle(1.0 - 1e-9, side)
            rv0 = (self._raw_ankle(g.duty + e, side) - r0) / e * w
            rv1 = (r1 - self._raw_ankle(1.0 - e, side)) / e * w
            fix = dict(e0=a0 - r0, e1=a1 - r1, d0=v0 - rv0, d1=(v1 - rv1) * 0.6, lift=0.0, dorsi=0.0)
            self.fix[side] = fix
            p0, p1 = stance(g.duty)[1:], stance(0.0)[1:]
            pv0 = (p0[0] - stance(g.duty - e)[1]) / e * w
            pv1 = (stance(e)[1] - p1[0]) / e * w
            self.toe_rel = p0[0] - p0[1]
            for _ in range(16):
                fix.update(q0=0.0, q1=0.0, qd0=0.0, qd1=0.0)
                q0, q1 = self._raw_pitch(0.0, side), self._raw_pitch(1.0, side)
                qv0 = (self._raw_pitch(e, side) - q0) / e
                qv1 = (q1 - self._raw_pitch(1.0 - e, side)) / e
                fix.update(q0=p0[0] - q0, q1=p1[0] - q1, qd0=pv0 - qv0, qd1=(pv1 - qv1) * 0.35)
                low = min(self._sole(t / 40.0, side) - g.clearance * _smooth((t / 40.0 - 0.12) / 0.25)
                          * _smooth((0.98 - t / 40.0) / 0.40) for t in range(6, 39))
                if low >= 0.0:
                    break
                # lift the toes first, as people do, and only then the whole foot
                if fix["dorsi"] < 10.0:
                    fix["dorsi"] = min(10.0, fix["dorsi"] - low * 300.0 + 0.5)
                else:
                    fix["lift"] += -low * 1.15 + 0.0005

    def _swing_ankle(self, t, side):
        fix = self.fix[side]
        a = self._raw_ankle(min(self.gait.duty + t * (1.0 - self.gait.duty), 1.0 - 1e-9), side)
        for i in (1, 2):
            a[i] += _ends(fix["e0"][i], fix["d0"][i], fix["e1"][i], fix["d1"][i], t)
        # the swing foot passes the standing leg with a little room, and clears the ground
        a.x += (1.0 if side == "l" else -1.0) * 0.010 * math.sin(math.pi * t) ** 2
        a.z += fix["lift"] * math.sin(math.pi * t) ** 2
        # a leg swung forward is never thrown out straight: keep a little flexion in the knee, softly
        lp = min(self.gait.duty + t * (1.0 - self.gait.duty), 1.0 - 1e-9)
        hip = self.hip(self._phase(lp, side), side)
        r, k = self.rig, math.radians(11.0 if self.gait.running else 3.0)
        top = math.sqrt(r.thigh ** 2 + r.calf ** 2 + 2.0 * r.thigh * r.calf * math.cos(k))
        # (tightening over the last part of the swing: at the heel strike the knee is as straight as the stance has it)
        d, soft = (a - hip).length, r.leg * _lerp(0.02, SWING_END_SOFT[self.gait.name], _smooth((t - 0.45) / 0.55))
        if d > top - soft:
            kept = top - soft * math.exp(-(d - top + soft) / soft)
            a = hip + (a - hip) * (1.0 + (kept / d - 1.0) * _smooth(t / 0.1))
        return a

    def _raw_pitch(self, t, side):
        """Foot pitch that follows the shin of the solved leg through the measured ankle curve."""
        lp = min(self.gait.duty + t * (1.0 - self.gait.duty), 1.0 - 1e-9)
        hip = self.hip(self._phase(lp, side), side)
        _, calf, _ = self.rig.pose_leg(side, hip, self._swing_ankle(t, side))
        shin = math.degrees(math.atan2(-calf.y, -calf.z))            # forward +
        return -shin - _curve(self.norm["ankle"], lp)

    def _swing_pitch(self, t, side):
        fix = self.fix[side]
        return (self._raw_pitch(t, side) + _ends(fix["q0"], fix["qd0"], fix["q1"], fix["qd1"], t)
                - fix["dorsi"] * _smooth(t / 0.5) * _smooth((1.0 - t) / 0.35))

    def _swing_toe(self, t, pitch):
        """The toes spring back in line with the foot after toe-off and lift a little before the heel lands."""
        rel = self.toe_rel * (1.0 - _smooth(t / 0.22)) + 9.0 * _smooth((t - 0.70) / 0.2) * (1.0 - _smooth((t - 0.93) / 0.07))
        return pitch - rel

    def _sole(self, t, side):
        r = self.rig
        ankle, pitch = self._swing_ankle(t, side), self._swing_pitch(t, side)
        heel = ankle + _rx(pitch, Vector((0.0, r.heel_back, -r.ankle_z)))
        ball = ankle + _rx(pitch, r.ball_offset)
        toe = ball + _rx(self._swing_toe(t, pitch), Vector((0.0, -r.toe_len, -r.ball_z)))
        return min(heel.z, toe.z, ball.z - r.ball_z)

    def foot(self, phase, side):
        """(ankle target, foot pitch, toe pitch, in stance) of one leg."""
        g = self.gait
        lp = (phase + (0.0 if side == "l" else 0.5)) % 1.0
        if lp <= g.duty:
            return (*_stance_foot(self.rig, g, lp, side), True)
        t = (lp - g.duty) / (1.0 - g.duty)
        pitch = self._swing_pitch(t, side)
        return self._swing_ankle(t, side), pitch, self._swing_toe(t, pitch), False


def _over_stance(gait):
    """Phase shift that puts the peak of a sine over the middle of a runner's left stance."""
    return 0.25 - 0.5 * gait.duty


def _upper_body(gait, phase):
    """Absolute world-space Euler offsets (deg) for pelvis, spine, neck and head."""
    run = gait.running
    # The pelvis turns with the legs and the shoulders with the arms. Walking: both peak as the heel strikes.
    # Running: as the foot leaves the ground, when the other knee and the opposite arm are furthest forward.
    c = math.cos(2.0 * math.pi * (phase - (gait.beat - 0.5)))
    s = math.sin(2.0 * math.pi * (phase if not run else phase + _over_stance(gait)))
    yaw_p = -gait.pelvis_yaw * (c if not run else -c)
    yaw_s = gait.shoulder_yaw * c
    roll_p = -gait.pelvis_roll * (s + 0.18 * math.sin(6.0 * math.pi * phase))
    roll_s = gait.trunk_roll * s
    two = 4.0 * math.pi
    if run:
        # the trunk gives a little over each landing and straightens in the push
        lean = gait.lean + 1.6 * math.cos(two * (phase - gait.duty * 0.55))
        nod = 1.1 * math.cos(two * (phase - gait.duty * 0.55 - 0.05))
        tilt = 1.8 * math.cos(two * (phase - gait.duty))
        yaw_p *= 1.0
    else:
        lean = gait.lean + 0.9 * math.cos(two * (phase - 0.07))
        nod = 0.9 * math.cos(two * (phase - 0.10))
        tilt = 1.2 * math.cos(two * (phase - 0.02))
    return {
        "pelvis": (lean * 0.35 + tilt, roll_p, yaw_p),
        "spine_01": (lean * 0.45 + 0.4 * tilt, 0.35 * roll_p + roll_s * 0.35, yaw_p * 0.45 + yaw_s * 0.15),
        "spine_02": (lean * 0.70, roll_s * 0.80, yaw_s * 0.60),
        "spine_03": (lean, roll_s, yaw_s),
        # the neck undoes most of the trunk's turning; the head counters the bob so the gaze stays put
        "neck_01": (lean * 0.55 - 0.5 * nod, roll_s * 0.35, yaw_s * 0.40),
        "head": (lean * 0.08 - nod, -roll_s * 0.20, yaw_s * 0.06),
    }


def _arm_swing(gait, phase, side):
    """Arm spec of the locomotion swing: a pendulum from the shoulder, the elbow closing as the hand comes up in
    front (a moment after the upper arm) and the wrist trailing."""
    p = phase - gait.beat + (0.0 if side == "l" else 0.5)
    c = math.cos(2.0 * math.pi * p)
    lag = math.cos(2.0 * math.pi * (p - 0.06))
    trail = math.sin(2.0 * math.pi * (p - 0.05))
    mean, amp, out = gait.arm
    if gait.running:
        forward = mean + amp * c
        elbow = gait.elbow[0] + gait.elbow[1] * lag - 7.0 * trail * trail
        return dict(swing=(forward, out - 3.0 * c, elbow, 0.20 + 0.10 * c), pron=22.0, flex=4.0 + 5.0 * trail, flare=0.3,
                    fingers=gait.hand)
    # Forward the elbow bends, behind the hip the arm hangs nearly straight.
    forward = mean + amp * c + 2.0 * math.cos(4.0 * math.pi * p)
    return dict(swing=(forward, out - 1.5 * c, gait.elbow[0] + gait.elbow[1] * lag, 0.12), pron=30.0,
                flex=6.0 + 5.0 * trail, dev=3.0 * c, fingers=gait.hand)


def _ease(t):
    """Quintic ease (zero velocity and acceleration at both ends): a body part settling, not a robot arm."""
    t = min(1.0, max(0.0, t))
    return t * t * t * (t * (6.0 * t - 15.0) + 10.0)


def _cycle(points, phase):
    """Periodic eased track through [(phase, value)] (phases ascending in [0, 1)): holds are flat, moves
    ease in and out, and the track wraps from the last key back to the first."""
    phase %= 1.0
    n = len(points)
    for i in range(n):
        t0, v0 = points[i]
        t1, v1 = points[(i + 1) % n]
        if i == n - 1:
            t1 += 1.0
        t = phase + (1.0 if phase < points[0][0] else 0.0)
        if t0 <= t <= t1:
            return v0 + (v1 - v0) * _ease((t - t0) / max(t1 - t0, 1e-6))
    return points[0][1]


# Idle performance tracks over the loop (phase 0..1 of IDLE_PERIOD).
#   weight: +1 rests on the left leg, -1 on the right (hip over the standing leg, free knee relaxed)
#   look:   head turn, +1 = the slow look to the character's left, negative = the short glance right
#   sigh:   the third breath is deeper and lifts the shoulders, just before the weight comes back
_IDLE_WEIGHT = ((0.00, 1.0), (0.52, 1.0), (0.645, -0.85), (0.84, -0.85), (0.965, 1.0))
_IDLE_LOOK = ((0.00, 0.0), (0.085, 0.0), (0.175, 1.0), (0.335, 0.92), (0.44, 0.0), (0.665, 0.0), (0.725, -0.55),
              (0.80, -0.5), (0.875, 0.0))
_IDLE_SIGH = ((0.00, 0.0), (0.66, 0.0), (0.77, 1.0), (0.80, 1.0), (0.93, 0.0))
_IDLE_NOD = ((0.00, 0.0), (0.40, 0.0), (0.455, 1.0), (0.53, 0.0))


def _breath(x):
    """One breath per 2 pi: -1 emptied .. +1 full, the inhale a little quicker than the exhale."""
    return math.sin(x - 0.45 * math.sin(x) - 0.9)


# How everybody stands: the left foot a little ahead of the right, toes turned out - never two parallel feet.
STAND_STAGGER = 0.014
STAND_WIDEN = 0.006


def stand_feet(rig, left=(0.0, 0.0), right=(0.0, 0.0)):
    """Planted feet of a standing pose, each moved by (outward, backward) metres from the cast's normal stance."""
    feet = {}
    for side, s, (dx, dy) in (("l", 1.0, left), ("r", -1.0, right)):
        feet[side] = (Vector((rig.foot_x[side] + s * (STAND_WIDEN * rig.height_scale + dx),
                              rig.joint[f"foot_{side}"].y - s * STAND_STAGGER * rig.height_scale + dy,
                              rig.ankle_z)), 0.0, 0.0, True)
    return feet


def stand_height(rig, feet, shift, pelvis_rot, slack=0.0030, soft=0.0015):
    """Pelvis bone height that leaves the longer-reaching standing leg all but straight (a soft, not a locked knee).

    The pelvis tilt alone then relaxes the free knee, on every body proportion. The soft minimum keeps the height
    smooth while the weight changes legs (when both hips are level and both knees give a little)."""
    tmp = rig.pelvis((shift[0], shift[1], 0.0), pelvis_rot)
    reach = rig.leg - slack * rig.height_scale
    limit = []
    for side in ("l", "r"):
        hip = rig.hip(tmp, side)
        ankle = feet[side][0]
        horiz2 = (hip.x - ankle.x) ** 2 + (hip.y - ankle.y) ** 2
        limit.append(ankle.z - (hip.z - tmp.translation.z) + math.sqrt(max(0.0, reach * reach - horiz2)))
    half = 0.5 * (limit[0] - limit[1])
    return 0.5 * (limit[0] + limit[1]) - math.sqrt(half * half + (soft * rig.height_scale) ** 2)


def hang(side, forward=2.0, out=7.0, elbow=15.0, pron=34.0, flex=7.0, dev=0.0, fingers="relaxed", carry=0.24):
    """An arm that just hangs: elbow a little bent, the back of the hand turned half forward, fingers curled."""
    return dict(swing=(forward, out, elbow, carry), pron=pron, flex=flex, dev=dev, fingers=fingers)


def stand(rig, weight=1.0, breath=0.0, sigh=0.0, lean=1.2, twist=0.0, bow=0.0, side=0.0, look=(0.0, 0.0, 0.0),
          sink=0.0, shift=(0.0, 0.0), yaw=0.0, shrug=(0.0, 0.0), arms=None, feet=None, roll=None, facing=0.0):
    """One frame of a person standing. Returns (key, metrics).

    weight: +1 rests on the left leg, -1 on the right, 0 on both. breath: -1 emptied .. +1 full, sigh: 0..1 deepens
    it. lean / bow: forward lean of the whole trunk / extra rounding of the upper back; twist: chest turned over the
    pelvis (+ = to the character's left); side: chest bent sideways (+ = to the left); look: head (yaw + = left,
    pitch + = down, roll + = left ear down) in the world, so the gaze does not follow the trunk about; sink: metres
    the knees give; shift: pelvis metres (x, y) on top of the weight shift; shrug: extra shoulder lift (left, right)
    in degrees; facing: whole trunk and look turned."""
    hs = rig.height_scale
    w = weight
    r = -2.6 * w if roll is None else roll
    y = -2.0 * w + yaw + facing
    # the pelvis goes back as the trunk goes forward: the weight stays over the feet
    x = 0.015 * w * hs + shift[0]
    y_off = shift[1] + (0.0012 * (lean - 1.2) + 0.0009 * bow) * hs
    pelvis_rot = (lean * 0.30, r, y)
    feet = feet or stand_feet(rig)
    height = stand_height(rig, feet, (x, y_off), pelvis_rot) + 0.0012 * breath * hs - sink
    chest = -0.9 * breath - 1.0 * sigh                     # the ribcage lifts and opens as it fills
    top = y * 0.15 + facing * 0.85 + twist
    hy, hp, hr = look
    hy += facing
    lift = 0.9 + 0.7 * breath + 2.0 * sigh
    trunk = -r * 0.95 + side
    upper = {
        "pelvis": pelvis_rot,
        "spine_01": (lean * 0.55 + bow * 0.15, r * 0.35 + trunk * 0.30, y * 0.75 + top * 0.25),
        "spine_02": (lean * 0.80 + bow * 0.55 + 0.5 * chest, r * 0.05 + trunk * 0.70, y * 0.35 + top * 0.65),
        "spine_03": (lean + bow + chest, trunk, top),
        "neck_01": ((lean + bow) * 0.45 + 0.25 * chest + 0.45 * hp, 0.35 * trunk + 0.45 * hr, 0.5 * top + 0.45 * hy),
        "head": (hp, hr, hy),
        # about the forward axis: the left shoulder rises with a negative roll, the right with a positive
        "clavicle_l": (0.0, -(lift + shrug[0]), 0.0),
        "clavicle_r": (0.0, lift + shrug[1], 0.0),
    }
    return _assemble(rig, IDLE, (x, y_off, height), upper, feet, arms or {})


# Personal stances: how a character stands, on top of the shared idle performance (breath, weight shift, glances).
#   feet: metres each foot (left, right) moves (outward, back) from the normal stance; lean / yaw: trunk; head: (yaw,
#   pitch, roll) added; shift: how much of the weight shift is left; arms: per side, a side without one hangs:
#     wrist: from the shoulder, (outward, back, up) in metres on the reference arm; elbow: where it points;
#     hand: (finger direction, palm normal), outward / back / up like the wrist; fingers: hands.POSES
#   meet: the wrists' outward distance counts from the body's centre line, so that the hands meet on narrow and wide
#   shoulders alike.
REFERENCE_ARM = 0.4556


def _arm(wrist, elbow, fingers_to, palm, fingers):
    return dict(wrist=wrist, elbow=elbow, hand=(fingers_to, palm), fingers=fingers)


_ON_HIP = _arm((0.045, -0.030, -0.335), (1.0, 0.50, -0.20), (-0.45, -0.75, -0.50), (-0.80, 0.45, 0.0), "hip")
_ON_SKIRT = _arm((0.085, -0.020, -0.285), (1.0, 0.55, -0.10), (-0.55, -0.70, -0.45), (-0.80, 0.45, 0.0), "hip")  # above the flare
STANCES = {
    "bold": dict(feet=((0.045, -0.015), (0.045, 0.02)), lean=-1.0, head=(0.0, -1.5, 2.0), shift=0.6, arms=dict(l=_ON_HIP)),
    "hip": dict(feet=((0.010, 0.0), (0.030, -0.035)), head=(3.0, 0.0, -2.5), shift=0.35, arms=dict(r=_ON_SKIRT)),
    "akimbo": dict(feet=((0.035, 0.0), (0.035, 0.0)), lean=-3.0, head=(0.0, -3.0, 0.0), shift=0.4,
                   arms=dict(l=_ON_HIP, r=_ON_HIP)),
    "behind": dict(feet=((0.012, 0.0), (0.012, 0.0)), lean=-2.0, head=(0.0, 0.0, 1.5), shift=0.4, meet=True, arms=dict(
        l=_arm((0.040, 0.135, -0.405), (0.80, 0.75, -0.30), (-0.80, 0.05, -0.55), (0.0, 1.0, 0.0), "clasp"),
        r=_arm((0.040, 0.160, -0.415), (0.80, 0.75, -0.30), (-0.80, 0.05, -0.55), (0.0, -1.0, 0.0), "clasp"))),
    "clasp": dict(feet=((-0.006, 0.0), (-0.006, 0.015)), head=(0.0, 1.0, 3.0), shift=0.4, meet=True, arms=dict(
        l=_arm((0.040, -0.175, -0.375), (0.90, 0.35, -0.40), (-0.42, -0.25, -0.85), (-0.25, 0.95, 0.0), "clasp"),
        r=_arm((0.036, -0.200, -0.385), (0.90, 0.35, -0.40), (-0.42, -0.25, -0.85), (-0.25, 0.95, 0.0), "clasp"))),
    "shy": dict(feet=((-0.008, 0.0), (-0.008, 0.02)), lean=3.5, head=(0.0, 5.0, -3.0), shift=0.3, meet=True, arms=dict(
        l=_arm((0.060, -0.205, -0.290), (0.85, 0.30, -0.55), (-0.85, -0.30, -0.25), (-0.20, 0.95, 0.10), "clasp"),
        r=_arm((0.052, -0.230, -0.300), (0.85, 0.30, -0.55), (-0.85, -0.20, -0.25), (-0.20, 0.95, 0.10), "clasp"))),
    "crossed": dict(feet=((0.018, 0.0), (0.018, -0.02)), lean=-1.5, yaw=4.0, head=(-5.0, -2.0, 0.0), shift=0.35, arms=dict(
        l=_arm((-0.205, -0.205, -0.190), (0.75, -0.35, -0.75), (-0.95, 0.10, 0.05), (0.0, 0.75, -0.65), "fold"),
        r=_arm((-0.195, -0.150, -0.225), (0.75, -0.35, -0.75), (-0.95, 0.20, 0.05), (0.0, 0.95, 0.25), "fold"))),
    "pocket": dict(feet=((0.020, -0.02), (0.020, 0.015)), lean=-0.5, head=(-4.0, -1.0, 1.0), shift=0.5, arms=dict(
        r=_arm((0.045, -0.045, -0.400), (0.60, 0.85, -0.20), (-0.02, -0.12, -1.0), (-1.0, 0.15, 0.0), "clasp"))),
    "ready": dict(feet=((0.040, -0.030), (0.040, 0.030)), lean=1.0, yaw=7.0, head=(-7.0, -1.0, 1.0), shift=0.25, arms=dict(
        l=_arm((0.105, -0.030, -0.420), (0.80, 0.60, -0.50), (0.00, -0.45, -0.90), (-1.0, 0.15, 0.0), "loose_fist"),
        r=_arm((0.120, -0.090, -0.385), (0.80, 0.60, -0.50), (-0.05, -0.65, -0.75), (-1.0, 0.10, 0.0), "loose_fist"))),
    "poised": dict(feet=((0.004, 0.0), (0.026, -0.040)), yaw=-5.0, head=(6.0, -1.0, 2.5), shift=0.3, arms=dict(
        r=_arm((0.100, -0.045, -0.270), (1.0, 0.55, -0.10), (-0.60, -0.70, -0.40), (-0.80, 0.50, 0.0), "hip"))),
    "easy": dict(feet=((0.040, 0.0), (0.040, 0.0)), lean=-2.5, head=(0.0, 1.0, -2.0), shift=0.6, arms=dict(
        r=_arm((-0.080, -0.205, -0.330), (0.90, 0.30, -0.50), (-0.95, -0.05, -0.05), (0.0, 1.0, 0.0), "relaxed"))),
}


def _stance_arm(rig, side, spec, lift=0.0, meet=False):
    """A STANCES arm as an _assemble spec for this body; lift: metres the wrist rides on the breath."""
    s = 1.0 if side == "l" else -1.0
    k = min(rig.height_scale, rig.arm_len / REFERENCE_ARM)
    x, y, z = spec["wrist"]
    x = x * k - (abs(rig.joint[f"upperarm_{side}"].x) if meet else 0.0)
    return dict(wrist=(s * x, y * k, z * k + lift), bend=(s * spec["elbow"][0],) + spec["elbow"][1:],
                hand=tuple((s * v[0], v[1], v[2]) for v in spec["hand"]), fingers=spec["fingers"])


def _idle_frame(rig, phase, performance=1.0, breaths=IDLE_BREATHS, arms=None, stance=None):
    """Relaxed standing at loop phase 0..1: both feet planted, the body alive above them.

    A contrapposto stance (hip over the standing leg, pelvis dropped on the free side, shoulders tilted
    the other way) that slowly changes legs once, breathing in the chest and shoulders with the arms
    riding on it, the small wander of a balancing body, and the head looking around. performance=0 keeps
    only the stance, the breathing and the balance. stance: one of STANCES. Every track is periodic in `phase`."""
    a = 2.0 * math.pi * phase
    hs = rig.height_scale
    perf = performance
    st = stance or {}
    w = 1.0 + (_cycle(_IDLE_WEIGHT, phase) - 1.0) * perf * st.get("shift", 1.0)
    look = _cycle(_IDLE_LOOK, phase) * perf
    sigh = _cycle(_IDLE_SIGH, phase) * perf
    nod = _cycle(_IDLE_NOD, phase) * perf
    breath = _breath(a * breaths) * (1.0 + 0.7 * sigh)
    transfer = 1.0 - w * w                            # mid-transfer the weight is on both legs
    # Postural sway: nobody stands still. Incommensurate harmonics of the loop, a few millimetres at the hips.
    sway_x = (math.sin(a * 2 + 0.4) + 0.7 * math.sin(a * 5 + 2.1) + 0.35 * math.sin(a * 9 + 0.7)) * perf
    sway_y = (math.sin(a * 3 + 1.3) + 0.6 * math.sin(a * 4 + 3.0) + 0.4 * math.sin(a * 7 + 5.2)) * perf
    drift = math.sin(a + 0.4) * perf
    # the eyes lead, the head follows and the chest only joins in for the slow look
    head = (15.0 * look + 1.2 * math.sin(a * 2 + 2.0) * perf + 0.5 * sway_x,
            2.4 * nod - 1.6 * sigh + 1.4 * abs(look) + 0.5 * math.sin(a * 3 + 1.1) * perf - 0.3 * breath,
            2.0 * look - 0.45 * w + 0.4 * math.sin(a * 2 + 4.0) * perf)
    head = tuple(u + v for u, v in zip(head, st.get("head", (0.0, 0.0, 0.0))))
    if arms is None:
        arms = {}
        for side, s, ph in (("l", 1.0, 0.6), ("r", -1.0, 1.9)):
            on = max(0.0, w * s)                      # this side carries the weight: its hip juts out
            # loose pendulums: they trail the weight shift and turn a little as the body sways
            sw = (1.1 * math.sin(a * 2 + ph) + 0.6 * math.sin(a * 5 + ph * 2.0)) * perf
            idle = (0.5 + 0.5 * math.sin(a * 3 + ph * 3.0)) * perf
            arms[side] = hang(side, forward=2.5 + sw - 2.5 * s * transfer * perf, out=7.0 + 2.0 * on + 0.6 * breath,
                              elbow=15.0 + 1.5 * breath + 1.2 * sw + (2.5 if s < 0 else 0.0),
                              pron=34.0 + 3.0 * sw + (6.0 if s < 0 else 0.0), flex=7.0 + 2.0 * idle,
                              fingers=H.mix("relaxed", "loose_fist", 0.10 + 0.14 * idle))
        for side, spec in st.get("arms", {}).items():
            arms[side] = _stance_arm(rig, side, spec, 0.0015 * breath * hs, st.get("meet", False))
    return stand(rig, weight=w, breath=breath, sigh=sigh, lean=1.2 - 0.25 * breath + 0.12 * sway_y + st.get("lean", 0.0),
                 yaw=0.9 * drift + st.get("yaw", 0.0), feet=stand_feet(rig, *st["feet"]) if "feet" in st else None,
                 twist=2.6 * look + 0.5 * sway_x, look=head, sink=0.0030 * transfer * hs,
                 shift=(0.0013 * sway_x * hs, 0.0016 * sway_y * hs), roll=-2.6 * w - 0.25 * sway_x, arms=arms)


def _frame(rig, gait, phase, idle=False):
    """Solve all bone targets for one phase. Returns (key dict, metrics)."""
    if idle:
        return _idle_frame(rig, phase)
    cyc = rig.cycle(gait)
    gait = cyc.gait
    x, y = cyc.shift(phase)
    feet = {side: cyc.foot(phase, side) for side in ("l", "r")}
    arms = {side: _arm_swing(gait, phase, side) for side in ("l", "r")}
    return _assemble(rig, gait, (x, y, rig.joint["pelvis"].z + cyc.height(phase)), _upper_body(gait, phase), feet, arms)


def _euler(q):
    return tuple(math.degrees(v) for v in q.to_euler("XYZ"))


def _assemble(rig, gait, pelvis, upper, feet, arms):
    """Solve one frame: legs (two-bone IK to the ankle targets), shoulder blades, arms, hands and fingers.

    pelvis: (x offset, y offset, height of the bone). upper: absolute Euler offsets of the spine chain, plus an
    optional shrug for the clavicles. feet: {side: (ankle, foot pitch, toe pitch, planted)}; feet None leaves the
    legs to the caller. arms: {side: spec}, a side without one hangs. A spec places the arm by
        swing=(forward, out, elbow, carry)   joint angles of a hanging arm (hands.swing), or
        wrist=(x, y, z) + bend=(x, y, z)     metres from the shoulder and where the elbow points, or
        at=(x, y, z) + bend                  the wrist's place in armature space,
    then pron / flex / dev or hand=(finger direction, palm normal), and fingers=pose; at_weight and hand_weight blend
    from the joint-space version to the placed one. Everything but `at` (and the `hand` that goes with it) is
    carried round by the chest's turn (yaw=degrees overrides)."""
    px, py, pz = pelvis
    offset = (px, py, pz - rig.joint["pelvis"].z)
    pelvis_world = rig.pelvis(offset, upper["pelvis"])
    key = {"_pelvis_offset": offset}
    for bname, rot in upper.items():
        if not bname.startswith("clavicle_"):
            key[bname] = rot
    clamped = 0
    if feet:
        for side, s in (("l", 1.0), ("r", -1.0)):
            ankle, pitch, ball = feet[side][:3]
            toe_out = feet[side][4] if len(feet[side]) > 4 else gait.toe_out
            thigh, calf, was_clamped = rig.pose_leg(side, rig.hip(pelvis_world, side), ankle)
            clamped += int(was_clamped)
            key[f"thigh_{side}"] = {"seg": tuple(thigh), "rest": tuple(rig.seg[f"thigh_{side}"])}
            key[f"calf_{side}"] = {"seg": tuple(calf), "rest": tuple(rig.seg[f"calf_{side}"])}
            key[f"foot_{side}"] = (pitch, 0.0, s * toe_out)
            key[f"ball_{side}"] = (ball, 0.0, s * toe_out)

    # shoulders: the blades follow the arms, and the arms start from where the blades carry the shoulders
    clav = {side: Vector(upper.get(f"clavicle_{side}", (0.0, 0.0, 0.0))) for side in ("l", "r")}
    plain = {k: v for k, v in upper.items() if not k.startswith("clavicle_")}
    extra = {"l": Vector((0.0, 0.0, 0.0)), "r": Vector((0.0, 0.0, 0.0))}
    solved = {}
    for _ in range(3):
        world = rig.upper_world(pelvis_world, {**plain, **{f"clavicle_{k}": tuple(clav[k] + extra[k]) for k in clav}})
        for side, s in (("l", 1.0), ("r", -1.0)):
            spec = arms.get(side) or hang(side)
            turn = Quaternion(Vector((0.0, 0.0, 1.0)), math.radians(spec.get("yaw", upper["spine_03"][2])))
            if "swing" in spec:
                forward, out, elbow, carry = spec["swing"]
                flare = rig.flare * spec.get("flare", 1.0)
                up, fore, bend = (turn @ v for v in H.swing(side, forward, out + 10.0 * flare, elbow, carry - 0.30 * flare))
            else:
                shoulder = rig.shoulder(world, side)
                there = spec.get("at_weight", 1.0) if "at" in spec else 0.0
                wrist = shoulder + turn @ Vector(spec.get("wrist", (0.0, 0.0, 0.0)))
                if there:
                    wrist = wrist.lerp(Vector(spec["at"]), there)
                bend = turn @ Vector(spec.get("bend", (s * 0.25, 0.4, -1.0)))
                up, fore = rig.pose_arm(side, shoulder, wrist, bend)
            solved[side] = (up, fore, bend, spec, turn)
            extra[side] = Vector(H.blade(side, turn.inverted() @ up)) * spec.get("blade", 1.0)
    for side in ("l", "r"):
        q = world[f"clavicle_{side}"].to_quaternion() @ rig.rest_q[f"clavicle_{side}"].inverted()
        key[f"clavicle_{side}"] = {"q": tuple(q)}
        up, fore, bend, spec, turn = solved[side]
        hand = spec.get("hand")
        if hand is not None and "at" not in spec:
            hand = tuple(turn @ Vector(v) for v in hand)         # a hand placed in the world stays there
        qu, qf, qh = H.arm_frames(rig, side, up, fore, bend, spec.get("pron", 25.0), spec.get("flex", 6.0),
                                  spec.get("dev", 0.0), hand, spec.get("hand_weight", 1.0), spec.get("share", 0.5))
        key[f"upperarm_{side}"] = {"q": tuple(qu)}
        key[f"lowerarm_{side}"] = {"q": tuple(qf)}
        key[f"hand_{side}"] = {"q": tuple(qh)}
        key.update(H.finger_keys(rig, side, qh, spec.get("fingers", "relaxed")))
    return key, {"clamped": clamped, "pelvis_z": pz, "feet": feet, "world": world}


def _keys(rig, gait, idle=False):
    if not isinstance(rig, Rig):
        rig = Rig(rig)
    n = int(round(IDLE_PERIOD * FPS)) if idle else rig.cycle(gait).gait.frames
    out = []
    for i in range(n + 1):
        phase = (i / n) % 1.0
        key, _ = _frame(rig, gait, phase, idle=idle)
        out.append((i, key))
    return out


# The standing takes share _assemble with the gaits; only the toe-out of this profile is used.
IDLE = Gait(
    name="Idle", speed=0.0, cycle=IDLE_PERIOD, duty=1.0,
    heel_angle=0.0, heel_flat=0.0, heel_off=0.0, push_angle=0.0, push_power=1.0, toe_roll=0.0, clearance=0.0, base=1.0,
    lean=1.2, pelvis_yaw=0.0, pelvis_roll=0.0, shoulder_yaw=0.0, trunk_roll=0.0,
    sway=0.0, surge=0.0, toe_out=8.0, beat=0.0, arm=(0.0, 0.0, 0.0), elbow=(0.0, 0.0), hand="relaxed",
)


def walk_keys(rig=None):
    return _keys(rig, WALK)


def run_keys(rig=None):
    return _keys(rig, RUN)


def sprint_keys(rig=None):
    return _keys(rig, SPRINT)


def idle_keys(rig=None, stance=None):
    """The idle loop, standing the shared way or in one of the personal STANCES."""
    if stance is None:
        return _keys(rig, IDLE, idle=True)
    if not isinstance(rig, Rig):
        rig = Rig(rig)
    n = int(round(IDLE_PERIOD * FPS))
    return [(i, _idle_frame(rig, (i / n) % 1.0, stance=STANCES[stance])[0]) for i in range(n + 1)]


# --------------------------------------------------------------------------- validation
def _contact_points(arm, rig, side, rest):
    """World heel / ball / toe points of the posed shoe, using the actual bone matrices and
    the shoe dimensions measured from the rest skeleton."""
    foot = arm.pose.bones[f"foot_{side}"]
    ball = arm.pose.bones[f"ball_{side}"]
    fy = rig.joint[f"foot_{side}"].y
    by = rig.joint[f"ball_{side}"].y
    bx = rig.joint[f"ball_{side}"].x
    heel = Vector((rig.foot_x[side], fy + rig.heel_back, 0.0))
    ball_sole = Vector((bx, by, 0.0))
    toe = Vector((bx, by - rig.toe_len, 0.0))
    h = arm.matrix_world @ foot.matrix @ rest[f"foot_{side}"].inverted() @ heel
    b = arm.matrix_world @ ball.matrix @ rest[f"ball_{side}"].inverted() @ ball_sole
    t = arm.matrix_world @ ball.matrix @ rest[f"ball_{side}"].inverted() @ toe
    return h, b, t


def validate(arm, action, gait, log=print, raise_on_error=True):
    """Check a baked gait take: foot planting, penetration, loop closure, joint ranges and how far the legs stray
    from the curves measured on people (NORM). The take's frames run at the gait's own rate."""
    from . import takes as RT
    scene = bpy.context.scene
    rig = Rig(arm)
    gait = rig.cycle(gait).gait
    RT._assign(arm, action)
    f0, f1 = (int(round(v)) for v in action.frame_range)
    rest = {b.name: b.matrix_local.copy() for b in arm.data.bones}
    ys, zs = {"l": [], "r": []}, []
    knee_min, knee_max = 180.0, 0.0
    elbow_min, elbow_max = 180.0, 0.0
    pelvis_z = []
    fps = gait.fps
    norm = NORM[gait.name]
    err = {"thigh": [], "knee": []}
    for f in range(f0, f1 + 1):
        scene.frame_set(f)
        frame_z = []
        for side in ("l", "r"):
            h, b, t = _contact_points(arm, rig, side, rest)
            frame_z += [h.z, b.z, t.z]
            ys[side].append((h.y, b.y, t.y, min(h.z, b.z, t.z)))
            th = arm.pose.bones[f"calf_{side}"].head - arm.pose.bones[f"thigh_{side}"].head
            cf = arm.pose.bones[f"foot_{side}"].head - arm.pose.bones[f"calf_{side}"].head
            knee_min = min(knee_min, math.degrees(th.angle(cf)))
            knee_max = max(knee_max, math.degrees(th.angle(cf)))
            lp = ((f - f0) / max(1, f1 - f0) + (0.0 if side == "l" else 0.5)) % 1.0
            err["thigh"].append(math.degrees(math.atan2(-th.y, -th.z)) - _curve(norm["thigh"], lp))
            err["knee"].append(math.degrees(th.angle(cf)) - _curve(norm["knee"], lp))
            ua = arm.pose.bones[f"lowerarm_{side}"].head - arm.pose.bones[f"upperarm_{side}"].head
            fa = arm.pose.bones[f"hand_{side}"].head - arm.pose.bones[f"lowerarm_{side}"].head
            elbow_min = min(elbow_min, math.degrees(ua.angle(fa)))
            elbow_max = max(elbow_max, math.degrees(ua.angle(fa)))
        zs.append(min(frame_z))
        pelvis_z.append((arm.matrix_world @ arm.pose.bones["pelvis"].head).z)
    # Ground speed: median backward velocity of the lowest contact point while it is planted.
    speeds = []
    for side in ("l", "r"):
        for i in range(len(ys[side]) - 1):
            z0 = ys[side][i][3]
            z1 = ys[side][i + 1][3]
            if z0 < 0.012 and z1 < 0.012:
                speeds.append(max(ys[side][i + 1][0] - ys[side][i][0],
                                  ys[side][i + 1][1] - ys[side][i][1],
                                  ys[side][i + 1][2] - ys[side][i][2]) * fps)
    speeds = [v for v in speeds if v > 0.05]
    measured = sorted(speeds)[len(speeds) // 2] if speeds else 0.0
    penetration = min(zs) * 1000.0
    contact = 100.0 * sum(1 for z in zs if z < 0.015) / len(zs)
    # Loop closure: compare every bone transform at the first and last frame.
    scene.frame_set(f0)
    first = {b.name: arm.pose.bones[b.name].matrix.copy() for b in arm.data.bones}
    scene.frame_set(f1)
    loop = 0.0
    for b in arm.data.bones:
        a = first[b.name]
        c = arm.pose.bones[b.name].matrix
        loop = max(loop, (a.translation - c.translation).length)
        loop = max(loop, math.degrees(a.to_quaternion().rotation_difference(c.to_quaternion()).angle))
    RT._assign(arm, None)
    # Human-likeness: cadence and step length (relative to this rig's leg) must sit in the
    # gait-lab range for the gait; the planted foot speed must match the authored speed.
    cadence = gait.cadence
    step_rel = gait.step / max(rig.leg, 1e-6)
    lo_c, hi_c = CADENCE_RANGE.get(gait.name, (0.0, 1e9))
    lo_s, hi_s = STEP_RANGE.get(gait.name, (0.0, 1e9))
    human = lo_c <= cadence <= hi_c and lo_s <= step_rel <= hi_s
    # Solve between the exported frames too: an unreachable swing target is hidden by the baked
    # 30 fps keys but still makes the runtime/interpolation straighten or snap the leg.
    rms = {k: math.sqrt(sum(e * e for e in v) / len(v)) for k, v in err.items()}
    human = human and all(rms[k] <= NORM_LIMIT[gait.name][k] for k in rms)
    clamped = 0
    if gait.running:
        # A nearly straight exported knee usually means the IK target was unreachable and had to
        # be clamped; excessive flexion reads as a crouched shuffle rather than a running recovery.
        human = human and 5.0 <= knee_min <= 45.0 and 90.0 <= knee_max <= 145.0
        human = human and 65.0 <= elbow_min and elbow_max <= 120.0
        for i in range(512):
            clamped += _frame(rig, gait, i / 512.0)[1]["clamped"]
        human = human and clamped == 0
    # Frames with a foot on the ground: two stances per cycle, so about 2 x duty (all of them while
    # walking with double support), less a frame or two of rounding.
    expected_contact = min(100.0, 200.0 * gait.duty)
    ok = (penetration > -9.0 and contact > expected_contact - 8.0 and
          measured > gait.speed * 0.95 and measured < gait.speed * 1.05 and loop < 0.002 and human)
    log(f"  gait {gait.name:6s}: {gait.frames} frames, {cadence:.0f} steps/min, step {gait.step:.2f} m "
        f"({step_rel:.2f} leg), authored {gait.speed:.2f} m/s, "
        f"measured {measured:.2f} m/s, contact {contact:.0f}%, lowest {penetration:.1f} mm, "
        f"knee {knee_min:.0f}-{knee_max:.0f} deg, elbow {elbow_min:.0f}-{elbow_max:.0f} deg, "
        f"pelvis {(min(pelvis_z)):.3f}-{max(pelvis_z):.3f} m, off the measured curves by {rms['thigh']:.1f} (thigh) / "
        f"{rms['knee']:.1f} deg (knee), loop {loop:.4f} {'OK' if ok else 'CHECK'}")
    if raise_on_error and not ok:
        raise RuntimeError(f"gait validation failed for {gait.name}")
    return dict(speed=measured, contact=contact, penetration=penetration, loop=loop, cadence=cadence,
                step=gait.step, knee=(knee_min, knee_max), elbow=(elbow_min, elbow_max),
                pelvis=(min(pelvis_z), max(pelvis_z)), clamped=clamped, rms=rms, ok=ok)


def _angle_deg(q0, q1):
    """Angle between two orientations (q and -q are the same orientation)."""
    a = q0.rotation_difference(q1).angle
    return math.degrees(min(a, 2.0 * math.pi - a))


# Fastest the head may turn in a standing take (deg/s), gestures 150.
HEAD_SPEED = {"Idle": 45.0, "Talk": 60.0, "Duel": 90.0}


def validate_standing(arm, action, name="Idle", log=print, raise_on_error=True, loop=True):
    """Check a standing take: both shoes stay where they are planted, nothing sinks into
    the ground, the legs are never over-stretched and the loop closes on every bone."""
    from . import takes as RT
    scene = bpy.context.scene
    rig = Rig(arm)
    RT._assign(arm, action)
    f0, f1 = (int(round(v)) for v in action.frame_range)
    rest = {b.name: b.matrix_local.copy() for b in arm.data.bones}
    start, drift, lowest = None, 0.0, 0.0
    knee_min, knee_max = 180.0, 0.0
    pelvis = []
    step = 0.0
    prev = None
    for f in range(f0, f1 + 1):
        scene.frame_set(f)
        pts = [p.copy() for side in ("l", "r") for p in _contact_points(arm, rig, side, rest)]
        if start is None:
            start = pts
        drift = max(drift, max((p - q).length for p, q in zip(pts, start)))
        lowest = min(lowest, min(p.z for p in pts))
        for side in ("l", "r"):
            th = arm.pose.bones[f"calf_{side}"].head - arm.pose.bones[f"thigh_{side}"].head
            cf = arm.pose.bones[f"foot_{side}"].head - arm.pose.bones[f"calf_{side}"].head
            knee_min = min(knee_min, math.degrees(th.angle(cf)))
            knee_max = max(knee_max, math.degrees(th.angle(cf)))
        pelvis.append((arm.matrix_world @ arm.pose.bones["pelvis"].head).copy())
        head = arm.pose.bones["head"].matrix.to_quaternion()
        if prev is not None:
            step = max(step, _angle_deg(prev, head))
        prev = head
    scene.frame_set(f0)
    first = {b.name: arm.pose.bones[b.name].matrix.copy() for b in arm.data.bones}
    scene.frame_set(f1)
    seam = 0.0
    for b in arm.data.bones:
        a = first[b.name]
        c = arm.pose.bones[b.name].matrix
        seam = max(seam, (a.translation - c.translation).length)
        seam = max(seam, _angle_deg(a.to_quaternion(), c.to_quaternion()))
    RT._assign(arm, None)
    xs = [p.x for p in pelvis]
    zs = [p.z for p in pelvis]
    # head speed limit: a look around, never a snap; a deliberate nod or shake may be brisk
    ok = drift < 0.002 and lowest > -0.002 and knee_min > 1.0 and step * FPS < HEAD_SPEED.get(name, 150.0) and (seam < 0.002 or not loop)
    log(f"  stand {name:4s}: {f1 - f0} frames, planted shoes move {drift * 1000.0:.2f} mm, lowest "
        f"{lowest * 1000.0:.2f} mm, knee {knee_min:.0f}-{knee_max:.0f} deg, pelvis sway "
        f"{(max(xs) - min(xs)) * 100.0:.1f} cm / bob {(max(zs) - min(zs)) * 1000.0:.1f} mm, head "
        f"{step * FPS:.0f} deg/s max, loop {seam:.4f} {'OK' if ok else 'CHECK'}")
    if raise_on_error and not ok:
        raise RuntimeError(f"standing take validation failed for {name}")
    return dict(drift=drift, lowest=lowest, knee=(knee_min, knee_max), loop=seam, head_step=step,
                sway=max(xs) - min(xs), bob=max(zs) - min(zs), ok=ok)


# bpy is imported lazily only in validate so the gait maths can be unit-tested outside Blender.
try:  # pragma: no cover - Blender only
    import bpy  # noqa: F401
except Exception:  # noqa: BLE001
    bpy = None
