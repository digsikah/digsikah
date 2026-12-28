# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Restore a Backup: choose the file, see what it has, and Digsikah restarts with it."""

import os
import sqlite3

from pynicotine import sdbackup
from pynicotine import sdrestart
from pynicotine.config import config
from pynicotine.core import core
from pynicotine.gtkgui.widgets.dialogs import MessageDialog
from pynicotine.gtkgui.widgets.dialogs import OptionDialog
from pynicotine.gtkgui.widgets.filechooser import FileChooser
from pynicotine.sddates import format_date
from pynicotine.sddb import DatabaseError
from pynicotine.sddb import NewerDatabaseError
from pynicotine.sddb import SouldiggerDatabase
from pynicotine.utils import encode_path
from pynicotine.utils import humanize


def choose_backup(application):

    folder_path = core.souldigger.get_backup_folder()

    # The chooser would create the folder of a disk that isn't there
    if not os.path.isdir(encode_path(folder_path)) or not SouldiggerDatabase.list_backups(folder_path):
        folder_path = None

    FileChooser(
        application=application,
        title=_("Choose a backup"),
        initial_folder=folder_path,
        callback=lambda selected, _data: show_backup(application, next(iter(selected), None))
    ).present()


def get_summary_text(summary):
    """What comes back, a line for each thing. What isn't in the backup isn't said."""

    lines = []

    for count, text in (
        (summary.shared_folders, ngettext("%s shared folder", "%s shared folders", summary.shared_folders)),
        (summary.locks, ngettext("%s folder or file with a lock", "%s folders or files with a lock", summary.locks)),
        (summary.following, ngettext("%s person you follow", "%s people you follow", summary.following)),
        (summary.wishes, ngettext("%s wish", "%s wishes", summary.wishes))
    ):
        if count:
            lines.append("• " + text % humanize(count))

    lines.append("• " + (_("History, groups, notes, bans and settings") if summary.has_settings
                         else _("History, groups, notes and bans")))
    return "\n".join(lines)


def show_backup(application, file_path):

    if not file_path:
        return

    try:
        summary = sdbackup.prepare(file_path, config)

    except NewerDatabaseError:
        _show_error(application, _("This backup is from a newer version of Digsikah. Install the latest one and try "
                                   "again."))
        return

    except DatabaseError:
        _show_error(application, _("This file isn't a Digsikah backup, or it's damaged. Choose one of the “.db” files "
                                   "in your backup folder."))
        return

    except (OSError, sqlite3.Error) as error:
        _show_error(application, _("We couldn't read this file: %s") % error)
        return

    paragraphs = [get_summary_text(summary)]

    if not summary.has_settings:
        paragraphs.append(_("It's from an earlier version, without your settings: you'll need to choose your shared "
                            "folders again. The locks only work if the folders are in the same place as before."))

    if core.souldigger.db is not None and core.souldigger.db.has_data():
        paragraphs.append(_("It replaces what you have now, and we make a backup of that first. Your music isn't "
                            "touched."))

    if summary.has_settings and summary.login != config.sections["server"]["login"]:
        paragraphs.append(_("Passwords aren't saved in backups: you'll need to type yours again."))

    dialog = OptionDialog(
        application=application,
        title=_("Restore the backup from %s?") % format_date(summary.time),
        message="\n\n".join(paragraphs),
        buttons=[("cancel", _("_Cancel")), ("ok", _("Restore and restart"))],
        callback=lambda _dialog, _response_id, _data: restore(application, summary)
    )
    # However it closes. Accepted, the copy isn't there any more
    dialog.widget.connect("close-request", lambda *_args: sdbackup.cancel(config) and False)
    dialog.present()


def restore(application, summary):

    db = core.souldigger.db

    # So that you can go back. The oldest ones stay too: the one you chose may be among them
    if db is not None and db.has_data() and core.souldigger.backup_now(remove_old=False) is None:
        _show_error(application, _("We couldn't make a backup of what you have now, so nothing has changed. Check "
                                   "the backup folder in Settings › Tools."))
        return

    try:
        sdbackup.accept(summary, config)

    except (OSError, sqlite3.Error) as error:
        _show_error(application, _("The backup couldn't be restored, and nothing has changed: %s") % error)
        return

    sdrestart.request()
    core.quit()


def _show_error(application, message):
    MessageDialog(application=application, title=_("Restore a backup"), message=message).present()
