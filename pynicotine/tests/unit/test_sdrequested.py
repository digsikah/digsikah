# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import shutil
import tempfile

from unittest import TestCase
from unittest.mock import Mock
from unittest.mock import patch

from pynicotine import sdrequested
from pynicotine.sdrequested import read_requested_item
from pynicotine.sdstats import NO_TAGS
from pynicotine.sdstats import FileTags


class RequestedItemTest(TestCase):
    """What someone asks for, from the tags of the songs or the names of the folders."""

    def setUp(self):

        self.path = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.path)
        self.tags = {}
        patcher = patch.object(
            sdrequested, "read_file_tags", lambda path: self.tags.get(os.path.basename(path), NO_TAGS))
        patcher.start()
        self.addCleanup(patcher.stop)

    def add(self, *parts, tags=None):

        file_path = os.path.join(self.path, *parts)
        os.makedirs(os.path.dirname(file_path), exist_ok=True)

        with open(file_path, "wb") as file_handle:
            file_handle.write(b"12345")

        if tags is not None:
            self.tags[parts[-1]] = tags

    def read(self, *parts):
        return read_requested_item(os.path.join(self.path, *parts), "\\".join(("Music",) + parts))

    def test_record(self):

        for number in range(3):
            self.add("[1995] Different Class", f"{number}.flac", tags=FileTags(None, "Pulp", "Different Class"))

        self.add("[1995] Different Class", "cover.jpg")
        item = self.read("[1995] Different Class")

        self.assertEqual((item.title, item.artist, item.year), ("Different Class", "Pulp", 1995))
        self.assertEqual((len(item.song_paths), item.num_files, item.size, item.num_albums), (3, 4, 20, 1))
        self.assertEqual(item.full_title, "Pulp — Different Class")
        self.assertEqual((item.artists, item.genre), ((), None))

    def test_various_artists(self):

        for number, artist in enumerate(("One", "Two", "Three")):
            self.add("[1996] Disco 2001", f"{number}.flac", tags=FileTags("Disco", artist))

        item = self.read("[1996] Disco 2001")
        self.assertEqual((item.title, item.artist, item.year), ("Disco 2001", "", 1996))
        self.assertEqual(item.full_title, "Disco 2001")
        self.assertEqual((item.artists, item.genre), (("One", "Two", "Three"), "Disco"))

    def test_label(self):
        """Each program writes it in a different tag; most files don't have any."""

        for other_tags, label in (({"LABEL": ["Blanco y Negro"]}, "Blanco y Negro"),
                                  ({"publisher": [" ", "Max"]}, "Max"),
                                  ({"comment": ["Max"]}, None)):
            with patch("pynicotine.external.tinytag.TinyTag.get", return_value=Mock(other=other_tags)):
                self.assertEqual(sdrequested._read_label("1.mp3"), label)  # pylint: disable=protected-access

    def test_no_tags(self):
        """The folder above can be the artist. When nothing says it, it isn't made up."""

        self.add("Pulp", "1995 - Different Class", "1.mp3")
        self.add("1996 - Something", "1.mp3")

        self.assertEqual(self.read("Pulp", "1995 - Different Class").full_title, "Pulp — Different Class")
        self.assertIsNone(self.read("1996 - Something").artist)

    def test_discs_are_one_record(self):

        self.add("The Wall", "CD1", "1.flac", tags=FileTags(None, "Pink Floyd", "The Wall"))
        self.add("The Wall", "CD2", "2.flac", tags=FileTags(None, "Pink Floyd", "The Wall"))
        item = self.read("The Wall")
        self.assertEqual((item.title, item.artist, item.num_albums), ("The Wall", "Pink Floyd", 1))

    def test_folder_of_an_artist(self):
        """It keeps its name, also with a single record: that isn't all they ask for."""

        self.add("Pulp", "Different Class", "1.flac", tags=FileTags(None, "Pulp", "Different Class", None, 1995))
        item = self.read("Pulp")
        self.assertEqual((item.title, item.full_title, item.year, item.num_albums), ("Pulp", "Pulp", None, 1))

        self.add("Pulp", "His 'n' Hers", "2.flac", tags=FileTags(None, "Pulp", "His 'n' Hers"))
        self.assertEqual(self.read("Pulp").num_albums, 2)

    def test_files(self):

        self.add("Pulp", "Different Class", "03 - Common People.flac")
        self.add("notes.pdf")

        self.assertEqual(self.read("Pulp", "Different Class", "03 - Common People.flac").full_title,
                         "Pulp — Common People")
        self.assertEqual((self.read("notes.pdf").title, self.read("notes.pdf").song_paths), ("notes.pdf", ()))

    def test_gone(self):

        item = self.read("nothing")
        self.assertEqual((item.title, item.exists), ("nothing", False))
