# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Wishing for a record (an album or a song), with its conditions in sight before saving it. From a locked result
(Tell me when it's unlocked), from a search that found nothing you can download, or by hand (New in the flyout of
Wishes)."""

from gi.repository import Gtk

from pynicotine.core import core
from pynicotine.gtkgui.widgets.dialogs import Dialog
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_finish
from pynicotine.gtkgui.widgets.sddropdown import create_dropdown
from pynicotine.gtkgui.widgets.sdnote import show_note
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.sdwishes import KIND_ALBUM
from pynicotine.sdwishes import KIND_ANY
from pynicotine.sdwishes import KIND_TRACK
from pynicotine.sdwishes import QUALITIES
from pynicotine.sdwishes import QUALITY_ANY
from pynicotine.sdwishes import get_kind
from pynicotine.sdwishes import is_unlocked_only
from pynicotine.sdwishes import record_query
from pynicotine.utils import human_duration_approx

DEFAULT_WISHLIST_INTERVAL = 12 * 60  # What the server almost always says (WishlistInterval, code 104)


def get_turn_interval(num_wishes):
    """How often each wish is searched: the server lets us search one wish at a time, taking turns."""

    search = getattr(core, "search", None)
    interval = (search.wishlist_interval if search is not None else 0) or DEFAULT_WISHLIST_INTERVAL
    return interval * max(num_wishes, 1)


def get_num_active_wishes():

    from pynicotine.sdwishes import ACTIVE_STATES  # pylint: disable=import-outside-toplevel

    wishes = getattr(core, "wishes", None)
    database = wishes.db if wishes is not None else None

    if database is None:
        return 0

    return sum(1 for row in database.get_wishes() if row["state"] in ACTIVE_STATES)


def get_turns_text(num_wishes=None):
    """The line that says how often wishes are searched: one every 12 minutes, taking turns."""

    if num_wishes is None:
        num_wishes = get_num_active_wishes()

    every = human_duration_approx(get_turn_interval(1))

    if num_wishes <= 1:
        return _("We search for one wish every %s.") % every

    return _("We search for one wish every %(every)s, taking turns: with %(num)s, each one about every "
             "%(each)s.") % {"every": every, "num": num_wishes,
                             "each": human_duration_approx(get_turn_interval(num_wishes))}


class WishDialog(Dialog):

    def __init__(self, window, kind=KIND_ANY, artist="", title="", min_quality=QUALITY_ANY, unlocked_only=False,
                 auto_download=False, search_text=None, edit_query=None):

        from pynicotine.gtkgui.wishes import get_quality_labels  # pylint: disable=import-outside-toplevel

        self.window = window
        self.kind = kind
        self.search_text = search_text
        self.edit_query = edit_query

        if edit_query:
            # The conditions of a wish you already have, from Edit Wish in its bar. The record itself is what is
            # searched: changing it would be another wish
            dialog_title = _("Edit Wish")
            title_label = _("Album") if kind == KIND_ALBUM else _("Song") if kind == KIND_TRACK else _("Album or song")
        elif kind == KIND_ALBUM:
            dialog_title = _("Wish for this album")
            title_label = _("Album")
        elif kind == KIND_TRACK:
            dialog_title = _("Wish for this song")
            title_label = _("Song")
        else:
            dialog_title = _("New wish")
            title_label = _("Album or song")

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_bottom=0, margin_start=24,
                      margin_end=24, width_request=440)
        heading = Gtk.Label(label=dialog_title, xalign=0)
        add_css_class(heading, "sd-dialog-title")
        box.append(heading)

        self.artist_entry = self._add_field(box, _("Artist"), artist)
        self.title_entry = self._add_field(box, title_label, title)

        quality_labels = get_quality_labels()
        self.quality = create_dropdown([quality_labels[key] for key in QUALITIES])
        self.quality.set_halign(Gtk.Align.START)
        self.quality.set_selected(QUALITIES.index(min_quality) if min_quality in QUALITIES else 0)
        self._add_caption(box, _("Minimum quality")).set_margin_top(8)
        box.append(self.quality)

        self.unlocked_check = Gtk.CheckButton(label=_("Only if it's unlocked"), active=unlocked_only,
                                              tooltip_text=_("Someone who has it locked doesn't count: we keep "
                                                             "searching until someone has it without a lock"))
        self.unlocked_check.set_margin_top(8)
        box.append(self.unlocked_check)
        # As the bar of the wish
        self.auto_check = Gtk.CheckButton(label=_("Download automatically"), active=auto_download)
        box.append(self.auto_check)

        explanation = Gtk.Label(
            label=_("We search for it on our own, taking turns with your other wishes (now about every %s). "
                    "We'll tell you when someone has it as you asked.")
            % human_duration_approx(get_turn_interval(get_num_active_wishes() + (0 if edit_query else 1))),
            xalign=0, wrap=True, max_width_chars=56)
        add_css_class(explanation, "sd-t2")
        explanation.set_margin_top(8)
        box.append(explanation)

        cancel_button = Gtk.Button(label=_("Cancel"))
        cancel_button.connect("clicked", lambda *_args: self.close())
        self.save_button = Gtk.Button(label=_("Save") if edit_query else _("Save wish"))
        add_css_class(self.save_button, "suggested-action")
        self.save_button.connect("clicked", self.on_save)

        footer = Gtk.Box()
        add_css_class(footer, "dialog-action-box")
        add_css_class(footer, "sd-dialog-footer")
        action_area = Gtk.Box(hexpand=True, halign=Gtk.Align.END)
        add_css_class(action_area, "dialog-action-area")
        # The main button first and cancelling last, as in every dialog
        action_area.append(self.save_button)
        action_area.append(cancel_button)
        footer.append(action_area)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        content.append(box)
        content.append(footer)

        super().__init__(
            application=window.application,
            content_box=content,
            default_button=self.save_button,
            title=dialog_title,
            resizable=False
        )
        sd_content_dialog_finish(self)

        for entry in (self.artist_entry, self.title_entry):
            entry.connect("changed", self.on_changed)
            entry.connect("activate", self.on_save)

        if edit_query:
            for entry in (self.artist_entry, self.title_entry):
                entry.set_sensitive(False)

        self.on_changed()

    @staticmethod
    def _add_caption(box, text):

        caption = Gtk.Label(label=text, xalign=0)
        add_css_class(caption, "sd-t2")
        box.append(caption)
        return caption

    def _add_field(self, box, caption, text):

        self._add_caption(box, caption)
        entry = Gtk.Entry(text=text, hexpand=True)
        box.append(entry)
        return entry

    def on_changed(self, *_args):
        # A record needs its title; the artist helps to tell it apart, but some records have none ("Various")
        self.save_button.set_sensitive(bool(self.title_entry.get_text().strip()
                                            and record_query(self.artist_entry.get_text(),
                                                             self.title_entry.get_text())))

    def on_save(self, *_args):

        if not self.save_button.get_sensitive():
            return

        if self.edit_query:
            core.wishes.set_min_quality(self.edit_query, QUALITIES[self.quality.get_selected()])
            core.wishes.set_unlocked_only(self.edit_query, self.unlocked_check.get_active())
            core.wishes.set_auto_download(self.edit_query, self.auto_check.get_active())
            self.close()
            return

        query = core.wishes.add_record(
            self.artist_entry.get_text(), self.title_entry.get_text(), kind=self.kind,
            min_quality=QUALITIES[self.quality.get_selected()], unlocked_only=self.unlocked_check.get_active(),
            auto_download=self.auto_check.get_active(), search_text=self.search_text)

        self.close()

        if query:
            show_note(_("Added to your Wishes"))

        if query and getattr(self.window, "search", None) is not None:
            self.window.search.update_wish_button(query)


def open_to_edit(window, row):
    """Edit Wish, from the bar of an open wish or from its row in the flyout of Wishes."""

    WishDialog(window, kind=get_kind(row), artist=row["artist"] or "", title=row["title"] or row["query"],
               min_quality=row["min_quality"] if row["min_quality"] in QUALITIES else QUALITY_ANY,
               unlocked_only=is_unlocked_only(row), auto_download=bool(row["auto_download"]),
               edit_query=row["query"]).present()


def open_for_text(window, text, search_text=None, records=(), unlocked_only=False):
    """Save as wish from a search: the record of a result if the search was for it (its artist and title
    are among the searched words), or the artist of the results it names; otherwise the text, split at " - " when
    it has one (sdwishes.guess_wish_from_records)."""

    from pynicotine.sdwishes import guess_wish_from_records  # pylint: disable=import-outside-toplevel

    kind, artist, title = guess_wish_from_records(text, records)
    WishDialog(window, kind=kind, artist=artist, title=title, search_text=search_text,
               unlocked_only=unlocked_only).present()
