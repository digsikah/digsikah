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
        page.sd_history_separator = Gtk.Separator()
        page.sd_search_overlay = Gtk.Overlay()
        page.paths = {}
        page.sd_clear_button = None
        page.sd_pending_clear = None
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

    def test_line_before_history_only_beside_the_actions(self):

        self.update(search_field=False)
        self.assertFalse(self.page.sd_history_separator.get_visible())

        self.page.paths = {"user/folder": (None, [])}
        self.update(search_field=False)
        self.assertTrue(self.page.sd_history_separator.get_visible())

    def test_history_keeps_only_its_icon_in_a_narrow_window(self):

        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

        page = self.page
        page.sd_history_label, page.sd_history_button = Gtk.Label(), Gtk.Button()

        for is_compact in (True, False):
            page._update_history_text(is_compact)  # pylint: disable=protected-access
            self.assertEqual(page.sd_history_label.get_visible(), not is_compact)
            # Its name in the tooltip only while it isn't in sight
            self.assertEqual(bool(page.sd_history_button.get_tooltip_text()), is_compact)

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

    def test_clear_is_off_with_nothing_to_clear(self):
        """The button looks at what is finished, the options under its arrow at the rest, and neither of them at what is
        already hidden while "Undo" is there."""

        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.downloads import Downloads  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.uploads import Uploads  # pylint: disable=import-outside-toplevel
        from pynicotine.transfers import Transfer  # pylint: disable=import-outside-toplevel
        from pynicotine.transfers import TransferStatus  # pylint: disable=import-outside-toplevel

        labels = ("Clear failed", "Clear paused", "Clear everything…")

        for page_class, page_type, status, expected in (
            (Downloads, "download", TransferStatus.FINISHED, (True, False, False, True)),
            (Downloads, "download", TransferStatus.FILTERED, (True, False, False, True)),
            (Downloads, "download", TransferStatus.PAUSED, (False, False, True, True)),
            (Downloads, "download", TransferStatus.QUEUED, (False, False, False, True)),
            (Downloads, "download", TransferStatus.CANCELLED, (False, True, False, True)),
            (Downloads, "download", TransferStatus.USER_LOGGED_OFF, (False, False, False, True)),
            (Uploads, "upload", TransferStatus.FINISHED, (True, False, None, True)),
            (Uploads, "upload", TransferStatus.USER_LOGGED_OFF, (False, True, None, True))
        ):
            with self.subTest(page=page_type, status=status):
                transfer = Transfer("someone", "Music\\One.mp3", "", 10)
                transfer.status = status
                page = page_class.__new__(page_class)
                page.type = page_type
                page.sd_pending_clear = None
                page.sd_clear_button = Gtk.Button()
                page.sd_popup_menu_more_clear = Mock(actions={
                    label: Mock() for label in labels if page_type == "download" or label != "Clear paused"})

                with patch.object(page_class, "_get_core_transfers", return_value={"key": transfer}):
                    self.assertEqual(self.get_clear_states(page, labels), expected)
                    page.sd_pending_clear = {transfer: status}
                    self.assertEqual(self.get_clear_states(page, labels),
                                     tuple(None if value is None else False for value in expected))

    @staticmethod
    def get_clear_states(page, labels):
        """Whether the button and each option under its arrow are on; None if the option isn't there."""

        page.update_clear_button()
        page._on_sd_clear_menu_opened(Mock(get_active=lambda: True))  # pylint: disable=protected-access
        actions = page.sd_popup_menu_more_clear.actions

        return (page.sd_clear_button.get_sensitive(),
                *(actions[label].set_enabled.call_args.args[0] if label in actions else None for label in labels))
