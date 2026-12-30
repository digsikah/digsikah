# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-FileCopyrightText: 2011 quinox <quinox@users.sf.net>
# SPDX-License-Identifier: GPL-3.0-or-later

"""The rules for people who don't share.

- Minimum of shared files to download from you, 10 by default; 0 = like the original Soulseek. It's lifted by
itself when they reach it.
- One message, always in English.
- Slow down people who download a lot and share nothing: if someone has downloaded more than X files from you and
shares nothing, slow them down or deny them.
- The same minimum applies to you, after a grace period of 30 days.
- The number of files is whatever their program tells the server. If someone looks like a bot, nothing is
sent until their real list arrives, and an empty one counts as sharing nothing. The first time that anyone else
downloads from you, their list is looked at too, but they wait for a minute at most.

People in your groups are never stopped (they replace Nicotine+'s buddies). Based on the Leech Detector plugin of
Nicotine+, which is a core part here."""

import re
import time

from ipaddress import ip_address as parse_ip_address
from ipaddress import ip_network

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.logfacility import log
from pynicotine.slskmessages import SetSlowedUsers
from pynicotine.slskmessages import UploadDenied
from pynicotine.utils import humanize

DAY = 24 * 60 * 60

# Bots that download without sharing: generated names (two words and four digits), a made-up number of files, or the
# rented servers they connect from. Other people use those servers too, so it's never enough to deny anyone
BOT_NETWORKS = (ip_network("51.15.0.0/17"), ip_network("51.158.128.0/17"))
BOT_NAME = re.compile(r"[a-z]+[A-Z][a-z]+[0-9]{4}")
BOT_NUM_FILES = 1000
LIST_RETRY_TIME = 5 * 60      # seconds until we ask again for a list that hasn't arrived
NEW_USER_WAIT = 60            # that someone new waits for us to see their list
FALSE_NUMBER_TIME = 10 * 60   # and to someone whose number was false, in case they share now


class LeechRules:

    __slots__ = ("_probed_users", "_last_num_files", "_slowed_users", "_denied_heavy_users",
                 "_claimed_num_files", "_held_users", "_new_users", "_false_numbers")

    def __init__(self):

        self._probed_users = {}       # username: state of the check this session
        self._last_num_files = {}     # username: last number of shared files we know
        self._claimed_num_files = {}  # username: what the server says, while we wait for the list of a possible bot
        self._held_users = set()      # possible bots: nothing is sent to them until we see their list
        self._new_users = {}          # username: id of the timer that lets them through
        self._false_numbers = {}      # username: when their list came empty, whatever number they tell the server
        self._slowed_users = set()
        self._denied_heavy_users = set()

        for event_name, callback in (
            ("quit", self._quit),
            ("server-disconnect", self._server_disconnect),
            ("shares-ready", self._shares_ready),
            ("start", self._start)
        ):
            events.connect(event_name, callback)

    def _start(self):

        if self.get_minimum() > 0:
            log.add_debug("Leech rules: a minimum of %s shared files to download", self.get_minimum())

        events.schedule(delay=LIST_RETRY_TIME, callback=self._ask_held_users, repeat=True)

    def _quit(self):
        self._false_numbers.clear()
        self._new_users.clear()
        self._probed_users.clear()
        self._last_num_files.clear()
        self._claimed_num_files.clear()
        self._held_users.clear()
        self._slowed_users.clear()
        self._denied_heavy_users.clear()

    def _server_disconnect(self, _msg):

        for username in list(self._new_users):
            self._stop_wait(username)

        self._probed_users.clear()
        self._claimed_num_files.clear()
        self._held_users.clear()

    # Options #

    @staticmethod
    def get_minimum():
        return max(int(config.sections["souldigger"]["min_shared_files"] or 0), 0)

    def is_disabled(self):
        """A minimum of 0 files turns the check off, like the original Soulseek."""
        return self.get_minimum() <= 0

    @staticmethod
    def _is_in_my_groups(username):

        database = core.souldigger.db if core.souldigger is not None else None

        if database is None or not database.is_open:
            return False

        return bool(database.get_user_groups(username))

    # Other people #

    @staticmethod
    def looks_like_bot(username, num_files=None, ip_address=None):
        """Never enough to deny anyone: only a reason to look at their real list."""

        if num_files == BOT_NUM_FILES or BOT_NAME.fullmatch(username) is not None:
            return True

        if ip_address is None and core.users is not None and username in core.users.addresses:
            ip_address = core.users.addresses[username].ip

        if not ip_address:
            return False

        try:
            address = parse_ip_address(ip_address)
        except ValueError:
            return False

        return any(address in network for network in BOT_NETWORKS)

    def is_held(self, username):
        """Their files wait in the queue until we see what they share."""
        return username in self._held_users

    def _needs_list(self, username, num_files=None, ip_address=None):
        """The number they tell the server isn't enough for them."""

        return (username in self._false_numbers or self.looks_like_bot(username, num_files, ip_address)) and (
            not self._is_in_my_groups(username))

    def _ask_held_users(self):
        """Someone who does share must not wait forever because their list got lost on its way."""

        for username in sorted(self._held_users):
            if (self._probed_users.get(username) == "requesting_shares"
                    and core.uploads is not None and core.uploads.queued_users.get(username)):
                core.userbrowse.request_user_shares(username)

    def _is_new(self, username):
        """They haven't downloaded anything from us yet."""

        if self.is_disabled() or self._is_in_my_groups(username):
            return False

        database = core.souldigger.db if core.souldigger is not None else None
        return database is not None and database.is_open and not database.has_downloaded_from_me(username)

    def _stop_wait(self, username):

        timer_id = self._new_users.pop(username, None)

        if timer_id is not None:
            events.cancel_scheduled(timer_id)

    def _let_new_user_through(self, username):
        """Their list is taking too long, and nothing else is odd about them. If it arrives later, it still counts."""

        if self._new_users.pop(username, None) is not None:
            self._release(username)

    def _release(self, username):

        if username not in self._held_users:
            return

        self._held_users.discard(username)

        if core.uploads is not None:
            core.uploads.check_queue()

    def upload_queued(self, username, ip_address=None):
        """Someone asks to download from us: check their stats again (they may have
        shared more since last time: the block lifts by itself)."""

        state = self._probed_users.get(username)

        if state is not None:
            if state == "leecher" or username in self._denied_heavy_users:
                self.deny_uploads(username)

            elif self.is_held(username) and state == "requesting_shares":
                # Their list didn't arrive last time
                core.userbrowse.request_user_shares(username)
            return

        if self.is_disabled() and not config.sections["souldigger"]["heavy_downloaders"]:
            return

        self._probed_users[username] = "requesting_stats"

        if self._needs_list(username, ip_address=ip_address):
            self._held_users.add(username)

        elif self._is_new(username):
            self._held_users.add(username)
            self._new_users[username] = events.schedule(
                delay=NEW_USER_WAIT, callback=self._let_new_user_through, callback_args=(username,))

        if core.users is not None and username in core.users.watched:
            # Stats from earlier could be outdated by now
            core.users.request_user_stats(username)

    def user_stats(self, username, num_files, source="server"):

        state = self._probed_users.get(username)

        if state is None:
            # We are not checking this user
            return

        if state == "requesting_shares" and source != "peer":
            # Waiting for the real list, the server's number doesn't count
            return

        if (source != "peer" and state == "leecher" and username in self._false_numbers
                and time.monotonic() - self._false_numbers[username] < FALSE_NUMBER_TIME):
            # We saw their list a moment ago, and it was empty: the server's number doesn't let them in
            return

        is_new = username in self._new_users
        is_suspect = (self.is_held(username) and not is_new) or self._needs_list(username, num_files)

        if is_new and (source == "peer" or is_suspect or num_files < self.get_minimum()):
            # Known now, or there's a reason to wait for as long as it takes
            self._stop_wait(username)
            is_new = False

        if source != "peer" and state in {"requesting_stats", "leecher"} and num_files > 0 and (is_suspect or is_new):
            self._probed_users[username] = "requesting_shares"
            self._claimed_num_files[username] = num_files
            self._held_users.add(username)
            core.userbrowse.request_user_shares(username)
            return

        if num_files <= 0 and source != "peer" and state == "requesting_stats":
            # SoulseekQt only sends the number of shared files to the server once on
            # startup. Look at the real list before deciding.
            self._probed_users[username] = "requesting_shares"

            if self.get_minimum() > 0 and not self._is_in_my_groups(username):
                # A program that never answers must not get more than one that says the truth
                self._held_users.add(username)

            core.userbrowse.request_user_shares(username)
            return

        claimed_num_files = self._claimed_num_files.pop(username, 0)

        if num_files > 0:
            # Their list has something: they are judged by the number of the server, like everyone else
            if source == "peer":
                self._false_numbers.pop(username, None)

            num_files = max(num_files, claimed_num_files)

        elif claimed_num_files > 0:
            self._false_numbers[username] = time.monotonic()
            log.add_debug("Leech rules: %s says they share %s files, but their list is empty",
                          (username, claimed_num_files))

        if state == "okay" and num_files < self._last_num_files.get(username, 0):
            # Already accepted in this session. The server's number and the list they show you can disagree, and opening
            # their folders or profile must not deny them nor send them the message
            return

        self._last_num_files[username] = num_files
        self._check_heavy_downloader(username, num_files)

        minimum = self.get_minimum()

        if minimum <= 0 or num_files >= minimum or self._is_in_my_groups(username):
            self._probed_users[username] = "okay"
            self._release(username)

            if username in config.sections["souldigger"]["messaged_leechers"]:
                config.sections["souldigger"]["messaged_leechers"].remove(username)
                log.add(ngettext("%(user)s now shares %(num)s file: they can download from you again",
                                 "%(user)s now shares %(num)s files: they can download from you again", num_files),
                        {"user": username, "num": humanize(num_files)})
            return

        if state != "leecher":
            # Their number arrives again each time they ask for a file
            log.add(ngettext("%(user)s only shares %(num)s file (minimum %(minimum)s): uploads denied",
                             "%(user)s only shares %(num)s files (minimum %(minimum)s): uploads denied", num_files),
                    {"user": username, "num": humanize(num_files), "minimum": humanize(minimum)})

        self._probed_users[username] = "leecher"
        self._held_users.discard(username)
        self.deny_uploads(username)
        self.message_leecher(username)

        if core.activity is not None:
            core.activity.leecher_blocked(username, num_files, minimum)

    def upload_finished(self, username):

        num_files = self._last_num_files.get(username)

        if num_files is not None:
            self._check_heavy_downloader(username, num_files)

    def _check_heavy_downloader(self, username, num_files):
        """Slow down people who download a lot and share nothing: it only looks at what they downloaded from you,
        since you can't know what they upload to others."""

        options = config.sections["souldigger"]
        is_heavy = False

        if options["heavy_downloaders"] and num_files <= 0 and not self._is_in_my_groups(username):
            database = core.souldigger.db if core.souldigger is not None else None

            if database is not None and database.is_open:
                num_downloaded = database.count_finished_transfers(username, "up")
                is_heavy = (num_downloaded > options["heavy_downloaders_files"])

        if not is_heavy:
            self._denied_heavy_users.discard(username)

            if username in self._slowed_users:
                self._slowed_users.discard(username)
                self._send_slowed_users()
            return

        if options["heavy_downloaders_action"] == "deny":
            if username not in self._denied_heavy_users:
                self._denied_heavy_users.add(username)
                log.add(_("%s has downloaded a lot from you and shares nothing: uploads denied"), username)

            self.deny_uploads(username)
            return

        if username not in self._slowed_users:
            self._slowed_users.add(username)
            log.add(_("%s has downloaded a lot from you and shares nothing: uploads slowed down"), username)
            self._send_slowed_users()

    def is_slowed(self, username):
        return username in self._slowed_users

    def _send_slowed_users(self):
        core.send_message_to_network_thread(SetSlowedUsers(
            usernames=frozenset(self._slowed_users),
            speed_limit=config.sections["souldigger"]["slow_upload_speed"]
        ))

    def is_denied(self, username):
        """Already refused in this session: they don't get our search results either, so they never see files they
        can't download."""

        return self._probed_users.get(username) == "leecher" or username in self._denied_heavy_users

    def get_deny_reason(self, username):
        """What their program shows instead of "File not shared.". Always in English, like the message, since they
        may use any program."""

        if self._probed_users.get(username) == "leecher":
            return "Share at least %s files" % self.get_minimum()

        return "Share some files first"

    def deny_uploads(self, username):
        """Cancel every upload to them and tell their client why."""

        uploads = core.uploads

        if uploads is None:
            return

        removed_uploads = []
        reason = self.get_deny_reason(username)

        for upload in uploads.active_users.get(username, {}).values():
            # With a free slot, the first file starts before we know what they share. Its connection only closes, and
            # their program would say "Cancelled", without a reason
            core.send_message_to_peer(username, UploadDenied(file_path=upload.virtual_path, reason=reason))

        for user_uploads in (
            uploads.active_users.get(username, {}),
            uploads.queued_users.get(username, {}),
            uploads.failed_users.get(username, {})
        ):
            removed_uploads.extend(user_uploads.values())

        if removed_uploads:
            for upload in removed_uploads:
                # In the history of uploads, as "Denied · doesn't share"
                events.emit("souldigger-upload-refused", username, upload.virtual_path, None,
                            getattr(upload, "size", None), "denied", "no_share")

            uploads.clear_uploads(uploads=removed_uploads, denied_message=reason)

    def message_leecher(self, username):
        """Only once, and always in English, since they may use any program."""

        messaged_leechers = config.sections["souldigger"]["messaged_leechers"]

        if username in messaged_leechers:
            return

        messaged_leechers.append(username)
        message = config.sections["souldigger"]["leecher_message"]

        if not message or core.privatechat is None:
            return

        for line in message.splitlines():
            line = line.replace("%files%", str(self.get_minimum()))

            if line.strip():
                core.privatechat.send_message(username, line)

    # You #

    def get_own_minimum_start(self):
        """When your own minimum starts to apply: 30 days after the first start."""

        database = core.souldigger.db if core.souldigger is not None else None
        first_start = None

        if database is not None and database.is_open:
            first_start = database.get_meta("first_start_at")

            if first_start is None:
                first_start = str(int(time.time()))
                database.set_meta("first_start_at", first_start)

        if first_start is None:
            return None

        return int(first_start) + int(config.sections["souldigger"]["own_minimum_grace_days"]) * DAY

    def get_own_grace_days_left(self, now=None):

        start = self.get_own_minimum_start()

        if start is None or self.is_disabled():
            return 0

        if now is None:
            now = time.time()

        return max(int((start - now + DAY - 1) // DAY), 0)

    @staticmethod
    def get_own_num_files():

        if core.shares is None:
            return None

        return core.shares.get_num_shared_files()

    def own_downloads_blocked(self, now=None):
        """You can't download until you share the minimum yourself, once the grace
        period is over."""

        if self.is_disabled():
            return False

        num_files = self.get_own_num_files()

        if num_files is None or num_files >= self.get_minimum():
            return False

        return self.get_own_grace_days_left(now) <= 0

    def _shares_ready(self, _successful):
        # The shared folders are still closed, with 0 files: they open in their own answer to this event, which comes
        # later
        events.invoke_main_thread(self._start_paused_downloads)

    def _start_paused_downloads(self):
        """Paused downloads start by themselves when you reach the minimum."""

        if core.downloads is None or self.own_downloads_blocked():
            return

        from pynicotine.transfers import TransferStatus

        paused = {
            download: None for download in core.downloads.transfers.values()
            if download.status == TransferStatus.NOT_ENOUGH_SHARED_FILES
        }

        if paused:
            core.downloads.retry_downloads(paused)
