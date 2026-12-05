"""Interpret Darwin dlfcn bits. No guest flag word is passed to Linux dlopen."""

from typing import NamedTuple


class Mode(NamedTuple):
    raw: int
    binding: str
    scope: str
    noload: bool
    nodelete: bool
    first: bool


def decode(raw):
    raw &= 0xFFFFFFFF  # C int
    if raw & ~0x19F or raw & 3 == 3 or raw & 12 == 12:
        return None
    return Mode(
        raw,
        "now" if raw & 2 else "lazy",
        "local" if raw & 4 else "global",
        bool(raw & 16),
        bool(raw & 128),
        bool(raw & 256),
    )


def closure(mod):
    """Breadth-first dependency search, only within the linked guest graph."""
    pending, seen = [mod], set()
    while pending:
        m = pending.pop(0)
        if m not in seen:
            seen.add(m)
            yield m
            if not isinstance(m, str):
                pending.extend(x for x in m.depmap.values() if x and x not in seen)
