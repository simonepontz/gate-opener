"""Plate text helpers.

Characters are never "corrected". A 0 read as O makes the text fail the Italian
format, so the reading is ignored and the next picture gets another chance.
"""

import re


def normalize(text: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", text.upper())


def differences(a: str, b: str) -> int:
    """Edit distance: how many characters to change, add or remove."""
    row = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        previous, row[0] = row[0], i
        for j, cb in enumerate(b, 1):
            previous, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, previous + (ca != cb))
    return row[-1]


def mask(text: str) -> str:
    return text[:2] + "*" * max(len(text) - 2, 0)
