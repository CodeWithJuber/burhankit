"""Does a verse reference exist? The number of verses in each surah, and nothing about what any verse means.

The counts are the Kufan ones used by quran.com and most printed copies: 114 surahs, 6236 verses.
Read from quran.ai with fetch_quran_metadata(manzil=1) to (manzil=7), checked against the verse total it
gives for each manzil, and equal to the list published at https://tanzil.net/res/text/metadata/quran-data.js.
"""
from __future__ import annotations

import re
import unicodedata

VERSES = (
    7, 286, 200, 176, 120, 165, 206, 75, 129, 109,
    123, 111, 43, 52, 99, 128, 111, 110, 98, 135,
    112, 78, 118, 64, 77, 227, 93, 88, 69, 60,
    34, 30, 73, 54, 45, 83, 182, 88, 75, 85,
    54, 53, 89, 59, 37, 35, 38, 29, 18, 45,
    60, 49, 62, 55, 78, 96, 29, 22, 24, 13,
    14, 11, 11, 18, 12, 12, 30, 52, 52, 44,
    28, 28, 20, 56, 40, 31, 50, 40, 46, 42,
    29, 19, 36, 25, 22, 17, 19, 26, 30, 20,
    15, 21, 11, 8, 8, 19, 5, 8, 8, 11,
    11, 8, 3, 9, 5, 4, 7, 3, 6, 3,
    5, 4, 5, 6)
VERSE_RE = re.compile(r"^(?:(?:the\s+)?(?:qur'?an|koran|surah?|surat|q\.?)\s*)?(\d+)\s*:(.*)$", re.I | re.S)
# enough to tell a hadith reference from a slip; any other collection is accepted after the word "hadith"
COLLECTIONS = re.compile(r"bukhari|muslim|dawu?o?o?d|tirmidh?i|nasa?i|majah?|malik|ahmad|darimi|muwatta|nawawi|riyad"
                         r"|bulugh|mufrad|mishkat|shama|bayhaqi|hibban|khuzaymah?|hakim|tabarani|daraqutni|qudsi|hadeethenc")
FORMS = "write it as S:V or S:V-V (for example 2:255 or 96:1-5), or as a hadith collection and number"


def _verse(surah, rest, given):
    s = int(surah)
    if not 1 <= s <= len(VERSES):
        raise ValueError("%s: there is no surah %d; surahs run from 1 to %d" % (given, s, len(VERSES)))
    last = VERSES[s - 1]
    if ":" in rest:
        raise ValueError("%s: a range stays inside one surah; give the second part as its own reference" % given)
    m = re.match(r"^\s*(\d+)\s*(?:[-\u2013]\s*(\d+)\s*)?$", rest)
    if not m:
        raise ValueError("%s: give a verse or a range; surah %d has verses 1 to %d" % (given, s, last))
    a, b = int(m.group(1)), int(m.group(2) or m.group(1))
    if not 1 <= a <= last or not 1 <= b <= last:
        raise ValueError("%s: surah %d has verses 1 to %d" % (given, s, last))
    if b < a:
        raise ValueError("%s: the range runs backwards; surah %d has verses 1 to %d" % (given, s, last))
    return "%d:%d" % (s, a) + ("-%d" % b if m.group(2) else "")


def _hadith(text):
    """A hadith reference is a collection and a number. Whether it exists, and its grading, are not checked here."""
    m = re.match(r"^(\D*[^\W\d]\D*?)\s*#?(\d+(?::\d+)?[a-z]?)$", text)
    plain = unicodedata.normalize("NFKD", (m.group(1) if m else text).casefold())
    letters = "".join(c for c in plain if c.isalpha())
    named = letters.startswith("hadith") and letters != "hadith" or COLLECTIONS.search(letters)
    if named and not m:
        raise ValueError("%s: a hadith reference needs the number as well as the collection" % text)
    if not m:
        raise ValueError("%s: not a reference; %s" % (text or "empty", FORMS))
    if not named:
        raise ValueError("%s: not a hadith collection this tool knows. For a verse, write S:V. For another "
                         "collection, start with the word hadith" % text)
    return text


def reference(text):
    """The references in the text, tidied and joined by commas. Raises ValueError when one cannot exist."""
    out = []
    for part in re.split(r"[,;]", text):
        part = " ".join(part.split())
        m = VERSE_RE.match(part)
        out.append(_verse(m.group(1), m.group(2), part) if m else _hadith(part))
    return ", ".join(out)
