"""A console program started by the app, by the standard library or by asyncio never gets a window."""

from __future__ import annotations

import asyncio
import subprocess
import sys

import pytest

import prosperos_hoard  # noqa: F401 - installs the default

WINDOW = "import ctypes; print(ctypes.windll.kernel32.GetConsoleWindow())"


@pytest.mark.skipif(sys.platform != "win32", reason="console windows are a Windows matter")
def test_no_child_opens_a_console():
    assert subprocess.Popen.__init__.quiet
    assert subprocess.run([sys.executable, "-c", WINDOW], capture_output=True, text=True).stdout.strip() == "0"
    grouped = subprocess.run([sys.executable, "-c", WINDOW], capture_output=True, text=True, creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
    assert grouped.stdout.strip() == "0"

    async def through_asyncio():
        child = await asyncio.create_subprocess_exec(sys.executable, "-c", WINDOW, stdout=subprocess.PIPE)
        return (await child.communicate())[0].strip()

    assert asyncio.run(through_asyncio()) == b"0"
