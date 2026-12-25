# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-FileCopyrightText: 2023-2026 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from gi.repository import GLib
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.gtkgui.application import GTK_API_VERSION
from pynicotine.gtkgui.widgets.accelerator import Accelerator
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import set_size_request_unscaled


class ComboBox:

    def __init__(self, container, label=None, has_entry=False, has_dropdown=True, has_entry_completion=True,
                 entry=None, visible=True, enable_arrow_keys=True, enable_word_completion=False,
                 items=None, item_selected_callback=None):

        self.widget = None
        self.dropdown = None
        self.entry = entry
        self._has_entry_completion = has_entry_completion
        self._enable_arrow_keys = enable_arrow_keys
        self._enable_word_completion = enable_word_completion
        self.sd_prefix_only = False
        self._item_selected_callback = item_selected_callback

        self._ids = {}
        self._positions = {}
        self._model = None
        self._entry_completion = None
        self._button = None
        self._popover = None
        self._search_entry = None
        self._list_view = None
        self._focus_controller = None
        self._is_popup_visible = False
        self._is_completion_popup_enabled = True
        self._is_updating_entry = False
        self._pointer_controller = None
        self._suggestions_model = None
        self._suggestion_position = None  # the row the arrows are on, in the filtered list
        self._typed_text = None  # what was typed, while the arrows go through the suggestions
        self._min_completion_key_length = 1
        self._search_delay = 150
        self._search_delay_timer = None
        self._entry_handlers = []
        self._selected_position = None
        self._position_offset = 0

        self._create_combobox(container, label, has_entry, has_entry_completion, has_dropdown)

        if items:
            self.freeze()

            for provided_item in items:
                if isinstance(provided_item, str):
                    item = provided_item
                    item_id = None
                else:
                    item, item_id = provided_item

                self.append(item, item_id)

            self.unfreeze()

        self.set_visible(visible)

    def destroy(self):

        if self._search_delay_timer is not None:
            GLib.source_remove(self._search_delay_timer)
            self._search_delay_timer = None

        if self._focus_controller is not None:
            self.entry.remove_controller(self._focus_controller)
            self._popover.remove_controller(self._pointer_controller)

        # The entry can still tell that its text or selection changed while it goes away (e.g. when Digsikah quits),
        # after this object has been emptied: that ended in the crash dialog
        for obj, handler_id in self._entry_handlers:
            obj.disconnect(handler_id)

        self.__dict__.clear()

    def _create_combobox_gtk4(self, container, label, has_entry, has_entry_completion, has_dropdown):

        self._model = Gtk.StringList()

        # Workaround for using GtkExpression in old PyGObject versions
        builder = Gtk.Builder.new_from_string("""<interface>
  <object class="GtkDropDown" id="dropdown">
    <property name="expression">
      <lookup type="GtkStringObject" name="string" />
    </property>
  </object>
</interface>""", -1)
        self.dropdown = self._button = builder.get_object("dropdown")
        self.dropdown.set_valign(Gtk.Align.CENTER)
        self.dropdown.set_model(self._model)

        list_factory = self.dropdown.get_factory()
        button_factory = None

        if not has_entry:
            button_factory = Gtk.SignalListItemFactory()

            button_factory.connect("setup", self._on_button_factory_setup_gtk4)
            button_factory.connect("bind", self._on_factory_bind_gtk4)

        self.dropdown.set_factory(button_factory)
        self.dropdown.set_list_factory(list_factory)

        self._popover = list(self.dropdown)[-1]
        self._popover.connect("notify::visible", self._on_dropdown_visible)

        try:
            scrollable = list(self._popover.get_child())[-1]
            self._list_view = scrollable.get_child()

        except AttributeError:
            pass

        if self._list_view is not None:
            self._list_view.connect("activate", self._on_item_selected)

            for accelerator in ("Tab", "<Shift>Tab"):
                Accelerator(accelerator, self._list_view, self._on_list_tab_accelerator_gtk4)

        if not has_entry:
            self.widget = self.dropdown

            if label:
                label.set_mnemonic_widget(self.widget)

            container.append(self.widget)
            return

        list_factory = Gtk.SignalListItemFactory()

        list_factory.connect("setup", self._on_entry_list_factory_setup_gtk4)
        list_factory.connect("bind", self._on_factory_bind_gtk4)

        self.dropdown.set_list_factory(list_factory)

        self.widget = Gtk.Box(valign=Gtk.Align.CENTER, visible=True)
        self._popover.connect("map", self._on_dropdown_map_gtk4)

        if self.entry is None:
            self.entry = Gtk.Entry(hexpand=True, width_chars=8, visible=True)

        if label:
            label.set_mnemonic_widget(self.entry)

        if has_entry_completion:
            entry_buffer = self.entry.get_buffer()
            self._entry_handlers = [
                (self.entry, self.entry.connect("activate", self._on_entry_activate_gtk4)),
                (entry_buffer, entry_buffer.connect("inserted-text", self._on_inserted_text_gtk4)),
                (entry_buffer, entry_buffer.connect_after("deleted-text", self._on_deleted_text_gtk4))
            ]

            # Of the entry and not of the box around it, that takes the focus after a click outside (sdclickaway)
            self._focus_controller = Gtk.EventControllerFocus()
            self._focus_controller.connect("leave", self._on_focus_leave_gtk4)
            self.entry.add_controller(self._focus_controller)

            self._pointer_controller = Gtk.EventControllerMotion()
            self._pointer_controller.connect("leave", self._on_pointer_leave_gtk4)
            self._popover.add_controller(self._pointer_controller)

            self.dropdown.set_enable_search(True)

            popover_container = self._popover.get_child()
            search_container = next(iter(popover_container))
            self._search_entry = next(iter(search_container))

            search_container.set_visible(False)

            for accelerator in ("Tab", "<Shift>Tab"):
                Accelerator(accelerator, self.entry, self._on_focus_out_gtk4)

            Accelerator("Escape", self.entry, self._on_escape_accelerator_gtk4)

            if self._enable_word_completion:
                for accelerator in ("Return", "KP_Enter"):
                    Accelerator(accelerator, self.entry, self._on_pick_word_accelerator_gtk4)

        self._button.set_sensitive(False)

        self.widget.append(self.entry)
        self.widget.append(self.dropdown)

        if has_dropdown:
            # Like WinUI's editable ComboBox, one field with the ⌄ inside it, at the end, without a box of its own; the
            # accent line of the focus goes under the whole field (CSS .sd-editable-combo)
            add_css_class(self.widget, "sd-editable-combo")
        else:
            toggle_button = next(iter(self.dropdown))
            toggle_button.set_visible(False)
            self.dropdown.set_size_request(width=1, height=-1)

        add_css_class(self.dropdown, "entry")
        add_css_class(self.dropdown, "raised")
        container.append(self.widget)

    def _create_combobox_gtk3(self, container, label, has_entry, has_entry_completion, has_dropdown):

        self.dropdown = self.widget = Gtk.ComboBoxText(has_entry=has_entry, valign=Gtk.Align.CENTER, visible=True)
        self._model = self.dropdown.get_model()

        self.dropdown.connect("scroll-event", self._on_button_scroll_event_gtk3)
        self.dropdown.connect("notify::active", self._on_item_selected)
        self.dropdown.connect("notify::popup-shown", self._on_dropdown_visible)

        if label:
            label.set_mnemonic_widget(self.widget)

        if not has_entry:
            for cell in self.dropdown.get_cells():
                cell.props.ellipsize = Pango.EllipsizeMode.END

            container.add(self.widget)
            return

        add_css_class(self.dropdown, "dropdown-scrollbar")

        if self.entry is None:
            self.entry = self.dropdown.get_child()
            self.entry.set_width_chars(8)
        else:
            self.dropdown.get_child().destroy()
            self.dropdown.add(self.entry)  # pylint: disable=no-member

        self._button = list(self.entry.get_parent())[-1]
        self._button.set_visible(has_dropdown)
        container.add(self.widget)

        if not has_entry_completion:
            return

        self._entry_completion = Gtk.EntryCompletion(
            inline_completion=False, inline_selection=False,
            popup_single_match=not self._enable_word_completion,
            model=self._model
        )
        self._entry_completion.set_text_column(0)
        self._entry_completion.set_match_func(self._on_entry_completion_find_match_gtk3)
        self._entry_completion.connect("match-selected", self._on_entry_completion_found_match_gtk3)

        self.entry.set_completion(self._entry_completion)

    def _create_combobox(self, container, label, has_entry, has_entry_completion, has_dropdown):

        if GTK_API_VERSION >= 4:
            self._create_combobox_gtk4(container, label, has_entry, has_entry_completion, has_dropdown)
        else:
            self._create_combobox_gtk3(container, label, has_entry, has_entry_completion, has_dropdown)

        if not has_entry:
            return

        Accelerator("Up", self.entry, self._on_entry_arrow_key_accelerator, "up")
        Accelerator("Down", self.entry, self._on_entry_arrow_key_accelerator, "down")

    def _set_entry_text(self, text):
        """Change the text from code. Only what the user types opens the list of suggestions."""

        self._typed_text = None
        self._replace_entry_text(text)
        self._hide_suggestions_gtk4()

    def _replace_entry_text(self, text):

        self._is_updating_entry = True

        try:
            self.entry.set_text(text)
        finally:
            self._is_updating_entry = False

    def is_updating_entry(self):
        """The text is changing from code, not typed."""
        return self._is_updating_entry

    def is_list_open(self):
        return self._popover is not None and self._popover.get_visible()

    def _restore_typed_text_gtk4(self):
        """The arrows left the list, or it was closed, without picking anything."""

        if self._typed_text is None:
            return

        text, self._typed_text = self._typed_text, None
        self._replace_entry_text(text)
        self.entry.set_position(-1)

    def _hide_suggestions_gtk4(self):

        if self._search_delay_timer is not None:
            GLib.source_remove(self._search_delay_timer)
            self._search_delay_timer = None

        # A list opened with the button closes by itself
        if self._popover is not None and self._popover.get_visible() and not self._popover.get_autohide():
            self._popover.set_visible(False)

    def _update_item_entry_text(self):
        """Set text entry text to the same value as selected item."""

        if GTK_API_VERSION >= 4:
            item = self.dropdown.get_selected_item()

            if item is None:
                return

            item_text = item.get_string()
            current_text = self.entry.get_text()

            current_word = current_text[:self.entry.get_position()].split(" ")[-1]

            if self._enable_word_completion and current_word.startswith("@") and not item_text.startswith("@"):
                item_text = "@" + item_text

            if self._enable_word_completion and " " in current_text:
                position = self.entry.get_position()
                prefix = " ".join(current_text[:position].split(" ")[:-1])
                suffix = " ".join(current_text[position:].split(" "))
                new_text = f"{prefix} {item_text}{suffix}"

                self._set_entry_text(new_text)
                self.entry.set_position(len(prefix) + len(item_text) + 1)
                return

            if current_text != item_text:
                self._set_entry_text(item_text)

        self.entry.set_position(-1)

    def _update_item_positions(self, start_position, added=False):

        if added:
            end_position = self.get_num_items() + 1
        else:
            end_position = self.get_num_items()

        new_ids = {}

        for position in range(start_position, end_position):
            if added:
                item_id = self._ids[position - 1]
            else:
                item_id = self._ids.pop(position + 1)

            new_ids[position] = item_id
            self._positions[item_id] = position

        self._ids.update(new_ids)

    # General #

    def freeze(self):
        """Called before inserting/deleting items, to avoid redundant UI updates."""

        if GTK_API_VERSION >= 4:
            self.dropdown.set_model(None)

    def unfreeze(self):
        """Called after items have been inserted/deleted, to enable UI updates."""

        if GTK_API_VERSION >= 4:
            self.dropdown.set_model(self._model)

    def insert(self, position, item, item_id=None):

        if item_id is None:
            item_id = item

        if item_id in self._positions:
            return

        last_position = self.get_num_items()

        if position == -1:
            position = last_position

        if GTK_API_VERSION >= 4:
            if last_position == position:
                self._model.append(item)
            else:
                num_removals = (last_position - position)
                inserted_items = [item] + [self._model.get_string(i) for i in range(position, last_position)]
                self._model.splice(position, num_removals, inserted_items)
        else:
            self.dropdown.insert_text(position, item)

        if self.entry and not self._positions:
            self._button.set_sensitive(True)

        self._update_item_positions(start_position=(position + 1), added=True)

        if self._selected_position is not None and position <= self._selected_position:
            self._position_offset += 1

        self._ids[position] = item_id
        self._positions[item_id] = position

    def append(self, item, item_id=None):
        self.insert(position=-1, item=item, item_id=item_id)

    def prepend(self, item, item_id=None):
        self.insert(position=0, item=item, item_id=item_id)

    def get_num_items(self):
        return len(self._positions)

    def get_selected_pos(self):

        if GTK_API_VERSION >= 4:
            return self.dropdown.get_selected()

        return self.dropdown.get_active()

    def get_selected_id(self):
        return self._ids.get(self.get_selected_pos())

    def get_text(self):

        if self.entry:
            return self.entry.get_text()

        return self.get_selected_id()

    def set_selected_pos(self, position):

        if position is None:
            return

        if self.get_selected_pos() == position:
            return

        if GTK_API_VERSION >= 4:
            self.dropdown.set_selected(position)
        else:
            self.dropdown.set_active(position)

    def set_selected_id(self, item_id):
        self.set_selected_pos(self._positions.get(item_id))

    def set_text(self, text):

        if self.entry:
            self._set_entry_text(text)
            return

        self.set_selected_id(text)

    def remove_pos(self, position):

        if position == -1:
            position = (self.get_num_items() - 1)

        item_id = self._ids.pop(position, None)

        if item_id is None:
            return

        if GTK_API_VERSION >= 4:
            self._model.remove(position)
        else:
            self.dropdown.remove(position)

        if self.entry and not self._ids:
            self._button.set_sensitive(False)

        # Update positions for items after the removed one
        self._positions.pop(item_id, None)
        self._update_item_positions(start_position=position)

        if self._selected_position is None:
            return

        if (self._selected_position + self._position_offset) >= len(self._positions):
            self._selected_position = len(self._positions) - 1
            self._position_offset = 0

        elif position < self._selected_position:
            self._position_offset -= 1

    def remove_id(self, item_id):
        position = self._positions.get(item_id)
        self.remove_pos(position)

    def clear(self):

        self._ids.clear()
        self._positions.clear()
        self._selected_position = None
        self._position_offset = 0

        if GTK_API_VERSION >= 4:
            self._model.splice(position=0, n_removals=self._model.get_n_items())
        else:
            self.dropdown.remove_all()

        if self.entry and self._button:
            self._button.set_sensitive(False)

    def grab_focus(self):

        if self.entry is not None:
            self.entry.grab_focus()

        self.widget.grab_focus()

    def set_completion_popup_enabled(self, enabled):

        self._is_completion_popup_enabled = enabled

        if self._entry_completion is not None:
            self._entry_completion.set_popup_completion(enabled)

    def set_completion_min_key_length(self, length):

        self._min_completion_key_length = length

        if self._entry_completion is not None:
            self._entry_completion.set_minimum_key_length(length)

    def set_visible(self, visible):
        self.widget.set_visible(visible)

    # Callbacks #

    def _on_button_scroll_event_gtk3(self, widget, event, *_args):
        """Prevent scrolling and pass scroll event to parent scrollable."""

        scrollable = widget.get_ancestor(Gtk.ScrolledWindow)

        if scrollable is not None:
            scrollable.event(event)

        return True

    def _on_entry_completion_find_match_gtk3(self, _completion, entry_text, iterator):

        if not entry_text:
            return False

        item_text = self._model.get_value(iterator, 0)

        if not item_text:
            return False

        item_text = item_text.lower()
        entry_text = entry_text.lower()

        if self._enable_word_completion:
            # Get word to the left of current position
            if " " in entry_text:
                position = self.entry.get_position()
                split_key = entry_text[:position].split(" ")[-1]
            else:
                split_key = entry_text

            if not split_key or len(split_key) < self._min_completion_key_length:
                return False

            if item_text != split_key and item_text.startswith(split_key):
                return True

        elif item_text != entry_text and item_text.startswith(entry_text):
            return True

        return False

    def _on_entry_completion_found_match_gtk3(self, _completion, _model, iterator):

        if not self._enable_word_completion:
            return False

        completion_value = self._model.get_value(iterator, 0)
        current_text = self.entry.get_text()

        if " " in current_text:
            position = self.entry.get_position()
            prefix = " ".join(current_text[:position].split(" ")[:-1])
            suffix = " ".join(current_text[position:].split(" "))
            new_text = f"{prefix} {completion_value}{suffix}"

            self.entry.set_text(new_text)
            self.entry.set_position(len(prefix) + len(completion_value) + 1)
            return True

        self.entry.set_text(completion_value)
        self.entry.set_position(-1)
        return True

    def _on_button_factory_setup_gtk4(self, _factory, list_item):
        list_item.set_child(
            Gtk.Label(ellipsize=Pango.EllipsizeMode.END, mnemonic_widget=self.widget, xalign=0))

    def _on_entry_list_factory_setup_gtk4(self, _factory, list_item):
        list_item.set_child(
            Gtk.Label(ellipsize=Pango.EllipsizeMode.END, xalign=0))

    def _on_factory_bind_gtk4(self, _factory, list_item):
        label = list_item.get_child()
        label.set_text(list_item.get_item().get_string())

    def _on_list_tab_accelerator_gtk4(self, *_args):
        # Disable focus move with Tab key
        return True

    def _on_changed_text_gtk4(self, position):

        if not self._has_entry_completion:
            return

        if self._is_updating_entry:
            return

        # A suggestion edited by hand is typed text too
        self._typed_text = None
        self._suggestion_position = None
        text = self.get_text()
        text_lower = text.lower()
        search_query = text
        show_popover = False

        if text:
            for item in self._ids.values():
                item_lower = item.lower()

                if self._enable_word_completion:
                    # Get word to the left of current position
                    if " " in text:
                        split_key = text[:position].split(" ")[-1]
                    else:
                        split_key = text

                    # The list only opens for "@name" and "/command", not for every word you type; "@vin" completes
                    # "vinil_bcn" too, keeping the @
                    if self.sd_prefix_only and not split_key.startswith(("@", "/")):
                        break

                    split_key = split_key.lower().removeprefix("@")

                    if not split_key or (not self.sd_prefix_only
                                         and len(split_key) < self._min_completion_key_length):
                        break

                    if item_lower == split_key or not item_lower.startswith(split_key):
                        continue

                    search_query = split_key
                    show_popover = self._is_completion_popup_enabled or self.sd_prefix_only

                elif item_lower != text_lower and item_lower.startswith(text_lower):
                    show_popover = (self._is_completion_popup_enabled and len(text) >= self._min_completion_key_length)

        # The matches are only offered in the list, as in WinUI's AutoSuggestBox. The field is never filled in with
        # them: Enter would then submit something that wasn't typed
        if self._search_delay_timer is not None:
            GLib.source_remove(self._search_delay_timer)
            self._search_delay_timer = None

        if show_popover:
            self._search_delay_timer = GLib.timeout_add(
                self._search_delay, self._on_search_changed_gtk4, search_query)
        else:
            self._popover.set_visible(False)

    def _on_inserted_text_gtk4(self, _entry, position, _chars, n_chars):
        self._on_changed_text_gtk4(position + n_chars)

    def _on_deleted_text_gtk4(self, _entry, position, *_args):
        self._on_changed_text_gtk4(position)

    def _on_search_changed_gtk4(self, search_query):

        self._search_delay_timer = None

        # Entry completion: reuse Gtk.DropDown's search entry for filtering
        self._search_entry.set_text(search_query)
        self._search_entry.emit("search-changed")

        # In the chat, Tab already completes a single match
        min_items = 2 if self._enable_word_completion else 1

        if self._list_view.get_model().get_n_items() < min_items:
            self._popover.set_visible(False)
            return

        if self._popover.get_visible():
            self._unselect_suggestions_gtk4()
            return

        self._selected_position = None
        self._position_offset = 0

        # The keyboard stays in the field, so you can go on typing at any time
        self._popover.set_autohide(False)
        self._list_view.set_can_focus(False)
        self._popover.set_visible(True)
        self._unselect_suggestions_gtk4()

    def _unselect_suggestions_gtk4(self):
        # No row is marked until the arrows reach it: Enter in the field doesn't use any of them
        self._suggestion_position = None
        list_model = self._list_view.get_model()

        if list_model is not self._suggestions_model:
            # Gtk.DropDown makes a new one each time its items are replaced
            self._suggestions_model = list_model
            list_model.set_autoselect(False)
            list_model.set_can_unselect(True)

        list_model.unselect_all()

    def _move_suggestion_gtk4(self, direction):
        """The arrows mark the next row while the keyboard stays in the field, which shows it, as in WinUI's
        AutoSuggestBox. Past either end of the list, the typed text is back."""

        list_model = self._list_view.get_model()
        num_items = list_model.get_n_items()
        position = self._suggestion_position

        if position is None:
            position = 0 if direction == "down" else num_items - 1
        else:
            position += 1 if direction == "down" else -1

        if not 0 <= position < num_items:
            self._restore_typed_text_gtk4()
            self._unselect_suggestions_gtk4()
            return

        self._suggestion_position = position
        list_model.select_item(position, unselect_rest=True)

        try:
            self._list_view.scroll_to(position, Gtk.ListScrollFlags.NONE)
        except AttributeError:
            # GTK <4.12
            pass

        if self._enable_word_completion:
            # In a message, the word is only put in when it's picked
            return

        if self._typed_text is None:
            self._typed_text = self.entry.get_text()

        self._replace_entry_text(list_model.get_item(position).get_string())
        self.entry.set_position(-1)

    def _on_pick_word_accelerator_gtk4(self, *_args):
        """Enter puts in the word the arrows are on, instead of sending the message."""

        if (self._suggestion_position is None or not self._popover.get_visible() or self._popover.get_autohide()):
            return False

        item = self._list_view.get_model().get_item(self._suggestion_position)
        self._hide_suggestions_gtk4()

        if item is None:
            return False

        self.set_selected_id(item.get_string())
        self._update_item_entry_text()
        return True

    def _on_escape_accelerator_gtk4(self, *_args):

        if not self._popover.get_visible() or self._popover.get_autohide():
            return False

        self._hide_suggestions_gtk4()
        return True

    def _on_entry_activate_gtk4(self, *_args):
        # Enter submits what the field shows: the typed text, or the suggestion the arrows are on. A list still
        # waiting to open would cover the result
        self._typed_text = None
        self._hide_suggestions_gtk4()

    def _on_focus_out_gtk4(self, *_args):

        is_visible = self._popover.get_visible()
        self._hide_suggestions_gtk4()

        return is_visible

    def _on_focus_leave_gtk4(self, *_args):

        if self._pointer_controller.contains_pointer():
            # On Windows, a click on the list takes the focus of the window: closing now would lose the click
            return

        self._hide_suggestions_gtk4()

    def _on_pointer_leave_gtk4(self, *_args):
        # The focus may have gone while the pointer was on the list
        if not self._focus_controller.contains_focus():
            self._hide_suggestions_gtk4()

    def _on_dropdown_map_gtk4(self, *_args):

        # Align dropdown with entry and button
        popover_content = next(iter(self._popover))
        container_width = self.entry.get_parent().get_width()
        button_width = self._button.get_width()

        # Without its button, the dropdown is a thin line in the middle of the field: the list goes under the field
        container = self.entry.get_parent()
        _is_computed, entry_bounds = self.entry.compute_bounds(container)
        _is_computed, dropdown_bounds = self.dropdown.compute_bounds(container)
        y_offset = ((entry_bounds.get_y() + entry_bounds.get_height())
                    - (dropdown_bounds.get_y() + dropdown_bounds.get_height()))

        self._popover.set_offset(x_offset=-container_width + button_width, y_offset=max(0, round(y_offset)))
        set_size_request_unscaled(popover_content, container_width, -1)  # measured: already scaled

    def _on_dropdown_visible_gtk4(self, *_args):

        if self._list_view is None or self._selected_position is None:
            return

        new_position = (self._selected_position + self._position_offset)

        try:
            self._list_view.scroll_to(new_position, Gtk.ListScrollFlags.FOCUS | Gtk.ListScrollFlags.SELECT)

        except AttributeError:
            # Workaround for GTK <4.12 versions without scroll_to()
            direction = Gtk.DirectionType.TAB_FORWARD if self._position_offset >= 0 else Gtk.DirectionType.TAB_BACKWARD

            for _ in range(abs(self._position_offset)):
                self._list_view.child_focus(direction)

            self._list_view.get_model().select_item(new_position, unselect_rest=True)

        self._selected_position = None
        self._position_offset = 0

    def _on_entry_arrow_key_accelerator(self, _entry, _unused, direction):

        if GTK_API_VERSION >= 4 and self._popover.get_visible():
            self._move_suggestion_gtk4(direction)
            return True

        if not self._enable_arrow_keys:
            return True

        if not self._positions:
            return False

        # Cycle between items when pressing arrow keys inside text entry
        if GTK_API_VERSION >= 4:
            text = self.get_text()
            current_position = self._positions.get(text, -1)

            if text and current_position == -1:
                # Text of your own isn't replaced with an item of the list
                return True

            if direction == "up":
                new_position = max(0, current_position - 1)
            else:
                new_position = min(current_position + 1, len(self._positions) - 1)

            self.set_selected_pos(new_position)
            self._update_item_entry_text()
            return True

        return False

    def _on_select_callback_status(self, enabled):
        self._is_popup_visible = enabled

    def _on_dropdown_visible(self, widget, param):

        visible = widget.get_property(param.name)

        # Only enable item selection callback when an item is selected from the UI
        GLib.idle_add(self._on_select_callback_status, visible, priority=GLib.PRIORITY_HIGH_IDLE)

        if not visible:
            if self._typed_text is not None:
                self._restore_typed_text_gtk4()

            self._suggestion_position = None

            if self._list_view is not None:
                self._list_view.set_can_focus(True)
                self._selected_position = self._list_view.get_model().get_selection().get_nth(0)

            if self._popover is not None:
                self._popover.set_autohide(True)

            return

        if self.entry is not None:
            text = self.get_text()

            if text:
                self.set_selected_id(text)

        if GTK_API_VERSION >= 4:
            self._on_dropdown_visible_gtk4()

    def _on_item_selected(self, *_args):

        selected_id = self.get_selected_id()

        if selected_id is None:
            return

        if self.entry is not None:
            # Update text entry with text from the selected item
            self._update_item_entry_text()

        if not self._is_popup_visible:
            return

        if self.entry is not None:
            self.entry.grab_focus_without_selecting()

        if self._item_selected_callback is not None:
            self._item_selected_callback(self, selected_id)
