"""Example part scripts (see README.md). ``render`` returns a script with knobs replaced."""

from __future__ import annotations

import re
from pathlib import Path

DIR = Path(__file__).resolve().parent


def render(name: str, **knobs) -> str:
    """Source of ``<name>.py`` with ``KNOB = value`` lines replaced by ``knobs``."""
    src = (DIR / f"{name}.py").read_text()
    for key, value in knobs.items():
        pattern = rf"^{key} = .*$"
        if not re.search(pattern, src, flags=re.MULTILINE):
            raise KeyError(f"{name}.py has no knob {key}")
        src = re.sub(pattern, f"{key} = {value!r}", src, count=1, flags=re.MULTILINE)
    return src
