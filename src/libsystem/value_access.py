"""Shared, read-only compatibility policy. Never use this for array writes."""

from macho import need


def indexed(items, index):
    # CFIndex is signed, NSUInteger unsigned. Reject both negative Python
    # values and their pointer-width representation; don't wrap to the tail.
    return items[index] if 0 <= index < len(items) else 0


def array_storage(o, p):
    if not p:
        return ()
    need(
        p in o.obj and any(t.name == "NSArray" for t in o.chain(o.classof(p))),
        "Expected an array instance",
    )
    # An NSArray constructed with plain +new is a valid empty array. A read
    # must not mutate its backing dictionary, insert an object or retain one.
    return o.obj[p].get("items", ())
