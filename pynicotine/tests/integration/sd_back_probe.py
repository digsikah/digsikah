# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starts Digsikah, walks through the jumps from one place to another (a profile from the chat, your profile from
Settings › Privacy, Shared folders from Settings...) and goes back, writing, as JSON, where each step ends. Run by
test_sd_back.py; also useful by hand: python3 sd_back_probe.py out.json [args]."""

import json
import os
import sys


def main():

    output_path = sys.argv[1]
    sys.argv = ["souldigger"] + sys.argv[2:]

    import gi  # pylint: disable=import-outside-toplevel
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib  # pylint: disable=import-outside-toplevel
    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
    from pynicotine.core import core  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import mainwindow  # pylint: disable=import-outside-toplevel
    from pynicotine.sdartistpicture import UNSEEN  # pylint: disable=import-outside-toplevel
    from pynicotine.sdartistpicture import ArtistPicture  # pylint: disable=import-outside-toplevel
    from pynicotine.sdartistpicture import set_list  # pylint: disable=import-outside-toplevel
    from pynicotine.sdcollectionitems import CollectionItem  # pylint: disable=import-outside-toplevel

    results = {}
    current_name = [None]
    original_init = mainwindow.MainWindow.__init__

    def init(self, *args, **kwargs):  # pylint: disable=too-many-locals,too-many-statements
        original_init(self, *args, **kwargs)

        from pynicotine.gtkgui.dialogs.ban import BanDialog  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets.sdnote import Note  # pylint: disable=import-outside-toplevel

        window = self
        chrome = window.sd_chrome
        application = window.application
        users = window.sd_users
        own = users.own_profile

        def place():
            """Where you are: the page that takes the content (Settings, Help, your profile) or the section,
            with its section, topic, page, tab or view"""

            name = chrome.content_stack.get_visible_child_name() if chrome.content_stack is not None else "main"

            if name == "settings":
                return ["settings", application.sd_settings._get_place_state()[0]]  # pylint: disable=protected-access

            if name == "help":
                return ["help", application.sd_help._get_place_state()]  # pylint: disable=protected-access

            if name == "own-profile":
                return ["own-profile", own.page_id, own.history_filter]

            page = window.notebook.get_current_page()
            result = ["main", page.id]
            tab = window.tabs.get(page.id)

            if page.id == "userbrowse":
                view_id, username, music_view = tab.sd_get_place_state()
                result += ["folders" if music_view == "folders" else view_id, username]

            elif page.id == "private" and tab.sd_get_place_state() is not None:
                result.append(tab.sd_get_place_state())

            elif page.id == "myshares":
                result.append(tab.sd_get_place_state())  # "files", with what is open in its pane

            elif page.id == "search":
                result.append("searches")  # The wishes are a flyout, not a page of Search

            return result

        albums = [CollectionItem(
            file_paths=(f"/music/{title}/1.flac",), folder_path=f"/music/{title}", title=title, artist="Someone",
            is_compilation=False, year=2001, genre="Dub", added_at=0, is_song=False, sort_name="someone",
            search_text=title) for title in ("one", "two")]

        songs = [CollectionItem(
            file_paths=(f"/music/loose/{number}.flac",), folder_path="/music/loose", title=f"Song {number}",
            artist=f"Artist {number % 40}", is_compilation=False, year=2001, genre="Dub", added_at=0, is_song=True,
            sort_name=f"artist {number % 40}", search_text=f"song {number}") for number in range(300)]

        def fill_collection(loose_songs=(), its_albums=albums):
            # Another list, or the page would think that nothing has changed
            its_albums = list(its_albums)
            own.get_collection = lambda *_args: {
                "items": (its_albums, list(loose_songs)),
                "artists": {item.file_path: item.artist for item in (*its_albums, *loose_songs)}}

        def note_list():
            page = own.collection_page
            label = chrome._get_back_text() if chrome.can_go_back() else None  # pylint: disable=protected-access
            results[current_name[0]].append(
                [page.kind, page.query, page.scrolled.get_vadjustment().get_value() > 100, label])

        def start_review():
            set_list(UNSEEN, [ArtistPicture(item.name).file_name for item in own.collection_page.items["artists"]])
            own.collection_page.on_review_pictures()

        def note_review():
            page = own.collection_page
            label = chrome._get_back_text() if chrome.can_go_back() else None  # pylint: disable=protected-access
            results[current_name[0]].append([page.kind, page.review.widget.get_visible(), label])

        def by_tab(page):
            # As choosing the section in the tab bar: nothing behind it
            if chrome.content_stack is not None:
                chrome.content_stack.set_visible_child_name("main")
            chrome._navigating_by_tab = True  # pylint: disable=protected-access
            window.change_main_page(page)
            chrome._navigating_by_tab = False  # pylint: disable=protected-access
            chrome.back_stack.clear()

        def back():
            chrome.go_back()

        def click_tab(group_id):
            chrome.group_buttons[group_id].emit("clicked")

        def note_turn():
            """How the page is about to come in: 1 from the right or the bottom, -1 from the left or the top."""

            turn = chrome.page_turn
            turn._num_failures = turn._num_to_skip = 0  # pylint: disable=protected-access
            results["page-turns"].append(
                turn._get_direction() if turn._is_held else None)  # pylint: disable=protected-access

        def say_back():
            results["back-text"].append(chrome._get_back_text())  # pylint: disable=protected-access

        def find_divider(widget):

            if isinstance(widget, Gtk.Paned) and widget.get_mapped():
                return widget

            child = widget.get_first_child()

            while child is not None:
                if (divider := find_divider(child)) is not None:
                    return divider

                child = child.get_next_sibling()

            return None

        def write(text):

            focus = window.widget.get_focus()
            results["esc-writing"].append(isinstance(focus, (Gtk.Text, Gtk.TextView)))
            focus.get_buffer().set_text(text, len(text))

        def esc_settings():
            application.sd_settings.on_escape()

        def settings_section(section_id):
            application.on_preferences()
            application.sd_settings.show_section(section_id)

        # The conversation that Chat opens
        core.privatechat.show_user("someone", switch_page=False)

        # Each scenario: (name, steps); a step is (action, where it must be after it). Where is checked in
        # the test, against what the probe writes here
        scenarios = [
            ("settings-privacy-your-profile", [
                (lambda: by_tab(window.downloads_page), None),
                (lambda: settings_section("privacy"), None),
                (lambda: application.sd_settings.on_show_my_profile(), None),
                (back, None), (back, None)]),
            ("settings-search-esc", [
                (lambda: by_tab(window.downloads_page), None),
                (lambda: settings_section("privacy"), None),
                (lambda: application.sd_settings.search_entry.set_text("port"), None),
                (esc_settings, None), (esc_settings, None)]),
            ("settings-privacy-help", [
                (lambda: by_tab(window.downloads_page), None),
                (lambda: settings_section("privacy"), None),
                (lambda: application.sd_settings.on_privacy_help(), None),
                (back, None), (back, None)]),
            # Help straight from a main page, without Settings in between
            ("search-help", [
                (lambda: by_tab(window.search_page), None),
                (lambda: application.show_help("search"), None),
                (back, None)]),
            ("settings-shares-my-shares", [
                (lambda: by_tab(window.downloads_page), None),
                (lambda: settings_section("shares"), None),
                (lambda: application.sd_settings.on_show_my_shares(), None),
                (back, None), (back, None)]),
            ("settings-esc", [
                (lambda: by_tab(window.search_page), None),
                (lambda: settings_section("privacy"), None),
                (esc_settings, None)]),
            ("search-someones-profile", [
                (lambda: by_tab(window.search_page), None),
                (lambda: users.show_user("someone"), None),
                (back, None)]),
            ("chat-your-history", [
                (lambda: by_tab(window.private_page), None),
                (lambda: chrome.on_show_own_page(None, None, "history"), None),
                (back, None), (back, None)]),
            # From Transfers it goes back there, on the side you were; its path still leads to your profile
            ("transfers-history", [
                (lambda: by_tab(window.uploads_page), None),
                (lambda: window.uploads.sd_history_button.emit("clicked"), None),
                (lambda: results["transfers-history"].append(own.direction), None),
                (back, None),
                (lambda: by_tab(window.downloads_page), None),
                (lambda: window.downloads.sd_history_button.emit("clicked"), None),
                (lambda: results["transfers-history"].append(own.direction), None),
                (own._on_crumb, None),  # pylint: disable=protected-access
                (back, None)]),
            ("someones-profile-history-between-you", [
                (lambda: by_tab(window.userbrowse_page), None),
                (lambda: users.show_user("someone"), None),
                (lambda: users.own_profile.show_person_history("someone", "downloads"), None),
                (back, None)]),
            # Your collection from its tab: Esc and ← go up to all of it and stay in the section; the tab comes back to
            # where you were, and from inside goes to all of it
            ("collection-tab", [
                (lambda: by_tab(window.downloads_page), None),
                (lambda: (fill_collection(), chrome.select_group_num(5)), None),
                (users.on_own_profile_escape, None), (back, None),
                (lambda: own.collection_page.show_album(albums[0]), None),
                (users.on_own_profile_escape, None),
                (lambda: own.collection_page.show_album(albums[1]), None),
                (lambda: chrome.select_group_num(3), None),
                (lambda: chrome.select_group_num(5), None),
                (lambda: chrome.group_buttons["collection"].emit("clicked"), None),
                (lambda: results["collection-tab"].append(chrome.active_group_id), None),
                (lambda: settings_section("privacy"), None), (back, None)]),
            # The tab where you already are goes to the first screen of its section, and back returns to what you had
            # open. From there, once more goes nowhere
            ("start-transfers", [
                (lambda: by_tab(window.search_page), None),
                (lambda: by_tab(window.uploads_page), None),
                (lambda: click_tab("transfers"), None), (lambda: click_tab("transfers"), None), (back, None)]),
            ("start-social", [
                (lambda: by_tab(window.downloads_page), None),
                (lambda: users.show_user("someone"), None),
                (lambda: click_tab("social"), None),
                (lambda: results["start-social"].append(chrome.active_group_id), None),
                (back, None),
                (lambda: chrome.select_group_num(2), None), (back, None)]),
            ("start-collection", [
                (lambda: by_tab(window.downloads_page), None),
                (lambda: (fill_collection(), chrome.select_group_num(5)), None),
                (lambda: own.collection_page.show_album(albums[0]), None),
                (lambda: click_tab("collection"), None), (back, None),
                (lambda: results["start-collection"].append(own.collection_page.album.title), None),
                (lambda: click_tab("collection"), None),
                (lambda: click_tab("search"), None)]),
            # One step with each click: all of the collection, its top and its first tab. Back undoes them one by one
            ("start-collection-steps", [
                (lambda: by_tab(window.downloads_page), None),
                (lambda: (fill_collection(songs), chrome.select_group_num(5)), None),
                (lambda: own.collection_page.show_kind("songs"), None),
                (lambda: own.collection_page.scrolled.get_vadjustment().set_value(900), None),
                (lambda: own.collection_page.show_album(albums[0]), None),
                (lambda: click_tab("collection"), None), (note_list, None),
                (lambda: (click_tab("collection"), click_tab("collection")), None), (note_list, None),
                (lambda: click_tab("collection"), None), (note_list, None),
                (lambda: click_tab("collection"), None), (note_list, None),
                (back, None), (note_list, None), (back, None), (note_list, None)]),
            ("start-collection-search", [
                (lambda: by_tab(window.downloads_page), None),
                (lambda: (fill_collection(songs), chrome.select_group_num(5)), None),
                (lambda: own.collection_page.search_entry.set_text("song 1"), None), (note_list, None),
                (lambda: click_tab("collection"), None), (note_list, None),
                (back, None), (note_list, None)]),
            # Reviewing the pictures of the artists: back, Esc and forward are between them and the artists, whatever
            # you had clicked before
            ("review-pictures", [
                (lambda: by_tab(window.downloads_page), None),
                (lambda: (fill_collection(songs), chrome.select_group_num(5)), None),
                (lambda: own.collection_page.show_kind("songs"), None),
                (lambda: click_tab("collection"), None),
                (lambda: own.collection_page.show_kind("artists"), None), (note_review, None),
                (start_review, None), (note_review, None),
                (back, None), (note_review, None),
                (chrome.go_forward, None), (note_review, None),
                (users.on_own_profile_escape, None), (note_review, None),
                (start_review, None), (lambda: click_tab("collection"), None), (note_review, None),
                (back, None), (note_review, None), (back, None), (note_review, None),
                (back, None), (note_review, None),
                (lambda: set_list(UNSEEN, ()), None)]),
            # Without albums, it starts in the songs
            ("start-collection-only-songs", [
                (lambda: by_tab(window.downloads_page), None),
                (lambda: (fill_collection(songs, []), chrome.select_group_num(5)), None),
                (lambda: own.collection_page.show_kind("artists"), None), (note_list, None),
                (lambda: click_tab("collection"), None), (note_list, None),
                (lambda: click_tab("collection"), None), (note_list, None),
                (lambda: fill_collection(), None)]),
            # The new page comes from the side you're going to, and ← always from the left
            ("page-turns", [
                (lambda: by_tab(window.downloads_page), None),
                (lambda: (by_tab(window.uploads_page), note_turn()), None),
                (lambda: (by_tab(window.downloads_page), note_turn()), None),
                (lambda: (fill_collection(), chrome.select_group_num(5), note_turn()), None),
                (lambda: (settings_section("privacy"), note_turn()), None), (lambda: (back(), note_turn()), None),
                (lambda: own.collection_page.show_album(albums[0]), None),
                (lambda: (chrome.select_group_num(3), note_turn()), None),
                (lambda: (settings_section("privacy"), note_turn()), None),
                (lambda: chrome.on_show_own_page(None, None, "profile"), None),
                (lambda: (own.show("collection"), note_turn()), None),
                (lambda: (chrome.on_show_own_page(None, None, "profile"), note_turn()), None)]),
            # Your profile from there, by the picture: ← returns to the album, and forward undoes it
            ("your-profile-from-collection", [
                (lambda: by_tab(window.downloads_page), None),
                (lambda: (fill_collection(), chrome.select_group_num(5)), None),
                (lambda: own.collection_page.show_album(albums[0]), None),
                (lambda: chrome.on_show_own_page(None, None, "profile"), None),
                (back, None), (chrome.go_forward, None), (back, None),
                (lambda: chrome.on_show_own_page(None, None, "stats"), None),
                (back, None), (back, None),
                (lambda: results["your-profile-from-collection"].append(own.collection_page.album.title), None),
                (back, None)]),
            # From your profile, ← still returns to it
            ("collection-from-your-profile", [
                (lambda: by_tab(window.downloads_page), None),
                (lambda: chrome.on_show_own_page(None, None, "profile"), None),
                (lambda: own.show("collection"), None),
                (lambda: results["collection-from-your-profile"].append(chrome.active_group_id), None),
                (back, None), (back, None)]),
            ("your-profile-wishes", [
                (lambda: by_tab(window.downloads_page), None),
                (lambda: users.show_own_profile("stats"), None),
                (lambda: (users.hide_own_profile(), window.search.show_wishes()), None),
                (back, None), (back, None)]),
            ("someones-folders-search", [
                (lambda: by_tab(window.userbrowse_page), None),
                (lambda: window.userbrowse.sd_open_person("someone", "folders"), None),
                (lambda: window.change_main_page(window.search_page), None),
                (back, None)]),
            ("shares-access-search", [
                (lambda: by_tab(window.myshares_ui.page), None),
                (lambda: window.myshares.show_access(("person", "someone")), None),
                (lambda: window.change_main_page(window.search_page), None),
                (back, None)]),
            # Esc never takes you to another section or tab
            ("esc-downloads-uploads", [
                (lambda: by_tab(window.uploads_page), None),
                (lambda: window.change_main_page(window.downloads_page), None),
                (chrome.on_escape_close, None),
                (back, None)]),
            # From page to page of a section, the piece of their selector slides, whatever takes you there; from
            # Settings or another section it's already in its place
            ("selector-slides", [
                (lambda: by_tab(window.downloads_page), None),
                (lambda: note_slide(chrome.status_link_buttons[-1].emit, "clicked"), None),
                (lambda: note_slide(back), None),
                (lambda: application.on_preferences(page_id="privacy"), None),
                (lambda: note_slide(window.change_main_page, window.uploads_page), None),
                (lambda: by_tab(window.private_page), None),
                (lambda: note_slide(window.change_main_page, window.chatrooms_page), None),
                (lambda: note_slide(window.change_main_page, window.downloads_page), None)]),
            ("esc-someones-folders", [
                (lambda: by_tab(window.search_page), None),
                (lambda: window.userbrowse.sd_open_person("someone", "folders"), None),
                (chrome.on_escape_close, None), (chrome.on_escape_close, None),
                (back, None)]),
            ("esc-shares-from-downloads", [
                (lambda: by_tab(window.downloads_page), None),
                (lambda: (window.change_main_page(window.myshares.page),
                          window.myshares.show_access(("person", "someone"))), None),
                (chrome.on_escape_close, None), (chrome.on_escape_close, None),
                (back, None)]),
            # In a field of a user's page (your note about them) Esc doesn't take you anywhere, writing or not
            ("esc-writing", [
                (lambda: by_tab(window.search_page), None),
                (lambda: users.show_user("someone"), None),
                (lambda: (users.person_profile.on_edit_note(), write("Hello"),
                          chrome.on_escape_close()), None),
                (lambda: (write(""), chrome.on_escape_close()), None)]),
            ("bell-from-settings", [
                (lambda: by_tab(window.search_page), None),
                (lambda: settings_section("notifications"), None),
                (lambda: window.change_main_page(window.downloads_page), None),
                (back, None), (back, None)]),
            ("help-from-your-profile", [
                (lambda: by_tab(window.chatrooms_page), None),
                (lambda: users.show_own_profile("profile"), None),
                (lambda: application.show_help("privacy"), None),
                (back, None), (back, None)]),
            # Jumps inside Users are remembered too
            ("discover-someone", [
                (lambda: (by_tab(window.userbrowse_page), window.userbrowse.sd_show_home()), None),
                (users.show_discover, None),
                (lambda: users.show_user("someone"), None),
                (back, None)]),
            ("someone-someone-else", [
                (lambda: (by_tab(window.userbrowse_page), window.userbrowse.sd_show_home()), None),
                (lambda: window.change_main_page(window.private_page), None),
                (lambda: users.show_user("someone"), None),
                (lambda: users.show_user("other"), None),
                (back, None),
                (lambda: users.show_user("other"), None),
                (back, None)]),
            ("conversation-closed", [
                (lambda: by_tab(window.search_page), None),
                (lambda: core.privatechat.show_user("kept"), None),
                (lambda: users.show_user("other"), None),
                # One you closed is skipped: back goes to the search
                (lambda: core.privatechat.remove_user("kept"), None),
                (back, None)]),
            # Someone's buttons: their folders, their profile and the conversation
            ("someones-buttons", [
                (lambda: (by_tab(window.userbrowse_page), users.show_discover(), chrome.back_stack.clear()), None),
                (lambda: window.userbrowse.sd_open_person("someone", "folders"), None),
                (back, None),
                (lambda: users.show_user("someone"), None),
                (lambda: window.userbrowse.sd_open_person("someone", "folders"), None),
                (lambda: users.show_user("someone"), None),
                (lambda: core.privatechat.show_user("someone"), None),
                (back, None), (back, None), (back, None), (back, None)]),
            ("search-folders-mouse-back", [
                (lambda: by_tab(window.search_page), None),
                (lambda: core.userbrowse.browse_user("third"), None),
                # No folder to go back to in their Folders: the mouse's back button goes to Search
                (lambda: chrome._local_back() or back(), None)]),  # pylint: disable=protected-access
            # What has a ← of its own: Esc, Alt+Left and the mouse's back button do the same as it
            ("subview-shares", [
                (lambda: (by_tab(window.myshares_ui.page), window.myshares.set_locked_only(False)), None),
                (lambda: window.myshares._open_in_pane("person", "someone"), None),  # pylint: disable=protected-access
                (chrome.on_escape_close, None),
                (lambda: window.myshares._open_in_pane("person", "someone"), None),  # pylint: disable=protected-access
                (chrome.on_back_shortcut, None),
                (window.myshares.on_preview_clicked, None),
                (chrome.on_escape_close, None),
                (lambda: results["subview-shares"].append(window.myshares.preview_as is None), None)]),
            # What had the focus went away and GTK left it in the divider between two panels
            ("subview-shares-divider", [
                (lambda: (by_tab(window.myshares_ui.page), window.myshares.set_locked_only(False)), None),
                (lambda: window.myshares._open_in_pane("person", "someone"), None),  # pylint: disable=protected-access
                (lambda: results["subview-shares-divider"].append(find_divider(window.widget).grab_focus()), None),
                (chrome.on_escape_in_divider, None)]),
            # Opened from another section, it goes back there
            ("subview-shares-from-downloads", [
                (lambda: by_tab(window.downloads_page), None),
                (lambda: (window.change_main_page(window.myshares.page),
                          window.myshares.show_access(("person", "someone"))), None),
                (chrome.on_back_shortcut, None)]),
            ("subview-banned", [
                (lambda: (by_tab(window.userbrowse_page), users.show_following(), chrome.back_stack.clear()), None),
                (users.on_show_banned, None),
                (chrome.on_escape_close, None),
                (users.on_show_banned, None),
                # Its own ← doesn't leave Banned users behind, for the one in the title bar to open it again
                (lambda: users.banned_page.back_button.emit("clicked"), None)]),
            ("subview-banned-from-discover", [
                (lambda: (by_tab(window.userbrowse_page), users.show_discover(), chrome.back_stack.clear()), None),
                (users.on_show_banned, None),
                (lambda: results["subview-banned-from-discover"].append(
                    chrome._place_label(chrome.back_stack[-1])), None),  # pylint: disable=protected-access
                (chrome.on_back_shortcut, None)]),
            # From the note after a ban, wherever you did it: ← goes back there, with one step
            ("ban-from-downloads", [
                (lambda: by_tab(window.downloads_page), None),
                (lambda: BanDialog(application, "banned one").on_ban(), None),
                (lambda: (Note.current.on_button(), results["ban-from-downloads"].append(
                    [Note.current.button.get_label(), users.banned_page.selected_username])), None),
                (back, None)]),
            ("ban-from-history", [
                (lambda: by_tab(window.userbrowse_page), None),
                (lambda: users.show_own_profile("history"), None),
                (lambda: BanDialog(application, "another one").on_ban(), None),
                (lambda: (Note.current.on_button(), results["ban-from-history"].append(
                    users.banned_page.selected_username)), None),
                (back, None)]),
            # The focus can be out of your profile, in the title bar: Esc goes back all the same
            ("esc-history", [
                (lambda: by_tab(window.downloads_page), None),
                (lambda: users.show_own_profile("history"), None),
                (lambda: (chrome.back_button.grab_focus(), chrome.on_escape_close()), None),
                (chrome.on_escape_close, None)]),
            ("rooms-focus", [
                (lambda: by_tab(window.private_page), None),
                (lambda: (window.chatrooms_entry.set_sensitive(True), window.change_main_page(window.chatrooms_page)),
                 None),
                # The field of the old toolbar is hidden: with the focus there, no key worked
                (lambda: results["rooms-focus"].append(
                    window.widget.get_focus() is None or window.widget.get_focus().get_mapped()), None)]),
            # Forward undoes a back, and a new jump forgets it
            ("forward", [
                (lambda: by_tab(window.downloads_page), None),
                (lambda: settings_section("privacy"), None),
                (lambda: application.sd_settings.on_show_my_profile(), None),
                (back, None), (back, None),
                (chrome.go_forward, None), (chrome.go_forward, None),
                (back, None),
                (lambda: application.sd_settings.on_privacy_help(), None),
                (lambda: results["forward"].append(["can-forward", bool(chrome.forward_stack)]), None)]),
            # Inside your collection, forward undoes each back too
            ("collection-forward", [
                (lambda: by_tab(window.downloads_page), None),
                (lambda: (fill_collection(), users.show_own_profile("collection")), None),
                (lambda: own.collection_page.show_album(albums[0]), None),
                (lambda: own.collection_page.show_artist("Someone"), None),
                (back, None), (back, None),
                (chrome.go_forward, None), (chrome.go_forward, None),
                (back, None),
                (lambda: own.collection_page.show_artist("Someone"), None),
                (lambda: results["collection-forward"].append(bool(chrome.forward_stack)), None)]),
            # What the player opens goes back to where you were, not to the covers
            ("collection-from-player", [
                (lambda: by_tab(window.downloads_page), None),
                (lambda: (fill_collection(), users.show_in_collection(albums[0].file_path)), None),
                (back, None),
                (lambda: users.show_from_player(lambda page, _is_here: page.show_artist("Someone")), None),
                (lambda: own.collection_page.show_album(albums[1]), None),
                (lambda: users.show_in_collection(albums[0].file_path), None),
                (back, None),
                (lambda: results["collection-from-player"].append(own.collection_page.album.title), None),
                (back, None), (back, None)]),
            # "Go to album" from History and back; then the tab of the collection opens that album as you left it
            ("collection-from-history", [
                (lambda: by_tab(window.downloads_page), None),
                # No album has been open yet, as when the program starts
                (lambda: (fill_collection(), setattr(own.collection_page, "album", None),
                          users.show_transfer_history("up")), None),
                (lambda: users.show_from_player(lambda page, _is_here: page.show_album(albums[0])), None),
                (back, None), (back, None),
                (lambda: click_tab("collection"), None),
                (lambda: results["collection-from-history"].append(own.collection_page.album.title), None)]),
            # The denied requests of Statistics, filtered by someone: only theirs, and back to Statistics as it was.
            # From the menu, History starts clean
            ("statistics-denied-history", [
                (lambda: by_tab(window.downloads_page), None),
                (lambda: users.show_own_profile("stats"), None),
                (lambda: (own.stats_page.filters.update(username="someone"), own.show_denied()), None),
                (lambda: results["statistics-denied-history"].append(
                    [own.history_user, own.history_only_refused]), None),
                (back, None),
                (lambda: (own.show_denied(), users.show_own_profile("history")), None),
                (lambda: results["statistics-denied-history"].append(
                    [own.history_user, own.history_only_refused]), None)]),
            # The files behind the numbers: the same side, period and user, and back to Statistics as it was
            ("statistics-history", [
                (lambda: by_tab(window.search_page), None),
                (lambda: users.show_own_profile("stats"), None),
                # The page drops its filters when there are no transfers, as here: they go in once it's filled
                (lambda: (own.set_period("7"), own.show("stats", direction="down"),
                          own.stats_page.filters.update(username="someone")), None),
                (lambda: own.history_button.emit("clicked"), None),
                (lambda: results["statistics-history"].append(
                    [own.direction, own.period, own.history_user, own.history_only_refused,
                     own.history_button.get_visible()]), None),
                (back, None),
                (lambda: results["statistics-history"].append(
                    [own.direction, own.period, own.history_button.get_visible()]), None),
                (lambda: own.set_period("30"), None)]),
            ("someones-history-path", [
                (lambda: by_tab(window.private_page), None),
                (lambda: own.show_person_history("someone", "up"), None),
                (own._on_crumb, None),  # pylint: disable=protected-access
                (lambda: results["someones-history-path"].append(own.stack.get_visible_child_name()), None),
                (back, None)]),
            # The conversation under your profile isn't a place you were
            ("statistics-someone-else", [
                (lambda: by_tab(window.search_page), None),
                (lambda: users.show_user("someone"), None),
                (lambda: users.show_own_profile("stats"), None),
                (lambda: own.show_user("other"), None),
                (back, None)]),
            ("someones-folders-another-section", [
                (lambda: by_tab(window.search_page), None),
                (lambda: window.userbrowse.sd_open_person("other", "folders"), None),
                (lambda: window.change_main_page(window.uploads_page), None),
                (back, None)]),
            # The back button says where it leads, also when that is another page of your profile
            ("back-text", [
                (lambda: by_tab(window.downloads_page), None),
                (lambda: users.show_own_profile("stats"), None), (say_back, None),
                (own.show_denied, None), (say_back, None),
                (back, None), (say_back, None),
                (lambda: users.show_user("someone"), None), (say_back, None),
                (back, None), (say_back, None),
                (back, None), (say_back, None),
                (back, None), (say_back, None)]),
            ("your-profile-folder-history", [
                (lambda: by_tab(window.downloads_page), None),
                (lambda: (window.myshares.back_history.append("/somewhere"), users.show_own_profile()), None),
                (lambda: own.show_shares("/nowhere/Album"), None),
                (lambda: results["your-profile-folder-history"].append(list(window.myshares.back_history)), None),
                (back, None)]),
        ]

        def get_downloads_adjustment():
            return application.sd_settings.section_boxes["downloads"].get_vadjustment()

        def note_position():
            results["settings-position"].append(get_downloads_adjustment().get_value())

        scenarios += [
            # As far down as it was, not at the top
            ("settings-position", [
                (lambda: (by_tab(window.downloads_page), settings_section("downloads")), None),
                (lambda: get_downloads_adjustment().set_value(200), None),
                (users.show_own_profile, None),
                (back, None),
                (note_position, None)])
        ]

        # The links of your profile, from wherever you opened it: the section under it isn't the one they lead to
        def social_list():
            sidebar = chrome.chat_sidebar
            return [sidebar.get_view(), chrome.active_group_id]

        def genre():
            users.own_profile.on_stats_discover(None, GLib.Variant("s", "Dub"))

        links = {
            "following": users.show_following,
            "users": users.show_users,
            "shares": users.own_profile.show_shares,
            "album": lambda: users.own_profile.show_shares("/nowhere/Album"),
            "search": users.own_profile.on_search_music,
            "genre": genre,
            "wishes": users.own_profile.on_open_wishes
        }
        starts = {
            "downloads": lambda: by_tab(window.downloads_page),
            "search": lambda: by_tab(window.search_page),
            "shares": lambda: by_tab(window.myshares_ui.page),
            "rooms": lambda: by_tab(window.chatrooms_page),
            "discover": lambda: (by_tab(window.userbrowse_page), users.show_discover(), chrome.back_stack.clear()),
            "someone": lambda: (by_tab(window.private_page), users.show_user("someone"), chrome.back_stack.clear())
        }

        def note_link(name):
            results[name].append(social_list())

        for start_name, start in starts.items():
            for link_name, link in links.items():
                if link_name != "following" and start_name not in {"downloads", "someone"}:
                    continue

                name = f"link-{link_name}-from-{start_name}"
                scenarios.append((name, [
                    (start, None),
                    (users.show_own_profile, None),
                    (link, None),
                    (lambda name=name: note_link(name), None),
                    (back, None)]))

        def note_focus(name):
            focus_widget = window.widget.get_focus()
            results[name].append(focus_widget is None or focus_widget.get_ancestor(Gtk.Popover) is None)

        def note_palette():
            popover = chrome.command_palette.popover
            results["palette"].append([popover.get_mapped(), popover.get_parent().get_mapped()])
            popover.popdown()

        # Over the tabs and over a page that covers them, the palette belongs to something on the screen
        scenarios.append(("palette", [
            step for open_page in (starts["downloads"], users.show_own_profile, lambda: settings_section("privacy"),
                                   starts["downloads"])
            for step in ((open_page, None), (chrome.on_command_palette, None), (note_palette, None))]))

        # From the command palette, whose field has the focus: back doesn't return it there
        for page_name, open_page in (("settings", lambda: settings_section("privacy")),
                                     ("your-profile", users.show_own_profile)):
            name = f"focus-{page_name}"
            scenarios.append((name, [
                (starts["downloads"], None),
                (chrome.on_command_palette, None),
                (lambda open_page=open_page: (chrome.command_palette.popover.popdown(), open_page()), None),
                (back, None),
                (lambda name=name: note_focus(name), None)]))

        def note_slide(go, *args):

            go(*args)
            bars = [buttons[page_id][0].get_parent() for page_id, buttons in chrome.sub_buttons.items()]

            for views in chrome.chat_sidebar.chat_views.values():
                bars += [views.widget, views.strip]  # the strip, in a small window

            results["selector-slides"].append(any(bar.is_sliding() for bar in bars))

        queue = []

        for name, steps in scenarios:
            results[name] = []

            for action, _expected in steps:
                queue.append((name, action))

        def step():
            if not queue:
                with open(output_path, "w", encoding="utf-8") as file_handle:
                    json.dump(results, file_handle)
                os._exit(0)  # pylint: disable=protected-access

            name, action = queue.pop(0)
            current_name[0] = name

            try:
                action()
            except Exception as error:  # pylint: disable=broad-except
                results[name].append(["error", repr(error)])
                return True

            GLib.timeout_add(150, settle, name)
            return False

        def settle(name):
            """With the computer busy, what the jump left for later may not have run yet: a source of the lowest
            priority waits for all of it. At most 3 s, as something may always be moving."""

            sources = []

            def finish():
                for source_id in sources:
                    if GLib.MainContext.default().find_source_by_id(source_id) is not None:
                        GLib.source_remove(source_id)

                record(name)
                return False

            sources.append(GLib.idle_add(finish, priority=GLib.PRIORITY_LOW))
            sources.append(GLib.timeout_add(3000, finish))
            return False

        def record(name):
            results[name].append(place() + [len(chrome.back_stack)])
            GLib.timeout_add(150, step)
            return False

        GLib.timeout_add(2500, step)

    mainwindow.MainWindow.__init__ = init

    from pynicotine import run  # pylint: disable=import-outside-toplevel
    run()


if __name__ == "__main__":
    main()
