"""One withdrawn Tk root for the whole test run.

A second tk.Tk() in the same process fails at random ("Can't find a usable
tk.tcl"), so every test file shares this one. It is withdrawn at once: no
window is shown and nothing takes the keyboard focus.
"""
import tkinter as tk

import pytest


@pytest.fixture(scope="session")
def tk_root():
    r = tk.Tk()
    r.withdraw()
    yield r
    r.destroy()
