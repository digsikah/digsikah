# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

# pylint: disable=import-outside-toplevel,protected-access

import gc
import os
import time
import weakref

from types import SimpleNamespace
from unittest import skipIf
from unittest import TestCase


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class RecordListTest(TestCase):
    """The albums of someone: hundreds of thousands, of which you see twenty."""

    def setUp(self):

        import gi
        gi.require_version("Gtk", "4.0")

        from gi.repository import Gtk
        from pynicotine.gtkgui.sdrecordlist import FolderEntry
        from pynicotine.gtkgui.sdrecordlist import RecordList

        self.gtk = Gtk
        self.created = []

        def create_record_entry(copies):
            self.created.append(copies[0]["folder"])
            return FolderEntry("anna", copies[0], copies[0]["folder"])

        self.create_entry = create_record_entry
        self.list = RecordList(SimpleNamespace(
            create_record_entry=create_record_entry, on_record_selected=lambda *_args: None,
            on_record_clicked=lambda *_args: None, on_record_activated=lambda *_args: None,
            on_download_folder=lambda *_args: None, get_quality_text=lambda _item: "FLAC"
        ), SimpleNamespace(widget=Gtk.Box()))

    @staticmethod
    def get_record(number, **values):
        return [{"folder": f"Album {number:06d}", "files": [], "locked": False, **values}]

    @staticmethod
    def settle(seconds=0.3):
        """Time for some frames, also when the computer is busy: the rows are placed in them."""

        from gi.repository import GLib

        end = time.monotonic() + seconds

        while time.monotonic() < end:
            if not GLib.MainContext.default().iteration(False):
                time.sleep(0.005)

    def wait_for(self, is_ready):
        """A busy computer takes longer to draw the window."""

        end_time = time.monotonic() + 10

        while not is_ready() and time.monotonic() < end_time:
            self.settle(1)
            time.sleep(0.001)

        self.settle()

    def test_only_the_rows_in_sight_are_made(self):

        window = self.gtk.Window(child=self.list.widget, default_width=600, default_height=500)
        window.present()
        self.list.show([self.get_record(number) for number in range(100_000)], username="anna")
        self.wait_for(lambda: len(self.created) > 5)

        self.assertEqual(self.list.model.get_n_items(), 100_000)
        self.assertGreater(len(self.created), 5)
        self.assertLess(len(self.created), 1000)
        window.destroy()

    def test_searching_makes_only_the_rows_in_sight(self):

        box = self.gtk.Box(orientation=self.gtk.Orientation.VERTICAL)
        search_entry = self.gtk.Entry()
        self.list.widget.set_vexpand(True)
        box.append(search_entry)
        box.append(self.list.widget)
        window = self.gtk.Window(child=box, default_width=600, default_height=500)
        window.present()
        search_entry.grab_focus()
        records = [self.get_record(number) for number in range(20_000)]
        self.list.show(records, "Album 000001", "anna")
        self.wait_for(lambda: len(self.created) > 5)
        self.created.clear()

        for shown in (records[1::2], records):
            self.list.show(shown, "Album 000001", "anna")
            self.settle()

            self.assertEqual(self.list.model.get_n_items(), len(shown))
            self.assertEqual(self.list.get_selected().key, "Album 000001")
            self.assertEqual(self.list.scrolled.get_vadjustment().get_value(), 0)

        self.assertLess(len(self.created), 2000)
        window.destroy()

    def test_your_place_stays_when_it_changes(self):

        window = self.gtk.Window(child=self.list.widget, default_width=600, default_height=500)
        window.present()
        records = [self.get_record(number) for number in range(2000)]
        adjustment = self.list.scrolled.get_vadjustment()
        self.list.show(records, username="anna")
        self.wait_for(lambda: adjustment.get_upper() > 10_000)
        self.list.scroll_to("Album 001000")
        self.wait_for(lambda: adjustment.get_value() > 0)
        place = adjustment.get_value()
        self.assertGreater(place, 0)

        for number in (5, 1995):
            records[number] = self.get_record(number, locked=True)

        self.list.show(records, username="anna")
        self.settle()
        self.assertAlmostEqual(self.list.scrolled.get_vadjustment().get_value(), place, delta=100)
        window.destroy()

    def test_what_stays_is_the_same_row(self):

        records = [self.get_record(number) for number in range(10)]
        self.list.show(records, username="anna")
        entry = self.list.model.do_get_item(2)
        changes = []
        self.list.model.connect("items-changed", lambda _model, *change: changes.append(change))
        self.list.show([*records[:5], self.get_record(100), *records[5:]], username="anna",
                       selected_folder="Album 000100")

        self.assertEqual(changes, [(5, 0, 1)])
        self.assertIs(self.list.model.do_get_item(2), entry)
        self.assertEqual(self.list.get_selected().key, "Album 000100")

    def test_a_newer_list_of_files(self):

        self.list.show([self.get_record(0)], username="anna")
        entry = self.list.model.do_get_item(0)
        newer = self.get_record(0)
        self.list.show([newer], username="anna")
        self.assertIs(self.list.model.do_get_item(0), entry)
        self.assertIs(entry.item, newer[0])

        # Now it's locked: another row
        self.list.show([self.get_record(0, locked=True)], username="anna")
        self.assertIsNot(self.list.model.do_get_item(0), entry)
        self.assertTrue(self.list.model.do_get_item(0).item["locked"])

    def test_of_someone_else(self):

        self.list.show([self.get_record(0)], username="anna")
        entry = self.list.model.do_get_item(0)
        self.list.show([self.get_record(0)], username="pol")
        self.assertIsNot(self.list.model.do_get_item(0), entry)

    def test_rows_are_freed(self):

        window = self.gtk.Window(child=self.list.widget, default_width=600, default_height=500)
        window.present()
        self.list.show([self.get_record(number) for number in range(50)], username="anna")
        self.settle()
        rows = [weakref.ref(row) for row in self.list._bound.values()]
        self.assertTrue(rows)

        self.list.view.set_factory(None)
        self.list.view.set_model(None)
        self.settle()
        window.destroy()
        self.settle()
        gc.collect()
        gc.collect()

        self.assertEqual([row() for row in rows if row() is not None], [])
