"""Data minimisation for prompts sent to an external model (independent audit AUD-008).

Names and exact dates of birth identify a person and are not needed to draft a
note or a search query. Prompts carry the internal patient id and age instead.
"""

from __future__ import annotations

from datetime import date, datetime


def age_in_years(date_of_birth: object, *, today: date | None = None) -> int | None:
    """Whole years since ``date_of_birth`` (ISO string, date or datetime); None if unknown."""
    if isinstance(date_of_birth, datetime):
        born = date_of_birth.date()
    elif isinstance(date_of_birth, date):
        born = date_of_birth
    elif isinstance(date_of_birth, str) and date_of_birth.strip():
        try:
            born = date.fromisoformat(date_of_birth.strip()[:10])
        except ValueError:
            return None
    else:
        return None
    current = today or date.today()
    years = current.year - born.year - ((current.month, current.day) < (born.month, born.day))
    return years if 0 <= years <= 150 else None
