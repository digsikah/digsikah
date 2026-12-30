# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The country picker with regions instead of countries (sdterritories.py): several for all the artists, in Settings, or
only one for an artist, on their page. Without flags: many regions have none that everyone agrees on."""

from collections import Counter

from pynicotine.gtkgui.widgets.sdcountrypicker import CountryPicker
from pynicotine.gtkgui.widgets.sdcountrypicker import get_country_name
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.sdartistplaces import get_places
from pynicotine.sdfind import fold_text
from pynicotine.sdterritories import SETS
from pynicotine.sdterritories import add_choice
from pynicotine.sdterritories import get_chosen
from pynicotine.sdterritories import get_region_options
from pynicotine.sdterritories import get_repeated_names
from pynicotine.sdterritories import get_state
from pynicotine.sdterritories import get_territories
from pynicotine.sdterritories import get_territory_name
from pynicotine.utils import humanize


def sort_names(codes):
    return sorted(codes, key=lambda code: fold_text(get_territory_name(code)))


class TerritoryPicker(CountryPicker):
    """get_groups() → [(title or None, [(code, name or None, how many artists or None)])]. None of the names is in two
    groups. on_changed(codes) when you pick."""

    HAS_FLAGS = False
    NUM_ROWS = 60    # that are added at once: there are thousands of regions
    GROUP_GAP = 14   # more air over the title of a group than between its rows

    def __init__(self, on_changed, get_groups, scope_text=None):

        super().__init__(on_changed, any_text=_("No region"))
        self.get_groups = get_groups
        self._rows = []        # [(title of the group, code, name, count)]
        self._waiting = []     # those that aren't in the list yet
        self.flag.set_visible(False)
        self.label.set_max_width_chars(28)
        self.button.set_tooltip_text(None)
        self.entry.set_placeholder_text(_("Find a region"))
        self.clear_button.set_label(_("Uncheck all"))
        self.list_box.set_filter_func(None)
        self.scrolled.get_vadjustment().connect("value-changed", self._on_scrolled)

        if scope_text:
            scope_label = self._create_header(scope_text)
            scope_label.set_margin_start(12)
            self.entry.set_margin_top(0)
            self.content.prepend(scope_label)

        self.entry.connect("activate", self._on_entry_activated)

    def set_codes(self, codes):
        self.codes = list(codes)
        self._update_button()

    def _update_button(self):

        super()._update_button()
        self.flag.set_visible(False)

        if self.codes:
            self.label.set_label(
                ", ".join(map(get_territory_name, self.codes)) if len(self.codes) <= 2
                else ngettext("%s region", "%s regions", len(self.codes)) % humanize(len(self.codes)))

    def _on_show(self, *_args):

        repeated = get_repeated_names()
        self._rows = []

        for title, territories in self.get_groups():
            for code, name, count in territories:
                name = name or get_territory_name(code)

                if name in repeated and get_state(code) is not None:
                    name = f"{name} ({get_country_name(get_state(code))})"

                self._rows.append((title, code, name, count))

        self.clear_button.set_visible(bool(self.codes) and self._can_clear())
        self.entry.set_text("")
        self._fill_list()
        self.entry.grab_focus()

    def _can_clear(self):
        return True

    def _on_search_changed(self, *_args):
        self._fill_list()

    def _fill_list(self):

        text = fold_text(self.entry.get_text().strip())
        self._waiting = [row for row in self._rows if text in fold_text(row[2])]

        if text:
            # What starts as you typed goes first in its group, as "Euskadi" before "Neuquén" for "eu"
            titles = list(dict.fromkeys(row[0] for row in self._waiting))
            self._waiting.sort(key=lambda row: (titles.index(row[0]), not fold_text(row[2]).startswith(text)))

        while (row := self.list_box.get_row_at_index(0)) is not None:
            self.list_box.remove(row)

        self._add_rows()
        self.scrolled.get_vadjustment().set_value(0)

    def _add_rows(self):

        rows, self._waiting = self._waiting[:self.NUM_ROWS], self._waiting[self.NUM_ROWS:]

        for title, code, name, count in rows:
            row = self._create_row(code, count, is_present=False, name=name)
            row.sd_group = title
            self.list_box.append(row)

    def _on_scrolled(self, adjustment):

        if self._waiting and adjustment.get_value() + 2 * adjustment.get_page_size() >= adjustment.get_upper():
            self._add_rows()

    def _on_entry_activated(self, *_args):
        """Enter chooses the only one that is left."""

        if self.entry.get_text().strip() and self.list_box.get_row_at_index(1) is None and (
                row := self.list_box.get_row_at_index(0)) is not None:
            self._on_row_activated(self.list_box, row)

    def _set_header(self, row, before):

        if row.sd_group is None or (before is not None and before.sd_group == row.sd_group):
            row.set_header(None)
        else:
            row.set_header(self._create_header(row.sd_group, 8 if before is None else self.GROUP_GAP))

    def _update_row(self, row):
        """How many stays when it's chosen: it's what you choose by."""

        row.sd_check.set_visible(True)
        row.sd_check.set_opacity(1 if row.sd_code in self.codes else 0)
        row.sd_count.set_visible(bool(row.sd_count.get_label()))

    def _update_rows(self):

        index = 0

        while (row := self.list_box.get_row_at_index(index)) is not None:
            self._update_row(row)
            index += 1

    def _on_row_activated(self, _list_box, row):

        self.codes = ([code for code in self.codes if code != row.sd_code] if row.sd_code in self.codes
                      else add_choice(self.codes, row.sd_code))
        self._update_rows()
        self.clear_button.set_visible(bool(self.codes))
        self._update_button()
        self.on_changed(list(self.codes))


class ArtistTerritoryPicker(TerritoryPicker):
    """Only one, and it closes. "" is what is known of the artist: on_changed(code or "")."""

    MAX_HEIGHT = 279  # The cut row says there's more below

    def __init__(self, on_changed, get_groups):
        super().__init__(on_changed, get_groups, _("Only for this artist"))
        add_css_class(self.popover, "sd-place-list")

    def _can_clear(self):
        return False

    def _on_row_activated(self, _list_box, row):

        self.popover.popdown()

        if row.sd_code not in self.codes:
            self.on_changed(row.sd_code)


def get_artist_regions():
    """The groups for all the artists: the sets and the regions of yours, with how many, and then the others."""

    counts = Counter()

    for place in get_places().values():
        # Those that you said yourself stay as they are
        if place.own_territory is None and place.regions:
            counts.update(get_region_options(place.regions))

    chosen = get_chosen()
    present = sorted((code for code in counts if code not in SETS),
                     key=lambda code: (-counts[code], fold_text(get_territory_name(code))))
    groups = [
        (_("Sets of regions"), [(code, None, counts[code]) for code in sort_names(SETS)]),
        (_("Of your artists"), [(code, None, counts[code]) for code in present])
    ]
    title, others = get_other_territories(groups)
    others.sort(key=lambda territory: territory[0] not in chosen)
    return groups + [(title, others)]


def get_other_territories(groups, left_out=()):
    """The group with all of those that aren't in another one."""

    known = set(left_out) | {code for _title, territories in groups for code, _name, _count in territories}
    return _("All regions"), [(code, None, None) for code in sort_names(set(get_territories()) - known)]
