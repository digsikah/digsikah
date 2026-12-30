# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Profile picture: the editor of the picture others see in your profile. Like Your info › Choose a file in Windows
11 Settings: the picture under a circle, the shape of the profile, to move and zoom, and a square copy of at most
512 × 512 pixels is saved."""

import os
import tempfile

from gi.repository import Gdk
from gi.repository import GdkPixbuf
from gi.repository import GLib
from gi.repository import Graphene
from gi.repository import Gsk
from gi.repository import Gtk

from pynicotine import sdprofilepicture
from pynicotine.config import config
from pynicotine.core import core
from pynicotine.gtkgui.widgets.dialogs import Dialog
from pynicotine.gtkgui.widgets.dialogs import SD_DIALOG_MARGIN
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_box
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_finish
from pynicotine.gtkgui.widgets.dialogs import MessageDialog
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_grab_cursor
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.logfacility import log

WORK_SIDE = 2400   # bigger photos are reduced first: enough for 512 px at the biggest zoom
CROP_SIZE = 320
ZOOM_STEP = 1.2


def load_picture(file_path):
    """The picture upright (camera photos carry their rotation apart) and not huge, or None."""

    try:
        pixbuf = GdkPixbuf.Pixbuf.new_from_file(file_path)
    except GLib.Error as error:
        log.add_debug("Cannot open picture %s: %s", (file_path, error))
        return None

    return _prepare_picture(pixbuf)


def read_picture(data):
    """As load_picture, from the bytes of an image."""

    loader = GdkPixbuf.PixbufLoader()

    try:
        loader.write(data)
        loader.close()
    except GLib.Error as error:
        log.add_debug("Cannot open a picture: %s", error)
        return None

    pixbuf = loader.get_pixbuf()
    return _prepare_picture(pixbuf) if pixbuf is not None else None


def _prepare_picture(pixbuf):

    pixbuf = pixbuf.apply_embedded_orientation() or pixbuf
    width, height = pixbuf.get_width(), pixbuf.get_height()
    scale = min(1.0, WORK_SIDE / max(width, height))

    if scale < 1.0:
        pixbuf = pixbuf.scale_simple(max(1, round(width * scale)), max(1, round(height * scale)),
                                     GdkPixbuf.InterpType.HYPER)
    return pixbuf


class PictureFrame(Gtk.Widget):
    """The place of the picture in a profile: a circle of 128 px (Fluent's biggest PersonPicture), centred over the
    name. The circle of the editor gives the same part."""

    __gtype_name__ = "DigsikahPictureFrame"
    SIZE = 128

    def __init__(self, child, size=SIZE):

        super().__init__(hexpand=False, halign=Gtk.Align.START, overflow=Gtk.Overflow.HIDDEN)
        self.size = size
        self.child = child
        child.set_parent(self)
        self.add_css_class("sd-profile-picture-frame")

    def do_measure(self, _orientation, _for_size):

        # In px of the .ui scale, as the rest of the profile (install_px_scaling() doesn't reach a widget's measure)
        from pynicotine.gtkgui.widgets.theme import get_ui_scale  # pylint: disable=import-outside-toplevel

        size = round(self.size * get_ui_scale())
        return size, size, -1, -1

    def do_size_allocate(self, width, height, _baseline):

        self.child.measure(Gtk.Orientation.HORIZONTAL, -1)
        self.child.measure(Gtk.Orientation.VERTICAL, -1)
        self.child.allocate(width, height, -1, None)

    def do_dispose(self):

        if self.child is not None:
            self.child.unparent()
            self.child = None


class CropArea(Gtk.Widget):
    """The picture fills a square, the part that is saved, whatever its shape. On top, the circle Digsikah shows,
    with the corners darkened but in sight: other programs show them. Made of widgets (no cairo on Windows): the
    picture and the circle, whose shadow darkens the corners, placed in do_size_allocate."""

    __gtype_name__ = "DigsikahCropArea"

    def __init__(self, on_changed, size=CROP_SIZE):

        super().__init__(focusable=True, overflow=Gtk.Overflow.HIDDEN, halign=Gtk.Align.CENTER,
                         tooltip_text=_("Drag to move the picture. Use the mouse wheel to zoom."))
        add_css_class(self, "sd-crop-area")
        self.on_changed = on_changed
        self.size = size
        self.pixbuf = None
        self.zoom = 1.0
        self.center_x = self.center_y = 0.0
        self.drag_center = None

        # What is pressed is the area itself: while a button is held, GTK looks at no other cursor than its own
        self.picture = Gtk.Picture(can_target=False, can_shrink=True, content_fit=Gtk.ContentFit.FILL)
        self.picture.set_parent(self)

        self.frame = Gtk.Box(can_target=False)
        add_css_class(self.frame, "sd-crop-frame")
        self.frame.set_parent(self)

        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", self.on_drag_begin)
        drag.connect("drag-update", self.on_drag_update)
        drag.connect("drag-end", self.on_drag_end)
        self.add_controller(drag)

        scroll = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.VERTICAL)
        scroll.connect("scroll", self.on_scroll)
        self.add_controller(scroll)

        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self.on_key_pressed)
        self.add_controller(keys)

        self.set_cursor(get_grab_cursor())

    def set_pixbuf(self, pixbuf, crop=None):

        zoom, center_x, center_y = crop or (1.0, 0.5, 0.5)
        self.pixbuf = pixbuf
        self.zoom = min(max(float(zoom), 1.0), sdprofilepicture.MAX_ZOOM)
        self.center_x = pixbuf.get_width() * float(center_x)
        self.center_y = pixbuf.get_height() * float(center_y)
        self.picture.set_paintable(Gdk.Texture.new_for_pixbuf(pixbuf))
        self._changed()

    def set_zoom(self, zoom):

        zoom = min(max(zoom, 1.0), sdprofilepicture.MAX_ZOOM)

        if abs(zoom - self.zoom) > 0.0001:
            self.zoom = zoom
            self._changed()

    def get_placement(self):
        """(zoom, centre from 0 to 1), as set_pixbuf() takes it."""
        return (round(self.zoom, 3), round(self.center_x / self.pixbuf.get_width(), 4),
                round(self.center_y / self.pixbuf.get_height(), 4))

    def get_crop(self):
        return sdprofilepicture.crop_rectangle(self.pixbuf.get_width(), self.pixbuf.get_height(),
                                               self.zoom, self.center_x, self.center_y)

    def _changed(self):

        if self.pixbuf is None:
            return

        # Keep the centre where the frame stays inside the picture
        x, y, width, height = self.get_crop()
        self.center_x = x + width / 2
        self.center_y = y + height / 2
        self.queue_allocate()
        self.on_changed()

    def _get_scale(self):
        """View pixels per image pixel."""

        _x, _y, crop_width, _crop_height = self.get_crop()
        return self.get_width() / crop_width

    def do_measure(self, _orientation, _for_size):

        from pynicotine.gtkgui.widgets.theme import get_ui_scale  # pylint: disable=import-outside-toplevel

        size = round(self.size * get_ui_scale())
        return size, size, -1, -1

    @staticmethod
    def _place(widget, x, y, width, height):

        widget.measure(Gtk.Orientation.HORIZONTAL, -1)
        widget.measure(Gtk.Orientation.VERTICAL, -1)
        point = Graphene.Point()
        point.x = round(x)
        point.y = round(y)
        widget.allocate(max(0, round(x + width) - round(x)), max(0, round(y + height) - round(y)), -1,
                        Gsk.Transform().translate(point))

    def do_size_allocate(self, width, height, _baseline):

        if self.pixbuf is not None:
            x, y, crop_width, _crop_height = self.get_crop()
            scale = width / crop_width
            self._place(self.picture, -x * scale, -y * scale,
                        self.pixbuf.get_width() * scale, self.pixbuf.get_height() * scale)
        else:
            self._place(self.picture, 0, 0, 0, 0)

        self._place(self.frame, 0, 0, width, height)

    def do_dispose(self):

        while (child := self.get_first_child()) is not None:
            child.unparent()

    def move_by(self, delta_x, delta_y):
        """Move the picture by view pixels (the circle stays still)."""

        if self.pixbuf is None:
            return

        scale = self._get_scale()
        self.center_x -= delta_x / scale
        self.center_y -= delta_y / scale
        self._changed()

    def on_drag_begin(self, *_args):

        self.grab_focus()
        self.drag_center = (self.center_x, self.center_y)
        self.set_cursor(get_grab_cursor(is_grabbing=True))

    def on_drag_update(self, _gesture, offset_x, offset_y):

        if self.drag_center is None or self.pixbuf is None:
            return

        scale = self._get_scale()
        self.center_x = self.drag_center[0] - (offset_x / scale)
        self.center_y = self.drag_center[1] - (offset_y / scale)
        self._changed()

    def on_drag_end(self, *_args):

        self.drag_center = None
        self.set_cursor(get_grab_cursor())

    def on_scroll(self, _controller, _delta_x, delta_y):

        self.set_zoom(self.zoom * (0.9 if delta_y > 0 else 1.1))
        return True

    def on_key_pressed(self, _controller, keyval, _keycode, _state):

        step = 10
        moves = {
            Gdk.KEY_Left: (step, 0), Gdk.KEY_Right: (-step, 0),
            Gdk.KEY_Up: (0, step), Gdk.KEY_Down: (0, -step)
        }

        if keyval in moves:
            self.move_by(*moves[keyval])
            return True

        if keyval in (Gdk.KEY_plus, Gdk.KEY_KP_Add, Gdk.KEY_equal):
            self.set_zoom(self.zoom * 1.1)
            return True

        if keyval in (Gdk.KEY_minus, Gdk.KEY_KP_Subtract):
            self.set_zoom(self.zoom / 1.1)
            return True

        return False


def create_icon_button(icon_name, text, on_clicked):

    button = Gtk.Button(icon_name=icon_name, tooltip_text=text, valign=Gtk.Align.CENTER)
    add_css_class(button, "flat")
    add_css_class(button, "sd-icon-button")
    set_name(button, text)
    button.connect("clicked", on_clicked)
    return button


class CropEditor(Gtk.Box):
    """The picture with its circle and, in one row under it, the zoom. More buttons can go in tools."""

    __gtype_name__ = "DigsikahCropEditor"

    def __init__(self, on_changed=None, size=CROP_SIZE):

        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.on_changed = on_changed
        self.is_updating = False
        self.crop_area = CropArea(self.on_crop_changed, size)
        self.append(self.crop_area)

        self.zoom_out_button = create_icon_button(
            "sd-subtract-symbolic", _("Zoom out"), lambda *_args: self.on_zoom_step(1 / ZOOM_STEP))
        self.zoom_in_button = create_icon_button(
            "sd-add-symbolic", _("Zoom in"), lambda *_args: self.on_zoom_step(ZOOM_STEP))
        self.zoom_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 1.0, sdprofilepicture.MAX_ZOOM, 0.05)
        self.zoom_scale.set_draw_value(False)
        self.zoom_scale.set_hexpand(True)
        self.zoom_scale.update_property([Gtk.AccessibleProperty.LABEL], [_("Zoom")])
        self.zoom_scale.connect("value-changed", self.on_zoom_changed)

        self.tools = Gtk.Box(spacing=4)
        add_css_class(self.tools, "sd-crop-tools")

        for widget in (self.zoom_out_button, self.zoom_scale, self.zoom_in_button):
            self.tools.append(widget)

        self.append(self.tools)

    def on_crop_changed(self):

        self.zoom_out_button.set_sensitive(self.crop_area.zoom > 1.0)
        self.zoom_in_button.set_sensitive(self.crop_area.zoom < sdprofilepicture.MAX_ZOOM)

        if not self.is_updating:
            self.is_updating = True
            self.zoom_scale.set_value(self.crop_area.zoom)
            self.is_updating = False

        if self.on_changed is not None:
            self.on_changed()

    def on_zoom_changed(self, scale):

        if not self.is_updating:
            self.is_updating = True
            self.crop_area.set_zoom(scale.get_value())
            self.is_updating = False

    def on_zoom_step(self, factor):
        self.crop_area.set_zoom(self.crop_area.zoom * factor)


class PictureDialog(Dialog):
    """store: where the picture is kept, sdprofilepicture or an ArtistPicture."""

    def __init__(self, application, pixbuf, source_path, on_done, store=sdprofilepicture):

        self.store = store
        self.is_profile = store is sdprofilepicture
        self.source_path = None
        self.on_done = on_done
        self.has_picture = bool(store.get_source_path())

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)

        # Always two lines, so the dialog keeps its height: the second one gives way to the warning
        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.text_label = Gtk.Label(xalign=0, wrap=True)
        self.note_label = Gtk.Label(xalign=0, wrap=True)
        text_box.append(self.text_label)
        text_box.append(self.note_label)
        box.append(text_box)

        self.editor = self._create_editor()
        self.crop_area = self.editor.crop_area
        self.stack = Gtk.Stack(hhomogeneous=True, vhomogeneous=True)
        self.stack.add_named(self.editor, "picture")
        self.stack.add_named(self._create_empty_page(), "empty")
        box.append(self.stack)

        self.save_button = Gtk.Button(label=_("_Save"), use_underline=True)
        add_css_class(self.save_button, "suggested-action")
        self.save_button.connect("clicked", self.on_save)

        cancel_button = Gtk.Button(label=_("Cancel"))
        cancel_button.connect("clicked", lambda *_args: self.close())

        title = _("Profile picture") if self.is_profile else _("Artist picture")

        # The main button first, in the accent colour, and cancelling last, on the right
        super().__init__(
            application=application,
            content_box=sd_content_dialog_box(title, box, (self.save_button, cancel_button)),
            default_button=self.save_button,
            title=title,
            width=CROP_SIZE + (2 * SD_DIALOG_MARGIN),
            resizable=False
        )
        sd_content_dialog_finish(self)

        self.show_picture(pixbuf, source_path)

    def _create_editor(self):
        """The picture and, in one row under it, everything that is done to it."""

        editor = CropEditor(self.on_crop_changed)
        choose_button = create_icon_button(
            "sd-fl-image-symbolic", _("Choose another picture…"), self.on_choose_another)
        choose_button.set_margin_start(8)
        remove_button = create_icon_button("sd-fl-delete-symbolic", _("Remove Picture"), self.on_remove)
        remove_button.set_visible(self.has_picture)
        editor.tools.append(choose_button)
        editor.tools.append(remove_button)
        return editor

    def _create_empty_page(self):
        """After removing the picture, what shows in its place. Nothing is removed until Save."""

        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(page, "sd-crop-area")
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, halign=Gtk.Align.CENTER,
                          valign=Gtk.Align.CENTER, vexpand=True)

        if self.is_profile:
            from pynicotine.gtkgui.sdprofile import no_picture  # pylint: disable=import-outside-toplevel

            username = core.users.login_username or config.sections["server"]["login"]
            content.append(no_picture(username, size=PictureFrame.SIZE)[0])
        else:
            content.append(Gtk.Image(icon_name="sd-person-symbolic", pixel_size=48))

        self.choose_button = Gtk.Button(label=_("Choose a picture…"), halign=Gtk.Align.CENTER)
        self.choose_button.connect("clicked", self.on_choose_another)
        content.append(self.choose_button)
        page.append(content)
        return page

    def load(self, source_path):

        pixbuf = load_picture(source_path)

        if pixbuf is None:
            show_cannot_open(self.application)
            return

        self.show_picture(pixbuf, source_path)

    def show_picture(self, pixbuf, source_path):

        self.source_path = source_path
        self.text_label.set_label(_("Drag the picture to place it."))
        self.stack.set_visible_child_name("picture")
        self.crop_area.set_pixbuf(pixbuf, self.store.get_last_crop(source_path))

    def on_crop_changed(self):

        _x, _y, crop_width, _crop_height = self.crop_area.get_crop()
        is_small = self.is_profile and crop_width < sdprofilepicture.SMALL_WIDTH

        if is_small:
            self.note_label.set_label(_("This part is small and may look blurry."))
            add_css_class(self.note_label, "warning")
        else:
            self.note_label.set_label(_("Other Soulseek programs show it square.") if self.is_profile else
                                      _("Only you will see it."))
            remove_css_class(self.note_label, "warning")

    def on_choose_another(self, *_args):

        from pynicotine.gtkgui.widgets.filechooser import ImageChooser  # pylint: disable=import-outside-toplevel

        folder = os.path.dirname(self.source_path) if self.source_path else None
        ImageChooser(application=self.application, callback=self.on_picture_chosen,
                     initial_folder=folder).present()

    def on_picture_chosen(self, selected, _data):

        if selected:
            self.load(selected[0])

    def on_save(self, *_args):

        if self.source_path is None:
            self.store.remove_picture()
            self.close()
            self.on_done()
            return

        crop_area = self.crop_area
        pixbuf = crop_area.pixbuf

        if save_copy(pixbuf, crop_area.get_crop(), self.source_path, crop_area.get_placement(),
                     self.store):
            self.close()
            self.on_done()
            return

        MessageDialog(
            application=self.application,
            title=_("The picture couldn't be saved"),
            message=_("Check that there's free space on the disk and try again.")
        ).present()

    def on_remove(self, *_args):

        self.source_path = None
        self.text_label.set_label(_("Save to be left without a picture.") if self.is_profile else
                                  _("Save to leave the artist without a picture."))
        self.note_label.set_label("")
        remove_css_class(self.note_label, "warning")
        self.stack.set_visible_child_name("empty")
        self.choose_button.grab_focus()


def save_copy(pixbuf, crop, source_path, last_crop, store=sdprofilepicture):
    """The copy that is shown, to others too if it's the one of your profile: the part inside the frame, at most 512 ×
    512. True if it was saved."""

    x, y, crop_width, crop_height = crop
    width, height = sdprofilepicture.output_size(crop_width, crop_height)
    cropped = pixbuf.new_subpixbuf(x, y, crop_width, crop_height)

    if (width, height) != (crop_width, crop_height):
        cropped = cropped.scale_simple(width, height, GdkPixbuf.InterpType.HYPER)
    else:
        cropped = cropped.copy()

    # Transparent pictures stay PNG; photos are JPG, much smaller
    formats = [("png", [], [])] if cropped.get_has_alpha() else [("jpeg", ["quality"], ["90"]), ("png", [], [])]

    for file_type, keys, values in formats:
        extension = "jpg" if file_type == "jpeg" else "png"
        saved_path = store.get_saved_path(extension)
        temporary_path = None

        try:
            os.makedirs(os.path.dirname(saved_path), exist_ok=True)

            # Written apart and then moved, so nobody receives half a file
            file_handle, temporary_path = tempfile.mkstemp(dir=os.path.dirname(saved_path), suffix=".tmp")
            os.close(file_handle)
            cropped.savev(temporary_path, file_type, keys, values)
            os.chmod(temporary_path, 0o644)
            os.replace(temporary_path, saved_path)

        except (GLib.Error, OSError) as error:
            log.add_debug("Cannot save profile picture as %s: %s", (file_type, error))

            if temporary_path is not None:
                try:
                    os.remove(temporary_path)
                except OSError:
                    pass
            continue

        store.set_picture(saved_path, source_path, last_crop)
        return True

    return False


def make_own_copy_if_needed():
    """A picture that isn't Digsikah's copy (brought from Nicotine+, or set by an older version) would be sent just
    as it is: a camera photo of 6000 × 4000 and several MB, which other Digsikah users don't show. The editor's
    copy is made on its own, centred, and the original is kept to crop it again."""

    picture_path = sdprofilepicture.get_picture_to_convert()

    if picture_path is None:
        return _make_copy_square()

    pixbuf = load_picture(picture_path)

    if pixbuf is None:
        return False

    width, height = pixbuf.get_width(), pixbuf.get_height()
    crop = sdprofilepicture.crop_rectangle(width, height, 1.0, width / 2, height / 2)

    if not save_copy(pixbuf, crop, picture_path, (1.0, 0.5, 0.5)):
        return False

    log.add(_("Your profile picture is now %(width)s × %(height)s pixels, the size others see. You can "
              "reframe it in Your profile."), {
        "width": sdprofilepicture.MAX_WIDTH, "height": sdprofilepicture.MAX_HEIGHT})
    return True


def _make_copy_square():
    """The profile picture went from 3:2 to square. A copy cropped before is cropped again, from the file you chose
    if it's still there, centred, so others get a square too."""

    copy_path = sdprofilepicture.get_own_copy_path()

    if copy_path is None:
        return False

    try:
        _format, width, height = GdkPixbuf.Pixbuf.get_file_info(copy_path)
    except (GLib.Error, TypeError):
        return False

    if not width or width == height:
        return False

    source_path = config.sections["userinfo"].get("pic_source") or ""
    source_path = os.path.expandvars(source_path) if source_path else ""

    if not source_path or not os.path.isfile(source_path):
        source_path = copy_path

    pixbuf = load_picture(source_path)

    if pixbuf is None:
        return False

    width, height = pixbuf.get_width(), pixbuf.get_height()
    crop = sdprofilepicture.crop_rectangle(width, height, 1.0, width / 2, height / 2)
    return save_copy(pixbuf, crop, source_path, (1.0, 0.5, 0.5))


def _update_account_button(application):

    window = getattr(application, "window", None)
    chrome = getattr(window, "sd_chrome", None) if window is not None else None

    if chrome is not None:
        chrome.update_me_button()


def show_cannot_open(application):

    MessageDialog(
        application=application,
        title=_("Digsikah can't open this picture"),
        message=_("Try a JPG or PNG file.")
    ).present()


def open_editor(application, source_path, on_done, store=sdprofilepicture):

    pixbuf = load_picture(source_path)

    if pixbuf is None:
        show_cannot_open(application)
        return

    PictureDialog(application, pixbuf, source_path, on_done, store).present()


def edit_profile_picture(application, on_done):

    def on_edited(*args):
        _update_account_button(application)  # The round picture at the top right too
        on_done(*args)

    edit_picture(application, on_edited)


def edit_picture(application, on_done, store=sdprofilepicture):
    """"Change the picture…": the editor with the picture there is, or first choose one if there is none."""

    source_path = store.get_source_path()

    if source_path:
        open_editor(application, source_path, on_done, store)
    else:
        choose_picture(application, on_done, store)


def choose_picture(application, on_done, store=sdprofilepicture):

    from pynicotine.gtkgui.widgets.filechooser import ImageChooser  # pylint: disable=import-outside-toplevel

    def on_chosen(selected, _data):
        if selected:
            open_editor(application, selected[0], on_done, store)

    ImageChooser(application=application, callback=on_chosen).present()
