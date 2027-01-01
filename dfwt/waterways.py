"""Waterways for the diagram (dfwt/schematic.py): rivers and lakes drawn in its style.

A river is one continuous line in the eight directions, from where it enters the drawing to
where it leaves it or joins another river. What makes it recognizable is not its shape but
what it passes between, so it is routed like a line of the network: it crosses the same tracks
as the real river in the same order (_word: meanders across one track and back don't count),
bends little, and keeps clear of stations and off the tracks it doesn't cross (_route, a
shortest path over a fine grid). A reservoir sits on its river; any other lake stands where
most of the stations around it are on the right side (_lake_spot).

    place(nodes' geography, nodes' drawn positions, edges, water, warped) -> (rivers, lakes)
"""
import collections
import heapq
import math

import numpy as np

DIRS = np.array([(math.cos(k * math.pi / 4), math.sin(k * math.pi / 4)) for k in range(8)])
GRID = 0.5            # routing grid (layout units; stations are at least 1 apart)
MARGIN = 5.0          # rivers are routed this far past the network
BLEED = 40.0          # and run straight on for this much more, off any page
REACH = 9.0           # and stray at most this far from their guide
W_GUIDE = 0.10        # per unit of length and unit off the guide
W_TURN = 2.2          # per 45 degrees
W_TURN2 = 8.0         # per 90 degrees
W_FALSE = (4.0, 25.0)  # crossing a track the river doesn't cross: another plan's, the default plan's
W_SKIP = 16.0         # not crossing one of the default plan's that it does cross
W_MISS = 40.0         # not running through a reservoir of its own
W_SLIDE = 0.25        # per unit from where on the track between two stations it really crosses
W_NEAR = 5.0          # per unit of length on top of a station or track
NEAR_ST, NEAR_TRACK = 0.9, 0.5
OUT_KM = 30.0         # which way a river leaves the drawing: where it is this much further on
KM_UNIT = 1.0         # (at about this many km of river per unit)
JOIN_KM = 1.5         # a river ending this close to another one joins it
BACK_KM = 2.0         # a track crossed and crossed back within this of it isn't crossed
LAKE_R = 0.27         # a lake's radius, per km of the square root of its area
LAKE_RANGE = (0.5, 2.7)
LAKE_ASPECT = 1.5, 2.4
RESERVOIR_KM2 = 5.0   # a lake this big that a river runs through is a stop on its way
LAKE_SHRINK = 0.55    # a lake may be drawn this much smaller to fit in
LAKE_CLEAR = 0.5      # and clears every station by this much
LAKE_REACH = 9.0


def _along(pts):
    return np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))])


def _at(pts, cum, s):
    return np.array([np.interp(s, cum, pts[:, 0]), np.interp(s, cum, pts[:, 1])]).T


def _crossings(p, q, A, B):
    """Where segment p-q crosses the segments A[i]-B[i]: [(t along p-q, i, u along A-B)]."""
    d, e, w = q - p, B - A, A - p
    den = d[0] * e[:, 1] - d[1] * e[:, 0]
    with np.errstate(divide="ignore", invalid="ignore"):
        t = (w[:, 0] * e[:, 1] - w[:, 1] * e[:, 0]) / den
        u = (w[:, 0] * d[1] - w[:, 1] * d[0]) / den
    return sorted((float(t[i]), int(i), float(u[i])) for i in np.nonzero((t >= 0) & (t < 1) & (u >= 0) & (u < 1) & (abs(den) > 1e-12))[0])


# ---------------------------------------------------------------- the real rivers
def _stems(water, warped):
    """The rivers as continuous courses: [{names, geo, warp, into}] with the parts of each
    joined up, a river running on into the one that starts where it ends (the longest one, if
    several do), and into = (course, position) for one that ends at another. Courses that
    others join come first."""
    rivers, k = [], 0
    for name, kind, _, rings in water:
        parts = [(np.asarray(r, float), np.asarray(warped[k + i], float)) for i, r in enumerate(rings)]
        k += len(rings)
        if kind != "river" or not parts:
            continue
        parts = [p for p in parts if len(p[0]) > 1]
        most = max(_along(p[0])[-1] for p in parts)
        parts = [p for p in parts if _along(p[0])[-1] > 0.1 * most]      # (not the odd side channel)
        while len(parts) > 1:          # join the two closest ends (upstream -> downstream: as digitized)
            _, i, j = min((float(np.linalg.norm(a[0][-1] - b[0][0])), i, j) for i, a in enumerate(parts) for j, b in enumerate(parts) if i != j)
            new = tuple(np.vstack([parts[i][c], parts[j][c]]) for c in (0, 1))
            parts = [p for m, p in enumerate(parts) if m not in (i, j)] + [new]
        rivers.append({"names": [(name, 0.0)], "geo": parts[0][0], "warp": parts[0][1]})
    size = lambda r: float(_along(r["geo"])[-1])  # noqa: E731
    while True:
        best = None
        for b in rivers:
            for a in rivers:
                if a is not b and np.linalg.norm(a["geo"][-1] - b["geo"][0]) < JOIN_KM and (best is None or size(a) > size(best[0])):
                    best = (a, b)
        if best is None:
            break
        a, b = best
        rivers = [r for r in rivers if r is not a and r is not b]
        rivers.append({"names": a["names"] + [(n, size(a) + s) for n, s in b["names"]],
                       "geo": np.vstack([a["geo"], b["geo"]]), "warp": np.vstack([a["warp"], b["warp"]])})
    for r in rivers:
        r["into"] = None
        for o in rivers:
            if o is r:
                continue
            d = np.linalg.norm(o["geo"] - r["geo"][-1], axis=1)
            if d.min() < JOIN_KM:
                r["into"] = (o, float(_along(o["geo"])[int(d.argmin())]))
    out, left = [], sorted(rivers, key=lambda r: (r["into"] is not None, -size(r), r["names"]))
    while left:
        r = next((r for r in left if r["into"] is None or any(r["into"][0] is o for o in out)), left[0])
        left = [o for o in left if o is not r]
        out.append(r)
    return out


def _word(geo, G, edges, prime):
    """The default plan's tracks that a river crosses, in order: [(position along it in km,
    edge, where along the edge)]. A track crossed and then crossed back is left out, and so is a line crossed back at
    the next stations along if the river hardly leaves it in between."""
    A, B = G[[e["a"] for e in edges]], G[[e["b"] for e in edges]]
    cum, word = _along(geo), []
    for i in range(len(geo) - 1):
        for t, e, u in _crossings(geo[i], geo[i + 1], A, B):
            if e in prime:
                word.append((float(cum[i] + t * (cum[i + 1] - cum[i])), e, u))

    def back(x, y):
        if x[1] == y[1]:
            return True
        ex, ey = edges[x[1]], edges[y[1]]
        if not set(ex["lines"]) & set(ey["lines"]):
            return False
        mid = _at(geo, cum, np.linspace(x[0], y[0], 9))
        p, q = A[x[1]] + x[2] * (B[x[1]] - A[x[1]]), A[y[1]] + y[2] * (B[y[1]] - A[y[1]])
        v = q - p
        u = np.clip(((mid - p) @ v) / max(float(v @ v), 1e-9), 0, 1)
        return float(np.linalg.norm(mid - (p + u[:, None] * v), axis=1).max()) < BACK_KM
    changed = True
    while changed:
        changed = False
        for i in range(len(word) - 1):
            if back(word[i], word[i + 1]):
                del word[i:i + 2]
                changed = True
                break
    return word


# ---------------------------------------------------------------- routing
class _Field:
    """The drawing the rivers run through: its tracks as segments, its stations."""
    def __init__(self, X, edges, lines, prime):
        self.X, self.lines = X, [np.asarray(p, float) for p in lines]
        seg = [(p, q, e) for e, pts in enumerate(self.lines) for p, q in zip(pts, pts[1:])]
        self.P, self.Q = np.array([s[0] for s in seg]), np.array([s[1] for s in seg])
        self.E = np.array([s[2] for s in seg])
        self.prime = prime
        self.lo, self.hi = X.min(0) - MARGIN, X.max(0) + MARGIN

    def add(self, pts):
        """A river already drawn: not to be crossed either."""
        pts = np.asarray(pts, float)
        self.P, self.Q = np.vstack([self.P, pts[:-1]]), np.vstack([self.Q, pts[1:]])
        self.E = np.concatenate([self.E, np.full(len(pts) - 1, -1)])

    def track_dist(self, C):
        """Each point's distance to the nearest track."""
        out = np.full(len(C), np.inf)
        for p, q, e in zip(self.P, self.Q, self.E):
            if e < 0:
                continue
            v = q - p
            u = np.clip(((C - p) @ v) / max(float(v @ v), 1e-9), 0, 1)
            out = np.minimum(out, np.linalg.norm(C - (p + u[:, None] * v), axis=1))
        return out

    def crossed(self, C, D):
        """The tracks (edge, or -1: a river) each move C[i] -> C[i] + D crosses."""
        out = [()] * len(C)
        for p, q, e in zip(self.P, self.Q, self.E):
            v, w = q - p, p - C
            den = D[0] * v[1] - D[1] * v[0]
            if abs(den) < 1e-9:
                continue
            t, u = (w[:, 0] * v[1] - w[:, 1] * v[0]) / den, (w[:, 0] * D[1] - w[:, 1] * D[0]) / den
            for i in np.nonzero((t >= 0) & (t < 1) & (u >= 0) & (u <= 1))[0]:
                out[i] = out[i] + (int(e),)
        return out


def _route(field, guide, word, spots, goal=None):
    """The cheapest course along guide (points, evenly spaced) through the tracks of word in
    order: [(position k: the tracks crossed so far, point)]. word: [(km, edge, _)], or
    [(km, None, radius)] for a reservoir to run through; spots: where on the guide and on the
    drawing each is, [(guide index, point)]. goal: [(point, cost, direction)] to end at (a
    river joined, and how it runs there), else the guide's end."""
    K = len(word)
    lo = np.floor((guide.min(0) - REACH) / GRID).astype(int)
    hi = np.ceil((guide.max(0) + REACH) / GRID).astype(int)
    ij = np.stack(np.meshgrid(np.arange(lo[0], hi[0] + 1), np.arange(lo[1], hi[1] + 1), indexing="ij"), -1).reshape(-1, 2)
    C = ij * GRID
    near = np.full(len(C), np.inf)
    for g in guide:
        near = np.minimum(near, np.linalg.norm(C - g, axis=1))
    keep = near <= REACH
    ij, C = ij[keep], C[keep]
    index = {(int(a), int(b)): n for n, (a, b) in enumerate(ij)}
    cut = [0] + [s[0] for s in spots] + [len(guide) - 1]
    # the distance to the guide between the crossing before and the one after next: per stage
    DG = np.linalg.norm(C[:, None] - guide[None], axis=2)
    stage = [DG[:, max(cut[k] - 2, 0):cut[k + 1] + 3].min(1) for k in range(K + 1)]
    st = np.sqrt(((C[:, None] - field.X[None]) ** 2).sum(-1)).min(1)
    tr = field.track_dist(C)
    crowd = W_NEAR * (np.clip(1 - st / NEAR_ST, 0, 1) + np.clip(1 - tr / NEAR_TRACK, 0, 1))
    nxt, cross = [], []
    for d in range(8):
        s = np.round(DIRS[d] * 1.2).astype(int)
        nxt.append([index.get((int(a) + int(s[0]), int(b) + int(s[1])), -1) for a, b in ij])
        cross.append(field.crossed(C, s * GRID))
    step = [GRID * (1.0 if d % 2 == 0 else math.sqrt(2)) for d in range(8)]
    start = int(DG[:, 0].argmin())
    ends = {}
    for p, c, way in (goal or [(guide[-1], 0.0, None)]):
        n = int(np.linalg.norm(C - p, axis=1).argmin())
        if goal and np.linalg.norm(C[n] - p) > GRID / 2:
            continue
        if c < ends.get(n, (1e18,))[0]:
            ends[n] = (c, way)
    inside = [None if w[1] is not None else (np.linalg.norm(C - spots[k][1], axis=1) <= max(0.5 * w[2], GRID)).tolist() for k, w in enumerate(word)]
    best, prev, heap = {}, {}, []
    for d in range(8):
        best[(0, start, d)] = 0.0
        heapq.heappush(heap, (0.0, (0, start, d)))
    done, fin = set(), None
    crowd, stage = crowd.tolist(), [s.tolist() for s in stage]
    while heap:
        c, s = heapq.heappop(heap)
        if s in done:
            continue
        done.add(s)
        if s == "end":
            fin = s
            break
        k, n, d = s
        if k == K and n in ends:
            way = ends[n][1]
            turn = 0 if way is None else min((way - d) % 8, (d - way) % 8)
            new = c + ends[n][0] + (0.0 if turn <= 1 else W_TURN * (turn - 1) * 2)
            if new < best.get("end", 1e18):
                best["end"], prev["end"] = new, s
                heapq.heappush(heap, (new, "end"))
        if k < K:                       # give this one up
            new, t = c + (W_SKIP if inside[k] is None else W_MISS), (k + 1, n, d)
            if new < best.get(t, 1e18) - 1e-12:
                best[t], prev[t] = new, s
                heapq.heappush(heap, (new, t))
        for turn, tc in ((0, 0.0), (1, W_TURN), (-1, W_TURN), (2, W_TURN2), (-2, W_TURN2)):
            d2 = (d + turn) % 8
            m = nxt[d2][n]
            if m < 0:
                continue
            k2, extra = k, 0.0
            for e in cross[d2][n]:
                if k2 < K and word[k2][1] is not None and e == word[k2][1]:
                    extra += W_SLIDE * float(np.linalg.norm(C[m] - spots[k2][1]))
                    k2 += 1
                elif e < 0:
                    extra += 0.0 if m in ends and k2 == K else 60.0
                else:
                    extra += W_FALSE[e in field.prime]
            if k2 < K and inside[k2] is not None and inside[k2][m]:
                k2 += 1
            new = c + tc + extra + step[d2] * (1 + W_GUIDE * stage[k2][m] + (crowd[n] + crowd[m]) / 2 * (0.25 if cross[d2][n] else 1.0))
            t = (k2, m, d2)
            if new < best.get(t, 1e18) - 1e-12:
                best[t], prev[t] = new, s
                heapq.heappush(heap, (new, t))
    if fin is None:
        return None
    path, s = [], prev["end"]
    while s is not None:
        path.append((s[0], C[s[1]]))
        s = prev.get(s)
    return path[::-1]


def _corners(pts):
    """The polyline without the points it runs straight through."""
    out = [pts[0]]
    for a, p, b in zip(pts, pts[1:], pts[2:]):
        if abs((p - a)[0] * (b - p)[1] - (p - a)[1] * (b - p)[0]) > 1e-9:
            out.append(p)
    return np.array(out + [pts[-1]])


def _round(pts, r=1.2):
    """The corners of an octilinear course rounded (an arc of radius about r, quadratic)."""
    if len(pts) < 3:
        return pts
    out = [pts[0]]
    for a, p, b in zip(pts, pts[1:], pts[2:]):
        u, v = a - p, b - p
        lu, lv = np.linalg.norm(u), np.linalg.norm(v)
        c = min(r, lu / 2, lv / 2)
        s, e = p + u / lu * c, p + v / lv * c
        for t in np.linspace(0, 1, 7):
            out.append((1 - t) ** 2 * s + 2 * t * (1 - t) * p + t * t * e)
    return np.array(out + [pts[-1]])


def _guide(course, field, word, lakes, into=None):
    """Roughly where the river would run: its warped course, moved between the tracks it
    crosses and its reservoirs (lakes: [(km, drawn centre, radius)]) so that it goes through
    each where the real one does; past the last of them straight on out of the drawing, the way
    it really goes. Returns (the guide, a point per unit; the word with the reservoirs in it;
    [(guide index, point)] of each; the km positions along the real course of the guide's points)."""
    W, geo, cum = course["warp"], course["geo"], _along(course["geo"])
    stops = []
    for w in word:
        pts = field.lines[w[1]]
        c = _along(pts)
        stops.append((w, _at(pts, c, min(max(w[2], 0.25), 0.75) * c[-1])))
    stops += [((km, None, r), p) for km, p, r in lakes]
    stops.sort(key=lambda t: t[0][0])
    if not stops:
        return None
    ss, drawn = np.array([w[0] for w, _ in stops]), np.array([p for _, p in stops])
    off = drawn - _at(W, cum, ss)
    S = np.linspace(ss[0], ss[-1], max(int((ss[-1] - ss[0]) * 2), 2))
    Y = _at(W, cum, S) + np.stack([np.interp(S, ss, off[:, 0]), np.interp(S, ss, off[:, 1])], 1)

    def out(p, km, sign):
        """Straight on from a stop, to the edge of the drawing: [points]."""
        v = _at(geo, cum, min(max(km + sign * OUT_KM, 0.0), cum[-1])) - _at(geo, cum, km)
        ln = np.linalg.norm(v)
        if ln < 1.0:
            return np.zeros((0, 2))
        n = np.arange(1, 400)[:, None] * v / ln + p
        return n[:int(np.argmin(((n >= field.lo) & (n <= field.hi)).all(1)))]
    head = out(drawn[0], ss[0], -1)[::-1]
    tail = out(drawn[-1], ss[-1], 1) if into is None else np.zeros((0, 2))
    Y = np.vstack([head, Y, tail])
    S = np.concatenate([ss[0] - np.arange(len(head), 0, -1) * KM_UNIT, S, ss[-1] + np.arange(1, len(tail) + 1) * KM_UNIT])
    keep = [0]                       # thin to about one point per unit
    for n in range(1, len(Y)):
        if np.linalg.norm(Y[n] - Y[keep[-1]]) >= 1.0 or n == len(Y) - 1:
            keep.append(n)
    Y, S = Y[keep], S[keep]
    return Y, [w for w, _ in stops], [(int(np.abs(S - w[0]).argmin()), p) for w, p in stops], S


def _rivers(G, field, edges, stems, reservoirs):
    """Each course routed (course["path"], ["pts"]); reservoirs: {index of the course: [(km, centre, radius)]}."""
    out = []
    for n, course in enumerate(stems):
        into = course["into"]
        if into and "path" not in into[0]:
            into = None
        g = _guide(course, field, _word(course["geo"], G, edges, field.prime), reservoirs.get(n, []), into)
        if g is None or len(g[0]) < 2:
            continue
        guide, word, spots, S = g
        goal = None
        if into:
            o, km = into[0], min(into[1], into[0]["S"][-1])      # (at the edge, if they really meet beyond it)
            p, k = _at(o["guide"], o["S"], km), sum(1 for w in o["word"] if w[0] < km)
            way = [round(math.atan2(*(b - a)[::-1]) / (math.pi / 4)) % 8 if (b != a).any() else None
                   for (_, a), (_, b) in zip(o["path"], o["path"][1:])] + [None]
            goal = [(q, 0.35 * float(np.linalg.norm(q - p)), d) for (kk, q), d in zip(o["path"], way) if kk == k] or \
                   [(q, float(np.linalg.norm(q - p)), d) for (_, q), d in zip(o["path"], way)]
            to = min(goal, key=lambda c: c[1])[0]
            m = max(int(np.linalg.norm(to - guide[-1])), 1)
            guide = np.vstack([guide, guide[-1] + np.arange(1, m + 1)[:, None] / m * (to - guide[-1])])
            S = np.append(S, S[-1] + np.arange(1, m + 1) * 1e-3)
        path = _route(field, guide, word, spots, goal)
        if path is None:
            continue
        pts = _corners([p for _, p in path])
        field.add(pts)
        course.update(path=path, guide=guide, S=S, word=word, pts=pts, joins=bool(into))
        out.append(course)
    return out


# ---------------------------------------------------------------- lakes
def _axis(Z):
    """(area, centre, long axis, aspect) of an outline."""
    P = np.vstack([Z, Z[:1]])
    cr = P[:-1, 0] * P[1:, 1] - P[1:, 0] * P[:-1, 1]
    area = cr.sum() / 2
    c = ((P[:-1] + P[1:]) * cr[:, None]).sum(0) / (6 * area) if abs(area) > 1e-9 else Z.mean(0)
    seg = np.linalg.norm(np.diff(P, axis=0), axis=1)
    mid = (P[:-1] + P[1:]) / 2
    C = ((mid - c).T * seg) @ (mid - c) / max(seg.sum(), 1e-9)
    w, V = np.linalg.eigh(C)
    return abs(float(area)), c, V[:, 1], math.sqrt(max(w[1], 1e-12) / max(w[0], 1e-12))


def _blob(c, r, d, aspect):
    """A capsule of a circle of radius r's area around c, along direction d."""
    # half-width b, half straight part h: pi b^2 + 4 b h = pi r^2, (h + b) / b = aspect
    b = r * math.sqrt(math.pi / (math.pi + 4 * (aspect - 1)))
    h = b * (aspect - 1)
    u, n = DIRS[d], DIRS[(d + 2) % 8]
    t = np.linspace(-math.pi / 2, math.pi / 2, 13)
    one = np.outer(np.cos(t), u) * b + np.outer(np.sin(t), n) * b
    return np.vstack([c + u * h + one, c - u * h - one]), h, b


def _clear(c, h, b, d, P):
    """The points' distance from the capsule's edge."""
    v = P - c
    a = np.clip(v @ DIRS[d], -h, h)
    return np.linalg.norm(v - a[:, None] * DIRS[d], axis=1) - b


def _lake_spot(c0, guess, geo, G, field, edges, r, d, aspect, others):
    """Where a lake goes: (cost, centre, radius) of the best of the places near guess where it
    clears the stations and the other lakes (others: outlines). Best: the tracks between it and the stations around it are those really
    between them, hardly any under it, near the guess, hardly shrunk."""
    near = np.argsort(np.linalg.norm(G - c0, axis=1))[:10]
    A, B = G[[e["a"] for e in edges]], G[[e["b"] for e in edges]]
    P, Q = field.P[field.E >= 0], field.Q[field.E >= 0]
    E = field.E[field.E >= 0]

    def between(p, q, A, B, ids):
        n = collections.Counter(int(ids[i]) for _, i, _ in _crossings(p, q, A, B))
        return {e for e, c in n.items() if c % 2 and e in field.prime}
    pull = lambda p, q: p + (q - p) * 0.97  # noqa: E731  (not the tracks at the station itself)
    real = [between(c0, pull(c0, G[v]), A, B, np.arange(len(edges))) for v in near]
    # a track that really runs over the lake may do so on the drawing
    over = {e for i in range(len(geo)) for _, e, _ in _crossings(geo[i - 1], geo[i], A, B)}
    g = np.arange(-LAKE_REACH, LAKE_REACH + 0.1, 1.0)
    cands = [guess + np.array([x, y]) for x in g for y in g if math.hypot(x, y) <= LAKE_REACH]
    best = None
    for p in cands:
        if ((p < field.lo) | (p > field.hi)).any():
            continue
        dist = float(np.linalg.norm(p - guess))
        if best is not None and 0.3 * dist >= best[0]:
            continue
        for f in (1.0, 0.85, 0.7, LAKE_SHRINK):
            _, h, b = _blob(p, r * f, d, aspect)
            if _clear(p, h, b, d, field.X).min() >= LAKE_CLEAR and all(_clear(p, h, b, d, o).min() >= 2 * LAKE_CLEAR for o in others):
                break
        else:
            continue
        # samples of the tracks under it
        under = 0
        for t in np.linspace(0, 1, 9):
            hit = _clear(p, h, b, d, P + t * (Q - P)) < 0
            under += len({int(e) for e in E[hit]} - over)
        wrong = np.mean([bool(real[i] ^ between(p, pull(p, field.X[v]), P, Q, E)) for i, v in enumerate(near)])
        cost = 0.3 * dist + 6.0 * wrong + 0.5 * under + 6.0 * (1 - f)
        if best is None or cost < best[0]:
            best = (cost, p, r * f)
    return best


def _runs_through(course, geo, km2):
    """Where along a river (km) a reservoir lies, or None if it isn't on it."""
    if km2 < RESERVOIR_KM2:
        return None
    cum = _along(course["geo"])
    at = np.arange(0, cum[-1], 0.5)
    P = _at(course["geo"], cum, at)
    d = np.linalg.norm(P[:, None] - geo[None], axis=2).min(1)
    a, b = geo, np.roll(geo, -1, axis=0)             # inside: an odd number of sides to the right
    with np.errstate(divide="ignore", invalid="ignore"):
        x = a[:, 0] + (P[:, None, 1] - a[:, 1]) * (b[:, 0] - a[:, 0]) / (b[:, 1] - a[:, 1])
    odd = (((a[:, 1] > P[:, None, 1]) != (b[:, 1] > P[:, None, 1])) & (P[:, None, 0] < x)).sum(1) % 2 == 1
    on = odd | (d < 0.6)
    return float(at[on].mean()) if on.any() else None


def place(G, X, edges, lines, prime, water, warped):
    """(rivers [{name, pts}], lakes [{name, area, pts}]) for a drawing: its stations' real
    places G (km) and drawn ones X, its edges {a, b, lines} and how each is drawn (lines:
    points), and the default plan's edges prime. water: [(name, kind, km2, [km outlines])];
    warped: every outline in the layout's pre-warped geography moved with its stations."""
    field = _Field(X, edges, lines, prime)
    stems = _stems(water, warped)
    lakes, stops, todo, k = [], collections.defaultdict(list), [], 0
    for name, kind, km2, rings in water:
        if kind != "river":
            todo.append((name, km2, rings, warped[k:k + len(rings)]))
        k += len(rings)

    def outside(w):
        g = np.vstack(w).mean(0)
        return float(np.maximum(np.maximum(field.lo - g, g - field.hi), 0).max())
    for name, km2, rings, w in sorted(todo, key=lambda t: (outside(t[3]), t[1], t[0])):
        big = max(range(len(rings)), key=lambda i: _axis(np.asarray(rings[i], float))[0])
        geo = np.asarray(rings[big], float)
        _, c0, ax, asp = _axis(geo)
        r, asp = float(np.clip(LAKE_R * math.sqrt(km2), *LAKE_RANGE)), float(np.clip(asp, *LAKE_ASPECT))
        d = round(math.atan2(ax[1], ax[0]) / (math.pi / 4)) % 8
        guess = np.asarray(w[big]).mean(0)
        if ((guess < field.lo - 3) | (guess > field.hi + 3)).any():
            continue
        best = _lake_spot(c0, np.clip(guess, field.lo, field.hi), geo, G, field, edges, r, d, asp, [_blob(o["c"], o["r"], o["d"], o["asp"])[0] for o in lakes])
        if best is None:
            continue
        lake = {"name": name, "area": km2, "c": best[1], "r": best[2], "d": d, "asp": asp, "on": None}
        for n, c in enumerate(stems):
            km = _runs_through(c, geo, km2)
            if km is not None:
                stops[n].append((km, best[1], best[2]))
                lake["on"] = c
                break
        lakes.append(lake)
    rivers = []
    for c in _rivers(G, field, edges, stems, stops):
        pts = c["pts"]
        on = lambda a, b: b + (b - a) / np.linalg.norm(b - a) * BLEED  # noqa: E731
        pts = np.vstack([on(pts[1], pts[0]), pts[1:] if c["joins"] else np.vstack([pts[1:-1], on(pts[-2], pts[-1])])])
        rivers.append({"name": c["names"][0][0], "pts": _round(pts)})
    shape = lambda lk: _blob(lk["c"], lk["r"], lk["d"], lk["asp"])[0]  # noqa: E731
    for lk in lakes:
        if lk["on"] is None or "path" not in lk["on"]:
            continue
        P = np.array([p for _, p in lk["on"]["path"]])       # centred on its river and along it
        j = int(np.linalg.norm(P - lk["c"], axis=1).argmin())
        if np.linalg.norm(P[j] - lk["c"]) >= lk["r"]:
            continue
        v = P[min(j + 3, len(P) - 1)] - P[max(j - 3, 0)]
        d = round(math.atan2(v[1], v[0]) / (math.pi / 4)) % 8
        for f in (1.0, 0.85, 0.7):
            _, h, b = _blob(P[j], lk["r"] * f, d, lk["asp"])
            if _clear(P[j], h, b, d, field.X).min() >= LAKE_CLEAR * 0.8 and \
                    all(_clear(P[j], h, b, d, shape(o)).min() >= 2 * LAKE_CLEAR for o in lakes if o is not lk):
                lk.update(c=P[j], d=d, r=lk["r"] * f)
                break
    return rivers, [{"name": lk["name"], "area": lk["area"], "pts": shape(lk)} for lk in lakes]
