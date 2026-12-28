"""Redraw the map page's diagram, or refresh its template, without evaluating the plans again.

    python tools/redraw_diagram.py [--cached]     (--cached: the diagram as last computed, for a template change)

Keeps every number in docs/map.html and docs/map-best.html (they come from python -m dfwt build and
tools/build_best_case.py) and replaces the diagram
(dfwt/schematic.py) and the page's own code. Use it after a change to the layout or the templates only.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dfwt import config, schematic, webmap  # noqa: E402
from dfwt.network import Network  # noqa: E402


def page_data(html):
    """The JSON the page was built with, found by the template's text just before it."""
    with open(webmap.TEMPLATE, encoding="utf-8") as f:
        before = f.read().split("/*__DATA__*/null")[0].rsplit("\n", 1)[1]
    return json.JSONDecoder().raw_decode(html, html.index(before) + len(before))[0]


def main():
    pages = [(config.path("docs", name), best) for name, best in (("map.html", False), ("map-best.html", True))]
    schem = None
    for path, best in pages:
        with open(path, encoding="utf-8") as f:
            data = page_data(f.read())
        if schem is None:   # the best case has the same lines, so the same diagram
            nets = {k: Network.load(None if k == "plan" else k) for k in data["scen"]}
            schem = schematic.build(nets, cache="--cached" in sys.argv)
        data["schem"] = schem
        with open(webmap.TEMPLATE, encoding="utf-8") as f:
            html = webmap.dfw_page(f.read(), best, data["scen"][config.load()["default_scenario"]]["lines"], "full")
        css, js = (open(p, encoding="utf-8").read() for p in webmap.SCHEM_FILES)
        html = html.replace("<!--__SCHEMATIC__-->", f"<style>\n{css}</style>\n<script>\n{js}</script>")
        html = html.replace("/*__DATA__*/null", json.dumps(data, separators=(",", ":")))
        with open(path, "w", encoding="utf-8") as f:
            f.write(html)
        print(f"redrew the diagram in {path}")


if __name__ == "__main__":
    main()
