# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starts Digsikah, visits every section, floating menu, page of Settings and Help, step of the guided tour and dialog,
and writes, as JSON, what breaks the Windows guidelines in each one (sd_guidelines_audit). Run by
test_sd_guidelines.py; also useful by hand: python3 -m pynicotine.tests.integration.sd_guidelines_probe out.json
With SD_AUDIT=optical it measures what is seen instead (sd_optical_audit), for test_sd_optical.py"""

import json
import os
import sys
import time


def main():

    output_path = sys.argv[1]
    sys.argv = ["souldigger"] + sys.argv[2:]

    import gi  # pylint: disable=import-outside-toplevel
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib  # pylint: disable=import-outside-toplevel
    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
    from pynicotine import sdaudio  # pylint: disable=import-outside-toplevel
    from pynicotine import sdautostart  # pylint: disable=import-outside-toplevel
    from pynicotine.config import config  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import mainwindow  # pylint: disable=import-outside-toplevel

    if os.environ.get("SD_AUDIT") == "optical":
        from pynicotine.tests.integration.sd_optical_audit import audit  # pylint: disable=import-outside-toplevel
    else:
        from pynicotine.tests.integration.sd_guidelines_audit import audit  # pylint: disable=import-outside-toplevel

    from pynicotine.tests.integration.sd_guidelines_audit import is_surface  # pylint: disable=import-outside-toplevel

    results = {}
    shown_dialogs = []
    dialog_heights = {}

    def get_natural_height(dialog, width):
        return dialog.widget.get_child().measure(Gtk.Orientation.VERTICAL, width)[1]

    def get_open_popovers(widget):
        child = widget.get_first_child()

        while child is not None:
            if is_surface(child) and child.get_mapped():
                yield child

            yield from get_open_popovers(child)
            child = child.get_next_sibling()

    def show_numbers():
        """The numbers with a fill of their own only appear when something waits: they are measured too."""

        # pylint: disable=import-outside-toplevel
        from pynicotine.tests.integration.sd_guidelines_audit import walk
        from pynicotine.tests.integration.sd_optical_audit import BADGE_CLASSES

        for window in Gtk.Window.list_toplevels():
            for label in walk(window):
                if isinstance(label, Gtk.Label) and not label.get_visible() and (
                        BADGE_CLASSES & set(label.get_css_classes())):
                    label.set_text("3")
                    label.set_visible(True)

    def measure():
        problems = []

        for window in Gtk.Window.list_toplevels():
            if window.get_visible():
                problems += audit(window)

                for popover in get_open_popovers(window):
                    problems += audit(popover)

        for dialog, (width, height) in dialog_heights.items():
            # On Windows a dialog keeps the size it opened with: what is added later leaves the end of its text cut
            last_height = get_natural_height(dialog, width)

            if last_height > height:
                problems.append(["dialog-grows", f"{height} px when it opened, {last_height} px now"])

        return problems

    def get_places(window):
        application = window.application
        chrome = window.sd_chrome

        def get_album_page():
            return window.sd_users.own_profile.collection_page.album_page

        def show_own_profile(page_id):

            # pylint: disable=import-outside-toplevel
            from pynicotine.core import core
            from pynicotine.sdstats import FileTags

            database = core.souldigger.db

            if page_id == "album":
                # With one of its songs in the player, from here on
                collection_page = window.sd_users.own_profile.collection_page
                collection_page.get_playing = lambda: ("/m/1.flac", True)
                collection_page.show_album(collection_page.items["albums"][0])
                return

            if page_id == "artist":
                from pynicotine.sdmissing import MissingAlbum

                collection_page = window.sd_users.own_profile.collection_page
                collection_page.show_artist("King Tubby")
                collection_page.artist_page.more_albums._fill(  # pylint: disable=protected-access
                    [MissingAlbum("Dub from the Roots", "1974", 3)])
                return

            if page_id == "collection-found":
                # Its songs one under the other, and one of them in the player
                window.sd_users.own_profile.show("collection")
                window.sd_users.own_profile.collection_page.search_entry.set_text("Tubby")
                return

            if page_id == "artists":
                # With one that has an album, and one that only has a song
                collection_page = window.sd_users.own_profile.collection_page
                collection_page.kind_buttons["artists"].set_active(True)
                return

            if page_id == "pictures-review":
                # A picture that isn't right, and more pages than one
                from pynicotine.sdartistpicture import MARKED, UNSEEN, ArtistPicture, set_list

                collection_page = window.sd_users.own_profile.collection_page
                file_names = [ArtistPicture(item.name).file_name for item in collection_page.items["artists"]]
                set_list(UNSEEN, file_names)
                set_list(MARKED, file_names[:1])
                collection_page.on_review_pictures()
                set_list(UNSEEN, ())
                set_list(MARKED, ())
                return

            if page_id == "list":
                collection_page = window.sd_users.own_profile.collection_page
                lists = collection_page.lists.lists
                collection_page.go_to_kind("lists")
                list_id = lists.create("Dub at home", collection_page.items["songs"])
                collection_page.on_lists_changed()
                collection_page.show_album(lists.get_item(list_id))
                return

            if page_id == "collection":
                show_collection()
                window.sd_users.own_profile.collection_page.kind_buttons["albums"].set_active(True)

            if page_id == "profile":
                database.set_file_tags({"/m/1.flac": (FileTags(genre="Dub", artist="King Tubby", album="Roots"), 1)})

                for direction in ("up", "down"):
                    database.add_transfer(direction, "someone", "Music\\1.flac", "done", local_path="/m/1.flac",
                                          size=1000, finished_at=time.time())

            window.sd_users.show_own_profile(page_id)

        def show_large_map(country=None, is_artists=False):

            from pynicotine.core import core
            from pynicotine.sdfind import fold_text

            own_profile = window.sd_users.own_profile
            core.users.countries["someone"] = "ES"
            core.souldigger.db.set_artist_place(fold_text("Augustus Pablo"), "JM", None, ())
            show_collection()
            own_profile.show("stats", direction="up")
            own_profile.show_map()
            own_profile.map_page.return_to_view((is_artists, country))
            own_profile.refresh()

        def show_collection():

            # pylint: disable=import-outside-toplevel
            from pynicotine.sdcollectionitems import create_items
            from pynicotine.sdstats import FileTags

            file_paths = [f"/m/{number}.flac" for number in range(1, 5)]
            tags = {file_path: FileTags("Dub", "King Tubby", "Roots", None, 1976) for file_path in file_paths}
            tags["/m/5.flac"] = FileTags("Dub", "Augustus Pablo", None, None, 1976)
            items = create_items([("/m", file_paths[:2])], [*file_paths[2:], "/m/5.flac"], tags, {})
            window.sd_users.own_profile.get_collection = lambda *_args: {"items": items}

        def show_played():

            from pynicotine.core import core  # pylint: disable=import-outside-toplevel

            for number in range(12):
                core.souldigger.db.add_play("/m/1.flac", "King Tubby", "Roots", "Roots", int(time.time()) - number, 200)

            own = window.sd_users.own_profile
            own.show("collection")
            own.collection_page.fill()
            own.collection_page.show_kind("listened")

        def show_edit_profile():

            show_own_profile("edit")
            own = window.sd_users.own_profile
            own.editor.about.open()
            own.editor.on_add_rule()

        def show_dialog(create):
            close_dialogs()
            dialog = create()
            width = dialog.widget.get_default_size()[0]
            dialog.present()
            shown_dialogs.append(dialog)

            if dialog.widget.has_css_class("sd-dialog-reading"):
                # A long text that scrolls isn't measured until it's drawn
                return

            dialog_heights[dialog] = (width, get_natural_height(dialog, width))

        def close_dialogs():
            dialog_heights.clear()

            while shown_dialogs:
                shown_dialogs.pop().close()

        def show_access_with_people(kind):
            from pynicotine.core import core  # pylint: disable=import-outside-toplevel

            database = core.souldigger.db

            if not database.get_groups():
                database.grant("/music/Locked", username="someone")
                database.grant("/music/Locked", group_id=database.create_group("Friends"))
                database.add_access_request("someone", ["/music/Locked too"])
                window.myshares.refresh_access()
                window.myshares.refresh_requests()

            keys = {"person": "someone", "group": database.get_groups()[0]["id"],
                    "request": database.get_access_requests("pending")[0]["id"]}
            window.myshares.show_access((kind, keys[kind]) if kind in keys else None)

        def show_message():
            from pynicotine.gtkgui.widgets.dialogs import OptionDialog  # pylint: disable=import-outside-toplevel
            return OptionDialog(
                application=application, title="Clear the finished downloads?",
                message="They go out of the list. The files stay where they are on this computer, and in History you "
                        "can still see what you downloaded and from whom.",
                buttons=[("cancel", "Cancel"), ("ok", "Clear")])

        def create_download_dialog():
            from pynicotine.gtkgui.dialogs.download import Download  # pylint: disable=import-outside-toplevel
            dialog = Download(application)
            dialog.update_files([
                ("someone", f"@@a\\Music\\A very long name of a folder with the whole works\\{disc}\\{number}.flac",
                 30_000_000, None, True, "@@a\\Music\\A very long name of a folder with the whole works")
                for disc in ("CD1", "CD2") for number in range(1, 20)], partial_files=False)
            dialog.set_failed("someone", "@@a\\Music\\A very long name of a folder with the whole works\\CD1", True)
            return dialog

        def create_switch_source():
            from pynicotine.core import core  # pylint: disable=import-outside-toplevel
            from pynicotine.gtkgui.sdswitchsource import SwitchSourceDialog  # pylint: disable=import-outside-toplevel

            path = "@@a\\Music\\A very long name of a folder with the whole works\\1 - Song.flac"
            core.downloads.enqueue_download("someone", path, size=10, paused=True)
            dialog = SwitchSourceDialog(
                window.downloads, [item for item in core.downloads.transfers.values() if item.virtual_path == path])
            dialog.responses += [(f"someone else with a long name {number}", False, 1248, 5_000_000, [(path, 10, None)])
                                 for number in range(3)]
            dialog.refresh_rows()
            return dialog

        def create_file_properties():
            # pylint: disable=import-outside-toplevel
            from pynicotine.gtkgui.dialogs.fileproperties import FileProperties
            from pynicotine.slskmessages import FileAttributes

            dialog = FileProperties(application)
            dialog.update_properties({
                number: {
                    "user": "someone", "basename": f"{number} - A song.flac", "size": 30_000_000,
                    "virtual_folder_path": "Music\\A very long name of a folder with the whole works\\CD1",
                    "real_folder_path": "C:\\Users\\Me\\Music\\A very long name of a folder with the whole works",
                    "file_attributes": FileAttributes(length=300, sample_rate=44100, bit_depth=16),
                    "queue_position": 12, "speed": 900_000, "country_code": "ES"
                } for number in range(3)}, total_size=90_000_000, total_length=900)
            dialog.on_next()
            return dialog

        def show_three_buttons():
            # As wide as the longest, the three would need more than the widest dialog of Windows
            from pynicotine.gtkgui.widgets.dialogs import MessageDialog  # pylint: disable=import-outside-toplevel
            return MessageDialog(
                application=application, title=_("%s has this file locked") % "someone",
                message=_("Their program got your request and said no. We can't tell if they've seen it."),
                buttons=[("message", _("Write to them")), ("wish", _("Save as wish")), ("cancel", _("Close"))],
                button_icons={"wish": "sd-star-symbolic"})

        def show_notice():
            # Nothing to answer: only the × beside the title
            from pynicotine.gtkgui.widgets.dialogs import MessageDialog  # pylint: disable=import-outside-toplevel
            return MessageDialog(application=application, title=_("This folder isn't shared"), message=_(
                "Choose a folder inside your shared folders: others can only open what you share."))

        def show_entry(**options):
            # Where a name, a password or a message is asked for
            from pynicotine.gtkgui.widgets.dialogs import EntryDialog  # pylint: disable=import-outside-toplevel
            return EntryDialog(application=application, title=_("Rename Folder"),
                               message=_("Enter new folder name for '%s':") % "Music", callback=print, **options)

        def show_edit_wish():
            from pynicotine.gtkgui.sdwishdialog import WishDialog  # pylint: disable=import-outside-toplevel
            return WishDialog(window, artist="Someone", title="A very long name of a song (Original Mix)",
                              edit_query="someone a very long name")

        def show_picture_editor(is_empty=False):

            # pylint: disable=import-outside-toplevel
            from gi.repository import GdkPixbuf
            from pynicotine.gtkgui.sdpicturedialog import PictureDialog

            pixbuf = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 200, 100)
            dialog = PictureDialog(application, pixbuf, "", print)

            if is_empty:
                dialog.on_remove()

            return dialog

        def create_album_picker(is_read=True):

            # pylint: disable=import-outside-toplevel
            from pynicotine.gtkgui.sdalbumpicker import AlbumPicker
            from pynicotine.sdcollectionitems import CollectionItem

            profile = window.sd_users.own_profile
            title = "A very long name of an album with the whole works"
            albums = [CollectionItem((f"/none/{number}/1.flac",), f"/none/{number}", f"{title} {number}", "Someone",
                                     False, 2000, "Jazz", number, False, "someone", "") for number in range(30)]
            get_collection = profile.get_collection
            profile.get_collection = lambda _on_read: {"items": (albums, []), "artists": {}, "song_titles": {}} \
                if is_read else None
            dialog = AlbumPicker(application, profile, [f"/none/{number}" for number in range(5)], print)
            profile.get_collection = get_collection
            return dialog

        def create_clean_tags():

            # pylint: disable=import-outside-toplevel
            from pynicotine import sdtags
            from pynicotine.gtkgui.sdtagsdialog import CleanTagsDialog

            songs = []

            for number in range(30):
                title = f"A very long name of a song {number}, longer than its row (Original Mix)"
                junk = [sdtags.Junk(kind, "", (f"Ripped by www.somewhere.example {number}",), ())
                        for kind in sdtags.KINDS if kind != sdtags.NAMES]
                junk.append(sdtags.Junk(sdtags.NAMES, "", (f"{title} [www.somewhere.example]",), (title,)))
                songs.append(sdtags.SongTags(f"/m/{number}.mp3", title, "Someone", "An album", junk))

            dialog = CleanTagsDialog(application, songs, print)

            for row in dialog.rows:
                row.on_open()

            return dialog

        def create_spectrogram():

            # pylint: disable=import-outside-toplevel
            from pynicotine import sdspectrogram
            from pynicotine.gtkgui.sdspectrogramview import SpectrogramDialog

            def compute(_file_path, width, height):
                result = sdspectrogram.Spectrogram()  # as from the add-on, which isn't here
                result.width, result.height, result.pixels = width, height, bytes(width * height * 3)
                result.sample_rate, result.duration, result.bit_depth, result.format_name = 44100, 357.0, 16, "FLAC"
                return result

            sdspectrogram.compute = compute
            return SpectrogramDialog(
                application, "/m/04 - A very long name of a song, longer than its picture, with a whole orchestra, two "
                "choirs and every one of the guests of that night (Someone's Extended Remix).flac")

        def get_dialogs():
            # pylint: disable=import-outside-toplevel
            from pynicotine.gtkgui.dialogs.ban import BanDialog
            from pynicotine.gtkgui.sdcolordialog import ColorDialog
            from pynicotine.gtkgui.sddata import DeleteDataDialog
            from pynicotine.gtkgui.sddata import ReportErrorDialog
            from pynicotine.gtkgui.sdimportdialog import ImportDialog
            from pynicotine.gtkgui.sdlegaldialog import LicenseTextDialog
            from pynicotine.gtkgui.sdlegaldialog import ThirdPartyDialog
            from pynicotine.gtkgui.sdrenameview import NameFormatDialog
            from pynicotine.gtkgui.sdnews import WhatsNewDialog
            from pynicotine.gtkgui.sdsignin import SignInDialog
            from pynicotine.gtkgui.sdsignin import create_sign_out_dialog
            from pynicotine.gtkgui.sdwishdialog import WishDialog

            return (("message", show_message), ("three-buttons", show_three_buttons), ("notice", show_notice),
                    ("ban", lambda: BanDialog(application, "someone")),
                    ("delete-data", lambda: DeleteDataDialog(application)),
                    ("report", lambda: ReportErrorDialog(application)), ("import", lambda: ImportDialog(application)),
                    ("news", lambda: WhatsNewDialog(application)), ("wish", lambda: WishDialog(window)),
                    ("clean-tags", create_clean_tags), ("album-picker", create_album_picker),
                    ("album-picker-reading", lambda: create_album_picker(is_read=False)),
                    ("sign-out", lambda: create_sign_out_dialog(application)),
                    ("sign-in", lambda: SignInDialog(application)),
                    ("sign-in-error", lambda: SignInDialog(application, invalid_password=True)),
                    ("wish-edit", show_edit_wish),
                    ("picture", show_picture_editor), ("picture-empty", lambda: show_picture_editor(is_empty=True)),
                    ("entry", show_entry), ("entry-password", lambda: show_entry(visibility=False)),
                    ("entry-lines", lambda: show_entry(multiline=True)),
                    ("entry-list", lambda: show_entry(use_second_entry=True, droplist=["One", "Two"])),
                    ("download", create_download_dialog), ("properties", create_file_properties),
                    ("switch-source", create_switch_source),
                    ("spectrogram", create_spectrogram),
                    ("color", lambda: ColorDialog(application, "Color", "#2a9d8f", print)),
                    ("folder-name", lambda: NameFormatDialog(
                        application, "Name of the folder", True, "{artist}\\{year} - {album}", print)),
                    ("file-name", lambda: NameFormatDialog(
                        application, "Name of the file", False, "{track} - {title}", print)),
                    ("license", lambda: LicenseTextDialog(application)),
                    ("third-party", lambda: ThirdPartyDialog(application)))

        def add_activity():
            """A notice of each kind, and people whose uploads were denied."""

            from pynicotine.core import core  # pylint: disable=import-outside-toplevel

            path = "/music/A very long name of a folder with the whole works"

            for kind, data in (
                    ("disk", {"path": path, "is_full": True}), ("pm", {"user": "someone", "count": 3}),
                    ("music", {"artist": "King Tubby", "title": "Roots"}),
                    ("done", {"path": path, "num_songs": 12, "is_album": True, "title": "King Tubby — Roots"}),
                    ("done", {"path": path + "2", "num_songs": 1, "is_album": False, "title": "King Tubby — Dub"}),
                    ("access_granted", {"user": "someone", "folder": "Locked", "path": path}),
                    ("wish", {"query": "king tubby", "label": "King Tubby — Roots", "users": 3}),
                    ("leech", {"user": "someone", "files": 0}), ("leech", {"user": "someone_else", "files": 12})):
                core.activity.add(kind, **data)

        def show_room():

            # pylint: disable=import-outside-toplevel
            from pynicotine.core import core
            from pynicotine.events import events
            from pynicotine.slskmessages import JoinRoom, UserStats, UserStatus

            window.change_main_page(window.chatrooms_page)
            core.chatrooms.show_room("Room")
            login_status = core.users.login_status
            core.users.login_status = UserStatus.ONLINE
            events.emit("join-room", JoinRoom(room_name="Room", users=[
                UserStats(username=f"user{number}", status=UserStatus.ONLINE, num_files=1000,
                          country_code="US" if number % 3 else "ES") for number in range(12)]))
            core.users.login_status = login_status

        def show_followed():
            """Someone you follow, with new folders: the time and the number stand beside the name."""

            # pylint: disable=import-outside-toplevel
            from pynicotine.core import core
            from pynicotine.gtkgui import sdusers

            sdusers.follow("someone")
            core.users.souldigger_users.add("someone")  # with our logo beside the name
            database = sdusers.get_database()

            for day, folders in ((2, {"music\\Old": 5}), (0, {"music\\Old": 5, "music\\New": 9})):
                database.record_followed_folders("someone", folders, now=int(time.time()) - day * 86400)

            window.change_main_page(window.userbrowse_page)

        def show_search_filters():

            from pynicotine.core import core  # pylint: disable=import-outside-toplevel

            window.change_main_page(window.search_page)
            core.search.do_search("a song", "global")
            window.search.sd_filters_tab.filter_file_type_combobox.set_text("flac")  # With the number of filters
            window.search.sd_filters_button.set_active(True)

        yield from (
            ("downloads", lambda: window.change_main_page(window.downloads_page)),
            ("downloads-notices", lambda: [banner.set_visible(True) for banner in (
                window.downloads.own_minimum_banner, window.downloads.stuck_banner) if banner is not None]),
            ("uploads", lambda: window.change_main_page(window.uploads_page)),
            ("search", lambda: window.change_main_page(window.search_page)),
            ("search-filters", show_search_filters),
            ("wishes", lambda: (window.search.sd_filters_button.set_active(False), window.search.show_wishes())),
            ("users", lambda: window.change_main_page(window.userbrowse_page)),
            ("users-followed", show_followed),
            ("discover", window.sd_users.show_discover),
            ("rooms", lambda: window.change_main_page(window.chatrooms_page)),
            ("room", show_room),
            ("profile", lambda: show_own_profile("profile")),
            ("statistics", lambda: show_own_profile("stats")),
            ("statistics-downloads", lambda: window.sd_users.own_profile.show("stats", direction="down")),
            ("statistics-map", show_large_map),
            ("statistics-map-country", lambda: show_large_map(country="ES")),
            ("statistics-map-artists", lambda: show_large_map("JM", is_artists=True)),
            ("collection-listened", show_played),
            ("collection", lambda: show_own_profile("collection")),
            ("artists", lambda: show_own_profile("artists")),
            ("pictures-review", lambda: show_own_profile("pictures-review")),
            ("album", lambda: show_own_profile("album")),
            ("list", lambda: show_own_profile("list")),
            ("list-add-songs", lambda: get_album_page().add_button.emit("clicked")),
            ("artist", lambda: (get_album_page().add_flyout.popover.popdown(), show_own_profile("artist"))),
            ("collection-found", lambda: show_own_profile("collection-found")),
            ("profile-edit", show_edit_profile),
            ("chat", lambda: window.privatechat.show_user("someone")),
            ("files", lambda: window.change_main_page(window.myshares_ui.page)),
            ("files-health", lambda: window.myshares.health_banner.set_visible(True)),
            ("access-locked", lambda: window.myshares.set_locked_only(True)),
            ("access-answers", lambda: window.myshares.show_access(("answers", None))),
            ("access-filled", lambda: show_access_with_people(None)),
            ("access-person-filled", lambda: show_access_with_people("person")),
            ("access-group-filled", lambda: show_access_with_people("group")),
            ("access-request-filled", lambda: show_access_with_people("request")),
            ("bell", chrome.bell.button.popup),
            ("bell-filled", add_activity),
            ("activity", lambda: (chrome.bell.button.popdown(), chrome.bell.show_page())),
            ("account", lambda: (chrome.hide_settings(), chrome.me_button.popup())),
            ("status", lambda: (chrome.me_button.popdown(), window.on_toggle_status())),
            ("settings", lambda: (chrome.status_popover.popdown(), application.on_preferences()))
        )

        for section_id in list(application.sd_settings.sidebar_rows):
            yield f"settings-{section_id}", lambda section_id=section_id: application.sd_settings.show_section(
                section_id)

        from pynicotine.gtkgui import sdhelp  # pylint: disable=import-outside-toplevel

        for topic_id in sdhelp.TOPIC_ICONS:
            yield f"help-{topic_id}", lambda topic_id=topic_id: application.show_help(topic_id)

        yield "tour", lambda: (window.change_main_page(window.downloads_page), application.start_tour())

        for number in range(2, 7):
            yield f"tour-{number}", lambda: application.sd_tour.on_next()

        for name, create in get_dialogs():
            yield f"dialog-{name}", lambda create=create: show_dialog(create)

        # The assistant is only for the first time, with no account yet
        yield "wizard", lambda: (close_dialogs(), config.sections["server"].update(login=""),
                                 application.on_fast_configure())

        for step in range(1, 4):
            yield f"wizard-{step + 1}", lambda step=step: application.fast_configure.set_step(step)

    original_init = mainwindow.MainWindow.__init__

    def init(self, *args, **kwargs):
        original_init(self, *args, **kwargs)

        # The options that only exist in the Windows package, or with a way to play sound, are measured too. The pages
        # of Settings are created after this
        sdaudio.is_available = sdautostart.is_available = lambda: True
        sdautostart.is_enabled = lambda: False  # the registry of Windows
        config.sections["souldigger"]["rename_enabled"] = True  # its patterns are only in sight when it is on
        # Nor the options with a card of their own, which is only there while they apply
        config.sections["words"]["censorwords"] = True
        config.sections["souldigger"]["player_enabled"] = True

        if os.environ.get("SD_AUDIT") == "optical" and os.environ.get("SOULDIGGER_UI_SCALE") == "1.25":
            # As on Windows, where theme.py asks for it: lines and letters in whole pixels. Compared with a screenshot
            # of Windows at 125 %, it's the same to the pixel. The other sizes, that nobody has compared, as they were
            Gtk.Settings.get_default().set_property("gtk-font-rendering", Gtk.FontRendering.MANUAL)
            Gtk.Settings.get_default().set_property("gtk-hint-font-metrics", True)

        config.sections["souldigger"]["slowdown_schedule"] = True
        config.sections["souldigger"]["slowdown_fullscreen"] = True
        config.sections["souldigger"]["slowdown_battery"] = True
        places = get_places(self)
        state = {"place": None}

        def step():
            if state["place"] is not None:
                results.setdefault(state["place"], []).extend(measure())

            try:
                state["place"], show = next(places)
                show()

                if os.environ.get("SD_AUDIT") == "optical":
                    show_numbers()

            except StopIteration:
                with open(output_path, "w", encoding="utf-8") as file_handle:
                    json.dump(results, file_handle, ensure_ascii=False)
                os._exit(0)  # pylint: disable=protected-access

            except Exception as error:  # pylint: disable=broad-except
                results.setdefault(state["place"], []).append(["error", repr(error)])

            # Counted once this place is drawn: in a busy computer the next step came first, and the last place was
            # measured again under this name
            GLib.idle_add(lambda: GLib.timeout_add(700, step) and False, priority=GLib.PRIORITY_LOW)
            return False

        GLib.timeout_add(700, step)

    mainwindow.MainWindow.__init__ = init

    from pynicotine import run  # pylint: disable=import-outside-toplevel
    run()


if __name__ == "__main__":
    main()
