# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The page of results of the search fields of Settings and Help."""

from gi.repository import GLib
from gi.repository import Graphene
from gi.repository import Gtk

from pynicotine import sdfind
from pynicotine.gtkgui.sdlayout import EDGE
from pynicotine.gtkgui.sdlayout import GAP
from pynicotine.gtkgui.widgets.sdclamp import PageColumn
from pynicotine.gtkgui.widgets.sdclamp import card_text
from pynicotine.gtkgui.widgets.sdstate import StateView
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import remove_css_class

SETTLE_FRAMES = 4


class FindEntry:
    """Something that can be found: "section" is the title of the page it's in."""

    def __init__(self, section, title, text="", keywords="", icon_name=None, callback=None):

        self.section = section
        self.title = title
        self.text = text
        self.keywords = keywords
        self.icon_name = icon_name
        self.callback = callback
        self.card = None


def _get_markup(text, typed):

    markup = []
    end = 0

    for mark_start, mark_end in sdfind.get_marks(text, typed):
        markup.append(GLib.markup_escape_text(text[end:mark_start]))
        markup.append(f"<b>{GLib.markup_escape_text(text[mark_start:mark_end])}</b>")
        end = mark_end

    markup.append(GLib.markup_escape_text(text[end:]))
    return "".join(markup)


class FindPage:
    """The results under the name of their page, each one in the card it has there (SettingsCard, with ›).

    The cards are made the first time they are shown and used again: typing a letter only takes out the ones that no
    longer match, puts in the new ones and marks what you typed."""

    def __init__(self, width, get_title, get_count, get_empty, always_text=False):

        self.get_title = get_title
        self.get_count = get_count
        self.get_empty = get_empty
        self.always_text = always_text
        self.index = None
        self.first_entry = None
        self.headings = {}
        self.shown = []

        # The same margins as the pages of Settings, so everything starts at the same place
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_start=24, margin_end=EDGE,
                           margin_top=GAP, margin_bottom=GAP)
        self.title = Gtk.Label(xalign=0, wrap=True)
        add_css_class(self.title, "sd-settings-title")
        self.count = Gtk.Label(xalign=0, margin_bottom=12)
        add_css_class(self.count, "sd-t2")
        self.box.append(self.title)
        self.box.append(self.count)

        self.state = StateView("sd-search-symbolic", is_large=True)
        self.results = Gtk.ScrolledWindow(child=PageColumn(self.box, width), hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.widget = Gtk.Stack(hhomogeneous=False)
        self.widget.add_named(self.results, "results")
        self.widget.add_named(self.state.widget, "empty")

    def set_entries(self, entries):

        self._show_widgets([])
        self.headings.clear()
        self.index = sdfind.FindIndex(entries, self.always_text)

    def find(self, query):

        found = self.index.find(query)
        self.first_entry = None

        if not found:
            title, text = self.get_empty(query)
            self.state.show_empty(title, text)
            self.widget.set_visible_child_name("empty")
            return

        typed = sdfind.get_words(query)
        sections = {}  # The page with the best match goes first

        for _rank, entry in found:
            sections.setdefault(entry.section, []).append(entry)

        widgets = []

        for section, entries in sections.items():
            if section not in self.headings:
                self.headings[section] = heading = Gtk.Label(label=section, xalign=0, margin_top=20, margin_bottom=4)
                add_css_class(heading, "sd-group-title")

            widgets.append(self.headings[section])

            for entry in entries:
                if entry.card is None:
                    self._create_card(entry)

                self._update_card(entry, typed)
                widgets.append(entry.card)

        self.first_entry = next(iter(sections.values()))[0]
        self.title.set_label(self.get_title(query))
        self.count.set_label(self.get_count(len(found)))
        self._show_widgets(widgets)
        self.results.get_vadjustment().set_value(0)
        self.widget.set_visible_child_name("results")

    def open_first(self):

        if self.first_entry is not None:
            self.first_entry.callback()

    def focus_first(self):
        return self.first_entry is not None and self.first_entry.card.get_first_child().grab_focus()

    def _show_widgets(self, widgets):

        if widgets == self.shown:
            return

        kept = set(widgets)

        for widget in self.shown:
            if widget not in kept:
                self.box.remove(widget)

        previous = self.count

        for widget in widgets:
            if widget.get_parent() is None:
                self.box.insert_child_after(widget, previous)

            elif widget.get_prev_sibling() != previous:
                self.box.reorder_child_after(widget, previous)

            previous = widget

        self.shown = widgets

    def _create_card(self, entry):

        box = Gtk.Box(spacing=16, margin_start=16, margin_end=16, margin_top=8, margin_bottom=8)

        if entry.icon_name:
            icon = Gtk.Image(icon_name=entry.icon_name, valign=Gtk.Align.CENTER)
            add_css_class(icon, "sd-settings-row-icon")
            box.append(icon)

        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True, valign=Gtk.Align.CENTER)
        title = Gtk.Label(xalign=0, wrap=True)
        add_css_class(title, "sd-settings-row-title")
        texts.append(card_text(title))
        text = Gtk.Label(xalign=0, wrap=True, max_width_chars=70)
        add_css_class(text, "sd-t2")
        add_css_class(text, "sd-small")

        if entry.text:
            texts.append(card_text(text))

        box.append(texts)

        chevron = Gtk.Image(icon_name="sd-chevron-right-symbolic", valign=Gtk.Align.CENTER)
        add_css_class(chevron, "sd-t2")
        box.append(chevron)

        button = Gtk.Button(child=box)
        add_css_class(button, "sd-settings-link")
        button.connect("clicked", lambda *_args: entry.callback())

        entry.card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(entry.card, "sd-card")
        add_css_class(entry.card, "sd-settings-card")
        entry.card.append(button)
        entry.card.sd_labels = (title, text)

    @staticmethod
    def _update_card(entry, typed):

        title, text = entry.card.sd_labels
        title.set_markup(_get_markup(entry.title, typed))

        if entry.text:
            text.set_markup(_get_markup(sdfind.get_snippet(entry.text, typed), typed))


def connect_field(entry, page):
    """Enter opens the first result and ↓ goes down to the results, as in the Start menu."""

    from gi.repository import Gdk  # pylint: disable=import-outside-toplevel

    def on_key_pressed(_controller, keyval, _keycode, _state):
        return keyval == Gdk.KEY_Down and page.widget.get_mapped() and page.focus_first()

    controller = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
    controller.connect("key-pressed", on_key_pressed)
    entry.add_controller(controller)
    entry.connect("activate", lambda *_args: page.open_first() if page.widget.get_mapped() else None)


def show_found(scrolled, widget, scroll_to=None):
    """Scrolls down to what was found, if it isn't on screen from the top, and lights it up for a moment."""

    target = scroll_to or widget
    num_frames = 0

    def on_frame(*_args):

        nonlocal num_frames
        adjustment = scrolled.get_vadjustment()
        # Its place in the whole page, however far down it is now
        success, point = target.compute_point(scrolled.get_child().get_child(), Graphene.Point())

        if not success or not target.get_height() or not adjustment.get_page_size():
            return GLib.SOURCE_CONTINUE  # The page has no place on screen yet, however long the computer takes

        is_below = point.y + target.get_height() > adjustment.get_page_size()
        adjustment.set_value(max(0, point.y - EDGE) if is_below else 0)
        num_frames += 1

        if num_frames == 1:
            if getattr(widget, "sd_found_timer_id", 0):
                # Lit up a moment ago for another result: its end would put this light out too
                GLib.source_remove(widget.sd_found_timer_id)

            add_css_class(widget, "sd-found")
            widget.sd_found_timer_id = GLib.timeout_add(2000, remove)

        # Once more in the next frames: the focus that leaves the results goes to the first control of the page, and
        # takes the page up with it
        if num_frames < SETTLE_FRAMES:
            return GLib.SOURCE_CONTINUE

        scrolled.disconnect(unmap_id)
        return GLib.SOURCE_REMOVE

    def on_unmap(*_args):
        # You left before it was there: the next time, the page isn't moved
        scrolled.remove_tick_callback(tick_id)
        scrolled.disconnect(unmap_id)

    def remove():
        widget.sd_found_timer_id = 0
        remove_css_class(widget, "sd-found")
        return GLib.SOURCE_REMOVE

    tick_id = scrolled.add_tick_callback(on_frame)
    unmap_id = scrolled.connect("unmap", on_unmap)
