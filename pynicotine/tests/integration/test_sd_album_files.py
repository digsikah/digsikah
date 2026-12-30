# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
import shutil
import subprocess
import sys

from unittest import skipIf
from unittest import TestCase

DATA_FOLDER_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "temp_album_files_data")
CONFIG_FILE = os.path.join(DATA_FOLDER_PATH, "config")
REPO_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class AlbumFilesTest(TestCase):
    """The songs of a record go before its covers and other files in every list, and they say its quality."""

    @classmethod
    def setUpClass(cls):

        os.makedirs(DATA_FOLDER_PATH, exist_ok=True)

        with open(CONFIG_FILE, "w", encoding="utf-8") as file_handle:
            file_handle.write("[server]\nlogin = 'filestest'\npassw = 'x'\nauto_connect_startup = False\n"
                              "[ui]\nwidth = 1280\nheight = 800\n")

        output_path = os.path.join(DATA_FOLDER_PATH, "files.json")
        subprocess.run([sys.executable, "-m", "pynicotine.tests.integration.sd_album_files_probe", output_path,
                        f"--config={CONFIG_FILE}", f"--user-data={DATA_FOLDER_PATH}", "--ci-mode"],
                       timeout=120, check=False, cwd=REPO_PATH)

        with open(output_path, encoding="utf-8") as file_handle:
            cls.results = json.load(file_handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def test_no_error(self):
        self.assertEqual(self.results["errors"], [])

    def test_songs_first(self):

        for name in ("download", "upload", "search", "folders"):
            with self.subTest(name):
                self.assertEqual(self.results[name], [
                    ["2 - Two.mp3", "10 - Ten.mp3", "cover.jpg", "Folder.jpg", "rip.log"],
                    ["10 - Ten.mp3", "2 - Two.mp3", "Folder.jpg", "cover.jpg", "rip.log"],
                    ["2 - Two.mp3", "10 - Ten.mp3", "rip.log", "cover.jpg", "Folder.jpg"]
                ])

    def test_dialog_shows_titles(self):
        """The songs with their number and title, and then the rest with the name of the file."""

        self.assertEqual(self.results["dialog"], [
            ["2", "Two"], ["10", "Ten"], ["", "cover.jpg"], ["", "Folder.jpg"], ["", "rip.log"]])

    def test_name_shows_under_the_pointer_only_when_cut(self):

        for name in ("download", "upload", "search", "folders"):
            with self.subTest(name):
                self.assertEqual(self.results[f"{name} tooltips"], ["A1:", "A680:", "A very long name " * 40])

    def test_one_song_does_not_speak_for_the_album(self):

        for name in ("download", "upload", "search"):
            with self.subTest(name):
                self.assertEqual(self.results[f"{name} partial"],
                                 ["MP3", "Quality known for 1 of 2 songs: MP3 320 kbps"])

    def test_best_song_is_not_the_album(self):
        self.assertEqual(self.results["mixed"], [
            "FLAC 16–24-bit", "FLAC 24-bit · 44.1–96 kHz", "FLAC", "MP3 ~245–251 kbps · VBR", "MP3 ~245–320 kbps"])

    def test_colours_follow_the_theme(self):

        for name, colour in (("dark", "#ff8a80"), ("light", "#b8281a")):
            with self.subTest(name):
                labels = self.results[f"{name} status"]
                self.assertTrue(labels)
                self.assertTrue(all(colour in label for label in labels), labels)

    def test_the_songs_say_the_quality(self):

        for name in ("download", "upload"):
            with self.subTest(name):
                self.assertEqual(self.results[f"{name} quality"],
                                 ["MP3 192–320 kbps", "MP3 320 kbps: 1 song\nMP3 192 kbps: 1 song"])
                self.assertEqual(self.results[f"{name} qualities"],
                                 ["JPG", "JPG", "LOG", "MP3 192 kbps", "MP3 320 kbps"])

    def test_files_under_their_album_after_one_finished_again(self):

        for name in ("download", "upload"):
            with self.subTest(name):
                self.assertEqual(self.results[f"{name} finished again"],
                                 ["4 hours", "3 hours", "Music\\3 hours\\3.mp3", "2 hours", "5 hours"])
