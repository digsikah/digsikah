# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""One country picker for Search (a filter of the results) and Discover (a chip over the people).

A button that says what it filters ("Any country", "Spain", "Spain, France", "4 countries"), and a flyout with a
field to find a country and the list: flag and name in the language of the program, never the code. Several
countries at once; the ones that are in the list now (with how many) come first. The country comes from the IP
address, as Soulseek gives it: a VPN fools it, and some people have none yet."""

from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.core import core
from pynicotine.gtkgui.widgets.theme import FIELD_LIST_GAP
from pynicotine.gtkgui.widgets.theme import FLYOUT_GAP
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_flag_icon_name
from pynicotine.gtkgui.widgets.theme import remove_css_class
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

    WIDTH = 320
    MAX_HEIGHT = 360

    def __init__(self, on_changed, get_counts=None, chip=False, any_text=None):

        self.on_changed = on_changed
        self.get_counts = get_counts or dict
        self.any_text = any_text  # Under a label that already says "Country"
        self.codes = []
        self._updating = False

        content = Gtk.Box(spacing=8)
        self.flag = Gtk.Image(icon_name="sd-globe-symbolic")
        content.append(self.flag)
        self.label = Gtk.Label(label=get_summary((), any_text), ellipsize=Pango.EllipsizeMode.END,
                               max_width_chars=8 if any_text else 22, xalign=0, hexpand=not chip)
        content.append(self.label)
        content.append(Gtk.Image(icon_name="sd-chevron-down-symbolic"))

        self.button = Gtk.MenuButton(child=content, valign=Gtk.Align.CENTER, tooltip_text=_("Filter by country"))
        add_css_class(self.button, "sd-country-picker")
        add_css_class(self.button, "sd-chevron-menu")

        if chip:
            add_css_class(self.button, "sd-chip")

        self.popover = Gtk.Popover(has_arrow=False)
        self.popover.set_offset(0, FLYOUT_GAP if chip else FIELD_LIST_GAP)
        add_css_class(self.popover, "sd-wishes-flyout")
        self.button.set_popover(self.popover)
        self.popover.connect("show", self._on_show)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, width_request=self.WIDTH, margin_top=12)
        top = Gtk.Box(spacing=8, margin_start=12, margin_end=12)
        self.entry = Gtk.SearchEntry(placeholder_text=_("Find a country"), hexpand=True)
        self.entry.connect("search-changed", lambda *_args: self.list_box.invalidate_filter())
        top.append(self.entry)
        self.clear_button = Gtk.Button(label=_("Clear"), valign=Gtk.Align.CENTER)
        add_css_class(self.clear_button, "flat")
        add_css_class(self.clear_button, "sd-link")
        self.clear_button.connect("clicked", self._on_clear)
        top.append(self.clear_button)
        box.append(top)

        self.list_box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, activate_on_single_click=True,
                                    margin_start=4, margin_end=4)
        add_css_class(self.list_box, "sd-wish-ideas")
        self.list_box.set_filter_func(self._filter_row)
        self.list_box.set_header_func(self._set_header)
        self.list_box.connect("row-activated", self._on_row_activated)
        box.append(Gtk.ScrolledWindow(child=self.list_box, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                      propagate_natural_height=True, max_content_height=self.MAX_HEIGHT))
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

    def _create_row(self, code, count, is_present):

        row = Gtk.ListBoxRow()
        row.sd_code = code
        row.sd_present = is_present
        row.sd_name = get_country_name(code)
        line = Gtk.Box(spacing=12)
        add_css_class(line, "sd-country-row")  # 36 px, as the rows of a menu: one line, not two
        line.append(Gtk.Image(icon_name=get_flag_icon_name(code), valign=Gtk.Align.CENTER))
        line.append(Gtk.Label(label=row.sd_name, xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END))

        if count:
            count_label = Gtk.Label(label=humanize(count))
            add_css_class(count_label, "sd-t2")
            line.append(count_label)

        row.sd_check = Gtk.Image(icon_name="sd-checkmark-symbolic", opacity=1 if code in self.codes else 0)
        add_css_class(row.sd_check, "accent")
        line.append(row.sd_check)
        row.set_child(line)
        return row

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

        header = Gtk.Label(label=text, xalign=0, margin_start=12, margin_top=8, margin_bottom=4)
        add_css_class(header, "sd-caption")
        add_css_class(header, "sd-t2")
        row.set_header(header)

    def _on_row_activated(self, _list_box, row):

        if row.sd_code in self.codes:
            self.codes.remove(row.sd_code)
        else:
            self.codes.append(row.sd_code)

        row.sd_check.set_opacity(1 if row.sd_code in self.codes else 0)
        self.clear_button.set_visible(bool(self.codes))
        self._update_button()
        self.on_changed(list(self.codes))

    def _on_clear(self, *_args):

        self.codes = []

        for index in range(10000):
            row = self.list_box.get_row_at_index(index)

            if row is None:
                break

            row.sd_check.set_opacity(0)

        self.clear_button.set_visible(False)
        self._update_button()
        self.on_changed([])
