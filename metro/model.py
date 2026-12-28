"""dfwt's demand model on any metro's inputs.

dfwt reads DFW from fixed paths (demand.Zones reads data/metroplex_density.csv and every
geo.Projector() defaults to a DFW origin). Here the zones come from the metro's zones.csv
and the projection origin is moved to the metro for the duration of a run (`projection`),
so `Network.from_tables` + `evaluate.run_year` run unchanged.

The model's behavioural parameters (logit, access, waits) are DFW's calibration
(config.json ridership.asc fitted to DFW's 2025 rail boardings); elsewhere they are a
transfer, not a calibration, and the report says so. Region-specific config entries are
replaced for other metros: downtown cores and paid parking come from the detected downtown
centers (DFW's own CBD price), total commutes scale with jobs (DFW's commutes per job),
late-night service names no lines (growth runs "even", so DFW's county weights are unused).
"""
import contextlib
import copy
import os

import numpy as np

from dfwt import config, demand, evaluate, geo


@contextlib.contextmanager
def projection(m):
    """Every geo.Projector() in dfwt projects around the metro while this is open."""
    old = geo.Projector.__init__.__defaults__
    geo.Projector.__init__.__defaults__ = (m.lat0, m.lon0)
    try:
        yield
    finally:
        geo.Projector.__init__.__defaults__ = old


def metro_cfg(m, centers, base=None, growth=None):
    """config.json adapted to metro m (unchanged for DFW, the model's home). `growth`: the metro's own
    regional multipliers ({"regional_pop": {year: x}, "regional_jobs": {year: x}}, relative to the
    zones' base data), replacing DFW's forecast; without it DFW's are used, as before."""
    cfg = copy.deepcopy(base or config.load())
    if m.id == "dfw":
        return cfg
    if growth:
        g = cfg["growth"]
        for k in ("regional_pop", "regional_jobs"):
            if growth.get(k):
                g[k] = {str(y): float(v) for y, v in growth[k].items() if not str(y).startswith("_")}
        g["case"], g["spatial"] = "mid", "even"
        g.setdefault("capture", {})["job_centers"] = {"jobs_share": 0.0}   # DFW's job centers mean nothing here
    downtowns = [c for c in centers if c.kind == "downtown"]
    dfw_jobs_per_commute = 3320000.0 / 3963000.0   # DFW's nine core counties, as calibrated: 3.32M commutes, 3.96M LODES jobs
    jobs = m.jobs.sum() if m.jobs_ok else m.pop.sum() * 0.53   # US: ~0.53 jobs per resident (flagged when used)
    cfg["demand"]["total_commutes"] = float(jobs * dfw_jobs_per_commute)
    cfg["demand"]["lodes_od_path"] = m.od_path or os.path.join(m.folder, "od_tracts.csv")
    price = max((v.get("usd_per_day", 0) for v in cfg["ridership"]["paid_parking"].values() if isinstance(v, dict)),
                default=0)
    cfg["cores"] = {"_doc": "detected downtowns (metro/centers.py)"}
    cfg["ridership"]["paid_parking"] = {"_doc": "detected downtowns at DFW's CBD price"}
    for c in downtowns:
        cfg["cores"][c.name] = {"lat": c.lat, "lon": c.lon, "radius_km": 1.5}
        cfg["ridership"]["paid_parking"][c.name] = {"lat": c.lat, "lon": c.lon, "radius_km": 1.5, "usd_per_day": price}
    cfg["operating"]["late_night"]["lines"] = []
    return cfg


def zones(m, cfg):
    """A dfwt.demand.Zones built from the metro's zones (call inside `projection(m)`)."""
    z = demand.Zones.__new__(demand.Zones)
    z.ids = list(m.geoid)
    z.pop = m.pop.astype(float).copy()
    # without jobs data destinations follow population (flagged by the caller)
    z.jobs = m.jobs.astype(float).copy() if m.jobs_ok else m.pop.astype(float) * 0.53
    z.lat, z.lon = m.lat.copy(), m.lon.copy()
    z.x, z.y = geo.Projector().xy(z.lat, z.lon)
    z.n = m.n
    z.cfg = cfg
    z._park_cache = {}
    return z


def context(m, cfg):
    """An evaluate.Context on the metro's zones and commute flows."""
    ctx = evaluate.Context.__new__(evaluate.Context)
    ctx.cfg = cfg
    ctx.zones = zones(m, cfg)
    if m.id == "dfw":
        ctx.od, ctx.od_source = demand.lodes_or_gravity(ctx.zones, cfg)
    elif m.od_path and m.jobs_ok:
        ctx.od, ctx.od_source = demand.lodes_or_gravity(ctx.zones, cfg)
    else:
        ctx.od, ctx.od_source = demand.gravity(ctx.zones, cfg), "gravity"
    ctx._seed = (None, None)
    ctx._year = {}
    ctx.border = add_border(ctx, cfg)
    return ctx


def add_border(ctx, cfg, max_km=3.0):
    """People crossing from Mexico (cfg demand.border, the registry's ports of entry: pedestrians and bus
    passengers a day, who have no car on this side) added to the zone at their bridge: each crosser makes
    two trips a day, so they count as 2 / (trips per transit commuter x telework) commutes, spread over the
    destinations the zone's own commutes go to, and as people in that zone (the regional commute total grows
    with them, so nobody else's shrinks), with no car (the zone's car-free share at least theirs). The census
    and LODES count only people who live in the US, so none of them are in the trip tables otherwise.
    Returns [(port, zone index, crossers, commutes added)]."""
    ports = cfg["demand"].get("border") or []
    if not ports:
        return []
    dc, rc = cfg["demand"], cfg["ridership"]
    base = dc.setdefault("total_commutes_residents", dc["total_commutes"])   # idempotent across calls on one cfg
    per = 2.0 / (rc["round_trip"] / rc["work_share_of_transit_trips"] * rc["telework"])
    z = ctx.zones
    per_person = base / max(float(z.pop.sum()), 1.0)
    carless = np.zeros(z.n)
    out = []
    for p in ports:
        x, y = geo.Projector().xy(np.array([p["lat"]]), np.array([p["lon"]]))
        d = np.hypot(z.x - x[0], z.y - y[0])
        i = int(np.argmin(d))
        if d[i] > max_km:
            continue
        crossers = float(p.get("pedestrians_day", 0)) + float(p.get("bus_day", 0))
        n = crossers * per
        row = np.asarray(ctx.od[i], dtype=np.float64)
        if row.sum() <= 0:   # nobody commutes from the bridge's zone: destinations by jobs, nearer first
            dj = np.hypot(z.x - z.x[i], z.y - z.y[i])
            row = z.jobs * np.exp(-dj / 8.0)
        ctx.od[i] = ctx.od[i] + (n * row / row.sum()).astype(ctx.od.dtype)
        people = n / per_person
        z.pop[i] += people
        carless[i] += people
        out.append((p.get("port", ""), i, crossers, n))
    dc["total_commutes"] = base + sum(o[3] for o in out)
    z.carless_floor = np.where(z.pop > 0, carless / np.maximum(z.pop, 1e-9), 0.0)
    return out


def all_open(net):
    return evaluate._all_open(net)


def run_today(ctx, net, base_net, want_loads=True):
    """run_year with every line of `net` open, on today's land use: the year after
    existing_year, zones grown only by the regional forecast for that one year (no
    station-area growth: the land use is that of `base_net`, today's lines)."""
    y = ctx.cfg["existing_year"] + 1
    inputs = ctx.year_inputs(base_net, y)
    r = evaluate.run_year(ctx, all_open(net), y, want_loads=want_loads, inputs=inputs)
    out = {k: r[k] for k in ("daily_trips", "daily_boardings", "transit_commuters", "pop_800m", "jobs_800m", "pop",
                             "jobs", "all_boardings", "feeder_boardings", "competitive_commutes")}
    out["boardings_by_mode"] = r.get("boardings_by_mode", {})
    out["access_jobs_45"] = r["access_jobs"].get(45, 0.0)
    out["stations"] = r["graph"].n_st
    return out


def run_future(ctx, net, year, want_loads=False):
    """run_year with every line of `net` open in `year`: zones grown by the regional multipliers and,
    around stations opened after existing_year, by the TOD uplift and the capture policy (config
    growth), as DFW's own years are."""
    r = evaluate.run_year(ctx, all_open(net), year, want_loads=want_loads)
    out = {k: r[k] for k in ("daily_trips", "daily_boardings", "transit_commuters", "pop", "jobs", "feeder_boardings")}
    out["access_jobs_45"] = r["access_jobs"].get(45, 0.0)
    return out


def gravity_od(m, cfg):
    """Zone-to-zone commutes for the sketch (same source the model uses)."""
    with projection(m):
        ctx = context(m, cfg)
    return ctx, np.asarray(ctx.od, dtype=np.float32)
