# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The activity center, the bell.

Everything worth knowing goes to the bell, and stays there 30 days. The switches of Settings › Notifications only
decide what also pops up in Windows. With Do Not Disturb, nothing pops up: it waits in the bell."""

import json
import os
import time

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.notifications import make_target
from pynicotine.sddates import format_date
from pynicotine.sddb import try_to_save
from pynicotine.sdtitles import get_folder_title
from pynicotine.utils import humanize

# Kinds of things, and whether they pop up in Windows by default
KIND_DEFAULTS = {
    "request": True,      # Access requests
    "wish": True,         # Wishes found
    "pm": True,           # Private messages
    "room": True,  # Someone writes your name in a room
    "upload": False,  # Someone starts downloading from you (it's in Uploads anyway)
    "done": True,         # Albums and songs finished
    "big": False,         # Someone downloads a lot from you at once
    "music": True,        # New music by an artist you chose
    "follow": True,       # Someone who uses Digsikah starts following you
    "send": True,         # Someone wants to send you a folder
    "watch": True,        # Someone you watch connects
    "version": True,      # New versions
    "network": False,     # Connection lost
    "leech": False        # Leechers blocked
}


def is_kind_enabled(kind):
    kinds = config.sections["notifications"].get("sd_kinds") or {}
    return bool(kinds.get(kind, KIND_DEFAULTS.get(kind, False)))


def is_do_not_disturb():
    return bool(config.sections["notifications"].get("sd_dnd"))


class Activity:
    __slots__ = ("_old_titles", "_pm_items", "_leech_days", "_leech_held", "_leech_timer_id",
                 "_last_follow_notice")

    # Notification grouping: after a Leecher blocked notice, the next ones wait this long and come together as one. They
    # arrive minutes apart, so a short wait wouldn't join them
    LEECH_NOTICE_WINDOW = 30 * 60

    # Several people may start following you at once. One pop-up; the others wait in the bell
    FOLLOW_NOTICE_WINDOW = 30 * 60

    # In the list, but they don't light the dot of the bell: many a day, and nothing for you to do
    QUIET_KINDS = ("leech",)

    def __init__(self):

        self._old_titles = {}
        self._pm_items = {}
        self._leech_days = set()
        self._leech_held = []
        self._leech_timer_id = None
        self._last_follow_notice = None

        for event_name, callback in (
            ("access-request-added", self._access_request_added),
            ("folder-download-finished", self._folder_download_finished),
            ("message-user", self._message_user),
            ("souldigger-backup-failed", self._backup_failed),
            ("souldigger-data-recovered", self._data_recovered),
            ("souldigger-file-checked", self._file_checked),
            ("souldigger-folder-error", self._folder_error),
            ("souldigger-wish-downloaded", self._wish_downloaded),
            ("souldigger-wish-found", self._wish_found)
        ):
            events.connect(event_name, callback)

    @property
    def db(self):

        souldigger = core.souldigger

        if souldigger is None or souldigger.db is None or not souldigger.db.is_open:
            return None

        return souldigger.db

    def add(self, kind, **data):

        db = self.db

        if db is None:
            return None

        item_ids = []

        if not try_to_save(lambda: item_ids.append(db.add_activity(kind, json.dumps(data)))):
            return None

        events.emit("souldigger-activity-added", item_ids[0], kind, data)
        return item_ids[0]

    def update(self, item_id, kind, **data):
        """An item that grows (more messages from the same person) becomes new again."""

        db = self.db

        if db is None:
            return

        try_to_save(db.update_activity, item_id, json.dumps(data))
        events.emit("souldigger-activity-added", item_id, kind, data)

    def get_items(self):

        db = self.db
        items = []

        for row in db.get_activity() if db is not None else ():
            try:
                data = json.loads(row["data"])

            except ValueError:
                data = {}

            items.append({"id": row["id"], "time": row["time"], "kind": row["kind"],
                          "seen": row["seen"] == db.ACTIVITY_READ, "data": data})

        self._add_old_titles(items)
        return items

    def _add_old_titles(self, items):
        """The lines of earlier versions only have the name of the folder. The history says which one it was at the
        other user, and that tells the artist."""

        old_items = {item["id"]: item["data"] for item in items
                     if item["kind"] == "done" and "title" not in item["data"] and item["data"].get("path")}

        if old_items.keys() - self._old_titles.keys():
            downloads = {}

            for row in self.db.get_recent_download_paths():
                downloads.setdefault(os.path.dirname(row["local_path"]), (row["virtual_path"], row["local_path"]))

            for item_id, data in old_items.items():
                virtual_path, local_path = downloads.get(data["path"].rstrip("\\/"), ("", ""))
                self._old_titles[item_id] = get_folder_title(
                    virtual_path.rpartition("\\")[0], [local_path] if local_path else (),
                    folder_name=data.get("folder", ""))

        for item_id, data in old_items.items():
            data["title"] = self._old_titles[item_id]

    def count_new(self):
        """What lights the dot of the bell: what came after you last opened it. Reading it is another thing, and each
        line has its own dot."""

        db = self.db
        return db.count_new_activity(except_kinds=self.QUIET_KINDS) if db is not None else 0

    def mark_noticed(self):
        """The bell was opened: its dot goes out, the lines stay unread. Kept after a restart."""

        db = self.db

        if db is not None:
            db.mark_activity_noticed()

    def mark_all_seen(self):

        db = self.db

        if db is not None:
            db.mark_activity_seen()
            self._pm_items.clear()
            events.emit("souldigger-activity-seen")

    def mark_seen(self, item_ids):
        """Opening one notification puts out its dot."""

        db = self.db
        item_ids = set(item_ids)

        if db is None or not item_ids:
            return

        db.mark_activity_items_seen(item_ids)

        # Later messages from that person start a new line, as after "Mark all as read"
        for username, (item_id, _count, _first) in list(self._pm_items.items()):
            if item_id in item_ids:
                del self._pm_items[username]

        events.emit("souldigger-activity-seen")

    # What goes to the bell #

    def _access_request_added(self, request_id):
        """The request is already in the bell (accessrequests.py); this is the pop-up."""

        db = self.db

        if db is None or not is_kind_enabled("request") or is_do_not_disturb():
            return

        request = db.get_access_request(request_id)

        if request is None:
            return

        # A request can grow with more things: the newest line is about the last one
        items = [item for item in self.get_items()
                 if item["kind"] == "request" and item["data"].get("request_id") == request_id]
        title = max(items, key=lambda item: item["id"])["data"].get("title") if items else None
        names = [title] if title else [
            item["name"] or os.path.basename(item["path"]) for item in db.get_access_request_items(request_id)]
        core.notifications.show_notification(
            _("Wants “%s”") % ", ".join(names) if names else "",
            title=_("%s asks you for access") % request["username"], target=make_target("requests"))

    def access_granted(self, username, virtual_path, folder):
        """Someone opened what you asked for. In the bell and, with Access requests on, a pop-up."""

        self.add("access_granted", user=username, path=virtual_path, folder=folder)

        if not is_kind_enabled("request") or is_do_not_disturb():
            return

        core.notifications.show_notification(
            _("You can download “%s” now") % folder,
            title=_("%s unlocked it for you") % username, target=make_target("person", username))

    def _wish_found(self, query):

        from pynicotine.sdwishes import get_label  # pylint: disable=import-outside-toplevel

        row = self.db.get_wish(query) if self.db is not None else None
        # Who has it as you asked (without a lock, if you asked for that)
        sources = core.wishes.get_sources(query, usable_for=row) if core.wishes is not None else []
        num_users = len({source.username for source in sources})
        label = get_label(row) if row is not None else query
        self.add("wish", query=query, label=label, users=num_users)

        if is_kind_enabled("wish") and not is_do_not_disturb():
            # The same place as the bell's line: the wish's results, where you download it from
            core.notifications.show_notification(label, title=_("Wish found"), target=make_target("wishes", query))

    def _wish_downloaded(self, query):

        from pynicotine.sdwishes import get_label  # pylint: disable=import-outside-toplevel

        # "Artist — Album", as Wish found says it, not the text we search with
        row = self.db.get_wish(query) if self.db is not None else None
        label = get_label(row) if row is not None else query
        folder_path = self.get_wish_folder(row) if row is not None else ""
        self.add("wish_done", query=query, label=label, path=folder_path)

        if is_kind_enabled("done") and not is_do_not_disturb():
            core.notifications.show_notification(
                label, title=_("Wish downloaded"), target=make_target("downloads", folder_path))

    @staticmethod
    def get_wish_folder(row):
        """Where the album you wished for was downloaded, so that a click selects it."""

        prefix = (row["source_folder"] or "") + "\\"

        return next((
            transfer.folder_path for transfer in core.downloads.transfers.values()
            if transfer.username == row["source_user"] and transfer.virtual_path.startswith(prefix)), "") or ""

    @staticmethod
    def get_folder_error_text(folder_path, is_full):
        """The title and what to do. The same words in the notice and in the bell."""

        if is_full:
            return (_("There's no space left on the disk"),
                    _("Your downloads don't fit. Free up some space and Digsikah will try again on its own."))

        return (_("Your downloads can't be saved"),
                _("Digsikah can't write in “%s”. Check that the disk is connected. It'll try again on its own.")
                % folder_path)

    def _folder_error(self, folder_path, is_full):

        self.add("disk", path=folder_path, is_full=is_full)

        if not is_do_not_disturb():
            title, text = self.get_folder_error_text(folder_path, is_full)
            core.notifications.show_notification(text, title=title, target=make_target("downloads"))

    @staticmethod
    def get_data_recovered_text(backup_time):
        """The title and what to do. The same words in the notice and in the bell."""

        title = _("Some of your data was damaged")

        if backup_time:
            return title, _("We've used the backup from %s for your history, wishes and locked folders. Check that "
                            "your folders are as you want them.") % format_date(backup_time)

        return title, _("There was no backup, so your history and wishes start again. Your folders are locked until "
                        "you decide who can download them.")

    def _data_recovered(self, backup_time):

        self.add("data", backup_time=backup_time)

        if not is_do_not_disturb():
            title, text = self.get_data_recovered_text(backup_time)
            core.notifications.show_notification(text, title=title, target=make_target("shares"))

    @staticmethod
    def get_backup_failed_text(folder_path):
        """The title and what to do. The same words in the notice and in the bell."""

        return (_("Your data hasn't been backed up for a while"),
                _("Digsikah can't write in “%s”. Check that the disk is connected and has space, or choose another "
                  "folder.") % folder_path)

    def _backup_failed(self, folder_path):

        self.add("backup", path=folder_path)

        if not is_do_not_disturb():
            title, text = self.get_backup_failed_text(folder_path)
            core.notifications.show_notification(text, title=title, target=make_target("activity"))

    def _folder_download_finished(self, folder_path, num_songs, is_album, title, is_wish=False):

        if is_wish:
            # "Wish downloaded" already says it
            return

        self.add("done", path=folder_path, num_songs=num_songs, is_album=is_album, title=title)

    def _file_checked(self, username, virtual_path, result):

        if result in {"suspect", "broken"}:
            folder_path, _separator, basename = virtual_path.rpartition("\\")
            self.add("check", result=result, user=username, file=basename,
                     folder=folder_path.rpartition("\\")[2])

    def _message_user(self, msg, queued_message=False):  # pylint: disable=unused-argument
        """Private messages sent while you weren't connected."""

        if msg.is_new_message or msg.username == core.users.login_username:
            return

        if core.privatechat is not None and core.privatechat.is_chat_request(msg.username):
            return

        item_id, count, first_time = self._pm_items.get(msg.username, (None, 0, None))
        count += 1
        sent_at = msg.timestamp or int(time.time())
        first_time = min(first_time or sent_at, sent_at)

        if item_id is None:
            item_id = self.add("pm", user=msg.username, count=count, first=first_time, last=sent_at)
        else:
            self.update(item_id, "pm", user=msg.username, count=count, first=first_time, last=sent_at)

        self._pm_items[msg.username] = (item_id, count, first_time)

    def followed_by(self, username):
        """Someone who uses Digsikah follows you now, and lets you know."""

        self.add("follow", user=username)

        if not is_kind_enabled("follow") or is_do_not_disturb():
            return

        now = time.monotonic()

        if self._last_follow_notice is not None and now - self._last_follow_notice < self.FOLLOW_NOTICE_WINDOW:
            return

        self._last_follow_notice = now
        core.notifications.show_notification(
            _("%s now follows you") % username, title=_("New follower"), target=make_target("person", username))

    def leecher_blocked(self, username, num_files, minimum):
        """Once a day per person."""

        key = (username, time.strftime("%Y-%m-%d"))

        if key in self._leech_days:
            return

        self._leech_days.add(key)
        self.add("leech", user=username, files=num_files, minimum=minimum)

        if not is_kind_enabled("leech") or is_do_not_disturb():
            return

        if self._leech_timer_id is not None:
            # One shown a moment ago: this one waits and goes with the others in one notice
            self._leech_held.append((username, num_files))
            return

        # A denied upload isn't in Uploads: their card, where you can let them through or ban them
        core.notifications.show_notification(
            self._get_leech_text(username, num_files),
            title=_("Leecher blocked"), target=make_target("person", username))
        self._leech_timer_id = events.schedule(delay=self.LEECH_NOTICE_WINDOW, callback=self._show_held_leechers)

    @staticmethod
    def _get_leech_text(username, num_files):
        return ngettext("%(user)s only shares %(num)s file: uploads denied",
                        "%(user)s only shares %(num)s files: uploads denied", num_files) % {
            "user": username, "num": humanize(num_files)}

    def _show_held_leechers(self):

        self._leech_timer_id = None
        held, self._leech_held = self._leech_held, []

        if not held or not is_kind_enabled("leech") or is_do_not_disturb():
            return

        if len(held) == 1:
            username, num_files = held[0]
            core.notifications.show_notification(
                self._get_leech_text(username, num_files),
                title=_("Leecher blocked"), target=make_target("person", username))
        else:
            core.notifications.show_notification(
                ngettext("%(num)s person who doesn't share: uploads denied",
                         "%(num)s people who don't share: uploads denied", len(held)) % {"num": humanize(len(held))},
                title=_("Leechers blocked"), target=make_target("activity"))

        # The next one waits again, so they never come one after another
        self._leech_timer_id = events.schedule(delay=self.LEECH_NOTICE_WINDOW, callback=self._show_held_leechers)
