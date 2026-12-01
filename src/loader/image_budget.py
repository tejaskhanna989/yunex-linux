"""One budget for already-loaded images, new dlopen roots and dependencies."""

from image import Unsupported

MAX_IMAGES = 48
MAX_VM = 400 << 20


class ImageLimit(Unsupported):
    pass
