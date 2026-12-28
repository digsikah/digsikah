# SPDX-FileCopyrightText: 2026 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Wishes with states, minimum quality and automatic download."""

import os
import shutil
import tempfile
import time

from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.sdwishes import DISCARDED
from pynicotine.sdwishes import DOWNLOADED
from pynicotine.sdwishes import FOUND
from pynicotine.sdwishes import PENDING
from pynicotine.sdwishes import QUALITY_ANY
from pynicotine.sdwishes import QUALITY_FLAC
from pynicotine.sdwishes import Wishes
from pynicotine.sdwishes import KIND_ALBUM
from pynicotine.sdwishes import KIND_ANY
from pynicotine.sdwishes import KIND_OTHER
from pynicotine.sdwishes import KIND_TRACK
from pynicotine.sdwishes import file_matches
from pynicotine.sdwishes import folder_matches
from pynicotine.sdwishes import get_label
from pynicotine.sdwishes import guess_record
from pynicotine.sdwishes import guess_wish_from_records
from pynicotine.sdwishes import guess_track
from pynicotine.sdwishes import has_copy
from pynicotine.sdwishes import is_not_music
from pynicotine.sdwishes import other_file_matches
from pynicotine.sdwishes import other_folder_matches
from pynicotine.sdwishes import parse_wishes_text
from pynicotine.sdwishes import record_query
from pynicotine.sdwishes import split_text
from pynicotine.slskmessages import FileAttributes
from pynicotine.slskmessages import SharedFile
from pynicotine.slskmessages import TransferRejectReason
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

        # And back: nobody has it as you want it now
        core.wishes.set_unlocked_only(query, True)
        self.assertEqual(self.db.get_wish(query)["state"], PENDING)

    def test_quality_changed_later(self):

        query = core.wishes.add_record("Pram", "Sargasso Sea", kind=KIND_ALBUM, search_now=False)
        core.wishes._file_search_response(  # pylint: disable=protected-access
            make_response(self.token(query), "laia_m", "Pram\\Sargasso Sea", extension="mp3"))
        self.assertEqual(self.db.get_wish(query)["state"], FOUND)

        with patch.object(Wishes, "search_now") as search_now:
            core.wishes.set_min_quality(query, QUALITY_FLAC)
            self.assertEqual(self.db.get_wish(query)["state"], PENDING)
            search_now.assert_called_once_with(query)

            # Saved again without changing it: nothing to ask for
            core.wishes.set_min_quality(query, QUALITY_FLAC)
            search_now.assert_called_once_with(query)

            core.wishes.set_min_quality(query, QUALITY_ANY)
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


class WishVersionsTest(WishesTestBase):
    """A wish for a song is for one version of it."""

    ARTIST = "Natasza & Oscarsix"
    REMIX = ("@@pajin\\Music\\Natasza & Oscarsix\\Unknown Album\\"
             "One Day (Paranoise Optimal Remix) (feat. Fraise Des Bois).wav")

    def assert_versions(self, title, right, wrong):

        for name in right:
            with self.subTest(title=title, name=name):
                self.assertTrue(file_matches(f"Natasza & Oscarsix\\{name}.flac", self.ARTIST, title))

        for name in wrong:
            with self.subTest(title=title, name=name):
                self.assertFalse(file_matches(f"Natasza & Oscarsix\\{name}.flac", self.ARTIST, title))

    def respond(self, query, username, path):

        attributes = FileAttributes(bit_depth=16, sample_rate=44100)
        core.wishes._file_search_response(SimpleNamespace(  # pylint: disable=protected-access
            token=self.token(query), username=username, slot_available=True, upload_speed=100, num_queued_uploads=0,
            public_files=[SharedFile(1, path, 1000, None, attributes)], private_files=[]))

    def test_original(self):

        right = ("One Day (Original Mix)", "02 - One Day", "Natasza & Oscarsix - One Day [Original]",
                 "natasza_and_oscarsix-one_day_(original_mix)-2010", "One Day (feat. Fraise Des Bois)",
                 "One Day (Original Mix) (2020 Remaster)", "DJ Someone - One Day Original Mix",
                 "Natasza & Oscarsix - One Day - Original Mix", "One Day (Album Version)")
        wrong = ("One Day (Paranoise Optimal Remix) (feat. Fraise Des Bois)", "One Day - Paranoise Optimal Remix",
                 "One Day (Someone RMX)", "One Day (Someone Mix)", "One Day (Someone Edit)", "One Day (Extended Mix)",
                 "One Day (Radio Edit)", "One Day (Live)", "One Day (Instrumental)", "One Day [VIP]",
                 "One Day (Someone Dub)", "natasza_and_oscarsix-one_day_(someone_remix)-2010", "Another Day (One Mix)")

        self.assert_versions("One Day (Original Mix)", right, wrong)
        self.assert_versions("One Day Original Mix", right, wrong)

    def test_without_a_version(self):

        self.assert_versions(
            "One Day",
            ("One Day", "One Day (Original Mix)", "One Day (Extended Mix)", "One Day (Radio Edit)",
             "One Day (Oscarsix Mix)"),
            ("One Day (Paranoise Optimal Remix)", "One Day - Someone Bootleg", "One Day (Someone Mix)",
             "One Day (Live at Home)", "Other Song (One Day Remix)"))

    def test_a_remix(self):

        for title in ("One Day (Paranoise Optimal Remix)", "One Day Paranoise Optimal Remix"):
            self.assert_versions(
                title,
                ("One Day (Paranoise Optimal Remix) (feat. Fraise Des Bois)", "One Day - Paranoise Optimal Remix"),
                ("One Day", "One Day (Original Mix)", "One Day (Someone Remix)",
                 "One Day (Paranoise Optimal Remix) (Instrumental)"))

        self.assert_versions("One Day (Extended Mix)", ("One Day (Extended Mix)", "One Day [Extended Version]"),
                             ("One Day", "One Day (Someone Extended Remix)"))

    def test_words_of_a_version_in_the_title_or_the_artist(self):

        self.assertTrue(file_matches("Oasis\\05 - Live Forever.mp3", "Oasis", "Live Forever"))
        self.assertTrue(file_matches("x\\Dub FX - Flow.mp3", "Dub FX", "Flow"))
        self.assertFalse(file_matches("Oasis\\05 - Live Forever (Live).mp3", "Oasis", "Live Forever"))

    def test_albums(self):

        self.assertFalse(folder_matches("Pink Floyd\\The Wall (Live)", "Pink Floyd", "The Wall"))
        self.assertTrue(folder_matches("Live - Throwing Copper (1994)", "Live", "Throwing Copper"))
        self.assertTrue(folder_matches("Pink Floyd\\The Wall (Deluxe Edition)", "Pink Floyd", "The Wall"))
        self.assertTrue(folder_matches("Pink Floyd\\The Wall [Live]", "Pink Floyd", "The Wall (Live)"))
        self.assertFalse(folder_matches("Pink Floyd\\The Wall", "Pink Floyd", "The Wall (Live)"))

    def test_what_is_searched(self):

        self.assertEqual(record_query(self.ARTIST, "One Day (Original Mix)"), "Natasza Oscarsix One Day")
        self.assertEqual(record_query(self.ARTIST, "One Day Original Mix"), "Natasza Oscarsix One Day")
        self.assertEqual(record_query(self.ARTIST, "One Day (Someone Remix)"),
                         "Natasza Oscarsix One Day Someone Remix")
        self.assertEqual(split_text("Natasza & Oscarsix – One Day (Original Mix)"),
                         (self.ARTIST, "One Day (Original Mix)"))
        self.assertEqual(guess_track(self.REMIX), (self.ARTIST, "One Day (Paranoise Optimal Remix)"))

    def test_another_version_is_never_found_nor_downloaded(self):

        query = core.wishes.add_record(self.ARTIST, "One Day (Original Mix)", min_quality=QUALITY_FLAC,
                                       unlocked_only=True, auto_download=True, search_now=False)
        self.respond(query, "ddudule5", self.REMIX)
        self.assertEqual(self.db.get_wish(query)["state"], PENDING)
        self.assertEqual(core.wishes.get_sources(query), [])

        # The one that says it goes first
        self.respond(query, "unsure", "Natasza & Oscarsix\\One Day.flac")
        self.respond(query, "sure", "Natasza & Oscarsix\\EP\\One Day (Original Mix).flac")
        core.wishes._auto_download(query)  # pylint: disable=protected-access
        self.assertEqual(self.db.get_wish(query)["source_user"], "sure")

    def test_the_folder_of_a_single_isnt_downloaded_whole(self):

        query = core.wishes.add_record(self.ARTIST, "One Day (Original Mix)", search_now=False)
        folder = "Natasza & Oscarsix - One Day"
        self.respond(query, "dubwise", f"{folder}\\02 - One Day (Someone Remix).flac")
        self.assertEqual(self.db.get_wish(query)["state"], PENDING)

    def finish(self, username, path):

        transfer = core.downloads.transfers[username + path]
        transfer.status = TransferStatus.FINISHED
        events.emit("souldigger-download-finished", username, path, "", 1000)

    def test_downloaded_by_yourself(self):

        query = core.wishes.add_record(self.ARTIST, "One Day (Original Mix)", min_quality=QUALITY_FLAC,
                                       search_now=False)
        attributes = FileAttributes(bit_depth=16, sample_rate=44100)

        # Another version, or a worse copy, isn't the wish
        for path in (self.REMIX, "Natasza & Oscarsix\\One Day (Original Mix).mp3"):
            core.downloads.enqueue_download("anna", path, size=1000, file_attributes=attributes)
            self.finish("anna", path)
            self.assertEqual(self.db.get_wish(query)["state"], PENDING)

        path = "Natasza & Oscarsix\\One Day (Original Mix).flac"
        core.downloads.enqueue_download("anna", path, size=1000, file_attributes=attributes)
        self.assertTrue(core.wishes.is_wish_download("anna", {path}))
        self.finish("anna", path)
        self.assertEqual(self.db.get_wish(query)["state"], DOWNLOADED)
        self.assertTrue(core.wishes.is_wish_download("anna", {path}))

    def test_album_downloaded_by_yourself(self):

        query = core.wishes.add_record("Can", "Tago Mago", kind=KIND_ALBUM, search_now=False)
        folder = "Music\\Can\\Tago Mago"
        core.wishes._file_search_response(  # pylint: disable=protected-access
            make_response(self.token(query), "kraut_box", folder))

        for number, state in ((1, FOUND), (2, DOWNLOADED)):
            path = f"{folder}\\0{number} - Song {number}.flac"
            core.downloads.enqueue_download("kraut_box", path, size=1000)
            self.finish("kraut_box", path)
            self.assertEqual(self.db.get_wish(query)["state"], state)

    def test_another_source_when_they_say_no(self):

        query = core.wishes.add_record(self.ARTIST, "One Day (Original Mix)", auto_download=True, search_now=False)
        path = "Natasza & Oscarsix\\One Day (Original Mix).flac"
        self.respond(query, "says_no", path)
        core.wishes._auto_download(query)  # pylint: disable=protected-access
        self.assertEqual(self.db.get_wish(query)["source_user"], "says_no")

        # Offline is only waiting
        transfer = core.downloads.transfers["says_no" + path]
        transfer.status = TransferStatus.USER_LOGGED_OFF
        core.wishes.searched(query)
        self.assertEqual(self.db.get_wish(query)["source_user"], "says_no")

        transfer.status = TransferRejectReason.FILE_NOT_SHARED
        core.wishes.searched(query)
        self.assertIsNone(self.db.get_wish(query)["source_user"])
        self.assertEqual(self.db.get_wish(query)["state"], PENDING)

        # Not the same one again
        self.respond(query, "says_no", path)
        self.assertEqual(self.db.get_wish(query)["state"], PENDING)
        self.respond(query, "dubwise", path)
        core.wishes._auto_download(query)  # pylint: disable=protected-access
        self.assertEqual(self.db.get_wish(query)["source_user"], "dubwise")

    def test_not_this_one(self):
        """It searches again with the same conditions, and never downloads the same file, from anyone."""

        query = core.wishes.add_record(self.ARTIST, "One Day (Original Mix)", min_quality=QUALITY_FLAC,
                                       auto_download=True, search_now=False)
        self.db.set_wish_source(query, "ddudule5", self.REMIX.rpartition("\\")[0])
        self.db.set_wish_state(query, DOWNLOADED)
        self.assertEqual([row["query"] for row in core.wishes.get_recent_downloaded(self.db.get_wishes())], [query])

        path = "Natasza & Oscarsix\\One Day.flac"
        core.wishes.keep_searching(query)
        self.respond(query, "ddudule5", path)
        core.wishes._auto_download(query)  # pylint: disable=protected-access
        core.downloads.transfers["ddudule5" + path].status = TransferStatus.FINISHED
        self.db.add_transfer("down", "ddudule5", path, "done", size=1000)
        events.emit("souldigger-download-finished", "ddudule5", path, "", 1000)
        self.assertEqual(self.db.get_wish(query)["state"], DOWNLOADED)

        core.wishes.keep_searching(query)
        row = self.db.get_wish(query)
        self.assertEqual((row["state"], row["min_quality"], row["auto_download"]), (PENDING, QUALITY_FLAC, 1))

        for username, name in (("ddudule5", path), ("same_file", "Natasza & Oscarsix\\One Day copy.flac")):
            self.respond(query, username, name)
            self.assertEqual(self.db.get_wish(query)["state"], PENDING)

        rejected = config.sections["souldigger"]["wish_rejected"][query]
        row = dict(self.db.get_wish(query))
        removed = core.wishes.remove(query)
        self.assertNotIn(query, config.sections["souldigger"]["wish_rejected"])
        self.assertFalse(core.search.is_wish(query))

        # Undone: the same wish, with its conditions, and what wasn't it is still left out
        core.wishes.put_back(removed)
        self.assertEqual(dict(self.db.get_wish(query)), row)
        self.assertEqual(config.sections["souldigger"]["wish_rejected"][query], rejected)
        self.assertTrue(core.search.is_wish(query))

        core.wishes.remove(query)
        self.assertIsNone(core.wishes.remove(query))


class OtherWishesTest(WishesTestBase):
    """Wishes of a book, a series… The ones of music don't look at those files, nor these at the songs."""

    # pylint: disable=protected-access

    BOOK = "Llibres\\Rodoreda, Mercè\\Mirall trencat.epub"
    SEASON = "Sèries\\Twin Peaks\\Season 1"

    def respond(self, query, username, *paths, private=False):

        files = [SharedFile(1, path, 1000 + number, None, FileAttributes()) for number, path in enumerate(paths)]
        core.wishes._file_search_response(SimpleNamespace(
            token=self.token(query), username=username, slot_available=True, upload_speed=100, num_queued_uploads=0,
            public_files=[] if private else files, private_files=files if private else []))

    def add(self, artist, title, **kwargs):
        return core.wishes.add_record(artist, title, kind=KIND_OTHER, search_now=False, **kwargs)

    def get_state(self, query):
        return self.db.get_wish(query)["state"]

    def finish(self, username, path):

        core.downloads.enqueue_download(username, path, size=1000)
        core.downloads.transfers[username + path].status = TransferStatus.FINISHED
        events.emit("souldigger-download-finished", username, path, "", 1000)

    def test_matching(self):

        for path in (self.BOOK, "Mercè Rodoreda - Mirall trencat (1974).pdf", "Merce Rodoreda\\mirall_trencat.mobi"):
            self.assertTrue(other_file_matches(path, "Mercè Rodoreda", "Mirall trencat"), path)

        for path in ("Mercè Rodoreda - Mirall trencat.jpg", "Mercè Rodoreda - Mirall trencat.mp3",
                     "Mercè Rodoreda - La plaça del Diamant.epub", "Mirall trencat.epub",
                     "Mercè Rodoreda\\Mirall trencat"):
            self.assertFalse(other_file_matches(path, "Mercè Rodoreda", "Mirall trencat"), path)

        for path in (self.SEASON, "Sèries\\Twin Peaks (1990)", "Twin Peaks\\S02", "Twin Peaks\\2a temporada"):
            self.assertTrue(other_folder_matches(path, "", "Twin Peaks"), path)

        for path in ("Twin Peaks\\Extras", "Sèries", "", "Peaks\\Season 1"):
            self.assertFalse(other_folder_matches(path, "", "Twin Peaks"), path)

    def test_a_book(self):

        query = self.add("Mercè Rodoreda", "Mirall trencat", min_quality=QUALITY_FLAC)
        self.assertEqual(self.db.get_wish(query)["min_quality"], QUALITY_ANY)

        # Its cover, the audiobook and another book aren't it
        folder = "Mercè Rodoreda - Mirall trencat"
        self.respond(query, "anna", f"{folder}\\cover.jpg", f"{folder}\\notes.txt")
        self.respond(query, "vinils", f"{folder}\\01.mp3", f"{folder}\\02.mp3", f"{folder}\\booklet.pdf")
        self.respond(query, "marta", "Mercè Rodoreda\\Aloma.epub")
        self.assertEqual(self.get_state(query), PENDING)

        self.respond(query, "biblio", self.BOOK, "Llibres\\Rodoreda, Mercè\\Aloma.epub")
        self.assertEqual(self.get_state(query), FOUND)
        self.assertEqual([[path for path, *_rest in source.files] for source in core.wishes.get_sources(query)],
                         [[self.BOOK]])

        # Downloaded by yourself, from anyone
        self.finish("gran", "Mercè Rodoreda\\Aloma.epub")
        self.assertEqual(self.get_state(query), FOUND)
        self.finish("gran", "Mercè Rodoreda\\Mirall trencat.pdf")
        self.assertEqual(self.get_state(query), DOWNLOADED)

    def test_a_series_is_all_its_chapters(self):

        query = self.add("", "Twin Peaks")
        chapters = [f"{self.SEASON}\\Twin Peaks S01E0{number}.mkv" for number in (1, 2)]
        self.finish("gran", "Downloads\\Twin Peaks S01E01.mkv")
        self.assertEqual(self.get_state(query), PENDING)

        self.respond(query, "biblio", *chapters, f"{self.SEASON}\\Twin Peaks S01E01.srt")
        self.finish("biblio", chapters[0])
        self.assertEqual(self.get_state(query), FOUND)
        self.finish("biblio", chapters[1])
        self.assertEqual(self.get_state(query), DOWNLOADED)

    def test_automatic_download(self):
        """The whole season goes before a loose chapter, and programs are for you to pick."""

        query = self.add("", "Twin Peaks", auto_download=True)
        self.respond(query, "anna", "Downloads\\Twin Peaks S01E01.mkv")
        self.respond(query, "biblio", f"{self.SEASON}\\1.mkv", f"{self.SEASON}\\2.mkv")
        core.wishes._auto_download(query)
        self.assertEqual(self.db.get_wish(query)["source_user"], "biblio")
        self.assertEqual(len(core.downloads.transfers), 2)

        query = self.add("", "Commander Keen", auto_download=True)
        self.respond(query, "gran", "Games\\Commander Keen\\keen.exe", "Games\\Commander Keen\\keen.dat")
        core.wishes._auto_download(query)
        self.assertEqual(self.get_state(query), FOUND)
        self.assertIsNone(self.db.get_wish(query)["source_user"])

    def test_not_this_one(self):

        query = self.add("Mercè Rodoreda", "Mirall trencat")
        self.respond(query, "biblio", self.BOOK)
        core.wishes.download(query, core.wishes.get_sources(query)[0])
        core.downloads.transfers["biblio" + self.BOOK].status = TransferStatus.FINISHED
        self.db.add_transfer("down", "biblio", self.BOOK, "done", size=1000)
        events.emit("souldigger-download-finished", "biblio", self.BOOK, "", 1000)
        self.assertEqual(self.get_state(query), DOWNLOADED)

        core.wishes.keep_searching(query)
        self.respond(query, "biblio", self.BOOK)
        self.assertEqual(self.get_state(query), PENDING)
        self.respond(query, "anna", "Un altre", "Mercè Rodoreda\\Mirall trencat.pdf")
        self.assertEqual(self.get_state(query), FOUND)

    def test_music_stays_the_same(self):
        """The same files, for a wish of music: only songs count."""

        query = core.wishes.add_record("Mercè Rodoreda", "Mirall trencat", search_now=False)
        self.respond(query, "biblio", self.BOOK)
        self.finish("biblio", self.BOOK)
        self.assertEqual(self.get_state(query), PENDING)

    def test_offered_when_there_are_no_songs(self):

        self.assertTrue(is_not_music([self.BOOK, "cover.jpg"]))
        self.assertFalse(is_not_music([self.BOOK, "song.mp3"]))
        self.assertFalse(is_not_music(["cover.jpg"]))
        self.assertFalse(is_not_music([]))
        self.assertTrue(has_copy([(self.BOOK, None)], KIND_OTHER, "Mercè Rodoreda", "Mirall trencat", QUALITY_ANY))


class WishDownloadsTest(WishesTestBase):
    """What a wish downloads by itself, out of what people really have in their folders."""

    # pylint: disable=protected-access

    add = OtherWishesTest.add
    get_state = OtherWishesTest.get_state

    def respond_with(self, query, username, *files, slot_available=True, locked_files=()):
        """files: (path, size in MB)"""

        attributes = FileAttributes(bitrate=320)
        public_files, private_files = ([
            SharedFile(1, path, size * 1024 * 1024, None, attributes if path.endswith("mp3") else FileAttributes())
            for path, size in some_files] for some_files in (files, locked_files))
        core.wishes._file_search_response(SimpleNamespace(
            token=self.token(query), username=username, slot_available=slot_available, upload_speed=100,
            num_queued_uploads=0, public_files=public_files, private_files=private_files))

    def get_downloaded(self, query):
        """The paths it asks for, without the names of the users."""

        core.wishes._auto_download(query)
        paths = {transfer.virtual_path for transfer in core.downloads.transfers.values()}
        core.downloads.transfers.clear()
        return paths

    def add_song(self, artist, title, kind=KIND_TRACK, **kwargs):
        return core.wishes.add_record(artist, title, kind=kind, auto_download=True, search_now=False, **kwargs)

    def test_a_song_is_one_file(self):
        """Not its video, its words, its radio edit and the same song in another format."""

        folder = "Prince\\Purple Rain"
        files = [(f"{folder}\\09 - Purple Rain{end}", 10) for end in (
            ".mp4", ".mp3", ".flac", ".lrc", ".jpg", " (Radio Edit).flac", " (Live).flac")]

        query = self.add_song("Prince", "Purple Rain")
        self.respond_with(query, "anna", *files)
        self.assertEqual(self.get_downloaded(query), {f"{folder}\\09 - Purple Rain.flac"})

    def test_only_the_video(self):

        query = self.add_song("Prince", "Kiss")
        self.respond_with(query, "anna", ("Videos\\Prince - Kiss.mp4", 50))
        self.assertEqual(self.get_state(query), PENDING)

    def test_what_may_not_be_it_is_only_shown(self):

        query = self.add_song("Pink Floyd", "Time")
        path = "Pink Floyd\\Pulse (Live)\\05 - Time.mp3"
        self.respond_with(query, "anna", (path, 10))
        self.assertEqual(self.get_state(query), FOUND)
        self.assertEqual(self.get_downloaded(query), set())

        # The good one, even from someone with a queue
        path = "Pink Floyd\\The Dark Side of the Moon\\04 - Time.mp3"
        self.respond_with(query, "marta", (path, 10), slot_available=False)
        self.assertEqual(self.get_downloaded(query), {path})

    def test_the_good_one_has_a_place(self):

        query = self.add_song("Pink Floyd", "Time")

        for number in range(core.wishes.MAX_SOURCES):
            self.respond_with(query, f"user{number}", ("Pink Floyd\\Pulse (Live)\\05 - Time.mp3", 10))

        path = "Pink Floyd\\The Dark Side of the Moon\\04 - Time.mp3"
        self.respond_with(query, "marta", (path, 10))
        self.assertEqual(len(core.wishes.get_sources(query)), core.wishes.MAX_SOURCES)
        self.assertEqual(self.get_downloaded(query), {path})

    def test_all_the_discs(self):

        query = self.add_song("Pink Floyd", "The Wall", kind=KIND_ALBUM)
        folder = "Pink Floyd\\The Wall"
        files = [(f"{folder}\\CD{disc}\\0{number} - Song {disc}{number}.mp3", 10)
                 for disc in (1, 2) for number in (1, 2, 3)]
        self.respond_with(query, "anna", *files)
        core.wishes._auto_download(query)
        transfers = list(core.downloads.transfers.values())
        self.assertEqual({transfer.virtual_path for transfer in transfers}, {path for path, _size in files})
        self.assertEqual({os.path.relpath(transfer.folder_path, self.temp_path) for transfer in transfers},
                         {os.path.join("The Wall", "CD1"), os.path.join("The Wall", "CD2")})

        for number, transfer in enumerate(transfers, start=1):
            transfer.status = TransferStatus.FINISHED
            events.emit("souldigger-download-finished", "anna", transfer.virtual_path, "", 1000)
            self.assertEqual(self.get_state(query), DOWNLOADED if number == len(transfers) else FOUND)

    def test_a_disc_with_a_lock(self):

        query = self.add_song("Pink Floyd", "The Wall", kind=KIND_ALBUM)
        files = [(f"Pink Floyd\\The Wall\\CD1\\0{number} - Song.mp3", 10) for number in (1, 2, 3)]
        self.respond_with(query, "anna", *files, locked_files=[("Pink Floyd\\The Wall\\CD2\\01 - Extra.mp3", 10)])
        self.assertEqual([source.locked for source in core.wishes.get_sources(query)], [False])
        self.assertEqual(self.get_downloaded(query), {path for path, _size in files})

    def test_an_album_with_missing_songs(self):

        query = self.add_song("Can", "Tago Mago", kind=KIND_ALBUM)
        self.respond_with(query, "one_song", ("Can\\Tago Mago\\Halleluhwah.mp3", 10))
        self.respond_with(query, "two_songs", *((f"Can\\Tago Mago\\0{number} - Song.mp3", 10) for number in (1, 7)))
        self.assertEqual(self.get_downloaded(query), set())

        # Without numbers it's only known by what the others have
        self.respond_with(query, "a_few", *((f"Can\\Tago Mago\\Song {name}.mp3", 10) for name in "ab"))
        for username in ("anna", "marta"):
            self.respond_with(query, username, *(
                (f"Can\\Tago Mago\\0{number} - {username}.mp3", 10) for number in range(1, 8)), slot_available=False)

        self.assertEqual(len(self.get_downloaded(query)), 7)

    def test_a_song_in_an_album_that_isnt_whole(self):

        query = self.add_song("Cher", "Believe", kind=KIND_ANY)
        path = "Cher\\Believe\\07 - Believe.mp3"
        self.respond_with(query, "anna", (path, 10), ("Cher\\Believe\\02 - The Power.mp3", 10))
        self.assertEqual(self.get_downloaded(query), {path})

    def test_the_video_of_a_song_isnt_a_film(self):

        query = self.add("", "Purple Rain", auto_download=True)
        self.respond_with(query, "anna", ("Videos\\Prince - Purple Rain (Official Video).mp4", 60))
        self.assertEqual(self.get_state(query), PENDING)
        self.respond_with(query, "marta", ("Videos\\Purple Rain.mp4", 60))
        self.assertEqual(self.get_downloaded(query), set())

        path = "Films\\Purple.Rain.1984.1080p.mkv"
        self.respond_with(query, "gran", (path, 4000))
        self.assertEqual(self.get_downloaded(query), {path})

        # Asked for with who sings it, it's what you want
        query = self.add("Prince", "Purple Rain", auto_download=True)
        path = "Videos\\Prince - Purple Rain (Official Video).mp4"
        self.respond_with(query, "anna", (path, 60))
        self.assertEqual(self.get_downloaded(query), {path})

    def test_a_book_without_the_rest_of_the_series(self):

        query = self.add("Frank Herbert", "Dune", auto_download=True)
        folder = "Frank Herbert\\Dune"
        self.respond_with(query, "biblio", (f"{folder}\\Dune.epub", 1), (f"{folder}\\Dune Messiah.epub", 1),
                          (f"{folder}\\cover.jpg", 1))
        self.assertEqual(self.get_downloaded(query), {f"{folder}\\Dune.epub", f"{folder}\\cover.jpg"})

    def test_a_search_text_with_another_version(self):

        core.wishes.add("cluster zuckerzeit", auto_download=True, search_now=False)
        self.respond_with("cluster zuckerzeit", "anna", ("Karaoke\\Cluster - Zuckerzeit (Karaoke).mp3", 10))
        self.assertEqual(self.get_state("cluster zuckerzeit"), FOUND)
        self.assertEqual(self.get_downloaded("cluster zuckerzeit"), set())
