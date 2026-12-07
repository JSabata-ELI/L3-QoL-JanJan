"""
Git Work - a PySide6 GUI helper that lets a team do everyday git safely from
one window, without knowing the git command line.

It shows the current branch and whether you are ahead/behind the server, and for
every action it says in plain words what happened (already up to date, N new
commits pulled, your version is newer, diverged, etc.). When a step fails it
stops and explains what to do next, usually in VS Code's Source Control.

Dangerous operations (force push, hard reset, discard-all, force branch delete)
are available but live in a red "Danger zone" behind explicit confirmations.

This folder ("Git Work") shows up under the "Personal" tab in the Launcher.
"""

import html
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QRunnable, QThreadPool, QObject, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QGroupBox,
    QLabel, QPushButton, QComboBox, QLineEdit, QTextEdit, QFileDialog,
    QMessageBox, QInputDialog, QDialog, QDialogButtonBox, QProgressBar,
)


# ---------------------------------------------------------------- config ----

CONFIG_PATH = Path(os.environ.get("APPDATA", str(Path.home()))) / "GitWork" / "config.json"
TARGET = "main"          # shared branch we merge into
PROTECTED = {"main", "master"}
def _icon_file() -> Path:
    """icon.ico sits next to the exe. In a frozen build __file__ points into the
    bundle (_internal), not the exe folder, so resolving from __file__ silently
    yields a path that does not exist and the app ends up with no icon at all."""
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent / "icon.ico"
        if exe_dir.exists():
            return exe_dir
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass) / "icon.ico"
        return exe_dir
    return Path(__file__).resolve().parent / "icon.ico"


ICON = _icon_file()


def _app_version() -> str:
    """Version of the running build, e.g. "v1.0.3", or "" when run from source.
    The builder names every exe "<Program> vX.Y.Z.exe", so the exe's own file
    name is the one place that always tells the truth."""
    if not getattr(sys, "frozen", False):
        return ""
    m = re.search(r"\s(v\d+(?:\.\d+)*)$", Path(sys.executable).stem)
    return m.group(1) if m else ""


def _icon_app_id(prefix, ico_path):
    """A taskbar identity that is new on every launch.

    Windows caches the taskbar picture per AppUserModelID and never re-reads
    it, so every *stable* id tried here eventually picked up a bad cache entry
    and then drew the blank window placeholder for good: a fixed string, a hash
    of the icon, and a hash tagged with the build's file name each broke within
    days. Setting no id at all was no better -- Windows then keys the button on
    the exe path and caches the picture there instead (Diagnostic v1.3.1,
    measured 2026-09-17: the window icon, the exe's own icon resource and the
    shell's own file icon all correct, the taskbar button blank).

    An id Windows has never seen has no cache entry, so the button falls back
    to the window icon, which every program here sets itself -- measured on a
    fresh id on 2026-09-04 and again on 2026-09-17. A random suffix per launch
    makes every run a first-time id, which is why this is the one form that
    cannot go stale. Nothing here needs a stable identity: no program registers
    a shortcut, pins itself or sends Windows toasts. The one cost is pinning a
    *running* taskbar button -- that pin would carry this run's id and would
    not start the program again, so pin the exe instead.

    Returns None when there is no icon at all; the caller then sets no id and
    the button keeps taking the exe's own picture.
    """
    import os.path
    if not ico_path or not os.path.exists(str(ico_path)):
        return None
    import uuid
    return f"{prefix}.{uuid.uuid4().hex[:12]}"


def _nudge_taskbar_icon(hwnd) -> None:
    """Make the taskbar re-read this window's icon a few times after start.

    Explorer reads a taskbar button's picture once, when it creates the
    button, and does not ask again by itself. When that one read misses, the
    button keeps the blank window placeholder for the whole run although the
    window holds the right icon -- measured on Diagnostic v1.3.4, 15.10.2026:
    started from C:, a fresh per-launch id, WM_GETICON answering with the
    magnifier, the button blank. Re-sending the same icon changed nothing;
    taking the icon away and giving it back made Explorer re-read it, and the
    same running window drew the magnifier at once. So that is done here a few
    times while the button may still be appearing (a slow start, a busy
    Explorer after logon). Runs on a daemon thread; the window's own icon
    handles are put back, so nothing is created or leaked.
    """
    if not hwnd:
        return
    import threading

    def run():
        import ctypes
        import ctypes.wintypes as wt
        import time
        user32 = ctypes.windll.user32
        send = user32.SendMessageTimeoutW
        send.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM, wt.UINT,
                         wt.UINT, ctypes.POINTER(ctypes.c_size_t)]
        send.restype = ctypes.c_size_t
        res = ctypes.c_size_t()
        for delay in (2, 8, 20, 30):          # at about 2, 10, 30 and 60 s
            time.sleep(delay)
            try:
                if not user32.IsWindow(wt.HWND(hwnd)):
                    return
                held = {}
                for which in (1, 0):          # ICON_BIG, ICON_SMALL
                    res.value = 0
                    # SMTO_ABORTIFHUNG: a frozen window just skips this round
                    if send(hwnd, 0x007F, which, 0, 0x0002, 2000,
                            ctypes.byref(res)) and res.value:
                        held[which] = res.value
                for which in held:
                    send(hwnd, 0x0080, which, 0, 0x0002, 2000, ctypes.byref(res))
                for which, h in held.items():
                    send(hwnd, 0x0080, which, h, 0x0002, 2000, ctypes.byref(res))
            except Exception:
                pass

    threading.Thread(target=run, daemon=True, name="taskbar-icon").start()


def install_wheel_guard(app=None):
    """A value must never change just because the pointer crossed its control.

    Number boxes, drop-downs and sliders answer the wheel only after they were
    CLICKED (or reached with Tab), and only while the pointer is over them --
    Qt delivers a wheel notch to the control under the pointer, so a selected
    field elsewhere on the page is never touched. Moving the pointer away keeps
    the field selected (the keyboard still edits it); the wheel works on it
    again when the pointer comes back. Selecting another control ends it. An
    unselected field passes the notch to the panel behind it, so a settings
    panel still scrolls when the pointer happens to pass over a field. The
    focus a freshly opened window HANDS its first field does not count.
    """
    from PySide6.QtCore import QEvent, QObject, Qt
    from PySide6.QtWidgets import (QAbstractScrollArea, QAbstractSlider,
                                   QAbstractSpinBox, QApplication, QComboBox,
                                   QScrollBar)

    app = app or QApplication.instance()
    if app is None or getattr(app, "_wheel_guard", None) is not None:
        return

    class _WheelGuard(QObject):
        _GUARDED = (QAbstractSpinBox, QComboBox, QAbstractSlider)
        _EARNED = (Qt.FocusReason.MouseFocusReason, Qt.FocusReason.TabFocusReason,
                   Qt.FocusReason.BacktabFocusReason,
                   Qt.FocusReason.ShortcutFocusReason)
        # Focus that leaves only for a moment and comes back to the same field:
        # another window was activated, or the drop-down's own list opened.
        _KEEP = (Qt.FocusReason.ActiveWindowFocusReason,
                 Qt.FocusReason.PopupFocusReason)

        def eventFilter(self, obj, ev):
            """EVERY event in the program passes through here, so it may not
            raise -- ever. An exception escaping a Python override on the whole
            application leaves PySide6 in an error state and the process dies
            later with an access violation (measured 2026-09-17), and `obj` can
            be a widget Qt is tearing down. A stray scroll is the cheaper loss.
            """
            try:
                return self._filter(obj, ev)
            except Exception:
                return False

        def _filter(self, obj, ev):
            t = ev.type()
            if t == QEvent.Type.Polish and isinstance(obj, self._GUARDED):
                # Spin boxes and drop-downs come with WheelFocus: Qt hands them
                # the focus, as a MOUSE focus, the moment a wheel notch lands on
                # them -- before the notch itself is delivered. That made every
                # untouched field "clicked" just in time to take the notch.
                # StrongFocus still takes a click or Tab, never the wheel.
                if obj.focusPolicy() == Qt.FocusPolicy.WheelFocus:
                    obj.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
                return False
            if t in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick):
                # A click is what selects the field -- also the field that
                # already HAD the focus (the first one of a window is handed
                # it), where no FocusIn follows the click. The press lands on
                # the spin box's own text line, so look one or two levels up.
                w = obj
                for _ in range(3):
                    if isinstance(w, self._GUARDED):
                        w.setProperty("wheelReady", True)
                        break
                    w = w.parentWidget() if hasattr(w, "parentWidget") else None
                    if w is None:
                        break
                return False
            if t == QEvent.Type.FocusIn and isinstance(obj, self._GUARDED):
                if ev.reason() in self._EARNED:
                    obj.setProperty("wheelReady", True)
                return False
            if t == QEvent.Type.FocusOut and isinstance(obj, self._GUARDED):
                if ev.reason() not in self._KEEP:
                    obj.setProperty("wheelReady", False)
                return False
            if t != QEvent.Type.Wheel:
                return False
            if not isinstance(obj, self._GUARDED) or isinstance(obj, QScrollBar):
                return False
            if (obj.property("wheelAlways")
                    or (obj.hasFocus() and obj.property("wheelReady"))):
                return False
            pane = obj.parentWidget()
            while pane is not None and not isinstance(pane, QAbstractScrollArea):
                pane = pane.parentWidget()
            if pane is not None:
                QApplication.sendEvent(pane.viewport(), ev)
            return True

    guard = _WheelGuard(app)
    app.installEventFilter(guard)
    app._wheel_guard = guard


# Colours (readable on the light #f0f0f0 / white surfaces).
C_TEXT = "#111111"
C_CMD = "#1565C0"
C_INFO = "#666666"
C_OK = "#137a2b"
C_WARN = "#a15c00"
C_ERR = "#c0392b"

TAG_COLOR = {"cmd": C_CMD, "out": C_TEXT, "info": C_INFO,
             "ok": C_OK, "err": C_ERR, "hint": C_WARN}

APP_QSS = """
QWidget { background-color: #f0f0f0; color: #111111; font-size: 12px; }
QGroupBox { border: 1px solid #b0b0b0; border-radius: 4px; margin-top: 9px;
            font-weight: 600; }
QGroupBox::title { subcontrol-origin: margin; left: 8px; padding: 0 4px; color: #333333; }
QLabel { background: transparent; color: #111111; }
QPushButton { color: #111111; background-color: #e0e0e0; border: 1px solid #aaaaaa;
              border-radius: 3px; padding: 4px 12px; }
QPushButton:hover { background-color: #d0d0d0; }
QPushButton:pressed { background-color: #c0c0c0; }
QPushButton:disabled { color: #999999; background-color: #ececec; }
QPushButton#primary { background-color: #1565C0; color: #ffffff; border: 1px solid #0d47a1; }
QPushButton#primary:hover { background-color: #1976d2; }
QPushButton#primary:disabled { background-color: #9bbfe0; border-color: #9bbfe0; color: #eef; }
QGroupBox#dangerZone { border: 1px solid #c0392b; }
QGroupBox#dangerZone::title { color: #c0392b; }
QLineEdit, QComboBox { background: #ffffff; color: #111111; border: 1px solid #aaaaaa;
                       border-radius: 3px; padding: 3px 6px; }
QComboBox QAbstractItemView { background: #ffffff; color: #111111;
                              selection-background-color: #1565C0; selection-color: #ffffff; }
QTextEdit { background: #ffffff; color: #111111; border: 1px solid #b0b0b0; }
QProgressBar { background: #ffffff; color: #111111; border: 1px solid #aaaaaa;
               border-radius: 3px; max-height: 12px; }
QProgressBar::chunk { background-color: #1565C0; }
"""

# Plain words for the git command that is running, shown on the progress line.
_STEP_WORDS = {
    "add": "Collecting the changed files",
    "commit": "Saving your changes on this PC",
    "fetch": "Asking the server what is new",
    "push": "Sending to the server",
    "pull": "Getting the server's changes",
    "merge": "Merging the branches",
    "checkout": "Switching branch",
    "switch": "Switching branch",
    "status": "Looking for changed files",
    "stash": "Putting changes aside",
    "reset": "Resetting",
    "branch": "Reading the branches",
    "rm": "Removing a file",
    "clean": "Deleting untracked files",
}


def step_words(args) -> str:
    verb = args[0] if args else ""
    return f"{_STEP_WORDS.get(verb, 'Working')} ({verb})" if verb else "Working"


def load_config() -> dict:
    try:
        return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_config(cfg: dict) -> None:
    try:
        CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        CONFIG_PATH.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    except Exception:
        pass


# --------------------------------------------------------- git plumbing ----

class GitError(Exception):
    def __init__(self, message, hint=""):
        super().__init__(message)
        self.hint = hint


def _no_window_startupinfo():
    si = None
    if os.name == "nt":
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    return si


def _git_env():
    # Never let git block on an invisible terminal prompt.
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


# A file bigger than this is treated as data and never committed by Git Work.
BIG_FILE_MB = 10

_GIT_BASE = ["git", "-c", "core.quotepath=false",
             "-c", "maintenance.auto=false", "-c", "gc.auto=0"]

# git's own progress lines ("Writing objects:  45% (12/27)"). Each phase counts
# 0-100 % again, so every phase gets its own slice of the step's bar.
_PROGRESS_RE = re.compile(r"^(?:remote: )?([A-Za-z ]+):\s+(\d{1,3})%")
_PHASE_SLICE = {
    "enumerating objects": (0.00, 0.05),
    "counting objects": (0.05, 0.10),
    "compressing objects": (0.10, 0.30),
    "writing objects": (0.30, 0.95),
    "receiving objects": (0.30, 0.90),
    "resolving deltas": (0.90, 1.00),
    "updating files": (0.00, 1.00),
}


def git_capture_progress(repo, args, progress):
    """Like git_capture, but reads git's progress lines while the command runs
    and calls progress(fraction 0..1). Progress lines are left out of the
    returned stderr so the log is not flooded with hundreds of them."""
    import threading
    try:
        p = subprocess.Popen(
            [*_GIT_BASE, *args], cwd=str(repo),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            startupinfo=_no_window_startupinfo(), env=_git_env(),
        )
    except FileNotFoundError:
        return 127, "", "git-not-found"
    out_chunks = []
    reader = threading.Thread(
        target=lambda: out_chunks.append(p.stdout.read()), daemon=True)
    reader.start()
    kept, buf = [], b""

    def handle(raw):
        line = raw.decode("utf-8", errors="replace").strip()
        if not line:
            return
        m = _PROGRESS_RE.match(line)
        if m:
            lo, hi = _PHASE_SLICE.get(m.group(1).strip().lower(), (0.0, 1.0))
            progress(lo + (hi - lo) * min(int(m.group(2)), 100) / 100)
            return
        kept.append(line)

    while True:
        chunk = p.stderr.read1(4096) if hasattr(p.stderr, "read1") else p.stderr.read(4096)
        if not chunk:
            break
        buf += chunk
        parts = re.split(rb"[\r\n]", buf)
        buf = parts.pop()
        for part in parts:
            handle(part)
    handle(buf)
    p.wait()
    reader.join()
    out = b"".join(c for c in out_chunks if c).decode("utf-8", errors="replace")
    return p.returncode, out.strip(), "\n".join(kept).strip()


def git_capture(repo, *args):
    """Run a git command in `repo`; return (rc, stdout, stderr). Never raises.

    git talks UTF-8; decode explicitly (Windows would otherwise use cp1250 and
    mangle Czech diacritics). core.quotepath=false keeps Czech filenames
    readable instead of octal escapes.

    maintenance.auto / gc.auto are switched off: after a commit git starts an
    automatic storage tidy-up (git maintenance -> git repack). On Windows it
    cannot run in the background, so the commit waits for it - minutes on a
    OneDrive folder, with the window stuck on "commit -m" long after the
    commit itself was written.
    """
    try:
        r = subprocess.run(
            [*_GIT_BASE, *args],
            cwd=str(repo),
            capture_output=True, text=True,
            encoding="utf-8", errors="replace",
            startupinfo=_no_window_startupinfo(), env=_git_env(),
        )
        return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()
    except FileNotFoundError:
        return 127, "", "git-not-found"


def repo_toplevel(path):
    if not path:
        return None
    rc, out, _ = git_capture(path, "rev-parse", "--show-toplevel")
    return out if rc == 0 and out else None


def list_branches(repo) -> list:
    """Branches that exist on this PC.

    'git branch' is deliberately not used: while you are not on any branch it
    prints an extra fake line - "(HEAD detached at 1234abc)" - which lands in
    the branch box, sorts to the top and hijacks the selection, so the box
    shows a name the user never picked and Switch then does nothing.
    """
    rc, out, _ = git_capture(repo, "for-each-ref", "--format=%(refname:short)",
                             "refs/heads")
    if rc != 0:
        return []
    return [b.strip() for b in out.splitlines()
            if b.strip() and not b.strip().startswith("(")]


def list_remote_only_branches(repo) -> list:
    """Branches that exist only on the server, as 'origin/name'.

    Without these the box cannot even offer the branch the user is looking for
    (after a fresh clone only 'main' is here, everyone else's branches are on
    the server), and the box looks as if their work was gone.
    """
    rc, out, _ = git_capture(repo, "for-each-ref", "--format=%(refname:short)",
                             "refs/remotes")
    if rc != 0:
        return []
    local = set(list_branches(repo))
    names = []
    for ref in (r.strip() for r in out.splitlines()):
        if not ref or "/" not in ref or ref.endswith("/HEAD"):
            continue
        short = ref.split("/", 1)[1]
        if short and short not in local and ref not in names:
            names.append(ref)
    return names


def current_branch(repo) -> str:
    rc, out, _ = git_capture(repo, "branch", "--show-current")
    return out if rc == 0 else ""


def get_identity(repo):
    _, name, _ = git_capture(repo, "config", "user.name")
    _, email, _ = git_capture(repo, "config", "user.email")
    return name, email


def status_info(repo) -> dict:
    info = {"branch": "", "upstream": None, "ahead": 0, "behind": 0,
            "changes": 0, "detached": False}
    rc, out, _ = git_capture(repo, "status", "--porcelain=v2", "--branch")
    if rc != 0:
        return info
    for line in out.splitlines():
        if line.startswith("# branch.head "):
            head = line[len("# branch.head "):].strip()
            info["branch"] = head
            info["detached"] = head == "(detached)"
        elif line.startswith("# branch.upstream "):
            info["upstream"] = line[len("# branch.upstream "):].strip()
        elif line.startswith("# branch.ab "):
            for p in line.split()[2:]:
                if p.startswith("+"):
                    info["ahead"] = int(p[1:])
                elif p.startswith("-"):
                    info["behind"] = int(p[1:])
        elif not line.startswith("#"):
            info["changes"] += 1
    return info


def ahead_behind(repo, branch):
    """Return (ahead, behind) vs origin/<branch>, or None if no upstream."""
    rc, out, _ = git_capture(
        repo, "rev-list", "--left-right", "--count", f"origin/{branch}...{branch}")
    if rc != 0 or not out:
        return None
    try:
        behind, ahead = (int(x) for x in out.split())
        return ahead, behind
    except Exception:
        return None


def has_stash(repo) -> bool:
    rc, out, _ = git_capture(repo, "stash", "list")
    return rc == 0 and bool(out.strip())


def _push_hint(err: str) -> str:
    low = (err or "").lower()
    # Too-big files are also refused with "pre-receive hook declined", so they
    # must be recognised before the protected-branch case - otherwise the user
    # is told they lack permission when the real cause is a data file.
    if "gh001" in low or "exceeds github's file size limit" in low:
        big = re.findall(r"File (.+?) is ([\d.]+ MB); this exceeds", err or "")
        names = "".join(f"\n    {n} ({s})" for n, s in big[:8])
        more = f"\n    ... and {len(big) - 8} more" if len(big) > 8 else ""
        return ("The server refuses files over 100 MB, and your commits "
                "contain some:" + names + more + "\nTake these files out of "
                "the commits (they stay on your disk) and list them in "
                ".gitignore, then push again. Nothing was sent.")
    # Order matters: a protected branch is also reported as "rejected", and
    # telling somebody to Pull first would send them round in circles.
    if any(s in low for s in ("protected branch", "pre-receive hook declined",
                              "refusing to allow", "not permitted")):
        return ("The server does not allow saving straight into this branch. "
                "Work on your own line and let the person who looks after the "
                "project publish it, or ask for permission.")
    if any(s in low for s in ("non-fast-forward", "rejected", "fetch first", "stale info")):
        return ("Somebody pushed to this branch before you. Click Pull first, "
                "then Push again - that keeps both sides. (Never force-push a "
                "branch somebody else uses.)")
    if any(s in low for s in ("authentication", "could not read", "denied",
                              "terminal prompt", "403", "401")):
        return ("Sign-in failed. VS Code should prompt you to sign in to GitHub, "
                "or fix your login in Windows Credential Manager, then try again.")
    if "no upstream" in low or "has no upstream" in low:
        return "This branch isn't on the server yet - it will be published now."
    return ("Check the message above. Usually a Pull is needed, or it's a "
            "network / sign-in problem.")


def _conflict_hint() -> str:
    return ("Git couldn't merge automatically. Open VS Code > Source Control, "
            "resolve the files marked with '!', then Stage all and Commit. "
            "Come back and press Refresh.")


# --------------------------------------------------- merge conflict facts ----

# What git's two-letter code for a stopped file means, in plain words, and what
# has to happen to it to keep one side or the other:
#   (description, what to do to keep THEIRS, what to do to keep OURS)
# "ours" is the branch you are standing on, "theirs" is the one being merged in.
#   pick   - ask git for that side's version of the file, then keep it
#   add    - keep the file that is in the folder right now
#   remove - the file goes away
# Deletion is the half that is easy to get backwards: on "UD" it is THEIRS that
# deleted the file, so keeping theirs means the file goes.
_UNMERGED = {
    "UU": ("changed on both sides", "pick", "pick"),
    "AA": ("added on both sides, differently", "pick", "pick"),
    "UD": ("changed on '{ours}', deleted on '{theirs}'", "remove", "add"),
    "DU": ("deleted on '{ours}', changed on '{theirs}'", "add", "remove"),
    "AU": ("added on '{ours}' only", "remove", "add"),
    "UA": ("added on '{theirs}' only", "add", "remove"),
    "DD": ("deleted on both sides", "remove", "remove"),
}


def unmerged_text(code, ours, theirs) -> str:
    """The two-letter code in plain words, with the branch names filled in."""
    label = _UNMERGED.get(code, (code,))[0]
    return label.format(ours=ours, theirs=theirs)


def unmerged_paths(repo) -> list:
    """[(path, code)] for every file git refused to merge on its own."""
    rc, out, _ = git_capture(repo, "status", "--porcelain=v2")
    if rc != 0:
        return []
    files = []
    for line in out.splitlines():
        if not line.startswith("u "):
            continue
        # u <XY> <sub> <m1> <m2> <m3> <mW> <h1> <h2> <h3> <path>
        parts = line.split(" ", 10)
        if len(parts) == 11:
            files.append((parts[10], parts[1]))
    return files


def commits_since(repo, base, tip, limit=12) -> list:
    """What was done on `tip` after it parted ways with `base`.

    The author is part of the line on purpose: the one thing you must know
    before dropping a side is whether it is your own old work or somebody
    else's afternoon.
    """
    if not base:
        return []
    rc, out, _ = git_capture(
        repo, "log", "--no-merges", f"--max-count={limit}", "--date=short",
        "--format=%ad  %an:  %s", f"{base}..{tip}")
    return out.splitlines() if rc == 0 else []


def ref_exists(repo, ref) -> bool:
    return git_capture(repo, "rev-parse", "--verify", "--quiet", ref)[0] == 0


def counts(repo, base, tip):
    """(commits only on tip, commits only on base), or None if it can't be told."""
    rc, out, _ = git_capture(repo, "rev-list", "--left-right", "--count",
                             f"{base}...{tip}")
    if rc != 0 or not out:
        return None
    try:
        base_only, tip_only = (int(x) for x in out.split())
        return tip_only, base_only
    except Exception:
        return None


# ------------------------------------------------------- what to do next ----

# One step at a time. Each answer is (what to do in plain words, the button
# that does it, the action name, colour). The order below is the priority: the
# first thing that applies is the thing to do now.
def next_step(repo, info, has_identity, has_message, target=TARGET) -> dict:
    def step(text, button="", action="", tone=C_TEXT):
        return {"text": text, "button": button, "action": action, "tone": tone}

    if not repo:
        return step("Pick the folder with your project - the 'Change...' button "
                    "in the Repository box above.", "", "", C_WARN)
    if not has_identity:
        return step("Tell git who you are before your first save - 'Change...' "
                    "in the Identity box.", "Set my name and email", "identity",
                    C_WARN)
    if info["detached"]:
        return step("You are not on any line of work, so nothing can be saved. "
                    "Pick your branch in the box below and switch to it.",
                    "Switch to the branch in the box", "switch", C_ERR)

    cur = info["branch"]
    changes = info["changes"]

    if cur in PROTECTED:
        if changes:
            return step(
                f"You are standing on the shared '{cur}' and have {changes} "
                "changed file(s). Personal work belongs on your own line - make "
                "one now and your changes come with you.",
                "Make my own line of work...", "new", C_ERR)
        if info["upstream"] and info["behind"]:
            return step(f"'{cur}' is {info['behind']} commit(s) behind the "
                        "server. Get them first.", "Get the newer version",
                        "pull", C_WARN)
        # A newcomer stands here with nothing but 'main'. Two dead ends to
        # avoid: telling them to switch to the branch they are already on, and
        # calling somebody else's line on the server "yours".
        mine = [b for b in list_branches(repo) if b not in PROTECTED]
        if mine:
            return step(
                f"You are standing on the shared '{cur}'. Pick your own line of "
                "work from the list and switch to it before you change "
                "anything.", "Show me my lines of work", "pick", C_WARN)
        extra = (" (If you already have one on the server, it is in the box "
                 "below, under the separator.)"
                 if list_remote_only_branches(repo) else "")
        return step(
            f"You are standing on the shared '{cur}' and have no line of your "
            f"own on this PC. Make one - that is where your work belongs.{extra}",
            "Make my own line of work...", "new", C_WARN)

    # On a personal line of work.
    if info["upstream"] and info["behind"]:
        if changes or info["ahead"]:
            return step(
                f"The server has {info['behind']} newer commit(s) on '{cur}'. "
                "Get them first, then send yours - in that order.",
                "Get the newer version", "pull", C_ERR)
        return step(f"The server has {info['behind']} newer commit(s) on "
                    f"'{cur}'. Get them.", "Get the newer version", "pull",
                    C_WARN)
    if changes and not has_message:
        return step(
            f"{changes} file(s) changed and not saved yet. Write in one line "
            "what you changed (box below), then save and send it up.",
            "Save my work and send it up", "commit_push", C_WARN)
    if changes:
        return step(f"{changes} changed file(s) ready to be saved. This saves "
                    "them and sends them to the server in one go.",
                    "Save my work and send it up", "commit_push", C_WARN)
    if info["upstream"] is None:
        return step(f"'{cur}' exists only on this PC. Send it to the server so "
                    "it is backed up.", "Send it to the server", "commit_push",
                    C_WARN)
    if info["ahead"]:
        return step(f"{info['ahead']} saved commit(s) are still only on this PC.",
                    "Send them to the server", "commit_push", C_WARN)

    shared = f"origin/{target}"
    if ref_exists(repo, shared):
        c = counts(repo, shared, cur)
        if c:
            mine, theirs = c
            if theirs:
                return step(
                    f"The shared '{target}' has moved on by {theirs} commit(s) "
                    "that your line does not have. Bring them into your line "
                    "first - doing it now avoids a pile of clashes later.",
                    f"Bring '{target}' into '{cur}'", "get_shared", C_WARN)
            if mine:
                return step(
                    f"Your work is saved, backed up, and {mine} commit(s) ahead "
                    f"of the shared '{target}'. When it is ready for everybody, "
                    "publish it.", f"Publish my work into '{target}'", "merge",
                    C_OK)
    return step("Everything is saved, backed up and shared. Nothing to do.",
                "", "", C_OK)


# ------------------------------------------------------------- git jobs -----

class GitJobs:
    """The git workflows. `emit(text, tag)` streams lines back to the UI."""

    def __init__(self, repo, target, emit, step=None, frac=None):
        self.repo = repo
        self.target = target
        self.emit = emit
        # Tell the window which git command is running now, and how far that
        # command has got (0..1, only for commands that report it).
        self.step = step or (lambda text: None)
        self.frac = frac or (lambda f: None)
        # True once this job actually wrote a commit. The UI reads it to decide
        # whether to re-prefill the message box: refilling it after a run that
        # committed nothing makes the box look used when it never was.
        self.committed = False
        # Filled in when a merge stops on a clash, so the window can say what
        # happened on each branch and offer to take one side.
        self.conflict = None

    # -- low level ---------------------------------------------------------

    def _run(self, *args, check=True):
        cmd = ["git", *args]
        self._log(">>> " + " ".join(cmd), "cmd")
        self.step(step_words(args))
        if args and args[0] in ("push", "fetch", "pull"):
            # --progress makes git print percentages even into a pipe.
            rc, out, err = git_capture_progress(
                self.repo, [args[0], "--progress", *args[1:]], self.frac)
        else:
            rc, out, err = git_capture(self.repo, *args)
        if err == "git-not-found":
            raise GitError("git was not found on PATH.",
                           "Install Git for Windows, then reopen Git Work.")
        if out:
            self._log(out, "out")
        if err:
            self._log(err, "out")
        # Two Git Works, or Git Work and VS Code, reaching for the same project
        # at the same moment. Nothing will work until the other one lets go, so
        # say that instead of "command failed".
        low = (err or "").lower()
        if "index.lock" in low or "another git process" in low:
            raise GitError(
                "Another program is working with this project right now.",
                "Wait a moment and try again - it is usually VS Code or a "
                "second Git Work window finishing something. If nothing is "
                "running, delete the file .git\\index.lock in the project.")
        if check and rc != 0:
            raise GitError(f"Command failed: {' '.join(cmd)}")
        return rc, out, err

    def _out(self, *args):
        return self._run(*args)[1]

    def _log(self, text, tag="out"):
        self.emit(text, tag)

    def _current(self) -> str:
        b = self._out("branch", "--show-current")
        if not b:
            raise GitError(
                "You are not on a branch (detached HEAD).",
                "Pick a branch in the Branch box and click Switch, then retry.")
        return b

    # -- a stopped merge ---------------------------------------------------

    def _record_conflict(self, ours, theirs, finish=None):
        """Collect the facts about a merge that stopped, for the question the
        window then asks. Nothing here changes any file."""
        base = git_capture(self.repo, "merge-base", ours, theirs)[1]
        self.conflict = {
            "ours": ours,
            "theirs": theirs,
            "files": unmerged_paths(self.repo),
            "ours_commits": commits_since(self.repo, base, ours),
            "theirs_commits": commits_since(self.repo, base, theirs),
            "finish": finish or "",     # "merge_to_main" or ""
        }
        for path, code in self.conflict["files"]:
            self._log(f"    {path} - {unmerged_text(code, ours, theirs)}", "out")

    def take_side(self, report, side):
        """Finish a stopped merge by keeping one side of every clashing file.

        Only the files git could not merge are touched; everything it merged on
        its own stays merged. The version that is dropped is not lost - it stays
        in the history of the branch it came from.
        """
        ours, theirs = report["ours"], report["theirs"]
        keep = theirs if side == "theirs" else ours
        files = report["files"] or unmerged_paths(self.repo)
        if not files:
            raise GitError(
                "There is nothing left to resolve.",
                "The merge was already finished or undone somewhere else. "
                "Press Refresh.")
        self._log(f"Keeping the '{keep}' version of {len(files)} clashing "
                  f"file(s).", "info")
        for path, code in files:
            _, for_theirs, for_ours = _UNMERGED.get(
                code, ("changed on both sides", "pick", "pick"))
            what = for_theirs if side == "theirs" else for_ours
            if what == "pick":
                self._run("checkout", f"--{side}", "--", path)
                self._run("add", "--", path)
            elif what == "add":
                self._run("add", "--", path)
            else:
                self._run("rm", "-q", "--", path)
        left = unmerged_paths(self.repo)
        if left:
            raise GitError(
                f"{len(left)} file(s) are still not resolved.",
                "Open VS Code > Source Control and finish them by hand, then "
                "Stage all and Commit.")
        body = "\n".join(f"  {p}" for p, _ in files[:20])
        self._run("commit", "-m",
                  f"Merge '{theirs}' into '{ours}' - kept the '{keep}' version "
                  f"of {len(files)} clashing file(s)\n\n{body}")
        self.committed = True
        self._log(f"Merge finished with the '{keep}' version of those files. "
                  f"The other version is still in the history of its branch.",
                  "ok")
        if report.get("finish") == "merge_to_main":
            self._finish_to_main(theirs)
        else:
            self._report_state(ours)

    def _finish_to_main(self, source):
        """The tail of a Merge into main that had to stop on a clash."""
        rc, _, err = self._run("push", "origin", self.target, check=False)
        if rc != 0:
            raise GitError(
                f"'{self.target}' was merged here but the server refused it.",
                _push_hint(err) + f" Your own '{source}' is untouched.")
        self._log(f"Pushed '{self.target}'.", "ok")
        self._run("checkout", source)
        self._run("merge", self.target, "--no-edit")
        self._log(f"'{source}' is now level with '{self.target}'.", "ok")
        rc, _, err = self._run("push", "origin", source, check=False)
        if rc != 0:
            self._log(f"'{source}' was not pushed: {err}", "hint")
        self._report_state(source)

    def _commit_if_needed(self, msg):
        """Commit everything if a message was given.

        Returns (committed, left_uncommitted) so callers can tell the two
        no-op cases apart: a genuinely clean tree, and changed files that
        stayed behind because the message box was empty.
        """
        status = self._out("status", "--porcelain")
        if not status:
            self._log("Working tree clean, nothing to commit.", "info")
            return False, False
        self._log("Changes to commit:", "info")
        self._log(status, "out")
        if not msg:
            self._log("No commit message -> changes stay uncommitted and will "
                      "NOT be pushed.", "hint")
            return False, True
        self._run("add", "-A")
        self._drop_big_files()
        if not self._out("diff", "--cached", "--name-only"):
            self._log("Nothing left to commit after leaving out the big "
                      "files.", "hint")
            return False, True
        self._run("commit", "-m", msg)
        self.committed = True
        return True, False

    def _drop_big_files(self):
        """Take every staged file over BIG_FILE_MB back out of the commit.

        Only code and what it needs belongs on GitHub. .gitignore catches the
        known data types; this catches any data file it does not know about
        (and GitHub refuses files over 100 MB anyway, after a long upload).
        The file stays on disk untouched - it is only not committed.
        """
        rc, out, _ = git_capture(self.repo, "diff", "--cached", "--name-only",
                                 "--diff-filter=AM", "-z")
        if rc != 0 or not out:
            return
        big = []
        for name in out.split("\0"):
            if not name:
                continue
            try:
                size = (Path(self.repo) / name).stat().st_size
            except OSError:
                continue
            if size > BIG_FILE_MB * 1024 * 1024:
                big.append((name, size))
        if not big:
            return
        for name, _ in big:
            git_capture(self.repo, "reset", "-q", "--", name)
        self._log(f"Left out of the commit - over {BIG_FILE_MB} MB, looks like "
                  f"data (the files stay on your disk):", "hint")
        for name, size in big:
            self._log(f"    {name} ({size / 1024 / 1024:.0f} MB)", "out")
        self._log("To keep them out for good, add them to .gitignore.", "hint")

    def _report_state(self, branch):
        """Log a plain-language summary of where we stand vs the server."""
        ab = ahead_behind(self.repo, branch)
        if ab is None:
            self._log(f"'{branch}' is not on the server yet - use Push to publish it.",
                      "info")
            return
        ahead, behind = ab
        if ahead == 0 and behind == 0:
            self._log(f"'{branch}' is up to date with the server - you have the "
                      "latest version.", "ok")
        elif behind and ahead:
            self._log(f"'{branch}' has diverged: {behind} commit(s) to pull and "
                      f"{ahead} to push. Pull first, then Push.", "hint")
        elif behind:
            self._log(f"The server has {behind} newer commit(s) - use Pull to get them.",
                      "hint")
        else:
            self._log(f"Your branch is {ahead} commit(s) ahead of the server - "
                      "use Push to share your work.", "info")

    # -- everyday operations ----------------------------------------------

    def fetch(self):
        self._run("fetch", "--all", "--prune", check=False)
        cur = self._out("branch", "--show-current")
        if cur:
            self._report_state(cur)
        self._log("Fetch complete.", "ok")

    def pull(self):
        cur = self._current()
        self._run("fetch", "origin", cur, check=False)
        ab = ahead_behind(self.repo, cur)
        if ab is not None:
            ahead, behind = ab
            if behind == 0:
                if ahead == 0:
                    self._log("Already up to date - you have the latest version. "
                              "Nothing to pull.", "ok")
                else:
                    self._log(f"Nothing to pull. Your branch is {ahead} commit(s) "
                              "ahead - use Push to share it.", "ok")
                return
            self._log(f"Server has {behind} new commit(s) - pulling...", "info")
        rc, _, err = self._run("pull", "--no-edit", "origin", cur, check=False)
        if rc != 0:
            low = err.lower()
            if "would be overwritten" in low or "local changes" in low:
                raise GitError(
                    "Your uncommitted changes would collide with incoming ones.",
                    "Commit your work first (type a message and Commit + Push), "
                    "then Pull.")
            if unmerged_paths(self.repo):
                self._record_conflict(cur, f"origin/{cur}")
                raise GitError(
                    f"You and the server both changed the same lines of '{cur}'.",
                    "Answer the question in the next window - it can finish the "
                    "pull for you by keeping one side.")
            raise GitError(f"Pull of '{cur}' failed.", _conflict_hint())
        n = ab[1] if ab else "the new"
        self._log(f"Pulled {n} commit(s) from the server - '{cur}' is now current.",
                  "ok")

    def commit_push(self, msg):
        cur = self._current()
        committed, left_uncommitted = self._commit_if_needed(msg)
        self._run("fetch", "origin", cur, check=False)
        ab = ahead_behind(self.repo, cur)
        if ab is not None:
            ahead, behind = ab
            if behind > 0:
                raise GitError(
                    f"The server has {behind} commit(s) you don't have.",
                    "Click Pull first, then Push (this keeps everyone's work).")
            if ahead == 0 and not committed:
                if left_uncommitted:
                    raise GitError(
                        "Nothing was sent - your changed files are still "
                        "uncommitted.",
                        "Type a commit message in the box above, then click "
                        "Commit + Push again.")
                self._log("Nothing to push - already up to date with the server.",
                          "ok")
                return
        rc, _, err = self._run("push", "-u", "origin", cur, check=False)
        if rc != 0:
            raise GitError(f"Push of '{cur}' failed.", _push_hint(err))
        n = ab[0] if ab else "your"
        self._log(f"Pushed {n} commit(s) - the server copy of '{cur}' is updated.",
                  "ok")

    def sync(self, msg):
        cur = self._current()
        self._run("fetch", "--all", "--prune", check=False)
        _, left_uncommitted = self._commit_if_needed(msg)
        ab = ahead_behind(self.repo, cur)
        if ab and ab[1] > 0:
            self._log(f"Server has {ab[1]} new commit(s) - pulling first...", "info")
            rc, _, _ = self._run("pull", "--no-edit", "origin", cur, check=False)
            if rc != 0:
                if unmerged_paths(self.repo):
                    self._record_conflict(cur, f"origin/{cur}")
                    raise GitError(
                        f"You and the server both changed the same lines of "
                        f"'{cur}'.",
                        "Answer the question in the next window - it can finish "
                        "the pull for you by keeping one side.")
                raise GitError(f"Pull during Sync failed for '{cur}'.", _conflict_hint())
        rc, _, err = self._run("push", "-u", "origin", cur, check=False)
        if rc != 0:
            raise GitError(f"Push during Sync failed for '{cur}'.", _push_hint(err))
        if left_uncommitted:
            self._log(f"Sync done for what was committed, but your changed "
                      f"files are still on this PC only - type a commit "
                      f"message and run Sync again.", "hint")
            return
        self._log(f"Sync done - '{cur}' matches the server.", "ok")

    def get_shared(self):
        """Bring the shared line into the one you are standing on.

        The step nobody remembers to do, and the reason a Merge into main can
        stop on dozens of clashes weeks later: the two lines drift apart until
        they both rewrote the same files.
        """
        cur = self._current()
        if cur == self.target:
            raise GitError(
                f"You are already on '{self.target}'.",
                "This step brings the shared line into your own one. Switch to "
                "your line first.")
        self._run("fetch", "origin", self.target, check=False)
        shared = f"origin/{self.target}"
        c = counts(self.repo, shared, cur)
        if c and c[1] == 0:
            self._log(f"'{cur}' already contains everything from "
                      f"'{self.target}'. Nothing to bring over.", "ok")
            return
        rc, _, _ = self._run("merge", shared, "--no-edit", check=False)
        if rc != 0:
            if unmerged_paths(self.repo):
                self._record_conflict(cur, shared)
                raise GitError(
                    f"'{cur}' and the shared '{self.target}' both changed the "
                    "same lines.",
                    "Answer the question in the next window - it can finish it "
                    "for you by keeping one side.")
            raise GitError(
                f"Bringing '{self.target}' into '{cur}' failed.",
                "Resolve it in VS Code > Source Control, then Stage all and "
                "Commit.")
        self.committed = True
        self._log(f"'{cur}' now contains everything from '{self.target}'.", "ok")
        rc, _, err = self._run("push", "origin", cur, check=False)
        if rc != 0:
            self._log(f"Not pushed yet: {err}", "hint")
        self._report_state(cur)

    def merge_to_main(self, msg):
        cur = self._current()
        if cur == self.target:
            raise GitError(
                f"You are on '{self.target}'. Merge mode publishes another "
                f"branch into '{self.target}'.",
                "Switch to your working branch first.")
        self._run("fetch", "--all", "--prune", check=False)
        _, left_uncommitted = self._commit_if_needed(msg)
        if left_uncommitted:
            raise GitError(
                "Your changed files are still uncommitted, so the merge would "
                "publish an older state.",
                "Type a commit message in the box above, then merge again.")

        rc, _, err = self._run("push", "-u", "origin", cur, check=False)
        if rc != 0:
            raise GitError(f"Push of '{cur}' failed.", _push_hint(err))
        self._log(f"Pushed '{cur}'.", "ok")

        rc, _, _ = self._run("push", "origin", f"{cur}:{self.target}", check=False)
        if rc == 0:
            self._log(f"Fast-forwarded '{self.target}' from '{cur}'. "
                      f"'{self.target}' now contains your work.", "ok")
            return
        self._log("Fast-forward not possible - doing a local merge.", "info")
        self._merge_fallback(cur)

    def _merge_fallback(self, source):
        self._run("checkout", self.target)
        rc, _, _ = self._run("pull", "--no-edit", "origin", self.target, check=False)
        if rc != 0:
            if unmerged_paths(self.repo):
                self._record_conflict(self.target, f"origin/{self.target}")
                raise GitError(
                    f"'{self.target}' and the server copy of it changed the "
                    "same lines.",
                    "Answer the question in the next window, or resolve it in "
                    f"VS Code. You are now on '{self.target}'.")
            raise GitError(
                f"Pull of '{self.target}' failed.",
                f"Resolve it in VS Code, then retry. You are now on '{self.target}'.")
        rc, _, _ = self._run("merge", source, "--no-edit", check=False)
        if rc != 0:
            if unmerged_paths(self.repo):
                self._record_conflict(self.target, source, finish="merge_to_main")
                raise GitError(
                    f"'{source}' and '{self.target}' both changed the same lines.",
                    "Answer the question in the next window - it can finish the "
                    "merge for you by keeping one side.")
            raise GitError(
                f"Merge of '{source}' into '{self.target}' failed.",
                "You are now on 'main'. Resolve it in VS Code > Source Control, "
                f"Stage all, Commit, then run 'git push origin {self.target}', "
                f"and finally switch back to '{source}'.")
        self._finish_to_main(source)

    def checkout(self, name, stash, from_remote=False):
        if stash:
            self._run("stash", "push", "-u", "-m", "GitWork auto-stash")
            self._log("Your changes were stashed. Use 'Restore stash' to get "
                      "them back on this branch later.", "hint")
        if from_remote:
            local = name.split("/", 1)[1]
            self._run("switch", "--track", name)
            self._log(f"Created a local copy of '{name}'.", "ok")
            name = local
        else:
            self._run("switch", name)
        # Never claim a switch git did not actually make. Ask git where we
        # ended up and compare - that is what turns "it silently put me on
        # some other branch" into a message that says so.
        now = self._out("branch", "--show-current")
        if now != name:
            raise GitError(
                f"You did not end up on '{name}' - "
                + (f"you are on '{now}'." if now
                   else "you are on no branch at all (detached HEAD)."),
                "Nothing else was changed. Click Refresh, check the branch box "
                "and try Switch again; if it keeps happening, open the "
                "repository in VS Code.")
        self._log(f"Switched to '{name}'.", "ok")
        self._report_state(name)

    def new_branch(self, name):
        self._run("switch", "-c", name)
        self._log(f"Created and switched to '{name}'.", "ok")

    def delete_branch(self, name):
        rc, _, _ = self._run("branch", "-d", name, check=False)
        if rc != 0:
            raise GitError(
                f"Branch '{name}' was not deleted.",
                "It has commits that aren't merged yet. Merge it first, or use "
                "the Danger zone's Force delete if you're sure.")
        self._log(f"Deleted branch '{name}'.", "ok")

    def stash_pop(self):
        rc, _, _ = self._run("stash", "pop", check=False)
        if rc != 0:
            raise GitError(
                "Restoring the stash hit a conflict.",
                "Resolve it in VS Code > Source Control, Stage all, Commit.")
        self._log("Stash restored.", "ok")

    # -- dangerous operations (guarded in the UI) --------------------------

    def force_push(self):
        cur = self._current()
        rc, _, err = self._run("push", "--force-with-lease", "origin", cur, check=False)
        if rc != 0:
            hint = _push_hint(err)
            if "stale info" in err.lower() or "rejected" in err.lower():
                hint = ("The server changed since your last fetch - someone else "
                        "may have pushed. Fetch and review before forcing again.")
            raise GitError("Force push failed.", hint)
        self._log(f"Force-pushed '{cur}' - the server branch was overwritten.", "ok")

    def hard_reset_to_server(self):
        cur = self._current()
        self._run("fetch", "origin", cur, check=False)
        rc, _, _ = self._run("reset", "--hard", f"origin/{cur}", check=False)
        if rc != 0:
            raise GitError(
                f"Reset failed - '{cur}' may not be on the server yet.",
                "Push it first, or check the branch name.")
        self._log(f"'{cur}' was reset to match the server. Local commits and "
                  "changes are gone.", "ok")

    def discard_all(self):
        self._run("reset", "--hard", "HEAD")
        self._run("clean", "-fd")
        self._log("All uncommitted changes and untracked files were discarded.", "ok")

    def force_delete_branch(self, name):
        self._run("branch", "-D", name)
        self._log(f"Force-deleted branch '{name}' - any unmerged commits are gone.", "ok")


# --------------------------------------------------------- worker thread ----

class WorkerSignals(QObject):
    log = Signal(str, str)
    step = Signal(str)
    frac = Signal(float)
    done = Signal(bool)


class GitWorker(QRunnable):
    def __init__(self, repo, target, fn):
        super().__init__()
        self.signals = WorkerSignals()
        self.jobs = GitJobs(repo, target, self.signals.log.emit,
                            self.signals.step.emit, self.signals.frac.emit)
        self.fn = fn

    def run(self):
        try:
            self.fn(self.jobs)
            self.signals.done.emit(True)
        except GitError as e:
            self.jobs._log("", "out")
            self.jobs._log("!!! " + str(e), "err")
            if e.hint:
                self.jobs._log("--> " + e.hint, "hint")
            self.signals.done.emit(False)
        except Exception as e:
            self.jobs._log("!!! Unexpected error: " + repr(e), "err")
            self.signals.done.emit(False)


# --------------------------------------------------------------- the UI -----

class IdentityDialog(QDialog):
    def __init__(self, parent, name="", email=""):
        super().__init__(parent)
        self.setWindowTitle("Git identity")
        self.setMinimumWidth(420)
        self.result_value = None
        lay = QVBoxLayout(self)
        grid = QGridLayout()
        grid.addWidget(QLabel("Your name:"), 0, 0)
        self.name_e = QLineEdit(name)
        self.name_e.setMinimumWidth(280)
        grid.addWidget(self.name_e, 0, 1)
        grid.addWidget(QLabel("Your email:"), 1, 0)
        self.email_e = QLineEdit(email)
        self.email_e.setMinimumWidth(280)
        grid.addWidget(self.email_e, 1, 1)
        lay.addLayout(grid)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.name_e.setFocus()

    def _save(self):
        n = self.name_e.text().strip()
        e = self.email_e.text().strip()
        if not n or "@" not in e:
            QMessageBox.critical(self, "Invalid", "Enter a name and a valid email.")
            return
        self.result_value = (n, e)
        self.accept()


class ConflictDialog(QDialog):
    """Says what happened on each branch and offers to keep one side.

    Git stops when both branches changed the same lines; it will not guess.
    This turns that dead end into one question, with the facts needed to
    answer it: which files, what happened to each, and what was committed on
    each side since the two parted ways.
    """

    def __init__(self, parent, report):
        super().__init__(parent)
        self.setWindowTitle("Two different versions - which one wins?")
        self.setStyleSheet(APP_QSS)
        self.setMinimumWidth(720)
        self.choice = None
        ours, theirs = report["ours"], report["theirs"]
        files = report["files"]

        lay = QVBoxLayout(self)
        head = QLabel(f"'{theirs}' and '{ours}' changed the same lines, so the "
                      f"merge stopped.")
        head.setWordWrap(True)
        head.setStyleSheet(f"color: {C_ERR}; font-weight: 700; font-size: 13px;")
        lay.addWidget(head)

        intro = QLabel(
            f"Everything else was merged automatically. These {len(files)} "
            f"file(s) need a decision:")
        intro.setWordWrap(True)
        lay.addWidget(intro)

        flist = QTextEdit()
        flist.setReadOnly(True)
        flist.setMaximumHeight(120)
        flist.setPlainText("\n".join(
            f"{path}   -   {unmerged_text(code, ours, theirs)}"
            for path, code in files) or "(none)")
        lay.addWidget(flist)

        lay.addWidget(QLabel("What was done on each side since they parted ways:"))
        cols = QHBoxLayout()
        for title, commits in (
                (f"'{ours}'  (where you are standing now)", report["ours_commits"]),
                (f"'{theirs}'  (the one being merged in)", report["theirs_commits"])):
            box = QGroupBox(title)
            bl = QVBoxLayout(box)
            view = QTextEdit()
            view.setReadOnly(True)
            view.setMinimumHeight(130)
            view.setPlainText("\n".join(commits) or "(nothing)")
            bl.addWidget(view)
            cols.addWidget(box)
        lay.addLayout(cols)

        note = QLabel(
            "Keeping one side applies only to the files listed above. The "
            "version you drop is not lost - it stays in the history of its own "
            "branch, so it can be fetched back later.")
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {C_INFO};")
        lay.addWidget(note)

        row = QHBoxLayout()
        b_theirs = QPushButton(f"Keep the '{theirs}' version")
        b_theirs.setObjectName("primary")
        b_theirs.setToolTip(f"Overwrite those files with the version from "
                            f"'{theirs}', finish the merge and carry on.")
        b_theirs.clicked.connect(lambda: self._pick("theirs"))
        row.addWidget(b_theirs)
        b_ours = QPushButton(f"Keep the '{ours}' version")
        b_ours.setToolTip(f"Leave those files as they are on '{ours}' and finish "
                          f"the merge, ignoring what '{theirs}' did to them.")
        b_ours.clicked.connect(lambda: self._pick("ours"))
        row.addWidget(b_ours)
        row.addStretch()
        b_no = QPushButton("Leave it - I'll do it in VS Code")
        b_no.setToolTip("Change nothing. The stopped merge stays as it is so you "
                        "can go through the files by hand.")
        b_no.clicked.connect(self.reject)
        row.addWidget(b_no)
        lay.addLayout(row)

    def _pick(self, side):
        self.choice = side
        self.accept()


class App(QWidget):
    def __init__(self):
        super().__init__()
        ver = _app_version()
        self.setWindowTitle(f"Git Work {ver}" if ver else "Git Work (source)")
        self.resize(780, 720)
        self.setStyleSheet(APP_QSS)
        if ICON.exists():
            self.setWindowIcon(QIcon(str(ICON)))

        self.cfg = load_config()
        self.repo = None
        self.busy = False
        self.pool = QThreadPool.globalInstance()
        self._worker = None
        self._action_buttons = []
        self._pending_pick = ""   # branch the user picked but has not switched to
        self._step = {}           # what "What to do now" is currently offering
        self._info = {}           # last state read, so typing can re-word the step

        self._build_ui()
        self._init_repo()

    # -- layout ------------------------------------------------------------

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setSpacing(8)

        # What to do now - one sentence and the single button that does it, so
        # the window can be used without knowing any git vocabulary. Everything
        # below it stays available for doing things by hand.
        sg = QGroupBox("What to do now")
        sl = QHBoxLayout(sg)
        self.step_lbl = QLabel("")
        self.step_lbl.setWordWrap(True)
        self.step_lbl.setStyleSheet(f"color: {C_TEXT}; font-weight: 600;")
        sl.addWidget(self.step_lbl, 1)
        self.step_btn = QPushButton("")
        self.step_btn.setObjectName("primary")
        self.step_btn.setMinimumWidth(210)
        self.step_btn.clicked.connect(self._on_step)
        sl.addWidget(self.step_btn)
        root.addWidget(sg)

        # Repository
        rg = QGroupBox("Repository")
        rl = QHBoxLayout(rg)
        self.repo_lbl = QLabel("(none selected)")
        self.repo_lbl.setStyleSheet(f"color: {C_INFO};")
        rl.addWidget(self.repo_lbl, 1)
        b_change = QPushButton("Change...")
        b_change.setToolTip("Pick a different project folder (git repository).\n"
                            "Your choice is remembered for next time.")
        b_change.clicked.connect(self._choose_repo)
        rl.addWidget(b_change)
        b_code = QPushButton("Open in VS Code")
        b_code.setToolTip("Open this repository in VS Code (useful for resolving\n"
                          "conflicts in Source Control).")
        b_code.clicked.connect(self._open_vscode)
        rl.addWidget(b_code)
        root.addWidget(rg)

        # Identity
        ig = QGroupBox("Identity (who your commits are from)")
        il = QHBoxLayout(ig)
        self.id_lbl = QLabel("...")
        il.addWidget(self.id_lbl, 1)
        b_id = QPushButton("Change...")
        b_id.setToolTip("Set the name and email attached to your commits\n"
                        "(stored in git's global settings on this computer).")
        b_id.clicked.connect(self._edit_identity)
        il.addWidget(b_id)
        root.addWidget(ig)

        # Branch and status ("&" in a group box title is eaten as a shortcut
        # and the title comes out as "Branch  status")
        bg = QGroupBox("Branch and status")
        bl = QVBoxLayout(bg)
        # The box alone used to be both "where I am" and "where I want to go",
        # so a pick looked like a move. This line always says where git
        # actually is, on its own full-width row so long names still fit.
        self.here_lbl = QLabel("")
        self.here_lbl.setWordWrap(True)
        self.here_lbl.setStyleSheet(f"color: {C_TEXT}; font-weight: 600;")
        bl.addWidget(self.here_lbl)
        r1 = QHBoxLayout()
        r1.addWidget(QLabel("Branch:"))
        self.branch_cb = QComboBox()
        self.branch_cb.setMinimumWidth(220)
        self.branch_cb.setToolTip(
            "The branch you want to work on. Branches shown as 'origin/name'\n"
            "exist only on the server - picking one creates a local copy.")
        # activated fires only when the user picks something, never on a
        # rebuild, so a hand-made pick can be told apart and kept.
        self.branch_cb.activated.connect(self._on_branch_picked)
        r1.addWidget(self.branch_cb)
        for text, cb, tip in (
            ("Switch", self._on_switch,
             "Move to the branch selected in the box on the left.\n"
             "If you have uncommitted changes you'll be offered a stash."),
            ("New...", self._on_new,
             "Create a new branch starting from the current one\n"
             "and switch to it."),
            ("Delete...", self._on_delete,
             "Delete a fully merged local branch (you pick which one).\n"
             "Branches with unmerged work are refused - nothing is lost."),
        ):
            btn = QPushButton(text)
            btn.setToolTip(tip)
            btn.clicked.connect(cb)
            r1.addWidget(btn)
            self._action_buttons.append(btn)
        r1.addStretch()
        bl.addLayout(r1)
        r2 = QHBoxLayout()
        r2.addWidget(QLabel("Status:"))
        self.status_lbl = QLabel("")
        r2.addWidget(self.status_lbl, 1)
        b_fetch = QPushButton("Fetch")
        b_fetch.setToolTip("Ask the server what's new. Changes nothing in your\n"
                           "files - only updates the status line. Always safe.")
        b_fetch.clicked.connect(self._on_fetch)
        r2.addWidget(b_fetch)
        self._action_buttons.append(b_fetch)
        b_refresh = QPushButton("Refresh")
        b_refresh.setToolTip("Re-read the branch list and status shown in this\n"
                             "window (does not contact the server).")
        b_refresh.clicked.connect(self._refresh)
        r2.addWidget(b_refresh)
        bl.addLayout(r2)
        root.addWidget(bg)

        # Commit message (single line by default, expandable to multi-line)
        mg = QGroupBox("Commit message (leave empty to just push what is already committed)")
        ml = QVBoxLayout(mg)
        mrow = QHBoxLayout()
        self.msg_edit = QLineEdit()
        self.msg_edit.setPlaceholderText("What did you change?")
        # Start every day's message with the date, the team's convention
        # (e.g. "15072026 konec dne"). The date on its own is a valid
        # message - only an empty box means "just push".
        self.msg_edit.setText(self._today_prefix() + " ")
        # Re-word the step once typing settles: the panel nags for a message
        # only while there isn't one.
        self._step_timer = QTimer(self)
        self._step_timer.setSingleShot(True)
        self._step_timer.setInterval(500)
        self._step_timer.timeout.connect(lambda: self._update_step(self._info))
        self.msg_edit.textChanged.connect(self._step_timer.start)
        mrow.addWidget(self.msg_edit, 1)
        self.msg_expand_btn = QPushButton("▼ More")
        self.msg_expand_btn.setFixedWidth(70)
        self.msg_expand_btn.setToolTip("Expand to a bigger box for a longer,\n"
                                       "multi-line commit message.")
        self.msg_expand_btn.clicked.connect(self._toggle_msg_expand)
        mrow.addWidget(self.msg_expand_btn)
        ml.addLayout(mrow)
        self.msg_multi = QTextEdit()
        self.msg_multi.setPlaceholderText("What did you change?\n\n- bullet points welcome\n- second line...")
        self.msg_multi.setFixedHeight(100)
        self.msg_multi.hide()
        ml.addWidget(self.msg_multi)
        root.addWidget(mg)

        # Actions
        ag = QGroupBox("Actions")
        al = QHBoxLayout(ag)
        b_pull = QPushButton("Pull")
        b_pull.setToolTip("Download new commits from the server into your\n"
                          "current branch (brings you up to date).")
        b_pull.clicked.connect(self._on_pull)
        al.addWidget(b_pull)
        self._action_buttons.append(b_pull)
        b_cp = QPushButton("Commit + Push")
        b_cp.setObjectName("primary")
        b_cp.setToolTip("Save your changes as a commit (needs a message above)\n"
                        "and upload your branch to the server.")
        b_cp.clicked.connect(self._on_commit_push)
        al.addWidget(b_cp)
        self._action_buttons.append(b_cp)
        b_merge = QPushButton(f"Merge into {TARGET}")
        b_merge.setToolTip(f"Publish your branch's work into the shared '{TARGET}'\n"
                           "branch (commit + push + merge, asks first).")
        b_merge.clicked.connect(self._on_merge)
        al.addWidget(b_merge)
        self._action_buttons.append(b_merge)
        b_sync = QPushButton("Sync")
        b_sync.setObjectName("primary")
        b_sync.setToolTip("One click: fetch + commit (if a message is given)\n"
                          "+ pull + push. Makes you and the server match.")
        b_sync.clicked.connect(self._on_sync)
        al.addWidget(b_sync)
        self._action_buttons.append(b_sync)
        self.stash_btn = QPushButton("Restore stash")
        self.stash_btn.setToolTip("Bring back the changes that were put aside\n"
                                  "(stashed) when you switched branches.")
        self.stash_btn.clicked.connect(self._on_stash_pop)
        al.addWidget(self.stash_btn)
        self._action_buttons.append(self.stash_btn)
        al.addStretch()
        root.addWidget(ag)

        # Danger zone
        dg = QGroupBox("Danger zone - can destroy work, use with care")
        dg.setObjectName("dangerZone")
        dl = QVBoxLayout(dg)
        warn = QLabel("These overwrite or delete history/changes. Read each warning "
                      "before confirming.")
        warn.setStyleSheet(f"color: {C_ERR};")
        dl.addWidget(warn)
        dr = QHBoxLayout()
        for text, cb, tip in (
            ("Force push", self._on_force_push,
             "Overwrite the server copy of your branch with your local version.\n"
             "Anything on the server that you don't have will be LOST."),
            ("Hard reset to server", self._on_hard_reset,
             "Throw away ALL local commits and changes on this branch and make\n"
             "it identical to the server. Cannot be undone."),
            ("Discard ALL changes", self._on_discard_all,
             "Permanently delete every uncommitted change AND every untracked\n"
             "file in the repository. Cannot be undone."),
            ("Force delete branch", self._on_force_delete,
             "Delete a branch even if it has commits that were never merged.\n"
             "Those commits will be LOST."),
        ):
            btn = QPushButton(text)
            btn.setToolTip(tip)
            btn.clicked.connect(cb)
            dr.addWidget(btn)
            self._action_buttons.append(btn)
        dr.addStretch()
        dl.addLayout(dr)
        root.addWidget(dg)

        # Log
        lg = QGroupBox("Log")
        ll = QVBoxLayout(lg)
        # Progress line: which step is running and for how long, so a slow
        # step is visibly alive instead of looking like a hang.
        pl = QHBoxLayout()
        self.prog_bar = QProgressBar()
        self.prog_bar.setTextVisible(False)   # % is in the label: readable
        self.prog_bar.setFixedWidth(260)
        self.prog_bar.setRange(0, 1000)
        self.prog_bar.setValue(0)
        pl.addWidget(self.prog_bar)
        self.prog_lbl = QLabel("Ready.")
        self.prog_lbl.setStyleSheet(f"color: {C_INFO};")
        pl.addWidget(self.prog_lbl)
        pl.addStretch()
        ll.addLayout(pl)
        self._job_t0 = 0.0
        self._step_t0 = 0.0
        self._step_no = 0
        self._step_text = ""
        self._step_frac = 0.0
        self._steps_total = 1
        self._job_name = ""
        self._prog_timer = QTimer(self)
        self._prog_timer.setInterval(1000)
        self._prog_timer.timeout.connect(self._show_progress)
        self.log = QTextEdit()
        self.log.setReadOnly(True)
        self.log.document().setDefaultStyleSheet("")
        f = self.log.font()
        f.setFamily("Consolas")
        f.setPointSize(9)
        self.log.setFont(f)
        ll.addWidget(self.log)
        root.addWidget(lg, 1)

    # -- repo handling -----------------------------------------------------

    def _init_repo(self):
        candidate = self.cfg.get("repo") or str(Path(__file__).resolve().parent)
        top = repo_toplevel(candidate)
        if top:
            self._set_repo(top, remember=False)
        else:
            self._append("No git repository selected yet. Click 'Change...' to "
                         "pick your project folder.", "hint")
            self._update_step({})
            self._set_ui_enabled(False)

    def _choose_repo(self):
        start = str(self.repo or self.cfg.get("repo") or Path.home())
        chosen = QFileDialog.getExistingDirectory(
            self, "Select the git repository folder", start)
        if not chosen:
            return
        top = repo_toplevel(chosen)
        if not top:
            QMessageBox.critical(
                self, "Not a git repository",
                f"'{chosen}' is not inside a git repository.\n\nPick the folder "
                "that contains your project (the one with the hidden .git).")
            return
        self._set_repo(top, remember=True)

    def _set_repo(self, top, remember):
        self.repo = Path(top)
        self.repo_lbl.setText(str(self.repo))
        if remember:
            self.cfg["repo"] = str(self.repo)
            save_config(self.cfg)
        self._set_ui_enabled(True)
        self._append(f"Repository: {self.repo}", "info")
        self._refresh_identity()
        self._check_remote()
        self._check_autocrlf()
        self._refresh()

    def _open_vscode(self):
        if not self.repo:
            return
        try:
            subprocess.Popen("code .", cwd=str(self.repo), shell=True)
        except Exception as e:
            QMessageBox.warning(self, "VS Code", f"Could not open VS Code:\n{e}")

    def _set_ui_enabled(self, on):
        for b in self._action_buttons:
            b.setEnabled(on)
        self.branch_cb.setEnabled(on)
        self.step_btn.setEnabled(on and bool(self._step.get("button")))

    # -- identity ----------------------------------------------------------

    def _refresh_identity(self):
        if not self.repo:
            return
        name, email = get_identity(self.repo)
        if name and email:
            self.id_lbl.setText(f"You are: {name} <{email}>")
            self.id_lbl.setStyleSheet(f"color: {C_TEXT};")
        else:
            self.id_lbl.setText("Not set - click Change... before committing.")
            self.id_lbl.setStyleSheet(f"color: {C_ERR}; font-weight: 600;")

    def _edit_identity(self):
        name, email = get_identity(self.repo) if self.repo else ("", "")
        dlg = IdentityDialog(self, name, email)
        if dlg.exec() and dlg.result_value:
            n, e = dlg.result_value
            git_capture(self.repo, "config", "--global", "user.name", n)
            git_capture(self.repo, "config", "--global", "user.email", e)
            self._append(f"Identity set to {n} <{e}> (global).", "ok")
            self._refresh_identity()

    def _ensure_identity(self) -> bool:
        name, email = get_identity(self.repo)
        if name and email:
            return True
        QMessageBox.information(
            self, "Set your identity",
            "Before your first commit, tell git who you are.\n\n"
            "Enter your name and email in the next dialog.")
        self._edit_identity()
        name, email = get_identity(self.repo)
        return bool(name and email)

    def _check_remote(self):
        """Every action here talks to a server called 'origin'. Somebody who
        cloned by hand may not have one, and would otherwise only find out from
        a failed push."""
        rc, out, _ = git_capture(self.repo, "remote")
        names = out.split() if rc == 0 else []
        if "origin" in names:
            return
        if names:
            self._append(
                f"This project's server is called '{names[0]}', not 'origin'. "
                "Every button here uses 'origin', so they will fail. Ask "
                "whoever set the project up, or re-clone it normally.", "err")
        else:
            self._append(
                "This project has no server attached, so nothing can be sent "
                "up or taken down - only local saves will work.", "err")

    def _check_autocrlf(self):
        rc, out, _ = git_capture(self.repo, "config", "core.autocrlf")
        if rc != 0 or not out.strip():
            self._append(
                "Tip: line-ending setting is not configured. On Windows, run "
                "once:  git config --global core.autocrlf true  (prevents noisy "
                "'whole file changed' diffs across the team).", "hint")

    # -- branch / status ---------------------------------------------------

    def _refresh(self):
        if not self.repo:
            return
        local = list_branches(self.repo)
        remote_only = list_remote_only_branches(self.repo)
        info = status_info(self.repo)
        cur = "" if info["detached"] else (info["branch"] or current_branch(self.repo))
        # A pick the user made by hand has to survive the refresh that follows
        # every action. It used to be overwritten with the current branch, so
        # the chosen name vanished and Switch then quietly did nothing.
        keep = self._pending_pick if self._pending_pick in (local + remote_only) else ""
        self.branch_cb.blockSignals(True)
        self.branch_cb.clear()
        self.branch_cb.addItems(local)
        if remote_only:
            self.branch_cb.insertSeparator(self.branch_cb.count())
            self.branch_cb.addItems(remote_only)
        want = keep or cur
        idx = self.branch_cb.findText(want)
        if idx >= 0:
            self.branch_cb.setCurrentIndex(idx)
        elif want:
            self.branch_cb.addItem(want)
            self.branch_cb.setCurrentText(want)
        self.branch_cb.blockSignals(False)
        self._pending_pick = keep
        self._info = info
        self._update_here(info, cur)
        self._update_status_badge(info)
        self._update_step(info)
        try:
            self.stash_btn.setEnabled(not self.busy and has_stash(self.repo))
        except Exception:
            pass

    def _update_step(self, info):
        """Fill the 'What to do now' panel from the real state."""
        name, email = get_identity(self.repo) if self.repo else ("", "")
        self._step = next_step(self.repo, info or {"detached": False, "branch": "",
                                                   "changes": 0, "upstream": None,
                                                   "ahead": 0, "behind": 0},
                               bool(name and email),
                               bool(self._commit_message()), TARGET)
        self.step_lbl.setText(self._step["text"])
        self.step_lbl.setStyleSheet(f"color: {self._step['tone']}; font-weight: 600;")
        label = self._step["button"]
        self.step_btn.setText(label)
        self.step_btn.setVisible(bool(label))
        self.step_btn.setEnabled(bool(label) and not self.busy)

    def _on_step(self):
        """Do the one thing the panel is offering."""
        action = self._step.get("action")
        if action == "identity":
            self._edit_identity()
        elif action == "pick":
            # Open the list for them instead of asking them to find it.
            self.branch_cb.setFocus()
            self.branch_cb.showPopup()
        elif action == "switch":
            self._on_switch()
        elif action == "new":
            self._on_new()
        elif action == "pull":
            self._on_pull()
        elif action == "commit_push":
            if self._info.get("changes") and not self._commit_message():
                self._append("Write in one line what you changed, then click the "
                             "button again.", "hint")
                self.msg_edit.setFocus()
                return
            self._on_commit_push()
        elif action == "get_shared":
            self._start_job(lambda j: j.get_shared())
        elif action == "merge":
            self._on_merge()

    def _on_branch_picked(self, _index):
        self._pending_pick = self.branch_cb.currentText().strip()
        if self.repo:
            info = status_info(self.repo)
            cur = "" if info["detached"] else info["branch"]
            self._update_here(info, cur)

    def _update_here(self, info, cur):
        """Say where git really is, and whether the box is only a plan so far."""
        if info["detached"]:
            self.here_lbl.setText("You are on: NO branch")
            self.here_lbl.setStyleSheet(f"color: {C_ERR}; font-weight: 600;")
            return
        pick = self._selected_branch()
        if pick and pick != cur and pick != f"origin/{cur}":
            self.here_lbl.setText(
                f"You are on: {cur}  -  the box shows '{pick}'; you are not "
                "there until you click Switch")
            self.here_lbl.setStyleSheet(f"color: {C_WARN}; font-weight: 600;")
        else:
            self.here_lbl.setText(f"You are on: {cur}" if cur else "You are on: ?")
            self.here_lbl.setStyleSheet(f"color: {C_TEXT}; font-weight: 600;")

    def _update_status_badge(self, info):
        if info["detached"]:
            self.status_lbl.setText("detached HEAD - switch to a branch")
            self.status_lbl.setStyleSheet(f"color: {C_ERR}; font-weight: 600;")
            return
        parts = []
        color = C_OK
        parts.append(f"{info['changes']} file(s) changed" if info["changes"] else "clean")
        if info["changes"]:
            color = C_WARN
        if info["upstream"] is None:
            parts.append("not on server yet")
            color = C_WARN
        else:
            a, b = info["ahead"], info["behind"]
            if a and b:
                parts.append(f"{a} ahead / {b} behind - Pull then Push")
                color = C_ERR
            elif b:
                parts.append(f"{b} behind - Pull")
                color = C_WARN
            elif a:
                parts.append(f"{a} ahead - Push")
                color = C_WARN
            elif info["changes"]:
                # "up to date" next to a pile of changed files reads as a
                # contradiction - it only ever meant "no commits waiting".
                parts.append("committed work is up to date - these files are not "
                             "committed yet")
            else:
                parts.append("up to date")
        if info["branch"] in PROTECTED:
            parts.append("(shared branch!)")
            color = C_ERR
        self.status_lbl.setText("   •   ".join(parts))
        self.status_lbl.setStyleSheet(f"color: {color}; font-weight: 600;")

    def _selected_branch(self) -> str:
        b = self.branch_cb.currentText().strip()
        return "" if b.startswith("(") else b

    # -- commit message ----------------------------------------------------

    def _toggle_msg_expand(self):
        if self.msg_multi.isHidden():
            # Expand. Seed the big box from the one-liner, but don't clobber a
            # longer message that's just collapsed (unchanged first line).
            line = self.msg_edit.text()
            existing = self.msg_multi.toPlainText()
            first = existing.splitlines()[0] if existing.strip() else ""
            if line.strip() and line != first:
                self.msg_multi.setPlainText(line)
            self.msg_edit.hide()
            self.msg_multi.show()
            self.msg_expand_btn.setText("▲ Less")
            self.msg_multi.setFocus()
        else:
            # Collapse: show the first line; the full text stays in the big box
            # and is still what gets committed (see _commit_message).
            text = self.msg_multi.toPlainText()
            self.msg_edit.setText(text.splitlines()[0] if text.strip() else "")
            self.msg_multi.hide()
            self.msg_edit.show()
            self.msg_expand_btn.setText("▼ More")

    @staticmethod
    def _today_prefix() -> str:
        return datetime.now().strftime("%d%m%Y")

    def _commit_message(self) -> str:
        # The big box wins while it has a multi-line message whose first line
        # still matches the collapsed one-liner (user just collapsed the view).
        multi = self.msg_multi.toPlainText().strip()
        line = self.msg_edit.text().strip()
        if not self.msg_multi.isHidden():
            msg = multi
        elif multi and "\n" in multi and multi.splitlines()[0].strip() == line:
            msg = multi
        else:
            msg = line
        # A bare date counts as a real message - it is what the box is
        # prefilled with, and committing under it beats silently skipping the
        # commit. Only a truly empty box means "just push what is already
        # committed".
        return msg

    def _confirm_push_only(self, action) -> bool:
        """Guard the silent trap: changed files plus an empty message box means
        the action pushes old commits and quietly leaves today's work behind.
        Returns True if the action may go ahead."""
        if self._commit_message():
            return True
        n = status_info(self.repo)["changes"]
        if not n:
            return True
        ans = QMessageBox.question(
            self, "Empty commit message",
            f"You have {n} changed file(s), but the commit message box is empty.\n\n"
            f"Yes = {action} only what is already committed and leave those "
            "files on this PC\n"
            "No  = cancel so I can type a message (the date on its own is "
            "enough)",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        return ans == QMessageBox.Yes

    def _on_switch(self):
        target = self._selected_branch()
        # Both of these used to end in silence, which is why "I picked a branch
        # and clicked Switch" could look like the button was broken.
        if not target:
            QMessageBox.information(
                self, "No branch picked",
                "Pick a branch name in the Branch box first, then click Switch.")
            return
        cur = current_branch(self.repo)
        if target == cur:
            QMessageBox.information(
                self, "Already there", f"You are already on '{target}'.")
            self._pending_pick = ""
            self._refresh()
            return
        from_remote = target in list_remote_only_branches(self.repo)
        if from_remote:
            local = target.split("/", 1)[1]
            if QMessageBox.question(
                    self, "Branch from the server",
                    f"'{target}' exists only on the server.\n\nCreate your own "
                    f"copy of it here (as '{local}') and switch to it?",
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.Yes) != QMessageBox.Yes:
                return
        stash = False
        if status_info(self.repo)["changes"]:
            ans = QMessageBox.question(
                self, "Uncommitted changes",
                "You have uncommitted changes on this branch.\n\n"
                "Yes = stash them and switch (restore later with 'Restore stash')\n"
                "No  = cancel and let me commit first",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if ans != QMessageBox.Yes:
                return
            stash = True
        self._pending_pick = ""
        self._start_job(lambda j: j.checkout(target, stash, from_remote))

    def _on_new(self):
        name, ok = QInputDialog.getText(self, "New branch", "Name of the new branch:")
        if not ok or not name.strip():
            return
        name = name.strip()
        if " " in name or name.startswith("-"):
            QMessageBox.critical(self, "Invalid name",
                                 "Branch names can't contain spaces or start with '-'.")
            return
        self._start_job(lambda j: j.new_branch(name))

    def _pick_branch_to_delete(self, title) -> str:
        """Let the user pick a deletable branch (not current, not protected)."""
        cur = current_branch(self.repo)
        deletable = [b for b in list_branches(self.repo)
                     if b != cur and b not in PROTECTED]
        if not deletable:
            QMessageBox.information(
                self, title,
                "There is no branch that can be deleted.\n\n(The branch you are "
                f"standing on and the shared '{TARGET}' branch are protected.)")
            return ""
        name, ok = QInputDialog.getItem(
            self, title, "Which branch do you want to delete?",
            deletable, 0, False)
        return name if ok else ""

    def _on_delete(self):
        target = self._pick_branch_to_delete("Delete branch")
        if not target:
            return
        if QMessageBox.question(
                self, "Delete branch",
                f"Delete local branch '{target}'?\n\nUnmerged work will be kept "
                "(git refuses to delete it); this only removes a fully merged branch.",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        self._start_job(lambda j: j.delete_branch(target))

    # -- everyday action handlers -----------------------------------------

    def _ensure_on_branch(self) -> bool:
        """Stop before an action that needs a branch, and say which box fixes
        it. Otherwise these actions only fail deep inside git."""
        if not status_info(self.repo)["detached"]:
            return True
        local = list_branches(self.repo)
        extra = (f"\n\nBranches on this PC: {', '.join(local)}"
                 if local else "")
        QMessageBox.warning(
            self, "You are not on a branch",
            "Right now your files belong to no branch (git calls this a "
            "detached HEAD), so there is nothing to commit onto and nothing to "
            "push.\n\nPick your branch in the Branch box and click Switch "
            "first - the line next to it then has to say 'You are on: <your "
            "branch>'." + extra)
        return False

    def _on_fetch(self):
        self._start_job(lambda j: j.fetch())

    def _on_pull(self):
        if not self._ensure_on_branch():
            return
        self._start_job(lambda j: j.pull())

    def _on_commit_push(self):
        if not self._ensure_on_branch():
            return
        msg = self._commit_message()
        if status_info(self.repo)["changes"] and not self._ensure_identity():
            return
        if not self._confirm_push_only("push"):
            return
        if current_branch(self.repo) in PROTECTED and QMessageBox.question(
                self, "Shared branch",
                "You are on the shared 'main' branch. Personal work usually goes "
                "on your own branch.\n\nCommit + Push here anyway?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        self._start_job(lambda j: j.commit_push(msg))

    def _on_sync(self):
        if not self._ensure_on_branch():
            return
        msg = self._commit_message()
        if status_info(self.repo)["changes"] and not self._ensure_identity():
            return
        if not self._confirm_push_only("sync"):
            return
        self._start_job(lambda j: j.sync(msg))

    def _on_merge(self):
        if not self._ensure_on_branch():
            return
        if current_branch(self.repo) == TARGET:
            QMessageBox.warning(self, "On main",
                                f"Switch to your working branch before merging into '{TARGET}'.")
            return
        msg = self._commit_message()
        if status_info(self.repo)["changes"] and not self._ensure_identity():
            return
        # Merging refuses to run with work left uncommitted, so say that here
        # instead of starting a job that only fails.
        if not msg and status_info(self.repo)["changes"]:
            QMessageBox.warning(
                self, "Empty commit message",
                "You have changed files and the commit message box is empty, so "
                f"the merge would publish an older state into '{TARGET}'.\n\n"
                "Type a message first (the date on its own is enough).")
            return
        if QMessageBox.question(
                self, "Confirm merge",
                f"This will push your branch and merge it into '{TARGET}'.\n\nContinue?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        self._start_job(lambda j: j.merge_to_main(msg))

    def _on_stash_pop(self):
        if QMessageBox.question(
                self, "Restore stash",
                "Restore your most recently stashed changes onto this branch?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        self._start_job(lambda j: j.stash_pop())

    # -- dangerous handlers ------------------------------------------------

    def _typed_confirm(self, title, message, word) -> bool:
        text, ok = QInputDialog.getText(
            self, title, message + f"\n\nType {word} to confirm:")
        return ok and text.strip() == word

    def _on_force_push(self):
        cur = current_branch(self.repo)
        if cur in PROTECTED and QMessageBox.warning(
                self, "Force push to SHARED branch",
                f"'{cur}' is the shared branch. Force-pushing it can erase other "
                "people's work.\n\nAre you absolutely sure?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        if QMessageBox.warning(
                self, "Force push",
                f"Overwrite the server copy of '{cur}' with your local version?\n\n"
                "Anything on the server that you don't have will be lost.",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        self._start_job(lambda j: j.force_push())

    def _on_hard_reset(self):
        cur = current_branch(self.repo)
        if not self._typed_confirm(
                "Hard reset to server",
                f"This throws away ALL your local commits and changes on '{cur}' "
                "and makes it identical to the server. This cannot be undone here.",
                "RESET"):
            return
        self._start_job(lambda j: j.hard_reset_to_server())

    def _on_discard_all(self):
        if not self._typed_confirm(
                "Discard ALL changes",
                "This permanently deletes every uncommitted change AND every "
                "untracked file (including data not saved anywhere else).",
                "DISCARD"):
            return
        self._start_job(lambda j: j.discard_all())

    def _on_force_delete(self):
        target = self._pick_branch_to_delete("Force delete branch")
        if not target:
            return
        if not self._typed_confirm(
                "Force delete branch",
                f"Delete branch '{target}' even if it has commits that were never "
                "merged. Those commits will be lost.",
                "DELETE"):
            return
        self._start_job(lambda j: j.force_delete_branch(target))

    # -- job runner --------------------------------------------------------

    def _start_job(self, fn):
        if not self.repo or self.busy:
            return
        self.busy = True
        self._set_ui_enabled(False)
        self._append("=" * 64, "info")
        worker = GitWorker(self.repo, TARGET, fn)
        worker.signals.log.connect(self._append)
        worker.signals.step.connect(self._on_step_started)
        worker.signals.frac.connect(self._on_step_frac)
        worker.signals.done.connect(self._on_job_done)
        self._worker = worker
        # How many git commands this action took last time = the bar's length.
        # The first run of an action guesses; a run that needs more steps
        # than expected stretches the bar instead of overflowing it.
        names = getattr(getattr(fn, "__code__", None), "co_names", ())
        self._job_name = names[0] if names else ""
        self._steps_total = int(self.cfg.get("job_steps", {})
                                .get(self._job_name, 6))
        self._job_t0 = self._step_t0 = time.monotonic()
        self._step_no = 0
        self._step_frac = 0.0
        self._step_text = "Starting"
        self.prog_lbl.setStyleSheet(f"color: {C_TEXT}; font-weight: 600;")
        self._show_progress()
        self._prog_timer.start()
        self.pool.start(worker)

    def _on_step_started(self, text):
        self._step_no += 1
        self._step_frac = 0.0
        self._step_text = text
        self._step_t0 = time.monotonic()
        self._show_progress()

    def _on_step_frac(self, f):
        self._step_frac = max(0.0, min(1.0, f))
        self._show_progress()

    @staticmethod
    def _mmss(seconds):
        s = int(seconds)
        return f"{s // 60}:{s % 60:02d}"

    def _job_fraction(self):
        done = max(self._step_no - 1, 0) + self._step_frac
        total = max(self._steps_total, self._step_no)
        return min(done / total, 0.99) if total else 0.0

    def _show_progress(self):
        now = time.monotonic()
        f = self._job_fraction()
        self.prog_bar.setValue(int(f * 1000))
        text = (f"{int(f * 100)} %   Step {self._step_no} of "
                f"{max(self._steps_total, self._step_no)}: {self._step_text}"
                f" - {self._mmss(now - self._step_t0)}")
        if self._step_no > 1:
            text += f"   (total {self._mmss(now - self._job_t0)})"
        self.prog_lbl.setText(text)

    def _stop_progress(self, ok):
        self._prog_timer.stop()
        if ok and self._job_name and self._step_no:
            self.cfg.setdefault("job_steps", {})[self._job_name] = self._step_no
            save_config(self.cfg)
        self.prog_bar.setValue(1000 if ok else self.prog_bar.value())
        took = self._mmss(time.monotonic() - self._job_t0)
        self.prog_lbl.setText(f"Finished in {took}." if ok
                              else f"Stopped at step {self._step_no}: "
                                   f"{self._step_text} ({took}).")
        self.prog_lbl.setStyleSheet(f"color: {C_OK if ok else C_ERR};")

    def _reset_commit_message(self):
        """Fresh date prefill after a successful action (also rolls the date
        over midnight). A failed job keeps the message for the retry."""
        self.msg_multi.clear()
        self.msg_edit.setText(self._today_prefix() + " ")
        if not self.msg_multi.isHidden():
            self.msg_multi.setPlainText(self._today_prefix() + " ")

    def _roll_date_prefill(self):
        """Keep a still-untouched date prefill on today's date (window left
        open past midnight). Only a bare date is rewritten - a typed message
        and a deliberately emptied box are both left exactly as they are."""
        if not self.msg_multi.isHidden() or self.msg_multi.toPlainText().strip():
            return
        line = self.msg_edit.text().strip()
        today = self._today_prefix()
        if line.isdigit() and len(line) == 8 and line != today:
            self.msg_edit.setText(today + " ")

    def _on_job_done(self, ok):
        # Read the flags before the worker reference is dropped below.
        committed = bool(self._worker and self._worker.jobs.committed)
        conflict = self._worker.jobs.conflict if self._worker else None
        self._stop_progress(ok)
        self._append("--- done ---" if ok else "--- stopped ---", "ok" if ok else "err")
        # Only a run that really committed gets a fresh message. Otherwise the
        # box keeps exactly what it had, so an empty box stays visibly empty
        # instead of being refilled with today's date after the fact.
        if ok and committed:
            self._reset_commit_message()
        else:
            self._roll_date_prefill()
        self.busy = False
        self._set_ui_enabled(True)
        self._worker = None
        self._refresh()
        if conflict:
            self._ask_about_conflict(conflict)

    def _ask_about_conflict(self, report):
        """A stopped merge is a question, not a dead end: show what each side
        did and let the user say which version wins."""
        dlg = ConflictDialog(self, report)
        if not dlg.exec() or not dlg.choice:
            self._append(
                "Left as it is. The stopped merge is still open - resolve the "
                "files in VS Code > Source Control, Stage all and Commit, then "
                "press Refresh.", "hint")
            return
        side = dlg.choice
        keep = report["theirs"] if side == "theirs" else report["ours"]
        if QMessageBox.question(
                self, "Keep one version",
                f"Finish the merge with the '{keep}' version of those "
                f"{len(report['files'])} file(s)?\n\nThe other version stays in "
                f"the history of its branch.",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes) != QMessageBox.Yes:
            return
        self._start_job(lambda j: j.take_side(report, side))

    # -- log ---------------------------------------------------------------

    def _append(self, text, tag="out"):
        color = TAG_COLOR.get(tag, C_TEXT)
        weight = "font-weight:bold;" if tag in ("ok", "err") else ""
        safe = html.escape(text).replace("\n", "<br>")
        self.log.append(f'<span style="color:{color};{weight}">{safe}</span>')
        sb = self.log.verticalScrollBar()
        sb.setValue(sb.maximum())


def _set_app_id():
    if os.name == "nt":
        aumid = _icon_app_id("ELI.GitWork", ICON if ICON and ICON.exists() else None)
        if not aumid:
            return
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(aumid)
        except Exception:
            pass


# Note: a WM_SETICON / SetClassLongPtr "force taskbar icon" helper used to live
# here. Measured on Win11: with the window icon and the window-class icon set to
# two deliberately different images, the taskbar draws the *window* icon, so for
# Qt apps setWindowIcon is what sets the picture and forcing the class icon does
# nothing. (The Tk apps still need their set_app_icon helper, because there
# iconbitmap leaves the small slots on Tk's default feather.) The WM_SETICON in
# _nudge_taskbar_icon() is a different thing: it only takes the window's own
# icon away and back so Explorer reads it again.


def main():
    _set_app_id()
    app = QApplication(sys.argv)
    install_wheel_guard(app)
    if ICON.exists():
        app.setWindowIcon(QIcon(str(ICON)))
    w = App()
    w.show()
    _nudge_taskbar_icon(int(w.winId()))
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
