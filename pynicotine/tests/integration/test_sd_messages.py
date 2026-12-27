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
