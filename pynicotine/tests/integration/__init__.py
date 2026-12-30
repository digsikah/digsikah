# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import sys

if sys.platform == "win32":
    # As the program does when it starts, before the first window: afterwards, windows don't say their handle
    try:
        import gi
        gi.require_version("GdkWin32", "4.0")
        from gi.repository import GdkWin32  # noqa: F401  # pylint:disable=no-name-in-module,unused-import

    except (ImportError, ValueError):
        pass
