# SPDX-License-Identifier: GPL-3.0-or-later
"""Projected row spacing. Same span convention as Reflow."""
import math
import re


def minimum_span(sizes, equal_centers):
    if not equal_centers or len(sizes) == 1:
        return sum(sizes)
    pitch = max((a + b) / 2 for a, b in zip(sizes, sizes[1:]))
    return (sizes[0] + sizes[-1]) / 2 + (len(sizes) - 1) * pitch


def tracks(sizes, length, equal_centers=False):
    if equal_centers and len(sizes) > 1:
        pitch = (length - (sizes[0] + sizes[-1]) / 2) / (len(sizes) - 1)
        centers = [sizes[0] / 2 + i * pitch for i in range(len(sizes))]
        tight = any(pitch < (a + b) / 2 - 1e-6 for a, b in zip(sizes, sizes[1:]))
        return centers, tight
    gap = (length - sum(sizes)) / max(1, len(sizes) - 1)
    cursor = 0 if len(sizes) > 1 else (length - sizes[0]) / 2
    centers = []
    for size in sizes:
        centers.append(cursor + size / 2)
        cursor += size + gap
    return centers, len(sizes) > 1 and gap < -1e-6


def distance(text, scale):
    match = re.fullmatch(
        r"([+-]?(?:[0-9]+(?:[.][0-9]*)?|[.][0-9]+))\s*(bu|mm|cm|m)?",
        text.strip().lower(),
    )
    if not match:
        raise ValueError("Use a number in BU, mm, cm or m")
    num, unit = match.groups()
    value = (
        float(num)
        * {"mm": 0.001 / scale, "cm": 0.01 / scale, "m": 1 / scale, "bu": 1, None: 1}[
            unit
        ]
    )
    if not math.isfinite(value):
        raise ValueError("Enter a finite distance")
    return value


def span(sizes, field, value):
    if field == "Gap":
        value = sum(sizes) + (len(sizes) - 1) * value
    if field == "Pitch":
        value = (sizes[0] + sizes[-1]) / 2 + (len(sizes) - 1) * value
    if value <= 0:
        raise ValueError("The outer length must be positive")
    return value
