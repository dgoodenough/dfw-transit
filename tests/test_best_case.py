"""The map's best case (tools/build_best_case.py, docs/map-best.html): only people and jobs differ from the plan's map."""
import csv
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
from dfwt import config, growth  # noqa: E402
from redraw_diagram import page_data  # noqa: E402


def rows(*parts):
    with open(config.path("results", *parts), encoding="utf-8") as f:
        return list(csv.DictReader(f))


def page(name):
    with open(config.path("docs", name), encoding="utf-8") as f:
        return f.read()


class BestCaseTests(unittest.TestCase):
    def test_growth_is_never_below_the_plans(self):
        cfg = config.load()
        mid = {y: growth.regional(cfg, "pop", y) for y in range(2020, 2101, 5)}
        cfg["growth"]["case"] = "best"
        for y, m in mid.items():
            self.assertGreaterEqual(growth.regional(cfg, "pop", y), m)
            if y <= 2060:
                self.assertEqual(growth.regional(cfg, "pop", y), m)
        self.assertGreater(growth.regional(cfg, "jobs", 2100), growth.interp(cfg["growth"]["regional_jobs"], 2100))

    def test_lines_costs_and_spending_are_the_plans(self):
        for sc in ("two_million", "plan", "current_track"):
            for table, keys in (("lines", ("line_id", "first_year", "km", "cost_musd")), ("years", ("year", "lines", "spent_busd", "capex_busd"))):
                a, b = rows(sc, f"{table}.csv"), rows("best_case", sc, f"{table}.csv")
                for k in keys:
                    self.assertEqual([r[k] for r in a], [r[k] for r in b], (sc, table, k))

    def test_both_pages_have_the_switch_and_the_same_plans(self):
        std, best = page("map.html"), page("map-best.html")
        for html, here in ((std, "map.html"), (best, "map-best.html")):
            self.assertEqual(html.count("data-growth"), 1)
            self.assertIn(f'<a href="{here}" aria-current="true">', html)
        self.assertNotIn("loadScript('layers/", best)
        a, b = page_data(std), page_data(best)
        self.assertEqual((a["order"], a["years"]), (b["order"], b["years"]))
        self.assertEqual(a["schem"], b["schem"])
        for k in a["order"]:
            self.assertGreater(b["scen"][k]["metrics"][-1]["daily_trips"], a["scen"][k]["metrics"][-1]["daily_trips"], k)


if __name__ == "__main__":
    unittest.main()
