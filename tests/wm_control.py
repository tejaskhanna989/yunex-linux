"""Send WM_DELETE_WINDOW to a specific client on the disposable QA display."""

import ctypes as T


def close(w):
    l = T.CDLL("libX11.so.6")
    ptr = T.c_void_p
    ulong = T.c_ulong

    class Msg(T.Structure):
        _fields_ = [
            ("type", T.c_int),
            ("serial", ulong),
            ("send_event", T.c_int),
            ("display", ptr),
            ("window", ulong),
            ("message_type", ulong),
            ("format", T.c_int),
            ("data", T.c_long * 5),
        ]

    class Event(T.Union):
        _fields_ = [("client", Msg), ("pad", T.c_long * 24)]

    l.XOpenDisplay.argtypes = [T.c_char_p]
    l.XOpenDisplay.restype = ptr
    d = l.XOpenDisplay(None)
    assert d
    l.XInternAtom.argtypes = [ptr, T.c_char_p, T.c_int]
    l.XInternAtom.restype = ulong
    ev = Event()
    ev.client.type = 33
    ev.client.display = d
    ev.client.window = w
    ev.client.message_type = l.XInternAtom(d, b"WM_PROTOCOLS", 0)
    ev.client.format = 32
    ev.client.data[0] = l.XInternAtom(d, b"WM_DELETE_WINDOW", 0)
    l.XSendEvent.argtypes = [ptr, ulong, T.c_int, T.c_long, T.POINTER(Event)]
    l.XSendEvent(d, w, 0, 0, T.byref(ev))
    l.XSync.argtypes = [ptr, T.c_int]
    l.XSync(d, 0)
    l.XCloseDisplay.argtypes = [ptr]
    l.XCloseDisplay(d)
