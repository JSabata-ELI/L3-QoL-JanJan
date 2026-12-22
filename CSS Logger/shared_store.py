"""
shared_store.py  —  The CSS Logger's folder on the scratch share.

Things every station must see live here, not in the program folder:

    <scratch>\\Software\\CSS Logger\\shared\\notes\\<id>.json     graph notes (graph_notes.py)
    <scratch>\\Software\\CSS Logger\\shared\\views\\<CODE>.json   view codes  (view_code.py)

"shared" because a Dev Tools deploy deletes every other unknown subfolder of
the program folder. Until 10.12.2026 notes and views sat directly in
CSS Logger\\notes and \\views; files found only there are copied over at start.

The share has two names, and the one that does not answer from this network
blocks for ~48 s, so the folder is looked for once, in daemon threads, with a
deadline (the same probe as the day cache, cpva_cache._first_reachable).
``CSS_LOGGER_SHARE_DIR`` names the folder directly (tests; "" = no share).
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

from cpva_cache import PROBE_TIMEOUT_S, SHARE_ROOTS, _first_reachable, copy_missing_tree

# "shared" is the one subfolder of a program folder that a Dev Tools deploy
# never removes (Dev Tools/dt_core.py SHARED_DATA_DIR_NAMES); any other unknown
# subfolder there is deleted as stale.
SUBDIR = ("CSS Logger", "shared")
# Where notes and views lived until 10.12.2026 (inside the program folder, so
# the next deploy would have deleted them). Copied over, never removed.
OLD_SUBDIR = ("CSS Logger",)
MOVED_FOLDERS = ("notes", "views")
ENV_OVERRIDE = "CSS_LOGGER_SHARE_DIR"

# A share not found at start (first SMB connect slower than the probe deadline,
# network down for a moment) is looked for again, at most this often. Without
# it the whole session ran with no share: notes stayed on this one station and
# were lost when the program closed.
RETRY_EVERY_S = 60.0

_lock = threading.Lock()
_started = False
_root: "Path | None" = None
_resolved = threading.Event()
_env_fixed = False          # CSS_LOGGER_SHARE_DIR decided it: never re-probe
_last_try = 0.0             # time.monotonic() of the last probe started


def start():
    """Begin looking for the share (no wait). Called at import of the users."""
    global _started, _root, _env_fixed, _last_try
    with _lock:
        if _started:
            return
        _started = True
        _last_try = time.monotonic()
    env = os.environ.get(ENV_OVERRIDE)
    if env is not None:
        _env_fixed = True
        _root = Path(env) if env else None
        _resolved.set()
        return
    _probe()


def _maybe_retry():
    """The share was not found: look again, once a minute at most."""
    global _last_try
    with _lock:
        if (_env_fixed or _root is not None or not _resolved.is_set()
                or time.monotonic() - _last_try < RETRY_EVERY_S):
            return
        _last_try = time.monotonic()
        _resolved.clear()
    _probe()


def _probe():
    def _find():
        global _root
        try:
            base = _first_reachable(SHARE_ROOTS, PROBE_TIMEOUT_S)
            if base:
                root = Path(base).joinpath(*SUBDIR)
                _copy_old_folders(Path(base).joinpath(*OLD_SUBDIR), root)
                _root = root
        finally:
            _resolved.set()

    threading.Thread(target=_find, daemon=True, name="css-logger-share").start()


def _copy_old_folders(old_root: Path, new_root: Path) -> int:
    """Copy every notes/views file from the old place that the new place does
    not have yet. The old files are left alone. Returns how many were copied."""
    return sum(copy_missing_tree(old_root / name, new_root / name, (".json",))
               for name in MOVED_FOLDERS)


def folder(timeout_s: float = PROBE_TIMEOUT_S + 0.5) -> "Path | None":
    """The CSS Logger folder on the share, or None (not reachable, or not
    known within ``timeout_s``; 0 = do not wait at all). Not found before:
    looked for again first (at most once a minute)."""
    start()
    _maybe_retry()
    if timeout_s > 0:
        _resolved.wait(timeout_s)
    return _root if _resolved.is_set() else None


def reset_for_tests():
    """Forget the folder found (a test changes CSS_LOGGER_SHARE_DIR)."""
    global _started, _root, _env_fixed, _last_try
    with _lock:
        _started = False
        _root = None
        _env_fixed = False
        _last_try = 0.0
        _resolved.clear()


def write_json(path: Path, data) -> None:
    """Write ``data`` to ``path`` whole or not at all (temp file + rename)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
    os.replace(tmp, path)


def read_json(path: Path):
    """The JSON in ``path``, or None when missing or unreadable."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None
