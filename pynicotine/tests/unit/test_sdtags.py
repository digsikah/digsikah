# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The junk of the tags goes, and nothing else does."""

import json
import os
import shutil
import struct
import tempfile
import threading
import time

from unittest import TestCase
from unittest import skipUnless
from unittest.mock import MagicMock
from unittest.mock import patch

from pynicotine import sdembed
from pynicotine import sdtags
from pynicotine.config import config
from pynicotine.core import core
from pynicotine.sdcovers import Covers
from pynicotine.sddb import SouldiggerDatabase

SONGS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sdembed")
WEB = "www.example-music.com"
AD = f"Downloaded from {WEB}"
JPEG = b"\xff\xd8\xff\xe0" + bytes(range(256)) * 40
# (title, comment, link, who encoded it, album, year) as each format calls them
KEYS = {
    "mp3": ("TIT2", "COMM::eng", "WXXX:", "TENC", "TALB", "TDRC"),
    "wav": ("TIT2", "COMM::eng", "WXXX:", "TENC", "TALB", "TDRC"),
    "aiff": ("TIT2", "COMM::eng", "WXXX:", "TENC", "TALB", "TDRC"),
    "flac": ("title", "comment", "url", "encoded-by", "album", "date"),
    "ogg": ("title", "comment", "url", "encoded-by", "album", "date"),
    "opus": ("title", "comment", "url", "encoded-by", "album", "date"),
    "wma": ("Title", "Description", "WM/UserWebURL", "WM/EncodedBy", "WM/AlbumTitle", "WM/Year"),
    "wv": ("Title", "Comment", "WebLink", "EncodedBy", "Album", "Year"),
    "m4a": ("\xa9nam", "\xa9cmt", "apID", "ownr", "\xa9alb", "\xa9day")
}


class RulesTest(TestCase):

    def test_names_lose_only_the_web(self):

        for name, clean_name in (
            (f"Sexy Boy [{WEB}]", "Sexy Boy"), (f"Sexy Boy ({WEB})", "Sexy Boy"), (f"Sexy Boy - {WEB}", "Sexy Boy"),
            ("Sexy Boy (https://example.com/a b)", "Sexy Boy"), (f"Sexy Boy [{WEB}] (Live)", "Sexy Boy (Live)")
        ):
            self.assertEqual(sdtags.strip_webs(name), clean_name)

        for name in ("Dot.com Blues", "Song (Live at Sonar.net 2004)", "Last.fm Session", "Will.I.Am", "E.T.",
                     "Sexy Boy [FLAC]", WEB, f"[{WEB}]", "WWW", "Awww. Yes", ""):
            self.assertEqual(sdtags.strip_webs(name), name)

    def test_comments(self):

        kind = sdtags._get_comment_kind  # pylint: disable=protected-access

        for text in (AD, "example-music.com", "Descarregat de la millor web", "Ripped by DJ Example"):
            self.assertEqual(kind(text), sdtags.ADS, text)

        for text in ("Recorded live in Paris", "Visit https://someone.bandcamp.com", "Exact Audio Copy",
                     f"A novel about the sea. {'It is long. ' * 10} More at {WEB}", f"One line\nTwo lines, {WEB}"):
            self.assertEqual(kind(text), sdtags.COMMENTS, text)

        for text in ("", "  ", " 00000A2B 00000C1D 00003F2A", "0"):
            self.assertIsNone(kind(text), text)


class FakeEvents:
    """Everything at once, in the same thread."""

    @staticmethod
    def connect(*_args):
        pass

    @staticmethod
    def cancel_scheduled(_event_id):
        pass

    @staticmethod
    def schedule(**_options):
        return 1

    @staticmethod
    def invoke_main_thread(function, *args):
        function(*args)


class SongCase(TestCase):

    def setUp(self):
        self.folder_path = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.folder_path)

    def _set(self, song, key, text):

        if key[:4] in {"TIT2", "COMM", "WXXX", "TENC", "TALB", "TDRC", "TXXX"}:
            value = {"encoding": 3, "url": text} if key.startswith("WXXX") else {"encoding": 3, "text": [text]}

            if key.startswith(("COMM", "WXXX", "TXXX")):
                value["desc"] = key.split(":")[1]

            if key.startswith("COMM"):
                value["lang"] = "eng"
        else:
            value = [text]

        sdtags._set_value(song, key, value)  # pylint: disable=protected-access

    def _create(self, extension, values):

        file_path = shutil.copy(os.path.join(SONGS_PATH, f"song.{extension}"), self.folder_path)
        self.assertEqual(sdembed.embed_cover(file_path, JPEG, 10, 10), sdembed.DONE)
        song = sdembed.open_song(file_path)

        if extension == "wma":
            del song.tags["title"]  # what made it wrote it twice

        for key, text in values.items():
            self._set(song, key, text)

        song.save()
        return file_path

    @staticmethod
    def _read(file_path):
        return sdtags._get_all_tags(sdembed.open_song(file_path))  # pylint: disable=protected-access


@skipUnless(sdembed.is_available(), "mutagen is needed")
class SongTest(SongCase):

    def test_every_format_there_and_back(self):

        for extension, keys in KEYS.items():
            with self.subTest(extension=extension):
                title, comment, link, encoder, album, year = keys
                file_path = self._create(extension, {
                    title: f"Song [{WEB}]", comment: AD, link: f"http://{WEB}", encoder: "DJ Example",
                    album: "Album", year: "1998"})
                before, sound = self._read(file_path), sdembed.hash_sound(file_path)
                size = os.path.getsize(file_path)

                kinds = [junk.kind for junk in sdtags.read_song(file_path).junk]
                self.assertEqual(kinds, [sdtags.NAMES, sdtags.ADS] + (
                    [sdtags.BUYER] * 2 if extension == "m4a" else [sdtags.LINKS, sdtags.ENCODED_BY]))

                result, changes = sdtags.clean_song(file_path, sdtags.SURE_KINDS)
                self.assertEqual(result, sdembed.DONE)
                after = self._read(file_path)
                self.assertEqual(sdtags.read_song(file_path).title, "Song")
                self.assertEqual({key: value for key, value in before.items() if key not in keys[:4]},
                                 {key: value for key, value in after.items() if key != title})
                self.assertEqual(sdembed.hash_sound(file_path), sound)
                self.assertTrue(sdembed.has_picture(file_path))

                if extension not in {"wv", "wav", "aiff"}:
                    self.assertEqual(os.path.getsize(file_path), size)

                self.assertEqual(sdtags.clean_song(file_path, sdtags.SURE_KINDS)[0], sdtags.NOTHING)
                self.assertEqual(sdtags.restore_song(file_path, json.loads(json.dumps(changes))), sdembed.DONE)
                self.assertEqual(self._read(file_path), before)
                self.assertEqual(sdembed.hash_sound(file_path), sound)
                self.assertEqual(os.listdir(self.folder_path), [os.path.basename(file_path)])
                os.remove(file_path)

    def test_what_is_never_touched(self):

        file_path = self._create("mp3", {
            "COMM:iTunSMPB:eng": f"00000000 {WEB}", "TENC": "LAME 3.99", "TXXX:something": f"http://{WEB}",
            "COMM::eng": "Recorded live"})
        found = sdtags.read_song(file_path).junk
        self.assertEqual([junk.kind for junk in found], [sdtags.COMMENTS])
        self.assertEqual(sdtags.clean_song(file_path, sdtags.SURE_KINDS)[0], sdtags.NOTHING)
        self.assertEqual(sdtags.clean_song(file_path, {sdtags.COMMENTS})[0], sdembed.DONE)
        self.assertEqual(sdtags.read_song(file_path).junk, ())
        self.assertIn("COMM:iTunSMPB:eng", self._read(file_path))

    def test_old_id3_stays_old(self):

        file_path = self._create("mp3", {})
        song = sdembed.open_song(file_path)
        self._set(song, "TIT2", "Cançó")
        self._set(song, "COMM::eng", AD)
        song.tags.update_to_v23()
        song.save(v2_version=3)
        self.assertEqual(sdtags.clean_song(file_path, sdtags.SURE_KINDS)[0], sdembed.DONE)

        with open(file_path, "rb") as file_handle:
            self.assertEqual(file_handle.read(4), b"ID3\x03")

        self.assertEqual(sdtags.read_song(file_path).title, "Cançó")

    def test_old_id3_with_new_text(self):
        """Text in UTF-8 isn't of ID3v2.3, but some programs write it. mutagen writes what it should have been."""

        def add_frame(name, value):
            body = b"\x03" + value
            return name + struct.pack(">I", len(body)) + b"\x00\x00" + body

        frames = (add_frame(b"TIT2", f"Cançó [{WEB}]".encode()) + add_frame(b"TALB", "Àlbum".encode())
                  + add_frame(b"COMM", b"eng\x00" + AD.encode()))
        file_path = self._create("mp3", {})
        song = sdembed.open_song(file_path)
        song.delete()

        with open(file_path, "rb") as file_handle:
            sound = file_handle.read()

        with open(file_path, "wb") as file_handle:
            size = bytes((len(frames) >> shift) & 0x7F for shift in (21, 14, 7, 0))
            file_handle.write(b"ID3\x03\x00\x00" + size + frames + sound)

        result, changes = sdtags.clean_song(file_path, sdtags.KINDS)
        self.assertEqual(result, sdembed.DONE)
        self.assertEqual(str(sdembed.open_song(file_path).tags["TIT2"]), "Cançó")
        self.assertEqual(sdtags.restore_song(file_path, changes), sdembed.DONE)
        self.assertEqual(str(sdembed.open_song(file_path).tags["TIT2"]), f"Cançó [{WEB}]")
        self.assertEqual(str(sdembed.open_song(file_path).tags["COMM::eng"]), AD)

    def test_your_own_changes_are_kept(self):

        file_path = self._create("flac", {"title": f"Song [{WEB}]", "comment": AD})
        _result, changes = sdtags.clean_song(file_path, sdtags.SURE_KINDS)
        song = sdembed.open_song(file_path)
        song["title"] = ["Another"]
        song.save()
        self.assertEqual(sdtags.restore_song(file_path, changes), sdembed.DONE)
        self.assertEqual(sdembed.open_song(file_path)["title"], ["Another"])
        self.assertEqual(sdembed.open_song(file_path)["comment"], [AD])

    def test_not_a_song(self):

        file_path = os.path.join(self.folder_path, "book.mp3")

        with open(file_path, "wb") as file_handle:
            file_handle.write(b"not a song" * 100)

        self.assertIsNone(sdtags.read_song(file_path))
        self.assertEqual(sdtags.clean_song(file_path, sdtags.SURE_KINDS)[0], sdembed.FAILED)
        self.assertFalse(sdembed.can_embed("book.pdf"))


@skipUnless(sdembed.is_available(), "mutagen is needed")
class CleanerTest(SongCase):

    def setUp(self):

        super().setUp()
        self.old_config = config.sections
        config.sections = {"souldigger": {"tags_clean": False}}
        self.database = SouldiggerDatabase(os.path.join(self.folder_path, "digsikah.db"))
        self.database.open()
        self.checker = MagicMock()
        self.checker.get_queued_paths.return_value = []
        self.patches = [
            patch("pynicotine.sdcovers.events", FakeEvents), patch("pynicotine.sdtags.events", FakeEvents),
            patch.multiple(core, souldigger=MagicMock(db=self.database), uploads=None,
                           filechecker=self.checker, covers=None)]

        for patcher in self.patches:
            patcher.start()

        self.covers = core.covers = Covers()
        self.covers.add_job = lambda function, *args: function(*args)
        self.cleaner = sdtags.TagCleaner()
        self.batches = []

    def tearDown(self):

        for patcher in reversed(self.patches):
            patcher.stop()

        self.database.close()
        config.sections = self.old_config
        super().tearDown()

    def test_cleaned_twice_and_undone(self):

        file_path = self._create("flac", {"title": f"Song [{WEB}]", "comment": "Recorded live"})
        self.cleaner.clean([file_path], {sdtags.NAMES}, self.batches.append)
        self.cleaner.clean([file_path], {sdtags.COMMENTS}, self.batches.append)
        self.assertEqual([batch.count(sdembed.DONE) for batch in self.batches], [1, 1])
        self.assertEqual(self.cleaner.get_restorable([file_path, "other.flac"]), [file_path])

        self.cleaner.restore([file_path], self.batches.append)
        song = sdembed.open_song(file_path)
        self.assertEqual((song["title"], song["comment"]), ([f"Song [{WEB}]"], ["Recorded live"]))
        self.assertEqual(self.cleaner.get_restorable([file_path]), [])

    def test_a_song_in_use_waits(self):

        file_path = self._create("flac", {"comment": AD})
        self.checker.get_queued_paths.return_value = [file_path]
        self.cleaner.clean([file_path], sdtags.SURE_KINDS, self.batches.append)
        self.assertEqual(self.batches[0].count(sdembed.BUSY), 1)
        self.assertTrue(sdtags.read_song(file_path).junk)

        self.checker.get_queued_paths.return_value = []
        self.covers._retry_busy()  # pylint: disable=protected-access
        self.assertFalse(sdtags.read_song(file_path).junk)
        self.assertEqual(self.covers._busy_files, {})  # pylint: disable=protected-access

    def test_only_by_itself_if_you_say_so(self):

        file_path = self._create("flac", {"comment": AD})
        self.cleaner._download_finished("anna", "a", file_path)  # pylint: disable=protected-access
        self.assertTrue(sdtags.read_song(file_path).junk)

        config.sections["souldigger"]["tags_clean"] = True
        self.cleaner._download_finished("anna", "a", file_path)  # pylint: disable=protected-access
        self.assertFalse(sdtags.read_song(file_path).junk)

    def _fill_disk(self, is_full=True):
        """As when there's no room for one more page in the database."""

        connection = self.database._connection  # pylint: disable=protected-access
        num_pages = connection.execute("PRAGMA page_count").fetchone()[0] if is_full else 1000000
        connection.execute(f"PRAGMA max_page_count = {num_pages}")

    def test_nothing_goes_if_it_could_not_come_back(self):

        file_path = self._create("flac", {"title": f"Song [{WEB}]", "comment": AD + " " + "a" * 300000})
        self._fill_disk()
        self.cleaner.clean([file_path], sdtags.KINDS, self.batches.append)
        self.assertEqual(self.batches[-1].count(sdembed.FAILED), 1)
        self.assertTrue(sdtags.read_song(file_path).junk)
        self.assertEqual(self.cleaner.get_restorable([file_path]), [])

        self._fill_disk(False)
        self.cleaner.clean([file_path], sdtags.KINDS, self.batches.append)
        self.assertEqual(self.batches[-1].count(sdembed.DONE), 1)
        self.assertEqual(self.cleaner.get_restorable([file_path]), [file_path])

    def test_what_was_known_stays_if_the_song_cannot_change(self):

        file_path = self._create("flac", {"title": f"Song [{WEB}]", "comment": "Recorded live"})
        self.cleaner.clean([file_path], {sdtags.NAMES}, self.batches.append)

        with patch("pynicotine.sdembed.os.replace", side_effect=PermissionError):
            self.cleaner.clean([file_path], {sdtags.COMMENTS}, self.batches.append)

        self.assertEqual(self.batches[-1].count(sdembed.FAILED), 1)
        self.assertEqual(len(json.loads(self.database.get_cleaned_tags(file_path))), 1)
        self.cleaner.restore([file_path], self.batches.append)
        self.assertEqual(sdembed.open_song(file_path)["title"], [f"Song [{WEB}]"])

    def test_nothing_starts_while_quitting(self):

        file_paths = [self._create("flac", {"comment": AD})]
        self.covers._quit()  # pylint: disable=protected-access
        self.cleaner.clean(file_paths, sdtags.SURE_KINDS, self.batches.append)
        self.assertTrue(sdtags.read_song(file_paths[0]).junk)

    def test_quitting_waits_for_the_song(self):

        file_path = self._create("flac", {"comment": AD})
        is_started, results = threading.Event(), []

        def change(_file_path):
            is_started.set()
            time.sleep(0.2)
            results.append(sdembed.DONE)
            return sdembed.DONE

        thread = threading.Thread(target=self.covers.change_songs, args=(sdtags.CLEAN, [file_path], change))
        thread.start()
        is_started.wait(5)
        self.covers._quit()  # pylint: disable=protected-access
        self.assertEqual(results, [sdembed.DONE])
        thread.join()
