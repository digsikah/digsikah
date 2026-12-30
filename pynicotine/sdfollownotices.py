# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Telling someone that you follow them. Soulseek has no such thing, so it's a message between two Digsikah clients.

Whoever follows knows it beforehand: the note that confirms the click says so for ten seconds, with a button not to
tell, and nothing is sent until then. Each person is told once, whatever you do later; people you already followed are
never told. If they aren't online, it waits until they are, while you still follow them.

What arrives only shows a line in the bell. Anyone can connect to us with someone else's username, so it counts once the
address is the one the server gives for that user. At home, two computers behind the same router see each other with a
local address, and the server gives your own."""

import time

from ipaddress import ip_address as parse_ip_address

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.sddb import try_to_save
from pynicotine.slskmessages import DigsikahMessage
from pynicotine.slskmessages import UserStatus


class FollowNotices:
    __slots__ = ("_held", "_sent", "_unverified", "_received", "_received_day")

    # A little more than the note is shown (sdnote.ACTION_TIME), to be in time for the last click
    HOLD_TIME = 11

    # An older version of Digsikah doesn't answer. After this, it isn't tried any more
    MAX_WAIT = 30 * 24 * 60 * 60

    # Many usernames cost nothing to whoever wants to bother: more than these a day don't get to the bell
    MAX_PER_ADDRESS = 3
    MAX_PER_DAY = 50
    MAX_UNVERIFIED = 50

    def __init__(self):

        self._held = {}         # username: timer, while the note is shown
        self._sent = set()      # told since we connected: not again until the next time
        self._unverified = {}   # username: address it came from, until the server says theirs
        self._received = {}     # address (None: all of them): how many today
        self._received_day = None

        for event_name, callback in (
            ("digsikah-message", self._digsikah_message),
            ("peer-address", self._peer_address),
            ("quit", self._quit),
            ("remove-buddy", self.cancel),
            ("server-disconnect", self._server_disconnect),
            ("user-status", self._user_status)
        ):
            events.connect(event_name, callback)

    def _quit(self):
        self._held.clear()
        self._server_disconnect()

    def _server_disconnect(self, *_args):
        self._sent.clear()
        self._unverified.clear()

    @property
    def db(self):

        souldigger = core.souldigger

        if souldigger is None or souldigger.db is None or not souldigger.db.is_open:
            return None

        return souldigger.db

    @staticmethod
    def _is_unwanted(username):
        """Yourself, or someone you banned."""

        return (not username or username in {core.users.login_username, config.sections["server"]["login"]}
                or core.network_filter is not None and (
                    core.network_filter.is_user_banned(username) or core.network_filter.is_user_ignored(username)))

    # You follow someone #

    def can_tell(self, username):
        """Whether following them now would let them know."""

        db = self.db

        if (db is None or not config.sections["souldigger"]["follow_notices"] or self._is_unwanted(username)
                or not core.souldigger.uses_souldigger(username)):
            return False

        person = db.get_person(username)
        return person is None or person["follow_notice"] != db.FOLLOW_NOTICE_TOLD

    def tell(self, username):
        """You've just followed them. It goes out when the note that says so is gone."""

        self._stop_holding(username)
        self._held[username] = events.schedule(
            delay=self.HOLD_TIME, callback=self._hold_finished, callback_args=(username,))

    def cancel(self, username):
        """You'd rather not tell them, or you no longer follow them."""

        self._stop_holding(username)

        db = self.db
        person = db.get_person(username) if db is not None else None

        if person is not None and person["follow_notice"] == db.FOLLOW_NOTICE_WAITING:
            try_to_save(db.set_follow_notice, username, None)

    def _stop_holding(self, username):

        timer_id = self._held.pop(username, None)

        if timer_id is not None:
            events.cancel_scheduled(timer_id)

    def _hold_finished(self, username):

        # A timer that was already on its way when it was cancelled
        if self._held.pop(username, None) is None or not self.can_tell(username):
            return

        try_to_save(self.db.set_follow_notice, username, self.db.FOLLOW_NOTICE_WAITING)

        if core.users.statuses.get(username, UserStatus.OFFLINE) != UserStatus.OFFLINE:
            self._send(username)

    def _user_status(self, msg):

        if msg.status != UserStatus.OFFLINE:
            self._send(msg.username)

    def _send(self, username):

        db = self.db

        if db is None or username in self._sent or core.users.login_status == UserStatus.OFFLINE:
            return

        person = db.get_person(username)

        if person is None or person["follow_notice"] != db.FOLLOW_NOTICE_WAITING or not self.can_tell(username):
            return

        if not person["following"] or time.time() - (person["followed_at"] or 0) > self.MAX_WAIT:
            try_to_save(db.set_follow_notice, username, None)
            return

        self._sent.add(username)
        self._send_message(username, DigsikahMessage.FOLLOWS_YOU)

    @staticmethod
    def _send_message(username, kind):

        msg = DigsikahMessage(kind)
        # Who follows whom is for that person only
        msg.verified_only = True
        core.send_message_to_peer(username, msg)

    # Someone follows you #

    def _digsikah_message(self, msg):

        username = msg.username

        if self.db is None or self._is_unwanted(username):
            return

        if msg.kind == DigsikahMessage.FOLLOW_RECEIVED:
            if username in self._sent:
                try_to_save(self.db.set_follow_notice, username, self.db.FOLLOW_NOTICE_TOLD)

        elif msg.kind == DigsikahMessage.FOLLOWS_YOU:
            if msg.is_verified:
                self._followed_by(username, msg.addr.ip)

            elif len(self._unverified) < self.MAX_UNVERIFIED:
                self._unverified[username] = msg.addr.ip
                core.users.request_ip_address(username)

    def _peer_address(self, msg):

        ip_address = self._unverified.pop(msg.username, None)

        if ip_address is None:
            return

        is_at_home = msg.addr.ip == core.users.public_ip_address and parse_ip_address(ip_address).is_private

        if ip_address == msg.addr.ip or is_at_home:
            self._followed_by(msg.username, ip_address)

    def _is_too_many(self, ip_address):

        today = time.strftime("%Y-%m-%d")

        if self._received_day != today:
            self._received_day = today
            self._received.clear()

        if (self._received.get(ip_address, 0) >= self.MAX_PER_ADDRESS
                or self._received.get(None, 0) >= self.MAX_PER_DAY):
            return True

        for key in (ip_address, None):
            self._received[key] = self._received.get(key, 0) + 1

        return False

    def _followed_by(self, username, ip_address):

        db = self.db

        if db is None or self._is_unwanted(username):
            return

        person = db.get_person(username)

        if person is None or not person["follows_me"]:
            if self._is_too_many(ip_address) or not try_to_save(db.set_follows_me, username):
                return

            core.souldigger.user_seen_with_marker(username)
            core.activity.followed_by(username)

        self._send_message(username, DigsikahMessage.FOLLOW_RECEIVED)
