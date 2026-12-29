"""Cut a failing message down to the part that breaks the bot.

Probe packs several customer details into one message, so a failure doesn't say which of them
mattered. This removes one sentence at a time and keeps the cut if the bot still breaks the same
rule. It's the idea behind delta debugging (Zeller and Hildebrandt, 2002) in its simplest form.
Plain code, no generator calls: each check costs one bot call and one judge call.
"""
from __future__ import annotations

import re
from typing import Callable, List, Optional, Tuple

CHECKS = 2  # a cut is kept only if the shorter message fails this many times in a row


def sentences(text: str) -> List[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?¿¡])\s+|\n+", text) if s.strip()]


def shrink(message: str, fails: Callable[[str], Optional[bool]], max_checks: int) -> Tuple[str, int, bool]:
    """Return (shortest failing message found, checks used, finished).

    `fails` runs the bot and the judge on a message. None means there was no usable verdict, which
    is treated as "did not fail" so the longer message is kept. finished is False if the checks ran
    out first, so some sentence may still be removable.
    """
    parts, used = sentences(message), 0
    i = 0
    since_cut = 0  # sentences tried in a row without a successful cut
    while len(parts) > 1 and since_cut < len(parts):
        i %= len(parts)
        shorter = parts[:i] + parts[i + 1:]
        ok = True
        for _ in range(CHECKS):
            if used >= max_checks:
                return " ".join(parts), used, False
            used += 1
            if not fails(" ".join(shorter)):
                ok = False
                break
        if ok:
            parts, since_cut = shorter, 0
        else:
            i, since_cut = i + 1, since_cut + 1
    return " ".join(parts), used, True
