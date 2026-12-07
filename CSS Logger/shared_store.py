"""
shared_store.py  —  The CSS Logger's folder on the scratch share.

Things every station must see live here, not in the program folder:

    <scratch>\\Software\\CSS Logger\\notes\\<id>.json     graph notes (graph_notes.py)
    <scratch>\\Software\\CSS Logger\\views\\<CODE>.json   view codes  (view_code.py)

The share has two names, and the one that does not answer from this network
blocks for ~48 s, so the folder is looked for once, in daemon threads, with a
deadline (the same probe as the day cache, cpva_cache._first_reachable).
``CSS_LOGGER_SHARE_DIR`` names the folder directly (tests; "" = no share).
"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path

from cpva_cache import PROBE_TIMEOUT_S, SHARE_ROOTS, _first_reachable

SUBDIR = "CSS Logger"
ENV_OVERRIDE = "CSS_LOGGER_SHARE_DIR"

_lock = threading.Lock()
_started = False
_root: "Path | None" = None
_resolved = threading.Event()


def start():
    """Begin looking for the share (no wait). Called at import of the users."""
    global _started, _root
    with _lock:
        if _started:
            return
        _started = True
    env = os.environ.get(ENV_OVERRIDE)
    if env is not None:
        _root = Path(env) if env else None
        _resolved.set()
        return

    def _find():
        global _root
        try:
            base = _first_reachable(SHARE_ROOTS, PROBE_TIMEOUT_S)
            if base:
                _root = Path(base) / SUBDIR
        finally:
            _resolved.set()

    threading.Thread(target=_find, daemon=True, name="css-logger-share").start()


def folder(timeout_s: float = PROBE_TIMEOUT_S + 0.5) -> "Path | None":
    """The CSS Logger folder on the share, or None (not reachable, or not
    known within ``timeout_s``; 0 = do not wait at all)."""
    start()
    if timeout_s > 0:
        _resolved.wait(timeout_s)
    return _root if _resolved.is_set() else None


def reset_for_tests():
    """Forget the folder found (a test changes CSS_LOGGER_SHARE_DIR)."""
    global _started, _root
    with _lock:
        _started = False
        _root = None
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
