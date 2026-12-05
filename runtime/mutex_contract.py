"""Host-side ownership contracts. Intel guest coverage is still required."""
from system_abi import ABI


def check():
    class CPU:
        sigs = {100: 0x32AAABA7, 200: 0x32AAABA2,
                300: 0x32AAABA1, 400: 0x32AAABA3}
        def q(self, p):
            return self.sigs[p]

    class Resolver:
        def resolve(self, p):
            return p

    class Threads:
        def ready(self):
            pass

    a = ABI.__new__(ABI)
    a.c, a.null_mutex, a.threads = CPU(), Resolver(), Threads()
    a.mutex, a.owners, a.th = {}, {}, 10
    assert a.sys__pthread_mutex_trylock(0) == 22
    assert a.sys__pthread_mutex_unlock(100) == 1
    assert a.sys__pthread_mutex_trylock(100) == 0
    assert a.owners[100] == 10 and a.mutex[100] == (0, 1)
    assert a.sys__pthread_mutex_trylock(100) == 16
    a.th = 11
    assert a.sys__pthread_mutex_trylock(100) == 16
    assert a.sys__pthread_mutex_unlock(100) == 1
    assert a.owners[100] == 10 and a.mutex[100] == (0, 1)
    a.th = 10
    assert a.sys__pthread_mutex_unlock(100) == 0
    assert a.sys__pthread_mutex_unlock(100) == 1
    assert a.sys__pthread_mutex_trylock(200) == 0
    assert a.sys__pthread_mutex_trylock(200) == 0
    assert a.mutex[200] == (2, 2)
    assert a.sys__pthread_mutex_unlock(200) == 0
    assert a.owners[200] == 10 and a.mutex[200] == (2, 1)
    assert a.sys__pthread_mutex_unlock(200) == 0
    assert a.sys__pthread_mutex_trylock(300) == 0 and a.mutex[300] == (1, 1)
    assert a.sys__pthread_mutex_trylock(400) == 0 and a.mutex[400] == (0, 1)
