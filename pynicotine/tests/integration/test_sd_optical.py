# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What is seen on every screen, not the boxes of the widgets: icons level with their text, the texts of a line on the
same baseline, rows in the middle of their lines, the controls of a row as tall as each other, numbers in the middle of
their fill, no empty strip beside a text that wraps, and no secondary text over the main one. The rules are in
sd_optical_audit.

The icons only show their real place with the measures of Segoe UI: without them that part is skipped. With
SD_WINDOWS_LETTERS=1 the letters have to be there, so that it can't be skipped without anyone noticing."""

import json
import os
import shutil
import subprocess
import sys

from unittest import skipIf
from unittest import TestCase

DATA_FOLDER_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "temp_optical_data")
REPO_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))
SCALES = ("1.0", "1.25", "1.5")

# Measures the letters, and that the audit sees each thing it looks for when it's done wrong on purpose
CHECK = """
import json, sys
import gi
gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk
from pynicotine.gtkgui.widgets.sdplayingbars import PlayingBars
from pynicotine.tests.integration import sd_optical_audit

Gtk.Settings.get_default().set_property("gtk-font-rendering", Gtk.FontRendering.MANUAL)
Gtk.Settings.get_default().set_property("gtk-hint-font-metrics", True)
css = Gtk.CssProvider()
css.load_from_string("window { font-family: 'Segoe UI'; font-size: 12px; } .large { font-size: 14px; } "
                     ".bare { padding: 0; border: none; min-height: 0; }")
window = Gtk.Window(default_width=600, default_height=300)
Gtk.StyleContext.add_provider_for_display(window.get_display(), css, 900)
box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, css_classes=["sd-card"])
row = Gtk.Box(spacing=12)
row.append(Gtk.Image(icon_name="open-menu-symbolic", valign=Gtk.Align.START))
row.append(Gtk.Label(label="Higher than its text", css_classes=["large"]))
box.append(row)
box.append(Gtk.Label(label="The main text", xalign=0))
box.append(Gtk.Label(label="Larger than the main one", xalign=0, css_classes=["large", "sd-t2"]))
box.append(Gtk.Label(label="A text that takes two lines in a box with room", xalign=0, wrap=True, margin_end=440))
song = Gtk.Box(spacing=8, height_request=60)
song.append(Gtk.Label(label="A song", css_classes=["large"]))
song.append(PlayingBars(is_in_line=True, valign=Gtk.Align.END))
box.append(song)
box.append(Gtk.Box(css_classes=["sd-dash-header"], height_request=20))
songs = Gtk.ListBox(css_classes=["sd-album-songs"])
box.append(songs)
songs.append(Gtk.Label(label="With room over it"))
songs.append(Gtk.Label(label="Another one"))
songs.get_row_at_index(0).set_margin_top(4)
controls = Gtk.Box(spacing=8)
box.append(controls)
for height, room in ((40, 0), (41, 0), (40, 2)):
    text = Gtk.Label(label="A button", margin_top=room)
    controls.append(Gtk.Button(child=text, height_request=height, valign=Gtk.Align.START, css_classes=["bare"]))
counts = Gtk.Box(spacing=8, height_request=40)
counts.append(Gtk.Label(label="7", css_classes=["sd-badge"], valign=Gtk.Align.CENTER, margin_bottom=6))
box.append(counts)
window.set_child(box)
window.present()

def check():
    print(json.dumps([sd_optical_audit.has_windows_letters(window),
                      [rule for rule, _what in sd_optical_audit.audit(window)]]), flush=True)
    loop.quit()

loop = GLib.MainLoop()
GLib.timeout_add(500, check)
loop.run()
"""


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class OpticalTest(TestCase):

    @classmethod
    def setUpClass(cls):

        output = subprocess.run(
            [sys.executable, "-c", CHECK], cwd=REPO_PATH, env=dict(os.environ, SOULDIGGER_UI_SCALE="1.0"), check=True,
            capture_output=True, timeout=60).stdout
        cls.has_windows_letters, cls.found = json.loads(output.decode().strip().splitlines()[-1])
        cls.results = {}
        processes = []

        for scale in SCALES:
            folder_path = os.path.join(DATA_FOLDER_PATH, scale)
            config_path = os.path.join(folder_path, "config")
            os.makedirs(folder_path, exist_ok=True)

            with open(config_path, "w", encoding="utf-8") as file_handle:
                file_handle.write("[server]\nlogin = 'opticaltest'\npassw = 'x'\nauto_connect_startup = False\n"
                                  "[ui]\nwidth = 1700\nheight = 1000\nlanguage = ca\n"
                                  "[souldigger]\nwhats_new_enabled = False\n")

            output_path = os.path.join(folder_path, "problems.json")
            processes.append((scale, output_path, subprocess.Popen(  # pylint: disable=consider-using-with
                [sys.executable, "-m", "pynicotine.tests.integration.sd_guidelines_probe", output_path,
                 f"--config={config_path}", f"--user-data={folder_path}", "--ci-mode"],
                cwd=REPO_PATH, env=dict(os.environ, LANGUAGE="ca", SD_AUDIT="optical", NICOTINE_LIBADWAITA="0",
                                        SOULDIGGER_UI_SCALE=scale))))

        for scale, output_path, process in processes:
            process.wait(timeout=240)

            with open(output_path, encoding="utf-8") as file_handle:
                cls.results[scale] = json.load(file_handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def test_letters_of_windows(self):

        if not self.has_windows_letters and not os.environ.get("SD_WINDOWS_LETTERS"):
            self.skipTest("Without the measures of Segoe UI, icons can't be compared with their text")

        self.assertTrue(self.has_windows_letters)

    def test_it_sees_what_is_wrong(self):

        expected = {"empty-strip", "text-rank", "row-centre", "control-height"}

        if self.has_windows_letters:
            expected |= {"icon-level", "text-base", "control-text", "badge-level"}

        self.assertEqual(set(self.found), expected)

    def test_every_place_was_visited(self):

        for scale, places in self.results.items():
            with self.subTest(scale=scale):
                self.assertGreater(len(places), 40)

    def test_nothing_looks_out_of_place(self):

        for scale, places in self.results.items():
            for place, problems in places.items():
                for rule, what in problems:
                    if rule in {"empty-strip", "control-height"} and not self.has_windows_letters:
                        # Where a line ends depends on how wide its letters are, and the height of what holds a title
                        # on how tall they are
                        continue

                    with self.subTest(scale=scale, place=place, rule=rule):
                        self.fail(what)


if __name__ == "__main__":
    import unittest
    unittest.main()
