# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starts Digsikah with a made-up collection and goes over "Your collection" with the keyboard, writing what happens as
JSON. Run by test_sd_collection_keys.py; also useful by hand: python3 sd_collection_keys_probe.py out.json [args]."""

import json
import os
import sys

from unittest.mock import Mock


def main():

    output_path = sys.argv[1]
    sys.argv = ["souldigger"] + sys.argv[2:]

    import gi  # pylint: disable=import-outside-toplevel
    gi.require_version("Gdk", "4.0")
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gdk  # pylint: disable=import-outside-toplevel
    from gi.repository import Gio  # pylint: disable=import-outside-toplevel
    from gi.repository import GLib  # pylint: disable=import-outside-toplevel
    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import mainwindow  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui.widgets import sdspace  # pylint: disable=import-outside-toplevel
    from pynicotine.sdcollectionitems import CollectionItem  # pylint: disable=import-outside-toplevel

    original_init = mainwindow.MainWindow.__init__
    results = {}
    albums = [CollectionItem((f"/none/{number}/1.flac",), f"/none/{number}", f"Album {number:03}", "Someone",
                             number > 290, 1950 + number // 5, "Jazz", number, False, "someone", f"album {number}")
              for number in range(300)]
    songs = [CollectionItem((f"/none/{number}.flac",), "/none", f"Song {number}", "Someone", False, 1960,
                            "Jazz" if number % 2 else "Dub", number, True, "someone", f"song {number}")
             for number in range(10)]
    summary = {"items": (albums, songs), "artists": {song.file_path: "Someone" for song in songs}}

    def steps(window):

        profile = window.sd_users.own_profile
        page = profile.collection_page
        profile.get_collection = lambda _on_read: summary
        window.sd_users.show_own_profile("profile")
        yield 500
        profile.show("collection")
        yield 800

        # With the keyboard: the long steps, on to what was found, and back to the album that you opened
        sdspace._state["is_keyboard"] = True  # pylint: disable=protected-access
        page.kind_buttons["albums"].set_active(True)
        page.choose_grouping("years")
        yield 500

        def get_focused():
            cell = window.widget.get_focus()
            row = next((row for row in page._get_rows() if cell in row.cells), None)  # pylint: disable=protected-access
            return (row.index, row.cells.index(cell)) if row is not None else None

        last_index = len(page.rows) - 1
        results["steps"] = []
        page.focus_first()
        yield 500
        results["steps"].append(get_focused() == (0, 0))

        for keyval, check in (
                (Gdk.KEY_Page_Down, lambda index: 0 < index < last_index),
                (Gdk.KEY_End, lambda index: index == last_index),
                (Gdk.KEY_Page_Up, lambda index: 0 < index < last_index),
                (Gdk.KEY_Home, lambda index: index == 0)):
            page.on_key_pressed(None, keyval, 0, Gdk.ModifierType(0))
            yield 700
            results["steps"].append(get_focused() is not None and check(get_focused()[0]))

        page.on_key_pressed(None, Gdk.KEY_Page_Down, 0, Gdk.ModifierType(0))
        yield 700
        left = get_focused()
        page._find_row(left[0]).cells[left[1]].emit("clicked")  # pylint: disable=protected-access
        yield 700
        results["opened"] = profile.page_id
        results["search_in_album"] = bool(profile.focus_search())
        profile.go_back()
        yield 1200
        results["is_back"] = get_focused() == left

        results["search"] = [bool(window.sd_chrome.on_search_shortcut()),
                             window.widget.get_focus().is_ancestor(page.search_entry)]
        page.search_entry.set_text("album 1")
        page.search_entry.emit("activate")
        yield 700
        results["found"] = [get_focused() is not None, page.scrolled.get_vadjustment().get_value()]
        page.search_entry.set_text("nothing like this")
        page.search_entry.grab_focus()
        page.search_entry.emit("activate")
        yield 500
        results["not_found"] = window.widget.get_focus().is_ancestor(page.search_entry)
        page.search_entry.set_text("")
        yield 500

        # Only the compilations, that are all from the last decade, and all the albums again: back to your decade
        page.jump_to(page.places[3])
        yield 900
        titles = [page.shown_place.title]

        for is_active in (True, False):
            page.various_button.set_active(is_active)
            yield 900
            titles.append(page.shown_place.title)

        results["is_same_decade"] = [titles[0] == title for title in titles]

        # Another tab and back: where you were. The tab you're in: to its top
        page.search_entry.get_root().set_focus(None)
        page.jump_to(page.places[3])
        yield 900
        place = page._get_first_in_sight(is_exact=True)  # pylint: disable=protected-access
        page.kind_buttons["artists"].emit("clicked")
        yield 500
        page.kind_buttons["albums"].emit("clicked")
        yield 900
        results["tab"] = [page._get_first_in_sight(is_exact=True)[0] is place[0]]  # pylint: disable=protected-access
        page.kind_buttons["albums"].emit("clicked")
        yield 900
        results["tab"].append(page.scrolled.get_vadjustment().get_value())

        # The piece of the selector leaves at once and the page comes as it gets there; if it's made again meanwhile,
        # it's the one that you chose
        page.kind_buttons["artists"].emit("clicked")
        results["next_tab"] = [page.kind_box.is_sliding(), page.kind]
        yield 700
        results["next_tab"].append(page.kind)
        page.kind_buttons["albums"].emit("clicked")
        page.refresh()
        results["next_tab"] += [page.kind, page.kind_buttons["albums"].get_active()]
        yield 700
        results["next_tab"].append(page.kind)

        # A letter goes to the field, and Space doesn't
        page.focus_first()
        yield 500
        results["letters"] = []

        for keyval in (Gdk.KEY_space, Gdk.KEY_a):
            page.on_type(Mock(), keyval, 0, Gdk.ModifierType(0))
            results["letters"].append(window.widget.get_focus().is_ancestor(page.search_entry))

        # A word with a mistake
        page.search_entry.set_text("albun")
        page.search_entry.emit("activate")
        yield 500
        results["suggested"] = page._suggest_query()  # pylint: disable=protected-access
        page.search_suggested("album")
        yield 500
        results["num_suggested"] = page.num_shown > 0
        page.search_entry.set_text("")
        yield 500

        # A whole genre
        summary["items"] = ([album._replace(genre=("Jazz", "Dub", "Rock")[index % 3])
                             for index, album in enumerate(albums)], songs)
        page.refresh()
        page.choose_grouping("genres")
        yield 900
        played = []
        play_album, page.play_album = page.play_album, lambda file_paths, **_kwargs: played.append(set(file_paths))
        page.shuffle_genre("Dub")
        page.play_album = play_album
        results["genre"] = [page.rows[0][0].genre == page.places[0].title,
                            played == [{album.file_path for album in albums[1::3]}]]

        # Every menu opens, with all its commands
        results["menus"] = menus = {}

        def get_menu(cell, item, is_cover=False):

            page.popup_item_menu(cell, item, 20, 20, is_cover=is_cover)
            popover = next(child for child in cell.observe_children() if isinstance(child, Gtk.Popover))
            menu = popover.get_menu_model()
            is_marked = cell.has_css_class("sd-menu-open")
            popover.popdown()
            names = []

            def add_names(menu):

                for index in range(menu.get_n_items()):
                    section = menu.get_item_link(index, Gio.MENU_LINK_SECTION)

                    if section is not None:
                        names.extend(["|"] if names else [])
                        add_names(section)
                        continue

                    action = menu.get_item_attribute_value(index, "action")
                    # Without an action, a submenu: to add it to one of your lists
                    names.append(action.get_string().split(".")[1] if action is not None else "lists")

            add_names(menu)
            # What it's about is marked only while it's open
            return names if is_marked and not cell.has_css_class("sd-menu-open") else ["not marked", *names]

        found_song = songs[0]._replace(album_title="Album 001")
        page.kind_buttons["songs"].set_active(True)
        page.choose_grouping("genres")
        yield 500
        cell = next(row.cells[0] for row in page._get_rows() if row.cells)  # pylint: disable=protected-access

        for name, item in (("pile", next(iter(page.get_piles()))), ("song", songs[0]), ("found_song", found_song),
                           ("album", albums[0])):
            menus[name] = get_menu(cell, item)
            yield 300

        menus["big_cover"] = get_menu(cell, albums[0], is_cover=True)
        yield 300

        page.show_artist("Someone")
        yield 700
        menus["album_of_artist"] = get_menu(page.artist_page.album_cells[0], albums[0])
        yield 300

        # In the page of an artist, the arrows go from song to song
        loose_list = page.artist_page.loose_list
        rows = list(loose_list.song_rows.values())
        rows[0].grab_focus()
        results["arrows"] = []

        for step in (1, -1):
            loose_list.emit("move-cursor", Gtk.MovementStep.DISPLAY_LINES, step, False, False)
            results["arrows"].append(rows.index(loose_list.get_selected_row()) > 0)

        # Space only chooses the song of an album
        page.show_album(albums[0])
        yield 700
        song_list = page.album_page.song_list
        played = []
        song_list.connect("row-activated", lambda *_args: played.append(True))
        row = song_list.get_row_at_index(0)
        row.grab_focus()
        song_list.unselect_all()

        for controller in song_list.observe_controllers():
            if (isinstance(controller, Gtk.EventControllerKey)
                    and controller.get_propagation_phase() == Gtk.PropagationPhase.CAPTURE):
                controller.emit("key-pressed", Gdk.KEY_space, 0, Gdk.ModifierType(0))

        yield 200
        results["space"] = [song_list.get_selected_row() is row, len(played)]

        # A click where there's nothing unselects the song, also in the page of an artist and among the loose ones
        def click_empty(scrolled, pos_x, pos_y):
            for controller in scrolled.observe_controllers():
                if (isinstance(controller, Gtk.GestureClick)
                        and controller.get_propagation_phase() == Gtk.PropagationPhase.CAPTURE):
                    controller.emit("pressed", 1, pos_x, pos_y)

        def click_on(scrolled, widget):
            _is_inside, bounds = widget.compute_bounds(scrolled)
            click_empty(scrolled, bounds.get_center().x, bounds.get_center().y)

        results["empty_click"] = empty_click = {}
        scrolled = page.album_page.scrolled
        click_on(scrolled, row)
        empty_click["album"] = [song_list.get_selected_row() is row]
        click_empty(scrolled, 4, scrolled.get_height() - 10)
        empty_click["album"].append(song_list.get_selected_row() is None and page.album_page.selected_path is None)

        page.show_artist("Someone")
        yield 700
        artist_page = page.artist_page
        row = artist_page.loose_list.get_row_at_index(0)
        artist_page.loose_list.select_row(row)
        _is_inside, bounds = row.compute_bounds(artist_page.widget)
        adjustment = artist_page.widget.get_vadjustment()
        adjustment.set_value(adjustment.get_value() + bounds.get_y() - 100)  # in sight
        yield 500
        click_on(artist_page.widget, row)
        empty_click["artist"] = [artist_page.chosen_path == row.sd_file_path]
        click_empty(artist_page.widget, 4, 200)
        empty_click["artist"].append(artist_page.loose_list.get_selected_row() is None
                                     and artist_page.chosen_path is None)

        profile.show("collection")
        yield 500
        page.search_entry.set_text("song")
        page.search_entry.emit("activate")
        yield 700
        cell = next(cell for cell in page._get_cells()  # pylint: disable=protected-access
                    if cell.get_mapped() and getattr(cell, "item", None) in songs)
        cell.choose()
        click_on(page.scrolled, cell)
        empty_click["loose"] = [page.chosen_path == cell.item.file_path]
        click_empty(page.scrolled, page.scrolled.get_width() / 2, 2)  # over the first one
        empty_click["loose"].append(page.chosen_path is None)

    def init(self, *args, **kwargs):

        original_init(self, *args, **kwargs)
        generator = steps(self)

        def step():

            delay = next(generator, None)

            if delay is not None:
                GLib.timeout_add(delay, step)
                return GLib.SOURCE_REMOVE

            with open(output_path, "w", encoding="utf-8") as file_handle:
                json.dump(results, file_handle)

            os._exit(0)  # pylint: disable=protected-access

        GLib.timeout_add(2500, step)

    mainwindow.MainWindow.__init__ = init

    from pynicotine import run  # pylint: disable=import-outside-toplevel
    run()


if __name__ == "__main__":
    main()
