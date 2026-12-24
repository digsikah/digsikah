# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""A copy button that shows ✓ Copied for a moment. A copy from a menu (name, link, path...) shows the note of
sdnote instead."""

from pynicotine.gtkgui.widgets import clipboard
from pynicotine.gtkgui.widgets.sdnote import confirm_on_button


def copy_with_button(button, text):

    clipboard.copy_text(text, notify=False)
    confirm_on_button(button, _("Copied"))
