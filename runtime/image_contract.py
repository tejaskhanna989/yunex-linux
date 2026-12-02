"""Zero-sized NSImage initializes without a fake raster backing."""
from types import SimpleNamespace
from imagekit import ImageKit
from macho import Unsupported


def check():
    kit = object.__new__(ImageKit)
    kit.o = SimpleNamespace(obj={1: {}})
    kit.dr = SimpleNamespace(make=lambda *a: (_ for _ in ()).throw(AssertionError("unexpected backing")))
    kit.point = lambda: (0.0, 0.0)
    assert kit.image(1) == 1 and kit.o.obj[1]["image_size"] == (0.0, 0.0)
    assert "cg" not in kit.o.obj[1]
    kit.point = lambda: (-1.0, 0.0)
    try:
        kit.image(1)
    except Unsupported:
        pass
    else:
        raise AssertionError("negative image size accepted")
