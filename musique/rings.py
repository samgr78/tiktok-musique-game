"""Partie scriptée : la balle casse des anneaux pendant les passages « normal »
et rebondit à l'intérieur du cercle le reste du temps.

- Pendant une pause (son étouffé) : vraie physique (gravité, rebonds). La paroi
  (anneau actif) a bien une ouverture, mais la balle ne la touche pas avant le
  timecode : on choisit, parmi de nombreux essais, un rebond dont le premier
  contact après le timecode tombe là où l'ouverture se trouve à cet instant, et
  qui n'a touché l'ouverture à aucun moment avant.
- Pendant un passage normal : la balle reste plaquée dans l'ouverture et casse
  les anneaux à rythme constant ; l'ouverture de chaque anneau suivant est
  placée sous la balle, ce qui dessine un bras en spirale qui tourne.
- Le nombre d'anneaux = nombre cassé : le compteur tombe à 0 à la fin du
  dernier passage normal.
"""
import bisect
import math
import random
from dataclasses import dataclass, field

R0 = 178.0             # rayon du cercle intérieur (paroi)
SPACING = 21.0         # écart entre deux anneaux
BALL_R = 12.0
WALL = R0 - BALL_R
GRAVITY = 900.0
SIM_HZ = 480
OMEGA = 2.1            # rotation du champ d'anneaux (rad/s)
RATE = 55.0            # anneaux cassés par seconde pendant un passage normal
CASCADE_S = 1.3        # cascade finale juste avant le drop (son encore étouffé)
CASCADE_RATE = 120.0   # anneaux cassés par seconde pendant la cascade
GAP = 0.52             # largeur moyenne d'une ouverture (rad)
SEARCH_TRIES = 700
EARLY, LATE = 0.04, 0.30   # tolérance autour du timecode pour le premier anneau cassé


def angdiff(a, b):
    return (a - b + math.pi) % (2 * math.pi) - math.pi


@dataclass
class Game:
    length: float
    phi: list[float] = field(default_factory=list)       # angle de l'ouverture de chaque anneau à t=0
    gap: list[float] = field(default_factory=list)
    escapes: list[float] = field(default_factory=list)   # instants où un anneau casse
    esc_angle: list[float] = field(default_factory=list)
    track_t: list[float] = field(default_factory=list)   # position de la balle à 480 Hz
    track_xy: list[tuple[float, float]] = field(default_factory=list)
    carving: list[tuple[float, float, float]] = field(default_factory=list)  # (début, fin, anneaux/s)

    @property
    def total(self) -> int:
        return len(self.escapes)

    def ball_at(self, t: float) -> tuple[float, float]:
        i = min(bisect.bisect_left(self.track_t, t), len(self.track_t) - 1)
        return self.track_xy[i]

    def broken_at(self, t: float) -> int:
        return bisect.bisect_right(self.escapes, t)


def _energy_speed(e0, y):
    return math.sqrt(max(400.0, 2 * (e0 + GRAVITY * y)))


def _bounce_sim(state, t0, t1, e0, rng):
    """Physique dans un cercle plein. Renvoie trajectoire, contacts [(t, angle)], état final."""
    x, y, vx, vy = state
    dt = 1 / SIM_HZ
    ts, xy, contacts = [], [], []
    t = t0
    while t < t1:
        vy += GRAVITY * dt
        x += vx * dt
        y += vy * dt
        d = math.hypot(x, y)
        if d > WALL:
            nx, ny = x / d, y / d
            vn = vx * nx + vy * ny
            if vn > 0:
                vx -= 2 * vn * nx
                vy -= 2 * vn * ny
                j = rng.uniform(-0.08, 0.08)
                c, s = math.cos(j), math.sin(j)
                vx, vy = vx * c - vy * s, vx * s + vy * c
                contacts.append((t, math.atan2(ny, nx)))
            x, y = nx * WALL, ny * WALL
            sp = _energy_speed(e0, y)
            v = math.hypot(vx, vy) or 1
            vx, vy = vx * sp / v, vy * sp / v
        t += dt
        ts.append(t)
        xy.append((x, y))
    return ts, xy, contacts, (x, y, vx, vy)


def _pause(game, state, tw, target, e0, rng, gap):
    """Rebonds de tw jusqu'au contact qui casse l'anneau au timecode `target`."""
    best = None
    for attempt in range(SEARCH_TRIES):
        s = list(state)
        if attempt:
            # petite variation du rebond de départ (invisible), essai suivant
            a = rng.uniform(-0.6, 0.6)
            k = rng.uniform(0.55, 1.1)
            c, si = math.cos(a), math.sin(a)
            s[2], s[3] = (s[2] * c - s[3] * si) * k, (s[2] * si + s[3] * c) * k
        sim_rng = random.Random(rng.random())
        ts, xy, contacts, _ = _bounce_sim(s, tw, target + LATE, e0, sim_rng)
        hits = [(t, a) for t, a in contacts if target - EARLY <= t <= target + LATE]
        if not hits:
            continue
        th, ah = hits[0]
        phi = ah - OMEGA * th
        before = [(t, a) for t, a in contacts if t < th]
        clear = min((abs(angdiff(a, phi + OMEGA * t)) for t, a in before), default=math.pi)
        need = gap / 2 + 2.2 * BALL_R / R0
        cut = ts.index(next(t for t in ts if t >= th))
        cand = (clear >= need, th - target if th >= target else (target - th) * 3, ts[:cut + 1], xy[:cut + 1], th, ah, phi, clear)
        if cand[0] and abs(th - target) < 0.12:
            best = cand
            break
        if best is None or (cand[0], -cand[1]) > (best[0], -best[1]):
            best = cand
    if best is None:
        # aucun contact au bon moment : on attend le prochain contact, quel qu'il soit
        ts, xy, contacts, _ = _bounce_sim(state, tw, target + 3.0, e0, random.Random(rng.random()))
        th, ah = next(((t, a) for t, a in contacts if t >= target - EARLY), contacts[-1])
        cut = ts.index(next(t for t in ts if t >= th))
        best = (False, 0, ts[:cut + 1], xy[:cut + 1], th, ah, ah - OMEGA * th, 0.3)
    ok, _, ts, xy, th, ah, phi, clear = best
    g = gap if ok else max(0.3, 2 * (clear - 2.2 * BALL_R / R0))
    game.track_t += ts
    game.track_xy += xy
    return th, ah, phi, g


def build_game(segments: list[tuple[float, float]], length: float, rng: random.Random,
               drop: float | None = None) -> Game:
    """Si `drop` est donné : les passages normaux s'arrêtent avant, puis une cascade
    rapide casse tous les anneaux restants et le compteur tombe à 0 pile au drop."""
    plan = [(a, b, RATE) for a, b in segments]
    if drop is not None:
        c0 = max(0.3, drop - CASCADE_S)
        plan = [(a, min(b, c0 - 0.6), r) for a, b, r in plan if a < c0 - 1.0]
        plan.append((c0, drop, CASCADE_RATE))
    game = Game(length)
    e0 = GRAVITY * R0 * 1.25
    x, y = rng.uniform(-30, 30), rng.uniform(-90, -40)
    sp = _energy_speed(e0, y)
    a = rng.uniform(0, 2 * math.pi)
    state = (x, y, sp * math.cos(a), sp * math.sin(a))
    t = 0.0
    drift = 0.0
    for a_i, b_i, rate in plan:
        if b_i <= t + 0.2:
            continue
        gap = GAP * rng.uniform(0.85, 1.2)
        th, theta, phi, g = _pause(game, state, t, max(a_i, t + 0.05), e0, rng, gap)
        game.phi.append(phi)
        game.gap.append(g)
        game.escapes.append(th)
        game.esc_angle.append(theta)
        # passage normal : la balle reste dans l'ouverture et casse à rythme constant
        drift = rng.uniform(-0.9, 0.6)
        wob = rng.uniform(0, 6.28)
        n = max(0, int((b_i - th) * rate))
        dt = 1 / SIM_HZ
        tt = th
        while tt < b_i:
            tt += dt
            ang = theta + drift * (tt - th) + 0.12 * math.sin((tt - th) * 2.3 + wob)
            r = WALL + 5 + 3 * math.sin(tt * 40)
            game.track_t.append(tt)
            game.track_xy.append((r * math.cos(ang), r * math.sin(ang)))
        for i in range(1, n + 1):
            te = th + i / rate
            ang = theta + drift * (te - th) + 0.12 * math.sin((te - th) * 2.3 + wob)
            game.phi.append(ang - OMEGA * te + rng.gauss(0, 0.05))
            game.gap.append(GAP * rng.uniform(0.8, 1.25))
            game.escapes.append(te)
            game.esc_angle.append(ang)
        game.carving.append((th, b_i, rate))
        # fin du passage : l'anneau suivant est plein à cet endroit, la balle repart vers l'intérieur
        xe, ye = game.track_xy[-1]
        d = math.hypot(xe, ye)
        nx, ny = xe / d, ye / d
        xe, ye = nx * (WALL - 1), ny * (WALL - 1)
        sp = _energy_speed(e0, ye) * rng.uniform(0.6, 1.0)
        ang = math.atan2(-ny, -nx) + rng.uniform(-0.7, 0.7)
        state = (xe, ye, sp * math.cos(ang), sp * math.sin(ang))
        t = b_i
    # après le dernier passage : plus d'anneau, la balle rebondit jusqu'à la fin
    if t < length:
        ts, xy, _, _ = _bounce_sim(state, t, length + 0.1, e0, random.Random(rng.random()))
        game.track_t += ts
        game.track_xy += xy
    return game


def auto_segments(length: float, rng: random.Random) -> list[tuple[float, float]]:
    """Script par défaut (morceau sans timecodes) : passages de 4-7 s séparés de 1,5-3 s."""
    segs, t = [], 1.5
    while t < length - 3:
        b = min(length - 0.5, t + rng.uniform(4, 7))
        segs.append((t, b))
        t = b + rng.uniform(1.5, 3.0)
    return segs
