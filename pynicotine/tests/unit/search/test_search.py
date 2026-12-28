# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-FileCopyrightText: 2021-2026 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import shutil

from collections import UserDict
from unittest import TestCase
from unittest.mock import patch

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.search import ResultFilterMode, ResultFilters, SearchMode
from pynicotine.shares import PermissionLevel
from pynicotine.slskmessages import UserStatus, increment_token

CURRENT_FOLDER_PATH = os.path.dirname(os.path.realpath(__file__))
DATA_FOLDER_PATH = os.path.join(CURRENT_FOLDER_PATH, "temp_data")
WISHLIST_BASENAME = "wishlist.json"
WISHLIST_FILE_PATH = os.path.join(CURRENT_FOLDER_PATH, WISHLIST_BASENAME)
SAVED_WISHLIST_FILE_PATH = os.path.join(DATA_FOLDER_PATH, WISHLIST_BASENAME)
SEARCH_TEXT = '70 - * Gwen "test" "" -mp3 "what\'s up" don\'t -nothanks a:::b;c+d +++---}[ *ello [[ @@ auto -No yes'
SEARCH_MODE = SearchMode.GLOBAL


class SearchTest(TestCase):

    # pylint: disable=protected-access

    def setUp(self):

        config.set_data_folder(DATA_FOLDER_PATH)
        config.set_config_file(os.path.join(DATA_FOLDER_PATH, "temp_config"))

        if not os.path.exists(DATA_FOLDER_PATH):
            os.makedirs(DATA_FOLDER_PATH)

        shutil.copy(WISHLIST_FILE_PATH, os.path.join(DATA_FOLDER_PATH, WISHLIST_BASENAME))

        core.init_components(enabled_components={"pluginhandler", "search", "shares", "users"})
        core.start()

    def tearDown(self):
        core.quit()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(DATA_FOLDER_PATH)

    def test_do_search(self):
        """Test the do_search function, including the outgoing search term and
        search history."""

        old_token = core.search._token
        core.search.do_search(SEARCH_TEXT, SEARCH_MODE)
        search = core.search.searches[core.search._token]

        self.assertEqual(core.search._token, old_token + 1)
        self.assertEqual(search.term, SEARCH_TEXT)
        self.assertEqual(
            search.term_sanitized, '70 Gwen "test" -mp3 "what\'s up" don t -nothanks a b c d *ello auto -No yes'
        )
        self.assertEqual(
            search.term_transmitted, '70 Gwen test -mp3 what s up don t -nothanks a b c d *ello auto -No yes'
        )
        self.assertEqual(config.sections["searches"]["history"][0], search.term)
        self.assertIn("ello", search.included_words)
        self.assertIn("gwen", search.included_words)
        self.assertIn("what's up", search.included_words)
        self.assertIn("don", search.included_words)
        self.assertIn("t", search.included_words)
        self.assertIn("no", search.excluded_words)
        self.assertIn("mp3", search.excluded_words)

    def test_language_quotes(self):
        """The help writes "exact phrase" with the quotes of each language; they work as straight quotes."""

        for text in ("«kind of blue» -live", "„kind of blue“ -live", "“kind of blue” -live"):
            core.search.do_search(text, SEARCH_MODE)
            search = core.search.searches[core.search._token]

            self.assertIn("kind of blue", search.included_words)
            self.assertIn("live", search.excluded_words)

    def test_help_examples(self):
        """The examples of How to Search, in Help: what others answer to each one, and what we show of it."""

        paths = ("stereolab\\dots and loops\\brakhage", "stereolab\\loops and dots", "stereolab\\dots and loops live",
                 "broadcast\\tender buttons", "broadcast\\buttons tender")
        word_index = {}

        for index, path in enumerate(paths):
            for word in set(path.replace("\\", " ").split()):
                word_index.setdefault(word, []).append(index)

        def search(text):
            core.search.do_search(text, SEARCH_MODE)
            search = core.search.searches[core.search._token]
            words = search.term_transmitted.lower().split()
            excluded_words = {word[1:] for word in words if word.startswith("-")}
            partial_words = {word[1:] for word in words if word.startswith("*")}
            answered = core.search._create_search_result_list(
                {word for word in words if word[0] not in "-*"}, excluded_words, partial_words, 100, word_index)
            return {index for index in answered or () if all(word in paths[index] for word in search.included_words)
                    and not any(word in paths[index] for word in search.excluded_words)}

        self.assertEqual(search("stereolab dots"), {0, 1, 2})
        self.assertEqual(search('"dots and loops"'), {0, 2})
        self.assertEqual(search("stereolab -live"), {0, 1})
        self.assertEqual(search("*lab dots"), {0, 1, 2})
        self.assertEqual(search('"tender buttons" -live'), {3})

        # Only the end of a word: nobody answers, so Help asks for a whole word beside it
        self.assertEqual(search("*lab"), set())

    def test_search_with_and_without_accents(self):
        """What is typed with accents also goes out without them. Wishes and the searches of the program, only once."""

        sent = []

        def search(text, mode=SearchMode.GLOBAL, **kwargs):
            sent.clear()
            core.search.do_search(text, mode, **kwargs)
            return core.search.searches[core.search._token]

        def get_terms():
            return [msg.search_term for msg in sent if hasattr(msg, "search_term")]

        core.users.login_status = UserStatus.ONLINE

        with patch.object(type(core), "send_message_to_server", lambda _core, msg: sent.append(msg)):
            request = search("Sigur Rós -Sæglópur")
            self.assertEqual(get_terms(), ["Sigur Rós -Sæglópur", "Sigur Ros -Sæglopur"])
            self.assertEqual({msg.token for msg in sent}, {request.token})
            self.assertTrue(request.matches_path("Music\\Sigur Rós\\Takk.mp3"))
            self.assertTrue(request.matches_path("Music\\Sigur Ros\\Takk.mp3"))
            # As a Mac writes it, with the accent apart
            self.assertTrue(request.matches_path("Music\\Sigur Ro\u0301s\\Takk.mp3"))
            self.assertFalse(request.matches_path("Music\\Sigur\\Takk.mp3"))
            self.assertFalse(request.matches_path("Music\\Sigur Ros\\Sæglopur.mp3"))

            search("Björk", SearchMode.ROOMS, room="Jazz")
            self.assertEqual(get_terms(), ["Björk", "Bjork"])
            search("Björk", SearchMode.USER, users=["someone"])
            self.assertEqual(get_terms(), ["Björk", "Bjork"])

            # Nothing to take off: no accent, only in what is excluded, or a letter of another alphabet
            for text in ("Sigur Ros", "sigur -rós", "Чайковский", "がんばれ", "한국"):
                request = search(text)
                self.assertEqual(get_terms(), [text])

            self.assertFalse(request.matches_path("Music\\Sigur Ros\\Takk.mp3"))

            sent.clear()
            core.search.do_hidden_search("Sigur Rós")
            self.assertEqual(get_terms(), ["Sigur Rós"])

            sent.clear()
            core.search.add_wish("Sigur Rós Takk")
            core.search.search_wish_now(core.search.wishlist["Sigur Rós Takk"])
            self.assertEqual(set(get_terms()), {"Sigur Rós Takk"})
            core.search.remove_wish("Sigur Rós Takk")

    def test_repeated_search(self):
        """The same words in the same place are the same search; anything else is a new one."""

        def search(*args, **kwargs):
            core.search.do_search(*args, **kwargs)
            return len(core.search.searches)

        num_wishes = len(core.search.searches)

        self.assertEqual(search("kind of blue", SearchMode.GLOBAL), num_wishes + 1)
        token = core.search._token

        self.assertEqual(search(" Kind of Blue ", SearchMode.GLOBAL), num_wishes + 1)
        self.assertEqual(core.search._token, token)
        self.assertEqual(config.sections["searches"]["history"][0], "kind of blue")

        self.assertEqual(search("kind of blue -live", SearchMode.GLOBAL), num_wishes + 2)
        self.assertEqual(search("kind of blue", SearchMode.BUDDIES), num_wishes + 3)
        self.assertEqual(search("kind of blue", SearchMode.USER, users=["one"]), num_wishes + 4)
        self.assertEqual(search("kind of blue", SearchMode.USER, users=["two"]), num_wishes + 5)
        self.assertEqual(search("kind of blue", SearchMode.USER, users=["one"]), num_wishes + 5)

        core.search.remove_search(token)
        self.assertEqual(search("kind of blue", SearchMode.GLOBAL), num_wishes + 5)
        self.assertNotIn(token, core.search.searches)

    def test_hidden_search(self):
        """A Discover search adds no history and is gone once removed."""

        from pynicotine.slskmessages import UserStatus  # pylint: disable=import-outside-toplevel

        core.users.login_status = UserStatus.OFFLINE
        self.assertIsNone(core.search.do_hidden_search("Boards of Canada"))

        core.users.login_status = UserStatus.ONLINE
        history = list(config.sections["searches"]["history"])
        token = core.search.do_hidden_search("Boards of Canada")

        self.assertIn(token, core.search.searches)
        self.assertIn(token, core.search._hidden_tokens)
        self.assertEqual(config.sections["searches"]["history"], history)

        core.search.remove_hidden_search(token)
        self.assertNotIn(token, core.search.searches)
        self.assertNotIn(token, core.search._hidden_tokens)
        core.users.login_status = UserStatus.OFFLINE

    def test_search_token_increment(self):
        """Test that search token increments work properly."""

        old_token = core.search._token

        core.search._token = increment_token(core.search._token)
        self.assertEqual(old_token, core.search._token - 1)

    def test_load_wishlist(self):
        """Test loading a wishlist.json file."""

        wishlist = list(core.search.wishlist.values())
        self.assertEqual(len(wishlist), 2)

        wish = wishlist[1]

        self.assertEqual(wish.term, f"{SEARCH_TEXT}1")
        self.assertTrue(wish.auto_search)
        self.assertEqual(wish.filter_mode, ResultFilterMode.CUSTOM)
        self.assertEqual(wish.time_added, 1768072220)
        self.assertEqual(
            wish.custom_filters,
            ResultFilters(
                filter_in="song title",
                filter_out="remix",
                size="4MB",
                bitrate="320",
                slot_available=True,
                country="US",
                file_type="mp3",
                length="4:00",
                is_public=False
            )
        )
        self.assertEqual(wish.ignored_users, set())

        wish = wishlist[0]

        self.assertEqual(wish.term, SEARCH_TEXT)
        self.assertTrue(wish.auto_search)
        self.assertEqual(wish.filter_mode, ResultFilterMode.NONE)
        self.assertEqual(wish.time_added, 1768072220)
        self.assertEqual(wish.custom_filters, None)
        self.assertEqual(wish.ignored_users, {"user1", "user2", "user3"})

    def test_save_wishlist(self):
        """Verify that wishlist terms are written back to the wishlist.json file and config."""

        old_wishlist = core.search._load_wishlist_file(WISHLIST_FILE_PATH)
        core.search._save_wishlist()
        saved_wishlist = core.search._load_wishlist_file(SAVED_WISHLIST_FILE_PATH)

        self.assertEqual(old_wishlist, saved_wishlist)
        self.assertEqual(config.sections["server"]["autosearch"][1], SEARCH_TEXT)
        self.assertEqual(config.sections["server"]["autosearch"][0], f"{SEARCH_TEXT}1")

    def test_load_public_filter(self):
        """The filter of files without a lock is saved as true or false, and comes back."""

        filters = ResultFilters(is_public=True)
        self.assertEqual(core.search._load_wishlist_filters(filters.serialize()), filters)

    def test_wishlist_add(self):
        """Test that items are added to the wishlist properly."""

        core.search.wishlist.clear()
        old_token = core.search._token

        # First item

        core.search.add_wish(SEARCH_TEXT)
        core.search._save_wishlist()
        search = core.search.searches[core.search._token]
        wish = core.search.wishlist[SEARCH_TEXT]

        self.assertEqual(search, wish)
        self.assertEqual(config.sections["server"]["autosearch"][0], SEARCH_TEXT)
        self.assertEqual(core.search._token, old_token + 1)
        self.assertEqual(search.token, core.search._token)
        self.assertEqual(search.term, SEARCH_TEXT)
        self.assertEqual(search.mode, "wishlist")
        self.assertTrue(search.is_ignored)
        self.assertTrue(search.auto_search)
        self.assertEqual(search.filter_mode, ResultFilterMode.NONE)
        self.assertIsInstance(search.time_added, int)
        self.assertEqual(search.custom_filters, None)
        self.assertEqual(search.ignored_users, set())

        # Second item

        new_item = f"{SEARCH_TEXT}1"
        core.search.add_wish(new_item)
        core.search.set_custom_filters(
            new_item,
            filter_in="song title",
            filter_out="remix",
            size="4MB",
            bitrate="320",
            slot_available=True,
            country="US",
            file_type="mp3",
            length="4:00",
            is_public=False
        )
        core.search._save_wishlist()

        search = core.search.searches[core.search._token]
        wish = core.search.wishlist[new_item]

        self.assertEqual(search, wish)
        self.assertEqual(config.sections["server"]["autosearch"][1], SEARCH_TEXT)
        self.assertEqual(config.sections["server"]["autosearch"][0], new_item)
        self.assertEqual(search.term, new_item)
        self.assertEqual(search.mode, "wishlist")
        self.assertTrue(search.is_ignored)
        self.assertEqual(search.term, new_item)
        self.assertTrue(search.auto_search)
        self.assertEqual(search.filter_mode, ResultFilterMode.CUSTOM)
        self.assertIsInstance(search.time_added, int)
        self.assertEqual(
            search.custom_filters,
            ResultFilters(
                filter_in="song title",
                filter_out="remix",
                size="4MB",
                bitrate="320",
                slot_available=True,
                country="US",
                file_type="mp3",
                length="4:00",
                is_public=False
            )
        )
        self.assertEqual(search.ignored_users, set())

    def test_create_search_result_list(self):
        """Test creating search result lists from the word index."""

        max_results = 1500
        word_index = {
            "iso": [34, 35, 36, 37, 38],
            "lts": [63, 68, 73],
            "system": [37, 38],
            "linux": [35, 36]
        }

        included_words = {"iso"}
        excluded_words = {"linux", "game"}
        partial_words = {"stem"}

        results = core.search._create_search_result_list(
            included_words, excluded_words, partial_words, max_results, word_index)
        self.assertEqual(results, {37, 38})

        included_words = {"lts", "iso"}
        excluded_words = {"linux", "game", "music", "cd"}
        partial_words = set()

        results = core.search._create_search_result_list(
            included_words, excluded_words, partial_words, max_results, word_index)
        self.assertIsNone(results)

        included_words = {"iso"}
        excluded_words = {"system"}
        partial_words = {"ibberish"}

        results = core.search._create_search_result_list(
            included_words, excluded_words, partial_words, max_results, word_index)
        self.assertIsNone(results)

    def test_exclude_server_phrases(self):
        """Verify that results containing excluded phrases are not included."""

        core.search.excluded_phrases = ["linux distro", "netbsd"]
        results = {0, 1, 2, 3, 4, 5}
        public_share_db = core.shares.share_dbs["public_files"] = UserDict({
            "real\\isos\\freebsd.iso": ["virtual\\isos\\freebsd.iso", 1000, None, None],
            "real\\isos\\linux.iso": ["virtual\\isos\\linux.iso", 2000, None, None],
            "real\\isos\\linux distro.iso": ["virtual\\isos\\linux distro.iso", 3000, None, None],
            "real\\isos\\Linux Distro.iso": ["virtual\\isos\\Linux Distro.iso", 4000, None, None],
            "real\\isos\\NetBSD.iso": ["virtual\\isos\\NetBSD.iso", 5000, None, None],
            "real\\isos\\openbsd.iso": ["virtual\\isos\\openbsd.iso", 6000, None, None]
        })
        core.shares.share_dbs["buddy_files"] = core.shares.share_dbs["trusted_files"] = UserDict()
        core.shares.file_path_index = list(public_share_db)

        for share_db in core.shares.share_dbs.values():
            share_db.close = lambda: None

        num_results, fileinfos, private_fileinfos = core.search._create_file_info_list(
            results, max_results=100, permission_level=PermissionLevel.PUBLIC
        )
        self.assertEqual(num_results, 3)
        self.assertEqual(fileinfos, [
            ["virtual\\isos\\freebsd.iso", 1000, None, None],
            ["virtual\\isos\\linux.iso", 2000, None, None],
            ["virtual\\isos\\openbsd.iso", 6000, None, None]
        ])
        self.assertEqual(private_fileinfos, [])
