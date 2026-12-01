"""Host-side launch reentrancy contract; no publisher behavior implied."""
from types import SimpleNamespace
from viewkit import Views


def check():
    v = Views.__new__(Views)
    v.o = SimpleNamespace(obj={1: {}})
    calls = []
    def notify(p, selector):
        calls.append(selector)
        v.finish(p)  # reentrant delegate or notification observer
    v.notify = notify
    v.finish(1)
    v.finish(1)
    assert calls == ["applicationWillFinishLaunching:", "applicationDidFinishLaunching:"]
    assert v.o.obj[1]["launch_state"] == "finished"
    v.o.obj[2] = {}
    def fail(p, selector):
        calls.append(selector)
        raise ValueError("guest callback failed")
    v.notify = fail
    try:
        v.finish(2)
    except ValueError:
        pass
    else:
        raise AssertionError("callback exception was hidden")
    assert v.o.obj[2]["launch_state"] == "failed"
    v.finish(2)
    assert calls.count("applicationWillFinishLaunching:") == 2
