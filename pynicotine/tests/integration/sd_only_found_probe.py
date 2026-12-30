# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Searches "Your collection" for a single song or album, as you type, and writes, as JSON, what the page shows. Run by
test_sd_only_found.py."""

import json
import os
import sys
import traceback


def main():

    output_path = sys.argv[1]
    sys.argv = ["souldigger"] + sys.argv[2:]

    import gi  # pylint: disable=import-outside-toplevel
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import mainwindow  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui.sdalbumsongs import AlbumSongs  # pylint: disable=import-outside-toplevel
    from pynicotine.sdcollectionitems import CollectionItem  # pylint: disable=import-outside-toplevel

    original_init = mainwindow.MainWindow.__init__
    results = {}

    def create_album(number, title, artist, year, num_songs=4):
        paths = tuple(f"/none/{number}/{song}.flac" for song in range(1, num_songs + 1))
        return CollectionItem(paths, f"/none/{number}", title, artist, False, year, "Jazz", number, False,
                              artist.lower(), f"{title} {artist}".lower())

    def steps(window):

        window.widget.set_default_size(1366, 768)
        profile = window.sd_users.own_profile
        page = profile.collection_page
        only = page.found_page
        first, _second, alone = albums = [
            create_album(1, "Blue", "Someone", 1990), create_album(2, "Green", "Someone", 2000),
            create_album(3, "Yellow", "Nobody Else", 2010)]
        loose_song = CollectionItem(("/none/loose.flac",), "/none", "Wanderer", "Other", False, 1960, "Jazz", 1, True,
                                    "other", "wanderer other")
        artists = {path: album.artist for album in albums for path in album.file_paths}
        titles = {path: f"Part {path[-6]}" for album in albums for path in album.file_paths}
        titles[first.file_paths[2]] = "Still Here"
        summary = {"items": (albums, [loose_song]), "artists": {**artists, "/none/loose.flac": "Other"},
                   "song_titles": titles}
        profile.get_collection = lambda _on_read: summary
        played = []
        page.play_album = lambda paths, path=None, can_pause=True, **_kwargs: played.append((list(paths), path))
        window.sd_users.show_own_profile("collection")
        yield 1200

        def write(query):
            """Letter after letter, as you do: set_text() goes through an empty field."""

            common = len(os.path.commonprefix((page.search_entry.get_text(), query)))
            page.search_entry.insert_text(query[common:], common)
            page.search_entry.delete_text(len(query), -1)
            page.on_search_changed(page.search_entry)

        def get_shown():
            return [page.query, only.widget.get_mapped(), page.card.get_mapped()]

        def get_tabs():
            return {kind: [button.get_sensitive(), page.kind_counts[kind].get_visible()]
                    for kind, button in page.kind_buttons.items()}

        full_height = page.card.get_height()
        results["tabs_without_search"] = get_tabs()

        # Letter after letter: the page only changes once you stop
        results["typing"] = typing = []

        for query in ("s", "still", "still h", "still he", "still here"):
            write(query)
            yield 150
            typing.append(get_shown())

        yield 900
        typing.append(get_shown())
        results["tabs"] = get_tabs()
        results["song"] = {
            "album": only.album.title, "chosen": only.song_list.get_selected_row().sd_file_path,
            "is_list": isinstance(only.song_list, AlbumSongs),
            "folder": only._get_path_to_show(),  # pylint: disable=protected-access
            "others": [album.title for album, _cover in only.side_covers], "has_side": only.has_side,
            "header": page.header.get_visible()}

        # The same one with another letter: nothing is made again
        row = only.song_list.get_selected_row()
        write("still her")
        yield 100
        results["same"] = [get_shown(), only.song_list.get_selected_row() is row]

        # From the song to the end of its album; its menu, from the one that is clicked
        only.play_button.emit("clicked")
        page.widget.activate_action("sdcollection.play", GLib.Variant("s", first.file_paths[1]))
        results["played"] = played[:]

        # From the field, the arrow goes into the page. Back from its album, it's there as you left it
        page.search_entry.grab_focus()
        page.focus_found()
        yield 200
        results["focus"] = window.widget.get_focus() is only.play_button
        page.open_item(first, first.file_paths[2])
        yield 700
        results["opened"] = [profile.page_id, page.album.title]
        profile.go_back()
        yield 700
        results["back"] = [profile.page_id, *get_shown()]

        # Enter doesn't wait for the pause
        page.search_entry.set_text("")
        page.on_search_changed(page.search_entry)
        yield 200
        results["erased"] = [*get_shown(), page.card.get_height() == full_height]
        page.search_entry.set_text("yellow")
        page.focus_found()
        yield 300
        results["album"] = [get_shown(), only.song, only.album.title, only.album is alone, only.side_covers]

        # A song without an album is a row, in a box as high as it
        page.search_entry.set_text("wanderer")
        page.on_search_changed(page.search_entry)
        yield 500
        results["loose"] = [get_shown(), page.card.get_height() < full_height / 3, page.header.get_visible()]
        page.search_entry.set_text("nothing like this")
        page.on_search_changed(page.search_entry)
        yield 300
        results["nothing"] = [get_shown(), page.card.get_height() == full_height]

        # Narrower, the other albums are under the songs, and then it's all in one column
        page.search_entry.set_text("still here")
        page.on_search_changed(page.search_entry)
        yield 700
        results["layouts"] = layouts = []

        for width in (1400, 1100, 800):
            only.on_width(width)
            layouts.append([only.has_side, only.is_stacked, len(only.other_cells), len(only.side_covers),
                            only.song_list.get_selected_row().sd_file_path])

    def init(self, *args, **kwargs):

        original_init(self, *args, **kwargs)
        generator = steps(self)

        def step():

            try:
                delay = next(generator, None)
            except Exception:  # pylint: disable=broad-exception-caught
                results["error"] = traceback.format_exc()
                delay = None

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
