# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The records of someone in Following and Users like you: groups you can fold and a row per record. Some people share
300,000 of them, so only the rows on screen exist and each one is used again for another record as you scroll. What a
row shows (its entry) isn't worked out either until it comes into sight: meanwhile there's only the record, the list of
its copies."""

from gi.repository import Gio
from gi.repository import GLib
from gi.repository import GObject
from gi.repository import Graphene
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.core import core
from pynicotine.gtkgui import sdlayout
from pynicotine.gtkgui.widgets.popupmenu import add_context_click
from pynicotine.gtkgui.widgets.sdclamp import ShrinkableWidth
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.sdpagestack import PageStack
from pynicotine.gtkgui.widgets.sdrelease import release_page
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.utils import human_size
from pynicotine.utils import humanize

NAME_WIDTH = 420      # px at 100 %: the column of the names
NAME_MIN_WIDTH = 140  # how narrow it can get in a small window (160 squeezes Social's list at 1366 px)
MANY_ROWS = 200


class RecordEntry(GObject.Object):
    """What a row of the list shows. key: what it's about; signature: everything its row says, to leave alone the rows
    that would be the same."""

    __gtype_name__ = "DigsikahRecordEntry"

    def __init__(self, key, signature):
        super().__init__()
        self.key = key
        self.signature = signature


class WidgetEntry(RecordEntry):
    """A row with a widget of its own: the title of a group, a record with several versions or a message."""

    __gtype_name__ = "DigsikahWidgetEntry"

    def __init__(self, key, signature, create_widget):
        super().__init__(key, signature)
        self.create_widget = create_widget


class FolderEntry(RecordEntry):
    """A record. title: its name; name: the one its row shows, when it's another; indent: px at its start, for a version
    of the record over it; place: where the folder is, for names that repeat; line: a grey line under the name;
    is_asked: you've just clicked Download."""

    __gtype_name__ = "DigsikahFolderEntry"

    def __init__(self, username, item, title, indent=0, place=None, line=None, can_download=True):

        super().__init__(item["folder"], (
            username, item["folder"], title, indent, place, line, can_download, item["locked"], item.get("quality"),
            item.get("num_files"), item.get("is_lossless"), len(item["files"])))
        self.username = username
        self.item = item
        self.title = title
        self.indent = indent
        self.place = place
        self.line = line
        self.can_download = can_download
        self.is_asked = False


def get_owned_text(num_owned, num_songs):
    return ngettext("You have %(num)s of %(total)s song", "You have %(num)s of %(total)s songs", num_songs) % {
        "num": humanize(num_owned), "total": humanize(num_songs)}


def _get_key(entry):
    """The key of an entry, or the one a record will have."""

    if not isinstance(entry, list):
        return entry.key

    return entry[0]["folder"] if len(entry) == 1 else ("copies", entry[0]["copies_key"])


def _is_folder(entry):
    return len(entry) == 1 if isinstance(entry, list) else isinstance(entry, FolderEntry)


class RecordModel(GObject.Object, Gio.ListModel):
    """entries: [RecordEntry or a record]. create_entry(record): its entry."""

    __gtype_name__ = "DigsikahRecordModel"

    def __init__(self, create_entry):

        super().__init__()
        self.create_entry = create_entry
        self.entries = []

    def do_get_item_type(self):  # pylint: disable=arguments-differ
        return RecordEntry.__gtype__  # pylint: disable=no-member

    def do_get_n_items(self):    # pylint: disable=arguments-differ
        return len(self.entries)

    def do_get_item(self, position):  # pylint: disable=arguments-differ

        if position >= len(self.entries):
            return None

        entry = self.entries[position]

        if isinstance(entry, list):
            entry = self.entries[position] = self.create_entry(entry)

        return entry

    def splice(self, entries, position, num_removed, num_added, keep_place=True):
        """keep_place: GTK looks among the new rows for the ones that were in sight, to stay there. Each one is made to
        be compared, which takes seconds with hundreds of thousands."""

        if not keep_place and num_removed and num_added > MANY_ROWS:
            # Nothing stays below either: the list would go down with it
            num_rows = len(self.entries)
            self.entries = entries[:position]
            self.items_changed(position, num_rows - position, 0)
            num_removed = 0
            num_added = len(entries) - position

        self.entries = entries
        self.items_changed(position, num_removed, num_added)


def create_lock_mark():
    """The lock after the name of what you have to ask for."""

    lock = Gtk.Image(icon_name="sd-lock-symbolic", valign=Gtk.Align.CENTER)
    add_css_class(lock, "sd-cell-end-icon")
    lock.update_property([Gtk.AccessibleProperty.LABEL], [_("Locked")])
    return lock


class FolderRow(Gtk.Box):
    """Icon, name, quality, size and the button that downloads it. In a narrow list, the quality and the size go under
    the name."""

    __gtype_name__ = "DigsikahFolderRow"

    def __init__(self, record_list):

        super().__init__(spacing=12, margin_end=12, margin_top=6, margin_bottom=6)
        self.record_list = record_list
        self.entry = None
        self.icon = Gtk.Image(icon_name="sd-folder-symbolic", valign=Gtk.Align.START, margin_top=2)
        self.append(self.icon)

        # The name column takes the room left in the row, so the format, the size and the button stay next to the name.
        # It's the same width in every row, so they stay lined up; a longer name is cut with an ellipsis (all of it
        # under the pointer). max_width_chars=1 keeps the labels' natural width small
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=False, valign=Gtk.Align.CENTER)
        # Not the path under the pointer: that's in Folders
        self.title = sdlayout.full_text_when_cut(Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END))
        add_css_class(self.title, "sd-folder-name")
        # The lock goes after the name, as in Search and in their folders
        name = Gtk.Box(spacing=6)
        name.append(self.title)
        self.lock = create_lock_mark()
        name.append(self.lock)
        texts.append(name)

        # Where it is, in grey: "Music › 2023", cut at the start if it's long, as File Explorer's paths
        self.place = self._create_grey_label(texts, max_width_chars=1)
        self.place.set_ellipsize(Pango.EllipsizeMode.START)
        self.line = self._create_grey_label(texts, max_width_chars=1)

        # "2 h ago · FLAC 16 bits · 44.1 kHz · 226 MB"
        self.facts = Gtk.Box()
        self.fact_labels = []

        for index in range(3):
            separator = Gtk.Label(label=" · ")
            add_css_class(separator, "sd-t2")
            label = sdlayout.full_text_when_cut(Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END))
            self.fact_labels.append((separator if index else None, label))

            if index:
                self.facts.append(separator)

            self.facts.append(label)

        texts.append(self.facts)

        # It can shrink in a narrow window (at 1366 px the window grew wider than the screen)
        name_column = ShrinkableWidth(texts, NAME_WIDTH, NAME_MIN_WIDTH)
        name_column.set_hexpand(True)
        self.append(name_column)

        self.quality = sdlayout.full_text_when_cut(Gtk.Label(
            xalign=0, width_chars=22, max_width_chars=22, ellipsize=Pango.EllipsizeMode.END))
        self.append(self.quality)
        self.size = Gtk.Label(xalign=1, width_chars=10, max_width_chars=10)
        add_css_class(self.size, "sd-t2")
        self.append(self.size)

        # Download or Request access show when the pointer or the focus is on the row (CSS: sd-discover-folders): what
        # says it's locked is the lock, and the one you pick has its button over its songs
        content = Gtk.Box(spacing=6, halign=Gtk.Align.CENTER)
        self.button_icon = Gtk.Image()
        self.button_label = Gtk.Label()
        content.append(self.button_icon)
        content.append(self.button_label)
        self.button = Gtk.Button(child=content, valign=Gtk.Align.CENTER)
        add_css_class(self.button, "sd-row-button")
        self.button.connect("clicked", self._on_download)
        self.button.set_has_tooltip(True)
        self.button.connect("query-tooltip", self._on_download_tooltip)
        # As wide as the widest of the list, so the format and the size are in line in rows with and without a lock
        record_list.button_widths.add_widget(self.button)
        self.append(self.button)

        click = Gtk.GestureClick()
        click.connect("released", self._on_released)
        self.add_controller(click)

    @staticmethod
    def _create_grey_label(parent, **kwargs):

        label = sdlayout.full_text_when_cut(Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, **kwargs))
        add_css_class(label, "sd-t2")
        parent.append(label)
        return label

    def _on_released(self, *_args):

        if self.entry is not None:
            self.record_list.page.on_record_clicked(self.entry)

    def sd_popup_menu(self, pos_x, pos_y):
        """The right-click menu, also with the keyboard (popup_focused_menu)."""

        if self.entry is None:
            return False

        self.record_list.select(self.entry)
        return self.record_list.page.on_record_menu(self, self.entry, pos_x, pos_y)

    def _on_download(self, button):

        self.entry.is_asked = True
        self.record_list.page.on_download_folder(button, self.entry.username, self.entry.item)

    def _on_download_tooltip(self, _button, _pos_x, _pos_y, _keyboard_mode, tooltip):
        """That it only asks for what you don't have. Looked up here: too much for every row you scroll past."""

        item = self.entry.item
        missing = core.ownedfiles.get_missing_files(item) if core.ownedfiles is not None else None

        if not missing or item["locked"]:
            return False

        songs = item["audio_files"]
        tooltip.set_text(" · ".join(
            ([get_owned_text(len(songs) - len(missing), len(songs))] if songs else [])
            + [_("Download what's missing")]))
        return True

    def show_entry(self, entry):

        self.entry = entry
        item = entry.item
        is_narrow = self.record_list.is_narrow
        # 4 px of the row's pill and 12 inside it, the 16 of the header
        self.set_margin_start(12 + entry.indent)
        self.lock.set_visible(item["locked"])

        if item.get("disc") and entry.title.endswith(f" · {item['disc']}"):
            # Which disc it is ("CD1", "12 Vinyl 01") matters less than the record
            name, disc = (GLib.markup_escape_text(text) for text in (entry.title[:-len(item["disc"])], item["disc"]))
            self.title.set_markup(f'{name}<span weight="normal" alpha="70%">{disc}</span>')
        else:
            self.title.set_text(entry.title)

        # "2 h ago" starts it in some languages with a small letter
        line = entry.line[0].upper() + entry.line[1:] if entry.line else ""
        quality = self.record_list.page.get_quality_text(item)
        total_size = sum(file_data.size for file_data in item["files"])
        size = human_size(total_size) if total_size else ""

        self.place.set_text(entry.place or "")
        self.place.set_visible(bool(entry.place))
        self.line.set_text(line)
        self.line.set_visible(bool(line) and not is_narrow)
        # Over a second line, the name starts at the top of the row; alone, it's in the middle
        self.icon.set_margin_top(0 if is_narrow or line or entry.place else 2)
        self._show_facts(((line, False), (quality, item.get("is_lossless")), (size, False)), is_narrow)
        self.quality.set_text(quality)
        self._mark(self.quality, item.get("is_lossless"))
        self.size.set_text(size)

        for label in (self.quality, self.size):
            label.set_visible(not is_narrow)

        self._show_button(entry, is_narrow)

    def _show_facts(self, facts, is_narrow):

        is_first = True

        for (separator, label), (text, is_marked) in zip(self.fact_labels, facts):
            label.set_text(text)
            label.set_visible(bool(text))
            self._mark(label, is_marked)

            if separator is not None:
                separator.set_visible(bool(text) and not is_first)

            is_first = is_first and not text

        self.facts.set_visible(is_narrow)

    @staticmethod
    def _mark(label, is_marked):
        """Lossless in the colour of the text and the rest in grey, to tell them apart while you scroll."""
        (remove_css_class if is_marked else add_css_class)(label, "sd-t2")

    def _show_button(self, entry, is_narrow):

        is_request = entry.item["locked"] and entry.can_download
        text = _("Request access") if is_request else _("Download")
        self.button_icon.set_from_icon_name("sd-lock-symbolic" if is_request else "sd-arrow-download-symbolic")
        self.button_label.set_text(text)
        self.button.update_property([Gtk.AccessibleProperty.LABEL], [f"{text}: {entry.title}"])
        (add_css_class if is_request else remove_css_class)(self.button, "sd-row-request")
        (remove_css_class if is_request else add_css_class)(self.button, "sd-row-download")

        # With nothing to download it only keeps its place, so the format and the size stay in line with the other rows
        self.button.set_visible(entry.can_download or not is_narrow)
        self.button.set_opacity(1 if entry.can_download else 0)
        self.button.set_can_target(entry.can_download)
        self.button.set_focusable(entry.can_download)
        self.show_asked()

    def show_asked(self):
        self.button.set_sensitive(self.entry.can_download and not self.entry.is_asked)


class RecordList:
    """page has on_record_selected(entry), on_record_clicked(entry), on_record_activated(entry), on_download_folder
    (button, username, item), on_record_menu(row, entry, pos_x, pos_y), get_quality_text(item) and
    create_record_entry(record). state: the StateView that shows with no rows."""

    def __init__(self, page, state):

        self.page = page
        self.username = None  # whose records they are
        self.is_narrow = False
        self.button_widths = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)
        self._bound = {}  # list item: its row or widget
        self._changing = False

        self.model = RecordModel(page.create_record_entry)
        self.selection = Gtk.SingleSelection(model=self.model, autoselect=False, can_unselect=False)
        self.selection.connect("notify::selected-item", self._on_selected)
        factory = Gtk.SignalListItemFactory()
        factory.connect("bind", self._on_bind)
        factory.connect("unbind", self._on_unbind)
        factory.connect("teardown", self._on_teardown)
        self.view = Gtk.ListView(model=self.selection, factory=factory)
        self.view.connect("activate", self._on_activate)
        add_css_class(self.view, "sd-discover-folders")
        add_css_class(self.view, "sd-discover-records")
        set_name(self.view, _("Albums"))
        # On the list and not on each row, so that the space around them answers too. The keyboard asks the row
        add_context_click(self.view, self._on_context_click)
        self.view.sd_popup_menu = None

        # The rows don't set the card's minimum width: they take two lines when it's narrow
        self.scrolled = Gtk.ScrolledWindow(child=self.view, vexpand=True, hscrollbar_policy=Gtk.PolicyType.EXTERNAL)
        self.widget = PageStack(vexpand=True, hhomogeneous=False, vhomogeneous=False, margin_top=8)
        self.widget.add_named(self.scrolled, "list")
        self.widget.add_named(Gtk.ScrolledWindow(child=state.widget, vexpand=True,
                                                 hscrollbar_policy=Gtk.PolicyType.EXTERNAL), "state")
        self.widget.set_visible_child_name("state")

    # Rows #

    def _on_bind(self, _factory, list_item):

        entry = list_item.get_item()
        is_folder = isinstance(entry, FolderEntry)

        for set_function in (list_item.set_selectable, list_item.set_activatable, list_item.set_focusable):
            set_function(is_folder)

        if not is_folder:
            widget = entry.create_widget()
        else:
            widget = getattr(list_item, "sd_folder_row", None)

            if widget is None:
                widget = list_item.sd_folder_row = FolderRow(self)

            widget.show_entry(entry)

        if list_item.get_child() is not widget:
            list_item.set_child(widget)

        self._bound[list_item] = widget

    def _on_unbind(self, _factory, list_item):

        widget = self._bound.pop(list_item, None)

        if not isinstance(widget, FolderRow):
            list_item.set_child(None)

    def _on_teardown(self, _factory, list_item):
        """The clicks of a row know the row, so it would never be freed on its own."""

        row = getattr(list_item, "sd_folder_row", None)

        if row is not None:
            list_item.sd_folder_row = None
            list_item.set_child(None)
            self.button_widths.remove_widget(row.button)
            release_page(row)

    def set_narrow(self, is_narrow):

        self.is_narrow = is_narrow

        for widget in self._bound.values():
            if isinstance(widget, FolderRow):
                widget.show_entry(widget.entry)

    @property
    def entries(self):
        return self.model.entries

    def allow_asking(self):
        """A click turns the button off until the next refresh, as what you asked for may not have come."""

        for entry in self.entries:
            if isinstance(entry, FolderEntry):
                entry.is_asked = False

        for widget in self._bound.values():
            if isinstance(widget, FolderRow):
                widget.show_asked()

    # Entries #

    def _says_the_same(self, old, new):
        """Whether the row of old can stay for new. Each one is an entry or a record, that has never been in sight."""

        if old is new:
            return True

        if isinstance(old, list) and isinstance(new, list):
            return len(old) == len(new) and old[0]["folder"] == new[0]["folder"]

        if _get_key(old) != _get_key(new):
            return False

        old, new = (self.page.create_record_entry(entry) if isinstance(entry, list) else entry for entry in (old, new))
        return old.signature == new.signature

    @staticmethod
    def _keep(old, new):
        """The same words, and maybe a newer list of theirs."""

        if isinstance(old, list):
            return new

        if isinstance(old, FolderEntry):
            old.item = new[0] if isinstance(new, list) else new.item

        return old

    def show(self, entries, selected_folder=None, username=None):
        """The rows that say the same stay, and so does where you were. entries: with a RecordEntry for each row or, for
        a record that isn't unfolded nor has anything else to say, the list of its copies. selected_folder: the one to
        choose. username: whose they are."""

        old = self.entries
        start = 0
        end = 0
        shortest = min(len(old), len(entries)) if username == self.username else 0
        self.username = username

        while start < shortest and self._says_the_same(old[start], entries[start]):
            start += 1

        while end < shortest - start and self._says_the_same(old[-1 - end], entries[-1 - end]):
            end += 1

        self._changing = True
        num_new = len(entries) - start - end
        entries = list(entries)

        for index in (*range(start), *range(-end, 0)):
            entries[index] = self._keep(old[index], entries[index])

        # From the top there's no place to keep, unless the keyboard is in one of the rows
        keep_place = self.scrolled.get_vadjustment().get_value() > 0 or self.view.get_focus_child() is not None

        if not keep_place and start <= self.selection.get_selected() < len(old) - end:
            # GTK would look for it among the new rows too
            self.selection.set_selected(Gtk.INVALID_LIST_POSITION)

        self.model.splice(entries, start, len(old) - start - end, num_new, keep_place)
        position = next((index for index, entry in enumerate(entries)
                         if _is_folder(entry) and _get_key(entry) == selected_folder), Gtk.INVALID_LIST_POSITION)
        self.selection.set_selected(position)
        self._changing = False
        self.widget.set_visible_child_name("list" if self.entries else "state")

    def get_folders(self):
        return [self.model.do_get_item(index) for index, entry in enumerate(self.entries) if _is_folder(entry)]

    def get_selected(self):
        return self.selection.get_selected_item()

    def get_row(self, key):
        """The widget of a row on screen."""
        return next((widget for list_item, widget in self._bound.items() if list_item.get_item().key == key), None)

    def scroll_to(self, key):
        """To a row, with the title of its group if it's the first one."""

        for position, entry in enumerate(self.entries):
            if _get_key(entry) == key:
                if position and not _is_folder(self.entries[position - 1]):
                    position -= 1

                self.view.scroll_to(position, Gtk.ListScrollFlags.NONE, None)
                return

    def scroll_to_top(self):
        self.scrolled.get_vadjustment().set_value(0)

    def _on_selected(self, *_args):

        entry = self.get_selected()

        if not self._changing and entry is not None:
            self.page.on_record_selected(entry)

    def select(self, entry):

        for list_item in self._bound:
            if list_item.get_item() is entry:
                self.selection.set_selected(list_item.get_position())
                return

    def show_asked(self, entry):
        """You asked for it from its menu: its button goes off, as if you had clicked it."""

        entry.is_asked = True
        row = self.get_row(entry.key)

        if isinstance(row, FolderRow):
            row.show_asked()

    def _on_context_click(self, pos_x, pos_y):

        widget = self.view.pick(pos_x, pos_y, Gtk.PickFlags.DEFAULT)

        if widget is None or widget is self.view:
            return False

        while widget.get_parent() is not None and widget.get_parent() is not self.view:
            if isinstance(widget, FolderRow):
                break

            widget = widget.get_parent()

        row = widget if isinstance(widget, FolderRow) else widget.get_first_child()

        if not isinstance(row, FolderRow):
            return False

        success, point = self.view.compute_point(row, Graphene.Point().init(pos_x, pos_y))
        return row.sd_popup_menu(*((point.x, point.y) if success else (None, None)))

    def _on_activate(self, _view, position):

        entry = self.model.get_item(position)

        if isinstance(entry, FolderEntry):
            self.page.on_record_activated(entry)
