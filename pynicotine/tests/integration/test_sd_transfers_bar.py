# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from unittest import skipIf
from unittest import TestCase
from unittest.mock import Mock
from unittest.mock import patch


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class TransfersBarTest(TestCase):
    """The bar of Downloads and Uploads is right from the first frame, before its page is the current one."""

    def setUp(self):

        import gi  # pylint: disable=import-outside-toplevel
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui import transfers  # pylint: disable=import-outside-toplevel

        if not Gtk.init_check():
            self.skipTest("No display")

        page = transfers.Transfers.__new__(transfers.Transfers)
        # As while the program starts: no page is the current one yet
        page.window = Mock(current_page_id="")
        page.transfer_page = Mock(id="downloads")
        page.sd_toolbar_actions = Gtk.Box()
        page.sd_search_overlay = Gtk.Overlay()
        page.paths = {}
        self.page = page
        self.module = transfers

    def update(self, search_field):

        config = Mock(sections={"souldigger": {"transfers_search_field": search_field}})

        with patch.object(self.module, "config", config):
            self.page.update_album_bar()

        return self.page.sd_search_overlay.get_visible(), self.page.sd_toolbar_actions.get_visible()

    def test_empty_list_has_no_bar(self):
        self.assertEqual(self.update(search_field=False), (False, False))
        self.assertEqual(self.update(search_field=True), (False, False))

    def test_search_field_only_if_turned_on(self):

        self.page.paths = {"user/folder": (None, [])}

        self.assertEqual(self.update(search_field=False), (False, True))
        self.assertEqual(self.update(search_field=True), (True, True))

    def test_speed_stands_out_while_moving(self):

        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

        content = Gtk.Box()
        self.page.status_label = Gtk.Label()
        content.append(self.page.status_label)

        self.page._set_status_active(True)  # pylint: disable=protected-access
        self.assertTrue(content.has_css_class("sd-moving"))
        self.assertGreater(self.page.status_label.get_width_chars(), 0)

        self.page._set_status_active(False)  # pylint: disable=protected-access
        self.assertFalse(content.has_css_class("sd-moving"))
        # No empty space at the right margin
        self.assertEqual(self.page.status_label.get_width_chars(), -1)
