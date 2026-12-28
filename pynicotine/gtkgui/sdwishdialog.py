# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Wishing for a record (an album or a song), or for something that isn't music, with its conditions in sight before
saving it. From a locked result (Tell me when it's unlocked), from a search that found nothing you can download, or by
hand (New in the flyout of Wishes)."""

from gi.repository import Gtk

from pynicotine.core import core
from pynicotine.gtkgui.widgets.dialogs import Dialog
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_box
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_finish
from pynicotine.gtkgui.widgets.sddropdown import create_dropdown
from pynicotine.gtkgui.widgets.sdnote import show_note
from pynicotine.gtkgui.widgets.sdkeyboard import label_control
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.sdwishes import KIND_ALBUM
from pynicotine.sdwishes import KIND_ANY
from pynicotine.sdwishes import KIND_OTHER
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

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, width_request=288)

        # What counts as found isn't the same for a book. An album or a song that you point at is already music
        self.music_kind = kind if kind != KIND_OTHER else KIND_ANY
        self.type = create_dropdown([_("Music"), _("Book, series or other")])
        self.type.set_halign(Gtk.Align.START)
        self.type.set_selected(int(kind == KIND_OTHER))
        self.type.connect("notify::selected", self.on_type_changed)
        self._add_field(box, _("Type"), self.type).set_visible(not edit_query and kind in {KIND_ANY, KIND_OTHER})

        self.artist_entry = self._add_entry(box, _("Artist"), artist)
        self.title_entry = self._add_entry(box, title_label, title)
        self.title_label = title_label

        quality_labels = get_quality_labels()
        self.quality = create_dropdown([quality_labels[key] for key in QUALITIES])
        self.quality.set_halign(Gtk.Align.START)
        self.quality.set_selected(QUALITIES.index(min_quality) if min_quality in QUALITIES else 0)
        self.quality_field = self._add_field(box, _("Minimum quality"), self.quality)

        options = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.unlocked_check = Gtk.CheckButton(label=_("Only if it's unlocked"), active=unlocked_only)
        options.append(self.unlocked_check)
        # As the bar of the wish
        self.auto_check = Gtk.CheckButton(label=_("Download automatically"), active=auto_download)
        options.append(self.auto_check)
        box.append(options)

        explanation = Gtk.Label(
            label=_("We search for it about every %s and let you know.")
            % human_duration_approx(get_turn_interval(get_num_active_wishes() + (0 if edit_query else 1))),
            xalign=0, wrap=True, max_width_chars=1)
        add_css_class(explanation, "sd-t2")
        add_css_class(explanation, "sd-small")
        box.append(explanation)

        cancel_button = Gtk.Button(label=_("Cancel"))
        cancel_button.connect("clicked", lambda *_args: self.close())
        self.save_button = Gtk.Button(label=_("Save") if edit_query else _("Save wish"))
        add_css_class(self.save_button, "suggested-action")
        self.save_button.connect("clicked", self.on_save)

        super().__init__(
            application=window.application,
            content_box=sd_content_dialog_box(
                dialog_title, box, (self.save_button, cancel_button), even_buttons=False,
                icon_name="sd-star-symbolic"),
            default_button=self.save_button,
            show_callback=self.on_show,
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

        self.on_type_changed()
        self.on_changed()

    def on_show(self, *_args):
        """The first field to fill in, if any"""

        for entry in (self.artist_entry, self.title_entry):
            if entry.get_sensitive() and not entry.get_text():
                entry.grab_focus()
                return

        if self.artist_entry.get_sensitive():
            # Not in the drop-down above: here Enter saves
            self.artist_entry.grab_focus()

    @staticmethod
    def _add_field(box, caption, control):

        field = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        caption_label = Gtk.Label(label=caption, xalign=0)
        add_css_class(caption_label, "sd-dialog-label")
        field.append(caption_label)
        field.append(control)
        box.append(field)
        label_control(control, caption_label)
        return field

    def _add_entry(self, box, caption, text):

        entry = Gtk.Entry(text=text, hexpand=True)
        self._add_field(box, caption, entry)
        return entry

    def on_type_changed(self, *_args):

        is_other = bool(self.type.get_selected())
        self.kind = KIND_OTHER if is_other else self.music_kind

        for entry, caption in (
            (self.artist_entry, _("Author, if any") if is_other else _("Artist")),
            (self.title_entry, _("Title") if is_other else self.title_label)
        ):
            entry.get_prev_sibling().set_label(caption)

        # The qualities are those of songs
        self.quality_field.set_visible(not is_other)

    def on_changed(self, *_args):
        # A record needs its title; the artist helps to tell it apart, but some records have none ("Various")
        self.save_button.set_sensitive(bool(self.title_entry.get_text().strip()
                                            and record_query(self.artist_entry.get_text(),
                                                             self.title_entry.get_text())))

    def on_save(self, *_args):

        if not self.save_button.get_sensitive():
            return

        if self.edit_query:
            if self.kind != KIND_OTHER:
                core.wishes.set_min_quality(self.edit_query, QUALITIES[self.quality.get_selected()])

            core.wishes.set_unlocked_only(self.edit_query, self.unlocked_check.get_active())
            core.wishes.set_auto_download(self.edit_query, self.auto_check.get_active())
            self.close()
            show_note(_("Saved"))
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


def open_for_text(window, text, search_text=None, records=(), unlocked_only=False, is_music=True):
    """Save as wish from a search: the record of a result if the search was for it (its artist and title
    are among the searched words), or the artist of the results it names; otherwise the text, split at " - " when
    it has one (sdwishes.guess_wish_from_records). is_music: False if what it found has no songs."""

    from pynicotine.sdwishes import guess_wish_from_records  # pylint: disable=import-outside-toplevel

    kind, artist, title = guess_wish_from_records(text, records)
    WishDialog(window, kind=kind if is_music else KIND_OTHER, artist=artist, title=title, search_text=search_text,
               unlocked_only=unlocked_only).present()
