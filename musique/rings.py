"""Physique du jeu : des balles rebondissent (gravité) dans un cercle percé d'une ouverture.

Autour du cercle, des centaines d'anneaux très fins. Quand une balle passe
l'ouverture, l'anneau casse, tout le champ se resserre d'un cran et l'anneau
suivant devient la nouvelle paroi. Le compteur au centre = anneaux restants.

Les balles ont une vraie physique (gravité, rebonds, chocs entre balles) ;
seule la forme des anneaux (taille et décalage des ouvertures) est choisie
pour rythmer la partie : pauses avant le drop, cascade continue juste avant.
Le nombre d'anneaux est celui que les balles cassent jusqu'au drop : le
compteur tombe donc à 0 exactement au moment du drop.
"""
import math
import random
from dataclasses import dataclass, field

R0 = 250.0             # rayon de la paroi (cercle blanc), fixe à l'écran
SPACING = 4.0          # écart entre deux anneaux (px)
BALL_R = 11.0
N_BALLS = 2
GRAVITY = 1500.0
SIM_HZ = 480
OMEGA = 1.25           # rotation de tous les anneaux (rad/s)
WALL = R0 - BALL_R     # distance max du centre d'une balle

GAP_BUILD = 0.62       # ouverture pendant la montée (rad)
GAP_FINAL = 1.15       # ouverture pendant la cascade finale
CASCADE_S = 2.6        # durée de la cascade continue avant le drop
RING_LOSS = 0.965      # vitesse gardée après avoir cassé un anneau (le choc freine)
JUMP_P = 0.07          # probabilité qu'un anneau décale fortement son ouverture (= pause)


def angdiff(a, b):
    return (a - b + math.pi) % (2 * math.pi) - math.pi


@dataclass
class Game:
    drop: float
    phi: list[float] = field(default_factory=list)     # angle de l'ouverture de chaque anneau à t=0
    gap: list[float] = field(default_factory=list)     # largeur de l'ouverture
    frames: list = field(default_factory=list)          # par image : [(x, y) par balle]
    active: list[int] = field(default_factory=list)     # par image : nb d'anneaux cassés
    escapes: list[tuple[float, int, float]] = field(default_factory=list)  # (t, balle, angle)

    @property
    def total(self) -> int:
        return len(self.escapes)

    def gap_angle(self, k: int, t: float) -> float:
        return self.phi[k] + OMEGA * t


def _new_ring(game: Game, t: float, rng: random.Random, state: dict, theta: float | None = None):
    prev = game.phi[-1] if game.phi else None
    final = t >= game.drop - CASCADE_S
    if prev is None:
        # premier anneau : ouverture qui arrive en bas vers 1 s (les balles y tombent)
        game.phi.append(math.pi / 2 - OMEGA * 1.0)
        game.gap.append(GAP_BUILD)
        return
    if final and theta is not None:
        # cascade : l'ouverture suivante se place sous la balle qui vient de passer
        game.phi.append(theta - OMEGA * t + rng.gauss(0, 0.06))
        game.gap.append(GAP_FINAL)
        return
    if final:
        twist = rng.gauss(0, 0.02)
    elif rng.random() < JUMP_P:
        twist = rng.choice((-1, 1)) * rng.uniform(1.2, math.pi)
        state["drift"] = rng.uniform(-0.012, 0.012)
    else:
        twist = state["drift"] + rng.gauss(0, 0.008)
    game.phi.append(prev + twist)
    game.gap.append(GAP_FINAL if final else GAP_BUILD)


def simulate(drop: float, seed: int, fps: int = 30) -> Game:
    rng = random.Random(seed)
    game = Game(drop)
    state = {"drift": 0.03}
    _new_ring(game, 0.0, rng, state)
    _new_ring(game, 0.0, rng, state)

    e0 = GRAVITY * R0 * 1.35                     # énergie de chaque balle (conservée)
    balls = []
    for i in range(N_BALLS):
        x, y = rng.uniform(-60, 60), rng.uniform(-120, -40)
        speed = math.sqrt(max(1.0, 2 * (e0 + GRAVITY * y)))
        a = rng.uniform(0, 2 * math.pi)
        balls.append([x, y, speed * math.cos(a), speed * math.sin(a)])

    dt = 1 / SIM_HZ
    per_frame = SIM_HZ // fps
    n_steps = int(drop * SIM_HZ)
    k = 0                                          # anneau qui sert de paroi
    for step in range(n_steps + 1):
        t = step * dt
        if step % per_frame == 0:
            game.frames.append([(b[0], b[1]) for b in balls])
            game.active.append(k)
        for b in balls:
            b[3] += GRAVITY * dt
            b[0] += b[2] * dt
            b[1] += b[3] * dt
        # chocs entre balles (élastiques)
        for i in range(N_BALLS):
            for j in range(i + 1, N_BALLS):
                p, q = balls[i], balls[j]
                dx, dy = q[0] - p[0], q[1] - p[1]
                d = math.hypot(dx, dy)
                if 0 < d < 2 * BALL_R:
                    nx, ny = dx / d, dy / d
                    rel = (q[2] - p[2]) * nx + (q[3] - p[3]) * ny
                    if rel < 0:
                        p[2] += rel * nx; p[3] += rel * ny
                        q[2] -= rel * nx; q[3] -= rel * ny
                    push = (2 * BALL_R - d) / 2
                    p[0] -= nx * push; p[1] -= ny * push
                    q[0] += nx * push; q[1] += ny * push
        # paroi / ouverture
        for bi, b in enumerate(balls):
            d = math.hypot(b[0], b[1])
            if d <= WALL:
                continue
            theta = math.atan2(b[1], b[0])
            g = game.gap_angle(k, t)
            margin = BALL_R / R0
            if abs(angdiff(theta, g)) < game.gap[k] / 2 - margin:
                if d > WALL + SPACING:
                    # l'anneau casse : tout le champ se resserre d'un cran
                    game.escapes.append((t, bi, theta))
                    k += 1
                    _new_ring(game, t, rng, state, theta)
                    s = min(d - SPACING, WALL + SPACING) / d
                    b[0] *= s; b[1] *= s
                    b[2] *= RING_LOSS; b[3] *= RING_LOSS
                continue
            # rebond sur la paroi
            nx, ny = b[0] / d, b[1] / d
            vn = b[2] * nx + b[3] * ny
            if vn > 0:
                b[2] -= 2 * vn * nx
                b[3] -= 2 * vn * ny
                jitter = rng.uniform(-0.06, 0.06)          # évite les trajectoires qui se répètent
                c, s_ = math.cos(jitter), math.sin(jitter)
                b[2], b[3] = b[2] * c - b[3] * s_, b[2] * s_ + b[3] * c
            b[0], b[1] = nx * WALL, ny * WALL
            speed = math.sqrt(max(1.0, 2 * (e0 + GRAVITY * b[1])))
            v = math.hypot(b[2], b[3]) or 1
            b[2] *= speed / v
            b[3] *= speed / v
    return game


def score(game: Game, hold: float) -> tuple[float, dict]:
    """Note une partie : son ouvert ~35-55 % du temps avant la cascade, pas de longue pause."""
    end = game.drop - CASCADE_S
    times = [t for t, _, _ in game.escapes if t < end]
    if not times:
        return 1e9, {}
    opened, last, pauses = 0.0, None, [times[0]]
    for t in times:
        if last is not None:
            pauses.append(t - last)
            opened += min(hold, t - last)
        last = t
    opened += min(hold, end - last)
    pauses.append(end - last)
    frac = opened / end
    info = {"rings": game.total, "open": frac, "max_pause": max(pauses), "first": times[0]}
    s = abs(frac - 0.45) * 10 + max(0, max(pauses) - 5) * 2 + max(0, times[0] - 3)
    s += 0 if 250 <= game.total <= 3000 else 5
    # la cascade finale doit être bien nourrie et commencer avant la dernière seconde
    late = sum(1 for t, _, _ in game.escapes if t >= game.drop - 1.6)
    info["cascade"] = late
    s += 0 if late >= 200 else 6
    return s, info


def best_game(drop: float, rng: random.Random, hold: float, tries: int = 80):
    best = None
    for _ in range(tries):
        g = simulate(drop, rng.randrange(10 ** 9))
        s, info = score(g, hold)
        if best is None or s < best[0]:
            best = (s, g, info)
        if s < 1.0:
            break
    return best[1], best[2]
