"""Simulation : une balle au centre de dizaines d'anneaux qui tournent.

Tous les anneaux tournent à la même vitesse. La position de l'ouverture de
chaque anneau est calculée à partir d'un « calendrier » voulu : la balle
traverse les anneaux par rafales (2 à 5 d'un coup), attend, repart… puis
franchit d'une traite les derniers anneaux, alignés, au moment du drop.

La physique reste réelle (pymunk) : on mesure ensuite l'instant exact où la
cascade finale démarre et on accélère/ralentit très légèrement la lecture
pour qu'il tombe pile sur le drop.
"""
import math
import random
from dataclasses import dataclass, field

import pymunk

N_RINGS = 36
FINAL_RINGS = 12            # anneaux alignés franchis d'une traite au drop
R_MIN, R_MAX = 58.0, 470.0
GAP_PX = 30.0               # largeur de l'ouverture (en pixels d'arc)
RING_HALF = 1.6             # demi-épaisseur physique d'un anneau
BALL_R = 3.6
OMEGA = 0.75                # vitesse de rotation (rad/s), un tour ≈ 8,4 s
GRAVITY = 1500.0
SIM_HZ = 240
BOTTOM = math.pi / 2        # « en bas » dans le repère écran (y vers le bas)
CASCADE_STEP = 0.16         # délai entre deux anneaux d'une même rafale (s)
FINAL_STEP = 0.14           # délai entre deux anneaux de la cascade finale (s)


def radius(k: int) -> float:
    return R_MIN + (R_MAX - R_MIN) * k / (N_RINGS - 1)


@dataclass
class Layout:
    phases: list[float]           # angle de l'ouverture de chaque anneau à t = 0
    gaps: list[float]             # largeur angulaire de chaque ouverture
    planned: list[float]          # instants de passage prévus


@dataclass
class Run:
    times: list[float] = field(default_factory=list)      # instant de chaque image (temps simulé)
    ball: list[tuple] = field(default_factory=list)       # position de la balle par image
    passes: list[float] = field(default_factory=list)     # instant de passage de chaque anneau
    escape: float | None = None
    cascade: float | None = None                          # début de la cascade finale


def plan(target: float, rng: random.Random) -> Layout:
    """Calendrier de passage : rafales + attentes, cascade finale à `target` secondes."""
    pre = N_RINGS - FINAL_RINGS
    sizes = []
    left = pre
    while left > 0:
        g = min(left, rng.randint(2, 5))
        sizes.append(g)
        left -= g
    period = 2 * math.pi / OMEGA
    cascades = sum((g - 1) * CASCADE_STEP for g in sizes)
    stall_total = target - cascades
    weights = [rng.uniform(0.6, 1.4) for _ in sizes]
    waits = [w / sum(weights) * stall_total for w in weights]
    waits = [min(period * 0.92, max(0.9, w)) for w in waits]
    times, t = [], 0.0
    for g, w in zip(sizes, waits):
        t += w
        for j in range(g):
            times.append(t + j * CASCADE_STEP)
        t = times[-1]
    shift = target - (times[-1] + FINAL_STEP * 3)       # recale pour viser le drop
    times = [x + shift * (i + 1) / len(times) for i, x in enumerate(times)]
    start = target
    times += [start + i * FINAL_STEP for i in range(FINAL_RINGS)]
    phases, gaps = [], []
    for k, tk in enumerate(times):
        gaps.append(GAP_PX / radius(k))
        phases.append((BOTTOM - OMEGA * tk) % (2 * math.pi))
    return Layout(phases, gaps, times)


def _ring_body(space, k, layout, t):
    body = pymunk.Body(body_type=pymunk.Body.KINEMATIC)
    body.angle = layout.phases[k] + OMEGA * t
    body.angular_velocity = OMEGA
    r, gap = radius(k), layout.gaps[k]
    steps = max(24, int(r / 9))
    arc = 2 * math.pi - gap
    pts = [(r * math.cos(gap / 2 + arc * i / steps), r * math.sin(gap / 2 + arc * i / steps))
           for i in range(steps + 1)]
    segs = [pymunk.Segment(body, a, b, RING_HALF) for a, b in zip(pts, pts[1:])]
    for s in segs:
        s.elasticity, s.friction = 0.35, 0.25
    space.add(body, *segs)
    return body, segs


def simulate(layout: Layout, seed: int, fps: int = 30, tail: float = 1.5, max_t: float = 90.0) -> Run:
    """Simule la partie ; seuls les 3 anneaux autour de la balle sont dans le moteur physique."""
    rng = random.Random(seed)
    space = pymunk.Space()
    space.gravity = (0, GRAVITY)
    ball = pymunk.Body(1, pymunk.moment_for_circle(1, 0, BALL_R))
    ball.position = (rng.uniform(-8, 8), -10)
    ball.velocity = (rng.uniform(-60, 60), 0)
    shape = pymunk.Circle(ball, BALL_R)
    shape.elasticity, shape.friction = 0.35, 0.3
    space.add(ball, shape)

    active = {}
    run = Run()
    level, t, dt = 0, 0.0, 1 / SIM_HZ
    steps_per_frame = SIM_HZ // fps

    def sync_rings():
        for k in range(level, min(N_RINGS, level + 3)):
            if k not in active:
                active[k] = _ring_body(space, k, layout, t)

    sync_rings()
    frame = 0
    while t < max_t:
        for _ in range(steps_per_frame):
            space.step(dt)
            t += dt
            d = math.hypot(ball.position.x, ball.position.y)
            while level < N_RINGS and d > radius(level) + BALL_R + RING_HALF:
                body, segs = active.pop(level)
                space.remove(body, *segs)
                run.passes.append(t)
                if level == N_RINGS - FINAL_RINGS:
                    run.cascade = t
                level += 1
                if level == N_RINGS:
                    run.escape = t
                sync_rings()
        run.times.append(t)
        run.ball.append((ball.position.x, ball.position.y))
        frame += 1
        if run.escape is not None and t > run.escape + tail:
            break
    return run
