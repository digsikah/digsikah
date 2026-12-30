# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starts Digsikah with a made-up collection, opens "Your collection" and changes the size of its covers, writing what
happens as JSON. Run by test_sd_collection_page.py; also useful by hand: python3 sd_collection_page_probe.py out.json
[args]."""

import json
import os
import sys
import time

from types import SimpleNamespace


def find_labels(widget):
    """Those of a widget and of the ones after it, in order."""

    if widget is None:
        return []

    found = [widget] if hasattr(widget, "get_ellipsize") else []
    return found + find_labels(widget.get_first_child()) + find_labels(widget.get_next_sibling())


def main():

    output_path = sys.argv[1]
    sys.argv = ["souldigger"] + sys.argv[2:]

    import gi  # pylint: disable=import-outside-toplevel
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gdk  # pylint: disable=import-outside-toplevel
    from gi.repository import Graphene  # pylint: disable=import-outside-toplevel
    from gi.repository import GLib  # pylint: disable=import-outside-toplevel
    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
    from pynicotine.config import config  # pylint: disable=import-outside-toplevel
    from pynicotine.events import events  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import mainwindow  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import sdcollectionpage  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui.sdartistcell import ArtistCell  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui.widgets import sdhere  # pylint: disable=import-outside-toplevel
    from pynicotine.sdartistpicture import MARKED  # pylint: disable=import-outside-toplevel
    from pynicotine.sdartistpicture import UNSEEN  # pylint: disable=import-outside-toplevel
    from pynicotine.sdartistpicture import ArtistPicture  # pylint: disable=import-outside-toplevel
    from pynicotine.sdartistpicture import add_to_list  # pylint: disable=import-outside-toplevel
    from pynicotine.sdartistpicture import read_list  # pylint: disable=import-outside-toplevel
    from pynicotine.sdartistpicture import set_list  # pylint: disable=import-outside-toplevel
    from pynicotine.sdcollectionitems import ArtistItem  # pylint: disable=import-outside-toplevel
    from pynicotine.sdcollectionitems import CollectionItem  # pylint: disable=import-outside-toplevel
    from pynicotine.sdcollectionitems import create_artist_items  # pylint: disable=import-outside-toplevel
    from pynicotine.sdcollectionitems import create_items  # pylint: disable=import-outside-toplevel
    from pynicotine.sdlists import FAVORITES  # pylint: disable=import-outside-toplevel
    from pynicotine.sdmissing import MissingAlbum  # pylint: disable=import-outside-toplevel
    from pynicotine.sdstats import FileTags  # pylint: disable=import-outside-toplevel

    original_init = mainwindow.MainWindow.__init__
    original_show_covers = sdcollectionpage.CollectionRow._show_covers  # pylint: disable=protected-access
    filled_rows = []
    results = {}

    def show_covers(row, items):
        filled_rows.append(row.index)
        original_show_covers(row, items)

    sdcollectionpage.CollectionRow._show_covers = show_covers  # pylint: disable=protected-access

    def create_albums():
        return [CollectionItem((f"/none/{number}/1.flac",), f"/none/{number}", f"Album {number:03}", "Someone", False,
                               1950 + number // 5, "Jazz", number, False, "someone", f"album {number}")
                for number in range(300)]

    def steps(window):

        profile = window.sd_users.own_profile
        page = profile.collection_page
        page.covers_name = "large"
        loose_song = CollectionItem(("/none/loose.flac",), "/none", "Loose", "Someone feat. Other", False, 1960, "Jazz",
                                    1, True, "someone feat. other", "loose")
        summary = {"items": (create_albums(), [loose_song]), "artists": {"/none/loose.flac": "Someone feat. Other"}}
        profile.get_collection = lambda _on_read: summary
        window.sd_users.show_own_profile("profile")
        yield 800

        # The first time, only the rows in sight, and only once
        profile.show("collection")
        yield 1000
        results["opened"] = filled_rows[:]
        results["num_in_sight"] = page.scrolled.get_height() // (page.cover_size + sdcollectionpage.TEXTS_HEIGHT) + 1

        # You erase what you were searching for at the very moment that the results are painted
        clock = page.view.get_frame_clock()

        def on_after_paint(_clock):
            clock.disconnect(handler_id)
            page.query = ""
            page.fill()

        page.query = "album 1"
        page.fill()
        handler_id = clock.connect("after-paint", on_after_paint)
        filled_rows.clear()
        yield 1000
        results["opened_again"] = filled_rows[:]

        # Smaller covers, from the middle of the list
        page.scrolled.get_vadjustment().set_value(3000)
        yield 500
        first_item, top = page._get_first_in_sight()  # pylint: disable=protected-access
        results["motions"] = []

        for name in ("small", "large"):
            buttons = list(page.size_box)
            buttons[name == "small"].set_active(True)
            has_moved = False

            for _try in range(400):
                has_moved = has_moved or page.motion.is_moving()

                if has_moved and not page.motion.is_held:
                    break

                yield 5

            row = next((row for row in page._get_rows()  # pylint: disable=protected-access
                        if first_item in page.rows[row.index]), None)
            results["motions"].append({
                "has_moved": has_moved, "opacity": page.scrolled.get_opacity(), "size": page.covers_name,
                "distance": abs(row.compute_bounds(page.scrolled)[1].get_y() - top) if row is not None else None})
            yield 300

        # The window gets narrower and wider, once more before the last change is over: the same covers in sight
        width = page.adaptive.width
        columns = page.num_columns
        results["widths"] = []

        for widths in ((width * 0.6,), (width,), (width * 0.8, width * 0.5)):
            first_item, _top = page._get_first_in_sight()  # pylint: disable=protected-access

            for new_width in widths:
                page.on_width(new_width)
                yield 5

            yield 500
            results["widths"].append([
                page.num_columns != columns,
                page._get_first_in_sight()[0] in page.rows[next(  # pylint: disable=protected-access
                    index for index, row in enumerate(page.rows) if first_item in row)]])

        page.on_width(width)
        yield 500

        # Leaving halfway: the list is there when you come back
        list(page.size_box)[1].set_active(True)
        yield 30
        profile.show("profile")
        yield 300
        profile.show("collection")
        yield 300
        results["opacity_after_leaving"] = page.scrolled.get_opacity()

        # With the animations of Windows off
        Gtk.Settings.get_default().props.gtk_enable_animations = False
        list(page.size_box)[0].set_active(True)
        results["held_without_animations"] = page.motion.is_held
        yield 300

        # With the arrows, over the title of a section
        page.fill()
        yield 500
        last_row = next(index for index, row in enumerate(page.rows) if not hasattr(row[0], "key")) - 1
        results["focus"] = []
        page._focus_cell(last_row, len(page.rows[last_row]) - 1)  # pylint: disable=protected-access
        yield 300

        for keyval in (Gdk.KEY_Right, Gdk.KEY_Left, Gdk.KEY_Down, Gdk.KEY_Up):
            page.on_key_pressed(None, keyval, 0, Gdk.ModifierType(0))
            yield 300
            cell = window.widget.get_focus()
            results["focus"].append(cell.get_ancestor(sdcollectionpage.CollectionRow).index - last_row)

        # A row that the list has just made isn't drawn yet, and it keeps the focus; a field of a hidden page doesn't
        focus = window.widget.get_focus()
        list_row = focus.get_ancestor(sdcollectionpage.CollectionRow).get_parent()
        list_row.set_child_visible(False)
        window.sd_chrome._leave_hidden_focus()  # pylint: disable=protected-access
        results["new_row"] = [focus.get_mapped(), window.widget.get_focus() is focus]
        list_row.set_child_visible(True)
        page.search_entry.grab_focus()
        focus = window.widget.get_focus()
        focus.get_parent().set_child_visible(False)
        window.sd_chrome._leave_hidden_focus()  # pylint: disable=protected-access
        results["hidden_field"] = [focus.get_mapped(), window.widget.get_focus() is focus]
        focus.get_parent().set_child_visible(True)

        # The header marks what is in sight, all of them have their turn, and the one you click stays marked at the top
        adjustment = page.scrolled.get_vadjustment()
        adjustment.set_value(0)
        yield 200
        results["marked"] = []
        results["num_out_of_sight"] = 0

        def get_marked():
            return next(button.title for button in page.place_buttons if button.has_css_class("sd-current"))

        for step in (120, -120):
            marked = []
            value = None

            while value != adjustment.get_value():
                value = adjustment.get_value()
                adjustment.set_value(value + step)
                yield 30
                place = page.places[[place.title for place in page.places].index(get_marked())]
                last_row = next((other.row - 2 for other in page.places if other.row > place.row), len(page.rows) - 1)
                bounds = [row.compute_bounds(page.scrolled)[1]
                          for row in page._get_rows()  # pylint: disable=protected-access
                          if place.row - 1 <= row.index <= last_row]
                results["num_out_of_sight"] += not any(
                    box.get_y() < adjustment.get_page_size() and box.get_y() + box.get_height() > 0 for box in bounds)

                if place.title not in marked:
                    marked.append(place.title)

            results["marked"].append(marked)

        results["places"] = [place.title for place in page.places]
        results["clicked"] = []

        for place, button in zip(page.places, page.place_buttons):
            button.emit("clicked")
            yield 400
            top_row = page._find_row(max(0, place.row - 1))  # pylint: disable=protected-access
            is_at_the_end = adjustment.get_value() >= adjustment.get_upper() - adjustment.get_page_size() - 1
            results["clicked"].append([
                get_marked(), is_at_the_end or round(top_row.compute_bounds(page.scrolled)[1].get_y())])

        # The ▶ of a song is as far from one side as from the other, and without a cover its icon grows with it
        cell = next(iter(page._get_rows())).cells[0]  # pylint: disable=protected-access
        cell.play_mark.set_visible(True)
        yield 100
        cover, bounds = cell.cell.cover, cell.play_mark.compute_bounds(cell.cell.cover)[1]
        results["play_margins"] = [cover.get_width() - bounds.get_x() - bounds.get_width(),
                                   cover.get_height() - bounds.get_y() - bounds.get_height()]
        results["icon"] = [cover.icon.get_pixel_size(), cover.get_width()]
        cell.play_mark.set_visible(False)

        # What a cover says first is what they are sorted by
        results["texts"] = {}

        for grouping in ("recent", "genres"):
            page.choose_grouping(grouping)
            yield 500
            row = next(row for row in page._get_rows() if row.index == 1)  # pylint: disable=protected-access
            results["texts"][grouping] = [label.get_label() for label in row.cells[0].cell.labels]

        # An album: its cover has a fixed size, and the ones under the songs are as high as they are wide
        page.show_album(page.items["albums"][0])
        yield 800
        album_page = page.album_page
        album_cover = album_page.box.get_first_child()

        while album_cover is not None and not isinstance(album_cover, sdcollectionpage.Cover):
            album_cover = album_cover.get_first_child()

        results["album_covers"] = [
            (cover.get_width(), cover.get_height())
            for cover in (album_cover, *(cell.cell.cover for cell in album_page.other_cells))]
        # Whose they are is said once, above: under each one, only its year
        results["other_texts"] = [
            [label.get_label() for label in cell.cell.labels[1:]] + [str(cell.item.year or "")]
            for cell in album_page.other_cells]

        # Its card, from top to bottom: the names, what can be done with it, a line and what it is
        texts = album_page.play_button.get_parent().get_parent()
        results["album_card"] = []
        part = texts.get_first_child()

        while part is not None:
            results["album_card"].append(type(part).__name__)
            part = part.get_next_sibling()

        # The title of a box, and what is said of it beside it, with their letters on the same line
        box = profile.create_dash_box("Songs", note="34 min")
        album_page.box.append(box)
        yield 300
        header = box.get_first_child()
        results["box_title"] = {"height": header.get_height(), "sizes": [], "lines": []}

        for label in find_labels(header.get_first_child()):
            font = label.get_pango_context().get_font_description()
            _found, bounds = label.compute_bounds(header)
            _x, layout_y = label.get_layout_offsets()
            results["box_title"]["sizes"].append((round(font.get_size() / 1024), int(font.get_weight())))
            results["box_title"]["lines"].append(
                bounds.get_y() + layout_y + label.get_layout().get_baseline() / 1024)

        album_page.box.remove(box)

        # The song that is playing: the bars come after its title. The animations are off here: they are still
        (song_path, row), = album_page.song_list.song_rows.items()
        get_playing = page.get_playing
        results["bars"] = []

        for playing in ((None, False), (song_path, True), (song_path, False)):
            page.get_playing = lambda playing=playing: playing
            album_page._update_playing()  # pylint: disable=protected-access
            yield 100
            results["bars"].append((row.sd_bars.get_visible(), row.sd_bars.is_moving(),
                                    row.has_css_class("sd-playing")))

        # The mark of what is playing goes from this album to another one of the artist, and back
        other_cell = album_page.other_cells[0]
        results["other_marks"] = []

        for file_path in (song_path, other_cell.item.file_paths[0], song_path):
            page.get_playing = lambda file_path=file_path: (file_path, True)
            album_page._update_playing()  # pylint: disable=protected-access
            results["other_marks"].append(other_cell.playing_mark.get_visible())

        # Said once: over the cover, but not when its songs are beside it
        page.get_playing = lambda: (song_path, True)
        results["cover_marks"] = []

        for shows_playing in (True, False):
            cell = sdcollectionpage.CollectionCell(100, page, width=100)
            cell.shows_playing = shows_playing
            cell.show_item(album_page.album, "")
            results["cover_marks"].append((cell.playing_mark.get_visible(), cell.has_css_class("sd-playing")))

        results["cover_bars"] = []

        for is_playing in (True, False):
            cell.bars.set_playing(is_playing)
            results["cover_bars"].append([(round(y + height, 3), height > width)
                                          for _x, y, width, height in cell.bars.get_shapes(20, 20)])

        page.get_playing = get_playing

        # A click only chooses a song; twice, or Enter, it plays from there to the end of the album
        played = []
        page.play_album = lambda file_paths, first_path=None, can_pause=True, **_kwargs: played.append(
            (file_paths, first_path))
        (song_path, row), = album_page.song_list.song_rows.items()
        song_list = row.get_parent()
        song_list.select_row(row)
        results["song"] = {"path": song_path, "is_chosen": row.is_selected(), "selected_path": album_page.selected_path,
                           "single_click": song_list.get_activate_on_single_click(), "played_by_click": len(played)}
        row.grab_focus()
        song_list.emit("activate-cursor-row")
        results["song"]["played"] = played

        # From one album to another, back to it, and back to the covers. The cover goes from its place to the other
        Gtk.Settings.get_default().props.gtk_enable_animations = True
        motion = profile.page_motion
        fill = album_page._fill  # pylint: disable=protected-access
        fills = []
        album_page._fill = lambda: fills.append(len(album_page.songs)) or fill()  # pylint: disable=protected-access
        results["album_motions"] = []

        def move(change):

            fills.clear()
            change()
            is_held, has_moved, has_cover = motion.is_held, False, False

            for _try in range(400):
                has_moved = has_moved or motion.is_moving()
                has_cover = has_cover or motion._new_cover is not None  # pylint: disable=protected-access

                if not motion.is_held:
                    break

                yield 5

            results["album_motions"].append({
                "is_held": is_held, "has_moved": has_moved, "has_cover": has_cover, "fills": fills[:],
                "opacity": profile.stack.get_opacity(), "is_visible": motion.get_visible(),
                "cover_opacity": album_page.cover.get_opacity(), "page": profile.page_id})

        yield 300
        yield from move(lambda: page.show_album(album_page.other_cells[2].item))
        yield 300
        yield from move(profile.go_back)
        yield 300
        yield from move(profile.go_back)
        yield 300
        yield from move(lambda: page.show_album(page.rows[0][0]))
        yield 300
        yield from move(profile.go_back)
        yield 300
        page.show_album(page.rows[0][0])
        yield 800

        # The artist, and from there another album: Back goes the same way
        def get_place():
            return [profile.page_id, page.album.title if profile.page_id == "album" else page.artist,
                    profile.get_back_text()]

        artist_page = page.artist_page
        first_album = album_page.album
        results["artist"] = {"places": []}
        yield from move(lambda: page.show_artist(first_album.artist))
        results["artist"]["places"].append(get_place())
        results["artist"]["num_albums"] = len(artist_page.album_cells)
        results["artist"]["songs"] = [row.sd_file_path for row in artist_page.song_rows.values()]
        results["artist"]["covers"] = [
            (cell.cell.cover.get_width(), cell.cell.cover.get_height()) for cell in artist_page.album_cells[:4]]
        yield 300
        other_album = artist_page.albums[1]
        yield from move(lambda: page.show_album(other_album))
        results["artist"]["places"].append(get_place())
        state = profile.get_place_state()

        for _step in range(3):
            yield 300
            profile.go_back()
            yield 600
            results["artist"]["places"].append(get_place())

        profile.show_place_state(state)
        yield 300
        results["artist"]["places"].append(get_place())
        page.show_artist(first_album.artist)  # where you come from: it's going back
        yield 300
        results["artist"]["places"].append(get_place())

        # The path of an album has whose it is, and leads there from any of their albums, with nothing left behind
        trail = page.trail[:]
        artist_albums = artist_page.albums[1:3]  # not the first one: you come from it, so it would be going back

        for album in artist_albums:
            page.show_album(album)
            yield 300

        results["artist"]["path"] = [
            page.get_album_artist(), [text for text, _action, _widgets in profile.crumbs], len(page.trail) - len(trail)]
        page.go_up_to_artist()
        yield 300
        results["artist"]["path_up"] = [*get_place()[:2], page.trail == trail]

        # Played from a song of the list, and from the button
        played = []
        artist_page.play_songs("/none/loose.flac")
        artist_page.on_play_clicked()
        yield 1500
        results["artist"]["played"] = [(len(file_paths), first_path) for file_paths, first_path in played]

        # All the albums with their songs, one under the other: they play down the page, and either end can go first
        def get_blocks():
            return [[block.album.year for block in artist_page.album_blocks],
                    all(len(block.song_list.song_rows) == len(block.album.file_paths)
                        for block in artist_page.album_blocks),
                    len(artist_page.album_cells)]

        artist_page.on_view_toggled(SimpleNamespace(get_active=lambda: True), None, True)

        for _try in range(100):
            yield 100

            if get_blocks()[1]:
                break

        results["artist"]["blocks"] = [get_blocks()]
        blocks = artist_page.album_blocks
        results["artist"]["blocks_in_boxes"] = (
            all(block.has_css_class("sd-card") for block in blocks) and artist_page.albums_box.get_spacing())
        side = blocks[0].side
        column = side.get_parent()
        side_height, block_height = side.get_height(), blocks[0].get_height()

        # As if it had more songs, half gone by: what it is stays in sight, and never goes out of its box
        tops = []
        adjustment = column.adjustment
        column.adjustment = SimpleNamespace(get_page_size=lambda: 2 * side_height)  # that window is too low for it

        for hidden_height in (0, 40, 1000):
            column.hidden_height = hidden_height
            column.queue_allocate()
            column.allocate(column.get_width(), side_height + 100, -1, None)
            tops.append(round(side.compute_bounds(column)[1].get_y()))

        column.adjustment = SimpleNamespace(get_page_size=lambda: side_height - 1)
        column.allocate(column.get_width(), side_height + 101, -1, None)
        tops.append(round(side.compute_bounds(column)[1].get_y()))
        column.adjustment = adjustment
        column.hidden_height = 0
        column.queue_allocate()
        results["artist"]["block_side"] = [
            blocks[0].cover.get_width() == side.get_width() == blocks[0].cover.get_height(),
            side_height <= block_height, tops]
        rows = [block.song_list.get_row_at_index(0) for block in blocks[:2]]
        blocks[0].song_list.select_row(rows[0])
        blocks[1].song_list.select_row(rows[1])
        results["artist"]["blocks_chosen"] = [
            block.song_list.get_selected_row() is not None for block in blocks[:2]]
        num_played = len(played)
        blocks[1].song_list.emit("row-activated", rows[1])
        results["artist"]["blocks_played"] = [
            [len(file_paths) == sum(len(album.file_paths) for album in artist_page.albums),
             first_path == rows[1].sd_file_path] for file_paths, first_path in played[num_played:]]
        artist_page.on_order_clicked()

        for _try in range(100):
            yield 100

            if get_blocks()[1]:
                break

        results["artist"]["blocks"].append(get_blocks())
        artist_page.on_order_clicked()
        artist_page.on_view_toggled(SimpleNamespace(get_active=lambda: True), None, False)
        yield 300
        results["artist"]["blocks"].append(get_blocks())

        # The hearts: a loose song and six of the albums. With more than five, the rest are one click away
        def get_favorites():
            song_list = artist_page.favorites_list
            return [artist_page.favorites_box.get_visible(),
                    0 if song_list is None else len(song_list.song_rows),
                    artist_page.song_rows["/none/loose.flac"].sd_heart.is_on]

        results["favorites"] = favorites = [get_favorites()]

        # The block that comes out above doesn't move the row from under the pointer, on a long page or on a short one
        def get_row_top():
            row = artist_page.song_rows["/none/loose.flac"]
            return row.compute_point(artist_page.widget, Graphene.Point())[1].y

        results["row_moves"] = row_moves = []
        adjustment = artist_page.widget.get_vadjustment()

        for is_short in (False, True):
            artist_page.box.get_last_child().get_last_child().set_visible(not is_short)
            adjustment.set_value(0)
            yield 300

            for _click in range(2):
                top = get_row_top()
                artist_page.loose_list.set_state_flags(Gtk.StateFlags.PRELIGHT, False)
                artist_page.song_rows["/none/loose.flac"].sd_heart.emit("clicked")
                yield 300
                row_moves.append([round(get_row_top() - top), adjustment.get_value() > 0])

        artist_page.song_rows["/none/loose.flac"].sd_heart.emit("clicked")
        yield 300
        favorites.append(get_favorites())
        album_paths = [file_path for album in artist_page.albums for file_path in album.file_paths][:6]

        for file_path in album_paths:
            page.lists.toggle_favorite(file_path)

        yield 300
        favorites.append(get_favorites())
        artist_page.on_show_favorites()
        favorites.append(get_favorites())
        first_list = page.lists.get_items()[0]
        results["favorites_list"] = [first_list.title, len(first_list.songs)]

        # The song that sounds is in two lists: only the one you are listening to is marked
        class Player:  # pylint: disable=too-few-public-methods
            file_path, is_playing, given_queue = first_list.file_paths[0], True, ()

        lists = page.lists.lists
        list_id = lists.create("Party", first_list.songs[:2])
        page.lists.get_items()
        get_player, page.get_player = page.get_player, lambda: Player
        in_player = [[page.is_in_player(item) for item in lists.get_items()]]
        Player.given_queue = first_list.file_paths
        page._played_list = (list_id, first_list.file_paths)  # pylint: disable=protected-access
        in_player.append([page.is_in_player(item) for item in lists.get_items()])
        page.get_player = get_player
        results["lists_in_player"] = in_player

        # Add songs: what it proposes, one that is added and taken out again, and an order where they aren't dragged
        page.show_album(lists.get_item(list_id))
        yield 500
        list_page, flyout = page.album_page, page.album_page.add_flyout
        list_page.add_button.emit("clicked")
        yield 300
        rows = list(flyout.song_list)
        steps_seen = [[bool(rows), any(row.song.file_path in list_page.album.file_paths for row in rows)]]
        song = rows[0].song

        for _index in range(2):
            rows[0].emit("activate")
            yield 200
            steps_seen.append([song.file_path in list_page.album.file_paths, rows[0].mark.get_icon_name(),
                               flyout.popover is not None])

        flyout.entry.set_text(song.title)
        flyout._find()  # pylint: disable=protected-access
        steps_seen.append(song.file_path in [found.file_path for found in flyout.songs])
        flyout.entry.set_text("zzzz")
        flyout._find()  # pylint: disable=protected-access
        steps_seen.append(flyout.group_label.get_label())
        flyout.popover.popdown()
        yield 300
        steps_seen.append(list_page.song_list.reorder is not None)
        list_page.order_dropdown.set_selected(3)
        yield 300
        steps_seen.append([lists.get_order(list_id), list_page.song_list.reorder is not None])
        page.lists.set_order(list_id, "own")
        lists.remove(list_id)
        results["add_songs"] = steps_seen
        page.on_lists_changed()
        page.show_artist(artist_page.artist)
        yield 500

        for file_path in ("/none/loose.flac", *album_paths):
            page.lists.toggle_favorite(file_path)

        yield 300
        favorites.append(get_favorites())
        page.lists.lists.remove(FAVORITES)
        profile.show("collection")
        yield 300
        page.show_album(page.rows[0][0])
        yield 800

        # The page of an artist is as you left it when you come back from another one, and starts at the top when it's
        # opened again
        def get_artist_place():
            return [page.artist, artist_page.is_showing_related,
                    round(artist_page.widget.get_vadjustment().get_value())]

        results["artist"]["positions"] = positions = []
        items = page.items
        page.items = {**items, "artists": create_artist_items(*summary["items"], {}, {}) + [
            ArtistItem(f"Other {number}", "Jazz", 1, 0, 1, f"other {number}", f"other {number}")
            for number in range(9)]}
        profile.show("collection")
        page.show_artist(first_album.artist)
        yield 300
        more_albums = artist_page.more_albums
        results["artist"]["asked_covers"] = asked_covers = []
        has_pictures = config.sections["souldigger"]["artist_pictures"]
        config.sections["souldigger"]["artist_pictures"] = True
        more_albums._missing_covers = SimpleNamespace(
            prepare=lambda _artist, _own_titles: None,
            get_cover=lambda artist, album: asked_covers.append((artist, album.title)))
        more_albums._fill([MissingAlbum("Not mine", "2001", 2)])
        more_albums._fill([MissingAlbum("Not mine", "2001", 2), MissingAlbum("Another", "", 2)])
        artist_page.on_show_related()
        yield 300
        artist_page.widget.get_vadjustment().set_value(900)
        yield 100
        positions.append(get_artist_place())
        page.show_artist("Other 1")
        yield 300
        positions.append(get_artist_place())
        profile.go_back()
        yield 500
        positions.append(get_artist_place())
        profile.go_back()
        page.show_artist(first_album.artist)
        yield 300
        positions.append(get_artist_place())
        config.sections["souldigger"]["artist_pictures"] = has_pictures
        more_albums._missing_covers = None
        page.items = items
        profile.go_back()
        page.show_album(page.rows[0][0])
        yield 800

        # Another click halfway, and another page: nothing stays hidden
        page.show_album(album_page.other_cells[1].item)
        yield 60
        page.show_album(album_page.album)
        profile.show("history")
        yield 600
        results["after_leaving"] = (profile.stack.get_opacity(), motion.get_visible(), motion.is_held)

        # The list goes to another section as if it were a page, and its label to the other one
        profile.show("collection")
        page.choose_grouping("years")
        yield 500
        page.scrolled.get_vadjustment().set_value(0)
        yield 500
        page.jump_to(page.places[len(page.place_buttons) - 1])
        has_moved = False
        new_part_height = 0

        for _try in range(400):
            has_moved = has_moved or page.jump_motion.is_moving()

            if page.jump_motion._new_part is not None:
                new_part_height = page.jump_motion._new_part.get_bounds().get_height()

            if has_moved and not page.jump_motion.is_moving():
                break

            yield 5

        yield 300
        results["jump"] = (has_moved, page.scrolled.get_opacity(), get_marked() == page.place_buttons[-1].title)
        # The covers of the other part come in with it, not at the end
        results["jump_new_part"] = new_part_height > page.scrolled.get_height() / 2

        # Esc: first the search, back to where the list was, and then the page
        def get_list_place():
            return [profile.page_id, page.search_entry.get_text(), page.kind, page.grouping,
                    round(page.scrolled.get_vadjustment().get_value() / 4)]

        page.jump_to(page.places[3])
        yield 800
        escape = window.sd_users.on_own_profile_escape
        results["escape"] = [get_list_place()]
        page.search_entry.set_text("album 1")
        yield 400
        page.show_kind("albums")
        page.choose_grouping("genres")
        yield 300
        num_found = page.num_shown
        page.show_album(page.rows[0][0])
        yield 600
        escape()
        yield 600
        results["escape_from_album"] = [profile.page_id, page.search_entry.get_text(), page.num_shown == num_found]
        escape()
        yield 800
        results["escape"].append(get_list_place())
        escape()
        yield 300
        results["escape_from_collection"] = profile.page_id
        results["escape_from_history"] = []

        for name in (None, "someone"):
            profile.show("history", history_user=name)
            yield 300

            if name is None:
                profile.history_entry.set_text("song")

            for _try in range(2 if name is None else 1):
                escape()
                yield 200
                results["escape_from_history"].append(profile.page_id)

        profile.show("collection")
        yield 500

        # Nothing over the list moves as it scrolls, not even with names that don't fit
        genres = ["Jazz", *(f"Genre {number:02}" for number in range(20)), "Cumbia Electrónica", "A name " * 12]
        summary = {"items": ([album._replace(genre=genres[number // 12] if number < 276 else f"Small {number // 2}")
                              for number, album in enumerate(create_albums())], [loose_song]),
                   "artists": summary["artists"]}
        page.choose_grouping("genres")
        page.refresh()
        yield 800
        results["steady"] = {}
        adjustment = page.scrolled.get_vadjustment()

        def get_places():
            places = []

            for widget in (page.card, page.header, page.search_entry, page.size_box, page.grouping_dropdown,
                           *page.place_buttons):
                bounds = widget.compute_bounds(window.widget)[1]
                places.append((bounds.get_x(), bounds.get_y(), bounds.get_width()))

            bounds = page.more_button.compute_bounds(window.widget)[1]
            places.append(round(bounds.get_x() + bounds.get_width()) if page.more_button.get_visible() else None)
            return places

        for size in ("small", "large"):
            page.covers_name = size
            page.on_width(page.adaptive.width)
            yield 300

            for grouping in ("years", "genres", "recent"):
                page.choose_grouping(grouping)
                yield 400
                adjustment.set_value(0)
                yield 100
                places = [get_places()]
                names = set()

                while adjustment.get_value() < adjustment.get_upper() - adjustment.get_page_size() - 1:
                    adjustment.set_value(adjustment.get_value() + 300)
                    yield 30
                    names.add(page.more_label.get_label())
                    places.append(get_places())

                results["steady"][f"{size} {grouping}"] = (sum(place != places[0] for place in places), len(names))

        # Under "Other genres", which one is each
        page.choose_grouping("genres")
        yield 400
        # All the genres: in groups, by name, and one of the small ones by what you type
        panel = page.genre_panel
        results["genre_panel"] = genre_panel = {}
        adjustment.set_value(0)

        for _try in range(50):
            # The genre in sight is looked for once the page is painted: a busy computer takes longer
            yield 100

            if page.shown_place == page.places[0]:
                break

        page.more_button.emit("clicked")
        yield 400
        genre_panel["is_inside"] = panel.popover.get_child().get_width() <= page.scrolled.get_width() - 2 * 32
        genre_panel["has_focus"] = panel.popover.get_root().get_focus().is_ancestor(panel.entry)
        genre_panel["shown"] = [len(panel.shown_lines), len(page.places)]
        genre_panel["current"] = [line.genre.title for line in panel.shown_lines if line.has_css_class("sd-current")]
        genre_panel["is_marked"] = [page.more_button.has_css_class("sd-open")]
        panel.entry.set_text("small 139")
        yield 200
        genre_panel["small"] = [line.genre.title for line in panel.shown_lines]
        panel.entry.set_text("nothing like it")
        yield 200
        genre_panel["empty"] = [len(panel.shown_lines), panel.empty_label.get_visible()]
        panel.entry.set_text("")
        panel.order_buttons["name"].set_active(True)
        yield 200
        genre_panel["by_name"] = [panel.shown_lines[0].genre.title, panel.shown_lines[-1].genre.title]
        panel.order_buttons["families"].set_active(True)
        panel.entry.set_text("genre 07")
        panel.entry.emit("activate")
        yield 1000
        genre_panel["chosen"] = [page.shown_place.title, panel.popover is None]
        genre_panel["is_marked"].append(page.more_button.has_css_class("sd-open"))
        page.jump_to(page.places[-1])
        yield 800
        results["small_genres"] = [page.places[-1].title, [
            cell.cell.labels[2].get_label() for row in page._get_rows()  # pylint: disable=protected-access
            for cell in row.cells if cell.item is not None and cell.item.genre in page.small_genres][:2]]
        page.show_kind("artists")
        yield 400
        artist = page.items["artists"][0]
        cell = ArtistCell(page, 100)
        small_cell = ArtistCell(page, is_small=True)

        for each in (cell, small_cell):
            each.show_item(artist, "Small 138")
            results["small_genres"].append(each.cell.labels[1].get_label())

        # With enough families, the sections are theirs, and the panel is the way to each genre
        page.show_kind("albums")
        yield 400
        old_summary = summary
        names = (["Punk"] * 100 + ["Metal"] * 60 + ["Oi!"] * 2 + ["Dub"] * 60 + ["Rap"] * 40 + ["Trap"] * 1
                 + ["Xyz"] * 7 + [""] * 30)
        summary = {**summary, "items": ([album._replace(genre=names[number])
                                         for number, album in enumerate(create_albums())], [loose_song])}
        page.refresh()
        yield 800
        results["families"] = families = {
            "places": [(place.title, place.count) for place in page.places],
            "more": [page.more_button.get_visible(), page.more_label.get_label()]}
        page.more_button.emit("clicked")
        yield 400
        families["panel"] = [line.genre.title for line in panel.shown_lines]
        families["menu"] = page.popup_genre_menu(panel.shown_lines[0], "Oi!", 0, 0)
        yield 200
        panel.close()
        families["chosen"] = []

        for name in ("Dub", "Oi!"):
            page.on_genre_chosen(next(genre for genre in page.genres if genre.title == name))
            yield 900
            top_row = min((row for row in page._get_rows()  # pylint: disable=protected-access
                           if row.compute_bounds(page.scrolled)[1].get_y() > -20), key=lambda row: row.index)
            items = page.rows[top_row.index]
            families["chosen"].append([page.shown_place.title, items[0].title, sorted({
                page.get_item_note(item) for item in items if not isinstance(item, sdcollectionpage.Divider)})])

        summary = old_summary
        page.refresh()
        yield 800

        # From the player to what is playing: a loose one, even if a search leaves it out, and one of an album
        results["playing"] = []
        page.search_entry.set_text("nothing like this")
        yield 400

        for item in (loose_song, page.items["albums"][200]):
            page.get_playing = lambda item=item: (item.file_paths[0], True)
            window.sd_users.show_in_collection(item.file_paths[0])
            yield 900
            cells = [cell for row in page._get_rows() if row.get_mapped()  # pylint: disable=protected-access
                     for cell in row.cells if cell.item is item]
            results["playing"].append((
                profile.page_id, page.kind, page.query, page.album is item,
                [(cell.bars.get_visible(), cell.bars.is_moving()) for cell in cells if cell.get_mapped()]))

        # A loose song, from the player: Back returns to what the list showed and to where it was, also with the page of
        # an album between them, and with what has come meanwhile
        def get_list_state():
            item, top = page._get_first_in_sight(True)  # pylint: disable=protected-access
            adjustment = page.scrolled.get_vadjustment()
            return [profile.page_id, page.kind, page.query, page.search_entry.get_text(), item and item.title,
                    round(top), adjustment.get_value() > 0]

        results["returning"] = returning = []
        window.sd_users.show_own_profile("collection")
        page.kind_buttons["albums"].set_active(True)

        for query, has_album, has_new in (("", False, False), ("album 1", False, False), ("", True, False),
                                          ("", True, True)):
            page.search_entry.set_text(query)
            yield 400

            if query:
                page.show_kind("albums")

            page.scrolled.get_vadjustment().set_value(900)
            yield 300
            states = [get_list_state()]

            if has_album:
                page.show_album(page.items["albums"][3])
                yield 300

            window.sd_users.show_in_collection(loose_song.file_paths[0])
            yield 500
            states.append(get_list_state())

            if has_new:
                old_items, summary = summary["items"], dict(summary)
                summary["items"] = ([album._replace(added_at=album.added_at + 1) for album in old_items[0]],
                                    old_items[1])

            for _step in range(1 + has_album):
                window.sd_chrome.go_back()
                yield 500

            states.append(get_list_state())
            returning.append(states)

        window.sd_users.show_in_collection(page.items["albums"][200].file_paths[0])
        yield 500

        # Asked for again, with it in sight: nothing moves, but it says that it's there. Click after click, once. Out of
        # sight, the list goes to it first
        results["here"] = here = {}
        (album_path,), chrome = page.items["albums"][200].file_paths, window.sd_chrome
        num_places = len(chrome.back_stack)

        # The light goes out little by little, and its letters with it. Asked for again halfway, it comes back
        Gtk.Settings.get_default().props.gtk_enable_animations = True
        get_playing, page.get_playing = page.get_playing, lambda: (album_path, True)
        page.album_page._update_playing()  # pylint: disable=protected-access
        row = page.album_page.song_list.song_rows[album_path]
        title_label = row.get_child().get_first_child().get_next_sibling().get_first_child()
        window.sd_users.show_in_collection(album_path)
        yield 200
        here["fade"], colors = [], set()

        for is_again in (True, False):
            for _try in range(200):
                if row.has_css_class("sd-found-out"):
                    break
                yield 20

            here["fade"].append([row.has_css_class("sd-found"), row.has_css_class("sd-found-out")])

            if is_again:
                window.sd_users.show_in_collection(album_path)
                yield 200
                here["fade"].append([row.has_css_class("sd-found"), row.has_css_class("sd-found-out")])

        for _try in range(200):
            if not row.has_css_class("sd-found-out"):
                break
            colors.add(title_label.get_color().to_string())
            yield 20

        here["has_steps"] = len(colors) > 5
        here["fade"].append([row.has_css_class("sd-found"), row.has_css_class("sd-found-out")])
        page.get_playing = get_playing
        page.album_page._update_playing()  # pylint: disable=protected-access

        for name, is_animated in (("light", True), ("still_light", False)):
            Gtk.Settings.get_default().props.gtk_enable_animations = is_animated
            window.sd_users.show_in_collection(album_path)
            yield 200
            row = page.album_page.song_list.song_rows[album_path]
            here[name] = [css_class for css_class in ("sd-found", "sd-here-light") if row.has_css_class(css_class)]
            sdhere.stop(row)

        window.sd_users.show_in_collection(loose_song.file_paths[0])
        yield 900
        num_places_after = len(chrome.back_stack)
        cell = page._find_cell(loose_song, next(  # pylint: disable=protected-access
            index for index, row in enumerate(page.rows) if loose_song in row))
        here["on_arrival"] = cell.has_css_class("sd-here-light")

        for name, is_animated in (("row_still_light", False), ("row_light", True)):
            Gtk.Settings.get_default().props.gtk_enable_animations = is_animated
            value = page.scrolled.get_vadjustment().get_value()

            for _click in range(3):
                window.sd_users.show_in_collection(loose_song.file_paths[0])

            here[name] = [css_class for css_class in ("sd-found", "sd-here-light")
                          if cell.has_css_class(css_class)]
            here[name].append(page.scrolled.get_vadjustment().get_value() - value)
            yield 2400
            here[name].append(cell.has_css_class(here[name][0]) or cell.has_css_class("sd-found-out"))

        here["num_new_places"] = [num_places_after - num_places, len(chrome.back_stack) - num_places_after]
        songs = page.items["songs"]
        page.items["songs"] = [
            *(CollectionItem((f"/none/s{number}.flac",), "/none", f"S {number}", "Someone", False, 1970, "Jazz", 1,
                             True, "someone", f"s {number}") for number in range(200)), loose_song]
        page._shown = None  # pylint: disable=protected-access
        page.fill()
        yield 500
        index = next(index for index, row in enumerate(page.rows) if loose_song in row)
        page.jump(0 if index else len(page.rows) - 1)
        yield 500
        cell = page._find_cell(loose_song, index)  # pylint: disable=protected-access
        here["was_whole"] = cell is not None and page._is_whole(cell)  # pylint: disable=protected-access
        window.sd_users.show_in_collection(loose_song.file_paths[0])
        here["has_come"] = False

        for _try in range(100):
            yield 20
            cell = page._find_cell(loose_song, index)  # pylint: disable=protected-access

            if cell is not None and cell.has_css_class("sd-found"):
                here["has_come"] = page._is_whole(cell)  # pylint: disable=protected-access
                break

        page.items["songs"] = songs
        page._shown = None  # pylint: disable=protected-access
        page.fill()
        yield 500

        # Once it's there, the section over the list is the one in sight, also if the list doesn't move any more
        profile.show("collection")
        page.kind_buttons["albums"].set_active(True)
        yield 500
        index = page._get_top_row(page.places[-1])  # pylint: disable=protected-access
        page.jump(index)
        yield 500
        page._show_place(page.places[0])  # pylint: disable=protected-access
        page.jump(index)
        yield 500
        place = page._get_place_in_sight()  # pylint: disable=protected-access
        results["place_after_going"] = (page.places.index(page.shown_place), page.places.index(place))
        page.kind_buttons["songs"].set_active(True)
        yield 500

        # Off the screen nothing moves
        profile.show("collection")
        yield 500
        bars = next(cell.bars for row in page._get_rows()  # pylint: disable=protected-access
                    for cell in row.cells if cell.item is loose_song and cell.get_mapped())

        def get_feet():
            return sorted({round(y + height, 3) for _x, y, _width, height in bars.get_shapes(20, 20)})

        page.get_playing = lambda: (loose_song.file_paths[0], True)
        page._update_playing()  # pylint: disable=protected-access
        results["bars_moving"] = [bars.is_moving()]
        results["bars_feet"] = [get_feet()]

        # Paused, they go down to the dots and then cost nothing
        page.get_playing = lambda: (loose_song.file_paths[0], False)
        page._update_playing()  # pylint: disable=protected-access
        results["bars_moving"].append(bars.is_moving())
        results["bars_feet"].append(get_feet())
        yield 500
        results["bars_feet"].append(get_feet())
        results["bars_moving"].append(bars.is_moving())
        results["bars_paused"] = [height for *_place, height in bars.get_shapes(20, 20)]
        page.get_playing = lambda: (loose_song.file_paths[0], True)
        page._update_playing()  # pylint: disable=protected-access
        results["bars_moving"].append(bars.is_moving())
        profile.show("profile")
        yield 600
        results["bars_moving"].append(bars.is_moving())
        profile.show("collection")
        page.kind_buttons["albums"].set_active(True)
        yield 500

        # The artists: those with an album first, in circles, and the others in small rows. What each list is sorted by
        # is its own
        results["artists"] = artists = {}
        grouping = page.grouping
        tags = {f"/a/{number}/1.flac": f"Artist {number:02}" for number in range(30)}
        tags.update({f"/a/song {number}.flac": f"Only {number:02}" for number in range(9)})
        tags["/a/together.flac"] = "Artist 03 & Only 02"
        file_tags = {path: FileTags("Jazz", artist, path if path.endswith("/1.flac") else None, None, 2000)
                     for path, artist in tags.items()}
        summary = {"items": create_items([(f"/a/{number}", [f"/a/{number}/1.flac"]) for number in range(30)],
                                         [path for path in tags if not path.endswith("/1.flac")], file_tags, {}),
                   "artists": tags}
        page.refresh()
        page.kind_buttons["artists"].set_active(True)
        yield 600
        artists["grouping"] = [grouping, page.grouping, page.pictures_button.get_visible()]
        artists["num_shown"] = page.num_shown
        artists["dividers"] = [row[0].count for row in page.rows if not hasattr(row[0], "key")]
        artists["places"] = [place.title for place in page.places]
        page.get_playing = lambda: ("/a/together.flac", True)
        page._update_playing()  # pylint: disable=protected-access
        cells = [cell for row in page._get_rows() for cell in row.cells  # pylint: disable=protected-access
                 if cell.item is not None and cell.get_child_visible()]
        artists["playing"] = [cell.item.name for cell in cells if cell.has_css_class("sd-playing")]

        # A light crosses its ring; paused halfway it goes out, and off the screen or without animations nothing moves
        ring = next(cell for cell in cells if cell.has_css_class("sd-playing")).cover_box
        artists["ring"] = [ring.is_crossing()]
        page.get_playing = lambda: ("/a/together.flac", False)
        page._update_playing()  # pylint: disable=protected-access
        yield 600
        artists["ring"].append(ring.is_moving())
        page.get_playing = lambda: ("/a/together.flac", True)
        page._update_playing()  # pylint: disable=protected-access
        artists["ring"].append(ring.is_crossing())
        settings = Gtk.Settings.get_default()
        settings.set_property("gtk-enable-animations", False)
        artists["ring"].append(ring.is_moving())
        settings.set_property("gtk-enable-animations", True)
        artists["ring"].append(ring.is_moving())
        profile.show("profile")
        yield 600
        artists["ring"].append(ring.is_moving())
        profile.show("collection")
        yield 300
        cells = [cell for row in page._get_rows() for cell in row.cells  # pylint: disable=protected-access
                 if cell.item is not None and cell.get_child_visible()]
        artists["shapes"] = sorted({
            (cell.is_small, cell.cell.cover.get_width() == cell.cell.cover.get_height(),
             cell.cell.cover.get_width() > 40)
            for cell in cells if cell.get_mapped()})
        artists["texts"] = [label.get_label() for label in cells[3].cell.labels]

        # From one to the next one, as in the list; Back goes to the list, where it was
        page.jump(2)
        yield 400
        value = page.scrolled.get_vadjustment().get_value()
        page.open_item(page.items["artists"][29])
        yield 400
        artists["neighbors"] = [page.artist]

        for step in (1, 1, -1):
            profile.neighbor_buttons[step].emit("clicked")
            yield 300
            artists["neighbors"].append(page.artist)

        artists["back_text"] = profile.get_back_text()
        page.artist = page.items["artists"][0].name
        profile.show("artist")
        yield 300
        artists["at_the_start"] = [button.get_sensitive() for button in profile.neighbor_buttons.values()]

        # With one album, its songs are there too. The ones of the same genre: first a row, and all of them with a click
        artists["only_album"] = [len(artist_page.album_cells), len(artist_page.song_list.song_rows)]
        artists["related"] = [len(artist_page.related_cells)]
        artist_page.on_show_related()
        yield 100
        artists["related"].append(len(artist_page.related_cells))
        artists["is_related_to_itself"] = page.artist in [cell.item.name for cell in artist_page.related_cells]
        profile.go_back()
        yield 500
        artists["back"] = [profile.page_id, page.kind, page.scrolled.get_vadjustment().get_value() == value]
        artists["neighbors_shown"] = profile.neighbor_box.get_visible()

        # The pictures added without you, a page at a time: going on says that those you didn't click are fine. Those
        # you clicked are for the end, and in the page of an artist, reached from the player, the others open as always
        review_steps = []
        artists["review"] = review_steps
        review = page.review
        names = [item.name for item in page.items["artists"]]
        changed = []
        review.on_change = lambda file_names, on_done: (changed.append(len(file_names)), on_done())

        def add_review_step():
            review_steps.append([len(read_list(UNSEEN)), len(read_list(MARKED)), page.is_reviewing,
                                 page.search_entry.get_mapped(), page.list_box.get_mapped()])

        for name in names:
            add_to_list(UNSEEN, ArtistPicture(name).file_name)

        page.fill()
        page.on_review_pictures()
        yield 500
        num_cells = review.picture_page.num_cells
        artists["review_fits"] = [
            1 < num_cells < len(names), len(review.picture_page.cells) == num_cells,
            all(cell.get_allocation().y + cell.get_height() <= review.picture_page.get_height()
                for cell in review.picture_page.cells)]
        add_review_step()

        for index in (0, 1, 1):
            review.picture_page.cells[index].emit("clicked")

        artists["review_marks"] = [cell.mark.get_visible() for cell in review.picture_page.cells[:3]]
        add_review_step()
        review.next_button.emit("clicked")
        yield 200
        artists["review_saved"] = len(names) - len(read_list(UNSEEN)) == num_cells - 1
        page.show_artist(names[0])
        yield 300
        page.open_artist(artist_page.related_cells[0], artist_page.related_cells[0].item)
        yield 300
        artists["reviewing"] = (page.artist == artist_page.related_cells[0].item.name
                                or page.trail[-1][0] == "artist")
        profile.go_back()
        yield 300
        profile.go_back()
        yield 500
        # Where you left it
        artists["review_index"] = [review.index == num_cells]
        review.previous_button.emit("clicked")
        artists["review_index"].append(review.index == 0 and review.picture_page.cells[0].mark.get_visible())

        for _number in range(20):
            if page.is_reviewing:
                review.next_button.emit("clicked")
                yield 100

        artists["review_changed"] = changed
        add_review_step()
        set_list(UNSEEN, ())
        set_list(MARKED, ())
        page.fill()
        yield 200

        page.kind_buttons["albums"].set_active(True)
        yield 500
        artists["grouping_after"] = page.grouping

        # The loose songs in piles, that open and play as an album; those of a search, and by date, in a list
        results["piles"] = piles = {}
        old_summary = summary
        tags = {f"/p/{number}.flac": FileTags(
            "Dub" if number < 5 else "House", f"Artist {number % 3}", None, None, 1999)
                for number in range(9)}
        tags.update({f"/p/{album}/{number}.flac": FileTags(genre, artist or f"Artist {number}", album, None, 2000)
                     for album, genre, artist in (("Own", "Dub", "Artist 0"), ("Mix", "House", None),
                                                  ("Other mix", "Dub", None)) for number in range(4)})
        summary = {"items": create_items(
            [(f"/p/{album}", [path for path in tags if path.startswith(f"/p/{album}/")])
             for album in ("Own", "Mix", "Other mix")], [path for path in tags if path.count("/") == 2], tags, {}),
            "artists": {path: file_tags.artist for path, file_tags in tags.items()}}
        page.get_playing = lambda: (None, False)
        page.choose_grouping("genres")
        page.kind_buttons["songs"].set_active(True)
        page.refresh()
        yield 600
        # Over them, the title of your lists, with nothing yet, and their own one
        piles["sections"] = [row[0].title for row in page.rows if isinstance(row[0], sdcollectionpage.Divider)]
        first_index = page.row_kinds.index("albums")
        first_pile = page.rows[first_index][0]
        piles["titles"] = [[item.title, len(item.file_paths)] for item in page.rows[first_index]]
        pile_row = next(row for row in page._get_rows() if row.index == first_index)  # pylint: disable=protected-access
        song_tools = next(row.title_tools for row in page._get_rows()  # pylint: disable=protected-access
                          if row.index == first_index - 1)
        played.clear()
        page.play_album = lambda file_paths, first_path=None, can_pause=True, **_kwargs: played.append(
            (file_paths, first_path))
        song_tools.shuffle_button.emit("clicked")
        piles["num_shuffled"] = len(played.pop()[0])
        pile_cell = pile_row.cells[0]
        piles["has_menu"] = page.popup_item_menu(pile_cell, first_pile, 20, 20)
        yield 300
        next(child for child in pile_cell.observe_children() if isinstance(child, Gtk.Popover)).popdown()
        yield 300
        page.open_item(first_pile)
        yield 400
        piles["opened"] = [profile.page_id, page.album.title, len(album_page.song_list.song_rows),
                           profile.get_back_text()]
        song_list = album_page.song_list
        song_list.emit("row-activated", song_list.get_row_at_index(2))
        file_paths, first_path = played.pop()
        piles["played"] = [len(file_paths), file_paths.index(first_path)]
        profile.go_back()
        yield 300
        piles["back"] = [profile.page_id, page.kind]
        page.show_file("/p/8.flac")
        yield 500
        piles["from_player"] = [page.album.title, "/p/8.flac" in album_page.song_list.song_rows]
        profile.go_back()
        yield 300
        page.search_entry.set_text("house")
        yield 500
        page.show_kind("songs")
        yield 300
        piles["search"] = [len(page.rows), page.is_song_list, page.size_box.get_visible()]
        cell = page._get_rows().__next__().cells[0]  # pylint: disable=protected-access
        # A click chooses it, also on its cover; a double click or Enter play it
        click, = (controller for controller in cell.observe_controllers()
                  if isinstance(controller, Gtk.GestureClick) and controller.get_button() == Gdk.BUTTON_PRIMARY)
        piles["click"] = clicks = []

        for num_press in (1, 2):
            click.emit("released", num_press, 20, 20)
            clicks.append([len(played), cell.has_css_class("sd-current")])

        page.choose_song("/p/other.flac")
        clicks.append(cell.has_css_class("sd-current"))
        page.search_entry.set_text("")
        yield 300
        piles["after_search"] = [page.kind, page.kind_buttons["all"].get_visible()]

        # A few songs and nothing else fill the box: large, and with as many columns as songs
        page.search_entry.set_text("5")
        yield 500
        cell = page._get_rows().__next__().cells[0]  # pylint: disable=protected-access
        played.clear()
        cell.play_button.emit("clicked")
        piles["few"] = [page.kind, page.get_row_shape(0), page.get_row_height(0), cell.duration_label.get_visible(),
                        len(played), cell.has_css_class("sd-in-columns")]
        num_columns, page.num_song_columns = page.num_song_columns, 3
        piles["few_columns"] = [page._fit_found_columns(num) for num in range(1, 8)]  # pylint: disable=protected-access
        page.num_song_columns = num_columns
        page.search_entry.set_text("")
        yield 300

        # A search of everything, from any tab: a few of each, also the songs that are inside of the albums
        def get_found():
            return [page.kind, page.header.get_visible(), page.sort_box.get_visible(), page.size_box.get_visible(),
                    page.num_shown, [(row[0].title, row[0].count, row[0].kind) if kind is None
                                     else (kind, len(row)) for row, kind in zip(page.rows, page.row_kinds)]]

        page.search_entry.set_text("artist 0")
        yield 500
        piles["found"] = [get_found()]
        # The only artist has some songs beside them, one of each album by turns, and the arrows go around
        index = page.row_kinds.index("beside")
        step = page._step_beside  # pylint: disable=protected-access
        cells = page._find_row(index).cells  # pylint: disable=protected-access
        piles["beside"] = {
            "title": page.rows[index - 1][0].beside[:3],
            "albums": [bool(song.album_title) for song in page.rows[index][1:5]],
            "names_artist": ["Artist 0" in cell.artist_label.get_label()
                             for cell in cells[1:] if cell.item.album_title],
            # 12 songs: from the artist, from the first one, from the end of a column, and from the last one
            "steps": [[step(13, index, *arrow) for arrow in ((0, -1), (0, 1), (-1, 0), (1, 0))]
                      for index in (0, 1, 4, 12)],
            # 6 songs: beside the third one there's nothing, and the last one is near
            "short_steps": [step(7, 3, 0, 1), step(7, 6, 1, 0), step(7, 6, 0, -1)]}
        song = next(item for row in page.rows for item in row if getattr(item, "album_title", ""))
        played.clear()
        page.play_song(song.file_path)
        file_paths, first_path = played.pop()
        piles["found_played"] = [len(file_paths), first_path == song.file_path]
        page.widget.activate_action("sdcollection.album", GLib.Variant("s", song.file_path))
        yield 500
        piles["found_album"] = [profile.page_id, page.album.title == song.album_title]
        profile.go_back()
        yield 400
        piles["found"].append(get_found())

        # All the songs found by their artist: those of an album under its header, in its order, and then the others
        page.show_kind("songs")
        yield 900
        rows = sorted(page._get_rows(), key=lambda row: row.index)  # pylint: disable=protected-access
        header = rows[0].album_header
        piles["by_album"] = by_album = {
            "titles": [(index, row[0].title) for index, row in enumerate(page.rows)
                       if isinstance(row[0], sdcollectionpage.Divider)],
            "num_songs": [len(page.track_paths), len(page.rows)],
            "in_order": [song.file_path for song in page.found_songs[:4]] == list(header.album.file_paths),
            # The first half at the left, and the rest beside it
            "columns": [[header.album.file_paths.index(song.file_path) for song in row] for row in page.rows[1:3]],
            "is_sorted_by_you": page.sort_box.get_visible(),
            "details": header.details_label.get_label(),
            "are_tracks": [row.cells[0].is_track for row in rows if row.index in {1, 2, 4}]}
        played.clear()
        header.play_button.emit("clicked")
        yield 500
        by_album["played"] = [played[0][0] == list(header.album.file_paths)] if played else None
        header.open_button.emit("clicked")
        yield 500
        by_album["opened"] = [profile.page_id, page.album is header.album]
        profile.go_back()
        yield 400
        by_album["back"] = [page.kind, page.query]
        page.show_kind("all")
        yield 300
        page.search_entry.set_text("nothing like this")
        yield 400
        piles["not_found"] = [page.kind, page.state_box.get_visible(), page.sort_box.get_visible()]
        page.reset()
        page.refresh()
        yield 300
        piles["after_reset"] = [page.kind, page.query, page.kind_buttons["all"].get_visible()]
        page.choose_grouping("recent")
        yield 300
        piles["by_date"] = [len(page.rows), page.is_song_list]
        song = next(song for song in page.items["songs"] if song.year)
        piles["years"] = [bool(page.get_item_note(song))]  # only where the order is by them
        page.choose_grouping("years")
        yield 300
        piles["years"].append(bool(page.get_item_note(song)))
        page.show_album(page.get_piles()[0] if page.get_piles() else page.items["albums"][0])
        yield 300
        profile.go_back()
        yield 300
        page.choose_grouping("genres")

        # Only the compilations, each one in its genre, and all the albums again
        page.kind_buttons["albums"].set_active(True)
        yield 300
        piles["various"] = []

        for is_active in (True, False):
            page.various_button.set_active(is_active)
            yield 300
            piles["various"].append([[place.title for place in page.places], page.num_shown])

            if is_active:
                page.show_album(page.items["albums"][0])
                yield 300
                profile.go_back()
                yield 300
                piles["various"].append(page.various_button.get_active())

        # Where an artist appears: it opens at their song
        page.show_artist("Artist 0")
        yield 500
        piles["appearances"] = [cell.item.title for cell in artist_page.appearance_cells]
        piles["loose"] = [len(artist_page.song_rows), len(artist_page.albums)]
        # The title of each disc says how much of the album is in it
        songs = [
            sdcollectionpage.AlbumSong(f"/p/Discs/{disc}-{number}.flac", "Song", "", number, disc, 90 * disc, 1, None)
            for disc, number in ((1, 1), (1, 2), (2, 1))]
        disc_list = sdcollectionpage.AlbumSongs(page, page.items["albums"][0], songs)
        piles["discs"] = [[label.get_label() for label in disc_list.get_row_at_index(index).get_child()]
                          for index in (0, 3)]

        # Two lines for a name that doesn't fit, and only then
        title_label = artist_page.appearance_cells[0].cell.labels[0]
        title, piles["title_lines"] = title_label.get_label(), []

        for name in ("Short", "Welcome to the long names, Vol. 4: the ultimate compilation of the longest ones", title):
            title_label.set_label(name)
            artist_page._wrap_title(artist_page.appearance_cells[0], 2)  # pylint: disable=protected-access
            piles["title_lines"].append((title_label.get_wrap(), title_label.get_lines()))

        artist_page.appearance_cells[0].emit("clicked")
        yield 600
        piles["appearance"] = [page.album.title, profile.get_back_text(),
                               album_page.song_list.song_rows["/p/Mix/0.flac"].has_css_class("sd-found")]
        summary = old_summary
        profile.show("collection")
        page.refresh()
        yield 500

        Gtk.Settings.get_default().props.gtk_enable_animations = False
        page.jump_to(page.places[0])
        page.show_album(page.items["albums"][0])
        results["moves_without_animations"] = (page.jump_motion.is_moving(), motion.is_held)
        yield 300

        # The only album of an artist, with a name longer than its cover
        long_album = create_albums()[7]._replace(artist="Lone", sort_name="lone", title="Longest title of all " * 9)
        page.artist = "Lone"
        page.artist_page.albums = [long_album]
        artist_page.album_cells.clear()
        box = artist_page._build_only_album()  # pylint: disable=protected-access
        column = artist_page.album_cells[0].get_parent()
        # Also when it's measured for the height of its songs
        results["only_album"] = [column.measure(Gtk.Orientation.HORIZONTAL, height)[1] for height in (-1, 200)]
        results["only_album"].append(int(artist_page._get_cover_size()))  # pylint: disable=protected-access
        del box

        # The way back to an artist, with more letters than the ones that always show: as wide as it is
        results["crumbs"] = []

        for name in ("Lilli Fillili", "M" * 60):
            page.album = create_albums()[7]._replace(artist=name)
            profile.page_id = "album"
            profile._fill_crumb()  # pylint: disable=protected-access
            label = profile.crumbs[-1][2][0].get_parent().get_last_child().get_prev_sibling().get_prev_sibling()
            label = label.get_child()
            results["crumbs"].append(
                [label.get_label() == name, label.get_layout().get_pixel_size()[0]
                 == label.measure(Gtk.Orientation.HORIZONTAL, -1)[0]])

        # Without loose songs, and nothing searched for
        albums = create_albums()
        summary = {"items": (albums, []), "artists": {}}
        profile.show("collection")
        page.reset()
        page.refresh()
        page.kind_buttons["songs"].set_active(True)
        yield 300
        results["no_songs"] = [label.get_label() for label in find_labels(page.state_box.get_first_child())]
        # Without a number, nor the gap that it would have
        results["counts"] = [page.kind_counts[kind].get_visible() for kind in ("albums", "songs")]

        # Your folders are scanned again: the same, and then one album less
        page.kind_buttons["albums"].set_active(True)
        yield 300
        shown = page._shown  # pylint: disable=protected-access
        summary = {"items": (create_albums(), []), "artists": {}}
        events.emit("shares-ready", True)
        yield 300
        results["scanned"] = [page._shown == shown, page.num_shown]  # pylint: disable=protected-access
        summary = {"items": (create_albums()[1:], []), "artists": {}}
        events.emit("shares-ready", True)
        yield 300
        results["scanned"].append(page.num_shown)

        # From your profile, from the top, with the rows it had
        page.scrolled.get_vadjustment().set_value(2000)
        yield 300
        num_fills = page._num_fills  # pylint: disable=protected-access
        window.sd_users.show_own_profile("profile")
        yield 300
        profile.show("collection")
        yield 300
        results["scanned"] += [page._num_fills == num_fills,  # pylint: disable=protected-access
                               page.scrolled.get_vadjustment().get_value()]

        # From another section, it's read again before you come back
        page.show_album(page.items["albums"][0])
        yield 300
        window.sd_users.hide_own_profile()
        summary = {"items": (create_albums()[2:], []), "artists": {}}
        events.emit("shares-ready", True)
        yield 2000
        results["scanned"].append(len(page.items["albums"]))
        window.sd_users.show_own_profile("collection")
        yield 300

        # Your lists of songs: none yet, and one with an album, that opens and changes in its place
        lists = page.lists.lists
        page.show_kind("songs")
        yield 300
        results["lists"] = in_lists = {}
        in_lists["none"] = [label.get_label() for label in find_labels(page.state_box.get_first_child())]
        list_id = lists.create("Party", page.lists._find_songs(  # pylint: disable=protected-access
            [album.file_path for album in page.items["albums"][:3]]))
        page.on_lists_changed()
        yield 300
        in_lists["counts"] = [page.rows[0][0].title, page.rows[0][0].count, page.sort_box.get_visible(),
                              page.header.get_visible(), page.size_box.get_visible()]
        # In low boxes, only as wide as their text while they fit in a row
        list_row = next(row for row in page._get_rows() if row.index == 1)  # pylint: disable=protected-access
        in_lists["box"] = [type(list_row.cells[0]).__name__, page.get_row_height(1), page.num_list_columns > 1,
                           list_row.cells[0].get_width() == round(page.list_width * sdcollectionpage.get_ui_scale())]
        # With covers of another size they don't change: neither them nor their title fade or move meanwhile
        # pylint: disable=protected-access
        motion, in_lists["still"] = page.motion, []
        Gtk.Settings.get_default().props.gtk_enable_animations = True
        from pynicotine.gtkgui.widgets.sdgridmotion import Piece  # pylint: disable=import-outside-toplevel
        get_pieces, calls = page._get_pieces, []

        def get_pieces_and_cover():
            pieces, texts = get_pieces()
            calls.append(None)
            # As a cover of the songs under them, that there aren't here
            pieces["other"] = Piece((0, 300, 100 + 10 * len(calls)), 100, lambda _snapshot: None)
            return pieces, texts

        page._get_pieces = get_pieces_and_cover
        small_button, large_button = reversed(list(page.size_box))

        for button in ((small_button, large_button) if large_button.get_active() else (large_button, small_button)):
            button.set_active(True)

            for _try in range(400):
                if motion.is_moving():
                    break

                yield 5

            in_lists["still"].append([
                len(motion._old_texts), motion._old_texts.keys() == motion._new_texts.keys(),
                [key for key, piece in motion._new_pieces.items() if not motion._is_still(key, piece)]])

        # And with nothing that moves, it's over at once
        yield 600
        page._get_pieces, has_moved = get_pieces, False
        button = next(button for button in page.size_box if not button.get_active())
        button.set_active(True)

        for _try in range(60):
            has_moved = has_moved or motion.is_moving()
            yield 5

        in_lists["still"].append([has_moved, motion.is_held, page.scrolled.get_opacity()])
        Gtk.Settings.get_default().props.gtk_enable_animations = False
        # pylint: enable=protected-access
        page.open_item(page.items["lists"][0])
        yield 500
        song_list = page.album_page.song_list
        paths = list(song_list.song_rows)
        num_songs = len(paths)
        song_list.reorder.on_move(0, 1)
        yield 300
        in_lists["dragged"] = list(page.album_page.song_list.song_rows) == [paths[1], paths[0], *paths[2:]]
        page.album_page.widget.activate_action("sdcollection.remove-from-list", GLib.Variant(
            "(xs)", (list_id, paths[0])))
        yield 300
        in_lists["removed"] = [num_songs - len(page.album_page.song_list.song_rows),
                               page.album_page.song_list.get_row_at_index(0).sd_file_path == paths[1]]
        page.album_page.widget.activate_action("sdcollection.add-to-list", GLib.Variant("(xss)", (
            list_id, "album", paths[0])))
        yield 500
        in_lists["added"] = len(page.album_page.song_list.song_rows) == num_songs
        page.album_page.widget.activate_action("sdcollection.remove-list", GLib.Variant("x", list_id))
        yield 500
        in_lists["deleted"] = [profile.page_id, page.kind, len(lists.get_items())]

        # What you listen to: nothing yet, an album twice, and nothing again
        from pynicotine.gtkgui.sdcommon import get_database  # pylint: disable=import-outside-toplevel
        database = get_database()
        page.show_kind("albums")
        yield 300
        results["played"] = played = {"offered": ["played" in page.groupings]}
        album = page.items["albums"][1]

        for file_path in album.file_paths * 2:
            database.add_play(file_path, album.artist, "Song", album.title, int(time.time()) - 60, 600)

        page.fill()
        played["offered"].append("played" in page.groupings)
        page.choose_grouping("played")
        yield 300
        played["places"] = [place.title for place in page.places]
        played["first"] = [page.rows[0][0] is album, page.get_item_note(album)]
        # Its own tab: the album that you have just played, there and back
        listened = page.listened_page
        played["tab"] = [page.listened_button.get_visible()]
        page.show_kind("listened")
        yield 700
        played["tab"] += [page.kind, page.is_listened_shown(), page.card.get_visible(), page.sort_box.get_visible(),
                          page.listened_label.get_text()]
        song_rows = [row for row in listened.last_list if row.has_css_class("sd-listened-song")]
        played["last"] = [len(song_rows), len(listened.statistics.transfers) == 2 * len(album.file_paths)]
        listened.last_list.emit("row-activated", song_rows[0])
        yield 700
        played["opened"] = [profile.page_id, profile.get_back_text()]
        profile.go_back()
        yield 700
        played["back"] = [profile.page_id, page.kind, page.is_listened_shown()]
        page.search_entry.set_text("album")
        yield 700
        played["search"] = [page.kind, page.listened_button.get_visible(), page.is_listened_shown()]
        page.search_entry.set_text("")
        yield 700
        played["after_search"] = [page.kind, page.is_listened_shown()]
        page.choose_listened_period("7")
        yield 300
        played["period"] = [listened.period_id, page.is_listened_shown()]
        # Statistics are about transfers only
        profile.show("stats")
        yield 300
        played["stats"] = profile.direction
        profile.show("collection")
        database.clear_plays()
        page.fill()
        yield 500
        played["cleared"] = [page.kind, page.listened_button.get_visible(), page.is_listened_shown(),
                             page.grouping, "played" in page.groupings]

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
