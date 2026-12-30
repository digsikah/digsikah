# SPDX-FileCopyrightText: 2026 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Digsikah's own database and who can reach each part of it."""

import os
import shutil
import sqlite3
import tempfile
import time

from contextlib import closing
from unittest import TestCase

from pynicotine.sddb import DAY
from pynicotine.sddb import SCHEMA_VERSION
from pynicotine.sddb import Access
from pynicotine.sddb import AccessSnapshot
from pynicotine.sddb import DatabaseError
from pynicotine.sddb import PathMode
from pynicotine.sddb import SouldiggerDatabase
from pynicotine.sdstats import FileTags


class DatabaseTestCase(TestCase):

    case_insensitive_paths = False

    def setUp(self):
        self.temp_path = tempfile.mkdtemp()
        self.db = SouldiggerDatabase(os.path.join(self.temp_path, "data", "souldigger.db"),
                                     case_insensitive_paths=self.case_insensitive_paths)
        self.db.open()

    def tearDown(self):
        self.db.close()
        shutil.rmtree(self.temp_path)


class SchemaTest(DatabaseTestCase):

    def test_creates_file_and_schema(self):

        self.assertTrue(os.path.isfile(self.db.file_path))
        self.assertEqual(self.db.schema_version, SCHEMA_VERSION)

    def test_reopen_keeps_data(self):

        self.db.follow("laia_m")
        self.db.close()
        self.db.open()

        self.assertEqual(self.db.get_following(), ["laia_m"])
        self.assertEqual(self.db.schema_version, SCHEMA_VERSION)

    def test_upgrade_from_version_1(self):

        from pynicotine.sddb import SCHEMA_MIGRATIONS

        self.db.close()
        os.remove(self.db.file_path)

        with closing(sqlite3.connect(self.db.file_path)) as connection:
            connection.executescript(SCHEMA_MIGRATIONS[0])
            connection.execute("INSERT INTO access_requests (username, created_at) VALUES ('anna', 1)")
            connection.execute("INSERT INTO access_request_items (request_id, path) VALUES (1, '/a')")
            connection.execute("INSERT INTO path_rules (path, mode, public_note, updated_at) "
                               "VALUES ('/b', 'locked', 'Demana-m''ho', 1)")
            connection.execute("PRAGMA user_version = 1")
            connection.commit()

        self.db.open()

        self.assertEqual(self.db.schema_version, SCHEMA_VERSION)
        self.assertIsNone(self.db.get_access_request_items(1)[0]["name"])
        self.assertEqual(self.db.get_public_note("/b"), "Demana-m'ho")
        self.assertEqual(self.db.get_path_mode("/b"), PathMode.LOCKED)

    def test_tags_are_read_again_for_their_titles(self):

        from pynicotine.sddb import SCHEMA_MIGRATIONS

        self.db.close()
        os.remove(self.db.file_path)

        with closing(sqlite3.connect(self.db.file_path)) as connection:
            for script in SCHEMA_MIGRATIONS[:16]:
                connection.executescript(script)

            connection.execute("INSERT INTO file_tags (local_path, artist, modified_at) "
                               "VALUES ('/a.mp3', 'Moby', 1700)")
            connection.execute("PRAGMA user_version = 16")
            connection.commit()

        self.db.open()

        # What was known shows until then, also of a file that isn't there any more
        self.assertEqual(self.db.get_file_tags(), {"/a.mp3": (FileTags(artist="Moby"), -1)})
        tags = FileTags("Pop", "Moby", "Play", None, 1999, "Porcelain")
        self.db.set_file_tags({"/a.mp3": (tags, 1700)})
        self.assertEqual(self.db.get_file_tags(), {"/a.mp3": (tags, 1700)})
        self.assertEqual(self.db.get_tags_of_files(["/a.mp3"]), {"/a.mp3": (tags, 1700)})

    def test_newer_schema_is_refused(self):

        self.db.close()

        with closing(sqlite3.connect(self.db.file_path)) as connection:
            connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1:d}")

        with self.assertRaises(DatabaseError):
            self.db.open()

        self.assertFalse(self.db.is_open)

    def test_transaction_rolls_back(self):

        with self.assertRaises(RuntimeError):
            with self.db.transaction():
                self.db.follow("laia_m")
                self.db.create_group("amics del vinil")
                raise RuntimeError

        self.assertEqual(self.db.get_following(), [])
        self.assertEqual(self.db.get_groups(), [])


class PeopleAndGroupsTest(DatabaseTestCase):

    def test_people(self):

        self.db.follow("laia_m", note="la del vinil", notify_status=True)
        self.db.set_stars("laia_m", 4)
        self.db.mark_souldigger("laia_m")

        person = self.db.get_person("laia_m")
        self.assertEqual(person["following"], 1)
        self.assertEqual(person["private_note"], "la del vinil")
        self.assertEqual(person["notify_status"], 1)
        self.assertEqual(person["stars"], 4)
        self.assertEqual(person["souldigger"], 1)

        self.db.unfollow("laia_m")
        self.assertEqual(self.db.get_following(), [])
        self.assertEqual(self.db.get_person("laia_m")["private_note"], "la del vinil")

        with self.assertRaises(ValueError):
            self.db.set_stars("laia_m", 6)

    def test_groups(self):

        group_id = self.db.create_group("amics del vinil")
        self.assertTrue(self.db.add_group_member(group_id, "laia_m"))
        self.assertFalse(self.db.add_group_member(group_id, "laia_m"))
        self.db.add_group_member(group_id, "pere.k", notified=True)

        self.assertEqual(self.db.get_group_members(group_id), ["laia_m", "pere.k"])
        self.assertEqual(self.db.get_groups()[0]["num_members"], 2)
        self.assertEqual(self.db.get_or_create_group("amics del vinil"), group_id)

        self.db.rename_group(group_id, "vinil")
        self.assertEqual(self.db.get_group_id("vinil"), group_id)

        self.db.grant("/música/Inèdits", group_id=group_id)
        self.db.delete_group(group_id)
        self.assertEqual(self.db.get_groups(), [])
        self.assertEqual(self.db.get_user_groups("laia_m"), [])
        self.assertEqual(self.db.get_grants(), [])


class AccessTest(DatabaseTestCase):
    """The six questions of fitxa-dades.md."""

    def setUp(self):

        super().setUp()

        now = int(time.time())
        music = os.path.join(self.temp_path, "Música")
        self.inedits = os.path.join(music, "Inèdits")
        self.stereolab = os.path.join(music, "Stereolab")

        group_id = self.db.create_group("amics del vinil")
        self.db.add_group_member(group_id, "laia_m")

        self.db.set_path_mode(self.inedits, PathMode.LOCKED)
        self.db.set_path_mode(os.path.join(self.inedits, "Sessions 2003"), PathMode.INVISIBLE)
        self.db.set_path_mode(self.stereolab, PathMode.PUBLIC, public_note="Demana-m'ho amb un intercanvi")
        self.db.grant(self.inedits, group_id=group_id)

        request_id = self.db.add_access_request(
            "vinil_bcn", [os.path.join(self.inedits, "Maqueta"), os.path.join(self.inedits, "Directe")],
            message="Em deixes?")
        self.db.answer_access_request(
            request_id, [os.path.join(self.inedits, "Maqueta")], reply="T'ho dono si em passes el Haha Sound",
            expires_at=now + 6 * DAY)

        self.db.ban("dj_ghost77", expires_at=now + 7 * DAY, note="leecher", hide_messages=True)

    def path(self, *parts):
        return os.path.join(self.inedits, *parts)

    def test_group_grant(self):
        self.assertEqual(self.db.check_access("laia_m", self.path("Directe", "01.flac")), Access.ALLOWED)

    def test_request_grant(self):
        self.assertEqual(self.db.check_access("vinil_bcn", self.path("Maqueta", "02.flac")), Access.ALLOWED)

    def test_denied_part_must_wait(self):

        self.assertEqual(self.db.check_access("vinil_bcn", self.path("Directe", "01.flac")), Access.WAIT)

        wait_until = self.db.must_wait_until("vinil_bcn", self.path("Directe", "01.flac"))
        self.assertAlmostEqual(wait_until, time.time() + 7 * DAY, delta=5)

        # After 7 days it's just locked again, and they can ask
        later = int(time.time()) + 8 * DAY
        self.assertEqual(self.db.check_access("vinil_bcn", self.path("Directe", "01.flac"), now=later),
                         Access.LOCKED)

    def test_public(self):

        self.assertEqual(self.db.check_access("anna", os.path.join(self.stereolab, "x.flac")), Access.ALLOWED)
        _folder, _mode, note = self.db.get_effective_rule(os.path.join(self.stereolab, "x.flac"))
        self.assertEqual(note, "Demana-m'ho amb un intercanvi")

    def test_invisible(self):
        self.assertEqual(self.db.check_access("anna", self.path("Sessions 2003", "a.flac")), Access.INVISIBLE)

    def test_locked(self):
        self.assertEqual(self.db.check_access("anna", self.path("Directe", "01.flac")), Access.LOCKED)

    def test_banned(self):

        self.assertEqual(self.db.check_access("dj_ghost77", os.path.join(self.stereolab, "x.flac")), Access.BANNED)

        later = int(time.time()) + 8 * DAY
        self.assertEqual(self.db.check_access("dj_ghost77", os.path.join(self.stereolab, "x.flac"), now=later),
                         Access.ALLOWED)

    def test_similar_folder_name_is_not_inside(self):
        """"Inèdits 2" is not inside "Inèdits": comparing text would say it is."""
        self.assertEqual(self.db.check_access("anna", self.inedits + " 2" + os.sep + "a.flac"), Access.ALLOWED)

    def test_wildcards_are_not_wildcards(self):

        folder = os.path.join(self.temp_path, "100%_rare")
        self.db.set_path_mode(folder, PathMode.LOCKED)
        self.assertEqual(self.db.check_access("anna", os.path.join(self.temp_path, "100x_rare", "a.flac")),
                         Access.ALLOWED)
        self.assertEqual(self.db.check_access("anna", os.path.join(folder, "a.flac")), Access.LOCKED)

    def test_removing_rule_inherits_again(self):

        sessions = self.path("Sessions 2003")
        self.db.remove_path_rule(sessions)
        self.assertEqual(self.db.get_effective_rule(sessions)[1], PathMode.LOCKED)

    def test_single_use_grant(self):

        file_path = self.path("Rareses", "b.flac")
        self.db.grant(file_path, username="anna", single_use=True)
        self.assertEqual(self.db.check_access("anna", file_path), Access.ALLOWED)

        self.db.use_grant("anna", file_path)
        self.assertEqual(self.db.check_access("anna", file_path), Access.LOCKED)

        self.assertNotIn("anna", [grant["username"] for grant in self.db.get_grants(file_path)])

    def test_access_given_twice_is_one(self):
        """What lasts longest is what they have, and removing it removes the other one too."""

        file_path = self.path("Rareses", "b.flac")
        now = int(time.time())

        for options in ({"expires_at": now + 700}, {"single_use": True}, {}, {"expires_at": now + 70}):
            self.db.grant(file_path, username="anna", **options)

        self.db.grant(file_path, username="berta")
        grants = [grant for grant in self.db.get_grants(file_path) if grant["username"] in {"anna", "berta"}]
        self.assertEqual([(grant["username"], grant["expires_at"], grant["single_use"]) for grant in grants],
                         [("anna", None, 0), ("berta", None, 0)])

        deleted = self.db.revoke_grant(grants[0]["id"])
        self.assertEqual(self.db.check_access("anna", file_path), Access.LOCKED)
        usernames = {grant["username"] for grant in self.db.get_grants(file_path)}
        self.assertEqual(usernames & {"anna", "berta"}, {"berta"})

        self.db.put_back_grants(deleted)
        self.assertEqual(self.db.check_access("anna", file_path), Access.ALLOWED)

    def test_removed_member_comes_back(self):
        """But not to a group deleted since then."""

        group_id = self.db.get_or_create_group("Friends")
        self.db.add_group_member(group_id, "anna", notified=True)
        deleted = self.db.remove_group_member(group_id, "anna")
        self.assertEqual(self.db.get_group_members(group_id), [])

        self.db.put_back_group_member(deleted)
        self.assertEqual(self.db.get_group_members(group_id), ["anna"])

        grant_id = self.db.grant(self.path("Rareses", "b.flac"), group_id=group_id)
        deleted_grants = self.db.revoke_grant(grant_id)
        self.db.delete_group(group_id)
        self.db.put_back_group_member(deleted)
        self.db.put_back_grants(deleted_grants)
        self.assertEqual(self.db.get_group_members(group_id), [])

    def test_snapshot_says_the_same(self):
        """What Shared folders shows of many paths at once is what the database says of each one."""

        self.db.set_path_mode(os.sep, PathMode.LOCKED, public_note="Everything")
        self.db.grant(os.sep, username="root")
        self.db.grant(self.path("Rareses", "b.flac"), username="berta", single_use=True)
        folders = {row["path"] for row in self.db.get_path_rules()} | self.db.get_paths_with_rules()
        paths = {os.sep, self.stereolab, f"{self.stereolab} 2", *folders}
        paths |= {os.path.join(path, "Inside", "song.flac") for path in paths}
        snapshot = AccessSnapshot(self.db)

        for path in sorted(paths):
            with self.subTest(path=path):
                self.assertEqual(snapshot.get_effective_rule(path), self.db.get_effective_rule(path))
                self.assertEqual({grant["id"] for grant in snapshot.get_grants(path)},
                                 {grant["id"] for grant in self.db.get_grants(path)})

    def test_who_has_access(self):

        grants = self.db.get_grants(self.path("Maqueta", "02.flac"))
        self.assertEqual({grant["username"] or grant["group_name"] for grant in grants},
                         {"amics del vinil", "vinil_bcn"})

    def test_request_items_results(self):

        request = self.db.get_access_requests(state="answered")[0]
        items = {os.path.basename(item["path"]): item["result"]
                 for item in self.db.get_access_request_items(request["id"])}
        self.assertEqual(items, {"Maqueta": "granted", "Directe": "denied"})

    def test_public_note_is_short(self):
        with self.assertRaises(ValueError):
            self.db.set_path_mode(self.stereolab, PathMode.PUBLIC, public_note="x" * 81)

    def test_public_note_keeps_inheriting(self):
        """A note doesn't need a lock rule, and changing the lock keeps the note."""

        inside = os.path.join(self.stereolab, "Sessions")
        self.db.set_public_note(inside, "Demana-m'ho amb un intercanvi")
        self.assertIsNone(self.db.get_path_mode(inside))

        self.db.set_path_mode(self.stereolab, PathMode.INVISIBLE)
        self.assertEqual(self.db.get_effective_rule(inside)[1], PathMode.INVISIBLE)

        self.db.set_path_mode(inside, PathMode.LOCKED)
        self.assertEqual(self.db.get_public_note(inside), "Demana-m'ho amb un intercanvi")

        self.db.move_path(self.stereolab, self.stereolab + " (1997)")
        self.assertEqual(self.db.get_public_note(os.path.join(self.stereolab + " (1997)", "Sessions")),
                         "Demana-m'ho amb un intercanvi")

        self.db.set_public_note(os.path.join(self.stereolab + " (1997)", "Sessions"), "  ")
        self.assertEqual(list(self.db.get_public_notes()), [self.db.normalize_path(self.stereolab + " (1997)")])


class WindowsPathsTest(DatabaseTestCase):

    case_insensitive_paths = True

    def test_case_does_not_matter(self):

        self.db.set_path_mode("D:\\Música\\Inèdits", PathMode.LOCKED)

        self.assertEqual(self.db.get_effective_rule("d:\\MÚSICA\\inèdits\\a.flac")[1], PathMode.LOCKED)
        self.assertEqual(self.db.get_effective_rule("D:/Música/Inèdits/a.flac")[1], PathMode.LOCKED)
        self.assertEqual(self.db.get_effective_rule("D:\\Música\\Inèdits 2\\a.flac")[1], PathMode.PUBLIC)

    def test_snapshot_of_a_whole_drive(self):

        self.db.set_path_mode("E:\\", PathMode.INVISIBLE)
        self.db.grant("E:\\", username="anna")
        self.db.set_path_mode("D:\\Música", PathMode.LOCKED)
        snapshot = AccessSnapshot(self.db)

        for path in ("E:\\", "e:\\Àlbum\\a.flac", "D:/música/a.flac", "D:\\", "D:\\Música 2", "F:\\a.flac"):
            with self.subTest(path=path):
                self.assertEqual(snapshot.get_effective_rule(path), self.db.get_effective_rule(path))
                self.assertEqual(len(snapshot.get_grants(path)), len(self.db.get_grants(path)))


class RequestsTest(DatabaseTestCase):

    def test_new_paths_join_pending_request(self):

        first_id = self.db.add_access_request("anna", ["/a"])
        second_id = self.db.add_access_request("anna", ["/b", "/a"], message="Si us plau")

        self.assertEqual(first_id, second_id)
        self.assertEqual(len(self.db.get_access_request_items(first_id)), 2)
        self.assertEqual(self.db.get_access_requests()[0]["message"], "Si us plau")

    def test_sent_requests(self):

        request_id = self.db.add_sent_request("laia_m", "@@abcde\\Inèdits")
        self.db.set_sent_request_state(request_id, "denied", retry_after=123)
        self.assertEqual(self.db.get_sent_requests()[0]["retry_after"], 123)


class OtherDataTest(DatabaseTestCase):

    def test_bans(self):

        self.db.ban("leech", ip_address="1.2.3.4")
        self.assertEqual(self.db.get_banned_ip_addresses(), {"1.2.3.4": "leech"})
        self.assertEqual(len(self.db.get_bans()), 1)

        with self.assertRaises(ValueError):
            self.db.ban("x", hide_messages=False, block_downloads=False)

        self.db.unban("leech")
        self.assertIsNone(self.db.get_ban("leech"))

    def test_wishes(self):

        self.assertTrue(self.db.add_wish("Stereolab Dots and Loops"))
        self.assertFalse(self.db.add_wish("Stereolab Dots and Loops"))
        self.assertFalse(self.db.add_wish("   "))

        self.db.set_wish_state("Stereolab Dots and Loops", "found")
        wish = self.db.get_wishes()[0]
        self.assertEqual(wish["state"], "found")
        self.assertIsNotNone(wish["found_at"])

        self.db.set_wish_auto_download("Stereolab Dots and Loops", True)
        self.assertEqual(self.db.get_wishes("found")[0]["auto_download"], 1)

        self.db.remove_wish("Stereolab Dots and Loops")
        self.assertEqual(self.db.get_wishes(), [])

    def test_history_tags_activity(self):

        self.db.add_transfer("down", "laia_m", "@@x\\a.flac", "done", quality="FLAC 16 bits · 44,1 kHz")
        self.db.add_transfer("up", "anna", "@@y\\b.flac", "denied", locked=True)
        self.assertEqual(len(self.db.get_transfers()), 2)
        self.assertEqual(self.db.get_transfers(direction="up")[0]["locked"], 1)
        self.assertEqual(self.db.count_finished_transfers("laia_m", "down"), 1)
        self.assertEqual(self.db.count_finished_transfers("anna", "up"), 0)

        self.db.add_tag("/música/a.flac", "to_listen")
        self.assertEqual(self.db.get_tagged("to_listen"), ["/música/a.flac"])

        self.db.add_activity("request", "{}")
        self.db.mark_activity_seen()
        self.assertEqual(self.db.get_activity()[0]["seen"], 1)

    def test_clean_up(self):

        now = int(time.time())
        self.db.grant("/a", username="anna", expires_at=now - 1)
        self.db.ban("leech", expires_at=now - 1)
        self.db.add_access_request("anna", ["/a"])
        self.db.add_activity("request", "{}")

        removed = self.db.clean_up(now=now + 31 * DAY)

        self.assertEqual(removed["grants"], 1)
        self.assertEqual(removed["bans"], 1)
        self.assertEqual(removed["activity"], 1)
        self.assertEqual(removed["expired_requests"], 1)
        self.assertEqual(self.db.get_access_requests(state="expired")[0]["username"], "anna")


class BackupTest(DatabaseTestCase):

    def test_backup_keeps_newest(self):

        folder = os.path.join(self.temp_path, "Còpies")
        start = time.time()

        for week in range(6):
            self.db.follow(f"user{week}")
            self.db.backup(folder, keep=4, now=start + week * 7 * DAY)

        backups = SouldiggerDatabase.list_backups(folder)
        self.assertEqual(len(backups), 4)

        # The newest copy has everyone
        with closing(sqlite3.connect(backups[-1])) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM people").fetchone()[0], 6)

        self.assertFalse([name for name in os.listdir(folder) if name.endswith(".part")])

    def test_artist_places(self):

        self.db.set_artist_place("a", "GB", "city")
        self.assertFalse(self.db.has_city_names("city", "GB"))
        self.db.set_city_names("city", "GB", {"ca": "Londres"})
        self.assertTrue(self.db.has_city_names("city", "GB"))

        # Another one of the same city already has its name, but not if they are said to be from another country
        self.db.set_artist_place("b", "GB", "city")
        self.db.set_artist_place("c", "DE", "city")
        self.db.set_artist_place("d", "ES")
        self.assertEqual(self.db.get_artist_places(), {
            "a": ("GB", {"ca": "Londres"}, None), "b": ("GB", {"ca": "Londres"}, None), "c": ("DE", {}, None),
            "d": ("ES", {}, None)})

    def test_artist_regions(self):
        """What a site says never changes what you say, nor forgets a region that was known."""

        self.db.set_artist_place("a", "ES", None, ("ES-B", "ES-CT"))
        self.db.set_artist_territory("a", "PPCC")
        self.db.set_artist_place("a", "ES")
        self.db.set_artist_place("b", "ES", None, ())
        self.assertEqual(self.db.get_artist_places(), {"a": ("ES", {}, ("ES-B", "ES-CT")), "b": ("ES", {}, ())})
        self.assertEqual(self.db.get_artist_territories(), {"a": "PPCC"})

        # Now they are said to be from another country
        self.db.set_artist_place("a", "FR")
        self.assertEqual(self.db.get_artist_places()["a"], ("FR", {}, None))
        self.db.set_artist_territory("a", None)
        self.assertEqual(self.db.get_artist_territories(), {})

    def test_restore(self):

        folder = os.path.join(self.temp_path, "Còpies")
        self.db.follow("laia_m")
        backup_path = self.db.backup(folder)

        self.db.unfollow("laia_m")
        self.db.follow("anna")
        self.db.restore(backup_path)

        self.assertEqual(self.db.get_following(), ["laia_m"])

    def test_restore_refuses_other_files(self):

        not_a_backup = os.path.join(self.temp_path, "other.db")

        with closing(sqlite3.connect(not_a_backup)) as connection:
            connection.execute("CREATE TABLE x (y)")
            connection.commit()

        with self.assertRaises(DatabaseError):
            self.db.restore(not_a_backup)

        text_file = os.path.join(self.temp_path, "notes.txt")

        with open(text_file, "w", encoding="utf-8") as handle:
            handle.write("hola" * 100)

        with self.assertRaises(DatabaseError):
            self.db.restore(text_file)


class RefusedUploadsTest(DatabaseTestCase):
    """The bell's notice of uploads denied lists the songs of that day."""

    def test_only_denied_no_share_in_the_window_in_order(self):

        now = int(time.time())
        self.db.add_transfer("up", "nigel", "@@a\\Album\\01 Teardrop.flac", "denied", reason="no_share",
                             finished_at=now)
        self.db.add_transfer("up", "nigel", "@@a\\Album\\02 Angel.flac", "denied", reason="no_share",
                             finished_at=now + 1)
        self.db.add_transfer("up", "nigel", "@@a\\Album\\03 Locked.flac", "denied", reason="locked",
                             finished_at=now)
        self.db.add_transfer("up", "nigel", "@@a\\Album\\04 Old.flac", "denied", reason="no_share",
                             finished_at=now - 2 * DAY)
        self.db.add_transfer("up", "other", "@@a\\Album\\05 Else.flac", "denied", reason="no_share",
                             finished_at=now)
        self.db.add_transfer("up", "nigel", "@@a\\Album\\06 Done.flac", "done", finished_at=now)

        self.assertEqual(self.db.get_refused_uploads("nigel", now - DAY, now + DAY),
                         ["@@a\\Album\\01 Teardrop.flac", "@@a\\Album\\02 Angel.flac"])
        self.assertEqual(self.db.get_refused_uploads("nobody", now - DAY, now + DAY), [])


class CountriesTest(DatabaseTestCase):
    """The country of each person is kept, so the Statistics know it after a restart."""

    def test_keeps_last_country(self):

        self.db.set_user_country("nigel", "GB")
        self.db.set_user_country("nigel", "IE")
        self.db.set_user_country("anna", "ES")
        self.assertEqual(self.db.get_user_countries(), {"nigel": "IE", "anna": "ES"})

    def test_download_dates(self):

        for direction, result, local_path, finished_at in (
            ("down", "done", "/m/a.flac", 10), ("down", "done", "/m/a.flac", 30), ("down", "failed", "/m/b.flac", 20),
            ("up", "done", "/m/c.flac", 20), ("down", "done", None, 20)
        ):
            self.db.add_transfer(direction, "u", "v", result, local_path=local_path, finished_at=finished_at)

        self.assertEqual(self.db.get_download_dates(), {"/m/a.flac": 30})

    def test_history_users_without_country(self):

        self.db.add_transfer("up", "nigel", "@@a\\1.flac", "done", finished_at=100)
        self.db.add_transfer("up", "anna", "@@a\\2.flac", "done", finished_at=300)
        self.db.add_transfer("down", "laia", "@@b\\3.flac", "done", finished_at=200)
        self.db.add_transfer("up", "denied_only", "@@a\\4.flac", "denied", finished_at=400)
        self.db.set_user_country("nigel", "GB")

        self.assertEqual(self.db.get_history_users_without_country(), ["anna", "laia"])
        self.assertEqual(self.db.get_history_users_without_country(limit=1), ["anna"])


class FileTagsTest(DatabaseTestCase):
    """What the tags say is kept: the file can be moved or deleted later."""

    def test_keeps_tags(self):

        self.assertEqual(self.db.get_file_tags(), {})
        self.assertIsNone(self.db.get_tags_modified_at("/m/1.flac"))

        self.db.set_file_tags({
            "/m/1.flac": (FileTags("Dub", "A", "X", "A", 1976), 100),
            "/m/2.flac": (FileTags(), 100)
        })
        self.db.set_file_tags({"/m/1.flac": (FileTags("Dub", "B", "X", None, 1977), 200)})

        self.assertEqual(self.db.get_file_tags(), {
            "/m/1.flac": (FileTags("Dub", "B", "X", None, 1977), 200), "/m/2.flac": (FileTags(), 100)})
        self.assertEqual(self.db.get_tags_modified_at("/m/1.flac"), 200)

    def test_first_transfer_time(self):

        self.assertIsNone(self.db.get_first_transfer_time())
        self.db.add_transfer("up", "nigel", "@@a\\1.flac", "denied", finished_at=300)
        self.db.add_transfer("down", "anna", "@@a\\2.flac", "done", finished_at=200)
        self.assertEqual(self.db.get_first_transfer_time(), 200)
