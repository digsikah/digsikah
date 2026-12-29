# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The songs of a record, beside the albums of someone you follow or a user like you: what's inside the folder before
you download it, and each song on its own. The files come with the person's list, so nothing is asked for."""

from gi.repository import Graphene
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.sdlayout import card_header
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.sdlayout import get_file_icon_name
from pynicotine.gtkgui.sdlayout import with_icon
from pynicotine.gtkgui.sdrecordlist import create_lock_mark
from pynicotine.gtkgui.sdrecordlist import get_owned_text
from pynicotine.gtkgui.widgets import clipboard
from pynicotine.gtkgui.widgets.columnview import format_album_quality
from pynicotine.gtkgui.widgets.popupmenu import add_context_click
from pynicotine.gtkgui.widgets.popupmenu import popup_actions
from pynicotine.gtkgui.widgets.sdstate import StateView
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.sdowned import OWNED
from pynicotine.sdsongs import get_album_quality
from pynicotine.sdtitles import get_track_titles
from pynicotine.utils import human_length
from pynicotine.utils import human_size
from pynicotine.utils import humanize

NUMBER_WIDTH = 20
MIN_WIDTH = 320  # px at 100 %; they hide when they don't fit (AlbumColumns)
MAX_SONGS = 500  # a folder can have thousands of loose songs, and each row is built at once


class SongRow(Gtk.ListBoxRow):
    """button: the one that downloads it, or None if there's nothing to ask for."""

    __gtype_name__ = "DigsikahSongRow"

    def __init__(self, songs, file_data, **kwargs):

        super().__init__(**kwargs)
        self.songs = songs
        self.file_data = file_data
        self.button = None

    def sd_popup_menu(self, pos_x, pos_y):
        """The right-click menu, also with the keyboard (popup_focused_menu)."""
        return self.songs.on_song_menu(self, pos_x, pos_y)


class RecordSongs:
    """on_download(button, username, item, files) downloads files, or the whole record if files is None.
    choose_folder(callback) asks where to download something, and calls callback(folder path).
    on_open_own(file_path) goes to your copy, from one of its songs."""

    def __init__(self, on_download, on_back, choose_folder=None, on_open_own=None):

        self._on_download = on_download
        self._choose_folder = choose_folder
        self._on_open_own = on_open_own
        self._own_file_path = None
        self._missing = None  # when you have some of its songs, the others
        self._facts_texts = ("", "")
        self._shows_quality = False
        self._shown = None
        self.username = None
        self.item = None

        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, vexpand=True, visible=True)
        self.widget.set_size_request(MIN_WIDTH, -1)
        header, self.title = card_header(self.widget, _("Songs"))
        full_text_when_cut(self.title)

        # Where the records and the songs take turns
        self.back_button = Gtk.Button(icon_name="sd-arrow-left-symbolic", tooltip_text=_("Back to the albums"),
                                      valign=Gtk.Align.CENTER, visible=False)
        self.back_button.update_property([Gtk.AccessibleProperty.LABEL], [_("Back to the albums")])

        for css_class in ("sd-back-arrow", "flat", "sd-icon-button", "sd-header-back"):
            add_css_class(self.back_button, css_class)

        self.back_button.connect("clicked", lambda *_args: on_back())
        header.prepend(self.back_button)

        self.download_button = with_icon(Gtk.Button(label=_("Download"), valign=Gtk.Align.CENTER),
                                         "sd-arrow-download-symbolic")
        self.request_button = with_icon(Gtk.Button(label=_("Request access"), valign=Gtk.Align.CENTER),
                                        "sd-lock-symbolic")

        for button in (self.download_button, self.request_button):
            # The main one of the page, as the one over the files in their folders
            add_css_class(button, "suggested-action")
            button.set_visible(False)
            button.connect("clicked", self._on_download_record)
            header.append(button)

        # In the place of the one that downloads it, when there's nothing left to download
        self.own_button = with_icon(Gtk.Button(label=_("Open it"), valign=Gtk.Align.CENTER, visible=False,
                                               tooltip_text=_("Show in your collection")), "sd-fl-album-symbolic")
        self.own_button.connect("clicked", lambda *_args: self._on_open_own(self._own_file_path))
        header.append(self.own_button)

        # What you have of it, in the colour of the text, and then the rest in grey
        self.facts_row = Gtk.Box(margin_start=16, margin_end=16, margin_top=12, margin_bottom=8, visible=False)
        self.owned_icon = self._create_owned_mark()
        self.owned_icon.set_margin_end(8)
        self.status = Gtk.Label(xalign=0)
        self.facts = full_text_when_cut(Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END))
        add_css_class(self.facts, "sd-t2")

        for widget in (self.owned_icon, self.status, self.facts):
            self.facts_row.append(widget)

        self.widget.append(self.facts_row)

        self.song_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        add_css_class(self.song_list, "sd-discover-folders")
        add_css_class(self.song_list, "sd-discover-records")
        add_css_class(self.song_list, "sd-record-songs")
        # On the list, so that the space around the rows answers too. The keyboard asks the row
        add_context_click(self.song_list, self._on_context_click)
        self.song_list.sd_popup_menu = None
        self.state = StateView("sd-music-note-symbolic")
        self.song_list.set_placeholder(self.state.widget)
        self.scrolled = Gtk.ScrolledWindow(child=self.song_list, vexpand=True,
                                           hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.widget.append(self.scrolled)
        self.show_record(None)

    def show_record(self, username, item=None, title=None, has_records=False, has_music=True):
        """The songs of a record, or none: has_records says whether there's one to pick, and has_music, whether they are
        records or folders of something else. A folder without music (comics, books, films) shows its files.
        item["no_songs"]: (title, text, icon) that say why we don't have them.
        item["is_owned"]: you have the record, so all of its songs, although some files have another name
        ("Song (feat. Someone)")."""

        songs = (item["audio_files"] or [file_data for file_data in item["files"] if file_data.path]) if item else []
        shown = (username, item["folder"], title, len(songs), item.get("no_songs"),
                 item.get("is_owned"), item.get("is_downloading"), item.get("num_downloaded")) \
            if item is not None else (has_records, has_music)

        if shown == self._shown:
            # The list beside it was built again (the window is narrower): these rows, and where you were, stay
            return

        self._shown = shown
        self.username = username
        self.item = item

        while (row := self.song_list.get_row_at_index(0)) is not None:
            self.song_list.remove(row)

        self._missing = self._own_file_path = None
        self.facts_row.set_visible(item is not None)
        self.own_button.set_visible(False)
        self.state.widget.set_visible(item is None and has_records)
        self.title.set_text(title or (_("Songs") if has_music else _("Files")))

        if item is None:
            self.download_button.set_visible(False)
            self.request_button.set_visible(False)

            if has_records and has_music:
                self.state.show_empty(_("Pick a record"), _("You'll see its songs here before you download it."))
            elif has_records:
                self.state.show_empty(_("Pick a folder"), _("You'll see its files here before you download it."),
                                      icon_name="sd-document-symbolic")

            return

        if not songs:
            self.facts_row.set_visible(False)
            self.download_button.set_visible(False)
            self.request_button.set_visible(False)
            self.state.widget.set_visible(True)
            self.state.show_empty(*(item.get("no_songs") or (_("There are no songs in this folder"),)))
            return

        songs = sorted(songs, key=lambda file_data: file_data.path.casefold())
        owned = [bool(item.get("is_owned")) or self._is_owned(file_data) for file_data in songs]
        is_all_owned = all(owned)
        # On its way: nothing left to ask for
        can_download = not is_all_owned and not item.get("is_downloading")

        # With all of them yours it's said once, for the whole record
        is_marked = config.sections["searches"]["sd_mark_owned"]
        num_owned = sum(owned) if is_marked else 0
        has_some = bool(item["audio_files"] and 0 < num_owned < len(songs))

        if not is_all_owned and any(owned):
            self._missing = [file_data for file_data, is_owned in zip(songs, owned) if not is_owned]

        if not has_some:
            text = _("Download")
        elif len(self._missing) == 1:
            text = _("Download the missing one")
        else:
            text = _("Download the other %s") % humanize(len(self._missing))

        self.download_button.get_child().get_last_child().set_label(text)
        self.download_button.set_tooltip_text(
            _("Download what's missing") if self._missing and not has_some else None)

        for button, is_shown in ((self.download_button, not item["locked"] and can_download),
                                 (self.request_button, item["locked"] and can_download)):
            button.set_visible(is_shown)
            button.set_sensitive(True)

        if is_all_owned and item["audio_files"] and self._on_open_own is not None and core.ownedfiles is not None:
            self._own_file_path = core.ownedfiles.find_folder_file(
                [(file_data.path.rpartition("\\")[2], file_data.size, file_data.attributes) for file_data in songs])
            self.own_button.set_visible(self._own_file_path is not None)

        self._show_facts(songs, num_owned, has_some)
        names = [file_data.path.rpartition("\\")[2] for file_data in songs]

        # In a folder without music, the extension says what each file is
        titles = get_track_titles([name.rpartition(".")[0] for name in names], item.get("artist"), item.get("album")) \
            if item["audio_files"] else [("", name) for name in names]
        has_numbers = any(number for number, _title in titles)

        for file_data, is_owned, (number, name) in zip(songs[:MAX_SONGS], owned, titles):
            self.song_list.append(self._create_song_row(
                file_data, number if has_numbers else None, name, is_owned and is_marked and not is_all_owned,
                item["locked"], can_download and not is_owned, can_download))

        num_left = len(songs) - MAX_SONGS

        if num_left > 0:
            text = (ngettext("And %s more song", "And %s more songs", num_left) if item["audio_files"]
                    else ngettext("And %s more file", "And %s more files", num_left))
            more = Gtk.Label(label=text % humanize(num_left),
                             xalign=0, margin_start=12, margin_end=12, margin_top=8, margin_bottom=8)
            add_css_class(more, "sd-t2")
            self.song_list.append(Gtk.ListBoxRow(child=more, activatable=False, selectable=False))

        self.scrolled.get_vadjustment().set_value(0)

    @staticmethod
    def _is_owned(file_data):
        return core.ownedfiles is not None and core.ownedfiles.check(
            file_data.path.rpartition("\\")[2], file_data.size, file_data.attributes) == OWNED

    @staticmethod
    def _get_length(file_data):
        return getattr(file_data.attributes, "length", None) or 0

    @staticmethod
    def _create_owned_mark(text=None):
        """After the title of a song you have, as in Search."""

        text = text or _("You have it")
        mark = Gtk.Image(icon_name="sd-checkmark-symbolic", valign=Gtk.Align.CENTER, tooltip_text=text)
        add_css_class(mark, "sd-cell-end-icon")
        mark.update_property([Gtk.AccessibleProperty.LABEL], [text])
        return mark

    def _show_facts(self, songs, num_owned, has_some):
        """"✓ You have it · 14 songs · 67 min" or "You have 9 of 12 songs · 96 MB missing". The quality and the size
        are in its row: they only go here when the songs are alone, in the place of the records."""

        is_all_owned = num_owned == len(songs)
        size = human_size(sum(file_data.size for file_data in songs))
        details = [size]
        status = ""

        if not self.item["audio_files"]:
            facts = [ngettext("%s file", "%s files", len(songs)) % humanize(len(songs))]
        else:
            details.insert(0, format_album_quality(get_album_quality(
                [(file_data.path, file_data.attributes) for file_data in songs])))
            num_minutes = round(sum(self._get_length(file_data) for file_data in songs) / 60)
            facts = [ngettext("%s song", "%s songs", len(songs)) % humanize(len(songs)),
                     _("%s min") % humanize(num_minutes) if num_minutes else ""]

        if is_all_owned:
            status = _("You have it")

        elif has_some:
            status = get_owned_text(num_owned, len(songs))
            facts = []
            details[-1] = ""
            missing_size = _("%s missing") % human_size(sum(file_data.size for file_data in self._missing))
            self._facts_texts = (missing_size, " · ".join(text for text in (details[0], missing_size) if text))

        if not has_some:
            self._facts_texts = tuple(" · ".join(text for text in texts if text) for texts in (facts, facts + details))

        self.owned_icon.set_visible(is_all_owned)
        self.status.set_visible(bool(status))
        self.status.set_text(status)
        self._update_facts()

    def _update_facts(self):

        text = self._facts_texts[self._shows_quality]
        self.facts.set_text(f" · {text}" if text and self.status.get_visible() else text)

    def set_alone(self, is_alone):
        """In the place of the records, whose rows say the quality and the size."""

        self.back_button.set_visible(is_alone)
        self._shows_quality = is_alone
        self._update_facts()

    def _create_song_row(self, file_data, number, name, is_marked, is_locked, can_download, has_button):
        """number: None in a folder whose names have none. has_button: some row has one, and this one its place."""

        row = Gtk.Box(spacing=12, margin_start=12, margin_end=12, margin_top=6, margin_bottom=6)
        is_song = bool(self.item["audio_files"])

        if number is None:
            row.append(Gtk.Image(icon_name=get_file_icon_name(file_data.path)))
        else:
            # As in the page of an album of yours
            number_label = new_label(number, css_classes=("sd-t2", "sd-small"), xalign=1, ellipsize=False)
            number_label.set_size_request(NUMBER_WIDTH, -1)
            row.append(number_label)

        name_box = Gtk.Box(spacing=8, hexpand=True)
        title = full_text_when_cut(Gtk.Label(label=name, xalign=0, ellipsize=Pango.EllipsizeMode.END))
        name_box.append(title)
        row.append(name_box)

        if is_locked:
            name_box.append(create_lock_mark())

        if is_marked:
            # The ones you don't have stand out
            add_css_class(title, "sd-t2")
            text = core.ownedfiles and core.ownedfiles.describe_owned(
                file_data.path.rpartition("\\")[2], file_data.size, file_data.attributes)
            name_box.append(self._create_owned_mark(text and text[:1].upper() + text[1:]))

        list_row = SongRow(self, file_data, child=row, activatable=False)

        if has_button:
            # The same button as the rows of records: it shows with the pointer or the focus on the row. Before the
            # numbers, that so go up to the edge
            text = _("Request access") if is_locked else _("Download")
            button = Gtk.Button(icon_name="sd-lock-symbolic" if is_locked else "sd-arrow-download-symbolic",
                                valign=Gtk.Align.CENTER, tooltip_text=text, sensitive=can_download)
            button.update_property([Gtk.AccessibleProperty.LABEL], [f"{text}: {name}"])
            add_css_class(button, "sd-row-button")
            add_css_class(button, "sd-row-download")
            row.append(button)

            if can_download:
                button.connect("clicked", self._on_download_song, file_data)
                list_row.button = button
            else:
                button.set_opacity(0)

        length = self._get_length(file_data)

        # The size of a song says little beside that of the whole record; the one of a book or a program does
        for text, width in ((human_length(length) if length else "", 6),) if is_song else (
                (human_size(file_data.size), 8),):
            label = Gtk.Label(label=text, xalign=1, width_chars=width)
            add_css_class(label, "sd-t2")
            row.append(label)

        return list_row

    def on_song_menu(self, row, pos_x, pos_y):
        """The commands of a file in their folders."""

        username, item, file_data, button = self.username, self.item, row.file_data, row.button
        download_items = []

        def download_to(download_folder_path):
            self._on_download(button, username, item, [file_data], download_folder_path)

        if button is not None and button.get_sensitive():
            if item["locked"]:
                download_items.append((_("Request access"), lambda: button.emit("clicked"), None, None))
            else:
                download_items += [
                    (_("Download _File"), lambda: button.emit("clicked"), "download_files", None),
                    (_("Download File _To…"), lambda: self._choose_folder(download_to), None, None)]

        return popup_actions(row, (download_items, [
            (_("Copy slsk:// link"), lambda: clipboard.copy_text(core.userbrowse.get_soulseek_url(
                username, "\\".join([item["folder"], file_data.path]))), None, None)]), pos_x, pos_y)

    def _on_context_click(self, pos_x, pos_y):

        row = self.song_list.get_row_at_y(int(pos_y))

        if not isinstance(row, SongRow):
            return False

        success, point = self.song_list.compute_point(row, Graphene.Point().init(pos_x, pos_y))
        return row.sd_popup_menu(*((point.x, point.y) if success else (None, None)))

    def _on_download_song(self, button, file_data):
        self._on_download(button, self.username, self.item, [file_data])

    def _on_download_record(self, button):
        """Only the songs you don't have, if you have the others."""
        self._on_download(button, self.username, self.item, self._missing)
