# SPDX-FileCopyrightText: 2026 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Wishes with states, minimum quality and automatic download."""

import os
import shutil
import tempfile
import time

from types import SimpleNamespace
from unittest import TestCase

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.sdwishes import DISCARDED
from pynicotine.sdwishes import DOWNLOADED
from pynicotine.sdwishes import FOUND
from pynicotine.sdwishes import PENDING
from pynicotine.sdwishes import QUALITY_ANY
from pynicotine.sdwishes import QUALITY_FLAC
from pynicotine.sdwishes import KIND_ALBUM
from pynicotine.sdwishes import KIND_ANY
from pynicotine.sdwishes import KIND_TRACK
from pynicotine.sdwishes import file_matches
from pynicotine.sdwishes import folder_matches
from pynicotine.sdwishes import get_label
from pynicotine.sdwishes import guess_record
from pynicotine.sdwishes import guess_wish_from_records
from pynicotine.sdwishes import guess_track
from pynicotine.sdwishes import has_copy
from pynicotine.sdwishes import parse_wishes_text
from pynicotine.slskmessages import FileAttributes
from pynicotine.slskmessages import SharedFile
from pynicotine.transfers import TransferStatus


def make_response(token, username, folder, extension="flac", private=False, slot_available=True):

    attributes = FileAttributes(bitrate=320) if extension == "mp3" else FileAttributes(bit_depth=16, sample_rate=44100)
    files = [
        SharedFile(1, f"{folder}\\0{number} - Song {number}.{extension}", 1000, None, attributes)
        for number in (1, 2)
    ]
    files.append(SharedFile(1, f"{folder}\\cover.jpg", 50, None, FileAttributes()))

    return SimpleNamespace(
        token=token, username=username, slot_available=slot_available, upload_speed=100, num_queued_uploads=0,
        public_files=[] if private else files, private_files=files if private else [])


class WishesTestBase(TestCase):

    def setUp(self):

        self.temp_path = tempfile.mkdtemp()
        config.set_data_folder(os.path.join(self.temp_path, "data"))
        config.set_config_file(os.path.join(self.temp_path, "data", "config"))

        core.init_components(enabled_components={
            "souldigger", "search", "wishes", "users", "downloads", "statistics", "pluginhandler", "notifications"})
        config.load_config(isolated_mode=True)
        config.sections["souldigger"]["backup_folder"] = os.path.join(self.temp_path, "Còpies")
        config.sections["transfers"]["downloaddir"] = self.temp_path
        config.sections["transfers"]["incompletedir"] = self.temp_path
        config.sections["server"]["autosearch"] = []
        events.emit("start")

        self.db = core.souldigger.db

    def tearDown(self):

        # The wishlist is shared with the other tests: leave it as it was
        for query in list(core.search.wishlist):
            core.search.remove_wish(query)

        core.quit()
        shutil.rmtree(self.temp_path)

    def token(self, query):
        return core.search.wishlist[query].token


class WishesTest(WishesTestBase):

    def test_add_keeps_both_lists_together(self):

        self.assertTrue(core.wishes.add("broadcast tender buttons", search_now=False))
        self.assertTrue(core.search.is_wish("broadcast tender buttons"))
        self.assertEqual(self.db.get_wish("broadcast tender buttons")["state"], PENDING)

        # Removed from the old wishlist window: also from the database
        core.search.remove_wish("broadcast tender buttons")
        self.assertIsNone(self.db.get_wish("broadcast tender buttons"))

    def test_found_and_discarded(self):

        core.wishes.add("can lost tapes", search_now=False)
        core.wishes._file_search_response(  # pylint: disable=protected-access
            make_response(self.token("can lost tapes"), "kraut_box", "Music\\Can\\Lost Tapes"))

        self.assertEqual(self.db.get_wish("can lost tapes")["state"], FOUND)
        sources = core.wishes.get_sources("can lost tapes")
        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0].file_format, "FLAC")
        self.assertEqual(len(sources[0].files), 3)

        core.wishes.discard("can lost tapes")
        self.assertEqual(self.db.get_wish("can lost tapes")["state"], DISCARDED)
        self.assertFalse(core.search.is_wish("can lost tapes"))

        core.wishes.restore("can lost tapes")
        self.assertEqual(self.db.get_wish("can lost tapes")["state"], PENDING)
        self.assertTrue(core.search.is_wish("can lost tapes"))

    def test_minimum_quality(self):

        core.wishes.add("pram sargasso sea", min_quality=QUALITY_FLAC, search_now=False)
        core.wishes._file_search_response(  # pylint: disable=protected-access
            make_response(self.token("pram sargasso sea"), "laia_m", "Pram\\Sargasso Sea", extension="mp3"))

        self.assertEqual(self.db.get_wish("pram sargasso sea")["state"], PENDING)
        self.assertEqual(core.wishes.get_sources("pram sargasso sea"), [])

    def test_automatic_download_and_downloaded(self):

        core.wishes.add("cluster zuckerzeit", auto_download=True, search_now=False)
        token = self.token("cluster zuckerzeit")
        core.wishes._file_search_response(  # pylint: disable=protected-access
            make_response(token, "locked_one", "Cluster\\Zuckerzeit", private=True))
        core.wishes._file_search_response(  # pylint: disable=protected-access
            make_response(token, "dubwise", "Cluster\\Zuckerzeit"))

        # The one without a lock is chosen
        core.wishes._auto_download("cluster zuckerzeit")  # pylint: disable=protected-access
        row = self.db.get_wish("cluster zuckerzeit")
        self.assertEqual(row["source_user"], "dubwise")

        transfers = [transfer for transfer in core.downloads.transfers.values() if transfer.username == "dubwise"]
        self.assertEqual(len(transfers), 3)

        for transfer in transfers:
            transfer.status = TransferStatus.FINISHED

        # A file your filters skip never arrives: it isn't missing
        transfers[-1].status = TransferStatus.FILTERED
        self.assertEqual(core.wishes.get_progress(row), 1)

        events.emit("souldigger-download-finished", "dubwise", transfers[0].virtual_path, "", 1000)
        self.assertEqual(self.db.get_wish("cluster zuckerzeit")["state"], DOWNLOADED)
        self.assertFalse(core.search.is_wish("cluster zuckerzeit"))

    def test_slow_wishes_once_a_day(self):

        old = int(time.time()) - 100 * 24 * 60 * 60
        self.db.add_wish("neu 75 bootleg", created_at=old)

        self.assertTrue(core.wishes.should_search("neu 75 bootleg"))
        self.db.set_wish_searched("neu 75 bootleg")
        self.assertFalse(core.wishes.should_search("neu 75 bootleg"))
        self.assertTrue(core.wishes.should_search("neu 75 bootleg", now=time.time() + 25 * 60 * 60))

    def test_import_and_export(self):

        discogs = ("Catalog#,Artist,Title,Label,Format,Rating,Released\n"
                   "WARP 1,Broadcast (2),The Noise Made by People,Warp,LP,,2000\n"
                   "DUH 1,Pram,Sargasso Sea,Domino,CD,,1995\n")
        self.assertEqual(parse_wishes_text(discogs), ["Broadcast The Noise Made by People", "Pram Sargasso Sea"])
        self.assertEqual(parse_wishes_text("Laika - Good Looking Blues\n\n# a comment\nSeefeel"),
                         ["Laika Good Looking Blues", "Seefeel"])

        core.wishes.add("Pram Sargasso Sea", search_now=False)
        self.assertEqual(core.wishes.import_wishes(parse_wishes_text(discogs)), 1)

        exported = core.wishes.export_wishes()
        self.assertEqual(sorted(parse_wishes_text(exported)),
                         ["Broadcast The Noise Made by People", "Pram Sargasso Sea"])


class RecordWishesTest(WishesTestBase):
    """A wish is a record you want (an album or a song), not a search text."""

    def test_wish_from_a_search_for_an_artist(self):
        """A search for papa gumbo found folders of Papa Gumbo: the artist goes to Artist, not Album."""

        records = ["@@m\\Papa Gumbo\\Paris Gumbo (2001)", "@@x\\Música\\Papa Gumbo - Vol. 2 (2004)"]
        self.assertEqual(guess_wish_from_records("papa gumbo", records), (KIND_ANY, "Papa Gumbo", ""))
        self.assertEqual(guess_wish_from_records("papa gumbo vol 2", records[1:]), (KIND_ALBUM, "Papa Gumbo", "Vol. 2"))
        self.assertEqual(guess_wish_from_records("papa gumbo live", records), (KIND_ANY, "Papa Gumbo", "live"))
        self.assertEqual(guess_wish_from_records("Pram - Sargasso Sea", []), (KIND_ANY, "Pram", "Sargasso Sea"))

    def test_guessing_the_record(self):

        self.assertEqual(guess_record("@@m\\Music\\Miles Davis - Bitches Brew (1970) [FLAC]"),
                         ("Miles Davis", "Bitches Brew"))
        self.assertEqual(guess_record("@@m\\Miles Davis\\Bitches Brew (1970)\\CD1"), ("Miles Davis", "Bitches Brew"))
        self.assertEqual(guess_record("@@m\\Jazz\\Miles Davis - 1970 - Bitches Brew"), ("Miles Davis", "Bitches Brew"))
        self.assertEqual(guess_track("@@m\\Miles Davis - Kind of Blue\\01 - So What.flac"), ("Miles Davis", "So What"))
        self.assertEqual(guess_track("@@m\\misc\\Björk - 03 - Hyperballad.mp3"), ("Björk", "Hyperballad"))

    def test_matching(self):

        self.assertTrue(folder_matches("@@m\\miles_davis-bitches_brew-1970", "Miles Davis", "Bitches Brew"))
        self.assertTrue(folder_matches("@@m\\Miles Davis\\Bitches Brew\\CD2", "Miles Davis", "Bitches Brew"))
        # The artist alone is not the album: this is what made "pink floyd" found at once
        self.assertFalse(folder_matches("@@m\\Pink Floyd\\Live at Pompeii", "Pink Floyd", "The Wall"))
        self.assertTrue(file_matches("@@m\\bjork\\Post\\05 Hyperballad.flac", "Björk", "Hyperballad"))
        self.assertFalse(file_matches("@@m\\Hyperballad fans\\01.flac", "Björk", "Hyperballad"))

    def test_an_album_is_its_folder(self):

        query = core.wishes.add_record("Can", "Tago Mago (1971)", kind=KIND_ALBUM, search_now=False)
        self.assertEqual(query, "Can Tago Mago")
        self.assertEqual(get_label(self.db.get_wish(query)), "Can — Tago Mago (1971)")

        # Another album of the same artist with the same words in a file name: not the wish
        core.wishes._file_search_response(  # pylint: disable=protected-access
            make_response(self.token(query), "kraut_box", "Music\\Can\\Ege Bamyasi"))
        self.assertEqual(self.db.get_wish(query)["state"], PENDING)

        core.wishes._file_search_response(  # pylint: disable=protected-access
            make_response(self.token(query), "kraut_box", "Music\\Can - Tago Mago [1971]"))
        self.assertEqual(self.db.get_wish(query)["state"], FOUND)
        self.assertEqual(len(core.wishes.get_sources(query)[0].files), 3)

    def test_a_song_is_only_its_file(self):

        query = core.wishes.add_record("Cluster", "Song 2", kind=KIND_TRACK, search_now=False)
        core.wishes._file_search_response(  # pylint: disable=protected-access
            make_response(self.token(query), "dubwise", "Cluster\\Zuckerzeit"))

        sources = core.wishes.get_sources(query)
        self.assertEqual([path.rpartition("\\")[2] for path, *_rest in sources[0].files], ["02 - Song 2.flac"])

    def test_has_copy(self):
        """A copy you can download, as good as the locked one, means there's nothing to wish for."""

        mp3 = [("Music\\Pram\\Sargasso Sea\\01 - Loose Threads.mp3", None)]
        flac = [("Music\\Pram - Sargasso Sea (1995)\\01 - Loose Threads.flac", None)]

        for kind, title in ((KIND_ALBUM, "Sargasso Sea"), (KIND_TRACK, "Loose Threads")):
            self.assertTrue(has_copy(flac, kind, "Pram", title, QUALITY_FLAC))
            self.assertTrue(has_copy(mp3, kind, "Pram", title, QUALITY_ANY))
            self.assertFalse(has_copy(mp3, kind, "Pram", title, QUALITY_FLAC))
            self.assertFalse(has_copy(flac, kind, "Pram", "Helium", QUALITY_ANY))

        cover = [("Music\\Pram\\Sargasso Sea\\cover.jpg", None)]
        self.assertFalse(has_copy(cover, KIND_ALBUM, "Pram", "Sargasso Sea", QUALITY_ANY))

    def test_only_without_a_lock(self):

        query = core.wishes.add_record("Pram", "Sargasso Sea", kind=KIND_ALBUM, min_quality=QUALITY_FLAC,
                                       unlocked_only=True, search_now=False)
        core.wishes._file_search_response(  # pylint: disable=protected-access
            make_response(self.token(query), "locked_one", "Pram\\Sargasso Sea", private=True))

        # Somebody has it, but only with a lock: we say so, and keep searching
        row = self.db.get_wish(query)
        self.assertEqual(row["state"], PENDING)
        self.assertEqual(core.wishes.get_status(row), (0, 1))

        core.wishes._file_search_response(  # pylint: disable=protected-access
            make_response(self.token(query), "free_one", "Pram\\Sargasso Sea"))
        row = self.db.get_wish(query)
        self.assertEqual(row["state"], FOUND)
        self.assertEqual(core.wishes.get_status(row), (1, 1))

    def test_unlocked_only_changed_later(self):

        query = core.wishes.add_record("Pram", "Sargasso Sea", kind=KIND_ALBUM, unlocked_only=True,
                                       search_now=False)
        core.wishes._file_search_response(  # pylint: disable=protected-access
            make_response(self.token(query), "locked_one", "Pram\\Sargasso Sea", private=True))
        self.assertEqual(self.db.get_wish(query)["state"], PENDING)

        core.wishes.set_unlocked_only(query, False)
        self.assertEqual(self.db.get_wish(query)["state"], FOUND)

    def test_only_tells_once(self):
        """Every search finds the same people again: we only tell you the first time it's found."""

        found = []
        events.connect("souldigger-wish-found", found.append)

        try:
            query = core.wishes.add_record("Pram", "Sargasso Sea", kind=KIND_ALBUM, unlocked_only=True,
                                           search_now=False)

            for username, private in (("locked_one", True), ("free_one", False), ("free_one", False),
                                      ("other_one", False)):
                core.wishes._file_search_response(  # pylint: disable=protected-access
                    make_response(self.token(query), username, "Pram\\Sargasso Sea", private=private))
        finally:
            events.disconnect("souldigger-wish-found", found.append)

        self.assertEqual(found, [query])
