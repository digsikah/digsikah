# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Digsikah: the picture in your profile (D-406).

Soulseek sends the picture file just as it is to everyone who opens your profile, so a photo straight
from a camera travels with all its megabytes and pixels. Digsikah keeps its own copy instead: cut to
the shape of the profile (3:2) and at most 600 × 400 pixels. The file you chose is never touched, and
is remembered so you can cut it again."""

import os

from pynicotine.config import config

RATIO = 1          # D-713: square, as every other profile (it was 3:2, D-406)
MAX_WIDTH = 512
MAX_HEIGHT = 512
SMALL_WIDTH = 256   # under this, the picture looks blurry in the profile
MAX_ZOOM = 4.0
FILE_NAME = "profile-picture"


def crop_rectangle(image_width, image_height, zoom, center_x, center_y):
    """The part of the image inside the frame, in image pixels: (x, y, width, height).
    At zoom 1 the frame is as big as the image allows; the centre is kept inside the image."""

    zoom = min(max(zoom, 1.0), MAX_ZOOM)
    width = min(image_width, image_height * RATIO) / zoom
    height = width / RATIO

    center_x = min(max(center_x, width / 2), image_width - width / 2)
    center_y = min(max(center_y, height / 2), image_height - height / 2)

    x = int(round(center_x - width / 2))
    y = int(round(center_y - height / 2))
    width = max(1, min(int(round(width)), image_width - x))
    height = max(1, min(int(round(height)), image_height - y))
    return x, y, width, height


def output_size(crop_width, crop_height):
    """Never bigger than 512 × 512, never enlarged."""

    scale = min(1.0, MAX_WIDTH / crop_width, MAX_HEIGHT / crop_height)
    return max(1, int(round(crop_width * scale))), max(1, int(round(crop_height * scale)))


def get_saved_path(extension):
    return os.path.join(config.data_folder_path, f"{FILE_NAME}.{extension}")


def get_source_path():
    """The picture to open in the editor: the file you chose, or else the one others see."""

    for key in ("pic_source", "pic"):
        path = config.sections["userinfo"].get(key)

        if path and os.path.isfile(os.path.expandvars(path)):
            return os.path.expandvars(path)

    return None


def get_own_copy_path():
    """Digsikah's own copy, if that's the picture others get, or None."""

    path = config.sections["userinfo"].get("pic")

    if not path:
        return None

    path = os.path.expandvars(path)
    own_paths = {os.path.normcase(os.path.abspath(get_saved_path(extension))) for extension in ("jpg", "png")}

    if os.path.isfile(path) and os.path.normcase(os.path.abspath(path)) in own_paths:
        return path

    return None


def get_picture_to_convert():
    """The picture others get, if it isn't Digsikah's own copy yet (D-621), or None."""

    path = config.sections["userinfo"].get("pic")

    if not path:
        return None

    path = os.path.expandvars(path)

    if not os.path.isfile(path):
        return None

    own_paths = {os.path.normcase(os.path.abspath(get_saved_path(extension))) for extension in ("jpg", "png")}

    if os.path.normcase(os.path.abspath(path)) in own_paths:
        return None

    return path


def remove_old_copies(keep=None):

    for extension in ("jpg", "png"):
        path = get_saved_path(extension)

        if path != keep and os.path.isfile(path):
            try:
                os.remove(path)
            except OSError:
                pass


def get_last_crop(source_path):
    """Zoom and centre (0-1) of the last cut of this file, to open the editor as you left it."""

    crop = config.sections["userinfo"].get("pic_crop")

    if source_path != get_source_path() or not isinstance(crop, list) or len(crop) != 3:
        return None

    return crop


def set_picture(saved_path, source_path, crop=None):

    remove_old_copies(keep=saved_path)
    config.sections["userinfo"]["pic"] = saved_path
    config.sections["userinfo"]["pic_source"] = source_path
    config.sections["userinfo"]["pic_crop"] = list(crop) if crop else []
    config.write_configuration()


def remove_picture():
    """Others stop seeing a picture. Only Digsikah's copy goes; your own file stays."""

    remove_old_copies()
    config.sections["userinfo"]["pic"] = ""
    config.sections["userinfo"]["pic_source"] = ""
    config.sections["userinfo"]["pic_crop"] = []
    config.write_configuration()
