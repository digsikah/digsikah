# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The wishes in Search: their data and Import / Export, and the bar of a wish open as a tab of results."""

import os

from gi.repository import Gtk

from pynicotine.core import core
from pynicotine.events import events
from pynicotine.gtkgui.widgets.dialogs import OptionDialog
from pynicotine.gtkgui.widgets.filechooser import FileChooser
from pynicotine.gtkgui.widgets.filechooser import FileChooserSave
from pynicotine.gtkgui.widgets.popupmenu import PopupMenu
from pynicotine.gtkgui.widgets.sdnote import show_error_note
from pynicotine.gtkgui.widgets.sdnote import show_note
from pynicotine.gtkgui.widgets.sdnote import show_saved_note
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.logfacility import log
from pynicotine.sddates import format_time_ago
from pynicotine.sdwishes import ACTIVE_STATES
from pynicotine.sdwishes import DOWNLOADED
from pynicotine.sdwishes import FOUND
from pynicotine.sdwishes import PENDING
from pynicotine.sdwishes import QUALITIES
from pynicotine.sdwishes import QUALITY_ANY
from pynicotine.sdwishes import KIND_TEXT
from pynicotine.sdwishes import get_kind
from pynicotine.sdwishes import get_label
from pynicotine.sdwishes import is_unlocked_only
from pynicotine.sdwishes import parse_wishes_text
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import human_percent
from pynicotine.utils import humanize


def get_quality_labels():
    return {
        "any": _("Any"),
        "mp3_320": _("320 or more"),
        "flac": _("Lossless")  # FLAC, WAV, AIFF, ALAC... (any lossless file)
    }


def search_now_and_tell(query):

    if core.users.login_status == UserStatus.OFFLINE:
        show_error_note(_("You're not connected. Connect and try again."))
        return

    core.wishes.search_now(query)
    show_note(_("Searching…"))


def remove_and_tell(query, flyout=None):

    removed = core.wishes.remove(query)

    if removed is not None:
        show_note(_("Wish removed"), undo=lambda: core.wishes.put_back(removed), flyout=flyout)


class WishesData:
    """What the old Wishes page held that is still used, without the page. The wishes are in the ★ Wishes flyout and
    a wish opens as a tab of results with its own bar (WishBar); this keeps their data, their status texts and
    Import / Export."""

    def __init__(self, searches):

        self.searches = searches
        self.window = searches.window
        self.application = self.window.application

    # Data #

    @staticmethod
    def get_database():

        souldigger = core.souldigger

        if souldigger is not None and souldigger.db is not None and souldigger.db.is_open:
            return souldigger.db

        return None

    def get_wishes(self):

        database = self.get_database()
        return database.get_wishes() if database is not None else []

    def get_download_folder(self, query):
        """The folder in Downloads of a wish you already have."""

        database = self.get_database()
        row = database.get_wish(query) if database is not None else None
        return core.activity.get_wish_folder(row) if row is not None else ""

    def get_list_detail(self, row):
        """What a wish has to tell in the flyout of Wishes, where found and searched ones are in groups: who has the
        found one, and why another is taking long (only locked, slow). Nothing for one that is searched as usual."""

        if row["state"] == FOUND:
            if not row["source_user"] and not core.wishes.get_sources(row["query"]):
                # Who had it went away with an earlier session; a click searches it again
                return _("Open it to see who has it")

            return self.get_status_text(row)

        if row["state"] == DOWNLOADED:
            return self.get_status_text(row)

        num_locked = core.wishes.get_status(row)[1] if is_unlocked_only(row) else 0

        if num_locked:
            return ngettext("Only locked (%s user)", "Only locked (%s users)", num_locked) % humanize(num_locked)

        return self.get_status_text(row) if core.wishes.is_slow(row) else ""

    def get_status_text(self, row):

        state = row["state"]

        if state == PENDING:
            if is_unlocked_only(row):
                _num_users, num_locked = core.wishes.get_status(row)

                if num_locked:
                    # Somebody has it, but only with a lock, and you want it without one
                    return ngettext("Only locked (%s user) · we keep searching",
                                    "Only locked (%s users) · we keep searching", num_locked) % humanize(num_locked)

            if core.wishes.is_slow(row):
                return _("Slow · once a day")

            if row["last_search_at"]:
                return _("Searching · %s") % format_time_ago(row["last_search_at"])

            return _("Waiting to search")

        if state == FOUND:
            if row["source_user"]:
                progress = core.wishes.get_progress(row)

                if progress is not None and progress < 1:
                    return _("Downloading · %s") % human_percent(int(progress * 100))

                return _("Downloading")

            sources = core.wishes.get_sources(row["query"])

            if not sources:
                # Found in an earlier session: who had it went away with that session's results, and opening the tab
                # searches it again
                return _("Found · looking again for who has it…")

            if is_unlocked_only(row) and any(source.is_sure for source in sources):
                num_users, _num_locked = core.wishes.get_status(row)

                if num_users:
                    return ngettext("Found unlocked · %s user", "Found unlocked · %s users",
                                    num_users) % humanize(num_users)

            if all(source.locked for source in sources):
                return _("Locked")

            if not any(source.is_sure for source in sources):
                # It isn't downloaded by itself, even if you asked for that
                return _("It may not be this one: take a look")

            num_users = len({source.username for source in sources})
            return ngettext("%s user has it", "%s users have it", num_users) % humanize(num_users)

        if state == DOWNLOADED:
            return _("Downloaded %s") % format_time_ago(row["done_at"])

        return _("Discarded by you %s") % format_time_ago(row["done_at"])

    # Import and export #

    def on_import(self, *_args):

        FileChooser(
            application=self.application,
            title=_("Import Wishes"),
            callback=self.on_import_file_selected
        ).present()

    def on_import_file_selected(self, selected_file_paths, _data):

        file_path = next(iter(selected_file_paths), None)

        if not file_path:
            return

        try:
            with open(file_path, encoding="utf-8-sig", errors="replace") as file_handle:
                wishes = parse_wishes_text(file_handle.read())

        except OSError as error:
            log.add(_("Cannot read %(path)s: %(error)s"), {"path": file_path, "error": error})
            show_error_note(_("Couldn't open “%s”. Check that the file is still there.") % os.path.basename(file_path))
            return

        database = self.get_database()
        new_wishes = [wish for wish in wishes if database is not None and database.get_wish(wish) is None]

        if not new_wishes:
            OptionDialog(
                application=self.application,
                title=_("Import Wishes"),
                message=_("%s has no new wishes.") % os.path.basename(file_path),
                buttons=[("ok", _("_OK"))]
            ).present()
            return

        num_existing = len(wishes) - len(new_wishes)
        message = ngettext("%(file)s · %(num)s wish", "%(file)s · %(num)s wishes", len(wishes)) % {
            "file": os.path.basename(file_path), "num": humanize(len(wishes))}

        if num_existing:
            message += "\n" + ngettext("%s is already on your list.", "%s are already on your list.",
                                       num_existing) % humanize(num_existing)

        OptionDialog(
            application=self.application,
            title=_("Import Wishes"),
            message=message,
            long_message=(_("We don't connect to Discogs: we only read the CSV file you exported from it.")
                          if file_path.lower().endswith(".csv") else None),
            option_label=_("“Download automatically” for all imported wishes"),
            buttons=[
                ("cancel", _("_Cancel")),
                ("ok", ngettext("Add %s wish", "Add %s Wishes", len(new_wishes)) % humanize(len(new_wishes)))
            ],
            callback=self.on_import_response,
            callback_data=new_wishes
        ).present()

    def on_import_response(self, dialog, response_id, wishes):

        if response_id != "ok":
            return

        num_added = core.wishes.import_wishes(wishes, auto_download=bool(dialog.get_option_value()))
        show_note(ngettext("%s wish added", "%s wishes added", num_added) % humanize(num_added))

    def on_export(self, *_args):

        FileChooserSave(
            application=self.application,
            title=_("Export Wishes"),
            callback=self.on_export_file_selected,
            initial_file="souldigger-wishes.csv"
        ).present()

    @staticmethod
    def on_export_file_selected(selected_file_paths, _data):

        file_path = next(iter(selected_file_paths), None)

        if not file_path:
            return

        try:
            with open(file_path, "w", encoding="utf-8") as file_handle:
                file_handle.write(core.wishes.export_wishes())

        except OSError as error:
            log.add(_("Cannot write %(path)s: %(error)s"), {"path": file_path, "error": error})
            show_saved_note(False)
            return

        show_saved_note(True)


class WishBar:
    """The bar on top of a tab of results whose search is a wish: its state, minimum quality, Download by itself,
    search now and remove, next to what it found."""

    def __init__(self, page):

        self.page = page
        self.query = None
        self.updating = False

        self.widget = Gtk.Box(spacing=12, visible=False)
        add_css_class(self.widget, "sd-card-toolbar")
        add_css_class(self.widget, "sd-wish-bar")

        star = Gtk.Image(icon_name="sd-star-symbolic", valign=Gtk.Align.CENTER)
        add_css_class(star, "accent")
        self.widget.append(star)
        title = Gtk.Label(label=_("Wish"), valign=Gtk.Align.CENTER)
        add_css_class(title, "accent")
        self.widget.append(title)
        # The state, in full; the conditions in one grey line and Edit Wish, which opens the same window the wish was
        # made with. The record isn't repeated: the field and the tab already say it
        self.status = Gtk.Label(xalign=0, ellipsize=3, hexpand=True, valign=Gtk.Align.CENTER)  # EllipsizeMode.END
        add_css_class(self.status, "sd-t2")
        self.widget.append(self.status)

        self.conditions = Gtk.Label(xalign=1, ellipsize=3, valign=Gtk.Align.CENTER)
        add_css_class(self.conditions, "sd-t2")
        self.widget.append(self.conditions)

        edit_button = Gtk.Button(valign=Gtk.Align.CENTER)
        edit_content = Gtk.Box(spacing=8)
        edit_content.append(Gtk.Image(icon_name="sd-edit-symbolic"))
        edit_content.append(Gtk.Label(label=_("Edit Wish")))
        edit_button.set_child(edit_content)
        edit_button.connect("clicked", self.on_edit)
        self.widget.append(edit_button)

        menu_button = Gtk.MenuButton(icon_name="sd-more-symbolic", valign=Gtk.Align.CENTER, tooltip_text=_("More"))
        self.menu = PopupMenu(page.window.application)
        self.menu.add_items(
            ("#" + _("Search now"), self.on_search_now),
            ("", None),
            ("#" + _("Remove wish"), self.on_remove)
        )
        self.menu.update_model()
        self.menu.set_menu_button(menu_button)
        self.widget.append(menu_button)

        events.connect("souldigger-wishes-changed", self.on_wishes_changed)

    def destroy(self):
        self.menu.destroy()
        events.disconnect("souldigger-wishes-changed", self.on_wishes_changed)

    def get_row(self):

        wishes = getattr(core, "wishes", None)
        database = wishes.db if wishes is not None else None

        if database is None:
            return None

        row = database.get_wish(self.page.text)

        if row is None or row["state"] not in ACTIVE_STATES or not core.search.is_wish(self.page.text):
            return None

        return row

    def update(self):

        row = self.get_row()
        self.widget.set_visible(row is not None)

        if row is None:
            return False

        self.query = row["query"]
        self.row = row
        wishes_data = self.page.searches.wishes_data
        status = wishes_data.get_status_text(row) if wishes_data is not None else _("Searching every few minutes")
        self.status.set_label("· " + status)
        self.status.set_tooltip_text(get_label(row) if get_kind(row) != KIND_TEXT else None)

        # The same names as the wish window
        conditions = []

        if row["min_quality"] in QUALITIES and row["min_quality"] != QUALITY_ANY:
            conditions.append(get_quality_labels()[row["min_quality"]])

        if is_unlocked_only(row):
            conditions.append(_("Only if it's unlocked"))

        if row["auto_download"]:
            conditions.append(_("Download automatically"))

        self.conditions.set_label(" · ".join(conditions))
        self.conditions.set_visible(bool(conditions))
        return True

    def on_wishes_changed(self, query=None, *_args):  # pylint: disable=keyword-arg-before-vararg

        if query is None or query == self.page.text:
            self.page.update_wish_button()

    def on_edit(self, *_args):

        from pynicotine.gtkgui.sdwishdialog import open_to_edit  # pylint: disable=import-outside-toplevel

        row = self.get_row()

        if row is not None:
            open_to_edit(self.page.window, row)

    def on_search_now(self, *_args):

        if self.query:
            search_now_and_tell(self.query)

    def on_remove(self, *_args):

        if self.query:
            remove_and_tell(self.query)
