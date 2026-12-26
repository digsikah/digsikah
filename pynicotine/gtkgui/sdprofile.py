# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Your own profile, with the history and the statistics of uploads and downloads."""

import os
import threading
import time

from collections import Counter

from gi.repository import Gio
from gi.repository import GLib
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.sdcollection import AUDIO_EXTENSIONS
from pynicotine.sdcollection import album_folder_name
from pynicotine.sdcollection import count_added_this_month
from pynicotine.sdcollection import is_confusing_folder_name
from pynicotine.sdcollection import summarize_collection
from pynicotine.sdtastes import guess_folder_artists
from pynicotine.sdtastes import is_artist_name
from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.gtkgui import sdlayout
from pynicotine.gtkgui.sdlayout import EDGE
from pynicotine.gtkgui.widgets.columnview import format_quality
from pynicotine.gtkgui.widgets.dialogs import OptionDialog
from pynicotine.gtkgui.widgets.popupmenu import add_context_click
from pynicotine.gtkgui.widgets.popupmenu import add_person_menu
from pynicotine.gtkgui.widgets.popupmenu import popup_menu_at
from pynicotine.gtkgui.widgets.sdavatar import get_colour_index
from pynicotine.gtkgui.widgets.sdavatar import get_initial
from pynicotine.gtkgui.widgets.sdboard import scroll_beside
from pynicotine.gtkgui.widgets.sdclamp import AdaptiveWidth
from pynicotine.gtkgui.widgets.sdclamp import Clamp
from pynicotine.gtkgui.widgets.sdclamp import FixedColumn
from pynicotine.gtkgui.widgets.sdclamp import readable_text
from pynicotine.gtkgui.widgets.sdmenuicons import get_menu_icon
from pynicotine.gtkgui.widgets.sdnote import show_saved_note
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import format_country
from pynicotine.gtkgui.widgets.theme import get_flag_icon_name
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.logfacility import log
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import human_size
from pynicotine.utils import human_speed
from pynicotine.utils import humanize
from pynicotine.utils import unescape
from pynicotine.i18n import elide_before_name
from pynicotine.sdpubliccollection import FOLDER_ARTISTS as _FOLDER_ARTISTS
from pynicotine.sdpubliccollection import FOLDER_GENRES as _FOLDER_GENRES
from pynicotine.sdprofiletext import split_collection_lines
from pynicotine.sdquality import unpack_quality
from pynicotine.sdstats import clean_genre
from pynicotine.sdstats import count_by
from pynicotine.sdstats import format_percent
from pynicotine.sdstats import get_total
from pynicotine.gtkgui.sdcommon import call_from_thread
from pynicotine.gtkgui.sdcommon import clear_box
from pynicotine.gtkgui.sdcommon import get_database
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.sdstatsdata import CoverLoader
from pynicotine.gtkgui.sdstatsdata import StatisticsSource
from pynicotine.gtkgui.sdstatsdata import format_files
from pynicotine.gtkgui.sdstatsdata import get_country_name
from pynicotine.gtkgui.sdstatspage import AlbumCell
from pynicotine.gtkgui.sdstatspage import AlbumItem
from pynicotine.gtkgui.sdstatspage import FittingRows
from pynicotine.gtkgui.sdstatspage import Row
from pynicotine.gtkgui.sdstatspage import RowCell
from pynicotine.gtkgui.sdstatspage import StatisticsPage
from pynicotine.gtkgui.sdstatspage import create_reading_notice
from pynicotine.gtkgui.sdstatspage import get_change_texts
from pynicotine.gtkgui.sdstatspage import TileGrid
from pynicotine.gtkgui.widgets.sdcharts import Meter
from pynicotine.gtkgui.widgets.sdselector import SelectorBar
from pynicotine.sddates import format_when
from pynicotine.utils import human_percent

DAY = 24 * 60 * 60
DONE_RESULTS = {"done"}
REFUSED_RESULTS = {"denied", "banned"}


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
        chip = sdlayout.full_text_when_cut(
            Gtk.Label(label=item, halign=Gtk.Align.START, valign=Gtk.Align.CENTER))
        chip.set_ellipsize(Pango.EllipsizeMode.END)
        chip.set_max_width_chars(28)
        add_css_class(chip, "sd-chip")
        wrap_box.append(chip)

    return wrap_box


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


MAX_LATEST_ALBUMS = 4
_COLLECTION = {"key": None, "summary": None, "thread": None, "callbacks": []}


def collection_pending():
    """True while the sizes of your shared files are being read."""
    thread = _COLLECTION["thread"]
    return thread is not None and thread.is_alive()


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

    def read():
        summary = summarize_collection(paths)
        summary["latest"] = [(album, *read_album_title(album)) for album in summary["albums"][:MAX_LATEST_ALBUMS]]
        call_from_thread(_collection_read, key, summary)

    thread = _COLLECTION["thread"] = threading.Thread(target=read, name="DigsikahCollection", daemon=True)
    thread.start()
    return None


def _collection_read(key, summary):

    _COLLECTION["key"] = key
    _COLLECTION["summary"] = summary
    callbacks = _COLLECTION["callbacks"]
    _COLLECTION["callbacks"] = []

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


def _folder_of(virtual_path):

    parts = _split_path(virtual_path)
    return "\\".join(parts[:-1]) if len(parts) > 1 else ""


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

        return _("Done"), "ok"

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


class HistoryData:
    """The rows of History, and its numbers."""

    def __init__(self, rows, direction):

        self.rows = rows
        self.direction = direction
        done = [row for row in rows if row["result"] in DONE_RESULTS]
        self.num_files = len(done)
        self.num_bytes = sum(row["size"] or 0 for row in done)
        self.num_people = len({row["username"] for row in rows})  # also who was denied: History lists them
        self.num_refused = sum(1 for row in rows if row["result"] in REFUSED_RESULTS)
        self.num_albums = len({_folder_of(row["virtual_path"]) for row in done if _folder_of(row["virtual_path"])})


class OwnProfileView:
    """Your profile as a dashboard: who you are, your activity of a period and your collection. A number, an artist or
    a flag opens Statistics with only that ("Your profile › Statistics"; back returns to it). The period is the same
    on every page."""

    CONTENT_WIDTH = 1000  # as Windows 11 Settings
    # History and Statistics are as wide as the profile, so nothing jumps between them; "Edit profile" is a form and
    # stays as Settings
    WIDE_CONTENT_WIDTH = 1320
    PROFILE_CARD_WIDTH = 320
    MIN_CARD_WIDTH = 316
    WIDE_STATS_WIDTH = 940  # the numbers have room for what they were before
    STATS_LINK_WIDTH = 640
    STACKED_WIDTH = 900  # with less, the profile goes over the activity, not beside it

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
        self.crumb_box = None
        self.edit_return_filters = None  # the filters of Statistics, when "Edit profile" was opened from there
        self._history_rows = []
        self._ban_signs = []        # the names (or ⊘) of the page, to follow a ban without redrawing it
        self.stats_ban_marks = []   # those of Statistics, whose rows stay from one time to the next
        self._setting_toggle = False
        self._is_outdated = False   # more tags were read while the page wasn't on screen
        self.opened_from_person = False
        self._before_person = (self.direction, self.period)
        self.edit_form = None
        self._preview_timer = None
        self.history_only_refused = False  # "Denied requests" opens History with only those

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
        # When they don't fit, the four numbers go in two rows of two, and the cards one under the other; in an even
        # narrower window, half a small screen, also who you are and your activity
        self.dash_grids = []
        self.dash_changes = []
        self.stats_link = None
        self.profile_width = self.WIDE_CONTENT_WIDTH
        self.is_profile_stacked = False
        self.history_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, hexpand=True, vexpand=True)
        profile_width = AdaptiveWidth(self.profile_box, 480, self.on_profile_width)
        self.stack.add_named(Gtk.ScrolledWindow(child=self.clamp(profile_width),
                                                hscrollbar_policy=Gtk.PolicyType.NEVER), "profile")
        self.stack.add_named(Clamp(self.history_box, self.WIDE_CONTENT_WIDTH), "history")
        self.stack.add_named(self._build_edit_page(), "edit")
        self.stats_page = StatisticsPage(self)
        self.stack.add_named(self.stats_page.widget, "stats")
        self.widget.append(self.stack)
        self._create_stats_actions()

        for event_name in ("ban-user", "unban-user"):
            events.connect(event_name, self.on_ban_changed)

    def clamp(self, content):
        return Clamp(content, self.WIDE_CONTENT_WIDTH)

    # Toolbar #

    def _build_toolbar(self):

        toolbar = Gtk.Box(spacing=8, margin_top=8)
        add_css_class(toolbar, "sd-own-profile-bar")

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

        # "Customize" (which cards, in what order), only on Statistics
        self.customize_button = Gtk.Button(valign=Gtk.Align.CENTER, tooltip_text=_("Choose the cards to show"))
        customize_content = Gtk.Box(spacing=8)
        customize_content.append(Gtk.Image(icon_name="sd-settings-symbolic"))
        customize_content.append(Gtk.Label(label=_("Customize")))
        self.customize_button.set_child(customize_content)
        self.customize_button.connect("clicked", self.on_customize)

        # "Export CSV", on Statistics and History
        self.stats_menu_button = Gtk.MenuButton(icon_name="sd-more-symbolic", tooltip_text=_("More"),
                                                valign=Gtk.Align.CENTER)
        add_css_class(self.stats_menu_button, "sd-icon-button")
        menu = Gio.Menu()
        menu.append(_("Export as CSV…"), "sdstats.export")
        self.stats_menu_button.set_menu_model(menu)

        self.direction_box = self._segmented(
            (("up", _("Uploads")), ("down", _("Downloads"))), self.direction, self.on_direction_toggled)

        # In a row of their own, under the title, when both don't fit
        self.selectors_box = Gtk.Box(spacing=16)
        self.selectors_box.append(self.direction_box)

        # No "Period:" before the choice: "7 days · 30 days · 1 year · All time" already says it, and the label would
        # cut the title of Statistics
        self.period_box = self._create_period_selector()
        self.selectors_box.append(self.period_box)
        toolbar.append(self.selectors_box)
        toolbar.append(self.customize_button)
        toolbar.append(self.stats_menu_button)

        self.toolbar = toolbar
        self.toolbar_rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.toolbar_rows.append(toolbar)
        return self.toolbar_rows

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
        self.edit_return_filters = filters

    def on_customize(self, button):
        self.stats_page.popup_customize(button)

    def on_toolbar_width(self, width):

        self.toolbar_width = width
        self._place_selectors()
        return GLib.SOURCE_REMOVE

    def _place_selectors(self):
        """Uploads or downloads, and the period, beside the title if they fit, or under it."""

        if not self.toolbar_width or not self.selectors_box.get_visible():
            return

        self._show_privacy_text(True)
        self._move_selectors()

        if self.toolbar.measure(Gtk.Orientation.HORIZONTAL, -1)[1] > self.toolbar_width:
            # Better the icon alone than the title cut
            self._show_privacy_text(False)

    def _show_privacy_text(self, is_shown):
        self.privacy_label.set_visible(is_shown)
        self.privacy_button.set_tooltip_text(None if is_shown else self.privacy_label.get_label())

    def _move_selectors(self):

        is_under = self.selectors_box.get_parent() is self.toolbar_rows
        width = self.toolbar.measure(Gtk.Orientation.HORIZONTAL, -1)[1]

        if is_under:
            width += self.selectors_box.measure(Gtk.Orientation.HORIZONTAL, -1)[1] + self.toolbar.get_spacing()

        if (width > self.toolbar_width) == is_under:
            return

        self.selectors_box.get_parent().remove(self.selectors_box)

        if is_under:
            self.toolbar.insert_child_after(self.selectors_box, self.customize_button.get_prev_sibling())
        else:
            self.toolbar_rows.append(self.selectors_box)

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

    def _create_period_selector(self):
        return self._segmented(
            (("7", _("7 days")), ("30", _("30 days")), ("365", _("1 year")), ("all", _("All time"))),
            self.period, self.on_period_toggled)

    def _update_toolbar(self):

        is_profile = self.page_id in {"profile", "edit"}

        for widget in (self.selectors_box, self.stats_menu_button):
            widget.set_visible(not is_profile)

        # The title lined up with the page under it ("Edit profile" is narrower)
        maximum = self.CONTENT_WIDTH if self.page_id == "edit" else self.WIDE_CONTENT_WIDTH

        if self.toolbar_clamp.maximum != maximum:
            self.toolbar_clamp.maximum = maximum
            self.toolbar_clamp.queue_resize()

        self.customize_button.set_visible(self.page_id == "stats")
        self.privacy_button.set_visible(self.page_id == "stats")
        self._place_selectors()

    # Showing #

    def show(self, page_id=None, history_filter=None, direction=None, filters=None):
        """filters: what Statistics starts with, {kind: value}."""

        if page_id is not None:
            if page_id == "edit" and self.page_id != "edit":
                self.edit_form = None  # always start from what's saved
                self.edit_return_filters = None

            if page_id != "history":
                self.history_only_refused = False

            self.page_id = page_id

        if history_filter is not None:
            # "Show all in your history" from someone's profile: their rows, from the beginning
            self.history_filter = history_filter
            self.period = "all"

        if direction is not None:
            self.direction = direction

        self.stats_page.filters = dict(filters or {})
        self.source.load()
        self._update_selectors()
        self.refresh()

    def _open_statistics(self, direction="up", filters=None, card_id=None):
        """From a number or a name of your profile: at the top of the page, or at the card that says more of it."""

        self.show("stats", direction=direction, filters=filters)
        self.stats_page.show_from_card(card_id)

    def _update_selectors(self):

        for box, value in ((self.direction_box, self.direction), (self.period_box, self.period)):
            for button in _children(box):
                if button.sd_value == value and not button.get_active():
                    self._setting_toggle = True
                    button.set_active(True)
                    self._setting_toggle = False

    def go_back(self):
        """Back and Esc on History and Statistics return to the dashboard first; opened from someone's "Between you
        two", to their profile, without their filter."""

        if self.opened_from_person:
            self.opened_from_person = False
            self.page_id = "profile"
            self.history_filter = ""
            self.direction, self.period = self._before_person
            return False

        if self.page_id == "profile":
            return False

        if self.page_id == "edit" and self.edit_form is not None and self.edit_form.has_changes():
            self._ask_discard(self._leave_page)
            return True

        self._leave_page()
        return True

    def _leave_page(self):
        """To the dashboard, or to Statistics as you left it if "Edit profile" was opened from there."""

        filters, self.edit_return_filters = self.edit_return_filters, None

        if self.page_id == "edit" and filters is not None:
            self.show("stats", filters=filters)
            return

        self.show("profile")

    def _on_crumb(self, *_args):
        """"Your profile" in the path always goes there."""
        self.edit_return_filters = None
        self.go_back()

    def get_place_state(self):
        """The page you were on, and the filters, to come back to it."""
        return (self.page_id, self.history_filter, self.direction, self.period, self.opened_from_person,
                getattr(self, "_before_person", None), dict(self.stats_page.filters))

    def show_place_state(self, state):

        page_id, history_filter, direction, period, opened_from_person, before_person, filters = state
        self.opened_from_person = opened_from_person

        if before_person is not None:
            self._before_person = before_person

        self.period = period
        self.history_filter = history_filter
        self.show(page_id, direction=direction, filters=filters)

    def show_person_history(self, username, direction):
        """Your History with only what you and this person exchanged."""

        self._before_person = (self.direction, self.period)
        self.history_only_refused = False
        self.users_view.show_own_profile("history")
        self.opened_from_person = True
        self.show("history", history_filter=username, direction=direction)

    def _fill_crumb(self):

        clear_box(self.crumb_box)

        if self.page_id == "profile":
            title = new_label(_("Your profile"), css_classes=("sd-person-title", "sd-own-profile-title"))
            self.crumb_box.append(title)
            return

        crumb = Gtk.Button(label=_("Your profile"), valign=Gtk.Align.CENTER, tooltip_text=_("Back to your profile"))
        add_css_class(crumb, "flat")
        add_css_class(crumb, "sd-person-crumb")
        add_css_class(crumb, "sd-own-profile-crumb-first")
        crumb.connect("clicked", self._on_crumb)
        self.crumb_box.append(crumb)
        separator = Gtk.Image(icon_name="sd-chevron-right-symbolic", valign=Gtk.Align.CENTER)
        add_css_class(separator, "sd-crumb-sep")
        self.crumb_box.append(separator)
        page_title = {"history": _("History"), "edit": _("Edit profile")}.get(self.page_id, _("Statistics"))
        self.crumb_box.append(new_label(page_title, css_classes=("sd-person-title",)))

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
        else:
            self._load_data()

            if self.page_id == "history":
                self._fill_history()
            else:
                self.stats_page.refresh()

        self._update_toolbar()

    def on_ban_changed(self, username, *_args):
        """The red name (or ⊘) comes and goes in place: the list keeps its scroll position."""

        from pynicotine.gtkgui.sdusers import update_banned_mark  # pylint: disable=import-outside-toplevel

        for widget in self._ban_signs + self.stats_ban_marks:
            if widget.sd_username != username:
                continue

            if isinstance(widget, Gtk.Image):
                update_banned_mark(widget, username)
            else:
                _update_banned_name(widget)

    def _load_data(self):
        self.data = HistoryData(
            self.source.get_rows(self.direction, self.source.get_period(self.period)), self.direction)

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
            selector_bar.call_when_there(self._refresh_after_selector)

    def on_period_toggled(self, button, _pspec, selector_bar, period):

        if button.get_active() and not self._setting_toggle:
            self.set_period(period, selector_bar)

    def set_period(self, period, selector_bar=None):
        """selector_bar: the one it was chosen in. Its piece answers the click, and the page changes as it arrives: on
        the profile the whole page is made again, the selector too."""

        self.period = period
        self.stats_page.forget_period_filters()
        self._update_selectors()

        if selector_bar is not None:
            selector_bar.call_when_there(self._refresh_after_selector)
        else:
            self._refresh_after_selector()

    def _refresh_after_selector(self):

        if self.page_id == "profile":
            # Once its selector has finished: the page is made again with it
            GLib.idle_add(self._refresh_profile_later)
        elif self.page_id != "edit":
            self.refresh()

    # Profile #

    # Three rows in each card, and up to six when the profile on the left is taller
    DASHBOARD_ROWS = 3
    DASHBOARD_MAX_ROWS = 8
    DASHBOARD_FLAGS = 4

    def _fill_profile(self):
        """On the left who you are, as a sheet; on the right your activity in a period, what they download most, your
        collection and the latest activity. Both columns end at the same height, and what the window has left over
        stays under them."""

        had_focus = self._is_focus_in_period_selector()
        clear_box(self.profile_box)
        self.dash_grids.clear()
        self.dash_changes.clear()
        self.latest_covers.clear()
        username = core.users.login_username or config.sections["server"]["login"] or "—"

        left = self._build_profile_card(username)

        if self.is_profile_stacked:
            self.profile_box.append(left)
        else:
            column = FixedColumn(left)
            column.set_valign(Gtk.Align.FILL)  # the card ends where the boxes on the right end
            self.profile_box.append(column)

        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, hexpand=True)
        period = self.source.get_period(self.period)
        uploads = self.source.get_statistics("up").get_period_transfers(period)
        right.append(self._build_stats_box(period, uploads))

        # When the card on the left is taller, the artists and the genres grow, with more rows, to end at the same
        # height. The covers of the collection don't grow: it only does when there are no more rows to show
        has_more_rows = any(len([count for count in count_by(uploads, kind) if count.key is not None])
                            > self.DASHBOARD_ROWS for kind in ("artist", "genre"))
        last = self._cards_grid()
        last.set_vexpand(not has_more_rows)
        last.add_tile(self._build_collection_box())
        last.add_tile(self._build_recent_box())
        right.append(last)
        self.profile_box.append(right)

        if had_focus:
            for button in _children(self.dash_period_box):
                if button.get_active():
                    button.grab_focus()

    def _is_focus_in_period_selector(self):

        focused = self.widget.get_root().get_focus() if self.widget.get_root() is not None else None
        period_box = getattr(self, "dash_period_box", None)
        return focused is not None and period_box is not None and focused.is_ancestor(period_box)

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

        # Only the numbers others see of you; what you share is in Your collection
        left.append(Gtk.Separator())
        own_stats = core.users.watched.get(username) if core.users is not None else None
        upload_speed = own_stats.stats.upload_speed if own_stats is not None else 0
        slots = config.sections["transfers"]["uploadslots"]
        num_active = sum(len(uploads) for uploads in core.uploads.active_users.values()) \
            if core.uploads is not None else 0
        free_slots = max(0, slots - num_active)

        facts = Gtk.Grid(column_spacing=8, row_spacing=8)
        add_css_class(facts, "sd-profile-facts")

        for row_num, (icon_name, title, value) in enumerate((
            ("sd-arrow-upload-symbolic", _("Upload speed"), human_speed(upload_speed) if upload_speed else "—"),
            ("sd-fl-server-symbolic", _("Upload slots"),
             _("%(free)s free of %(total)s") % {"free": free_slots, "total": slots})
        )):
            icon = Gtk.Image(icon_name=icon_name)
            add_css_class(icon, "sd-t2")
            facts.attach(icon, 0, row_num, 1, 1)
            facts.attach(new_label(title, css_classes=("sd-t2",), hexpand=True), 1, row_num, 1, 1)
            facts.attach(new_label(value, xalign=1, css_classes=("sd-profile-value",), ellipsize=False), 2, row_num,
                         1, 1)

        left.append(facts)
        return left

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
        self.following_link = self._dash_link(text, self.users_view.show_following)
        row.append(self.following_link)
        return row

    def _build_text_blocks(self, box):
        """What others read, as sections with a title at 12: About me, More about me, My rules (one ✓ per rule),
        Albums I recommend and Looking for. An empty section says what goes there and links to its card in "Edit
        profile"."""

        from pynicotine.sdprofiletext import get_collection_lines  # pylint: disable=import-outside-toplevel
        from pynicotine.sdprofiletext import get_profile_wishes, get_recommended, get_rules, get_sections
        from pynicotine.sdprofiletext import MAX_RECOMMENDED  # pylint: disable=import-outside-toplevel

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

        recommended = get_recommended()

        section = _section(spacing=4)
        note = self._visibility_note(options.get("profile_recommended_visible"))

        if recommended:
            count = _("%(num)s of %(total)s") % {"num": len(recommended), "total": MAX_RECOMMENDED}
            note = " · ".join(part for part in (note, count) if part)

        section.append(section_header(_("Albums I recommend"), note))

        for folder_path, title in recommended:
            section.append(album_row(title, folder_path))

        if not recommended:
            section.append(self.text_with_link(_("None yet."), _("Add some"), "recommended"))

        sections_box.append(section)

        visibility = options["profile_collection_visible"]
        collection_lines = get_collection_lines() if visibility != "nobody" else []

        if collection_lines:
            # Your own numbers are in "Your collection": here, only once others see it
            section = _section()
            section.append(section_header(_("My collection"), self._visibility_note(visibility)))
            section.append(collection_blocks(collection_lines))
            sections_box.append(section)

        likes = config.sections["interests"]["likes"]

        from pynicotine.gtkgui.sddiscover import get_like_name  # pylint: disable=import-outside-toplevel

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
        GLib.idle_add(self._scroll_to_edit_card, card_id)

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
    def _dash_box(title, controls=()):
        """A card with its 48 px header, as those of Statistics: the title and, at the right, its controls."""

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(box, "sd-card")
        add_css_class(box, "sd-dash-box")

        header = Gtk.Box(spacing=12)
        add_css_class(header, "sd-dash-header")
        header.append(new_label(title, css_classes=("sd-box-title",), hexpand=True))

        for control in controls:
            control.set_valign(Gtk.Align.CENTER)
            header.append(control)

        box.append(header)
        return box

    @staticmethod
    def _dash_link(text, callback):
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

    def _tiles(self, num_columns, min_tile_width=0, spacing=0):

        grid = TileGrid(num_columns, min_tile_width, spacing)
        grid.set_width(self._get_tiles_width())
        self.dash_grids.append(grid)
        return grid

    def _get_tiles_width(self):
        return self.profile_width - (0 if self.is_profile_stacked else self.PROFILE_CARD_WIDTH + 12)

    def _cards_grid(self):
        return self._tiles(2, min_tile_width=self.MIN_CARD_WIDTH, spacing=12)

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

        for grid in self.dash_grids:
            grid.set_width(self._get_tiles_width())

        if self.stats_link is not None:
            self._fit_stats_box()

        for cover in self.latest_covers:
            cover.set_size(self._get_latest_cover_size())

        return GLib.SOURCE_REMOVE

    @staticmethod
    def _cell_content(title, value, detail=None, opens_list=False):
        """A number as on Statistics: what it is, the number, and a grey line. detail: a text or a widget."""

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        add_css_class(content, "sd-stats-figure")
        title_label = new_label(title, css_classes=("sd-t2", "sd-small"))

        if opens_list:
            # What says that a click opens something here, as in a drop-down button
            title_row = Gtk.Box(spacing=4)
            title_row.append(title_label)
            title_row.append(opens_icon())
            title_label = title_row

        content.append(title_label)
        content.append(new_label(value, css_classes=("sd-profile-tile-value",)))
        content.append(new_label(detail or "\u00a0", css_classes=("sd-t2", "sd-small"))
                       if not isinstance(detail, Gtk.Widget) else detail)
        return content

    @staticmethod
    def _cell_button(content, callback, tooltip=None):

        button = Gtk.Button(child=content, tooltip_text=tooltip)
        add_css_class(button, "flat")
        add_css_class(button, "sd-dash-cell")
        button.connect("clicked", lambda *_args: callback())
        return button

    @staticmethod
    def _cell_with_buttons(content, callback):
        """A number that can be clicked and has buttons of its own: a button inside another would press both."""

        button = Gtk.Button()
        add_css_class(button, "flat")
        add_css_class(button, "sd-dash-cell")
        button.connect("clicked", lambda *_args: callback())
        button.update_property([Gtk.AccessibleProperty.LABEL], [content.get_first_child().get_label()])
        click = Gtk.GestureClick()
        click.connect("released", lambda *_args: callback())
        content.add_controller(click)
        cell = Gtk.Overlay(child=button)
        add_css_class(cell, "sd-dash-cell-over")
        cell.add_overlay(content)
        cell.set_measure_overlay(content, True)
        return cell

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
            self._empty_box(box, "sd-history-symbolic", title, _("But there is activity from before."), button)
            return

        if is_up:
            button = Gtk.Button(child=self._icon_and_label("sd-shared-folder-symbolic", _("See what you share")))
            button.connect("clicked", lambda *_args: self.show_shares())
            self._empty_box(box, "sd-arrow-upload-symbolic", _("Nobody has downloaded anything from you yet"),
                            _("When someone downloads a file of yours, you'll see here who they are, where they are "
                              "from and what they like."), button)
            return

        button = Gtk.Button(child=self._icon_and_label("sd-search-symbolic", _("Search for music")))
        button.connect("clicked", self.on_search_music)
        self._empty_box(box, "sd-arrow-download-symbolic", _("You haven't downloaded anything yet"),
                        _("When you download music, you'll see here which artists and genres you go for most."), button)

    def on_search_music(self, *_args):

        window = self.users_view.window
        self.users_view.hide_own_profile()
        window.change_main_page(window.search_page)
        window.search_entry.grab_focus()

    def _empty_box(self, content, icon_name, title, text, button=None):
        """An empty box says what will be there and, if something is needed, what to do."""

        state = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, halign=Gtk.Align.CENTER,
                        valign=Gtk.Align.CENTER, vexpand=True)
        add_css_class(state, "sd-dash-empty")
        icon = Gtk.Image(icon_name=icon_name, halign=Gtk.Align.CENTER)
        add_css_class(icon, "sd-empty-icon")
        state.append(icon)
        state.append(new_label(title, css_classes=("sd-empty-title",), xalign=0.5, ellipsize=False))
        text_label = new_label(text, css_classes=("sd-empty-text",), xalign=0.5, wrap=True)
        text_label.set_justify(Gtk.Justification.CENTER)
        state.append(readable_text(text_label, centred=True))

        if button is not None:
            button.set_halign(Gtk.Align.CENTER)
            button.set_margin_top(8)
            state.append(button)

        content.append(state)

    # Statistics #

    def _build_stats_box(self, period, uploads):
        """All that the period changes, in one card: the numbers and, under them, what they download most."""

        self.dash_period_box = self._create_period_selector()
        self.stats_link = self._dash_link(_("All statistics"), self._open_statistics)
        self.stats_link.update_property([Gtk.AccessibleProperty.LABEL], [_("All statistics")])
        box = self._dash_box(_("Statistics"), (self.dash_period_box, self.stats_link))
        self.dash_period_box.set_sensitive(self.source.has_history)

        up_total = get_total(uploads)
        down_total = get_total(self.source.get_statistics("down").get_period_transfers(period))
        cells = self._tiles(4, min_tile_width=196)

        for title, total, direction in ((_("Files uploaded"), up_total, "up"),
                                        (_("Files downloaded"), down_total, "down")):
            cells.add_tile(self._build_files_cell(title, direction, period, total))

        cells.add_tile(self._cell_with_buttons(
            self._build_people_cell(uploads, up_total), lambda: self._open_statistics(card_id="users")))
        cells.add_tile(self._build_denied_cell(period))
        box.append(cells)
        self._fit_stats_box()

        if uploads:
            top = self._tiles(2, min_tile_width=self.MIN_CARD_WIDTH)
            top.set_vexpand(True)
            top.add_tile(self._build_top_list("artist", period, uploads))
            top.add_tile(self._build_top_list("genre", period, uploads))
        else:
            top = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            self.fill_empty_activity(top, True, period, bool(self.source.get_statistics("up").transfers),
                                     lambda: self.set_period("all"))

        add_css_class(top, "sd-dash-part")
        box.append(top)
        return box

    def _build_files_cell(self, title, direction, period, total):
        """Files uploaded or downloaded: how much they are and, where it fits, if there are more or less than before."""

        size = human_size(total.num_bytes)
        content = self._cell_content(title, humanize(total.num_files), size)

        if period.previous is not None:
            before = get_total(self.source.get_statistics(direction).get_period_transfers(period, previous=True))

            if before.num_files:
                change, tooltip = get_change_texts(period, total.num_files, before.num_files)
                content.set_tooltip_text(f"{change}\n{tooltip}")
                self.dash_changes.append((content.get_last_child(), size, f"{size} · {change}"))

        return self._cell_button(content, lambda: self._open_statistics(direction))

    def _fit_stats_box(self):
        """In a narrow window, the header and the numbers say less."""

        width = self._get_tiles_width()

        for label, short, long in self.dash_changes:
            label.set_label(long if width >= self.WIDE_STATS_WIDTH else short)

        # Only the chevron
        has_room = width >= self.STATS_LINK_WIDTH
        self.stats_link.get_child().get_first_child().set_visible(has_room)
        self.stats_link.set_tooltip_text(None if has_room else _("All statistics"))

    def _build_people_cell(self, uploads, total):
        """"Users who downloaded from you": how many, from how many countries, and the flags of the first ones: each
        opens Statistics with only that country."""

        countries = [count for count in count_by(uploads, "country") if count.key is not None]
        unknown = {transfer.username for transfer in uploads if transfer.country is None}
        detail = Gtk.Box(spacing=4)

        if countries:
            detail.append(new_label(ngettext("%(num)s country", "%(num)s countries", len(countries)) % {
                "num": humanize(len(countries))}, css_classes=("sd-t2", "sd-small"), ellipsize=False))

        for count in countries[:self.DASHBOARD_FLAGS]:
            name = get_country_name(count.key)
            # The flags as the pictures of the country lists (FlagKit), not as emojis: Windows' emoji font has no flags
            # and shows the letters ("GB")
            flag = Gtk.Image(icon_name=get_flag_icon_name(count.key))
            add_css_class(flag, "sd-dash-flag")
            button = Gtk.Button(child=flag, tooltip_text=name, valign=Gtk.Align.CENTER)
            button.update_property([Gtk.AccessibleProperty.LABEL], [name])
            add_css_class(button, "flat")
            add_css_class(button, "sd-dash-flag-button")
            button.connect("clicked", lambda _button, code=count.key: self._open_statistics(
                filters={"country": code}))
            detail.append(button)

        if not countries:
            detail.append(new_label("", css_classes=("sd-t2", "sd-small")))

        content = self._cell_content(_("Users who downloaded from you"), humanize(len(total.usernames)), detail)

        if unknown:
            content.set_tooltip_text(ngettext("%(num)s with no known country", "%(num)s with no known country",
                                              len(unknown)) % {"num": humanize(len(unknown))})

        return content

    def _build_denied_cell(self, period):
        """Denied requests: most are from users who don't share, not from the lock."""

        reasons = Counter(row["reason"] for row in self.source.get_rows("up", period)
                          if row["result"] in REFUSED_RESULTS)
        num_refused = sum(reasons.values())
        lines = []

        if reasons["no_share"]:
            lines.append(ngettext("%(num)s to a user who doesn't share", "%(num)s to users who don't share",
                                  reasons["no_share"]) % {"num": humanize(reasons["no_share"])})

        if reasons["locked"]:
            lines.append(ngettext("%(num)s because of the lock", "%(num)s because of the lock",
                                  reasons["locked"]) % {"num": humanize(reasons["locked"])})

        others = num_refused - reasons["no_share"] - reasons["locked"]

        if others and lines:
            lines.append(ngettext("%(num)s for other reasons", "%(num)s for other reasons", others) % {
                "num": humanize(others)})

        content = self._cell_content(_("Denied requests"), humanize(num_refused), lines[0] if lines else None)

        if not num_refused:
            return content

        return self._cell_button(
            content, self.show_denied, tooltip="\n".join(lines) if len(lines) > 1 else None)

    def show_denied(self):

        self.history_filter = ""
        self.history_only_refused = True
        self.show("history", direction="up")

    def _build_top_list(self, kind, period, uploads):
        """The first three artists or genres, as on Statistics, where a click goes with only that one."""

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(box, "sd-dash-top")
        box.append(new_label(_("Artists they download most") if kind == "artist" else _("Genres they download most"),
                             css_classes=("sd-box-title",)))
        box.set_vexpand(True)

        if self.source.is_reading("up", period):
            box.append(create_reading_notice(3))
            return box

        counts = [count for count in count_by(uploads, kind) if count.key is not None][:self.DASHBOARD_MAX_ROWS]
        rows = FittingRows(40, self.DASHBOARD_ROWS)
        values = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)  # every bar ends at the same place
        num_songs = sum(1 for transfer in uploads if transfer.is_song)

        for count in counts:
            value = format_files(count.num_files) if kind == "artist" else format_percent(count.num_files, num_songs)
            cell = RowCell()
            cell.show_row(Row(count.key, count.key, count.num_files / counts[0].num_files, value))
            values.add_widget(cell.value_label)
            button = Gtk.Button(child=cell)
            add_css_class(button, "flat")
            add_css_class(button, "sd-stats-row-button")
            button.connect("clicked", lambda _button, key=count.key: self._open_statistics(
                filters={kind: key}))
            create_menu = self.create_item_menu if kind == "artist" else self.create_genre_menu
            add_context_click(button, lambda pos_x, pos_y, button=button, key=count.key, create_menu=create_menu: (
                popup_menu_at(button, create_menu(key), pos_x, pos_y) or True))
            rows.append(button)

        box.append(rows)

        if not counts:
            note = new_label(_("No song of this period has an artist tag.") if kind == "artist"
                             else _("No song of this period has a genre tag."), css_classes=("sd-t2",), wrap=True)
            note.set_margin_start(16)
            note.set_margin_end(16)
            note.set_margin_top(12)
            box.append(readable_text(note))

        return box

    def _refresh_profile_later(self):

        if self.page_id == "profile":
            self.refresh()

        return False

    # Your collection #

    def _build_collection_box(self):

        link = self._dash_link(_("All your collection"), self.show_shares)
        box = self._dash_box(_("Your collection"), (link,))
        summary = get_collection_summary(self._on_collection_read)

        if summary is None or not summary["files"]:
            if summary is None and collection_pending():
                note = new_label(_("Counting your shared files…"), css_classes=("sd-t2",))
                note.set_margin_start(16)
                note.set_margin_top(12)
                box.append(note)
                return box

            add_button = Gtk.Button(label=_("Add a folder…"))
            add_css_class(add_button, "suggested-action")
            add_css_class(add_button, "sd-empty-button")
            add_button.connect("clicked", self.on_add_shared_folder)
            self._empty_box(box, "sd-fl-library-symbolic", _("You don't share anything yet"),
                            _("On Soulseek, those who share can download. Choose the folder of your music and you'll "
                              "see here how many albums, artists and formats you have."), add_button)
            return box

        num_new = count_added_this_month(summary["albums"])
        albums_text = _("+%(num)s this month") % {"num": humanize(num_new)} if num_new else ngettext(
            "in %(num)s folder", "in %(num)s folders", summary["folders"]) % {"num": humanize(summary["folders"])}
        cells = self._tiles(3)
        cells.set_column_homogeneous(False)  # in half a screen, only the artist can be cut
        # Not to be clicked: they would only do the same as "All your collection"
        cells.add_tile(self._cell_content(
            _("Files"), humanize(summary["files"]), human_size(summary["bytes"])))
        cells.add_tile(self._cell_content(
            _("Albums"), humanize(len(summary["albums"])), new_label(albums_text, css_classes=("sd-t2", "sd-small"),
                                                                     ellipsize=False)))
        cells.add_tile(self._build_artists_cell())
        box.append(cells)

        if summary["latest"]:
            box.append(self._build_latest_albums(summary["latest"]))

        box.append(self._build_formats_row(summary["formats"]))
        return box

    def _build_latest_albums(self, albums):
        """The last albums that got to your shares, by their cover. A click opens them there."""

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, vexpand=True)
        add_css_class(content, "sd-dash-latest")
        content.append(new_label(_("The latest albums you added"), css_classes=("sd-t2", "sd-small")))
        grid = Gtk.Grid(column_homogeneous=True, column_spacing=12, valign=Gtk.Align.START)

        for column in range(MAX_LATEST_ALBUMS):
            if column >= len(albums):
                grid.attach(Gtk.Box(hexpand=True), column, 0, 1, 1)  # with fewer, the covers don't get larger
                continue

            album, title, artist = albums[column]
            artist = _("Various artists") if artist == "" else artist or "—"
            cell = AlbumCell(self._get_latest_cover_size())
            cell.cover.can_shrink = True
            self.latest_covers.append(cell.cover)
            cell.labels[-1].set_visible(False)
            cell.show_item(AlbumItem(album.folder_path, album, title, artist, "", None), self.covers, False, False)
            button = Gtk.Button(child=cell, hexpand=True, valign=Gtk.Align.START,
                                tooltip_text="\n".join((title, artist, format_when(album.added_at))))
            add_css_class(button, "flat")
            add_css_class(button, "sd-dash-album")
            button.connect("clicked", lambda _button, path=album.folder_path: self.show_shares(path))
            grid.attach(button, column, 0, 1, 1)

        content.append(grid)
        return content

    def _get_latest_cover_size(self):
        """As wide as its column: the card has half the width, or all of it when they go one under the other."""

        width = self._get_tiles_width()

        if width >= 2 * self.MIN_CARD_WIDTH:
            width = (width - 12) / 2

        return max(0, int((width - 2 - 2 * 16 - (MAX_LATEST_ALBUMS - 1) * 12) / MAX_LATEST_ALBUMS))

    def _build_artists_cell(self):

        artists = get_own_top_artists(None, self._on_folder_artists_read)

        if not artists:
            text = _("Reading the tags of your files…") if own_artists_pending() else _("No artist recognised yet")
            return self._cell_content(_("Artists"), "—" if own_artists_pending() else "0", text)

        detail = sdlayout.full_text_when_cut(
            new_label(_("mostly %s") % artists[0][0], css_classes=("sd-t2", "sd-small")))
        content = self._cell_content(_("Artists"), humanize(len(artists)), detail, opens_list=True)
        flyout = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        flyout.append(new_label(_("The artists you have most"), css_classes=("sd-list-strong",)))
        grid = Gtk.Grid(column_spacing=12, row_spacing=6)
        maximum = artists[0][1] or 1

        for row_num, (artist, count) in enumerate(artists[:10]):
            grid.attach(new_label(str(row_num + 1), css_classes=("sd-t2",)), 0, row_num, 1, 1)
            name_label = new_label(artist)
            name_label.set_width_chars(18)
            name_label.set_max_width_chars(24)
            grid.attach(name_label, 1, row_num, 1, 1)
            level = _bar(count / maximum)
            level.set_size_request(96, -1)
            grid.attach(level, 2, row_num, 1, 1)
            grid.attach(new_label(ngettext("%(num)s file", "%(num)s files", count) % {"num": humanize(count)},
                                  xalign=1, css_classes=("sd-t2",), ellipsize=False), 3, row_num, 1, 1)

        flyout.append(grid)
        return self._cell_flyout(content, flyout)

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
        """"All your collection": the Shares section, or one of its folders."""

        window = self.users_view.window
        self.users_view.hide_own_profile()
        window.change_main_page(window.myshares.page)

        if folder_path is not None:
            window.myshares.show_item(folder_path)

    def on_add_shared_folder(self, *_args):

        window = self.users_view.window
        self.users_view.hide_own_profile()
        window.change_main_page(window.myshares.page)
        window.myshares.on_add_folder()

    # Latest activity #

    def _build_recent_box(self):

        link = self._dash_link(_("All your history"), self.show_history)
        box = self._dash_box(_("Latest activity"), (link,))
        database = get_database()
        rows, repeats = group_repeated(
            database.get_transfers(limit=self.DASHBOARD_MAX_ROWS * 10) if database is not None else [],
            self.DASHBOARD_MAX_ROWS)

        if not rows:
            self._empty_box(box, "sd-history-symbolic", _("No activity at all yet"),
                            _("Downloads and uploads will show up here as they happen."))
            return box

        content = FittingRows(48, self.DASHBOARD_ROWS)
        add_css_class(content, "sd-dash-recent")

        for row, times in zip(rows, repeats):
            content.append(self._build_recent_row(row, times))

        box.append(content)
        return box

    def _build_recent_row(self, row, times):
        """The file, and under it who and how big it is (or why not); when it was, at the right."""

        is_up = (row["direction"] == "up")
        username = row["username"]
        line = Gtk.Box(spacing=12)
        add_css_class(line, "sd-dash-recent-row")
        icon = Gtk.Image(icon_name="sd-arrow-upload-symbolic" if is_up else "sd-arrow-download-symbolic",
                         tooltip_text=_("Uploaded") if is_up else _("Downloaded"), valign=Gtk.Align.CENTER)
        add_css_class(icon, "sd-t2")
        line.append(icon)

        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
        file_label = new_label(self._history_file_text(row["virtual_path"]))
        file_label.set_tooltip_text(row["virtual_path"])
        texts.append(file_label)

        details = Gtk.Box()
        name_label = new_label(username, css_classes=("sd-t2", "sd-small"))
        name_label.sd_username = username
        _show_ban_in_name(name_label)
        _update_banned_name(name_label)
        self._ban_signs.append(name_label)
        details.append(name_label)

        if row["result"] in DONE_RESULTS:
            result = human_size(row["size"]) if row["size"] else "—"
        else:
            result = describe_result(row)[0]

        # It can be cut too: "Refusé · ne partage pas" didn't fit in half a screen, and the card went out of the page
        details.append(new_label(f" · {result}", css_classes=("sd-t2", "sd-small")))
        texts.append(details)
        line.append(texts)

        when_label = new_label(format_when(times[0]), xalign=1, css_classes=("sd-t2", "sd-small"), ellipsize=False)

        if len(times) > 1:
            when_label.set_tooltip_text(ngettext("%(num)s time", "%(num)s times", len(times)) % {
                "num": humanize(len(times))} + "\n" + "\n".join(format_when(timestamp) for timestamp in times))

        line.append(when_label)
        add_person_menu(line, self.users_view.window.application, lambda: username)
        return line

    def show_history(self):
        self.history_filter = ""
        self.show("history")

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
            button.set_size_request(120, -1)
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
        GLib.idle_add(self.refresh)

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
        data = self.data
        is_up = (self.direction == "up")

        tiles = Gtk.Box(spacing=12, homogeneous=True)
        refused_title = _("Denied requests") if is_up else _("Albums")
        refused_value = humanize(data.num_refused) if is_up else humanize(data.num_albums)

        for title, value, css_class in (
            (_("Files uploaded") if is_up else _("Files downloaded"), humanize(data.num_files), None),
            (_("Data sent") if is_up else _("Data received"), human_size(data.num_bytes), None),
            (_("Different people"), humanize(data.num_people), None),
            (refused_title, refused_value, None)  # not red
        ):
            tile = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            add_css_class(tile, "sd-card")
            add_css_class(tile, "sd-profile-tile")
            tile.append(new_label(title, css_classes=("sd-t2",)))
            value_label = new_label(value, css_classes=("sd-profile-tile-value",))

            if css_class:
                add_css_class(value_label, css_class)

            tile.append(value_label)
            tiles.append(tile)

        self.history_box.append(tiles)

        # "Who downloads most from you" is on Statistics only, not twice
        body = Gtk.Box(spacing=12, vexpand=True)
        body.append(self._build_history_list(data, is_up))
        self.history_box.append(body)

    def _build_history_list(self, data, is_up):

        card = _card(spacing=0)
        card.set_hexpand(True)
        add_css_class(card, "sd-profile-history")

        header = Gtk.Box(spacing=12, margin_start=16, margin_end=12, margin_top=8, margin_bottom=8)
        header.append(new_label(_("All Uploads") if is_up else _("All Downloads"),
                                css_classes=("sd-box-title",), hexpand=True))
        # "Search…" as every field of the program, 240 px as the other fields inside a box
        search_entry = Gtk.SearchEntry(placeholder_text=_("Search for a user or a file"), text=self.history_filter)
        add_css_class(search_entry, "sd-panel-search")
        search_entry.set_size_request(240, -1)

        # "Denied requests" on your profile opens here with only those; a toggle shows everything again
        refused_button = Gtk.ToggleButton(label=_("Only denied"), active=self.history_only_refused and is_up,
                                          valign=Gtk.Align.CENTER, visible=is_up)
        add_css_class(refused_button, "sd-history-refused")
        header.append(refused_button)
        header.append(search_entry)
        card.append(header)

        rows = data.rows
        store = Gtk.StringList()
        self._history_rows = rows

        for index in range(len(rows)):
            store.append(str(index))

        string_filter = Gtk.CustomFilter.new(self._filter_history_row, search_entry)
        filter_model = Gtk.FilterListModel(model=store, filter=string_filter)
        search_entry.connect("search-changed", self.on_history_filter_changed, string_filter)
        refused_button.connect("toggled", self.on_history_refused_toggled, string_filter)

        selection = Gtk.NoSelection(model=filter_model)
        view = Gtk.ColumnView(model=selection, show_column_separators=False, show_row_separators=False,
                              reorderable=False, vexpand=True)
        add_css_class(view, "sd-profile-history-view")
        add_css_class(view, "sd-unsorted")

        for title, key, expand in (
            (_("When"), "when", False),
            (_("User"), "user", False),
            (_("File"), "file", True),
            (_("Size"), "size", False),
            (_("Result"), "result", False)
        ):
            factory = Gtk.SignalListItemFactory()
            factory.connect("setup", self._setup_history_cell, key)
            factory.connect("bind", self._bind_history_cell, key)
            column = Gtk.ColumnViewColumn(title=title, factory=factory, expand=expand, resizable=True)

            if key == "when":
                column.set_fixed_width(130)
            elif key == "user":
                column.set_fixed_width(140)

            view.append_column(column)

        scroll = Gtk.ScrolledWindow(child=view, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        card.append(scroll)

        if not rows:
            # The empty state of every other box (icon, title, what will be here), not a grey line at the top
            empty = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, vexpand=True)
            self._empty_box(empty, "sd-history-symbolic", _("Nothing in this period"),
                            _("Downloads and uploads will show up here as they happen."))
            card.append(empty)
            scroll.set_visible(False)

        return card

    def _filter_history_row(self, item, search_entry):

        text = search_entry.get_text().strip().lower()
        row = self._history_rows[int(item.get_string())]

        if self.history_only_refused and self.direction == "up" and row["result"] not in REFUSED_RESULTS:
            return False

        if not text:
            return True

        return text in row["username"].lower() or text in row["virtual_path"].lower()

    def on_history_refused_toggled(self, button, string_filter):
        self.history_only_refused = button.get_active()
        string_filter.changed(Gtk.FilterChange.DIFFERENT)

    def on_history_filter_changed(self, entry, string_filter):
        self.history_filter = entry.get_text()
        string_filter.changed(Gtk.FilterChange.DIFFERENT)

    def _setup_history_cell(self, _factory, list_item, key):

        # No extra margin: the cell's own padding puts the text under its column title
        label = new_label()
        label.sd_username = None
        list_item.set_child(label)

        if key == "user":
            _show_ban_in_name(label)
            self._ban_signs.append(label)

        # The person's menu on any cell of the row, as in every list with names
        add_person_menu(label, self.users_view.window.application, lambda: label.sd_username)

    def _bind_history_cell(self, _factory, list_item, key):

        label = list_item.get_child()
        row = self._history_rows[int(list_item.get_item().get_string())]
        label.sd_username = row["username"]

        for css_class in ("sd-ok", "sd-red", "sd-accent", "sd-t2"):
            remove_css_class(label, css_class)

        label.set_tooltip_text(None)

        if key == "when":
            label.set_label(format_when(row["finished_at"]))
            add_css_class(label, "sd-t2")

        elif key == "user":
            label.set_label(row["username"])
            _update_banned_name(label)

        elif key == "file":
            label.set_label(self._history_file_text(row["virtual_path"]))
            label.set_tooltip_text(row["virtual_path"])

        elif key == "size":
            label.set_label(human_size(row["size"]) if row["size"] else "—")

        else:
            text, colour = describe_result(row)
            label.set_label(text)
            add_css_class(label, {"ok": "sd-ok", "red": "sd-red", "accent": "sd-accent"}.get(colour, "sd-t2"))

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
    def _append_menu_item(menu, text, name, action, label=None):
        """A menu item about something with a name ("Search for “%s”"), with the icon of its command."""

        item = Gio.MenuItem.new(label or (text % name if "%s" in text else text), None)
        item.set_action_and_target_value(action, GLib.Variant("s", name))
        item.set_icon(Gio.ThemedIcon.new(get_menu_icon(text)))
        menu.append_item(item)

    def create_item_menu(self, term, users=(), is_up=False):
        """Search, and see who it came from or went to. No "Add to Wishes": these are records you already have,
        downloaded or shared, and a wish is a record you want."""

        menu = Gio.Menu()
        self._append_menu_item(menu, _("Search for “%s”"), term, "sdstats.search")

        for username in list(users)[:3]:
            text = _("View %s's profile") if is_up else _("View %s's folders")
            self._append_menu_item(menu, text, username, "sdstats.profile" if is_up else "sdstats.browse",
                                   label=elide_before_name(text % username, username))

        return menu

    def create_genre_menu(self, genre):
        """Search for it, or find people who like it in Discover."""

        menu = self.create_item_menu(genre)
        self._append_menu_item(menu, _("Find people who like it"), genre, "sdstats.discover")
        return menu

    # Statistics menu #

    def _create_stats_actions(self):

        group = Gio.SimpleActionGroup()

        for name, callback, parameter_type in (
            ("search", self.on_stats_search, "s"),
            ("browse", self.on_stats_browse, "s"), ("profile", self.on_stats_profile, "s"),
            ("discover", self.on_stats_discover, "s"), ("export", self.on_stats_export, None)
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
        self.users_view.hide_own_profile()
        self.users_view.show_user(parameter.get_string())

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
                        row["username"], row["virtual_path"], row["size"] or 0,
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
    """The name of someone you banned (label.sd_username) goes red in the lists of the history, where the same name
    repeats on many rows and a ⊘ on each would be noise. The hover says it in words, after the whole name if it's
    cut."""

    label.sd_ban_text = None

    def on_query_tooltip(widget, _pos_x, _pos_y, _keyboard_mode, tooltip):

        layout = widget.get_layout()
        lines = [widget.get_text()] if layout is not None and layout.is_ellipsized() else []

        if widget.sd_ban_text:
            lines.append(widget.sd_ban_text)

        if not lines:
            return False

        tooltip.set_text("\n".join(lines))
        return True

    label.set_has_tooltip(True)
    label.connect("query-tooltip", on_query_tooltip)


def _update_banned_name(label):

    from pynicotine.gtkgui.sdusers import get_ban_text  # pylint: disable=import-outside-toplevel

    text = get_ban_text(label.sd_username)
    label.sd_ban_text = _("Banned by you") + " · " + text if text else None

    if text:
        add_css_class(label, "sd-red")
    else:
        remove_css_class(label, "sd-red")

    # Not only a colour: screen readers say it too
    label.update_property([Gtk.AccessibleProperty.DESCRIPTION], [label.sd_ban_text or ""])
