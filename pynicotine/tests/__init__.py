# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import subprocess
import sys


def check_display():
    """Without its display, GTK closes the tests without a word (segmentation fault) at the first widget. It's
    announced in DISPLAY and still doesn't answer when two runs of xvfb-run get the same number. Asked from another
    process, because some tests choose how GTK starts."""

    if not os.environ.get("DISPLAY") or os.environ.get("NICOTINE_GUI_TESTS") == "0":
        return

    no_display = 3
    process = subprocess.run([sys.executable, "-c", f"""
import sys
try:
    import gi
    gi.require_version("Gdk", "4.0")
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gdk
    from gi.repository import Gtk  # it opens the display
except (ImportError, ValueError):
    sys.exit()
sys.exit({no_display} if Gdk.Display.get_default() is None else 0)
"""], check=False, stderr=subprocess.PIPE, text=True)

    if process.returncode == no_display:
        raise RuntimeError(
            f"The display {os.environ['DISPLAY']} doesn't answer, no test can open a window: {process.stderr.strip()}")


check_display()
