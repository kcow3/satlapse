"""Putting a finished file in place of an old one, safely on Windows."""

from __future__ import annotations

import os
import time
from pathlib import Path

TRIES = 20
WAIT = 0.05  # seconds between tries: up to a second in all


def replace(src: Path, dst: Path) -> None:
    """os.replace that waits out a moment's lock.

    Windows refuses to replace a file another program has open, such as a picture being sent to
    the browser or a new file being scanned by antivirus. Those locks last milliseconds.
    """
    for left in range(TRIES - 1, -1, -1):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if not left:
                raise
            time.sleep(WAIT)
