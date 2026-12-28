"""The deep review's fixes (reports/DEEP_REVIEW.md) stay fixed: run with `python -m unittest discover -s tests`."""
import csv
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dfwt import config, demand, evaluate, growth, staging  # noqa: E402
from dfwt.network import Network  # noqa: E402

CUT = ["E31", "E32", "E33", "E35", "E40", "E41", "E02", "F03"]
SC = "two_million"


class DeepReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = config.load(scenario=SC)
        cls.net = Network.load(SC, cls.cfg)

    def test_local_buses_match_the_hours_agencies_run_today(self):
        # DART and Trinity Metro ran 3.64M bus revenue hours in 2025 (National Transit Database)
        z = growth.grown_zones(demand.Zones(self.cfg), self.net, 2025, self.cfg)
        self.assertAlmostEqual(evaluate.feeder_bus_hours(self.cfg, z, 2025) / 1e6, 3.64, delta=0.2)

    def test_region_is_the_thirteen_counties(self):
        z = demand.Zones(self.cfg)
        want = {k for k in self.cfg["demand"]["counties"] if not k.startswith("_")}
        self.assertEqual({g[:5] for g in z.ids}, want)
        self.assertLessEqual({"48097", "48181", "48337", "48231"}, want)   # Cooke, Grayson, Montague, Hunt
        self.assertEqual(len(set(z.ids)), z.n)
        self.assertAlmostEqual(z.pop.sum() / 1e6, 7.766, places=2)
        od, source = demand.lodes_or_gravity(z, self.cfg)
        self.assertEqual(source, "lodes")
        self.assertAlmostEqual(float(od.sum()) / self.cfg["demand"]["total_commutes"], 1.0, delta=0.005)

    def test_local_buses_cost_the_same_however_many_ride(self):
        r = {"feeder_bus_hours": 1e6, "feeder_boardings": 0.0}
        self.assertAlmostEqual(evaluate.feeder_opex_musd(self.cfg, r, 2025), 180.0)
        r["feeder_boardings"] = 1e6
        self.assertAlmostEqual(evaluate.feeder_opex_musd(self.cfg, r, 2025), 180.0)

    def test_lines_left_out_stay_out_and_nothing_strands(self):
        self.assertFalse([lid for lid in CUT if lid in self.net.lines])
        served = {s for ln in self.net.lines.values() for s in ln.stop_ids}
        for name in ("Medical City - Baylor", "Stockyards Main"):   # FW Orange's old stations keep a line
            self.assertTrue([s for s in served if self.net.stations[s].name == name], name)

    def test_deadlines_are_met(self):
        self.assertEqual([f for f in staging.check(self.net) if f[1] in ("DEADLINE_MISSED", "OVER_BUDGET")], [])

    def test_the_best_lines_open_by_2055(self):
        vals = {r["line_id"]: float(r["value_per_musd"]) for r in self._rows("line_values.csv")}
        late = {self.net.lines[k].name: self.net.lines[k].first_year for k, v in vals.items()
                if v >= 7 and k in self.net.lines and self.net.lines[k].first_year > 2055}
        self.assertEqual(late, {})

    def test_arlington_buses_meet_the_rail_line(self):
        # item 4: they met only the SH-360 Line, so they waited for it until 2075-77
        rail = self.net.lines["E22"]
        self.assertIn("UT Arlington", [self.net.stations[s].name for s in rail.stop_ids])
        self.assertIn("X398", self.net.lines["XB26"].stop_ids)   # Collins buses pull into Downtown Arlington
        self.assertEqual(self.net.lines["XB24"].first_year, 2038)        # Cooper Street, Arlington's best bus line
        for k in ("XB25", "XB26"):
            self.assertLessEqual(self.net.lines[k].first_year, 2055, self.net.lines[k].name)

    @staticmethod
    def _rows(name):
        with open(config.path("results", SC, name), encoding="utf-8") as f:
            return list(csv.DictReader(f))

    def test_no_line_is_over_capacity(self):
        full = {r["name"]: float(r["capacity_used_pct"]) for r in self._rows("lines.csv")}
        self.assertEqual({k: v for k, v in full.items() if v > 100}, {})


if __name__ == "__main__":
    unittest.main()
