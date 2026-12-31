# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Finds what GTK still draws by itself, and not Digsikah's own style and icons. Run by test_sd_gtk_leftovers.py:

theme folder       writes GTK's own theme with every colour in magenta, and its icons as cyan squares, to be used with
                   G_RESOURCE_OVERLAYS
controls out.json  starts Digsikah with a window that has every kind of control, in each of their states, and writes, as
                   JSON, what is painted in magenta or cyan
places out.json    the same in every place of the program that sd_guidelines_probe.py opens"""

import json
import os
import re
import sys

COLOUR = re.compile(r"#[0-9a-fA-F]{3,8}\b|\b(?:white|black)\b")
RGBA = re.compile(r"rgba?\(([^()]*)\)")
THEME = re.compile(r"theme/Default/Default-(?:dark|light)\.css$")
RESOURCES = "/org/gtk/libgtk/"
SQUARE = ('<?xml version="1.0"?><svg xmlns="http://www.w3.org/2000/svg" width="16" height="16">'
          '<path class="error" d="M0 0h16v16H0z" fill="#000"/></svg>')
CELL = 8

# Colours that are what they show, and not a style: a person's colour, a picture or a drawing, a colour to pick, an
# emoji (the list of the chooser is GTK's only scrolled window with .view)
OWN_COLOURS = re.compile(r"sd-person-|sd-swatch|picture|emoji|scrolledwindow\.view|sd-stats-cover|colored-icon|"
                         r"sd-tour-art")


def write_theme(folder_path):

    from gi.repository import Gio  # pylint: disable=import-outside-toplevel

    def get_files(path):
        for name in Gio.resources_enumerate_children(path, Gio.ResourceLookupFlags.NONE):
            if name.endswith("/"):
                yield from get_files(path + name)
            else:
                yield path + name

    def get_magenta(match):
        parts = match[1].replace("/", ",").split(",")
        return f"rgba(255,0,255,{parts[3].strip() if len(parts) > 3 else 1})"

    for path in get_files(RESOURCES):
        if path.endswith("-symbolic.svg") and ("/icons/" in path or "/assets/" in path):
            text = SQUARE

        elif THEME.search(path):
            text = Gio.resources_lookup_data(path, Gio.ResourceLookupFlags.NONE).get_data().decode()
            text = COLOUR.sub("#ff00ff", RGBA.sub(get_magenta, text))

        else:
            continue

        output_path = os.path.join(folder_path, path[len(RESOURCES):])
        os.makedirs(os.path.dirname(output_path), exist_ok=True)

        with open(output_path, "w", encoding="utf-8") as file_handle:
            file_handle.write(text)


def get_description(widget):

    names = []

    while widget is not None and len(names) < 5:
        names.append(".".join([widget.get_css_name(), *widget.get_css_classes()]))
        widget = widget.get_parent()

    return " < ".join(names)


def find_leftovers(widget):
    """The pieces of a window or a popover painted by GTK's theme."""

    from gi.repository import Gdk  # pylint: disable=import-outside-toplevel
    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

    width, height = widget.get_width(), widget.get_height()

    if not width or not height:
        return []

    snapshot = Gtk.Snapshot()
    Gtk.WidgetPaintable(widget=widget).snapshot(snapshot, width, height)
    node = snapshot.to_node()

    if node is None:
        return []

    bounds = node.get_bounds()
    downloader = Gdk.TextureDownloader.new(widget.get_native().get_renderer().render_texture(node, None))
    downloader.set_format(Gdk.MemoryFormat.R8G8B8A8)
    data, stride = downloader.download_bytes()
    pixels = memoryview(data.get_data()).cast("I")
    row_length = stride // 4
    kinds = {}

    for value in set(pixels):
        red, green, blue = value & 255, value >> 8 & 255, value >> 16 & 255

        if min(red, blue) - green > 40:
            kinds[value] = "colour"

        elif red < 20 and min(green, blue) > 235:
            kinds[value] = "icon"

    cells = {}
    places = {}  # a pixel of each cell: its center may be next to a round piece, and not on it

    if kinds:
        for i, value in enumerate(pixels):
            if value in kinds:
                key = (i % row_length // CELL, i // row_length // CELL, kinds[value])
                cells[key] = cells.get(key, 0) + 1
                places[key] = (i % row_length, i // row_length)

    leftovers = set()

    for key, count in cells.items():
        if count < 4:
            # The edge of a letter over the accent
            continue

        x, y = places[key]
        piece = widget.pick(x + 0.5 + bounds.get_x(), y + 0.5 + bounds.get_y(),
                            Gtk.PickFlags.INSENSITIVE | Gtk.PickFlags.NON_TARGETABLE)
        description = get_description(piece if piece is not None else widget)

        if not OWN_COLOURS.search(description):
            leftovers.add(f"{key[2]}: {description}")

    return sorted(leftovers)


def add_probe_style():
    """The colour of the icons of GTK, and the windows without the edge that GTK only draws where there's no
    compositor, as in the tests. Windows draws it. Without animations, so no colour is caught on its way to another in
    a busy computer."""

    from gi.repository import Gdk  # pylint: disable=import-outside-toplevel
    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

    Gtk.Settings.get_default().props.gtk_enable_animations = False
    provider = Gtk.CssProvider()
    provider.load_from_string(
        "* { -gtk-icon-palette: error #00ffff; } "
        "window.csd, window.solid-csd { padding: 0; border: none; outline: none; box-shadow: none; }")
    Gtk.StyleContext.add_provider_for_display(
        Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)


def create_controls():

    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui.widgets.theme import as_number_field  # pylint: disable=import-outside-toplevel

    text_view = Gtk.TextView(height_request=60)
    text_view.get_buffer().set_text("A long text")
    text_view.get_buffer().select_range(*text_view.get_buffer().get_bounds())
    list_box = Gtk.ListBox()
    list_box.append(Gtk.Label(label="A row"))
    check = Gtk.CheckButton(label="One", active=True)
    selected_label = Gtk.Label(label="Text to copy", selectable=True)
    grid = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=4)

    for widget in (
        as_number_field(Gtk.SpinButton.new_with_range(0, 100, 1)), Gtk.Entry(text="Text"),
        Gtk.Entry(placeholder_text="Hint"), Gtk.SearchEntry(text="Text"),
        Gtk.PasswordEntry(show_peek_icon=True, text="password"), Gtk.Spinner(spinning=True), check,
        Gtk.CheckButton(label="Two", group=check), Gtk.CheckButton(label="Tick", active=True),
        Gtk.CheckButton(label="Dash", inconsistent=True), Gtk.Switch(active=True), Gtk.Switch(),
        Gtk.Expander(label="More", expanded=True, child=Gtk.Label(label="Text")),
        Gtk.Label(label='<a href="https://example.org">A link</a>', use_markup=True), selected_label,
        Gtk.Frame(child=text_view), Gtk.ProgressBar(fraction=0.4), Gtk.Scale.new_with_range(0, 0, 10, 1),
        Gtk.DropDown.new_from_strings(["One", "Two"]), Gtk.Button(label="Button"),
        Gtk.ToggleButton(label="On", active=True),
        Gtk.Button(label="Main", css_classes=["suggested-action"]), Gtk.Button(label="Flat", css_classes=["flat"]),
        Gtk.Button(icon_name="edit-find-symbolic"), Gtk.MenuButton(label="Menu"), list_box,
        # The bars that appear over a list as it moves, thin and with the pointer over them: in the places of the
        # program they're only caught by chance
        *(Gtk.Scrollbar(orientation=Gtk.Orientation.VERTICAL, height_request=80, css_classes=css_classes,
                        adjustment=Gtk.Adjustment(upper=100, page_size=20))
          for css_classes in (["right", "overlay-indicator"], ["right", "overlay-indicator", "hovering"]))
    ):
        grid.append(widget)

    selected_label.select_region(0, 4)
    return grid


def check_controls(output_path):

    from gi.repository import GLib  # pylint: disable=import-outside-toplevel
    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import mainwindow  # pylint: disable=import-outside-toplevel

    flags = Gtk.StateFlags
    states = {
        "normal": flags.NORMAL,
        "hover": flags.PRELIGHT,
        "pressed": flags.PRELIGHT | flags.ACTIVE,
        "focus": flags.FOCUSED | flags.FOCUS_VISIBLE | flags.FOCUS_WITHIN,
        "selected": flags.SELECTED,
        "disabled": flags.INSENSITIVE,
        "backdrop": flags.BACKDROP
    }
    results = {}
    original_init = mainwindow.MainWindow.__init__

    def get_all(widget):
        yield widget
        child = widget.get_first_child()

        while child is not None:
            yield from get_all(child)
            child = child.get_next_sibling()

    def run_steps(window):

        add_probe_style()
        controls = create_controls()
        gallery = Gtk.Window(child=controls, default_width=900, default_height=700, transient_for=window.widget)
        gallery.present()
        yield 800

        for state, state_flags in states.items():
            changed = []

            for widget in get_all(controls):
                missing = state_flags & ~widget.get_state_flags()

                if missing:
                    widget.set_state_flags(missing, False)
                    changed.append((widget, missing))

            yield 500
            results[state] = find_leftovers(gallery)

            for widget, missing in changed:
                widget.unset_state_flags(missing)

        # The menu of a field, and the emoji chooser
        entry = Gtk.Entry(text="Text")
        gallery.set_child(entry)
        yield 300
        entry.get_delegate().activate_action("menu.popup", None)
        yield 500
        menu = next(widget for widget in get_all(entry) if isinstance(widget, Gtk.PopoverMenu))
        results["field-menu"] = find_leftovers(menu)
        results["field-menu-items"] = {
            widget.get_property("text").replace("_", ""): sorted(
                css_class for css_class in widget.get_css_classes() if css_class.startswith("sd-mi-"))
            for widget in get_all(menu) if widget.get_css_name() == "modelbutton" and widget.get_mapped()}
        menu.popdown()
        chooser = Gtk.EmojiChooser()
        chooser.set_parent(entry)
        chooser.popup()
        yield 1200
        results["emoji-chooser"] = find_leftovers(chooser)

        with open(output_path, "w", encoding="utf-8") as file_handle:
            json.dump(results, file_handle)

        os._exit(0)  # pylint: disable=protected-access

    def init(self, *args, **kwargs):

        original_init(self, *args, **kwargs)
        steps = run_steps(self)

        def advance():
            GLib.timeout_add(next(steps), advance)
            return GLib.SOURCE_REMOVE

        GLib.timeout_add(1500, advance)

    mainwindow.MainWindow.__init__ = init

    from pynicotine import run  # pylint: disable=import-outside-toplevel
    run()


def check_places():

    from pynicotine.tests.integration import sd_guidelines_audit  # pylint: disable=import-outside-toplevel
    from pynicotine.tests.integration import sd_guidelines_probe  # pylint: disable=import-outside-toplevel

    styled = []

    def audit(widget):

        if not styled:
            add_probe_style()
            styled.append(True)

        return find_leftovers(widget)

    sd_guidelines_audit.audit = audit
    sd_guidelines_probe.main()


def main():

    import gi  # pylint: disable=import-outside-toplevel
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel,unused-import

    mode = sys.argv.pop(1)

    if mode == "theme":
        write_theme(sys.argv[1])

    elif mode == "controls":
        output_path = sys.argv[1]
        sys.argv = ["souldigger"] + sys.argv[2:]
        check_controls(output_path)

    else:
        check_places()


if __name__ == "__main__":
    main()
