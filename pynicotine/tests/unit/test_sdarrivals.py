# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""When each song came to the collection: only what is new there is new."""

import os
import shutil
import tempfile

from unittest import TestCase

from pynicotine.sdarrivals import update_arrivals
from pynicotine.sdarrivals import update_marks
from pynicotine.sddb import SouldiggerDatabase

OLD, NOW, LATER = 1_000, 50_000, 60_000


class ArrivalsTest(TestCase):

    def setUp(self):

        self.folder_path = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder_path)
        self.database = SouldiggerDatabase(os.path.join(self.folder_path, "test.db"), case_insensitive_paths=True)
        self.database.open()
        self.addCleanup(self.database.close)
        # What is on the disk: {path: (size, date of the file)}
        self.disk = {"D:\\Old\\1.mp3": (10, OLD), "D:\\Old\\2.mp3": (20, OLD + 1)}
        self.update(NOW)

    def get_info(self, path):
        if path not in self.disk:
            raise FileNotFoundError(path)

        return self.disk[path]

    def update(self, now):
        return update_arrivals(self.database, tuple(self.disk), self.get_info, now)

    def move(self, old_folder, new_folder, date=None):
        self.disk = {path.replace(old_folder, new_folder): (size, date or old_date)
                     for path, (size, old_date) in self.disk.items()}

    def test_first_time(self):
        """Nothing is new: it isn't known when it came, and the date of the file is the nearest there is."""

        self.assertEqual(self.update(LATER), {"D:\\Old\\1.mp3": OLD, "D:\\Old\\2.mp3": OLD + 1})

    def test_folder_that_was_already_on_the_disk(self):

        self.disk["D:\\Backup\\3.flac"] = (30, OLD - 500)
        self.disk["D:\\Backup\\cover.jpg"] = (5, OLD)
        arrivals = self.update(LATER)
        self.assertEqual(arrivals["D:\\Backup\\3.flac"], LATER)
        self.assertEqual(arrivals["D:\\Old\\1.mp3"], OLD)
        self.assertNotIn("D:\\Backup\\cover.jpg", arrivals)
        self.assertEqual(self.update(LATER + 5), arrivals)

    def test_disk_that_comes_back(self):

        whole = dict(self.disk)
        self.disk = {"D:\\Old\\1.mp3": whole["D:\\Old\\1.mp3"]}
        self.update(NOW + 1)
        self.disk = {}
        self.assertEqual(self.update(NOW + 2), {})
        self.disk = whole
        self.assertEqual(self.update(LATER)["D:\\Old\\2.mp3"], OLD + 1)

    def test_moved_or_renamed(self):

        self.disk["D:\\New\\3.mp3"] = (30, OLD)
        self.update(NOW)

        # On the same disk, with other tags; to another one, where its date is of today
        self.disk = {"D:\\Sorted\\one.mp3": (11, OLD), "E:\\Old\\2.mp3": (20, LATER), "D:\\New\\3.mp3": (30, OLD),
                     "D:\\New\\4.mp3": (40, LATER)}
        self.assertEqual(self.update(LATER), {
            "D:\\Sorted\\one.mp3": OLD, "E:\\Old\\2.mp3": OLD + 1, "D:\\New\\3.mp3": NOW, "D:\\New\\4.mp3": LATER})

    def test_marks_follow_the_tags(self):

        self.disk["D:\\Old\\1.mp3"] = (15, OLD)
        update_marks(self.database, self.disk)
        self.disk = {"E:\\1.mp3": (15, LATER), "D:\\Old\\2.mp3": (20, OLD)}
        self.assertEqual(self.update(LATER)["E:\\1.mp3"], OLD)

    def test_another_computer(self):
        """With a backup of the database, what was new there still is, and nothing else."""

        self.disk["D:\\Old\\3.mp3"] = (30, OLD)
        self.update(NOW)
        self.move("D:\\Old", "C:\\Users\\me\\Music", date=LATER)
        self.disk["C:\\Users\\me\\Music\\4.mp3"] = (40, LATER - 7)
        self.assertEqual(sorted(self.update(LATER + 5).values()), [OLD, OLD + 1, NOW, LATER - 7])

    def test_written_in_another_case(self):

        self.move("D:\\Old", "d:\\OLD")
        self.assertEqual(self.update(LATER)["d:\\OLD\\1.mp3"], OLD)

    def test_folder_moved_from_digsikah(self):

        self.disk["D:\\Old\\3.mp3"] = (30, OLD)
        self.update(NOW)
        self.database.move_path("D:\\Old", "D:\\Other")
        self.move("D:\\Old", "D:\\Other", date=LATER)
        self.assertEqual(self.update(LATER)["D:\\Other\\3.mp3"], NOW)

    def test_file_that_cannot_be_read(self):

        paths = (*self.disk, "D:\\Old\\gone.mp3")
        self.assertNotIn("D:\\Old\\gone.mp3", update_arrivals(self.database, paths, self.get_info, NOW))
