# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Where an artist is from, on their page. It can be changed right there: when the region is known, for all the artists
of the region ("Catalonia", "Catalan Countries" or "Spain"); if not, only for this one, from the list of regions."""

from gi.repository import Gio
from gi.repository import GLib
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine import sdartistplaces
from pynicotine.gtkgui.sdstatsdata import get_country_name
from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.sdterritorypicker import ArtistTerritoryPicker
from pynicotine.gtkgui.widgets.sdterritorypicker import get_other_territories
from pynicotine.gtkgui.widgets.sdterritorypicker import sort_names
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import set_flyout_gap
from pynicotine.sdplacenames import start_with_capital
from pynicotine.sdterritories import add_choice
from pynicotine.sdterritories import find_chosen
from pynicotine.sdterritories import get_chosen
from pynicotine.sdterritories import get_main_region
from pynicotine.sdterritories import get_region_options
from pynicotine.sdterritories import get_territories
from pynicotine.sdterritories import get_territory_name
from pynicotine.sdterritories import is_in_state
from pynicotine.sdterritories import remove_choices
from pynicotine.sdterritories import set_chosen

STATE = "state"   # of the menu: the country, as it comes


def get_place_name(place):
    """The territory of an ArtistPlace that you chose to see, or its country."""
    return get_territory_name(place.territory) if place.territory is not None else get_country_name(place.country)


def get_place_text(place):
    """"Barcelona, Catalan Countries". Only once when both are called the same: "Luxembourg"."""
    return start_with_capital(", ".join(dict.fromkeys(filter(None, (place.city, get_place_name(place))))))


class PlaceTag:

    def __init__(self, artist, place, on_changed, line_width=None):
        """place: ArtistPlace. on_changed(), when it says something else, for this one or for others. line_width: what
        the line has, with its icon. When it's less than it needs, the city and the territory go in two lines."""

        self.artist = artist
        self.place = place
        self.on_changed = on_changed
        self.line_width = line_width

        tooltip = _("Change where they're from")
        text = get_place_text(place)
        content = Gtk.Box(spacing=6)
        self.label = Gtk.Label(label=text, ellipsize=Pango.EllipsizeMode.END, xalign=0)
        self.label.connect("map", self._on_map)
        content.append(self.label)
        arrow = Gtk.Image(icon_name="sd-chevron-down-symbolic")
        add_css_class(arrow, "sd-visibility-arrow")
        content.append(arrow)
        self.widget = Gtk.MenuButton(child=content, always_show_arrow=False, valign=Gtk.Align.CENTER,
                                     halign=Gtk.Align.START, tooltip_text=tooltip)
        self.widget.update_property([Gtk.AccessibleProperty.LABEL], [f"{tooltip}: {text}"])
        add_css_class(self.widget, "sd-visibility-tag")
        add_css_class(self.widget, "sd-place-tag")

        self.picker = ArtistTerritoryPicker(self._on_own_picked, self._get_groups)
        self.picker.set_codes([place.own_territory or ""])
        self.picker.button.set_popover(None)
        self.picker.popover.set_halign(Gtk.Align.START)
        set_flyout_gap(self.picker.popover)  # as the menu

        if place.own_territory is None and place.regions and get_main_region(place.regions) is not None:
            self._add_menu()
        else:
            self.widget.set_popover(self.picker.popover)

    def _on_map(self, *_args):
        """Here its letter is known already. A Gtk.MenuButton has no height for its width, so a label that wraps would
        be cut."""

        text = self.label.get_label()
        line = self.widget.get_parent()

        if self.line_width is None or line is None or ", " not in text:
            return

        if line.measure(Gtk.Orientation.HORIZONTAL, -1)[1] > self.line_width:
            self.label.set_label(text.replace(", ", ",\n", 1))

    # For all the artists of the region #

    def _add_menu(self):

        regions = self.place.regions
        choice = find_chosen(regions, get_chosen()) or STATE
        options = [(code, get_territory_name(code)) for code in get_region_options(regions)]
        options.append((STATE, get_country_name(self.place.country)))

        group = Gio.SimpleActionGroup()
        shown_action = Gio.SimpleAction.new_stateful("shown", GLib.VariantType("s"), GLib.Variant("s", choice))
        shown_action.connect("activate", self._on_shown)
        group.add_action(shown_action)
        own_action = Gio.SimpleAction.new("own", None)
        own_action.connect("activate", self._on_own)
        group.add_action(own_action)
        self.widget.insert_action_group("place", group)

        menu, section, own_section = Gio.Menu(), Gio.Menu(), Gio.Menu()

        for code, name in options:
            section.append(name, f"place.shown::{code}")

        menu.append_section(
            _("All the artists from: %s") % get_territory_name(get_main_region(regions)), section)
        own_section.append(_("Only for this artist…"), "place.own")
        menu.append_section(None, own_section)

        self.widget.set_menu_model(menu)
        popover = self.widget.get_popover()
        popover.set_has_arrow(False)
        popover.set_halign(Gtk.Align.START)
        add_css_class(popover, "sd-place-menu")
        set_flyout_gap(popover)

    def _on_shown(self, _action, parameter):

        code = parameter.get_string()
        regions = self.place.regions
        chosen = get_chosen()
        # Without the region of its own, or it would still be before the set
        chosen = remove_choices(chosen, regions) if code == STATE else add_choice(chosen, code)

        if chosen != get_chosen():
            set_chosen(chosen)
            self._update_later()

    # Only for this one #

    def _on_own(self, *_args):
        """The list takes the place of the menu, once it has closed."""

        def open_picker():

            if self.widget.get_root() is not None:
                self.widget.set_popover(self.picker.popover)
                self.picker.popover.connect("closed", lambda *_args: self._update_later())
                self.widget.popup()

            return GLib.SOURCE_REMOVE

        idle_add(open_picker)

    def _get_groups(self):

        state = self.place.country
        known = find_chosen(self.place.regions or (), get_chosen())
        automatic_name = get_territory_name(known) if known is not None else get_country_name(state)
        used = dict.fromkeys(get_chosen())

        if self.place.own_territory is not None:
            used[self.place.own_territory] = None

        used.update(dict.fromkeys(sdartistplaces.get_own_territories()))
        # What it says already is the first one, unless you said it yourself
        shown = {known} if known != self.place.own_territory else set()
        used = [code for code in used if code not in shown]
        near = sort_names(code for code in get_territories()
                          if is_in_state(code, state) and code not in used and code not in shown)
        groups = [
            (None, [("", automatic_name, None)]),
            (_("Those you already use"), [(code, None, None) for code in used]),
            (_("In the same state"), [(code, None, None) for code in near])
        ]
        return groups + [get_other_territories(groups, shown)]

    def _on_own_picked(self, code):

        if sdartistplaces.set_own_territory(self.artist, code or None):
            self._update_later()

    def _update_later(self):
        """Not while the menu that is closing is still there."""

        def update():
            self.on_changed()
            return GLib.SOURCE_REMOVE

        idle_add(update)
