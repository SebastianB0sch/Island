"""
Biomechanical walk / run / idle cycles for the anime cast skeleton (skeleton.py).

The walk and run takes are *not* retargeted from a source clip: every frame is solved from a
gait model, so the foot plants exactly on the ground while the body travels at the authored
speed, and the rest of the body follows the mechanics of human locomotion:

  * stance feet follow a contact path that moves backwards at the locomotion speed
    (heel strike -> foot flat -> heel off -> toe off), with the shoe rolling about the heel
    and then the ball and the toe joint staying flat on the ground;
  * two-bone leg IK from the moving hip to the ankle target, so the knees bend naturally and
    never hyper-extend; the pelvis height is the highest one that still lets the stance leg
    reach the ground (a natural pelvis bob, lowest at double support, highest at mid stance),
  * pelvis yaw / list / sway, counter-rotating shoulders and spine, forward lean, stabilised
    head, opposing arm swing with elbow flexion and relaxed wrists;
  * running gets a real flight phase, level midfoot contact, spring-like stance compression,
    smooth reach-aware release / landing transitions, early heel recovery and a stronger forward
    lean; walking keeps double support with the foot flat under the body.

All cycles are periodic (frame 0 and frame N are identical) and measured with the same contact
test the runtime uses. `validate` reports the measured ground speed, foot penetration, contact
quality, knee range and loop error; build.py bakes the takes and logs the result.
"""

import math
from dataclasses import dataclass, field

from mathutils import Euler, Matrix, Vector

from . import skeleton as S

FPS = 30


def _smooth(t):
    t = min(1.0, max(0.0, t))
    return t * t * (3.0 - 2.0 * t)


def _lerp(a, b, t):
    return a + (b - a) * t


def _lerp_vec(a, b, t):
    return Vector(a) + (Vector(b) - Vector(a)) * t


def _hermite(a, b, m0, m1, t):
    """Cubic Hermite interpolation with endpoint derivatives per unit ``t``."""
    t2, t3 = t * t, t * t * t
    return ((2.0 * t3 - 3.0 * t2 + 1.0) * a + (t3 - 2.0 * t2 + t) * m0
            + (-2.0 * t3 + 3.0 * t2) * b + (t3 - t2) * m1)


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
    contact_y: float           # contact point Y at heel strike (m; the character faces -Y)
    heel_angle: float          # toe-up angle at heel strike
    heel_flat: float           # phase fraction where the foot becomes flat
    heel_off: float            # phase fraction where the heel starts to rise
    push_angle: float          # toe-down angle at toe-off
    swing_lift: float          # extra ankle height mid-swing
    swing_toe: float           # extra toe-up during swing
    lean: float                # forward lean (deg)
    pelvis_yaw: float
    pelvis_roll: float
    shoulder_yaw: float
    trunk_roll: float
    sway: float                # lateral pelvis shift
    knee_margin: float         # minimum knee flex (shortens the leg)
    toe_out: float
    profile: tuple = field(default_factory=tuple)

    @property
    def stride(self):
        return self.speed * self.cycle

    @property
    def step(self):
        return self.stride * 0.5

    @property
    def frames(self):
        return int(round(self.cycle * FPS))

    @property
    def cadence(self):
        """Steps per minute."""
        return 120.0 / self.cycle if self.cycle > 0 else 0.0


# Authored at human scale (1.7 m cast, 0.79 m hip-to-ankle leg) from gait-lab norms, so the legs
# never cycle faster than the body travels:
#   * walk 1.50 m/s: 120 steps/min (1.00 s cycle), 0.75 m steps, 60 % stance, ~4 cm pelvis bob,
#     heel rise at 30 % of the cycle, ~60 deg peak knee flexion in swing;
#   * run 4.20 m/s: ~171 steps/min (0.70 s cycle), 1.47 m steps, ~0.20 s ground contact (28 %
#     duty) and a real flight phase, ~7 cm vertical oscillation, midfoot strike under the knee.
# The runtime (DAAvatarAnimInstance) lowers step rate and step length together below the walk
# speed and raises the cadence smoothly between walk and run, so these are the two anchors of a
# human cadence curve rather than speeds the clips get time-stretched to.
WALK = Gait(
    name="Walk", speed=1.50, cycle=30.0 / FPS, duty=0.60, contact_y=-0.300,
    heel_angle=17.0, heel_flat=0.10, heel_off=0.30, push_angle=44.0,
    swing_lift=0.060, swing_toe=12.0,
    lean=2.0, pelvis_yaw=4.5, pelvis_roll=3.5, shoulder_yaw=6.0, trunk_roll=1.4,
    sway=0.020, knee_margin=0.010, toe_out=6.0,
    profile=(0.902, 0.022),
)

RUN = Gait(
    # Level midfoot contact under the knee, rather than a walking-style heel-first landing.
    name="Run", speed=4.20, cycle=21.0 / FPS, duty=0.28, contact_y=-0.240,
    heel_angle=0.0, heel_flat=0.0, heel_off=0.13, push_angle=60.0,
    swing_lift=0.300, swing_toe=6.0,
    lean=9.0, pelvis_yaw=9.0, pelvis_roll=4.5, shoulder_yaw=12.0, trunk_roll=2.0,
    sway=0.010, knee_margin=0.048, toe_out=3.0,
    profile=(0.872, 0.034),
)

# Human gait-lab ranges the validator enforces on every baked locomotion take (steps/min and
# step length relative to the 0.79 m leg). A cycle outside them reads as shuffling or as legs
# spinning faster than the body moves, even when the planted foot does not slide.
CADENCE_RANGE = {"Walk": (105.0, 130.0), "Run": (150.0, 185.0)}
STEP_RANGE = {"Walk": (0.80, 1.05), "Run": (1.60, 2.10)}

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
        # Hand targets follow the legs' scale only as far as the arms can: on a long-legged rig they would
        # pull the elbows straight (0.4556: the arm length the targets were authored for, at scale 1).
        self.arm_scale = min(self.height_scale, (self.upperarm + self.lowerarm) / 0.4556)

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
def _stance_foot(rig, gait, p, side):
    """Ankle / foot / ball pitch for a foot at stance phase ``p``."""
    fx = rig.foot_x[side]
    heel_off_v = Vector((0.0, rig.heel_back, -rig.ankle_z))
    ball_off_v = Vector((rig.ball_offset.x, rig.ball_offset.y, rig.ball_offset.z))
    # Contact point (heel during heel roll, then the sole reference, then the ball).
    # The character faces -Y, so a planted foot travels +Y (backwards) at the ground speed.
    h = gait.contact_y + gait.stride * p
    if p <= gait.heel_flat:
        th = -gait.heel_angle * (1.0 - _smooth(p / max(gait.heel_flat, 1e-6)))
        heel = Vector((fx, h, 0.0))
        ankle = heel - _rx(th, heel_off_v)
        return ankle, th, th
    if p <= gait.heel_off:
        ankle = Vector((fx, h - rig.heel_back, rig.ankle_z))
        return ankle, 0.0, 0.0
    t = (p - gait.heel_off) / max(gait.duty - gait.heel_off, 1e-6)
    th = gait.push_angle * _smooth(t)
    ball = Vector((fx + ball_off_v.x, h - rig.heel_back + ball_off_v.y, rig.ball_z))
    ankle = ball - _rx(th, ball_off_v)
    return ankle, th, 0.0


def _foot(rig, gait, phase, side):
    """Return (ankle target, foot pitch, ball pitch, in_stance) for one leg.

    The contact point travels backwards at the authored speed during stance; the ankle is
    placed above it so the heel, sole or ball is exactly on the ground. The shoe dimensions
    come from the target rig, so the same gait plants on imported models and on the cast
    skeleton.
    """
    lp = (phase + (0.0 if side == "l" else 0.5)) % 1.0
    if lp < gait.duty:
        ankle, pitch, ball = _stance_foot(rig, gait, lp, side)
        return ankle, pitch, ball, True

    # Swing: start at toe-off, end at the next heel strike.
    a0, p0, _ = _stance_foot(rig, gait, gait.duty, side)
    a1, p1, _ = _stance_foot(rig, gait, 0.0, side)
    t = (lp - gait.duty) / max(1.0 - gait.duty, 1e-6)
    if gait.name == "Run":
        # Carry some contact momentum through toe-off and touchdown. A plain smoothstep stops the
        # foot at both ends, so the planted foot then starts moving abruptly. A full-speed Hermite
        # curve overshoots this rig's reachable space; a quarter of that velocity reads smoothly
        # while the stance itself still matches the authored ground speed exactly.
        swing_time = 1.0 - gait.duty
        contact_velocity = gait.stride * swing_time
        ankle = _lerp_vec(a0, a1, t)
        ankle.y = _hermite(a0.y, a1.y, 0.25 * contact_velocity, 0.25 * contact_velocity, t)

        # Recover the heel early, then extend the knee for a controlled landing. The cubic rise is
        # fast but finite (unlike t ** 0.72), meets the cosine descent at a tangent apex, and keeps
        # useful clearance until the final approach to the ground.
        recovery = 0.36
        if t <= recovery:
            # Fast initial heel recovery (finite velocity, unlike t ** 0.72), easing into the apex.
            lift = 1.0 - (1.0 - t / recovery) ** 3
        else:
            descent = (t - recovery) / (1.0 - recovery)
            lift = math.cos(0.5 * math.pi * descent)
        ankle.z += gait.swing_lift * lift

        # Dorsiflex promptly after toe-off for clearance, then prepare a level midfoot contact.
        clearance = _smooth(min(1.0, t / 0.22))
        if t < 0.50:
            pitch = _lerp(p0, -gait.swing_toe, clearance)
        else:
            pitch = _lerp(-gait.swing_toe, p1, _smooth((t - 0.50) / 0.50))
    else:
        # Walking keeps its softer heel-to-toe swing.
        e = _smooth(t)
        ankle = _lerp_vec(a0, a1, e)
        tl = t ** 0.72
        ankle.z += gait.swing_lift * math.sin(math.pi * tl) ** 1.1
        pitch = _lerp(p0, p1, e) - gait.swing_toe * math.sin(math.pi * min(1.0, t * 1.15))
    ball = pitch * _smooth(min(1.0, t / 0.16))
    return ankle, pitch, ball, False


def _pelvis_base(gait, phase):
    """Desired pelvis height (canonical skeleton): (mean, amplitude) twice per cycle.

    Walking vaults over a stiff stance leg, so the pelvis is lowest in the middle of double
    support and highest at mid stance. Running is a spring: lowest at mid stance (compression)
    and highest in the middle of the flight phase.
    """
    if gait.name == "Idle" or not gait.profile:
        return 0.92
    mean, amp = gait.profile
    if gait.name == "Run":
        low = gait.duty * 0.5
    else:
        low = max(0.0, gait.duty - 0.5) * 0.5
    return mean - amp * math.cos(4.0 * math.pi * (phase - low))


def _wrist_target(rig, gait, phase, side, shoulder, idle=False):
    s = 1.0 if side == "l" else -1.0
    # The arms are pendulums driven by the trunk: they swing in opposition to the legs but
    # reach their extremes slightly after the opposite heel strike.
    c = math.cos(2.0 * math.pi * (phase - 0.04))
    hs = rig.arm_scale
    if idle or gait.name == "Idle":
        y = 0.010 * math.sin(2.0 * math.pi * phase + (0.6 if s > 0 else 1.7))
        z = shoulder.z - 0.455 * hs
        x = shoulder.x + s * 0.050 * hs
    elif gait.name == "Run":
        # Hands travel from beside the hip to just ahead of the chest. Keeping roughly
        # 80-105 degrees of elbow flexion through the swing avoids both straight pendulum arms
        # and the exaggerated hands-to-shoulders pump of a sprint cycle. The target follows the
        # shoulder, so trunk lean and counter-rotation carry the whole arm naturally.
        fwd = -s * c
        drive = 0.5 + 0.5 * fwd
        y = shoulder.y + (s * 0.190 * c - 0.120 * drive) * hs
        z = shoulder.z - (0.300 - 0.180 * drive) * hs
        x = shoulder.x + s * (0.045 - 0.075 * drive) * hs
        target = Vector((x, y, z))
        reach = target - shoulder
        # As the hand passes the torso the three targets nearly coincide; without a minimum
        # reach the IK folds the elbow to ~130 degrees. Keep it around a natural running angle.
        if reach.length < 0.300 * hs:
            target = shoulder + reach.normalized() * (0.300 * hs)
        return target
    else:
        # Forward swing is larger than the backward swing and bends the elbow more.
        fwd = max(0.0, -s * c)
        y = s * 0.165 * c - 0.030
        z = shoulder.z - (0.455 - 0.045 * fwd) * hs
        x = shoulder.x + s * (0.060 - 0.020 * fwd) * hs
    return Vector((x, y, z))


def _hand_dir(fore, wrist_deg=10.0):
    down = Vector((0.0, 0.0, -1.0)) - fore * fore.dot(Vector((0.0, 0.0, -1.0)))
    if down.length < 1e-4:
        down = Vector((0.0, -1.0, 0.0))
    down.normalize()
    a = math.radians(wrist_deg)
    return (fore * math.cos(a) + down * math.sin(a)).normalized()


def _upper_body(gait, phase):
    """Absolute world-space Euler offsets (deg) for pelvis, spine, neck and head."""
    c = math.cos(2.0 * math.pi * phase)
    s = math.sin(2.0 * math.pi * phase)
    yaw_p = -gait.pelvis_yaw * c
    yaw_s = gait.shoulder_yaw * c
    roll_p = -gait.pelvis_roll * s
    roll_s = gait.trunk_roll * s
    lean = gait.lean
    neck = (lean * 0.28, roll_s * 0.2, yaw_s * 0.55)
    head = (-lean * 0.18 + 0.4 * math.sin(4.0 * math.pi * phase),
            -roll_s * 0.25, yaw_s * 0.10 - 0.8 * math.sin(math.pi * phase))
    if gait.name == "Run":
        # A small twice-per-cycle trunk pulse absorbs each contact without making the head nod.
        lean += 0.35 * math.cos(4.0 * math.pi * (phase - gait.duty * 0.5))
        neck = (lean * 0.22, roll_s * 0.2, yaw_s * 0.45)
        head = (-lean * 0.10 + 0.18 * math.sin(4.0 * math.pi * phase),
                -roll_s * 0.20, yaw_s * 0.05)
    out = {
        "pelvis": (lean * 0.16, roll_p, yaw_p),
        "spine_01": (lean * 0.30, roll_s * 0.45, yaw_s * 0.22),
        "spine_02": (lean * 0.55, roll_s * 0.80, yaw_s * 0.58),
        "spine_03": (lean * 0.92, roll_s, yaw_s),
        "neck_01": neck,
        "head": head,
    }
    return out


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


# Personal stances: how a character stands, on top of the shared idle performance (breath, weight shift, glances).
#   feet: metres each foot stands (outward, back); lean / yaw: trunk; head: (pitch, roll, yaw) added; shift: how much of
#   the weight shift is left; arms: per side (wrist from the shoulder: outward, back, up - in metres on the reference
#   arm -, elbow direction: outward, back, up, hand direction: outward, back, up); hands: (left, right) of hands.HANDS;
#   twist: degrees the palm of a side turns about the arm; meet: the wrists' outward distance
#   counts from the body's centre line instead, so that the hands meet on narrow and wide shoulders alike
_ON_HIP = ((0.045, -0.030, -0.335), (1.0, 0.50, -0.20), (-0.45, -0.75, -0.50))
_ON_SKIRT = ((0.085, -0.020, -0.285), (1.0, 0.55, -0.10), (-0.55, -0.70, -0.45))      # above the flare
_LOOSE = ((0.075, -0.010, -0.450), (0.35, 0.60, -0.70), (0.05, -0.20, -1.0))
_BEHIND = ((0.040, 0.135, -0.405), (0.80, 0.75, -0.30), (-0.85, 0.05, -0.50))
STANCES = {
    "bold": dict(feet=((0.045, -0.015), (0.045, 0.02)), lean=-1.0, head=(-1.5, 2.0, 0.0), shift=0.6,
                 hands=("hip", "relaxed"), arms=dict(l=_ON_HIP, r=_LOOSE)),
    "hip": dict(feet=((0.010, 0.0), (0.030, -0.035)), head=(0.0, -2.5, 3.0), shift=0.35, hands=("relaxed", "hip"),
                arms=dict(r=_ON_SKIRT)),
    "akimbo": dict(feet=((0.035, 0.0), (0.035, 0.0)), lean=-3.0, head=(-3.0, 0.0, 0.0), shift=0.4, hands=("hip", "hip"),
                   arms=dict(l=_ON_HIP, r=_ON_HIP)),
    "behind": dict(feet=((0.012, 0.0), (0.012, 0.0)), lean=-2.0, head=(0.0, 1.5, 0.0), shift=0.4, meet=True, hands=("clasp", "clasp"),
                   arms=dict(l=_BEHIND, r=_BEHIND)),
    "clasp": dict(feet=((-0.006, 0.0), (-0.006, 0.015)), head=(1.0, 3.0, 0.0), shift=0.4, meet=True, hands=("clasp", "clasp"), arms=dict(
        l=((0.040, -0.175, -0.375), (0.90, 0.35, -0.40), (-0.42, -0.25, -0.85)),
        r=((0.036, -0.200, -0.385), (0.90, 0.35, -0.40), (-0.42, -0.25, -0.85)))),
    "shy": dict(feet=((-0.008, 0.0), (-0.008, 0.02)), lean=3.5, head=(5.0, -3.0, 0.0), shift=0.3, meet=True, hands=("clasp", "clasp"), arms=dict(
        l=((0.060, -0.205, -0.290), (0.85, 0.30, -0.55), (-0.85, -0.30, -0.25)),
        r=((0.052, -0.230, -0.300), (0.85, 0.30, -0.55), (-0.85, -0.20, -0.25)))),
    "crossed": dict(twist=dict(l=130.0, r=-125.0), feet=((0.018, 0.0), (0.018, -0.02)), lean=-1.5, yaw=4.0, head=(-2.0, 0.0, -5.0), shift=0.35, hands=("grip", "grip"), arms=dict(
        l=((-0.205, -0.205, -0.190), (0.75, -0.35, -0.75), (-0.95, 0.10, 0.10)),
        r=((-0.195, -0.150, -0.225), (0.75, -0.35, -0.75), (-0.95, 0.20, -0.05)))),
    "pocket": dict(feet=((0.020, -0.02), (0.020, 0.015)), lean=-0.5, head=(-1.0, 1.0, -4.0), shift=0.5, hands=("relaxed", "pocket"), arms=dict(
        r=((0.045, -0.045, -0.400), (0.60, 0.85, -0.20), (-0.02, -0.12, -1.0)), l=_LOOSE)),
    "ready": dict(feet=((0.040, -0.045), (0.040, 0.045)), lean=1.0, yaw=7.0, head=(-1.0, 1.0, -7.0), shift=0.25, hands=("runner", "fist"), arms=dict(
        l=((0.105, -0.030, -0.420), (0.80, 0.60, -0.50), (0.00, -0.45, -0.90)),
        r=((0.120, -0.090, -0.385), (0.80, 0.60, -0.50), (-0.05, -0.65, -0.75)))),
    "poised": dict(feet=((0.004, 0.0), (0.026, -0.040)), yaw=-5.0, head=(-1.0, 2.5, 6.0), shift=0.3, hands=("relaxed", "hip"),
                   arms=dict(r=((0.100, -0.045, -0.270), (1.0, 0.55, -0.10), (-0.60, -0.70, -0.40)), l=_LOOSE)),
    "easy": dict(twist=dict(r=-60.0), feet=((0.040, 0.0), (0.040, 0.0)), lean=-2.5, head=(1.0, -2.0, 0.0), shift=0.6, hands=("relaxed", "relaxed"), arms=dict(
        r=((-0.080, -0.205, -0.330), (0.90, 0.30, -0.50), (-0.95, -0.05, -0.05)), l=_LOOSE)),
}


def _idle_frame(rig, phase, performance=1.0, breaths=IDLE_BREATHS, stance=None):
    """Relaxed standing at loop phase 0..1: both feet planted, the body alive above them.

    A contrapposto stance (hip over the standing leg, pelvis dropped on the free side, shoulders tilted
    the other way) that slowly changes legs once, breathing in the chest and shoulders with the arms
    riding on it, and the head looking around. performance=0 keeps only the stance and the breathing
    (the Talk take plays its gesture on that, see talk_keys). Every track is periodic in `phase`."""
    a = 2.0 * math.pi * phase
    hs = rig.height_scale
    perf = performance
    st = stance or {}
    w = 1.0 + (_cycle(_IDLE_WEIGHT, phase) - 1.0) * perf * st.get("shift", 1.0)
    look = _cycle(_IDLE_LOOK, phase) * perf
    sigh = _cycle(_IDLE_SIGH, phase) * perf
    nod = _cycle(_IDLE_NOD, phase) * perf
    breath = _breath(a * breaths) * (1.0 + 0.7 * sigh)
    inhale = 0.5 + 0.5 * breath                       # 0 emptied .. 1 full (.. 1.7 on the deep breath)
    # mid-transfer the weight is on both legs: the hips level out and sink a few millimetres
    transfer = 1.0 - w * w
    drift = math.sin(a + 0.4) * perf                  # slow wander so the held stance is never frozen

    sway = (0.014 * w + 0.003 * drift * w) * hs
    roll = -2.4 * w - 0.5 * math.sin(a) * w * perf
    yaw = -2.0 * w + 0.9 * drift + st.get("yaw", 0.0)
    lean = 1.2 - 0.30 * breath + st.get("lean", 0.0)
    pelvis_rot = (lean * 0.16, roll, yaw)
    feet = {side: (Vector((rig.foot_x[side], rig.joint[f"foot_{side}"].y, rig.ankle_z)), 0.0, 0.0, True)
            for side in ("l", "r")}
    for side, s, (out, back) in zip(("l", "r"), (1.0, -1.0), st.get("feet", ())):
        feet[side][0].x += s * out * hs
        feet[side][0].y += back * hs
    # Pelvis height from the legs, not a fixed number: the standing leg is all but straight (a soft, not a
    # locked knee) and the pelvis tilt alone relaxes the free knee - a fixed height left both knees
    # visibly bent on the taller bases. The soft minimum keeps the height smooth while the weight changes
    # legs (when both hips are level and both knees give a little).
    tmp = rig.pelvis((sway, 0.0, 0.0), pelvis_rot)
    reach = rig.leg - 0.0030 * hs
    limit = []
    for side in ("l", "r"):
        hip = rig.hip(tmp, side)
        ankle = feet[side][0]
        horiz2 = (hip.x - ankle.x) ** 2 + (hip.y - ankle.y) ** 2
        limit.append(ankle.z - (hip.z - tmp.translation.z) + math.sqrt(max(0.0, reach * reach - horiz2)))
    half = 0.5 * (limit[0] - limit[1])
    base = 0.5 * (limit[0] + limit[1]) - math.sqrt(half * half + (0.0015 * hs) ** 2)
    base += (0.0010 * breath - 0.0030 * transfer) * hs

    # chest: lifts and opens on the inhale; shoulders counter the hips and follow the look a little
    chest = -0.85 * breath - 0.9 * sigh
    head_yaw = 8.0 * look - 0.25 * yaw + 0.7 * math.sin(a * 2.0 + 2.0) * perf
    head_pitch = -0.10 * lean + 1.6 * nod - 1.2 * sigh + 0.9 * abs(look) + 0.35 * math.sin(a * 2.0 + 1.1) * perf
    head_roll = 0.15 * roll + 1.8 * look
    dp, dr, dy = st.get("head", (0.0, 0.0, 0.0))
    head_pitch, head_roll, head_yaw = head_pitch + dp, head_roll + dr, head_yaw + dy
    shrug = 1.3 * inhale + 1.6 * sigh                 # clavicle lift (deg)
    upper = {
        "pelvis": pelvis_rot,
        "spine_01": (lean * 0.30, -roll * 0.45, -yaw * 0.20),
        "spine_02": (lean * 0.55 + 0.55 * chest, -roll * 0.80, -yaw * 0.55 + 0.6 * look),
        "spine_03": (lean * 0.92 + chest, -roll, -yaw * 0.85 + 1.6 * look),
        "neck_01": (lean * 0.25 + 0.35 * chest + 0.45 * head_pitch, -roll * 0.15 + 0.5 * head_roll,
                    -yaw * 0.4 + 0.45 * head_yaw),
        "head": (head_pitch, head_roll, head_yaw),
        # about the forward axis: the left shoulder rises with a negative roll, the right with a positive
        "clavicle_l": (0.0, -shrug, 0.0),
        "clavicle_r": (0.0, shrug, 0.0),
    }
    arms = {}
    upper_world = rig.upper_world(rig.pelvis((sway, 0.0, base - rig.joint["pelvis"].z), pelvis_rot), upper)
    for side, s in (("l", 1.0), ("r", -1.0)):
        shoulder = rig.shoulder(upper_world, side)
        on = max(0.0, w * s)                          # this side carries the weight: its hip juts out
        # hanging arms: carried by the shoulders (so they rise and fall with the breath), a loose
        # pendulum fore and aft that lags the weight shift, and clear of the standing hip
        swing = (0.010 * math.sin(a + (0.6 if s > 0 else 1.7))
                 + 0.006 * math.sin(a * 2.0 + (2.1 if s > 0 else 0.3))) * perf
        rel = Vector((s * (0.050 + 0.010 * on + 0.004 * inhale) * rig.arm_scale,
                      (swing - 0.012 * s * transfer * perf) * hs - shoulder.y,
                      -(0.455 - 0.004 * sigh) * rig.arm_scale))
        arms[side] = (tuple(rel), (s * 0.10, 0.22, -1.0), 10.0 + 2.0 * math.sin(a * 2.0 + s) * perf)
        if side in st.get("arms", ()):
            (x, y, z), bend, _ = st["arms"][side]
            if st.get("meet"):
                x -= abs(shoulder.x - sway) / rig.arm_scale
            arms[side] = (tuple(Vector((s * x, y, z + 0.0025 * inhale)) * rig.arm_scale), (s * bend[0], bend[1], bend[2]), 10.0)
    key, info = _assemble(rig, IDLE, phase, sway, base, pelvis_rot, feet, upper, idle=True, arms=arms)
    for side, s in (("l", 1.0), ("r", -1.0)):
        if side in st.get("arms", ()):
            h = st["arms"][side][2]
            key[f"hand_{side}"] = {"seg": tuple(Vector((s * h[0], h[1], h[2])).normalized()), "rest": tuple(rig.seg[f"lowerarm_{side}"])}
            twist = st.get("twist", {}).get(side, 0.0)
            if twist:                             # the palm turns with the whole arm, as radius and shoulder do it
                for bone, share in (("upperarm", 0.30), ("lowerarm", 0.70), ("hand", 1.0)):
                    k = key[f"{bone}_{side}"]
                    k["roll"] = k.get("roll", 0.0) + s * twist * share
    return key, info


def _frame(rig, gait, phase, idle=False):
    """Solve all bone targets for one phase. Returns (key dict, metrics)."""
    if idle:
        return _idle_frame(rig, phase)

    base = _pelvis_base(gait, phase) * rig.height_scale
    sway = gait.sway * math.sin(2.0 * math.pi * phase) * rig.height_scale
    upper = _upper_body(gait, phase)
    pelvis_rot = upper["pelvis"]
    feet = {side: _foot(rig, gait, phase, side) for side in ("l", "r")}

    # The pelvis must be low enough for every stance foot. Compute each hip position with a
    # pelvis at z=0; the rotation does not change when the pelvis slides vertically. During run,
    # short release / anticipation windows also use the departing / arriving contact target. This
    # removes the height pop at the flight boundary and prepares the landing leg without locking it.
    tmp = rig.pelvis((sway, 0.0, 0.0), pelvis_rot)
    constraints = []
    for side, (ankle, pitch, ball, stance) in feet.items():
        lp = (phase + (0.0 if side == "l" else 0.5)) % 1.0
        if stance:
            constraints.append((side, ankle, lp, 1.0))
        elif gait.name == "Run":
            t = (lp - gait.duty) / (1.0 - gait.duty)
            transition = 0.16
            if t < transition:
                contact, _, _ = _stance_foot(rig, gait, gait.duty, side)
                constraints.append((side, contact, gait.duty, 1.0 - _smooth(t / transition)))
            elif t > 1.0 - transition:
                contact, _, _ = _stance_foot(rig, gait, 0.0, side)
                constraints.append((side, contact, 0.0, _smooth((t - 1.0 + transition) / transition)))
    for side, ankle, lp, weight in constraints:
        hip = rig.hip(tmp, side)
        dz = hip.z - tmp.translation.z
        horiz2 = (hip.x - ankle.x) ** 2 + (hip.y - ankle.y) ** 2
        # Knee flexion under load: smallest at contact, largest at mid stance (each leg's own phase).
        load = math.sin(math.pi * min(1.0, lp / max(gait.duty, 1e-6)))
        reach = rig.leg - max(0.0, gait.knee_margin * (0.4 + 0.6 * load))
        if horiz2 >= reach * reach:
            horiz2 = (reach * 0.995) ** 2
        limit = ankle.z - dz + math.sqrt(max(0.0, reach * reach - horiz2)) - 0.002
        constrained = min(base, limit)
        base = _lerp(base, constrained, weight)
    if base < S.PELVIS - 0.22:
        base = S.PELVIS - 0.22

    return _assemble(rig, gait, phase, sway, base, pelvis_rot, feet, upper)


def _assemble(rig, gait, phase, pelvis_x, pelvis_z, pelvis_rot, feet, upper, idle=False, arms=None, pelvis_y=0.0):
    """Solve legs (two-bone IK to the ankle targets) and arms for one frame.

    arms: optional {side: (wrist target, elbow bend direction, wrist flex deg)} overriding the
    locomotion arm swing (authored stances such as the duel pose use it)."""
    offset = pelvis_z - rig.joint["pelvis"].z
    pelvis_world = rig.pelvis((pelvis_x, pelvis_y, offset), pelvis_rot)
    key = {"_pelvis_offset": (pelvis_x, pelvis_y, offset)}
    for bname, rot in upper.items():
        if not bname.startswith("clavicle_"):
            key[bname] = rot
    clamped = 0
    for side in ("l", "r"):
        ankle, pitch, ball, stance = feet[side]
        hip = rig.hip(pelvis_world, side)
        thigh, calf, was_clamped = rig.pose_leg(side, hip, ankle)
        clamped += int(was_clamped)
        key[f"thigh_{side}"] = {"seg": tuple(thigh), "rest": tuple(rig.seg[f"thigh_{side}"])}
        key[f"calf_{side}"] = {"seg": tuple(calf), "rest": tuple(rig.seg[f"calf_{side}"])}
        key[f"foot_{side}"] = (pitch, 0.0, (1 if side == "l" else -1) * gait.toe_out)
        key[f"ball_{side}"] = (ball, 0.0, (1 if side == "l" else -1) * gait.toe_out)

    upper_world = rig.upper_world(pelvis_world, upper)
    for side, s in (("l", 1.0), ("r", -1.0)):
        clav = f"clavicle_{side}"
        if clav in upper:
            # pose_action offsets are absolute (world, on top of the rest pose): chest rotation x shrug
            q = upper_world[clav].to_quaternion() @ rig.rest_q[clav].inverted()
            key[clav] = tuple(math.degrees(v) for v in q.to_euler("XYZ"))
        shoulder = rig.shoulder(upper_world, side)
        if arms and side in arms:
            rel, bend_dir, wrist_deg = arms[side]
            wrist = shoulder + Vector(rel)
        else:
            wrist = _wrist_target(rig, gait, phase, side, shoulder, idle)
            if gait.name == "Run":
                bend_dir = (s * 0.08, 0.55, -0.83)
                wrist_deg = 32.0
            else:
                bend_dir = (s * 0.14, 0.42, -1.0) if gait.name != "Idle" else (s * 0.10, 0.22, -1.0)
                wrist_deg = 10.0
        up_dir, fore_dir = rig.pose_arm(side, shoulder, wrist, bend_dir)
        h = _hand_dir(fore_dir, wrist_deg)
        key[f"upperarm_{side}"] = {"seg": tuple(up_dir), "rest": tuple(rig.seg[f"upperarm_{side}"])}
        key[f"lowerarm_{side}"] = {"seg": tuple(fore_dir), "rest": tuple(rig.seg[f"lowerarm_{side}"])}
        key[f"hand_{side}"] = {"seg": tuple(h), "rest": tuple(rig.seg[f"lowerarm_{side}"])}
    return key, {"clamped": clamped, "pelvis_z": pelvis_z, "feet": feet}


def _keys(rig, gait, idle=False):
    if not isinstance(rig, Rig):
        rig = Rig(rig)
    n = int(round(IDLE_PERIOD * FPS)) if idle else gait.frames
    out = []
    for i in range(n + 1):
        phase = (i / n) % 1.0
        key, _ = _frame(rig, gait, phase, idle=idle)
        out.append((i, key))
    return out


# IDLE is a Gait instance used by _frame; its profile is not used but the fields keep the
# assemble helpers simple.
IDLE = Gait(
    name="Idle", speed=0.0, cycle=IDLE_PERIOD, duty=1.0, contact_y=0.0,
    heel_angle=0.0, heel_flat=0.0, heel_off=0.0, push_angle=0.0,
    swing_lift=0.0, swing_toe=0.0,
    lean=1.2, pelvis_yaw=0.0, pelvis_roll=0.0, shoulder_yaw=0.0, trunk_roll=0.0,
    sway=0.0, knee_margin=0.012, toe_out=5.0,
)


def walk_keys(rig=None):
    return _keys(rig, WALK)


def run_keys(rig=None):
    return _keys(rig, RUN)


def idle_keys(rig=None, stance=None):
    """The idle loop, standing the shared way or in one of the personal STANCES."""
    if stance is None:
        return _keys(rig, IDLE, idle=True)
    if not isinstance(rig, Rig):
        rig = Rig(rig)
    n = int(round(IDLE_PERIOD * FPS))
    return [(i, _idle_frame(rig, (i / n) % 1.0, stance=STANCES[stance])[0]) for i in range(n + 1)]


TALK_PERIOD = 2.4


def talk_keys(rig=None):
    """Conversation: the idle stance with the right hand raised palm-up, explaining in small beats, and the head
    nodding along (played over the idle at partial weight while a character speaks)."""
    if not isinstance(rig, Rig):
        rig = Rig(rig)
    n = int(round(TALK_PERIOD * FPS))
    out = []
    for i in range(n + 1):
        phase = (i / n) % 1.0
        # the stance and one breath per loop, without the idle's weight shift and glances: the take is
        # blended over the idle, and its own loop has to close (frame 0 == frame n)
        key, _ = _idle_frame(rig, phase, performance=0.0, breaths=1)
        a = 2.0 * math.pi * phase
        beat = 0.5 + 0.5 * math.sin(a * 2.0)           # two beats per loop
        lift = 0.75 + 0.25 * math.sin(a)
        up = Vector((-0.22, -0.30 - 0.12 * lift, -0.92)).normalized()
        fore = Vector((-0.10, -0.92, 0.10 + 0.22 * beat)).normalized()
        hand = Vector((-0.05, -0.85, 0.25 + 0.2 * beat)).normalized()
        key["upperarm_r"] = {"seg": tuple(up), "rest": tuple(rig.seg["upperarm_r"])}
        key["lowerarm_r"] = {"seg": tuple(fore), "rest": tuple(rig.seg["lowerarm_r"])}
        key["hand_r"] = {"seg": tuple(hand), "rest": tuple(rig.seg["lowerarm_r"]), "roll": 70.0}
        hx, hy, hz = key.get("head", (0.0, 0.0, 0.0))
        key["head"] = (hx + 4.0 * math.sin(a * 2.0 + 0.5), hy + 2.0 * math.sin(a), hz - 3.0)
        out.append((i, key))
    return out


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
    """Check foot planting, penetration, loop closure and knee range of a baked gait take."""
    from . import retarget as RT
    scene = bpy.context.scene
    rig = Rig(arm)
    RT._assign(arm, action)
    f0, f1 = (int(round(v)) for v in action.frame_range)
    rest = {b.name: b.matrix_local.copy() for b in arm.data.bones}
    ys, zs = {"l": [], "r": []}, []
    knee_min, knee_max = 180.0, 0.0
    elbow_min, elbow_max = 180.0, 0.0
    pelvis_z = []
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
            ua = arm.pose.bones[f"lowerarm_{side}"].head - arm.pose.bones[f"upperarm_{side}"].head
            fa = arm.pose.bones[f"hand_{side}"].head - arm.pose.bones[f"lowerarm_{side}"].head
            elbow_min = min(elbow_min, math.degrees(ua.angle(fa)))
            elbow_max = max(elbow_max, math.degrees(ua.angle(fa)))
        zs.append(min(frame_z))
        pelvis_z.append((arm.matrix_world @ arm.pose.bones["pelvis"].head).z)
    dur = max(1, f1 - f0) / scene.render.fps
    # Ground speed: median backward velocity of the lowest contact point while it is planted.
    speeds = []
    for side in ("l", "r"):
        for i in range(len(ys[side]) - 1):
            z0 = ys[side][i][3]
            z1 = ys[side][i + 1][3]
            if z0 < 0.012 and z1 < 0.012:
                speeds.append(max(ys[side][i + 1][0] - ys[side][i][0],
                                  ys[side][i + 1][1] - ys[side][i][1],
                                  ys[side][i + 1][2] - ys[side][i][2]) * scene.render.fps)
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
    clamped = 0
    if gait.name == "Run":
        # A nearly straight exported knee usually means the IK target was unreachable and had to
        # be clamped; excessive flexion reads as a crouched shuffle rather than a running recovery.
        human = human and 5.0 <= knee_min <= 45.0 and 90.0 <= knee_max <= 145.0
        human = human and 75.0 <= elbow_min <= 100.0 and elbow_max <= 120.0
        for i in range(512):
            clamped += _frame(rig, gait, i / 512.0)[1]["clamped"]
        human = human and clamped == 0
    # Frames with a foot on the ground: two stances per cycle, so about 2 x duty (all of them while
    # walking with double support), less a frame or two of rounding.
    expected_contact = min(100.0, 200.0 * gait.duty)
    ok = (penetration > -9.0 and contact > expected_contact - 8.0 and
          measured > gait.speed * 0.95 and measured < gait.speed * 1.05 and loop < 0.002 and human)
    log(f"  gait {gait.name:4s}: {gait.frames} frames, {cadence:.0f} steps/min, step {gait.step:.2f} m "
        f"({step_rel:.2f} leg), authored {gait.speed:.2f} m/s, "
        f"measured {measured:.2f} m/s, contact {contact:.0f}%, lowest {penetration:.1f} mm, "
        f"knee {knee_min:.0f}-{knee_max:.0f} deg, elbow {elbow_min:.0f}-{elbow_max:.0f} deg, "
        f"pelvis {(min(pelvis_z)):.3f}-{max(pelvis_z):.3f} m, loop {loop:.4f} {'OK' if ok else 'CHECK'}")
    if raise_on_error and not ok:
        raise RuntimeError(f"gait validation failed for {gait.name}")
    return dict(speed=measured, contact=contact, penetration=penetration, loop=loop, cadence=cadence,
                step=gait.step, knee=(knee_min, knee_max), elbow=(elbow_min, elbow_max),
                pelvis=(min(pelvis_z), max(pelvis_z)), clamped=clamped, ok=ok)


def _angle_deg(q0, q1):
    """Angle between two orientations (q and -q are the same orientation)."""
    a = q0.rotation_difference(q1).angle
    return math.degrees(min(a, 2.0 * math.pi - a))


def validate_standing(arm, action, name="Idle", log=print, raise_on_error=True, loop=True):
    """Check a standing take (Idle / Talk): both shoes stay where they are planted, nothing sinks into
    the ground, the legs are never over-stretched and the loop closes on every bone."""
    from . import retarget as RT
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
    # head speed limit: a look around, never a snap (deg per frame at 30 fps)
    ok = drift < 0.002 and lowest > -0.002 and knee_min > 1.0 and step < 1.5 and (seam < 0.002 or not loop)
    log(f"  stand {name:4s}: {f1 - f0} frames, planted shoes move {drift * 1000.0:.2f} mm, lowest "
        f"{lowest * 1000.0:.2f} mm, knee {knee_min:.0f}-{knee_max:.0f} deg, pelvis sway "
        f"{(max(xs) - min(xs)) * 100.0:.1f} cm / bob {(max(zs) - min(zs)) * 1000.0:.1f} mm, head "
        f"{step * scene.render.fps:.0f} deg/s max, loop {seam:.4f} {'OK' if ok else 'CHECK'}")
    if raise_on_error and not ok:
        raise RuntimeError(f"standing take validation failed for {name}")
    return dict(drift=drift, lowest=lowest, knee=(knee_min, knee_max), loop=seam, head_step=step,
                sway=max(xs) - min(xs), bob=max(zs) - min(zs), ok=ok)


# bpy is imported lazily only in validate so the gait maths can be unit-tested outside Blender.
try:  # pragma: no cover - Blender only
    import bpy  # noqa: F401
except Exception:  # noqa: BLE001
    bpy = None
