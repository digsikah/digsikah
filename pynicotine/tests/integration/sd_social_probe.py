# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starts Digsikah and goes through the views of Social (Users, Discover, Rooms), writing, as JSON,
what each one shows. Run by test_sd_social.py; also useful by hand: python3 sd_social_probe.py out.json [args]."""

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
        from pynicotine.gtkgui.widgets.theme import get_ui_scale  # pylint: disable=import-outside-toplevel

        window = self
        sidebar = window.sd_chrome.chat_sidebar

        def choose(view_id):
            sidebar.view_buttons[view_id].emit("clicked")

        def search(text):
            sidebar.search_entry.set_text(text)

        def get_field_place():
            """The list that has the field on top, and what the field says; None when it isn't on screen"""

            entry = sidebar.search_entry
            cards = {"users": sidebar.users_card, "rooms": sidebar.rooms_card,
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

        def get_columns(page, list_card):
            """Whether the list of the page, the chosen person and ← show"""
            return [list_card.get_mapped(), page.person_column.get_mapped(), sidebar.narrow.back_button.get_mapped()]

        def show_three_columns():
            window.widget.set_default_size(round(1800 * get_ui_scale()), 720)
            choose("discover")
            window.sd_users.discover_page.record_songs.widget.set_visible(True)
            # As with someone's records in it
            window.sd_users.discover_page.person_main.set_size_request(440, -1)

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
            choose("users")
            core.privatechat.show_user("someone")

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

        def list_rooms():
            choose("rooms")
            events.emit("room-list", slskmessages.RoomList(rooms=[
                slskmessages.RoomStats("Jazz", 100), slskmessages.RoomStats("jazz fusion", 20)]))

        def press_return(text):
            search(text)
            sidebar.search_entry.emit("activate")

        def fill_room():
            """Only the ones from France show; then one of the others leaves"""
            events.emit("join-room", slskmessages.JoinRoom("Jazz", users=[
                slskmessages.UserStats(username=username, status=2, country_code=country_code)
                for username, country_code in (("anna", "ES"), ("pol", "ES"), ("laia", "FR"))]))
            window.chatrooms.pages["Jazz"].sd_set_filter("FR")
            events.emit("user-left-room", slskmessages.UserLeftRoom("Jazz", "anna"))

        def get_room_people():
            page = window.chatrooms.pages["Jazz"]
            return [sorted(page.users_list_view.iterators), sorted(page.sd_hidden_rows)]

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
            core.privatechat.show_user("someone")
            sidebar.show_users("following")

        def get_list():
            """The list chosen, who's in it, and whether the box beside it asks you to pick someone"""
            return [sidebar.users_card.current_view,
                    [row.sd_key[1] for row in get_rows() if row.sd_key[0] == "user"], sidebar.is_picking]

        def get_rows():
            row = sidebar.private_list.get_row_at_index(0)

            while row is not None:
                if hasattr(row, "sd_key"):
                    yield row

                row = sidebar.private_list.get_row_at_index(row.get_index() + 1)

        def get_name_link():
            """With the card hidden or beside the chat: whether the name in the header is a link, and ··· › Profile"""

            page = window.privatechat.pages["other"]
            menu = page.popup_menu_user_tab
            menu.update_model()
            menu.toggle_user_items()

            return [page.sd_head.widget.sd_name_button.get_visible(), menu.actions["Profile"].get_enabled()]

        def click_name():
            """From the chat, also in a window where the card took its place"""

            page = window.privatechat.pages["other"]
            page.sd_set_person_full(False)

            if page.sd_head.widget.sd_name_button.get_visible():
                page.sd_head.widget.sd_name_button.emit("clicked")

        # What these steps leave, instead of what's on screen
        outcomes = {
            "show-someone": lambda: None,
            "list-rooms": lambda: None,
            "name-link": get_name_link,
            "log-in": lambda: "someone" in window.sd_users.person_profile._asked_at,
            "offline-in-the-note": get_offline_profile,
            "reply": lambda: sidebar._get_last_message(window.privatechat.pages["someone"])[1],
            "find-without-accents": lambda: (sidebar._search_messages(), [name for name, _value in sidebar._found])[1],
            "return-part-of-a-name": lambda: [sorted(core.chatrooms.joined_rooms),
                                              sidebar.directory_list.get_selected_row().sd_room[0]],
            "return-another-case": lambda: sorted(core.chatrooms.joined_rooms),
            "hidden-people": get_room_people,
            "ban": get_ban_marks,
            "no-ban": get_ban_marks,
            "following": get_list,
            "pick-in-following": get_list,
            "conversations": get_list,
            "someone-new": get_list,
            "someone-you-follow": get_list,
            "search-in-both": lambda: sorted(get_list()[1]),
            "leave-the-search": lambda: [*get_list(), sidebar.search_entry.get_text()],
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
            ("discover-list", lambda: sidebar.narrow.back_button.emit("clicked")),
            ("rooms", lambda: choose("rooms")),
            ("rooms-search", lambda: search("jazz")),
            ("back-to-chat", lambda: choose("users")),
            ("person", lambda: window.userbrowse.sd_open_person("other")),
            ("name-link", lambda: None),
            ("name-clicked", click_name),
            ("card-at-full-width", lambda: window.userbrowse.sd_open_person("other", is_full=True)),
            # The chat is hidden: a message is new until you go back to it
            ("message-while-hidden", receive_message),
            ("chat-again", lambda: window.privatechat.pages["other"].sd_person_pane.on_leave_full()),
            ("rooms-from-person", lambda: choose("rooms")),
            ("back-to-person", lambda: choose("users")),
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
            ("reply", reply),
            ("find-without-accents", lambda: search("MUSICA")),
            ("list-rooms", list_rooms),
            ("return-part-of-a-name", lambda: press_return("fus")),
            ("return-another-case", lambda: press_return("jazz")),
            ("hidden-people", fill_room),
            ("ban", lambda: change_ban(True)),
            ("no-ban", lambda: change_ban(False)),
            ("following", follow),
            ("pick-in-following", lambda: sidebar.private_list.emit(
                "row-activated", sidebar._rows["user", "friend"][0])),
            ("conversations", lambda: sidebar.users_card.views["chats"].emit("clicked")),
            ("someone-new", lambda: window.userbrowse.sd_open_person("stranger")),
            ("someone-you-follow", lambda: window.userbrowse.sd_open_person("friend")),
            ("search-in-both", lambda: search("e")),
            ("leave-the-search", lambda: sidebar.users_card.views["chats"].emit("clicked")),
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

            if name in {"discover-person", "discover-list"}:
                page = window.sd_users.discover_page
                results[name] = get_columns(page, page.people_card)

            if name in {"banned-person", "banned-list"}:
                page = window.sd_users.banned_page
                results[name] = get_columns(page, page.list_card.widget)

            if name in {"three-columns", "narrower-elsewhere", "discover-in-a-narrower-window"}:
                # Whether the songs show, and whether the window is as narrow as it was made
                results[name] = [window.sd_users.discover_page.beside_holder.get_visible(),
                                 window.widget.get_width() <= round(1024 * get_ui_scale())]
                GLib.timeout_add(50, step)
                return False

            # The smallest window that holds every step
            for index, orientation in enumerate((Gtk.Orientation.HORIZONTAL, Gtk.Orientation.VERTICAL)):
                minimum[index] = max(minimum[index], window.widget.measure(orientation, -1)[0])

            if name in {"name-clicked", "card-at-full-width", "message-while-hidden", "chat-again"}:
                results[name] = [window.privatechat.pages["other"].sd_is_person_full,
                                 len(window.privatechat.unread_pages)]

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

        GLib.timeout_add(2500, step)

    mainwindow.MainWindow.__init__ = init

    from pynicotine import run  # pylint: disable=import-outside-toplevel
    run()


if __name__ == "__main__":
    main()
