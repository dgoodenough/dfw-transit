"""A large-format PDF of the rail diagram with every station named.

    python tools/make_poster.py [--out docs/dfw-rail-poster.pdf] [--year 2100]

Needs reportlab (requirements-poster.txt), which the model itself does not. It draws what the
map page's Rail diagram shows (the layout, lines and colours in docs/map.html: redraw the page
first after a change), so it takes seconds, not a new layout.

The page names a station only where there is room at the zoom; here each one must have its
name. Labels are placed all together (Labels): every station gets a few dozen candidate
positions (beside, above, below or slanted, on one to three lines), and a search picks one for
each so that no name sits on a track, a station or another name, neighbours along a line lie
the same way, and none is nearer another station than its own. The two downtowns are drawn
again, enlarged, in panels of their own (PANELS).
"""
import argparse
import collections
import colorsys
import datetime
import itertools
import math
import os
import random
import re
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dfwt import config  # noqa: E402
from redraw_diagram import page_data  # noqa: E402

W = {"metro": 0.24, "commuter": 0.20, "streetcar": 0.14}     # stroke widths (layout units), as the page's schematic.js
ORDER = {"streetcar": 0, "commuter": 1, "metro": 2}
R_ST = 0.17
RIVER = 0.5
INK, MUTED, CITY, WATER, WATER_INK, PAPER, RULE, TINT = "#18212b", "#5b6875", "#8592a0", "#d8e9f5", "#4f86ad", "#ffffff", "#c3ccd4", "#eef1f5"
AXES = [(math.cos(k * math.pi / 4), math.sin(k * math.pi / 4)) for k in range(4)]
S2 = math.sqrt(0.5)


# ---------------------------------------------------------------- the network drawn
def readable(color, need=2.0):
    """The page's colour guard (map.html lineColor) on white paper."""
    rgb = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lum = lambda c: sum(w * (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4) for w, v in zip((0.2126, 0.7152, 0.0722), c))  # noqa: E731
    h, li, s = colorsys.rgb_to_hls(*rgb)
    while 1.05 / (lum(rgb) + 0.05) < need and li > 0:
        li -= 0.015
        rgb = colorsys.hls_to_rgb(h, max(li, 0), s)
    return "#" + "".join("%02x" % round(v * 255) for v in rgb)


class Net:
    """The Rail diagram of one plan in one year: node positions, each line's drawn course,
    the station markers and names."""
    def __init__(self, data, year, version="rail", plan=None):
        self.year = year
        self.plan = plan or config.load()["default_scenario"]
        self.label = data["scen"][self.plan]["label"]
        sd = data["schem"]["sets"][version]
        self.sd, self.P = sd, np.array([n[:2] for n in sd["nodes"]], float)
        eid = {(e[0], e[1]): i for i, e in enumerate(sd["edges"])}
        self.lines = []
        for ln in data["scen"][self.plan]["lines"]:
            path = sd["paths"][self.plan].get(ln["id"])
            if ln["mode"] not in W or not path or min(s[0] for s in ln["segs"]) > year:
                continue
            nodes, stop_at = path
            runs, k0 = [], None                          # the stretches open by the year
            for k, s in enumerate(ln["segs"] + [[9999]]):
                if s[0] <= year and k0 is None:
                    k0 = k
                elif s[0] > year and k0 is not None:
                    runs.append((k0, k))
                    k0 = None
            self.lines.append({"id": ln["id"], "name": ln["name"], "mode": ln["mode"], "color": readable(ln["color"]),
                               "first": min(s[0] for s in ln["segs"]), "last": max(s[0] for s in ln["segs"]), "runs": runs,
                               "nodes": nodes, "stop_at": stop_at, "stops": [nodes[j] for a, b in runs for j in stop_at[a:b + 1]]})
        edge = lambda a, b: eid.get((min(a, b), max(a, b)))  # noqa: E731
        on = collections.defaultdict(set)
        for ln in self.lines:
            for a, b in ln["runs"]:
                for i in range(ln["stop_at"][a], ln["stop_at"][b]):
                    on[edge(ln["nodes"][i], ln["nodes"][i + 1])].add(ln["id"])
        slots = {e: [x for x in sd["edges"][e][3] if x in ls] for e, ls in on.items()}
        ports = collections.defaultdict(list)
        self.serves = collections.defaultdict(list)     # node -> lines that stop there
        self.ends = collections.defaultdict(list)       # node -> lines that end there
        for ln in self.lines:
            ln["pts"] = []
            for a, b in ln["runs"]:
                pieces = []
                stops = set(ln["stop_at"][a:b + 1])
                for i in range(ln["stop_at"][a], ln["stop_at"][b]):
                    u, w = ln["nodes"][i], ln["nodes"][i + 1]
                    e = edge(u, w)
                    s, E = slots[e], sd["edges"][e]
                    d = (s.index(ln["id"]) - (len(s) - 1) / 2) * sd["pitch"] * (1 if E[0] == u else -1)
                    pts = [self.P[u]] + ([np.array(E[2], float)] if E[2] else []) + [self.P[w]]
                    legs = [(p, q, d) for p, q in zip(pts, pts[1:])]
                    for at, v, (p, q, _), c in ((i, u, legs[0], self.P[u]), (i + 1, w, legs[-1], self.P[w])):
                        if at in stops:
                            t = (q - p) / max(np.linalg.norm(q - p), 1e-9)
                            ports[v].append(c + np.array([t[1], -t[0]]) * d)
                    pieces += legs
                ln["pts"].append(_offset(pieces))
                for v in (ln["nodes"][ln["stop_at"][a]], ln["nodes"][ln["stop_at"][b]]):
                    if ln["nodes"][0] != ln["nodes"][-1] and ln["id"] not in self.ends[v]:
                        self.ends[v].append(ln["id"])
            for v in dict.fromkeys(ln["stops"]):
                self.serves[v].append(ln["id"])
        self.stations = sorted(self.serves)
        # (a line that changes lanes at a stop of its own: a dot, not an interchange's capsule)
        self.hull = {v: _marker(ports[v] if len(self.serves[v]) > 1 else [np.mean(ports[v], 0)]) for v in self.stations}
        stop_sids = {s for v in self.stations for s in sd["nodes"][v][2]}
        served = set(data["scen"][self.plan].get("stPiece") or stop_sids) or stop_sids
        self.name = {}
        for v in self.stations:
            sids = [s for s in sd["nodes"][v][2] if s in served] or sd["nodes"][v][2]
            names = list(dict.fromkeys(data["stations"][s][0] for s in sids if s in data["stations"]))
            self.name[v] = " · ".join(names) if len(sd["nodes"][v][2]) > 1 and names else sd["nodes"][v][3]
        self.walks = [(a, b) for a, b, far, *_ in sd["transfers"] if not far and a in self.serves and b in self.serves]
        self.by = {ln["id"]: ln for ln in self.lines}


def _offset(pieces):
    """The polyline beside consecutive legs (p, q, d): d to the left of travel (schematic.js offsetPolyline)."""
    out = []
    T = lambda p, q: (q - p) / max(float(np.linalg.norm(q - p)), 1e-9)  # noqa: E731
    for i, (p, q, d) in enumerate(pieces):
        t = T(p, q)
        n = np.array([t[1], -t[0]])
        if i == 0:
            out.append(p + n * d)
        if i == len(pieces) - 1:
            out.append(q + n * d)
            break
        p2, q2, d2 = pieces[i + 1]
        u = T(p2, q2)
        m = np.array([u[1], -u[0]])
        a, b = q + n * d, p2 + m * d2
        cr = t[0] * u[1] - t[1] * u[0]
        if abs(cr) < 1e-6:
            if abs(d - d2) < 1e-6:
                out.append(a)
            else:
                s = min(0.35, float(np.linalg.norm(q - p)) / 3, float(np.linalg.norm(q2 - p2)) / 3)
                out += [a - t * s, b + u * s]
        else:
            s = ((b[0] - a[0]) * u[1] - (b[1] - a[1]) * u[0]) / cr
            x = a + t * s
            if np.linalg.norm(x - q) > 4 * max(abs(d), abs(d2)) + 0.05:
                out += [a, b]
            else:
                out.append(x)
    return np.array(out)


def _marker(pts):
    """The corners of the smallest octilinear box around where the lines cross a station (schematic.js marker)."""
    pts, best = np.array(pts), None
    for k, (ux, uy) in enumerate(AXES):
        a, b = pts @ (ux, uy), pts @ (-uy, ux)
        a0, a1, b0, b1 = a.min(), a.max(), b.min(), b.max()
        if a1 - a0 < 0.04:
            a0 = a1 = (a0 + a1) / 2
        if b1 - b0 < 0.04:
            b0 = b1 = (b0 + b1) / 2
        area = (a1 - a0 + 2 * R_ST) * (b1 - b0 + 2 * R_ST) + (k % 2) * 1e-3
        if best is None or area < best[0] - 1e-9:
            best = (area, [(x * ux - y * uy, x * uy + y * ux) for x, y in ((a0, b0), (a1, b0), (a1, b1), (a0, b1))])
    out = []
    for p in best[1]:
        if all(abs(p[0] - q[0]) + abs(p[1] - q[1]) > 1e-6 for q in out):
            out.append(p)
    return np.array(out)


# ---------------------------------------------------------------- labels
def _wraps(name, most=3):
    """A name on one line, and the evenest ways to set it on two and three (broken after a slash
    or at a space, never leaving a slash or dot at the start of a line)."""
    words, out = re.split(r" |(?<=[^ /]/)(?=[^ /])", name), [[name]]
    where = list(itertools.accumulate([0] + words, lambda at, t: name.index(t, at) + len(t)))
    breaks = [i for i in range(1, len(words)) if words[i] not in ("/", "·", "-", "&") and not (words[i - 1] in ("M", "N", "S", "E", "W", "St"))]
    lines = lambda cut: [name[where[a]:where[b]].strip() for a, b in zip((0,) + cut, cut + (len(words),))]  # noqa: E731
    for n in range(1, most):
        opts = [lines(c) for c in itertools.combinations(breaks, n)]
        if opts:
            best = min(opts, key=lambda o: (max(map(len, o)) - 1.5 * sum(x.endswith(("/", " ·")) for x in o[:-1]), len(o[0])))
            if max(map(len, best)) < 0.85 * max(map(len, out[-1])):
                out.append(best)
    return out


def _rect(cx, cy, hw, hh, deg):
    """(centre, half width, half height, direction) as one row."""
    a = math.radians(deg)
    return (cx, cy, hw, hh, math.cos(a), math.sin(a))


def _overlap(A, B, pad=0.0):
    """Whether rows of rectangles A (n) and B (m) overlap: an n x m matrix (separating axes)."""
    d = B[None, :, :2] - A[:, None, :2]
    hit = np.ones((len(A), len(B)), bool)
    au, bu = A[:, None, 4:6], B[None, :, 4:6]
    dot, crs = (au * bu).sum(-1), au[..., 0] * bu[..., 1] - au[..., 1] * bu[..., 0]
    for o, own, oth in ((au, A[:, None], B[None]), (bu, B[None], A[:, None])):
        along, across = (d * o).sum(-1), d[..., 1] * o[..., 0] - d[..., 0] * o[..., 1]
        hit &= np.abs(along) < own[..., 2] + oth[..., 2] * np.abs(dot) + oth[..., 3] * np.abs(crs) + pad
        hit &= np.abs(across) < own[..., 3] + oth[..., 2] * np.abs(crs) + oth[..., 3] * np.abs(dot) + pad
    return hit


class Labels:
    """Places a label at each station of a drawing at k points per layout unit: size in points;
    within: (x0, y0, x1, y1) in points, where they must stay; blocks: rectangles they must
    keep off; may_skip: stations named elsewhere, which may go without."""
    GAP = 2.2
    SKIP = 40.0

    def __init__(self, net, k, size, fonts, within, stations=None, blocks=(), may_skip=()):
        self.net, self.k, self.size, self.fonts, self.within = net, k, size, fonts, within
        self.stations = list(net.stations if stations is None else stations)
        # everything a name must not sit on, as rectangles: tracks, station markers, other blocks
        R, self.track = [], []
        for ln in net.lines:
            for pts in ln["pts"]:
                for p, q in zip(pts * k, pts[1:] * k):
                    L = float(np.linalg.norm(q - p))
                    if L > 1e-6:
                        R.append(_rect(*(p + q) / 2, L / 2, W[ln["mode"]] * k / 2, math.degrees(math.atan2(*(q - p)[::-1]))))
        self.tracks = np.array(R)
        self.marks = np.array([self._box(v) for v in net.stations])
        self.mark_of = {v: i for i, v in enumerate(net.stations)}
        self.blocks = np.array(blocks).reshape(-1, 6)
        self.cands = {v: self._candidates(v) for v in self.stations}
        for v in may_skip:
            x, y = self.net.hull[v].mean(0) * k
            no = _rect(x, y - 1e7, 0, 0, 0)
            self.cands[v].append(dict(rect=no, bar=no, lines=[], deg=0, align="l", pills=[], side=None, cost=self.SKIP * (1 + (len(net.serves[v]) > 1))))
        self._conflicts()

    def _box(self, v):
        h = self.net.hull[v] * self.k
        r = (R_ST + 0.05) * self.k
        c = h.mean(0)
        if len(h) == 1:
            return _rect(*c, r, r, 0)
        e = h[1] - h[0]
        w = 0.0 if len(h) == 2 else float(np.linalg.norm(h[2] - h[1]))
        return _rect(*c, float(np.linalg.norm(e)) / 2 + r, w / 2 + r, math.degrees(math.atan2(e[1], e[0])))

    def font(self, v):
        return "Name-Bold" if len(self.net.serves[v]) > 1 else "Name"

    def _candidates(self, v):
        """[{rect, lines, pos, deg, align, pills, cost}]: pos is where the text starts (baseline box corner)."""
        net, sz, k = self.net, self.size, self.k
        box, (x, y) = self.marks[self.mark_of[v]], self.net.hull[v].mean(0) * self.k
        pills = [net.by[i] for i in net.ends[v]]
        ph = sz * 1.25
        out = []
        for lines in _wraps(net.name[v]):
            n = len(lines)
            w = max(self.fonts.width(t, self.font(v), sz) for t in lines)
            pw = max([self.fonts.width(p["name"], "Pill", sz * 0.86) + sz * 0.9 for p in pills] or [0])
            lh = sz * 1.06
            h = n * lh + len(pills) * (ph + 1.5)
            w = max(w, pw)
            extra = 0.9 * (n - 1)
            # level names: (direction, cost, alignment)
            for dx, dy, c, al in ((1, 0, 0, "l"), (-1, 0, 0, "r"), (0, -1, 1.4, "c"), (0, 1, 1.4, "c"), (1, -1, 1.6, "l"), (1, 1, 1.6, "l"),
                                  (-1, -1, 1.6, "r"), (-1, 1, 1.6, "r")):
                for push in (0.0, 0.35, 0.8, 1.4):
                    r = self._beside(box, x, y, w, h, 0, dx, dy, push * sz)
                    out.append(dict(rect=r, lines=lines, deg=0, align=al, pills=pills, side=(dx, dy, 0), cost=c + extra + 4.0 * push))
            # past the tracks beside it, on a leader
            for dx, al in ((1, "l"), (-1, "r")):
                for far in np.arange(0.9, 5.0, 0.2):
                    for dy in (0, -1, 1):
                        x1 = box[0] + dx * far * k
                        y1 = box[1] + dy * 0.45 * k
                        r = _rect(x1 + dx * (w / 2 + 2), y1, w / 2, h / 2, 0)
                        out.append(dict(rect=r, lines=lines, deg=0, align=al, pills=pills, side=(dx, 0, 1), cost=9.0 + extra + 2.5 * far + abs(dy),
                                        lead=((box[0], box[1]), (x1, y1))))
            # or away from a crowded crossing, on a slanted or upright one
            for t in np.arange(0.7, 3.2, 0.2):
                for dx, dy, al in ((1, 1, "l"), (1, -1, "l"), (-1, 1, "r"), (-1, -1, "r"), (0, 1, "c"), (0, -1, "c")):
                    x1, y1 = box[0] + dx * t * k, box[1] + dy * t * k
                    r = _rect(x1 + dx * (w / 2 + 2), y1 + (0 if dx else dy * (h / 2 + 1)), w / 2, h / 2, 0)
                    out.append(dict(rect=r, lines=lines, deg=0, align=al, pills=pills, side=(dx, dy, 1), cost=10.0 + extra + 3.5 * t,
                                    lead=((box[0], box[1]), (x1, y1))))
            if pills or n == 3:
                continue
            # slanted names: up to the right from the station, or up to it from the left; and the other way
            for deg, c in ((-45, 2.2), (45, 3.0)):
                for end, al in ((1, "l"), (-1, "r")):
                    for push in (0.0, 0.5):
                        r = self._beside(box, x, y, w, h, deg, end, 0, push * sz)
                        out.append(dict(rect=r, lines=lines, deg=deg, align=al, pills=[], side=(end, 0, deg), cost=c + extra + 3.0 * push))
        for c in out:
            c["bar"] = self._bar(c.get("lead"), (x, y))
        A, B = (np.array([c[q] for c in out]) for q in ("rect", "bar"))
        # on a track or a station
        near = lambda B: B[(np.abs(B[:, 0] - x) < 600) & (np.abs(B[:, 1] - y) < 600)]  # noqa: E731
        T = self.tracks[np.hypot(self.tracks[:, 0] - x, self.tracks[:, 1] - y) < self.tracks[:, 2] + 400]
        M = np.delete(self.marks, self.mark_of[v], 0)
        cost = np.array([c["cost"] for c in out])
        cost = cost + 60.0 * _overlap(A, T, 0.06 * sz).sum(1) + 8.0 * (_overlap(A, T, 0.22 * sz).any(1))
        cost += 120.0 * _overlap(A, M, 0.1 * sz).sum(1) + 6.0 * _overlap(A, M, 0.45 * sz).sum(1)
        cost += 120.0 * _overlap(B, M, 0.15 * sz).sum(1)
        along = np.abs(B[:, None, 4] * T[None, :, 4] + B[:, None, 5] * T[None, :, 5]) > 0.95       # a leader lost on a track it runs along
        cost += 25.0 * (_overlap(B, T, 0.0).astype(bool) & along).any(1)
        other = ~_overlap(self.marks[[self.mark_of[v]]], T, 0.0).astype(bool)[0]
        cost += 12.0 * (_overlap(B, T, 0.0).astype(bool) & other[None]).any(1)        # ... or over a line the station isn't on
        cost += 80.0 * _overlap(A, self.marks[[self.mark_of[v]]], 0.0).sum(1)
        if len(self.blocks):
            cost += 200.0 * _overlap(A, near(self.blocks), 0.3 * sz).sum(1)
        x0, y0, x1, y1 = self.within
        ex = A[:, 2] * np.abs(A[:, 4]) + A[:, 3] * np.abs(A[:, 5])
        ey = A[:, 2] * np.abs(A[:, 5]) + A[:, 3] * np.abs(A[:, 4])
        cost += 400.0 * ((A[:, 0] - ex < x0) | (A[:, 0] + ex > x1) | (A[:, 1] - ey < y0) | (A[:, 1] + ey > y1))
        for c, t in zip(out, cost):
            c["cost"] = float(t)
        out.sort(key=lambda c: c["cost"])
        return out[:80]

    def _bar(self, lead, at):
        """A leader as a thin rectangle (one far away and of no size for none)."""
        if lead is None:
            return _rect(at[0], at[1] - 1e7, 0, 0, 0)
        (x0, y0), (x1, y1) = lead
        return _rect((x0 + x1) / 2, (y0 + y1) / 2, math.hypot(x1 - x0, y1 - y0) / 2, 0.6, math.degrees(math.atan2(y1 - y0, x1 - x0)))

    def _beside(self, box, x, y, w, h, deg, dx, dy, push):
        """The rectangle of a w x h label on side (dx, dy) of a station (in the label's own axes), touching its
        marker but for a gap."""
        a = math.radians(deg)
        ux, uy = math.cos(a), math.sin(a)
        bx, by = box[0], box[1]
        # the marker's half extents along the label's axes
        c, s = abs(box[4] * ux + box[5] * uy), abs(box[4] * uy - box[5] * ux)
        ex, ey = box[2] * c + box[3] * s, box[2] * s + box[3] * c
        g = self.GAP + push
        if dx and dy:
            g *= 0.6
        ox = dx * (ex + g + w / 2)
        oy = dy * (ey + (g if not dx else -0.15 * self.size) + h / 2)
        return _rect(bx + ox * ux - oy * uy, by + ox * uy + oy * ux, w / 2, h / 2, deg)

    def _conflicts(self):
        """self.clash[i][j]: the cost of each pair of places of stations i and j."""
        vs = self.stations
        rects = np.vstack([np.array([c["rect"] for c in self.cands[v]]) for v in vs])
        start = np.cumsum([0] + [len(self.cands[v]) for v in vs])
        bars = np.vstack([np.array([c["bar"] for c in self.cands[v]]) for v in vs])
        reach = np.hypot(rects[:, 2], rects[:, 3])
        unary = np.array([c["cost"] for v in vs for c in self.cands[v]])
        clash = [dict() for _ in vs]
        centre = np.array([self.net.hull[v].mean(0) * self.k for v in vs])
        out = np.hypot(*(rects[:, :2] - np.repeat(centre, np.diff(start), 0)).T) + reach
        far = np.array([max(o[o < 1e5]) for o in np.split(out, start[1:-1])])
        for i in range(len(vs)):
            for j in range(i + 1, len(vs)):
                if np.hypot(*(centre[i] - centre[j])) > far[i] + far[j]:
                    continue
                A, B = rects[start[i]:start[i + 1]], rects[start[j]:start[j + 1]]
                C, D = bars[start[i]:start[i + 1]], bars[start[j]:start[j + 1]]
                m = 150.0 * (_overlap(A, B, 0.12 * self.size) | _overlap(A, D, 0.1 * self.size) | _overlap(C, B, 0.1 * self.size) | _overlap(C, D)) + 3.0 * _overlap(A, B, 0.5 * self.size)
                if m.any():
                    clash[i][j], clash[j][i] = m, m.T
        # neighbours along a line lie the same way
        at = {v: i for i, v in enumerate(vs)}
        pairs = collections.Counter()
        for ln in self.net.lines:
            for a, b in zip(ln["stops"], ln["stops"][1:]):
                if a in at and b in at and a != b:
                    pairs[tuple(sorted((at[a], at[b])))] = 1
        for i, j in pairs:
            S = [[c["side"] for c in self.cands[vs[q]]] for q in (i, j)]
            m = np.array([[0.0 if s == t or not s or not t else 0.8 if s[2] == t[2] and s[0] == t[0] else 2.0 for t in S[1]] for s in S[0]])
            clash[i][j] = clash[i].get(j, 0) + m
            clash[j][i] = clash[i][j].T
        self.clash, self.own = clash, np.split(unary, start[1:-1])

    def place(self, seeds=range(1, 9), sweeps=160):
        """{station: the candidate chosen}. Each in turn takes its best place given the others',
        in random order, with noise that dies away; the best of it all is kept."""
        cost, pick = min(self._search(s, sweeps) for s in seeds)
        vs, own, clash = self.stations, self.own, self.clash
        self.cost = cost
        self.bad = [vs[i] for i in range(len(vs)) if own[i][pick[i]] >= 60 and self.cands[vs[i]][pick[i]]["lines"] or any(m[pick[i], pick[j]] >= 150 for j, m in clash[i].items())]
        return {v: self.cands[v][pick[i]] for i, v in enumerate(vs) if self.cands[v][pick[i]]["lines"]}

    def _search(self, seed, sweeps):
        vs, own, clash = self.stations, self.own, self.clash
        rng = random.Random(seed)
        nrng = np.random.default_rng(seed)
        pick = [0] * len(vs)

        def total():
            return sum(own[i][pick[i]] + 0.5 * sum(m[pick[i], pick[j]] for j, m in clash[i].items()) for i in range(len(vs)))
        best = (float("inf"), None)
        for s in range(sweeps):
            heat = 6.0 * max(0.0, 1 - s / (0.7 * sweeps)) ** 2
            order = list(range(len(vs)))
            rng.shuffle(order)
            for i in order:
                c = own[i].copy()
                for j, m in clash[i].items():
                    c += m[:, pick[j]]
                if heat:
                    c += nrng.exponential(heat, len(c))
                pick[i] = int(c.argmin())
            t = total()
            if t < best[0]:
                best = (t, pick[:])
        return best


# ---------------------------------------------------------------- drawing
class Fonts:
    FILES = {"Name": "Barlow-500", "Name-Bold": "Barlow-600", "Text": "Barlow-400", "Pill": "Barlow-600",
             "Water": "Barlow-500", "Head": "BarlowCondensed-700", "City": "BarlowCondensed-600"}

    def __init__(self):
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        self.m = pdfmetrics
        for name, f in self.FILES.items():
            pdfmetrics.registerFont(TTFont(name, config.path("data", "fonts", f + ".ttf")))

    def width(self, text, font, size):
        return self.m.stringWidth(text, font, size)


class Page:
    """A reportlab canvas with y growing down."""
    def __init__(self, path, w, h, fonts, title):
        from reportlab.pdfgen import canvas
        self.w, self.h, self.fonts = w, h, fonts
        self.c = canvas.Canvas(path, pagesize=(w, h), pageCompression=1, initialFontName="Name")
        self.c.setTitle(title)
        self.c.setSubject("Speculative; not an official plan")

    def path(self, pts, closed=False):
        p = self.c.beginPath()
        p.moveTo(pts[0][0], self.h - pts[0][1])
        for q in pts[1:]:
            p.lineTo(q[0], self.h - q[1])
        if closed:
            p.close()
        return p

    def line(self, pts, color, width, dash=None, cap=1):
        c = self.c
        c.setStrokeColor(color)
        c.setLineWidth(width)
        c.setLineCap(cap)
        c.setLineJoin(1)
        c.setDash(*dash) if dash else c.setDash()
        pts = list(pts)
        if len(pts) == 1:
            pts = [pts[0], (pts[0][0] + 0.01, pts[0][1])]
        c.drawPath(self.path(pts), stroke=1, fill=0)

    def area(self, pts, color):
        self.c.setFillColor(color)
        self.c.drawPath(self.path(pts, True), stroke=0, fill=1)

    def box(self, x, y, w, h, fill=None, stroke=None, width=1, r=0, dash=None):
        c = self.c
        if fill:
            c.setFillColor(fill)
        if stroke:
            c.setStrokeColor(stroke)
            c.setLineWidth(width)
            c.setDash(*dash) if dash else c.setDash()
        c.roundRect(x, self.h - y - h, w, h, r, stroke=int(bool(stroke)), fill=int(bool(fill)))

    def text(self, x, y, s, font, size, color=INK, align="l", space=0, deg=0, halo=None):
        """Text with its baseline at y."""
        c = self.c
        w = self.fonts.width(s, font, size) + space * max(len(s) - 1, 0)
        c.saveState()
        c.translate(x, self.h - y)
        c.rotate(-deg)
        t = c.beginText(-w * {"l": 0, "c": 0.5, "r": 1}[align], 0)
        t.setFont(font, size)
        t.setCharSpace(space)
        t.setFillColor(color)
        t.textOut(s)
        c.drawText(t)
        c.restoreState()
        return w


class Drawing:
    """The diagram (or a part of it) on the page: at k points per layout unit, layout point
    `at` at page point `to`, clipped to the page rectangle clip."""
    def __init__(self, page, net, k, at, to, clip, size):
        self.page, self.net, self.k, self.size, self.clip = page, net, k, size, clip
        self.o = np.array(to, float) - np.array(at, float) * k

    def xy(self, P):
        return np.asarray(P, float) * self.k + self.o

    def network(self):
        pg, net, k = self.page, self.net, self.k
        c = pg.c
        for lk in net.sd["lakes"]:
            pg.area(self.xy(lk["p"]), WATER)
        for r in net.sd["rivers"]:
            pg.line(self.xy(r["p"]), WATER, RIVER * k)
        for ln in sorted(net.lines, key=lambda x: ORDER[x["mode"]]):
            w = W[ln["mode"]] * k
            for pts in ln["pts"]:
                pg.line(self.xy(pts), ln["color"], w)
                if ln["mode"] == "commuter":
                    pg.line(self.xy(pts), PAPER, w * 0.36, dash=([0.5 * k, 0.3 * k], 0), cap=0)
        box = {v: self.xy(net.hull[v]) for v in net.stations}
        for a, b in net.walks:
            for color, w in ((INK, 0.24), (PAPER, 0.12)):
                pg.line([box[a].mean(0), box[b].mean(0)], color, w * k)
        for v in net.stations:
            self.station(v)
        c.setDash()

    def station(self, v):
        pg, k, box = self.page, self.k, self.xy(self.net.hull[v])
        r = 2 * R_ST * k
        for color, w in ((INK, r + (0.15 if len(self.net.serves[v]) > 1 else 0.10) * k), (PAPER, r)):
            if len(box) > 2:
                pg.area(box, color)
            pg.line(list(box) + ([box[0]] if len(box) > 2 else []), color, w)

    def labels(self, placed):
        pg, sz = self.page, self.size
        for v, L in placed.items():          # leaders first: over the tracks, under the stations they start from
            if L.get("lead"):
                a, b = (np.array(q) + self.o for q in L["lead"])
                pg.line([a, b], PAPER, 3.0)
                pg.line([a, b], INK, 0.9)
                self.station(v)
        for v, L in placed.items():
            cx, cy, hw, hh, ux, uy = L["rect"]
            cx, cy = cx + self.o[0], cy + self.o[1]
            font = "Name-Bold" if len(self.net.serves[v]) > 1 else "Name"
            lx = {"l": -hw, "c": 0, "r": hw}[L["align"]]
            y = -hh
            for t in L["lines"]:
                b = y + 0.80 * sz          # baseline
                pg.text(cx + lx * ux - b * uy, cy + lx * uy + b * ux, t, font, sz, INK, L["align"], deg=L["deg"])
                y += 1.06 * sz
            for p in L["pills"]:
                s = 0.86 * sz
                w = pg.fonts.width(p["name"], "Pill", s) + 0.9 * sz
                x = cx + {"l": -hw, "c": -w / 2, "r": hw - w}[L["align"]]
                pg.box(x, cy + y + 1.5, w, 1.25 * sz, fill=p["color"], r=0.625 * sz)
                pg.text(x + w / 2, cy + y + 1.5 + 0.93 * sz, p["name"], "Pill", s, "#ffffff" if _dark(p["color"]) else INK, "c")
                y += 1.25 * sz + 1.5


def _dark(color):
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    return 0.299 * r + 0.587 * g + 0.114 * b < 165


def _clipped(page, x, y, w, h, r, draw):
    page.c.saveState()
    p = page.c.beginPath()
    p.roundRect(x, page.h - y - h, w, h, r)
    page.c.clipPath(p, stroke=0, fill=0)
    draw()
    page.c.restoreState()


# ---------------------------------------------------------------- names of places and water
def free_spot(size, near, blocks, within, reach, deg=0, step=6.0):
    """The centre nearest to `near` where a size (w, h) rectangle clears every block, or None."""
    n = int(reach / step)
    g = np.arange(-n, n + 1) * step
    C = np.array([(near[0] + x, near[1] + y) for x in g for y in g if math.hypot(x, y * 1.5) <= reach])
    R = np.array([_rect(x, y, size[0] / 2, size[1] / 2, deg) for x, y in C])
    ok = (C[:, 0] - size[0] / 2 > within[0]) & (C[:, 0] + size[0] / 2 < within[2]) & (C[:, 1] - size[1] / 2 > within[1]) & (C[:, 1] + size[1] / 2 < within[3])
    R, C = R[ok], C[ok]
    B = blocks[np.hypot(blocks[:, 0] - near[0], blocks[:, 1] - near[1]) < blocks[:, 2] + reach + size[0]]
    free = ~_overlap(R, B, 4.0).any(1)
    if not free.any():
        return None
    C = C[free]
    return C[np.hypot(C[:, 0] - near[0], (C[:, 1] - near[1]) * 1.5).argmin()]


def taken(draw, placer, placed):
    """Everything drawn so far, as rectangles on the page."""
    R = [placer.tracks, placer.marks] + ([np.array([c["rect"] for c in placed.values()])] if placed else [])
    R = np.vstack(R).copy()
    R[:, :2] += draw.o
    return R


def water_names(page, draw, blocks, within, size):
    """Each river's name in its band, where the longest straight stretches are clear; each lake's on it or beside it."""
    def fits(r):
        ex, ey = r[2] * abs(r[4]) + 14, r[2] * abs(r[5]) + 14
        return not _overlap(np.array([r]), blocks, 2.0).any() and within[0] + ex < r[0] < within[2] - ex and within[1] + ey < r[1] < within[3] - ey
    rivers = {r["n"]: np.array(r["p"], float) for r in draw.net.sd["rivers"]}
    parts = []
    for name, P in rivers.items():
        if name == "West Fork Trinity River" and "Elm Fork Trinity River" in rivers:     # the Trinity from where the forks meet
            j = int(np.linalg.norm(_dense(P) - rivers["Elm Fork Trinity River"][-1], axis=1).argmin())
            parts += [(name, _dense(P)[:j + 1]), ("Trinity River", _dense(P)[j:])]
        else:
            parts.append((name, _dense(P)))
    for name, P in parts:
        w = page.fonts.width(name, "Water", size) + 0.6 * size * (len(name) - 1) * 0.15
        done = []
        Q = draw.xy(P)
        n = max(int(w / draw.k / 0.25) + 1, 2)
        for i in range(0, len(Q) - n, 2):
            a, b = Q[i], Q[i + n]
            mid = Q[i:i + n + 1]
            d = b - a
            if np.abs((mid - a) @ np.array([-d[1], d[0]]) / max(np.linalg.norm(d), 1e-9)).max() > 1.0:
                continue
            deg = math.degrees(math.atan2(d[1], d[0]))
            deg = deg - 180 if deg > 90.5 else deg + 180 if deg <= -90.5 else deg
            deg = -90.0 if abs(deg - 90) < 1 else deg
            c = (a + b) / 2
            r = _rect(*c, w / 2 + 8, size / 2, deg)
            if fits(r) and all(np.hypot(*(c - q)) > 1500 for q in done):
                done.append(c)
                t = math.radians(deg)
                page.text(c[0] - 0.33 * size * math.sin(t), c[1] + 0.33 * size * math.cos(t), name, "Water", size, WATER_INK, "c", space=0.09 * size, deg=deg)
                blocks = np.vstack([blocks, [r]])
    for lk in draw.net.sd["lakes"]:
        c = draw.xy(lk["p"]).mean(0)
        if not (within[0] < c[0] < within[2] and within[1] < c[1] < within[3]):
            continue
        lines = min(([lk["n"]], lk["n"].rsplit(" ", 1)), key=lambda q: abs(len(q) - 2))
        w, h = max(page.fonts.width(t, "Water", size) for t in lines), 1.1 * size * len(lines)
        at = free_spot((w, h), c, blocks, within, 90 if lk["a"] > 3 else 50)
        if at is None:
            continue
        for i, t in enumerate(lines):
            page.text(at[0], at[1] - h / 2 + (i + 0.82) * 1.1 * size, t, "Water", size, WATER_INK, "c")
        blocks = np.vstack([blocks, [_rect(*at, w / 2, h / 2, 0)]])
    return blocks


def _dense(P, step=0.25):
    """Points evenly along a polyline."""
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    t = np.arange(0, s[-1], step)
    return np.stack([np.interp(t, s, P[:, 0]), np.interp(t, s, P[:, 1])], 1)


# ---------------------------------------------------------------- the poster
K, SIZE = 32.0, 12.0                # points per layout unit, and the names' size, on the main map
PANELS = (                          # enlargements: title, the stations at the left, top, right and bottom of the part shown
                                    # (and how far past them it goes, in layout units), which side of the page, width
    ("Downtown Dallas", (("Commerce / Fort Worth Avenue", 0.5), ("Central / Hall", 0.7), ("Deep Ellum", 1.1), ("Union Station", 1.2)), "right", 900),
    ("Downtown Fort Worth", (("TCU", 0.5), ("Courthouse", 1.0), ("Trinity Bluff", 0.5), ("La Gran Plaza", 0.6)), "left", 900),
)
MARGIN = 54.0
KEY = 2590.0, 2366.0                # the line key's top left corner; it runs to the margins


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default=config.path("docs", "dfw-rail-poster.pdf"))
    ap.add_argument("--year", type=int, default=2100)
    ap.add_argument("--page", default=config.path("docs", "map.html"), help="the map page to take the diagram from")
    a = ap.parse_args()
    with open(a.page, encoding="utf-8") as f:
        data = page_data(f.read())
    missing = poster(data, a.year, a.out)
    print(f"wrote {a.out}")
    if missing:
        sys.exit("no room for: " + ", ".join(missing))


def enlarged(net, ends):
    """The part of the layout (x0, y0, x1, y1) between the four stations of a panel."""
    at = {name: net.P[v] for v, name in net.name.items() if v in set(net.stations)}
    (a, da), (b, db), (c, dc), (d, dd) = ends
    return at[a][0] - da, at[b][1] - db, at[c][0] + dc, at[d][1] + dd


def poster(data, year, out, w=60 * 72.0, h=42 * 72.0):
    """Writes the poster; returns the names of stations it has no clear place for (to be none)."""
    net, fonts = Net(data, year), Fonts()
    page = Page(out, w, h, fonts, f"DFW rail diagram, {year}")
    P = net.P[net.stations]
    top = 210.0
    lo, hi = P.min(0), P.max(0)
    k = min(K, (h - MARGIN - 24 - top - 70) / (hi[1] - lo[1]))
    panels = [(title, enlarged(net, ends), side, pw) for title, ends, side, pw in PANELS]
    main_ = Drawing(page, net, k, (lo[0], lo[1]), (MARGIN + 215, top + 70), None, SIZE)
    for _, (x0, y0, x1, y1), *_ in panels:        # the parts enlarged, on a faint tint
        a, b = main_.xy((x0, y0)), main_.xy((x1, y1))
        page.box(*a, *(b - a), fill=TINT, r=10)
    _clipped(page, 0, top - 11, w, h - top + 11, 0, main_.network)

    # where the panels go, and the part of the main map each enlarges
    frames, blocks = [], []
    for title, (x0, y0, x1, y1), side, pw in panels:
        k = pw / (x1 - x0)
        ph = (y1 - y0) * k
        px, py = (w - MARGIN - pw if side == "right" else MARGIN), top + 34
        frames.append((title, (x0, y0, x1, y1), k, px, py, pw, ph))
        blocks.append(_rect(px + pw / 2 - main_.o[0], py + ph / 2 - main_.o[1], pw / 2 + 6, ph / 2 + 30, 0))
    bw, bh = w - MARGIN - KEY[0], h - MARGIN - KEY[1]
    blocks.append(_rect(KEY[0] + bw / 2 - main_.o[0], KEY[1] + bh / 2 - main_.o[1], bw / 2 + 6, bh / 2 + 6, 0))
    inside = {v for v in net.stations for f in frames if f[1][0] < net.P[v][0] < f[1][2] and f[1][1] < net.P[v][1] < f[1][3]}
    within = (MARGIN - main_.o[0], top - main_.o[1], w - MARGIN - main_.o[0], h - MARGIN - main_.o[1])

    # the main map: every name outside the downtowns, and as many as fit inside them
    lab = Labels(net, main_.k, SIZE, fonts, within, None, blocks, inside)
    placed = lab.place()
    missing = [net.name[v] for v in lab.bad]
    missing += [f"{net.name[v]} (covered)" for v in net.stations if _overlap(lab.marks[[lab.mark_of[v]]], lab.blocks, 0.0).any()]
    only = {v for v in net.stations if v not in placed}       # named in a panel alone
    main_.labels(placed)
    used = np.vstack([taken(main_, lab, placed), [np.array(b) + np.r_[main_.o, 0, 0, 0, 0] for b in blocks]])
    for title, (x0, y0, x1, y1), *_ in frames:
        a, b = main_.xy((x0, y0)), main_.xy((x1, y1))
        t = f"{title}: see enlargement"
        tw = fonts.width(t, "Name", SIZE)
        at = free_spot((tw + 8, SIZE * 1.3), (a[0] + tw / 2 + 12, b[1] + SIZE), used, (MARGIN, top, w - MARGIN, h - MARGIN), 400)
        if at is not None:
            page.text(at[0], at[1] + 0.33 * SIZE, t, "Name", SIZE, MUTED, "c")
            used = np.vstack([used, [_rect(*at, tw / 2 + 4, SIZE * 0.65, 0)]])

    # the panels
    for title, (x0, y0, x1, y1), k, px, py, pw, ph in frames:
        d = Drawing(page, net, k, (x0, y0), (px, py), None, SIZE * 1.22)
        part = [v for v in net.stations if x0 + 0.2 < net.P[v][0] < x1 - 0.2 and y0 + 0.2 < net.P[v][1] < y1 - 0.2]
        page.box(px, py, pw, ph, fill=PAPER, r=14)
        L = Labels(net, k, d.size, fonts, (px + 8 - d.o[0], py + 8 - d.o[1], px + pw - 8 - d.o[0], py + ph - 8 - d.o[1]), part)
        got = L.place()
        missing += [f"{net.name[v]} ({title})" for v in L.bad]

        def draw():
            d.network()
            d.labels(got)
            water_names(page, d, taken(d, L, got), (px, py, px + pw, py + ph), SIZE)
        _clipped(page, px, py, pw, ph, 14, draw)
        page.box(px, py, pw, ph, stroke=INK, width=1.6, r=14)
        page.text(px + 2, py - 10, title, "Head", 26, INK)
        page.text(px + pw - 2, py - 10, f"Enlarged {k / main_.k:.1f} times", "Text", 13, MUTED, "r")
        only -= set(got)
    missing += [net.name[v] for v in only]

    used = water_names(page, main_, used, (MARGIN, top, w - MARGIN, h - MARGIN), 11.5)
    for t, x, y, _ in net.sd["labels"]:
        t = t.upper()
        sz = 27
        tw = fonts.width(t, "City", sz) + 0.16 * sz * (len(t) - 1)
        at = free_spot((tw, sz * 0.8), main_.xy((x, y)), used, (MARGIN, top, w - MARGIN, h - MARGIN), 420)
        if at is not None:
            page.text(at[0], at[1] + 0.35 * sz, t, "City", sz, CITY, "c", space=0.16 * sz)
            used = np.vstack([used, [_rect(*at, tw / 2, sz * 0.4, 0)]])
    header(page, net, data, top)
    key(page, net, data)
    page.c.save()
    return missing


def header(page, net, data, top):
    page.text(MARGIN, 128, f"DFW Transit: every rail station in {net.year}", "Head", 88, INK)
    n = sum(1 for ln in net.lines if ln["first"] > data["years"][0])
    page.text(MARGIN + 2, 172, f"The \u201c{net.label.split(' (')[0]}\u201d plan at full build: {len(net.lines)} lines, {n} of them new, and {len(net.stations)} stations. "
              "A speculative plan, not an official one.", "Text", 25, MUTED)
    page.box(0, top - 12, page.w, 2, fill=RULE)


def status(ln, now):
    if ln["first"] <= now:
        return "Runs today" + (f", extended by {ln['last']}" if ln["last"] > now else "")
    return f"Opens {ln['first']}" + (f", complete {ln['last']}" if ln["last"] > ln["first"] else "")


def key(page, net, data):
    """The line key, the symbols and the notes: bottom right."""
    x0, x1, y = KEY[0] + 26, page.w - MARGIN, KEY[1] + 46
    page.box(x0 - 26, y - 46, x1 - x0 + 26, page.h - MARGIN - y + 46, fill=PAPER, stroke=RULE, width=1.2, r=14)
    page.text(x0, y, "Lines", "Head", 34, INK)
    order = sorted(net.lines, key=lambda ln: (-ORDER[ln["mode"]], ln["first"] > data["years"][0], ln["name"]))
    cols, row = 3, 52.0
    n = math.ceil(len(order) / cols)
    cw = (x1 - x0 - 10) / cols
    for i, ln in enumerate(order):
        x, yy = x0 + cw * (i // n), y + 42 + row * (i % n)
        page.line([(x + 4, yy - 2), (x + 48, yy - 2)], ln["color"], W[ln["mode"]] * K * 1.15)
        if ln["mode"] == "commuter":
            page.line([(x + 4, yy - 2), (x + 48, yy - 2)], PAPER, W[ln["mode"]] * K * 0.42, dash=([13, 8], 0), cap=0)
        page.text(x + 62, yy, ln["name"], "Name-Bold", 17, INK)
        a, b = (net.name[ln["nodes"][j]].split(" · ")[0] for j in (0, -1))
        t, s = f"{a} to {b}", 12.5
        while page.fonts.width(t, "Text", s) > cw - 76:
            s -= 0.25
        page.text(x + 62, yy + 15, t, "Text", s, INK)
        page.text(x + 62, yy + 29, f"{status(ln, data['years'][0])} · {len(set(ln['stops']))} stations", "Text", 12.5, MUTED)
    yy = y + 42 + row * n + 26
    page.box(x0, yy - 34, x1 - x0 - 26, 1, fill=RULE)
    x = x0 + 4
    for mode, t in (("metro", "Metro / light rail"), ("commuter", "Regional rail"), ("streetcar", "Streetcar")):
        page.line([(x, yy - 5), (x + 50, yy - 5)], MUTED, W[mode] * K * 1.15)
        if mode == "commuter":
            page.line([(x, yy - 5), (x + 50, yy - 5)], PAPER, W[mode] * K * 0.42, dash=([13, 8], 0), cap=0)
        x += 62 + page.text(x + 62, yy, t, "Text", 15) + 34
    for big, t in ((False, "Station"), (True, "Interchange: name in bold")):
        pts = [(x + 8, yy - 5)] + ([(x + 24, yy - 5)] if big else [])
        r = 2 * R_ST * K
        for color, w in ((INK, r + (0.15 if big else 0.1) * K), (PAPER, r)):
            page.line(pts, color, w)
        x += (40 if big else 24) + page.text(x + (40 if big else 24), yy, t, "Text", 15) + 34
    yy += 30
    for t in ("A diagram, not a map: distances and directions are simplified. Coloured tags name the lines that end at a station.",
              f"Diagram from the repository's model, drawn {datetime.date.today():%B %Y}. Waterways \u00a9 OpenStreetMap contributors (ODbL)."):
        page.text(x0 + 2, yy, t, "Text", 13.5, MUTED)
        yy += 19


if __name__ == "__main__":
    main()
