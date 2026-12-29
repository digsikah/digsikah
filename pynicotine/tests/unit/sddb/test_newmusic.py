# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""New music by the artists you choose."""

import json
import os
import shutil
import tempfile
import time

from datetime import date
from datetime import timedelta
from unittest import TestCase
from unittest.mock import Mock
from unittest.mock import patch

from pynicotine import sdnewmusic
from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.sdcollectionitems import ArtistTitles
from pynicotine.sdcovers import NoConnectionError
from pynicotine.sdnewmusic import Release
from pynicotine.sdnewmusic import find_releases
from pynicotine.sdnewmusic import get_first_known
from pynicotine.sdnewmusic import get_period
from pynicotine.sdnewmusic import pick_new
from pynicotine.sdnewmusic import read_releases
from pynicotine.sdstats import FileTags

ARTIST_ID = "00000000-0000-0000-0000-0000000000aa"
TODAY = date(2026, 12, 29)
KOAN = ArtistTitles("KOAN Sound", {"Bass"}, ["Polychrome"], ["Strident"])


def get_id(number):
    return f"00000000-0000-0000-0000-{number:012}"


def create_group(number, title, day, kind="EP", secondary=()):
    return {"id": get_id(number), "title": title, "first-release-date": day, "primary-type": kind,
            "secondary-types": list(secondary)}


class ReleasesTest(TestCase):

    def test_dates(self):

        self.assertEqual(get_period("2026-06-05"), (date(2026, 6, 5), date(2026, 6, 5)))
        self.assertEqual(get_period("2026-12"), (date(2026, 12, 1), date(2026, 12, 31)))
        self.assertEqual(get_period("2024-02"), (date(2024, 2, 1), date(2024, 2, 29)))
        self.assertEqual(get_period("2026"), (date(2026, 1, 1), date(2026, 12, 31)))

        for text in ("", "????", "2026-13", "2026-02-30", "9999-12"):
            self.assertIsNone(get_period(text), text)

    def test_only_albums_and_eps(self):

        releases = read_releases({"release-groups": [
            create_group(1, " Moments  of Opening ", "2026-06-05"), create_group(2, "Live", "2026", "Album", ["Live"]),
            create_group(3, "One song", "2026", "Single"), {"id": "../x", "title": "Bad", "primary-type": "EP"},
            {"id": get_id(4), "title": None, "primary-type": "EP"}]})
        self.assertEqual(releases, [Release(get_id(1), "Moments of Opening", "2026-06-05")])

    def test_all_the_pages(self):

        asked = []

        def fetch(url):
            asked.append(url)
            return json.dumps({"release-group-count": 101,
                               "release-groups": [create_group(len(asked), "A", "2020")]}).encode()

        self.assertEqual(len(find_releases(ARTIST_ID, fetch)), 2)
        self.assertIn("offset=0", asked[0])
        self.assertIn("offset=100", asked[1])
        self.assertIsNone(find_releases(ARTIST_ID, lambda _url: None))

        with self.assertRaises(ValueError):
            find_releases(ARTIST_ID, lambda _url: b"<html>")

    def test_only_what_came_out_since(self):

        releases = [
            Release("known", "Known", "2026-12-20"), Release("new", "New", "2026-12-27"),
            Release("late", "Added some weeks later", "2026-11-02"), Release("old", "From another time", "2009"),
            Release("next", "Announced", "2027-02-01"), Release("month", "Some day of this month", "2026-12"),
            Release("undated", "Nobody knows", "")]
        found, known_ids = pick_new(releases, {"known"}, TODAY - timedelta(days=1), TODAY)
        self.assertEqual([release.release_id for release in found], ["late", "new"])
        self.assertEqual(known_ids, {"known", "new", "late", "old"})

        # The day that it comes out
        found, known_ids = pick_new(releases, known_ids, TODAY, date(2027, 2, 1))
        self.assertEqual([release.release_id for release in found], ["month", "next"])

        # After months without opening Digsikah
        found, _known_ids = pick_new(
            [Release("new", "New", "2026-05-01")], set(), date(2026, 4, 20), TODAY)
        self.assertEqual(len(found), 1)

    def test_what_there_was_is_not_news(self):

        releases = [Release("old", "Old", "2009"), Release("year", "This year", "2026"),
                    Release("next", "Announced", "2027-02-01"), Release("undated", "Nobody knows", "")]
        self.assertEqual(get_first_known(releases, TODAY), {"old", "year"})


class NewMusicTest(TestCase):

    def setUp(self):

        self.temp_path = tempfile.mkdtemp()
        config.set_data_folder(os.path.join(self.temp_path, "data"))
        config.set_config_file(os.path.join(self.temp_path, "data", "config"))
        core.init_components(enabled_components={
            "souldigger", "activity", "users", "notifications", "filechecker", "newmusic"})
        config.load_config(isolated_mode=True)
        config.sections["souldigger"]["backup_folder"] = os.path.join(self.temp_path, "Còpies")
        events.emit("start")

        self.groups = [create_group(1, "Polychrome", "2018-01-01", "Album")]
        self.artist_id = ARTIST_ID
        self.is_down = False
        self.asked = []
        self.notes = []
        self.notices = []
        events.connect("show-notification", lambda text, title=None, **_args: self.notices.append((title, text)))

        for name, replacement in (
            ("find_artist_ids", lambda artists, _fetch: {artists[0].name: self.artist_id} if self.artist_id else {}),
            ("show_note", lambda text, is_error=False: self.notes.append(is_error)),
            ("events", Mock(wraps=events, invoke_main_thread=lambda function, *args: function(*args)))
        ):
            patcher = patch.object(sdnewmusic, name, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)

        # Here and now, instead of in the thread
        core.covers.add_job = lambda function, *args: function(*args)
        core.covers.fetch_slowly = self.fetch

    def tearDown(self):
        core.quit()
        shutil.rmtree(self.temp_path)

    def fetch(self, url, is_patient=False):  # pylint: disable=unused-argument

        self.asked.append(url)

        if self.is_down:
            raise NoConnectionError("No internet")

        return json.dumps({"release-group-count": len(self.groups), "release-groups": self.groups}).encode()

    def ask_again(self):
        """The next day."""

        with core.souldigger.db.transaction() as connection:
            connection.execute("UPDATE watched_artists SET checked_at = checked_at - 90000 WHERE checked_at > 0")

        core.newmusic.check()

    @staticmethod
    def get_lines():
        return [(item["kind"], item["data"]) for item in core.activity.get_items()]

    def add_new(self, number=2, title="Moments of Opening"):
        self.groups.append(create_group(number, title, date.fromtimestamp(time.time()).isoformat()))

    def test_new_music_once(self):

        self.assertTrue(core.newmusic.watch(KOAN))
        self.assertTrue(core.newmusic.is_watching("koan sound"))
        self.assertEqual(self.get_lines(), [])

        self.add_new()
        core.newmusic.check()
        self.assertEqual(len(self.asked), 1, "Once a day")

        self.ask_again()
        self.assertEqual(self.get_lines(), [("music", {"artist": "KOAN Sound", "title": "Moments of Opening"})])
        self.assertEqual(len(self.notices), 1)

        self.ask_again()
        self.assertEqual(len(self.get_lines()), 1)

    def test_several_in_one_notice(self):

        core.newmusic.watch(KOAN)
        self.add_new()
        self.add_new(3, "Another one")
        self.ask_again()
        self.assertEqual(len(self.get_lines()), 2)
        self.assertEqual(len(self.notices), 1)

    def test_without_the_notice_it_is_in_the_bell(self):

        config.sections["notifications"]["sd_kinds"] = {"music": False}
        core.newmusic.watch(KOAN)
        self.add_new()
        self.ask_again()
        self.assertEqual((len(self.get_lines()), len(self.notices)), (1, 0))

    def test_not_what_you_already_have(self):

        core.newmusic.watch(KOAN)
        core.souldigger.db.set_file_tags({
            "a.flac": (FileTags("Bass", "KOAN Sound", "Moments of Opening (EP) [FLAC]", None, 2026), 1)})
        self.add_new()
        self.ask_again()
        self.assertEqual(self.get_lines(), [])

    def test_no_connection(self):
        """The first list is still the starting point, whenever it comes."""

        self.is_down = True
        core.newmusic.watch(KOAN)
        self.assertTrue(core.newmusic.is_watching("KOAN Sound"))
        self.is_down = False
        core.newmusic.check()
        self.assertEqual(self.get_lines(), [])

        self.is_down = True
        self.add_new()
        self.ask_again()
        self.is_down = False
        core.newmusic.check()
        self.assertEqual(len(self.get_lines()), 1)

    def test_nobody_knows_who_it_is(self):

        lost = []
        events.connect("souldigger-watched-artist-lost", lost.append)
        self.artist_id = None
        core.newmusic.watch(KOAN)
        self.assertFalse(core.newmusic.is_watching("KOAN Sound"))
        self.assertEqual(lost, ["KOAN Sound"])
        self.assertIn(True, self.notes)

    def test_turned_off(self):

        core.newmusic.watch(KOAN)
        core.newmusic.unwatch("KOAN Sound")
        self.add_new()
        self.ask_again()
        self.assertFalse(core.newmusic.is_watching("KOAN Sound"))
        self.assertEqual(core.souldigger.db.get_watched_artists(), [])
        self.assertEqual((len(self.asked), self.get_lines()), (1, []))

    def test_after_opening_again(self):

        core.newmusic.watch(KOAN)
        core.souldigger.db.close()
        core.souldigger.db.open()
        core.newmusic._start()  # pylint: disable=protected-access
        self.assertTrue(core.newmusic.is_watching("KOAN Sound"))
