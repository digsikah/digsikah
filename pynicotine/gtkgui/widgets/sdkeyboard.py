# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Keyboard and screen readers, the way Windows 11 does them.

GTK has its own habits that Windows apps don't share. This puts the Windows ones everywhere, once, for
every widget made after install():

- A list is ONE stop of Tab (Windows: "roving focus"). Tab enters it at the chosen item and the next Tab
  leaves it; the arrows move inside. GTK stopped at every row: 12 Tabs to cross the sections of Settings.
- A row of tabs that isn't shown is not a stop of Tab (GTK kept it, invisible).
- A box that only lays out other things (FlowBox without selection) is never a stop of Tab: it got the
  focus with nothing drawn, and the focus seemed lost.
- A scrolled area is a stop of Tab only when there is something to scroll, as Windows' ScrollViewer.
  GTK also stopped at empty and hidden ones, with nothing to see.
- A button that opens a menu is read with the name of its tooltip (GTK gave the name to the outer
  widget, and Narrator reads the inner button, which has the focus).
- The focus shows again in a menu opened or moved through with the keyboard: GTK hides it after a few seconds
  without keys, and the keys pressed inside a popover never brought it back.
- ReadingArea: a page of text (Help) is a stop of Tab, and the arrows scroll it.
- label_control(): a switch, a list to choose from or a field in a row is read with the title of its row
  ("Start with Windows, toggle switch, on") and not as a bare "toggle switch"."""

from gi.repository import GObject
from gi.repository import Gdk
from gi.repository import Gtk

from pynicotine.gtkgui.widgets.sdidle import idle_add

TAB_KEYS = {Gdk.KEY_Tab, Gdk.KEY_ISO_Left_Tab, Gdk.KEY_KP_Tab}
OPEN_KEYS = {Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_ISO_Enter, Gdk.KEY_space, Gdk.KEY_KP_Space}
MOVE_KEYS = TAB_KEYS | {Gdk.KEY_Up, Gdk.KEY_Down, Gdk.KEY_Left, Gdk.KEY_Right, Gdk.KEY_KP_Up, Gdk.KEY_KP_Down,
                        Gdk.KEY_KP_Left, Gdk.KEY_KP_Right, Gdk.KEY_Home, Gdk.KEY_End}
VALUE_CONTROLS = (Gtk.Switch, Gtk.DropDown, Gtk.SpinButton, Gtk.Entry, Gtk.Scale, Gtk.CheckButton)
_state = {"installed": False}


def _accessible_list(widgets):
    return Gtk.AccessibleList.new_from_list(list(widgets))


def label_control(control, title_label, subtitle_label=None):
    """The controls in "control" (or itself) are named by the title of their row and described by the
    line under it (one that already has its own name, marked with "sd_named", is only described).
    A button with its own text ("Change…") keeps it as its name, and gets the title as its
    description ("Change…, button, Downloads folder")."""

    if not hasattr(Gtk, "AccessibleList"):  # GTK 4.14
        return

    controls = [control]
    stack = [control]

    while stack:
        widget = stack.pop()
        child = widget.get_first_child()

        while child is not None:
            controls.append(child)
            stack.append(child)
            child = child.get_next_sibling()

    labels = [title_label]
    descriptions = [subtitle_label] if subtitle_label is not None else []

    for widget in controls:
        if isinstance(widget, VALUE_CONTROLS) and getattr(widget, "sd_named", False):
            widget.update_relation([Gtk.AccessibleRelation.DESCRIBED_BY], [_accessible_list(labels + descriptions)])

        elif isinstance(widget, VALUE_CONTROLS) and not (isinstance(widget, Gtk.CheckButton) and widget.get_label()):
            widget.update_relation([Gtk.AccessibleRelation.LABELLED_BY], [_accessible_list(labels)])

            if descriptions:
                widget.update_relation([Gtk.AccessibleRelation.DESCRIBED_BY], [_accessible_list(descriptions)])

        elif isinstance(widget, Gtk.Button) and not isinstance(widget.get_parent(), (Gtk.MenuButton, Gtk.DropDown,
                                                                                     Gtk.SpinButton)):
            widget.update_relation([Gtk.AccessibleRelation.DESCRIBED_BY],
                                   [_accessible_list(labels + descriptions)])


def set_name(widget, text):
    """The name a screen reader says, for a button whose words can be hidden (narrow window). For a
    button that opens a menu, the name goes on the inner button, which is the one with the focus."""

    target = widget.get_first_child() if isinstance(widget, Gtk.MenuButton) else widget

    if target is not None:
        target.update_property([Gtk.AccessibleProperty.LABEL], [text])


SCROLL_KEYS = {
    Gdk.KEY_Up: -1, Gdk.KEY_KP_Up: -1, Gdk.KEY_Down: 1, Gdk.KEY_KP_Down: 1,
    Gdk.KEY_Page_Up: -10, Gdk.KEY_KP_Page_Up: -10, Gdk.KEY_Page_Down: 10, Gdk.KEY_KP_Page_Down: 10,
    Gdk.KEY_space: 10, Gdk.KEY_Home: -1000, Gdk.KEY_KP_Home: -1000, Gdk.KEY_End: 1000, Gdk.KEY_KP_End: 1000
}


def _on_reading_key(_controller, keyval, _keycode, state, scrolled):

    steps = SCROLL_KEYS.get(keyval)

    if steps is None or state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK):
        return False

    if keyval == Gdk.KEY_space and state & Gdk.ModifierType.SHIFT_MASK:
        steps = -steps

    adjustment = scrolled.get_vadjustment()
    page = adjustment.get_page_size()
    step = page * 0.9 if abs(steps) >= 10 else 48
    value = adjustment.get_value() + (step if steps > 0 else -step) * (1000 if abs(steps) == 1000 else 1)
    adjustment.set_value(min(max(value, adjustment.get_lower()), adjustment.get_upper() - page))
    return True


class ReadingArea(Gtk.Box):
    """A page of text to read (Help). It is a stop of Tab itself, before the links inside it, and the arrows, Page
    Up/Down, Space, Home and End scroll it, as a reading pane in Windows. Otherwise Tab jumps from the list of
    topics to the links at the end of the page, and the text in between can't be scrolled without a mouse. GTK
    only stops at a box when nothing inside it can have the focus, so it has its own way of moving the focus."""

    __gtype_name__ = "DigsikahReadingArea"

    def __init__(self, **kwargs):
        super().__init__(focusable=True, **kwargs)
        self.add_css_class("sd-reading-area")
        self.scrolled = None

    def set_scrolled(self, scrolled):

        self.scrolled = scrolled
        controller = Gtk.EventControllerKey()
        controller.connect("key-pressed", _on_reading_key, scrolled)
        self.add_controller(controller)

    def _children(self):

        child = self.get_first_child()

        while child is not None:
            yield child
            child = child.get_next_sibling()

    def _focus_children(self, direction, after=None):

        children = list(self._children())

        if direction == Gtk.DirectionType.TAB_BACKWARD:
            children.reverse()

        if after is not None:
            children = children[children.index(after) + 1:]

        return any(child.get_visible() and child.child_focus(direction) for child in children)

    def do_grab_focus(self):  # pylint: disable=arguments-differ
        """The page is taller than what you see: scrolling to it, as GTK does, would jump to its end."""

        viewport = self.scrolled.get_child() if self.scrolled is not None else None

        if not isinstance(viewport, Gtk.Viewport):
            return Gtk.Box.do_grab_focus(self)

        viewport.set_scroll_to_focus(False)
        has_focus = Gtk.Box.do_grab_focus(self)
        viewport.set_scroll_to_focus(True)
        return has_focus

    def do_focus(self, direction):  # pylint: disable=arguments-differ

        forward = direction == Gtk.DirectionType.TAB_FORWARD

        if direction not in (Gtk.DirectionType.TAB_FORWARD, Gtk.DirectionType.TAB_BACKWARD):
            return Gtk.Box.do_focus(self, direction)

        if self.is_focus():
            # From the page itself: on to the links inside it, or out backwards
            return self._focus_children(direction) if forward else False

        focus_child = self.get_focus_child()

        if focus_child is None:
            # Coming in: first the page, or, backwards, its last link
            if forward:
                return self.grab_focus() or self._focus_children(direction)

            return self._focus_children(direction) or self.grab_focus()

        if focus_child.child_focus(direction) or self._focus_children(direction, after=focus_child):
            return True

        return False if forward else self.grab_focus()


def has_name(widget):
    """Whether a screen reader has something to call it, besides its tooltip"""

    return (Gtk.test_accessible_has_property(widget, Gtk.AccessibleProperty.LABEL)
            or Gtk.test_accessible_has_relation(widget, Gtk.AccessibleRelation.LABELLED_BY))


def _name_menu_button(menu_button, *_args):

    inner = menu_button.get_first_child()
    text = menu_button.get_tooltip_text()

    if isinstance(inner, Gtk.Button) and text and not menu_button.get_label():
        inner.update_property([Gtk.AccessibleProperty.LABEL], [text])


def _follow_tabs(notebook, *_args):
    notebook.set_focusable(notebook.get_show_tabs())


def _has_something_to_scroll(scrolled):

    if scrolled.get_width() <= 1 or scrolled.get_height() <= 1:
        return False

    return any(adjustment.get_upper() - adjustment.get_lower() > adjustment.get_page_size() + 1
               for adjustment in (scrolled.get_vadjustment(), scrolled.get_hadjustment()))


def _on_popover_key(controller, keyval, *_args):

    window = controller.get_widget().get_root()

    if keyval in MOVE_KEYS and isinstance(window, Gtk.Window) and not isinstance(window.get_focus(), Gtk.Text):
        window.set_focus_visible(True)

    return False


def _on_realize(widget, *_args):

    if isinstance(widget, (Gtk.ListBox, Gtk.ListView, Gtk.ColumnView, Gtk.GridView)):
        if hasattr(widget, "set_tab_behavior"):  # GTK 4.12 (views) and 4.18 (ListBox)
            widget.set_tab_behavior(Gtk.ListTabBehavior.ITEM)

    elif isinstance(widget, Gtk.Notebook):
        # Pages without the row of tabs (Search, Users: Digsikah draws its own): the notebook itself
        # got the focus, with nothing drawn
        _follow_tabs(widget)
        widget.connect("notify::show-tabs", _follow_tabs)

    elif isinstance(widget, Gtk.FlowBoxChild):
        parent = widget.get_parent()

        if isinstance(parent, Gtk.FlowBox) and parent.get_selection_mode() == Gtk.SelectionMode.NONE:
            # Only the things inside it can have the focus
            widget.set_focusable(False)

    elif isinstance(widget, (Gtk.Entry, Gtk.SearchEntry)) and not has_name(widget):
        # A field with only its grey hint ("Search users") is read with that hint, as Windows does
        placeholder = widget.get_placeholder_text()

        if placeholder:
            widget.update_property([Gtk.AccessibleProperty.LABEL], [placeholder])

    elif isinstance(widget, Gtk.MenuButton) and not getattr(widget, "_sd_named", False):
        widget._sd_named = True  # pylint: disable=protected-access
        _name_menu_button(widget)
        widget.connect("notify::tooltip-text", _name_menu_button)

    elif (isinstance(widget, Gtk.Popover) and not isinstance(widget, Gtk.PopoverMenu)
          and not getattr(widget, "_sd_keys", False)):
        # A menu made from a model marks the row it is on by itself
        widget._sd_keys = True  # pylint: disable=protected-access

        from pynicotine.gtkgui.widgets import sdspace  # pylint: disable=import-outside-toplevel
        sdspace.install(widget)

        controller = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        controller.connect("key-pressed", _on_popover_key)
        widget.add_controller(controller)

    return True


def _on_window_key(_controller, keyval, _keycode, state, window):

    if keyval in TAB_KEYS:
        backward = keyval == Gdk.KEY_ISO_Left_Tab or bool(state & Gdk.ModifierType.SHIFT_MASK)
        window._sd_tab_direction = (  # pylint: disable=protected-access
            Gtk.DirectionType.TAB_BACKWARD if backward else Gtk.DirectionType.TAB_FORWARD)
        window._sd_tab_from = window.get_focus()  # pylint: disable=protected-access
        idle_add(_forget_tab, window)

    elif keyval in OPEN_KEYS and isinstance(window.get_focus(), Gtk.Button):
        # If it opens a menu, its first item is seen to have the focus
        window.set_focus_visible(True)

    return False


def _forget_tab(window):
    window._sd_tab_direction = None  # pylint: disable=protected-access
    return False


def _on_focus_changed(window, *_args):

    direction = getattr(window, "_sd_tab_direction", None)
    focus = window.get_focus()

    if direction is None or not isinstance(focus, Gtk.ScrolledWindow) or _has_something_to_scroll(focus):
        return

    # Nothing to see or scroll there: on to the next stop, once GTK has finished moving the focus here
    # (moving it again from inside this signal sent it back to where it came from)
    window._sd_pending = (focus, direction, getattr(window, "_sd_tab_from", None))  # pylint: disable=protected-access
    idle_add(run_pending, window)


def run_pending(window):
    """Skips the scrolled area that has just taken the focus, if any (also called by the tests)"""

    pending = getattr(window, "_sd_pending", None)
    window._sd_pending = None  # pylint: disable=protected-access

    if pending is None:
        _restore_skipped(window)
        return False

    scrolled, direction, origin = pending

    if window.get_focus() is not scrolled or (origin is not None and origin.is_ancestor(scrolled)):
        # Tab out of the end of an area comes back to the area itself in GTK; leaving it out would
        # leave out everything inside it too, so the area stays as a stop
        _restore_skipped(window)
        return False

    # GTK only stops at a scrolled area when nothing inside it can have the focus, so it can be left
    # out of the way for a moment: Tab again from where it came, as if it weren't there. Two empty
    # areas in a row are both left out until the focus lands somewhere else
    skipped = getattr(window, "_sd_skipped", None) or []
    skipped.append(scrolled)
    window._sd_skipped = skipped  # pylint: disable=protected-access

    for widget in skipped:
        widget.set_can_focus(False)

    if origin is not None and origin.get_root() is window and origin.get_mapped():
        origin.grab_focus()

    window.child_focus(direction)

    if getattr(window, "_sd_pending", None) is None or len(skipped) > 10:
        window._sd_pending = None  # pylint: disable=protected-access
        _restore_skipped(window)

    return False


def _restore_skipped(window):

    for widget in getattr(window, "_sd_skipped", None) or []:
        widget.set_can_focus(True)

    window._sd_skipped = None  # pylint: disable=protected-access


def install_window(window):
    """For a window: the scrolled areas with nothing to scroll are skipped by Tab."""

    if getattr(window, "_sd_keyboard", False):
        return

    window._sd_keyboard = True  # pylint: disable=protected-access
    controller = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
    controller.connect("key-pressed", _on_window_key, window)
    window.add_controller(controller)
    window.connect("notify::focus-widget", _on_focus_changed)


def install():

    if _state["installed"] or Gtk.get_major_version() < 4:
        return

    _state["installed"] = True
    GObject.add_emission_hook(Gtk.Widget, "realize", _on_realize)


def clear_text(entry):
    """True if there was something written in this field."""

    if not entry.get_text():
        return False

    entry.set_text("")
    return True


def clear_on_escape(entry):
    """Esc empties this search field, and what it filters comes back whole."""
    entry.connect("stop-search", clear_text)
