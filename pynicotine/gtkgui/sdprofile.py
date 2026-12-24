# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Your own profile, with the history and the statistics of uploads and downloads."""

import os
import threading
import time

from collections import Counter
from collections import defaultdict

from gi.repository import Gdk
from gi.repository import Gio
from gi.repository import GLib
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.sdcollection import album_folder_name
from pynicotine.sdcollection import is_confusing_folder_name
from pynicotine.sdtastes import guess_folder_artists
from pynicotine.sdtastes import is_artist_name
from pynicotine.config import config
from pynicotine.core import core
from pynicotine.events import events
from pynicotine.gtkgui import sdlayout
from pynicotine.gtkgui.sdlayout import EDGE
from pynicotine.gtkgui.sdlayout import shrinkable
from pynicotine.gtkgui.widgets.columnview import format_quality
from pynicotine.gtkgui.widgets.dialogs import OptionDialog
from pynicotine.gtkgui.widgets.popupmenu import add_person_menu
from pynicotine.gtkgui.widgets.popupmenu import popup_menu_at
from pynicotine.gtkgui.widgets.popupmenu import popup_person_menu
from pynicotine.gtkgui.widgets.sdavatar import get_colour_index
from pynicotine.gtkgui.widgets.sdavatar import get_initial
from pynicotine.gtkgui.widgets.sdclamp import Clamp
from pynicotine.gtkgui.widgets.sdclamp import FixedColumn
from pynicotine.gtkgui.widgets.sdclamp import readable_text
from pynicotine.gtkgui.widgets.sddropdown import create_dropdown
from pynicotine.gtkgui.widgets.sdmenuicons import get_menu_icon
from pynicotine.gtkgui.widgets.sdnote import show_saved_note
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import format_country
from pynicotine.gtkgui.widgets.theme import get_flag_icon_name
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.logfacility import log
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import human_size
from pynicotine.utils import human_speed
from pynicotine.utils import humanize
from pynicotine.utils import unescape
from pynicotine.i18n import elide_before_name
from pynicotine.sdquality import unpack_quality
from pynicotine.sdstats import count_albums
from pynicotine.sdstats import count_spellings
from pynicotine.sdstats import format_percent
from pynicotine.sdstats import is_audio_file
from pynicotine.sdstats import read_file_tags
from pynicotine.gtkgui.sdcommon import clear_box
from pynicotine.gtkgui.sdcommon import get_database
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.widgets.sdselector import SelectorBar

DAY = 24 * 60 * 60
PERIODS = (("7", 7 * DAY), ("30", 30 * DAY), ("365", 365 * DAY), ("all", None))
DONE_RESULTS = {"done"}
REFUSED_RESULTS = {"denied", "banned"}
# In every list of Statistics, before and after "Show more". "Others", "No genre tag" and "Unknown country" are extra
STATS_ROWS = 5
STATS_MORE_ROWS = 10
AUDIO_EXTENSIONS = {"mp3", "flac", "ogg", "oga", "opus", "m4a", "aac", "wav", "aif", "aiff", "wma", "ape", "wv", "mpc"}


def get_user_country(username):
    """The country now if Soulseek told us, otherwise the last one we saw (kept in the database)."""

    if core.souldigger is not None:
        return core.souldigger.get_country(username)

    return core.users.countries.get(username) if core.users is not None else None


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


def chips(items):
    """"Looking for" and "Likes": one chip per name, side by side as long as they fit."""

    from pynicotine.gtkgui.sddiscover import create_wrap_box  # pylint: disable=import-outside-toplevel

    wrap_box = create_wrap_box()

    if hasattr(wrap_box, "set_natural_line_length"):
        # They wrap at the width of the card, instead of widening it
        wrap_box.set_natural_line_length(200)

    for item in items:
        chip = Gtk.Label(label=item, tooltip_text=item, halign=Gtk.Align.START, valign=Gtk.Align.CENTER)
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


_COLLECTION = {"key": None, "summary": None, "thread": None, "callbacks": []}


def collection_pending():
    """True while the sizes of your shared files are being read."""
    thread = _COLLECTION["thread"]
    return thread is not None and thread.is_alive()


def summarize_collection(file_paths, get_size=os.path.getsize):
    """Your collection: files and their size, folders, albums (folders with music) and the formats of the music
    files, the most common first."""

    folders = set()
    albums = set()
    formats = Counter()
    num_bytes = 0

    for file_path in file_paths:
        folder_path = os.path.dirname(file_path)
        folders.add(folder_path)
        extension = file_path.rpartition(".")[2].lower() if "." in os.path.basename(file_path) else ""

        if extension in AUDIO_EXTENSIONS:
            albums.add(folder_path)
            formats[extension.upper()] += 1

        try:
            num_bytes += get_size(file_path)
        except OSError:
            pass

    return {"files": len(file_paths), "bytes": num_bytes, "folders": len(folders), "albums": len(albums),
            "formats": formats.most_common()}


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
        GLib.idle_add(_collection_read, key, summary)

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
    """The album artist (or the artist) in the tags of a file; "" for compilations (then the folder name isn't
    used either: "[2020] VA" isn't an artist); None when the file has no artist tags or can't be read."""

    from pynicotine.external.tinytag import TinyTag  # pylint: disable=import-outside-toplevel
    from pynicotine.utils import encode_path  # pylint: disable=import-outside-toplevel

    try:
        tag = TinyTag.get(encode_path(file_path), tags=True, duration=False, image=False)

    except Exception:  # pylint: disable=broad-except
        return None

    for value in (tag.albumartist, tag.artist):
        value = (value or "").strip()

        if is_artist_name(value):
            return value

        if value:
            # "Various Artists" as album artist: the track artist would only give one of many
            return ""

    return None


def format_when(timestamp, now=None):
    """The time of a history row: "today 03:58", "yesterday 23:05", "Mon 20:15", or the date."""

    if not timestamp:
        return "—"

    if now is None:
        now = time.time()

    moment = time.localtime(timestamp)
    today = time.localtime(now)
    clock = time.strftime("%H:%M", moment)
    days_ago = (time.mktime((today.tm_year, today.tm_mon, today.tm_mday, 0, 0, 0, 0, 0, -1))
                - time.mktime((moment.tm_year, moment.tm_mon, moment.tm_mday, 0, 0, 0, 0, 0, -1))) // DAY

    if days_ago <= 0:
        return _("today %s") % clock

    if days_ago == 1:
        return _("yesterday %s") % clock

    if days_ago < 7:
        weekdays = (_("Mon"), _("Tue"), _("Wed"), _("Thu"), _("Fri"), _("Sat"), _("Sun"))
        return f"{weekdays[moment.tm_wday]} {clock}"

    return time.strftime("%d/%m/%Y", moment)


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


_FOLDER_ARTISTS = {}     # shared folder (real path): artist from the tags, or None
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
                found[folder_path] = None
                _FOLDERS_NOT_READ.add(folder_path)

        GLib.idle_add(_folder_artists_read, found)

    thread = _ARTIST_READING["thread"] = threading.Thread(target=read, name="DigsikahArtists", daemon=True)
    thread.start()


def _folder_artists_read(found):

    _FOLDER_ARTISTS.update(found)
    callbacks = _ARTIST_READING["callbacks"]
    _ARTIST_READING["callbacks"] = []

    for callback in callbacks:
        callback()

    return False


def get_peak_hours(hours):
    """The busiest hours in colour, the rest grey. With only a few hours used, only the busiest one, or every bar
    would be coloured."""

    maximum = max(hours, default=0)

    if not maximum:
        return set()

    ranked = sorted((hour for hour in range(24) if hours[hour]), key=lambda hour: -hours[hour])
    peaks = {hour for hour in ranked[:4] if hours[hour] >= maximum * 0.6}

    if len(peaks) >= len(ranked):
        peaks = {hour for hour in ranked if hours[hour] == maximum}

        if len(peaks) >= len(ranked) > 1:
            return set()

    return peaks


class ProportionalStrip(Gtk.Widget):
    """The bar of formats: one coloured piece per format, as wide as its share. Made of widgets, not drawn
    with cairo: the Windows build has no cairo for Python, and drawing made Digsikah close."""

    __gtype_name__ = "DigsikahProportionalStrip"

    def __init__(self, fractions):

        super().__init__(hexpand=True, overflow=Gtk.Overflow.HIDDEN)
        self.fractions = fractions

        for index, _fraction in enumerate(fractions):
            piece = Gtk.Box()
            add_css_class(piece, f"sd-format-{index}")
            piece.set_parent(self)

    def do_measure(self, orientation, _for_size):

        if orientation == Gtk.Orientation.VERTICAL:
            return 8, 8, -1, -1

        return 0, 0, -1, -1

    def do_size_allocate(self, width, height, _baseline):

        from gi.repository import Graphene  # pylint: disable=import-outside-toplevel
        from gi.repository import Gsk  # pylint: disable=import-outside-toplevel

        position = 0.0
        piece = self.get_first_child()

        for fraction in self.fractions:
            if piece is None:
                break

            part_width = width * fraction
            point = Graphene.Point()
            point.x = round(position)
            point.y = 0
            piece.allocate(max(1, round(position + part_width) - round(position) - 2), height, -1,
                           Gsk.Transform().translate(point))
            position += part_width
            piece = piece.get_next_sibling()

    def do_dispose(self):

        while (piece := self.get_first_child()) is not None:
            piece.unparent()


def get_quality_text(row):
    """"FLAC 16-bit · 44.1 kHz", or nothing if it isn't known."""

    attributes = unpack_quality(row["quality"])
    return format_quality(row["virtual_path"].rpartition("\\")[2], attributes) if attributes is not None else ""


class HistoryData:
    """Everything the two pages show, worked out once per direction and period."""

    def __init__(self, rows, direction):

        self.rows = rows
        self.direction = direction
        done = [row for row in rows if row["result"] in DONE_RESULTS]
        self.num_files = len(done)
        self.num_bytes = sum(row["size"] or 0 for row in done)
        self.num_people = len({row["username"] for row in rows})  # also who was denied: History lists them
        self.num_done_people = len({row["username"] for row in done})
        self.num_refused = sum(1 for row in rows if row["result"] in REFUSED_RESULTS)
        self.num_albums = len({_folder_of(row["virtual_path"]) for row in done if _folder_of(row["virtual_path"])})

        people = defaultdict(lambda: [0, 0])

        for row in done:
            people[row["username"]][0] += 1
            people[row["username"]][1] += row["size"] or 0

        self.top_people = sorted(people.items(), key=lambda item: (-item[1][0], item[0]))[:STATS_MORE_ROWS]

        # Formats and hours from the paths and times. Artists, albums and genres come from the tags of the
        # files (OwnProfileView.tags): a folder name is never taken as an artist ("Playlists", "music")
        hours = [0] * 24

        for row in done:
            if row["finished_at"]:
                hours[time.localtime(row["finished_at"]).tm_hour] += 1

        self.formats = self._get_formats(done)
        self.hours = hours

        # The country we last saw for each person (kept in the database), not only for who is connected now; people
        # whose country we don't know are counted apart, so the percentages are of every file
        countries = Counter()
        files_by_user = Counter(row["username"] for row in done)
        self.num_unknown_country_files = 0

        for username, num_user_files in files_by_user.items():
            country_code = get_user_country(username)

            if country_code:
                countries[country_code] += num_user_files
            else:
                self.num_unknown_country_files += num_user_files

        self.countries = countries
        self.num_country_files = sum(countries.values()) + self.num_unknown_country_files

    @staticmethod
    def _get_formats(rows):
        """How many of each format, the most common first. Lossless ones by bits (FLAC 16-bit, FLAC 24-bit), which is
        what sets them apart; the rest only by name, as their kbps are too many."""

        formats = Counter()

        for row in rows:
            extension = os.path.splitext(row["virtual_path"])[1].lstrip(".").upper()
            attributes = unpack_quality(row["quality"])
            formats[extension, attributes.bit_depth if attributes is not None else None] += 1

        with_bits = {extension for extension, bit_depth in formats if bit_depth}

        def get_name(extension, bit_depth):

            if bit_depth:
                return _("%(format)s %(bits)s-bit") % {"format": extension, "bits": bit_depth}

            if extension in with_bits:
                # Beside "FLAC 16-bit", only "FLAC" would look like another format
                return _("%s, unknown bits") % extension

            return extension or _("Other")

        return [(get_name(*key), count) for key, count in formats.most_common()]


class OwnProfileView:
    """Your profile as a dashboard: who you are, your activity of the last 30 days and what others read, with "Show
    all" to History and Statistics ("Your profile › History"; back returns to it)."""

    CONTENT_WIDTH = 1000  # as Windows 11 Settings
    # History and Statistics are as wide as the profile, so nothing jumps between them. The profile is a dashboard of
    # two columns and three boxes of four tiles; "Edit profile" is a form and stays as Settings
    WIDE_CONTENT_WIDTH = 1320
    STATS_BLOCKS = ("genres", "artists", "people", "formats", "countries", "hours")
    # Two columns by theme, so cards of different heights leave no holes
    STATS_GROUPS = (("music", ("artists", "genres", "formats")), ("people", ("people", "countries", "hours")))

    def __init__(self, users_view):

        self.users_view = users_view
        self.page_id = "profile"
        self.direction = "up"
        self.period = "30"
        self.data = None
        self.tags = {}              # local path: FileTags, read from the files in a thread
        self._tag_thread = None
        self.history_filter = ""
        self.crumb_box = None
        self._history_rows = []
        self.stats_expanded = set()  # the lists of Statistics opened with "Show more"
        self._ban_signs = []        # the names (or ⊘) of the page, to follow a ban without redrawing it
        self._setting_toggle = False
        self.opened_from_person = False
        self._before_person = (self.direction, self.period)
        self.edit_form = None
        self._preview_timer = None
        self.dashboard_period = "30"  # the period of Statistics on your profile
        self.history_only_refused = False  # "Denied requests" opens History with only those

        # The same EDGE from the window as the boxes of every section
        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_start=EDGE, margin_end=EDGE,
                              margin_bottom=EDGE, hexpand=True, vexpand=True)
        add_css_class(self.widget, "sd-own-profile")

        # Reading pages: no wider than a readable column, centred, with the tabs above lined up with it
        self.toolbar_clamp = Clamp(shrinkable(self._build_toolbar()), self.WIDE_CONTENT_WIDTH)
        self.widget.append(self.toolbar_clamp)

        self.stack = Gtk.Stack(hexpand=True, vexpand=True, transition_type=Gtk.StackTransitionType.CROSSFADE)
        # The row is as tall as its content (the taller of the two columns), at the top of the page; what the window has
        # left over stays under it, not inside the tiles
        self.profile_box = Gtk.Box(spacing=12, hexpand=True, valign=Gtk.Align.START)
        # Its rows of four tiles go in two rows of two when four don't fit
        self.dash_grids = []
        self.dash_tiles_per_row = 4
        self.history_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, hexpand=True, vexpand=True)
        self.stats_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, hexpand=True, vexpand=True)
        # The two columns of Statistics go one under the other when the window is made as narrow as they allow, so it
        # fits in half a screen
        self.sd_stats_columns = None
        self.sd_stats_stacked = False
        from pynicotine.gtkgui.sdlayout import wrap_when_squeezed  # pylint: disable=import-outside-toplevel
        wrap_when_squeezed(self.stats_box, self._on_stats_squeezed)
        wrap_when_squeezed(self.profile_box, self._on_profile_squeezed)
        self.stack.add_named(Gtk.ScrolledWindow(child=Clamp(self.profile_box, self.WIDE_CONTENT_WIDTH),
                                                hscrollbar_policy=Gtk.PolicyType.NEVER), "profile")
        self.stack.add_named(Clamp(self.history_box, self.WIDE_CONTENT_WIDTH), "history")
        self.stack.add_named(self._build_edit_page(), "edit")
        self.stack.add_named(Gtk.ScrolledWindow(child=Clamp(self.stats_box, self.WIDE_CONTENT_WIDTH),
                                                hscrollbar_policy=Gtk.PolicyType.NEVER), "stats")
        self.widget.append(self.stack)
        self._create_stats_actions()

        for event_name in ("ban-user", "unban-user"):
            events.connect(event_name, self.on_ban_changed)

    # Toolbar #

    def _build_toolbar(self):

        toolbar = Gtk.Box(spacing=8, margin_top=8)
        add_css_class(toolbar, "sd-own-profile-bar")

        # No tabs. On the dashboard, its title; on History and Statistics, the path back to it ("Your profile ›
        # History"), as a BreadcrumbBar and as "Social › name" in someone else's profile
        self.crumb_box = Gtk.Box(valign=Gtk.Align.CENTER)
        add_css_class(self.crumb_box, "sd-own-profile-crumb")
        toolbar.append(self.crumb_box)
        toolbar.append(Gtk.Box(hexpand=True))

        # No "N files uploaded · size" summary here: the tiles right below say the same, and the title would be cut and
        # squeezed against the buttons

        # "Customize" (which cards, in what order), only on Statistics
        self.customize_button = Gtk.Button(valign=Gtk.Align.CENTER, tooltip_text=_("Choose the cards to show"))
        customize_content = Gtk.Box(spacing=8)
        customize_content.append(Gtk.Image(icon_name="sd-settings-symbolic"))
        customize_content.append(Gtk.Label(label=_("Customize")))
        self.customize_button.set_child(customize_content)
        self.customize_button.connect("clicked", self.on_stats_customize)

        # "Export CSV", on Statistics and History
        self.stats_menu_button = Gtk.MenuButton(icon_name="sd-more-symbolic", tooltip_text=_("More"),
                                                valign=Gtk.Align.CENTER)
        add_css_class(self.stats_menu_button, "sd-icon-button")
        menu = Gio.Menu()
        menu.append(_("Export as CSV…"), "sdstats.export")
        self.stats_menu_button.set_menu_model(menu)

        self.direction_box = self._segmented(
            (("up", _("Uploads")), ("down", _("Downloads"))), self.direction, self.on_direction_toggled)
        toolbar.append(self.direction_box)

        # No "Period:" before the choice: "7 days · 30 days · 1 year · All time" already says it, and the label would
        # cut the title of Statistics
        self.period_box_spacer = Gtk.Box(width_request=8)
        toolbar.append(self.period_box_spacer)

        self.period_box = self._segmented(
            (("7", _("7 days")), ("30", _("30 days")), ("365", _("1 year")), ("all", _("All time"))),
            self.period, self.on_period_toggled)
        toolbar.append(self.period_box)
        toolbar.append(self.customize_button)
        toolbar.append(self.stats_menu_button)

        # "Edit profile" saves or cancels from the bar, always in sight however far down you are
        self.edit_actions = Gtk.Box(spacing=8, valign=Gtk.Align.CENTER)
        self.edit_save_button = Gtk.Button(label=_("_Save"), use_underline=True, sensitive=False)
        add_css_class(self.edit_save_button, "suggested-action")
        self.edit_save_button.connect("clicked", self.on_edit_save)
        edit_cancel_button = Gtk.Button(label=_("_Cancel"), use_underline=True)
        edit_cancel_button.connect("clicked", lambda *_args: self.go_back())
        for button in (self.edit_save_button, edit_cancel_button):
            button.set_size_request(120, -1)
            self.edit_actions.append(button)
        toolbar.append(self.edit_actions)
        return toolbar

    @staticmethod
    def _segmented(choices, current, callback):

        box = SelectorBar(valign=Gtk.Align.CENTER)
        add_css_class(box, "sd-segmented")
        group_button = None

        for value, label in choices:
            button = Gtk.ToggleButton(label=label, group=group_button, active=(value == current))
            button.sd_value = value
            button.connect("toggled", callback, value)
            box.append(button)
            group_button = group_button or button

        return box

    def _update_toolbar(self):

        is_profile = self.page_id in {"profile", "edit"}

        for widget in (self.direction_box, self.period_box_spacer, self.period_box, self.stats_menu_button):
            widget.set_visible(not is_profile)

        self.edit_actions.set_visible(self.page_id == "edit")

        # The title lined up with the page under it ("Edit profile" is narrower)
        maximum = self.CONTENT_WIDTH if self.page_id == "edit" else self.WIDE_CONTENT_WIDTH

        if self.toolbar_clamp.maximum != maximum:
            self.toolbar_clamp.maximum = maximum
            self.toolbar_clamp.queue_resize()

        self.customize_button.set_visible(self.page_id == "stats")

    # Showing #

    def show(self, page_id=None, history_filter=None, direction=None):

        if page_id is not None:
            if page_id == "edit" and self.page_id != "edit":
                self.edit_form = None  # always start from what's saved

            if page_id != "history":
                self.history_only_refused = False

            self.page_id = page_id

        if history_filter is not None:
            # "Show all in your history" from someone's profile: their rows, from the beginning
            self.history_filter = history_filter
            self.period = "all"

        if direction is not None:
            self.direction = direction

        for box, value in ((self.direction_box, self.direction), (self.period_box, self.period)):
            for button in _children(box):
                if button.sd_value == value and not button.get_active():
                    self._setting_toggle = True
                    button.set_active(True)
                    self._setting_toggle = False

        self.refresh()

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
            self._ask_discard(lambda: self.show("profile"))
            return True

        self.show("profile")
        return True

    def get_place_state(self):
        """The page you were on, and the filters, to come back to it."""
        return (self.page_id, self.history_filter, self.direction, self.period, self.opened_from_person,
                getattr(self, "_before_person", None))

    def show_place_state(self, state):

        page_id, history_filter, direction, period, opened_from_person, before_person = state
        self.opened_from_person = opened_from_person

        if before_person is not None:
            self._before_person = before_person

        self.period = period
        self.history_filter = history_filter
        self.show(page_id, direction=direction)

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
        crumb.connect("clicked", lambda *_args: self.go_back())
        self.crumb_box.append(crumb)
        separator = Gtk.Image(icon_name="sd-chevron-right-symbolic", valign=Gtk.Align.CENTER)
        add_css_class(separator, "sd-crumb-sep")
        self.crumb_box.append(separator)
        page_title = {"history": _("History"), "edit": _("Edit profile")}.get(self.page_id, _("Statistics"))
        self.crumb_box.append(new_label(page_title, css_classes=("sd-person-title",)))

    def refresh(self):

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
                self._fill_stats()

        self._update_toolbar()

    def on_ban_changed(self, username, *_args):
        """The red name (or ⊘) comes and goes in place: the list keeps its scroll position."""

        from pynicotine.gtkgui.sdusers import update_banned_mark  # pylint: disable=import-outside-toplevel

        for widget in self._ban_signs:
            if widget.sd_username != username:
                continue

            if isinstance(widget, Gtk.Image):
                update_banned_mark(widget, username)
            else:
                _update_banned_name(widget)

    def _load_data(self):

        database = get_database()
        seconds = dict(PERIODS)[self.period]
        since = int(time.time() - seconds) if seconds else None
        rows = database.get_history(self.direction, since) if database is not None else []
        self.data = HistoryData(rows, self.direction)

    def on_back(self, *_args):
        self.users_view.hide_own_profile()

    def on_direction_toggled(self, button, direction):

        if button.get_active() and not self._setting_toggle:
            self.direction = direction
            self.refresh()

    def on_period_toggled(self, button, period):

        if button.get_active() and not self._setting_toggle:
            self.period = period
            self.refresh()

    # Profile #

    DASHBOARD_RECENT = 5
    DASHBOARD_TOP = 3
    DASHBOARD_FLAGS = 4

    @staticmethod
    def _dashboard_periods():
        return (("7", _("Last 7 days")), ("30", _("Last 30 days")), ("365", _("Last year")), ("all", _("All time")))

    def _fill_profile(self):
        """On the left who you are, as a sheet; on the right three boxes with a 48 px header: Statistics for a period
        you choose, your collection as it is now and your latest activity. Both columns end at the same height,
        and what the window has left over stays under them."""

        clear_box(self.profile_box)
        self.dash_grids.clear()
        username = core.users.login_username or config.sections["server"]["login"] or "—"

        left = self._build_profile_card(username)
        column = FixedColumn(left)
        column.set_valign(Gtk.Align.FILL)  # the card ends where the boxes on the right end
        self.profile_box.append(column)

        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, hexpand=True)
        database = get_database()
        seconds = dict(PERIODS)[self.dashboard_period]
        since = int(time.time() - seconds) if seconds else None
        up_data = HistoryData(database.get_history("up", since) if database is not None else [], "up")
        down_data = HistoryData(database.get_history("down", since) if database is not None else [], "down")

        right.append(self._build_stats_box(up_data, down_data, database))
        right.append(self._build_collection_box())
        recent = self._build_recent_box(database)
        # When the card on the left is taller, only the last box grows to end at the same height (its rows stay at the
        # top); the tiles never stretch
        recent.set_vexpand(True)
        recent.sd_dash_content.set_vexpand(True)
        right.append(recent)
        self.profile_box.append(right)

    # The card on the left #

    def _build_profile_card(self, username, preview=False):
        """Who you are and what others read. As a preview (in "Edit profile"), without what edits it, the hints of
        the empty sections and the numbers."""

        left = _card(spacing=16)
        add_css_class(left, "sd-profile-left")
        left.set_size_request(320, -1)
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
            left.append(self._build_no_picture(username, preview))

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

        if not preview:
            following_row = self._build_following_row()
            following_row.set_halign(Gtk.Align.CENTER)
            identity.append(following_row)

        # Everything above the first line is centred under the picture, as the account card of Windows Settings; the
        # sections under the line start at the left
        left.append(identity)

        if not preview:
            # One button that edits everything, the picture too (no pencil on the picture)
            edit_button = Gtk.Button(child=self._icon_and_label("sd-edit-symbolic", _("Edit profile")),
                                     halign=Gtk.Align.CENTER)
            edit_button.connect("clicked", self.on_edit_profile)
            left.append(edit_button)

        separator = Gtk.Separator()
        left.append(separator)
        # In the preview, an empty profile shows no sections: no line with nothing under it either
        separator.set_visible(self._build_text_blocks(left, preview=preview))

        if preview:
            return left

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

    def _build_no_picture(self, username, preview):
        """No picture yet: your initial in a circle and "Add a picture", which opens the picture editor."""

        from pynicotine.gtkgui.sdpicturedialog import PictureFrame  # pylint: disable=import-outside-toplevel

        box, inner = no_picture(username, size=PictureFrame.SIZE)
        box.set_halign(Gtk.Align.CENTER)

        if not preview:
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
            text = _("You don't follow anyone yet")

        content = Gtk.Box(spacing=8)
        icon = Gtk.Image(icon_name="sd-fl-people-symbolic", valign=Gtk.Align.CENTER)
        add_css_class(icon, "sd-t2")
        content.append(icon)
        content.append(new_label(text, css_classes=("sd-accent",)))
        chevron = Gtk.Image(icon_name="sd-chevron-right-symbolic", valign=Gtk.Align.CENTER)
        add_css_class(chevron, "sd-t2")
        content.append(chevron)

        button = Gtk.Button(child=content, halign=Gtk.Align.START, tooltip_text=_("Show the users you follow"))
        add_css_class(button, "flat")
        add_css_class(button, "sd-profile-row-link")
        button.connect("clicked", lambda *_args: self.users_view.show_following())
        return button

    def _build_text_blocks(self, box, preview=False):
        """What others read, as sections with a title at 12: About me, More about me, My rules (one ✓ per rule),
        Albums I recommend and Looking for. An empty section says what goes there and links to its card in "Edit
        profile"; in the preview, an empty section doesn't show."""

        from pynicotine.sdprofiletext import get_profile_wishes, get_recommended, get_rules, get_sections
        from pynicotine.sdprofiletext import MAX_RECOMMENDED  # pylint: disable=import-outside-toplevel

        options = config.sections["souldigger"]
        sections_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        description = unescape(config.sections["userinfo"]["descr"] or "").strip()

        if description or not preview:
            section = _section(spacing=4)
            section.append(section_header(_("About me")))

            if description:
                section.append(long_text(description))
            else:
                section.append(self._empty_section(_("Say who you are and what you like."), _("Write it"),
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

        if rules or not preview:
            section = _section(spacing=4)
            section.append(section_header(_("My rules"), self._visibility_note(options.get("profile_rules_visible"))))

            for rule in rules:
                section.append(rule_row(rule))

            if not rules:
                section.append(self._empty_section(_("What you ask of those who download from you."),
                                                   _("Add some"), "rules"))

            sections_box.append(section)

        recommended = get_recommended()

        if recommended or not preview:
            section = _section(spacing=4)
            note = self._visibility_note(options.get("profile_recommended_visible"))

            if recommended:
                count = _("%(num)s of %(total)s") % {"num": len(recommended), "total": MAX_RECOMMENDED}
                note = " · ".join(part for part in (note, count) if part)

            section.append(section_header(_("Albums I recommend"), note))

            for folder_path, title in recommended:
                section.append(album_row(title, folder_path))

            if not recommended:
                section.append(self._empty_section(_("None yet."), _("Add some"), "recommended"))

            sections_box.append(section)

        likes = config.sections["interests"]["likes"]

        if likes or not preview:
            from pynicotine.gtkgui.sddiscover import get_like_name  # pylint: disable=import-outside-toplevel

            section = _section(spacing=8 if likes else 4)
            section.append(section_header(_("Likes")))

            if likes:
                section.append(chips([get_like_name(key) for key in likes]))
            else:
                section.append(self._empty_section(_("Artists and genres you like."), _("Add some"), "likes"))

            sections_box.append(section)

        wishes = get_profile_wishes()

        if wishes:
            # By default "Looking for" is yours alone: then it says "Only me", as any other section
            section = _section(spacing=8)
            note = self._visibility_note(options.get("profile_wishes_visible", "nobody"))
            section.append(section_header(_("Looking for"), note or _("From your Wishes")))
            section.append(chips(wishes))
            sections_box.append(section)

        if sections_box.get_first_child() is None:
            return False

        box.append(sections_box)
        return True

    def _empty_section(self, text, link_text, card_id):
        """"Say who you are and what you like. Write it": the grey phrase and its link, on one line while it fits."""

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

    def _dash_box(self, icon_name, title, controls=()):
        """A box with its 48 px header: the 20 px icon, the title and, at the right, its controls; a line under the
        header and the content 16 px from it."""

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(box, "sd-card")
        add_css_class(box, "sd-dash-box")

        header = Gtk.Box(spacing=12)
        add_css_class(header, "sd-dash-header")
        icon = Gtk.Image(icon_name=icon_name, valign=Gtk.Align.CENTER)
        add_css_class(icon, "sd-dash-icon")
        header.append(icon)
        header.append(new_label(title, css_classes=("sd-box-title", "sd-dash-title"), hexpand=True))

        for control in controls:
            control.set_valign(Gtk.Align.CENTER)
            header.append(control)

        box.append(header)
        # As tall as what it holds (an empty state that expands mustn't stretch the box either)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, vexpand=False)
        add_css_class(content, "sd-dash-content")
        box.append(content)
        box.set_vexpand(False)
        box.sd_dash_content = content
        return box, content

    @staticmethod
    def _dash_link(text, callback):
        """"All statistics ›": a link with its chevron, at the right of a header."""

        content = Gtk.Box(spacing=4)
        content.append(Gtk.Label(label=text))
        content.append(Gtk.Image(icon_name="sd-chevron-right-symbolic", valign=Gtk.Align.CENTER))
        button = Gtk.Button(child=content)
        add_css_class(button, "flat")
        add_css_class(button, "sd-link")
        add_css_class(button, "sd-dash-link")
        button.connect("clicked", lambda *_args: callback())
        return button

    def _tiles(self, max_per_line=None):
        """Tiles of the same size side by side: 4 in a row, or 2 and 2 in a narrow window (always 2 for the rankings).
        A grid, not a flow box: a flow box puts the fourth tile alone in a second row as soon as one title is long."""

        grid = Gtk.Grid(column_homogeneous=True, column_spacing=12, row_spacing=12)
        grid.sd_columns = max_per_line or self.dash_tiles_per_row
        grid.sd_tiles = []

        if max_per_line is None:
            self.dash_grids.append(grid)

        return grid

    @staticmethod
    def _add_tile(grid, tile):

        tile.set_hexpand(True)
        row, column = divmod(len(grid.sd_tiles), grid.sd_columns)
        grid.attach(tile, column, row, 1, 1)
        grid.sd_tiles.append(tile)

    def _on_profile_squeezed(self, is_squeezed):

        self.dash_tiles_per_row = 2 if is_squeezed else 4

        for grid in self.dash_grids:
            tiles, grid.sd_tiles = grid.sd_tiles, []
            grid.sd_columns = self.dash_tiles_per_row

            for tile in tiles:
                grid.remove(tile)
                self._add_tile(grid, tile)

    @staticmethod
    def _tile_content(title, value=None, value_detail=None, lines=(), extra=None, strong_title=False):
        """Title and ›, the number (with its size beside it, after "·", on the same baseline), then grey lines."""

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        head = Gtk.Box(spacing=8)
        head.append(new_label(title, css_classes=("sd-list-strong",) if strong_title else ("sd-t2",), hexpand=True))
        chevron = Gtk.Image(icon_name="sd-chevron-right-symbolic", valign=Gtk.Align.CENTER)
        add_css_class(chevron, "sd-t2")
        head.append(chevron)
        content.append(head)

        if value is not None:
            baseline = getattr(Gtk.Align, "BASELINE_FILL", Gtk.Align.BASELINE)
            value_row = Gtk.Box(spacing=8)
            value_row.append(new_label(value, css_classes=("sd-profile-tile-value",), ellipsize=False,
                                       hexpand=False))
            value_row.get_first_child().set_valign(baseline)

            if value_detail:
                for text in ("·", value_detail):
                    detail = new_label(text, css_classes=("sd-body", "sd-t2"))
                    detail.set_valign(baseline)
                    value_row.append(detail)

            content.append(value_row)

        for line in lines:
            content.append(new_label(line, css_classes=("sd-t2",)))

        if extra is not None:
            content.append(extra)

        return content

    def _tile_button(self, content, callback, tooltip=None):

        button = Gtk.Button(child=content, tooltip_text=tooltip)  # as tall as the tallest of its row
        add_css_class(button, "sd-dash-tile")
        button.connect("clicked", lambda *_args: callback())
        return button

    @staticmethod
    def _tile_flyout(content, popover_content):
        """A tile that opens a flyout (Fluent's Flyout) with the whole list, as "Artists" and "Formats"."""

        popover = Gtk.Popover(child=popover_content)
        add_css_class(popover, "sd-dash-flyout")
        button = Gtk.MenuButton(child=content, popover=popover, always_show_arrow=False)
        add_css_class(button, "sd-dash-tile")
        return button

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

    def _build_stats_box(self, up_data, down_data, database):

        period_ids = [period_id for period_id, _title in self._dashboard_periods()]
        dropdown = create_dropdown([title for _period_id, title in self._dashboard_periods()])
        dropdown.set_selected(period_ids.index(self.dashboard_period))
        dropdown.set_tooltip_text(_("Period"))
        dropdown.connect("notify::selected", self.on_dashboard_period_selected, period_ids)
        link = self._dash_link(_("All statistics"), lambda: self.show_from_dashboard("stats", "up"))
        box, content = self._dash_box("sd-fl-data-histogram-symbolic", _("Statistics"), (dropdown, link))

        has_history = bool(up_data.rows or down_data.rows) or (
            database is not None and bool(database.get_transfers(limit=1)))

        if not has_history:
            dropdown.set_sensitive(False)
            self._empty_box(content, "sd-fl-data-histogram-symbolic", _("No activity yet"),
                            _("When someone downloads something from you or you download from others, the summary "
                              "of the period shows up here: how much, who and what."))
            return box

        tiles = self._tiles()
        self._add_tile(tiles, self._tile_button(
            self._tile_content(_("Files uploaded"), humanize(up_data.num_files),
                               human_size(up_data.num_bytes) if up_data.num_files else None),
            lambda: self.show_from_dashboard("history", "up")))
        self._add_tile(tiles, self._tile_button(
            self._tile_content(_("Files downloaded"), humanize(down_data.num_files),
                               human_size(down_data.num_bytes) if down_data.num_files else None),
            lambda: self.show_from_dashboard("history", "down")))
        self._add_tile(tiles, self._build_people_tile(up_data))
        self._add_tile(tiles, self._build_denied_tile(up_data))
        content.append(tiles)

        rankings = self._tiles(max_per_line=2)
        # What they download from you, artists and genres; who, in "All statistics"
        self._add_tile(rankings, self._build_artist_ranking(up_data))
        self._add_tile(rankings, self._build_genre_ranking(up_data))
        content.append(rankings)
        return box

    def _build_people_tile(self, data):
        """"Users who downloaded from you": how many, from how many countries and their flags; the hover says
        the first countries, a click opens Statistics (where the countries are)."""

        usernames = {row["username"] for row in data.rows if row["result"] in DONE_RESULTS}
        countries = Counter()
        num_unknown = 0

        for username in usernames:
            # The country we last saw (kept in the database), not only for who is connected now
            country_code = get_user_country(username)

            if country_code:
                countries[country_code] += 1
            else:
                num_unknown += 1

        lines = []
        extra = None
        tooltip = None

        if countries:
            lines.append(ngettext("from %(num)s country", "from %(num)s countries", len(countries)) % {
                "num": humanize(len(countries))})

        if num_unknown:
            # The users whose country we don't know yet aren't hidden in "from N countries"
            lines.append(ngettext("%(num)s with no known country", "%(num)s with no known country",
                                  num_unknown) % {"num": humanize(num_unknown)})

        if countries:
            top = countries.most_common()
            # The flags as the pictures of the country lists (FlagKit), not as emojis: Windows' emoji font has no flags
            # and shows the letters ("GB")
            extra = Gtk.Box(spacing=6)  # 4 px under "from N countries", as every line of a tile
            add_css_class(extra, "sd-dash-flags")

            for code, _count in top[:self.DASHBOARD_FLAGS]:
                flag = Gtk.Image(icon_name=get_flag_icon_name(code), valign=Gtk.Align.CENTER)
                add_css_class(flag, "sd-dash-flag")
                extra.append(flag)

            if len(top) > self.DASHBOARD_FLAGS:
                extra.append(new_label(f"+{len(top) - self.DASHBOARD_FLAGS}", css_classes=("sd-t2",),
                                       ellipsize=False))

            country_names = core.network_filter.COUNTRIES if core.network_filter is not None else {}
            tooltip = "\n".join(
                f"{country_names.get(code, code)} · " + ngettext(
                    "%(num)s user", "%(num)s users", count) % {"num": humanize(count)}
                for code, count in top[:4])

        return self._tile_button(
            self._tile_content(_("Users who downloaded from you"), humanize(len(usernames)), lines=lines,
                               extra=extra),
            lambda: self.show_from_dashboard("stats", "up"), tooltip=tooltip)

    def _build_denied_tile(self, data):
        """Denied requests: most are from users who don't share, not from the lock."""

        reasons = Counter(row["reason"] for row in data.rows if row["result"] in REFUSED_RESULTS)
        lines = []

        if reasons["no_share"]:
            lines.append(ngettext("%(num)s to a user who doesn't share", "%(num)s to users who don't share",
                                  reasons["no_share"]) % {"num": humanize(reasons["no_share"])})

        if reasons["locked"]:
            lines.append(ngettext("%(num)s because of the lock", "%(num)s because of the lock",
                                  reasons["locked"]) % {"num": humanize(reasons["locked"])})

        others = data.num_refused - reasons["no_share"] - reasons["locked"]

        if others and lines:
            lines.append(ngettext("%(num)s for other reasons", "%(num)s for other reasons", others) % {
                "num": humanize(others)})

        return self._tile_button(
            self._tile_content(_("Denied requests"), humanize(data.num_refused), lines=lines),
            lambda: self.show_from_dashboard("history", "up", only_refused=True))

    def _ranking_content(self, title, lines, empty_text):

        content = self._tile_content(title, strong_title=True)

        if not lines:
            content.append(readable_text(new_label(empty_text, css_classes=("sd-t2",), wrap=True)))
            return content

        grid = Gtk.Grid(column_spacing=12, row_spacing=8, margin_top=8)
        add_css_class(grid, "sd-dash-ranking")
        application = self.users_view.window.application

        for row_num, (name, fraction, value, is_person) in enumerate(lines):
            grid.attach(new_label(str(row_num + 1), css_classes=("sd-t2",)), 0, row_num, 1, 1)
            name_label = new_label(name)
            name_label.set_width_chars(12)
            name_label.set_max_width_chars(16)

            if is_person:
                add_person_menu(name_label, application, lambda name=name: name)

            grid.attach(name_label, 1, row_num, 1, 1)
            grid.attach(_bar(fraction), 2, row_num, 1, 1)
            value_label = new_label(value, xalign=1, css_classes=("sd-t2",), ellipsize=False)
            grid.attach(value_label, 3, row_num, 1, 1)

        content.append(grid)
        return content

    def _build_artist_ranking(self, data):
        """"Artists downloaded most from you": from the artist tag of the files, as in "All statistics"."""

        artists = self._count_artists(data)

        if artists is None:
            lines = []
            empty_text = _("Reading the tags of the files…")
        else:
            top = artists.most_common(self.DASHBOARD_TOP)
            maximum = (top[0][1] if top else 0) or 1
            lines = [(artist, count / maximum,
                      ngettext("%(num)s file", "%(num)s files", count) % {"num": humanize(count)}, False)
                     for artist, count in top]
            empty_text = _("Nothing in this period.")

        return self._tile_button(
            self._ranking_content(_("Artists downloaded most from you"), lines, empty_text),
            lambda: self.show_from_dashboard("stats", "up"))

    def _build_genre_ranking(self, data):

        genres = self._count_genres(data)

        if genres is None:
            lines = []
            empty_text = _("Reading the genre tags of the files…")
        else:
            counts, total = genres
            top = counts.most_common(self.DASHBOARD_TOP)
            maximum = (top[0][1] if top else 0) or 1
            lines = [(genre, count / maximum, format_percent(count, total), False) for genre, count in top]
            empty_text = _("Nothing in this period.")

        return self._tile_button(
            self._ranking_content(_("Genres downloaded most from you"), lines, empty_text),
            lambda: self.show_from_dashboard("stats", "up"))

    def on_dashboard_period_selected(self, dropdown, _param, period_ids):

        period = period_ids[dropdown.get_selected()]

        if period != self.dashboard_period:
            self.dashboard_period = period
            GLib.idle_add(self._refresh_profile_later)

    def _refresh_profile_later(self):

        if self.page_id == "profile":
            self.refresh()

        return False

    def show_from_dashboard(self, page_id, direction, only_refused=False):
        """A tile of Statistics: the same period on History or Statistics."""

        self.period = self.dashboard_period
        self.history_filter = ""
        self.history_only_refused = only_refused
        self.show(page_id, direction=direction)

    # Your collection #

    def _build_collection_box(self):

        link = self._dash_link(_("All your collection"), self.show_shares)
        box, content = self._dash_box("sd-fl-library-symbolic", _("Your collection"), (link,))
        summary = get_collection_summary(self._on_collection_read)

        if summary is None or not summary["files"]:
            if summary is None and collection_pending():
                content.append(new_label(_("Counting your shared files…"), css_classes=("sd-t2",)))
                return box

            add_button = Gtk.Button(label=_("Add a folder…"))
            add_css_class(add_button, "suggested-action")
            add_css_class(add_button, "sd-empty-button")
            add_button.connect("clicked", self.on_add_shared_folder)
            self._empty_box(content, "sd-fl-library-symbolic", _("You don't share anything yet"),
                            _("On Soulseek, those who share can download. Choose the folder of your music and you'll "
                              "see here how many albums, artists and formats you have."), add_button)
            return box

        tiles = self._tiles()
        self._add_tile(tiles, self._tile_button(
            self._tile_content(_("Files"), humanize(summary["files"]),
                               human_size(summary["bytes"]) if summary["bytes"] is not None else None),
            self.show_shares))
        self._add_tile(tiles, self._tile_button(
            self._tile_content(_("Albums"), humanize(summary["albums"]),
                               ngettext("in %(num)s folder", "in %(num)s folders", summary["folders"]) % {
                                   "num": humanize(summary["folders"])}),
            self.show_shares))
        self._add_tile(tiles, self._build_artists_tile())
        self._add_tile(tiles, self._build_formats_tile(summary))
        content.append(tiles)
        return box

    def _build_artists_tile(self):

        artists = get_own_top_artists(None, self._on_folder_artists_read)

        if not artists:
            text = _("Reading the tags of your files…") if own_artists_pending() else _("No artist recognised yet")
            content = self._tile_content(_("Artists"), "—" if own_artists_pending() else "0", lines=(text,))
            return self._tile_button(content, self.show_shares)

        content = self._tile_content(_("Artists"), humanize(len(artists)), lines=(
            _("the one you have most: %s") % artists[0][0],))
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
        return self._tile_flyout(content, flyout)

    def _build_formats_tile(self, summary):

        formats = summary["formats"]
        total = sum(count for _name, count in formats)

        if not total:
            return self._tile_button(self._tile_content(_("Formats"), "—", lines=(_("No music files"),)),
                                     self.show_shares)

        def percent(count):
            return format_percent(count, total)

        first_name, first_count = formats[0]
        rest = formats[1:]
        line_parts = []

        if rest:
            line_parts.append(f"{percent(rest[0][1])} {rest[0][0]}")

        others = sum(count for _name, count in rest[1:])

        if others:
            line_parts.append(_("%s others") % percent(others))

        fractions = [first_count / total] + ([rest[0][1] / total] if rest else []) + (
            [others / total] if others else [])
        strip = ProportionalStrip(fractions)
        add_css_class(strip, "sd-format-strip")
        strip.set_margin_top(4)
        content = self._tile_content(_("Formats"), f"{percent(first_count)} {first_name}",
                                     lines=(" · ".join(line_parts),) if line_parts else (), extra=strip)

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
        return self._tile_flyout(content, flyout)

    def _on_collection_read(self):

        if self.page_id == "profile" and self.widget.get_mapped():
            self.refresh()

    def show_shares(self):
        """"All your collection": the Shares section."""

        window = self.users_view.window
        self.users_view.hide_own_profile()
        window.change_main_page(window.myshares.page)

    def on_add_shared_folder(self, *_args):

        window = self.users_view.window
        self.users_view.hide_own_profile()
        window.change_main_page(window.myshares.page)
        window.myshares.on_add_folder()

    # Latest activity #

    def _build_recent_box(self, database):

        link = self._dash_link(_("All your history"), lambda: self.show_from_dashboard("history", self.direction))
        box, content = self._dash_box("sd-fl-history-symbolic", _("Latest activity"), (link,))
        add_css_class(content, "sd-dash-content-list")

        rows, repeats = group_repeated(
            database.get_transfers(limit=self.DASHBOARD_RECENT * 10) if database is not None else [],
            self.DASHBOARD_RECENT)

        if not rows:
            self._empty_box(content, "sd-fl-history-symbolic", _("No activity at all yet"),
                            _("Downloads and uploads will show up here as they happen."))
            return box

        grid = history_grid(rows, self.users_view.window.application, show_username=True, repeats=repeats)
        self._ban_signs += grid.sd_names
        grid.set_row_spacing(12)  # rows of 28 px
        grid.set_valign(Gtk.Align.START)
        content.append(grid)
        return box

    def _count_genres(self, data):
        """(genres, total files) from the tags, "Rock" and "rock" together; None while the tags are read."""

        songs = self._get_songs(data)

        if not self._are_tags_read(songs):
            return None

        return count_spellings(self.tags[row["local_path"]].genre for row in songs), len(songs)

    @staticmethod
    def _visibility_note(value):
        """Next to a title, only when it isn't "Everyone"."""
        return {"following": _("People I follow"), "nobody": _("Only me")}.get(value)

    def on_edit_profile(self, *_args):
        self.show("edit")

    # Edit profile #

    PREVIEW_WIDTH = 320

    def _build_edit_page(self):
        """At the left the cards to edit, at the right the card others see, as Discord's profile editor."""

        self.edit_cards_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        cards_scrolled = self.edit_cards_scrolled = Gtk.ScrolledWindow(
            child=self.edit_cards_box, hscrollbar_policy=Gtk.PolicyType.NEVER, hexpand=True, vexpand=True)

        preview_column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        preview_header = Gtk.Box(spacing=8)
        preview_header.append(Gtk.Image(icon_name="sd-eye-symbolic"))
        preview_header.append(new_label(_("How your profile looks"), css_classes=("sd-profile-edit-group",)))
        preview_header.set_margin_top(16)
        preview_column.append(preview_header)
        preview_column.append(readable_text(new_label(
            _("It changes while you write. Nothing is saved until you press Save."),
            css_classes=("sd-t2", "sd-small"), wrap=True)))
        self.edit_preview_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_top=8)
        preview_column.append(self.edit_preview_box)
        preview_scrolled = Gtk.ScrolledWindow(child=preview_column, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                              vexpand=True)
        preview_scrolled.set_size_request(self.PREVIEW_WIDTH, -1)

        page = Gtk.Box(spacing=24, hexpand=True, vexpand=True)
        page.append(cards_scrolled)
        page.append(preview_scrolled)
        return Clamp(page, self.CONTENT_WIDTH)

    def _fill_edit(self):

        from pynicotine.gtkgui.sdprofileedit import ProfileForm  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdprofileedit import build_edit_cards  # pylint: disable=import-outside-toplevel

        clear_box(self.edit_cards_box)
        self.edit_form = ProfileForm(self, self.on_edit_changed)
        self.edit_form.on_open_wishes = self.on_edit_open_wishes
        cards = build_edit_cards(self.edit_form)
        cards.set_margin_bottom(12)
        self.edit_cards_box.append(cards)
        self.edit_save_button.set_sensitive(False)
        self._update_preview()

    def on_edit_changed(self, *_args):

        # "Save" only when something changed; the preview a moment after you stop typing
        if self.edit_form is None:
            return

        self.edit_save_button.set_sensitive(self.edit_form.has_changes())

        if self._preview_timer is not None:
            GLib.source_remove(self._preview_timer)

        self._preview_timer = GLib.timeout_add(250, self._update_preview)

    PREVIEW_KEYS = ("profile_city", "profile_rules", "profile_sections", "profile_recommended",
                    "profile_city_visible", "profile_sections_visible", "profile_rules_visible",
                    "profile_recommended_visible", "profile_wishes_visible")

    def _update_preview(self):
        """The same card as your profile, built with what you're writing: the values are put in the settings
        only while it's built, and the saved ones come back right after (nothing is written to disk)."""

        self._preview_timer = None

        if self.edit_form is None:
            return False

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
            options["profile_sections"] = [[title, text] for title, text in values["sections"] if title and text]
            options["profile_recommended"] = list(values["recommended"])
            options.update(values["visibility"])
            config.sections["interests"]["likes"] = list(values["likes"])
            options["likes_names"] = {**saved_names, **values["likes"]}
            username = core.users.login_username or config.sections["server"]["login"] or "—"
            card = self._build_profile_card(username, preview=True)
        finally:
            options.update(saved)
            config.sections["userinfo"]["descr"] = saved_about
            config.sections["interests"]["likes"] = saved_likes
            options["likes_names"] = saved_names

        clear_box(self.edit_preview_box)
        card.set_can_target(False)  # a picture of the card, not to be used
        self.edit_preview_box.append(card)
        return False

    def on_edit_save(self, *_args):

        if self.edit_form is None or not self.edit_form.validate():
            return

        self.save_profile(**self.edit_form.get_values(), likes_before=self.edit_form.initial["likes"])
        self.edit_form = None
        self.show("profile")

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

    def save_profile(self, about, city, rules, sections, recommended, visibility, likes=None, likes_before=()):
        """What "Edit profile" saves, all at once. The rules and "More about me" come as lists, row by row; an old
        text is still read line by line."""

        config.sections["userinfo"]["descr"] = repr(about.strip())
        options = config.sections["souldigger"]
        options["profile_city"] = parse_city(city)
        options["profile_rules"] = parse_rules(rules if isinstance(rules, str) else "\n".join(rules))
        options["profile_sections"] = parse_sections(sections) if isinstance(sections, str) else [
            [title, text] for title, text in sections if title and text]
        options["profile_recommended"] = list(recommended)

        for key, value in visibility.items():
            options[key] = value

        if likes is not None:
            self._save_likes(likes, likes_before)

        config.write_configuration()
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

    def _build_top_people(self, data, is_up):

        from pynicotine.gtkgui.sdusers import name_with_banned_mark  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdusers import update_banned_mark  # pylint: disable=import-outside-toplevel

        card = _card(_("Who downloads most from you") if is_up else _("Who you download most from"))
        card.set_size_request(320, -1)
        card.set_hexpand(False)

        if not data.top_people:
            card.append(new_label(_("Nothing in this period."), css_classes=("sd-t2",)))
            return card

        maximum = max(numbers[0] for _username, numbers in data.top_people)

        def get_rows(num_rows):
            for index, (username, (num_files, num_bytes)) in enumerate(data.top_people[:num_rows], start=1):
                line = Gtk.Box(spacing=12)
                add_css_class(line, "sd-stat-line")
                position = new_label(str(index), css_classes=("sd-t2",))
                position.set_width_chars(2)
                line.append(position)

                name_label = new_label(username)
                name_box, ban_mark = name_with_banned_mark(name_label)
                ban_mark.sd_username = username
                update_banned_mark(ban_mark, username)
                name_box.set_size_request(120, -1)  # name and ⊘ together, so the bars stay lined up
                line.append(name_box)
                self._ban_signs.append(ban_mark)

                line.append(_bar(num_files / maximum))
                files_text = ngettext("%(num)s file", "%(num)s files", num_files) % {"num": humanize(num_files)}
                text = f"{files_text} · {human_size(num_bytes)}"
                line.append(new_label(text, xalign=1, css_classes=("sd-t2",)))
                yield self._clickable(
                    line, lambda widget, pos_x, pos_y, username=username: popup_person_menu(
                        self.users_view.window.application, widget, username, pos_x, pos_y))

        card.append(self._stat_rows("people", len(data.top_people), get_rows))
        return card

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
            self._empty_box(empty, "sd-fl-history-symbolic", _("Nothing in this period"),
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

    # Statistics #

    def _fill_stats(self):

        clear_box(self.stats_box)
        data = self.data
        is_up = (self.direction == "up")
        artists = self._count_artists(data)

        self.stats_box.append(self._build_figures(data, is_up, artists))

        if data.num_files < 5:
            # Kind, not empty: what fills these blocks
            note = Gtk.Box(spacing=8)
            add_css_class(note, "sd-card")
            add_css_class(note, "sd-profile-card")
            note.append(sdlayout.first_line_icon("sd-info-symbolic"))
            note.append(readable_text(new_label(
                _("Not many uploads in this period yet: the statistics fill up as people download from you.")
                if is_up else
                _("Not many downloads in this period yet: the statistics fill up as you download."),
                css_classes=("sd-t2",), wrap=True, hexpand=True)))
            self.stats_box.append(note)

        builders = {
            "genres": lambda: self._build_genres(data, is_up),
            "artists": lambda: self._build_artists(data, artists, is_up),
            "people": lambda: self._build_top_people(data, is_up),
            "formats": lambda: self._build_formats_card(data),
            "countries": lambda: self._build_countries(data, is_up),
            "hours": lambda: self._build_hours_card(data, is_up)
        }
        group_titles = self._get_stats_group_titles(is_up)
        columns = Gtk.Box(spacing=12, homogeneous=True)
        self.sd_stats_columns = columns
        self._on_stats_squeezed(self.sd_stats_stacked)

        for group_id, block_ids in self._get_stats_groups():
            shown = [block_id for block_id in block_ids
                     if block_id not in config.sections["souldigger"]["stats_hidden"]]

            if not shown:
                continue

            column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, valign=Gtk.Align.START)
            title = new_label(group_titles[group_id], css_classes=("sd-group-title",))
            title.set_margin_top(4)
            column.append(title)

            for block_id in shown:
                card = builders[block_id]()
                card.set_hexpand(True)
                column.append(card)

            columns.append(column)

        if columns.get_first_child() is None:
            note = new_label(_("All the cards are hidden. Choose which ones to show with “Customize”."),
                             css_classes=("sd-t2",), wrap=True)
            note.set_margin_top(12)
            self.stats_box.append(readable_text(note))
            return

        self.stats_box.append(columns)

    def _on_stats_squeezed(self, is_stacked):

        self.sd_stats_stacked = is_stacked

        if self.sd_stats_columns is not None:
            self.sd_stats_columns.set_orientation(
                Gtk.Orientation.VERTICAL if is_stacked else Gtk.Orientation.HORIZONTAL)

    @staticmethod
    def _get_stats_group_titles(is_up):
        return {
            "music": _("What they download") if is_up else _("What you download"),
            "people": _("Who and when") if is_up else _("From whom and when")
        }

    def _get_stats_groups(self):
        """The cards of each column, in the order chosen in "Customize"."""

        order = self._get_stats_order()
        return [(group_id, sorted(block_ids, key=order.index)) for group_id, block_ids in self.STATS_GROUPS]

    def _get_stats_order(self):

        order = [block_id for block_id in config.sections["souldigger"]["stats_order"]
                 if block_id in self.STATS_BLOCKS]
        return order + [block_id for block_id in self.STATS_BLOCKS if block_id not in order]

    def _build_figures(self, data, is_up, artists):
        """Files, size, different artists and different users, as in History. The favourite hour is on the hours
        card."""

        tiles = Gtk.Box(spacing=12, homogeneous=True)

        for title, value in (
            (_("Files uploaded") if is_up else _("Files downloaded"), humanize(data.num_files)),
            (_("Data sent") if is_up else _("Data received"), human_size(data.num_bytes)),
            (_("Different artists"), humanize(len(artists)) if artists is not None else "…"),
            (_("Different Users"), humanize(data.num_done_people))
        ):
            tile = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            add_css_class(tile, "sd-card")
            add_css_class(tile, "sd-profile-tile")
            tile.append(new_label(title, css_classes=("sd-t2",)))
            tile.append(new_label(value, css_classes=("sd-profile-tile-value",)))
            tiles.append(tile)

        return tiles

    def _build_artists(self, data, artists, is_up):

        card = _card(_("Most downloaded artists") if is_up else _("Artists you download most"))

        if artists is None:
            card.append(new_label(_("Reading the tags of the files…"), css_classes=("sd-t2",)))
            return card

        songs = self._get_songs(data)

        if not songs:
            card.append(new_label(_("Nothing in this period."), css_classes=("sd-t2",)))
            return card

        def get_artist_rows(num_rows):

            top = artists.most_common(num_rows)

            for artist, count in top:
                line = self._stat_line(artist, count / top[0][1],
                                       ngettext("%(num)s file", "%(num)s files", count) % {"num": humanize(count)})
                yield self._clickable_with_menu(line, self._item_menu(artist))

        card.append(self._stat_rows("artists", len(artists), get_artist_rows))

        num_without_artist = len(songs) - sum(artists.values())

        if num_without_artist:
            # Said, not hidden: they are in "Files uploaded" but can't be in this list
            note = new_label(ngettext(
                "%(num)s song isn't counted: its tags don't say the artist.",
                "%(num)s songs aren't counted: their tags don't say the artist.",
                num_without_artist) % {"num": humanize(num_without_artist)},
                css_classes=("sd-t2", "sd-small"), wrap=True)
            note.set_margin_top(4)
            card.append(note)

        albums = count_albums(songs, self.tags, by_people=is_up)

        def get_album_rows(num_rows):

            for album in albums[:num_rows]:
                # Uploads: how many people took it. Downloads: how many of its files you have
                if is_up:
                    num_users = len(album.usernames)
                    text = ngettext("%(num)s user", "%(num)s users", num_users) % {"num": humanize(num_users)}
                else:
                    text = ngettext("%(num)s file", "%(num)s files", album.num_files) % {
                        "num": humanize(album.num_files)}

                line = Gtk.Box(spacing=12)
                name_box = Gtk.Box(spacing=8, hexpand=True)
                name_box.append(new_label(album.title))
                artist = _("Various artists") if album.is_compilation else album.artist

                if artist:
                    name_box.append(new_label(artist, css_classes=("sd-t2",)))

                line.append(name_box)
                line.append(new_label(f"{text} · {human_size(album.num_bytes)}", css_classes=("sd-t2",),
                                      ellipsize=False))
                term = f"{album.artist} {album.title}".strip()
                yield self._clickable_with_menu(line, self._item_menu(term, users=album.usernames, is_up=is_up))

        if albums:
            title = new_label(_("Top albums"), css_classes=("sd-box-title",))
            title.set_margin_top(12)
            card.append(title)
            card.append(self._stat_rows("albums", len(albums), get_album_rows))

        return card

    @staticmethod
    def _append_menu_item(menu, text, name, action, label=None):
        """A menu item about something with a name ("Search for “%s”"), with the icon of its command."""

        item = Gio.MenuItem.new(label or (text % name if "%s" in text else text), None)
        item.set_action_and_target_value(action, GLib.Variant("s", name))
        item.set_icon(Gio.ThemedIcon.new(get_menu_icon(text)))
        menu.append_item(item)

    def _item_menu(self, term, users=(), is_up=False):
        """Search, and see who it came from or went to. No "Add to Wishes": these are records you already have,
        downloaded or shared, and a wish is a record you want."""

        menu = Gio.Menu()
        self._append_menu_item(menu, _("Search for “%s”"), term, "sdstats.search")

        for username in list(users)[:3]:
            text = _("View %s's profile") if is_up else _("View %s's folders")
            self._append_menu_item(menu, text, username, "sdstats.profile" if is_up else "sdstats.browse",
                                   label=elide_before_name(text % username, username))

        return menu

    @staticmethod
    def _clickable(line, popup):
        """A row that opens its menu: at the pointer with a right click, as everywhere, and under the row with a click
        or the keyboard. popup(widget, pos_x, pos_y) opens it, without a point below the row."""

        button = Gtk.Button(child=line)
        add_css_class(button, "flat")
        add_css_class(button, "sd-stat-row")
        button.connect("clicked", lambda button: popup(button, None, None))

        def on_pressed(gesture, pos_x, pos_y):
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            popup(button, pos_x, pos_y)

        right_click = Gtk.GestureClick(button=Gdk.BUTTON_SECONDARY)
        right_click.connect("pressed", lambda gesture, _num_press, pos_x, pos_y: on_pressed(gesture, pos_x, pos_y))
        button.add_controller(right_click)

        long_press = Gtk.GestureLongPress(touch_only=True)
        long_press.connect("pressed", on_pressed)
        button.add_controller(long_press)
        return button

    def _clickable_with_menu(self, line, menu):
        return self._clickable(line, lambda widget, pos_x, pos_y: popup_menu_at(widget, menu, pos_x, pos_y))

    def _build_formats_card(self, data):

        card = _card(_("Formats"))
        card.append(self._build_formats(data))
        return card

    def _build_countries(self, data, is_up):

        card = _card(_("Where they download from") if is_up else _("Where you download from"))

        if not data.countries:
            # The country is known once Soulseek gives the person's address
            card.append(readable_text(new_label(
                _("No countries yet: they show up as Soulseek tells us where people connect from."),
                css_classes=("sd-t2",), wrap=True)))
            return card

        # The name of the country with its flag, as in the profiles, not its two letters; the files of people whose
        # country we don't know get a line of their own, so the percentages add up to every file
        country_names = core.network_filter.COUNTRIES if core.network_filter is not None else {}

        def get_rows(num_rows):

            top = data.countries.most_common(num_rows)
            lines = [(format_country(country_code, country_names.get(country_code, country_code)), count)
                     for country_code, count in top]
            others = sum(data.countries.values()) - sum(count for _country_code, count in top)

            if others:
                lines.append((_("Others"), others))

            if data.num_unknown_country_files:
                lines.append((_("Unknown country"), data.num_unknown_country_files))

            maximum = max(count for _name, count in lines)

            for name, count in lines:
                yield self._stat_line(name, count / maximum, format_percent(count, data.num_country_files))

        card.append(self._stat_rows("countries", len(data.countries), get_rows))
        return card

    def _build_hours_card(self, data, is_up):

        card = _card(_("What time they download from you") if is_up else _("What time you download"))

        if any(data.hours):
            favourite_hour = max(range(24), key=lambda hour: data.hours[hour])
            card.append(new_label(_("Busiest hour: %s") % f"{favourite_hour}–{(favourite_hour + 1) % 24} h",
                                  css_classes=("sd-t2",)))

        # As tall as it takes for both columns to end at about the same height
        card.append(self._build_hours(data, height=192))
        return card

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

    def on_stats_customize(self, *_args):

        popover = Gtk.Popover(has_arrow=False)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_start=12, margin_end=12,
                      margin_top=12, margin_bottom=12)
        box.append(new_label(_("Cards to show, and their order"), css_classes=("sd-profile-card-title",)))
        names = {
            "genres": _("Genres"), "artists": _("Artists and top albums"), "people": _("People"),
            "formats": _("Formats"), "countries": _("Countries"), "hours": _("Hours")
        }
        hidden = config.sections["souldigger"]["stats_hidden"]
        group_titles = self._get_stats_group_titles(self.direction == "up")

        for group_id, block_ids in self._get_stats_groups():
            title = new_label(group_titles[group_id], css_classes=("sd-t2",))
            title.set_margin_top(8)
            box.append(title)

            for index, block_id in enumerate(block_ids):
                line = Gtk.Box(spacing=4)
                check = Gtk.CheckButton(label=names[block_id], active=block_id not in hidden, hexpand=True)
                check.connect("toggled", self.on_stats_block_toggled, block_id)
                line.append(check)

                for step, tooltip in ((-1, _("Move Up")), (1, _("Move Down"))):
                    button = Gtk.Button(icon_name="sd-chevron-down-symbolic", tooltip_text=tooltip,
                                        sensitive=0 <= index + step < len(block_ids))
                    add_css_class(button, "flat")

                    if step < 0:
                        add_css_class(button, "sd-flip-vertical")

                    button.connect("clicked", self.on_stats_block_moved, block_ids, block_id, step, popover)
                    line.append(button)

                box.append(line)

        popover.set_child(box)
        popover.set_parent(self.customize_button)
        popover.connect("closed", lambda widget: GLib.idle_add(widget.unparent))
        popover.popup()

    def on_stats_block_toggled(self, check, block_id):

        hidden = config.sections["souldigger"]["stats_hidden"]

        if check.get_active() and block_id in hidden:
            hidden.remove(block_id)

        elif not check.get_active() and block_id not in hidden:
            hidden.append(block_id)

        config.write_configuration()
        self._fill_stats()

    def on_stats_block_moved(self, _button, group_block_ids, block_id, step, popover):
        """Up or down inside its column."""

        order = self._get_stats_order()
        other_id = group_block_ids[group_block_ids.index(block_id) + step]
        index, other_index = order.index(block_id), order.index(other_id)
        order[index], order[other_index] = other_id, block_id
        config.sections["souldigger"]["stats_order"] = order
        config.write_configuration()
        popover.popdown()
        self._fill_stats()
        GLib.idle_add(self.on_stats_customize)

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

    def _stat_rows(self, list_id, num_found, get_rows):
        """The rows of a list of Statistics: the first ones, and the others with "Show more", as in a long text.
        get_rows(num_rows) gives the widgets."""

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        rows_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        add_css_class(rows_box, "sd-stat-rows")
        box.append(rows_box)
        button = Gtk.Button(halign=Gtk.Align.START, visible=num_found > STATS_ROWS)
        add_css_class(button, "flat")
        add_css_class(button, "sd-link")
        box.append(button)

        def fill():
            is_expanded = list_id in self.stats_expanded
            clear_box(rows_box)

            for row in get_rows(STATS_MORE_ROWS if is_expanded else STATS_ROWS):
                rows_box.append(row)

            button.set_label(_("Show less") if is_expanded else _("Show more"))

        def on_clicked(*_args):
            self.stats_expanded ^= {list_id}
            fill()

        button.connect("clicked", on_clicked)
        fill()
        return box

    @staticmethod
    def _stat_line(name, fraction, value_text):

        line = Gtk.Box(spacing=12)
        add_css_class(line, "sd-stat-line")
        name_label = new_label(name)
        name_label.set_width_chars(16)
        name_label.set_max_width_chars(16)
        line.append(name_label)
        line.append(_bar(fraction))
        value = new_label(value_text, xalign=1, css_classes=("sd-t2",), ellipsize=False)
        value.set_width_chars(9)
        line.append(value)
        return line

    def _build_genres(self, data, is_up):

        card = _card(_("Genres they download most") if is_up else _("Genres you download most"))

        if not self._get_songs(data):
            card.append(new_label(_("Nothing in this period."), css_classes=("sd-t2",)))
            return card

        genres = self._count_genres(data)

        if genres is None:
            # Reading the tags takes a while: in a thread, and the page is drawn again when it's done
            card.append(new_label(_("Reading the genre tags of the files…"), css_classes=("sd-t2",)))
            return card

        genres, total = genres
        untagged = total - sum(genres.values())

        def get_rows(num_rows):

            top = genres.most_common(num_rows)
            others = sum(genres.values()) - sum(count for _genre, count in top)
            # As more rows, so the percentages add up to 100
            rest = [(name, count) for name, count in ((_("Others"), others), (_("No genre tag"), untagged)) if count]
            maximum = max(count for _genre, count in top + rest)

            for genre, count in top:
                # A genre: search for it, or find people who like it in Discover
                menu = self._item_menu(genre)
                self._append_menu_item(menu, _("Find people who like it"), genre, "sdstats.discover")
                yield self._clickable_with_menu(
                    self._stat_line(genre, count / maximum, format_percent(count, total)), menu)

            for name, count in rest:
                yield self._stat_line(name, count / maximum, format_percent(count, total))

        card.append(self._stat_rows("genres", len(genres), get_rows))

        note = new_label(_("From the genre tag of the files."), css_classes=("sd-t2", "sd-small"), wrap=True)
        note.set_margin_top(4)
        card.append(note)
        return card

    @staticmethod
    def _get_songs(data):
        """The finished files that can have tags."""
        return [row for row in data.rows
                if row["result"] in DONE_RESULTS and row["local_path"] and is_audio_file(row["local_path"])]

    def _are_tags_read(self, songs):
        """False while the tags are read, in a thread; the page is drawn again when it's done."""

        # A file uploaded many times is read once
        missing = list({row["local_path"]: None for row in songs if row["local_path"] not in self.tags})

        if missing:
            self._read_tags(missing)

        return not missing

    def _count_artists(self, data):
        """Songs of every artist, from their tags; None while they are read. A folder name is never an artist."""

        songs = self._get_songs(data)

        if not self._are_tags_read(songs):
            return None

        return count_spellings(self.tags[row["local_path"]].artist for row in songs)

    def _read_tags(self, local_paths):

        if self._tag_thread is not None:
            return

        def read():
            found = {local_path: read_file_tags(local_path) for local_path in local_paths}
            GLib.idle_add(self._tags_read, found)

        self._tag_thread = threading.Thread(target=read, name="DigsikahTags", daemon=True)
        self._tag_thread.start()

    def _tags_read(self, found):

        self._tag_thread = None
        self.tags.update(found)

        if self.page_id in {"stats", "profile"} and self.widget.get_mapped():
            # On the dashboard, the genres of "Your uploads"
            self.refresh()

        return False

    @staticmethod
    def _build_formats(data):

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        total = sum(count for _format, count in data.formats)

        if not total:
            box.append(new_label(_("Nothing in this period."), css_classes=("sd-t2",)))
            return box

        top = data.formats[:3]
        others = total - sum(count for _format, count in top)

        if others:
            top.append((_("Others"), others))

        legend = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=12, row_spacing=4,
                             max_children_per_line=4)
        fractions = [count / total for _name, count in top]
        strip = ProportionalStrip(fractions)
        add_css_class(strip, "sd-format-strip")

        for index, (name, count) in enumerate(top):
            item = Gtk.Box(spacing=6)
            swatch = Gtk.Box(valign=Gtk.Align.CENTER)
            add_css_class(swatch, "sd-format-swatch")
            add_css_class(swatch, f"sd-format-{index}")
            item.append(swatch)
            item.append(new_label(name, ellipsize=False))
            item.append(new_label(format_percent(count, total), css_classes=("sd-t2",), ellipsize=False))
            legend.append(item)

        box.append(strip)
        box.append(legend)
        return box

    @staticmethod
    def _build_hours(data, height=120):

        maximum = max(data.hours) or 1
        top_hours = get_peak_hours(data.hours)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        bars = Gtk.Box(spacing=2, height_request=height, homogeneous=True, vexpand=False)

        for hour, count in enumerate(data.hours):
            column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, tooltip_text=f"{hour} h · {humanize(count)}",
                             valign=Gtk.Align.END)
            hour_bar = Gtk.Box()
            hour_bar.set_size_request(-1, max(2, int((height - 4) * count / maximum)))
            add_css_class(hour_bar, "sd-hour-bar")

            if hour in top_hours and count:
                add_css_class(hour_bar, "sd-hour-bar-top")

            column.append(hour_bar)
            bars.append(column)

        box.append(bars)

        axis = Gtk.Box(homogeneous=True)

        for hour in (0, 6, 12, 18, 23):
            axis.append(new_label(f"{hour} h", css_classes=("sd-t2", "sd-small"),
                                  xalign=0 if hour == 0 else (1 if hour == 23 else 0.5)))

        box.append(axis)
        return box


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


def _when_label(times, **kwargs):
    """When it happened; for a repeated refusal "2 times, the last yesterday 23:22", every time on hover."""

    if len(times) <= 1:
        return new_label(format_when(times[0]), **kwargs)

    label = new_label(ngettext("%(num)s time, the last %(when)s", "%(num)s times, the last %(when)s", len(times)) % {
        "num": humanize(len(times)), "when": format_when(times[0])}, **kwargs)
    label.set_tooltip_text("\n".join(format_when(timestamp) for timestamp in times))
    return label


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


def history_grid(rows, application=None, show_username=True, two_lines=False, repeats=None):
    """Rows of the history in a summary: up or down arrow, the file, who, its size (or why it failed) and when, as
    the columns of History. A grid, so the columns line up, and in a narrow window the file and the name give way
    first. two_lines (someone's profile, also in the narrow card beside a chat): the size or why it failed and
    when go under the file, so neither is cut."""

    grid = Gtk.Grid(column_spacing=12, row_spacing=8)
    add_css_class(grid, "sd-dashboard-history")
    grid.sd_names = []

    for row_num, row in enumerate(rows):
        times = repeats[row_num] if repeats else [row["finished_at"]]

        if two_lines:
            _attach_two_line_row(grid, row_num, row, times)
            continue

        column = 0
        is_up = (row["direction"] == "up")
        icon = Gtk.Image(icon_name="sd-arrow-upload-symbolic" if is_up else "sd-arrow-download-symbolic",
                         tooltip_text=_("Uploaded") if is_up else _("Downloaded"))
        add_css_class(icon, "sd-t2")
        grid.attach(icon, column, row_num, 1, 1)
        column += 1

        file_text = OwnProfileView._history_file_text(row["virtual_path"])  # pylint: disable=protected-access
        file_label = new_label(file_text, hexpand=True)
        file_label.set_tooltip_text(row["virtual_path"])
        grid.attach(file_label, column, row_num, 1, 1)
        column += 1

        if show_username:
            username = row["username"]
            name_label = new_label(username, css_classes=("sd-t2",))
            name_label.set_max_width_chars(16)

            name_label.sd_username = username
            _show_ban_in_name(name_label)
            _update_banned_name(name_label)
            grid.sd_names.append(name_label)

            if application is not None:
                add_person_menu(name_label, application, lambda username=username: username)

            grid.attach(name_label, column, row_num, 1, 1)
            column += 1

        if row["result"] in DONE_RESULTS:
            result_label = new_label(human_size(row["size"]) if row["size"] else "—", xalign=1,
                                     css_classes=("sd-t2",), ellipsize=False)
        else:
            text, colour = describe_result(row)
            result_label = new_label(text, xalign=1, css_classes=(
                {"ok": "sd-ok", "red": "sd-red", "accent": "sd-accent"}.get(colour, "sd-t2"),))
            result_label.set_tooltip_text(text)

        grid.attach(result_label, column, row_num, 1, 1)
        column += 1

        when_label = _when_label(times, xalign=1, css_classes=("sd-t2",), ellipsize=False)
        grid.attach(when_label, column, row_num, 1, 1)

    return grid


def _attach_two_line_row(grid, row_num, row, times):

    is_up = (row["direction"] == "up")
    icon = Gtk.Image(icon_name="sd-arrow-upload-symbolic" if is_up else "sd-arrow-download-symbolic",
                     tooltip_text=_("Uploaded") if is_up else _("Downloaded"), valign=Gtk.Align.START)
    add_css_class(icon, "sd-t2")
    grid.attach(icon, 0, row_num, 1, 1)

    texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
    file_label = new_label(OwnProfileView._history_file_text(row["virtual_path"]))  # pylint: disable=protected-access
    file_label.set_tooltip_text(row["virtual_path"])
    texts.append(file_label)

    details = Gtk.Box()

    if row["result"] in DONE_RESULTS:
        result_label = new_label(human_size(row["size"]) if row["size"] else "—", css_classes=("sd-t2",),
                                 ellipsize=False)
    else:
        text, colour = describe_result(row)
        result_label = new_label(text, css_classes=(
            {"ok": "sd-ok", "red": "sd-red", "accent": "sd-accent"}.get(colour, "sd-t2"),))
        result_label.set_tooltip_text(text)

    details.append(result_label)
    details.append(new_label(" · ", css_classes=("sd-t2",), ellipsize=False))
    details.append(_when_label(times, css_classes=("sd-t2",), ellipsize=False))
    texts.append(details)
    grid.attach(texts, 1, row_num, 1, 1)
