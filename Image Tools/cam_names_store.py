"""The operator's own names for cameras, kept per station on the scratch share.

A camera's name bar in the Image Slider normally shows its archive folder name
('C03-081-PCW3NF'). An operator can give it a name of their own ('PCW3 near
field'); that name is kept

* on the scratch share, in a folder of its own for each station (computer):
  <Software>\\Image Tools\\shared\\<COMPUTERNAME>\\camera_names.json — so each
  station keeps its own names, and they survive a reinstall of the program
  (until 10.12.2026 the folder was <Software>\\Image Tools settings; a file
  found only there is copied into the new place once);
* and in %APPDATA%\\ELI_ImageTools\\camera_names.json on the computer itself,
  which is what is used while the share cannot be reached. The next save that
  reaches the share brings it up to date.

The share folder is the program folder's "shared" subfolder, which a Dev Tools
deploy never removes (every other unknown subfolder there is deleted as stale).

Qt-free and stdlib-only, so it can be tested on its own. Two rules from the
other share users (Diagnostic/shared_pvs.py):

* an unreachable UNC host takes ~48 s to fail one os.path.isdir(), so every
  share access runs on a DAEMON thread under a deadline (a daemon thread stuck
  in that call can be abandoned; a pool worker would delay the program's exit);
* writes are atomic (temp file + os.replace), so a half-written file never
  looks like "no names".
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

# Probed concurrently; the first REACHABLE one in this order wins, so a machine
# that can reach both always uses the same file.
SHARE_CANDIDATES: "tuple[str, ...]" = (
    r"\\hapls-share.cs.eli-beams.eu\scratch\Software",   # office leg
    r"\\hapls-share.lcs.local\scratch\Software",         # lab leg
)
# Inside the program's own folder on the share, in "shared": the one subfolder
# a Dev Tools deploy never removes (Dev Tools/dt_core.py SHARED_DATA_DIR_NAMES).
SHARE_SUBDIR = ("Image Tools", "shared")
# Where the names lived until 10.12.2026. Read once when the new file is
# missing and copied over; the old folder itself is never touched.
OLD_SHARE_SUBDIR = ("Image Tools settings",)
FILENAME = "camera_names.json"
DEFAULT_TIMEOUT_S = 3.0
PAYLOAD_VERSION = 1

_lock = threading.Lock()
_names: "dict[str, str]" = {}
_loaded_local = False
_share_root = ""                 # the share root last found reachable
_share_done = threading.Event()  # set once the share has been read (or given up)
_share_detail = ""


# ── paths ────────────────────────────────────────────────────────────────────
def station_name() -> str:
    """This computer's name: the folder its settings live in on the share."""
    n = (os.environ.get("COMPUTERNAME") or "").strip()
    if not n:
        try:
            import socket
            n = socket.gethostname().split(".")[0]
        except Exception:
            n = ""
    return "".join(c for c in n if c.isalnum() or c in "-_") or "unknown"


def local_path() -> Path:
    return Path(os.environ.get("APPDATA", str(Path.home()))) / "ELI_ImageTools" / FILENAME


def share_path(root: str) -> Path:
    return Path(root).joinpath(*SHARE_SUBDIR, station_name(), FILENAME)


def old_share_path(root: str) -> Path:
    return Path(root).joinpath(*OLD_SHARE_SUBDIR, station_name(), FILENAME)


def _read_share(root: str):
    """(names, mtime, from_old) for this station: the file in the current place,
    else the one in the old place (from_old=True), else (None, 0.0, False)."""
    for path, old in ((share_path(root), False), (old_share_path(root), True)):
        if path.exists():
            return _read(path), path.stat().st_mtime, old
    return None, 0.0, False


# ── file access ──────────────────────────────────────────────────────────────
def _read(path: Path) -> "dict[str, str]":
    """The names in `path`. Raises on a missing or malformed file."""
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    names = payload.get("names") if isinstance(payload, dict) else None
    if not isinstance(names, dict):
        raise ValueError("'names' is missing or not an object")
    return {str(k): str(v).strip() for k, v in names.items()
            if isinstance(k, str) and str(v).strip()}


def _write(path: Path, names: "dict[str, str]") -> None:
    """Atomic: a reader never sees a half-written file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"version": PAYLOAD_VERSION, "station": station_name(),
               "saved": time.strftime("%Y-%m-%d %H:%M:%S"),
               "names": dict(sorted(names.items()))}
    tmp = path.with_name(path.name + f".tmp{os.getpid()}")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _bounded(fn, timeout_s: float):
    """Run `fn` on a daemon thread; (True, result) or (False, error text)."""
    box: dict = {}
    done = threading.Event()

    def work():
        try:
            box["r"] = fn()
        except Exception as e:      # noqa: BLE001 - reported, never raised
            box["e"] = f"{type(e).__name__}: {e}"
        finally:
            done.set()

    threading.Thread(target=work, daemon=True, name="cam-names-share").start()
    if not done.wait(max(0.1, timeout_s)):
        return False, "the share did not answer in time"
    if "e" in box:
        return False, box["e"]
    return True, box.get("r")


def _first_reachable(timeout_s: float) -> str:
    """The first reachable share root in priority order, or ""."""
    state: dict = {}
    cond = threading.Condition()

    def probe(root):
        try:
            ok = os.path.isdir(root)
        except OSError:
            ok = False
        with cond:
            state[root] = ok
            cond.notify_all()

    roots = list(SHARE_CANDIDATES)
    for r in roots:
        threading.Thread(target=probe, args=(r,), daemon=True,
                         name="cam-names-probe").start()
    deadline = time.monotonic() + max(0.1, timeout_s)
    with cond:
        while True:
            for r in roots:
                if r not in state:
                    break                     # a preferred root may still win
                if state[r]:
                    return r
            else:
                return ""                     # every root answered, none reachable
            left = deadline - time.monotonic()
            if left <= 0:
                break
            cond.wait(left)
        for r in roots:
            if state.get(r):
                return r
    return ""


# ── the names ────────────────────────────────────────────────────────────────
def _ensure_local():
    global _loaded_local
    if _loaded_local:
        return
    _loaded_local = True
    try:
        _names.update(_read(local_path()))
    except Exception:
        pass


def get(cam_key: str) -> str:
    """The own name of the camera, or "" when it has none. Instant: reads the
    local copy the first time, never the share."""
    with _lock:
        _ensure_local()
        return _names.get(cam_key, "")


def all_names() -> "dict[str, str]":
    with _lock:
        _ensure_local()
        return dict(_names)


def refresh_from_share(timeout_s: float = DEFAULT_TIMEOUT_S) -> bool:
    """Read this station's names from the share (blocking, bounded — call it off
    the UI thread). The share wins over the local copy, which is then rewritten
    to match; when the share has no file yet, the local names are put there.
    Returns True when the names changed."""
    global _share_root, _share_detail
    try:
        root = _first_reachable(timeout_s)
        if not root:
            _share_detail = "share not reachable, local names used"
            return False
        _share_root = root
        path = share_path(root)
        ok, got = _bounded(lambda: _read_share(root), timeout_s)
        if not ok:
            _share_detail = f"share read failed ({got}), local names used"
            return False
        res, share_mtime, from_old = got
        if res is not None and from_old:
            # First run after the move: copy the names into the new place.
            moved = dict(res)
            _bounded(lambda: _write(path, moved), timeout_s)
        try:
            local_mtime = local_path().stat().st_mtime
        except OSError:
            local_mtime = 0.0
        if res is not None and local_mtime > share_mtime + 1.0:
            # Renamed here while the share was out of reach: this computer's
            # names are the newer ones, so they go up rather than come down.
            res = None
        with _lock:
            _ensure_local()
            if res is None:
                local = dict(_names)
            else:
                changed = res != _names
                _names.clear()
                _names.update(res)
                local = None
        if res is None:
            if local:
                _bounded(lambda: _write(path, local), timeout_s)
            _share_detail = "this computer's names put on the share"
            return False
        if changed:
            try:
                _write(local_path(), res)
            except Exception:
                pass
        _share_detail = f"names read from {path}"
        return changed
    except Exception as e:          # noqa: BLE001 - must never reach the UI
        _share_detail = f"share read failed unexpectedly: {e}"
        return False
    finally:
        _share_done.set()


def start_share_refresh(timeout_s: float = DEFAULT_TIMEOUT_S) -> threading.Event:
    """Run refresh_from_share once on a daemon thread; the event is set when it
    is over. Later calls return the same event."""
    if not getattr(start_share_refresh, "_started", False):
        start_share_refresh._started = True
        threading.Thread(target=refresh_from_share, args=(timeout_s,), daemon=True,
                         name="cam-names-load").start()
    return _share_done


def _save_to_share(snapshot: "dict[str, str]", timeout_s: float) -> bool:
    """Blocking, bounded: write `snapshot` to this station's share folder."""
    global _share_root, _share_detail
    root = _share_root or _first_reachable(timeout_s)
    if not root:
        _share_detail = "share not reachable, names kept on this computer"
        return False
    _share_root = root
    ok, res = _bounded(lambda: _write(share_path(root), snapshot), timeout_s)
    _share_detail = (f"names saved to {share_path(root)}" if ok
                     else f"share write failed ({res}), names kept on this computer")
    return ok


def set_name(cam_key: str, name: str, timeout_s: float = DEFAULT_TIMEOUT_S,
             wait: bool = False) -> None:
    """Give `cam_key` its own name ("" takes it away) and save it: on this
    computer at once, then to this station's folder on the share on a daemon
    thread, so a slow or dead share never holds up the window. `wait` (tests)
    does the share part before returning."""
    name = " ".join((name or "").split())
    with _lock:
        _ensure_local()
        if name:
            _names[cam_key] = name
        else:
            _names.pop(cam_key, None)
        snapshot = dict(_names)
    try:
        _write(local_path(), snapshot)
    except Exception:
        pass
    if wait:
        _save_to_share(snapshot, timeout_s)
    else:
        threading.Thread(target=_save_to_share, args=(snapshot, timeout_s), daemon=True,
                         name="cam-names-save").start()


def share_detail() -> str:
    return _share_detail


def _reset_for_tests():
    """Forget everything held in memory (tests only)."""
    global _loaded_local, _share_root, _share_detail, _share_done
    with _lock:
        _names.clear()
        _loaded_local = False
    _share_root = ""
    _share_detail = ""
    _share_done = threading.Event()
    start_share_refresh._started = False
