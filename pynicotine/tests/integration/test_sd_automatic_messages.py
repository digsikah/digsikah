# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from unittest import TestCase
from unittest import skipIf
from unittest.mock import patch

from pynicotine.config import config


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        "The chat module needs a display")
class AutomaticMessagesTest(TestCase):
    """D-562: what the program sent by itself shows as a grey line, not as a bubble of yours."""

    def setUp(self):
        import gi  # pylint: disable=import-outside-toplevel
        gi.require_version("Gtk", "4.0")

        # Only the part of the configuration it reads, so the other tests find it as it was
        patcher = patch.object(config, "sections", {"souldigger": {"leecher_message": ""}})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_message_to_someone_who_doesnt_share(self):

        from pynicotine.gtkgui.widgets.sdbubbles import get_automatic_event

        config.sections["souldigger"]["leecher_message"] = "Hey, share at least %files% files.\nThanks!"

        self.assertIsNotNone(get_automatic_event("Hey, share at least 10 files."))
        self.assertIsNotNone(get_automatic_event("Thanks!"))
        self.assertIsNone(get_automatic_event("Hey, share at least some files."))
        self.assertIsNone(get_automatic_event("see you later"))

    def test_automatic_reply(self):

        from pynicotine.gtkgui.widgets.sdbubbles import get_automatic_event
        from pynicotine.gtkgui.widgets.textview import AUTOMATIC_MESSAGE_PREFIX

        event = get_automatic_event(f"{AUTOMATIC_MESSAGE_PREFIX}I'm away")
        self.assertIn("I'm away", event)
