# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""One country picker for Search (a filter of the results) and Discover (a filter of the people).

A button that says what it filters ("Any country", "Spain", "Spain, France", "4 countries"), and a flyout with a
field to find a country and the list: flag and name in the language of the program, never the code. Several
countries at once; the ones that are in the list now (with how many) come first. The country comes from the IP
address, as Soulseek gives it: a VPN fools it, and some people have none yet."""

from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.core import core
from pynicotine.gtkgui.widgets.theme import FIELD_LIST_GAP
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_flag_icon_name
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.gtkgui.widgets.theme import set_flyout_gap
from pynicotine.utils import humanize


def get_country_name(code):
    countries = core.network_filter.COUNTRIES if core.network_filter is not None else {}
    return countries.get(code.upper(), code.upper())


def get_summary(codes, any_text=None):
    """What the button says."""

    codes = list(codes)

    if not codes:
        return any_text or _("Any country")

    if len(codes) <= 2:
        return ", ".join(get_country_name(code) for code in codes)

    return ngettext("%s country", "%s countries", len(codes)) % humanize(len(codes))


class CountryPicker:
    """get_counts() → {code: how many} of the countries in the list now; on_changed(codes) when you pick."""

    LIST_WIDTH = 240  # Room for the names, however short what the button says is
    MAX_HEIGHT = 268  # Seven rows and a half: the cut one says there's more below
    HAS_FLAGS = True

    def __init__(self, on_changed, get_counts=None, any_text=None):

        self.on_changed = on_changed
        self.get_counts = get_counts or dict
        self.any_text = any_text  # Under a label that already says "Country"
        self.codes = []
        self._updating = False

        content = Gtk.Box(spacing=8)
        self.flag = Gtk.Image(icon_name="sd-globe-symbolic")
        content.append(self.flag)
        self.label = Gtk.Label(label=get_summary((), any_text), ellipsize=Pango.EllipsizeMode.END,
                               max_width_chars=13 if any_text else 22, xalign=0, hexpand=True)
        content.append(self.label)
        content.append(Gtk.Image(icon_name="sd-chevron-down-symbolic", css_classes=["sd-field-arrow"]))

        self.button = Gtk.MenuButton(child=content, valign=Gtk.Align.CENTER, tooltip_text=_("Filter by country"))
        add_css_class(self.button, "sd-country-picker")
        add_css_class(self.button, "sd-chevron-menu")

        self.popover = Gtk.Popover(has_arrow=False)
        set_flyout_gap(self.popover, FIELD_LIST_GAP)
        add_css_class(self.popover, "sd-wishes-flyout")
        add_css_class(self.popover, "sd-country-flyout")
        self.button.set_popover(self.popover)
        self.popover.connect("show", self._on_show)

        box = self.content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4,
                                     width_request=self.LIST_WIDTH)
        self.entry = Gtk.SearchEntry(placeholder_text=_("Find a country"), hexpand=True, margin_start=8,
                                     margin_end=8, margin_top=8)
        self.entry.set_width_chars(1)
        self.entry.set_max_width_chars(1)
        self.entry.connect("search-changed", self._on_search_changed)
        box.append(self.entry)
        self.clear_button = Gtk.Button(label=_("Clear"), halign=Gtk.Align.START, margin_start=10,
                                       margin_top=4)
        add_css_class(self.clear_button, "flat")
        add_css_class(self.clear_button, "sd-link")
        self.clear_button.connect("clicked", self._on_clear)
        box.append(self.clear_button)

        self.list_box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, activate_on_single_click=True,
                                    margin_start=4, margin_end=4)
        add_css_class(self.list_box, "sd-wish-ideas")
        self.list_box.set_filter_func(self._filter_row)
        self.list_box.set_header_func(self._set_header)
        self.list_box.connect("row-activated", self._on_row_activated)
        # Otherwise the field would be left alone, as if there were no list
        nothing_label = Gtk.Label(label=_("No results"), xalign=0, margin_start=8, margin_top=12, margin_bottom=12)
        add_css_class(nothing_label, "sd-t2")
        self.list_box.set_placeholder(nothing_label)
        self.scrolled = Gtk.ScrolledWindow(child=self.list_box, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                           propagate_natural_height=True,
                                           max_content_height=round(self.MAX_HEIGHT * get_ui_scale()))
        box.append(self.scrolled)
        self.popover.set_child(box)

    @property
    def widget(self):
        return self.button

    def set_codes(self, codes):
        """From outside (a quick filter, "Clear all"): no on_changed."""

        self.codes = [code.upper() for code in codes if len(code) == 2 and code.isalpha()]
        self._update_button()

    def _update_button(self):

        self.label.set_label(get_summary(self.codes, self.any_text))
        self.flag.set_from_icon_name(get_flag_icon_name(self.codes[0]) if len(self.codes) == 1
                                     else "sd-globe-symbolic")

        if self.codes:
            add_css_class(self.button, "sd-on")
        else:
            remove_css_class(self.button, "sd-on")

    def _on_show(self, *_args):

        counts = {code.upper(): count for code, count in self.get_counts().items() if code}
        countries = core.network_filter.COUNTRIES if core.network_filter is not None else {}

        while (row := self.list_box.get_row_at_index(0)) is not None:
            self.list_box.remove(row)

        # The chosen ones and those in the list now first (most first), then every country by its name
        present = sorted(set(counts) | set(self.codes), key=lambda code: (-counts.get(code, 0), get_country_name(code)))
        others = sorted((code for code in countries if code not in present and code not in {"A1", "A2", "O1"}),
                        key=get_country_name)

        for code in present + others:
            self.list_box.append(self._create_row(code, counts.get(code), is_present=code in present))

        self.clear_button.set_visible(bool(self.codes))
        self.entry.set_text("")
        self.entry.grab_focus()

    def _on_search_changed(self, *_args):
        self.list_box.invalidate_filter()

    def _create_row(self, code, count, is_present, name=None):

        row = Gtk.ListBoxRow()
        row.sd_code = code
        row.sd_present = is_present
        row.sd_name = name or get_country_name(code)
        line = Gtk.Box(spacing=8)
        add_css_class(line, "sd-country-row")  # 32 px, as the rows of the drop-down lists

        if self.HAS_FLAGS:
            line.append(Gtk.Image(icon_name=get_flag_icon_name(code), valign=Gtk.Align.CENTER))

        name_label = Gtk.Label(label=row.sd_name, xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END,
                               has_tooltip=True)
        name_label.connect("query-tooltip", self._on_name_tooltip)
        line.append(name_label)

        # How many, or the mark of a chosen one in its place: no empty column at the end
        row.sd_count = Gtk.Label(label=humanize(count) if count else "")
        add_css_class(row.sd_count, "sd-t2")
        line.append(row.sd_count)
        row.sd_check = Gtk.Image(icon_name="sd-checkmark-symbolic")
        add_css_class(row.sd_check, "accent")
        line.append(row.sd_check)
        self._update_row(row)
        row.set_child(line)
        return row

    def _update_row(self, row):

        is_chosen = row.sd_code in self.codes
        row.sd_check.set_visible(is_chosen)
        row.sd_count.set_visible(not is_chosen and bool(row.sd_count.get_label()))

    @staticmethod
    def _on_name_tooltip(label, _x, _y, _is_keyboard, tooltip):
        """The whole name, only when it doesn't fit."""

        if not label.get_layout().is_ellipsized():
            return False

        tooltip.set_text(label.get_label())
        return True

    def _filter_row(self, row):

        text = self.entry.get_text().strip().lower()
        return not text or text in row.sd_name.lower() or text == row.sd_code.lower()

    def _set_header(self, row, before):

        if before is not None and before.sd_present == row.sd_present:
            row.set_header(None)
            return

        if row.sd_present and before is None:
            text = _("In this list")
        elif not row.sd_present:
            text = _("Every country")
        else:
            row.set_header(None)
            return

        row.set_header(self._create_header(text))

    @staticmethod
    def _create_header(text, margin_top=8):

        header = Gtk.Label(label=text, xalign=0, margin_start=8, margin_top=margin_top, margin_bottom=4,
                           ellipsize=Pango.EllipsizeMode.END)
        add_css_class(header, "sd-caption")
        add_css_class(header, "sd-t2")
        return header

    def _on_row_activated(self, _list_box, row):

        if row.sd_code in self.codes:
            self.codes.remove(row.sd_code)
        else:
            self.codes.append(row.sd_code)

        self._update_row(row)
        self.clear_button.set_visible(bool(self.codes))
        self._update_button()
        self.on_changed(list(self.codes))

    def _on_clear(self, *_args):

        self.codes = []

        for index in range(10000):
            row = self.list_box.get_row_at_index(index)

            if row is None:
                break

            self._update_row(row)

        self.clear_button.set_visible(False)
        self._update_button()
        self.on_changed([])
