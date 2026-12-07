"""Word signals (Beam fate, plain text) are drawn as numbers.

* An enum (L3BT-MSS:Beam_fate) keeps the archiver's numbers; its state names
  are learned from metaData.states.
* Plain text gets numbers from 0 in the order the words are first seen, kept
  in the states file, so the same word has the same number in the next run.
* A sample without a value (Disconnected) is a gap, not a state.
* The shared day cache never stores this station's text numbering, but keeps
  an enum's state names with the day.
* Thinning a state signal keeps a real state per bin, never a mean.

    python testing/test_text_state_pvs.py
"""
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np                              # noqa: E402
import cpva_core                                # noqa: E402
import cpva_cache                               # noqa: E402

FAILURES: "list[str]" = []


def check(name, cond, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(name)


def _reset_registry(path: Path):
    cpva_core.STATES_FILE = path
    cpva_core._STATE_NAMES.clear()
    cpva_core._TEXT_CHANNELS.clear()
    cpva_core._states_loaded = False


STATES = ["L3BT_closed", "Beam_to_E2", "Beam_to_E3", "Beam_to_E4",
          "Beam_to_E5A", "Beam_to_E5B"]


def _enum(t, v):
    return {"time": t, "type": "enum", "quality": "Original", "value": [v],
            "severity": {"level": "OK", "hasValue": True},
            "metaData": {"type": "enum", "states": list(STATES)}}


def _text(t, word, has_value=True):
    return {"time": t, "type": "string", "quality": "Original", "value": [word],
            "severity": {"level": "OK" if has_value else "INVALID",
                         "hasValue": has_value}}


def main():
    tmp = Path(tempfile.mkdtemp(prefix="css_states_"))
    path = tmp / "text_states.json"

    print("enum")
    _reset_registry(path)
    data = [_enum(1, 1), _enum(2, 0), _enum(3, 3)]
    cpva_core.label_state_samples("L3BT-MSS:Beam_fate", data)
    check("values untouched", [s["value"] for s in data] == [[1], [0], [3]])
    check("names learned", cpva_core.state_names("L3BT-MSS:Beam_fate") == STATES)
    check("decoded as number", cpva_core.cpva_decode_value(data[0]) == 1)
    check("word for 3", cpva_core.state_name(STATES, 3.0) == "Beam_to_E4")
    check("not whole -> number", cpva_core.state_name(STATES, 2.5) == "2.5")
    check("outside list -> number", cpva_core.state_name(STATES, 9) == "9")
    check("NaN -> empty", cpva_core.state_name(STATES, float("nan")) == "")
    check("plain PV has no names", cpva_core.state_names("L3-NUMERIC:X") is None)

    print("plain text")
    pv = "L3-TEST:Mode"
    data = [_text(1, "Disconnected", has_value=False), _text(2, "ON"),
            _text(3, "OFF"), _text(4, "ON"), _text(5, "STANDBY")]
    cpva_core.label_state_samples(pv, data)
    check("disconnected is a gap", data[0]["value"] is None)
    check("numbers from 0 in order seen",
          [s["value"] for s in data[1:]] == [[0], [1], [0], [2]],
          str([s["value"] for s in data[1:]]))
    check("names", cpva_core.state_names(pv) == ["ON", "OFF", "STANDBY"])
    check("marked as words", all(s.get("words") for s in data))
    check("states file written", path.exists())
    img = [_text(1, "2026/06/25/cam_000.png"), _text(2, "cam_001.png")]
    cpva_core.label_state_samples("L3-TEST:ImagePath", img)
    check("image paths stay text", [s["value"] for s in img]
          == [["2026/06/25/cam_000.png"], ["cam_001.png"]]
          and cpva_core.state_names("L3-TEST:ImagePath") is None)
    many = [_text(i, f"msg{i}") for i in range(cpva_core.STATE_MAX_WORDS + 5)]
    cpva_core.label_state_samples("L3-TEST:Log", many)
    check("free text stops being numbered",
          len(cpva_core.state_names("L3-TEST:Log")) == cpva_core.STATE_MAX_WORDS
          and many[-1]["value"] == [f"msg{len(many) - 1}"])
    odd = [_text(9, "Disconnected")]
    cpva_core.label_state_samples("L3BT-MSS:Beam_fate", odd)
    check("odd text in an enum is a gap, names untouched",
          odd[0]["value"] is None
          and cpva_core.state_names("L3BT-MSS:Beam_fate") == STATES)

    print("kept for the next run")
    _reset_registry(path)
    again = [_text(10, "STANDBY"), _text(11, "FAULT"), _text(12, "ON")]
    cpva_core.label_state_samples(pv, again)
    check("same word, same number; new word next",
          [s["value"] for s in again] == [[2], [3], [0]],
          str([s["value"] for s in again]))
    check("enum names kept too",
          cpva_core.state_names("L3BT-MSS:Beam_fate") == STATES)
    num = [{"time": 1, "value": ["12.5"]}]
    cpva_core.label_state_samples("L3-TEST:NumText", num)
    check("number sent as text stays a number", num[0]["value"] == ["12.5"]
          and cpva_core.state_names("L3-TEST:NumText") is None)

    print("day cache")
    words = [_text(5, "ON"), _text(6, "OFF")]
    cpva_core.label_state_samples(pv, words)
    check("words never stored", cpva_cache._from_samples(words, 0, 100) is None)
    ent = cpva_cache._from_samples([_enum(5, 2), _enum(6, 4)], 0, 100)
    check("enum stored with names", ent is not None and ent.get("states") == STATES)
    back = cpva_cache._to_samples(ent)
    check("names come back", all(s["metaData"].get("states") == STATES for s in back))
    _reset_registry(path)
    cpva_core._STATE_NAMES.pop("L3-CACHED:Fate", None)
    cpva_core.label_state_samples("L3-CACHED:Fate", back)
    check("learned from cached day", cpva_core.state_names("L3-CACHED:Fate") == STATES)

    print("thinning")
    import main as css                      # noqa: E402
    ts = np.arange(10, dtype=float)
    v = np.array([0, 0, 3, 3, 3, 1, 1, 1, 5, 5], dtype=float)
    _t, mean_v, _lo, _hi = css._downsample_arrays_envelope(ts, v, v, v, 3)
    _t, last_v, lo, hi = css._downsample_arrays_envelope(ts, v, v, v, 3, last=True)
    check("mean is no state", not np.all(mean_v == np.round(mean_v)))
    check("last keeps whole states", np.all(last_v == np.round(last_v)), str(last_v))
    check("band unchanged", np.array_equal(lo, _lo) and np.array_equal(hi, _hi))

    print()
    if FAILURES:
        print(f"FAILED: {len(FAILURES)}")
        for f in FAILURES:
            print("  -", f)
        sys.exit(1)
    print("ALL PASS")


if __name__ == "__main__":
    main()
