"""Project-scoped lookup for labels transcribed from site media."""
import re
import unicodedata
from dataclasses import dataclass


def label_key(value):
    value = unicodedata.normalize("NFC", value).casefold()
    # Treat common handwritten word separators alike. Preserve all letters,
    # digit groups (including leading zeros), slashes and other punctuation.
    return re.sub(r"[\s_\-‐‑‒–—]+", " ", value).strip()


def one_edit(a, b):
    """One insertion, deletion, substitution, or adjacent transposition."""
    if abs(len(a) - len(b)) > 1 or a == b:
        return False
    if len(a) > len(b):
        a, b = b, a
    i = next((i for i, char in enumerate(a) if char != b[i]), len(a))
    if len(a) != len(b):
        return a[i:] == b[i + 1:]
    return a[i + 1:] == b[i + 1:] or (
        i + 1 < len(a) and a[i:i + 2] == b[i:i + 2][::-1] and a[i + 2:] == b[i + 2:])


# These shapes often share strokes in handwriting. They can suggest a
# candidate, but never establish that a different serial number is correct.
SIMILAR_SHAPES = str.maketrans({"o":"0", "i":"1", "l":"1", "s":"5", "b":"8", "z":"2"})


@dataclass(frozen=True)
class Reading:
    value: str | None
    method: str
    candidates: tuple = ()


class LabelIndex:
    def __init__(self, identifiers):
        self.groups = {}
        for identifier in sorted(set(identifiers)):
            self.groups.setdefault(label_key(identifier), []).append(identifier)

    def resolve(self, text):
        key = label_key(text)
        if key in self.groups:
            ids = self.groups[key]
            if len(ids) != 1:
                return Reading(None, "collision", tuple(ids))
            return Reading(ids[0], "exact" if text == ids[0] else "format")
        # Only repair a descriptive word when a separate identifying code
        # survives verbatim. A single altered serial digit can identify another unit.
        observed = key.split()
        shapes = key.translate(SIMILAR_SHAPES)
        repairs = []
        nearby = []
        for candidate, ids in self.groups.items():
            words = candidate.split()
            if one_edit(key, candidate) or shapes == candidate.translate(SIMILAR_SHAPES):
                nearby.extend(ids)
            if len(observed) != len(words) or len(words) < 2:
                continue
            edits = [(a, b) for a, b in zip(observed, words) if a != b]
            anchor = any(a == b and (any(c.isdigit() for c in a) or (len(a) == 1 and a.isalpha()))
                         for a, b in zip(observed, words))
            if len(edits) == 1 and anchor:
                a, b = edits[0]
                if min(len(a), len(b)) >= 3 and a.isalpha() and b.isalpha() and one_edit(a, b):
                    repairs.extend(ids)
        if len(repairs) == 1 and set(nearby) == set(repairs):
            return Reading(repairs[0], "word_spelling", tuple(repairs))
        return Reading(None, "uncertain", tuple(sorted(set(nearby))[:5]))

    def suggestions(self, fragment):
        key = label_key(fragment)
        if len(key) < 2:
            return ()
        matches = []
        for candidate, ids in self.groups.items():
            if key in candidate:
                matches.extend(ids)
                if len(matches) >= 5:
                    break
        return tuple(matches[:5])
