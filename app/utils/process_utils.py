"""Process helpers for worker-safe subprocess execution."""
from __future__ import annotations

import os


def detach_stdin() -> None:
    """Prevent background worker children from being stopped by terminal stdin."""
    try:
        devnull = os.open(os.devnull, os.O_RDONLY)
        try:
            os.dup2(devnull, 0)
        finally:
            os.close(devnull)
    except OSError:
        return
