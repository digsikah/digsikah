# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The state of the connection and the transfers in a few words, and pausing the downloads from the command
palette."""

import re

from pynicotine import sdsafety
from pynicotine.core import core
from pynicotine.i18n import elide_before_name
from pynicotine.sddates import format_clock
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import humanize


def describe_connection(window=None):
    """The line Connected as marta. While it tries again on its own,
    Reconnecting..., like the strip at the top of the window and the status bar."""

    status = core.users.login_status

    if status == UserStatus.OFFLINE:
        if getattr(getattr(window, "sd_chrome", None), "offline_connecting", False):
            return _("Reconnecting…")

        return _("You're not connected")

    if status == UserStatus.AWAY:
        return _("Connected as %s · away") % core.users.login_username

    return _("Connected as %s") % core.users.login_username


def describe_person_status(status, window=None):
    """Online now, Away or Offline for someone; while you're not connected nobody's status is known, so it says what
    your connection is doing instead, like Telegram's Waiting for network.... Nothing with None: the server hasn't said
    it yet, and Offline would be a guess."""

    if core.users is None or core.users.login_status == UserStatus.OFFLINE:
        return describe_connection(window)

    if status is None:
        return ""

    return {UserStatus.ONLINE: _("Online now"), UserStatus.AWAY: _("Away")}.get(status, _("Offline"))


def describe_unreachable(username, is_offline=False):
    """Why we couldn't ask someone for something, as a title and a line in plain words. Shared by their Folders and
    Why isn't it downloading?, so both say the same."""

    if is_offline and core.users.login_status == UserStatus.OFFLINE:
        # It isn't them
        return _("You're not connected"), _("Connect and try again.")

    if is_offline:
        return (_("%s isn't connected") % username,
                _("Try again when they're back: their dot turns green when they connect."))

    return (_("%s isn't answering") % username,
            _("Their port may be closed, or they may have just left. Try again in a while."))


def describe_empty_list(username):
    """(title, text) of the list of someone that came with nothing in it."""

    watched_user = core.users.watched.get(username)
    num_files = (watched_user.stats.num_files or 0) if watched_user is not None else 0

    if num_files:
        # Their profile says how many, from the server: without this, it looked like something had failed
        text = ngettext("Soulseek says they share %s file, but the list they sent you is empty.",
                        "Soulseek says they share %s files, but the list they sent you is empty.",
                        num_files) % humanize(num_files)
    else:
        text = _("Either they aren't sharing anything, or they share it only with some people.")

    return _("Their list is empty"), text


def show_unreachable(state, username, is_offline, retry_callback):
    """The screen (a StateView) of a list we couldn't get. Someone who's offline isn't an error: the grey folder, as
    beside a chat, not the warning sign. When it's you who isn't connected, it says so instead of blaming them; whoever
    shows it asks again on its own when you connect."""

    if core.users.login_status == UserStatus.OFFLINE:
        state.show_empty(describe_connection(), _("Their folders will be asked for as soon as you're connected."),
                         icon_name="sd-globe-symbolic")
        return

    title, text = describe_unreachable(username, is_offline)

    if is_offline:
        state.show_empty(title, text, icon_name="sd-folder-symbolic", button_label=_("Try again"),
                         callback=retry_callback)
    else:
        state.show_error(title, text, retry_callback=retry_callback)


def _get_waiting_statuses():

    from pynicotine.transfers import TransferStatus  # pylint: disable=import-outside-toplevel
    return {TransferStatus.QUEUED, TransferStatus.QUEUED_PRIORITIZED, TransferStatus.QUEUED_PRIVILEGED,
            TransferStatus.GETTING_STATUS}


def resumes_by_itself(transfer):
    """A download that moves, waits, or is tried again without you (their user comes back, the connection, a full
    disk…): what Pause stops."""

    from pynicotine.slskmessages import TransferRejectReason  # pylint: disable=import-outside-toplevel
    from pynicotine.transfers import TransferStatus  # pylint: disable=import-outside-toplevel

    return transfer.status in _get_waiting_statuses() | {
        TransferStatus.TRANSFERRING, TransferStatus.USER_LOGGED_OFF, TransferStatus.CONNECTION_CLOSED,
        TransferStatus.CONNECTION_TIMEOUT, TransferStatus.DOWNLOAD_FOLDER_ERROR, TransferStatus.LOCAL_FILE_ERROR,
        TransferStatus.NOT_ENOUGH_SHARED_FILES, TransferRejectReason.PENDING_SHUTDOWN,
        TransferRejectReason.FILE_READ_ERROR}


def pause_downloads():
    """Stops the downloads on their way, and those that would start later by themselves; they stay in the list, to
    resume them."""

    downloads = {transfer: None for transfer in core.downloads.transfers.values() if resumes_by_itself(transfer)}
    core.downloads.abort_downloads(downloads)


def resume_downloads():
    """The other half of Pause downloads in the command palette: the paused ones go on."""

    from pynicotine.transfers import TransferStatus  # pylint: disable=import-outside-toplevel

    downloads = {transfer: None for transfer in core.downloads.transfers.values()
                 if transfer.status == TransferStatus.PAUSED}
    core.downloads.retry_downloads(downloads)


def has_paused_downloads():

    from pynicotine.transfers import TransferStatus  # pylint: disable=import-outside-toplevel
    return any(transfer.status == TransferStatus.PAUSED for transfer in core.downloads.transfers.values())


def is_refused_by_lock(transfer):
    return core.accessrequests is not None and core.accessrequests.is_refused_by_lock(
        transfer.username, transfer.virtual_path, transfer.status)


def get_asked_minimum(status):
    """The files another Digsikah asks you to share before you download from them, from the reason it sends, always
    in English (LeechRules.get_deny_reason). 0 when it asks for something without saying how much; None if the
    status isn't that."""

    if status == "Share some files first":
        return 0

    match = re.fullmatch(r"Share at least (\d{1,9}) files", status or "")
    return int(match.group(1)) if match else None


def describe_refusal(status):
    """The same reason, short, for the Status column. None if it isn't one of ours."""

    minimum = get_asked_minimum(status)

    if minimum is None:
        return None

    return _("Asks for %s files") % humanize(minimum) if minimum else _("Asks you to share")


def explain_download(transfer):
    """Why isn't it downloading?: the cause in plain words, with what Soulseek already tells us, and what happens
    next. Returns (title, text, can_find_another_source, can_try_again), or None while it downloads or once it's
    finished. The texts for someone who doesn't answer are the same as in their Folders (describe_unreachable)."""

    from pynicotine.slskmessages import TransferRejectReason  # pylint: disable=import-outside-toplevel
    from pynicotine.transfers import TransferStatus  # pylint: disable=import-outside-toplevel

    status = transfer.status
    user = transfer.username

    if status in {None, TransferStatus.TRANSFERRING, TransferStatus.FINISHED}:
        return None

    if core.users is None or core.users.login_status == UserStatus.OFFLINE:
        return (_("You're not connected"),
                _("Nothing can download while you're not connected. Everything carries on when you connect."),
                False, False)

    if status in {TransferStatus.QUEUED, TransferStatus.QUEUED_PRIORITIZED, TransferStatus.QUEUED_PRIVILEGED}:
        downloads = core.downloads
        retry_time = None

        if downloads is not None and transfer.virtual_path in downloads.failed_users.get(user, {}):
            retry_time = downloads.get_queue_full_retry_time(user)

        if retry_time is not None:
            return (elide_before_name(_("%s's queue is full") % user, user),
                    _("They don't accept more files from you right now. We'll ask again on our own at %s.")
                    % format_clock(retry_time),
                    True, False)

        title = elide_before_name(_("You're in %s's queue") % user, user)

        if transfer.queue_position:
            text = _("You're number %s. It starts when your turn comes; the order is decided by who shares, "
                     "not by us.") % transfer.queue_position
        else:
            text = _("They haven't told us your place yet. It starts when your turn comes.")

        if status == TransferStatus.QUEUED_PRIVILEGED:
            text += " " + _("You have privileges, so you go ahead of most people.")

        return title, text, True, False

    if status == TransferStatus.GETTING_STATUS:
        return (_("Asking %s") % user,
                _("We're asking them for the file. If they don't answer, we'll tell you why here."),
                False, False)

    if status == TransferStatus.USER_LOGGED_OFF:
        return (_("%s isn't connected") % user,
                _("It carries on by itself when they connect again. If you'd rather not wait, look for the same "
                  "album from someone else."),
                True, False)

    if status in {TransferStatus.CONNECTION_CLOSED, TransferStatus.CONNECTION_TIMEOUT}:
        return (_("%s isn't answering") % user,
                _("Their port may be closed, or they may have just left. We try again on our own every few "
                  "minutes."),
                True, True)

    if status == TransferRejectReason.PENDING_SHUTDOWN:
        return (_("%s is closing their program") % user,
                _("We try again on our own every few minutes."),
                True, True)

    if status == TransferRejectReason.BANNED:
        return (_("%s doesn't let you download") % user,
                _("They have banned you, or they don't share with you. Waiting won't change it: look for "
                  "another source."),
                True, False)

    if status in {TransferRejectReason.TOO_MANY_FILES, TransferRejectReason.TOO_MANY_MEGABYTES}:
        return (elide_before_name(_("%s's queue is full") % user, user),
                _("They don't accept more files from you right now. Try again when some of yours have arrived."),
                True, True)

    if status == TransferRejectReason.DISALLOWED_EXTENSION:
        return (_("%s doesn't send this type of file") % user,
                _("Their program doesn't let this type through. Look for another source."),
                True, False)

    if is_refused_by_lock(transfer):
        if core.souldigger is not None and core.souldigger.uses_souldigger(user):
            # Their Digsikah keeps the request for them to answer
            return (_("%s has this file locked") % user,
                    _("They use Digsikah, so your request is waiting for them there. If they give you access, we'll "
                      "tell you."),
                    False, False)

        # What we know is that their program got the request and answered no. Soulseek doesn't say if they've seen it
        return (_("%s has this file locked") % user,
                _("Their program got your request and said no. We can't tell if they've seen it.") + "\n\n"
                + _("Write to them to ask for access. Or save the file as a wish, and we'll tell you when someone has "
                    "it unlocked."),
                False, False)

    if status == TransferRejectReason.FILE_NOT_SHARED:
        return (_("%s doesn't share this file any more") % user,
                _("They may have moved or deleted it, or it has a lock. Look for another source, or ask them in "
                  "a message."),
                True, False)

    if status == TransferRejectReason.FILE_READ_ERROR:
        return (elide_before_name(_("%s's program can't read the file") % user, user),
                _("The problem is on their computer. We try again on our own in a while."),
                True, True)

    if status in {TransferStatus.DOWNLOAD_FOLDER_ERROR, TransferStatus.LOCAL_FILE_ERROR}:
        return (_("The file can't be saved on your computer"),
                _("The disk may be full, or the downloads folder may be missing or read-only. Check it in "
                  "Settings › Downloads. We try again on our own in a while."),
                False, True)

    if status == TransferStatus.NOT_ENOUGH_SHARED_FILES:
        return (_("You share fewer files than your own minimum"),
                _("Your rule for sharing applies to you too. Share a folder, or lower the minimum in "
                  "Settings › Shared folders, and try again."),
                False, True)

    if status == TransferStatus.PAUSED:
        return (_("You paused it"), _("It waits until you resume it."), False, True)

    if status == TransferStatus.CANCELLED:
        # Yours are paused, never cancelled: it was at the other end
        return (_("%s stopped sending it") % user,
                _("They may have cancelled it, or their program may have closed. Try again, or look for another "
                  "source."),
                True, True)

    if status == TransferStatus.FILTERED and sdsafety.is_skipped_in_folders(transfer.virtual_path):
        return (_("Skipped because it's a program"),
                _("Programs and shortcuts are always skipped when you download a folder, because they can be "
                  "harmful. If you trust it, try again to download it anyway."), False, True)

    if status == TransferStatus.FILTERED:
        return (_("Skipped as a junk file"),
                _("It's one of the useless files that are skipped when you download a folder. Try again to download "
                  "it anyway."), False, True)

    minimum = get_asked_minimum(status)

    if minimum is not None:
        title = (_("%(user)s asks you to share at least %(num)s files") % {"user": user, "num": humanize(minimum)}
                 if minimum else _("%s asks you to share something first") % user)

        return (title,
                _("It's their rule, and it applies from the first day. Share a folder and try again, or look for "
                  "another source."),
                True, True)

    # Any other answer comes from the other program, word for word
    return (_("%s said no") % user,
            _("Their program answered: “%s”.") % status,
            True, True)
