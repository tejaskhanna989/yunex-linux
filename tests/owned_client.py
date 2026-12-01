"""One isolated X11 observer operation. If a transient client disappears,
Xlib's default error handler cannot terminate the publisher matrix driver.
Only the caller's explicitly PID-matched viewable client may receive a close.
"""

import subprocess as sp, sys, re
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from snap import frame
from wm_control import close


def query(*args):
    return sp.run(args, capture_output=True, text=True, timeout=3).stdout.strip()


act, w, pid, output = sys.argv[1:]
wid = int(w, 16)
if query("xdotool", "getwindowpid", w) != pid or "IsViewable" not in query(
    "xwininfo", "-id", w
):
    sys.exit(3)
if act == "close":
    close(wid)
elif act == "capture":
    dims = dict(
        re.findall(
            r"^(WIDTH|HEIGHT)=(\d+)$",
            query("xdotool", "getwindowgeometry", "--shell", w),
            re.M,
        )
    )
    if len(dims) != 2:
        sys.exit(3)
    width, height = int(dims["WIDTH"]), int(dims["HEIGHT"])
    if 1 <= width <= 1024 and 1 <= height <= 768:
        Path(output).write_bytes(frame(wid, width, height))
else:
    raise ValueError(act)
