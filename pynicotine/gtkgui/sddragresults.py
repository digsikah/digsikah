# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Drag search results to Transfers to download them, as Windows does: a drag that starts on a selected row carries
the selection; one that starts elsewhere still selects rows with the rubber band. Drop them on the Transfers tab
or on the Downloads list. A folder row downloads the folder, as a double click does."""

from gi.repository import Gdk
from gi.repository import GObject
from gi.repository import Gtk
from pynicotine.utils import humanize

_current = {}  # "search": the Search the drag comes from; "folders": True if it started on a folder row


def add_drag_source(search):

    source = Gtk.DragSource(actions=Gdk.DragAction.COPY)
    # Before the list's own rubber band, so it doesn't change the selection you're dragging
    source.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
    source.connect("prepare", _on_prepare, search)
    source.connect("drag-end", _on_drag_end)
    search.tree_view.widget.add_controller(source)


def _on_prepare(_source, pos_x, pos_y, search):

    tree_view = search.tree_view
    iterator, is_selected = tree_view.get_row_at(pos_x, pos_y)

    if iterator is None or not is_selected:
        # Not on the selection: the rubber band selects
        return None

    folder_path = tree_view.get_row_value(iterator, "folder")
    basename = tree_view.get_row_value(iterator, "filename")

    if not folder_path and not basename:
        # A user row, as with a double click
        return None

    search.select_results()
    num_files = len(search.selected_results)

    if not num_files:
        return None

    _current["search"] = search
    _current["folders"] = not basename

    # What the pointer carries, also the text shown under it
    text = _("%s files") % humanize(num_files) if num_files > 1 else (basename or folder_path)
    value = GObject.Value(GObject.TYPE_STRING, text)
    return Gdk.ContentProvider.new_for_value(value)


def _on_drag_end(*_args):
    _current.clear()


def add_drop_target(widget, on_dropped=None):
    """Lets a widget (the Transfers tab, the Downloads list) take dragged search results."""

    target = Gtk.DropTarget(actions=Gdk.DragAction.COPY)
    target.set_gtypes([GObject.TYPE_STRING])
    target.connect("accept", _on_accept)
    target.connect("drop", _on_drop, on_dropped)
    widget.add_controller(target)
    return target


def _on_accept(_target, _drop):
    return "search" in _current


def _on_drop(_target, _value, _pos_x, _pos_y, on_dropped):

    search = _current.get("search")

    if search is None or not search.__dict__:
        # The search tab was closed meanwhile
        return False

    if _current.get("folders"):
        search.on_download_folders()
    else:
        search.on_download_files()

    _current.clear()

    if on_dropped is not None:
        on_dropped()

    return True
