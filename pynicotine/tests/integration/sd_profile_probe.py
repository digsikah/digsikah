# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starts Digsikah and does what once made it close: adds an album to Albums I recommend as the folder chooser gives
it, writes a long profile, bans someone from History, and gets someone's list in the background while only their
profile is open. Writes, as JSON, the errors and the heights. Run by test_sd_profile.py."""

import json
import os
import sys
import time
import traceback

from unittest.mock import patch


def main():

    output_path = sys.argv[1]
    shared_path = sys.argv[2]
    sys.argv = ["souldigger"] + sys.argv[3:]

    import gi  # pylint: disable=import-outside-toplevel
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib  # pylint: disable=import-outside-toplevel
    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import mainwindow  # pylint: disable=import-outside-toplevel

    results = {"errors": []}
    original_init = mainwindow.MainWindow.__init__

    def init(self, *args, **kwargs):
        original_init(self, *args, **kwargs)

        from pynicotine.config import config  # pylint: disable=import-outside-toplevel
        from pynicotine.core import core  # pylint: disable=import-outside-toplevel
        from pynicotine.events import events  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdprofileedit import save_settings  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets.theme import get_ui_scale  # pylint: disable=import-outside-toplevel
        from pynicotine.sdstats import FileTags  # pylint: disable=import-outside-toplevel
        from pynicotine.slskmessages import SharedFileListResponse  # pylint: disable=import-outside-toplevel
        from pynicotine.slskmessages import UserStatus  # pylint: disable=import-outside-toplevel

        users = self.sd_users

        def on_error(exc_type, exc_value, exc_traceback):
            results["errors"].append("".join(traceback.format_exception(exc_type, exc_value, exc_traceback)))

        def run():
            sys.excepthook = on_error

            try:
                album_path = os.path.join(shared_path, "Artista", "Ñandú & «L'Àlbum» 🎵")
                config.sections["transfers"]["shared"] = [("Música", shared_path)]
                users.show_own_profile()
                own = users.own_profile

                # The folder chooser gives a list
                own.on_recommended_folder_selected([album_path], None)
                results["title_air"] = [round(space / get_ui_scale()) for space in (
                    own.toolbar.get_margin_top(), own.toolbar.get_margin_bottom() + own.widget.get_spacing())]
                results["recommended"] = list(config.sections["souldigger"]["profile_recommended"])

                # A long profile: the left card is as tall as it needs
                save_settings(own, {"descr": repr(" ".join(["Paraula"] * 600)),
                                    "profile_rules": [f"Regla {number}" for number in range(15)]})
                own.refresh()
                column = own.profile_box.get_first_child()
                results["column_height"] = column.measure(Gtk.Orientation.VERTICAL, column.get_width())[0]
                results["box_height"] = own.profile_box.measure(
                    Gtk.Orientation.VERTICAL, max(own.profile_box.get_width(), 1000))[0]

                # Banned from History: the name goes grey and back on the row that is there
                database = core.souldigger.db
                database.add_transfer("up", "leecher", "Music\\Album\\01.flac", "denied", reason="no_share")
                own.show("history")

                def marked():
                    return [label.sd_username for label in own._ban_signs if label.has_css_class("sd-banned-name")]

                def marked_cells():
                    """The cells of the row that are grey, and whether the ⊘ shows."""
                    labels = [label for label in own.history_list._labels if label.sd_username == "leecher"]
                    return [
                        sum(label.sd_cell_child.get_parent().has_css_class("sd-banned-row") for label in labels),
                        any(label.sd_ban_mark is not None and label.sd_ban_mark.get_visible() for label in labels)]

                marks = []
                cells = results["ban_cells"] = []
                results["ban_marks"] = marks

                while not any(label.sd_username for label in own._ban_signs) and GLib.MainContext.default().iteration():
                    pass

                marks.append(marked())
                cells.append(marked_cells())
                core.network_filter.ban_user("leecher")
                marks.append(marked())
                cells.append(marked_cells())
                core.network_filter.unban_user("leecher")
                marks.append(marked())
                cells.append(marked_cells())

                # The numbers over the list count only who it's searched by, by their whole name
                database.add_transfer("up", "leecher2", "Music\\Album\\02.flac", "denied", reason="no_share")
                period = own.period
                own.show("history", direction="up")
                results["history_numbers"] = [own.history_numbers.get_label()]
                own.show("history", history_user="leecher", direction="up")
                results["history_numbers"].append(own.history_numbers.get_label())
                results["dims_denied"] = [own.history_list._dims_denied]

                # An album is one row, that opens
                for number, result in enumerate(("done", "done", "cancelled")):
                    database.add_transfer("down", "anna", f"@@a\\Portishead\\Dummy\\{number}.flac", result, size=100)

                own.history_user = None
                own.history_filter = ""
                own.show("history", direction="down")
                history = own.history_list

                def get_albums():
                    return [[len(item.rows), item.num_files, tree_row.get_expanded()]
                            for _index, item, tree_row in history._get_groups()]

                albums = results["history_albums"] = {"folded": get_albums()}
                history.on_activate(history.view, 0)
                albums["opened"] = history.tree_model.get_n_items()
                albums["paths"] = []

                for position in range(2):
                    menu = history._create_row_menu(history.tree_model.get_item(position))
                    last_position = menu.get_n_items() - 1
                    label = menu.get_item_attribute_value(last_position, "label", None).get_string()

                    with patch("pynicotine.gtkgui.widgets.clipboard.copy_text") as copy_text:
                        history.activate_action("sdhistory.copy-path", None)

                    albums["paths"].append([label, *copy_text.call_args.args])

                results["dims_denied"].append(history._dims_denied)
                albums["result"] = history._describe(history.store.get_item(0))
                own.on_history_filter_changed(Gtk.Entry(text="2.flac"))
                albums["searched"] = get_albums()
                own.on_history_filter_changed(Gtk.Entry(text=""))
                albums["cleared"] = get_albums()
                own.show("history", direction="up")
                own.period = period
                own.open_page("profile")

                # In half a screen, who you are goes over your music. The covers fill the width there is
                results["columns"] = {}

                for width in (1000, 960, 633):
                    own.on_profile_width(round(width * get_ui_scale()))
                    results["columns"][width] = [own.is_profile_stacked,
                                                 own._get_cover_size()]  # pylint: disable=protected-access

                results["min_widths"] = {}

                for page_id in ("profile", "stats", "history", "edit"):
                    own.show(page_id)
                    results["min_widths"][page_id] = (
                        own.widget.measure(Gtk.Orientation.HORIZONTAL, -1)[0] / get_ui_scale())

                own.on_profile_width(round(1240 * get_ui_scale()))
                own.show("profile")

                results["filters"] = check_filters(own)

                # Their profile open, their list asked for in the background (Discover...)
                users.show_user("someone")
                msg = SharedFileListResponse()
                msg.username = "someone"
                msg.public_folders = [("Music\\Album", [])]
                msg.private_folders = []
                msg.permission_level = None
                msg.sd_from_disk = False
                msg.sd_saved_time = None
                results["browsed"] = "someone" in core.userbrowse.users
                events.emit("shared-file-list-response", msg)

            except Exception:  # pylint: disable=broad-except
                results["errors"].append(traceback.format_exc())

            GLib.timeout_add(500, choose_direction_and_period)
            return False

        def wait(milliseconds):
            until = time.monotonic() + milliseconds / 1000

            while time.monotonic() < until:
                GLib.MainContext.default().iteration(False)

        def choose_direction_and_period():
            """The piece of the selector slides as the page changes."""

            own = users.own_profile
            users.show_own_profile("stats")
            own.set_period("30")
            results["selector"] = selector = []

            wait(1000)
            selector_bar = own.direction_box
            next(button for button in selector_bar if button.sd_value == "down").set_active(True)
            selector.append([own.direction, selector_bar.is_sliding()])
            wait(2000)
            selector.append([own.direction, selector_bar.is_sliding()])
            selector_bar.get_first_child().set_active(True)
            wait(1000)

            # The period changes the page, and the page changes the period when it's empty
            own.period_dropdown.set_selected(0)
            results["period"] = [own.period, own.stats_page.period.period_id]
            own.set_period("all")
            results["period"].append(own.period_dropdown.get_selected())
            own.set_period("30")

            # Back from Settings, the page is where you left it
            adjustment = own.stats_page.scrolled.get_vadjustment()
            wait(500)
            adjustment.set_value(120)
            self.application.on_preferences()
            wait(500)
            adjustment.set_value(0)
            self.sd_chrome.go_back()
            wait(1500)
            results["statistics_place"] = [own.page_id, adjustment.get_value()]

            # The box of the profile that leads to Statistics, and back
            own.show("profile")
            box = own.profile_box.get_last_child().get_last_child()
            box.get_first_child().get_first_child().emit("clicked")
            results["statistics_link"] = [own.page_id]
            own.go_back()
            results["statistics_link"].append(own.page_id)
            check_collection(own)
            check_collection_page(own, wait)
            own.show("profile")
            check_likes(own)
            description = "\n\n".join(["First paragraph of who I am, a text that I wrote in a few lines."] * 9)
            save_settings(own, {"descr": repr(description)})
            own.refresh()
            own_long_text = check_long_text(own.profile_box, own.refresh, description)
            check_reading(own, wait)
            check_someone(wait)
            check_waiting_ring(wait)
            results["long_text"]["own"] = own_long_text
            check_recommended()
            check_editing(own, wait)
            check_band(own, wait)
            check_titles(own, wait)
            check_large_map(own, wait)
            finish()

        def check_collection_page(own, wait):
            """"Your collection": jumping, finding, opening an album and coming back, and an album that plays whole."""

            # pylint: disable=import-outside-toplevel
            from pynicotine.gtkgui import sdcollectionpage
            from pynicotine.sdcollectionitems import create_items

            albums = [(f"/m/{number}", [f"/m/{number}/1.flac", f"/m/{number}/2.flac"]) for number in range(120)]
            tags = {file_path: FileTags("Dub", f"Artist {folder_path[3:]}", f"Title {folder_path[3:]}", None,
                                        1970 + int(folder_path[3:]) // 3)
                    for folder_path, file_paths in albums for file_path in file_paths}
            tags["/m/loose.flac"] = FileTags("Dub", "Someone", None, None, 1990)
            get_collection, own.get_collection = own.get_collection, lambda *_args: {"items": items}
            items = create_items(albums, ["/m/loose.flac"], tags, {})
            page = own.collection_page
            results["collection_page"] = steps = {}

            own.show("collection")
            wait(500)

            def get_place():
                return [button.title for button in page.place_buttons if button.has_css_class("sd-current")]

            steps["places"] = get_place()
            page.place_buttons[2].emit("clicked")
            wait(800)
            steps["places"] += get_place()

            # Each section after the first has its title in a line, and gaps only at the end of a section
            steps["dividers"] = [item.title for row in page.rows for item in row if not hasattr(item, "key")]
            steps["gaps"] = any(
                len(row) < page.num_columns and hasattr(row[0], "key") and hasattr(next_row[0], "key")
                for row, next_row in zip(page.rows, page.rows[1:]))
            scrolled = page.scrolled.get_vadjustment().get_value()

            page.show_album(page.find_album((False, "/m/7/1.flac")))
            wait(300)
            steps["back"] = [own.page_id, own.get_back_text()]
            results["min_widths"]["album"] = (
                own.widget.measure(Gtk.Orientation.HORIZONTAL, -1)[0] / get_ui_scale())
            own.go_back()
            wait(300)
            steps["back"] += [own.page_id, scrolled == page.scrolled.get_vadjustment().get_value() > 0]
            results["min_widths"]["collection"] = (
                own.widget.measure(Gtk.Orientation.HORIZONTAL, -1)[0] / get_ui_scale())

            page.search_entry.set_text("someone")
            wait(700)
            steps["found"] = [label.get_label() for label in page.kind_counts.values()]
            page.search_entry.set_text("")
            wait(700)

            # From your profile, an album opens here too, and Back goes to your profile
            own.show("profile")
            own._open_album("/m/7")  # pylint: disable=protected-access
            steps["from_profile"] = [own.page_id, own.get_back_text(), own.crumb_box.get_last_child().get_label(),
                                     own.get_place_label(own.get_place_state())]
            own.go_back()
            steps["from_profile"].append(own.page_id)
            steps["not_an_album"] = page.show_folder("/m")
            # With the same menu as there
            with patch.object(sdcollectionpage, "popup_menu_at") as popup:
                button = own.recommended_covers[0]
                steps["profile_menu"] = [own._popup_album_menu(button, folder, 0, 0)  # pylint: disable=protected-access
                                         for folder in ("/m/7", "/m")] + [popup.call_count]
            own.show("collection")

            # What isn't shared any more goes
            own.get_collection = lambda *_args: None
            own.refresh()
            steps["empty"] = page.has_music()
            own.go_back()
            steps["back"].append(own.page_id)
            own.get_collection = get_collection

            # The songs of an album follow each other, whatever the option says
            player = self.sd_player
            steps["queue"] = []

            for player.file_path, player.queue in (("a", ("a", "b")), ("b", ("a", "b")), ("c", ())):
                player.goes_on = bool(player.queue)
                steps["queue"].append(player._get_file_after_end())  # pylint: disable=protected-access

            player.file_path, player.queue, player.goes_on = None, (), False

        def check_large_map(own, wait):
            """From Statistics and back to it as it was, and an artist of the map and back to it."""

            # pylint: disable=import-outside-toplevel
            from pynicotine.gtkgui import sdmappage
            from pynicotine.sdartistplaces import ArtistPlace
            from pynicotine.sdcollectionitems import create_items

            loose = {f"/m/{number}.flac": FileTags("Dub", f"Artist {number}", None, None, 1990) for number in range(9)}
            items = create_items([], list(loose), loose, {})
            own.get_collection = lambda *_args: {"items": items}
            steps = results["large_map"] = {}
            file_path = os.path.join(shared_path, "map.flac")
            tags = FileTags(genre="House", artist="Artist 7", album=None, year=1994)

            with open(file_path, "wb") as file_handle:
                file_handle.write(b"no tags")

            core.souldigger.db.set_file_tags({file_path: (tags, 1)})

            for username, country in (("map1", "ES"), ("map2", "ES"), ("map3", "FR")):
                core.users.countries[username] = country
                core.souldigger.db.add_transfer("up", username, "Music\\map.flac", "done", local_path=file_path,
                                                size=1000, finished_at=time.time())

            users.show_own_profile("stats")
            own.show("stats", direction="up", filters={"country": "ES"})
            wait(1000)
            own.stats_page.large_map_button.emit("clicked")
            wait(1000)
            page = own.map_page
            results["min_widths"]["map"] = own.widget.measure(Gtk.Orientation.HORIZONTAL, -1)[0] / get_ui_scale()

            def get_side():
                return [text for text in get_texts(page.stack.get_visible_child()) if len(text) > 1]

            steps["opened"] = [own.page_id, page.country, own.get_back_text(), dict(page.values)]
            steps["facts"] = get_side()
            steps["card"] = {country: [text for text in get_texts(page._create_card(country)) if text]
                             for country in ("ES", "FR", "JP")}
            steps["escape"] = [users.on_own_profile_escape(), page.country, own.page_id]
            steps["countries"] = get_side()

            with patch.object(sdmappage, "get_places", return_value={
                    "artist 7": ArtistPlace("JM", "Kingston"), "artist 8": ArtistPlace("JM")}):
                next(button for button in own.map_box if button.sd_value == "artists").set_active(True)
                wait(1000)
                steps["artists"] = [dict(page.values), own.period_dropdown.get_visible(), get_side()]
                page.toggle("JM")
                steps["artists_of"] = get_side()
                page._open_artist("Artist 7")
                wait(500)
                steps["artist"] = [own.page_id]
                self.sd_chrome.go_back()
                wait(500)
                steps["artist"] += [own.page_id, page.is_artists, page.country]

            next(button for button in own.map_box if button.sd_value == "up").set_active(True)
            wait(1000)
            own.go_back()
            wait(500)
            steps["back"] = [own.page_id, dict(own.stats_page.filters)]

        def check_waiting_ring(wait):
            """Each person whose profile is on its way has it, also after someone who answered."""

            person_profile = users.person_profile
            login_status, core.users.login_status = core.users.login_status, UserStatus.ONLINE
            results["waiting_ring"] = steps = []

            for username in ("first one", "second one"):
                person_profile.show(username)
                wait(600)
                ring = person_profile._waiting_ring  # pylint: disable=protected-access
                snapshot = Gtk.Snapshot()
                ring.get_parent().snapshot_child(ring, snapshot)
                steps.append([ring.get_mapped(), snapshot.to_node() is not None])

                users.descriptions[username] = "Hello"
                person_profile.refresh()
                wait(300)
                steps.append(ring.get_mapped())

            core.users.login_status = login_status

        def check_band(own, wait):
            """How far the end of the picture's band is from the covers beside it, with and without albums you recommend."""

            from pynicotine.sdcollectionitems import create_items  # pylint: disable=import-outside-toplevel

            options = config.sections["souldigger"]
            recommended = options["profile_recommended"]
            results["band"] = []
            own.show("profile")
            files = ("/m/1/1.flac", "/m/1/2.flac")
            item = create_items(
                [("/m/1", list(files))], [], dict.fromkeys(files, FileTags("Dub", "Artist", "Title", None, 1990)),
                {})[0][0]

            summary = {"files": 1, "bytes": 1, "num_albums": 1, "formats": [], "titles": {}, "albums": [],
                       "latest": [(item, item.title, item.artist)]}

            with patch("pynicotine.gtkgui.sdprofile.get_collection_summary", return_value=summary):
                for paths in (recommended, []):
                    options["profile_recommended"] = paths
                    own.refresh()
                    wait(400)
                    band = next(widget for widget in walk(own.profile_box) if widget.has_css_class("sd-profile-band"))
                    _done, band_bounds = band.compute_bounds(own.profile_box)
                    _done, cover_bounds = own.latest_covers[0].compute_bounds(own.profile_box)
                    results["band"].append([len(paths), round(
                        band_bounds.get_y() + band_bounds.get_height() - cover_bounds.get_y())])

            options["profile_recommended"] = recommended

        def check_titles(own, wait):
            """The titles of the boxes on the right open their page, but not while you edit."""

            def get_titles():
                return [widget for widget in walk(own.profile_box) if widget.has_css_class("sd-title-button")]

            results["titles"] = []

            with patch("pynicotine.gtkgui.sdprofile.collection_pending", return_value=True):
                for index in range(2):
                    own.show("profile")
                    own.refresh()
                    wait(200)
                    get_titles()[index].emit("clicked")
                    results["titles"].append(own.page_id)

                own.show("edit")
                wait(200)
                results["titles"].append(len(get_titles()))

            own.show("profile")

        def check_likes(own):
            """Likes shows them all, and says what goes there when there are none."""

            results["likes"] = []

            for likes in (["portishead", "techno"], ["portishead"], []):
                config.sections["interests"]["likes"] = likes
                own.refresh()
                texts = get_texts(own.profile_box)
                results["likes"].append(
                    ["Likes" in texts, len({"portishead", "techno"} & {text.lower() for text in texts})])

        def walk(widget):

            yield widget
            child = widget.get_first_child()

            while child is not None:
                yield from walk(child)
                child = child.get_next_sibling()

        def get_texts(widget):

            texts = [widget.get_label()] if isinstance(widget, Gtk.Label) else []
            child = widget.get_first_child()

            while child is not None:
                texts += get_texts(child)
                child = child.get_next_sibling()

            return texts

        def check_long_text(profile_box, refresh, description):
            """"Show more" and "Show less", also once the card is built again. Of each step, the text of the button and
            whether the description is whole, whatever the kind of its spaces."""

            def find(widget_type, condition, widget=None):

                child = (widget or profile_box).get_first_child()

                while child is not None:
                    if isinstance(child, widget_type) and condition(child):
                        return child

                    if (found := find(widget_type, condition, child)) is not None:
                        return found

                    child = child.get_next_sibling()

                return None

            def get_state():
                button = find(Gtk.Button, lambda button: button.get_label() in {"Show more", "Show less"})
                label = find(Gtk.Label, lambda label: label.get_label().startswith("First"))
                return button, [button.get_label(), label.get_label().split() == description.split()]

            states = [get_state()[1]]

            for _number in range(2):
                get_state()[0].emit("clicked")
                states.append(get_state()[1])
                refresh()
                states.append(get_state()[1])

            return states

        def check_someone(wait):
            """Someone else's profile beside their folders, in the same card. In a narrow card, "Profile" changes one
            for the other, and so does writing your note, which is in the profile."""

            results["someone"] = []
            users.hide_own_profile()
            self.userbrowse.sd_open_person("someone")
            wait(500)
            page = users.following_page
            block = page.person_block

            # Several paragraphs, with empty lines between them
            description = "\n\n".join(f"{word} paragraph of who I am, a text that I wrote in a few lines." * 2
                                      for word in ("First", "Second", "Third", "Fourth", "Fifth"))
            users.descriptions["someone"] = description

            for is_short in (False, True):
                block.sd_short = is_short
                block.show_profile(False)
                wait(300)
                has_folders = page.albums_header.get_mapped()

                if not is_short:
                    profile = users.person_profile
                    profile.refresh()
                    results["long_text"] = {"someone": check_long_text(profile.page_box, profile.refresh, description)}

                users.person_profile.on_edit_note()
                wait(300)
                note_entry = users.person_profile._note_entry
                results["someone"].append([
                    has_folders, page.albums_header.get_mapped(), note_entry is not None and note_entry.get_mapped()])
                users.person_profile._is_editing_note = False

        def check_recommended():
            """The folder of an album they recommend, however the version of Digsikah they use writes it."""

            # pylint: disable-next=import-outside-toplevel
            from pynicotine.gtkgui.sdpersonprofile import find_folder_by_title

            folders = ("Music\\Dub\\Burial\\Untrue (2007)", "Music\\Pink Floyd\\The Wall\\CD1", "Music\\A\\Live",
                       "Music\\B\\Live")
            results["recommended_folders"] = [find_folder_by_title(folders, title) for title in (
                "Untrue (2007)", "Burial - Untrue (2007)", "William Bevan - Untrue (2007)", "The Wall - CD1",
                "Pink Floyd - The Wall - CD1", "B - Live", "C - Live", "Homework")]

        def check_reading(own, wait):
            """The grey bars go away when the tags are read: on a screen so slow that painting takes all the time, and
            when they are read while the window is in the tray. A transfer whose tags are known never shows them."""

            database = core.souldigger.db
            page = own.stats_page
            window = self.widget
            results["reading"] = []

            def add_upload(name, tags=None):
                path = os.path.join(shared_path, name)

                with open(path, "wb") as file_handle:
                    file_handle.write(b"no tags")

                if tags is not None:
                    database.set_file_tags({path: (tags, 1)})

                database.add_transfer("up", "leecher", "Music\\Album\\" + name, "done", local_path=path, size=1000,
                                      finished_at=time.time())

            def is_waiting():
                return page.shelf.get_visible_child_name() == "reading"

            own.show("stats")
            wait(2000)

            clock = window.get_frame_clock()
            handler_id = clock.connect("after-paint", lambda *_args: time.sleep(0.025))
            add_upload("slow.flac")
            own.show("stats")
            results["reading"].append(is_waiting())
            wait(3000)
            results["reading"].append(is_waiting())
            clock.disconnect(handler_id)

            add_upload("tray.flac")
            own.show("stats")
            results["reading"].append(is_waiting())
            window.set_visible(False)
            wait(1000)
            window.set_visible(True)
            wait(1000)
            results["reading"].append(is_waiting())

            add_upload("known.flac", FileTags(genre="Trip Hop", artist="Portishead", album="Dummy"))
            own.show("stats")
            results["reading"].append(is_waiting())

        def check_collection(own):
            """"Your collection" is yours alone, and the preview says so."""

            from pynicotine.gtkgui.widgets.sdselector import SelectorBar  # pylint: disable=import-outside-toplevel

            core.shares.share_dbs["public_files"] = {"/m/Artist - Album/1.flac": ("", 1000, None, None)}
            own.show("stats")
            own.stats_menu_button.popup()
            line = next(widget for widget in walk(own.stats_menu_button.get_popover())
                        if widget.has_css_class("sd-menu-note"))
            results["privacy"] = [get_texts(line), bool(line.get_tooltip_text()), any(
                widget.get_focusable() for widget in walk(line))]
            own.stats_menu_button.popdown()

            # The menu of a card: each arrow says where the card goes, and moving it doesn't close the menu
            board = own.stats_page.board
            board.cards["genres"].menu_button.popup()
            row = [widget for widget in walk(board._menu_popover)          # pylint: disable=protected-access
                   if isinstance(widget, Gtk.Button)]
            results["move"] = [[button.get_tooltip_text(), button.get_sensitive()] for button in row]
            row[1].emit("clicked")
            results["move"].append([board.get_group_cards("tastes")[:2], row[0].get_sensitive()])
            board.reset()
            board.cards["genres"].menu_button.popdown()
            own.show("edit")
            only_you = _("Only you")
            texts = get_texts(own.edit_music_box)
            # The albums you recommend come first, and those do have who sees them
            results["only_you"] = [texts[texts.index(_("Your collection")):].count(only_you)]
            results["edit_buttons"] = [own.done_button.get_visible(), own.edit_button.get_mapped()]
            others = own.seen_by_others

            def is_format_seen():
                others.update()
                return any("FLAC" in text for text in get_texts(others.preview_box))

            results["collection"] = [is_format_seen()]
            assert isinstance(others.selector, SelectorBar)
            others.selector.get_last_child().set_active(True)
            results["collection"].append(is_format_seen())
            wait(300)
            own.done_button.emit("clicked")
            wait(300)
            results["collection"].append(own.page_id)
            results["edit_buttons"] += [own.done_button.get_visible(), own.edit_button.get_mapped(),
                                        own.widget.get_root().get_focus() is own.edit_button]
            own.show("stats")
            results["edit_buttons"].append(own.done_button.get_visible())
            own.show("profile")
            results["only_you"].append(get_texts(own.profile_box).count(only_you))

        def check_editing(own, wait):
            """Each text is edited where it's read: saved when you leave it, as it was with Esc, and back with Undo."""

            from pynicotine.gtkgui.widgets.sdnote import Note  # pylint: disable=import-outside-toplevel
            from pynicotine.utils import unescape  # pylint: disable=import-outside-toplevel

            options, userinfo = config.sections["souldigger"], config.sections["userinfo"]
            seen = results["editing"] = {}

            # What was in "More about me" for everyone joins "About me", also without a title; what wasn't, stays apart
            userinfo["descr"] = repr("Hi")
            options["profile_sections"] = [["", "House lover"]]
            options["profile_sections_visible"] = "nobody"
            own.show("edit")
            seen["private"] = [unescape(userinfo["descr"]), len(options["profile_sections"])]
            own.show("profile")
            options["profile_sections_visible"] = "everyone"
            own.show("edit")
            seen["joined"] = [unescape(userinfo["descr"]), options["profile_sections"]]

            about = own.editor.about
            about.open()
            about.entry.get_buffer().set_text("Changed")
            # The page has an Esc of its own, that goes back, and gets the key before the field
            seen["escape_page"] = [own.is_writing(), own.users_view.on_own_profile_escape(), own.page_id]
            about.close(is_saved=False)
            seen["escape_page"].append(own.is_writing())
            seen["escape"] = unescape(userinfo["descr"])
            about.open()
            about.entry.get_buffer().set_text("Changed")
            wait(200)
            own.done_button.grab_focus()
            wait(300)
            seen["left"] = [unescape(userinfo["descr"]), about.is_open()]
            Note.current.on_button()
            seen["undo"] = [unescape(userinfo["descr"]), own.editor.about.text]

            # Who sees the city goes with its field, only while it's being written
            city = own.editor.city
            seen["city"] = [city.widget.get_first_child() == city.widget.get_last_child()]
            city.open()
            city.widget.get_last_child().activate_action("visibility.who", GLib.Variant("s", "following"))
            city.close()
            seen["city"] += [options["profile_city_visible"],
                             city.widget.get_first_child() == city.widget.get_last_child()]

            # A like is taken away with its field still open: it closes after the click
            likes = config.sections["interests"]["likes"]
            old_likes, likes[:] = list(likes), ["jazz", "dub"]
            own.on_edit_undone()
            own.editor.like_field.open()
            own.editor.on_remove_like(Gtk.Button(), "dub")
            wait(100)
            seen["unliked"] = [list(likes), own.editor.like_field.is_open()]
            likes[:] = old_likes

            # A rule without a text goes away
            options["profile_rules"] = ["One", "Two"]
            own.on_edit_undone()
            field = own.editor.rule_fields[0]
            field.open()
            own.editor.on_remove_rule(field)
            own.editor.on_add_rule()
            own.editor.rule_fields[-1].close()
            seen["rules"] = [options["profile_rules"], len(own.editor.rule_fields)]

            # "Done", back or closing the program with a field open saves it
            own.editor.on_add_rule()
            own.editor.rule_fields[-1].entry.set_text("Three")
            own.go_back()
            seen["done"] = [options["profile_rules"], own.page_id]

        def check_filters(own):
            """A click on an artist leaves only its files in the whole page, a second one brings everything back."""

            database = core.souldigger.db
            paths = {"/m/1.flac": "Portishead", "/m/2.flac": "Portishead", "/m/3.flac": "Congo Natty"}
            database.set_file_tags({
                path: (FileTags(genre="Trip Hop", artist=artist, album=f"Album of {artist}"), 1)
                for path, artist in paths.items()})

            for path in paths:
                database.add_transfer("up", "leecher", "Music\\Album\\" + os.path.basename(path), "done",
                                      local_path=path, size=1000, finished_at=time.time())

            own.source.load()
            own.show("stats")
            page = own.stats_page
            seen = []

            def look():
                seen.append([len(page._select()),  # pylint: disable=protected-access
                             len([item for item in page.shelf.items if not item.is_outside])])

            look()
            page.toggle("artist", "Portishead")
            look()
            page.on_escape()
            look()
            seen.append(page.on_escape())

            # The curious things are of the whole period, and a filter that leaves nothing doesn't break the page
            tiles = list(page.stories.strip.grid.tiles)
            page.toggle("artist", "Nobody")
            results["facts"] = [tiles == page.stories.strip.grid.tiles, len(tiles) > 0]
            results["activity"] = [len(page.activity.grid.tiles)]
            page.clear_filters()
            results["activity"].append(len(page.activity.grid.tiles))

            # The first one is explained in a tip, that goes away with the filter and never comes back
            seen_tips = config.sections["souldigger"]["seen_tips"]
            seen_tips.clear()
            tip = results["filter_tip"] = []

            for value in ("Portishead", "Congo Natty"):
                page.toggle("artist", value)
                tip.append(page.filter_tip is not None)

            page.filter_tip._show()  # pylint: disable=protected-access
            tip.append(page.filter_tip.popover is not None)
            page.clear_filters()
            tip += [page.filter_tip is not None, list(seen_tips)]
            page.toggle("artist", "Portishead")
            tip.append(page.filter_tip is not None)
            page.clear_filters()

            # Each filter is a chip beside the period, and from two on there's a button for them all
            chips = results["chips"] = []

            for kind, value in (("artist", "Portishead"), ("format", ("MP3", None))):
                page.toggle(kind, value)
                chips.append([len(list(own.filter_box)), own.filter_box.get_visible()])

            own.show("history")
            chips.append(own.filter_box.get_visible())
            own.show("stats")
            page.toggle("artist", "Portishead")
            page.toggle("format", ("MP3", None))
            own.filter_box.get_last_child().emit("clicked")
            chips.append([page.filters, own.filter_box.get_visible()])

            # Uploads and downloads are two boards, and each one keeps its own cards
            boards = results["boards"] = []

            for direction in ("down", "up", "down"):
                own.direction = direction
                page.refresh()
                boards.append([list(page.board.groups)[0], sorted(page.board.hidden)])

                if len(boards) == 1:
                    page.board.set_card_shown("formats", False)

            page.board.reset()
            own.direction = "up"
            page.refresh()
            return seen

        def finish():
            with open(output_path, "w", encoding="utf-8") as file_handle:
                json.dump(results, file_handle)
            os._exit(0)  # pylint: disable=protected-access

        GLib.timeout_add(2500, run)

    mainwindow.MainWindow.__init__ = init

    from pynicotine import run  # pylint: disable=import-outside-toplevel
    run()


if __name__ == "__main__":
    main()
