"""No child process of this app opens a console window on Windows, whoever starts it.

ffmpeg, ffprobe, trainers and voice engines are console programs: started without a flag from an app that has no console,
each one flashes a window over whatever the person is doing. The shared runner already asks for none, but libraries start
their own (imageio, asyncio, the browser driver). This makes it the default for the whole process; a call that asks for a
console of its own (CREATE_NEW_CONSOLE) or for no console at all (DETACHED_PROCESS) keeps what it asked for.
"""

from __future__ import annotations

import subprocess
import sys


def install() -> bool:
    if sys.platform != "win32" or getattr(subprocess.Popen.__init__, "quiet", False):
        return False
    original = subprocess.Popen.__init__
    chosen = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_CONSOLE | subprocess.DETACHED_PROCESS

    def start(self, *args, **kwargs):
        # creationflags is the 14th positional argument; nobody passes it by position, but a call that did is left alone
        if len(args) < 14 and not kwargs.get("creationflags", 0) & chosen:
            kwargs["creationflags"] = kwargs.get("creationflags", 0) | subprocess.CREATE_NO_WINDOW
        original(self, *args, **kwargs)

    start.quiet = True
    subprocess.Popen.__init__ = start
    return True
