# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starts Digsikah and takes away what can be put back (access, people of a group, public notes, saved filters, recent
searches and conversations), writing, as JSON, what the note says and what there is before, after and once undone. Run
by test_sd_undo.py; also useful by hand: python3 sd_undo_probe.py out.json music-folder [args]."""

import json
import os
import sys
import time


def main():

    output_path, music_path = sys.argv[1:3]
    sys.argv = ["souldigger"] + sys.argv[3:]

    import gi  # pylint: disable=import-outside-toplevel
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib  # pylint: disable=import-outside-toplevel
    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import mainwindow  # pylint: disable=import-outside-toplevel

    results = {}
    original_init = mainwindow.MainWindow.__init__

    def run_steps(window):

        # pylint: disable=import-outside-toplevel,protected-access
        from pynicotine.config import config
        from pynicotine.core import core
        from pynicotine.gtkgui.widgets.sdnote import Note
        from pynicotine.sddb import PathMode

        shares, searches, chat = window.myshares, window.search, window.sd_chrome.chat_sidebar
        database = core.souldigger.db

        def take_away(name, get_state, action):
            """What there is, and what the note says, before, after and with Undo"""

            states = [get_state()]
            Note.current.label.set_label("")
            Note.current.button.set_label("")
            action()
            yield 300
            states.append(get_state())
            note = [Note.current.label.get_label(), Note.current.button.get_label()]
            Note.current.on_button()
            yield 300
            states.append(get_state())
            results[name] = [note, states]

        # Shared folders: access, groups and public notes
        locked_path = os.path.join(music_path, "Locked")
        ends_at = int(time.time()) + 5 * 24 * 60 * 60
        window.change_main_page(window.myshares_ui.page)
        database.set_path_mode(locked_path, PathMode.LOCKED, public_note="Rare")
        group_id = database.get_or_create_group("Friends")
        database.add_group_member(group_id, "someone")
        database.grant(locked_path, username="other", expires_at=ends_at)
        database.grant(locked_path, group_id=group_id)
        shares.show_item(locked_path)
        shares.refresh()
        yield 300

        def get_access():
            return sorted([grant["username"] or grant["group_name"], grant["expires_at"] == ends_at]
                          for grant in database.get_grants())

        def get_grant_id(username):
            return next(grant["id"] for grant in database.get_grants() if grant["username"] == username)

        yield from take_away("access", get_access, lambda: shares.on_remove_access(None, [get_grant_id("other")]))
        yield from take_away(
            "panel-access", get_access, lambda: shares.on_access_panel_remove(None, [get_grant_id("other")]))
        yield from take_away("group-access", get_access, lambda: shares.groups_list.on_revoke(get_grant_id(None)))
        yield from take_away("member", lambda: database.get_group_members(group_id),
                             lambda: shares.groups_list.on_remove_member(group_id, "someone"))
        yield from take_away("public-note", lambda: database.get_public_note(locked_path),
                             lambda: shares.on_note_saved(None, locked_path, None))
        yield from take_away("changed-note", lambda: database.get_public_note(locked_path),
                             lambda: shares.on_note_saved(None, locked_path, "Common"))

        # The panel that opens from the bar is filled again while the note hangs from it
        shares.details_holder.sd_hide_until_it_fits()
        yield 300
        shares.show_item(locked_path)
        shares.show_access_panel()
        yield 300
        yield from take_away(
            "popover-access", get_access, lambda: shares.on_access_panel_remove(None, [get_grant_id("other")]))
        results["popover-stays"] = shares.access_popover.get_mapped()
        shares.access_popover.popdown()
        shares.details_holder.sd_hidden_by_width = False
        shares.details_holder.set_visible(True)
        shares.on_pane_fits_changed(False)

        # A request for several things: with everything switched off there's nothing to give
        paths = [os.path.join(locked_path, name) for name in ("one", "two")]
        request_id = database.add_access_request("asker", paths)
        shares.refresh_requests()
        shares.show_access(("request", request_id))
        yield 300
        switches = list(shares.request_item_switches.values())
        results["give"] = [[len(switches), shares.give_button.get_sensitive()]]

        for num_on, is_on in ((1, False), (0, False), (1, True)):
            switches[0 if num_on else 1].set_active(is_on)
            results["give"].append([sum(switch.get_active() for switch in switches),
                                    shares.give_button.get_sensitive(), shares.duration_button.get_sensitive(),
                                    shares.give_button.get_tooltip_text()])

        # Search: saved filters and recent searches
        window.change_main_page(window.search_page)
        config.sections["searches"]["enable_history"] = True
        config.sections["searches"]["history"] = ["first", "second"]
        core.search.do_search("third", "global")
        yield 500
        page = next(iter(searches.pages.values()))
        searches.set_quick_filters([{"filterbr": "320"}, {"filtersize": ">5m"}, {"filterlength": ">2:00"}])
        yield 300

        def get_filters():
            return [[next(iter(values.values())) for values in config.sections["searches"]["sd_quick_filters"]],
                    len(page.sd_quick_chips)]

        def count_popovers(widget):

            child, num_popovers = widget.get_first_child(), 0

            while child is not None:
                num_popovers += isinstance(child, Gtk.PopoverMenu)
                child = child.get_next_sibling()

            return num_popovers

        chip, values = page.sd_quick_chips[1]
        results["filter-menu"] = [bool(chip.sd_popup_menu(4, 4)), len(page.sd_quick_chips), count_popovers(chip)]
        yield from take_away("filter", get_filters, lambda: page.on_remove_quick_filter(values))

        window.application.on_preferences()
        yield 500
        settings = window.application.sd_settings

        texts = {row: row.subtitle_label.get_label() for row in (
            settings.quick_filters_row, settings.clear_history_row)}

        def get_row_text(row):
            return row.subtitle_label.get_label() == texts[row]

        yield from take_away("all-filters", lambda: get_filters() + [get_row_text(settings.quick_filters_row)],
                             settings.on_clear_quick_filters)
        yield from take_away(
            "history", lambda: [config.sections["searches"]["history"], get_row_text(settings.clear_history_row)],
            settings.on_clear_history)
        settings.close()

        # A conversation: its place, its pin and what you hadn't sent
        window.change_main_page(window.private_page)

        for username in ("anna", "berta", "carles"):
            core.privatechat.show_user(username, switch_page=False)

        config.sections["souldigger"]["pinned_chats"][:] = ["carles", "berta"]
        window.privatechat.message_entry.unsent_messages["berta"] = "Half a message"
        yield 300

        def get_conversations():
            return [config.sections["privatechat"]["users"][:], config.sections["souldigger"]["pinned_chats"][:],
                    "berta" in window.privatechat.pages,
                    window.privatechat.message_entry.unsent_messages.get("berta")]

        yield from take_away("conversation", get_conversations,
                             lambda: chat.on_close_chat_action(None, GLib.Variant("s", "berta")))

    def init(self, *args, **kwargs):

        original_init(self, *args, **kwargs)
        steps = run_steps(self)

        def step():
            try:
                GLib.timeout_add(next(steps), step)
                return False

            except StopIteration:
                pass

            except Exception as error:  # pylint: disable=broad-except
                results["error"] = repr(error)

            with open(output_path, "w", encoding="utf-8") as file_handle:
                json.dump(results, file_handle)

            os._exit(0)  # pylint: disable=protected-access

        GLib.timeout_add(2500, step)

    mainwindow.MainWindow.__init__ = init

    from pynicotine import run  # pylint: disable=import-outside-toplevel
    run()


if __name__ == "__main__":
    main()
