"""The map's best case: every scenario on the higher growth path, docs/map-best.html (+ docs/layers-best/).

    python tools/build_best_case.py [--procs N]

config.json growth.alt.best_pop: the plan's own growth to 2060, then the counties' trends. The lines, opening years,
costs and policies are the plan's; only the people and jobs differ. Each scenario's yearly totals and lines go to
results/best_case/<scenario>/. Run it after python -m dfwt build. Line values (riders lost without each line) are
measured on the plan's growth only, so this page leaves them out.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dfwt import config, evaluate, webmap  # noqa: E402
from dfwt.__main__ import scenarios  # noqa: E402
from dfwt.network import Network  # noqa: E402


def load(name):
    net = Network.load(name)
    net.cfg["growth"]["case"] = "best"
    return net


def main():
    procs = int(sys.argv[sys.argv.index("--procs") + 1]) if "--procs" in sys.argv else None
    nets, evals = {}, {}
    for name in [None] + scenarios():
        key, t0 = name or "plan", time.time()
        net = nets[key] = load(name)
        ev = evals[key] = evaluate.evaluate(evaluate.Context(net.cfg), net, line_values=False, log=lambda *a: None, procs=procs)
        evaluate.write(config.path("results", "best_case", key), ev)
        print(f"{key}: {ev['years'][-1]['daily_trips']:,.0f} trips in {ev['years'][-1]['year']} ({time.time() - t0:.0f}s)", flush=True)
    webmap.write(nets, evals, config.path("docs", "map-best.html"), best=True)
    print("wrote docs/map-best.html")


if __name__ == "__main__":
    main()
