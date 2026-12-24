"""Replace a file in one step, also on Windows."""

from __future__ import annotations

import os
import time
from pathlib import Path

_WAITS = (0.02, 0.05, 0.1, 0.2, 0.4, 0.8)


def replace_file(tmp: Path, target: Path) -> None:
    """Like os.replace, but waits while a virus scanner or the search index holds the file for a moment (Windows)."""
    for wait in _WAITS:
        try:
            os.replace(tmp, target)
            return
        except PermissionError:
            time.sleep(wait)
    os.replace(tmp, target)
