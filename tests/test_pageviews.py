"""Every page the site serves counts pageviews, so a rebuild can't quietly drop the tracker."""
import glob
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class PageviewTests(unittest.TestCase):
    def test_every_page_has_the_goatcounter_snippet_once(self):
        pages = (glob.glob(os.path.join(ROOT, "docs", "*.html"))
                 + glob.glob(os.path.join(ROOT, "dfwt", "templates", "*.html"))
                 + [os.path.join(ROOT, "metro", "webpage.html")])
        self.assertGreater(len(pages), 5)
        for p in pages:
            with open(p, encoding="utf-8") as f:
                self.assertEqual(f.read().count("data-goatcounter="), 1, os.path.relpath(p, ROOT))


if __name__ == "__main__":
    unittest.main()
