# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Your own profile, with the history and the statistics of uploads and downloads."""

import os
import sqlite3
import threading
import time

from collections import Counter

from gi.repository import Gio
from gi.repository import GLib
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.sdcollection import AUDIO_EXTENSIONS
from pynicotine.sdcollection import album_folder_name
from pynicotine.sdcollection import get_size_and_date
from pynicotine.sdcollection import group_albums
from pynicotine.sdcollection import is_confusing_folder_name
from pynicotine.sdcollection import summarize_collection
from pynicotine.sdcollectionitems import create_items
from pynicotine.sdtastes import guess_folder_artists
from pynicotine.sdtastes import is_artist_name
from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.gtkgui import sdlayout
from pynicotine.gtkgui.sdhistorylist import HistoryList
from pynicotine.gtkgui.sdlayout import EDGE
from pynicotine.gtkgui.sdlayout import after_first_frame
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.widgets.columnview import format_quality
from pynicotine.gtkgui.widgets.dialogs import OptionDialog
from pynicotine.gtkgui.widgets.sdavatar import get_colour_index
from pynicotine.gtkgui.widgets.sdavatar import get_initial
from pynicotine.gtkgui.widgets.sdboard import scroll_beside
from pynicotine.gtkgui.widgets.sdclamp import AdaptiveWidth
from pynicotine.gtkgui.widgets.sdclamp import Clamp
from pynicotine.gtkgui.widgets.sdclamp import FixedColumn
from pynicotine.gtkgui.widgets.sdclamp import FewLines
from pynicotine.gtkgui.widgets.sdclamp import readable_text
from pynicotine.gtkgui.widgets.sddropdown import create_dropdown
from pynicotine.gtkgui.widgets.sdkeyboard import clear_text
from pynicotine.gtkgui.widgets.sdmenuicons import get_menu_icon
from pynicotine.gtkgui.widgets.sdnote import open_folder
from pynicotine.gtkgui.widgets.sdnote import show_saved_note
from pynicotine.gtkgui.widgets.sdpagemotion import PageMotion
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import format_country
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.logfacility import log
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import human_size
from pynicotine.utils import human_speed
from pynicotine.utils import humanize
from pynicotine.utils import unescape
from pynicotine.i18n import elide_before_name
from pynicotine.sdpubliccollection import FOLDER_ARTISTS as _FOLDER_ARTISTS
from pynicotine.sdpubliccollection import FOLDER_GENRES as _FOLDER_GENRES
from pynicotine.sdpubliccollection import set_song_albums
from pynicotine.sdprofiletext import split_collection_lines
from pynicotine.sdsafety import get_cell_text
from pynicotine.sddb import DatabaseError
from pynicotine.sdquality import unpack_quality
from pynicotine.sdstats import clean_genre
from pynicotine.sdstats import DONE_RESULTS
from pynicotine.sdstats import NO_TAGS
from pynicotine.sdstats import REFUSED_RESULTS
from pynicotine.sdstats import count_by
from pynicotine.sdstats import format_percent
from pynicotine.sdstats import is_audio_file
from pynicotine.sdstats import update_file_tags
from pynicotine.gtkgui.sdcommon import call_from_thread
from pynicotine.gtkgui.sdcommon import clear_box
from pynicotine.gtkgui.sdcommon import get_database
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.sdcollectionpage import CollectionPage
from pynicotine.gtkgui.sdstatsdata import CoverLoader
from pynicotine.gtkgui.sdstatsdata import StatisticsSource
from pynicotine.gtkgui.sdstatsdata import format_period
from pynicotine.gtkgui.sdstatspage import AlbumCell
from pynicotine.gtkgui.sdstatspage import AlbumItem
from pynicotine.gtkgui.sdstatspage import Row
from pynicotine.gtkgui.sdstatspage import RowCell
from pynicotine.gtkgui.sdstatspage import StatisticsPage
from pynicotine.gtkgui.widgets.sdcharts import Meter
from pynicotine.gtkgui.widgets.sdselector import SelectorBar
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
MAX_LINE_ARTISTS = 8
MAX_ARTIST_LINES = 5
MAX_LIKED_ARTIST_LINES = 3  # up to here, more lines so that an artist you like shows there
ARTIST_LINE_HEIGHT = 24 + 8
COVER_TEXTS_HEIGHT = 6 + 20 + 16 + 12  # under a cover, with the gap to the next row
LONG_TEXT_CHARS = 320


def long_text(text, selectable=False):
    """A text that can be long (About me): only its beginning in the narrow card, with "Show more". Cut by hand: a
    label with a number of lines and an ellipsis asks for its whole width and would widen the card."""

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
    label.set_label(short)
    button = Gtk.Button(label=_("Show more"), halign=Gtk.Align.START)
    add_css_class(button, "flat")
    add_css_class(button, "sd-link")

    def on_clicked(*_args):
        is_short = (label.get_label() == short)
        label.set_label(text if is_short else short)
        button.set_label(_("Show less") if is_short else _("Show more"))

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
    """"My collection": the numbers, a bar for each genre, and the artists."""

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


def create_seen_mark(icon_name, text):
    """Who sees a card, at the right of its title: an eye and a grey word."""

    mark = Gtk.Box(spacing=4, valign=Gtk.Align.CENTER)
    icon = Gtk.Image(icon_name=icon_name)
    add_css_class(icon, "sd-t2")
    mark.append(icon)
    mark.append(new_label(text, css_classes=("sd-t2", "sd-small"), ellipsize=False))
    return mark


def create_only_you():
    return create_seen_mark("sd-eye-off-symbolic", _("Only you"))


def album_row(title, tooltip=None):
    """An album you recommend: the album icon in accent colour and its name."""

    row = Gtk.Box(spacing=10)
    icon = Gtk.Image(icon_name="sd-fl-album-symbolic", valign=Gtk.Align.CENTER)
    add_css_class(icon, "sd-accent")
    row.append(icon)
    row.append(new_label(title, hexpand=True))

    if tooltip:
        row.set_tooltip_text(tooltip)

    return row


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
MAX_LATEST_ROWS = 3
MAX_LATEST_ALBUMS = LATEST_COLUMNS * MAX_LATEST_ROWS
ALBUM_PAGE_TRIES = 25   # frames that the cover of an album waits for the page it goes to, with its songs
COVER_TRIES = 4         # and for the covers of a list, where it may be out of sight
_COLLECTION = {"key": None, "summary": None, "thread": None, "callbacks": [], "progress": None}


def collection_pending():
    """True while the sizes of your shared files are being read."""
    return _COLLECTION["thread"] is not None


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

    if not file_paths:
        return None

    key = (len(file_paths), id(file_paths))

    if _COLLECTION["key"] == key:
        return _COLLECTION["summary"]

    if on_read is not None and on_read not in _COLLECTION["callbacks"]:
        _COLLECTION["callbacks"].append(on_read)

    if collection_pending():
        return None

    paths = tuple(file_paths)
    database = get_database()

    def read():
        try:
            read_collection()
        finally:
            # In the main thread, after what it found: meanwhile, nobody starts another one
            call_from_thread(_COLLECTION.update, {"thread": None, "progress": None})

    def read_collection():
        dates = {}

        def get_file_info(file_path):
            size, date = get_size_and_date(file_path)
            dates[file_path] = date
            return size, date

        summary = summarize_collection(paths, get_file_info)
        # The titles of the albums you recommend, by their folder
        summary["titles"] = {}
        summary["latest"] = [(album, *read_album_title(album)) for album in summary["albums"][:MAX_LATEST_ALBUMS]]
        songs = [file_path for file_path in paths if file_path.rpartition(".")[2].lower() in AUDIO_EXTENSIONS]

        if database is None:
            call_from_thread(_collection_read, key, summary)
            return

        try:
            known = database.get_file_tags()

            if any(file_path not in known for file_path in songs):
                # The first time it takes a while: the rest shows meanwhile, without saying how many albums there are
                call_from_thread(_collection_read, key, dict(summary), False)

            found = update_file_tags(
                database, {file_path: known[file_path][1] if file_path in known else None for file_path in songs},
                on_progress=lambda *progress: _COLLECTION.update(progress=progress))

        except (sqlite3.Error, DatabaseError):
            # Closed while quitting
            return

        tags = {file_path: found[file_path] if file_path in found
                else known[file_path][0] if file_path in known else NO_TAGS for file_path in songs}
        titles = {file_path: file_tags.album for file_path, file_tags in tags.items()}
        albums, loose = group_albums(titles)
        summary["num_albums"], summary["num_loose"] = len(albums), len(loose)
        summary["items"] = create_items(albums, loose, tags, dates)
        summary["artists"] = {file_path: file_tags.artist for file_path, file_tags in tags.items() if file_tags.artist}
        album_items = sorted(summary["items"][0], key=lambda item: -item.added_at)

        if album_items:
            # Now that the tags are known, only albums: a folder with a few loose songs looked like one
            summary["latest"] = [(item, item.title, "" if item.is_compilation else item.artist or None)
                                 for item in album_items[:MAX_LATEST_ALBUMS]]

        call_from_thread(_collection_read, key, summary, True, titles)

    thread = _COLLECTION["thread"] = threading.Thread(target=read, name="DigsikahCollection", daemon=True)
    thread.start()
    return None


def _collection_read(key, summary, is_complete=True, titles=None):

    _COLLECTION["key"] = key
    _COLLECTION["summary"] = summary
    callbacks = list(_COLLECTION["callbacks"])

    if titles is not None:
        set_song_albums(titles)

    if is_complete:
        _COLLECTION["callbacks"].clear()
        _COLLECTION["thread"] = None

    for callback in callbacks:
        callback()

    return False


def parse_city(text):
    return " ".join(text.split())[:60]


def parse_rules(text):

    lines = [line.strip().lstrip("·-• ").strip() for line in text.splitlines()]
    return [line for line in lines if line]


def parse_sections(text):
    """"More about me": one "Title: text" per line."""

    sections = []

    for line in text.splitlines():
        title, separator, value = line.partition(":")

        if not separator:
            title, value = "", title

        if title.strip() or value.strip():
            sections.append([title.strip(), value.strip()])

    return sections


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
        artists.add((tag.albumartist or tag.artist or "").strip())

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
    """The "Result" column, and its colour: ok, red, accent or dim."""

    result = row["result"]
    reason = row["reason"] if "reason" in row.keys() else None

    if result == "done":
        if row["locked"]:
            return _("Lock · with access"), "accent"

        return _("Finished"), "ok"

    if result == "banned":
        return _("Banned"), "red"

    if result == "denied":
        # A refusal is the lock doing its job, not an error: grey, as the rest of the row
        if reason == "no_share":
            return _("Denied · doesn't share"), "dim"

        if reason == "locked":
            return _("Lock · denied"), "dim"

        return _("Denied"), "dim"

    if result == "cancelled":
        return _("Cancelled by the user"), "dim"

    return _("Failed"), "dim"


_FOLDERS_NOT_READ = set()  # past the first 5000 folders: their tags weren't read, so nothing is said about them
_ARTIST_READING = {"thread": None, "callbacks": [], "pending": False}


def own_artists_pending():
    """True while the tags of your shares are still being read."""
    return _ARTIST_READING["pending"]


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

        for index, (folder_path, audio_file) in enumerate(missing.items()):
            if index < 5000:
                found[folder_path] = read_folder_artist(audio_file)
            else:
                found[folder_path] = (None, None)
                _FOLDERS_NOT_READ.add(folder_path)

        call_from_thread(_folder_artists_read, found)

    thread = _ARTIST_READING["thread"] = threading.Thread(target=read, name="DigsikahArtists", daemon=True)
    thread.start()


def _folder_artists_read(found):

    for folder_path, (artist, genre) in found.items():
        _FOLDER_ARTISTS[folder_path] = artist
        _FOLDER_GENRES[folder_path] = genre

    callbacks = _ARTIST_READING["callbacks"]
    _ARTIST_READING["callbacks"] = []

    for callback in callbacks:
        callback()

    return False


def get_quality_text(row):
    """"FLAC 16-bit · 44.1 kHz", or nothing if it isn't known."""

    attributes = unpack_quality(row["quality"])
    return format_quality(row["virtual_path"].rpartition("\\")[2], attributes) if attributes is not None else ""


# Translated when they show, not when the module loads
PAGE_TITLES = {
    "profile": lambda: _("Your profile"),
    "history": lambda: _("History"),
    "stats": lambda: _("Statistics"),
    "edit": lambda: _("Edit profile"),
    "collection": lambda: _("My collection"),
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
        """As in "My collection", by the folder of who had them. Files without any tag, or gone before they were
        read, count by the name of their folder."""

        titles = {}

        for row in rows:
            virtual_path = row["virtual_path"]

            if is_audio_file(virtual_path):
                file_tags = self.tags.get(row["local_path"]) or NO_TAGS
                folder_name = album_folder_name(virtual_path.rpartition("\\")[0].replace("\\", "/"))
                is_known = file_tags != NO_TAGS or is_confusing_folder_name(folder_name)
                titles["/".join((row["username"], *virtual_path.split("\\")))] = (
                    file_tags.album if is_known else folder_name)

        albums, _loose = group_albums(titles)
        return len(albums)


class OwnProfileView:
    """Your profile: who you are and your music, as the others have it, and one line that leads to Statistics, which
    are only yours. History, Statistics, "My collection" and "Edit profile" are pages of it ("Your profile ›
    Statistics"; back returns to it)."""

    CONTENT_WIDTH = 1000  # as Windows 11 Settings
    WIDE_CONTENT_WIDTH = 1320  # History and Statistics, with a table and several columns of cards
    PROFILE_CARD_WIDTH = 320
    STACKED_WIDTH = 900  # with less, who you are goes over your music, not beside it
    GLIMPSE_PERIOD = "30"

    def __init__(self, users_view):

        self.users_view = users_view
        self.page_id = "profile"
        self.direction = "up"
        self.period = "30"
        self.data = None
        self.source = StatisticsSource(self._on_statistics_changed)
        self.covers = CoverLoader()
        self.latest_covers = []
        self.history_filter = ""
        self.history_entry = None
        self.history_user = None  # who History was opened for: only them, until the text of its search is changed
        self.crumb_box = None
        self.stats_return_filters = None  # the filters of Statistics, when "Edit profile" or History opened from there
        self.history_list = self.history_numbers = None
        self._ban_signs = []        # the names (or ⊘) of the page, to follow a ban without redrawing it
        self.stats_ban_marks = []   # those of Statistics, whose rows stay from one time to the next
        self._setting_toggle = False
        self._is_outdated = False   # more tags were read while the page wasn't on screen
        self.opened_from_person = False
        self._before_person = (self.direction, self.period)
        self.edit_form = None
        self._preview_timer = None
        self.history_only_refused = False  # "Denied files" opens History with only those

        # The same EDGE from the window as the boxes of every section
        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_start=EDGE, margin_end=EDGE,
                              margin_bottom=EDGE, hexpand=True, vexpand=True)
        add_css_class(self.widget, "sd-own-profile")
        self.widget.connect("map", self.on_map)

        # Reading pages: no wider than a readable column, centred, with the tabs above lined up with it
        self.toolbar_width = 0
        self.toolbar_clamp = Clamp(AdaptiveWidth(self._build_toolbar(), 480, self.on_toolbar_width),
                                   self.WIDE_CONTENT_WIDTH)
        self.widget.append(self.toolbar_clamp)

        # Each page as narrow as it can be, not as the widest of the hidden ones
        self.stack = Gtk.Stack(hexpand=True, vexpand=True, hhomogeneous=False,
                               transition_type=Gtk.StackTransitionType.CROSSFADE)
        # The row is as tall as its content (the taller of the two columns), at the top of the page; what the window has
        # left over stays under it, not inside the tiles
        self.profile_box = Gtk.Box(spacing=12, hexpand=True, valign=Gtk.Align.START)
        self.profile_width = self.CONTENT_WIDTH
        self.top_artists = []
        self.shown_artists = set()
        self.num_artist_lines = 1
        self.is_profile_stacked = False
        self.history_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, hexpand=True, vexpand=True)
        profile_width = AdaptiveWidth(self.profile_box, 480, self.on_profile_width)
        self.stack.add_named(Gtk.ScrolledWindow(child=Clamp(profile_width, self.CONTENT_WIDTH),
                                                hscrollbar_policy=Gtk.PolicyType.NEVER), "profile")
        self.stack.add_named(Clamp(self.history_box, self.WIDE_CONTENT_WIDTH), "history")
        self.stack.add_named(self._build_edit_page(), "edit")
        self.stats_page = StatisticsPage(self)
        self.stack.add_named(self.stats_page.widget, "stats")
        self.collection_page = CollectionPage(self)
        self.stack.add_named(self.collection_page.widget, "collection")
        self.stack.add_named(self.collection_page.album_page.widget, "album")
        self.stack.add_named(self.collection_page.artist_page.widget, "artist")
        self.toolbar.append(self.collection_page.manage_link)
        self.page_motion = PageMotion(self.stack)
        self._moving_album = None
        pages = Gtk.Overlay(child=self.stack)
        pages.add_overlay(self.page_motion)
        self.widget.append(pages)
        self._create_stats_actions()

        for event_name in ("ban-user", "unban-user"):
            events.connect(event_name, self.on_ban_changed)

    def clamp(self, content):
        return Clamp(content, self.WIDE_CONTENT_WIDTH)

    # Toolbar #

    def _build_toolbar(self):

        toolbar = Gtk.Box(spacing=8, margin_top=4)

        # No tabs. On the dashboard, its title; on History and Statistics, the path back to it ("Your profile ›
        # History"), as a BreadcrumbBar and as "Social › name" in someone else's profile
        self.crumb_box = Gtk.Box(valign=Gtk.Align.CENTER)
        add_css_class(self.crumb_box, "sd-own-profile-crumb")
        toolbar.append(self.crumb_box)
        self.privacy_button = self._create_privacy_button()
        toolbar.append(self.privacy_button)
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
            [label for _period, label in self._get_periods()], valign=Gtk.Align.CENTER,
            get_details=self._get_period_days)
        self.period_dropdown.update_property([Gtk.AccessibleProperty.LABEL], [_("Period")])
        self.period_dropdown.connect("notify::selected", self.on_period_selected)
        self.selectors_box = Gtk.Box(spacing=8)
        add_css_class(self.selectors_box, "sd-own-profile-selectors")
        self.selectors_box.append(self.direction_box)
        self.selectors_box.append(self.period_dropdown)
        self.selectors_box.append(self.stats_menu_button)

        # What Statistics is filtered by, where the page is chosen and always in sight
        self.filter_box = Gtk.Box(spacing=8, visible=False)
        self.selectors_box.append(self.filter_box)

        self.toolbar = toolbar
        self.toolbar_rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)  # as "My collection"
        self.toolbar_rows.append(toolbar)
        self.toolbar_rows.append(self.selectors_box)
        return self.toolbar_rows

    def _fill_stats_menu(self, menu_button):

        menu = Gio.Menu()

        if self.page_id == "stats":
            section = Gio.Menu()
            section.append(_("Customize"), "sdstats.customize")
            menu.append_section(None, section)

        section = Gio.Menu()
        section.append(_("Export as CSV…"), "sdstats.export")
        menu.append_section(None, section)
        menu_button.set_menu_model(menu)

    def fit_filters(self):
        """The filters after the controls, or in a row of their own if they don't fit."""

        controls = [self.direction_box, self.period_dropdown, self.stats_menu_button, self.filter_box]
        width = sum(widget.measure(Gtk.Orientation.HORIZONTAL, -1)[1] for widget in controls) + 8 * 4
        parent = self.toolbar_rows if self.toolbar_width and width > self.toolbar_width else self.selectors_box

        if self.filter_box.get_parent() is not parent:
            self.filter_box.get_parent().remove(self.filter_box)
            parent.append(self.filter_box)

        # Apart from the controls, that are always there
        self.filter_box.set_margin_start(8 if parent is self.selectors_box else 0)

    @staticmethod
    def _get_periods():
        return ("7", _("7 days")), ("30", _("30 days")), ("365", _("1 year")), ("all", _("All time"))

    def _get_period_days(self):
        return [format_period(self.source.get_period(period)) for period, _label in self._get_periods()]

    def _create_privacy_button(self):
        """"Only you", beside the title of Statistics: a click says what others can see, and leads to choosing it."""

        content = Gtk.Box(spacing=8)
        content.append(Gtk.Image(icon_name="sd-eye-off-symbolic"))
        self.privacy_label = Gtk.Label(label=_("Only you"))
        content.append(self.privacy_label)
        flyout = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        flyout.append(new_label(_("Only you can see these statistics"), css_classes=("sd-list-strong",)))

        for text in (_("If you want, your profile can show a summary of the music you share."),
                     _("Who downloads from you, from where and at what time is never shown.")):
            label = new_label(text, css_classes=("sd-t2",), wrap=True)
            label.set_width_chars(40)
            label.set_max_width_chars(40)
            flyout.append(label)

        self.privacy_link = Gtk.Button(label=_("Choose what others see"), halign=Gtk.Align.START, margin_top=4)
        popover = Gtk.Popover(child=flyout)
        add_css_class(popover, "sd-dash-flyout")
        self.privacy_link.connect("clicked", self.on_choose_public, popover)
        flyout.append(self.privacy_link)

        button = Gtk.MenuButton(child=content, popover=popover, always_show_arrow=False, valign=Gtk.Align.CENTER,
                                margin_start=4)
        button.update_property([Gtk.AccessibleProperty.LABEL], [_("Only you")])
        return button

    def on_choose_public(self, _button, popover):

        filters = dict(self.stats_page.filters)
        popover.popdown()
        self.show_edit_card("collection")
        self.stats_return_filters = filters

    def on_customize(self, *_args):
        self.stats_page.popup_customize(self.stats_menu_button)

    def on_toolbar_width(self, width):

        self.toolbar_width = width
        self._fit_privacy_text()
        self.fit_filters()
        return GLib.SOURCE_REMOVE

    def _fit_privacy_text(self):

        if not self.toolbar_width or not self.privacy_button.get_visible():
            return

        self._show_privacy_text(True)

        if self.toolbar.measure(Gtk.Orientation.HORIZONTAL, -1)[1] > self.toolbar_width:
            # Better the icon alone than the title cut
            self._show_privacy_text(False)

    def _show_privacy_text(self, is_shown):
        self.privacy_label.set_visible(is_shown)
        self.privacy_button.set_tooltip_text(None if is_shown else self.privacy_label.get_label())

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

        self.selectors_box.set_visible(self.page_id in {"history", "stats"})
        self.filter_box.set_visible(self.page_id == "stats" and bool(self.stats_page.filters))

        # The title lined up with the page under it
        maximum = self.CONTENT_WIDTH if is_profile else self.WIDE_CONTENT_WIDTH

        if self.toolbar_clamp.maximum != maximum:
            self.toolbar_clamp.maximum = maximum
            self.toolbar_clamp.queue_resize()

        self.privacy_button.set_visible(self.page_id == "stats")

        if self.page_id != "collection":
            self.collection_page.manage_link.set_visible(False)

        self._fit_privacy_text()

    # Showing #

    def open_page(self, page_id):
        """From the menu of your picture and the like: the page from its start, without what a previous visit left (the
        history of someone, only the denied requests)."""

        self._forget_person()
        self.history_filter = ""
        self.history_user = None
        self.history_only_refused = False
        self.collection_page.reset()
        self.show(page_id)

    def _forget_person(self):
        """The history of someone always shows everything there is: your own direction and period come back after it."""

        if self.opened_from_person:
            self.opened_from_person = False
            self.history_filter = ""
            self.history_user = None
            self.direction, self.period = self._before_person

    def show(self, page_id=None, history_user=None, direction=None, filters=None):
        """filters: what Statistics starts with, {kind: value}."""

        album = self._hold_album_page(page_id or self.page_id)

        if page_id is not None:
            if page_id == "edit" and self.page_id != "edit":
                self.edit_form = None  # always start from what's saved

            self.stats_return_filters = None

            if page_id != "history":
                self.history_only_refused = False

            self.page_id = page_id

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
        self.stack.set_transition_type(
            Gtk.StackTransitionType.CROSSFADE if album is None else Gtk.StackTransitionType.NONE)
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

        chrome = getattr(self.users_view.window, "sd_chrome", None)

        if chrome is not None:
            chrome.update_back_button()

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

        return next((cover for cover in self.latest_covers if cover.key in album.folder_paths), None)

    def _open_statistics(self, direction="up", filters=None, card_id=None, period=None):
        """From a number or a name of your profile: at the top of the page, or at the card that says more of it."""

        self.period = period or self.period
        self.show("stats", direction=direction, filters=filters)
        self.stats_page.show_from_card(card_id)

    def _update_selectors(self):

        self._setting_toggle = True

        for button in _children(self.direction_box):
            if button.sd_value == self.direction and not button.get_active():
                button.set_active(True)

        self.period_dropdown.set_selected([period for period, _label in self._get_periods()].index(self.period))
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

        if self.page_id == "edit" and self.edit_form is not None and self.edit_form.has_changes():
            self._ask_discard(self._leave_page)
            return True

        self._leave_page()
        return True

    def get_back_text(self):
        """What the back button says while go_back() stays inside, or None."""

        if self.opened_from_person or self.page_id == "profile":
            return None

        if self.page_id in {"album", "artist"}:
            if self.collection_page.trail:
                page_id, value = self.collection_page.trail[-1]
                return _("Back to %s") % (value if page_id == "artist" else value.title)

            if not self.collection_page.is_album_from_profile:
                return _("Back to %s") % _("My collection")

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
            self.history_filter = ""
            self.history_user = None
            self.show("stats", filters=self.stats_return_filters)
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

        if self.opened_from_person:
            self._forget_person()
            self.show("profile")
            return

        if self.page_id in {"album", "artist"}:
            self.show("profile")
            return

        self.go_back()

    def get_place_state(self):
        """The page you were on, and the filters, to come back to it."""
        return (self.page_id, self.history_filter, self.direction, self.period, self.opened_from_person,
                self._before_person, dict(self.stats_page.filters), self.history_user, self.history_only_refused,
                self.stats_return_filters, self.collection_page.artist, list(self.collection_page.trail),
                self.collection_page.album, self.collection_page.is_album_from_profile)

    def show_place_state(self, state):

        (page_id, self.history_filter, direction, self.period, self.opened_from_person, self._before_person, filters,
         self.history_user, self.history_only_refused, stats_return_filters, self.collection_page.artist, trail,
         self.collection_page.album, self.collection_page.is_album_from_profile) = state
        self.collection_page.trail = list(trail)
        self.show(page_id, direction=direction, filters=filters)
        self.stats_return_filters = stats_return_filters

    def show_person_history(self, username, direction):
        """Your History with only what you and this person exchanged."""

        self._forget_person()
        self._before_person = (self.direction, self.period)
        self.history_only_refused = False
        self.users_view.show_own_widget()
        self.opened_from_person = True
        self.show("history", history_user=username, direction=direction)

    def _fill_crumb(self):

        def add_crumb(text, tooltip, callback):

            crumb = Gtk.Button(label=text, valign=Gtk.Align.CENTER, tooltip_text=tooltip)
            add_css_class(crumb, "flat")
            add_css_class(crumb, "sd-person-crumb")
            crumb.connect("clicked", callback)
            self.crumb_box.append(crumb)
            separator = Gtk.Image(icon_name="sd-chevron-right-symbolic", valign=Gtk.Align.CENTER)
            add_css_class(separator, "sd-crumb-sep")
            self.crumb_box.append(separator)
            return crumb

        clear_box(self.crumb_box)

        if self.page_id == "profile":
            title = new_label(_("Your profile"), css_classes=("sd-person-title", "sd-own-profile-title"))
            self.crumb_box.append(title)
            return

        add_css_class(add_crumb(_("Your profile"), _("Back to your profile"), self._on_crumb),
                      "sd-own-profile-crumb-first")

        if self.page_id in {"album", "artist"}:
            add_crumb(_("My collection"), _("Back to %s") % _("My collection"), lambda *_args: self.show("collection"))

        is_album = self.page_id == "album" and self.collection_page.album is not None
        title = self.collection_page.album.title if is_album else PAGE_TITLES[self.page_id]()

        if self.page_id == "artist":
            title = self.collection_page.artist or title

        self.crumb_box.append(full_text_when_cut(new_label(title, css_classes=("sd-person-title",))))

    def refresh(self):

        self._is_outdated = False
        self.stack.set_visible_child_name(self.page_id)
        self._fill_crumb()
        self._ban_signs = []

        if self.page_id == "profile":
            self._fill_profile()
        elif self.page_id == "edit":
            if self.edit_form is None:
                self._fill_edit()
            else:
                self._update_preview()
        elif self.page_id == "collection":
            self.collection_page.refresh()
        elif self.page_id == "album":
            self.collection_page.album_page.refresh()
        elif self.page_id == "artist":
            self.collection_page.artist_page.refresh()
        else:
            self._load_data()

            if self.page_id == "history":
                self._fill_history()
            else:
                self.stats_page.refresh()

        self._update_toolbar()

    def on_ban_changed(self, username, *_args):
        """The grey name (or ⊘) comes and goes in place: the list keeps its scroll position."""

        from pynicotine.gtkgui.sdusers import update_banned_mark  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdusers import update_banned_name  # pylint: disable=import-outside-toplevel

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

        if self.page_id not in {"stats", "profile"}:
            return

        if self.widget.get_mapped():
            self.refresh()
        else:
            # In the tray or behind Settings: when it's seen again
            self._is_outdated = True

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
            self.set_period(self._get_periods()[dropdown.get_selected()][0])

    def set_period(self, period):

        self.period = period
        self._update_selectors()
        self._refresh_after_selector()

    def _refresh_after_selector(self):

        if self.page_id in {"history", "stats"}:
            self.refresh()

    # Profile #

    def _fill_profile(self):
        """On the left who you are, as a sheet; on the right your music, and a line that leads to Statistics. Both
        columns end at the same height, and what the window has left over stays under them."""

        from pynicotine.sdprofiletext import get_recommended  # pylint: disable=import-outside-toplevel

        clear_box(self.profile_box)
        username = core.users.login_username or config.sections["server"]["login"] or "—"
        recommended = get_recommended()
        num_rows = 1
        self.top_artists = [artist for artist, _count in get_own_top_artists(
            MAX_ARTIST_LINES * MAX_LINE_ARTISTS, self._on_folder_artists_read)]
        num_lines = self._get_num_liked_lines()
        self.num_artist_lines = num_lines
        self.shown_artists = self._get_shown_artists(num_lines)
        left = self._build_profile_card(username)
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, hexpand=True)
        self._fill_music(right, recommended, num_rows, num_lines)

        if self.is_profile_stacked:
            self.profile_box.append(left)
            self.profile_box.append(right)
            return

        # When the card on the left is taller, more covers and more artists, not a gap
        missing = (left.measure(Gtk.Orientation.VERTICAL, round(self.PROFILE_CARD_WIDTH * get_ui_scale()))[1]
                   - right.measure(Gtk.Orientation.VERTICAL, round(self._get_music_width() * get_ui_scale()))[1])
        row_height = (self._get_cover_size() + COVER_TEXTS_HEIGHT) * get_ui_scale()
        num_more = max(0, min(MAX_LATEST_ROWS - num_rows, int(missing / row_height)))
        num_more_lines = max(0, min(MAX_ARTIST_LINES - num_lines, int(
            (missing - num_more * row_height) / (ARTIST_LINE_HEIGHT * get_ui_scale()))))

        if num_more or num_more_lines:
            clear_box(right)
            self._fill_music(right, recommended, num_rows + num_more, num_lines + num_more_lines)
            self.num_artist_lines = num_lines + num_more_lines
            shown_artists = self._get_shown_artists(self.num_artist_lines)

            if self._get_other_likes(shown_artists) != self._get_other_likes(self.shown_artists):
                self.shown_artists = shown_artists
                left = self._build_profile_card(username)

        column = FixedColumn(left)
        column.set_valign(Gtk.Align.FILL)  # the card ends where the boxes on the right end
        self.profile_box.append(column)
        self.profile_box.append(right)

    def _get_shown_artists(self, num_lines):
        """The artists that fit in "The artists I have most", in lower case."""

        artists = self.top_artists[:num_lines * MAX_LINE_ARTISTS]
        width = round((self._get_music_width() - 2 - 2 * 16) * get_ui_scale())
        lines = FewLines([create_chip(artist) for artist in artists])
        return {artist.lower() for artist in artists[:lines.get_num_shown(width, num_lines)]}

    def _get_num_liked_lines(self):
        """The lines of artists that show as many of your likes as possible, which then aren't repeated in Likes."""

        num_others = [len(self._get_other_likes(self._get_shown_artists(num_lines)))
                      for num_lines in range(1, MAX_LIKED_ARTIST_LINES + 1)]
        return 1 + num_others.index(min(num_others))

    @staticmethod
    def _get_other_likes(shown_artists):
        """Your likes that aren't already among the artists you have most."""
        return [like for like in config.sections["interests"]["likes"] if like.strip().lower() not in shown_artists]

    def _fill_music(self, box, recommended, num_rows, num_artist_lines=1):

        self.latest_covers.clear()
        summary = get_collection_summary(self._on_collection_read)

        if recommended:
            box.append(self._build_recommended_box(recommended, summary))
            box.append(self._build_collection_box(summary, num_rows, num_artist_lines))
        else:
            box.append(self._build_collection_box(summary, num_rows, num_artist_lines))
            box.append(self._build_recommend_card())

        box.append(self._build_glimpse())
        after_first_frame(self.widget, self._prepare_collection, self._prepare_collection)

    def _prepare_collection(self):
        if self.page_id == "profile" and self.stack.get_mapped():
            self.collection_page.prepare()

    # The card on the left #

    def _build_profile_card(self, username):
        """Who you are and what others read."""

        left = _card(spacing=16)
        add_css_class(left, "sd-profile-left")
        left.set_size_request(self.PROFILE_CARD_WIDTH, -1)
        left.set_hexpand(False)

        # Round, as everywhere (the editor's square frame gives the same circle)
        from pynicotine.gtkgui.sdpicturedialog import PictureFrame  # pylint: disable=import-outside-toplevel

        picture_path = config.sections["userinfo"]["pic"]
        picture_path = os.path.expandvars(picture_path) if picture_path else ""

        if picture_path and os.path.isfile(picture_path):
            picture = Gtk.Picture.new_for_filename(picture_path)
            picture.set_can_shrink(True)
            picture.set_content_fit(Gtk.ContentFit.COVER)
            add_css_class(picture, "sd-profile-picture")
            frame = PictureFrame(picture)
            frame.set_halign(Gtk.Align.CENTER)  # centred, with the name and the status line under it
            left.append(frame)
        else:
            # The circle with your initial, and "Add a picture" under it
            left.append(self._build_no_picture(username))

        # Name, where you are, since when and who you follow: one group, 4 px apart
        identity = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        name_row = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)  # centred under the picture
        name_label = new_label(username, css_classes=("sd-user-card-name",))
        name_row.append(name_label)
        status = core.users.login_status if core.users is not None else UserStatus.OFFLINE
        dot = Gtk.Box(valign=Gtk.Align.CENTER)
        add_css_class(dot, "sd-status-dot")
        add_css_class(dot, {UserStatus.ONLINE: "sd-status-online", UserStatus.AWAY: "sd-status-away"}.get(
            status, "sd-status-offline"))
        name_row.append(dot)
        identity.append(name_row)

        # "Barcelona, Spain · Online now", the same line as in someone else's profile
        from pynicotine.sdprofiletext import get_city  # pylint: disable=import-outside-toplevel

        status_text = {UserStatus.ONLINE: _("Online now"), UserStatus.AWAY: _("Away")}.get(status, _("Offline"))
        country_code = core.users.countries.get(username) if core.users is not None else None
        country = core.network_filter.COUNTRIES.get(country_code) \
            if country_code and core.network_filter is not None else None
        place = ", ".join(part for part in (get_city(), country) if part)
        place = format_country(country_code, place) if country else place  # "🇪🇸 Barcelona, Spain"

        if place:
            status_text = f"{place} · {status_text}"

        status_label = new_label(status_text, css_classes=("sd-t2",), wrap=True, xalign=0.5)
        status_label.set_justify(Gtk.Justification.CENTER)
        identity.append(status_label)
        identity.append(self._build_numbers(username))

        database = get_database()
        first_start = database.get_meta("first_start_at") if database is not None else None

        if first_start:
            since_row = self._fact_row("sd-logo-symbolic", format_since(float(first_start)))
            since_row.set_halign(Gtk.Align.CENTER)
            identity.append(since_row)

        following_row = self._build_following_row()
        following_row.set_halign(Gtk.Align.CENTER)
        identity.append(following_row)

        # Everything above the first line is centred under the picture, as the account card of Windows Settings; the
        # sections under the line start at the left
        left.append(identity)

        # One button that edits everything, the picture too (no pencil on the picture)
        edit_button = Gtk.Button(child=self._icon_and_label("sd-edit-symbolic", _("Edit profile")),
                                 halign=Gtk.Align.CENTER)
        edit_button.connect("clicked", self.on_edit_profile)
        left.append(edit_button)

        left.append(Gtk.Separator())
        self._build_text_blocks(left)

        return left

    @staticmethod
    def _build_numbers(username):
        """The numbers others see of you, in the same grey line as in their profile: "2.3 MB/s · a free slot". What you
        share is on the right."""

        own_stats = core.users.watched.get(username) if core.users is not None else None
        upload_speed = own_stats.stats.upload_speed if own_stats is not None else 0
        slots = config.sections["transfers"]["uploadslots"]
        num_active = sum(len(uploads) for uploads in core.uploads.active_users.values()) \
            if core.uploads is not None else 0
        free_slots = max(0, slots - num_active)
        parts = [human_speed(upload_speed)] if upload_speed else []
        parts.append(_("a free slot") if free_slots else _("no free slots"))

        label = new_label(" · ".join(parts), css_classes=("sd-t2",), wrap=True, xalign=0.5)
        label.set_justify(Gtk.Justification.CENTER)
        label.set_tooltip_text("\n".join((
            _("Upload speed") + ": " + (human_speed(upload_speed) if upload_speed else _("Not measured yet")),
            _("Upload slots") + ": " + _("%(free)s free of %(total)s") % {"free": free_slots, "total": slots})))
        return label

    def _build_no_picture(self, username):
        """No picture yet: your initial in a circle and "Add a picture", which opens the picture editor."""

        from pynicotine.gtkgui.sdpicturedialog import PictureFrame  # pylint: disable=import-outside-toplevel

        box, inner = no_picture(username, size=PictureFrame.SIZE)
        box.set_halign(Gtk.Align.CENTER)

        add_button = Gtk.Button(label=_("Add a picture"), halign=Gtk.Align.CENTER)
        add_css_class(add_button, "flat")
        add_css_class(add_button, "sd-link")
        add_button.connect("clicked", self.on_choose_picture)
        inner.append(add_button)
        return box

    @staticmethod
    def _fact_row(icon_name, text):

        row = Gtk.Box(spacing=8)
        icon = Gtk.Image(icon_name=icon_name, valign=Gtk.Align.CENTER)
        add_css_class(icon, "sd-t2")
        row.append(icon)
        row.append(readable_text(new_label(text, css_classes=("sd-t2",), wrap=True)))
        return row

    def _build_following_row(self):
        """A link to Social › Users, those you follow ("You follow 2 users ›"), with the icon of the facts."""

        num_following = len(self.users_view.get_following())

        if num_following:
            text = ngettext("You follow %(num)s user", "You follow %(num)s users", num_following) % {
                "num": humanize(num_following)}
        else:
            text = _("Not following anyone yet")

        row = Gtk.Box(spacing=4)
        icon = Gtk.Image(icon_name="sd-users-symbolic", valign=Gtk.Align.CENTER)
        add_css_class(icon, "sd-t2")
        row.append(icon)
        # The same link as the other cards. Without a tooltip, that would only say it again over "Edit profile"
        self.following_link = self.create_link(text, self.users_view.show_following)
        row.append(self.following_link)
        return row

    def _build_text_blocks(self, box):
        """What others read, as sections with a title at 12: About me, More about me, My rules (one ✓ per rule), Likes
        and Looking for. An empty section says what goes there and links to its card in "Edit profile". The albums and
        the collection are on the right."""

        from pynicotine.sdprofiletext import get_profile_wishes  # pylint: disable=import-outside-toplevel
        from pynicotine.sdprofiletext import get_rules, get_sections  # pylint: disable=import-outside-toplevel

        options = config.sections["souldigger"]
        sections_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        description = unescape(config.sections["userinfo"]["descr"] or "").strip()

        section = _section(spacing=4)
        section.append(section_header(_("About me")))

        if description:
            section.append(long_text(description))
        else:
            section.append(self.text_with_link(_("Say who you are and what you like."), _("Write it"),
                                               "about"))

        sections_box.append(section)

        sections = get_sections()

        if sections:
            section = _section(spacing=4)
            section.append(section_header(_("More about me"),
                                          self._visibility_note(options.get("profile_sections_visible"))))
            section.append(sections_grid(sections))
            sections_box.append(section)

        rules = get_rules()

        section = _section(spacing=4)
        section.append(section_header(_("My rules"), self._visibility_note(options.get("profile_rules_visible"))))

        for rule in rules:
            section.append(rule_row(rule))

        if not rules:
            section.append(self.text_with_link(_("What you ask of those who download from you."),
                                               _("Add some"), "rules"))

        sections_box.append(section)

        from pynicotine.gtkgui.sddiscover import get_like_name  # pylint: disable=import-outside-toplevel

        # Only the ones that aren't among the artists on the right: by default they're the same
        likes = self._get_other_likes(self.shown_artists)

        if likes or not config.sections["interests"]["likes"]:
            section = _section(spacing=8 if likes else 4)
            section.append(section_header(_("Likes")))

            if likes:
                section.append(chips([get_like_name(key) for key in likes]))
            else:
                section.append(self.text_with_link(_("Artists and genres you like."), _("Add some"), "likes"))

            sections_box.append(section)

        wishes = get_profile_wishes()

        if wishes:
            # By default "Looking for" is yours alone: then it says "Only me", as any other section
            section = _section(spacing=8)
            note = self._visibility_note(options.get("profile_wishes_visible", "nobody"))
            section.append(section_header(_("Looking for"), note or _("From your Wishes")))
            section.append(chips(wishes))
            sections_box.append(section)

        box.append(sections_box)

    def text_with_link(self, text, link_text, card_id):
        """"Say who you are and what you like. Write it": a grey phrase and the link to a card of "Edit profile", on one
        line while they fit."""

        flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=4, row_spacing=0,
                           max_children_per_line=2, min_children_per_line=1, homogeneous=False,
                           halign=Gtk.Align.START)
        add_css_class(flow, "sd-profile-empty-section")
        flow.append(Gtk.FlowBoxChild(child=new_label(text, css_classes=("sd-t2",), wrap=True), focusable=False,
                                     halign=Gtk.Align.START))
        link = Gtk.Button(label=link_text, valign=Gtk.Align.BASELINE)
        add_css_class(link, "flat")
        add_css_class(link, "sd-link")
        add_css_class(link, "sd-inline-link")
        link.connect("clicked", lambda *_args: self.show_edit_card(card_id))
        flow.append(Gtk.FlowBoxChild(child=link, focusable=False, halign=Gtk.Align.START))
        return flow

    def show_edit_card(self, card_id):
        """Opens "Edit profile", scrolled to one card (the links of the empty sections)."""

        self.show("edit")
        idle_add(self._scroll_to_edit_card, card_id)

    def _scroll_to_edit_card(self, card_id):

        cards = getattr(self.edit_form, "cards", None) if self.edit_form is not None else None
        card = cards.get(card_id) if cards else None

        if card is None:
            return False

        success, bounds = card.compute_bounds(self.edit_cards_box)

        if success:
            adjustment = self.edit_cards_scrolled.get_vadjustment()
            adjustment.set_value(max(0, bounds.get_y() - 12))

        card.grab_focus()
        return False

    # The boxes on the right #

    @staticmethod
    def create_dash_box(title, controls=(), note=""):
        """A card with its 48 px header, as those of Statistics: the title, what is said of it in gray ("34 min") and,
        at the right, its controls."""

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(box, "sd-card")
        add_css_class(box, "sd-dash-box")

        header = Gtk.Box(spacing=12)
        add_css_class(header, "sd-dash-header")
        header.append(new_label(title, css_classes=("sd-box-title",), hexpand=True))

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
        note_label = full_text_when_cut(new_label(note, css_classes=("sd-t2", "sd-small"), hexpand=True))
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

            return GLib.SOURCE_REMOVE

        for cover in self.latest_covers:
            cover.set_size(self._get_cover_size())

        if (self.page_id == "profile" and self._get_other_likes(self._get_shown_artists(self.num_artist_lines))
                != self._get_other_likes(self.shown_artists)):
            # Other artists fit on the right, so others are repeated in Likes
            self._fill_profile()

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

    def fill_empty_activity(self, box, is_up, period, has_transfers, show_all_time):
        """No upload (or download) in the period, or not one yet: what will be here, and how to go on."""

        if has_transfers:
            title = {
                "7": _("Nobody has downloaded anything from you in the last 7 days") if is_up
                else _("You haven't downloaded anything in the last 7 days"),
                "30": _("Nobody has downloaded anything from you in the last 30 days") if is_up
                else _("You haven't downloaded anything in the last 30 days")
            }.get(period.period_id, _("Nobody has downloaded anything from you in the last year") if is_up
                  else _("You haven't downloaded anything in the last year"))
            button = Gtk.Button(label=_("Show everything"))
            button.connect("clicked", lambda *_args: show_all_time())
            self.fill_empty_box(box, "sd-history-symbolic", title, _("But there is activity from before."), button)
            return

        if is_up:
            button = Gtk.Button(child=self._icon_and_label("sd-shared-folder-symbolic", _("See what you share")))
            button.connect("clicked", lambda *_args: self.show_shares())
            self.fill_empty_box(box, "sd-arrow-upload-symbolic", _("Nobody has downloaded anything from you yet"),
                                "", button)
            return

        button = Gtk.Button(child=self._icon_and_label("sd-search-symbolic", _("Search for music")))
        button.connect("clicked", self.on_search_music)
        self.fill_empty_box(box, "sd-arrow-download-symbolic", _("You haven't downloaded anything yet"), "",
                            button)

    def on_search_music(self, *_args):

        window = self.users_view.window
        self.users_view.hide_own_profile()
        window.change_main_page(window.search_page)
        window.search_entry.grab_focus()

    def fill_empty_box(self, content, icon_name, title, text, button=None):
        """An empty box says what is missing and, only if it can't be seen, why; the button is the way out."""

        state = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, halign=Gtk.Align.CENTER,
                        valign=Gtk.Align.CENTER, vexpand=True)
        add_css_class(state, "sd-dash-empty")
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
        """The line that leads to Statistics: how many people took your music in the last month and what they want most.
        Nobody else sees it."""

        statistics = self.source.get_statistics("up")
        period = self.source.get_period(self.GLIMPSE_PERIOD)
        uploads = statistics.get_period_transfers(period)
        details = []

        if uploads:
            num_users = len({transfer.username for transfer in uploads})
            title = ngettext("%(num)s user downloaded from you in the last 30 days",
                             "%(num)s users downloaded from you in the last 30 days", num_users) % {
                                 "num": humanize(num_users)}
            num_countries = len({transfer.country for transfer in uploads if transfer.country is not None})

            if num_countries:
                details.append(ngettext("%(num)s country", "%(num)s countries", num_countries) % {
                    "num": humanize(num_countries)})

            # As the list of Statistics: who the most people want, not who has the most files
            artists = [count for count in count_by(uploads, "artist") if count.key is not None]
            artist = max(artists, key=lambda count: len(count.usernames)).key if artists else None

            if artist and not self.source.is_reading("up", period):
                details.append(_("What they want most: %s") % artist)

        elif statistics.transfers:
            title = _("Nobody has downloaded anything from you in the last 30 days")
            details.append(_("But there is activity from before."))
        else:
            title = _("Nobody has downloaded anything from you yet")

        button = Gtk.Button(label=_("Show statistics"))
        # The page says the same as the line: the last 30 days, or everything if there's only activity from before
        button.connect("clicked", lambda *_args: self._open_statistics(
            period=self.GLIMPSE_PERIOD if uploads or not statistics.transfers else "all"))
        return self._build_line_card(title, " · ".join(details), (create_only_you(), button),
                                     icon_name="sd-fl-data-histogram-symbolic")

    def show_denied(self):
        """From Statistics: the same requests its number counts, also when the page is filtered by a user."""

        filters = dict(self.stats_page.filters)
        self.history_user = filters.get("username")
        self.history_filter = self.history_user or ""
        self.history_only_refused = True
        self.show("history", direction="up")
        self.stats_return_filters = filters

    # Your music #

    @staticmethod
    def _build_line_card(title, text, controls, icon_name=None):
        """A card of one line: what it is, a grey line, and what to do at the right, as the cards of Settings."""

        card = Gtk.Box(spacing=12)
        add_css_class(card, "sd-card")
        add_css_class(card, "sd-dash-line")

        if icon_name is not None:
            icon = Gtk.Image(icon_name=icon_name, valign=Gtk.Align.CENTER)
            add_css_class(icon, "sd-dash-line-icon")
            card.append(icon)

        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
        texts.append(full_text_when_cut(new_label(title, css_classes=("sd-box-title",))))

        if text:
            texts.append(full_text_when_cut(new_label(text, css_classes=("sd-t2", "sd-small"))))

        card.append(texts)

        for control in controls:
            control.set_valign(Gtk.Align.CENTER)
            card.append(control)

        return card

    def _build_recommended_box(self, recommended, summary):
        """The albums you recommend, by their cover, as many as you can choose side by side."""

        from pynicotine.sdprofiletext import MAX_RECOMMENDED  # pylint: disable=import-outside-toplevel

        note = self._visibility_note(config.sections["souldigger"].get("profile_recommended_visible"))
        count = _("%(num)s of %(total)s") % {"num": len(recommended), "total": MAX_RECOMMENDED}
        box = self.create_dash_box(_("Albums I recommend"), (new_label(
            " · ".join(part for part in (note, count) if part), css_classes=("sd-t2", "sd-small"), ellipsize=False),))
        albums = []

        for folder_path, title in recommended:
            found = get_collection_album(folder_path, summary) if summary else None
            # While your files are being counted, or without music in it, its name and an empty cover
            albums.append((folder_path, *(found or (None, title, None))))

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(content, "sd-dash-latest")
        content.append(self._build_covers(albums, 1))
        box.append(content)
        return box

    def _build_recommend_card(self):

        button = Gtk.Button(label=_("Add some"))
        button.connect("clicked", lambda *_args: self.show_edit_card("recommended"))
        return self._build_line_card(
            _("Albums I recommend"), _("Choose up to five: others will see them on your profile."), (button,))

    # Your collection #

    def _build_collection_box(self, summary, num_rows, num_artist_lines):
        """Your collection: how large it is, the last albums you added, the artists you have most and the formats."""

        box = self.create_dash_box(_("My collection"), (
            self.create_link(_("All your collection"), lambda: self.show("collection")),))
        box.set_vexpand(True)

        if summary is None or not summary["files"]:
            if summary is None and collection_pending():
                note = new_label(_("Counting your shared files…"), css_classes=("sd-t2",))
                note.set_margin_start(16)
                note.set_margin_top(12)
                box.append(note)
                return box

            self.fill_empty_collection(box)
            return box

        self._add_collection_numbers(box.get_first_child(), summary)

        if summary["latest"]:
            albums = [(album.folder_path, album, title, artist) for album, title, artist in summary["latest"]]
            content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            add_css_class(content, "sd-dash-latest")
            content.append(new_label(_("The latest ones I added"), css_classes=("sd-t2", "sd-small")))
            content.append(self._build_covers(albums, num_rows))
            box.append(content)

        artists = self.top_artists[:num_artist_lines * MAX_LINE_ARTISTS]

        if artists or own_artists_pending():
            content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            add_css_class(content, "sd-dash-latest")
            content.append(new_label(_("The artists I have most"), css_classes=("sd-t2", "sd-small")))

            if artists:
                content.append(FewLines([create_chip(artist) for artist in artists], num_artist_lines))
            else:
                content.append(new_label(_("Reading the tags of your files…"), css_classes=("sd-t2", "sd-small")))

            box.append(content)

        formats_row = self._build_formats_row(summary["formats"])
        formats_row.set_vexpand(True)
        formats_row.set_valign(Gtk.Align.END)
        box.append(formats_row)
        return box

    def fill_empty_collection(self, box):
        """Nothing shared yet, on your profile and in "My collection"."""

        if core.shares is not None and core.shares.file_path_index:
            self.fill_empty_box(box, "sd-fl-library-symbolic", _("No music files"),
                                _("There are no songs in the folders you share."))
            return

        add_button = Gtk.Button(label=_("Add a folder…"))
        add_css_class(add_button, "suggested-action")
        add_css_class(add_button, "sd-empty-button")
        add_button.connect("clicked", self.on_add_shared_folder)
        self.fill_empty_box(box, "sd-fl-library-symbolic", _("You don't share anything yet"),
                            _("On Soulseek, those who share can download."), add_button)

    @staticmethod
    def get_collection(on_read):
        return get_collection_summary(on_read)

    @staticmethod
    def is_reading_collection():
        return collection_pending()

    @staticmethod
    def get_reading_progress():
        return get_collection_progress()

    def _add_collection_numbers(self, header, summary):
        """Beside the title, how large it is and who sees it: by default, only you."""

        numbers = []

        # Not there while the tags are read
        if summary.get("num_albums"):
            numbers.append(ngettext("%(num)s album", "%(num)s albums", summary["num_albums"]) % {
                "num": humanize(summary["num_albums"])})

        if summary.get("num_loose"):
            numbers.append(ngettext("%(num)s loose song", "%(num)s loose songs", summary["num_loose"]) % {
                "num": humanize(summary["num_loose"])})

        if not numbers:
            numbers.append(ngettext("%(num)s file", "%(num)s files", summary["files"]) % {
                "num": humanize(summary["files"])})

        numbers.append(human_size(summary["bytes"]))
        numbers_label = self.add_header_note(header, " · ".join(numbers))
        visibility = config.sections["souldigger"]["profile_collection_visible"]

        if visibility == "nobody":
            mark = create_only_you()
        else:
            # The covers never leave this computer: others read the numbers
            mark = create_seen_mark("sd-eye-symbolic", self._visibility_note(visibility) or _("Public summary"))

        header.insert_child_after(mark, numbers_label)

    def _build_covers(self, albums, num_rows):
        """Albums by their cover: [(folder, album, title, artist)]. A click opens them in "My collection"."""

        grid = Gtk.Grid(column_homogeneous=True, column_spacing=12, row_spacing=12, valign=Gtk.Align.START)
        albums = albums[:num_rows * LATEST_COLUMNS]

        for index in range(max(LATEST_COLUMNS, len(albums))):
            row, column = divmod(index, LATEST_COLUMNS)

            if index >= len(albums):
                grid.attach(Gtk.Box(hexpand=True), column, row, 1, 1)  # with fewer, the covers don't get larger
                continue

            folder_path, album, title, artist = albums[index]
            artist = _("Various artists") if artist == "" else artist or "—"
            cell = AlbumCell(self._get_cover_size())
            cell.cover.can_shrink = True
            self.latest_covers.append(cell.cover)
            cell.labels[-1].set_visible(False)

            if album is not None:
                cell.show_item(AlbumItem(album.folder_path, album, title, artist, "", None), self.covers, False, False)
            else:
                cell.labels[0].set_label(title)
                cell.labels[1].set_label(artist)

            added = format_when(album.added_at) if album is not None else ""
            button = Gtk.Button(child=cell, hexpand=True, valign=Gtk.Align.START,
                                tooltip_text="\n".join(part for part in (title, artist, added) if part))
            add_css_class(button, "flat")
            add_css_class(button, "sd-dash-album")
            button.connect("clicked", lambda _button, path=folder_path: self._open_album(path))
            grid.attach(button, column, row, 1, 1)

        return grid

    def _open_album(self, folder_path):
        """A folder that isn't one album, such as some loose songs, only has a place in Shared folders."""

        if not self.collection_page.show_folder(folder_path):
            self.show_shares(folder_path)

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

        content.append(Meter(formats[0][1] / total))
        shown = [(name, percent(count)) for name, count in formats[:2]]
        others = sum(count for _name, count in formats[2:])
        texts = Gtk.Box(spacing=8)

        for name, value in shown:
            part = Gtk.Box(spacing=4)
            part.append(new_label(value, css_classes=("sd-stats-strong", "sd-small"), ellipsize=False))
            part.append(new_label(name, css_classes=("sd-t2", "sd-small"), ellipsize=False))
            texts.append(part)

        if others:
            texts.append(new_label(_("%s others") % percent(others), css_classes=("sd-t2", "sd-small"),
                                   ellipsize=False))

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

        if self.page_id == "profile" and self.widget.get_mapped():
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

    @staticmethod
    def _visibility_note(value):
        """Next to a title, only when it isn't "Everyone"."""
        return {"following": _("People I follow"), "nobody": _("Only me")}.get(value)

    def on_edit_profile(self, *_args):
        self.show("edit")

    # Edit profile #

    PREVIEW_WIDTH = 360  # as every side pane
    PREVIEW_MIN_PAGE_WIDTH = 960

    def _build_edit_page(self):
        """At the left the cards to edit, at the right the card others see, as Discord's profile editor, and under both
        the bar to save, once there's something to save."""

        self.edit_cards_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        cards_scrolled = self.edit_cards_scrolled = Gtk.ScrolledWindow(
            child=self.edit_cards_box, hscrollbar_policy=Gtk.PolicyType.NEVER, hexpand=True, vexpand=True)

        # The title and the selector on one line, as tall as the title of the cards beside it: both boxes start level
        preview_column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        preview_header = Gtk.Box(spacing=12)
        add_css_class(preview_header, "sd-profile-edit-heading")
        preview_header.append(new_label(_("Preview"), css_classes=("sd-profile-edit-group",), hexpand=True))
        self.edit_preview_id = "digsikah"
        self.edit_preview_selector = self._segmented(
            (("digsikah", "Digsikah"), ("others", _("Other programs"))), self.edit_preview_id,
            self._on_preview_toggled)
        self.edit_preview_selector.set_tooltip_text(_("The other Soulseek programs only show text"))
        preview_header.append(self.edit_preview_selector)
        preview_column.append(preview_header)
        self.edit_preview_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        preview_column.append(self.edit_preview_box)
        preview_scrolled = Gtk.ScrolledWindow(child=preview_column, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                              vexpand=True, hexpand=False)
        preview_scrolled.set_size_request(self.PREVIEW_WIDTH, -1)
        scroll_beside(preview_scrolled, cards_scrolled)

        columns = Gtk.Box(spacing=12, hexpand=True, vexpand=True)
        columns.append(cards_scrolled)
        columns.append(preview_scrolled)

        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, vexpand=True)
        page.append(columns)
        page.append(self._build_save_bar())

        def on_width(width):
            # Without room for both, only the cards
            has_preview = width >= round(self.PREVIEW_MIN_PAGE_WIDTH * get_ui_scale())
            preview_scrolled.set_visible(has_preview)
            # The bar ends where the box above it does: the preview, or the cards, that leave 12 for the scrollbar
            self.edit_save_bar.set_margin_end(0 if has_preview else 12)
            return GLib.SOURCE_REMOVE

        return Clamp(AdaptiveWidth(page, 480, on_width), self.CONTENT_WIDTH)

    def _build_save_bar(self):
        """"You have unsaved changes", Save and Cancel, always in sight however far down you are. It comes up from the
        bottom, so nothing you're reading moves."""

        bar = Gtk.Box(spacing=8, margin_top=12)
        add_css_class(bar, "sd-card")
        add_css_class(bar, "sd-profile-save-bar")
        bar.append(new_label(_("You have unsaved changes"), hexpand=True))
        save_button = Gtk.Button(label=_("_Save"), use_underline=True)
        add_css_class(save_button, "suggested-action")
        save_button.connect("clicked", self.on_edit_save)
        cancel_button = Gtk.Button(label=_("_Cancel"), use_underline=True)
        cancel_button.connect("clicked", lambda *_args: self.go_back())

        for button in (save_button, cancel_button):
            bar.append(button)

        self.edit_save_bar = Gtk.Revealer(child=bar, transition_type=Gtk.RevealerTransitionType.SLIDE_UP,
                                          transition_duration=167)
        return self.edit_save_bar

    def _fill_edit(self):

        from pynicotine.gtkgui.sdprofileedit import ProfileForm  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdprofileedit import build_edit_cards  # pylint: disable=import-outside-toplevel

        clear_box(self.edit_cards_box)
        self.edit_form = ProfileForm(self, self.on_edit_changed)
        self.edit_form.on_open_wishes = self.on_edit_open_wishes
        cards = build_edit_cards(self.edit_form)
        cards.set_margin_end(12)  # The scrollbar goes here, beside the cards and not over them
        self.edit_cards_box.append(cards)
        self.edit_save_bar.set_reveal_child(False)
        self._update_preview()

    def on_edit_changed(self, *_args):

        # The bar to save only when something changed; the preview a moment after you stop typing
        if self.edit_form is None:
            return

        self.edit_save_bar.set_reveal_child(self.edit_form.has_changes())

        if self._preview_timer is not None:
            GLib.source_remove(self._preview_timer)

        self._preview_timer = GLib.timeout_add(250, self._update_preview)

    def _on_preview_toggled(self, button, _param, _box, value):

        if button.get_active() and value != self.edit_preview_id:
            self.edit_preview_id = value
            self._update_preview()

    def _build_text_preview(self, text):
        """What the other programs show: the same text they get."""

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(card, "sd-card")
        add_css_class(card, "sd-profile-card")
        card.append(readable_text(new_label(text, wrap=True)))
        return card

    def _build_preview(self, username, text, likes):
        """The card others see, built by the view of other people's profiles with the text they get."""

        picture_path = os.path.expandvars(config.sections["userinfo"]["pic"] or "")
        picture = None

        if picture_path and os.path.isfile(picture_path):
            picture = Gtk.Picture.new_for_filename(picture_path)
            picture.set_can_shrink(True)
            picture.set_content_fit(Gtk.ContentFit.COVER)
            picture.sd_key = (picture_path, os.path.getmtime(picture_path))
            add_css_class(picture, "sd-profile-picture")

        return self.users_view.person_profile.build_preview(
            username, text, likes, core.users.login_status, picture)

    PREVIEW_KEYS = ("profile_city", "profile_rules", "profile_sections", "profile_recommended",
                    "profile_city_visible", "profile_sections_visible", "profile_rules_visible",
                    "profile_recommended_visible", "profile_wishes_visible", "profile_collection_visible",
                    "profile_collection_size", "profile_collection_genres", "profile_collection_artists")

    def _update_preview(self):
        """What others get, put together with what you're writing: the values are put in the settings only while it's
        built, and the saved ones come back right after (nothing is written to disk). As someone you follow, who sees
        the most."""

        self._preview_timer = None

        if self.edit_form is None:
            return False

        from pynicotine.sdprofiletext import build_profile_text  # pylint: disable=import-outside-toplevel

        values = self.edit_form.get_values()
        options = config.sections["souldigger"]
        saved = {key: options.get(key) for key in self.PREVIEW_KEYS}
        saved_about = config.sections["userinfo"]["descr"]
        saved_likes = config.sections["interests"]["likes"]
        saved_names = options["likes_names"]

        try:
            config.sections["userinfo"]["descr"] = repr(values["about"])
            options["profile_city"] = parse_city(values["city"])
            options["profile_rules"] = list(values["rules"])
            # Also a line without a title, that can't be saved but is there: it's what you're writing
            options["profile_sections"] = [[title, text] for title, text in values["sections"]]
            options["profile_recommended"] = list(values["recommended"])
            options.update(values["visibility"])
            options.update(values["collection"])
            config.sections["interests"]["likes"] = list(values["likes"])
            options["likes_names"] = {**saved_names, **values["likes"]}
            username = core.users.login_username or config.sections["server"]["login"] or "—"

            text = build_profile_text("", followed=True)

            if self.edit_preview_id == "others":
                card = self._build_text_preview(text)
            else:
                card = self._build_preview(username, text, list(values["likes"].values()))
        finally:
            options.update(saved)
            config.sections["userinfo"]["descr"] = saved_about
            config.sections["interests"]["likes"] = saved_likes
            options["likes_names"] = saved_names

        clear_box(self.edit_preview_box)
        card.set_can_target(False)  # a picture of the card, not to be used
        self.edit_preview_box.append(card)
        if "following" in values["visibility"].values():
            note_label = new_label(_("This is how the people you follow see it."), css_classes=("sd-t2", "sd-small"),
                                   wrap=True)
            note_label.set_margin_top(8)
            self.edit_preview_box.append(readable_text(note_label))

        return False

    def on_edit_save(self, *_args):

        if self.edit_form is None or not self.edit_form.validate():
            return

        self.save_profile(**self.edit_form.get_values(), likes_before=self.edit_form.initial["likes"])
        self.edit_form = None
        self._leave_page()

    def on_edit_open_wishes(self, *_args):

        if self.edit_form is not None and self.edit_form.has_changes():
            self._ask_discard(self.on_open_wishes)
            return

        self.on_open_wishes()

    def _ask_discard(self, then):
        """Leaving "Edit profile" with changes: save them, leave them or keep editing (as Windows 11's apps)."""

        def on_response(_dialog, response_id, _data):

            if response_id == "save":
                if self.edit_form is not None and self.edit_form.validate():
                    self.save_profile(**self.edit_form.get_values(), likes_before=self.edit_form.initial["likes"])
                    self.edit_form = None
                    then()

            elif response_id == "discard":
                self.edit_form = None
                then()

        OptionDialog(
            application=self.users_view.window.application,
            title=_("Save the changes to your profile?"),
            message=_("If you don't save them, they're lost."),
            buttons=[("cancel", _("_Cancel")), ("save", _("_Save")), ("discard", _("_Don't save"))],
            callback=on_response
        ).present()

    def _save_likes(self, likes, before):
        """Only what you changed: the ones that follow your folders may have changed while you were editing."""

        from pynicotine.gtkgui.sddiscover import DiscoverPage, remove_like  # pylint: disable=import-outside-toplevel

        discover_page = self.users_view.discover_page

        for key in before:
            if key in likes:
                continue

            if discover_page is not None:
                discover_page.on_remove_artist(None, key)
            else:
                remove_like(key)

        for key, name in likes.items():
            if key not in before:
                DiscoverPage.add_like(name)

    def save_profile(self, about, city, rules, sections, recommended, visibility, collection=None, likes=None,
                     likes_before=()):
        """What "Edit profile" saves, all at once. The rules and "More about me" come as lists, row by row; an old
        text is still read line by line."""

        config.sections["userinfo"]["descr"] = repr(about.strip())
        options = config.sections["souldigger"]
        options["profile_city"] = parse_city(city)
        options["profile_rules"] = parse_rules(rules if isinstance(rules, str) else "\n".join(rules))
        options["profile_sections"] = parse_sections(sections) if isinstance(sections, str) else [
            [title, text] for title, text in sections if title and text]
        options["profile_recommended"] = list(recommended)

        for key, value in (*visibility.items(), *(collection or {}).items()):
            options[key] = value

        if likes is not None:
            self._save_likes(likes, likes_before)

        config.write_configuration()

        if options["profile_collection_visible"] != "nobody":
            get_own_top_artists(0)  # the tags, if they weren't read yet

        # The Likes you removed go away in the next turn of the main loop
        idle_add(self.refresh)

    def on_rules_saved(self, dialog, *_args):

        config.sections["souldigger"]["profile_rules"] = parse_rules(dialog.get_entry_value())
        config.write_configuration()
        self.refresh()

    def on_recommended_folder_selected(self, selected, _data):

        # The folder chooser gives a list of paths, never a single one
        from pynicotine.sdprofiletext import add_recommended  # pylint: disable=import-outside-toplevel

        result = add_recommended(selected)

        if result == "not_shared":
            show_not_shared(self.users_view.window.application)
            return

        if result == "added":
            config.write_configuration()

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

    def _on_folder_artists_read(self):

        if self.page_id == "profile" and self.widget.get_mapped():
            self.refresh()

    def on_choose_picture(self, *_args):

        # The editor cuts a small copy to the shape of the profile
        from pynicotine.gtkgui.sdpicturedialog import edit_profile_picture  # pylint: disable=import-outside-toplevel
        edit_profile_picture(self.users_view.window.application, self.refresh)

    def on_about_saved(self, dialog, *_args):

        text = dialog.get_entry_value().strip()
        config.sections["userinfo"]["descr"] = repr(text)
        config.write_configuration()
        self.refresh()

    # History #

    def _fill_history(self):

        clear_box(self.history_box)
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

        header = Gtk.Box(spacing=12, margin_start=16, margin_end=12, margin_top=8, margin_bottom=8)
        header.append(new_label(_("All Uploads") if is_up else _("All Downloads"),
                                css_classes=("sd-box-title",), ellipsize=False))
        self.history_numbers = full_text_when_cut(new_label(css_classes=("sd-t2",), hexpand=True))
        header.append(self.history_numbers)

        # As wide as what it says, like the field of "My collection"
        self.history_entry = search_entry = Gtk.SearchEntry(
            placeholder_text=_("Search for a user or a file"), text=self.history_filter, max_width_chars=1)
        add_css_class(search_entry, "sd-panel-search")
        search_entry.set_size_request(200, -1)

        # "Denied files" on Statistics opens here with only those; a toggle shows everything again
        refused_button = Gtk.ToggleButton(label=_("Only denied"), active=self.history_only_refused and is_up,
                                          valign=Gtk.Align.CENTER, visible=is_up)
        add_css_class(refused_button, "sd-chip")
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
            # The empty state of every other box, not a grey line at the top
            empty = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, vexpand=True)
            self.fill_empty_box(empty, "sd-history-symbolic", _("Nothing in this period"), "")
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

    def clear_search(self):
        """Esc: first what you searched for, then the page. The name that History was opened with isn't a search."""

        if self.page_id == "collection":
            return clear_text(self.collection_page.search_entry)

        if self.page_id == "history" and self.history_entry.get_text() != (self.history_user or ""):
            return clear_text(self.history_entry)

        return False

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
        item.set_icon(Gio.ThemedIcon.new(get_menu_icon(text)))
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

        roots = tuple(os.path.join(root_path, "") for root_path in get_share_roots())
        shared = [folder_path for folder_path in folder_paths if os.path.join(folder_path, "").startswith(roots)]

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
