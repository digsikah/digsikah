# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

# pylint: disable=protected-access

import gc
import os
import time
import weakref

from types import SimpleNamespace
from unittest import TestCase
from unittest import skipIf
from unittest.mock import patch


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"), "Widgets need a display")
class ReleaseTest(TestCase):
    """What you close gives its memory back, also when something inside it knows the page it's in."""

    def setUp(self):

        import gi
        gi.require_version("Gtk", "4.0")

    @staticmethod
    def settle():

        from gi.repository import GLib

        for _round in range(50):
            GLib.MainContext.default().iteration(False)

        gc.collect()
        gc.collect()

    def test_a_page_whose_text_scrolls_it(self):

        from gi.repository import Gtk
        from pynicotine.gtkgui.widgets.accelerator import Accelerator
        from pynicotine.gtkgui.widgets.sdrelease import release_page

        def create_page():

            page = Gtk.ScrolledWindow()
            box = Gtk.Box()
            button = Gtk.Button(label="Up")
            controller = Gtk.EventControllerKey()
            controller.connect("key-pressed", lambda *_args: page.get_vadjustment().set_value(0))
            box.add_controller(controller)
            button.connect("clicked", lambda *_args: page.get_vadjustment().set_value(0))
            Accelerator("Home", box, lambda *_args: page.get_vadjustment().set_value(0))
            box.append(button)
            page.set_child(box)
            return page

        page = create_page()
        references = [weakref.ref(widget) for widget in (page, page.get_child(), page.get_child().get_first_child())]
        release_page(page)
        del page
        self.settle()

        self.assertEqual([reference() for reference in references], [None] * 3)

    def test_a_page_shown_again_stays_whole(self):

        from gi.repository import Gtk
        from pynicotine.gtkgui.widgets.sdrelease import release_page

        page = Gtk.Box()
        page.append(Gtk.Label(label="Still here"))
        window = Gtk.Window()
        self.addCleanup(window.destroy)

        release_page(page)
        window.set_child(page)
        self.settle()

        self.assertIsNotNone(page.get_first_child())

    def test_text_with_the_menu_of_its_right_click(self):
        """GTK frees the menu (Copy, Select All) with its text. Taken out before, it was freed twice: the program closed
        a while after you closed the page."""

        from gi.repository import Gtk
        from pynicotine.gtkgui.widgets.sdrelease import release_page

        window = Gtk.Window(default_width=200, default_height=200)
        self.addCleanup(window.destroy)
        window.present()

        for widget in (Gtk.Label(label="Some text", selectable=True), Gtk.Text(text="Some text"),
                       Gtk.LinkButton(uri="https://example.org", label="Some text")):
            page = Gtk.Box()
            page.append(widget)
            window.set_child(page)
            self.settle()
            widget.activate_action("menu.popup", None)
            self.settle()
            menu = widget.get_last_child()
            self.assertIsInstance(menu, Gtk.PopoverMenu)

            window.set_child(None)
            release_page(page)
            self.settle()

            self.assertIsNone(widget.get_parent())
            self.assertIs(menu.get_parent(), widget)

    def test_a_closed_list(self):

        from gi.repository import Gtk
        from pynicotine.gtkgui.widgets.columnview import LIVE_COLUMN_VIEWS
        from pynicotine.gtkgui.widgets.columnview import ColumnTreeView
        from pynicotine.gtkgui.widgets.sdrelease import release_page

        window = Gtk.Window(default_width=300, default_height=300)
        self.addCleanup(window.destroy)
        window.present()

        def create_list():

            scrolled = Gtk.ScrolledWindow()
            window.set_child(scrolled)
            view = ColumnTreeView(window, parent=scrolled, has_tree=True, columns={
                "name": {"column_type": "text", "title": "Name", "default_sort_type": "ascending"},
                "id": {"data_type": str, "iterator_key": True, "column_type": "text", "title": "Id"}})
            parent = view.add_row(["Folder", "folder"])
            view.add_row(["File", "file"], parent_iterator=parent)
            view.expand_all_rows()
            return view, scrolled

        view, scrolled = create_list()
        self.settle()
        references = [weakref.ref(item) for item in (
            view, view.widget, view.iterators["folder"], view.iterators["file"])]

        window.set_child(None)
        view.destroy()
        release_page(scrolled)
        self.assertNotIn(view, LIVE_COLUMN_VIEWS)
        del view, scrolled

        # GTK lets go of a list some frames later, more of them on a busy computer
        end_time = time.monotonic() + 5

        while any(reference() for reference in references) and time.monotonic() < end_time:
            self.settle()
            time.sleep(0.02)

        self.assertEqual([reference() for reference in references], [None] * 4)

    def test_people_who_come_and_go(self):
        """Each row taken out of a list left its key: hours in a busy room are thousands of them."""

        from gi.repository import Gio
        from gi.repository import Gtk
        from pynicotine.gtkgui.widgets.treeview import TreeView

        window = SimpleNamespace(application=Gio.SimpleActionGroup())
        view = TreeView(window, parent=Gtk.ScrolledWindow(), columns={
            "user": {"column_type": "text", "title": "User", "iterator_key": True}})

        for _round in range(5):
            view.add_row(["anna"])
            view.remove_row(view.iterators["anna"])

        view.add_row(["anna"])
        self.assertEqual(list(view._iterator_keys.values()), ["anna"])

    def test_covers_of_the_collection(self):
        """Each time the list was made again, all its covers stayed in memory: 30 MB in a while of going around."""

        from gi.repository import Gtk
        from pynicotine.gtkgui.sdcollectionpage import CollectionPage
        from pynicotine.gtkgui.sdcollectionpage import CollectionRow

        class Cell(Gtk.Button):

            def __init__(self):
                super().__init__()
                self.connect("clicked", lambda *_args: self.get_label())
                self.menu = self.on_menu
                click = Gtk.GestureClick()
                click.connect("pressed", lambda *_args: self.on_menu())
                self.add_controller(click)

            def on_menu(self):
                pass

        cells = []

        def create_cell(_kind, _size):
            cell = Cell()
            cells.append(weakref.ref(cell))
            return cell

        list_item = SimpleNamespace(set_activatable=lambda _is: None, set_focusable=lambda _is: None,
                                    set_child=lambda _child: None)
        CollectionPage._setup_row(SimpleNamespace(create_cell=create_cell), None, list_item)
        row = list_item.sd_row
        self.assertIsInstance(row, CollectionRow)

        # Fewer columns, then something else, then the list is made again
        row._set_shape(("albums", 6, 100))
        row.cells[0].set_size = lambda _size: None
        row.cells[1].set_size = lambda _size: None
        row._set_shape(("albums", 2, 100))
        self.settle()
        self.assertEqual(sum(cell() is not None for cell in cells), 2)

        row._set_shape(("songs", 3, 100))
        self.settle()
        self.assertEqual(sum(cell() is not None for cell in cells), 3)

        row = None
        CollectionPage._tear_down_row(None, list_item)
        self.settle()
        self.assertEqual(sum(cell() is not None for cell in cells), 0)

    def test_cover_that_was_appearing(self):
        """A cover and the movement it appeared with knew each other: every one that you ever saw stayed in memory."""

        from gi.repository import Gdk
        from gi.repository import GLib
        from gi.repository import Gtk
        from pynicotine.gtkgui.sdstatspage import Cover

        texture = Gdk.MemoryTexture.new(1, 1, Gdk.MemoryFormat.R8G8B8, GLib.Bytes.new(b"abc"), 3)
        box = Gtk.Box()
        window = Gtk.Window(child=box, default_width=200, default_height=200)
        window.present()
        references = []

        for number in range(4):
            cover = Cover(100)
            box.append(cover)
            cover.key = ("test", number)
            cover._on_read((texture, texture))
            references += [weakref.ref(cover), weakref.ref(cover.picture)]
            self.assertLess(cover.picture.get_opacity(), 1)

            if number % 2:
                end_time = time.monotonic() + 2

                while time.monotonic() < end_time and cover.picture.get_opacity() < 1:
                    self.settle()
                    time.sleep(0.01)

                self.assertEqual(cover.picture.get_opacity(), 1)

            box.remove(cover)
            cover = None

        self.settle()
        window.destroy()
        self.settle()
        self.assertEqual([reference() for reference in references], [None] * 8)

    def test_the_bar_of_a_wish(self):
        """Its menu ··· knew the search it was in, and each closed search stayed with all its lists."""

        from gi.repository import Gio
        from pynicotine.gtkgui.wishes import WishBar
        from pynicotine.gtkgui.widgets.sdrelease import release_page

        class Page:
            window = None

        application = Gio.SimpleActionGroup()  # it stays, with the commands of the menus
        page = Page()
        page.window = SimpleNamespace(application=application)
        wish_bar = WishBar(page)
        reference = weakref.ref(page)
        wish_bar.destroy()
        release_page(wish_bar.widget)
        del page, wish_bar
        self.settle()

        self.assertIsNone(reference())

    def test_the_start_of_search(self):
        """A new one is made each time you close the last search."""

        from gi.repository import Gtk
        from pynicotine.gtkgui.search import Searches

        def create_page():

            page = Gtk.Box()
            button = Gtk.Button()
            button.connect("clicked", lambda *_args: page.get_first_child())
            page.append(button)
            return page

        page = create_page()
        searches = SimpleNamespace(sd_new_search_page=page, _sd_after_last_tab_closed=lambda: False)
        reference = weakref.ref(page)

        Searches._sd_on_page_removed(searches, None, page, 0)
        self.assertIsNone(searches.sd_new_search_page)
        del page
        self.settle()

        self.assertIsNone(reference())

    def test_while_a_list_fills_itself(self):
        """Nobody else collects any more, so it can't wait until there's nothing left to do."""

        from gi.repository import GLib
        from pynicotine import sdgc
        from pynicotine.gtkgui.widgets import sdturns

        class Page:
            def __init__(self):
                self.page = self

        def fill():
            time.sleep(0.001)
            return GLib.SOURCE_CONTINUE

        def stop():

            sdturns.uninstall()
            GLib.source_remove(source_id)
            gc.enable()

        with (patch.object(sdturns, "COLLECT_INTERVAL", 1), patch.object(sdgc, "MANY_NEW_BLOCKS", 0),
              patch.object(sdgc._State, "num_blocks", 0), patch.object(sdgc._State, "is_only_here", False)):
            source_id = GLib.idle_add(fill)
            self.addCleanup(stop)
            sdturns.install()
            reference = weakref.ref(Page())
            end_time = time.monotonic() + 15

            while reference() is not None and time.monotonic() < end_time:
                GLib.MainContext.default().iteration(True)

        self.assertIsNone(reference())

    def wait_until_freed(self, references):

        end_time = time.monotonic() + 5

        while any(reference() is not None for reference in references) and time.monotonic() < end_time:
            self.settle()
            time.sleep(0.02)

        self.assertEqual([reference() for reference in references], [None] * len(references))

    def test_a_page_made_from_a_ui_file(self):
        """PyGObject never frees the functions it gives to a Gtk.Builder: they had the page."""

        from pynicotine.gtkgui.widgets import ui

        class Page:

            clicks = 0

            def __init__(self):
                self.button, = ui.load(scope=self, path="test.ui")

            def on_click(self, *_args):
                Page.clicks += 1

        content = ('<interface><object class="GtkButton" id="button">'
                   '<signal name="clicked" handler="on_click"/></object></interface>')

        with patch.dict(ui.ui_data, {"test.ui": content}):
            page = Page()

        page.button.emit("clicked")
        self.assertEqual(Page.clicks, 1)

        button = page.button
        reference = weakref.ref(page)
        del page
        self.wait_until_freed([reference])
        button.emit("clicked")
        self.assertEqual(Page.clicks, 1)

    def test_a_folder_taken_out_of_a_list(self):
        """It has its files, and each file has it: closing the list later didn't free them."""

        from gi.repository import Gtk
        from pynicotine.gtkgui.widgets.columnview import ColumnTreeView

        window = Gtk.Window(default_width=300, default_height=300)
        self.addCleanup(window.destroy)
        scrolled = Gtk.ScrolledWindow()
        window.set_child(scrolled)
        window.present()
        view = ColumnTreeView(window, parent=scrolled, has_tree=True, columns={
            "name": {"column_type": "text", "title": "Name", "default_sort_type": "ascending"},
            "id": {"data_type": str, "iterator_key": True, "column_type": "text", "title": "Id"}})
        self.addCleanup(view.destroy)

        def add_folder():

            parent = view.add_row(["Folder", "folder"])
            view.add_row(["File", "file"], parent_iterator=parent)
            view.expand_all_rows()
            self.settle()
            return [weakref.ref(view.iterators[key]) for key in ("folder", "file")]

        for is_cleared_at_once in (False, True):
            with self.subTest(is_cleared_at_once=is_cleared_at_once):
                references = add_folder()
                view.remove_row(view.iterators["folder"])

                if is_cleared_at_once:
                    view.clear()

                self.wait_until_freed(references)

    def test_the_menu_that_groups_a_list(self):

        from gi.repository import Gtk
        from pynicotine.gtkgui.widgets.treeview import create_grouping_menu
        from pynicotine.gtkgui.widgets.treeview import remove_grouping_menu

        widget = Gtk.ApplicationWindow()
        self.addCleanup(widget.destroy)
        window = SimpleNamespace(widget=widget, add_action=widget.add_action)
        menu = create_grouping_menu(window, "ungrouped", lambda *_args: None)
        self.assertEqual(len(widget.list_actions()), 1)

        remove_grouping_menu(window, menu)
        self.assertEqual(widget.list_actions(), [])

    def test_the_list_of_history(self):

        from gi.repository import Gtk
        from pynicotine.gtkgui.sdhistorylist import HistoryList
        from pynicotine.gtkgui.widgets.sdrelease import release_page

        window = Gtk.Window(default_width=900, default_height=400)
        self.addCleanup(window.destroy)
        window.present()

        for name in ("sdhistorylist.is_banned", "sdusers.update_banned_name", "sdusers.update_banned_mark"):
            patcher = patch(f"pynicotine.gtkgui.{name}", return_value=False)
            patcher.start()
            self.addCleanup(patcher.stop)

        rows = [{"username": "anna", "virtual_path": f"Music\\Album {number // 3}\\{number}.flac", "size": 1000,
                 "finished_at": 1000 - number, "result": "done"} for number in range(9)]

        for is_shown in (True, False):
            with self.subTest(is_shown=is_shown):
                history_list = HistoryList(
                    SimpleNamespace(window=SimpleNamespace(widget=window)), rows, False,
                    describe_result=lambda _row: ("Done", "ok", "sd-checkmark-symbolic"), format_when=str,
                    get_file_text=str, setup_name=lambda _label: None)
                history_list.update(lambda _row: True, lambda _row: True, is_searching=False)

                if is_shown:
                    window.set_child(history_list)

                    while not history_list._labels:
                        self.settle()

                references = [weakref.ref(item) for item in (
                    history_list, history_list.view, *(label.sd_cell_child for label in history_list._labels))]
                window.set_child(None)
                release_page(history_list)
                del history_list
                self.wait_until_freed(references)
