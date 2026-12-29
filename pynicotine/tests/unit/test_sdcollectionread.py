# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""When "Your collection" is read, and what is said until then."""

import os
import queue

from types import SimpleNamespace
from unittest import skipIf
from unittest import TestCase
from unittest.mock import patch

from pynicotine.core import core

PATHS = (os.path.join("music", "Album", "1.mp3"), os.path.join("music", "Album", "2.mp3"))


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class CollectionReadTest(TestCase):

    def setUp(self):

        from pynicotine.gtkgui import sdprofile  # pylint: disable=import-outside-toplevel

        self.profile = sdprofile
        self.main_thread = queue.Queue()
        self.shares = SimpleNamespace(file_path_index=(), num_file_path_indexes=0, rescanning=False)
        self.asked = []

        for patcher in (
            patch.object(core, "shares", self.shares),
            patch.object(sdprofile, "get_database", lambda: None),
            patch.object(sdprofile, "get_size_and_date", lambda _file_path: (1, 1)),
            patch.object(sdprofile, "call_from_thread", lambda *call: self.main_thread.put(call)),
            patch.dict(sdprofile._COLLECTION, {  # pylint: disable=protected-access
                "key": None, "summary": None, "thread": None, "callbacks": [], "progress": None, "is_waiting": False})
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

        self.addCleanup(self._wait_for_thread)  # first of all, or what it finds would reach the next test

    def _wait_for_thread(self):

        thread = self.profile._COLLECTION["thread"]  # pylint: disable=protected-access

        if thread is not None:
            thread.join(timeout=5)

    def _scanned(self, paths):
        self.shares.file_path_index = paths
        self.shares.num_file_path_indexes += 1
        self.shares.rescanning = False
        self.profile.on_shares_scanned()

    def _run_next(self):
        function, *args = self.main_thread.get(timeout=5)
        function(*args)

    def _ask(self):
        self.asked.append(self.profile.get_collection_summary(self._ask))
        return self.asked[-1]

    def test_opened_while_the_folders_are_scanned(self):

        self.shares.rescanning = True
        self.assertIsNone(self._ask())
        self.assertTrue(self.profile.collection_pending())  # not that nothing is shared

        self._scanned(PATHS)
        self._run_next()
        self.assertEqual(self.asked[-1]["files"], 2)
        self._run_next()
        self.assertFalse(self.profile.collection_pending())

        # Scanned again: what there was, meanwhile
        self.shares.file_path_index, self.shares.rescanning = (), True
        self.assertEqual(self._ask()["files"], 2)

        self._scanned(())
        self.assertIsNone(self._ask())
        self.assertFalse(self.profile.collection_pending())

    def test_scanned_again_while_it_is_read(self):

        self._scanned(PATHS)
        self._ask()
        self._scanned(PATHS[:1])
        self._run_next()  # the first ones are read, and the new ones start

        # In either order: the end of the first thread, and what the second one found
        while self.asked[-1] is None:
            self.assertTrue(self.profile.collection_pending())
            self._run_next()

        self.assertEqual(self.asked[-1]["files"], 1)

    def test_as_many_files_as_before(self):
        """Python can give a new list the id() of the one before."""

        self._scanned(PATHS)
        self._ask()
        self._run_next()
        self._run_next()
        self.assertIsNotNone(self._ask())
        self._scanned(PATHS)
        self.assertIsNone(self._ask())

    def test_opened_with_only_a_part_of_it_read(self):
        """Who asks between that part and the rest is told about the rest too."""

        self._scanned(PATHS)
        key = (len(PATHS), self.shares.num_file_path_indexes, id(PATHS))
        thread = SimpleNamespace(join=lambda **_kwargs: None)
        self.profile._COLLECTION["thread"] = thread  # pylint: disable=protected-access
        self.profile._collection_read(key, {"files": 2}, False)  # pylint: disable=protected-access

        self.assertNotIn("items", self._ask())
        self.profile._collection_read(key, {"files": 2, "items": ([], [])})  # pylint: disable=protected-access

        self.assertEqual(len(self.asked), 2)
        self.assertIn("items", self.asked[-1])
