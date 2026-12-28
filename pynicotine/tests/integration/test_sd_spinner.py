# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from unittest import TestCase
from unittest import skipIf


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"), "The ring needs a display")
class SpinnerTest(TestCase):

    def test_it_comes_back(self):
        """Hidden before it had time to appear, that of GTK 4.24 never appears again."""

        import gi
        gi.require_version("Gtk", "4.0")
        from gi.repository import GLib
        from gi.repository import Gtk
        from pynicotine.gtkgui.widgets.sdspinner import Spinner

        Gtk.init()
        spinner = Spinner("sd-state-spinner")
        spinner.start()
        box = Gtk.Box()
        box.append(spinner)
        window = Gtk.Window(child=box)
        self.addCleanup(window.destroy)
        window.present()

        loop = GLib.MainLoop()
        found = []

        def look():

            snapshot = Gtk.Snapshot()
            box.snapshot_child(spinner, snapshot)
            found.append(snapshot.to_node() is not None)
            loop.quit()

        for delay, callback in ((100, lambda: spinner.set_visible(False)), (200, lambda: spinner.set_visible(True)),
                                (1500, look)):
            GLib.timeout_add(delay, lambda callback=callback: callback() and False)

        loop.run()

        self.assertTrue(spinner.get_spinning())
        self.assertEqual(found, [True])

    def test_one_already_seen_stays(self):
        """A card that's built again while you wait puts it back: it doesn't wait again to appear."""

        import gi
        gi.require_version("Gtk", "4.0")
        from gi.repository import GLib
        from gi.repository import Gtk
        from pynicotine.gtkgui.widgets.sdspinner import Spinner

        Gtk.init()
        spinner = Spinner("sd-inline-spinner")
        spinner.start()
        box = Gtk.Box()
        box.append(spinner)
        window = Gtk.Window(child=box)
        self.addCleanup(window.destroy)
        window.present()

        loop = GLib.MainLoop()
        found = []

        def build_again():
            box.remove(spinner)
            box.append(spinner)

        def look():

            snapshot = Gtk.Snapshot()
            box.snapshot_child(spinner, snapshot)
            found.append(snapshot.to_node() is not None)
            loop.quit()

        for delay, callback in ((1500, build_again), (1650, look)):
            GLib.timeout_add(delay, lambda callback=callback: callback() and False)

        loop.run()
        self.assertEqual(found, [True])

    def test_a_busy_window_has_not_shown_it(self):
        """With the window busy, time goes by but nothing is painted: a card built again then lost the ring forever."""

        import time

        import gi
        gi.require_version("Gtk", "4.0")
        from gi.repository import GLib
        from gi.repository import Gtk
        from pynicotine.gtkgui.widgets.sdspinner import Spinner

        Gtk.init()
        spinner = Spinner("sd-inline-spinner")
        spinner.start()
        box = Gtk.Box()
        box.append(spinner)
        window = Gtk.Window(child=box)
        self.addCleanup(window.destroy)
        window.present()

        loop = GLib.MainLoop()
        found = []

        def be_busy():
            time.sleep(0.8)
            box.remove(spinner)
            box.append(spinner)

        def look():

            snapshot = Gtk.Snapshot()
            box.snapshot_child(spinner, snapshot)
            found.append(snapshot.to_node() is not None)
            loop.quit()

        for delay, callback in ((50, be_busy), (2500, look)):
            GLib.timeout_add(delay, lambda callback=callback: callback() and False)

        loop.run()
        self.assertEqual(found, [True])
