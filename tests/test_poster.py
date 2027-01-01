"""The poster (tools/make_poster.py): every station named, and named clearly."""
import os
import re
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))

from dfwt import config  # noqa: E402

try:
    import reportlab  # noqa: F401
except ImportError:
    reportlab = None


@unittest.skipUnless(reportlab, "needs reportlab (requirements-poster.txt)")
class PosterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import make_poster
        cls.mp = make_poster
        with open(config.path("docs", "map.html"), encoding="utf-8") as f:
            cls.data = make_poster.page_data(f.read())

    def test_every_station_of_the_plan_is_drawn(self):
        net = self.mp.Net(self.data, 2100)
        scen = self.data["scen"][net.plan]
        lines = [ln for ln in scen["lines"] if ln["mode"] in self.mp.W]
        self.assertEqual({ln["id"] for ln in net.lines}, {ln["id"] for ln in lines})
        self.assertEqual(len(net.stations), len({v for ln in net.lines for v in ln["stops"]}))
        for ln in net.lines:
            self.assertEqual(len(ln["stops"]), len(ln["stop_at"]), ln["name"])

    def test_every_station_has_a_clear_name(self):
        # poster() returns the names it could only put on a track, a station or another name
        drawn, text = [], self.mp.Page.text
        self.mp.Page.text = lambda page, x, y, s, *a, **k: drawn.append(s) or text(page, x, y, s, *a, **k)
        try:
            with tempfile.TemporaryDirectory() as d:
                out = os.path.join(d, "poster.pdf")
                self.assertEqual(self.mp.poster(self.data, 2100, out), [])
                self.assertGreater(os.path.getsize(out), 20000)
        finally:
            self.mp.Page.text = text
        said = re.sub(r"\s", "", "".join(drawn))          # (a name may be on two or three lines)
        for name in self.mp.Net(self.data, 2100).name.values():
            self.assertIn(re.sub(r"\s", "", name), said)


if __name__ == "__main__":
    unittest.main()
