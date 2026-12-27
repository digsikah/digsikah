# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starts Digsikah with a made-up collection, opens "My collection" and changes the size of its covers, writing what
happens as JSON. Run by test_sd_collection_page.py; also useful by hand: python3 sd_collection_page_probe.py out.json
[args]."""

import json
import os
import sys


def main():

    output_path = sys.argv[1]
    sys.argv = ["souldigger"] + sys.argv[2:]

    import gi  # pylint: disable=import-outside-toplevel
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gdk  # pylint: disable=import-outside-toplevel
    from gi.repository import GLib  # pylint: disable=import-outside-toplevel
    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import mainwindow  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import sdcollectionpage  # pylint: disable=import-outside-toplevel
    from pynicotine.sdcollectionitems import CollectionItem  # pylint: disable=import-outside-toplevel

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
        summary = {"items": (create_albums(), [])}
        profile.get_collection = lambda _on_read: summary
        window.sd_users.show_own_profile("profile")
        yield 800

        # The first time, only the rows in sight, and only once
        profile.show("collection")
        yield 1000
        results["opened"] = filled_rows[:]
        results["num_in_sight"] = page.scrolled.get_height() // (page.cover_size + sdcollectionpage.TEXTS_HEIGHT) + 1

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

        # The header marks what is in sight, all of them have their turn, and the one you click stays marked at the top
        adjustment = page.scrolled.get_vadjustment()
        adjustment.set_value(0)
        yield 200
        results["marked"] = []
        results["num_out_of_sight"] = 0

        def get_marked():
            return next(button.get_label() for button in page.place_buttons if button.has_css_class("sd-current"))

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

        # What a cover says first is what they are sorted by
        results["texts"] = {}

        for grouping in ("genres", "artists"):
            page.grouping_buttons[grouping].set_active(True)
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

        # The song that is playing: the speaker comes after its title, and only while it sounds
        (song_path, button), = album_page.song_buttons.items()
        results["speaker"] = []

        for playing in ((None, False), (song_path, True), (song_path, False)):
            page.get_playing = lambda playing=playing: playing
            album_page._update_playing()  # pylint: disable=protected-access
            results["speaker"].append((button.sd_speaker.get_visible(), button.has_css_class("sd-playing")))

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
