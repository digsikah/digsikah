# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-FileCopyrightText: 2020-2025 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import annotations

from pynicotine.events import events


# Where a click on a notification takes you. A target is "place:argument"
NOTIFICATION_PLACES = ("uploads", "downloads", "person", "requests", "wishes", "url", "activity", "shares")


def make_target(place: str, argument: str = "") -> str:
    return f"{place}:{argument}"


def parse_target(target: str | None) -> tuple[str | None, str]:

    place, _separator, argument = (target or "").partition(":")

    if place not in NOTIFICATION_PLACES:
        return None, ""

    return place, argument


def show_note(message: str, is_error: bool = False) -> None:
    """Answers a click with the small note that fades away. The log line isn't on the screen, so what only goes to the
    log is never seen. From any thread."""

    events.emit_main_thread("souldigger-note", message, is_error)


class Notifications:
    __slots__ = ()

    def show_notification(self, message: str, title=None, target: str | None = None,
                          high_priority: bool = False) -> None:
        events.emit("show-notification", message, title=title, target=target, high_priority=high_priority)

    def show_chatroom_notification(self, room_name: str, message, title=None, high_priority: bool = False) -> None:
        events.emit("show-chatroom-notification", room_name, message, title=title, high_priority=high_priority)

    def show_download_notification(self, message: str, title=None, high_priority: bool = False) -> None:
        events.emit("show-download-notification", message, title=title, high_priority=high_priority)

    def show_private_chat_notification(self, username: str, message: str, title=None) -> None:
        events.emit("show-private-chat-notification", username, message, title=title)

    def show_search_notification(self, search_token: str, message: str, title=None) -> None:
        events.emit("show-search-notification", search_token, message, title=title)

    def show_upload_notification(self, message: str, title=None, username: str | None = None) -> None:
        events.emit("show-upload-notification", message, title=title, username=username)
