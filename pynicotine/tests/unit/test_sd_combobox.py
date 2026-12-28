# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The names that a field suggests, when there are many of them."""

from unittest import SkipTest
from unittest import TestCase

try:
    from pynicotine.gtkgui.application import GTK_API_VERSION
except ImportError as error:
    raise SkipTest("GTK is needed") from error

if GTK_API_VERSION < 4:
    raise SkipTest("GTK 4 is needed")

from gi.repository import Gtk

from pynicotine.gtkgui.widgets.combobox import ComboBox


class ComboBoxTest(TestCase):

    def setUp(self):

        self.box = Gtk.Box()
        self.combobox = ComboBox(container=self.box, has_entry=True, has_dropdown=False)
        self.addCleanup(self.combobox.destroy)
        self.model = self.combobox.dropdown.get_model()

    def get_items(self):
        return [self.model.get_string(position) for position in range(self.model.get_n_items())]

    def test_all_at_once(self):
        """A room of thousands of people: GTK hears of them once, not once for each."""

        changes = []
        names = [f"user{number:04d}" for number in range(3000)]
        self.model.connect("items-changed", lambda *args: changes.append(args))

        self.combobox.set_items(names)
        self.assertEqual(self.get_items(), names)
        self.assertLessEqual(len(changes), 2)

        self.combobox.set_items(["anna", "pol", "anna"])
        self.assertEqual(self.get_items(), ["anna", "pol"])
        self.assertLessEqual(len(changes), 4)

    def test_as_if_added_one_by_one(self):
        """Who comes and goes afterwards finds its place."""

        self.combobox.set_items(["anna", "jordi", "pol"])
        self.combobox.append("marta")
        self.combobox.append("pol")
        self.combobox.remove_id("jordi")
        self.assertEqual(self.get_items(), ["anna", "pol", "marta"])
        self.assertEqual(self.combobox.get_num_items(), 3)

        self.combobox.set_selected_id("marta")
        self.assertEqual(self.combobox.get_selected_id(), "marta")

        self.combobox.set_items([])
        self.assertEqual(self.get_items(), [])
        self.assertEqual(self.combobox.get_num_items(), 0)
