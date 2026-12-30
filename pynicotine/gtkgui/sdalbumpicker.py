# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The albums you recommend in your profile, picked by their cover among those of your collection."""

import os

from typing import NamedTuple

from gi.repository import Gdk
from gi.repository import Gtk

from pynicotine.gtkgui.sdcollectionpage import ALBUMS
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.sdlayout import stand_on_line
from pynicotine.gtkgui.sdstatspage import AlbumCell
from pynicotine.gtkgui.sdstatspage import AlbumItem
from pynicotine.gtkgui.sdstatspage import set_css_class
from pynicotine.gtkgui.widgets.dialogs import Dialog
from pynicotine.gtkgui.widgets.dialogs import SD_DIALOG_MARGIN
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_box
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_finish
from pynicotine.gtkgui.widgets.sdcharts import FadingScroll
from pynicotine.gtkgui.widgets.sdkeyboard import clear_on_escape
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.sdcollectionitems import find_items
from pynicotine.sdfind import fold
from pynicotine.sdprofiletext import MAX_RECOMMENDED
from pynicotine.sdprofiletext import add_recommended
from pynicotine.sdprofiletext import get_folder_title
from pynicotine.sdprofiletext import get_shared_folder_roots

COVER_SIZE = 120
NUM_COLUMNS = 4
GAP = 12
CELL_HEIGHT = COVER_SIZE + 6 + 16 + 16 + GAP
NUM_ROWS = 2.5     # the last one, cut: it says that there are more


class Choice(NamedTuple):
    """An album of the collection, or a folder with something else that is recommended too."""

    folder_path: str
    folder_paths: frozenset  # any of them recommends it: one of its discs, too
    album: object            # a CollectionItem, or None
    title: str
    artist: str
    search_text: str
    is_compilation: bool = False


def create_album_choice(album, artist):

    folder_path = os.path.normpath(album.folder_path)
    return Choice(folder_path, frozenset({folder_path, *map(os.path.normpath, album.folder_paths)}), album, album.title,
                  artist, album.search_text, album.is_compilation)


def create_folder_choice(folder_path):

    title = get_folder_title(folder_path)
    folder_path = os.path.normpath(folder_path)
    return Choice(folder_path, frozenset({folder_path}), None, title, "", fold(title)[0])


def arrange_choices(choices, picked, get_seconds):
    """First those you recommend already, as they are in the profile, and then the ones you listen to most. The rest, by
    artist."""

    picked = [os.path.normpath(path) for path in picked]

    def get_order(choice):

        place = min((picked.index(path) for path in choice.folder_paths if path in picked), default=len(picked))

        if choice.album is None:
            return place, 0, choice.search_text, 0

        return place, -get_seconds(choice.album), choice.album.sort_name, choice.album.year or 0

    return sorted(choices, key=get_order)


class PickCell(Gtk.Overlay):
    """An album. When it's picked, a frame in the accent color and a tick."""

    __gtype_name__ = "DigsikahPickCell"

    def __init__(self):

        self.cell = AlbumCell(COVER_SIZE)
        super().__init__(child=self.cell)
        add_css_class(self, "sd-pick-cell")
        title_label, _artist_label, last_label = self.cell.labels
        last_label.set_visible(False)
        # The letters of a dialog
        remove_css_class(title_label, "sd-body")
        add_css_class(title_label, "sd-small")
        self.mark = Gtk.Image(icon_name="sd-checkmark-symbolic", pixel_size=12, halign=Gtk.Align.END,
                              valign=Gtk.Align.START, can_target=False, visible=False)
        add_css_class(self.mark, "sd-pick-mark")
        self.add_overlay(self.mark)

    def show_choice(self, choice, covers):

        tooltip = "\n".join(filter(None, (choice.title, choice.artist)))

        if choice.album is not None:
            self.cell.cover.set_icon_name("sd-fl-album-symbolic")
            self.cell.show_item(
                AlbumItem(choice.album.key, choice.album, choice.title, choice.artist, "", tooltip),
                covers, False, False)
            return

        self.cell.cover.set_icon_name("sd-folder-symbolic")
        self.cell.cover.clear()
        self.cell.labels[0].set_label(choice.title)
        self.cell.labels[1].set_label("")
        self.cell.set_tooltip_text(tooltip)

    def set_picked(self, is_picked, is_full):

        self.mark.set_visible(is_picked)
        set_css_class(self, "sd-picked", is_picked)
        set_css_class(self.cell, "sd-dim", is_full and not is_picked)


class AlbumPicker(Dialog):
    """Nothing changes in the profile until it's saved: on_done(folder paths)."""

    def __init__(self, application, own_profile, picked, on_done):

        self.own_profile = own_profile
        self.collection_page = own_profile.collection_page
        self.on_done = on_done
        self.picked = [os.path.normpath(path) for path in picked]
        self.picked_before = list(self.picked)
        self.choices = []   # all there are
        self.shown = []     # those of the search
        self.cells = {}
        self.is_open = True
        self.is_read = False

        self.count_label = new_label(css_classes=("sd-small", "sd-t2"))
        self.entry = Gtk.SearchEntry(
            placeholder_text=_("Search your collection"), width_request=240, halign=Gtk.Align.START)
        add_css_class(self.entry, "sd-panel-search")
        self.entry.connect("search-changed", self._find)
        self.entry.connect("activate", lambda *_args: self._focus_first())
        clear_on_escape(self.entry)
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._on_key_pressed)
        self.entry.add_controller(keys)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.append(self.entry)
        box.append(self._build_albums())

        self.save_button = Gtk.Button(label=_("_Save"), use_underline=True)
        add_css_class(self.save_button, "suggested-action")
        self.save_button.connect("clicked", self.on_save)
        cancel_button = Gtk.Button(label=_("Cancel"))
        cancel_button.connect("clicked", lambda *_args: self.close())
        # What isn't music has no cover here: books, games…
        self.folder_button = Gtk.Button(label=_("Recommend a folder…"))
        self.folder_button.connect("clicked", self.on_choose_folder)

        title = _("Albums I recommend")
        content = sd_content_dialog_box(
            title, box, (self.save_button, cancel_button), start_buttons=(self.folder_button,))
        self._add_count(content)
        # The gap after the last column is where the scroll bar goes
        box.set_margin_end(SD_DIALOG_MARGIN - GAP)

        super().__init__(
            application=application,
            content_box=content,
            default_button=self.save_button,
            show_callback=lambda *_args: self.entry.grab_focus(),
            close_callback=self._on_closed,
            title=title,
            width=NUM_COLUMNS * (COVER_SIZE + GAP) - GAP + 2 * SD_DIALOG_MARGIN,
            resizable=False
        )
        sd_content_dialog_finish(self)
        self._read()

    def _build_albums(self):

        self.model = Gtk.StringList()
        factory = Gtk.SignalListItemFactory()
        factory.connect("setup", lambda _factory, list_item: list_item.set_child(PickCell()))
        factory.connect("bind", self._on_bind)
        factory.connect("unbind", self._on_unbind)
        self.view = Gtk.GridView(model=Gtk.NoSelection(model=self.model), factory=factory, single_click_activate=True,
                                 min_columns=NUM_COLUMNS, max_columns=NUM_COLUMNS)
        add_css_class(self.view, "sd-pick-grid")
        set_name(self.view, _("Albums"))
        self.view.connect("activate", lambda _view, position: self.pick(self.shown[position]))
        self.scrolled = FadingScroll(child=self.view, hscrollbar_policy=Gtk.PolicyType.NEVER)
        # Always as tall, so that nothing jumps while you type
        self.scrolled.set_size_request(-1, round(NUM_ROWS * CELL_HEIGHT))

        self.text_label = new_label(css_classes=("sd-t2",), xalign=0.5)
        self.text_label.set_valign(Gtk.Align.CENTER)
        self.stack = Gtk.Stack()
        self.stack.add_named(self.scrolled, "albums")
        self.stack.add_named(self.text_label, "text")
        return self.stack

    def _add_count(self, content):
        """How many, beside the title, as in the profile."""

        title_label = content.sd_title_label
        title_label.set_wrap(False)
        title_label.set_margin_end(0)
        content.remove(title_label)
        line = Gtk.Box(spacing=12, halign=Gtk.Align.START)
        line.append(title_label)
        line.append(self.count_label)
        stand_on_line(line)
        content.prepend(line)

    # What there is to pick #

    def _read(self):
        """The albums, or a notice until their tags are read."""

        if not self.is_open or self.is_read:
            return

        page = self.collection_page
        self.is_read = page.load_items()

        if self.is_read:
            albums = page.items[ALBUMS]
            page.played_songs.update(albums)
            self.choices = [create_album_choice(album, page.get_item_text(album)) for album in albums]
        else:
            self.own_profile.get_collection(self._read)

        known = frozenset().union(*(choice.folder_paths for choice in self.choices))
        self.choices += [create_folder_choice(path) for path in self.picked if path not in known]
        self.choices = arrange_choices(self.choices, self.picked, self._get_seconds)
        self._find()

    def _get_seconds(self, album):
        return self.collection_page.played_songs.get(album.file_paths).seconds

    def _find(self, *_args):

        self.shown = find_items(self.choices, self.entry.get_text()) if self.is_read else []
        self.cells.clear()
        self.model.splice(0, self.model.get_n_items(), [str(index) for index in range(len(self.shown))])
        self.scrolled.get_vadjustment().set_value(0)
        self.text_label.set_label(
            _("Reading the tags of the files…") if not self.is_read
            else _("No results") if self.choices else _("No albums"))
        self.stack.set_visible_child_name("albums" if self.shown else "text")
        self._update()

    # The covers #

    def _on_bind(self, _factory, list_item):

        choice = self.shown[list_item.get_position()]
        cell = list_item.get_child()
        self.cells[list_item] = choice
        cell.show_choice(choice, self.collection_page.covers)
        self._update_cell(list_item, choice)

    def _on_unbind(self, _factory, list_item):
        self.cells.pop(list_item, None)

    def _is_picked(self, choice):
        return not choice.folder_paths.isdisjoint(self.picked)

    def _update_cell(self, list_item, choice):

        is_picked = self._is_picked(choice)
        is_full = len(self.picked) >= MAX_RECOMMENDED
        list_item.get_child().set_picked(is_picked, is_full)
        list_item.set_activatable(is_picked or not is_full)
        name = ", ".join(filter(None, (choice.title, choice.artist)))
        list_item.set_accessible_label(f"{name}, {_('Recommended')}" if is_picked else name)

    def _update(self):

        for list_item, choice in self.cells.items():
            self._update_cell(list_item, choice)

        is_full = len(self.picked) >= MAX_RECOMMENDED
        text = _("%(num)s of %(total)s · take one out to add another") if is_full else _("%(num)s of %(total)s")
        self.count_label.set_label(text % {"num": len(self.picked), "total": MAX_RECOMMENDED})
        self.folder_button.set_sensitive(not is_full)
        self.save_button.set_sensitive(self.picked != self.picked_before)

    # What you do #

    def _focus_first(self):

        if self.shown:
            self.view.scroll_to(0, Gtk.ListScrollFlags.FOCUS, None)
            self.view.grab_focus()

        return bool(self.shown)

    def _on_key_pressed(self, _controller, keyval, _keycode, _state):
        return keyval in {Gdk.KEY_Down, Gdk.KEY_KP_Down} and self._focus_first()

    def pick(self, choice):
        """Picks it or, if it was, takes it out."""

        if self._is_picked(choice):
            self.picked = [path for path in self.picked if path not in choice.folder_paths]

        elif len(self.picked) < MAX_RECOMMENDED:
            self.picked.append(choice.folder_path)

        self._update()

    def on_choose_folder(self, *_args):

        from pynicotine.gtkgui.widgets.filechooser import FolderChooser  # pylint: disable=import-outside-toplevel

        roots = get_shared_folder_roots()
        FolderChooser(
            application=self.application,
            title=_("Albums I recommend"),
            initial_folder=roots[0] if roots else None,
            callback=self.on_folder_chosen
        ).present()

    def on_folder_chosen(self, selected, _data):
        """It shows first, picked, also if it's one of the albums."""

        from pynicotine.gtkgui.sdprofile import show_not_shared  # pylint: disable=import-outside-toplevel

        if not self.is_open:
            return

        folder_path = os.path.normpath(selected[0])
        choice = next((choice for choice in self.choices if folder_path in choice.folder_paths), None)

        if choice is not None and self._is_picked(choice):
            return

        result = add_recommended(selected, self.picked)

        if result == "not_shared":
            show_not_shared(self.application)
            return

        if result == "added":
            if choice is None:
                choice = create_folder_choice(folder_path)
            else:
                self.choices.remove(choice)

            self.choices.insert(0, choice)
            self.entry.set_text("")
            self._find()

    def on_save(self, *_args):
        self.close()
        self.on_done(self.picked)

    def _on_closed(self, *_args):
        self.is_open = False
