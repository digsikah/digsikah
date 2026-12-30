# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Your own profile, with the history and the statistics of uploads and downloads."""

import os
import sqlite3
import threading
import time

from collections import Counter
from functools import partial

from gi.repository import Gio
from gi.repository import GLib
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.gtkgui.widgets import sdhere
from pynicotine.gtkgui.widgets import sdspace
from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.sdartistnames import apply_artist_names
from pynicotine.sdartistnames import find_artist_names
from pynicotine.sdartistnames import set_collection_names
from pynicotine.sdarrivals import update_arrivals
from pynicotine.sdarrivals import update_marks
from pynicotine.sdcollection import AUDIO_EXTENSIONS
from pynicotine.sdcollection import album_folder_name
from pynicotine.sdcollection import get_size_and_date
from pynicotine.sdcollection import group_albums
from pynicotine.sdcollection import is_confusing_folder_name
from pynicotine.sdcollection import summarize_collection
from pynicotine.sdcollectionitems import VARIOUS
from pynicotine.sdcollectionitems import create_artist_items
from pynicotine.sdcollectionitems import create_items
from pynicotine.sdfoldertags import add_folder_tags
from pynicotine.sdtastes import FOLDER_ARTISTS as _FOLDER_ARTISTS
from pynicotine.sdtastes import guess_folder_artists
from pynicotine.sdtastes import is_artist_name
from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.gtkgui import sdlayout
from pynicotine.gtkgui.sdhistorylist import HistoryList
from pynicotine.gtkgui.sdlayout import EDGE
from pynicotine.gtkgui.sdlayout import GAP
from pynicotine.gtkgui.sdlayout import after_first_frame
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.sdlayout import stand_on_line
from pynicotine.gtkgui.widgets.columnview import format_quality
from pynicotine.gtkgui.widgets.popupmenu import add_context_click
from pynicotine.gtkgui.widgets.sdavatar import get_colour_index
from pynicotine.gtkgui.widgets.sdavatar import get_initial
from pynicotine.gtkgui.widgets.sdclamp import AdaptiveWidth
from pynicotine.gtkgui.widgets.sdclamp import Clamp
from pynicotine.gtkgui.widgets.sdclamp import FixedColumn
from pynicotine.gtkgui.widgets.sdclamp import card_text
from pynicotine.gtkgui.widgets.sdclamp import readable_text
from pynicotine.gtkgui.widgets.sddropdown import create_dropdown
from pynicotine.gtkgui.widgets.sdkeyboard import FlowRow
from pynicotine.gtkgui.widgets.sdkeyboard import clear_text
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.sdmenuicons import get_menu_icon
from pynicotine.gtkgui.widgets.sdnote import open_folder
from pynicotine.gtkgui.widgets.sdnote import show_saved_note
from pynicotine.gtkgui.widgets.sdpagemotion import PageMotion
from pynicotine.gtkgui.widgets.sdrelease import release_children
from pynicotine.gtkgui.widgets.sdrelease import release_page
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import format_country
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.logfacility import log
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import human_size
from pynicotine.utils import humanize
from pynicotine.utils import unescape
from pynicotine.i18n import elide_before_name
from pynicotine.sdprofiletext import merge_sections
from pynicotine.sdprofiletext import split_collection_lines
from pynicotine.sdsafety import get_cell_text
from pynicotine.sddb import DatabaseError
from pynicotine.sdquality import unpack_quality
from pynicotine.sdstats import clean_genre
from pynicotine.sdstats import DONE_RESULTS
from pynicotine.sdstats import NO_TAGS
from pynicotine.sdstats import REFUSED_RESULTS
from pynicotine.sdstats import format_percent
from pynicotine.sdstats import has_tags
from pynicotine.sdstats import is_audio_file
from pynicotine.sdstats import tidy_tags
from pynicotine.sdstats import update_file_tags
from pynicotine.sdtitles import format_artist
from pynicotine.gtkgui.sdcommon import call_from_thread
from pynicotine.gtkgui.sdcommon import clear_box
from pynicotine.gtkgui.sdcommon import get_database
from pynicotine.gtkgui.sdcommon import is_collection_shown
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.sdcollectionpage import ALBUMS
from pynicotine.gtkgui.sdcollectionpage import CollectionPage
from pynicotine.gtkgui.sdstatsdata import CoverLoader
from pynicotine.gtkgui.sdstatsdata import StatisticsSource
from pynicotine.gtkgui.sdstatsdata import format_period
from pynicotine.gtkgui.sdprofileedit import ProfileEditor
from pynicotine.gtkgui.sdprofileedit import SeenByOthersFlyout
from pynicotine.gtkgui.sdprofileedit import create_flyout_button
from pynicotine.gtkgui.sdprofileedit import is_in_open_field
from pynicotine.gtkgui.sdprofileedit import remove_cover_button
from pynicotine.gtkgui.sdprofileedit import save_settings
from pynicotine.gtkgui.sdprofileheader import PICTURE_SIZE
from pynicotine.gtkgui.sdprofileheader import create_likes
from pynicotine.gtkgui.sdprofileheader import create_name_label
from pynicotine.gtkgui.sdprofileheader import create_profile_header
from pynicotine.gtkgui.sdstatspage import AlbumCell
from pynicotine.gtkgui.sdstatspage import AlbumItem
from pynicotine.gtkgui.sdstatspage import Cover
from pynicotine.gtkgui.sdstatspage import Row
from pynicotine.gtkgui.sdstatspage import RowCell
from pynicotine.gtkgui.sdstatspage import StatisticsPage
from pynicotine.gtkgui.widgets.sdpagestack import PageStack
from pynicotine.gtkgui.widgets.sdselector import SelectorBar
from pynicotine.sddates import as_line_start
from pynicotine.sddates import format_when
from pynicotine.utils import human_percent

DAY = 24 * 60 * 60


def _children(box):

    child = box.get_first_child()

    while child is not None:
        yield child
        child = child.get_next_sibling()


def _card(title=None, spacing=8):

    card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)
    add_css_class(card, "sd-card")
    add_css_class(card, "sd-profile-card")

    if title is not None:
        # The title of a box is the same everywhere (14, semibold), as in Discover, Locks and Access
        card.append(new_label(title, css_classes=("sd-box-title",)))

    return card


def _section(title=None, spacing=6):
    """A block inside the profile card on the left: a title and its content, without a card of its own."""

    section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)
    add_css_class(section, "sd-profile-section")

    if title is not None:
        section.append(new_label(title, css_classes=("sd-profile-card-title",), ellipsize=False, wrap=True))

    return section


LONG_TEXT_LINES = 8
LONG_TEXT_CHARS = 320


def long_text(text, selectable=False, is_open=False, on_toggled=None):
    """A text that can be long (About me): only its beginning in the narrow card, with "Show more". Cut by hand: a
    label with a number of lines and an ellipsis asks for its whole width and would widen the card.

    is_open, on_toggled(is_open): for who builds it again on each refresh, so that it doesn't fold while you read."""

    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    label = new_label(text, wrap=True)
    label.set_selectable(selectable)
    box.append(readable_text(label))
    lines = text.splitlines()

    if len(lines) <= LONG_TEXT_LINES and len(text) <= LONG_TEXT_CHARS:
        return box

    short = "\n".join(lines[:LONG_TEXT_LINES])

    if len(short) > LONG_TEXT_CHARS:
        short = short[:LONG_TEXT_CHARS].rsplit(" ", 1)[0]

    short = short.rstrip(" .,;:\n") + "…"
    button = Gtk.Button(halign=Gtk.Align.START)
    add_css_class(button, "flat")
    add_css_class(button, "sd-link")

    def update():
        label.set_label(text if is_open else short)
        button.set_label(_("Show less") if is_open else _("Show more"))

    def on_clicked(*_args):
        # Not from the text of the label, which isn't the one it was given: some of its spaces don't break now
        nonlocal is_open
        is_open = not is_open
        update()

        if on_toggled is not None:
            on_toggled(is_open)

    update()
    button.connect("clicked", on_clicked)
    box.append(button)
    return box


# The profile as a sheet: the same pieces in your profile and in someone else's #

def section_header(title, note=None):
    """A section title and, at the right, a grey word (who sees it, "3 of 5")."""

    header = Gtk.Box(spacing=8)
    header.append(new_label(title, css_classes=("sd-profile-card-title",), hexpand=True, ellipsize=False, wrap=True))

    if note:
        header.append(new_label(note, css_classes=("sd-t2", "sd-small"), ellipsize=False))

    return header


def sections_grid(sections):
    """"More about me" as name and value in two columns (key–value, as RateYourMusic and Last.fm)."""

    grid = Gtk.Grid(column_spacing=12, row_spacing=4)
    add_css_class(grid, "sd-profile-sheet")

    for row, (title, text) in enumerate(sections):
        if title:
            title_label = new_label(title, css_classes=("sd-t2",), ellipsize=False, wrap=True)
            title_label.set_valign(Gtk.Align.START)
            title_label.set_max_width_chars(14)
            grid.attach(title_label, 0, row, 1, 1)
            grid.attach(readable_text(new_label(text, wrap=True, hexpand=True)), 1, row, 1, 1)
        else:
            grid.attach(readable_text(new_label(text, wrap=True, hexpand=True)), 0, row, 2, 1)

    return grid


def collection_blocks(lines):
    """"Your collection": the numbers, a bar for each genre, and the artists."""

    before, genres, after = split_collection_lines(lines)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)

    def add_lines(found):
        if found:
            box.append(readable_text(new_label("\n".join(found), css_classes=("sd-t2",), wrap=True)))

    add_lines(before)

    if genres:
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(rows, "sd-profile-genres")
        maximum = max(percent for _name, percent in genres) or 1

        for name, percent in genres:
            cell = RowCell()
            cell.show_row(Row(name, name, percent / maximum, human_percent(percent)))
            rows.append(cell)

        box.append(rows)

    add_lines(after)
    return box


def chips(items):
    """"Looking for" and "Likes": one chip per name, side by side as long as they fit."""

    from pynicotine.gtkgui.sddiscover import create_wrap_box  # pylint: disable=import-outside-toplevel

    wrap_box = create_wrap_box()

    if hasattr(wrap_box, "set_natural_line_length"):
        # They wrap at the width of the card, instead of widening it
        wrap_box.set_natural_line_length(200)

    for item in items:
        wrap_box.append(create_chip(item))

    return wrap_box


def create_chip(text):
    """An artist or a taste of yours: the shape it has in someone else's profile."""

    chip = full_text_when_cut(Gtk.Label(label=text, halign=Gtk.Align.START, valign=Gtk.Align.CENTER))
    chip.set_ellipsize(Pango.EllipsizeMode.END)
    chip.set_max_width_chars(28)
    add_css_class(chip, "sd-profile-tag")
    return chip


def create_only_you():
    """That nobody else sees a card, at the right of its title, in someone else's profile. Yours only says who sees
    each part where it's chosen, in "Edit profile"."""

    mark = Gtk.Box(spacing=4, valign=Gtk.Align.CENTER)
    icon = Gtk.Image(icon_name="sd-eye-off-symbolic")
    add_css_class(icon, "sd-t2")
    mark.append(icon)
    mark.append(new_label(_("Only you"), css_classes=("sd-t2", "sd-small"), ellipsize=False))
    return mark


def no_picture(username, small=False, size=None):
    """No picture: the initial in a circle as big as the picture's circle. Returns the box and the column inside it,
    to add "Add a picture" under the circle."""

    if size is None:
        size = 48 if small else 96

    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=False, vexpand=False)
    add_css_class(box, "sd-profile-no-picture")
    inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, halign=Gtk.Align.CENTER,
                    valign=Gtk.Align.CENTER, vexpand=True)
    initial = Gtk.Label(label=get_initial(username), halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
    initial.set_size_request(size, size)
    add_css_class(initial, "sd-profile-initial")
    # The colour of their name, the same as in the lists beside it
    add_css_class(initial, f"sd-person-colour-{get_colour_index(username or '')}")

    if size >= 128:
        add_css_class(initial, "sd-profile-initial-large")

    elif size < 96:
        add_css_class(initial, "sd-profile-initial-small")

    inner.append(initial)
    box.append(inner)
    return box, inner


def rule_row(text):
    """A rule of a profile, with a ✓ before it."""

    row = Gtk.Box(spacing=8)
    add_css_class(row, "sd-profile-rule-row")
    icon = sdlayout.first_line_icon("sd-checkmark-symbolic")
    add_css_class(icon, "sd-t2")
    row.append(icon)
    row.append(readable_text(new_label(text, wrap=True, hexpand=True)))
    return row


def get_since_texts():
    """The text "On Digsikah since December 2026", one per month: in Catalan, French or Italian the month changes the
    words before it ("des del gener", "des de l'abril"), so it can't be a month dropped into one sentence."""

    return (
        _("On Digsikah since January %(year)s"), _("On Digsikah since February %(year)s"),
        _("On Digsikah since March %(year)s"), _("On Digsikah since April %(year)s"),
        _("On Digsikah since May %(year)s"), _("On Digsikah since June %(year)s"),
        _("On Digsikah since July %(year)s"), _("On Digsikah since August %(year)s"),
        _("On Digsikah since September %(year)s"), _("On Digsikah since October %(year)s"),
        _("On Digsikah since November %(year)s"), _("On Digsikah since December %(year)s"))


def format_since(timestamp, now=None):

    first = time.localtime(int(timestamp))
    today = time.localtime(now if now is not None else time.time())

    if (first.tm_year, first.tm_yday) == (today.tm_year, today.tm_yday):
        return _("On Digsikah since today")

    return get_since_texts()[first.tm_mon - 1] % {"year": first.tm_year}


LATEST_COLUMNS = 5   # the covers of a row, as many as the albums you can recommend
MAX_LATEST_ROWS = 2  # more would be "Your collection" itself
MAX_LATEST_ALBUMS = LATEST_COLUMNS * MAX_LATEST_ROWS
ALBUM_PAGE_TRIES = 25   # frames that the cover of an album waits for the page it goes to, with its songs
COVER_TRIES = 4         # and for the covers of a list, where it may be out of sight
_COLLECTION = {"key": None, "summary": None, "thread": None, "callbacks": [], "progress": None,
               "is_waiting": False}


def collection_pending():
    """True while the sizes of your shared files are being read, or until it's known which they are."""
    return _COLLECTION["thread"] is not None or _is_scanning_shares()


def _is_scanning_shares():
    return core.shares is not None and not core.shares.file_path_index and core.shares.rescanning


def get_collection_progress():
    """(files whose tags were looked at, files in all) while they're read the first time, or None."""
    return _COLLECTION["progress"] if collection_pending() else None


def get_collection_album(folder_path, summary):
    """(album, title, artist) of a shared folder, for its cover; None if there's no music in it."""

    folder_path = os.path.normpath(folder_path)
    titles = summary["titles"]

    if folder_path not in titles:
        album = next((album for album in summary["albums"] if os.path.normpath(album.folder_path) == folder_path
                      or folder_path in map(os.path.normpath, album.folder_paths)), None)

        if album is None:
            # A folder of folders: the cover of the first album in it, with the name of the folder
            inside = folder_path.rstrip(os.sep) + os.sep
            album = next((album for album in summary["albums"]
                          if os.path.normpath(album.folder_path).startswith(inside)), None)
            titles[folder_path] = (album, album_folder_name(folder_path), None) if album is not None else None
        else:
            titles[folder_path] = (album, *read_album_title(album))

    return titles[folder_path]


def get_collection_summary(on_read=None):
    """The summary of your shares, worked out in a thread (the sizes come from the disk) and kept until they
    change. None while it's read (on_read is called when it's done) or when nothing is shared."""

    file_paths = getattr(core.shares, "file_path_index", None) if core.shares is not None else None

    if not file_paths and not _is_scanning_shares():
        return None

    key = (len(file_paths), core.shares.num_file_path_indexes, id(file_paths))

    if _COLLECTION["key"] == key or (not file_paths and _COLLECTION["summary"] is not None):
        # While your folders are scanned again, what there was
        if (on_read is not None and _COLLECTION["thread"] is not None and "items" not in (_COLLECTION["summary"] or {})
                and on_read not in _COLLECTION["callbacks"]):
            # Only a part of it so far, as the tags are still being read: the rest comes later
            _COLLECTION["callbacks"].append(on_read)

        return _COLLECTION["summary"]

    if on_read is not None and on_read not in _COLLECTION["callbacks"]:
        _COLLECTION["callbacks"].append(on_read)

    if not file_paths:
        _COLLECTION["is_waiting"] = True

    if collection_pending():
        return None

    paths = tuple(file_paths)
    database = get_database()

    def read():
        try:
            read_collection()
        finally:
            # In the main thread, after what it found: meanwhile, nobody starts another one
            call_from_thread(_collection_finished, threading.current_thread())

    def read_collection():
        infos = {}

        for file_path in paths:
            try:
                infos[file_path] = get_size_and_date(file_path)
            except OSError:
                pass

        def get_known_info(file_path):
            if file_path not in infos:
                raise FileNotFoundError(file_path)

            return infos[file_path]

        dates = {file_path: date for file_path, (_size, date) in infos.items()}

        if database is not None:
            # When it came to the collection, and not to the disk; of what was downloaded here, when it was
            try:
                dates.update(update_arrivals(database, paths, get_known_info))
                update_marks(database, infos)
                dates.update((path, day) for path, day in database.get_download_dates().items() if path in dates)

            except (sqlite3.Error, DatabaseError) as error:
                log.add_debug("Cannot read when the songs of the collection came: %s", error)

        summary = summarize_collection(
            paths, lambda file_path: (get_known_info(file_path)[0], dates[file_path]))
        # The titles of the albums you recommend, by their folder
        summary["titles"] = {}
        summary["latest"] = [(album, *read_album_title(album)) for album in summary["albums"][:MAX_LATEST_ALBUMS]]
        songs = [file_path for file_path in paths if file_path.rpartition(".")[2].lower() in AUDIO_EXTENSIONS]

        if database is None:
            call_from_thread(_collection_read, key, summary)
            return

        try:
            known = database.get_file_tags()

            if any(file_path not in known or known[file_path][1] < 0 for file_path in songs):
                # The first time, or after an update that needs more of them, it takes a while: the rest shows
                # meanwhile, without saying how many albums there are
                call_from_thread(_collection_read, key, dict(summary), False)

            found = update_file_tags(
                database, {file_path: known[file_path][1] if file_path in known else None for file_path in songs},
                on_progress=lambda *progress: _COLLECTION.update(progress=progress))

        except (sqlite3.Error, DatabaseError):
            # Closed while quitting
            return

        tags = {file_path: found[file_path] if file_path in found
                else known[file_path][0] if file_path in known else NO_TAGS for file_path in songs}
        # Those that were saved before they were tidied when they are read
        tags = add_folder_tags({file_path: tidy_tags(file_tags) for file_path, file_tags in tags.items()})
        names = find_artist_names(tags)
        tags = apply_artist_names(tags, names)
        set_collection_names(names)
        albums, loose = group_albums({file_path: file_tags.album for file_path, file_tags in tags.items()})
        summary["num_albums"], summary["num_loose"] = len(albums), len(loose)
        summary["items"] = create_items(albums, loose, tags, dates)
        summary["artists"] = {file_path: file_tags.artist for file_path, file_tags in tags.items() if file_tags.artist}
        summary["song_titles"] = {
            file_path: file_tags.title for file_path, file_tags in tags.items() if file_tags.title}
        summary["artist_items"] = create_artist_items(
            *summary["items"], summary["artists"], summary["song_titles"])
        album_items = sorted(summary["items"][0], key=lambda item: -item.added_at)

        if album_items:
            # Now that the tags are known, only albums: a folder with a few loose songs looked like one
            summary["latest"] = [(item, item.title, "" if item.is_compilation else item.artist or None)
                                 for item in album_items[:MAX_LATEST_ALBUMS]]

        call_from_thread(_collection_read, key, summary)

    thread = _COLLECTION["thread"] = threading.Thread(target=read, name="DigsikahCollection", daemon=True)
    thread.start()
    return None


def _collection_read(key, summary, is_complete=True):

    _COLLECTION["key"] = key
    _COLLECTION["summary"] = summary
    callbacks = list(_COLLECTION["callbacks"])

    if is_complete:
        _COLLECTION["callbacks"].clear()
        _COLLECTION["thread"] = None

    for callback in callbacks:
        callback()

    return False


def _collection_finished(thread):

    if _COLLECTION["thread"] is None or _COLLECTION["thread"] is thread:
        # Not another one, that started when this one said what it found
        _COLLECTION.update(thread=None, progress=None)


def on_shares_scanned(*_args):
    """Who asked for the collection during the scan asks again."""

    if not _COLLECTION["is_waiting"]:
        return

    _COLLECTION["is_waiting"] = False
    callbacks = list(_COLLECTION["callbacks"])
    _COLLECTION["callbacks"].clear()

    for callback in callbacks:
        callback()


def show_not_shared(application):

    from pynicotine.gtkgui.widgets.dialogs import MessageDialog  # pylint: disable=import-outside-toplevel

    MessageDialog(
        application=application,
        title=_("This folder isn't shared"),
        message=_("Choose a folder inside your shared folders: others can only open what you share.")
    ).present()


def _bar(fraction):
    """A thin rounded bar (3 px), filled up to a fraction."""

    level = Gtk.LevelBar(min_value=0, max_value=1, value=max(0.0, min(1.0, fraction)), valign=Gtk.Align.CENTER,
                         hexpand=True)
    add_css_class(level, "sd-profile-bar")

    for offset_name in ("low", "high", "full"):
        level.remove_offset_value(offset_name)

    return level


def opens_icon():

    icon = Gtk.Image(icon_name="sd-chevron-down-symbolic", valign=Gtk.Align.CENTER)
    add_css_class(icon, "sd-dash-opens")
    return icon


def _split_path(virtual_path):
    return [part for part in virtual_path.replace("/", "\\").split("\\") if part and not part.endswith(":")]


def _artist_and_album_from_path(virtual_path):
    """Without tags: "Artist - Album" in the folder name, or the folder above the album if it can be an
    artist (never "V.A" or "2. TROPICAL BASS")."""

    parts = _split_path(virtual_path)

    if len(parts) < 2:
        return None, None

    album_folder = parts[-2]

    if " - " in album_folder:
        artist, _separator, album = album_folder.partition(" - ")

        if is_artist_name(artist):
            return artist.strip(), album.strip()

    if len(parts) >= 3 and is_artist_name(parts[-3]):
        return parts[-3], album_folder

    return None, album_folder


def read_folder_artist(file_path):
    """(artist, genre) in the tags of a file. The album artist, or the artist; "" for compilations (then the folder name
    isn't used either: "[2020] VA" isn't an artist); None when the file has no artist tags or can't be read."""

    from pynicotine.external.tinytag import TinyTag  # pylint: disable=import-outside-toplevel
    from pynicotine.utils import encode_path  # pylint: disable=import-outside-toplevel

    try:
        tag = TinyTag.get(encode_path(file_path), tags=True, duration=False, image=False)

    except Exception:  # pylint: disable=broad-except
        return None, None

    genre = clean_genre(tag.genre)

    for value in (tag.albumartist, tag.artist):
        value = (value or "").strip()

        if is_artist_name(value):
            return value, genre

        if value:
            # "Various Artists" as album artist: the track artist would only give one of many
            return "", genre

    return None, genre


def read_album_title(album):
    """The title and the artist of an album of yours, from the tags of its first and last songs. When they aren't of
    the same album (a folder of loose songs), the name of the folder and no artist; "" for various artists."""

    from pynicotine.external.tinytag import TinyTag  # pylint: disable=import-outside-toplevel
    from pynicotine.utils import encode_path  # pylint: disable=import-outside-toplevel

    titles = set()
    artists = set()

    for file_path in {album.file_path, album.last_file_path}:
        try:
            tag = TinyTag.get(encode_path(file_path), tags=True, duration=False, image=False)

        except Exception:  # pylint: disable=broad-except
            continue

        titles.add((tag.album or "").strip())
        artists.add(format_artist(tag.albumartist or tag.artist))

    folder_artist, folder_title = _artist_and_album_from_path(os.path.join(album.folder_path, "song"))
    title = titles.pop() if len(titles) == 1 else ""

    if not title:
        title = folder_title or album_folder_name(album.folder_path)

    if len(artists) > 1:
        return title, ""

    artist = artists.pop() if artists else ""

    if artist:
        return title, artist if is_artist_name(artist) else ""

    return title, folder_artist


def describe_result(row):
    """The "Result" column: its text, its colour (ok, red, accent, dim or None) and its icon, that says it without
    depending on the colour. The icons are those of Transfers where it has one: a failure, a lock."""

    result = row["result"]
    reason = row["reason"] if "reason" in row.keys() else None

    if result == "done":
        if row["locked"]:
            return _("Lock · with access"), "accent", "sd-fl-checkmark-circle-symbolic"

        return _("Finished"), None, "sd-fl-checkmark-circle-symbolic"

    if result == "banned":
        return _("Banned"), "red", "sd-prohibited-symbolic"

    if result == "denied":
        # A refusal is the lock doing its job, not an error: grey, as the rest of the row
        if reason == "no_share":
            return _("Denied · doesn't share"), "dim", "sd-fl-dismiss-circle-symbolic"

        if reason == "locked":
            return _("Lock · denied"), "dim", "sd-lock-symbolic"

        return _("Denied"), "dim", "sd-fl-dismiss-circle-symbolic"

    if result == "cancelled":
        return _("Cancelled by the user"), "dim", "sd-fl-dismiss-circle-symbolic"

    return _("Failed"), "red", "sd-error-circle-symbolic"


_FOLDERS_NOT_READ = set()  # past the first 5000 folders: their tags weren't read, so nothing is said about them
_FOLDER_READ_SONGS = {}  # {folder without an artist: (the song that was read, when it had last changed)}
_ARTIST_READING = {"thread": None, "callbacks": [], "pending": False}


def own_artists_pending():
    """True while the tags of your shares are still being read."""
    return _ARTIST_READING["pending"]


def _get_change_time(file_path):

    from pynicotine.utils import encode_path  # pylint: disable=import-outside-toplevel

    try:
        return os.stat(encode_path(file_path)).st_mtime
    except OSError:
        return None


def look_for_new_tags(on_found):
    """After a scan: the folders without an artist whose song has changed are read again. The notice of your shared
    folders asks you to add the tags, so it can't go on saying that they're missing until you restart. on_found is
    called if there's any."""

    songs = {folder_path: song for folder_path, song in _FOLDER_READ_SONGS.items()
             if folder_path in _FOLDER_ARTISTS and _FOLDER_ARTISTS[folder_path] is None}

    if not songs:
        return

    def forget(folder_paths):

        for folder_path in folder_paths:
            _FOLDER_ARTISTS.pop(folder_path, None)
            _FOLDER_READ_SONGS.pop(folder_path, None)

        on_found()
        return False

    def look():
        changed = [folder_path for folder_path, (file_path, change_time) in songs.items()
                   if _get_change_time(file_path) != change_time]

        if changed:
            call_from_thread(forget, changed)

    threading.Thread(target=look, name="DigsikahNewTags", daemon=True).start()


def get_own_top_artists(limit, on_read=None):
    """Files per artist in your shares: the artist from the tags of one file per folder (read in a thread;
    on_read is called when it's done), or "Artist - Album" in the folder name. Folders without either don't
    count, so compilations and genre folders don't show up as artists. Used by the profile and by Discover."""

    file_paths = getattr(core.shares, "file_path_index", None) if core.shares is not None else None

    if not file_paths:
        return []

    folders = {}

    for file_path in file_paths:
        folder_path = os.path.dirname(file_path)
        folder = folders.get(folder_path)

        if folder is None:
            folder = folders[folder_path] = [0, None]

        folder[0] += 1

        if folder[1] is None and file_path.rpartition(".")[2].lower() in AUDIO_EXTENSIONS:
            folder[1] = file_path

    missing = {folder_path: audio_file for folder_path, (_count, audio_file) in folders.items()
               if audio_file is not None and folder_path not in _FOLDER_ARTISTS}

    _ARTIST_READING["pending"] = bool(missing)

    if missing:
        _read_folder_artists(missing, on_read)

    counts = Counter()
    from_names = _get_folder_name_artists(folders)

    for folder_path, (count, _audio_file) in folders.items():
        artist = _FOLDER_ARTISTS.get(folder_path)

        if artist is None:
            # No tags, so the names of the folders ("Artist\\[2011] Album", "Artist - Album")
            artist = from_names.get(folder_path)

        if artist:
            counts[artist] += count

    return counts.most_common(limit)


_FOLDER_NAME_ARTISTS = {"folders": None, "found": {}}


def get_share_roots():

    roots = []

    for shares in core.shares.get_shared_folders():
        for _virtual_name, folder_path, *_unused in shares:
            roots.append(folder_path)

    return roots


def is_in_shares(path):
    """Whether a file or a folder is in one of your shared folders, or is one of them."""

    return os.path.join(path, "").startswith(tuple(os.path.join(root_path, "") for root_path in get_share_roots()))


def _get_folder_name_artists(folders):
    """The artist each folder has from its name and the one above it; kept until your shares change."""

    music_folders = [folder_path for folder_path, (_count, audio_file) in folders.items() if audio_file is not None]
    key = (len(music_folders), hash(frozenset(music_folders)))

    if _FOLDER_NAME_ARTISTS["folders"] != key:
        _FOLDER_NAME_ARTISTS["found"] = guess_folder_artists(music_folders, get_share_roots())
        _FOLDER_NAME_ARTISTS["folders"] = key

    return _FOLDER_NAME_ARTISTS["found"]


def get_collection_health(on_read=None):
    """Of the folders with music in your shares: the ones without artist tags, the ones we don't recognise (no tags,
    and the folder names say no artist either, so they don't count for your tastes) and the ones with a name that
    says nothing. None while the tags are still being read (on_read is called when they are) or when nothing is
    shared."""

    get_own_top_artists(0, on_read=on_read)

    if own_artists_pending():
        return None

    file_paths = getattr(core.shares, "file_path_index", None) if core.shares is not None else None

    if not file_paths:
        return None

    music_folders = {os.path.dirname(file_path) for file_path in file_paths
                     if file_path.rpartition(".")[2].lower() in AUDIO_EXTENSIONS}
    health = {"total": len(music_folders), "untagged": [], "unrecognized": [], "confusing": []}

    for folder_path in sorted(music_folders):
        name = album_folder_name(folder_path)

        if is_confusing_folder_name(name):
            health["confusing"].append(folder_path)

        if folder_path in _FOLDERS_NOT_READ or folder_path not in _FOLDER_ARTISTS:
            continue

        if _FOLDER_ARTISTS[folder_path] is None:
            health["untagged"].append(folder_path)

            if not _FOLDER_NAME_ARTISTS["found"].get(folder_path):
                health["unrecognized"].append(folder_path)

    return health


def _read_folder_artists(missing, on_read):

    if on_read is not None and on_read not in _ARTIST_READING["callbacks"]:
        _ARTIST_READING["callbacks"].append(on_read)

    thread = _ARTIST_READING["thread"]

    if thread is not None and thread.is_alive():
        return

    def read():
        found = {}
        songs = {}

        for index, (folder_path, audio_file) in enumerate(missing.items()):
            if index < 5000:
                change_time = _get_change_time(audio_file)  # before reading it: it could change meanwhile
                found[folder_path] = artist, _genre = read_folder_artist(audio_file)

                if artist is None:
                    songs[folder_path] = (audio_file, change_time)
            else:
                found[folder_path] = (None, None)
                _FOLDERS_NOT_READ.add(folder_path)

        call_from_thread(_folder_artists_read, found, songs)

    thread = _ARTIST_READING["thread"] = threading.Thread(target=read, name="DigsikahArtists", daemon=True)
    thread.start()


def _folder_artists_read(found, songs):

    _FOLDER_READ_SONGS.update(songs)

    for folder_path, (artist, _genre) in found.items():
        _FOLDER_ARTISTS[folder_path] = artist

    callbacks = _ARTIST_READING["callbacks"]
    _ARTIST_READING["callbacks"] = []

    for callback in callbacks:
        callback()

    return False


def get_quality_text(row):
    """"FLAC 16-bit · 44.1 kHz", or nothing if it isn't known."""

    attributes = unpack_quality(row["quality"])
    return format_quality(row["virtual_path"].rpartition("\\")[2], attributes) if attributes is not None else ""


COLLECTION_PAGES = {"collection", "album", "artist"}
PAGE_ORDER = ("profile", "edit", "history", "stats", "map", "collection", "artist", "album")  # from the outside in

# Translated when they show, not when the module loads
PAGE_TITLES = {
    "profile": lambda: _("Your profile"),
    "history": lambda: _("History"),
    "stats": lambda: _("Statistics"),
    "map": lambda: _("Map"),
    "edit": lambda: _("Edit profile"),
    "collection": lambda: _("Your collection"),
    "album": lambda: _("Album"),
    "artist": lambda: _("Artist")
}


class HistoryData:
    """The rows of History, and its numbers."""

    def __init__(self, rows, direction, tags=None):
        """tags: {local path: FileTags}, to know which downloads are albums."""

        self.rows = rows
        self.direction = direction
        self.tags = tags or {}
        done = [row for row in rows if row["result"] in DONE_RESULTS]
        self.num_files = len(done)
        self.num_bytes = sum(row["size"] or 0 for row in done)
        self.num_people = len({row["username"] for row in rows})  # also who was denied: History lists them
        self.num_refused = sum(1 for row in rows if row["result"] in REFUSED_RESULTS)
        self.num_albums = self._count_albums(done) if direction == "down" else 0

    def _count_albums(self, rows):
        """As in "Your collection", by the folder of who had them. Files without any tag, or gone before they were
        read, count by the name of their folder."""

        titles = {}

        for row in rows:
            virtual_path = row["virtual_path"]

            if is_audio_file(virtual_path):
                file_tags = self.tags.get(row["local_path"]) or NO_TAGS
                folder_name = album_folder_name(virtual_path.rpartition("\\")[0].replace("\\", "/"))
                is_known = has_tags(file_tags) or is_confusing_folder_name(folder_name)
                titles["/".join((row["username"], *virtual_path.split("\\")))] = (
                    file_tags.album if is_known else folder_name)

        albums, _loose = group_albums(titles)
        return len(albums)


class OwnProfileView:
    """Your profile: who you are and your music, as the others have it, and a glimpse of Statistics, which are only
    yours. History, Statistics, "Your collection" and "Edit profile" are pages of it ("Your profile ›
    Statistics"; back returns to it)."""

    CONTENT_WIDTH = 1000  # as Windows 11 Settings
    WIDE_CONTENT_WIDTH = 1320  # History and Statistics, with a table and several columns of cards
    WHOLE_WIDTH = 100000  # the large map: it isn't read in lines, and any width makes it easier to see
    PROFILE_CARD_WIDTH = 320
    RECOMMENDED_SIZE = 50  # five in a line of the card, 8 px apart
    STACKED_WIDTH = 900  # with less, who you are goes over your music, not beside it
    STORIES_PERIOD = "30"
    MIN_CRUMB_CHARS = 12  # of an artist in the path

    def __init__(self, users_view):

        self.users_view = users_view
        self.page_id = "profile"
        self.is_opened_with_keyboard = False  # what is open from the collection: when you come back, the focus too
        self.direction = "up"
        self.period = "30"
        self.data = None
        self.source = StatisticsSource(self._on_statistics_changed)
        self.covers = CoverLoader()
        self.latest_covers = []
        self.recommended_covers = []
        self.history_filter = ""
        self.history_entry = None
        self.history_user = None  # who History was opened for: only them, until the text of its search is changed
        self.crumb_box = self.crumb_more_button = None
        self.crumbs = []  # the steps of the path that can go into its "…": (text, action, widgets)
        self.entry_page = None  # the album, the artist or the covers that the player opened: Back leaves from there
        self.stats_return_filters = None  # the filters of Statistics, when "Edit profile" or History opened from there
        self.stats_return_position = 0    # and how far down it was, when the large map did
        self.map_page = None              # the large map, once it's opened
        self.history_list = self.history_numbers = None
        self._ban_signs = []        # the names (or ⊘) of the page, to follow a ban without redrawing it
        self.stats_ban_marks = []   # those of Statistics, whose rows stay from one time to the next
        self._setting_toggle = False
        self._is_outdated = False   # more tags were read while the page wasn't on screen
        self.opened_from_person = False
        self._before_person = (self.direction, self.period)
        self.editor = None          # the card on the left while you edit it
        self.edit_music_box = None
        self.history_only_refused = False  # "Denied files" opens History with only those

        # The same space from the window as the boxes of every section
        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=GAP, margin_start=EDGE, margin_end=EDGE,
                              margin_bottom=GAP, hexpand=True, vexpand=True)
        add_css_class(self.widget, "sd-own-profile")
        self.widget.connect("map", self.on_map)

        # Reading pages: no wider than a readable column, centred, with the tabs above lined up with it
        self.toolbar_width = 0
        self.toolbar_clamp = Clamp(AdaptiveWidth(self._build_toolbar(), 480, self.on_toolbar_width),
                                   self.WIDE_CONTENT_WIDTH)
        self.widget.append(self.toolbar_clamp)

        # Each page as narrow as it can be, not as the widest of the hidden ones
        # As long as the fade of Settings
        self.stack = PageStack(hexpand=True, vexpand=True, hhomogeneous=False)
        # The row is as tall as its content (the taller of the two columns), at the top of the page; what the window has
        # left over stays under it, not inside the tiles
        self.profile_box = Gtk.Box(spacing=12, hexpand=True, valign=Gtk.Align.START)
        self.profile_width = self.CONTENT_WIDTH
        self._awaited_directions = set()  # what the glimpse of Statistics has nothing of yet
        self.stories = None         # the fun facts under your collection, while they are all the glimpse has
        self.is_profile_stacked = False
        self.is_about_open = False  # the whole About me, if it's long
        self.history_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, hexpand=True, vexpand=True)
        profile_width = AdaptiveWidth(self.profile_box, 480, self.on_profile_width)
        self.stack.add_named(Gtk.ScrolledWindow(child=Clamp(profile_width, self.CONTENT_WIDTH),
                                                hscrollbar_policy=Gtk.PolicyType.NEVER), "profile")
        self.stack.add_named(Clamp(self.history_box, self.WIDE_CONTENT_WIDTH), "history")
        self.stats_page = StatisticsPage(self)
        self.stack.add_named(self.stats_page.widget, "stats")
        self.collection_page = CollectionPage(self)
        self.stack.add_named(self.collection_page.widget, "collection")
        self.stack.add_named(self.collection_page.album_page.widget, "album")
        self.stack.add_named(self.collection_page.artist_page.widget, "artist")
        self.toolbar.append(self.collection_page.manage_link)
        self.neighbor_box = self._create_neighbor_buttons()
        self.toolbar.append(self.neighbor_box)
        self._create_edit_buttons()
        self.page_motion = PageMotion(self.stack, self.toolbar_clamp)
        self._moving_album = None
        pages = Gtk.Overlay(child=self.stack)
        pages.add_overlay(self.page_motion)
        self.widget.append(pages)
        self._create_stats_actions()
        self._create_path_actions()

        for event_name in ("ban-user", "unban-user", "ignore-user", "unignore-user"):
            events.connect(event_name, self.on_ban_changed)

        events.connect("quit", self._close_editor)
        events.connect("souldigger-download-finished", partial(self._on_transfer_finished, "down"))
        events.connect("souldigger-upload-finished", partial(self._on_transfer_finished, "up"))
        events.connect("shares-ready", on_shares_scanned)

    def clamp(self, content):
        return Clamp(content, self.WIDE_CONTENT_WIDTH)

    # Toolbar #

    def _build_toolbar(self):

        # The title as far from the title bar as in Settings and Help, and as the first row of every section
        toolbar = Gtk.Box(spacing=8, margin_top=GAP)

        # No tabs. On the dashboard, its title; on History and Statistics, the path back to it ("Your profile ›
        # History"), as a BreadcrumbBar and as "Social › name" in someone else's profile
        self.crumb_box = Gtk.Box(valign=Gtk.Align.CENTER)
        add_css_class(self.crumb_box, "sd-own-profile-crumb")
        toolbar.append(self.crumb_box)
        toolbar.append(Gtk.Box(hexpand=True))

        # No "N files uploaded · size" summary here: the tiles right below say the same, and the title would be cut and
        # squeezed against the buttons

        # "Customize" (which cards, in what order), only on Statistics, and "Export CSV"
        self.stats_menu_button = Gtk.MenuButton(icon_name="sd-more-symbolic", tooltip_text=_("More"),
                                                valign=Gtk.Align.CENTER)
        # With its edge, as the period beside it
        add_css_class(self.stats_menu_button, "sd-pane-icon-button")
        self.stats_menu_button.set_create_popup_func(self._fill_stats_menu)

        self.direction_box = self._segmented(
            (("up", _("Uploads")), ("down", _("Downloads"))), self.direction, self.on_direction_toggled)

        # What the page is about, in a row of its own as in the other sections, and the period beside it, quieter
        self.period_dropdown = create_dropdown(
            [label for _period, label in self.get_periods()], valign=Gtk.Align.CENTER,
            get_details=self.get_period_days)
        self.period_dropdown.update_property([Gtk.AccessibleProperty.LABEL], [_("Period")])
        self.period_dropdown.connect("notify::selected", self.on_period_selected)
        self.selectors_box = Gtk.Box(spacing=8)
        add_css_class(self.selectors_box, "sd-own-profile-selectors")
        # On the large map, a third thing to see
        self.map_box = self._segmented(
            (("up", _("Uploads")), ("down", _("Downloads")), ("artists", _("Your artists"))), self.direction,
            self.on_map_toggled)
        self.map_box.set_visible(False)
        self.selectors_box.append(self.direction_box)
        self.selectors_box.append(self.map_box)
        self.selectors_box.append(self.period_dropdown)
        self.selectors_box.append(self._create_history_button())
        self.selectors_box.append(self.stats_menu_button)

        # What Statistics is filtered by, where the page is chosen and always in sight
        self.filter_box = Gtk.Box(spacing=8, visible=False)
        self.selectors_box.append(self.filter_box)

        self.toolbar = toolbar
        self.toolbar_rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)  # as "Your collection"
        self.toolbar_rows.append(toolbar)
        self.toolbar_rows.append(self.selectors_box)
        return self.toolbar_rows

    def _create_history_button(self):
        """"History" on Statistics, the same button as in Transfers: the files behind the numbers. Beside what the page
        is about, because it opens with the same side and period."""

        content = Gtk.Box(spacing=8)
        content.append(Gtk.Image(icon_name="sd-history-symbolic"))
        content.append(Gtk.Label(label=_("History")))
        self.history_button = Gtk.Button(child=content, valign=Gtk.Align.CENTER)
        add_css_class(self.history_button, "sd-toolbar-button")
        set_name(self.history_button, _("History"))
        self.history_button.connect("clicked", lambda *_args: self.show_history_from_stats())
        return self.history_button

    def _fill_stats_menu(self, menu_button):

        menu = Gio.Menu()
        is_stats = self.page_id == "stats"

        section = Gio.Menu()

        for label, action_name in (
            *([(_("Customize"), "customize")] if is_stats else []), (_("Export as CSV…"), "export")
        ):
            item = Gio.MenuItem.new(label, f"sdstats.{action_name}")
            item.set_icon(Gio.ThemedIcon.new(get_menu_icon(label)))
            section.append_item(item)

        menu.append_section(None, section)

        if is_stats:
            section = Gio.Menu()
            item = Gio.MenuItem.new(None, None)
            item.set_attribute_value("custom", GLib.Variant("s", "privacy"))
            section.append_item(item)
            menu.append_section(None, section)

        menu_button.set_menu_model(menu)

        if is_stats:
            menu_button.get_popover().add_child(self._create_privacy_line(), "privacy")

    def fit_filters(self):
        """The filters after the controls, or in a row of their own if they don't fit."""

        controls = [self.direction_box, self.map_box, self.period_dropdown, self.history_button, self.stats_menu_button,
                    self.filter_box]
        width = sum(widget.measure(Gtk.Orientation.HORIZONTAL, -1)[1] for widget in controls) + 8 * 5
        parent = self.toolbar_rows if self.toolbar_width and width > self.toolbar_width else self.selectors_box

        if self.filter_box.get_parent() is not parent:
            self.filter_box.get_parent().remove(self.filter_box)
            parent.append(self.filter_box)

        # Apart from the controls, that are always there
        self.filter_box.set_margin_start(8 if parent is self.selectors_box else 0)

    @staticmethod
    def get_periods():
        return ("7", _("7 days")), ("30", _("30 days")), ("365", _("1 year")), ("all", _("All time"))

    def get_period_days(self):
        return [format_period(self.source.get_period(period)) for period, _label in self.get_periods()]

    def _create_neighbor_buttons(self):
        """From one artist to the next one, without going back to the list."""

        box = Gtk.Box(spacing=4, valign=Gtk.Align.CENTER, visible=False)
        self.neighbor_buttons = {}

        for step, icon_name in ((-1, "sd-chevron-left-symbolic"), (1, "sd-chevron-right-symbolic")):
            button = Gtk.Button(icon_name=icon_name)
            add_css_class(button, "sd-icon-button")
            button.connect("clicked", lambda _button, step=step: self.collection_page.show_neighbor_artist(step))
            self.neighbor_buttons[step] = button
            box.append(button)

        return box

    def _update_neighbor_buttons(self):

        names = {step: self.collection_page.get_neighbor_artist(step) if self.page_id == "artist" else None
                 for step in self.neighbor_buttons}
        self.neighbor_box.set_visible(any(names.values()))

        for step, button in self.neighbor_buttons.items():
            # Whose page it opens. At the ends of the list, it stays in its place
            button.set_sensitive(names[step] is not None)
            text = _("Previous") if step < 0 else _("Next")
            button.set_tooltip_text(names[step] or text)
            set_name(button, ": ".join(filter(None, (text, names[step]))))

    @staticmethod
    def _create_privacy_line():
        """Who sees Statistics, at the end of its "…". It only informs: there's nothing to press."""

        line = Gtk.Box(spacing=12, tooltip_text=_("Nobody else can see who downloads from you or when"))
        add_css_class(line, "sd-menu-note")
        line.append(Gtk.Image(icon_name="sd-eye-symbolic"))
        line.append(new_label(_("Only you can see them"), css_classes=("sd-t2", "sd-small"), ellipsize=False))
        return line

    def on_customize(self, *_args):
        self.stats_page.popup_customize(self.stats_menu_button)

    def on_toolbar_width(self, width):

        self.toolbar_width = width
        self._fit_crumbs()
        self._fit_edit_buttons()
        self.fit_filters()
        return GLib.SOURCE_REMOVE

    @staticmethod
    def _segmented(choices, current, callback):

        box = SelectorBar(valign=Gtk.Align.CENTER)
        add_css_class(box, "sd-segmented")
        group_button = None

        for value, label in choices:
            button = Gtk.ToggleButton(label=label, group=group_button, active=(value == current))
            button.sd_value = value
            box.append(button)
            # After append(), so the piece is already on its way when the page is made again
            button.connect("notify::active", callback, box, value)
            group_button = group_button or button

        return box

    def _update_toolbar(self):

        is_profile = self.page_id in {"profile", "edit", "album", "artist"}

        # Under its tab, Your collection doesn't say its name again, and the 12 px of the top are those of the tabs
        is_section = self.is_section_page()
        self.toolbar_clamp.set_visible(not is_section or self.page_id != "collection")
        self.toolbar.set_margin_top(0 if is_section else GAP)

        is_map = self.page_id == "map"
        self.selectors_box.set_visible(self.page_id in {"history", "stats", "map"})
        self.direction_box.set_visible(not is_map)
        self.map_box.set_visible(is_map)
        self.period_dropdown.set_visible(not is_map or not self.map_page.is_artists)
        self.stats_menu_button.set_visible(not is_map)
        self.filter_box.set_visible(self.page_id == "stats" and bool(self.stats_page.filters))

        if self.page_id != "stats":
            self.stats_page.close_filter_tip()

        # The title lined up with the page under it
        maximum = self.CONTENT_WIDTH if is_profile else self.WHOLE_WIDTH if is_map else self.WIDE_CONTENT_WIDTH

        if self.toolbar_clamp.maximum != maximum:
            self.toolbar_clamp.maximum = maximum
            self.toolbar_clamp.queue_resize()

        self.history_button.set_visible(self.page_id == "stats")

        if self.page_id != "collection":
            self.collection_page.manage_link.set_visible(False)

        self._update_neighbor_buttons()

        for button in (*self.edit_buttons, self.done_button):
            button.set_visible(self.page_id == "edit")

        self._fit_crumbs()
        self._fit_edit_buttons()

    # Showing #

    def open_page(self, page_id, direction=None, only_refused=False):
        """From the menu of your picture and the like: the page from its start, without what a previous visit left (the
        history of someone, only the denied requests)."""

        self._keep_section()
        self._forget_person()
        self.history_filter = ""
        self.history_user = None
        self.history_only_refused = only_refused
        self.collection_page.reset()

        if direction is None and page_id in {"history", "stats"}:
            direction = self._get_first_direction()

        self.show(page_id, direction=direction)

    def _get_first_direction(self):
        """Downloads when that's all there is: the page wouldn't open saying that there's nothing. None: as it was."""

        self.source.load()
        return "down" if self.source.get_rows("down") and not self.source.get_rows("up") else None

    def _keep_section(self):

        if (chrome := getattr(self.users_view.window, "sd_chrome", None)) is not None:
            chrome.keep_collection()

    def _forget_person(self):
        """The history of someone always shows everything there is: your own direction and period come back after it."""

        if self.opened_from_person:
            self.opened_from_person = False
            self.history_filter = ""
            self.history_user = None
            self.direction, self.period = self._before_person

    def show(self, page_id=None, history_user=None, direction=None, filters=None, is_section_kept=False):
        """filters: what Statistics starts with, {kind: value}. is_section_kept: how you leave Your collection is
        already remembered."""

        album = self._hold_album_page(page_id or self.page_id)
        left_item = None

        if page_id is not None:
            if album is None:
                self._turn_page(page_id)

            self.collection_page.keep_place()

            if page_id not in COLLECTION_PAGES and not is_section_kept:
                self._keep_section()

            if self.page_id == "collection":
                self.is_opened_with_keyboard = sdspace.is_keyboard()

            elif (page_id == "collection" and self.page_id in {"album", "artist"}
                    and self.is_opened_with_keyboard and sdspace.is_keyboard()):
                left_item = self.collection_page.get_left_item()

            if page_id != self.page_id:
                self._close_editor()

            self.stats_return_filters = None

            if page_id != "history":
                self.history_only_refused = False

            self.page_id = page_id

            if page_id not in {"collection", "album", "artist"}:
                self.entry_page = None

            if (chrome := getattr(self.users_view.window, "sd_chrome", None)) is not None:
                chrome.forget_forward()

        if history_user is not None:
            # "Show all in your history" from someone's profile: their rows, from the beginning
            self.history_filter = self.history_user = history_user
            self.period = "all"

        if direction is not None:
            self.direction = direction

        self.stats_page.filters = dict(filters or {})
        self.source.load()

        self._update_selectors()
        window = self.users_view.window.widget
        focus_widget = window.get_focus()
        had_focus = focus_widget is not None and focus_widget.is_ancestor(self.stack)
        self.refresh()

        if album is not None:
            num_tries = ALBUM_PAGE_TRIES if self.page_id == "album" else COVER_TRIES
            self.collection_page.call_when_painted(lambda: self._move_album_page(album, num_tries))

        page = self.stack.get_visible_child()
        focus_widget = window.get_focus()

        if had_focus and (focus_widget is None or not focus_widget.is_ancestor(page)):
            # What had the focus went away with its page, and GTK would give it to the title bar, to its back button:
            # Space would leave
            page.child_focus(Gtk.DirectionType.TAB_FORWARD)

            if self.page_id == "album" and sdspace.is_keyboard():
                self.collection_page.album_page.focus_play()

        if left_item is not None:
            self.collection_page.focus_left_item(left_item)

        chrome = getattr(self.users_view.window, "sd_chrome", None)

        if chrome is not None:
            chrome.update_back_button()

    def _turn_page(self, page_id):

        chrome = getattr(self.users_view.window, "sd_chrome", None)

        if chrome is None or (page_id == self.page_id and page_id != "artist"):
            # From an artist you may go to another one
            return

        if self.is_section_page(page_id) != self.is_section_page():
            # Between a section and a page over the sections: the bars change too
            chrome.turn_page()

        elif {page_id, self.page_id} != {"profile", "edit"}:
            # "Edit profile" is your profile itself: nothing moves when it starts
            chrome.turn_part(self.stack, PAGE_ORDER.index(page_id) >= PAGE_ORDER.index(self.page_id))

    def _hold_album_page(self, page_id):
        """The album whose cover goes from this page to the next one, or None if there's no such movement."""

        self.page_motion.finish()
        shown_album, album = self.collection_page.album_page.album, self.collection_page.album

        if page_id == "album" and self.page_id in {"profile", "collection", "album", "artist"}:
            if self.page_id == "album" and shown_album is album:
                return None

        elif self.page_id == "album" and page_id in {"profile", "collection", "artist"}:
            album = shown_album
        else:
            return None

        if album is None or not self.page_motion.hold(self._find_album_cover(album)):
            return None

        self._moving_album = album
        return album

    def _move_album_page(self, album, num_tries):
        """Once the page is there: its songs come from the disk, and the covers of a list, a moment after it."""

        if album is not self._moving_album or not self.page_motion.is_held or self.page_motion.is_moving():
            return

        cover = self._find_album_cover(album)
        is_ready = (cover is not None and cover.get_width() > 0
                    and (self.page_id != "album" or self.collection_page.album_page.is_filled))

        if (not is_ready or not self.page_motion.go(cover, can_wait=num_tries > 0)) and num_tries:
            self.collection_page.call_when_painted(lambda: self._move_album_page(album, num_tries - 1))
        elif not is_ready:
            self.page_motion.go(cover)

    def _find_album_cover(self, album):

        if self.page_id == "album":
            return self.collection_page.album_page.find_cover(album)

        if self.page_id == "collection":
            return self.collection_page.find_cover(album)

        if self.page_id == "artist":
            return self.collection_page.artist_page.find_cover(album)

        return next((cover for cover in (*self.latest_covers, *self.recommended_covers)
                     if cover.key in album.folder_paths), None)

    def _open_statistics(self, direction="up", filters=None, card_id=None, period=None):
        """From a number or a name of your profile: at the top of the page, or at the card that says more of it."""

        self.period = period or self.period
        self.show("stats", direction=direction, filters=filters)
        self.stats_page.show_from_card(card_id)

    def _update_selectors(self):

        self._setting_toggle = True

        is_artists = self.map_page is not None and self.map_page.is_artists

        for box, value in ((self.direction_box, self.direction),
                           (self.map_box, "artists" if is_artists else self.direction)):
            for button in _children(box):
                if button.sd_value == value and not button.get_active():
                    button.set_active(True)

        self.period_dropdown.set_selected([period for period, _label in self.get_periods()].index(self.period))
        self._setting_toggle = False

    def go_back(self):
        """Back and Esc on History and Statistics return to the dashboard first; opened from someone's "Between you
        two", to their profile, without their filter."""

        if self.opened_from_person:
            self._forget_person()
            self.page_id = "profile"
            return False

        if self.page_id == "profile":
            return False

        if self._is_reviewing_pictures():
            return self.collection_page.leave_review()

        if self._is_at_entry():
            self.entry_page = None
            return False

        self._leave_page()
        return True

    # From the player #

    def set_entry(self):
        """The page that is shown now was opened from the player or from Transfers: Back goes to where you were."""
        self.collection_page.trail.clear()
        self.entry_page = self.page_id

    def _is_reviewing_pictures(self):
        return self.page_id == "collection" and self.collection_page.is_reviewing

    def _is_at_entry(self):
        return self.entry_page == self.page_id and (
            self.page_id == "collection" or not self.collection_page.trail)

    @staticmethod
    def is_entry(state):
        """If Back leaves from this place, a state of get_place_state()."""

        if state is None:
            return False

        page_id, entry_page, trail = state[0], state[-5], state[-3]

        if page_id == "collection" and state[2].is_reviewing:
            # Back from the pictures of the artists goes to the artists
            return False

        return entry_page == page_id and (page_id == "collection" or not trail)

    # Your collection as a section #

    def is_collection_page(self):
        return self.page_id in COLLECTION_PAGES

    def is_whole_collection(self):
        return self.page_id == "collection"

    def is_section_page(self, page_id=None):
        """Under the tab of Your collection, and not one more page of your profile. page_id: the one on screen, if it
        isn't said."""
        return is_collection_shown() and (page_id or self.page_id) in COLLECTION_PAGES

    def is_section_top(self):
        """Where Esc has nothing to close: leaving from here is going to another section."""
        return not self._is_reviewing_pictures() and (self.page_id == "collection" or self._is_at_entry())

    def set_section(self):
        """Opened from its tab: Back goes up to all of the collection, and not to your profile."""
        self.collection_page.is_album_from_profile = False
        self.entry_page = "collection"

    def has_own_back(self):
        return self.get_back_text() is not None

    def get_back_text(self):
        """What the back button says while go_back() stays inside, or None."""

        if self._is_reviewing_pictures() and not self.opened_from_person:
            return _("Back to %s") % _("Artists")

        if self.opened_from_person or self.page_id == "profile" or self._is_at_entry():
            return None

        if self.page_id in {"album", "artist"}:
            if self.collection_page.trail:
                page_id, value, _position = self.collection_page.trail[-1]
                return _("Back to %s") % (value if page_id == "artist" else value.title)

            if not self.collection_page.is_album_from_profile:
                return _("Back to %s") % _("Your collection")

        return _("Back to %s") % _("Statistics") if self.stats_return_filters is not None else _("Back to your profile")

    @staticmethod
    def get_place_label(state):
        """The name of the page to come back to, for the back button of somewhere else."""

        if state is None:
            return _("Your profile")

        page_id, artist, album = state[0], state[-4], state[-2]

        if page_id == "artist":
            return artist

        return album.title if page_id == "album" and album is not None else PAGE_TITLES[page_id]()

    def _leave_page(self):
        """To the dashboard, or to Statistics as you left it if "Edit profile" or History was opened from there."""

        if self.stats_return_filters is not None:
            position = self.stats_return_position if self.page_id == "map" else 0
            self.history_filter = ""
            self.history_user = None
            self.show("stats", filters=self.stats_return_filters)

            if position:
                self.stats_page.show_from_position(position)

            return

        if self.page_id in {"album", "artist"}:
            if self.collection_page.go_back():
                return

            if not self.collection_page.is_album_from_profile:
                self.show("collection")
                return

        self.show("profile")

    def _on_crumb(self, *_args):
        """"Your profile" in the path always goes there."""
        self.stats_return_filters = None
        self.entry_page = None

        if self.opened_from_person:
            self._forget_person()
            self.show("profile")
            return

        if self.page_id in {"album", "artist"}:
            self.show("profile")
            return

        self.collection_page.leave_review()
        self.go_back()

    def get_place_state(self):
        """The page you were on, and the filters, to come back to it."""
        stats_position = (self.stats_page.get_scroll_position() if self.page_id == "stats"
                          else self.map_page.get_view() if self.page_id == "map" else 0)
        return (self.page_id, stats_position, self.collection_page.get_view(), self.collection_page.get_position(),
                self.history_filter, self.direction, self.period,
                self.opened_from_person, self._before_person, dict(self.stats_page.filters), self.history_user,
                self.history_only_refused,
                self.stats_return_filters, self.entry_page, self.collection_page.artist,
                list(self.collection_page.trail), self.collection_page.album,
                self.collection_page.is_album_from_profile)

    def show_place_state(self, state):

        if state[0] not in COLLECTION_PAGES:
            # Before its album and its artist are changed for those of the other place
            self._keep_section()

        (page_id, stats_position, collection_view, self.collection_page.awaited_position,
         self.history_filter, direction, self.period, self.opened_from_person,
         self._before_person, filters, self.history_user, self.history_only_refused, stats_return_filters,
         entry_page, self.collection_page.artist,
         trail, self.collection_page.album, self.collection_page.is_album_from_profile) = state
        self.collection_page.trail = list(trail)
        self.collection_page.return_to_view(collection_view)

        if page_id == "map":
            self.map_page.return_to_view(stats_position)

        self.show(page_id, direction=direction, filters=filters, is_section_kept=True)
        self.stats_return_filters = stats_return_filters
        self.entry_page = entry_page

        if self.page_id == "stats":
            self.stats_page.show_from_position(stats_position)

    def show_person_history(self, username, direction):
        """Your History with only what you and this person exchanged."""

        self._forget_person()
        self._before_person = (self.direction, self.period)
        self.history_only_refused = False
        self.users_view.show_own_widget()
        self.opened_from_person = True
        self.show("history", history_user=username, direction=direction)

    def _fill_crumb(self):

        def add_separator():

            separator = Gtk.Image(icon_name="sd-chevron-right-symbolic", valign=Gtk.Align.CENTER)
            add_css_class(separator, "sd-crumb-sep")
            self.crumb_box.append(separator)
            return separator

        def add_crumb(text, tooltip, callback):

            crumb = Gtk.Button(child=Gtk.Label(label=text), valign=Gtk.Align.CENTER, tooltip_text=tooltip)
            add_css_class(crumb, "flat")
            add_css_class(crumb, "sd-person-crumb")
            crumb.connect("clicked", callback)
            self.crumb_box.append(crumb)
            return crumb, add_separator()

        clear_box(self.crumb_box)
        self.crumbs = []

        if self.page_id in {"profile", "edit"}:
            title = new_label(_("Your profile"), css_classes=("sd-person-title", "sd-own-profile-title"))
            self.crumb_box.append(title)
            return

        self.crumb_more_button = Gtk.MenuButton(child=Gtk.Label(label="…"), valign=Gtk.Align.CENTER,
                                                tooltip_text=_("More"))
        add_css_class(self.crumb_more_button, "sd-person-crumb-more")
        self.crumb_box.append(self.crumb_more_button)
        self.crumb_more_button.bind_property("visible", add_separator(), "visible")
        self.crumb_more_button.set_visible(False)

        if not self.is_section_page():
            self.crumbs.append((_("Your profile"), "sdpath.profile", add_crumb(
                _("Your profile"), _("Back to your profile"), self._on_crumb)))

        if self.page_id == "map":
            self.crumbs.append((_("Statistics"), "sdpath.statistics", add_crumb(
                _("Statistics"), _("Back to %s") % _("Statistics"), lambda *_args: self._leave_page())))

        if self.page_id in {"album", "artist"}:
            self.crumbs.append((_("Your collection"), "sdpath.collection", add_crumb(
                _("Your collection"), _("Back to %s") % _("Your collection"), self._on_collection_crumb)))

        if self.crumbs:
            add_css_class(self.crumbs[0][2][0], "sd-own-profile-crumb-first")

        artist = self.collection_page.get_album_artist() if self.page_id == "album" else None

        if artist:
            # The way back to whose album it is. A long name leaves room for the title
            button, _separator = add_crumb(
                artist, _("Back to %s") % artist, lambda *_args: self.collection_page.go_up_to_artist())

            if len(artist) > self.MIN_CRUMB_CHARS:
                label = button.get_child()
                text_width = label.measure(Gtk.Orientation.HORIZONTAL, -1)[1]
                label.set_ellipsize(Pango.EllipsizeMode.END)
                label.set_width_chars(self.MIN_CRUMB_CHARS)

                if label.measure(Gtk.Orientation.HORIZONTAL, -1)[0] > text_width:
                    # Its letters are narrow ("Damian Marley"): there would be a gap at each side of it
                    label.set_ellipsize(Pango.EllipsizeMode.NONE)
                    label.set_width_chars(-1)

        is_album = self.page_id == "album" and self.collection_page.album is not None
        title = self.collection_page.album.title if is_album else PAGE_TITLES[self.page_id]()

        if self.page_id == "artist":
            title = self.collection_page.artist or title

        self.crumb_box.append(full_text_when_cut(new_label(title, css_classes=("sd-person-title",))))

    def _fit_crumbs(self):
        """When the path doesn't fit, its first steps go into a "…" with their menu, as in Shared folders: where you
        are, and whose album it is, always show."""

        if not self.toolbar_width or not self.crumbs:
            return

        self.crumb_more_button.set_visible(False)

        for _text, _action, widgets in self.crumbs:
            for widget in widgets:
                widget.set_visible(True)

        menu = Gio.Menu()

        for text, action, widgets in self.crumbs:
            if self.toolbar.measure(Gtk.Orientation.HORIZONTAL, -1)[1] <= self.toolbar_width:
                break

            for widget in widgets:
                widget.set_visible(False)

            menu.append(text, action)
            self.crumb_more_button.set_visible(True)

        self.crumb_more_button.set_menu_model(menu)

    def _on_collection_crumb(self, *_args):
        self.show("collection")

    def _create_path_actions(self):

        group = Gio.SimpleActionGroup()

        for name, callback in (("profile", self._on_crumb), ("collection", self._on_collection_crumb),
                               ("statistics", lambda *_args: self._leave_page())):
            action = Gio.SimpleAction(name=name)
            action.connect("activate", callback)
            group.add_action(action)

        self.widget.insert_action_group("sdpath", group)

    def refresh(self):

        self._is_outdated = False
        # "Edit profile" is your profile itself: nothing moves when it starts
        self.stack.set_visible_child_name("profile" if self.page_id == "edit" else self.page_id)

        if (chrome := getattr(self.users_view.window, "sd_chrome", None)) is not None:
            chrome.update_section_bars()

        self._fill_crumb()
        self._ban_signs = []

        if self.page_id == "profile":
            self._fill_profile()
        elif self.page_id == "edit":
            self._fill_edit()
        elif self.page_id == "collection":
            self.collection_page.refresh()
        elif self.page_id == "album":
            self.collection_page.album_page.refresh()
        elif self.page_id == "artist":
            self.collection_page.artist_page.refresh()
        elif self.page_id == "map":
            self.map_page.refresh()
        else:
            self._load_data()

            if self.page_id == "history":
                self._fill_history()
            else:
                self.stats_page.refresh()

        self._update_toolbar()

    def update_title(self):
        """What the page is about has another name."""
        self._fill_crumb()
        self._update_toolbar()

    def keep_ban_sign(self, widget):
        """A name or a ⊘ that has to follow whether they are banned while the page shows."""
        self._ban_signs.append(widget)

    def on_ban_changed(self, username, *_args):
        """The grey name (or ⊘) comes and goes in place: the list keeps its scroll position."""

        from pynicotine.gtkgui.sdusers import update_banned_mark  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdusers import update_banned_name  # pylint: disable=import-outside-toplevel

        if self.page_id == "history" and self.history_list is not None:
            self.history_list.update_ban(username)

        for widget in self._ban_signs + self.stats_ban_marks:
            if widget.sd_username != username:
                continue

            if isinstance(widget, Gtk.Image):
                update_banned_mark(widget, username)
            else:
                update_banned_name(widget, username)

    def _load_data(self):
        self.data = HistoryData(
            self.source.get_rows(self.direction, self.source.get_period(self.period)), self.direction,
            self.source.tags)

    def _on_statistics_changed(self):
        """More tags were read."""

        if self.page_id == "collection":
            self.collection_page.update_listened()
            return

        if self.page_id not in {"stats", "profile", "map"}:
            return

        if self.widget.get_mapped():
            self.refresh()
        else:
            # In the tray or behind Settings: when it's seen again
            self._is_outdated = True

    def _on_transfer_finished(self, direction, *_args):
        """The first one ever, with your profile open: it doesn't say any more that there's nothing."""

        if direction in self._awaited_directions:
            self._awaited_directions.discard(direction)
            # Once it's in the history
            GLib.idle_add(self._show_first_transfer)

    def _show_first_transfer(self):

        if self.page_id == "profile":
            self.source.load()
            self._on_statistics_changed()

        return GLib.SOURCE_REMOVE

    def on_map(self, *_args):

        if self._is_outdated:
            # Not while it's being shown
            GLib.idle_add(self._refresh_outdated, priority=GLib.PRIORITY_HIGH_IDLE)

    def _refresh_outdated(self):

        if self._is_outdated and self.widget.get_mapped():
            self.refresh()

        return GLib.SOURCE_REMOVE

    def on_back(self, *_args):
        self.users_view.hide_own_profile()

    def on_direction_toggled(self, button, _pspec, selector_bar, direction):

        if button.get_active() and not self._setting_toggle:
            self.direction = direction
            # What they download and what you download have little in common
            self.stats_page.filters.clear()

            if self.stats_return_filters is not None:
                self.stats_return_filters = {}

            selector_bar.call_when_there(self._refresh_after_selector)

    def on_period_selected(self, dropdown, _pspec):

        if not self._setting_toggle:
            self.set_period(self.get_periods()[dropdown.get_selected()][0])

    def set_period(self, period):

        self.period = period
        self._update_selectors()
        self._refresh_after_selector()

    def _refresh_after_selector(self):

        if self.page_id in {"history", "stats", "map"}:
            self.refresh()

    # The large map #

    def show_map(self):
        """From the map of Statistics, with the country that is chosen there. Back returns to it as it was."""

        filters = dict(self.stats_page.filters)
        self.stats_return_position = self.stats_page.get_scroll_position()

        if self.map_page is None:
            # Made when it's asked for: most of the times, it never is
            from pynicotine.gtkgui.sdmappage import MapPage  # pylint: disable=import-outside-toplevel

            self.map_page = MapPage(self)
            self.stack.add_named(self.map_page.widget, "map")

        self.map_page.return_to_view((False, filters.get("country")))
        self.show("map")
        self.stats_return_filters = filters

        if (chrome := getattr(self.users_view.window, "sd_chrome", None)) is not None:
            chrome.update_back_button()

    def on_map_toggled(self, button, _pspec, selector_bar, value):

        if button.get_active() and not self._setting_toggle:
            self.map_page.return_to_view((value == "artists", None))

            if value not in {"artists", self.direction}:
                self.direction = value
                # As in Statistics: what they download and what you download have little in common
                self.stats_return_filters = {}

            self._update_selectors()
            selector_bar.call_when_there(self._refresh_after_selector)

    # Profile #

    def _fill_profile(self):
        """On the left who you are, as a sheet; on the right your music and a glimpse of Statistics. What the window has
        left over stays under them."""

        clear_box(self.profile_box)
        left = self._build_profile_card(core.users.login_username or config.sections["server"]["login"] or "—")
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, hexpand=True)
        self._fill_music(right)

        if self.is_profile_stacked:
            self.profile_box.append(left)
            self.profile_box.append(right)
            return

        self._fill_stories(left, right)
        column = FixedColumn(left)
        column.set_valign(Gtk.Align.FILL)  # the card ends where the boxes on the right end
        self.profile_box.append(column)
        self.profile_box.append(right)

    def _fill_stories(self, left, right):
        """Both columns end at the same height: when the card on the left is taller, more fun facts. If it's taller
        still, the boxes on the right end before it, without a gap inside."""

        from pynicotine.gtkgui.sdstories import StoryList  # pylint: disable=import-outside-toplevel,cyclic-import

        scale = get_ui_scale()
        left_height = left.measure(Gtk.Orientation.VERTICAL, round(self.PROFILE_CARD_WIDTH * scale))[1]

        def get_missing():
            return left_height - right.measure(
                Gtk.Orientation.VERTICAL, round(self._get_music_width() * scale))[1]

        max_missing = StoryList.ROW_HEIGHT * scale / 2

        while self.stories is not None and get_missing() > max_missing and self.stories.show_more():
            pass

        right.set_valign(Gtk.Align.START if get_missing() > max_missing else Gtk.Align.FILL)

    def _fill_music(self, box):

        self.latest_covers.clear()
        summary = get_collection_summary(self._on_collection_read)
        box.append(self._build_collection_box(summary, MAX_LATEST_ROWS))
        box.append(self._build_glimpse())
        after_first_frame(self.widget, self._prepare_collection, self._prepare_collection)

    def _prepare_collection(self):
        if self.page_id == "profile" and self.stack.get_mapped():
            self.collection_page.prepare()

    # The card on the left #

    def point_at_picture(self):
        """You asked for your profile with it already in front of you."""
        sdhere.beat_inside(self.widget, "sd-identity-picture")

    def _build_profile_card(self, username):
        """Who you are and what others read."""

        merge_sections()
        left = _card(spacing=0)
        add_css_class(left, "sd-profile-left")
        add_css_class(left, "sd-own-sheet")
        left.set_size_request(self.PROFILE_CARD_WIDTH, -1)
        left.set_hexpand(False)

        # Round, as everywhere (the editor's square frame gives the same circle)
        from pynicotine.gtkgui.sdpicturedialog import PictureFrame  # pylint: disable=import-outside-toplevel

        is_editing = self.page_id == "edit"
        picture_path = config.sections["userinfo"]["pic"]
        picture_path = os.path.expandvars(picture_path) if picture_path else ""

        if not os.path.isfile(picture_path):
            picture_path = ""

        if picture_path:
            picture = Gtk.Picture.new_for_filename(picture_path)
            picture.set_can_shrink(True)
            picture.set_content_fit(Gtk.ContentFit.COVER)
            add_css_class(picture, "sd-profile-picture")
            frame = PictureFrame(picture, PICTURE_SIZE)
        else:
            frame = no_picture(username, size=PICTURE_SIZE)[0]

        add_css_class(frame, "sd-identity-picture")

        if is_editing:
            self.editor = ProfileEditor(self)

        if is_editing or not picture_path:
            # Without a picture yet, also outside of "Edit profile"
            frame = self._add_picture_button(frame, bool(picture_path))

        # Your name and, under it, lines of the same height, without icons
        identity = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        lines = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(lines, "sd-profile-lines")
        name_row = Gtk.Box(spacing=8)
        name_row.append(create_name_label(username))
        status = core.users.login_status if core.users is not None else UserStatus.OFFLINE
        status_text = {UserStatus.ONLINE: _("Online now"), UserStatus.AWAY: _("Away")}.get(status, _("Offline"))
        dot = Gtk.Box(valign=Gtk.Align.CENTER, tooltip_text=status_text)
        add_css_class(dot, "sd-status-dot")
        add_css_class(dot, {UserStatus.ONLINE: "sd-status-online", UserStatus.AWAY: "sd-status-away"}.get(
            status, "sd-status-offline"))
        name_row.append(dot)
        identity.append(name_row)
        identity.append(lines)

        # "Barcelona, Spain", as in someone else's profile. That you're online you already know: the dot says it, and
        # it's only written when you aren't
        from pynicotine.sdprofiletext import get_city  # pylint: disable=import-outside-toplevel

        country_code = core.users.countries.get(username) if core.users is not None else None
        country = core.network_filter.COUNTRIES.get(country_code) \
            if country_code and core.network_filter is not None else None
        place = ", ".join(part for part in ("" if is_editing else get_city(), country) if part)
        place = format_country(country_code, place) if country else place  # "🇪🇸 Barcelona, Spain"

        if status != UserStatus.ONLINE:
            place = f"{place} · {status_text}" if place else status_text

        if is_editing:
            lines.append(self.editor.build_city(place))
        elif place:
            lines.append(new_label(place, css_classes=("sd-t2",), wrap=True))

        lines.append(self._build_following_link())
        header = create_profile_header(frame, picture_path, username, identity)

        if not is_editing:
            header.add_overlay(self._create_edit_button())

        left.append(header)
        left.append(Gtk.Separator())

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, vexpand=True)
        add_css_class(body, "sd-profile-body")

        if is_editing:
            body.append(self.editor.sections_box)
        else:
            self._build_text_blocks(body)

        left.append(body)

        # At the foot, as the formats of the box beside it
        database = get_database()
        first_start = database.get_meta("first_start_at") if database is not None else None

        if first_start:
            left.append(Gtk.Separator())
            left.append(new_label(
                format_since(float(first_start)), css_classes=("sd-t2", "sd-profile-foot"), wrap=True))

        return left

    def _add_picture_button(self, frame, has_picture):
        """A round button at the edge of the picture, that opens its editor."""

        overlay = Gtk.Overlay(child=frame, halign=Gtk.Align.START)
        button = Gtk.Button(icon_name="sd-edit-symbolic" if has_picture else "sd-add-symbolic",
                            tooltip_text=_("Change the picture…") if has_picture else _("Add a picture"),
                            halign=Gtk.Align.END, valign=Gtk.Align.END)
        add_css_class(button, "sd-inline-badge")
        button.connect("clicked", self.on_choose_picture)
        overlay.add_overlay(button)
        return overlay

    def _build_following_link(self):
        """To Social › Users, those you follow: "You follow 2 users ›"."""

        num_following = len(self.users_view.get_following())

        if num_following:
            text = ngettext("You follow %(num)s user", "You follow %(num)s users", num_following) % {
                "num": humanize(num_following)}
        else:
            text = _("Not following anyone yet")

        # The same link as the other cards. Without a tooltip, that would only say it again over "Edit profile"
        self.following_link = self.create_link(text, self.users_view.show_following)
        self.following_link.set_halign(Gtk.Align.START)
        add_css_class(self.following_link, "sd-dash-link-start")
        label = full_text_when_cut(self.following_link.get_child().get_first_child())
        label.set_ellipsize(Pango.EllipsizeMode.END)
        label.set_wrap(True)
        label.set_lines(2)
        label.set_xalign(0)
        return self.following_link

    def _build_text_blocks(self, box):
        """What others read, as sections: About me, More about me, My rules (one ✓ per rule), Likes and Looking for. An
        empty section says what goes there and links to its card in "Edit profile"."""

        from pynicotine.sdprofiletext import get_profile_wishes  # pylint: disable=import-outside-toplevel
        from pynicotine.sdprofiletext import get_recommended  # pylint: disable=import-outside-toplevel
        from pynicotine.sdprofiletext import get_rules, get_sections  # pylint: disable=import-outside-toplevel

        sections_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20)
        description = unescape(config.sections["userinfo"]["descr"] or "").strip()

        # Without a title: right under your name, it's clear what it is
        section = _section(spacing=4)

        if description:
            section.append(long_text(description, is_open=self.is_about_open, on_toggled=self.on_about_toggled))
        else:
            section.append(self.text_with_link(_("Say who you are and what you like."), _("Write it"),
                                               lambda: self.show_edit_part("about")))

        sections_box.append(section)

        sections = get_sections()

        if sections:
            section = _section(spacing=4)
            section.append(section_header(_("More about me")))
            section.append(sections_grid(sections))
            sections_box.append(section)

        rules = get_rules()

        section = _section(spacing=4)
        section.append(section_header(_("My rules")))

        for rule in rules:
            section.append(rule_row(rule))

        if not rules:
            section.append(self.text_with_link(_("What you ask of those who download from you."),
                                               _("Add a rule"), lambda: self.show_edit_part("rules")))

        sections_box.append(section)

        likes = config.sections["interests"]["likes"]
        section = _section(spacing=8 if likes else 4)
        section.append(section_header(_("Likes")))

        if likes:
            section.append(create_likes(likes, self.covers, self.get_sheet_width())[0])
        else:
            section.append(self.text_with_link(_("Artists and genres you like."), _("Add some"),
                                               lambda: self.show_edit_part("likes")))

        sections_box.append(section)

        wishes = get_profile_wishes()

        if wishes:
            section = _section(spacing=8)
            section.append(section_header(_("Looking for"), _("From your Wishes")))
            section.append(chips(wishes))
            sections_box.append(section)

        recommended = get_recommended()
        section = _section(spacing=8 if recommended else 4)
        section.append(section_header(_("Albums I recommend")))

        if recommended:
            section.append(self.build_recommended())
        else:
            section.append(self.text_with_link(_("Choose up to five."), _("Add some"), self.on_add_recommended))

        sections_box.append(section)

        box.append(sections_box)

    @staticmethod
    def text_with_link(text, link_text, callback):
        """"Say who you are and what you like. Write it": a grey phrase and a link, on one line while they fit."""

        flow = FlowRow(column_spacing=4, row_spacing=0,
                       max_children_per_line=2, min_children_per_line=1, homogeneous=False,
                       halign=Gtk.Align.START)
        add_css_class(flow, "sd-profile-empty-section")
        flow.append(Gtk.FlowBoxChild(child=new_label(text, css_classes=("sd-t2",), wrap=True), focusable=False,
                                     halign=Gtk.Align.START))
        link = Gtk.Button(label=link_text, valign=Gtk.Align.BASELINE)
        add_css_class(link, "flat")
        add_css_class(link, "sd-link")
        add_css_class(link, "sd-inline-link")
        link.connect("clicked", lambda *_args: callback())
        flow.append(Gtk.FlowBoxChild(child=link, focusable=False, halign=Gtk.Align.START))
        return flow

    def show_edit_part(self, part):
        """Opens "Edit profile" with one part ready to write (the links of the empty sections)."""

        self.show("edit")
        idle_add(self._open_edit_part, part)

    def _open_edit_part(self, part):

        if self.editor is None:
            return False

        if part == "about":
            self.editor.about.open()
        elif part == "rules":
            self.editor.on_add_rule()
        elif part == "likes":
            self.editor.like_field.open()

        return False

    # The boxes on the right #

    @staticmethod
    def create_dash_box(title, controls=(), note=""):
        """A card with its 48 px header: the title, what is said of it in gray ("34 min") and, at the right, its
        controls. The title is the step between the one of the page (28) and the text (14). In Statistics, where the
        cards are in groups, the group has that step instead."""

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(box, "sd-card")
        add_css_class(box, "sd-dash-box")

        header = Gtk.Box(spacing=12)
        add_css_class(header, "sd-dash-header")
        header.append(new_label(title, css_classes=("sd-large-strong",), hexpand=True))

        if note:
            OwnProfileView.add_header_note(header, note)

        for control in controls:
            control.set_valign(Gtk.Align.CENTER)
            header.append(control)

        box.append(header)
        return box

    @staticmethod
    def add_header_note(header, note):
        """Beside the title, not at the other end."""

        title_label = header.get_first_child()
        title_label.set_hexpand(False)
        title_label.set_ellipsize(Pango.EllipsizeMode.NONE)
        note_label = full_text_when_cut(
            new_label(note, css_classes=("sd-t2", "sd-small", "sd-dash-note"), hexpand=True))
        header.insert_child_after(note_label, title_label)
        return note_label

    @staticmethod
    def create_link(text, callback):
        """"All your history ›": a link with its chevron, at the right of a header."""

        content = Gtk.Box(spacing=4)
        content.append(Gtk.Label(label=text))
        content.append(Gtk.Image(icon_name="sd-chevron-right-symbolic", valign=Gtk.Align.CENTER))
        button = Gtk.Button(child=content)
        add_css_class(button, "flat")
        add_css_class(button, "sd-link")
        add_css_class(button, "sd-dash-link")
        button.connect("clicked", lambda *_args: callback())
        return button

    def on_about_toggled(self, is_open):
        self.is_about_open = is_open

    def get_sheet_width(self):
        """Of the text of the card on the left, in px of the screen."""

        width = self.profile_width if self.is_profile_stacked else self.PROFILE_CARD_WIDTH
        return round((width - 32) * get_ui_scale())

    def _get_music_width(self):
        return self.profile_width - (0 if self.is_profile_stacked else self.PROFILE_CARD_WIDTH + 12)

    def on_profile_width(self, width):
        """The window is wider or narrower: the pieces go in the columns that fit."""

        self.profile_width = width / get_ui_scale()
        is_stacked = self.profile_width < self.STACKED_WIDTH

        if is_stacked != self.is_profile_stacked:
            self.is_profile_stacked = is_stacked
            self.profile_box.set_orientation(Gtk.Orientation.VERTICAL if is_stacked else Gtk.Orientation.HORIZONTAL)

            if self.page_id == "profile":
                self._fill_profile()
            elif self.page_id == "edit":
                self.on_edit_undone()

            return GLib.SOURCE_REMOVE

        for cover in self.latest_covers:
            cover.set_size(self._get_cover_size())

        return GLib.SOURCE_REMOVE

    @staticmethod
    def _cell_flyout(content, popover_content):
        """A number that opens a flyout (Fluent's Flyout) with the whole list, as "Artists" and "Formats"."""

        popover = Gtk.Popover(child=popover_content)
        add_css_class(popover, "sd-dash-flyout")
        button = Gtk.MenuButton(child=content, popover=popover, always_show_arrow=False)
        add_css_class(button, "flat")
        add_css_class(button, "sd-dash-cell")
        return button

    def fill_empty_activity(self, box, direction, period, has_transfers, show_all_time):
        """No upload (or download) in the period, or not one yet: what will be here, and how to go on."""

        is_up = direction == "up"
        title = ""

        if has_transfers and direction == "played":
            title = {
                "7": _("You haven't listened to anything in the last 7 days"),
                "30": _("You haven't listened to anything in the last 30 days")
            }.get(period.period_id, _("You haven't listened to anything in the last year"))

        elif has_transfers:
            title = {
                "7": _("Nobody has downloaded anything from you in the last 7 days") if is_up
                else _("You haven't downloaded anything in the last 7 days"),
                "30": _("Nobody has downloaded anything from you in the last 30 days") if is_up
                else _("You haven't downloaded anything in the last 30 days")
            }.get(period.period_id, _("Nobody has downloaded anything from you in the last year") if is_up
                  else _("You haven't downloaded anything in the last year"))

        if has_transfers:
            button = Gtk.Button(label=_("Show everything"))
            button.connect("clicked", lambda *_args: show_all_time())
            text = (_("But you did listen to music before that.") if direction == "played"
                    else _("But there is activity from before."))
            self.fill_empty_box(box, "sd-history-symbolic", title, text, button, is_large=True)
            return

        if is_up:
            button = Gtk.Button(child=self._icon_and_label("sd-shared-folder-symbolic", _("See what you share")))
            button.connect("clicked", lambda *_args: self.show_shares())
            self.fill_empty_box(box, "sd-arrow-upload-symbolic", _("Nobody has downloaded anything from you yet"),
                                "", button, is_large=True)
            return

        button = Gtk.Button(child=self._icon_and_label("sd-search-symbolic", _("Search for music")))
        button.connect("clicked", self.on_search_music)
        self.fill_empty_box(box, "sd-arrow-download-symbolic", _("You haven't downloaded anything yet"), "",
                            button, is_large=True)

    def on_search_music(self, *_args):

        window = self.users_view.window
        self.users_view.hide_own_profile()
        window.change_main_page(window.search_page)
        window.search_entry.grab_focus()

    def fill_empty_box(self, content, icon_name, title, text, button=None, is_large=False):
        """An empty box says what is missing and, only if it can't be seen, why; the button is the way out. Large in
        the main box of a page, as in StateView."""

        state = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, halign=Gtk.Align.CENTER,
                        valign=Gtk.Align.CENTER, vexpand=True)
        add_css_class(state, "sd-dash-empty")

        if is_large:
            add_css_class(state, "sd-state-large")

        icon = Gtk.Image(icon_name=icon_name, halign=Gtk.Align.CENTER)
        add_css_class(icon, "sd-empty-icon")
        state.append(icon)
        state.append(new_label(title, css_classes=("sd-empty-title",), xalign=0.5, ellipsize=False))

        if text:
            text_label = new_label(text, css_classes=("sd-empty-text",), xalign=0.5, wrap=True)
            text_label.set_justify(Gtk.Justification.CENTER)
            state.append(readable_text(text_label, centred=True))

        if button is not None:
            button.set_halign(Gtk.Align.CENTER)
            button.set_margin_top(8)
            state.append(button)

        content.append(state)

    # Statistics #

    def _build_glimpse(self):
        """How much you've given since the first day, how far it got and which artists people want most. The fun facts
        of today, only where there's room for them. Nobody else sees it."""

        from pynicotine.gtkgui.sdglimpse import Glimpse  # pylint: disable=import-outside-toplevel,cyclic-import
        from pynicotine.gtkgui.sdstories import StoryList  # pylint: disable=import-outside-toplevel,cyclic-import

        statistics = self.source.get_statistics("up")
        uploads = statistics.transfers
        down_statistics = self.source.get_statistics("down")
        downloads = down_statistics.transfers
        has_any = bool(uploads or downloads)
        # What there is of: with only downloads, everything is about them
        direction = "down" if downloads and not uploads else "up"
        self._awaited_directions = {name for name, transfers in (("up", uploads), ("down", downloads))
                                    if not transfers}

        # The page says the same as the box: everything. In "Edit profile", as your collection: nowhere to go
        box = self._create_summary_box(
            _("Your statistics"), _("Since the first day") if has_any else "", _("Show statistics"),
            None if self.page_id == "edit" else lambda: self._open_statistics(direction=direction, period="all"))
        add_css_class(box, "sd-glimpse-box")

        if has_any:
            box.append(Glimpse(statistics, uploads, self.covers, None if self.page_id == "edit" else partial(
                self._open_statistics, period="all"), downloads))

            if direction == "down":
                statistics = down_statistics

            period = self.source.get_period(self.STORIES_PERIOD)
            self.stories = StoryList(self, self.covers, has_click=self.page_id != "edit")
            self.stories.fill(statistics, statistics.get_period_transfers(period), period.today, direction == "up",
                              self.source.is_reading(direction, period))
            self.stories.widget.set_visible(False)  # until there's room for one
            box.append(self.stories.widget)
            return box

        self.stories = None
        text = (_("No download has finished yet") if core.downloads.transfers
                else _("There are no uploads or downloads yet"))
        content = Gtk.Box(spacing=12)
        add_css_class(content, "sd-dash-latest")
        icon = Gtk.Image(icon_name="sd-fl-data-histogram-symbolic", valign=Gtk.Align.CENTER)
        add_css_class(icon, "sd-dash-line-icon")
        content.append(icon)
        content.append(card_text(new_label(text, css_classes=("sd-t2",), wrap=True)))
        box.append(content)
        return box

    def show_denied(self):
        """From Statistics: the same requests its number counts, also when the page is filtered by a user."""
        self.show_history_from_stats(only_refused=True)

    def show_history_from_stats(self, only_refused=False):
        """What Statistics is about, file by file: the same side, period and user. Back returns to it as it was.
        (History can't be filtered by the rest: an artist, a country…)"""

        filters = dict(self.stats_page.filters)
        self.history_user = filters.get("username")
        self.history_filter = self.history_user or ""
        self.history_only_refused = only_refused
        self.show("history", direction="up" if only_refused else None)
        self.stats_return_filters = filters

    # Your music #

    def _create_summary_box(self, title, numbers, tooltip, on_click):
        """The boxes on the right, with the same header: the title and how much there is. The title, with its "›", opens
        the whole page (on_click, None if it can't be opened now)."""

        box = self.create_dash_box(title)
        header = box.get_first_child()
        title_label = header.get_first_child()
        title_label.set_ellipsize(Pango.EllipsizeMode.NONE)

        if numbers:
            self.add_header_note(header, numbers)

        if on_click is not None:
            title_label.set_hexpand(False)
            header.remove(title_label)
            header.prepend(self._create_title_button(title_label, tooltip, on_click))

        return box

    @staticmethod
    def _create_title_button(title_label, tooltip, on_click):
        """"Your collection ›": a title that opens its page. The "›" is always there: with the pointer elsewhere, it's
        what says that it can be clicked."""

        content = Gtk.Box(spacing=8)
        content.append(title_label)
        content.append(Gtk.Image(icon_name="sd-chevron-right-symbolic", valign=Gtk.Align.CENTER))
        button = Gtk.Button(child=content, tooltip_text=tooltip, halign=Gtk.Align.START, valign=Gtk.Align.CENTER)
        add_css_class(button, "flat")
        add_css_class(button, "sd-title-button")
        button.connect("clicked", lambda *_args: on_click())
        return button

    def build_recommended(self):
        """The albums you recommend, small and in one line: they're for the others, that see them large. Their name is
        in the tooltip. While you edit, each has its ✕."""

        from pynicotine.sdprofiletext import get_recommended  # pylint: disable=import-outside-toplevel

        summary = get_collection_summary(self._on_collection_read)
        line = Gtk.Box(spacing=8)
        self.collection_page.add_actions(line)
        self.recommended_covers.clear()

        for folder_path, folder_title in get_recommended():
            # While your files are being counted, or without music in it, the initial of its name
            album, title, artist = (
                summary and get_collection_album(folder_path, summary)) or (None, folder_title, None)
            artist = _("Various artists") if artist == "" else artist
            cover = Cover(self.RECOMMENDED_SIZE)
            self.recommended_covers.append(cover)

            if album is not None:
                item = AlbumItem(album.folder_path, album, title, artist or "—", "", None)
                cover.set_initial(item.initial)
                cover.show_album(item.key, album, self.covers)
            else:
                cover.set_initial(title)

            button = Gtk.Button(child=cover, valign=Gtk.Align.START,
                                tooltip_text="\n".join(part for part in (title, artist) if part))
            add_css_class(button, "flat")
            add_css_class(button, "sd-dash-album")

            if self.page_id != "edit":
                button.connect("clicked", lambda _button, path=folder_path: self._open_album(path))
                add_context_click(button, partial(self._popup_album_menu, button, folder_path))
                line.append(button)
                continue

            # Nothing here leads away while you edit
            button.set_focusable(False)
            overlay = Gtk.Overlay(child=button)
            overlay.add_overlay(remove_cover_button(
                lambda _button, path=folder_path: self.on_remove_recommended(path)))
            line.append(overlay)

        return line

    def create_add_recommended(self):

        button = Gtk.Button(child=self._icon_and_label("sd-add-symbolic", _("Add an album…")), halign=Gtk.Align.START)
        add_css_class(button, "flat")
        add_css_class(button, "sd-inline-add")
        button.connect("clicked", self.on_add_recommended)
        return button

    # Your collection #

    def _build_collection_box(self, summary, num_rows):
        """Your collection: how large it is, the last albums you added and the formats."""

        has_music = summary is not None and summary["files"]
        on_click = None

        # In "Edit profile", nothing here is edited, and nothing leads away
        if self.page_id != "edit" and (has_music or collection_pending()):
            on_click = partial(self.show, "collection")

        box = self._create_summary_box(
            _("Your collection"), self._get_collection_numbers(summary) if has_music else "", _("Show collection"),
            on_click)
        box.set_vexpand(True)

        if not has_music:
            if summary is None and collection_pending():
                note = new_label(_("Counting your shared files…"), css_classes=("sd-t2",))
                note.set_margin_start(16)
                note.set_margin_top(12)
                box.append(note)
                return box

            self.fill_empty_collection(box)
            return box

        if summary["latest"]:
            albums = [(album.folder_path, album, title, artist) for album, title, artist in summary["latest"]]
            content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            add_css_class(content, "sd-dash-latest")
            content.append(new_label(_("The latest ones you added"), css_classes=("sd-t2", "sd-small")))
            content.append(self._build_covers(albums, num_rows))
            box.append(content)

        formats_row = self._build_formats_row(summary["formats"])
        formats_row.set_vexpand(True)
        formats_row.set_valign(Gtk.Align.END)
        box.append(formats_row)
        return box

    def fill_empty_collection(self, box, is_large=False):
        """Nothing shared yet, on your profile and in "Your collection"."""

        if core.shares is not None and core.shares.file_path_index:
            self.fill_empty_box(box, "sd-fl-library-symbolic", _("No music files"),
                                _("There are no songs in the folders you share."), is_large=is_large)
            return

        add_button = Gtk.Button(label=_("Add a folder…"))

        if self.page_id != "edit":
            # "Done" is the main one there
            add_css_class(add_button, "suggested-action")

        add_css_class(add_button, "sd-empty-button")
        add_button.connect("clicked", self.on_add_shared_folder)
        self.fill_empty_box(box, "sd-fl-library-symbolic", _("You don't share anything yet"),
                            _("On Soulseek, those who share can download."), add_button, is_large=is_large)

    @staticmethod
    def get_collection(on_read):
        return get_collection_summary(on_read)

    @staticmethod
    def is_reading_collection():
        return collection_pending()

    @staticmethod
    def get_reading_progress():
        return get_collection_progress()

    @staticmethod
    def _get_collection_numbers(summary):
        """How large it is: "208 albums · 451 other songs · 98.4 GB". Without any album, "451 songs"."""

        numbers = []

        # Not there while the tags are read
        if summary.get("num_albums"):
            numbers.append(ngettext("%(num)s album", "%(num)s albums", summary["num_albums"]) % {
                "num": humanize(summary["num_albums"])})

        if summary.get("num_loose"):
            text = (ngettext("%(num)s other song", "%(num)s other songs", summary["num_loose"]) if numbers
                    else ngettext("%(num)s song", "%(num)s songs", summary["num_loose"]))
            numbers.append(text % {"num": humanize(summary["num_loose"])})

        if not numbers:
            numbers.append(ngettext("%(num)s file", "%(num)s files", summary["files"]) % {
                "num": humanize(summary["files"])})

        numbers.append(human_size(summary["bytes"]))
        return " · ".join(numbers)

    def _build_covers(self, albums, num_rows):
        """Albums by their cover: [(folder, album, title, artist)]. A click opens them in "Your collection", and their
        menu is the same as there."""

        grid = Gtk.Grid(column_homogeneous=True, column_spacing=12, row_spacing=12, valign=Gtk.Align.START)
        self.collection_page.add_actions(grid)
        albums = albums[:num_rows * LATEST_COLUMNS]

        for index in range(max(LATEST_COLUMNS, len(albums))):
            row, column = divmod(index, LATEST_COLUMNS)

            if index >= len(albums):
                grid.attach(Gtk.Box(hexpand=True), column, row, 1, 1)  # with fewer, the covers don't get larger
                continue

            folder_path, album, title, artist = albums[index]
            full_artist = _("Various artists") if artist == "" else artist or "—"
            artist = VARIOUS if artist == "" else full_artist
            cell = AlbumCell(self._get_cover_size())
            cell.cover.can_shrink = True
            self.latest_covers.append(cell.cover)
            cell.labels[-1].set_visible(False)

            if album is not None:
                cell.show_item(AlbumItem(album.folder_path, album, title, artist, "", None), self.covers, False, False)
            else:
                cell.labels[0].set_label(title)
                cell.labels[1].set_label(artist)

            added = as_line_start(format_when(album.added_at)) if album is not None else ""
            button = Gtk.Button(child=cell, hexpand=True, valign=Gtk.Align.START,
                                tooltip_text="\n".join(part for part in (title, full_artist, added) if part))
            add_css_class(button, "flat")
            add_css_class(button, "sd-dash-album")

            if self.page_id == "edit":
                # Nothing here leads away while you edit
                button.set_can_target(False)
                button.set_focusable(False)
            else:
                button.connect("clicked", lambda _button, path=folder_path: self._open_album(path))
                add_context_click(button, partial(self._popup_album_menu, button, folder_path))

            grid.attach(button, column, row, 1, 1)

        return grid

    def _open_album(self, folder_path):
        """A folder that isn't one album, such as some loose songs, only has a place in Shared folders."""

        if not self.collection_page.show_folder(folder_path):
            self.show_shares(folder_path)

    def _popup_album_menu(self, button, folder_path, pos_x, pos_y):
        return self.collection_page.popup_item_menu(
            button, self.collection_page.get_folder_album(folder_path), pos_x, pos_y)

    def _get_cover_size(self):
        """As wide as its column."""

        width = self._get_music_width() - 2 - 2 * 16
        return max(0, int((width - (LATEST_COLUMNS - 1) * 12) / LATEST_COLUMNS))

    def _build_formats_row(self, formats):
        """How much of your music is in each format, in one line. A click opens the whole list."""

        total = sum(count for _name, count in formats)
        content = Gtk.Box(spacing=12)
        add_css_class(content, "sd-dash-formats")
        content.append(new_label(_("Formats"), css_classes=("sd-t2", "sd-small"), ellipsize=False))

        if not total:
            content.append(new_label(_("No music files"), css_classes=("sd-t2", "sd-small")))
            return content

        def percent(count):
            return format_percent(count, total)

        shown = [(name, percent(count)) for name, count in formats[:2]]
        others = sum(count for _name, count in formats[2:])
        texts = Gtk.Box(spacing=8)

        for name, value in shown:
            part = Gtk.Box(spacing=4)
            part.append(new_label(value, css_classes=("sd-stats-strong", "sd-small"), ellipsize=False))
            part.append(new_label(name, css_classes=("sd-t2", "sd-small"), ellipsize=False))
            texts.append(part)

        if others:
            value = percent(others)
            before, value, after = (_("%s others") % value).partition(value)
            part = Gtk.Box(spacing=4)

            for text, css_class in ((before, "sd-t2"), (value, "sd-stats-strong"), (after, "sd-t2")):
                if text.strip():
                    part.append(new_label(text.strip(), css_classes=(css_class, "sd-small"), ellipsize=False))

            texts.append(part)

        content.append(texts)

        if not others:
            # It's all in the line: nothing more to open
            add_css_class(content, "sd-dash-formats-cell")
            return content

        texts.append(opens_icon())
        flyout = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        flyout.append(new_label(_("Your music files by format"), css_classes=("sd-list-strong",)))
        grid = Gtk.Grid(column_spacing=12, row_spacing=6)

        for row_num, (name, count) in enumerate(formats):
            grid.attach(new_label(name), 0, row_num, 1, 1)
            level = _bar(count / total)
            level.set_size_request(120, -1)
            grid.attach(level, 1, row_num, 1, 1)
            grid.attach(new_label(percent(count), xalign=1, css_classes=("sd-t2",), ellipsize=False), 2, row_num, 1, 1)
            grid.attach(new_label(ngettext("%(num)s file", "%(num)s files", count) % {"num": humanize(count)},
                                  xalign=1, css_classes=("sd-t2",), ellipsize=False), 3, row_num, 1, 1)

        flyout.append(grid)
        cell = self._cell_flyout(content, flyout)
        add_css_class(cell, "sd-dash-formats-cell")
        return cell

    def _on_collection_read(self):

        if self.page_id in {"profile", "edit"} and self.widget.get_mapped():
            self.refresh()

    def show_shares(self, folder_path=None):
        """The Shares section, or one of its folders or files."""

        window = self.users_view.window
        self.users_view.hide_own_profile()
        window.change_main_page(window.myshares.page)

        if folder_path is not None:
            window.myshares.show_item(folder_path)

        # Back returns here, not to the folder that was open there the last time
        window.myshares.back_history.clear()

    def on_add_shared_folder(self, *_args):

        window = self.users_view.window
        self.users_view.hide_own_profile()
        window.change_main_page(window.myshares.page)
        window.myshares.on_add_folder()

    # History #

    def on_edit_profile(self, *_args):
        self.show("edit")
        self.done_button.grab_focus()  # the one that was pressed isn't there now

    # Edit profile #

    def on_edit_done(self, *_args):

        self._leave_page()

        if self.page_id == "profile" and self.edit_button is not None:
            self.edit_button.grab_focus()

    def _create_edit_button(self):
        """A pencil at the corner of the block that it edits, the picture too."""

        self.edit_button = Gtk.Button(icon_name="sd-edit-symbolic", tooltip_text=_("Edit profile"),
                                      halign=Gtk.Align.END, valign=Gtk.Align.START)
        add_css_class(self.edit_button, "sd-profile-edit")
        self.edit_button.connect("clicked", self.on_edit_profile)
        return self.edit_button

    def _create_edit_buttons(self):
        """While you edit, at the right of the title: how others see you, and "Done"."""

        self.seen_by_others = SeenByOthersFlyout(self)
        preview_button = create_flyout_button(
            "sd-eye-symbolic", _("How others see you"), self.seen_by_others, self.seen_by_others.update)
        self.edit_buttons = (preview_button,)

        for button in self.edit_buttons:
            self.toolbar.append(button)

        self.edit_button = None  # with the header of the profile
        self.done_button = Gtk.Button(label=_("Done"), valign=Gtk.Align.CENTER)
        add_css_class(self.done_button, "suggested-action")
        self.done_button.connect("clicked", self.on_edit_done)
        self.toolbar.append(self.done_button)

    def _fit_edit_buttons(self):

        if not self.toolbar_width or self.page_id != "edit":
            return

        for is_shown in (True, False):
            for button in self.edit_buttons:
                button.sd_label.set_visible(is_shown)
                button.set_tooltip_text(None if is_shown else button.sd_label.get_label())

            if self.toolbar.measure(Gtk.Orientation.HORIZONTAL, -1)[1] <= self.toolbar_width:
                break

    def _close_editor(self, *_args):
        """What's being written is saved."""

        if self.editor is not None:
            editor, self.editor = self.editor, None
            editor.commit()

    def _fill_edit(self):
        """The same page as your profile, with the card on the left ready to be edited. Once there, only the boxes on
        the right are made again: a field you're writing in stays as it is."""

        if self.editor is None:
            clear_box(self.profile_box)
            card = self._build_profile_card(core.users.login_username or config.sections["server"]["login"] or "—")
            self.editor.widget = card
            self.edit_music_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, hexpand=True)

            if not self.is_profile_stacked:
                card = FixedColumn(card)
                card.set_valign(Gtk.Align.FILL)

            self.profile_box.append(card)
            self.profile_box.append(self.edit_music_box)

        self.editor.update_recommended()
        clear_box(self.edit_music_box)
        self._fill_music(self.edit_music_box)

        if not self.is_profile_stacked:
            self._fill_stories(self.editor.widget, self.edit_music_box)

    def on_edit_undone(self):
        """Something came back, or the page has another shape: made again from what's saved."""

        if self.page_id == "edit":
            self._close_editor()

        if self.page_id in {"profile", "edit"}:
            self.refresh()

    def build_text_preview(self, text):
        """What the other programs show: the same text they get."""

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(card, "sd-card")
        add_css_class(card, "sd-profile-card")
        card.append(readable_text(new_label(text, wrap=True)))
        return card

    def build_preview(self, username, text, likes):
        """The card others see, built by the view of other people's profiles with the text they get."""

        picture_path = os.path.expandvars(config.sections["userinfo"]["pic"] or "")
        picture = None

        if picture_path and os.path.isfile(picture_path):
            picture = Gtk.Picture.new_for_filename(picture_path)
            picture.set_can_shrink(True)
            picture.set_content_fit(Gtk.ContentFit.COVER)
            picture.sd_key = (picture_path, os.path.getmtime(picture_path))
            picture.sd_source = picture_path
            add_css_class(picture, "sd-profile-picture")

        return self.users_view.person_profile.build_preview(
            username, text, likes, core.users.login_status, picture)

    def save_like(self, key, name, is_added):
        """One more of your Likes on Soulseek, or one less."""

        # pylint: disable-next=import-outside-toplevel
        from pynicotine.gtkgui.sddiscover import DiscoverPage, remove_like

        discover_page = self.users_view.discover_page

        if is_added:
            DiscoverPage.add_like(name)
        elif discover_page is not None:
            discover_page.on_remove_artist(None, key)
        else:
            remove_like(key)

        config.write_configuration()

    def on_add_recommended(self, *_args):
        """By their cover, among the albums of your collection. Without any, the folder chooser."""

        from pynicotine.gtkgui.sdalbumpicker import AlbumPicker  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets.filechooser import FolderChooser  # pylint: disable=import-outside-toplevel
        from pynicotine.sdprofiletext import get_recommended  # pylint: disable=import-outside-toplevel
        from pynicotine.sdprofiletext import get_shared_folder_roots  # pylint: disable=import-outside-toplevel

        application = self.users_view.window.application

        if self.collection_page.items[ALBUMS] if self.collection_page.load_items() else self.is_reading_collection():
            AlbumPicker(application, self, [path for path, _title in get_recommended()],
                        self.on_recommended_picked).present()
            return

        roots = get_shared_folder_roots()
        FolderChooser(
            application=application,
            title=_("Albums I recommend"),
            initial_folder=roots[0] if roots else None,
            callback=self.on_recommended_folder_selected
        ).present()

    def on_recommended_picked(self, folder_paths):

        if self.page_id == "edit":
            # The button that opened it goes away when the page is made again
            self.done_button.grab_focus()

        save_settings(self, {"profile_recommended": folder_paths})
        self.refresh()

    def on_remove_recommended(self, folder_path):

        paths = [path for path in config.sections["souldigger"]["profile_recommended"]
                 if os.path.normpath(path) != os.path.normpath(folder_path)]

        # The ✕ goes away with its album
        self.done_button.grab_focus()

        save_settings(self, {"profile_recommended": paths})
        self.refresh()

    def on_recommended_folder_selected(self, selected, _data):

        # The folder chooser gives a list of paths, never a single one
        from pynicotine.sdprofiletext import add_recommended  # pylint: disable=import-outside-toplevel

        recommended = list(config.sections["souldigger"]["profile_recommended"])
        result = add_recommended(selected, recommended)

        if result == "not_shared":
            show_not_shared(self.users_view.window.application)
            return

        if result == "added":
            save_settings(self, {"profile_recommended": recommended})

        self.refresh()

    def on_open_wishes(self, *_args):
        self.users_view.hide_own_profile()
        self.users_view.window.search.show_wishes()

    @staticmethod
    def _icon_and_label(icon_name, text):

        content = Gtk.Box(spacing=8)
        content.append(Gtk.Image(icon_name=icon_name))
        content.append(Gtk.Label(label=text))
        return content

    def on_choose_picture(self, *_args):

        # The editor cuts a small copy to the shape of the profile
        from pynicotine.gtkgui.sdpicturedialog import edit_profile_picture  # pylint: disable=import-outside-toplevel
        edit_profile_picture(self.users_view.window.application, self.on_edit_undone)

    # History #

    def _fill_history(self):

        release_children(self.history_box)
        self.history_box.append(self._build_history_list(self.data, self.direction == "up"))

    def _update_history_values(self):
        """The numbers beside the title count who or what it's searched by. "Only denied" doesn't change them: one of
        them is already how many were denied, and the others would be zero."""

        data = self.data

        if self.history_filter.strip():
            data = HistoryData([row for row in data.rows if self._matches_history_search(row)], self.direction,
                               self.data.tags)

        parts = [
            ngettext("%(num)s file", "%(num)s files", data.num_files) % {"num": humanize(data.num_files)},
            human_size(data.num_bytes),
            ngettext("%(num)s user", "%(num)s users", data.num_people) % {"num": humanize(data.num_people)}
        ]

        if self.direction == "up" and data.num_refused:
            parts.append(ngettext("%(num)s denied", "%(num)s denied", data.num_refused) % {
                "num": humanize(data.num_refused)})

        elif self.direction == "down" and data.num_albums:
            parts.append(ngettext("%(num)s album", "%(num)s albums", data.num_albums) % {
                "num": humanize(data.num_albums)})

        self.history_numbers.set_label(" · ".join(parts) if data.rows else "")

    def _build_history_list(self, data, is_up):

        card = _card(spacing=0)
        card.set_hexpand(True)
        card.set_vexpand(True)
        add_css_class(card, "sd-profile-history")
        add_css_class(card, "sd-headed")

        header = Gtk.Box(spacing=12, margin_start=16, margin_end=12, margin_top=8, margin_bottom=8)
        texts = Gtk.Box(spacing=12, hexpand=True)
        texts.append(new_label(_("All Uploads") if is_up else _("All Downloads"),
                               css_classes=("sd-box-title",), ellipsize=False))
        self.history_numbers = full_text_when_cut(new_label(css_classes=("sd-t2",), hexpand=True))
        texts.append(self.history_numbers)
        stand_on_line(texts)
        header.append(texts)

        # As wide as what it says, like the field of "Your collection"
        self.history_entry = search_entry = Gtk.SearchEntry(
            placeholder_text=_("Search for a user or a file"), text=self.history_filter, max_width_chars=1)
        add_css_class(search_entry, "sd-panel-search")
        search_entry.set_size_request(200, -1)

        # "Denied files" on Statistics opens here with only those; a toggle shows everything again
        refused_button = Gtk.ToggleButton(label=_("Only denied"), active=self.history_only_refused and is_up,
                                          valign=Gtk.Align.CENTER, visible=is_up)
        add_css_class(refused_button, "sd-quiet-toggle")
        header.append(refused_button)
        header.append(search_entry)
        card.append(header)

        self.history_list = HistoryList(
            self.users_view.window.application, data.rows, is_up, describe_result, format_when,
            self._history_file_text, self._setup_history_name)
        search_entry.connect("search-changed", self.on_history_filter_changed)
        refused_button.connect("toggled", self.on_history_refused_toggled)
        self._update_history_list()
        self._update_history_values()

        if data.rows:
            card.append(self.history_list)
        else:
            # It won't be put anywhere
            release_page(self.history_list)

            # The empty state of every other box, under the line that the titles of the columns draw otherwise
            card.append(Gtk.Separator())
            empty = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, vexpand=True)
            self.fill_empty_box(empty, "sd-history-symbolic", _("Nothing in this period"), "", is_large=True)
            card.append(empty)

        return card

    def _setup_history_name(self, label):
        _show_ban_in_name(label)
        self._ban_signs.append(label)

    def _update_history_list(self):

        only_refused = self.history_only_refused and self.direction == "up"
        self.history_list.update(
            is_shown=lambda row: not only_refused or row["result"] in REFUSED_RESULTS,
            matches=self._matches_history_search, is_searching=bool(self.history_filter.strip()))

    def _matches_history_search(self, row):

        if self.history_user is not None:
            return row["username"] == self.history_user

        text = self.history_filter.strip().lower()
        return not text or text in row["username"].lower() or text in row["virtual_path"].lower()

    def on_history_refused_toggled(self, button):
        self.history_only_refused = button.get_active()
        self._update_history_list()

    def is_writing(self):
        """The focus is in a field that is open in "Edit profile"."""

        root = self.widget.get_root()
        focus = root.get_focus() if root is not None else None
        return self.page_id == "edit" and focus is not None and is_in_open_field(focus)

    def clear_search(self):
        """Esc: first what you searched for, then the page. The name that History was opened with isn't a search."""

        if self._is_reviewing_pictures():
            # Its field isn't in sight
            return False

        if self.page_id == "collection":
            return clear_text(self.collection_page.search_entry)

        if self.page_id == "history" and self.history_entry.get_text() != (self.history_user or ""):
            return clear_text(self.history_entry)

        return False

    def focus_search(self):
        """Ctrl+F: the field of the list you have open. False if the page has none."""

        entry = {"collection": self.collection_page.search_entry, "history": self.history_entry}.get(self.page_id)

        # Nothing shared yet, or the pictures of the artists are being reviewed: there's no field in sight
        return entry is not None and entry.get_mapped() and entry.grab_focus()

    def on_history_filter_changed(self, entry):

        if entry.get_text() != self.history_filter:
            # Typed: it searches in all the names and files again
            self.history_user = None

        self.history_filter = entry.get_text()
        self._update_history_list()
        self._update_history_values()

    @staticmethod
    def _history_file_text(virtual_path):
        """The file with its folder ("Aphex Twin - Xtal.flac", "Bootlegs/Live 1996.flac"): the file name alone ("01 -
        Track.flac") says little."""

        parts = _split_path(virtual_path)

        if not parts:
            return virtual_path

        file_name = parts[-1]
        artist, album = _artist_and_album_from_path(virtual_path)

        if artist and not artist.startswith("@@") and artist.lower() not in file_name.lower():
            return f"{artist} - {file_name}"

        if not artist and album and not album.startswith("@@"):
            return f"{album}/{file_name}"

        return file_name

    # Menus #

    @staticmethod
    def append_menu_item(menu, text, name, action, label=None):
        """A menu item about something with a name ("Search for “%s”"), with the icon of its command."""

        item = Gio.MenuItem.new(label or (text % name if "%s" in text else text), None)
        item.set_action_and_target_value(action, GLib.Variant("s", name))

        if (icon_name := get_menu_icon(text)) is not None:
            item.set_icon(Gio.ThemedIcon.new(icon_name))

        menu.append_item(item)

    def create_item_menu(self, term, users=(), is_up=False):
        """Search, and see who it came from or went to. No "Add to Wishes": these are records you already have,
        downloaded or shared, and a wish is a record you want."""

        menu = Gio.Menu()
        self.append_menu_item(menu, _("Search for “%s”"), term, "sdstats.search")

        for username in list(users)[:3]:
            text = _("View %s's profile") if is_up else _("View %s's folders")
            self.append_menu_item(menu, text, username, "sdstats.profile" if is_up else "sdstats.browse",
                                  label=elide_before_name(text % username, username))

        return menu

    def create_genre_menu(self, genre):
        """Search for it, or find people who like it in Discover."""

        menu = self.create_item_menu(genre)
        self.append_menu_item(menu, _("Find people who like it"), genre, "sdstats.discover")
        return menu

    # Statistics menu #

    def _create_stats_actions(self):

        group = Gio.SimpleActionGroup()

        for name, callback, parameter_type in (
            ("search", self.on_stats_search, "s"),
            ("browse", self.on_stats_browse, "s"), ("profile", self.on_stats_profile, "s"),
            ("discover", self.on_stats_discover, "s"), ("export", self.on_stats_export, None),
            ("customize", self.on_customize, None)
        ):
            action = Gio.SimpleAction(name=name, parameter_type=GLib.VariantType(parameter_type)
                                      if parameter_type else None)
            action.connect("activate", callback)
            group.add_action(action)

        self.widget.insert_action_group("sdstats", group)

    def on_stats_search(self, _action, parameter):

        from pynicotine.search import SearchMode  # pylint: disable=import-outside-toplevel
        core.search.do_search(parameter.get_string(), SearchMode.GLOBAL)

    @staticmethod
    def on_stats_browse(_action, parameter):
        core.userbrowse.browse_user(parameter.get_string())

    def on_stats_profile(self, _action, parameter):
        self.show_user(parameter.get_string())

    def show_user(self, username):
        self.users_view.hide_own_profile()
        self.users_view.show_user(username)

    def show_folder(self, folder_paths):
        """The first of these folders that is in Shared Folders, or else, as a download can be, in the file manager."""

        shared = [folder_path for folder_path in folder_paths if is_in_shares(folder_path)]

        if shared:
            self.show_shares(shared[0])
        else:
            open_folder(folder_paths[0])

    def on_stats_discover(self, _action, parameter):
        """A genre: into your tastes, and to Discover, to find people who like it."""

        self.users_view.window.search.show_discover()
        self.users_view.discover_page.add_artist(parameter.get_string())

    def on_stats_export(self, *_args):

        from pynicotine.gtkgui.widgets.filechooser import FileChooserSave  # pylint: disable=import-outside-toplevel

        FileChooserSave(
            application=self.users_view.window.application,
            title=_("Export as CSV…"),
            callback=self.on_stats_export_file_selected,
            initial_file=f"digsikah-{'uploads' if self.direction == 'up' else 'downloads'}.csv"
        ).present()

    def on_stats_export_file_selected(self, selected_file_paths, _data):
        """Every upload or download of the period, one per line, to open in a spreadsheet."""

        import csv  # pylint: disable=import-outside-toplevel

        file_path = next(iter(selected_file_paths), None)

        if not file_path or self.data is None:
            return

        try:
            with open(file_path, "w", encoding="utf-8-sig", newline="") as file_handle:
                writer = csv.writer(file_handle)
                writer.writerow(("date", "user", "file", "size", "quality", "result"))

                for row in self.data.rows:
                    finished_at = row["finished_at"]
                    writer.writerow((
                        time.strftime("%Y-%m-%d %H:%M", time.localtime(finished_at)) if finished_at else "",
                        get_cell_text(row["username"]), get_cell_text(row["virtual_path"]), row["size"] or 0,
                        get_quality_text(row), row["result"]))

        except OSError as error:
            log.add(_("Cannot write %(path)s: %(error)s"), {"path": file_path, "error": error})
            show_saved_note(False)
            return

        show_saved_note(True)


def group_repeated(rows, count):
    """In the summaries, the same file refused to the same user again (another attempt) is one row, the newest, with
    every time it happened. Up to count rows; History keeps them all, one by one."""

    grouped = []
    times_by_key = {}

    for row in rows:
        if row["result"] in DONE_RESULTS:
            if len(grouped) < count:
                grouped.append((row, [row["finished_at"]]))
            continue

        key = (row["direction"], row["username"], row["virtual_path"], row["result"],
               row["reason"] if "reason" in row.keys() else None)

        if key in times_by_key:
            times_by_key[key].append(row["finished_at"])
            continue

        if len(grouped) >= count:
            continue

        times = [row["finished_at"]]
        times_by_key[key] = times
        grouped.append((row, times))

    return [row for row, _times in grouped], [times for _row, times in grouped]


def _show_ban_in_name(label):
    """The hover of a name in the lists of the history: the whole name if it's cut, and what the ban covers."""

    def on_query_tooltip(widget, _pos_x, _pos_y, _keyboard_mode, tooltip):

        from pynicotine.gtkgui.sdusers import get_ban_tooltip  # pylint: disable=import-outside-toplevel

        layout = widget.get_layout()
        lines = [widget.get_text()] if layout is not None and layout.is_ellipsized() else []

        if ban_text := get_ban_tooltip(widget.sd_username):
            lines.append(ban_text)

        if not lines:
            return False

        tooltip.set_text("\n".join(lines))
        return True

    label.set_has_tooltip(True)
    label.connect("query-tooltip", on_query_tooltip)
