# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starts Digsikah and goes through the parts of Social (Chat and Users) and their views, writing, as JSON,
what each one shows. Run by test_sd_social.py; also useful by hand: python3 sd_social_probe.py out.json [args]."""

import json
import os
import sys
import time

from types import SimpleNamespace
from unittest.mock import patch


def main():

    output_path = sys.argv[1]
    sys.argv = ["souldigger"] + sys.argv[2:]

    import gi  # pylint: disable=import-outside-toplevel
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib  # pylint: disable=import-outside-toplevel
    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
    from pynicotine.config import config  # pylint: disable=import-outside-toplevel
    from pynicotine.events import events  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import mainwindow  # pylint: disable=import-outside-toplevel
    from pynicotine import slskmessages  # pylint: disable=import-outside-toplevel
    from pynicotine.slskmessages import MessageUser  # pylint: disable=import-outside-toplevel

    minimum = [0, 0]
    results = {"minimum": minimum}
    original_init = mainwindow.MainWindow.__init__

    def init(self, *args, **kwargs):

        original_init(self, *args, **kwargs)

        from pynicotine.core import core  # pylint: disable=import-outside-toplevel
        from pynicotine.sdowned import OWNED  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets.theme import get_ui_scale  # pylint: disable=import-outside-toplevel

        window = self
        sidebar = window.sd_chrome.chat_sidebar

        def choose(view_id):
            """One of the parts of the first row, or a view in the title of its list"""

            if view_id in sidebar.view_buttons:
                sidebar.view_buttons[view_id].emit("clicked")
            else:
                sidebar.show_view(view_id)

        def search(text):
            sidebar.search_entry.set_text(text)

        def get_field_place():
            """The list that has the field on top, and what the field says; None when it isn't on screen"""

            entry = sidebar.search_entry
            cards = {"users": sidebar.users_card, "rooms": sidebar.rooms_card,
                     "following": window.sd_users.following_page.list_card,
                     "banned": window.sd_users.banned_page.list_card}

            for name, card in cards.items():
                if entry.get_mapped() and entry.is_ancestor(card.widget):
                    return [name, entry.get_text()]

            return None

        def get_row_menu(row_list, is_row):
            """Whether the menu key opens the menu of the row with the focus, and the buttons in that row"""

            row = row_list.get_first_child()

            while not is_row(row):
                row = row.get_next_sibling()

            row.grab_focus()
            controller = row if hasattr(row, "shortcut_controller") else row_list
            controller.shortcut_controller.get_item(1).get_action().activate(Gtk.ShortcutActionFlags(0), row, None)
            children, num_buttons, has_menu = [row], 0, False

            while children:
                for child in children.pop():
                    is_menu = isinstance(child, Gtk.Popover)
                    has_menu = has_menu or is_menu
                    num_buttons += isinstance(child, Gtk.Button)

                    if is_menu:
                        child.popdown()
                    else:
                        children.append(child)

            return [has_menu, num_buttons]

        def receive_message():
            config.sections["souldigger"]["separate_strangers"] = False
            events.emit("message-user", MessageUser(
                username="other", message="hi", message_id=1, timestamp=1, is_new_message=True), queued_message=True)

        def need_reply_again():
            config.sections["souldigger"]["no_reply_chats"].clear()
            sidebar.refresh()

        def send_automatic_messages():
            """What people who don't share get, and whoever asks for something locked"""

            config.sections["souldigger"]["messaged_leechers"].append("taker")

            for username, message in (("taker", "Share something"), ("locked", "[Automatic Message] It's locked")):
                core.privatechat.show_user(username, switch_page=False)
                window.privatechat.pages[username].chat_view.add_line(
                    message, username=core.users.login_username, timestamp=time.time())

            sidebar.refresh()

        opened_folders = []

        def open_folders_of_a_record():

            page = window.sd_users.following_page
            page.libraries["friend"] = {
                "public": [("Music\\Other", []), ("Music\\Someone - Record", [])], "private": []}
            page._selected_folder = "Music\\Someone - Record"  # pylint: disable=protected-access
            opened_folders.append(page.get_open_folder())
            page.open_folders()
            # Their list is the one there was, without asking for it again
            opened_folders.append(window.userbrowse.pages["friend"].active_folder_path)
            opened_folders.append(sorted(core.userbrowse.users["friend"].public_folders))
            opened_folders.append(page.music_view)
            page.libraries["friend"] = {}
            opened_folders.append(page.get_open_folder())

        def count_requested_lists():
            """How many times the list of someone is asked for: opening their folders from a menu, never if Users like
            you already has it, once if nobody has it, and again only to refresh it"""

            window.sd_users.show_discover()
            library = {"public": [("Music\\Someone - Record", [slskmessages.SharedFile(
                1, "01 - Song.mp3", 5, "mp3", slskmessages.FileAttributes())])], "private": []}
            discover_page = window.sd_users.discover_page
            discover_page.libraries["known"] = library
            login_status = core.users.login_status
            requested = []

            def send(username, message):
                if isinstance(message, slskmessages.SharedFileListRequest):
                    requested.append(username)

            core.users.login_status = slskmessages.UserStatus.ONLINE
            texts = []

            with patch.object(type(core), "send_message_to_peer", staticmethod(send)):
                core.userbrowse.browse_user("known")
                texts.append([*requested, *core.userbrowse.users["known"].public_folders])
                core.userbrowse.browse_user("unknown")
                texts.append(requested.copy())

                # All of the list is here, but it's still being read
                window.userbrowse.pages["unknown"].set_finishing()
                texts.append(window.userbrowse.pages["unknown"].sd_state.title.get_text())
                window.userbrowse.pages["known"].on_refresh()
                texts.append(requested.copy())

                # The copy we keep isn't the last word: now they can send the new one
                core.userbrowse.remove_user("known")
                requested.clear()
                window.sd_users.following_page.libraries.pop("known", None)
                discover_page.libraries["known"] = library
                discover_page.list_dates["known"] = 1.0
                core.userbrowse.browse_user("known")
                texts.append(requested.copy())

            core.users.login_status = login_status

            for username in ("known", "unknown"):
                core.userbrowse.remove_user(username)

            requested_lists.extend(texts)

        requested_lists = []

        def open_from_a_download():
            """Someone you don't follow, from one of your downloads: the album is there before their list comes"""

            for number in range(2):
                core.downloads.enqueue_download("downloader", f"Music\\Someone - Record\\0{number} - Song.flac", size=5)

            window.userbrowse.sd_open_person("downloader", folder_path="Music\\Someone - Record")

        def get_opened_download():
            page = window.sd_users.following_page
            albums = [entry.item["album"] for entry in page.record_list.get_folders()]
            opened = [page.selected_username, page.music_view, albums]
            page.open_folders()
            return [*opened, window.userbrowse.pages["downloader"].queued_path]

        def see_what_the_button_downloads():
            """With nothing chosen, one song, two, and a cover too; in a folder of folders, a locked one and the top."""

            def get_files(*names):
                return [slskmessages.SharedFile(1, name, 5, name[-3:], slskmessages.FileAttributes()) for name in names]

            page = window.userbrowse.pages["friend"]
            browsed_user = core.userbrowse.users["friend"]
            browsed_user.public_folders = {"Music\\Someone\\Record": get_files("1.mp3", "2.mp3", "cover.jpg")}
            browsed_user.private_folders = {"Music\\Someone\\Locked": get_files("1.mp3")}
            page.rebuild_model()
            selection = page.file_list_view.selection
            texts = []

            def add_text():
                page.sd_update_download_button()
                texts.append(page.sd_download_folder_label.get_label()
                             if page.sd_download_folder_button.get_visible() else None)

            page.set_active_folder("Music\\Someone\\Record")

            for positions in ((), (0,), (0, 1), (0, 1, 2)):
                selection.unselect_all()

                for position in positions:
                    selection.select_item(position, False)

                add_text()

            for folder_path in ("Music\\Someone", "Music\\Someone\\Locked", "Music"):
                page.set_active_folder(folder_path)
                selection.unselect_all()
                add_text()

            # The accent only where there's something here to get, and nothing to click in an empty folder
            browsed_user.public_folders["Music\\Someone\\Empty"] = []
            page._sd_index = None  # pylint: disable=protected-access
            page.rebuild_model()
            button = page.sd_download_folder_button

            for folder_path in ("Music\\Someone\\Record", "Music\\Someone", "Music\\Someone\\Empty"):
                page.set_active_folder(folder_path)
                selection.unselect_all()
                page.sd_update_download_button()
                texts.append([button.has_css_class("suggested-action"), button.get_sensitive()])

            owned_files = core.ownedfiles
            core.ownedfiles = SimpleNamespace(
                check=lambda *_args, **_kwargs: OWNED, describe_owned=lambda *_args: "you have it")
            page.set_active_folder("Music\\Someone\\Record")
            page.sd_update_download_button()
            texts.append([button.has_css_class("suggested-action"), button.get_sensitive()])
            core.ownedfiles = owned_files

            return texts

        def go_through_kept_folders():
            """The rows of the folders stay as they were while nothing in them changes: building them again held the
            piece of Chat | Users until it was done"""

            page = window.sd_users.following_page

            def share(num_folders):
                page._keep_list("friend", [  # pylint: disable=protected-access
                    (f"Music\\Someone - Record {number}", [slskmessages.SharedFile(
                        1, "01 - Song.mp3", 5, "mp3", slskmessages.FileAttributes())])
                    for number in range(num_folders)], [], lambda _username: page.refresh())

            def get_records():
                return page.record_list.get_folders()

            share(2)
            rows = get_records()
            button = page.record_list.get_row(rows[0].key).button
            button.set_sensitive(False)
            choose("chats")
            choose("users")
            kept = [get_records() == rows, button.get_sensitive()]
            page.refresh()
            kept += [get_records() == rows, button.get_sensitive()]
            share(3)
            kept += [len(get_records()), rows[0] in get_records()]
            del page.libraries["friend"], page.comparisons["friend"]
            return kept

        def keep_only_lossless():
            """The chip leaves the FLAC and what's mostly FLAC, says how many of all, and gives them back"""

            page = window.sd_users.following_page

            def get_shown():
                return [entry.item["title"] for entry in page.record_list.get_folders()]

            def share(records):
                page._keep_list("friend", [  # pylint: disable=protected-access
                    (f"Music\\Someone - {title}", [slskmessages.SharedFile(
                        1, f"{number} - Song.{extension}", 5, extension, slskmessages.FileAttributes())
                        for number, extension in enumerate(extensions)])
                    for title, extensions in records], [], lambda _username: page.refresh())

            share([("Flac", ["flac"]), ("Mp3", ["mp3"]), ("Mostly", ["flac", "flac", "mp3"])])
            results = [get_shown(), page.num_albums_label.get_text()]
            page.lossless_chip.set_active(True)
            results += [get_shown(), page.num_albums_label.get_text(),
                        config.sections["souldigger"]["albums_lossless_only"]]

            # Beside the chip, and whole: with less room, without "albums"; with none, nothing
            results.append(page.num_albums_label.get_prev_sibling().get_prev_sibling() is page.lossless_chip)
            tools, width = page.num_albums_label.get_parent(), page.search_row.width

            for text in ("2 of 3", ""):
                page.num_albums_label.set_text(text)
                page.search_row.width = tools.measure(Gtk.Orientation.HORIZONTAL, -1)[0]
                page._fit_num_albums()  # pylint: disable=protected-access
                results.append(page.num_albums_label.get_text())

            page.search_row.width = width
            share([("Mp3", ["mp3"])])
            results += [get_shown(), page.lossless_chip.get_visible()]
            page.lossless_chip.set_active(False)
            results.append(get_shown())
            del page.libraries["friend"], page.comparisons["friend"]
            return results

        def keep_only_locked():
            """The chip says how many of their albums are locked and leaves only those. Folders has another, that
            counts files, also of what isn't music, and its files are only the locked ones"""

            page = window.sd_users.following_page

            def get_shown():
                return [entry.item["title"] for entry in page.record_list.get_folders()]

            def get_folder(name, *file_names):
                return f"Music\\{name}", [slskmessages.SharedFile(
                    1, file_name, 5, None, slskmessages.FileAttributes()) for file_name in file_names]

            def share(private):
                page._keep_list("friend", [  # pylint: disable=protected-access
                    get_folder("Someone - Open", "1 - Song.mp3"), get_folder("Mixed", "open.txt")
                ], private, lambda _username: page.refresh())

            share([])
            results = [page.locked_chip.get_visible()]
            share([get_folder("Someone - Rare", "1 - Rare.flac"), get_folder("Mixed [locked]", "book.pdf", "b.pdf")])
            results += [page.locked_chip.get_label(), window.sd_users.get_num_locked_files("friend"), get_shown()]
            page.locked_chip.set_active(True)
            results += [get_shown(), page.num_albums_label.get_text()]
            page.open_folders()
            folders = window.userbrowse.pages["friend"]
            folders.sd_locked_toggle.set_active(True)
            folders._sd_open_folder("Music\\Mixed")  # pylint: disable=protected-access
            results += [folders.sd_locked_toggle.get_tooltip_text(), folders.active_folder_path,
                        sorted(folders.file_list_view.iterators)]
            folders.sd_locked_toggle.set_active(False)
            results.append(sorted(folders.file_list_view.iterators))
            # On, and their new list has nothing locked: it turns itself off and shows all of it
            folders.sd_locked_toggle.set_active(True)
            core.userbrowse.users["friend"].private_folders = {}
            folders._sd_index = None  # pylint: disable=protected-access
            folders.rebuild_model()
            folders._sd_open_folder("Music\\Mixed")  # pylint: disable=protected-access
            results += [folders.sd_locked_toggle.get_active(), sorted(folders.file_list_view.iterators)]
            page.show_music("albums")
            share([])
            results += [page.locked_chip.get_visible(), page.locked_chip.get_active(), get_shown()]
            core.userbrowse.remove_user("friend")
            del page.libraries["friend"], page.comparisons["friend"]
            return results

        def find_users_like_you():
            """The row under the list opens them; with nobody followed, the big button takes its place"""

            page = window.sd_users.following_page
            results = [page.similar_row.get_mapped()]
            page._update_empty([], [], "")  # pylint: disable=protected-access
            results.append(page.similar_row.get_visible())
            page.refresh_list()
            results.append(page.similar_row.get_visible())
            page.similar_row.get_first_child().emit("clicked")
            results.append(window.sd_users.view_id)
            window.sd_users.leave_subpage()
            results.append(window.sd_users.view_id)
            return results

        def see_who_in_the_header():
            """With no room for who they are, it's all in the header of the card, that is kept up to date as well"""

            page = window.sd_users.following_page
            return [page.person_block.sd_only_header, page.person_views.profile_holder.get_mapped(),
                    page.person_block.head.name_label.get_text(), window.sd_users.person_profile.is_on_screen()]

        def answer_automatic_message():
            search("")
            events.emit("message-user", MessageUser(
                username="taker", message="done!", message_id=2, timestamp=2, is_new_message=True), queued_message=True)
            sidebar.refresh()

        def answer():
            config.sections["server"]["login"] = core.users.login_username = "me"
            events.emit("message-user", MessageUser(username="other", message="hello!", is_new_message=True))
            sidebar.refresh()

        def get_columns(page, list_card):
            """Whether the list of the page, the chosen person and ← show"""
            return [list_card.get_mapped(), page.person_column.get_mapped(), sidebar.narrow.back_button.get_mapped()]

        def go_and_come_back():
            """The program's ← returns to who you were looking at, not to the list"""
            window.change_main_page(window.search_page)
            window.sd_chrome.go_back()

        def show_three_columns():
            window.widget.set_default_size(round(1800 * get_ui_scale()), 720)
            choose("discover")
            window.sd_users.discover_page.record_songs.widget.set_visible(True)
            # As with someone's records in it
            columns = window.sd_users.discover_page.album_columns
            columns.set_has_songs(True)
            columns.set_has_songs = lambda _has_songs: None
            window.sd_users.discover_page.person_column.set_size_request(440, -1)

        def get_line_place():
            """Where the line between the albums and the songs starts and how far from the edge it ends"""

            columns = window.sd_users.discover_page.album_columns
            _success, bounds = columns.line.compute_bounds(columns)
            return [round(bounds.get_y()), round(columns.get_height() - bounds.get_y() - bounds.get_height())]

        def make_narrower_elsewhere():
            window.change_main_page(window.search_page)
            window.widget.set_default_size(round(1024 * get_ui_scale()), 720)

        def log_in():
            address = slskmessages.Address("127.0.0.1", 2234)
            events.emit("server-login", slskmessages.Login(
                username="socialtest", password="", major_version=0, minor_version=0, success=True,
                local_address=address, server_address=address))

        def show_someone():
            """Their profile, asked for while you weren't connected"""
            window.sd_users.show_user("someone")

        def go_offline():
            """The server says they're offline, with 0 files, while you're in the note without having typed"""
            window.sd_users.person_profile.on_edit_note()
            events.emit("user-stats", slskmessages.GetUserStats(
                username="someone", stats=slskmessages.UserStats(username="someone")))
            events.emit("user-status", slskmessages.GetUserStatus(username="someone", status=0))
            window.sd_users.person_profile.refresh()

        def get_offline_profile():
            """Whether it was built again as offline, and whether those 0 files count as an answer"""
            return ["someone" in window.sd_users.person_profile._asked_offline,
                    "someone" in window.sd_users.stats_received]

        def reply():
            entry = window.privatechat.message_entry
            entry.reply_to("someone", "Do you have it?")
            entry.widget.set_text("yes, música")
            entry.on_send_message()

        title_slides = []

        def click_titles():
            """From Conversations to Rooms and back: whether the grey of the title of the page you get to slides,
            and the icon of its button moves."""

            for view, other in (("chats", "rooms"), ("rooms", "chats")):
                sidebar.chat_views[view].buttons[other].emit("clicked")
                button = sidebar.new_room_button if other == "rooms" else sidebar.new_message_button
                title_slides.append([sidebar.get_view(), sidebar.chat_views[other].widget.is_sliding(),
                                     sidebar.chat_views[other].buttons[other].get_active(),
                                     button.get_child().is_moving()])

        def list_rooms():
            choose("rooms")
            events.emit("room-list", slskmessages.RoomList(rooms=[
                slskmessages.RoomStats("Jazz", 100), slskmessages.RoomStats("jazz fusion", 20)]))

        def press_return(text):
            search(text)
            sidebar.search_entry.emit("activate")

        entered_rooms = []

        def fill_room():
            """Only the ones from France show; then one of the others leaves"""
            events.emit("join-room", slskmessages.JoinRoom("Jazz", users=[
                slskmessages.UserStats(username=username, status=2, country_code=country_code)
                for username, country_code in (("anna", "ES"), ("pol", "ES"), ("laia", "FR"))]))
            row = sidebar._directory_rows.get("Jazz")
            entered_rooms.append(row.sd_line_label.get_text() if row is not None else None)
            window.chatrooms.pages["Jazz"].sd_set_filter("FR")
            events.emit("user-left-room", slskmessages.UserLeftRoom("Jazz", "anna"))

        def get_room_people():
            page = window.chatrooms.pages["Jazz"]
            return [sorted(page.users_list_view.iterators), sorted(page.sd_hidden_rows), *entered_rooms]

        def get_room_flags():
            """Each one's flag, and the list sorted by country: by its name, with the unknown ones at the end"""

            page = window.chatrooms.pages["Jazz"]
            people = page.users_list_view
            events.emit("user-joined-room", slskmessages.UserJoinedRoom("Jazz", "nowhere", slskmessages.UserStats(
                username="nowhere", status=2, country_code="")))
            page.sd_set_filter(None)
            columns = {column.id: column for column in people.widget.get_columns()}
            flags = {name: people.get_row_value(iterator, "country") for name, iterator in people.iterators.items()}
            people.model.set_sort_column_id(columns["country"].get_sort_column_id(), Gtk.SortType.ASCENDING)
            user_column = people._column_ids["user"]
            order = [row[user_column] for row in people.model]
            people.on_reset_sort_column()
            events.emit("user-left-room", slskmessages.UserLeftRoom("Jazz", "nowhere"))
            page.sd_set_filter("FR")
            return [columns["country"].get_visible(), "country_code" in columns, flags, order]

        def get_room_choice():
            """You see only one country, its last person leaves and you choose everyone: that country goes from the
            list, but not while GTK is still saying what you chose.
            It went on with the old list and the program closed"""

            page = window.chatrooms.pages["Jazz"]
            dropdown = page.sd_filter_dropdown
            is_tinted = dropdown.has_css_class("sd-on")
            model = dropdown.get_model()
            choices = list(page.sd_filter_keys)
            dropdown.set_selected(0)
            is_same_list = dropdown.get_model() is model
            is_plain = not dropdown.has_css_class("sd-on")
            page.sd_set_filter("FR")
            return ["DE" in choices, is_same_list, is_tinted, is_plain]

        def change_ban(is_banned):
            for username in ("other", "laia"):
                (core.network_filter.ban_user if is_banned else core.network_filter.unban_user)(username)

        def get_ban_marks():
            """A banned user in the list of users, in a room, where the ⊘ takes the place of the status, in their menu,
            which offers to remove the ban, and in Uploads"""

            from pynicotine.gtkgui.widgets.popupmenu import UserPopupMenu
            menu = UserPopupMenu(window.application, username="other", tab_name="transfers")
            menu.update_model()
            menu.toggle_user_items()
            menu_label = menu.items["Ban…"].get_attribute_value("label").get_string()

            row = next(row for (_kind, name), (row, _label) in sidebar._rows.items() if name == "other")
            people = window.chatrooms.pages["Jazz"].users_list_view
            iterator = people.iterators["laia"]
            return [row.sd_preview_label.get_text() == "Banned by you", row.sd_avatar.is_banned,
                    row.sd_avatar.ban_icon.get_visible(), row.sd_name_label.has_css_class("sd-banned-name"),
                    people.get_row_value(iterator, "status") == "sd-prohibited-small-symbolic",
                    not people.get_row_value(iterator, "is_unignored_data"),
                    menu_label == "Remove ban",
                    window.uploads.get_username_text("other").endswith("Banned by you")]

        def follow():
            """Someone you haven't written to and someone you have; then the link of your profile"""
            search("")
            core.buddies.add_buddy("friend")
            core.buddies.add_buddy("other")
            window.sd_users.show_following()

        def get_following():
            """Who's in the list, in order, and who is open"""

            page = window.sd_users.following_page
            row, usernames = page.people_list.get_row_at_index(0), []

            while row is not None:
                usernames.append(row.sd_username)
                row = page.people_list.get_row_at_index(row.get_index() + 1)

            return [sidebar.get_view(), usernames, page.selected_username]

        def follow_who_is_open():
            """In the list only while you follow them; on the right all the time"""

            from pynicotine.gtkgui import sdusers  # pylint: disable=import-outside-toplevel

            page = window.sd_users.following_page
            results = [page.people_list.get_selected_row() is None]

            for change in (sdusers.follow, sdusers.unfollow):
                change("stranger")
                page.refresh_list()
                row = page.people_list.get_selected_row()
                results.append((sorted(page._rows),  # pylint: disable=protected-access
                                row.sd_username if row is not None else None, page.selected_username))

            return results

        def get_list():
            """The view, whom you've written with, and the conversation open"""
            current = sidebar.get_current_key()
            return [sidebar.get_view(), [row.sd_key[1] for row in get_rows() if row.sd_key[0] == "user"],
                    current[1] if current is not None else None]

        def get_unanswered():
            """Whose rows show, and which of them have the mark; the chips to choose only those"""

            chips = sidebar.users_card.view_chips
            rows = [row for row in get_rows() if row.sd_key[0] == "user"]
            return [[row.sd_key[1] for row in rows], [row.sd_key[1] for row in rows if row.sd_reply_icon.get_visible()],
                    chips.widget.get_visible(), chips.current]

        def get_rows():
            row = sidebar.private_list.get_row_at_index(0)

            while row is not None:
                if hasattr(row, "sd_key"):
                    yield row

                row = sidebar.private_list.get_row_at_index(row.get_index() + 1)

        def get_news_places():
            """Every place on screen with the number of the message you haven't read"""

            labels = {"tab": window.sd_chrome.group_badges["social"], "section": sidebar.view_buttons["chat"].sd_count}

            for card in (sidebar.users_card, sidebar.rooms_card):
                if card.widget.get_mapped():
                    labels["view"] = card.views._counts["chats"]

            labels.update((name or kind, label) for (kind, name), (_row, label) in sidebar._rows.items())
            return [place for place, label in labels.items() if label.get_mapped()]

        # What these steps leave, instead of what's on screen
        outcomes = {
            "news-from-another-section": get_news_places,
            "news-from-rooms": get_news_places,
            "news-in-sight": get_news_places,
            "news-filtered-out": get_news_places,
            "news-back-in-sight": get_news_places,
            "who-in-the-header": see_who_in_the_header,
            "only-lossless": keep_only_lossless,
            "only-locked": keep_only_locked,
            "users-like-you": find_users_like_you,
            "kept-folders": go_through_kept_folders,
            "title-slides": lambda: title_slides,
            "unanswered": get_unanswered,
            "only-unanswered": get_unanswered,
            "no-reply-needed": get_unanswered,
            "needs-it-again": get_unanswered,
            "answered": get_unanswered,
            "show-someone": lambda: None,
            "list-rooms": lambda: None,
            "log-in": lambda: "someone" in window.sd_users.person_profile._asked_at,
            "offline-in-the-note": get_offline_profile,
            "reply": lambda: sidebar._get_last_message(window.privatechat.pages["someone"])[1],
            "find-without-accents": lambda: (sidebar._search_messages(), [name for name, _value in sidebar._found])[1],
            "return-part-of-a-name": lambda: [sorted(core.chatrooms.joined_rooms),
                                              sidebar.directory_list.get_selected_row().sd_room[0]],
            "return-another-case": lambda: sorted(core.chatrooms.joined_rooms),
            "hidden-people": get_room_people,
            "room-flags": get_room_flags,
            "room-choice": get_room_choice,
            "ban": get_ban_marks,
            "no-ban": get_ban_marks,
            "following": get_following,
            "pick-in-following": get_following,
            "someone-new": get_following,
            "follow-who-is-open": follow_who_is_open,
            "someone-you-follow": get_following,
            "from-a-download": get_opened_download,
            "back-to-who-you-follow": get_following,
            "folders-of-a-record": lambda: opened_folders,
            "requested-lists": lambda: requested_lists,
            "download-button": see_what_the_button_downloads,
            "back-from-folders": lambda: window.sd_users.following_page.music_view,
            "conversations": get_list,
            "search-in-both": lambda: sorted(get_list()[1]),
            "leave-the-search": lambda: [*get_list(), sidebar.search_entry.get_text()],
            "automatic-messages": get_list,
            "find-automatic-messages": lambda: sorted(get_list()[1]),
            "answer-to-an-automatic-message": get_list,
            "hidden-people-offline": get_room_people
        }

        # (name, what to do); what it leaves on screen is written after a moment
        steps = [
            ("start", lambda: (core.privatechat.show_user("someone"),
                               window.change_main_page(window.private_page))),
            ("row-menu", lambda: None),
            ("discover", lambda: choose("discover")),
            ("discover-again", lambda: choose("discover")),
            # Choosing someone, and ← to go back to the list
            ("discover-person", sidebar.narrow.show_detail),
            ("back-to-discover-person", go_and_come_back),
            ("discover-list", lambda: sidebar.narrow.back_button.emit("clicked")),
            # From the chat, Users opens where you left it; from there, a click goes to the ones you follow
            ("chat-from-discover", lambda: choose("chat")),
            ("users-where-you-left", lambda: choose("users")),
            ("users-to-following", lambda: choose("users")),
            ("rooms", lambda: choose("rooms")),
            ("rooms-search", lambda: search("jazz")),
            ("back-to-chat", lambda: choose("chats")),
            ("person", lambda: window.userbrowse.sd_open_person("other")),
            ("folders", lambda: window.userbrowse.sd_open_person("other", "folders")),
            # The conversation isn't on screen: a message is new until you go to it
            ("message-while-hidden", receive_message),
            ("news-from-another-section", lambda: window.change_main_page(window.downloads_page)),
            ("news-from-rooms", lambda: (window.change_main_page(window.private_page), choose("rooms"))),
            ("news-in-sight", lambda: choose("chats")),
            ("news-filtered-out", lambda: search("nobody")),
            ("news-back-in-sight", lambda: search("")),
            ("message-read", lambda: core.privatechat.show_user("other")),
            ("unanswered", lambda: None),
            ("only-unanswered", lambda: sidebar.users_card.view_chips.chips["unanswered"].set_active(True)),
            ("no-reply-needed", lambda: sidebar.on_no_reply_action(None, GLib.Variant("s", "other"))),
            ("needs-it-again", need_reply_again),
            ("answered", answer),
            # Each part opens in the view where you left it
            ("rooms-from-chat", lambda: choose("rooms")),
            ("users-part", lambda: choose("users")),
            ("chat-part", lambda: choose("chat")),
            ("chats-from-rooms", lambda: choose("chats")),
            ("title-slides", click_titles),
            ("banned", window.sd_users.on_show_banned),
            ("banned-person", sidebar.narrow.show_detail),
            ("banned-list", lambda: sidebar.narrow.back_button.emit("clicked")),
            ("back-from-banned", lambda: choose("users")),
            # Discover with its three columns, then the window made narrower in another section
            ("three-columns", show_three_columns),
            ("narrower-elsewhere", make_narrower_elsewhere),
            ("discover-in-a-narrower-window", lambda: (window.change_main_page(window.private_page),
                                                       choose("discover"))),
            ("show-someone", show_someone),
            ("log-in", log_in),
            ("offline-in-the-note", go_offline),
            ("reply", lambda: (core.privatechat.show_user("someone"), reply())),
            ("find-without-accents", lambda: search("MUSICA")),
            ("list-rooms", list_rooms),
            ("return-part-of-a-name", lambda: press_return("fus")),
            ("return-another-case", lambda: press_return("jazz")),
            ("hidden-people", fill_room),
            ("room-flags", lambda: None),
            ("room-choice", lambda: window.chatrooms.pages["Jazz"].sd_set_filter("DE")),
            ("ban", lambda: (choose("chats"), change_ban(True))),
            ("no-ban", lambda: change_ban(False)),
            ("following", follow),
            ("pick-in-following", lambda: window.sd_users.following_page.people_list.select_row(
                window.sd_users.following_page._rows["friend"])),
            ("who-in-the-header", lambda: None),
            ("users-like-you", lambda: None),
            ("only-lossless", lambda: None),
            ("only-locked", lambda: None),
            ("kept-folders", lambda: None),
            ("someone-new", lambda: window.userbrowse.sd_open_person("stranger")),
            ("follow-who-is-open", lambda: None),
            ("someone-you-follow", lambda: window.userbrowse.sd_open_person("friend")),
            ("from-a-download", open_from_a_download),
            ("back-to-who-you-follow", lambda: window.userbrowse.sd_open_person("friend")),
            # Folders opens at the record you're looking at, in the same place as the albums
            ("folders-of-a-record", open_folders_of_a_record),
            ("download-button", lambda: None),
            ("back-from-folders", lambda: window.sd_users.following_page.music_buttons["albums"].emit("clicked")),
            ("requested-lists", count_requested_lists),
            ("conversations", lambda: choose("chats")),
            ("search-in-both", lambda: search("e")),
            ("leave-the-search", lambda: search("")),
            ("automatic-messages", send_automatic_messages),
            ("find-automatic-messages", lambda: search("ke")),
            ("answer-to-an-automatic-message", answer_automatic_message),
            ("hidden-people-offline", lambda: events.emit("server-disconnect", slskmessages.ServerDisconnect()))
        ]

        def record(name):

            if name in outcomes:
                results[name] = outcomes[name]()
                GLib.timeout_add(50, step)
                return False

            current = sidebar.get_current_key()
            results[name] = [
                [view_id for view_id, button in sidebar.view_buttons.items() if button.get_active()],
                sidebar.widget.get_mapped(), sidebar.narrow.back_button.get_mapped(),
                list(current) if current is not None else None, get_field_place()]

            if name == "row-menu":
                results[name] = get_row_menu(sidebar.private_list, lambda row: row.sd_key == ("user", "someone"))

            if name in {"discover-person", "back-to-discover-person", "discover-list"}:
                page = window.sd_users.discover_page
                results[name] = get_columns(page, page.people_card)

            if name in {"banned-person", "banned-list"}:
                page = window.sd_users.banned_page
                results[name] = get_columns(page, page.list_card.widget)

            if name in {"three-columns", "narrower-elsewhere", "discover-in-a-narrower-window"}:
                # Whether the songs show, and whether the window is as narrow as it was made
                results[name] = [window.sd_users.discover_page.album_columns.shows_both,
                                 window.widget.get_width() <= round(1024 * get_ui_scale())]

                if name == "three-columns":
                    results[name].append(get_line_place())

                GLib.timeout_add(50, step)
                return False

            # The smallest window that holds every step
            for index, orientation in enumerate((Gtk.Orientation.HORIZONTAL, Gtk.Orientation.VERTICAL)):
                minimum[index] = max(minimum[index], window.widget.measure(orientation, -1)[0])

            if name in {"message-while-hidden", "message-read"}:
                results[name] = len(window.privatechat.unread_pages)

            GLib.timeout_add(50, step)
            return False

        def step():

            if not steps:
                with open(output_path, "w", encoding="utf-8") as file_handle:
                    json.dump(results, file_handle)

                os._exit(0)  # pylint: disable=protected-access

            name, action = steps.pop(0)
            action()
            GLib.timeout_add(500, record, name)
            return False

        def begin():
            chats = window.privatechat
            results["on-start"] = chats.sd_get_place_state()
            results["unread-on-start"] = {
                name: chats.unread_counts[page.container] for name, page in chats.pages.items()
                if page.container in chats.unread_pages}
            results["requests-on-start"] = [name for name in chats.pages if core.privatechat.is_chat_request(name)]
            return step()

        GLib.timeout_add(2500, begin)

    mainwindow.MainWindow.__init__ = init

    from pynicotine import run  # pylint: disable=import-outside-toplevel
    run()


if __name__ == "__main__":
    main()
