# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Digsikah: «Profile picture», the editor of the picture others see in your profile (D-406).
Like «Your info › Choose a file» in Windows 11 Settings: the picture under a frame with the shape of the
profile, to move and zoom, and a copy of at most 512 × 512 pixels is saved."""

import os
import sys
import tempfile

from gi.repository import Gdk
from gi.repository import GdkPixbuf
from gi.repository import GLib
from gi.repository import Graphene
from gi.repository import Gsk
from gi.repository import Gtk

from pynicotine import sdprofilepicture
from pynicotine.config import config
from pynicotine.gtkgui.widgets.dialogs import Dialog
from pynicotine.gtkgui.widgets.dialogs import MessageDialog
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.logfacility import log

WORK_SIDE = 2400   # bigger photos are reduced first: enough for 512 px at the biggest zoom
FRAME_MARGIN = 24


def load_picture(file_path):
    """The picture upright (camera photos carry their rotation apart) and not huge, or None."""

    try:
        pixbuf = GdkPixbuf.Pixbuf.new_from_file(file_path)
    except GLib.Error as error:
        log.add_debug("Cannot open picture %s: %s", (file_path, error))
        return None

    pixbuf = pixbuf.apply_embedded_orientation() or pixbuf
    width, height = pixbuf.get_width(), pixbuf.get_height()
    scale = min(1.0, WORK_SIDE / max(width, height))

    if scale < 1.0:
        pixbuf = pixbuf.scale_simple(max(1, round(width * scale)), max(1, round(height * scale)),
                                     GdkPixbuf.InterpType.HYPER)
    return pixbuf



def _get_move_cursor(dragging=False):
    """D-557: GTK on Windows has no «grab» / «grabbing» cursors and showed none at all over the photo; there
    it's Windows' own four-arrow «move». Elsewhere the hand, as before."""

    if sys.platform == "win32":
        return Gdk.Cursor.new_from_name("move")

    return Gdk.Cursor.new_from_name("grabbing" if dragging else "grab")

class PictureFrame(Gtk.Widget):
    """The place of the picture in a profile: a circle of 128 px (D-749: it was 160, D-729; 128 is Fluent's
    biggest PersonPicture/Avatar), centred over the name (D-742). The editor's square frame gives the same part."""

    __gtype_name__ = "DigsikahPictureFrame"
    SIZE = 128

    def __init__(self, child):

        super().__init__(hexpand=False, halign=Gtk.Align.START, overflow=Gtk.Overflow.HIDDEN)
        self.child = child
        child.set_parent(self)
        self.add_css_class("sd-profile-picture-frame")

    def do_measure(self, _orientation, _for_size):

        # In px of the .ui scale, as the rest of the profile (install_px_scaling() doesn't reach a widget's measure)
        from pynicotine.gtkgui.widgets.theme import get_ui_scale  # pylint: disable=import-outside-toplevel

        size = round(self.SIZE * get_ui_scale())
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
    """The picture behind a fixed square frame; the outside is darkened. Made of widgets (no cairo on
    Windows): the picture, four shades and the frame, placed in do_size_allocate."""

    __gtype_name__ = "DigsikahCropArea"

    def __init__(self, on_changed):

        super().__init__(focusable=True, overflow=Gtk.Overflow.HIDDEN, hexpand=True, vexpand=True,
                         tooltip_text=_("Drag to move the picture. Use the mouse wheel to zoom."))
        add_css_class(self, "sd-crop-area")
        self.on_changed = on_changed
        self.pixbuf = None
        self.zoom = 1.0
        self.center_x = self.center_y = 0.0
        self.drag_center = None

        self.picture = Gtk.Picture(can_shrink=True, content_fit=Gtk.ContentFit.FILL)
        self.picture.set_parent(self)
        self.shades = []

        for _index in range(4):
            shade = Gtk.Box()
            add_css_class(shade, "sd-crop-shade")
            shade.set_parent(self)
            self.shades.append(shade)

        self.frame = Gtk.Box()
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

        self.set_cursor(_get_move_cursor())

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

    def _get_frame(self, width, height):

        frame_width = min(width - (2 * FRAME_MARGIN), (height - (2 * FRAME_MARGIN)) * sdprofilepicture.RATIO)
        frame_width = max(frame_width, 30)
        frame_height = frame_width / sdprofilepicture.RATIO
        return (width - frame_width) / 2, (height - frame_height) / 2, frame_width, frame_height

    def _get_scale(self):
        """View pixels per image pixel."""

        _frame_x, _frame_y, frame_width, _frame_height = self._get_frame(self.get_width(), self.get_height())
        _x, _y, crop_width, _crop_height = self.get_crop()
        return frame_width / crop_width

    def do_measure(self, orientation, _for_size):

        from pynicotine.gtkgui.widgets.theme import get_ui_scale  # pylint: disable=import-outside-toplevel
        scale = get_ui_scale()

        if orientation == Gtk.Orientation.HORIZONTAL:
            return round(360 * scale), round(504 * scale), -1, -1

        return round(260 * scale), round(352 * scale), -1, -1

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

        frame_x, frame_y, frame_width, frame_height = self._get_frame(width, height)

        if self.pixbuf is not None:
            x, y, crop_width, _crop_height = self.get_crop()
            scale = frame_width / crop_width
            self._place(self.picture, frame_x - (x * scale), frame_y - (y * scale),
                        self.pixbuf.get_width() * scale, self.pixbuf.get_height() * scale)
        else:
            self._place(self.picture, 0, 0, 0, 0)

        frame_right = frame_x + frame_width
        frame_bottom = frame_y + frame_height
        top, bottom, left, right = self.shades[:4]  # pylint: disable=unbalanced-tuple-unpacking
        self._place(top, 0, 0, width, frame_y)
        self._place(bottom, 0, frame_bottom, width, height - frame_bottom)
        self._place(left, 0, frame_y, frame_x, frame_height)
        self._place(right, frame_right, frame_y, width - frame_right, frame_height)
        self._place(self.frame, frame_x, frame_y, frame_width, frame_height)

    def do_dispose(self):

        while (child := self.get_first_child()) is not None:
            child.unparent()

    def move_by(self, delta_x, delta_y):
        """Move the picture by view pixels (the frame stays still)."""

        if self.pixbuf is None:
            return

        scale = self._get_scale()
        self.center_x -= delta_x / scale
        self.center_y -= delta_y / scale
        self._changed()

    def on_drag_begin(self, *_args):

        self.grab_focus()
        self.drag_center = (self.center_x, self.center_y)
        self.set_cursor(_get_move_cursor(dragging=True))

    def on_drag_update(self, _gesture, offset_x, offset_y):

        if self.drag_center is None or self.pixbuf is None:
            return

        scale = self._get_scale()
        self.center_x = self.drag_center[0] - (offset_x / scale)
        self.center_y = self.drag_center[1] - (offset_y / scale)
        self._changed()

    def on_drag_end(self, *_args):

        self.drag_center = None
        self.set_cursor(_get_move_cursor())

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


class PictureDialog(Dialog):

    def __init__(self, application, pixbuf, source_path, on_done):

        self.source_path = None
        self.on_done = on_done
        self.updating_zoom = False
        has_picture = bool(sdprofilepicture.get_source_path())

        # Windows 11 ContentDialog, as the confirmation dialogs (D-297): title and text on the left,
        # the buttons in the band below
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_bottom=24,
                      margin_start=24, margin_end=24)
        title_label = Gtk.Label(label=_("Profile picture"), xalign=0)
        add_css_class(title_label, "sd-dialog-title")
        box.append(title_label)
        box.append(Gtk.Label(label=_("Drag the picture to place it, and zoom in or out. Others will see what's "
                                     "inside the frame."), xalign=0, wrap=True, max_width_chars=60))

        self.crop_area = CropArea(self.on_crop_changed)
        box.append(self.crop_area)

        zoom_row = Gtk.Box(spacing=8)
        zoom_row.append(Gtk.Image(icon_name="zoom-out-symbolic"))
        self.zoom_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 1.0, sdprofilepicture.MAX_ZOOM, 0.05)
        self.zoom_scale.set_draw_value(False)
        self.zoom_scale.set_hexpand(True)
        self.zoom_scale.update_property([Gtk.AccessibleProperty.LABEL], [_("Zoom")])
        self.zoom_scale.connect("value-changed", self.on_zoom_changed)
        zoom_row.append(self.zoom_scale)
        zoom_row.append(Gtk.Image(icon_name="zoom-in-symbolic"))
        box.append(zoom_row)

        self.size_label = Gtk.Label(xalign=0, wrap=True, max_width_chars=60)
        add_css_class(self.size_label, "dim-label")
        box.append(self.size_label)

        self.small_label = Gtk.Label(label=_("This part is small. It may look blurry in your profile."),
                                     xalign=0, wrap=True, max_width_chars=60, visible=False)
        add_css_class(self.small_label, "warning")
        box.append(self.small_label)

        choose_button = Gtk.Button(label=_("Choose another picture…"), halign=Gtk.Align.START)
        choose_button.connect("clicked", self.on_choose_another)
        box.append(choose_button)

        self.save_button = Gtk.Button(label=_("_Save"), use_underline=True)
        add_css_class(self.save_button, "suggested-action")
        self.save_button.connect("clicked", self.on_save)

        remove_button = Gtk.Button(label=_("Remove Picture"), visible=has_picture)
        remove_button.connect("clicked", self.on_remove)

        cancel_button = Gtk.Button(label=_("Cancel"))
        cancel_button.connect("clicked", lambda *_args: self.close())

        # D-297, D-343: the main button first, in the accent colour, and cancelling last, on the right
        footer = Gtk.Box()
        add_css_class(footer, "dialog-action-box")
        add_css_class(footer, "sd-dialog-footer")
        action_area = Gtk.Box(homogeneous=True, hexpand=True, halign=Gtk.Align.END)
        add_css_class(action_area, "dialog-action-area")

        for button in (self.save_button, remove_button, cancel_button):
            action_area.append(button)

        footer.append(action_area)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        content.append(box)
        content.append(footer)

        super().__init__(
            application=application,
            content_box=content,
            default_button=self.save_button,
            title=_("Profile picture"),
            width=560,
            resizable=False
        )

        # No title bar, as a ContentDialog: only a strip to move it, like the confirmation dialogs
        self.widget.set_titlebar(Gtk.WindowHandle(child=Gtk.Box(height_request=16)))

        for css_class in ("dialog", "messagedialog", "sd-content-dialog"):
            add_css_class(self.widget, css_class)

        self.show_picture(pixbuf, source_path)

    def load(self, source_path):

        pixbuf = load_picture(source_path)

        if pixbuf is None:
            show_cannot_open(self.application)
            return

        self.show_picture(pixbuf, source_path)

    def show_picture(self, pixbuf, source_path):

        self.source_path = source_path
        self.crop_area.set_pixbuf(pixbuf, sdprofilepicture.get_last_crop(source_path))
        self.updating_zoom = True
        self.zoom_scale.set_value(self.crop_area.zoom)
        self.updating_zoom = False

    def on_crop_changed(self):

        _x, _y, crop_width, crop_height = self.crop_area.get_crop()
        width, height = sdprofilepicture.output_size(crop_width, crop_height)
        self.size_label.set_label(
            _("Digsikah saves a copy of %(width)s × %(height)s pixels, so it reaches others quickly. "
              "Your file isn't changed.") % {"width": width, "height": height})
        self.small_label.set_visible(crop_width < sdprofilepicture.SMALL_WIDTH)

        if not self.updating_zoom:
            self.updating_zoom = True
            self.zoom_scale.set_value(self.crop_area.zoom)
            self.updating_zoom = False

    def on_zoom_changed(self, scale):

        if not self.updating_zoom:
            self.updating_zoom = True
            self.crop_area.set_zoom(scale.get_value())
            self.updating_zoom = False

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
            return

        crop_area = self.crop_area
        pixbuf = crop_area.pixbuf

        if save_copy(pixbuf, crop_area.get_crop(), self.source_path, (
                round(crop_area.zoom, 3), round(crop_area.center_x / pixbuf.get_width(), 4),
                round(crop_area.center_y / pixbuf.get_height(), 4))):
            self.close()
            self.on_done()
            return

        MessageDialog(
            application=self.application,
            title=_("The picture couldn't be saved"),
            message=_("Check that there's free space on the disk and try again.")
        ).present()

    def on_remove(self, *_args):

        sdprofilepicture.remove_picture()
        self.close()
        self.on_done()


def save_copy(pixbuf, crop, source_path, last_crop):
    """The copy others get: the part inside the frame, at most 512 × 512 (D-406, D-713). True if it was saved."""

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
        saved_path = sdprofilepicture.get_saved_path(extension)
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

        sdprofilepicture.set_picture(saved_path, source_path, last_crop)
        return True

    return False


def make_own_copy_if_needed():
    """A picture that isn't Digsikah's copy (brought from Nicotine+, or set before D-406) was sent just as it
    is: a camera photo of 6000 × 4000 and several MB, which other Digsikah users don't show (D-619). It's made the
    copy of the editor on its own, centred, and the original is kept to cut it again (D-621)."""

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
    """D-713: the profile went from 3:2 to square. A copy cut before is cut again, from the file you chose if it's
    still there, centred, so others get a square too."""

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


def open_editor(application, source_path, on_done):

    pixbuf = load_picture(source_path)

    if pixbuf is None:
        show_cannot_open(application)
        return

    PictureDialog(application, pixbuf, source_path, on_done).present()


def edit_profile_picture(application, on_done):
    """«Change the picture…»: the editor with your picture, or first choose one if you have none."""

    callback = on_done

    def on_done(*args):
        _update_account_button(application)  # D-713: the round picture at the top right too
        callback(*args)

    source_path = sdprofilepicture.get_source_path()

    if source_path:
        open_editor(application, source_path, on_done)
        return

    from pynicotine.gtkgui.widgets.filechooser import ImageChooser  # pylint: disable=import-outside-toplevel

    def on_chosen(selected, _data):
        if selected:
            open_editor(application, selected[0], on_done)

    ImageChooser(application=application, callback=on_chosen).present()
