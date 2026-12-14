# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The state of the connection and the transfers in a few words, and pausing the downloads: for the quick access
of the tray (D-452) and the command palette (D-454). The Home page that used them first (D-447) is parked
(Víctor, 12-12), its code in the project's codi-aparcat/inici-d447."""

from pynicotine.core import core
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import human_speed


def describe_connection(window=None):
    """«Connected as víctor», in the quick access of the tray (D-452). While it tries again on its own,
    «Reconnecting…», as the strip at the top of the window and the status bar."""

    status = core.users.login_status

    if status == UserStatus.OFFLINE:
        if getattr(getattr(window, "sd_chrome", None), "offline_connecting", False):
            return _("Reconnecting…")

        return _("You're not connected")

    if status == UserStatus.AWAY:
        return _("Connected as %s · away") % core.users.login_username

    return _("Connected as %s") % core.users.login_username


def describe_person_status(status, window=None):
    """«Online now», «Away» or «Offline» for someone; while you're not connected nobody's status is known,
    so it says what your connection is doing instead, as Telegram's «Waiting for network…»."""

    if core.users is None or core.users.login_status == UserStatus.OFFLINE:
        return describe_connection(window)

    return {UserStatus.ONLINE: _("Online now"), UserStatus.AWAY: _("Away")}.get(status, _("Offline"))


def describe_unreachable(username, is_offline=False):
    """Why we couldn't ask someone for something, as a title and a line in plain words. Shared by their Folders
    and, later, by «Why isn't it downloading?» (D-556), so both say the same."""

    if is_offline:
        return (_("%s isn't connected") % username,
                _("Try again when they're back: their dot turns green when they connect."))

    return (_("%s isn't answering") % username,
            _("Their port may be closed, or they may have just left. Try again in a while."))


def _get_waiting_statuses():

    from pynicotine.transfers import TransferStatus  # pylint: disable=import-outside-toplevel
    return {TransferStatus.QUEUED, TransferStatus.QUEUED_PRIORITIZED, TransferStatus.QUEUED_PRIVILEGED,
            TransferStatus.GETTING_STATUS}


def describe_transfers(transfers):
    """«2 in progress at 1.2 MB/s · 5 waiting», for the downloads or the uploads."""

    from pynicotine.transfers import TransferStatus  # pylint: disable=import-outside-toplevel

    waiting = _get_waiting_statuses()
    values = list(transfers.transfers.values()) if transfers is not None else []
    running = [transfer for transfer in values if transfer.status == TransferStatus.TRANSFERRING]
    num_waiting = sum(1 for transfer in values if transfer.status in waiting)
    speed = sum(transfer.speed or 0 for transfer in running)

    if not running and not num_waiting:
        return _("Nothing on its way")

    return _("%(running)s in progress at %(speed)s · %(waiting)s waiting") % {
        "running": len(running), "speed": human_speed(speed), "waiting": num_waiting}


def has_downloads_on_their_way():

    from pynicotine.transfers import TransferStatus  # pylint: disable=import-outside-toplevel

    on_their_way = _get_waiting_statuses() | {TransferStatus.TRANSFERRING}
    return any(transfer.status in on_their_way
               for transfer in (core.downloads.transfers.values() if core.downloads is not None else []))


def pause_downloads():
    """Stops the downloads on their way; they stay in the list, to resume them (also the command palette)."""

    from pynicotine.transfers import TransferStatus  # pylint: disable=import-outside-toplevel

    on_their_way = {TransferStatus.TRANSFERRING, TransferStatus.QUEUED, TransferStatus.QUEUED_PRIORITIZED,
                    TransferStatus.QUEUED_PRIVILEGED, TransferStatus.GETTING_STATUS}
    downloads = {transfer: None for transfer in core.downloads.transfers.values()
                 if transfer.status in on_their_way}
    core.downloads.abort_downloads(downloads)
