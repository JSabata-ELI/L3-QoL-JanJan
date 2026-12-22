"""A word typed N times in the channel search must occur at least N times —
in the CSS Logger's Add PV search and in the Spectra tab's search alike.

Run:   python testing/test_pv_query_repeats.py      (or pytest)
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cpva_core import make_pv_query_matcher  # noqa: E402

ONE = "HAPLS-TEMP_IN_GFT3001_ER6_TIMING:Temperature"
TWO = "HAPLS-TIME_DELAY_CGL-TIMING_ER3_TIMING:DelayChAuS"
THREE = "HAPLS-TIMING_IN_TIMING_ER6_TIMING_100HZ:LastTrig"
MANY = "X-" + "_".join(["TIMING"] * 36)


def check(query, name, expected):
    got = make_pv_query_matcher(query)(name)
    assert got == expected, f"{query!r} on {name!r}: got {got}, want {expected}"


def test_logger_search():
    check("timing", ONE, True)
    check("timing timing", ONE, False)
    check("timing timing", TWO, True)
    check("timing timing timing", TWO, False)
    check("timing timing timing", THREE, True)
    check("timing timing timing", MANY, True)
    # Different words still in any order.
    check("er6 timing", ONE, True)
    check("timing er6", ONE, True)
    check("timing timing er6", THREE, True)
    check("timing timing er6", TWO, False)
    # Wildcards still work, and repeat-count too.
    check("tim*ing", ONE, True)
    check("t*g t*g t*g", THREE, True)
    check("*timing*timing*timing*", THREE, True)
    check("*timing*timing*timing*", TWO, False)
    # Overlap does not count twice.
    check("aa aa", "XaaaY", False)
    check("aa aa", "XaaaaY", True)
    check("", ONE, True)


def test_spectra_search():
    import sp_t
    names = [ONE, TWO, THREE]
    assert set(sp_t._pv_search(names, "timing")) == set(names)
    assert set(sp_t._pv_search(names, "timing timing")) == {TWO, THREE}
    assert set(sp_t._pv_search(names, "timing timing timing")) == {THREE}
    assert set(sp_t._pv_search(names, "timing timing er6")) == {THREE}
    assert sp_t._pv_search(["XaaaY"], "aa aa") == []
    assert sp_t._pv_search(["XaaaaY"], "aa aa") == ["XaaaaY"]


def main():
    test_logger_search()
    test_spectra_search()
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
