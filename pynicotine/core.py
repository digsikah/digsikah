# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-FileCopyrightText: 2020-2026 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import annotations

import os
import sys
import threading

from signal import SIGINT, SIGTERM, signal
from typing import TYPE_CHECKING

import pynicotine
from pynicotine.config import config
from pynicotine.events import events
from pynicotine.i18n import LOCALE_PATH
from pynicotine.logfacility import log
from pynicotine.slskmessages import (
    Address,
    InternalMessage,
    ServerConnect,
    ServerDisconnect,
    ServerMessage,
    ServerReconnect
)

if TYPE_CHECKING:
    from pynicotine.buddies import Buddies
    from pynicotine.chatrooms import ChatRooms
    from pynicotine.downloads import Downloads
    from pynicotine.interests import Interests
    from pynicotine.networkfilter import NetworkFilter
    from pynicotine.notifications import Notifications
    from pynicotine.nowplaying import NowPlaying
    from pynicotine.pluginsystem import PluginHandler
    from pynicotine.portchecker import PortChecker
    from pynicotine.portmapper import PortMapper
    from pynicotine.privatechat import PrivateChat
    from pynicotine.search import Search
    from pynicotine.shares import Shares
    from pynicotine.slskproto import NetworkThread
    from pynicotine.transfers import Statistics
    from pynicotine.accessrequests import AccessRequests
    from pynicotine.sddb import Digsikah
    from pynicotine.sdleech import LeechRules
    from pynicotine.sdslowdown import UploadSlowdown
    from pynicotine.sdcheck import FileChecker
    from pynicotine.sdcovers import Covers
    from pynicotine.sdtags import TagCleaner
    from pynicotine.sdowned import OwnedFiles
    from pynicotine.sdwishes import Wishes
    from pynicotine.sdactivity import Activity
    from pynicotine.sdprivacy import Privacy
    from pynicotine.sdaddons import Addons
    from pynicotine.sdfollownews import FollowNews
    from pynicotine.sdfollownotices import FollowNotices
    from pynicotine.sdnewmusic import NewMusic
    from pynicotine.uploads import Uploads
    from pynicotine.userbrowse import UserBrowse
    from pynicotine.userinfo import UserInfo
    from pynicotine.users import Users


class Core:
    """Core handles initialization, quitting, as well as the various components
    used by the application.
    """

    __slots__ = ("shares", "users", "network_filter", "statistics", "search", "downloads",
                 "uploads", "interests", "userbrowse", "userinfo", "buddies", "privatechat",
                 "chatrooms", "pluginhandler", "now_playing", "portmapper", "notifications",
                 "port_checker", "accessrequests", "souldigger", "leechrules", "slowdown",
                 "filechecker", "covers", "tags", "ownedfiles", "wishes", "activity", "privacy", "follownews",
                 "follownotices", "newmusic", "addons", "_network_thread", "cli_interface_address",
                 "cli_listen_port", "cli_rescanning", "enabled_components")

    def __init__(self):
        self.shares: Shares | None = None
        self.users: Users | None = None
        self.network_filter: NetworkFilter | None = None
        self.statistics: Statistics | None = None
        self.search: Search | None = None
        self.downloads: Downloads | None = None
        self.uploads: Uploads | None = None
        self.interests: Interests | None = None
        self.userbrowse: UserBrowse | None = None
        self.userinfo: UserInfo | None = None
        self.buddies: Buddies | None = None
        self.privatechat: PrivateChat | None = None
        self.chatrooms: ChatRooms | None = None
        self.pluginhandler: PluginHandler | None = None
        self.now_playing: NowPlaying | None = None
        self.portmapper: PortMapper | None = None
        self.notifications: Notifications | None = None
        self.port_checker: PortChecker | None = None
        self.accessrequests: AccessRequests | None = None
        self.souldigger: Digsikah | None = None
        self.leechrules: LeechRules | None = None
        self.slowdown: UploadSlowdown | None = None
        self.filechecker: FileChecker | None = None
        self.covers: Covers | None = None
        self.tags: TagCleaner | None = None
        self.ownedfiles: OwnedFiles | None = None
        self.wishes: Wishes | None = None
        self.activity: Activity | None = None
        self.privacy: Privacy | None = None
        self.follownews: FollowNews | None = None
        self.follownotices: FollowNotices | None = None
        self.newmusic: NewMusic | None = None
        self.addons: Addons | None = None

        self.cli_interface_address: str | None = None
        self.cli_listen_port: int | None = None
        self.cli_rescanning: bool | None = None

        self.enabled_components: set[str] = set()

    def init_components(
        self, enabled_components: set[str] | None = None, isolated_mode: bool = False
    ) -> None:
        # Enable all components by default
        if enabled_components is None:
            enabled_components = {
                "error_handler", "signal_handler", "cli", "portmapper", "network_thread", "shares", "users",
                "notifications", "network_filter", "now_playing", "statistics", "port_checker",
                "search", "downloads", "uploads", "interests", "userbrowse", "userinfo", "buddies",
                "chatrooms", "privatechat", "pluginhandler", "accessrequests", "souldigger", "leechrules",
                "slowdown", "filechecker", "ownedfiles", "wishes", "activity", "privacy", "follownews",
                "follownotices", "newmusic", "addons"
            }

        self.enabled_components = enabled_components

        if "error_handler" in enabled_components:
            self._init_error_handler()

        if "signal_handler" in enabled_components:
            self._init_signal_handler()

        if "cli" in enabled_components:
            from pynicotine.cli import cli
            cli.enable_logging()

        config.load_config(isolated_mode)
        events.enable()

        for event_name, callback in (
            ("quit", self._quit),
            ("server-reconnect", self._server_reconnect)
        ):
            events.connect(event_name, callback)

        if not isolated_mode and "portmapper" in enabled_components:
            from pynicotine.portmapper import PortMapper
            self.portmapper = PortMapper()

        if "network_thread" in enabled_components:
            from pynicotine.slskproto import NetworkThread
            NetworkThread(portmapper=self.portmapper)
        else:
            events.connect("schedule-quit", self._schedule_quit)

        if "souldigger" in enabled_components:
            # Digsikah's own database. Before the other components, so that its data is ready when they start.
            from pynicotine.sddb import Digsikah
            self.souldigger = Digsikah()

        if "leechrules" in enabled_components:
            # Rules for people who don't share
            from pynicotine.sdleech import LeechRules
            self.leechrules = LeechRules()

        if "slowdown" in enabled_components:
            # Slow down uploads
            from pynicotine.sdslowdown import UploadSlowdown
            self.slowdown = UploadSlowdown()

        if "filechecker" in enabled_components:
            # Check the files when they finish
            from pynicotine.sdcheck import FileChecker
            self.filechecker = FileChecker()

            # The cover of an album that finishes without one, from MusicBrainz
            from pynicotine.sdcovers import Covers
            self.covers = Covers()

            # And what others leave in the tags of the songs
            from pynicotine.sdtags import TagCleaner
            self.tags = TagCleaner()

        if "ownedfiles" in enabled_components:
            # "You already have it" in search results
            from pynicotine.sdowned import OwnedFiles
            self.ownedfiles = OwnedFiles()

        if "shares" in enabled_components:
            # Initialized before "users" component in order to send share stats to server
            # before watching our username, otherwise we get outdated stats back.
            from pynicotine.shares import Shares
            self.shares = Shares()

        if "users" in enabled_components:
            from pynicotine.users import Users
            self.users = Users()

        if "notifications" in enabled_components:
            from pynicotine.notifications import Notifications
            self.notifications = Notifications()

        if "network_filter" in enabled_components:
            from pynicotine.networkfilter import NetworkFilter
            self.network_filter = NetworkFilter()

        if "now_playing" in enabled_components:
            from pynicotine.nowplaying import NowPlaying
            self.now_playing = NowPlaying()

        if "statistics" in enabled_components:
            from pynicotine.transfers import Statistics
            self.statistics = Statistics()

        if "port_checker" in enabled_components:
            from pynicotine.portchecker import PortChecker
            self.port_checker = PortChecker()

        if "search" in enabled_components:
            from pynicotine.search import Search
            self.search = Search()

        if "downloads" in enabled_components:
            from pynicotine.downloads import Downloads
            self.downloads = Downloads()

        if "uploads" in enabled_components:
            from pynicotine.uploads import Uploads
            self.uploads = Uploads()

        if "interests" in enabled_components:
            from pynicotine.interests import Interests
            self.interests = Interests()

        if "userbrowse" in enabled_components:
            from pynicotine.userbrowse import UserBrowse
            self.userbrowse = UserBrowse()

        if "userinfo" in enabled_components:
            from pynicotine.userinfo import UserInfo
            self.userinfo = UserInfo()

        if "buddies" in enabled_components:
            from pynicotine.buddies import Buddies
            self.buddies = Buddies()

        if "chatrooms" in enabled_components:
            from pynicotine.chatrooms import ChatRooms
            self.chatrooms = ChatRooms()

        if "privatechat" in enabled_components:
            from pynicotine.privatechat import PrivateChat
            self.privatechat = PrivateChat()

        if "pluginhandler" in enabled_components:
            from pynicotine.pluginsystem import PluginHandler
            self.pluginhandler = PluginHandler(isolated_mode)

        if "accessrequests" in enabled_components:
            from pynicotine.accessrequests import AccessRequests
            self.accessrequests = AccessRequests()

        if "wishes" in enabled_components and "search" in enabled_components:
            # Wishes with states and automatic download. After "search", to only get the results it accepts.
            from pynicotine.sdwishes import Wishes
            self.wishes = Wishes()

        if "activity" in enabled_components:
            # The activity center, the bell
            from pynicotine.sdactivity import Activity
            self.activity = Activity()

        if "follownews" in enabled_components and "userbrowse" in enabled_components:
            # The new folders of the people you follow, once a day
            from pynicotine.sdfollownews import FollowNews
            self.follownews = FollowNews()

        if "follownotices" in enabled_components and "activity" in enabled_components:
            # Telling other Digsikah users that you follow them, and being told
            from pynicotine.sdfollownotices import FollowNotices
            self.follownotices = FollowNotices()

        if "newmusic" in enabled_components and "filechecker" in enabled_components:
            # New music by the artists you chose, once a day
            from pynicotine.sdnewmusic import NewMusic
            self.newmusic = NewMusic()

        if "privacy" in enabled_components:
            # The error log and new versions on GitHub
            from pynicotine.sdprivacy import Privacy
            self.privacy = Privacy()

        if "addons" in enabled_components:
            # Our own add-ons, such as FLAC Detective
            from pynicotine.sdaddons import Addons
            self.addons = Addons()

    def _init_signal_handler(self) -> None:
        """Handle Ctrl+C and "kill" exit gracefully."""

        signals = [SIGINT, SIGTERM]

        try:
            from signal import SIGHUP
            signals.append(SIGHUP)  # Terminal was closed

        except ImportError:
            pass

        for signal_type in signals:
            signal(signal_type, lambda signal_type, _frame: self.quit(signal_type))

    def _init_error_handler(self) -> None:

        def thread_excepthook(args) -> None:
            sys.excepthook(*args[:3])

        threading.excepthook = thread_excepthook

    def start(self) -> None:

        script_folder_path = os.path.dirname(__file__)

        log.add(_("Starting %(program)s %(version)s"), {
            "program": pynicotine.__application_name__,
            "version": pynicotine.__version__
        })
        log.add(_("Loaded %(program)s %(version)s"), {
            "program": "Python",
            "version": sys.version.split()[0]
        })
        log.add_debug("Using %s executable: %s", (pynicotine.__application_name__, script_folder_path))
        log.add_debug("Using %s executable: %s", ("Python", sys.executable))

        if not os.path.isdir(LOCALE_PATH):
            log.add("Translation files (.mo) are unavailable, using default English strings")

        if "cli" in self.enabled_components:
            from pynicotine.cli import cli
            cli.enable_prompt()

        events.emit("start")

    def setup(self) -> None:
        events.emit("setup")

    def confirm_quit(self) -> None:
        events.emit("confirm-quit")

    def quit(self, signal_type: int | None = None) -> None:

        log.add(_("Quitting %(program)s %(version)s, %(status)s…"), {
            "program": pynicotine.__application_name__,
            "version": pynicotine.__version__,
            "status": _("terminating") if signal_type == SIGTERM else _("application closing")
        })

        # Allow the networking thread to finish up before quitting
        events.emit("schedule-quit")

    def _schedule_quit(self) -> None:
        events.emit("quit")

    def _quit(self) -> None:

        config.write_configuration()

        log.add(_("Quit %(program)s %(version)s!"), {
            "program": pynicotine.__application_name__,
            "version": pynicotine.__version__
        })

    def connect(self) -> None:

        if config.need_config():
            log.add(_("You need to specify a username and password before connecting…"))
            self.setup()
            return

        events.emit("enable-message-queue")

        self.send_message_to_network_thread(ServerConnect(
            addr=Address(*config.sections["server"]["server"]),
            username=config.sections["server"]["login"],
            password=config.sections["server"]["passw"],
            listen_port=self.cli_listen_port or config.sections["server"]["portrange"][0],
            interface_name=config.sections["server"]["interface"],
            interface_address=self.cli_interface_address
        ))

    def disconnect(self) -> None:
        self.send_message_to_network_thread(ServerDisconnect())

    def reconnect(self) -> None:
        self.send_message_to_network_thread(ServerReconnect())

    def _server_reconnect(self, _msg: ServerReconnect) -> None:
        self.connect()

    def send_message_to_network_thread(self, message: InternalMessage) -> None:
        """Sends message to the networking thread to inform about something."""
        events.emit("queue-network-message", message)

    def send_message_to_server(self, message: ServerMessage) -> None:
        """Sends message to the server."""
        events.emit("queue-network-message", message)

    def send_message_to_peer(self, username: str, message) -> None:
        """Sends message to a peer."""

        message.username = username
        events.emit("queue-network-message", message)


core = Core()
