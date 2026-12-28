# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""With no room for the database, something isn't remembered, but the program stays open and goes on."""

import os
import shutil
import sqlite3
import tempfile

from unittest import TestCase
from unittest.mock import Mock
from unittest.mock import patch

from pynicotine import sdartistplaces
from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.sddb import is_storage_error

CITY_ID = "db61dba1-9b8b-4a2a-a4b6-4f8a6b1d1c5b"
LONG_PATH = "music\\" + "a" * 300000 + ".mp3"  # it needs new pages


class DiskFullTest(TestCase):

    def setUp(self):

        self.folder_path = tempfile.mkdtemp()
        config.set_data_folder(self.folder_path)
        config.set_config_file(os.path.join(self.folder_path, "config"))
        core.init_components(enabled_components={"souldigger", "activity"})
        core.start()
        self.database = core.souldigger.db

    def tearDown(self):
        core.quit()
        shutil.rmtree(self.folder_path)

    def _set_max_pages(self, num_pages):
        self.database._connection.execute(  # pylint: disable=protected-access
            f"PRAGMA max_page_count = {num_pages}")

    def _fill_disk(self):
        self._set_max_pages(self.database._connection.execute(  # pylint: disable=protected-access
            "PRAGMA page_count").fetchone()[0])

    def test_says_why_and_goes_on_later(self):

        self._fill_disk()

        with self.assertRaises(sqlite3.OperationalError) as caught:
            self.database.set_meta("key", "a" * 300000)

        self.assertTrue(is_storage_error(caught.exception))
        self._set_max_pages(1000000)
        self.database.set_meta("key", "a" * 300000)
        self.assertEqual(len(self.database.get_meta("key")), 300000)

    def test_a_download_finishes_anyway(self):

        self._fill_disk()
        finished = []
        events.connect("souldigger-download-finished", lambda *args: finished.append(args))

        with patch.object(type(core), "quit") as quit_program:
            events.emit("souldigger-download-finished", "anna", LONG_PATH, "a.mp3", 1, None)
            quit_program.assert_not_called()

            events.emit("souldigger-upload-finished", "anna", LONG_PATH, "a.mp3", 1)
            events.emit("souldigger-upload-refused", "anna", LONG_PATH, None, 1, "denied", "locked")
            quit_program.assert_not_called()

        self.assertEqual(len(finished), 1)
        self.assertIsNone(core.activity.add("done", folder="a" * 300000))

    def test_where_an_artist_is_from(self):
        """Nobody asked for it: it can't close the program."""

        self._fill_disk()
        details = {"country": "ES", "type": "Group", "begin-area": {"id": CITY_ID, "name": "Madrid"}}

        with patch.object(core, "covers", Mock(), create=True):
            sdartistplaces.save("a" * 300000, details, None, lambda: True)

        sdartistplaces._save_city(CITY_ID, "ES", {"ca": "a" * 300000})  # pylint: disable=protected-access
        self.assertEqual(self.database.get_artist_places(), {})

    def test_a_mistake_of_the_program_is_still_one(self):

        with self.assertRaises(sqlite3.OperationalError) as caught:
            self.database._query("SELECT nothing FROM nowhere")  # pylint: disable=protected-access

        self.assertFalse(is_storage_error(caught.exception))
