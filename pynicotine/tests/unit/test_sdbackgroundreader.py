# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What the pane of your shared folders reads, when a scan finishes in the middle."""

import os
import threading
import time

from types import SimpleNamespace
from unittest import skipIf
from unittest import TestCase
from unittest.mock import Mock


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class BackgroundReaderTest(TestCase):

    def setUp(self):

        from pynicotine.gtkgui.sdrequestcard import BackgroundReader  # pylint: disable=import-outside-toplevel

        self.can_read = threading.Event()
        self.started = threading.Event()
        self.read = []
        self.reader = BackgroundReader(self._read)

    def _read(self, path, *args):

        self.read.append((path, *args))
        self.started.set()
        self.can_read.wait(5)
        return (path, *args)

    @staticmethod
    def _iterate(is_done):

        from gi.repository import GLib  # pylint: disable=import-outside-toplevel

        end_time = time.monotonic() + 5

        while not is_done() and time.monotonic() < end_time:
            GLib.MainContext.default().iteration(False)
            time.sleep(0.001)

    def test_asked_twice_is_read_once(self):

        found = []
        self.reader.get("a", 1, callback=found.append)
        self.reader.get("a", 1, callback=found.append)
        self.can_read.set()
        self._iterate(lambda: len(found) == 2)

        self.assertEqual(found, [("a", 1), ("a", 1)])
        self.assertEqual(self.read, [("a", 1)])

        self.reader.get("a", 1, callback=found.append)
        self.assertEqual(len(found), 3)

    def test_asked_again_after_a_scan(self):
        """What was being read is from before it: only what there is now is told and remembered."""

        found = []
        self.reader.get("a", "before", callback=found.append)
        self.started.wait(5)
        self.reader.forget()
        self.reader.get("a", "after", callback=found.append)
        self.can_read.set()
        self._iterate(lambda: len(found) == 2)

        self.assertEqual(found, [("a", "after"), ("a", "after")])

        self.reader.get("a", "after", callback=found.append)
        self.assertEqual(found[2:], [("a", "after")])
        self.assertEqual(self.read, [("a", "before"), ("a", "after")])

    def test_a_scan_while_reading(self):
        """Nobody asked again: whoever waits gets an answer, but it isn't remembered."""

        found = []
        self.reader.get("a", "before", callback=found.append)
        self.started.wait(5)
        self.reader.forget()
        self.can_read.set()
        self._iterate(lambda: found)
        self.assertEqual(found, [("a", "before")])

        self.reader.get("a", "after", callback=found.append)
        self._iterate(lambda: len(found) == 2)
        self.assertEqual(found[1:], [("a", "after")])


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class CoverSizeTest(TestCase):

    @staticmethod
    def _settle(shown):
        """The covers changed size with the list "albums" on screen."""

        from pynicotine.gtkgui.sdcollectionpage import CollectionPage  # pylint: disable=import-outside-toplevel

        page = SimpleNamespace(
            _num_resizes=1, _shown=shown, _find_row=lambda _index: None, _after_paint=Mock(), view=Mock(),
            motion=SimpleNamespace(is_held=False))
        CollectionPage._settle(page, 1, "albums", 7, 0)  # pylint: disable=protected-access
        return page.view.scroll_to.called

    def test_the_same_list_keeps_its_place(self):
        self.assertTrue(self._settle("albums"))

    def test_another_list_starts_at_the_top(self):
        self.assertFalse(self._settle("artists"))
