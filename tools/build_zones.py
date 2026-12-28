"""The demand zones for the counties in config.json -> demand.counties: 2020 Census block groups
(data/CenPop2020_BG_TX.txt: population and centre of population) with their 2022 jobs (LEHD LODES 8
workplace file, all jobs). Writes data/metroplex_density.csv and data/tract_centroids.csv.

    python tools/build_zones.py [tx_wac_S000_JT00_2022.csv.gz]

To add a county: put it in demand.counties, run this, then tools/fetch_wac.py and tools/fetch_lodes.py, and
scale demand.total_commutes by the change in the commutes fetch_lodes.py prints. Block groups already in the
file keep their place and their exact values (the run stops if the sources disagree with them); new ones
follow, by geoid. As in the original file, block groups with neither people nor jobs are left out.
"""
import collections
import csv
import gzip
import io
import json
import os
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WAC = "https://lehd.ces.census.gov/data/lodes/LODES8/tx/wac/tx_wac_S000_JT00_2022.csv.gz"
ZONES = os.path.join(ROOT, "data", "metroplex_density.csv")
TRACTS = os.path.join(ROOT, "data", "tract_centroids.csv")


def counties():
    with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as f:
        return {k: v for k, v in json.load(f)["demand"]["counties"].items() if not k.startswith("_")}


def main(src=None):
    want = counties()
    pop = {}
    with open(os.path.join(ROOT, "data", "CenPop2020_BG_TX.txt"), encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            g = r["STATEFP"] + r["COUNTYFP"] + r["TRACTCE"] + r["BLKGRPCE"]
            if g[:5] in want:
                pop[g] = (int(r["POPULATION"]), float(r["LATITUDE"]), float(r["LONGITUDE"]))
    jobs = collections.Counter()
    with (open(src, "rb") if src else urllib.request.urlopen(WAC)) as resp, gzip.open(io.BufferedReader(resp), "rt") as f:
        for r in csv.DictReader(f):
            if r["w_geocode"][:5] in want:
                jobs[r["w_geocode"][:12]] += int(r["C000"])
    with open(ZONES, encoding="utf-8-sig") as f:
        old = [r for r in csv.DictReader(f) if r["geoid"][:5] in want]
    for r in old:
        p, la, lo = pop[r["geoid"]]
        now = (p, jobs[r["geoid"]], la, lo)
        if now != (int(r["pop"]), int(r["jobs"]), float(r["lat"]), float(r["lon"])):
            raise SystemExit(f"{r['geoid']}: the file has {r}, the sources say {now}")
    have = {r["geoid"] for r in old}
    done = {r["geoid"][:5] for r in old}   # counties already in: whatever they leave out stays out
    new = [g for g in sorted(pop) if g[:5] not in done and (pop[g][0] or jobs[g])]
    rows = [(r["geoid"], r["pop"], r["jobs"], r["lat"], r["lon"]) for r in old]
    rows += [(g, str(pop[g][0]), str(jobs[g]), f"{pop[g][1]:.6f}", f"{pop[g][2]:.6f}") for g in new]
    with open(ZONES, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, quoting=csv.QUOTE_ALL, lineterminator="\n")
        w.writerow(["geoid", "pop", "jobs", "lat", "lon"])
        w.writerows(rows)
    with open(TRACTS, encoding="utf-8") as f:
        kept = [r for r in csv.reader(f)]
    seen = {r[0] for r in kept}
    tot = collections.defaultdict(lambda: [0, 0, 0.0, 0.0, 0.0, 0.0, 0])
    for g, p, j, la, lo in rows:
        t = tot[g[:11]]
        p, j, la, lo = int(p), int(j), float(la), float(lo)
        for k, v in enumerate((p, j, la * p, lo * p, la, lo, 1)):
            t[k] += v
    for t, (p, j, la, lo, la0, lo0, n) in sorted(tot.items()):
        if t not in seen:
            kept.append([t, round(la / p if p else la0 / n, 6), round(lo / p if p else lo0 / n, 6), p, j])
    with open(TRACTS, "w", encoding="utf-8", newline="") as f:
        csv.writer(f, lineterminator="\n").writerows(kept)
    print(f"{len(rows):,} block groups in {len(want)} counties ({len(new)} new, {len(have)} as before), "
          f"{sum(int(r[1]) for r in rows):,} people, {sum(int(r[2]) for r in rows):,} jobs")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
