# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from unittest import TestCase
from unittest import skipIf
from unittest.mock import Mock
from unittest.mock import patch

from pynicotine.config import config
from pynicotine.slskmessages import MessageType

NOW = 1_800_000_000


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        "The conversations need a display")
class MessagesTest(TestCase):
    """The messages of a conversation: picture, name and time from the left edge, without bubbles."""

    def setUp(self):

        import gi
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk
        from pynicotine.gtkgui.widgets import sdbubbles

        self.gtk = Gtk
        self.sdbubbles = sdbubbles
        is_own = patch.object(sdbubbles.BubbleChatView, "_is_own",
                              staticmethod(lambda _name, kind: kind == MessageType.LOCAL))
        is_own.start()
        config.sections["userinfo"].setdefault("pic", "")
        self.addCleanup(is_own.stop)
        scrollable = Gtk.ScrolledWindow()
        self.box = Gtk.Box()
        self.box.append(scrollable)
        self.view = sdbubbles.BubbleChatView(scrollable)

    def add(self, username, message, seconds=0, message_type=MessageType.REMOTE):
        entry = ("message", NOW + seconds, username, message, message_type)
        self.view.entries.append(entry)
        return self.view._add_entry(entry)  # pylint: disable=protected-access

    def get_labels(self, widget):

        if isinstance(widget, self.gtk.Label):
            return [widget.get_text()]

        labels = []
        child = widget.get_first_child()

        while child is not None:
            labels += self.get_labels(child)
            child = child.get_next_sibling()

        return labels

    def show(self, height=200):

        window = self.gtk.Window(child=self.box, default_width=400, default_height=height)
        self.box.get_first_child().set_hexpand(True)
        self.addCleanup(window.destroy)
        window.present()
        self.wait()
        return window

    @staticmethod
    def wait():

        import time
        from gi.repository import GLib

        end = time.monotonic() + 0.4

        while time.monotonic() < end:
            GLib.MainContext.default().iteration(False)

    def test_menu_is_of_the_message_clicked(self):

        self.view.username_event = Mock()
        row = self.add("anna", "look: https://example.org")
        self.show()
        content = row.get_last_child()
        name = content.get_first_child().get_first_child()

        def ask_menu(widget):
            pos_x, pos_y = widget.translate_coordinates(self.view.widget, 4, 4)
            return self.view.on_menu(pos_x, pos_y)

        # The first time too: Reply, Copy and Copy Link are for this message
        self.assertTrue(ask_menu(content.get_last_child()))
        self.assertEqual(self.view.get_message_for_current_pos(), ("anna", "look: https://example.org"))
        self.assertEqual(self.view.get_url_for_current_pos(), "https://example.org")
        self.view.username_event.assert_not_called()

        # On the name, or the picture, the menu of the user
        for widget in (name, row.get_first_child()):
            self.view.username_event.reset_mock()
            self.assertFalse(ask_menu(widget))
            self.assertEqual(self.view.username_event.call_args.args[2], "anna")

    def test_focus_does_not_move_the_conversation(self):
        """Closing the menu of a message brings the focus here."""

        for number in range(40):
            self.add("anna", f"message {number}", seconds=number)

        window = self.show()
        adjustment = self.view.adjustment
        adjustment.set_value(300)
        self.wait()
        self.view.widget.grab_focus()
        self.wait()

        self.assertIs(window.get_focus(), self.view.widget)
        self.assertEqual(adjustment.get_value(), 300)

    def test_a_long_link_gets_no_hyphens(self):

        label = self.view._create_label("a" * 400)  # pylint: disable=protected-access
        self.assertIn("insert-hyphens", label.get_attributes().to_string())

    def test_name_once_in_a_group(self):

        first, second = self.add("someone", "hello"), self.add("someone", "are you there?", 60)
        later = self.add("someone", "well, bye", 60 + self.sdbubbles.GROUP_SECONDS)

        self.assertIn("someone", self.get_labels(first))
        self.assertEqual(self.get_labels(second), ["are you there?"])
        self.assertIn("someone", self.get_labels(later))

    def test_yours_look_as_theirs(self):

        theirs = self.add("someone", "hello")
        yours = self.add("me", "hi", 10, MessageType.LOCAL)

        self.assertEqual(theirs.get_css_classes(), yours.get_css_classes())
        self.assertEqual(theirs.get_halign(), yours.get_halign())
        self.assertIn("me", self.get_labels(yours))

    def test_emoji_alone_has_more_room(self):

        for text, is_emoji in (("hello", False), ("hello \U0001F47D", False), ("\U0001F47D", True)):
            label = self.add("someone", text).get_last_child().get_last_child().get_first_child()
            self.assertEqual(label.get_text(), text)
            self.assertEqual(label.has_css_class("sd-bubble-emoji"), is_emoji)

    def test_day_only_when_it_changes(self):

        self.add("someone", "hello")
        self.add("someone", "good morning", 86400)
        self.add("me", "hi", 86410, MessageType.LOCAL)

        days, child = 0, self.view.widget.get_first_child()

        while child is not None:
            days += child.has_css_class("sd-bubble-day")
            child = child.get_next_sibling()

        self.assertEqual(days, 2)

    def test_link_alone_is_a_card(self):

        url = "slsk://someone/Music/Air/Moon%20Safari/"
        self.assertNotIn("slsk://someone/Music/Air/Moon Safari/", self.get_labels(self.add("someone", url)))

        labels = self.get_labels(self.add("someone", f"look: {url}", 10))
        self.assertIn("look: slsk://someone/Music/Air/Moon Safari/", labels)
        self.assertIn("Moon Safari", labels)

    def test_find_goes_from_one_to_the_next(self):

        self.add("someone", "Cançó one")
        self.add("me", "nothing", 10, MessageType.LOCAL)
        last = self.add("someone", "canco two", 20)
        first = self.view.widget.get_first_child().get_next_sibling()

        self.view.find("canco", from_start=True)
        self.assertIs(self.view.found_bubble, first)
        self.view.find("canco")
        self.assertIs(self.view.found_bubble, last)

    def test_menu_stays_when_the_messages_go(self):
        """A menu that opened without its place closed the program."""

        from pynicotine.gtkgui.widgets.popupmenu import PopupMenu  # pylint: disable=import-outside-toplevel

        self.add("anna", "Hello")
        menu = PopupMenu(None, self.view.widget, connect_events=False)
        popover = menu.create_context_menu(self.view.widget)
        self.view.clear()
        self.assertIs(popover.get_parent(), self.view.widget)
        self.assertEqual(self.get_labels(self.view.widget), [])

        # And if something else empties the box
        self.view.widget.remove(popover)
        self.assertIs(menu.create_context_menu(self.view.widget), popover)
        self.assertIs(popover.get_parent(), self.view.widget)
        popover.unparent()


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        "The chips need a display")
class WholeRowTest(TestCase):

    def test_only_what_fits_whole(self):

        import gi
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk
        from pynicotine.gtkgui.widgets.sdclamp import WholeRow

        row = WholeRow(spacing=0)
        boxes = [Gtk.Box(width_request=100, height_request=20) for _number in range(3)]

        for box in boxes:
            row.append(box)

        self.assertEqual(row.measure(Gtk.Orientation.HORIZONTAL, -1)[:2], (0, 300))

        for width, shown in ((300, [True, True, True]), (299, [True, True, False]), (99, [False, False, False])):
            row.allocate(width, 20, -1, None)
            self.assertEqual([box.get_child_visible() for box in boxes], shown)


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        "The conversations need a display")
class ChatStartTest(TestCase):
    """The beginning of a conversation."""

    def get_last_text(self, *rows):

        import gi
        gi.require_version("Gtk", "4.0")
        from pynicotine.gtkgui.sdchatstart import ChatStart

        database = Mock()
        database.get_transfers.return_value = [
            {"direction": direction, "result": result, "virtual_path": path, "local_path": None}
            for direction, result, path in rows
        ]

        with patch("pynicotine.gtkgui.sdcommon.get_database", return_value=database):
            start = ChatStart("someone")
            start.refresh()

        return (start.album_label.get_text(), start.last_label.get_text()) if start.card.get_visible() else None

    def test_last_thing_that_arrived(self):

        album, text = self.get_last_text(("down", "failed", "Music\\Moby\\Play\\01.flac"),
                                         ("up", "done", "Music\\Air\\Moon Safari\\01.flac"))
        self.assertEqual(album, "Moon Safari")
        self.assertTrue(text.startswith("Air · "), text)

    def test_nothing_between_you(self):
        self.assertIsNone(self.get_last_text())
