"""DER syntax/length validation only. No trust-store access, network fetch,
identity, signature verdict, or OpenSSL pointer is returned to a guest."""

import ctypes as C


def parsed(data):
    if not 0 < len(data) <= 65536:
        return False
    try:
        lib = C.CDLL("libcrypto.so.3")
    except OSError:
        return False
    ptr = C.c_void_p
    buf = C.create_string_buffer(data)
    pos = ptr(C.addressof(buf))
    lib.d2i_X509.argtypes = [ptr, C.POINTER(ptr), C.c_long]
    lib.d2i_X509.restype = ptr
    lib.X509_free.argtypes = [ptr]
    lib.X509_free.restype = None
    cert = lib.d2i_X509(None, C.byref(pos), len(data))
    if not cert:
        return False
    lib.X509_free(cert)
    return pos.value == C.addressof(buf) + len(data)
