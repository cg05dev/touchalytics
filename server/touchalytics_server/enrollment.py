"""Balanced enrollment (docs/decisions.md D14): the one rule for "is this user enrolled?".

Each use case counts at most ceil(ENROLL_MIN / U) strokes toward ENROLL_MIN, where U is the number
of registered use cases. With 50 and 2 use cases (news, swipe-game; D15) that is 25, so reaching
50 needs 25 in each. The count at login, the NOT_ENROLLED check and the trainer's eligibility all use
this function, so the threshold stays one shared value (Req 10.3). Strokes beyond the cap are
still stored and trained on; they only stop counting toward enrollment.
"""
from __future__ import annotations

import math


def per_use_case_max(enroll_min: int, use_case_count: int) -> int:
    return math.ceil(enroll_min / max(use_case_count, 1))


def enrolled_count(by_use_case: dict[str, int], enroll_min: int) -> int:
    """`by_use_case` must list every registered use case, with 0 where the user has none."""
    cap = per_use_case_max(enroll_min, len(by_use_case))
    return sum(min(n, cap) for n in by_use_case.values())
