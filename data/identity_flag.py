"""Whether a station's identity is unconfirmed: the export carries `u` = 1 for such a row.

A doubtful record is shipped with a warning instead of being held back. The flag is set when
  - the name is a specification, a bare number, a plot or building number (generic_name), or
  - the `identity_unconfirmed` column marks it (a landmark name cannot be detected by pattern), or
  - a single source reports the row and no other feed corroborates it.
It does not change `g` or `approx`.
"""
import re

_FILLER = re.compile(
    r"\b(dc|ac|kw|kwh|kva|station|charger|charging|lot|plot|building|bldg|no|number)\b|"
    r"עמדת|עמדה|מגרש|בניין|מבנה|מספר|טעינה|מטען|קילוואט",
    re.IGNORECASE)


def generic_name(name) -> bool:
    """True when nothing is left of the name once digits, units, separators and filler words go."""
    rest = _FILLER.sub(" ", re.sub(r"\d+", " ", name or ""))
    rest = re.sub(r"[\d\W_]+", "", rest)
    return not rest


def single_source(sources) -> bool:
    return len([s for s in (sources or "").split(",") if s.strip()]) == 1


def is_unconfirmed(name, sources, marked=0) -> bool:
    return bool(marked) or generic_name(name) or single_source(sources)
