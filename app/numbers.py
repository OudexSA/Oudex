"""Reading of numbers typed by the user.

The app displays 22,000.50 while French users type 22 000,50. Every field must
understand both, and must never misread what the app itself displays.
"""
from __future__ import annotations

import re

# Thousands separators are dropped: space, no-break, thin and narrow spaces, Arabic.
_SEPARATORS = str.maketrans({
    ' ': None, '\u00a0': None, '\u2009': None, '\u202f': None, '\u066c': None,
    '\u066b': '.',  # Arabic decimal separator
})
_NUMBER = re.compile(r'[+-]?(\d+\.?\d*|\.\d+)')


def parse_number(text: object, decimals: int = 2) -> float | None:
    """Return the typed number, or None for a blank text.

    `decimals` is the precision of the field. It settles "22,000", which can
    mean 22000 or 22: three digits after a lone comma are thousands, except in
    fields with three decimals or more (unit prices).

    Raises ValueError when the text is not a number.
    """
    raw = '' if text is None else str(text).translate(_SEPARATORS).strip()
    if not raw:
        return None
    if ',' in raw and '.' in raw:
        # The last separator is the decimal one: 1,234.50 or 1.234,50.
        decimal, thousands = (',', '.') if raw.rfind(',') > raw.rfind('.') else ('.', ',')
        number = raw.replace(thousands, '').replace(decimal, '.')
    elif ',' in raw or '.' in raw:
        separator = ',' if ',' in raw else '.'
        grouped = re.fullmatch(rf'[+-]?[1-9]\d{{0,2}}(\{separator}\d{{3}})+', raw)
        if grouped and (raw.count(separator) > 1 or decimals == 0 or (separator == ',' and decimals < 3)):
            number = raw.replace(separator, '')
        else:
            number = raw.replace(separator, '.')
    else:
        number = raw
    if not _NUMBER.fullmatch(number):
        raise ValueError(f"« {str(text).strip()} » n'est pas un nombre valide.")
    value = float(number)
    if decimals == 0 and value != int(value):
        raise ValueError(f"« {str(text).strip()} » n'est pas un nombre entier.")
    return value
