# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Your own profile, with the history and the statistics of uploads and downloads (D-336,
mockups «El meu perfil», W-Historial and W-Estadístiques)."""

import os
import threading
import time

from collections import Counter
from collections import defaultdict

from gi.repository import Gio
from gi.repository import GLib
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.sdcollection import album_folder_name
from pynicotine.sdcollection import is_confusing_folder_name
from pynicotine.sdtastes import LEADING_YEAR_PATTERN
from pynicotine.sdtastes import guess_folder_artists
from pynicotine.sdtastes import is_artist_name
from pynicotine.config import config
from pynicotine.core import core
from pynicotine.gtkgui.sdlayout import shrinkable
from pynicotine.gtkgui.widgets.dialogs import OptionDialog
from pynicotine.gtkgui.widgets.popupmenu import add_person_menu
from pynicotine.gtkgui.widgets.sdclamp import Clamp
from pynicotine.gtkgui.widgets.sdclamp import FixedColumn
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import format_country
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.logfacility import log
from pynicotine.slskmessages import UserStatus
from pynicotine.utils import human_size
from pynicotine.utils import human_speed
from pynicotine.utils import humanize
from pynicotine.utils import unescape

DAY = 24 * 60 * 60
PERIODS = (("7", 7 * DAY), ("30", 30 * DAY), ("365", 365 * DAY), ("all", None))
DONE_RESULTS = {"done"}
REFUSED_RESULTS = {"denied", "banned"}
AUDIO_EXTENSIONS = {"mp3", "flac", "ogg", "oga", "opus", "m4a", "aac", "wav", "aif", "aiff", "wma", "ape", "wv", "mpc"}

def _get_database():

    if core.souldigger is None:
        return None

    return core.souldigger.db


def _label(text="", css_classes=(), xalign=0, ellipsize=True, wrap=False, hexpand=False):

    label = Gtk.Label(label=text, xalign=xalign, wrap=wrap, hexpand=hexpand)

    if wrap:
        label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)

    elif ellipsize:
        label.set_ellipsize(Pango.EllipsizeMode.END)

    for css_class in css_classes:
        add_css_class(label, css_class)

    return label


def _children(box):

    child = box.get_first_child()

    while child is not None:
        yield child
        child = child.get_next_sibling()


def _clear(box):

    child = box.get_first_child()

    while child is not None:
        next_child = child.get_next_sibling()
        box.remove(child)
        child = next_child


def _card(title=None, spacing=8):

    card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)
    add_css_class(card, "sd-card")
    add_css_class(card, "sd-profile-card")

    if title is not None:
        card.append(_label(title, css_classes=("sd-profile-card-title",)))

    return card


def _section(title=None, spacing=6):
    """A block inside the profile card on the left (D-529): a title and its content, no card of its own."""

    section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)
    add_css_class(section, "sd-profile-section")

    if title is not None:
        section.append(_label(title, css_classes=("sd-profile-card-title",), ellipsize=False, wrap=True))

    return section


LONG_TEXT_LINES = 8
LONG_TEXT_CHARS = 320


def long_text(text, selectable=False):
    """A text that can be long («About me»): only its beginning in the narrow card, with «Show more» (D-529).
    Cut by hand: a label with a number of lines and «…» asks for its whole width and would widen the card."""

    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    label = _label(text, wrap=True)
    label.set_selectable(selectable)
    box.append(label)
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


# The profile as a sheet (D-602): the same pieces in your profile and in someone else's #

def section_header(title, note=None):
    """A section title and, at the right, a grey word (who sees it, «3 of 5»)."""

    header = Gtk.Box(spacing=8)
    header.append(_label(title, css_classes=("sd-profile-card-title",), hexpand=True, ellipsize=False, wrap=True))

    if note:
        header.append(_label(note, css_classes=("sd-t2", "sd-small"), ellipsize=False))

    return header


def sections_grid(sections):
    """«More about me» as name and value in two columns (key–value, as RateYourMusic and Last.fm)."""

    grid = Gtk.Grid(column_spacing=12, row_spacing=4)
    add_css_class(grid, "sd-profile-sheet")

    for row, (title, text) in enumerate(sections):
        if title:
            title_label = _label(title, css_classes=("sd-t2",), ellipsize=False, wrap=True)
            title_label.set_valign(Gtk.Align.START)
            title_label.set_max_width_chars(14)
            grid.attach(title_label, 0, row, 1, 1)
            grid.attach(_label(text, wrap=True, hexpand=True), 1, row, 1, 1)
        else:
            grid.attach(_label(text, wrap=True, hexpand=True), 0, row, 2, 1)

    return grid


def chips(items):
    """«Looking for»: one chip per Wish, side by side as long as they fit."""

    flow_box = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=6, row_spacing=6,
                           max_children_per_line=12, halign=Gtk.Align.START, valign=Gtk.Align.START)

    for item in items:
        chip = Gtk.Label(label=item, tooltip_text=item, halign=Gtk.Align.START)
        chip.set_ellipsize(Pango.EllipsizeMode.END)
        chip.set_max_width_chars(28)
        add_css_class(chip, "sd-chip")
        flow_box.append(Gtk.FlowBoxChild(child=chip, focusable=False, halign=Gtk.Align.START))

    return flow_box


def album_row(title, tooltip=None):
    """An album you recommend: the album icon in accent colour and its name."""

    row = Gtk.Box(spacing=10)
    icon = Gtk.Image(icon_name="sd-fl-album-symbolic", valign=Gtk.Align.CENTER)
    add_css_class(icon, "sd-accent")
    row.append(icon)
    row.append(_label(title, hexpand=True))

    if tooltip:
        row.set_tooltip_text(tooltip)

    return row


def numbers_grid(rows):
    """The numbers of a profile, two by two, at the end of the card (D-602). A value None is a grey bar while it
    arrives (D-596)."""

    grid = Gtk.Grid(column_spacing=12, row_spacing=10, column_homogeneous=True)

    for index, (title, value) in enumerate(rows):
        cell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        cell.append(_label(title, css_classes=("sd-t2", "sd-small"), wrap=True))

        if isinstance(value, Gtk.Widget):
            cell.append(value)
        else:
            cell.append(_label(value, css_classes=("sd-profile-value",), wrap=True))

        grid.attach(cell, index % 2, index // 2, 1, 1)

    return grid


def parse_city(text):
    return " ".join(text.split())[:60]


def parse_rules(text):

    lines = [line.strip().lstrip("·-• ").strip() for line in text.splitlines()]
    return [line for line in lines if line]


def parse_sections(text):
    """«More about me»: one «Title: text» per line."""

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


def _bar(fraction, css_class=None):
    """A thin bar, as in the mockups (3 px, rounded), filled up to a fraction."""

    level = Gtk.LevelBar(min_value=0, max_value=1, value=max(0.0, min(1.0, fraction)), valign=Gtk.Align.CENTER,
                         hexpand=True)
    add_css_class(level, "sd-profile-bar")

    if css_class:
        add_css_class(level, css_class)

    for offset_name in ("low", "high", "full"):
        level.remove_offset_value(offset_name)

    return level


def _split_path(virtual_path):
    return [part for part in virtual_path.replace("/", "\\").split("\\") if part and not part.endswith(":")]


def _folder_of(virtual_path):

    parts = _split_path(virtual_path)
    return "\\".join(parts[:-1]) if len(parts) > 1 else ""


def _artist_and_album_from_path(virtual_path):
    """Without tags: «Artist - Album» in the folder name, or the folder above the album if it can be an
    artist (never «V.A» or «2. TROPICAL BASS»)."""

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
    used either: «[2020] VA» isn't an artist); None when the file has no artist tags or can't be read."""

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
            # «Various Artists» as album artist: the track artist would only give one of many
            return ""

    return None


def format_when(timestamp, now=None):
    """«today 03:58», «yesterday 23:05», «Mon 20:15», or the date, as in W-Historial."""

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
    """The «Result» column, and its colour: ok, red, accent or dim."""

    result = row["result"]
    reason = row["reason"] if "reason" in row.keys() else None

    if result == "done":
        if row["locked"]:
            return _("Lock · with access"), "accent"

        return _("Done"), "ok"

    if result == "banned":
        return _("Banned"), "red"

    if result == "denied":
        if reason == "no_share":
            return _("Denied · doesn't share"), "red"

        if reason == "locked":
            return _("Lock · denied"), "red"

        return _("Denied"), "red"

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
    on_read is called when it's done), or «Artist - Album» in the folder name. Folders without either don't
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
            # D-608: no tags, so the names of the folders («Artist\\[2011] Album», «Artist - Album»)
            artist = from_names.get(folder_path)

        if artist:
            counts[artist] += count

    return counts.most_common(limit)


_FOLDER_NAME_ARTISTS = {"folders": None, "found": {}}


def _get_share_roots():

    roots = []

    for shares in core.shares.get_shared_folders():
        for _virtual_name, folder_path, *_unused in shares:
            roots.append(folder_path)

    return roots


def _get_folder_name_artists(folders):
    """The artist each folder has from its name and the one above it (D-608); kept until your shares change."""

    music_folders = [folder_path for folder_path, (_count, audio_file) in folders.items() if audio_file is not None]
    key = (len(music_folders), hash(frozenset(music_folders)))

    if _FOLDER_NAME_ARTISTS["folders"] != key:
        _FOLDER_NAME_ARTISTS["found"] = guess_folder_artists(music_folders, _get_share_roots())
        _FOLDER_NAME_ARTISTS["folders"] = key

    return _FOLDER_NAME_ARTISTS["found"]


def get_collection_health(on_read=None):
    """D-555: of the folders with music in your shares, the ones without artist tags, the ones we don't
    recognise (no tags, and the folder names say no artist either, D-608: they don't count for your tastes) and
    the ones with a name that says nothing. None while the tags are still being read (on_read is called when
    they are) or when nothing is shared."""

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

    thread = _ARTIST_READING["thread"] = threading.Thread(target=read, name="SouldiggerArtists", daemon=True)
    thread.start()


def _folder_artists_read(found):

    _FOLDER_ARTISTS.update(found)
    callbacks = _ARTIST_READING["callbacks"]
    _ARTIST_READING["callbacks"] = []

    for callback in callbacks:
        callback()

    return False


def get_peak_hours(hours):
    """The busiest hours, in colour; the rest grey (W-Estadístiques). With only a few hours used, only the
    busiest one: otherwise every bar was coloured (PC review of c901ac4)."""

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
    with cairo: the Windows build has no cairo for Python, and drawing made Souldigger close (PC review)."""

    __gtype_name__ = "SouldiggerProportionalStrip"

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


class HistoryData:
    """Everything the two pages show, worked out once per direction and period."""

    def __init__(self, rows, direction):

        self.rows = rows
        self.direction = direction
        done = [row for row in rows if row["result"] in DONE_RESULTS]
        self.num_files = len(done)
        self.num_bytes = sum(row["size"] or 0 for row in done)
        self.num_people = len({row["username"] for row in rows})
        self.num_refused = sum(1 for row in rows if row["result"] in REFUSED_RESULTS)
        self.num_albums = len({_folder_of(row["virtual_path"]) for row in done if _folder_of(row["virtual_path"])})

        people = defaultdict(lambda: [0, 0])
        self.not_sharing = set()
        self.num_refused_by_user = Counter()

        for row in rows:
            if row["result"] in DONE_RESULTS:
                people[row["username"]][0] += 1
                people[row["username"]][1] += row["size"] or 0

            elif row["reason"] == "no_share":
                people[row["username"]][0] += 0
                self.not_sharing.add(row["username"])
                self.num_refused_by_user[row["username"]] += 1

        self.top_people = sorted(
            people.items(), key=lambda item: (-item[1][0], -self.num_refused_by_user[item[0]], item[0]))[:8]

        # Formats and hours from the paths and times. Artists, albums and genres come from the tags of the
        # files (OwnProfileView.tags): a folder name is never taken as an artist («Playlists», «music»)
        formats = Counter()
        hours = [0] * 24

        for row in done:
            formats[self._get_format(row)] += 1

            if row["finished_at"]:
                hours[time.localtime(row["finished_at"]).tm_hour] += 1

        self.formats = formats.most_common()
        self.hours = hours

        countries = Counter()

        for username in {row["username"] for row in done}:
            country_code = core.users.countries.get(username) if core.users is not None else None

            if country_code:
                countries[country_code] += sum(1 for row in done if row["username"] == username)

        self.countries = countries.most_common(5)
        self.num_country_files = sum(countries.values())

    @staticmethod
    def _get_format(row):

        quality = row["quality"] if "quality" in row.keys() else None
        extension = os.path.splitext(row["virtual_path"])[1].lstrip(".").upper()

        if quality:
            return f"{extension} {quality}".strip()

        return extension or _("Other")


class OwnProfileView:
    """Your profile as a dashboard (D-509): who you are, your activity of the last 30 days and what others
    read, with «Show all» to History and Statistics («Your profile › History»; ← goes back to it)."""

    CONTENT_WIDTH = 1000  # as Windows 11 Settings (D-345)
    # D-398: History and Statistics as wide as Profile (it was 1400, D-355): the page jumped when switching tabs
    WIDE_CONTENT_WIDTH = CONTENT_WIDTH
    STATS_BLOCKS = ("genres", "artists", "people", "formats", "countries", "hours")
    # D-385: two columns by theme, so cards of different heights leave no holes
    STATS_GROUPS = (("music", ("artists", "genres", "formats")), ("people", ("people", "countries", "hours")))

    def __init__(self, users_view):

        self.users_view = users_view
        self.page_id = "profile"
        self.direction = "up"
        self.period = "30"
        self.data = None
        self.tags = {}              # local path: (genre, artist, album), read from the files' tags in a thread
        self._tag_thread = None
        self.history_filter = ""
        self.crumb_box = None
        self.sd_in_tab = False
        self.about_label = None
        self._history_rows = []
        self._setting_toggle = False
        self.opened_from_person = False
        self._before_person = (self.direction, self.period)
        self.edit_form = None
        self._preview_timer = None

        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_start=12, margin_end=12,
                              margin_bottom=12, hexpand=True, vexpand=True)
        add_css_class(self.widget, "sd-own-profile")

        # Reading pages: no wider than a readable column, centred (D-345), the tabs above lined up with it
        self.toolbar_clamp = Clamp(shrinkable(self._build_toolbar()), self.CONTENT_WIDTH)  # D-401: narrow windows
        self.widget.append(self.toolbar_clamp)

        self.stack = Gtk.Stack(hexpand=True, vexpand=True, transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.profile_box = Gtk.Box(spacing=12, hexpand=True, vexpand=True)
        self.history_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, hexpand=True, vexpand=True)
        self.stats_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, hexpand=True, vexpand=True)
        # D-572: the two columns of Statistics go one under the other when the window is made as narrow as
        # they allow, so it fits in half a screen
        self.sd_stats_columns = None
        self.sd_stats_stacked = False
        from pynicotine.gtkgui.sdlayout import wrap_when_squeezed  # pylint: disable=import-outside-toplevel
        wrap_when_squeezed(self.stats_box, self._on_stats_squeezed)
        self.stack.add_named(Gtk.ScrolledWindow(child=Clamp(self.profile_box, self.CONTENT_WIDTH),
                                                hscrollbar_policy=Gtk.PolicyType.NEVER), "profile")
        self.stack.add_named(Clamp(self.history_box, self.WIDE_CONTENT_WIDTH), "history")
        self.stack.add_named(self._build_edit_page(), "edit")
        self.stack.add_named(Gtk.ScrolledWindow(child=Clamp(self.stats_box, self.WIDE_CONTENT_WIDTH),
                                                hscrollbar_policy=Gtk.PolicyType.NEVER), "stats")
        self.widget.append(self.stack)
        self._create_stats_actions()

    # Toolbar #

    def _build_toolbar(self):

        toolbar = Gtk.Box(spacing=8, margin_top=8)
        add_css_class(toolbar, "sd-own-profile-bar")

        # D-509: no tabs. On the dashboard, its title; on History and Statistics, the path back to it
        # («Your profile › History»), as a BreadcrumbBar and as «Users › name» in someone else's profile
        self.crumb_box = Gtk.Box(valign=Gtk.Align.CENTER)
        add_css_class(self.crumb_box, "sd-own-profile-crumb")
        toolbar.append(self.crumb_box)
        toolbar.append(Gtk.Box(hexpand=True))

        # No «N files uploaded · size» summary here: the tiles right below say the same, and with it the
        # title was cut to «Esta…» and glued to the buttons (Víctor, 13-12: things that don't breathe)

        # D-385: «Customize» in sight (which cards, in what order), only on Statistics
        self.customize_button = Gtk.Button(valign=Gtk.Align.CENTER, tooltip_text=_("Choose the cards to show"))
        customize_content = Gtk.Box(spacing=8)
        customize_content.append(Gtk.Image(icon_name="sd-settings-symbolic"))
        customize_content.append(Gtk.Label(label=_("Customize")))
        self.customize_button.set_child(customize_content)
        self.customize_button.connect("clicked", self.on_stats_customize)

        # D-355: «Export CSV», on Statistics and History
        self.stats_menu_button = Gtk.MenuButton(icon_name="sd-more-symbolic", tooltip_text=_("More"),
                                                valign=Gtk.Align.CENTER)
        add_css_class(self.stats_menu_button, "sd-icon-button")
        menu = Gio.Menu()
        menu.append(_("Export as CSV…"), "sdstats.export")
        self.stats_menu_button.set_menu_model(menu)

        self.direction_box = self._segmented(
            (("up", _("Uploads")), ("down", _("Downloads"))), self.direction, self.on_direction_toggled)
        toolbar.append(self.direction_box)

        # No «Period:» before the choice: «7 days · 30 days · 1 year · All time» already says it, and with it the
        # title of Statistics was cut to «Estadísti…» in the 1,000 px of the page, on every screen
        self.period_box_spacer = Gtk.Box(width_request=8)
        toolbar.append(self.period_box_spacer)

        self.period_box = self._segmented(
            (("7", _("7 days")), ("30", _("30 days")), ("365", _("1 year")), ("all", _("All time"))),
            self.period, self.on_period_toggled)
        toolbar.append(self.period_box)
        toolbar.append(self.customize_button)
        toolbar.append(self.stats_menu_button)

        # D-660: «Edit profile» saves or not from the bar, always in sight however far down you are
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

        box = Gtk.Box(valign=Gtk.Align.CENTER)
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

        self.customize_button.set_visible(self.page_id == "stats")

    # Showing #

    def show(self, page_id=None, history_filter=None, direction=None):

        if page_id is not None:
            if page_id == "edit" and self.page_id != "edit":
                self.edit_form = None  # D-660: always start from what's saved

            self.page_id = page_id

        if history_filter is not None:
            # D-510: «Show all in your history» from someone's profile: their rows, from the beginning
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
        """← and Esc on History and Statistics go back to the dashboard first (D-509); opened from someone's
        «Between you two» (D-510), back to their profile, without their filter."""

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
        """D-517: the page you were on, and the filters, to come back to it."""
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
        """D-510: your History with only what you and this person exchanged."""

        self._before_person = (self.direction, self.period)
        self.users_view.show_own_profile("history")
        self.opened_from_person = True
        self.show("history", history_filter=username, direction=direction)

    def _fill_crumb(self):

        _clear(self.crumb_box)

        if self.page_id == "profile":
            title = _label(_("Your profile"), css_classes=("sd-person-title", "sd-own-profile-title"))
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
        self.crumb_box.append(_label(page_title, css_classes=("sd-person-title",)))

    def refresh(self):

        self.stack.set_visible_child_name(self.page_id)
        self._fill_crumb()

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

    def _load_data(self):

        database = _get_database()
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

    def _fill_profile(self):

        _clear(self.profile_box)
        username = core.users.login_username or config.sections["server"]["login"] or "—"

        left = self._build_profile_card(username)
        self.profile_box.append(FixedColumn(left))

        # Right: your activity, which changes every day (D-509), and the artists you share most. D-675: two
        # groups, each with its title over its cards (Body Strong, as Windows Settings), and more space between
        # groups (24) than between the cards of a group (12), so the artists aren't read as last 30 days
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24, hexpand=True)
        right.append(self._build_activity())

        artists = self._get_own_top_artists()
        artists_group = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        artists_group.append(_label(_("The artists I share most"), css_classes=("sd-group-title",)))
        artists_card = _card()
        artists_group.append(artists_card)

        if artists:
            maximum = artists[0][1]

            for index, (artist, count) in enumerate(artists, start=1):
                line = Gtk.Box(spacing=12)
                position = _label(str(index), css_classes=("sd-t2",))
                position.set_width_chars(2)
                line.append(position)
                # The bar starts right after the name, as in the mockup (it was halfway along the row)
                name = _label(artist)
                name.set_width_chars(18)
                name.set_max_width_chars(18)
                line.append(name)
                line.append(_bar(count / maximum))
                value = _label(humanize(count), xalign=1, css_classes=("sd-t2",))
                value.set_width_chars(6)
                line.append(value)
                artists_card.append(line)
        else:
            artists_card.append(_label(_("When you share folders, the artists with the most files show up here."),
                                       css_classes=("sd-t2",), wrap=True))

        right.append(artists_group)
        self.profile_box.append(right)

    def _build_profile_card(self, username, preview=False):
        """The card on the left of your profile: who you are and what others read (D-602). As preview (D-660,
        «Edit profile»), without the buttons that edit it, the hint for an empty profile and the numbers."""

        # Left: who you are and your numbers
        left = _card(spacing=12)
        left.set_size_request(320, -1)
        left.set_hexpand(False)
        left.set_valign(Gtk.Align.START)  # only as tall as what it holds (D-346)

        picture_path = config.sections["userinfo"]["pic"]

        if picture_path and os.path.isfile(picture_path):
            picture = Gtk.Picture.new_for_filename(picture_path)
            picture.set_can_shrink(True)
            picture.set_content_fit(Gtk.ContentFit.COVER)
            add_css_class(picture, "sd-profile-picture")
        else:
            # D-372: your initial where the picture goes, as in someone else's profile
            picture = Gtk.Label(label=username[:1].upper())
            add_css_class(picture, "sd-profile-picture-empty")

        # D-406: 3:2, the same frame as the picture editor
        from pynicotine.gtkgui.sdpicturedialog import PictureFrame  # pylint: disable=import-outside-toplevel
        picture = PictureFrame(picture)

        # The picture others see with your text; until now it could only be chosen in Nicotine+
        picture_overlay = Gtk.Overlay(child=picture)
        picture_button = Gtk.Button(icon_name="sd-edit-symbolic", halign=Gtk.Align.END, valign=Gtk.Align.END,
                                    margin_end=8, margin_bottom=8,
                                    tooltip_text=_("Choose the picture others see in your profile"))
        add_css_class(picture_button, "sd-profile-picture-button")
        picture_button.connect("clicked", self.on_choose_picture)
        picture_overlay.add_overlay(picture_button)
        picture_button.set_visible(not preview)
        left.append(picture_overlay)

        # D-602: the name, and next to it the only button that edits what others read (as GitHub's «Edit
        # profile»): one dialog with every field and who sees it, instead of a pencil and a globe per section
        name_row = Gtk.Box(spacing=8)
        name_label = _label(username, css_classes=("sd-user-card-name",))
        name_label.set_hexpand(False)
        name_row.append(name_label)
        status = core.users.login_status if core.users is not None else UserStatus.OFFLINE
        dot = Gtk.Box(valign=Gtk.Align.CENTER)
        add_css_class(dot, "sd-status-dot")
        add_css_class(dot, {UserStatus.ONLINE: "sd-status-online", UserStatus.AWAY: "sd-status-away"}.get(
            status, "sd-status-offline"))
        name_row.append(dot)
        name_row.append(Gtk.Box(hexpand=True))
        edit_button = Gtk.Button(child=self._icon_and_label("sd-edit-symbolic", _("Edit profile")),
                                 valign=Gtk.Align.CENTER)
        edit_button.connect("clicked", self.on_edit_profile)
        edit_button.set_visible(not preview)
        name_row.append(edit_button)
        left.append(name_row)

        # D-602: «Barcelona, Spain · Online now», the same line as in someone else's profile (D-507); the city is
        # no longer a section of its own
        from pynicotine.sdprofiletext import get_city  # pylint: disable=import-outside-toplevel

        status_text = {UserStatus.ONLINE: _("Online now"), UserStatus.AWAY: _("Away")}.get(status, _("Offline"))
        country_code = core.users.countries.get(username) if core.users is not None else None
        country = core.network_filter.COUNTRIES.get(country_code) \
            if country_code and core.network_filter is not None else None
        place = ", ".join(part for part in (get_city(), country) if part)
        place = format_country(country_code, place) if country else place  # D-655: «🇪🇸 Barcelona, Spain»

        if place:
            status_text = f"{place} · {status_text}"

        left.append(_label(status_text, css_classes=("sd-t2",), wrap=True))

        database = _get_database()
        first_start = database.get_meta("first_start_at") if database is not None else None

        if first_start:
            since_row = Gtk.Box(spacing=8)
            add_css_class(since_row, "sd-t2")  # D-675: a fact, grey as the line above; your own words stay white
            since_row.append(Gtk.Image(icon_name="sd-logo-symbolic", valign=Gtk.Align.START))
            month = time.strftime("%m/%Y", time.localtime(int(float(first_start))))
            since_row.append(_label(_("Souldigger user since %s") % month, css_classes=("sd-t2",), wrap=True))
            left.append(since_row)

        # D-602: what you say, right under your name, without a title (as GitHub's bio)
        description = unescape(config.sections["userinfo"]["descr"] or "").strip()

        if description:
            left.append(long_text(description))

        else:
            # D-508: say what others read while there's nothing written (what someone you don't follow gets)
            from pynicotine.sdprofiletext import build_profile_text  # pylint: disable=import-outside-toplevel
            from pynicotine.sdprofiletext import get_default_line  # pylint: disable=import-outside-toplevel

            if not preview and build_profile_text("", followed=False) == get_default_line():
                left.append(_label(_("While your profile is empty, others read: “%s” You can turn it off in "
                                     "Settings › Privacy.") % get_default_line(), css_classes=("sd-t2",),
                                   wrap=True))

        self._build_text_blocks(left, bool(description), preview=preview)

        if preview:
            return left

        # D-602: your numbers at the end, two by two: they're about the program, not about you
        left.append(Gtk.Separator())
        num_files = core.shares.get_num_shared_files() if core.shares is not None else 0
        own_stats = core.users.watched.get(username) if core.users is not None else None
        upload_speed = own_stats.stats.upload_speed if own_stats is not None else 0
        slots = config.sections["transfers"]["uploadslots"]
        num_active = sum(len(uploads) for uploads in core.uploads.active_users.values()) \
            if core.uploads is not None else 0
        free_slots = max(0, slots - num_active)
        database_up = database.count_all_finished("up") if database is not None else 0

        # D-567: the people you follow, and a click takes you to them («Follows you» doesn't exist: the list of
        # people someone follows stays in their program, the server doesn't tell anyone)
        num_following = len(self.users_view.get_following())
        following_button = Gtk.Button(
            label=ngettext("%(num)s person", "%(num)s people", num_following) % {"num": humanize(num_following)},
            halign=Gtk.Align.START, tooltip_text=_("Show the people you follow"))
        add_css_class(following_button, "flat")
        add_css_class(following_button, "sd-link")
        add_css_class(following_button, "sd-profile-value-link")  # D-675: lined up and as bold as the others
        following_button.connect("clicked", lambda *_args: self.users_view.show_following())

        left.append(numbers_grid((
            (_("You share"), ngettext("%(num)s file", "%(num)s files", num_files) % {"num": humanize(num_files)}),
            (_("Upload speed"), human_speed(upload_speed) if upload_speed else "—"),
            (_("Upload slots"), _("%(free)s free of %(total)s") % {"free": free_slots, "total": slots}),
            (_("Uploaded (total)"),
             ngettext("%(num)s file", "%(num)s files", database_up) % {"num": humanize(database_up)}),
            (_("Following"), following_button)
        )))
        return left

    # Dashboard (D-509) #

    DASHBOARD_DAYS = 30
    DASHBOARD_RECENT = 5
    DASHBOARD_TOP = 3

    def _show_all_button(self, text, page_id):

        button = Gtk.Button(label=text, valign=Gtk.Align.CENTER)
        add_css_class(button, "flat")
        add_css_class(button, "sd-link")
        button.connect("clicked", lambda *_args: self.show(page_id))
        return button

    def _dashboard_card(self, title, link_text, page_id):

        card = _card(spacing=8)
        header = Gtk.Box(spacing=8)
        header.append(_label(title, css_classes=("sd-profile-card-title",), hexpand=True))
        header.append(self._show_all_button(link_text, page_id))
        card.append(header)
        return card

    def _build_activity(self):
        """Your last 30 days at a glance; the whole of it is in History and Statistics."""

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        title_row = Gtk.Box(spacing=8)
        title_row.append(_label(_("Your activity"), css_classes=("sd-group-title",)))
        title_row.append(_label(_("Last 30 days"), css_classes=("sd-t2",)))
        box.append(title_row)

        database = _get_database()
        since = int(time.time() - self.DASHBOARD_DAYS * DAY)
        up_data = HistoryData(database.get_history("up", since) if database is not None else [], "up")
        down_data = HistoryData(database.get_history("down", since) if database is not None else [], "down")

        box.append(self._build_activity_tiles(up_data, down_data))
        box.append(self._build_recent(up_data, down_data))
        box.append(self._build_uploads_summary(up_data))
        return box

    def _build_activity_tiles(self, up_data, down_data):

        tiles = Gtk.Box(spacing=12, homogeneous=True)
        num_people = len({row["username"] for row in up_data.rows} | {row["username"] for row in down_data.rows})

        # The same tiles as History, in both directions; the size under the number of files
        # D-675: «Denied requests» in the normal colour: denying is what the locks are for, not an error
        for title, value, detail in (
            (_("Files uploaded"), humanize(up_data.num_files), human_size(up_data.num_bytes)),
            (_("Files downloaded"), humanize(down_data.num_files), human_size(down_data.num_bytes)),
            (_("Different Users"), humanize(num_people), ""),
            (_("Denied requests"), humanize(up_data.num_refused), "")
        ):
            tile = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            add_css_class(tile, "sd-card")
            add_css_class(tile, "sd-profile-tile")
            tile.append(_label(title, css_classes=("sd-t2",)))
            tile.append(_label(value, css_classes=("sd-profile-tile-value",)))
            tile.append(_label(detail, css_classes=("sd-t2", "sd-small")))
            tiles.append(tile)

        return tiles

    def _build_recent(self, up_data, down_data):

        card = self._dashboard_card(_("Latest activity"), _("Show all your history"), "history")
        rows = sorted(list(up_data.rows[:self.DASHBOARD_RECENT]) + list(down_data.rows[:self.DASHBOARD_RECENT]),
                      key=lambda row: (-(row["finished_at"] or 0), -row["id"]))[:self.DASHBOARD_RECENT]

        if not rows:
            card.append(_label(_("Nothing in the last 30 days."), css_classes=("sd-t2",)))
            return card

        card.append(history_grid(rows, self.users_view.window.application, show_username=True))
        return card

    def _build_uploads_summary(self, data):

        card = self._dashboard_card(_("Your uploads"), _("Show all statistics"), "stats")
        # Side by side, or one under the other in a narrow window (D-401)
        halves = Gtk.FlowBox(homogeneous=True, min_children_per_line=1, max_children_per_line=2,
                             column_spacing=24, row_spacing=16, selection_mode=Gtk.SelectionMode.NONE)
        add_css_class(halves, "sd-dashboard-halves")
        application = self.users_view.window.application

        top_people = [(username, numbers) for username, numbers in data.top_people if numbers[0]]
        top_people = top_people[:self.DASHBOARD_TOP]
        maximum = (top_people[0][1][0] if top_people else 0) or 1
        halves.append(_bar_table(_("Who downloads most from you"), [
            (str(index), username, num_files / maximum,
             ngettext("%(num)s file", "%(num)s files", num_files) % {"num": humanize(num_files)})
            for index, (username, (num_files, _num_bytes)) in enumerate(top_people, start=1)
        ], application=application))

        genres = self._count_genres(data)

        if genres is None:
            halves.append(_bar_table(_("What they download"), [], _("Reading the genre tags of the files…")))
        else:
            counts, total = genres
            top = counts.most_common(self.DASHBOARD_TOP)
            maximum = (top[0][1] if top else 0) or 1
            halves.append(_bar_table(_("What they download"), [
                (None, genre, count / maximum, f"{round(100 * count / total)} %") for genre, count in top]))

        for child in _children(halves):
            child.set_focusable(False)  # D-675: nothing to choose there, Tab goes to the names

        card.append(halves)
        return card

    def _count_genres(self, data):
        """(genres, total files) from the tags, «Rock» and «rock» together; None while the tags are read."""

        done = [row for row in data.rows if row["result"] in DONE_RESULTS and row["local_path"]]
        missing = [row["local_path"] for row in done if row["local_path"] not in self.tags]

        if missing:
            self._read_tags(missing)
            return None

        spellings = Counter(self.tags[row["local_path"]][0] for row in done)
        untagged = spellings.pop(None, 0)
        genres = Counter()
        names = {}

        for genre, count in spellings.most_common():
            key = genre.lower()
            names.setdefault(key, genre)
            genres[names[key]] += count

        return genres, sum(genres.values()) + untagged

    def _build_text_blocks(self, box, has_about, preview=False):
        """D-602: the rest of what others read, as a profile sheet: «More about me» in two columns, then the
        rules, the albums and what you're looking for. A section with nothing doesn't show; one grey line says
        what you can still add, with «Edit profile»."""

        from pynicotine.sdprofiletext import get_city, get_profile_wishes, get_recommended, get_rules, get_sections
        from pynicotine.sdprofiletext import MAX_RECOMMENDED  # pylint: disable=import-outside-toplevel

        options = config.sections["souldigger"]
        sections = get_sections()

        if sections:
            box.append(sections_grid(sections))
            note = self._visibility_note(options.get("profile_sections_visible"))

            if note:
                box.append(_label(_("Who sees it: %s") % note, css_classes=("sd-t2", "sd-small"), wrap=True))

        rules = get_rules()
        recommended = get_recommended()
        wishes = get_profile_wishes()

        if rules or recommended or wishes:
            box.append(Gtk.Separator())

        if rules:
            section = _section()
            section.append(section_header(_("My rules"), self._visibility_note(options.get("profile_rules_visible"))))

            for rule in rules:
                # A line of accent colour before each rule, as in W-Perfils
                section.append(_label(rule, css_classes=("sd-profile-rule",), wrap=True))

            box.append(section)

        if recommended:
            section = _section()
            count = _("%(num)s of %(total)s") % {"num": len(recommended), "total": MAX_RECOMMENDED}
            note = self._visibility_note(options.get("profile_recommended_visible"))
            section.append(section_header(_("Albums I recommend"), " · ".join(part for part in (note, count) if part)))

            for folder_path, title in recommended:
                section.append(album_row(title, folder_path))

            box.append(section)

        if wishes:
            # By default «Looking for» is yours alone (D-100): then it says «Only me», as any other section
            section = _section()
            note = self._visibility_note(options.get("profile_wishes_visible", "nobody"))
            section.append(section_header(_("Looking for"), note or _("From your Wishes")))
            section.append(chips(wishes))
            box.append(section)

        missing = [title for title, is_empty in (
            (_("About me"), not has_about),
            (_("Where I live"), not get_city()),
            (_("My rules"), not rules),
            (_("Albums I recommend"), not recommended),
            (_("More about me"), not sections)
        ) if is_empty]

        if missing and not preview:
            box.append(_label(_("You can still add: %s") % ", ".join(missing), css_classes=("sd-t2", "sd-small"),
                              wrap=True))

    @staticmethod
    def _visibility_note(value):
        """Next to a title, only when it isn't «Everyone» (D-602)."""
        return {"following": _("People I follow"), "nobody": _("Only me")}.get(value)

    def on_edit_profile(self, *_args):
        self.show("edit")

    # Edit profile (D-660) #

    PREVIEW_WIDTH = 320

    def _build_edit_page(self):
        """At the left the cards to edit, at the right the card others see, as Discord's profile editor."""

        self.edit_cards_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        cards_scrolled = Gtk.ScrolledWindow(child=self.edit_cards_box, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                            hexpand=True, vexpand=True)

        preview_column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        preview_header = Gtk.Box(spacing=8)
        preview_header.append(Gtk.Image(icon_name="sd-eye-symbolic"))
        preview_header.append(_label(_("How your profile looks"), css_classes=("sd-profile-edit-group",)))
        preview_header.set_margin_top(16)
        preview_column.append(preview_header)
        preview_column.append(_label(_("It changes while you write. Nothing is saved until you press Save."),
                                     css_classes=("sd-t2", "sd-small"), wrap=True))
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

        _clear(self.edit_cards_box)
        self.edit_form = ProfileForm(self, self.on_edit_changed)
        self.edit_form.on_open_wishes = self.on_edit_open_wishes
        cards = build_edit_cards(self.edit_form)
        cards.set_margin_bottom(12)
        self.edit_cards_box.append(cards)
        self.edit_save_button.set_sensitive(False)
        self._update_preview()

    def on_edit_changed(self, *_args):

        # «Save» only when something changed; the preview a moment after you stop typing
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

        try:
            config.sections["userinfo"]["descr"] = repr(values["about"])
            options["profile_city"] = parse_city(values["city"])
            options["profile_rules"] = list(values["rules"])
            options["profile_sections"] = [[title, text] for title, text in values["sections"] if title and text]
            options["profile_recommended"] = list(values["recommended"])
            options.update(values["visibility"])
            username = core.users.login_username or config.sections["server"]["login"] or "—"
            card = self._build_profile_card(username, preview=True)
        finally:
            options.update(saved)
            config.sections["userinfo"]["descr"] = saved_about

        _clear(self.edit_preview_box)
        card.set_can_target(False)  # a picture of the card, not to be used
        self.edit_preview_box.append(card)
        return False

    def on_edit_save(self, *_args):

        if self.edit_form is None or not self.edit_form.validate():
            return

        self.save_profile(**self.edit_form.get_values())
        self.edit_form = None
        self.show("profile")

    def on_edit_open_wishes(self, *_args):

        if self.edit_form is not None and self.edit_form.has_changes():
            self._ask_discard(self.on_open_wishes)
            return

        self.on_open_wishes()

    def _ask_discard(self, then):
        """Leaving «Edit profile» with changes: save them, leave them or keep editing (as Windows 11's apps)."""

        def on_response(_dialog, response_id, _data):

            if response_id == "save":
                if self.edit_form is not None and self.edit_form.validate():
                    self.save_profile(**self.edit_form.get_values())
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

    def save_profile(self, about, city, rules, sections, recommended, visibility):
        """What «Edit profile» saves, all at once (D-602). The rules and «More about me» come as lists, row by row
        (D-660); an old text is still read line by line."""

        config.sections["userinfo"]["descr"] = repr(about.strip())
        options = config.sections["souldigger"]
        options["profile_city"] = parse_city(city)
        options["profile_rules"] = parse_rules(rules if isinstance(rules, str) else "\n".join(rules))
        options["profile_sections"] = parse_sections(sections) if isinstance(sections, str) else [
            [title, text] for title, text in sections if title and text]
        options["profile_recommended"] = list(recommended)

        for key, value in visibility.items():
            options[key] = value

        config.write_configuration()
        self.refresh()

    def on_rules_saved(self, dialog, *_args):

        config.sections["souldigger"]["profile_rules"] = parse_rules(dialog.get_entry_value())
        config.write_configuration()
        self.refresh()

    def on_sections_saved(self, dialog, *_args):

        config.sections["souldigger"]["profile_sections"] = parse_sections(dialog.get_entry_value())
        config.write_configuration()
        self.refresh()

    def on_city_saved(self, dialog, *_args):

        config.sections["souldigger"]["profile_city"] = parse_city(dialog.get_entry_value())
        config.write_configuration()
        self.refresh()

    def on_recommended_folder_selected(self, selected, _data):

        # The folder chooser gives a list of paths, never a single one (it closed the program, 13-12, D-600)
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

    def _get_own_top_artists(self):
        return get_own_top_artists(6, self._on_folder_artists_read)

    def _on_folder_artists_read(self):

        if self.page_id == "profile" and self.widget.get_mapped():
            self.refresh()

    def on_choose_picture(self, *_args):

        # D-406: the editor cuts a small copy to the shape of the profile
        from pynicotine.gtkgui.sdpicturedialog import edit_profile_picture  # pylint: disable=import-outside-toplevel
        edit_profile_picture(self.users_view.window.application, self.refresh)

    def on_about_saved(self, dialog, *_args):

        text = dialog.get_entry_value().strip()
        config.sections["userinfo"]["descr"] = repr(text)
        config.write_configuration()
        self.refresh()

    # History #

    def _fill_history(self):

        _clear(self.history_box)
        data = self.data
        is_up = (self.direction == "up")

        tiles = Gtk.Box(spacing=12, homogeneous=True)
        refused_title = _("Denied requests") if is_up else _("Albums")
        refused_value = humanize(data.num_refused) if is_up else humanize(data.num_albums)

        for title, value, css_class in (
            (_("Files uploaded") if is_up else _("Files downloaded"), humanize(data.num_files), None),
            (_("Data sent") if is_up else _("Data received"), human_size(data.num_bytes), None),
            (_("Different people"), humanize(data.num_people), None),
            (refused_title, refused_value, None)  # D-675: not red
        ):
            tile = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            add_css_class(tile, "sd-card")
            add_css_class(tile, "sd-profile-tile")
            tile.append(_label(title, css_classes=("sd-t2",)))
            value_label = _label(value, css_classes=("sd-profile-tile-value",))

            if css_class:
                add_css_class(value_label, css_class)

            tile.append(value_label)
            tiles.append(tile)

        self.history_box.append(tiles)

        # «Who downloads most from you» is on Statistics only, not twice (PC review V8)
        body = Gtk.Box(spacing=12, vexpand=True)
        body.append(self._build_history_list(data, is_up))
        self.history_box.append(body)

    def _build_top_people(self, data, is_up):

        card = _card(_("Who downloads most from you") if is_up else _("Who you download most from"))
        card.set_size_request(320, -1)
        card.set_hexpand(False)

        if not data.top_people:
            card.append(_label(_("Nothing in this period."), css_classes=("sd-t2",)))
            return card

        maximum = max(numbers[0] for _username, numbers in data.top_people) or 1

        for index, (username, (num_files, num_bytes)) in enumerate(data.top_people, start=1):
            line = Gtk.Box(spacing=12)
            add_css_class(line, "sd-stat-line")
            position = _label(str(index), css_classes=("sd-t2",))
            position.set_width_chars(2)
            line.append(position)

            # D-464: a name is not a link; its menu opens with a right click, as everywhere
            name_label = _label(username)
            name_label.set_size_request(120, -1)
            add_person_menu(name_label, self.users_view.window.application, lambda username=username: username)
            line.append(name_label)

            is_leech = is_up and username in data.not_sharing
            level = _bar(num_files / maximum, "sd-profile-bar-red" if is_leech else None)
            line.append(level)

            if is_leech and not num_files:
                num_refused = data.num_refused_by_user[username]
                level.set_value(min(1.0, num_refused / maximum))
                text = ngettext("%(num)s denied", "%(num)s denied", num_refused) % {"num": humanize(num_refused)}
            else:
                files_text = ngettext("%(num)s file", "%(num)s files", num_files) % {"num": humanize(num_files)}
                text = f"{files_text} · {human_size(num_bytes)}"

            line.append(_label(text, xalign=1, css_classes=("sd-t2",)))
            card.append(line)

        if is_up and data.not_sharing:
            note = _label(_("In red, people who don't share: they count as denied requests."),
                          css_classes=("sd-t2", "sd-small"), wrap=True)
            note.set_max_width_chars(40)  # A wrapping text asks for its whole width: the card grew to 450 px
            note.set_margin_top(4)
            card.append(note)

        return card

    def _build_history_list(self, data, is_up):

        card = _card(spacing=0)
        card.set_hexpand(True)
        add_css_class(card, "sd-profile-history")

        header = Gtk.Box(spacing=12, margin_start=16, margin_end=12, margin_top=8, margin_bottom=8)
        header.append(_label(_("All Uploads") if is_up else _("All Downloads"),
                             css_classes=("sd-box-title",), hexpand=True))
        search_entry = Gtk.SearchEntry(placeholder_text=_("Filter by user or file"), text=self.history_filter)
        add_css_class(search_entry, "sd-panel-search")
        search_entry.set_size_request(240, -1)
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

        selection = Gtk.NoSelection(model=filter_model)
        view = Gtk.ColumnView(model=selection, show_column_separators=False, show_row_separators=True,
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
            empty = _label(_("Nothing in this period.") if is_up or self.direction == "down" else "",
                           css_classes=("sd-t2",), xalign=0.5)
            empty.set_margin_top(24)
            empty.set_margin_bottom(24)
            card.append(empty)
            scroll.set_visible(False)

        return card

    def _filter_history_row(self, item, search_entry):

        text = search_entry.get_text().strip().lower()

        if not text:
            return True

        row = self._history_rows[int(item.get_string())]
        return text in row["username"].lower() or text in row["virtual_path"].lower()

    def on_history_filter_changed(self, entry, string_filter):
        self.history_filter = entry.get_text()
        string_filter.changed(Gtk.FilterChange.DIFFERENT)

    def _setup_history_cell(self, _factory, list_item, _key):

        # No extra margin: the cell's own padding puts the text under its column title
        label = _label()
        label.sd_username = None
        list_item.set_child(label)

        # The person's menu on any cell of the row, as in every list with names (D-332, D-463)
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
        """«Aphex Twin - Xtal.flac» or «Bootlegs/Live 1996.flac», as in W-Historial: the file name
        alone («01 - Track.flac») says little."""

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

        _clear(self.stats_box)
        data = self.data
        is_up = (self.direction == "up")
        artists, albums = self._get_tag_artists_and_albums(data)

        self.stats_box.append(self._build_figures(data, is_up, artists))

        if data.num_files < 5:
            # Kind, not empty: what fills these blocks (D-355)
            note = Gtk.Box(spacing=8)
            add_css_class(note, "sd-card")
            add_css_class(note, "sd-profile-card")
            note.append(Gtk.Image(icon_name="sd-info-symbolic", valign=Gtk.Align.START))
            note.append(_label(
                _("Not many uploads in this period yet: the statistics fill up as people download from you.")
                if is_up else
                _("Not many downloads in this period yet: the statistics fill up as you download."),
                css_classes=("sd-t2",), wrap=True, hexpand=True))
            self.stats_box.append(note)

        builders = {
            "genres": lambda: self._build_genres(data, is_up),
            "artists": lambda: self._build_artists(artists, albums, is_up),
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
            title = _label(group_titles[group_id], css_classes=("sd-group-title",))
            title.set_margin_top(4)
            column.append(title)

            for block_id in shown:
                card = builders[block_id]()
                card.set_hexpand(True)
                column.append(card)

            columns.append(column)

        if columns.get_first_child() is None:
            note = _label(_("All the cards are hidden. Choose which ones to show with “Customize”."),
                          css_classes=("sd-t2",), wrap=True)
            note.set_margin_top(12)
            self.stats_box.append(note)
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
        """The cards of each column, in the order chosen in «Customize»."""

        order = self._get_stats_order()
        return [(group_id, sorted(block_ids, key=order.index)) for group_id, block_ids in self.STATS_GROUPS]

    def _get_stats_order(self):

        order = [block_id for block_id in config.sections["souldigger"]["stats_order"]
                 if block_id in self.STATS_BLOCKS]
        return order + [block_id for block_id in self.STATS_BLOCKS if block_id not in order]

    def _build_figures(self, data, is_up, artists):
        """Files, size, different artists and different users, as in History. The favourite hour is on the
        hours card (D-385)."""

        tiles = Gtk.Box(spacing=12, homogeneous=True)

        for title, value in (
            (_("Files uploaded") if is_up else _("Files downloaded"), humanize(data.num_files)),
            (_("Data sent") if is_up else _("Data received"), human_size(data.num_bytes)),
            (_("Different artists"), humanize(len(artists)) if artists is not None else "…"),
            (_("Different Users"), humanize(data.num_people))
        ):
            tile = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            add_css_class(tile, "sd-card")
            add_css_class(tile, "sd-profile-tile")
            tile.append(_label(title, css_classes=("sd-t2",)))
            tile.append(_label(value, css_classes=("sd-profile-tile-value",)))
            tiles.append(tile)

        return tiles

    def _build_artists(self, artists, albums, is_up):

        card = _card(_("Most downloaded artists") if is_up else _("Artists you download most"))

        if artists is None:
            card.append(_label(_("Reading the tags of the files…"), css_classes=("sd-t2",)))
            return card

        if not artists:
            card.append(_label(_("Nothing in this period."), css_classes=("sd-t2",)))
            return card

        maximum = artists[0][1]

        for artist, count in artists:
            line = self._stat_line(artist, count / maximum,
                                   ngettext("%(num)s file", "%(num)s files", count) % {"num": humanize(count)})
            card.append(self._clickable(line, self._item_menu(artist)))

        if albums:
            title = _label(_("Top albums"), css_classes=("sd-profile-card-title",))
            title.set_margin_top(12)
            card.append(title)

            for album, times, num_bytes, artist, users in albums:
                line = Gtk.Box(spacing=12)
                line.append(_label(album, hexpand=True))
                line.append(_label(ngettext("%(num)s time", "%(num)s times", times) % {"num": humanize(times)}
                                   + " · " + human_size(num_bytes), css_classes=("sd-t2",), ellipsize=False))
                term = f"{artist} {album}".strip()
                card.append(self._clickable(line, self._item_menu(term, users=users, is_up=is_up)))

        return card

    @staticmethod
    def _item_menu(term, users=(), is_up=False):
        """Search, and see who it came from or went to (D-355). No «Add to Wishes» (D-692): these are records
        you already have, downloaded or shared, and a wish is a record you want (D-688)."""

        menu = Gio.Menu()
        menu.append(_("Search for “%s”") % term,
                    Gio.Action.print_detailed_name("sdstats.search", GLib.Variant("s", term)))

        for username in list(users)[:3]:
            label = (_("View %s's profile") if is_up else _("View %s's folders")) % username
            action = "sdstats.profile" if is_up else "sdstats.browse"
            menu.append(label, Gio.Action.print_detailed_name(action, GLib.Variant("s", username)))

        return menu

    @staticmethod
    def _clickable(line, menu):

        button = Gtk.MenuButton(child=line, menu_model=menu, always_show_arrow=False)
        add_css_class(button, "flat")
        add_css_class(button, "sd-stat-row")
        return button

    def _build_formats_card(self, data):

        card = _card(_("Formats"))
        card.append(self._build_formats(data))
        return card

    def _build_countries(self, data, is_up):

        card = _card(_("Where they download from") if is_up else _("Where you download from"))

        if not data.countries:
            # The country is known once Soulseek gives the person's address (W-Estadístiques)
            card.append(_label(_("No countries yet: they show up as Soulseek tells us where people connect "
                                 "from."), css_classes=("sd-t2",), wrap=True))
            return card

        maximum = data.countries[0][1]

        for country_code, count in data.countries:
            percent = round(100 * count / data.num_country_files)
            card.append(self._stat_line(country_code, count / maximum, f"{percent} %"))

        return card

    def _build_hours_card(self, data, is_up):

        card = _card(_("What time they download from you") if is_up else _("What time you download"))

        if any(data.hours):
            favourite_hour = max(range(24), key=lambda hour: data.hours[hour])
            card.append(_label(_("Busiest hour: %s") % f"{favourite_hour}–{(favourite_hour + 1) % 24} h",
                               css_classes=("sd-t2",)))

        card.append(self._build_hours(data, height=72))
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

        core.interests.add_thing_i_like(parameter.get_string())
        self.users_view.window.search.show_discover()

    def on_stats_customize(self, *_args):

        popover = Gtk.Popover(has_arrow=False)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_start=12, margin_end=12,
                      margin_top=12, margin_bottom=12)
        box.append(_label(_("Cards to show, and their order"), css_classes=("sd-profile-card-title",)))
        names = {
            "genres": _("Genres"), "artists": _("Artists and top albums"), "people": _("People"),
            "formats": _("Formats"), "countries": _("Countries"), "hours": _("Hours")
        }
        hidden = config.sections["souldigger"]["stats_hidden"]
        group_titles = self._get_stats_group_titles(self.direction == "up")

        for group_id, block_ids in self._get_stats_groups():
            title = _label(group_titles[group_id], css_classes=("sd-t2",))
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
            initial_file=f"souldigger-{'uploads' if self.direction == 'up' else 'downloads'}.csv"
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
                writer.writerow(("date", "user", "file", "size", "result"))

                for row in self.data.rows:
                    finished_at = row["finished_at"]
                    writer.writerow((
                        time.strftime("%Y-%m-%d %H:%M", time.localtime(finished_at)) if finished_at else "",
                        row["username"], row["virtual_path"], row["size"] or 0, row["result"]))

        except OSError as error:
            log.add(_("Cannot write %(path)s: %(error)s"), {"path": file_path, "error": error})

    @staticmethod
    def _stat_line(name, fraction, value_text):

        line = Gtk.Box(spacing=12)
        add_css_class(line, "sd-stat-line")
        name_label = _label(name)
        name_label.set_width_chars(16)
        name_label.set_max_width_chars(16)
        line.append(name_label)
        line.append(_bar(fraction))
        value = _label(value_text, xalign=1, css_classes=("sd-t2",), ellipsize=False)
        value.set_width_chars(9)
        line.append(value)
        return line

    def _build_genres(self, data, is_up):

        card = _card(_("Genres they download most") if is_up else _("Genres you download most"))
        done = [row for row in data.rows if row["result"] in DONE_RESULTS and row["local_path"]]

        if not done:
            card.append(_label(_("Nothing in this period."), css_classes=("sd-t2",)))
            return card

        genres = self._count_genres(data)

        if genres is None:
            # Reading the tags takes a while: in a thread, and the page is drawn again when it's done
            card.append(_label(_("Reading the genre tags of the files…"), css_classes=("sd-t2",)))
            return card

        genres, total = genres
        untagged = total - sum(genres.values())
        top = genres.most_common(7)
        others = sum(genres.values()) - sum(count for _genre, count in top)

        if others:
            top.append((_("Others"), others))

        if untagged:
            # As one more row, so the percentages add up to 100 (PC review of c901ac4)
            top.append((_("No genre tag"), untagged))

        maximum = max((count for _genre, count in top), default=1)

        for genre, count in top:
            line = self._stat_line(genre, count / maximum, f"{round(100 * count / total)} %")

            if genre in (_("Others"), _("No genre tag")):
                card.append(line)
                continue

            # A genre: search for it, or find people who like it in Discover (D-355)
            menu = Gio.Menu()
            menu.append(_("Search for “%s”") % genre,
                        Gio.Action.print_detailed_name("sdstats.search", GLib.Variant("s", genre)))
            menu.append(_("Find people who like it"),
                        Gio.Action.print_detailed_name("sdstats.discover", GLib.Variant("s", genre)))
            card.append(self._clickable(line, menu))

        note = _label(_("From the genre tag of the files."), css_classes=("sd-t2", "sd-small"), wrap=True)
        note.set_margin_top(4)
        card.append(note)
        return card

    def _get_tag_artists_and_albums(self, data):
        """Artists and star albums from the tags of the files (track artist; album tag). Files without an
        artist tag don't count; a folder name is never an artist. (None, None) while the tags are read."""

        done = [row for row in data.rows if row["result"] in DONE_RESULTS and row["local_path"]]
        missing = [row["local_path"] for row in done if row["local_path"] not in self.tags]

        if missing:
            self._read_tags(missing)
            return None, None

        artists = Counter()
        album_people = defaultdict(set)
        album_bytes = Counter()

        for row in done:
            _genre, artist, album = self.tags[row["local_path"]]

            if artist:
                artists[artist] += 1

            if not album:
                # Without an album tag, the folder name without «[2002]» in front
                album = LEADING_YEAR_PATTERN.sub("", os.path.basename(os.path.dirname(row["local_path"]))).strip()

            if album:
                key = (album, artist or "")
                album_people[key].add(row["username"])
                album_bytes[key] += row["size"] or 0

        albums = sorted(
            ((album, len(users), album_bytes[(album, artist)], artist, sorted(users))
             for (album, artist), users in album_people.items()),
            key=lambda item: (-item[1], -item[2]))[:3]
        return artists.most_common(6), albums

    def _read_tags(self, local_paths):

        if self._tag_thread is not None and self._tag_thread.is_alive():
            return

        def read():
            from pynicotine.external.tinytag import TinyTag
            from pynicotine.utils import encode_path

            found = {}

            for local_path in local_paths[:5000]:
                found[local_path] = (None, None, None)

                try:
                    tag = TinyTag.get(encode_path(local_path), tags=True, duration=False, image=False)

                except Exception:  # pylint: disable=broad-except
                    continue

                genre = (tag.genre or "").strip()
                artist = next((value.strip() for value in (tag.artist, tag.albumartist)
                               if is_artist_name((value or "").strip())), None)
                album = LEADING_YEAR_PATTERN.sub("", (tag.album or "").strip()).strip()
                # As written in the tag («UK Garage»); only a genre all in lower case gets capitals
                if genre and genre == genre.lower():
                    genre = " ".join(word[:1].upper() + word[1:] for word in genre.split())

                found[local_path] = (genre or None, artist, album or None)

            for local_path in local_paths[5000:]:
                found[local_path] = (None, None, None)

            GLib.idle_add(self._tags_read, found)

        self._tag_thread = threading.Thread(target=read, name="SouldiggerTags", daemon=True)
        self._tag_thread.start()

    def _tags_read(self, found):

        self.tags.update(found)

        if self.page_id in {"stats", "profile"} and self.widget.get_mapped():
            # On the dashboard, the genres of «Your uploads» (D-509)
            self.refresh()

        return False

    @staticmethod
    def _build_formats(data):

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        total = sum(count for _format, count in data.formats)

        if not total:
            box.append(_label(_("Nothing in this period."), css_classes=("sd-t2",)))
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
            item.append(_label(name, ellipsize=False))
            item.append(_label(f"{round(100 * count / total)} %", css_classes=("sd-t2",), ellipsize=False))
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
            axis.append(_label(f"{hour} h", css_classes=("sd-t2", "sd-small"),
                               xalign=0 if hour == 0 else (1 if hour == 23 else 0.5)))

        box.append(axis)
        return box


def history_grid(rows, application=None, show_username=True, two_lines=False):
    """Rows of the history in a summary (D-509, D-510): ↑ or ↓, the file, who, its size (or why it
    failed) and when, as the columns of History. A grid: the columns line up, and in a narrow window the file
    and the name give way first. two_lines (D-531, someone's profile, also in the narrow card beside a chat):
    the size or why it failed and when go under the file, so neither is cut."""

    grid = Gtk.Grid(column_spacing=12, row_spacing=8)
    add_css_class(grid, "sd-dashboard-history")

    for row_num, row in enumerate(rows):
        if two_lines:
            _attach_two_line_row(grid, row_num, row)
            continue

        column = 0
        is_up = (row["direction"] == "up")
        icon = Gtk.Image(icon_name="sd-arrow-upload-symbolic" if is_up else "sd-arrow-download-symbolic",
                         tooltip_text=_("Uploaded") if is_up else _("Downloaded"))
        add_css_class(icon, "sd-t2")
        grid.attach(icon, column, row_num, 1, 1)
        column += 1

        file_label = _label(OwnProfileView._history_file_text(row["virtual_path"]),  # pylint: disable=protected-access
                            hexpand=True)
        file_label.set_tooltip_text(row["virtual_path"])
        grid.attach(file_label, column, row_num, 1, 1)
        column += 1

        if show_username:
            username = row["username"]
            name_label = _label(username, css_classes=("sd-t2",))
            name_label.set_max_width_chars(16)

            if application is not None:
                add_person_menu(name_label, application, lambda username=username: username)

            grid.attach(name_label, column, row_num, 1, 1)
            column += 1

        if row["result"] in DONE_RESULTS:
            result_label = _label(human_size(row["size"]) if row["size"] else "—", xalign=1,
                                  css_classes=("sd-t2",), ellipsize=False)
        else:
            text, colour = describe_result(row)
            result_label = _label(text, xalign=1, css_classes=(
                {"ok": "sd-ok", "red": "sd-red", "accent": "sd-accent"}.get(colour, "sd-t2"),))
            result_label.set_tooltip_text(text)

        grid.attach(result_label, column, row_num, 1, 1)
        column += 1

        when_label = _label(format_when(row["finished_at"]), xalign=1, css_classes=("sd-t2",), ellipsize=False)
        grid.attach(when_label, column, row_num, 1, 1)

    return grid


def _attach_two_line_row(grid, row_num, row):

    is_up = (row["direction"] == "up")
    icon = Gtk.Image(icon_name="sd-arrow-upload-symbolic" if is_up else "sd-arrow-download-symbolic",
                     tooltip_text=_("Uploaded") if is_up else _("Downloaded"), valign=Gtk.Align.START)
    add_css_class(icon, "sd-t2")
    grid.attach(icon, 0, row_num, 1, 1)

    texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
    file_label = _label(OwnProfileView._history_file_text(row["virtual_path"]))  # pylint: disable=protected-access
    file_label.set_tooltip_text(row["virtual_path"])
    texts.append(file_label)

    details = Gtk.Box()

    if row["result"] in DONE_RESULTS:
        result_label = _label(human_size(row["size"]) if row["size"] else "—", css_classes=("sd-t2",),
                              ellipsize=False)
    else:
        text, colour = describe_result(row)
        result_label = _label(text, css_classes=(
            {"ok": "sd-ok", "red": "sd-red", "accent": "sd-accent"}.get(colour, "sd-t2"),))
        result_label.set_tooltip_text(text)

    details.append(result_label)
    details.append(_label(" · " + format_when(row["finished_at"]), css_classes=("sd-t2",), ellipsize=False))
    texts.append(details)
    grid.attach(texts, 1, row_num, 1, 1)


def _bar_table(title, lines, empty_text=None, application=None):
    """A small ranking for the dashboard (D-509): its title, then position, name, bar and value, lined up."""

    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, valign=Gtk.Align.START)
    box.append(_label(title, css_classes=("sd-t2",)))

    if not lines:
        box.append(_label(empty_text or _("Nothing in the last 30 days."), css_classes=("sd-t2",), wrap=True))
        return box

    grid = Gtk.Grid(column_spacing=12, row_spacing=8)

    for row_num, (position, name, fraction, value) in enumerate(lines):
        column = 0

        if position is not None:
            grid.attach(_label(position, css_classes=("sd-t2",)), column, row_num, 1, 1)

        column += 1
        name_label = _label(name)
        name_label.set_max_width_chars(14)

        if application is not None:
            add_person_menu(name_label, application, lambda name=name: name)

        grid.attach(name_label, column, row_num, 1, 1)
        level = _bar(fraction)
        level.set_size_request(48, -1)
        grid.attach(level, column + 1, row_num, 1, 1)
        grid.attach(_label(value, xalign=1, css_classes=("sd-t2",), ellipsize=False), column + 2, row_num, 1, 1)

    box.append(grid)
    return box
