# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-FileCopyrightText: 2020-2026 Nicotine+ Contributors
# SPDX-FileCopyrightText: 2016-2017 Michael Labouebe <gfarmerfr@free.fr>
# SPDX-FileCopyrightText: 2016-2018 Mutnick <mutnick@techie.com>
# SPDX-FileCopyrightText: 2008-2011 quinox <quinox@users.sf.net>
# SPDX-FileCopyrightText: 2009 hedonist <ak@sensi.org>
# SPDX-FileCopyrightText: 2007 gallows <g4ll0ws@gmail.com>
# SPDX-FileCopyrightText: 2006-2009 daelstorm <daelstorm@gmail.com>
# SPDX-FileCopyrightText: 2003-2004 Hyriand <hyriand@thegraveyard.org>
# SPDX-FileCopyrightText: 2001-2003 Alexander Kanavin
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import annotations

import os
import sys

from collections import defaultdict

from pynicotine.events import events
from pynicotine.i18n import get_offered_language
from pynicotine.i18n import get_system_language
from pynicotine.i18n import match_offered_language
from pynicotine.i18n import apply_translations
from pynicotine.utils import (
    encode_path,
    load_file,
    write_file_and_backup
)

OLD_NAME = "Souldigger"  # The program's earlier name, kept only to bring its data folder over


class Config:
    """This class holds configuration information and provides the
    following methods:

    need_config() - returns true if configuration information is incomplete
    read_config() - reads configuration information from file
    write_configuration - writes configuration information to file

    The actual configuration information is stored as a two-level dictionary.
    First-level keys are config sections, second-level keys are config
    parameters.
    """

    __slots__ = ("config_file_path", "data_folder_path", "config_loaded", "sections",
                 "defaults", "removed_options", "_parser")

    def __init__(self):

        config_folder_path, data_folder_path = self.get_user_folders()
        self.set_config_file(os.path.join(config_folder_path, "config"))
        self.set_data_folder(data_folder_path)

        self.config_loaded = False
        self.sections = defaultdict(dict)
        self.defaults = {}
        self.removed_options: dict[str, tuple[str, ...]] = {}
        self._parser = None

    @staticmethod
    def move_old_folder(old_folder_path: str, new_folder_path: str) -> bool:
        """The program used to be called Souldigger. The first time Digsikah opens, the old data folder is renamed so
        that nothing is lost (settings, database, logs). If the new folder already exists, or the old one can't be
        moved (open in another program, for example), nothing is touched."""

        try:
            if not os.path.isdir(old_folder_path) or os.path.exists(new_folder_path):
                return False

            os.rename(old_folder_path, new_folder_path)

        except OSError:
            return False

        # A path saved in full (a folder you chose inside the old one) points to the new one
        for file_path in (os.path.join(new_folder_path, "config"), os.path.join(new_folder_path, "config", "config")):
            try:
                if not os.path.isfile(file_path):
                    continue

                with open(file_path, "rb") as file_handle:
                    content = file_handle.read()

                updated = content.replace(os.fsencode(old_folder_path), os.fsencode(new_folder_path))

                if updated != content:
                    with open(file_path, "wb") as file_handle:
                        file_handle.write(updated)

            except OSError:
                pass

        return True

    @staticmethod
    def get_user_folders() -> tuple[str, str]:
        """Returns a tuple:

        - the config folder
        - the data folder
        """

        is_frozen = getattr(sys, "frozen", False)
        root_folder_path = os.path.dirname(sys.executable if is_frozen else sys.argv[0])
        portable_folder_path = os.path.join(root_folder_path, "portable")

        if os.path.isdir(portable_folder_path):
            data_folder_path = os.path.join(portable_folder_path, "data")
            config_folder_path = os.path.join(data_folder_path, "config")
            return config_folder_path, data_folder_path

        home = os.path.expanduser("~")

        if sys.platform == "win32":
            appdata_folder_path = os.environ.get("APPDATA", os.path.join(home, "AppData", "Roaming"))
            # Digsikah keeps its own folder, separate from Nicotine+'s. Data from Nicotine+ is brought in with Bring
            # Your Data
            data_folder_path = os.path.join(os.path.normpath(appdata_folder_path), "Digsikah")
            Config.move_old_folder(os.path.join(os.path.normpath(appdata_folder_path), OLD_NAME), data_folder_path)
            config_folder_path = os.path.join(data_folder_path, "config")
            return config_folder_path, data_folder_path

        def xdg_path(xdg: str, default: str) -> str:
            path = os.environ.get(xdg)
            path = path.split(":")[0] if path else default
            new_path = os.path.join(path, "digsikah")

            Config.move_old_folder(os.path.join(path, OLD_NAME.lower()), new_path)
            return new_path

        config_folder_path = xdg_path("XDG_CONFIG_HOME", os.path.join(home, ".config"))
        data_folder_path = xdg_path("XDG_DATA_HOME", os.path.join(home, ".local", "share"))

        return config_folder_path, data_folder_path

    def set_config_file(self, file_path: str) -> None:
        self.config_file_path = os.path.abspath(file_path)

    def set_data_folder(self, folder_path: str) -> None:
        self.data_folder_path = os.environ["NICOTINE_DATA_HOME"] = os.path.abspath(folder_path)

    def create_config_folder(self) -> bool:
        """Create the folder for storing the config file in, if the folder
        doesn't exist."""

        folder_path = os.path.dirname(self.config_file_path)

        if not folder_path:
            # Only file name specified, use current folder
            return True

        folder_path_encoded = encode_path(folder_path)

        try:
            if not os.path.isdir(folder_path_encoded):
                os.makedirs(folder_path_encoded)

        except OSError as error:
            from pynicotine.logfacility import log

            log.add(_("Cannot create folder %(path)s: %(error)s"),
                    {"path": folder_path, "error": error})
            return False

        return True

    def create_data_folder(self) -> None:
        """Create the folder for storing data in (shared files etc.), if the
        folder doesn't exist."""

        data_folder_path_encoded = encode_path(self.data_folder_path)

        try:
            if not os.path.isdir(data_folder_path_encoded):
                os.makedirs(data_folder_path_encoded)

        except OSError as error:
            from pynicotine.logfacility import log

            log.add(_("Cannot create folder %(path)s: %(error)s"),
                    {"path": self.data_folder_path, "error": error})

    def load_config(self, isolated_mode: bool = False) -> None:

        if self.config_loaded:
            return

        # Opened again in the same process (the tests do), nothing stays from the one before
        self.sections.clear()

        from configparser import ConfigParser

        data_home_env = "${NICOTINE_DATA_HOME}"
        log_folder_path = os.path.join(data_home_env, "logs")

        # Music goes outside the data folder, so that deleting your data never touches it. The portable version keeps
        # everything in its own folder.
        is_portable = os.path.basename(os.path.dirname(self.data_folder_path or "")) == "portable"

        if is_portable or isolated_mode:
            download_folder_path = os.path.join(data_home_env, "downloads")
            received_folder_path = os.path.join(data_home_env, "received")
        else:
            download_folder_path = os.path.join(os.path.expanduser("~"), "Downloads", "Digsikah")
            received_folder_path = os.path.join(download_folder_path, "Received")

        # Resume/retry (6) action in isolated_mode mode, open in file manager (2) action otherwise
        transfer_double_click_action = 6 if isolated_mode else 2

        self._parser = ConfigParser(
            strict=False, interpolation=None, delimiters=("=",),
            comment_prefixes=None
        )
        self.defaults = {
            "server": {
                "server": ("server.slsknet.org", 2242),
                "login": "",
                "passw": "",
                "interface": "",
                "autosearch": [],
                "autoreply": "",
                "portrange": (2234, 2234),
                "upnp": True,
                "auto_connect_startup": True,
                "userlist": [],
                "banlist": [],
                "ignorelist": [],
                "ipignorelist": {},
                "ipblocklist": {},
                "autojoin": [],
                "autoaway": 15,
                "away": False,
                "private_chatrooms": False
            },
            "transfers": {
                # Empty means a hidden ".incomplete" folder inside the download folder: same disk, so a finished file is
                # only moved, never copied across disks
                "incompletedir": "",
                "downloaddir": download_folder_path,
                "uploaddir": received_folder_path,
                "usernamesubfolders": False,
                "shared": [],
                "buddyshared": [],
                "trustedshared": [],
                "locked_paths": {},
                "sd_joined_shares": [],  # Shared folders that are now shown inside another one, as they were called
                "sd_share_downloads": True,  # Share what you download
                "sd_share_downloads_done": False,
                "sd_length_column_shown": False,  # Only read when migrating
                "sd_room_flags_shown": False,  # Only read when migrating
                "sd_check_files": True,  # Check files when they finish
                "sd_stuck_queue_hours": 6,  # Warn when the queue doesn't move; 0 = never
                "sd_download_layout": "origin",  # "origin" (as in SoulseekQt), "flat" or "user"
                "sd_large_folder_files": 1000,  # Ask before downloading more; 0 = never ask
                "share_filters": [
                    ".*",
                    ".*\\",
                    "@eaDir\\",
                    "#recycle\\",
                    "#snapshot\\",
                    "desktop.ini",
                    "Thumbs.db"
                ],
                "uploadbandwidth": 50,
                "use_upload_speed_limit": "unlimited",
                "uploadlimit": 1000,
                "uploadlimitalt": 100,
                "use_download_speed_limit": "unlimited",
                "downloadlimit": 1000,
                "downloadlimitalt": 100,
                "preferfriends": False,
                "useupslots": True,
                "uploadslots": 3,
                "afterfinish": "",
                "afterfolder": "",
                "fifoqueue": False,
                "usecustomban": False,
                "limitby": True,
                "customban": "Banned, don't bother retrying",
                "usecustomgeoblock": False,
                "customgeoblock": "Sorry, your country is blocked",
                "queuelimit": 1024,
                "filelimit": 100,
                "reveal_buddy_shares": False,
                "reveal_trusted_shares": False,
                "friendsnolimits": False,
                "groupdownloads": "folder_grouping",
                "groupuploads": "folder_grouping",
                "geoblock": False,
                "geoblockcc": [""],
                "remotedownloads": False,
                "uploadallowed": 3,
                "autoclear_downloads": False,
                "autoclear_uploads": False,
                "rescanonstartup": True,
                "rescan_shares_daily": True,
                "rescan_shares_hour": 0,
                "enablefilters": False,
                "downloadfilters": [
                    ["*.DS_Store", 1],
                    ["*.exe", 1],
                    ["*.msi", 1],
                    ["desktop.ini", 1],
                    ["Thumbs.db", 1]
                ],
                "download_doubleclick": transfer_double_click_action,
                "upload_doubleclick": transfer_double_click_action,
                "expand_downloads": "all",
                "expand_uploads": "all"
            },
            "userbrowse": {
                "expand_folders": True,
                "sd_recent": [],  # [[username, timestamp], ...] for Browse with no list open
            },
            "userinfo": {
                "descr": "''",
                "pic": "",
                "pic_source": "",  # The file you chose; "pic" is the copy others get
                "pic_crop": [],  # [zoom, centre x, centre y] (0-1) of the last crop
                "picture_visible": True
            },
            "souldigger": {
                "window_size_set": False,
                "profile_rules": [],
                "profile_sections": [],
                "profile_rules_visible": "everyone",
                "profile_sections_visible": "everyone",
                "profile_wishes_visible": "nobody",
                "profile_recommended": [],
                "profile_recommended_visible": "everyone",
                "profile_city": "",
                "profile_city_visible": "everyone",
                "profile_default_line": True,
                "transfers_single_file_row": False,  # A song alone gets its own row; off, as in Soulseek
                "taskbar_flash": "mentions",
                "muted_rooms": [],
                "pinned_chats": [],
                "pinned_rooms": [],  # Shown above the list of rooms and joined at startup
                "chat_auto_archive_days": 30,  # 0 = never
                "chat_side": "chatrooms",
                "last_chat": "",
                "room_hint_seen": False,
                "wish_rejected": {},  # Wish: [[user, path, size], …] of what it downloaded and wasn't it
                "seen_tips": [],  # Teaching tips already closed
                "separate_strangers": True,
                "room_spam_filter": True,
                "chat_requests": [],
                "unread_chats": {},  # username: how many messages you haven't seen, for the next time the program opens
                "no_reply_chats": {},  # username: when they wrote what you said needs no answer
                "room_joins": "followed",
                "myshares_tree": "folded",
                "collection_health_hidden": "",  # The counts when the card was closed with its close button
                "myshares_expanded": [],
                "tab_order": ["transfers", "social", "search", "myshares", "collection"],
                "collection_tab": True,  # Hidden, "Your collection" is still opened from your profile
                "backup_weekly": True,
                "backup_folder": "",
                "backup_keep": 4,
                "database_made": False,  # There is a database: if one day it isn't there, it was lost
                "requests_accept_groups": True,
                "requests_accept_downloaded": False,
                "last_grant_duration": "week",
                "watch_interval": 120,
                "public_interest": False,  # No longer offered; only read to take the interest away at login
                # The cards of Statistics, in the order chosen by dragging them; empty, the original one
                "stats_board_order": [],
                "stats_board_hidden": [],
                "stats_downloads_order": [],  # those of downloads, that are placed in another way
                "stats_downloads_hidden": ["new_artists"],
                "stats_downloads_map_shown": False,  # once, for who had it hidden from the start
                # Artists already added to Likes automatically (normalized); only read when migrating
                "likes_seeded": [],
                "likes_auto": [],  # Likes that came automatically from your shares (they follow them)
                "likes_removed": [],  # Artists you removed from your likes: they don't come back automatically
                "likes_auto_migrated": False,
                "start_page": "transfers",  # Digsikah: the screen at start (a top tab group, or "last")
                "nicotine_room_removed": False,
                "discover_recent": [],  # Artists searched in the last rounds of Discover (they wait)
                "albums_lossless_only": False,  # The Lossless chip over someone's albums
                "discover_countries": [],  # The countries picked on Discover's Country chip
                "likes_names": {},  # "Parov Stelar" for "parov stelar": the server keeps likes in lower case
                "room_history": {},  # Room name: [last time you were there, last user, last message]
                "search_home_side_wishes": True,  # Your wishes, shown beside the start of Search
                "wish_ideas_searches": [],  # [term, reason, time] of searches that found nothing you can download
                "follow_notices": True,  # Tell other Digsikah users that you follow them
                "follow_news": True,  # Once a day, the new folders of the people you follow
                "users_news_folded": False,  # The news block at the top of Users, folded
                "sound_pack": "",  # "windows", "retro" or "none"; empty: taken from the old Sounds switch
                "rename_enabled": False,  # Clean up the names of what you download
                "rename_folder_pattern": "{artist}\\{year} - {album}",
                "rename_file_pattern": "{track} - {title}",
                "tags_clean": False,
                "covers_enabled": False,
                "covers_embed": False,
                "collection_grouping": "years",  # "Your collection": "years", "genres", "recent" or "played"
                # Regions shown instead of the state an artist is from ("ES-CT"), or sets of them; chosen by you, never
                # by Digsikah
                "artist_territories": [],
                "artist_pictures": False,  # On its own, a picture for each artist that comes
                "collection_artists": "name",  # And its artists: "name", "genres" or "recent"
                "collection_genre_list": "families",  # All its genres: by "families" or by "name"
                "collection_artist_view": "covers",  # The albums of an artist: "covers", or "songs" (all, with theirs)
                "collection_artist_newest": False,  # And the newest one first
                "collection_covers": "large",  # Its covers: "large" or "small"
                "collection_list_orders": {},  # {id of a list: "newest", "artist", "title" or "year"}, if not yours
                "player_enabled": False,  # The small player, off by default
                "player_end": "stop",  # When a song ends: "stop" or "next" (the next one in the folder)
                "player_volume": 70,
                "player_transition": "pause",  # Between songs: "pause", "seamless" (no silence) or "fade"
                "player_shuffle": False,
                "player_similar": False,  # When an album or a list is over: go on with songs of yours of the same genre
                "player_equalizer": False,
                "player_equalizer_preset": "bass",  # One of sdequalizer.PRESETS, or "custom"
                "player_equalizer_gains": [],  # The custom ones: decibels of bass, mids, vocals and treble
                "player_waveform": True,  # In its window, the shape of the song in place of the bar of the position
                "save_plays": True,  # What you listen to in the player, only on this computer
                "player_on_top": False,  # Its window, over the ones of other programs
                "player_window_position": [],  # Where you left it: x and y, in pixels of the screen
                "player_time_left": False,  # The number on the right: the whole length or, clicked, the time left
                "start_menu_added": False,  # The portable version, by itself (sdstartmenu.py)
                # What Open file does with a song: "ask" the first time, "player" or "system"
                "player_open": "ask",
                "whats_new_enabled": True,
                "whats_new_seen": 0,
                "experimental": {},  # Features being tried, by id: on/off (see sdexperimental)
                "check_updates": True,  # Once a day, against Digsikah's GitHub releases
                "beta_updates": False,  # Only offered to people who already run a test version
                "notified_version": "",
                "last_import": "",  # "When|From what" of the last Bring Your Data
                "min_shared_files": 10,
                "own_minimum_grace_days": 30,
                "leecher_message": ("Hey, Soulseek works because we all share. Share at least %files% files "
                                    "and my music is yours. Cheers!"),
                "messaged_leechers": [],
                # The automatic messages of the lock, in English by default
                "lock_message": ("Hey! The files you tried to download are locked. I've received your access "
                                 "request and I'll tell you here if I unlock them for you. Cheers!"),
                "unlock_message": "Hey! I've unlocked «%item%» for you. Try downloading it again. Cheers!",
                "share_documents": True,  # False adds PERSONAL_DOCUMENTS to the share filters
                "heavy_downloaders": True,
                "heavy_downloaders_files": 50,
                "heavy_downloaders_action": "slow",
                "slow_upload_speed": 20,
                "queue_order": "levels",
                "groups_no_limits": False,
                "upload_slots_per_user": 2,
                "slowdown_schedule": False,
                "slowdown_schedule_from": "09:00",
                "slowdown_schedule_to": "18:00",
                "slowdown_fullscreen": False,
                "slowdown_battery": False,
                "slowdown_speed": 50  # The same for the three
            },
            "words": {
                "censored": [],
                "autoreplaced": {
                    "teh ": "the ",
                    "taht ": "that ",
                    "tihng": "thing",
                    "youre": "you're",
                    "jsut": "just",
                    "thier": "their",
                    "tihs": "this"
                },
                "keywords": [],
                "censorwords": False,
                "replacewords": False,
                "watch_keywords": False,
                "tab": True,
                "dropdown": False,
                "characters": 3,
                "roomnames": False,
                "buddies": True,
                "roomusers": True,
                "commands": True
            },
            "logging": {
                "debug": False,
                "debugmodes": [],
                "sd_error_log": True,  # The error log: kept 7 days, only here
                "debuglogsdir": os.path.join(log_folder_path, "debug"),
                "logcollapsed": True,
                "transferslogsdir": os.path.join(log_folder_path, "transfers"),
                "rooms_timestamp": "%X",
                "private_timestamp": "%x %X",
                "log_timestamp": "%x %X",
                "privatechat": True,
                "chatrooms": True,
                "transfers": False,
                "debug_file_output": False,
                "roomlogsdir": os.path.join(log_folder_path, "rooms"),
                "privatelogsdir": os.path.join(log_folder_path, "private"),
                "readroomlines": 200,
                "readprivatelines": 200,
                "private_chats": [],
                "rooms": []
            },
            "chatrooms": {
                "user_list_visible": True
            },
            "privatechat": {
                "store": True,
                "users": []
            },
            "columns": {
                "file_search": {},
                "download": {},
                "upload": {},
                "sd_download": {},
                "sd_upload": {},
                "sd_file_search": {},
                "user_browse": {},
                "sd_user_browse": {},
                "buddy_list": {},
                "chat_room": {}
            },
            "searches": {
                "expand_results": "all",
                "group_searches": "folder_grouping",
                "maxresults": 300,
                "enable_history": True,
                "history": [],
                "enablefilters": False,
                "filters_visible": False,
                "defilter": [],
                "sd_quick_filters": [],  # Save as Quick Filter
                "sd_mark_owned": True,  # "You have it" and "Better quality" in the results
                "sd_music_only": True,  # The Only music chip starts on
                "sd_group_same_album": True,  # The same album from several users in one row
                "sd_show_flags": False,  # The flag of the country before each user of the results
                "filtercc": [],
                "filterin": [],
                "filterout": [],
                "filtersize": [],
                "filterbr": [],
                "filtertype": [],
                "filterlength": [],
                "search_results": True,
                "max_displayed_results": 2500,
                "min_search_chars": 3,
                "private_search_results": True  # Search shows locked results with Request Access
            },
            "ui": {
                "language": "",  # The first time, the Windows language if offered, else English
                "dark_mode": False,
                "sd_accent": "turquesa",
                "sd_font_size": "normal",
                "sd_mica": False,  # Mica behind the main window (Windows 11 22H2 and later only), off by default
                "sd_animations": True,  # Off: no movement in Digsikah. Windows' own setting always wins when it's off
                "sd_overscroll": True,  # A page or a list gives way a little at its end. Never without animations
                "sd_theme": "system",  # Digsikah: light, dark or the same as Windows
                "sd_theme_button": True,  # Digsikah: the sun and moon button in the top bar
                "sd_chat_details": True,  # No longer read: the card is always shown. Kept so old configs load cleanly
                "header_bar": True,
                "icontheme": "",
                "chatme": "#908E8B",
                "chatremote": "",
                "chatlocal": "",
                "chatcommand": "#908E8B",
                "chathilite": "#5288CE",
                "urlcolor": "#5288CE",
                "useronline": "#16BB5C",
                "useraway": "#C9AE13",
                "useroffline": "#E04F5E",
                "usernamehotspots": True,
                "usernamestyle": "bold",
                "textbg": "",
                "search": "",
                "inputcolor": "",
                "spellcheck": True,
                "exitdialog": 1,
                "tab_default": "",
                "tab_hilite": "",
                "tab_changed": "",
                "tab_select_previous": True,
                "tabmain": "Top",
                "tabrooms": "Top",
                "tabprivate": "Top",
                "tabinfo": "Top",
                "tabbrowse": "Top",
                "tabsearch": "Top",
                "globalfont": "",
                "textviewfont": "",
                "chatfont": "",
                "tabclosers": True,
                "searchfont": "",
                "listfont": "",
                "browserfont": "",
                "transfersfont": "",
                "last_tab_id": "",
                "modes_visible": {
                    "search": True,
                    "downloads": True,
                    "uploads": True,
                    "userbrowse": True,
                    "userinfo": True,
                    "private": True,
                    "chatrooms": True,
                    "interests": True,
                    "myshares": True
                },
                "modes_order": [
                    "search",
                    "downloads",
                    "uploads",
                    "userbrowse",
                    "userinfo",
                    "private",
                    "userlist",
                    "chatrooms",
                    "interests",
                    "myshares"
                ],
                "buddylistinchatrooms": "tab",
                "trayicon": True,
                "startup_hidden": False,
                "filemanager": "",
                "speechenabled": False,                                              # TODO: remove in 3.4.0
                "speechprivate": "User %(user)s told you: %(message)s",              # TODO: remove in 3.4.0
                "speechrooms": "In room %(room)s, user %(user)s said: %(message)s",  # TODO: remove in 3.4.0
                "speechcommand": "flite -t $",                                       # TODO: remove in 3.4.0
                "width": 1100,
                "height": 720,
                "xposition": -1,
                "yposition": -1,
                "maximized": False,
                "reverse_file_paths": True,
                "file_size_unit": ""
            },
            "urls": {
                "protocols": {}
            },
            "interests": {
                "likes": [],
                "dislikes": []
            },
            "players": {
                "npothercommand": "",
                "npplayer": "mpris",
                "npformatlist": [],
                "npformat": ""
            },
            "notifications": {
                "notification_window_title": True,
                "notification_tab_colors": False,
                "notification_popup_sound": False,
                "notification_popup_file": True,
                "notification_popup_folder": True,
                "notification_popup_queued_upload": True,
                "notification_popup_private_message": True,
                "notification_popup_private_mention": True,
                "notification_popup_chatroom": False,
                "notification_popup_chatroom_mention": True,
                "notification_popup_wish": True,
                "sd_kinds": {},  # What pops up in Windows; empty = the defaults
                "sd_dnd": False  # Do Not Disturb: everything waits in the bell
            },
            "plugins": {
                "enable": True,
                "enabled": []
            },
            "ctcp": {
                "enable": True
            },
            "statistics": {
                "since_timestamp": 0,
                "started_downloads": 0,
                "completed_downloads": 0,
                "downloaded_size": 0,
                "started_uploads": 0,
                "completed_uploads": 0,
                "uploaded_size": 0
            }
        }

        self.removed_options = {
            "souldigger": (
                "requests_ignore_repeats",
                "rename_clean_untagged",
                "slowdown_battery_speed",
                "slowdown_fullscreen_speed",
                "slowdown_schedule_speed",
                "small_files_now",
                "split_lines",
                "transfers_search_field",
                "transfers_tab_count"
            ),
            "transfers": (
                "pmqueueddir",
                "autoretry_downloads",
                "shownotification",
                "shownotificationperfolder",
                "prioritize",
                "sharedownloaddir",
                "geopanic",
                "enablebuddyshares",
                "friendsonly",
                "enabletransferbuttons",
                "uselimit",
                "usealtlimits",
                "uploadsinsubdirs",
                "reverseorder",
                "lock",
                "buddysharestrustedonly",
                "downloadsexpanded",
                "uploadsexpanded",
                "downloadregexp"
            ),
            "server": (
                "lastportstatuscheck",
                "serverlist",
                "enc",
                "fallbackencodings",
                "roomencoding",
                "userencoding",
                "firewalled",
                "command_aliases",
                "upnp_interval",
                "ctcpmsgs"
            ),
            "ui": (
                "enabletrans",
                "mozembed",
                "open_in_mozembed",
                "tooltips",
                "transalpha",
                "transfilter",
                "transtint",
                "soundenabled",
                "soundtheme",
                "soundcommand",
                "tab_colors",
                "tab_icons",
                "searchoffline",
                "chat_hidebuttons",
                "tab_reorderable",
                "private_search_results",
                "private_shares",
                "labelmain",
                "labelrooms",
                "labelprivate",
                "labelinfo",
                "labelbrowse",
                "labelsearch",
                "notexists",
                "roomlistcollapsed",
                "showaway",
                "decimalsep",
                "urgencyhint",
                "tab_status_icons",
                "file_path_tooltips",
                "searchq"
            ),
            "columns": (
                "downloads",
                "uploads",
                "search",
                "search_widths",
                "downloads_columns",
                "downloads_widths",
                "uploads_columns",
                "uploads_widths",
                "userbrowse",
                "userbrowse_widths",
                "userlist",
                "userlist_widths",
                "chatrooms",
                "chatrooms_widths",
                "download_columns",
                "download_widths",
                "upload_columns",
                "upload_widths",
                "filesearch_columns",
                "filesearch_widths",
                "hideflags"
            ),
            "searches": (
                "distrib_timer",
                "distrib_ignore",
                "reopen_tabs",
                "max_stored_results",
                "re_filter",
                "remove_special_chars",
                "expand_searches"
            ),
            "userbrowse": (
                "sd_show_tree",
            ),
            "userinfo": (
                "descrutf8",
            ),
            "private_rooms": (
                "enabled",
                "rooms"
            ),
            "logging": (
                "logsdir",
                "timestamps",
                "readroomlogs"
            ),
            "ticker": (
                "default",
                "rooms",
                "hide"
            ),
            "language": (
                "language",
                "setlanguage"
            ),
            "urls": (
                "urlcatching",
                "humanizeurls"
            ),
            "notifications": (
                "notification_tab_icons",
            ),
            "words": (
                "cycle",
                "onematch",
                "aliases",
                "censorfill"
            ),
            "souldigger": (
                "discover_artist_hits",
                "profile_collection_visible",
                "profile_collection_size",
                "profile_collection_genres",
                "profile_collection_artists",
            ),
            "players": (
                "default",
            )
        }

        self.create_config_folder()
        self.create_data_folder()

        load_file(self.config_file_path, self._parse_config)

        # A backup you chose comes back now, before anything reads the settings or the database
        from pynicotine import sdbackup
        sdbackup.apply_pending(self, self._parser, self._save_config_file)

        # Update config values from file
        self._set_config()

        # Nicotine+ joined its own room "nicotine" at start. Remove it once from configs that still have it; joining it
        # by hand afterwards is up to you
        if not self.sections["souldigger"]["nicotine_room_removed"]:
            self.sections["souldigger"]["nicotine_room_removed"] = True
            autojoin = self.sections["server"]["autojoin"]

            if "nicotine" in autojoin:
                autojoin.remove("nicotine")

        # The first time, the Windows language if we offer it, otherwise English. Never a half-translated language mixed
        # with English
        language = self.sections["ui"]["language"]

        if not language:
            language = match_offered_language(get_system_language())

        language = self.sections["ui"]["language"] = get_offered_language(language)

        apply_translations(language)

        from pynicotine.logfacility import log
        log.init_log_levels()
        log.update_folder_paths()
        log.add_debug("Using configuration: %s", self.config_file_path)

        events.connect("quit", self._quit)

    def need_config(self) -> bool:
        # Check if we have specified a username or password
        return not self.sections["server"]["login"] or not self.sections["server"]["passw"]

    def _parse_config(self, file_path: str) -> None:
        """Parses the config file."""

        with open(encode_path(file_path), "a+", encoding="utf-8") as file_handle:
            file_handle.seek(0)
            self._parser.read_file(file_handle)

    def _migrate_config(self) -> None:

        # Map legacy folder/user grouping modes (3.1.0)
        for section, option in (
            ("searches", "group_searches"),
            ("transfers", "groupdownloads"),
            ("transfers", "groupuploads")
        ):
            mode = self.sections[section].get(option, "folder_grouping")

            if mode == "0":
                mode = "ungrouped"

            elif mode == "1":
                mode = "folder_grouping"

            elif mode == "2":
                mode = "user_grouping"

            self.sections[section][option] = mode

        # Files being downloaded used to go to the data folder (disk C:). If the setting still points there and nothing
        # is half-downloaded in it, they now go inside the download folder. If there are files, wait: they finish where
        # they are, and the move happens at a later start
        old_incomplete_folder = os.path.join("${NICOTINE_DATA_HOME}", "incomplete")

        if self.sections["transfers"].get("incompletedir") == old_incomplete_folder:
            old_folder_path = os.path.join(self.data_folder_path or "", "incomplete")

            try:
                with os.scandir(old_folder_path) as entries:
                    has_files = any(entry.is_file() for entry in entries)

            except OSError:
                has_files = False

            if not has_files:
                self.sections["transfers"]["incompletedir"] = ""

        # Convert special download folder share to regular share
        if self.sections["transfers"].get("sharedownloaddir", False):
            shares = self.sections["transfers"]["shared"]
            virtual_name = "Downloaded"
            shared_folder = (virtual_name, self.sections["transfers"]["downloaddir"])

            if shared_folder not in shares and virtual_name not in (x[0] for x in shares):
                shares.append(shared_folder)

        # Migrate download/upload speed limit preference (3.3.0)
        if "uselimit" in self.sections["transfers"] or "usealtlimits" in self.sections["transfers"]:
            for option, use_primary_speed_limit in (
                ("use_download_speed_limit", self.sections["transfers"].get("downloadlimit", 0) > 0),
                ("use_upload_speed_limit", self.sections["transfers"].get("uselimit", False))
            ):
                if self.sections["transfers"].get("usealtlimits", False):
                    use_speed_limit = "alternative"

                elif use_primary_speed_limit:
                    use_speed_limit = "primary"

                else:
                    use_speed_limit = "unlimited"

                self.sections["transfers"][option] = use_speed_limit

        # Migrate old trusted buddy shares to new format (3.3.0)
        if self.sections["transfers"].get("buddysharestrustedonly", False):
            buddy_shares = self.sections["transfers"]["buddyshared"]

            self.sections["transfers"]["trustedshared"] = buddy_shares[:]
            buddy_shares.clear()

        # Who can send you files is "No one" or "People in your groups". "Everyone" was always rejected; "Buddies" now
        # means your groups, like "Trusted".
        upload_allowed = self.sections["transfers"].get("uploadallowed")

        if upload_allowed == 1:
            self.sections["transfers"]["uploadallowed"] = 0

        elif upload_allowed == 2:
            self.sections["transfers"]["uploadallowed"] = 3

        # Migrate old media player command to new format (3.3.0)
        old_default_player = self.sections["players"].get("default", None)

        if old_default_player:
            self.sections["urls"]["protocols"]["audio"] = old_default_player

        # Enable previously disabled header bar on macOS (3.3.0)
        if sys.platform == "darwin" and old_default_player is not None:
            self.sections["ui"]["header_bar"] = True

        # Migrate row expansion state (3.4.0)
        expand_downloads = self.sections["transfers"].get("downloadsexpanded", None)
        expand_uploads = self.sections["transfers"].get("uploadsexpanded", None)
        expand_searches = self.sections["searches"].get("expand_searches", None)

        if expand_downloads is not None:
            self.sections["transfers"]["expand_downloads"] = "all" if expand_downloads else "none"

        if expand_uploads is not None:
            self.sections["transfers"]["expand_uploads"] = "all" if expand_uploads else "none"

        if expand_searches is not None:
            self.sections["searches"]["expand_results"] = "all" if expand_searches else "none"

        # The Duration column of Search used to be hidden, and the saved columns kept it like that. Shown once: who
        # hides it later has it hidden
        if not self.sections["transfers"]["sd_length_column_shown"]:
            length_column = self.sections["columns"]["sd_file_search"].get("length")

            if length_column is not None:
                length_column["visible"] = True

                # Hidden columns are saved without a width
                if not length_column.get("width"):
                    length_column.pop("width", None)

            self.sections["transfers"]["sd_length_column_shown"] = True

        # The flags of the people in a room, the same: their column used to be hidden, and it was saved for each room
        if not self.sections["transfers"]["sd_room_flags_shown"]:
            for room_columns in self.sections["columns"]["chat_room"].values():
                if isinstance(room_columns, dict):
                    room_columns.pop("country", None)

            self.sections["transfers"]["sd_room_flags_shown"] = True

        # The map and the decades of downloads, the same: they used to be hidden, and it was saved
        if not self.sections["souldigger"]["stats_downloads_map_shown"]:
            self.sections["souldigger"]["stats_downloads_hidden"] = [
                card_id for card_id in self.sections["souldigger"]["stats_downloads_hidden"]
                if card_id not in {"decades", "map"}]
            self.sections["souldigger"]["stats_downloads_map_shown"] = True

        # Migrate accidentally inverted CTCP option (3.4.0)
        if self.sections["server"].get("ctcpmsgs", False):
            self.sections["ctcp"]["enable"] = False

        self._migrate_fewer_settings()

    def _migrate_fewer_settings(self) -> None:
        """Settings that are gone from the screen: what they did is now always so, or shares one setting."""

        options = self.sections["souldigger"]

        # Uploads were slowed down to a limit for each case. The lowest one of those in use stays
        cases = ("schedule", "fullscreen", "battery")
        old_speeds = {case: options.pop(f"slowdown_{case}_speed", None) for case in cases}
        old_speeds = {case: speed for case, speed in old_speeds.items() if isinstance(speed, int)}

        if old_speeds:
            speeds_in_use = [speed for case, speed in old_speeds.items() if options[f"slowdown_{case}"]]
            options["slowdown_speed"] = (
                min(speeds_in_use) if speeds_in_use
                else old_speeds.get("schedule", self.defaults["souldigger"]["slowdown_speed"]))

        # Who had chosen to keep more backups doesn't lose any
        options["backup_keep"] = max(options["backup_keep"], self.defaults["souldigger"]["backup_keep"])

        # One setting says that you use Digsikah, in both places. Who had one of them off keeps it quiet
        says_program = bool(options["profile_default_line"] and self.sections["ctcp"]["enable"])
        options["profile_default_line"] = self.sections["ctcp"]["enable"] = says_program

        # These come from Nicotine+, whose code still reads them
        self.sections["transfers"]["fifoqueue"] = False
        self.sections["transfers"]["rescan_shares_daily"] = True
        self.sections["logging"]["transfers"] = False

    def _set_config(self) -> None:
        """Set config values parsed from file earlier."""

        from ast import literal_eval
        from pynicotine.logfacility import log

        for i in self._parser.sections():
            for j, val in self._parser.items(i, raw=True):

                # Check if config section exists in defaults
                if i not in self.defaults and i not in self.removed_options:
                    log.add_debug("Unknown config section '%s'", i)

                # Check if config option exists in defaults
                elif (j not in self.defaults.get(i, {}) and j not in self.removed_options.get(i, {})
                        and i != "plugins" and j != "filter"):
                    log.add_debug("Unknown config option '%s' in section '%s'", (j, i))

                else:
                    # Attempt to get the default value for a config option. If there's no default
                    # value, it's a custom option from a plugin, so no checks are needed.

                    try:
                        default_val = self.defaults[i][j]

                    except KeyError:
                        try:
                            val = literal_eval(val)
                        except Exception:
                            pass

                        self.sections[i][j] = val
                        continue

                    # Check that the value of a config option is of the same type as the default
                    # value. If that's not the case, reset the value.

                    try:
                        if not isinstance(default_val, str):
                            # Values are always read as strings, evaluate them if they aren't
                            # supposed to remain as strings
                            eval_val = literal_eval(val)

                        else:
                            eval_val = val

                        if i != "plugins" and j != "filter":
                            if (isinstance(eval_val, type(default_val))
                                    or (isinstance(default_val, bool)
                                        and isinstance(eval_val, int) and eval_val in {0, 1})):
                                # Value is valid
                                pass

                            else:
                                raise TypeError("Invalid config value type detected")

                        self.sections[i][j] = eval_val

                    except Exception:
                        # Value was unexpected, reset option
                        self.sections[i][j] = default_val

                        log.add("Config error: Couldn't decode '%s' section '%s' value '%s', value has been reset", (
                            (i[:120] + "…") if len(i) > 120 else i,
                            (j[:120] + "…") if len(j) > 120 else j,
                            (val[:120] + "…") if len(val) > 120 else val
                        ))

        # Add any default options not present in the config file
        for section, options in self.defaults.items():
            if section not in self.sections:
                self.sections[section] = {}

            for option, value in options.items():
                if option not in self.sections[section]:
                    self.sections[section][option] = value

        # Migrate old config values
        self._migrate_config()

        # Check if server value is valid
        server_addr = self.sections["server"]["server"]

        if (len(server_addr) != 2 or not isinstance(server_addr[0], str) or not isinstance(server_addr[1], int)):
            self.sections["server"]["server"] = self.defaults["server"]["server"]

        # Check if port range value is valid
        port_range = self.sections["server"]["portrange"]

        if (len(port_range) != 2 or not all(isinstance(i, int) for i in port_range)):
            self.sections["server"]["portrange"] = self.defaults["server"]["portrange"]

        self.config_loaded = True

    def _write_config_callback(self, file_path) -> None:
        self._parser.write(file_path)

    def write_configuration(self) -> None:

        if not self.config_loaded:
            return

        # Write new config options to file
        for section, options in self.sections.items():
            if not self._parser.has_section(section):
                self._parser.add_section(section)

            for option, value in options.items():
                if value is None:
                    value = ""

                self._parser.set(section, option, str(value))

        # Remove legacy config options
        for section, options in self.removed_options.items():
            if not self._parser.has_section(section):
                continue

            for option in options:
                self._parser.remove_option(section, option)

            if not self._parser.options(section):
                self._parser.remove_section(section)

        self._save_config_file()

    def _save_config_file(self) -> None:

        if not self.create_config_folder():
            return

        write_file_and_backup(self.config_file_path, self._write_config_callback, protect=True)

    def remove_old_configuration(self) -> None:
        """The copy of the last time it was saved, that opens if the file is damaged."""

        from pynicotine.logfacility import log

        try:
            os.remove(encode_path(f"{self.config_file_path}.old"))

        except FileNotFoundError:
            pass

        except OSError as error:
            log.add_debug("Unable to delete the old configuration: %s", error)

    def write_config_backup(self, file_path: str) -> None:

        from pynicotine.logfacility import log

        if not file_path.endswith(".tar.bz2"):
            file_path += ".tar.bz2"

        file_path_encoded = encode_path(file_path)

        try:
            if os.path.exists(file_path_encoded):
                raise FileExistsError(f"File {file_path} exists")

            import tarfile
            with tarfile.open(file_path_encoded, "w:bz2") as tar:
                if not os.path.exists(file_path_encoded):
                    raise FileNotFoundError("Config file missing")

                tar.add(self.config_file_path)

        except Exception as error:
            log.add(_("Error backing up config: %s"), error)
            return

        log.add(_("Config backed up to: %s"), file_path)

    def _quit(self) -> None:

        if self._parser is not None:
            self._parser.clear()

        self.config_loaded = False


config = Config()
