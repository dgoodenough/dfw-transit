"""Room for names: a line boxed in between two others gets a gap wide enough for its stations' names.

On the finished drawing (schematic.py, steps 3-6) a north-south line can run so close between two
others that its stations' names fit on neither side, and stand beyond the next line over, where they
read as that line's stops (the DNT West between the Green Line and the DNT East). make_room() finds
such stretches (boxed()) and widens the gap on one side of them, whichever moves the rest least.

Every piece keeps its direction, so no bend is added or lost: the moves solve a small quadratic
program over the stations and bends. Each piece stays on its direction and keeps most of its length,
whatever is near something else keeps most of its distance and its side, and the changes in length
are spread over as many pieces as possible.
"""
import collections
import copy
import re

import numpy as np

CHAR = 0.19        # width of a letter of a station's name (layout units: the page's and the poster's type)
LINE = 0.45        # half the height of a name on two lines
PAD = 0.35         # between a marker and its name
SLACK = 0.3        # ... and from the name to the next line
WORTH = 2.0        # a station's name given room is worth this much of quality()'s score
RUN = 4            # stations in a row without room for their names, for a line to get more
KEEP = 0.8         # what is NEAR something else keeps this share of its distance (a piece, of its length)
NEAR = 5.0
TIGHT = 1.6        # ... and all of it, up to this
COUPLE = 0.05      # ... and is pulled this hard to move along with it (a piece's length: 1 / length)
STAY = 0.1         # every station is pulled this hard to stay where it was: the map hardly grows


def name_width(name):
    """A name's width on at most two lines (broken at a space or after a slash, never before one)."""
    cuts = [m.end() for m in re.finditer(r"/\s*|\s+(?![/\u00b7])", name)]
    return CHAR * min([len(name)] + [max(len(name[:c].strip()), len(name[c:].strip())) for c in cuts])


class _Drawing:
    """Stations and bends as points, and the straight pieces between them."""
    def __init__(self, lay):
        from . import schematic as sc
        self.sc, self.lay = sc, lay
        n = len(lay.nodes)
        pts, self.pieces, self.bend = [np.asarray(lay.X, float)], [], {}
        for e, ed in enumerate(lay.edges):
            way = [ed["a"], ed["b"]]
            if ed["bend"] is not None:
                self.bend[e] = n + len(self.bend)
                pts.append(np.array([ed["bend"]], float))
                way.insert(1, self.bend[e])
            self.pieces += [(e, p, q) for p, q in zip(way, way[1:])]
        self.P = np.concatenate(pts)
        self.n = n
        self.i = np.array([p for _, p, _ in self.pieces])
        self.j = np.array([q for _, _, q in self.pieces])
        self.ends = [{lay.edges[e]["a"], lay.edges[e]["b"]} for e, _, _ in self.pieces]
        self.half = np.array([(len(lay.edges[e]["lines"]) - 1) / 2 * sc.PITCH for e, _, _ in self.pieces])
        v = self.P[self.j] - self.P[self.i]
        self.len = np.linalg.norm(v, axis=1)
        k = np.round(np.arctan2(v[:, 1], v[:, 0]) / (np.pi / 4)).astype(int) % 8
        self.dir = sc.DIRS[k]
        self.nor = np.stack([-self.dir[:, 1], self.dir[:, 0]], 1)


def boxed(lay):
    """[(line, its stations in a row with room for their names on neither side, {side: [(station,
    piece beside it, where along that, gap wanted)]})] on the default plan's north-south lines."""
    d = _Drawing(lay)
    P, rad = d.P, d.sc._radius(lay)
    drawn = [k for k, (e, _, _) in enumerate(d.pieces) if e in lay.prime]
    wide = [max(rad[v] for v in ends) for ends in d.ends]          # a name clears the markers beside it, not just the track

    def beside(v):
        """The nearest piece each side at the height of the name: {side: (gap, piece, t)}."""
        out = {}
        for k in drawn:
            if v in d.ends[k]:
                continue
            p, q = P[d.i[k]] - P[v], P[d.j[k]] - P[v]
            lo, hi = sorted((p[1], q[1]))
            if lo > LINE or hi < -LINE:
                continue
            for y in {max(lo, -LINE), min(hi, LINE), min(max(0.0, lo), hi)}:
                t = (y - p[1]) / (q[1] - p[1]) if hi - lo > 1e-9 else (0.0 if abs(p[0]) < abs(q[0]) else 1.0)
                x = p[0] + t * (q[0] - p[0])
                s, gap = (1 if x > 0 else -1), abs(x) - wide[k]
                if s not in out or gap < out[s][0] - 1e-9:
                    out[s] = gap, k, t
        return out
    runs = []
    for (key, lid), (path, _) in sorted(lay.paths.items()):
        if key != lay.default:
            continue
        run = []
        for a, v, b in list(zip(path, path[1:], path[2:])) + [(None, None, None)]:
            need = None
            if v is not None and abs(P[a][0] - P[v][0]) < 1e-6 and abs(P[b][0] - P[v][0]) < 1e-6:
                near, want = beside(v), rad[v] + PAD + name_width(lay.nodes[v]["name"])
                if len(near) == 2 and all(gap < want for gap, _, _ in near.values()):
                    need = {s: (v, k, t, want + SLACK + wide[k]) for s, (_, k, t) in near.items()}
            if need:
                run.append(need)
                continue
            if len(run) >= RUN:
                runs.append((lid, [r[1][0] for r in run], {s: [r[s] for r in run] for s in (1, -1)}))
            run = []
    return runs


def _least(gap):
    return min(max(KEEP * gap, min(gap, TIGHT)), NEAR)


def _rows(d, P, seen):
    """What must keep its distance, as rows (point coefficients, direction, at least this much):
    the rows for pairs of pieces not in `seen` yet that are NEAR each other at P. How far apart
    they must stay is read from the drawing as it was."""
    sc, rows = d.sc, []
    a, b = P[d.i], P[d.j]
    lo, hi = np.minimum(a, b), np.maximum(a, b)
    near = np.all((lo[:, None] - NEAR <= hi[None]) & (lo[None] - NEAR <= hi[:, None]), axis=2)
    O = d.P
    for k, m in zip(*np.nonzero(np.triu(near, 1))):
        k, m = int(k), int(m)
        if (k, m) in seen:
            continue
        seen.add((k, m))
        shared = {d.i[k], d.j[k]} & {d.i[m], d.j[m]}
        p1, q1, p2, q2 = O[d.i[k]], O[d.j[k]], O[d.i[m]], O[d.j[m]]
        if sc._intersect(p1, q1, p2, q2):          # a crossing: each end stays on its side of the other piece
            for (x, y) in ((k, m), (m, k)):
                for v in (d.i[x], d.j[x]):
                    if v in shared:
                        continue
                    g = d.nor[y]
                    s = (O[v] - O[d.i[y]]) @ g
                    if abs(s) > 1e-6:
                        rows.append(({v: 1.0, d.i[y]: -1.0}, g * np.sign(s), _least(abs(s))))
            continue
        if shared:
            continue
        dist, t1, t2 = sc._seg_seg(p1, q1, p2, q2)
        if dist < 1e-6:
            continue
        g = (p2 + (q2 - p2) * t2 - p1 - (q1 - p1) * t1) / dist
        co = collections.defaultdict(float)
        for v, w in ((d.i[m], 1 - t2), (d.j[m], t2), (d.i[k], t1 - 1), (d.j[k], -t1)):
            co[v] += w
        rows.append((dict(co), g, _least(dist)))
    return rows


def _solve(d, want):
    """The points moved as little as the rows `want` allow: (points, cost), or None."""
    N, m = len(d.P), len(d.pieces)
    H = np.eye(2 * N) * STAY

    def add(i, j, u, w):
        r = np.array([2 * i, 2 * i + 1, 2 * j, 2 * j + 1])
        c = np.concatenate([-u, u])
        H[np.ix_(r, r)] += w * np.outer(c, c)
    for k in range(m):
        add(d.i[k], d.j[k], d.dir[k], 1 / max(d.len[k], 0.5))
    D = np.linalg.norm(d.P[:, None] - d.P[None], axis=2)
    for i, j in zip(*np.nonzero(np.triu(D < NEAR, 1))):
        for u in np.eye(2):
            add(i, j, u, COUPLE / max(D[i, j], 1.0))
    C = np.zeros((m, 2 * N))
    for k in range(m):
        C[k, 2 * d.j[k]:2 * d.j[k] + 2], C[k, 2 * d.i[k]:2 * d.i[k] + 2] = d.nor[k], -d.nor[k]
    # the moves that keep every direction: z = B y, with B' H B = 1
    _, s, Vt = np.linalg.svd(C)
    B = Vt[int((s > 1e-9 * s[0]).sum()):].T
    B = np.linalg.solve(np.linalg.cholesky(B.T @ H @ B), B.T).T

    def dense(rows):
        A, b = np.zeros((len(rows), 2 * N)), np.zeros(len(rows))
        for r, (co, g, least) in enumerate(rows):
            for v, w in co.items():
                A[r, 2 * v:2 * v + 2] += w * g
            b[r] = least - A[r] @ d.P.reshape(-1)
        return A @ B, b
    seen = set()
    keep = [({d.j[k]: 1.0, d.i[k]: -1.0}, d.dir[k], min(KEEP * d.len[k], max(d.sc.MIN_SP, 0.6 * d.len[k]))) for k in range(m)]
    apart = []
    for i, j in zip(*np.nonzero(np.triu(D[:d.n, :d.n] < NEAR, 1))):          # no two stations under the minimum spacing
        apart.append(({j: 1.0, i: -1.0}, (d.P[j] - d.P[i]) / D[i, j], min(D[i, j], 1.02 * d.sc.MIN_SP)))
    A, b = dense(want + keep + apart + _rows(d, d.P, seen))
    on, lam, y = list(range(len(want))), np.zeros(len(b)), np.zeros(B.shape[1])
    for _ in range(60):
        M, c = A[on] @ A[on].T, b[on]
        x = lam[on]
        for _ in range(3000):                       # the dual, one row at a time (Hildreth)
            big = 0.0
            for r in range(len(on)):
                new = max(0.0, x[r] + (c[r] - M[r] @ x) / M[r, r]) if M[r, r] > 1e-12 else 0.0
                big, x[r] = max(big, abs(new - x[r]) * M[r, r] ** 0.5), new
            if big < 1e-7:
                break
        lam[on] = x
        y = A[on].T @ x
        P = d.P + (B @ y).reshape(-1, 2)
        more = _rows(d, P, seen)
        if more:
            A2, b2 = dense(more)
            A, b, lam = np.vstack([A, A2]), np.concatenate([b, b2]), np.concatenate([lam, np.zeros(len(b2))])
        bad = np.nonzero(b - A @ y > 1e-5)[0]
        bad = [int(r) for r in bad[np.argsort(-(b - A @ y)[bad], kind="stable")] if int(r) not in set(on)][:60]
        if not bad and not more:
            return (P, 0.5 * float(y @ y)) if (b - A @ y)[on].max() < 1e-2 else None
        on = [r for r in on if lam[r] > 0 or r < len(want)] + bad
    return None


def make_room(lay, log=None):
    """The drawing with room for the names of every boxed() stretch, or `lay` itself where there
    is none or the room can't be made without a worse drawing."""
    from . import schematic as sc
    best = lay
    for lid, run, sides in boxed(lay):
        d, tries = _Drawing(best), []
        for s, needs in sorted(sides.items()):
            want = [({d.i[k]: s * (1 - t), d.j[k]: s * t, v: -float(s)}, np.array([1.0, 0.0]), gap) for v, k, t, gap in needs]
            got = _solve(d, want)
            if log:
                log(f"room for names: line {lid}, {len(run)} stations, {'right' if s > 0 else 'left'}: {got and round(got[1], 3)}")
            if got:
                tries.append((got[1], s, got[0]))
        for _, s, P in sorted(tries, key=lambda t: t[:2]):
            out = copy.deepcopy(best)
            P = np.round(P, 9)                    # (pieces one over the other stay exactly so)
            out.X = P[:d.n].copy()
            for v, nd in enumerate(out.nodes):
                nd["x"], nd["y"] = float(P[v, 0]), float(P[v, 1])
            for e, k in d.bend.items():
                out.edges[e]["bend"] = tuple(P[k])
            q, was = sc.quality(out), sc.quality(best)
            # lengths that changed may make two turns a zig-zag or not; nothing else may get worse
            rest = [r["score"] - 2 * r["zigzags"] for r in (q, was)]
            gap = np.linalg.norm(out.X[:, None] - out.X[None], axis=2)[np.triu_indices(d.n, 1)].min()
            if rest[0] <= rest[1] + 1e-6 and q["score"] <= was["score"] + WORTH * len(run) and gap >= sc.MIN_SP - 1e-9:
                best = out
                break
            if log:
                log(f"  refused: closest stations {gap:.3f}, {q}")
    return best
