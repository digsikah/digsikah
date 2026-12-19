# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""D-810: warn about personal documents in a shared folder, and leave them out if you say so."""

import os
import shutil
import tempfile

from unittest import TestCase

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.sddb import SouldiggerDatabase
from pynicotine.shares import count_personal_documents


class PersonalDocumentsTest(TestCase):

    def setUp(self):

        self.temp_path = tempfile.mkdtemp()
        data_folder_path = os.path.join(self.temp_path, "data")
        self.share_path = os.path.join(self.temp_path, "Stuff")
        album_path = os.path.join(self.share_path, "Album")

        for folder_path in (data_folder_path, album_path, os.path.join(self.share_path, ".hidden")):
            os.makedirs(folder_path)

        for file_path in (
            os.path.join(album_path, "01 song.mp3"),
            os.path.join(album_path, "cover.jpg"),
            os.path.join(self.share_path, "ID scan.PDF"),
            os.path.join(self.share_path, "bills.xlsx"),
            os.path.join(self.share_path, "a book.epub"),
            os.path.join(self.share_path, ".hidden", "secret.docx")
        ):
            with open(file_path, "wb") as file_handle:
                file_handle.write(b"\0" * 10)

        config.set_data_folder(data_folder_path)
        config.set_config_file(os.path.join(data_folder_path, "temp_config"))
        core.init_components(enabled_components={"users", "shares", "buddies", "network_filter", "souldigger"})
        core.souldigger.db = SouldiggerDatabase(":memory:")
        core.souldigger.db.open()
        config.sections["transfers"]["shared"] = [("Stuff", self.share_path)]
        config.sections["souldigger"]["share_documents"] = True
        config.sections["transfers"]["buddyshared"] = []
        config.sections["transfers"]["trustedshared"] = []

    def tearDown(self):
        core.souldigger.db.close()
        core.quit()
        shutil.rmtree(self.temp_path)

    def shared_names(self):
        core.shares.rescan_shares(rebuild=True, use_thread=False)
        core.shares.load_shares(core.shares.share_dbs, core.shares.share_db_paths)
        return {os.path.basename(real_path) for real_path in core.shares.share_dbs["public_files"]}

    def test_count(self):
        # PDF and Excel; not the book, the song, the cover or what's hidden
        self.assertEqual(count_personal_documents(self.share_path), 2)

    def test_shared_by_default(self):
        self.assertTrue(config.defaults["souldigger"]["share_documents"])
        self.assertIn("ID scan.PDF", self.shared_names())

    def test_left_out_when_you_say_so(self):
        config.sections["souldigger"]["share_documents"] = False
        names = self.shared_names()
        self.assertNotIn("ID scan.PDF", names)
        self.assertNotIn("bills.xlsx", names)
        self.assertIn("a book.epub", names)
        self.assertIn("01 song.mp3", names)
