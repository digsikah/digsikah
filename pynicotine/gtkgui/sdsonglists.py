# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What you do with your lists of songs, from the pages of your collection: their menus, their names and their files."""

import os

from typing import NamedTuple

from gi.repository import Gdk
from gi.repository import Gio
from gi.repository import GLib
from gi.repository import Gtk

from pynicotine.gtkgui.sdcommon import get_database
from pynicotine.gtkgui.sdplayer import MAX_NOTE_LETTERS
from pynicotine.gtkgui.sdstories import shorten
from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.sdmenuicons import get_menu_icon
from pynicotine.gtkgui.widgets.sdnote import show_error_note
from pynicotine.gtkgui.widgets.sdnote import show_note
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.sdlists import FAVORITES
from pynicotine.sdlists import MAX_NAME_LENGTH
from pynicotine.sdlists import SongLists
from pynicotine.sdlists import get_file_name
from pynicotine.sdlists import write_m3u

NEW_LIST = 0                   # in the menu, in place of the id of one
SONG, ALBUM = "song", "album"  # what is added
EDGE_HEIGHT = 48               # from the edge of the page, where a dragged song makes it scroll
EDGE_SPEED = 900
UP, DOWN, START, END = "up", "down", "start", "end"


class FavoriteSong(NamedTuple):
    """The song in the player."""

    file_path: str
    artist: str
    title: str


def escape_menu_text(text):
    """In a menu, an underscore marks the access key: the ones of a name are its own."""
    return text.replace("_", "__")


class ListActions:

    def __init__(self, page):
        """page: the CollectionPage."""

        self.page = page
        self.lists = SongLists(get_database)
        self._songs = (None, None, [])  # (loose songs, songs of the albums, all of them)

    def get_items(self):
        """[ListItem], with the songs that there are now."""

        loose_songs, album_songs = self.page.get_all_songs()

        if self._songs[0] is not loose_songs or self._songs[1] is not album_songs:
            self._songs = (loose_songs, album_songs, [*loose_songs, *album_songs])

        self.lists.set_songs(self._songs[2])
        return self.lists.get_items()

    def _find_songs(self, file_paths):
        """[CollectionItem], in this order."""

        self.get_items()
        songs = {song.file_path: song for song in self._songs[2]}
        return [songs[file_path] for file_path in file_paths if file_path in songs]

    # Menus #

    @staticmethod
    def _append(menu, text, action, target, icon_text=None):

        item = Gio.MenuItem.new(text, None)
        item.set_action_and_target_value(action, target)

        if (icon_name := get_menu_icon(icon_text or text)) is not None:
            item.set_icon(Gio.ThemedIcon.new(icon_name))

        menu.append_item(item)

    def append_add_menu(self, menu, kind, file_path, except_id=None):
        """The heart, for a song, and "Add to a list ›": a new one, or one of yours. An album goes by the path of its
        first song."""

        if kind == SONG:
            self._append(menu, _("Remove from favorites") if self.lists.is_favorite(file_path)
                         else _("Add to favorites"), "sdcollection.favorite", GLib.Variant("s", file_path))

        submenu = Gio.Menu()
        first = Gio.Menu()
        self._append(first, _("New list…"), "sdcollection.add-to-list", GLib.Variant("(xss)", (
            NEW_LIST, kind, file_path)))
        submenu.append_section(None, first)
        others = Gio.Menu()

        for item in self.get_items():
            if item.name not in {except_id, FAVORITES}:
                self._append(others, escape_menu_text(shorten(item.title, MAX_NOTE_LETTERS)),
                             "sdcollection.add-to-list", GLib.Variant("(xss)", (item.name, kind, file_path)))

        if others.get_n_items():
            submenu.append_section(None, others)

        menu_item = Gio.MenuItem.new_submenu(_("Add to a list"), submenu)
        menu_item.set_icon(Gio.ThemedIcon.new(get_menu_icon(_("Add to a list"))))
        menu.append_item(menu_item)

    def append_list_items(self, menu, item):
        """What is done with a whole list."""

        target = GLib.Variant("x", item.name)
        is_own = item.name != FAVORITES

        if is_own:
            self._append(menu, _("_Rename…"), "sdcollection.rename-list", target)

        if item.songs:
            self._append(menu, _("Save as M3U…"), "sdcollection.save-list", target)

        if is_own:
            self._append(menu, _("Delete the list"), "sdcollection.remove-list", target)

    def append_song_items(self, menu, item, file_path):
        """What is done with a song because it's in this list."""

        index, last = item.file_paths.index(file_path), len(item.file_paths) - 1
        section = Gio.Menu()

        if last:
            move_menu = Gio.Menu()

            for names in ((UP, DOWN), (START, END)):
                part = Gio.Menu()

                for name in names:
                    if index == (0 if name in {UP, START} else last):
                        continue

                    text = {UP: _("Move Up"), DOWN: _("Move Down"), START: _("Move to the start"),
                            END: _("Move to the end")}[name]
                    self._append(part, text, "sdcollection.move-in-list",
                                 GLib.Variant("(xss)", (item.name, name, file_path)))

                move_menu.append_section(None, part)

            menu_item = Gio.MenuItem.new_submenu(_("Move"), move_menu)
            menu_item.set_icon(Gio.ThemedIcon.new(get_menu_icon(_("Move"))))
            section.append_item(menu_item)

        if item.name != FAVORITES:
            # There, the heart is what does it
            self._append(section, _("Remove from list"), "sdcollection.remove-from-list",
                         GLib.Variant("(xs)", (item.name, file_path)))

        if section.get_n_items():
            menu.append_section(None, section)

    def create_menu_button(self, item):
        """"···" beside Play and Shuffle, in the page of a list."""

        menu = Gio.Menu()
        self.append_list_items(menu, item)
        button = Gtk.MenuButton(icon_name="sd-more-symbolic", tooltip_text=_("More"), menu_model=menu,
                                valign=Gtk.Align.CENTER)
        add_css_class(button, "sd-list-more")
        return button

    def add_actions(self, group):

        for name, callback, parameter_type in (
            ("add-to-list", self.on_add, "(xss)"), ("rename-list", self.on_rename, "x"),
            ("save-list", self.on_save, "x"), ("remove-list", self.on_remove, "x"),
            ("move-in-list", self.on_move, "(xss)"), ("remove-from-list", self.on_remove_song, "(xs)"),
            ("favorite", self.toggle_favorite, "s")
        ):
            action = Gio.SimpleAction(name=name, parameter_type=GLib.VariantType(parameter_type))
            action.connect("activate", lambda _action, parameter, callback=callback: callback(parameter.unpack()))
            group.add_action(action)

    # Changes #

    def _tell(self, undo, text=None):
        """What has changed, in sight at once. Without a text, the page itself says it."""

        self.page.on_lists_changed()

        if undo is None:
            show_error_note(_("The list couldn't be saved. Is there room on your disk?"))
            return

        def on_undo():

            is_done = undo()
            self.page.on_lists_changed()

            if not is_done:
                show_error_note(_("The list couldn't be saved. Is there room on your disk?"))

        if text is not None:
            show_note(text, undo=on_undo)

    def _ask_name(self, title, message, default, button_label, callback):

        from pynicotine.gtkgui.widgets.dialogs import EntryDialog  # pylint: disable=import-outside-toplevel

        def on_response(dialog, *_args):
            name = dialog.get_entry_value().strip()

            if name:
                callback(name)

        EntryDialog(
            application=self.page.own_profile.users_view.window.application, title=title, message=message,
            default=default, action_button_label=button_label, max_length=MAX_NAME_LENGTH, callback=on_response
        ).present()

    def _is_name_free(self, name, list_id=None):

        if self.lists.find_name(name) in {None, list_id}:
            return True

        show_error_note(_("You already have a list called “%s”") % shorten(name, MAX_NOTE_LETTERS))
        return False

    def create(self, songs=(), title=None):
        """Asks for its name. Without songs, it opens: there is where it says how to add them."""

        def on_name(name):

            if not self._is_name_free(name):
                return

            list_id = self.lists.create(name, songs)

            if list_id is None:
                self._tell(None)
                return

            self.page.on_lists_changed()

            if songs:
                self._tell_added(self.lists.get_item(list_id), len(songs), title,
                                 lambda: self.lists.remove(list_id) is not None)
            else:
                self.page.show_album(self.lists.get_item(list_id))

        self._ask_name(_("New list"), _("Give it a name:"), "", _("_Create"), on_name)

    def on_add(self, target):

        list_id, kind, file_path = target

        if kind == SONG:
            self.add(list_id, [file_path])
            return

        self.page.read_songs_of(file_path, lambda album, songs: self.add(
            list_id, [song.file_path for song in songs], album.title))

    def add(self, list_id, file_paths, title=None):
        """title: of the album they are from."""

        songs = self._find_songs(file_paths)

        if not songs:
            return

        title = title or songs[0].title

        if list_id == NEW_LIST:
            self.create(songs, title)
            return

        num_added, undo = self.lists.add_songs(list_id, songs)
        item = self.lists.get_item(list_id)

        if item is None:
            return

        if not num_added:
            show_note(_("Already in “%s”") % shorten(item.title, MAX_NOTE_LETTERS))
        elif undo is None:
            self._tell(None)
        else:
            self._tell_added(item, num_added, title, undo)

    def _tell_added(self, item, num_added, title, undo):

        title = shorten(title, MAX_NOTE_LETTERS)

        if num_added > 1:
            title = f"{title} · {self.page.count_songs(num_added)}"

        self._tell(undo, _("Added to “%(list)s”: %(song)s") % {
            "list": shorten(item.title, MAX_NOTE_LETTERS), "song": title})

    def on_rename(self, list_id):

        item = self.lists.get_item(list_id)

        if item is None:
            return

        def on_name(name):
            if name != item.title and self._is_name_free(name, list_id):
                self._tell(self.lists.rename(list_id, name))

        self._ask_name(_("Rename the list"), _("New name for “%s”:") % item.title, item.title, _("_Rename"), on_name)

    def on_remove(self, list_id):

        item = self.lists.get_item(list_id)

        if item is not None:
            self._tell(self.lists.remove(list_id), _("“%s” deleted. Its songs are still in your collection") % shorten(
                item.title, MAX_NOTE_LETTERS))

    def on_remove_song(self, target):

        list_id, file_path = target
        song = next(iter(self._find_songs([file_path])), None)

        if song is not None:
            self._tell(self.lists.remove_song(list_id, file_path), _("Removed from the list: %s") % shorten(
                song.title, MAX_NOTE_LETTERS))

    def toggle_favorite(self, file_path, info=None):
        """The heart of a song. info: what its file says, from the player, when the collection may not be read yet."""

        song = next(iter(self._find_songs([file_path])), None)
        title = info.title if song is None and info is not None else song.title if song is not None else ""

        if self.lists.is_favorite(file_path):
            self._tell(self.lists.remove_favorite(file_path),
                       _("Removed from favorites: %s") % shorten(title, MAX_NOTE_LETTERS))

        elif song is not None:
            # The heart says it
            self._tell(self.lists.add_favorite(song))

        elif info is not None:
            self._tell(self.lists.add_favorite(FavoriteSong(file_path, info.artist, info.title)))

    def remove_missing(self, list_id):

        num_songs = self.lists.get_num_missing(list_id)
        self._tell(self.lists.remove_missing(list_id),
                   _("Removed from the list: %s") % self.page.count_songs(num_songs))

    def on_move(self, target):

        list_id, where, file_path = target
        item = self.lists.get_item(list_id)

        if item is None or file_path not in item.file_paths:
            return

        index, last = item.file_paths.index(file_path), len(item.file_paths) - 1
        new_index = {UP: index - 1, DOWN: index + 1, START: 0, END: last}[where]

        if 0 <= new_index <= last:
            self.move(list_id, file_path, item.file_paths[new_index])

    def move(self, list_id, file_path, target_path):

        if file_path != target_path:
            self.page.album_page.choose_song(file_path)
            self._tell(self.lists.move_song(list_id, file_path, target_path))

    # A file for other players #

    def on_save(self, list_id):

        from pynicotine.gtkgui.widgets.filechooser import FileChooserSave  # pylint: disable=import-outside-toplevel

        item = self.lists.get_item(list_id)

        if item is not None:
            FileChooserSave(
                application=self.page.own_profile.users_view.window.application, title=_("Save as M3U…"),
                callback=self.on_save_file_selected, callback_data=list_id, initial_file=get_file_name(item.title)
            ).present()

    def on_save_file_selected(self, selected_file_paths, list_id):

        file_path = next(iter(selected_file_paths), None)
        item = self.lists.get_item(list_id)

        if not file_path or item is None:
            return

        try:
            write_m3u(file_path, item.songs, self.page.get_durations())

        except OSError:
            show_error_note(_("The file couldn't be saved there"))
            return

        show_note(_("Saved: %s") % shorten(os.path.basename(file_path), MAX_NOTE_LETTERS))


class EdgeScroll:
    """While something is dragged near the top or the bottom of a list, it goes on in that direction: the nearer, the
    faster. GTK does it in its list views, but there it doesn't stop when you drop: this one takes its place."""

    def __init__(self, scrolled):

        self.scrolled = scrolled
        self._speed = 0        # pixels per second
        self._tick_id = 0
        self._last_time = 0
        motion = Gtk.DropControllerMotion(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        motion.connect("enter", self._on_enter)
        motion.connect("motion", self._on_motion)
        motion.connect("leave", lambda *_args: self._stop())
        scrolled.add_controller(motion)

        for controller in list(scrolled.get_child().observe_controllers()):
            if isinstance(controller, Gtk.DropControllerMotion):
                controller.set_propagation_phase(Gtk.PropagationPhase.NONE)

    def _on_enter(self, controller, pos_x, pos_y):

        # Dropping doesn't count as leaving: without this, the list would go on by itself
        drag = controller.get_drop().get_drag()

        if drag is not None:
            drag.connect("dnd-finished", lambda *_args: self._stop())
            drag.connect("cancel", lambda *_args: self._stop())

        self._on_motion(controller, pos_x, pos_y)

    def _on_motion(self, _controller, _pos_x, pos_y):

        distance = EDGE_HEIGHT * get_ui_scale()
        from_bottom = self.scrolled.get_height() - pos_y
        self._speed = EDGE_SPEED * (max(0, 1 - from_bottom / distance) - max(0, 1 - pos_y / distance))

        if not self._speed:
            self._stop()

        elif not self._tick_id:
            self._last_time = 0
            self._tick_id = self.scrolled.add_tick_callback(self._on_tick)

    def _on_tick(self, _widget, clock):

        frame_time = clock.get_frame_time()

        if self._last_time:
            adjustment = self.scrolled.get_vadjustment()
            adjustment.set_value(
                adjustment.get_value() + self._speed * get_ui_scale() * (frame_time - self._last_time) / 1_000_000)

        self._last_time = frame_time
        return GLib.SOURCE_CONTINUE

    def _stop(self):

        if self._tick_id:
            self.scrolled.remove_tick_callback(self._tick_id)
            self._tick_id = 0


class RowDrag:
    """The rows of an open list change places when you drag them, or with Alt+↑ and Alt+↓. Delete takes one out."""

    def __init__(self, actions, item, song_list):
        self.actions = actions
        self.item = item
        self.song_list = song_list

    def add_to(self, row):

        source = Gtk.DragSource(actions=Gdk.DragAction.MOVE)
        source.connect("prepare", lambda *_args: Gdk.ContentProvider.new_for_value(row.get_index()))
        source.connect("drag-begin", self._on_drag_begin, row)
        source.connect("drag-end", self._on_drag_end, row)
        row.add_controller(source)

        target = Gtk.DropTarget.new(int, Gdk.DragAction.MOVE)
        target.set_preload(True)
        target.connect("motion", self._on_motion, row)
        target.connect("leave", lambda _target: self._show_place(None, 0))
        target.connect("drop", self._on_drop, row)
        row.add_controller(target)

        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._on_key_pressed, row)
        row.add_controller(keys)

    @staticmethod
    def _on_drag_begin(source, _drag, row):
        """Its cover goes with the pointer: the whole row would hide where it goes."""

        cover = row.get_child().cover_box
        source.set_icon(Gtk.WidgetPaintable(widget=cover).get_current_image(), 0, 0)
        add_css_class(row, "sd-dragged")

    def _on_drag_end(self, _source, _drag, _is_moved, row):
        self._show_place(None, 0)
        remove_css_class(row, "sd-dragged")

    def _show_place(self, row, index):
        """A line where it will go: over this row if it comes from below, and under it if it comes from above."""

        for other_row in self.song_list.song_rows.values():
            for css_class in ("sd-drop-over", "sd-drop-under"):
                remove_css_class(other_row, css_class)

        if row is not None and row.get_index() != index:
            add_css_class(row, "sd-drop-over" if row.get_index() < index else "sd-drop-under")

    def _on_motion(self, target, _pos_x, _pos_y, row):

        index = target.get_value()

        if index is not None:
            self._show_place(row, index)

        return Gdk.DragAction.MOVE

    def _on_drop(self, _target, index, _pos_x, _pos_y, row):

        self._show_place(None, 0)
        dragged_row = self.song_list.get_row_at_index(int(index))

        if dragged_row is None:
            return False

        # The list is made again: not while GTK is still in the middle of the drag
        idle_add(self.actions.move, self.item.name, dragged_row.sd_file_path, row.sd_file_path)
        return True

    def _on_key_pressed(self, _controller, keyval, _keycode, state, row):

        modifiers = state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK | Gdk.ModifierType.SHIFT_MASK)
        where = {Gdk.KEY_Up: UP, Gdk.KEY_KP_Up: UP, Gdk.KEY_Down: DOWN, Gdk.KEY_KP_Down: DOWN}.get(keyval)

        if where is not None and modifiers == Gdk.ModifierType.ALT_MASK:
            self.actions.on_move((self.item.name, where, row.sd_file_path))
            return True

        if keyval in {Gdk.KEY_Delete, Gdk.KEY_KP_Delete} and not modifiers:
            self.actions.on_remove_song((self.item.name, row.sd_file_path))
            return True

        return False
