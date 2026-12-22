"""The UI-size code is the same in CSS Logger and Image Tools.

Both programs shrink their whole UI on a small monitor with one QT_SCALE_FACTOR
picked before Qt starts (apply_auto_ui_scale in each main.py). The two copies must
not drift apart: this compares the constants and functions source by source, and
checks the factor CSS Logger's copy picks for a few monitors.

Usage:

    python testing/test_ui_scale_sync.py

Exit code is 1 when a claim fails.
"""

import ast
import os
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

HERE = Path(__file__).resolve().parents[1]
OTHER = HERE.parent / "Image Tools" / "main.py"
NAMES = ("UI_SCALE_REF_W", "UI_SCALE_REF_H", "UI_SCALE_MIN", "ui_scale_for",
         "_primary_work_area_logical", "_monitor_dpis", "apply_auto_ui_scale")

FAILURES: list = []


def check(ok: bool, what: str, detail: str = ""):
    print(("  ok   " if ok else "  FAIL ") + what + (("  - " + detail) if detail else ""))
    if not ok:
        FAILURES.append(what)


def pieces(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    out = {}
    for node in ast.parse(text).body:
        if isinstance(node, ast.FunctionDef) and node.name in NAMES:
            out[node.name] = ast.get_source_segment(text, node)
        elif isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id in NAMES:
                    out[t.id] = ast.get_source_segment(text, node)
    return out


def main():
    mine = pieces(HERE / "main.py")
    theirs = pieces(OTHER)
    print("The two copies agree")
    for n in NAMES:
        check(n in mine, f"CSS Logger has {n}")
        check(mine.get(n) == theirs.get(n), f"{n} is identical in Image Tools")

    print("The factor")
    ns = {"os": os, "sys": sys}
    for n in NAMES:
        if n in mine:
            exec(mine[n], ns)
    f = ns["ui_scale_for"]
    for w, h, want in ((1920, 1040, 1.0), (2560, 1400, 1.0), (1280, 984, 0.8),
                       (1707, 920, 0.9), (1600, 860, 0.85), (1024, 728, 0.8),
                       (0, 0, 1.0)):
        got = f(w, h)
        check(abs(got - want) < 1e-9, f"{w}x{h} -> {want}", f"got {got}")

    print("A factor already set is left alone")
    os.environ["QT_SCALE_FACTOR"] = "0.95"
    check(ns["apply_auto_ui_scale"]() == 0.95, "QT_SCALE_FACTOR kept")
    check(os.environ["QT_SCALE_FACTOR"] == "0.95", "not overwritten")
    del os.environ["QT_SCALE_FACTOR"]

    print("This monitor")
    area = ns["_primary_work_area_logical"]()
    check(sys.platform != "win32" or area is not None, "work area read",
          f"{area[0]:.0f}x{area[1]:.0f} -> {f(*area)}" if area else "none")

    print("Monitors with different scaling get no global factor")
    dpis = ns["_monitor_dpis"]()
    check(sys.platform != "win32" or bool(dpis), "monitor DPIs read", str(dpis))
    ns["_monitor_dpis"] = lambda: [144, 96, 96]
    ns["_primary_work_area_logical"] = lambda: (1280.0, 672.0)
    os.environ.pop("QT_SCALE_FACTOR", None)
    check(ns["apply_auto_ui_scale"]() == 1.0
          and "QT_SCALE_FACTOR" not in os.environ, "mixed 150 % + 100 % -> 1.0")
    ns["_monitor_dpis"] = lambda: [144]
    check(ns["apply_auto_ui_scale"]() == 0.8, "laptop alone -> 0.8")
    os.environ.pop("QT_SCALE_FACTOR", None)


if __name__ == "__main__":
    main()
    print()
    print("FAILED: " + "; ".join(FAILURES) if FAILURES else "all passed")
    sys.exit(1 if FAILURES else 0)
