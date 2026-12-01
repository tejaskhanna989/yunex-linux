"""Only virtual install names. Never search the host library path."""

import re

FW = r"/System/Library/(?:PrivateFrameworks|Frameworks)/(?:[\w.+-]+\.framework/(?:Versions/[\w.]+/)?Frameworks/)*([\w.+-]+)\.framework/(?:Versions/[\w.]+/)?\1"


def ios_support(path):
    # LC_LOAD_DYLIB names in the macOS Catalyst support tree are virtual
    # frameworks/libswift, not paths to open on the Arch host.
    prefix = "/System/iOSSupport"
    if path.startswith(prefix + "/"):
        tail = path[len(prefix) :]
        return (
            tail
            if re.fullmatch(FW, tail)
            or re.fullmatch(r"/usr/lib/swift/lib[\w.+-]+\.dylib", tail)
            else path
        )
    return path


def system_name(path):
    path = ios_support(path)
    return bool(
        re.fullmatch(FW, path)
        or re.fullmatch(r"/usr/lib/(?:system/|swift/)?lib[\w.+-]+\.dylib", path)
    )


def namespace(k, path):
    path = ios_support(path)
    if not system_name(path):
        return None
    if not hasattr(k, "namespace_names"):
        k.namespace_names = {l for tbl in (k.functions, k.globals) for l, _ in tbl}
    names = k.namespace_names
    if path in names:
        return path
    if ".framework/" in path:
        key = re.sub(r"/Versions/[^/]+/", "/", path)
        options = [p for p in names if re.sub(r"/Versions/[^/]+/", "/", p) == key]
        if len(options) == 1:
            return options[0]
    return None
